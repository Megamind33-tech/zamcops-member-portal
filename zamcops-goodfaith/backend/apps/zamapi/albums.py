"""Singles and albums: a link (or the recordings), one front cover, and the songs with who wrote them.
Each track stays its own Work (own writers, shares, review). Submitting the album submits every track."""
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.memberships.models import Member
from apps.memberships.normalize import normalize_name
from apps.memberships.tariffs import block_price
from apps.repertoire import credits, people, profiles, releases
from apps.repertoire import services as svc
from apps.repertoire.models import Album, Contribution, Party, RecordingReference, Work
from apps.zcore import audit
from apps.zcore.ratelimit import hit
from apps.zcore.uploads import validate_upload

from .permissions import IsActiveMember
from .views import TICK_FIRST, _guard, _member, bad, declared, invite_text, payment_dict, work_dict


def _own_album(request, pk) -> Album:
    return get_object_or_404(Album, pk=pk, member=_member(request))


def album_state(a: Album) -> str:
    return "SUBMITTED" if a.submitted_at else "DRAFT"


def _writers(w: Work, me: Party) -> list[dict]:
    share = {}
    for c in w.claims.all():
        if c.kind == "COPYRIGHT_OWNERSHIP" and c.is_current:
            share[c.holder_id] = share.get(c.holder_id, Decimal("0")) + c.percentage
    return [{"party_id": c.party_id, "name": c.party.name, "role": c.role, "share": str(share.get(c.party_id, Decimal("0"))), "is_member": c.party.is_member, "on_register": c.party.on_register,
             "me": c.party_id == me.id} for c in w.contributions.all()]


def album_dict(a: Album, detail=False) -> dict:
    qs = a.tracks.select_related("album", "iswc").order_by("id")
    tracks = list(qs.prefetch_related("contributions__party__member", "claims", "recordings") if detail else qs)
    missing = svc.album_missing(a)
    d = {"id": a.id, "reference": a.reference, "title": a.title, "artist": a.artist, "status": album_state(a), "submitted": bool(a.submitted_at), "status_label": "Submitted" if a.submitted_at else "Draft",
         "has_artwork": bool(a.artwork_thumb), "track_count": len(tracks), "max_tracks": a.most_songs, "profile": a.is_profile, "editable": a.open, "missing": missing,
         "can_submit": a.open and not missing, "fee": str(svc.registration_fee(a)), "songs_missing": a.songs_missing,
         "audio_wanted": bool(a.audio_asked_at) and not _has_audio(a), "letter": bool(svc.album_letter_songs(a, tracks))}
    if detail:
        me = svc.party_for_member(a.member)
        d |= {"release_url": a.release_url, "audio_url": a.audio_url, "songs_listed": a.songs_listed, "songs_counted": a.songs_counted, "block_price": str(block_price()),
              "help": {**{k: a.credits.get(k) for k in ("beat", "beat_by", "borrowed", "nobody_left")}, "performers": credits.performers(a, tracks)}, "full_fee": str(svc.blocks_owed(a) * block_price()),
              "to_tell": _to_tell(tracks) if a.submitted_at else [],
              "me": {"party_id": me.id, "name": me.name, "publisher": a.member.is_publisher},
              "tracks": [{**work_dict(t), "writers": _writers(t, me), "has_audio": bool(t.recordings.all())} for t in tracks]}
    return d


def _to_tell(tracks) -> list[dict]:
    """Writers without a portal account: ZAMCOPS cannot message them, so the member shares the words themselves."""
    seen = {}
    for t in tracks:
        for c in t.contributions.all():
            if not c.party.is_member and t.status in ("SUBMITTED", "APPROVED"):
                seen.setdefault(c.party_id, {"name": c.party.name, **invite_text(c.party.name)})
    return list(seen.values())


def _has_audio(a: Album) -> bool:
    return bool(a.audio_url) or not a.tracks.filter(recordings__isnull=True).exists()


def _party(request, row: dict) -> Party:
    """The person a member picked: themselves, an active member, someone on the ZAMCOPS register, or someone they have already written with. A name is someone not yet a member."""
    m = _member(request)
    if row.get("register_id"):
        return people.register_party(row["register_id"])
    if pid := row.get("party_id"):
        me = svc.party_for_member(m)
        p = Party.objects.filter(pk=pid).select_related("member").first() if str(pid).isdigit() else None
        if p and (p.id == me.id or (p.member_id and p.member.status == Member.Status.ACTIVE) or p.id in {x.id for x in svc.past_writers(m, limit=None)}):
            return p
        raise svc.RepertoireError("That person is not an active ZAMCOPS member.")
    name = " ".join(str(row.get("name") or "").split())
    if len(name) < 3:
        raise svc.RepertoireError("Enter each writer's full name.")
    return svc.nonmember_party(name[:200])


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def release_find(request):
    """What a link, or a title and artist, leads to. Finding nothing is a normal answer: the member then types the songs."""
    if not hit(f"release:{request.user.pk}", 60, 3600):
        return bad("Too many searches. Wait a little, or type the songs yourself.", 429)
    url = releases.clean_link(request.data.get("url"))
    if key := str(request.data.get("key") or ""):
        found = {"release": releases.load(key), "choices": [], "title": "", "artist": ""}
    else:
        found = releases.find(url, str(request.data.get("title") or "").strip()[:200], str(request.data.get("artist") or "").strip()[:200])
    if found["release"]:
        found["release"] = {k: v for k, v in found["release"].items() if k != "cover"}
    return Response({"url": url, **found})


def _set_links(a: Album, data):
    if "release_url" in data:
        a.release_url = releases.clean_link(data["release_url"])
        a.link_key = releases.link_key(a.release_url)
    if "audio_url" in data:
        a.audio_url = releases.clean_link(data["audio_url"], "folder link")


@api_view(["GET", "POST"])
@permission_classes([IsActiveMember])
@_guard
def albums(request):
    """POST {title, artist, release_url, release_key, songs: [titles]}. With a release_key its cover is fetched too."""
    m = _member(request)
    if request.method != "POST":
        return Response([album_dict(a) for a in m.albums.all()])
    title = str(request.data.get("title") or "").strip()
    songs = request.data.get("songs") or []
    if not title:
        return bad("Give it a title.")
    if not isinstance(songs, list):
        return bad("Send the songs as a list.")
    release = releases.load(str(request.data.get("release_key") or ""))
    named = releases.who_performs(release["key"], release["songs"]) if release else {}
    with transaction.atomic():
        a = Album(member=m, title=title[:250], artist=str(request.data.get("artist") or "").strip()[:200])
        _set_links(a, request.data)
        if release:
            a.release_key, a.songs_listed = release["key"], release["count"]
        a.save()
        svc.set_songs(a, [{"title": t} for t in songs])
        for w in a.tracks.filter(title__in=named):
            w.shop_key, names = named[w.title]
            have = {normalize_name(n) for n in w.performers}
            w.performers += [n[:200] for n in names if normalize_name(n) not in have][:12]
            w.save(update_fields=["shop_key", "performers"])
    if release and (picture := releases.cover(release["cover"])):
        try:
            svc.make_thumbnail(a, picture)
        except svc.RepertoireError:
            pass  # the member adds the cover themselves
    return Response(album_dict(a, True), status=201)


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def album_details(request, pk):
    """Title, artist and links. The folder link can be added after submitting too, when an officer asks for the recordings."""
    a = _own_album(request, pk)
    data = request.data
    if a.submitted_at:
        data = {k: data[k] for k in ("audio_url",) if k in data}
    if "title" in data:
        if not (title := str(data["title"] or "").strip()):
            return bad("Give it a title.")
        a.title = title[:250]
    if "artist" in data:
        a.artist = str(data["artist"] or "").strip()[:200]
    _set_links(a, data)
    a.save()
    return Response(album_dict(a, True))


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def album_songs(request, pk):
    a = _own_album(request, pk)
    if not a.open:
        return bad("This has been submitted. Its songs can no longer be changed.", 409)
    songs = request.data.get("songs")
    if not isinstance(songs, list):
        return bad("Send the songs as a list.")
    svc.set_songs(a, songs)
    return Response(album_dict(a, True))


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def album_writers(request, pk):
    """{writers: [{party_id or name, role, share}], songs: [ids]}. Leave songs out for every song. Without shares everyone gets the same."""
    a = _own_album(request, pk)
    rows, ids = request.data.get("writers"), request.data.get("songs")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        return bad("Add who wrote the songs.")
    works = list(a.tracks.filter(status="DRAFT", **({"pk__in": ids} if isinstance(ids, list) else {})))
    if not works:
        return bad("There are no songs here that can still be changed.", 409)
    if any(r.get("role") not in Contribution.Role.values for r in rows):
        return bad("Choose what each person did.")
    if all(r.get("share") in (None, "") for r in rows):
        shares = svc.equal_shares(len(rows))
    else:
        try:
            shares = [Decimal(str(r.get("share"))).quantize(Decimal("0.01")) for r in rows]
        except InvalidOperation:
            return bad("Enter each share as a number, e.g. 50.")
    svc.set_writers(works, [(_party(request, r), r["role"], s) for r, s in zip(rows, shares, strict=True)], request.user)
    audit.log(request.user, "album.writers", a, f"{a.reference}: {len(rows)} writers on {len(works)} songs", request)
    return Response(album_dict(a, True))


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def album_credits(request, pk):
    """Answers about everyone who helped: {performer, wrote, party_id/register_id/name}, {beat, beat_by}, {borrowed}, {nobody_left}."""
    a = _own_album(request, pk)
    d = request.data
    credits.answer(a, d, _party(request, d) if d.get("performer") and d.get("wrote") is True else None)
    audit.log(request.user, "album.credits", a, a.reference, request)
    return Response(album_dict(a, True))


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def profile_find(request):
    """{url or name}: which artist is meant. {key}: their songs, sorted by whether ZAMCOPS has them."""
    if not hit(f"profile:{request.user.pk}", 40, 3600):
        return bad("Too many searches. Wait a little and try again.", 429)
    m = _member(request)
    if key := str(request.data.get("key") or ""):
        return Response(profiles.scan(m, key))
    url, name = releases.clean_link(request.data.get("url")), str(request.data.get("name") or "").strip()[:200]
    found = None
    if url and not name:
        found, name = profiles.from_link(url)
    return Response({"url": url, "name": name, "choices": [found] if found else profiles.search(name or m.stage_name or m.legal_name), "guess": not found and not name})


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def profile_start(request):
    songs = request.data.get("songs")
    if not isinstance(songs, list):
        return bad("Choose the songs.")
    if not hit(f"profile-start:{request.user.pk}", 20, 3600):
        return bad("Too many tries. Wait a little and try again.", 429)
    a = profiles.start(_member(request), str(request.data.get("key") or ""), songs, releases.clean_link(request.data.get("url")))
    audit.log(request.user, "profile.start", a, f"{a.reference}: {a.tracks.count()} songs of {a.artist}", request)
    return Response({"id": a.id}, status=201)


@api_view(["GET"])
@permission_classes([IsActiveMember])
def past_writers(request):
    return Response([{"party_id": p.id, "name": p.name, "is_member": p.is_member, "on_register": p.on_register} for p in svc.past_writers(_member(request))])


@api_view(["POST", "DELETE"])
@permission_classes([IsActiveMember])
@parser_classes([MultiPartParser])
@_guard
def album_audio(request, pk, work_id):
    """One recording per song. Open until ZAMCOPS approves the song, because an officer can ask for it during review."""
    a = _own_album(request, pk)
    w = get_object_or_404(Work, pk=work_id, album=a)
    if w.status == Work.Status.APPROVED:
        return bad("This song is already approved.", 409)
    if request.method == "DELETE":
        if w.status != Work.Status.DRAFT:
            return bad("This song has been submitted. You can replace the recording, not remove it.", 409)
        w.recordings.all().delete()
        return Response(album_dict(a, True))
    f = request.FILES.get("file")
    if not f:
        return bad("Choose the recording.")
    validate_upload(f, "audio")
    f.seek(0)
    with transaction.atomic():
        w.recordings.all().delete()
        RecordingReference.objects.create(work=w, file=f)
    return Response(album_dict(a, True), status=201)


@api_view(["GET"])
@permission_classes([IsActiveMember])
def album_detail(request, pk):
    return Response(album_dict(_own_album(request, pk), True))


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def album_add_track(request, pk):
    a = _own_album(request, pk)
    if a.submitted_at:
        return bad("This album has been submitted. Songs can no longer be added.", 409)
    if a.tracks.count() >= a.most_songs:
        return bad(f"An album holds at most {a.most_songs} songs.", 409)
    title = (request.data.get("title") or "").strip()
    if not title:
        return bad("Give the track a title.")
    m = _member(request)
    w = svc.create_work(m, title, work_type=request.data.get("work_type") or "SONG", language=(request.data.get("language") or "")[:60], album=a)
    if not m.is_publisher:
        svc.add_contribution(w, svc.party_for_member(m), "COMPOSER" if m.category == "COMPOSER" else "AUTHOR")
    return Response(album_dict(a, True), status=201)


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def album_remove_track(request, pk, work_id):
    a = _own_album(request, pk)
    if a.submitted_at:
        return bad("This album has been submitted.", 409)
    w = get_object_or_404(Work, pk=work_id, album=a, status="DRAFT")
    w.delete()
    return Response(album_dict(a, True))


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsActiveMember])
@parser_classes([MultiPartParser])
@_guard
def album_artwork(request, pk):
    a = _own_album(request, pk) if request.method != "GET" else get_object_or_404(Album, pk=pk, member=_member(request))
    side = "back" if (request.data.get("side") or request.query_params.get("side")) == "back" else "front"
    if request.method == "GET":
        f = a.artwork_back if side == "back" else a.artwork_thumb
        if not f:
            raise Http404
        r = FileResponse(f.open("rb"), content_type="image/jpeg")
        r["Cache-Control"] = "private, max-age=3600"
        return r
    if a.submitted_at:
        return bad("This album has been submitted. Covers are locked.", 409)
    if request.method == "DELETE":
        if side == "back":
            a.artwork_back.delete(save=False)
            a.artwork_back = None
            a.save(update_fields=["artwork_back"])
        else:
            a.artwork.delete(save=False)
            a.artwork_thumb.delete(save=False)
            a.artwork = a.artwork_thumb = None
            a.save(update_fields=["artwork", "artwork_thumb"])
        return Response(album_dict(a, True))
    f = request.FILES.get("file")
    if not f:
        return bad("Choose a picture.")
    validate_upload(f, "image")
    f.seek(0)
    svc.make_thumbnail(a, f, side)
    return Response(album_dict(a, True))


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def album_submit(request, pk):
    a = _own_album(request, pk)
    if not a.open:
        return bad("Already submitted.", 409)
    if not svc.album_missing(a):
        if not declared(request):
            return bad(TICK_FIRST)
        svc.declare(a, request.user, request)
        if svc.registration_fee(a):
            return Response({"payment": payment_dict(svc.start_registration_payment(_member(request), a))}, status=201)
    svc.submit_album(a)
    return Response(album_dict(a, True))

"""Albums: up to 10 tracks sharing ONE front cover, ONE back cover and ONE studio receipt.
Each track stays its own Work (own writers, shares, review). Submitting the album submits every track."""
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.repertoire import services as svc
from apps.repertoire.models import Album, Work
from apps.zcore.uploads import validate_upload

from .permissions import IsActiveMember
from .views import _guard, _member, bad, work_dict


def _own_album(request, pk) -> Album:
    return get_object_or_404(Album, pk=pk, member=_member(request))


def album_state(a: Album) -> str:
    return "SUBMITTED" if a.submitted_at else "DRAFT"


def album_dict(a: Album, detail=False) -> dict:
    tracks = list(a.tracks.select_related("album", "iswc").order_by("id"))
    missing = []
    if not a.artwork_thumb:
        missing.append("front cover")
    if not a.artwork_back:
        missing.append("back cover")
    if not a.receipt:
        missing.append("studio receipt")
    if not tracks:
        missing.append("at least one track")
    for t in tracks:
        if not t.contributions.exists():
            missing.append(f"writers for “{t.title}”")
        elif svc.reconcile(t)["status"] != "complete":
            missing.append(f"shares totalling 100% for “{t.title}”")
    d = {"id": a.id, "reference": a.reference, "title": a.title, "status": album_state(a), "status_label": "Submitted" if a.submitted_at else "Draft",
         "has_artwork": bool(a.artwork_thumb), "has_artwork_back": bool(a.artwork_back), "has_receipt": bool(a.receipt),
         "track_count": len(tracks), "max_tracks": Album.MAX_TRACKS, "editable": not a.submitted_at, "missing": missing, "can_submit": not a.submitted_at and not missing}
    if detail:
        d["tracks"] = [{**work_dict(t), "writers": t.contributions.count()} for t in tracks]
    return d


@api_view(["GET", "POST"])
@permission_classes([IsActiveMember])
@_guard
def albums(request):
    m = _member(request)
    if request.method == "POST":
        title = (request.data.get("title") or "").strip()
        if not title:
            return bad("Give the album a title.")
        a = Album.objects.create(member=m, title=title[:250])
        return Response(album_dict(a, True), status=201)
    return Response([album_dict(a) for a in m.albums.all()])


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
        return bad("This album has been submitted. Tracks can no longer be added.", 409)
    if a.tracks.count() >= Album.MAX_TRACKS:
        return bad(f"An album holds at most {Album.MAX_TRACKS} tracks.", 409)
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
@parser_classes([MultiPartParser])
@_guard
def album_receipt(request, pk):
    a = _own_album(request, pk)
    if a.submitted_at:
        return bad("This album has been submitted.", 409)
    f = request.FILES.get("file")
    if not f:
        return bad("Choose the receipt file.")
    validate_upload(f, "document")
    f.seek(0)
    a.receipt.save(f"{a.reference}-receipt{__import__('os').path.splitext(f.name)[1].lower()}", f, save=True)
    return Response(album_dict(a, True))


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def album_submit(request, pk):
    a = _own_album(request, pk)
    if a.submitted_at:
        return bad("Already submitted.", 409)
    d = album_dict(a)
    if d["missing"]:
        return bad("Before submitting, add: " + ", ".join(d["missing"]) + ".", 409)
    with transaction.atomic():
        a.submitted_at = timezone.now()
        a.save(update_fields=["submitted_at"])
        for t in a.tracks.all():
            svc.submit_work(t)
    for t in a.tracks.all():
        svc.notify_collaborators(t)
    return Response(album_dict(a, True))

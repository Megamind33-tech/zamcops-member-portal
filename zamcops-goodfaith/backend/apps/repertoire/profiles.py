"""An artist's whole profile: every song the online shops list under their name, sorted into what is already registered,
what is not, and what a person must look at. Read from the same fixed addresses as `releases`; no audio is copied."""
import difflib
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from django.db import transaction

from apps.memberships.models import Member
from apps.memberships.normalize import normalize_name
from apps.memberships.tariffs import block_price, song_blocks, song_discount

from . import releases as shop
from .models import Album, Party, Work
from .services import RepertoireError, create_work, make_thumbnail, party_for_member

KEY = re.compile(r"^(deezer|apple):(\d{1,15})$")
MOST = Album.MAX_PROFILE_SONGS
OPEN_AT_MOST = 40  # releases opened one by one: Deezer allows 50 requests in 5 seconds
VERSION = re.compile(r"\b(re-?mix|live|acoustic|instrumental|sped up|slowed|extended|radio edit|remaster(ed)?|a ?cappella|refix|cover|version|vip|edit)\b", re.I)


def _dz(path, **q):
    return shop._get(f"https://api.deezer.com/{path}", **q)


def _apple(rows_for, **q):
    for country in ("ZM", "US"):
        if rows := shop._get(f"https://itunes.apple.com/{rows_for}", country=country, **q).get("results"):
            return rows
    return []


def _dz_artist(d) -> dict:
    return {"key": f"deezer:{d.get('id')}", "name": str(d.get("name") or "")[:200], "picture": d.get("picture_medium") or "", "releases": d.get("nb_album") or 0, "shop": "Deezer"}


def _apple_artist(d) -> dict:
    return {"key": f"apple:{d.get('artistId')}", "name": str(d.get("artistName") or "")[:200], "picture": "", "releases": 0, "shop": "Apple Music"}


def artist(key: str) -> dict | None:
    if not (m := KEY.match(key or "")):
        return None
    if m[1] == "deezer":
        d = _dz(f"artist/{m[2]}")
        return _dz_artist(d) if d.get("name") else None
    row = next((r for r in _apple("lookup", id=m[2]) if r.get("wrapperType") == "artist"), None)
    return _apple_artist(row) if row else None


def search(name: str) -> list[dict]:
    """Artists with this name. The same name in both shops is shown once, from the one with a picture."""
    if len(name.strip()) < 2:
        return []
    found = [_dz_artist(d) for d in _dz("search/artist", q=name, limit=6).get("data") or []]
    have = {normalize_name(a["name"]) for a in found}
    found += [a for a in map(_apple_artist, _apple("search", term=name, entity="musicArtist", limit=4)) if normalize_name(a["name"]) not in have]
    want = normalize_name(name).replace(" ", "")
    near = [(difflib.SequenceMatcher(None, want, normalize_name(a["name"]).replace(" ", "")).ratio(), a) for a in found if a["name"]]
    return [a for r, a in sorted(near, key=lambda x: -x[0]) if r >= 0.6][:6]


def from_link(url: str) -> tuple[dict | None, str]:
    """(the artist, or None, the name the link gives)."""
    u = urllib.parse.urlsplit(url)
    host = u.hostname or ""
    if shop._is(host, "deezer.com") and (m := re.search(r"/artist/(\d+)", u.path)):
        return artist(f"deezer:{m[1]}"), ""
    if shop._is(host, "music.apple.com", "itunes.apple.com") and (m := re.search(r"/artist/(?:[^/]+/)?(?:id)?(\d+)", u.path)):
        return artist(f"apple:{m[1]}"), ""
    if shop._is(host, "spotify.com") and "/artist/" in u.path:
        return None, str(shop._get("https://open.spotify.com/oembed", url=url).get("title") or "")[:200]
    return None, ""


def _names(text: str) -> list[str]:
    return [n for n in (x.strip() for x in re.split(r"\s*(?:,|&|\bx\b)\s*", text, flags=re.I)) if n]


def _song(key, title, who, lead, year, me: str) -> dict | None:
    """One row. `who`: every name on it, `lead`: is this artist the main one?"""
    title = str(title or "").strip()
    if not title:
        return None
    people = {}
    for n in [*who, *shop.featured(title)]:
        people.setdefault(normalize_name(n), n[:200])
    people.pop(me, None)
    return {"key": key, "title": shop.without_featured(title)[:250], "performers": list(people.values())[:12], "lead": lead, "year": str(year or "")[:4]}


def _deezer_songs(aid: str, me: str) -> list[dict]:
    out = []
    for t in _dz(f"artist/{aid}/top", limit=500).get("data") or []:
        who = [c.get("name") or "" for c in t.get("contributors") or []] or [(t.get("artist") or {}).get("name", "")]
        out.append(_song(f"deezer:{t.get('id')}", t.get("title"), who, str((t.get("artist") or {}).get("id")) == aid, "", me))
    have = {normalize_name(s["title"]) for s in out if s}
    albums = _dz(f"artist/{aid}/albums", limit=300).get("data") or []
    todo = [a for a in albums if a.get("record_type") != "single" or normalize_name(shop.without_featured(shop.NOISE.sub("", a.get("title") or ""))) not in have][:OPEN_AT_MOST]
    with ThreadPoolExecutor(6) as pool:
        for a, d in zip(todo, pool.map(lambda a: _dz(f"album/{a.get('id')}/tracks", limit=200), todo), strict=True):
            for t in d.get("data") or []:
                by = t.get("artist") or {}
                lead = str(by.get("id")) == aid
                if lead or me in {normalize_name(n) for n in shop.featured(t.get("title") or "")}:  # a compilation holds other people's songs too
                    out.append(_song(f"deezer:{t.get('id')}", t.get("title"), [by.get("name") or ""], lead, a.get("release_date"), me))
    return [s for s in out if s]


def _apple_songs(aid: str, me: str) -> list[dict]:
    out = []
    for t in _apple("lookup", id=aid, entity="song", limit=200):
        if t.get("wrapperType") == "track" and t.get("kind") == "song":
            by = t.get("artistName") or ""
            names = [by] if normalize_name(by) == me else _names(by)
            out.append(_song(f"apple:{t.get('trackId')}", t.get("trackName"), names, bool(names) and normalize_name(names[0]) == me, t.get("releaseDate"), me))
    return [s for s in out if s]


def songs(a: dict) -> list[dict]:
    """Every song of this artist, once each. The other shop adds what the first one lacks, but only when its artist of the
    same name shares songs with this one: many artists share a name."""
    where, aid = a["key"].split(":")
    me = normalize_name(a["name"])
    read = {"deezer": _deezer_songs, "apple": _apple_songs}
    rows = read[where](aid, me)
    first = {normalize_name(s["title"]) for s in rows}
    if where == "deezer":
        others = [str(r.get("artistId")) for r in _apple("search", term=a["name"], entity="musicArtist", limit=5) if normalize_name(r.get("artistName") or "") == me]
    else:
        others = [str(r.get("id")) for r in _dz("search/artist", q=a["name"], limit=5).get("data") or [] if normalize_name(r.get("name") or "") == me]
    for o in others[:3]:
        more = read["apple" if where == "deezer" else "deezer"](o, me)
        if len(first & {normalize_name(s["title"]) for s in more}) >= min(2, len(first)) > 0:
            rows += more
    out = {}
    for s in rows:
        k = normalize_name(s["title"])
        if not k:
            continue
        if not (old := out.get(k)):
            out[k] = s
            continue
        old["year"] = min(filter(None, (old["year"], s["year"])), default="")
        old["lead"] = old["lead"] or s["lead"]
        have = {normalize_name(n) for n in old["performers"]}
        old["performers"] += [n for n in s["performers"] if normalize_name(n) not in have and not any(set(normalize_name(n).split()) >= set(h.split()) for h in have if h)]
    return list(out.values())


def _registered(m: Member) -> tuple[dict, dict]:
    """Titles of theirs that ZAMCOPS already has, and titles they have started here."""
    from django.db.models import Q

    from apps.wipo.models import WipoName, WipoWork

    mine = Party.objects.filter(member=m).first()
    done, started = {}, {}
    for title, status, sender in Work.objects.filter(Q(submitted_by=m) | Q(contributions__party=mine) if mine else Q(submitted_by=m)).values_list("title", "status", "submitted_by_id").distinct():
        k = normalize_name(shop.without_featured(title))
        if status not in ("DRAFT", "REJECTED"):
            done[k] = title
        elif sender == m.pk:
            started[k] = title
    parties = WipoName.objects.filter(member=m, match=WipoName.Match.CONFIRMED).values("party_id")
    for title, more in WipoWork.objects.filter(shares__party_id__in=parties).values_list("title", "other_titles").distinct():
        for t in [title, *(x if isinstance(x, str) else str((x or {}).get("title") or "") for x in more or [])]:
            if k := normalize_name(shop.without_featured(t or "")):
                done.setdefault(k, t)
    return done, started


def scan(m: Member, key: str) -> dict:
    a = artist(key)
    if not a:
        raise RepertoireError("We could not open that profile. Search for the artist by name.")
    done, started = _registered(m)
    taken = set(Work.objects.exclude(submitted_by=m).exclude(status__in=["DRAFT", "REJECTED"]).exclude(shop_key="").values_list("shop_key", flat=True))
    rows = songs(a)
    titles = {normalize_name(s["title"]) for s in rows}
    for s in rows:
        k = normalize_name(s["title"])
        plain = normalize_name(VERSION.sub("", s["title"]))
        close = difflib.get_close_matches(k, done, 1, 0.88) if len(k) > 5 else []
        s["group"], s["why"] = "NEW", ""
        if k in done:
            s["group"] = "DONE"
        elif k in started:
            s["group"], s["why"] = "STARTED", "You have already started this one."
        elif s["key"] in taken:
            s["group"], s["why"] = "CHECK", "Another member has sent this song already."
        elif VERSION.search(s["title"]) and plain != k and (plain in done or plain in titles):
            s["group"], s["why"] = "CHECK", "Another version of a song. Register it only if the music or words changed."
        elif close:
            s["group"], s["why"] = "CHECK", f"It looks like “{done[close[0]]}”, which is already registered."
        elif not s["lead"]:
            s["group"], s["why"] = "CHECK", "You are a guest on this one. Register it only if you helped to write it."
    rows.sort(key=lambda s: (s["title"].lower()))
    n = min(sum(s["group"] in ("NEW", "CHECK") for s in rows), MOST)
    return {"artist": a, "songs": rows, "most": MOST, "prices": prices(n)}


def prices(n: int) -> list[dict]:
    """What 1, 2, … n songs cost, so the page can show the price of any choice."""
    if not n:
        return []
    each = block_price()
    return [{"full": str(b * each), "pay": str(b * each - song_discount(i, b))} for i in range(1, n + 1) for b in (song_blocks(i),)]


def start(m: Member, key: str, wanted: list, url: str) -> Album:
    """One submission holding the chosen songs, ready for the member to say who wrote them."""
    found = scan(m, key)
    pick = {str(k) for k in wanted}
    rows = [s for s in found["songs"] if s["key"] in pick and s["group"] in ("NEW", "CHECK")]
    if not rows:
        raise RepertoireError("Choose at least one song.")
    if len(rows) > MOST:
        raise RepertoireError(f"Send at most {MOST} songs at a time. You can send the rest after.")
    a = found["artist"]
    where, aid = a["key"].split(":")
    with transaction.atomic():
        album = Album.objects.create(member=m, title=f"Songs of {a['name']}"[:250], artist=a["name"], release_key=f"artist:{a['key']}",
                                     release_url=url or (f"https://www.deezer.com/artist/{aid}" if where == "deezer" else f"https://music.apple.com/artist/{aid}"))
        album.link_key = shop.link_key(album.release_url)
        album.save(update_fields=["link_key"])
        party_for_member(m)
        for s in rows:
            create_work(m, s["title"], album=album, performers=s["performers"], shop_key=s["key"], listen_url=listen_url(s["key"]))
    picture = a["picture"].replace("250x250", "1000x1000") or shop.track(rows[0]["key"])["cover"]
    if picture and (data := shop.cover(picture)):
        try:
            make_thumbnail(album, data)
        except RepertoireError:
            pass  # the member adds a cover themselves
    return album


def listen_url(key: str) -> str:
    where, n = key.split(":")
    return f"https://www.deezer.com/track/{n}" if where == "deezer" else f"https://music.apple.com/song/{n}"

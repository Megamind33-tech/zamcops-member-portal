"""Finding a released single or album from its link, so a member does not type the songs again.

Titles and the front cover are read from the public catalogues of Apple Music and Deezer. No audio is copied, and the
member's own link is never opened from here: only the fixed addresses below are, so a link cannot make the server
reach anything else."""
import io
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request

from django.core.cache import cache

from apps.memberships.normalize import normalize_name

from .services import RepertoireError

log = logging.getLogger(__name__)
KEY = re.compile(r"^(deezer|apple):(\d{1,15})(?::(\d{1,15}))?$")  # shop, release and, for one song of an album, the song
KEEP = 12 * 3600
NOISE = re.compile(r"\((official|lyric|audio|video|visuali)[^)]*\)|\[[^\]]*\]| - (single|ep)$", re.I)


FEAT = re.compile(r"\s*[\(\[]?\s*\b(?:feat|ft|featuring)\b\.?\s+([^\)\]]+)[\)\]]?", re.I)


def featured(title: str) -> list[str]:
    """The guests a title names: "Song (feat. A & B)" gives A and B."""
    found = [x.strip(" .-") for part in FEAT.findall(title or "") for x in re.split(r"\s*(?:,|&|\band\b)\s*", part, flags=re.I)]
    return [x[:200] for x in found if x][:12]


def without_featured(title: str) -> str:
    return " ".join(FEAT.sub(" ", title or "").split()) or (title or "").strip()


def _get(address: str, **query) -> dict:
    full = f"{address}?{urllib.parse.urlencode(query)}" if query else address
    if (hit := cache.get(k := f"release:{full}"[:240])) is not None:
        return hit
    try:
        req = urllib.request.Request(full, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 (member portal)"})
        with urllib.request.urlopen(req, timeout=6) as r:  # noqa: S310 - fixed https addresses only
            d = json.loads(r.read(5_000_000))
    except (OSError, ValueError) as e:  # a shop that is down or slow only means the member types the titles
        log.warning("release lookup failed: %s", e)
        return {}
    if not isinstance(d, dict) or d.get("error"):
        return {}
    cache.set(k, d, KEEP)
    return d


def clean_link(value, what="link") -> str:
    """A web address as the member pasted it, tidied. '' when empty."""
    v = str(value or "").strip()
    if found := re.search(r"https?://\S+", v):  # phones share "Listen to X https://…"
        v = found.group(0)
    if not v:
        return ""
    if "://" not in v:
        v = "https://" + v
    try:
        u = urllib.parse.urlsplit(v)
        host = (u.hostname or "").lower()
    except ValueError:
        host = ""
    if not host or u.scheme not in ("http", "https") or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}", host) or len(v) > 500 or u.username:
        raise RepertoireError(f"That {what} does not look right. Use Share, then Copy link, and paste it here.")
    return urllib.parse.urlunsplit(("https", host, u.path, u.query, ""))


def link_key(url: str) -> str:
    """The same for every copy of one link, so two members sending the same release can be noticed."""
    if not url:
        return ""
    u = urllib.parse.urlsplit(url)
    host = re.sub(r"^(www|m)\.", "", u.hostname or "")
    video = urllib.parse.parse_qs(u.query).get("v", [""])[0]
    return f"{host}{u.path.rstrip('/')}{'?v=' + video if video else ''}"[:300]


def _is(host: str, *domains) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def track(key: str) -> dict:
    """One song: its cover, its recording code (ISRC) and everyone performing on it. Empty values when the shop does not say."""
    out = {"cover": "", "isrc": "", "artist": "", "year": "", "performers": []}
    if not (m := re.fullmatch(r"(deezer|apple):(\d{1,15})", key or "")):
        return out
    if m[1] == "deezer":
        d = _get(f"https://api.deezer.com/track/{m[2]}")
        return {"cover": (d.get("album") or {}).get("cover_xl") or "", "isrc": d.get("isrc") or "", "artist": (d.get("artist") or {}).get("name", ""), "year": str(d.get("release_date") or "")[:4],
                "performers": [c["name"] for c in d.get("contributors") or [] if c.get("name")]}
    d = next(iter(_get("https://itunes.apple.com/lookup", id=m[2]).get("results") or []), {})
    return {**out, "cover": str(d.get("artworkUrl100") or "").replace("100x100bb", "1000x1000bb"), "artist": d.get("artistName", ""), "year": str(d.get("releaseDate") or "")[:4]}


def load(key: str) -> dict | None:
    """One release with its song titles, or None."""
    m = KEY.match(key or "")
    if not m:
        return None
    shop, rid, song = m.groups()
    if shop == "deezer":
        d = _get(f"https://api.deezer.com/album/{rid}")
        rows = _get(f"https://api.deezer.com/album/{rid}/tracks", limit=200).get("data") or []
        out = {"title": d.get("title"), "artist": (d.get("artist") or {}).get("name", ""), "date": d.get("release_date", ""), "cover": d.get("cover_xl"), "songs": [(str(t.get("id")), t.get("title")) for t in rows]}
    else:
        rows = []
        for country in ("ZM", "US"):
            rows = _get("https://itunes.apple.com/lookup", id=rid, entity="song", limit=200, country=country).get("results") or []
            if len(rows) > 1:
                break
        a = next((r for r in rows if r.get("wrapperType") == "collection"), {})
        out = {"title": a.get("collectionName"), "artist": a.get("artistName", ""), "date": a.get("releaseDate", ""), "cover": str(a.get("artworkUrl100") or "").replace("100x100bb", "1000x1000bb"), "songs": [(str(r.get("trackId")), r.get("trackName")) for r in rows if r.get("wrapperType") == "track"]}
    if song:
        out["songs"] = [s for s in out["songs"] if s[0] == song]
        out["title"] = out["songs"][0][1] if out["songs"] else out["title"]
    songs = [str(t)[:250] for _, t in out["songs"] if t]
    if not out["title"] or not songs:
        return None
    return {"key": key, "title": NOISE.sub("", out["title"]).strip()[:250], "artist": out["artist"][:200], "year": str(out["date"])[:4], "songs": songs, "count": len(songs), "cover": out["cover"] or ""}


def who_performs(key: str, songs: list[str]) -> dict:
    """{song title: (its key in the shop, the other artists on it)} for a release found with `load`."""
    from concurrent.futures import ThreadPoolExecutor

    m = KEY.match(key or "")
    if not m:
        return {}
    shop, rid, _ = m.groups()
    if shop == "deezer":
        rows = [(f"deezer:{t.get('id')}", t.get("title") or "") for t in _get(f"https://api.deezer.com/album/{rid}/tracks", limit=200).get("data") or []]
        with ThreadPoolExecutor(6) as pool:
            names = list(pool.map(lambda r: track(r[0])["performers"], rows[:40]))
    else:
        found = next((r for c in ("ZM", "US") if len(r := _get("https://itunes.apple.com/lookup", id=rid, entity="song", limit=200, country=c).get("results") or []) > 1), [])
        found = [r for r in found if r.get("wrapperType") == "track"]
        rows = [(f"apple:{r.get('trackId')}", r.get("trackName") or "") for r in found]
        names = [[x.strip() for x in re.split(r"\s*(?:,|&)\s*", r.get("artistName") or "") if x.strip()] for r in found]
    names += [[]] * (len(rows) - len(names))
    return {t[:250]: (k, n) for (k, t), n in zip(rows, names, strict=True) if t[:250] in songs}


def cover(url: str) -> io.BytesIO | None:
    """The release's front cover, from the two shops' own picture servers only."""
    u = urllib.parse.urlsplit(url or "")
    if u.scheme != "https" or not _is(u.hostname or "", "mzstatic.com", "dzcdn.net"):
        return None
    try:
        with urllib.request.urlopen(url, timeout=8) as r:  # noqa: S310 - checked above
            data = r.read(6_000_001)
    except OSError as e:
        log.warning("release cover failed: %s", e)
        return None
    return io.BytesIO(data) if len(data) <= 6_000_000 else None


def search(title: str, artist: str = "") -> list[dict]:
    """Releases with this title, the most likely artist first. Titles only: `load` one to get its songs."""
    want = set(normalize_name(NOISE.sub("", title)).split())
    if not want:
        return []
    found = []
    q = f"{artist} {NOISE.sub('', title)}".strip()
    for a in _get("https://api.deezer.com/search/album", q=q, limit=15).get("data") or []:
        found.append({"key": f"deezer:{a.get('id')}", "title": a.get("title") or "", "artist": (a.get("artist") or {}).get("name", ""), "count": a.get("nb_tracks") or 0, "year": ""})
    for a in _get("https://itunes.apple.com/search", term=q, entity="album", limit=15, country="ZM").get("results") or []:
        found.append({"key": f"apple:{a.get('collectionId')}", "title": a.get("collectionName") or "", "artist": a.get("artistName", ""), "count": a.get("trackCount") or 0, "year": str(a.get("releaseDate", ""))[:4]})
    out, seen = [], set()
    for f in found:
        f["title"] = NOISE.sub("", f["title"]).strip()
        words = set(normalize_name(f["title"]).split())
        same = (normalize_name(f["title"]), normalize_name(f["artist"]), f["count"])
        if not (want <= words or (words and words <= want)) or same in seen or not KEY.match(f["key"]):
            continue
        seen.add(same)
        out.append(f)
    who = normalize_name(artist)
    return sorted(out, key=lambda f: normalize_name(f["artist"]) != who)[:6]


def find(url: str = "", title: str = "", artist: str = "") -> dict:
    """What a link or a title leads to: {"release": the release or None, "choices": likely ones, "title", "artist": what the link says}."""
    release = None
    if url:
        u = urllib.parse.urlsplit(url)
        host, q = u.hostname or "", urllib.parse.parse_qs(u.query)
        ids = re.findall(r"/(album|track|song)/(?:[^/]+/)?(?:id)?(\d+)", u.path)
        if _is(host, "deezer.com") and ids:
            kind, n = ids[0]
            if kind == "track":
                album = (_get(f"https://api.deezer.com/track/{n}").get("album") or {}).get("id")
                release = load(f"deezer:{album}:{n}") if album else None
            else:
                release = load(f"deezer:{n}")
        elif _is(host, "music.apple.com", "itunes.apple.com") and ids:
            kind, n = ids[0]
            song = q.get("i", [""])[0]
            if kind == "song":
                r = next((x for x in _get("https://itunes.apple.com/lookup", id=n).get("results") or []), {})
                release = load(f"apple:{r.get('collectionId')}:{n}")
            else:
                release = load(f"apple:{n}:{song}" if song.isdigit() else f"apple:{n}")
        elif not title and _is(host, "spotify.com"):
            title = str(_get("https://open.spotify.com/oembed", url=url).get("title") or "")
        elif not title and _is(host, "youtube.com", "youtu.be"):
            title = str(_get("https://www.youtube.com/oembed", url=url, format="json").get("title") or "")
            if " - " in title:  # "Artist - Song (Official Video)"
                title = title.split(" - ", 1)[1]
            title = NOISE.sub("", title).strip()
    return {"release": release, "choices": [] if release or not title else search(title, artist), "title": title[:250], "artist": artist[:200]}

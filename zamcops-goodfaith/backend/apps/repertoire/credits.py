"""Making sure everyone who made a song is declared. The online shops name performers, never writers, so the member answers
for each person; whoever is named is told what they stand to lose, and has a few days to answer before ZAMCOPS goes ahead."""
import re
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.memberships.models import Member
from apps.memberships.normalize import normalize_name
from apps.zcore import audit
from apps.zcore.models import Notification

from .models import Contribution, Party, PerformerNotice, RightsClaim, Work
from .services import RepertoireError, equal_shares, party_for_member, set_writers

ANSWER_DAYS = 7
REMIND_AFTER = (3, 6)  # days after they were first told
BEAT = {"ME": "Made by the member", "WRITER": "Made by a listed writer", "OTHER": "Made by someone else", "NONE": "No beat or producer"}


# ------------------------------------------------------------------ what the member must answer
def _known_as(party: Party) -> set:
    m = party.member
    return {k for k in (party.name_key, normalize_name(m.legal_name) if m else "", normalize_name(m.stage_name) if m else "") if k}


def performers(album, tracks=None) -> list[dict]:
    """Everyone else the shops or the titles name on the unsent songs, and what the member said about each."""
    tracks = [t for t in (album.tracks.prefetch_related("contributions__party__member") if tracks is None else tracks) if t.status == Work.Status.DRAFT]
    said = album.credits.get("performers", {})
    skip = {normalize_name(album.member.legal_name), normalize_name(album.member.stage_name), normalize_name(album.artist)}
    found = {}
    for t in tracks:
        people = [(c.party_id, _known_as(c.party)) for c in t.contributions.all()]
        for name in t.performers:
            key = normalize_name(name)
            if not key or key in skip:
                continue
            row = found.setdefault(key, {"key": key, "name": name, "songs": [], "writes": 0})
            row["songs"].append({"id": t.id, "title": t.title})
            row["writes"] += any(key in names or pid == said.get(key, {}).get("party") for pid, names in people)
    out = []
    for key, r in found.items():
        writes = r.pop("writes")
        wrote = said.get(key, {}).get("wrote")
        out.append({**r, "answer": "WROTE" if writes == len(r["songs"]) else "PERFORMED" if wrote is False else ""})
    return out


def missing(album, tracks=None) -> list[str]:
    c = album.credits
    out = [f"whether {p['name']} helped to write" for p in performers(album, tracks) if not p["answer"]]
    if c.get("beat") not in BEAT or (c["beat"] == "OTHER" and not c.get("beat_by")):
        out.append("who made the beat")
    if c.get("borrowed") is None:
        out.append("whether you used part of another song")
    if not c.get("nobody_left"):
        out.append("that nobody is left out")
    return out


def _make_room(work: Work, party: Party):
    """Add one more writer. Everyone already there gives up the same part of their share."""
    now = {}
    for k in work.claims.filter(kind=RightsClaim.Kind.COPYRIGHT_OWNERSHIP, superseded_at__isnull=True):
        now[k.holder_id] = now.get(k.holder_id, Decimal("0")) + k.percentage
    rows = [(c.party, c.role, now.get(c.party_id, Decimal("0"))) for c in work.contributions.select_related("party")]
    if any(p.id == party.id for p, _, _ in rows):
        return
    n = len(rows) + 1
    if len({s for _, _, s in rows}) == 1 or sum(s for _, _, s in rows) != 100:
        shares = equal_shares(n)
    else:
        shares = [(s * (n - 1) / n).quantize(Decimal("0.01")) for _, _, s in rows]
        shares.append(Decimal("100") - sum(shares))
    set_writers([work], [*((p, r, s) for (p, r, _), s in zip(rows, shares, strict=False)), (party, Contribution.Role.COMPOSER_AUTHOR, shares[-1])])


@transaction.atomic
def answer(album, data: dict, party: Party | None = None):
    """Keep one or more of the member's answers. A performer who also wrote is added as a writer on the songs that name them."""
    if not album.open:
        raise RepertoireError("This has been submitted. It can no longer be changed.")
    c = dict(album.credits)
    if key := data.get("performer"):
        row = next((p for p in performers(album) if p["key"] == key), None)
        if not row or data.get("wrote") not in (True, False):
            raise RepertoireError("Choose what this person did.")
        said = {"name": row["name"], "wrote": data["wrote"]}
        if data["wrote"]:
            if not party:
                raise RepertoireError("Choose the person.")
            said["party"] = party.id
            for w in album.tracks.filter(pk__in=[s["id"] for s in row["songs"]]):
                if not w.contributions.exists():
                    raise RepertoireError("Say who wrote the songs first.")
                _make_room(w, party)
        c["performers"] = {**c.get("performers", {}), key: said}
    if "beat" in data:
        if data["beat"] not in BEAT:
            raise RepertoireError("Choose who made the beat.")
        c["beat"], c["beat_by"] = data["beat"], " ".join(str(data.get("beat_by") or "").split())[:200] if data["beat"] == "OTHER" else ""
    if "borrowed" in data:
        if not isinstance(data["borrowed"], str):
            raise RepertoireError("Say which song you used.")
        c["borrowed"] = data["borrowed"].strip()[:500]
    if "nobody_left" in data:
        c["nobody_left"] = data["nobody_left"] is True
    album.credits = c
    album.save(update_fields=["credits"])


# ------------------------------------------------------------------ telling the people involved
def _by(since) -> str:
    return f"{timezone.localdate(since) + timedelta(days=ANSWER_DAYS):%d %B %Y}"


def _songs(works) -> str:
    return f"“{works[0].title}”" if len(works) == 1 else f"{len(works)} songs, such as “{works[0].title}”,"


def _send(member: Member, title: str, body: str):
    from .tasks import email_member

    Notification.objects.create(user=member.user, title=title, body=body, url="/rights")
    transaction.on_commit(lambda: email_member.delay(member.pk, title, body, "Answer now", "/rights"))


def _tell_writer(member, rows, since, again=False):
    works = [c.work for c in rows]
    share = ""
    if len(rows) == 1:
        pct = sum((k.percentage for k in works[0].claims.all() if k.holder_id == rows[0].party_id and k.is_current and k.counts_as_ownership), Decimal("0"))
        share = f" They gave you {pct.normalize():f}% as {rows[0].get_role_display().lower()}."
    _send(member, ("Reminder: confirm your share" if again else "You are listed as a writer. Confirm your share"),
          f"{works[0].submitted_by.display_name} sent {_songs(works)} to ZAMCOPS and listed you as a writer.{share} Confirm it, or dispute it, by {_by(since)}. "
          "If you do nothing, ZAMCOPS goes ahead with the share they gave. Your royalties are then paid by that share, even if it should be bigger, and to change it later you will need to open a dispute and bring proof.")


def _tell_performer(member, rows, since, again=False):
    works = [n.work for n in rows]
    _send(member, ("Reminder: did you help to write this?" if again else "You are named on a song, but not as a writer"),
          f"{works[0].submitted_by.display_name} sent {_songs(works)} to ZAMCOPS. They say you helped to make it but have no share in it as a writer. Tell us if that is right by {_by(since)}. "
          "If you do nothing, ZAMCOPS goes ahead without you as a writer. The writers' royalties then go to the others and none come to you, and to change it later you will need to open a dispute and bring proof.")


def _split(names: str) -> list[str]:
    return [n for n in (x.strip() for x in re.split(r",|&|\band\b", names, flags=re.I)) if n]


def _member_called(name: str, sender: Member) -> Member | None:
    """The one member known by exactly this name. Two with the same name is nobody: guessing would tell the wrong person."""
    from apps.wipo.models import WipoName

    from .people import find

    key = normalize_name(name)
    hits = [m for m in find(name.lower(), sender, limit=20)[0]
            if key in {normalize_name(m.stage_name), normalize_name(m.legal_name), *(normalize_name(n.full_name) for n in WipoName.objects.filter(member=m, match=WipoName.Match.CONFIRMED))}]
    return hits[0] if len(hits) == 1 else None


def tell(*works: Work):
    """Tell every member involved in the submitted songs, once each however many songs."""
    now, writers = timezone.now(), {}
    for w in works:
        for c in w.contributions.select_related("party__member__user", "work__submitted_by"):
            m = c.party.member
            if m and m.pk != w.submitted_by_id and c.confirmation == Contribution.Confirmation.PENDING:
                writers.setdefault(m, []).append(c)
    for m, rows in writers.items():
        Contribution.objects.filter(pk__in=[c.pk for c in rows]).update(told_at=now, reminders=0)
        _tell_writer(m, rows, now)
    said, called, only = {}, {}, {}
    for w in works:
        if w.album_id:
            said = w.album.credits.get("performers", {})
        beat = _split(w.album.credits.get("beat_by", "")) if w.album_id and w.album.credits.get("beat") == "OTHER" else []
        for name in [*w.performers, *beat]:
            key = normalize_name(name)
            if name not in beat and said.get(key, {}).get("wrote") is not False:
                continue
            if key not in called:
                called[key] = _member_called(name, w.submitted_by)
            m = called[key]
            if m and not w.contributions.filter(party__member=m).exists():
                n, new = PerformerNotice.objects.get_or_create(work=w, member=m, defaults={"told_at": now})
                if new:
                    only.setdefault(m, []).append(n)
    for m, rows in only.items():
        _tell_performer(m, rows, now)


def remind() -> int:
    """Run every day. Whoever has not answered is reminded, then ZAMCOPS goes ahead."""
    sent, today = 0, timezone.localdate()
    waiting = {"work__status": Work.Status.SUBMITTED, "reminders__lt": len(REMIND_AFTER), "told_at__isnull": False}
    for rows, send, who in (
        (Contribution.objects.filter(confirmation="PENDING", party__member__isnull=False, **waiting).select_related("party__member__user", "work__submitted_by"), _tell_writer, lambda c: c.party.member),
        (PerformerNotice.objects.filter(answer="", **waiting).select_related("member__user", "work__submitted_by"), _tell_performer, lambda n: n.member),
    ):
        groups = {}
        for r in rows.order_by("work_id"):
            days = (today - timezone.localdate(r.told_at)).days
            if REMIND_AFTER[r.reminders] <= days < ANSWER_DAYS:
                groups.setdefault((who(r), r.work.submitted_by_id, r.told_at), []).append(r)
        for (member, _, since), group in groups.items():
            days = (today - timezone.localdate(since)).days
            type(group[0]).objects.filter(pk__in=[r.pk for r in group]).update(reminders=sum(d <= days for d in REMIND_AFTER))
            send(member, group, since, again=True)
            sent += 1
    return sent


# ------------------------------------------------------------------ their answer, and the officer's wait
def notices(member: Member):
    return PerformerNotice.objects.filter(member=member, answer="", work__status__in=["SUBMITTED", "APPROVED"]).select_related("work__submitted_by")


@transaction.atomic
def answer_notice(member: Member, notice: PerformerNotice, wrote: bool, note: str = ""):
    from .cases import open_dispute

    if notice.answer:
        raise RepertoireError("You have answered this already.")
    if wrote and not note.strip():
        raise RepertoireError("Say what you wrote, so ZAMCOPS can look into it.")
    party_for_member(member)
    notice.answer, notice.answered_at = "WROTE" if wrote else "AGREED", timezone.now()
    notice.save(update_fields=["answer", "answered_at"])
    audit.log(member.user, "performer.answer", notice.work, f"{notice.work.reference}: {notice.get_answer_display()}")
    if wrote:
        claims = notice.work.claims.filter(superseded_at__isnull=True).exclude(verification="REJECTED").exclude(kind="ADMIN_MANDATE")
        return open_dispute(notice.work, member.user, note, claims=list(claims))
    return None


def people(work: Work) -> list[dict]:
    """Everyone asked about this song, whether they answered, and until when ZAMCOPS waits."""
    out = []
    for c in work.contributions.select_related("party__member"):
        if c.party.member_id and c.party.member_id != work.submitted_by_id:
            out.append({"name": c.party.name, "as": "writer", "told_at": c.told_at or work.submitted_at, "answered": c.confirmation != "PENDING", "reminders": c.reminders})
    for n in work.performer_notices.select_related("member"):
        out.append({"name": n.member.display_name, "as": "performer", "told_at": n.told_at, "answered": bool(n.answer), "reminders": n.reminders})
    for p in out:
        p["until"] = (timezone.localdate(p["told_at"]) + timedelta(days=ANSWER_DAYS)) if p["told_at"] else None
        p["waiting"] = bool(not p["answered"] and p["until"] and timezone.localdate() < p["until"])
    return out


def waiting_message(work: Work) -> str:
    wait = [p for p in people(work) if p["waiting"]]
    if not wait:
        return ""
    return f"{', '.join(p['name'] for p in wait)} can still answer until {max(p['until'] for p in wait):%d %B %Y}. Wait for them, or write why you are approving now."


def for_officer(work: Work) -> dict:
    c = work.album.credits if work.album_id else {}
    said = c.get("performers", {})
    return {"asked": people(work), "wait": waiting_message(work), "answered": bool(c),
            "performers": [{"name": n, "wrote": said.get(normalize_name(n), {}).get("wrote")} for n in work.performers],
            "beat": BEAT.get(c.get("beat"), ""), "beat_by": c.get("beat_by", ""), "borrowed": c.get("borrowed", "")}

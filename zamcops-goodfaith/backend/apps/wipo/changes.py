"""Changing a work: one WIPO Connect holds, or a song registered in the portal. A member asks and an officer decides; an officer changes it at once.
Every change is a WipoCorrection, so who asked, who decided, and what it said before are always kept."""
import re
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.memberships.models import Member
from apps.repertoire import services as svc
from apps.repertoire.models import AlternativeTitle, Contribution, Party, RightsClaim, Work
from apps.zcore import audit

from . import services as ws
from .models import WipoCorrection, WipoName, WipoShare

SONG_ROLES = dict(Contribution.Role.choices)
WIPO_ROLES = {"C": "Composer", "A": "Author", "CA": "Composer & author", "AR": "Arranger", "AD": "Adapter", "TR": "Translator", "SA": "Sub-author", "SR": "Sub-arranger",
              "E": "Publisher", "SE": "Sub-publisher", "AM": "Administrator", "PA": "Income participant", "ES": "Substitute publisher"}
OWNERSHIP = RightsClaim.Kind.COPYRIGHT_OWNERSHIP


def _own_claims(w: Work):
    return [c for c in w.claims.filter(kind=OWNERSHIP).select_related("holder") if c.is_current]


def _to_share(w: Work) -> Decimal:
    """What the writers have between them: 100, less what publishers own."""
    return Decimal(100) - sum((c.percentage for c in w.claims.filter(kind=RightsClaim.Kind.PUBLISHER_OWNERSHIP) if c.is_current), Decimal(0))


def share_rows(kind: str, obj) -> tuple[list[str], list[dict]]:
    """Everyone on a work with their role and share, and the rights the shares are given for."""
    rows: dict = {}
    if kind == "SONG":
        held: dict = {}
        for c in _own_claims(obj):
            held[c.holder_id] = held.get(c.holder_id, 0) + c.percentage
        for c in obj.contributions.select_related("party").order_by("id"):
            rows.setdefault(c.party_id, {"party": c.party_id, "name": c.party.name, "role": c.role, "shares": {"Share": str(held.get(c.party_id, ""))}})
        return ["Share"], list(rows.values())
    rights: list = []
    for s in obj.shares.order_by("is_publisher", "holder", "role", "right_type"):
        right = s.right_type or "Share"
        if right not in rights:
            rights.append(right)
        r = rows.setdefault((s.name_id, s.role), {"name_id": s.name_id, "name": s.holder or f"Name {s.name_id}", "role": s.role, "shares": {}})
        if s.share is not None:
            r["shares"][right] = f"{s.share:.2f}"
    return rights or ["Share"], list(rows.values())


def shares_text(kind: str, rows: list[dict]) -> str:
    roles = SONG_ROLES if kind == "SONG" else WIPO_ROLES
    said = lambda r: ", ".join((f"{v}%" if k == "Share" else f"{k} {v}%") for k, v in r["shares"].items() if v not in ("", None))  # noqa: E731
    return "; ".join(f"{r['name']}{' (' + r['number'] + ')' if r.get('number') and not r.get('name_id') else ''}, {roles.get(r['role'], r['role'] or 'no role')}: {said(r) or 'no share'}" for r in rows)


def link_people(obj, rows: list[dict]) -> list[dict]:
    """Give everyone their name in WIPO Connect. Someone new is found by number only, and the number must belong to the name that was typed."""
    held = {}
    for s in obj.shares.all():
        held.setdefault(s.holder.lower(), set()).add(s.name_id)
    out = []
    for r in rows:
        r = dict(r)
        same = held.get(r["name"].lower(), ())
        if not r.get("name_id") and not r.get("number") and len(same) == 1:
            r["name_id"] = next(iter(same))
        if not r.get("name_id"):
            if not r.get("number"):
                raise ws.WipoError(f"{r['name']} is not linked to a name in WIPO Connect. Open the work, choose Change writers and shares, and give their number.")
            n = _find_name(r["number"])
            words = lambda t: {w for w in re.split(r"[^a-z]+", t.lower()) if len(w) > 2}  # noqa: E731
            if not n or not words(n.full_name) & words(r["name"]):
                raise ws.WipoError(f"The number {r['number']} does not belong to {r['name']} in WIPO Connect.")
            r.update(name_id=n.name_id, name=n.full_name)
        out.append(r)
    if len({(r["name_id"], r["role"]) for r in out}) != len(out):
        raise ws.WipoError("Someone is listed twice in the same role.")
    return out


def _find_name(number: str) -> WipoName | None:
    """By name number (133-…-N), IPI name number, or ZAMCOPS member number."""
    raw = number.strip().upper()
    digits = re.sub(r"[\s.-]", "", raw)
    if n := WipoName.objects.filter(main_id__iexact=raw).first():
        return n
    if digits.isdigit() and 9 <= len(digits) <= 11:
        return WipoName.objects.filter(ipi=digits.zfill(11)).order_by("id").first()
    return WipoName.objects.filter(member__member_number__iexact=raw, match=WipoName.Match.CONFIRMED).order_by("id").first()


def keep_shares(obj, rows: list[dict]) -> None:
    """Make the portal's copy of a WIPO Connect work match the shares just written there."""
    names = {n.name_id: n for n in WipoName.objects.filter(name_id__in=[r["name_id"] for r in rows])}
    was = {s.name_id: s for s in obj.shares.all()}
    obj.shares.all().delete()
    new = []
    for r in rows:
        n, s = names.get(r["name_id"]), was.get(r["name_id"])
        for right, pct in r["shares"].items():
            if Decimal(pct) or s:
                new.append(WipoShare(work=obj, name_id=r["name_id"], party_id=n.party_id if n else s.party_id if s else None, holder=r["name"][:255], name_number=(n.main_id if n else s.name_number if s else "")[:40],
                                     role=r["role"], is_publisher=bool(s and s.is_publisher), right_type=right, share=Decimal(pct)))
    WipoShare.objects.bulk_create(new)


def _find_member(number: str) -> Party:
    m = Member.objects.filter(member_number__iexact=number, status=Member.Status.ACTIVE).first()
    if not m:
        raise ws.WipoError(f"No active ZAMCOPS member has the number {number}.")
    return svc.party_for_member(m)


def clean_rows(kind: str, obj, sent) -> list[dict]:
    """Check the writers and shares someone typed: known roles, nobody twice, and shares that add up for every right."""
    if not isinstance(sent, list) or not 1 <= len(sent) <= 40 or not all(isinstance(r, dict) for r in sent):
        raise ws.WipoError("Add between 1 and 40 people.")
    rights, now = share_rows(kind, obj)
    roles, known = (SONG_ROLES if kind == "SONG" else WIPO_ROLES), {r.get("party"): r for r in now}
    had = {r["role"] for r in now}
    out, seen, totals = [], set(), dict.fromkeys(rights, Decimal(0))
    for r in sent:
        row = {"name": " ".join(str(r.get("name") or "").split())[:200], "role": str(r.get("role") or ""), "shares": {}}
        if kind == "SONG" and r.get("party"):
            if r["party"] not in known:
                raise ws.WipoError("Open the work again. Its writers have changed.")
            row.update(party=r["party"], name=known[r["party"]]["name"])
        elif kind == "SONG" and (number := str(r.get("number") or "").strip()):
            row.update(number=number.upper(), name=_find_member(number).name)
        elif kind == "WORK" and r.get("name_id"):
            who = next((x for x in now if x["name_id"] == r["name_id"]), None)
            if not who:
                raise ws.WipoError("Open the work again. Its writers have changed.")
            row.update(name_id=r["name_id"], name=who["name"])
        elif kind == "WORK" and (number := str(r.get("number") or "").strip()):
            row["number"] = number.upper()[:40]
        if len(row["name"]) < 3:
            raise ws.WipoError("Write each person’s full name.")
        if row["role"] not in roles and row["role"] not in had:
            raise ws.WipoError(f"Choose what {row['name']} did on the work.")
        key = (row.get("name_id") or row["name"].lower(), "" if kind == "SONG" else row["role"])
        if key in seen:
            raise ws.WipoError(f"{row['name']} is listed twice.")
        seen.add(key)
        given = r.get("shares") if isinstance(r.get("shares"), dict) else {}
        for right in rights:
            raw = str(given.get(right) or "0").strip().rstrip("%")
            try:
                v = Decimal(raw)
            except InvalidOperation:
                raise ws.WipoError(f"Write {row['name']}’s share as a number, e.g. 50.") from None
            if not v.is_finite() or not 0 <= v <= 100 or (kind == "SONG" and v == 0):
                raise ws.WipoError(f"{row['name']}’s share must be between 0 and 100.")
            v = v.quantize(Decimal("0.01"))
            row["shares"][right] = str(v)
            totals[right] += v
        out.append(row)
    want = _to_share(obj) if kind == "SONG" else Decimal(100)
    for right, t in totals.items():
        if abs(t - want) > (0 if kind == "SONG" else Decimal("0.05")):
            raise ws.WipoError(f"The {'' if right == 'Share' else right + ' '}shares add up to {t}%. They must add up to {want}%.")
    return out


def _clean(kind: str, obj, field: str, value):
    """(what to show, what to keep) for one field."""
    if field == "shares":
        rows = clean_rows(kind, obj, value)
        return shares_text(kind, rows), rows
    if field == "other_titles":
        titles = value if isinstance(value, list) else str(value or "").split("\n")
        return "; ".join(t[:250] for t in dict.fromkeys(" ".join(str(x).split()) for x in titles) if t), None
    return " ".join(str(value or "").split())[:1000 if field == "other" else 250], None


@transaction.atomic
def ask(user, kind: str, obj, changes: dict, reason: str = "", request=None) -> list[WipoCorrection]:
    """The owner asks for one or more details of their work to be corrected. Asking again about the same detail replaces the earlier request."""
    fields = ws.fields_of(kind)
    if not isinstance(changes, dict) or not changes or not set(changes) <= set(fields) - {"status", "role"}:
        raise ws.WipoError("Change something first.")
    out = []
    for f, value in changes.items():
        text, data = _clean(kind, obj, f, value)
        if f == "title" and not text:
            raise ws.WipoError("A work needs a title.")
        if text == ws.current_value(kind, obj, f):
            continue
        ws.target(kind, obj).filter(raised_by=user, field=f, status=WipoCorrection.Status.OPEN).delete()
        out.append(ws.raise_correction(user, kind, obj, f, text or "(none)", str(reason or "").strip()[:1000] or "Asked by the member", request, data=data))
    if not out:
        raise ws.WipoError("Nothing is different from what ZAMCOPS already has.")
    return out


# ------------------------------------------------------------------ songs registered in the portal: the portal is where they live, so it changes them itself
def _party_of(row: dict) -> Party:
    if row.get("party"):
        return Party.objects.get(pk=row["party"])
    return _find_member(row["number"]) if row.get("number") else svc.nonmember_party(row["name"])


def _set_shares(w: Work, rows: list[dict], officer) -> None:
    if case := w.disputes.filter(status__in=["OPEN", "UNDER_REVIEW"]).first():
        raise ws.WipoError(f"Dispute {case.reference} is still open. Decide it before changing the shares.")
    rows = clean_rows("SONG", w, rows)
    claims = _own_claims(w)
    places = {(c.rights_category, c.territory) for c in claims}
    if len(places) > 1:
        raise ws.WipoError("This song has different shares for different rights or countries. Change it with a transfer.")
    where = dict(zip(("rights_category", "territory"), places.pop(), strict=True)) if places else {}
    want = {}
    for r in rows:
        p = _party_of(r)
        if p.pk in want:
            raise ws.WipoError(f"{p.name} is listed twice.")
        want[p.pk] = (p, r["role"], Decimal(r["shares"]["Share"]))
    now, kept = timezone.now(), set()
    for c in claims:
        if c.holder_id in want and c.percentage == want[c.holder_id][2]:
            kept.add(c.holder_id)
        else:  # the old share stays on record; it only stops counting
            c.superseded_at = now
            c.save(update_fields=["superseded_at"])
    w.contributions.exclude(party__in=want).delete()
    for pk, (party, role, pct) in want.items():
        if pk not in kept:
            RightsClaim.objects.create(work=w, kind=OWNERSHIP, holder=party, percentage=pct, source=RightsClaim.Source.STAFF, created_by=officer, approved_by=officer,
                                       approved_at=now, verification=RightsClaim.Verification.VERIFIED, note="Corrected after approval", **where)
        mine = list(w.contributions.filter(party=party).order_by("id"))
        if [c.role for c in mine] != [role]:
            for c in mine[1:]:
                c.delete()
            if mine:
                Contribution.objects.filter(pk=mine[0].pk).update(role=role)
            else:
                Contribution.objects.create(work=w, party=party, role=role)
    svc.reconcile(w)


def change_song(w: Work, field: str, text: str, data, officer) -> None:
    """Make one change to an approved song and tell the members on it when their share may have moved."""
    if w.status not in (Work.Status.APPROVED, Work.Status.IMPORTED):
        raise ws.WipoError("Only an approved song is changed here. Send this one back to the member instead.")
    if field == "title":
        if not text:
            raise ws.WipoError("A work needs a title.")
        w.title = text[:250]
        w.save(update_fields=["title", "title_key"])
        svc.flag_duplicates(w)
    elif field == "language":
        w.language = "" if text == "(none)" else text[:60]
        w.save(update_fields=["language"])
    elif field == "other_titles":
        w.alt_titles.all().delete()
        AlternativeTitle.objects.bulk_create(AlternativeTitle(work=w, title=t) for t in text.split("; ") if t and t != "(none)")
    elif field == "shares":
        before = {c.party.member for c in w.contributions.select_related("party__member__user") if c.party.member_id}
        _set_shares(w, data, officer)
        after = {c.party.member for c in w.contributions.select_related("party__member__user") if c.party.member_id}
        for m in before | after:
            ws._notify(m, "The shares on a song were changed", f"“{w.title}” ({w.reference}) now says: {ws.current_value('SONG', w, 'shares')}. If this is not right, tell ZAMCOPS.",
                       f"/works/{w.pk}" if m.pk == w.submitted_by_id else "")
    else:
        raise ws.WipoError("This cannot be changed for you. Correct what is wrong, then mark it done.")


@transaction.atomic
def edit_song(officer, w: Work, field: str, value, reason: str = "", request=None) -> WipoCorrection:
    """An officer changes an approved song. Made at once, and kept on record."""
    if field not in ws.SONG_FIELDS or field == "other":
        raise ws.WipoError("Choose what to change.")
    w = Work.objects.select_for_update().get(pk=w.pk)
    text, data = _clean("SONG", w, field, value)
    cur = ws.current_value("SONG", w, field)
    if text == cur:
        raise ws.WipoError("Nothing is different from what is there now.")
    change_song(w, field, text, data, officer)
    c = WipoCorrection.objects.create(kind="SONG", song=w, field=field, current_value=cur, proposed_value=text or "(none)", data=data, reason=str(reason or "").strip()[:1000], raised_by=officer,
                                      status=WipoCorrection.Status.DONE, closed_by=officer, closed_at=timezone.now(), written=True)
    audit.log(officer, "work.edit", w, f"Changed {ws.SONG_FIELDS[field].lower()}: {cur!r} → {text!r}", request, correction_id=c.id)
    return c

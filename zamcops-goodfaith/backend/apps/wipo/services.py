"""What officers and members do with the WIPO Connect copy: confirm who is who, mark statement lines received, claim unpaid ones, and decide claims."""
from django.db import transaction
from django.utils import timezone

from apps.memberships.models import Member
from apps.zcore.models import Notification
from apps.royalties.models import RoyaltyEntry
from apps.zcore import audit

from .models import StatementClaim, StatementLine, WipoName


class WipoError(Exception):
    pass


def _notify(member, title, body, url=""):
    if member and getattr(member, "user_id", None):
        Notification.objects.create(user=member.user, title=title, body=body, url=url)


# ------------------------------------------------------------------ matching
@transaction.atomic
def confirm(name: WipoName, actor, member: Member | None = None, request=None) -> int:
    """Link a WIPO Connect party to a member. Every name of the same party follows, since statement lines can point at any of them."""
    member = member or name.member
    if member is None:
        raise WipoError("Choose the member this name belongs to.")
    other = WipoName.objects.filter(party_id=name.party_id, match=WipoName.Match.CONFIRMED).exclude(member=member).first()
    if other:
        raise WipoError(f"This WIPO Connect party is already linked to another member ({other.member}). Unlink it first.")
    now = timezone.now()
    n = WipoName.objects.filter(party_id=name.party_id).update(member=member, match=WipoName.Match.CONFIRMED, matched_by=actor, matched_at=now)
    audit.log(actor, "wipo.match.confirm", member, f"Linked WIPO Connect party {name.party_id} ({name.full_name}) to {member.legal_name}", request, party_id=name.party_id)
    if StatementLine.objects.filter(wipo_name__party_id=name.party_id).exists():
        _notify(member, "Your past statements are ready", "ZAMCOPS linked your WIPO Connect record. See each past distribution, tick what you received and claim what you did not.", "/statements")
    return n


@transaction.atomic
def reject(name: WipoName, actor, request=None) -> int:
    if name.match == WipoName.Match.CONFIRMED and StatementClaim.objects.filter(line__wipo_name__party_id=name.party_id).exists():
        raise WipoError("A member has already claimed lines on this record. Decide those claims before unlinking.")
    n = WipoName.objects.filter(party_id=name.party_id).update(member=None, match=WipoName.Match.REJECTED, matched_by=actor, matched_at=timezone.now())
    audit.log(actor, "wipo.match.reject", None, f"WIPO Connect party {name.party_id} ({name.full_name}) is not linked to a member", request, party_id=name.party_id)
    return n


# ------------------------------------------------------------------ member side
def member_lines(member: Member):
    return StatementLine.objects.filter(wipo_name__member=member, wipo_name__match=WipoName.Match.CONFIRMED).select_related("distribution", "wipo_name")


def _own_line(member: Member, pk) -> StatementLine:
    line = member_lines(member).filter(pk=pk).first()
    if not line:
        raise WipoError("That statement line is not yours.")
    return line


@transaction.atomic
def mark_received(member: Member, pk, received: bool = True) -> StatementLine:
    line = _own_line(member, pk)
    if line.state == StatementLine.State.CLAIMED:
        raise WipoError("You have a claim on this line. Finance will answer it.")
    line.state = StatementLine.State.RECEIVED if received else StatementLine.State.OPEN
    line.answered_at = timezone.now() if received else None
    line.save(update_fields=["state", "answered_at"])
    return line


@transaction.atomic
def mark_distribution_received(member: Member, distribution_id) -> int:
    return member_lines(member).filter(distribution_id=distribution_id, state=StatementLine.State.OPEN).update(state=StatementLine.State.RECEIVED, answered_at=timezone.now())


@transaction.atomic
def claim(member: Member, pk, note: str = "", request=None) -> StatementClaim:
    line = _own_line(member, pk)
    if line.state == StatementLine.State.CLAIMED:
        raise WipoError("You have already claimed this line.")
    if line.claims.filter(status=StatementClaim.Status.ACCEPTED).exists():
        raise WipoError("This line was already credited to your balance.")
    line.state, line.answered_at = StatementLine.State.CLAIMED, timezone.now()
    line.save(update_fields=["state", "answered_at"])
    c = StatementClaim.objects.create(line=line, member=member, note=(note or "").strip()[:2000])
    audit.log(member.user, "wipo.claim.open", member, f"Claimed K{line.amount} from {line.distribution.code}", request, line=line.id)
    return c


@transaction.atomic
def decide(c: StatementClaim, actor, accept: bool, note: str = "", request=None) -> StatementClaim:
    if c.status != StatementClaim.Status.OPEN:
        raise WipoError("This claim was already decided.")
    note = (note or "").strip()
    if not accept and not note:
        raise WipoError("Say why the claim is declined. The member will see it.")
    line = c.line
    d = line.distribution
    if accept:
        when = d.closed_date or timezone.localdate()
        c.royalty_entry = RoyaltyEntry.objects.create(
            member=c.member, year=when.year, quarter=(when.month - 1) // 3 + 1, amount=line.amount,
            description=f"Unpaid {d.code} {line.work_title or ''}".strip()[:200], batch=f"WIPO-{d.code}"[:40], posted_by=actor)
        c.status = StatementClaim.Status.ACCEPTED
        line.state = StatementLine.State.RECEIVED
    else:
        c.status = StatementClaim.Status.DECLINED
        line.state = StatementLine.State.OPEN
    line.answered_at = timezone.now()
    line.save(update_fields=["state", "answered_at"])
    c.decided_by, c.decided_at, c.decision_note = actor, timezone.now(), note
    c.save()
    audit.log(actor, "wipo.claim.accept" if accept else "wipo.claim.decline", c.member, f"{'Credited' if accept else 'Declined'} K{line.amount} from {d.code}", request, claim=c.id)
    _notify(c.member, "Your statement claim was " + ("credited" if accept else "declined"),
            f"K{line.amount} from {d.label}: " + ("added to your royalty balance. You can ask to be paid in Royalties." if accept else note), "/statements")
    return c


# ------------------------------------------------------------------ corrections to WIPO Connect records
PARTY_FIELDS = {
    "name": "Surname / company name", "first_name": "First name", "ipi": "IPI name number", "ipi_base": "IPI base number",
    "birth_date": "Date of birth", "death_date": "Date of death", "sex": "Sex", "birth_place": "Place of birth",
    "address": "Address", "phone": "Phone", "email": "Email", "affiliation": "Affiliation dates", "other": "Other",
}
WORK_FIELDS = {
    "title": "Title", "other_titles": "Other titles", "iswc": "ISWC", "shares": "Writers, publishers or shares",
    "role": "Role of a rights holder", "status": "Status", "other": "Other",
}


def current_value(kind: str, obj, field: str) -> str:
    from .models import WipoName

    if kind == "PARTY":
        names = list(WipoName.objects.filter(party_id=obj.party_id).order_by("id"))
        main = names[0] if names else None
        return {
            "name": main.name if main else "", "first_name": main.first_name if main else "",
            "ipi": ", ".join(n.ipi for n in names if n.ipi), "ipi_base": obj.ipi_base,
            "birth_date": str(obj.birth_date or ""), "death_date": str(obj.death_date or ""), "sex": obj.sex, "birth_place": obj.birth_place,
            "address": "; ".join(a["text"] for a in obj.addresses),
            "phone": ", ".join(c["value"] for c in obj.contacts if "TEL" in c["type"].upper() or "PHONE" in c["type"].upper() or "CELL" in c["type"].upper()),
            "email": ", ".join(c["value"] for c in obj.contacts if "MAIL" in c["type"].upper()),
            "affiliation": f"{obj.affiliation_start or ''} – {obj.affiliation_end or 'open'}",
        }.get(field, "")
    return {
        "title": obj.title, "other_titles": "; ".join(obj.other_titles), "iswc": obj.iswc, "status": obj.status,
        "shares": "; ".join(f"{s.holder} {s.role} {s.right_type} {s.share}" for s in obj.shares.all()),
    }.get(field, "")


@transaction.atomic
def raise_correction(actor, kind: str, obj, field: str, proposed: str, reason: str = "", request=None):
    from .models import WipoCorrection

    fields = PARTY_FIELDS if kind == "PARTY" else WORK_FIELDS
    if field not in fields:
        raise WipoError("Choose what to correct.")
    proposed = (proposed or "").strip()
    if not proposed:
        raise WipoError("Write the corrected value.")
    if field == "other" and not (reason or "").strip():
        raise WipoError("Say what is wrong.")
    cur = current_value(kind, obj, field)
    if proposed == cur:
        raise WipoError("That is already what WIPO Connect has.")
    c = WipoCorrection.objects.create(kind=kind, party=obj if kind == "PARTY" else None, work=obj if kind == "WORK" else None, field=field,
                                      current_value=cur, proposed_value=proposed, reason=(reason or "").strip(), raised_by=actor)
    audit.log(actor, "wipo.correction.raise", obj, f"Correction to {fields[field]}: {cur!r} → {proposed!r}", request, correction_id=c.id)
    return c


@transaction.atomic
def close_correction(c, actor, done: bool, note: str = "", request=None):
    from .models import WipoCorrection

    if c.status != WipoCorrection.Status.OPEN:
        raise WipoError("This correction is already closed.")
    if not done and not (note or "").strip():
        raise WipoError("Say why the correction is not being made.")
    c.status = WipoCorrection.Status.DONE if done else WipoCorrection.Status.REJECTED
    c.closed_by, c.closed_at, c.close_note = actor, timezone.now(), (note or "").strip()
    c.save()
    audit.log(actor, "wipo.correction." + ("done" if done else "reject"), c.party or c.work, f"Correction {c.id} {c.get_status_display().lower()}", request, correction_id=c.id)
    return c


# ------------------------------------------------------------------ editing: straight into WIPO Connect where possible
def _apply_local(kind: str, obj, field: str, value: str) -> None:
    """Make the portal's copy match what was just written, so the page shows it without waiting for the nightly sync."""
    from datetime import date as _d

    from .models import WipoName

    if kind == "PARTY":
        if field in ("birth_date", "death_date"):
            setattr(obj, field, _d.fromisoformat(value) if value else None)
        elif field in ("sex", "birth_place"):
            setattr(obj, field, value)
        elif field in ("name", "first_name", "ipi"):
            main = WipoName.objects.filter(party_id=obj.party_id).order_by("id").first()
            if main:
                setattr(main, field, value)
                main.save(update_fields=[field])
            if field != "ipi":
                n = WipoName.objects.filter(party_id=obj.party_id).order_by("id").first()
                obj.sort_name = " ".join(x for x in [n.name, n.first_name] if x).strip()[:255] if n else obj.sort_name
        elif field in ("phone", "email"):
            want = "MAIL" if field == "email" else "TEL"
            for c in obj.contacts:
                t = c["type"].upper()
                if (want == "MAIL" and "MAIL" in t) or (want == "TEL" and any(k in t for k in ("TEL", "PHONE", "CELL", "MOB"))):
                    c["value"] = value
                    break
        obj.save()
    else:
        if field == "title":
            obj.title = value[:255]
        elif field == "iswc":
            obj.iswc = value[:15]
            for i in obj.identifiers:
                if i["type"] == "ISWC":
                    i["value"] = value
                    break
        obj.save()


@transaction.atomic
def edit_field(actor, kind: str, obj, field: str, value: str, reason: str = "", request=None):
    """An officer's edit. Written into WIPO Connect at once when the server allows it and the field can be written;
    otherwise kept as an open correction for someone to make in WIPO Connect. Either way it is recorded."""
    from . import writer
    from .models import WipoCorrection

    fields = PARTY_FIELDS if kind == "PARTY" else WORK_FIELDS
    if field not in fields:
        raise WipoError("Choose what to change.")
    value = (value or "").strip()
    cur = current_value(kind, obj, field)
    if value == cur:
        raise WipoError("That is already what WIPO Connect has.")
    if not (writer.enabled() and field in writer.writable(kind)):
        return raise_correction(actor, kind, obj, field, value, reason, request)
    if not value and field not in ("death_date", "birth_place", "sex"):
        raise WipoError("Write the new value.")
    try:
        stored = writer.write(kind, obj, field, cur, value)
    except writer.WriteError as e:
        raise WipoError(str(e)) from e
    _apply_local(kind, obj, field, stored)
    now = timezone.now()
    c = WipoCorrection.objects.create(kind=kind, party=obj if kind == "PARTY" else None, work=obj if kind == "WORK" else None, field=field,
                                      current_value=cur, proposed_value=stored, reason=(reason or "").strip(), raised_by=actor,
                                      status=WipoCorrection.Status.DONE, closed_by=actor, closed_at=now, close_note="Written into WIPO Connect by the portal.", written=True)
    audit.log(actor, "wipo.write", obj, f"Wrote {fields[field]} into WIPO Connect: {cur!r} → {stored!r}", request, correction_id=c.id, field=field)
    return c


@transaction.atomic
def apply_correction(c, actor, request=None):
    """Write an open correction (raised by an officer or a member) into WIPO Connect and close it."""
    from . import writer
    from .models import WipoCorrection

    if c.status != WipoCorrection.Status.OPEN:
        raise WipoError("This correction is already closed.")
    kind, obj = c.kind, (c.party or c.work)
    if not (writer.enabled() and c.field in writer.writable(kind)):
        raise WipoError("This field cannot be written from the portal; make it in WIPO Connect and mark it done.")
    try:
        stored = writer.write(kind, obj, c.field, current_value(kind, obj, c.field), c.proposed_value)
    except writer.WriteError as e:
        raise WipoError(str(e)) from e
    _apply_local(kind, obj, c.field, stored)
    c.status, c.closed_by, c.closed_at, c.written = WipoCorrection.Status.DONE, actor, timezone.now(), True
    c.close_note = "Written into WIPO Connect by the portal."
    c.save()
    audit.log(actor, "wipo.write", obj, f"Applied correction {c.id} into WIPO Connect: {c.current_value!r} → {stored!r}", request, correction_id=c.id)
    return c


# ------------------------------------------------------------------ members connecting their own WIPO Connect record
CODE_LIMIT = 8  # attempts a day per member


def _tokens(s: str) -> set[str]:
    import re
    return {t for t in re.split(r"[^A-Z0-9]+", (s or "").upper()) if len(t) > 1}


def find_party_by_code(code: str):
    """A code a member may hold: IPI name number, name number (133-…-N), main ID (133-…-R), IPI base / IPBN, or WIPOCOS."""
    import re

    from .models import WipoName, WipoParty

    raw = (code or "").strip().upper()
    if len(raw) < 4:
        return None
    digits = re.sub(r"\D", "", raw)
    n = WipoName.objects.filter(main_id__iexact=raw).first()
    if not n and digits and 9 <= len(digits) <= 11 and digits == re.sub(r"[\s.-]", "", raw):
        n = WipoName.objects.filter(ipi=digits.zfill(11)).first()
    if n:
        return WipoParty.objects.filter(party_id=n.party_id).first()
    p = WipoParty.objects.filter(main_id__iexact=raw).first() or WipoParty.objects.filter(ipi_base__iexact=raw).first()
    if p:
        return p
    for p in WipoParty.objects.filter(search_text__contains=raw)[:20]:
        if any(i["value"].upper() == raw for i in p.identifiers):
            return p
    return None


def _looks_like(member, party) -> bool:
    from .models import WipoName

    if member.date_of_birth and party.birth_date and member.date_of_birth == party.birth_date:
        return True
    mine = _tokens(member.legal_name) | _tokens(member.stage_name)
    for n in WipoName.objects.filter(party_id=party.party_id):
        theirs = _tokens(n.full_name)
        if theirs and len(theirs & mine) >= min(2, len(theirs)):
            return True
    return False


def connect_with_code(member, code: str, request=None) -> dict:
    """A member gives a code from WIPO Connect. When their name or date of birth also matches the record, it links at once;
    otherwise it waits for an officer. The member is never shown someone else's record."""
    from django.core.cache import cache

    from .models import WipoName

    key = f"wipo-code:{member.pk}:{timezone.now():%Y%m%d}"
    tries = cache.get(key, 0)
    if tries >= CODE_LIMIT:
        raise WipoError("Too many tries today. Try again tomorrow, or ask ZAMCOPS to link your record.")
    cache.set(key, tries + 1, 60 * 60 * 26)
    if WipoName.objects.filter(member=member, match=WipoName.Match.CONFIRMED).exists():
        raise WipoError("Your account is already linked to your WIPO Connect record.")
    party = find_party_by_code(code)
    if not party:
        raise WipoError("No ZAMCOPS rights owner has that code. Check it against your ZAMCOPS letter or IPI card.")
    taken = WipoName.objects.filter(party_id=party.party_id, match=WipoName.Match.CONFIRMED).exclude(member=member).exists()
    if taken:
        raise WipoError("That record is already linked to another account. Contact ZAMCOPS if it is yours.")
    if _looks_like(member, party):
        with transaction.atomic():
            WipoName.objects.filter(party_id=party.party_id).update(member=member, match=WipoName.Match.CONFIRMED, matched_by=member.user,
                                                                   matched_at=timezone.now(), match_note=f"Member gave code {code.strip()[:40]}; name or date of birth matches")
            audit.log(member.user, "wipo.match.member_code", member, f"{member.legal_name} linked WIPO Connect party {party.party_id} with a code", request, party_id=party.party_id)
        return {"status": "linked"}
    WipoName.objects.filter(party_id=party.party_id).exclude(match=WipoName.Match.CONFIRMED).update(
        member=member, match=WipoName.Match.SUGGESTED, match_note=f"Member gave code {code.strip()[:40]}; officer to confirm")
    audit.log(member.user, "wipo.match.member_code_pending", member, f"{member.legal_name} asked to link WIPO Connect party {party.party_id}", request, party_id=party.party_id)
    return {"status": "pending"}

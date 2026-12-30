"""What officers and members do with the WIPO Connect copy: confirm who is who, mark statement lines received, claim unpaid ones, and decide claims."""
from django.db import transaction
from django.db.models import Q, Sum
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
    copy_ipi(member, name.party_id)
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

SONG_FIELDS = {"title": "Title", "other_titles": "Other titles", "language": "Language", "shares": "Writers and shares", "other": "Other"}


def fields_of(kind: str) -> dict:
    return {"PARTY": PARTY_FIELDS, "WORK": WORK_FIELDS, "SONG": SONG_FIELDS}[kind]


def target(kind: str, obj):
    """Every correction to this record."""
    from .models import WipoCorrection

    return WipoCorrection.objects.filter(**{{"PARTY": "party", "WORK": "work", "SONG": "song"}[kind]: obj})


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
    if field == "shares":
        from .changes import share_rows, shares_text

        return shares_text(kind, share_rows(kind, obj)[1])
    if kind == "SONG":
        return {"title": obj.title, "language": obj.language, "other_titles": "; ".join(t.title for t in obj.alt_titles.order_by("id"))}.get(field, "")
    return {"title": obj.title, "other_titles": "; ".join(obj.other_titles), "iswc": obj.iswc, "status": obj.status}.get(field, "")


@transaction.atomic
def raise_correction(actor, kind: str, obj, field: str, proposed: str, reason: str = "", request=None, data=None):
    from .models import WipoCorrection

    fields = fields_of(kind)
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
    c = WipoCorrection.objects.create(kind=kind, party=obj if kind == "PARTY" else None, work=obj if kind == "WORK" else None, song=obj if kind == "SONG" else None,
                                      field=field, current_value=cur, proposed_value=proposed, data=data, reason=(reason or "").strip(), raised_by=actor)
    audit.log(actor, "wipo.correction.raise", obj, f"Correction to {fields[field]}: {cur!r} → {proposed!r}", request, correction_id=c.id)
    return c



def _answer(c) -> None:
    """Tell the member who asked how it ended, in the portal and by email."""
    m = getattr(c.raised_by, "member", None) if c.raised_by_id and not c.raised_by.is_staff else None
    if not m:
        return
    what = f"{fields_of(c.kind)[c.field].lower()} of “{(c.work or c.song).title}”" if c.kind != "PARTY" else f"{fields_of(c.kind)[c.field].lower()} on your ZAMCOPS record"
    made = c.status == c.Status.DONE
    title = "Your change was made" if made else "Your change was not made"
    body = f"You asked ZAMCOPS to correct the {what}. " + ("It has been corrected." if made else f"It was not changed. Reason: {c.close_note}")
    url = f"/wipo/works/{c.work_id}" if c.work_id else f"/works/{c.song_id}" if c.song_id else "/wipo"
    _notify(m, title, body, url)
    from apps.repertoire.tasks import email_member

    transaction.on_commit(lambda: email_member.delay(m.pk, title, body, "Open it", url))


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
    audit.log(actor, "wipo.correction." + ("done" if done else "reject"), c.party or c.work or c.song, f"Correction {c.id} {'made' if done else 'not made'}", request, correction_id=c.id)
    _answer(c)
    return c


# ------------------------------------------------------------------ editing: straight into WIPO Connect where possible
def _apply_local(kind: str, obj, field: str, value: str) -> None:
    """Make the portal's copy match what was just written, so the page shows it without waiting for the nightly sync."""
    from datetime import date as _d

    from .models import WipoName

    from . import writer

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
            else:
                obj.contacts = [*obj.contacts, {"type": "EMAIL" if field == "email" else "TEL", "value": value, "name": ""}]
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
        elif field == "other_titles":
            obj.other_titles = writer.split_titles(value)
            obj.search_text = " ".join(obj.other_titles + [i["value"] for i in obj.identifiers]).upper()
        obj.save()


def _write(kind: str, obj, field: str, cur: str, value: str, data=None) -> tuple[str, list | None]:
    """Write one change into WIPO Connect and into the portal's copy. Returns what was stored."""
    from . import writer
    from .changes import keep_shares, link_people, shares_text

    try:
        if field == "shares":
            rows = link_people(obj, data or [])
            if shares_text(kind, rows) == cur:
                raise WipoError("That is already what WIPO Connect has.")
            writer.write_shares(obj, rows)
            keep_shares(obj, rows)
            return shares_text(kind, rows), rows
        stored = writer.write(kind, obj, field, cur, value)
    except writer.WriteError as e:
        raise WipoError(str(e)) from e
    _apply_local(kind, obj, field, stored)
    return stored, data


@transaction.atomic
def edit_field(actor, kind: str, obj, field: str, value: str, reason: str = "", request=None):
    """An officer's edit. Written into WIPO Connect at once when the server allows it and the field can be written;
    otherwise kept as an open correction for someone to make in WIPO Connect. Either way it is recorded."""
    from . import writer
    from .models import WipoCorrection

    fields, data = fields_of(kind), None
    if field not in fields:
        raise WipoError("Choose what to change.")
    if kind == "WORK" and field == "shares":
        from .changes import clean_rows, shares_text

        data = clean_rows(kind, obj, value)
        value = shares_text(kind, data)
    value = (value or "").strip()
    cur = current_value(kind, obj, field)
    if value == cur:
        raise WipoError("That is already what WIPO Connect has.")
    if not (writer.enabled() and field in writer.writable(kind)):
        return raise_correction(actor, kind, obj, field, value, reason, request, data)
    if not value and field not in ("death_date", "birth_place", "sex", "other_titles"):
        raise WipoError("Write the new value.")
    stored, data = _write(kind, obj, field, cur, value, data)
    now = timezone.now()
    c = WipoCorrection.objects.create(kind=kind, party=obj if kind == "PARTY" else None, work=obj if kind == "WORK" else None, field=field,
                                      current_value=cur, proposed_value=stored or "(none)", data=data, reason=(reason or "").strip(), raised_by=actor,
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
    kind, obj = c.kind, (c.party or c.work or c.song)
    if kind == "SONG":
        from .changes import change_song

        change_song(obj, c.field, c.proposed_value, c.data, actor)
        c.status, c.closed_by, c.closed_at, c.written = WipoCorrection.Status.DONE, actor, timezone.now(), True
        c.save()
        audit.log(actor, "work.edit", obj, f"Made the change the member asked for ({c.id}): {c.current_value!r} → {c.proposed_value!r}", request, correction_id=c.id)
        _answer(c)
        return c
    if not (writer.enabled() and c.field in writer.writable(kind)):
        raise WipoError("This field cannot be written from the portal; make it in WIPO Connect and mark it done.")
    cur = current_value(kind, obj, c.field)
    if c.field in ("shares", "other_titles") and cur != c.current_value:
        raise WipoError("This work has changed since this was asked for. Open the work and check it before changing it.")
    if c.field == "shares" and not c.data:
        raise WipoError("This was written as text only. Open the work and use Change writers and shares.")
    stored, data = _write(kind, obj, c.field, cur, c.proposed_value, c.data)
    if c.field == "shares":
        c.data, c.proposed_value = data, stored
    c.status, c.closed_by, c.closed_at, c.written = WipoCorrection.Status.DONE, actor, timezone.now(), True
    c.close_note = "Written into WIPO Connect by the portal."
    c.save()
    audit.log(actor, "wipo.write", obj, f"Applied correction {c.id} into WIPO Connect: {c.current_value!r} → {stored!r}", request, correction_id=c.id)
    _answer(c)
    return c


# ------------------------------------------------------------------ members connecting their own WIPO Connect record
CODE_LIMIT = 8  # attempts a day per member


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


def connect_with_code(member, code: str, request=None) -> dict:
    """A signed-in member (for example one who registered as new by mistake) asks to link their WIPO Connect record.
    A one-time code goes to the email WIPO Connect holds for that record, so knowing someone's number is not enough.
    With no email on the record, an officer decides. The member is never shown someone else's record."""
    import secrets

    from django.contrib.auth.hashers import make_password
    from django.core.cache import cache
    from apps.zcore.mail_design import send_notice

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
    if WipoName.objects.filter(party_id=party.party_id, match=WipoName.Match.CONFIRMED).exclude(member=member).exists():
        raise WipoError("That record is already linked to another account. Contact ZAMCOPS if it is yours.")
    emails = _emails(party)
    if emails:
        otp = f"{secrets.randbelow(10**6):06d}"
        cache.set(f"wipo-link:{member.pk}", {"hash": make_password(otp), "party_id": party.party_id, "code": code.strip()[:40], "tries": 0}, OTP_MINUTES * 60)
        send_notice(emails[0], "Your ZAMCOPS portal code", "Link your WIPO Connect record", "Enter this code in the portal to link your record to your account.",
                    f"It works for {OTP_MINUTES} minutes. If you did not ask for it, ignore this email: nobody can link your record without this code.", code=otp)
        return {"status": "code_sent", "to": _mask(emails[0])}
    WipoName.objects.filter(party_id=party.party_id).exclude(match=WipoName.Match.CONFIRMED).update(
        member=member, match=WipoName.Match.SUGGESTED, match_note=f"Member gave code {code.strip()[:40]}; no email in WIPO Connect, officer to confirm")
    audit.log(member.user, "wipo.match.member_code_pending", member, f"{member.legal_name} asked to link WIPO Connect party {party.party_id}", request, party_id=party.party_id)
    return {"status": "pending"}


def confirm_link_code(member, otp: str, request=None) -> dict:
    """The code from the email: links the record to this account, copies the IPI and marks the member as an existing ZAMCOPS member."""
    from django.contrib.auth.hashers import check_password
    from django.core.cache import cache

    from .models import WipoName

    k = f"wipo-link:{member.pk}"
    st = cache.get(k)
    if not st:
        raise WipoError("That code has expired. Enter your number again for a new one.")
    if st["tries"] >= OTP_TRIES:
        cache.delete(k)
        raise WipoError("Too many wrong codes. Enter your number again for a new one.")
    if not check_password((otp or "").strip(), st["hash"]):
        st["tries"] += 1
        cache.set(k, st, OTP_MINUTES * 60)
        raise WipoError("That code is not right. Check the email and try again.")
    pid = st["party_id"]
    with transaction.atomic():
        if WipoName.objects.filter(party_id=pid, match=WipoName.Match.CONFIRMED).exclude(member=member).exists():
            raise WipoError("That record is already linked to another account. Contact ZAMCOPS if it is yours.")
        WipoName.objects.filter(party_id=pid).update(member=member, match=WipoName.Match.CONFIRMED, matched_by=member.user, matched_at=timezone.now(),
                                                    match_note=f"Member gave {st['code']} and the code sent to the email in WIPO Connect")
        copy_ipi(member, pid)
        if not member.existing_member:
            type(member).objects.filter(pk=member.pk).update(existing_member=True)
        audit.log(member.user, "wipo.match.member_code", member, f"{member.legal_name} linked WIPO Connect party {pid} with an emailed code", request, party_id=pid)
    cache.delete(k)
    return {"status": "linked"}


# ------------------------------------------------------------------ what is wrong with a work
def work_problems(works) -> dict[int, list[str]]:
    """Works with something to put right, in plain words. A missing ISWC is not one: ZAMCOPS asks for those in turn."""
    from .models import WipoShare

    out: dict[int, list[str]] = {}
    for pk, title, status in works.values_list("id", "title", "status"):
        if not title.strip():
            out.setdefault(pk, []).append("No title is recorded.")
        if status and status.upper() != "VALID":
            out.setdefault(pk, []).append(f"Its status in the ZAMCOPS records is “{status.replace('_', ' ').capitalize()}”, not Valid.")
    totals: dict[int, list] = {}
    ids = works.values("id")
    for pk, right, total in WipoShare.objects.filter(work__in=ids).order_by().values_list("work_id", "right_type").annotate(t=Sum("share")):
        totals.setdefault(pk, []).append((right, total))
    for pk, rows in totals.items():
        known = [(r, t) for r, t in rows if t is not None]
        if not known:
            out.setdefault(pk, []).append("Nobody’s share is recorded.")
        for t in sorted({f"{t:.2f}".rstrip("0").rstrip(".") for _, t in known if abs(t - 100) > 1}):
            out.setdefault(pk, []).append(f"The shares add up to {t}%. They should add up to 100%.")
    return out


def works_of(member_ids) -> dict[int, int]:
    """How many works each member has in WIPO Connect, through the records linked to them."""
    from .models import WipoShare

    member_of = dict(WipoName.objects.filter(member__in=member_ids, match=WipoName.Match.CONFIRMED).values_list("party_id", "member_id"))
    works: dict[int, set] = {}
    for party, work in WipoShare.objects.filter(party_id__in=member_of).order_by().values_list("party_id", "work_id").distinct():
        works.setdefault(member_of[party], set()).add(work)
    return {m: len(w) for m, w in works.items()}


def _impossible(day, born) -> bool:
    return day > timezone.localdate() or bool(born and day <= born)


def joined_wrong(member):
    """The registration date WIPO Connect holds for this member when it cannot be right, so an officer can have it corrected."""
    from .models import WipoParty

    parties = WipoName.objects.filter(member=member, match=WipoName.Match.CONFIRMED).values("party_id")
    rows = WipoParty.objects.filter(party_id__in=parties).exclude(affiliation_start=None).values_list("affiliation_start", "birth_date")
    return next((day for day, born in rows if _impossible(day, born)), None)


def joined_on(members) -> dict:
    """The day each member registered with ZAMCOPS: the start of their affiliation in WIPO Connect. Someone who joined through the portal, the day
    they were given membership. Members ZAMCOPS already had, with no date in WIPO Connect, are left out: their portal date is only when they opened it.
    A date that cannot be right (still to come, or not after they were born) is left out too; see joined_wrong."""
    from .models import WipoParty

    members = list(members)
    member_of = dict(WipoName.objects.filter(member__in=[m.pk for m in members], match=WipoName.Match.CONFIRMED).values_list("party_id", "member_id"))
    out = {}
    for party, day, born in WipoParty.objects.filter(party_id__in=member_of).exclude(affiliation_start=None).values_list("party_id", "affiliation_start", "birth_date"):
        m = member_of[party]
        if _impossible(day, born):
            continue
        out[m] = min(day, out.get(m, day))
    for m in members:
        if m.registered_on and not m.existing_member:
            out[m.pk] = min(m.registered_on, out.get(m.pk, m.registered_on))
    return out


# ------------------------------------------------------------------ IPI on the member
def copy_ipi(member, party_id: int) -> None:
    """Once a member is linked to WIPO Connect, the portal holds their IPI name number too (the main name's first)."""
    from apps.repertoire.people import adopt

    from .models import WipoName

    adopt(member, party_id)
    if member.ipi_number:
        return
    names = sorted(WipoName.objects.filter(party_id=party_id).exclude(ipi=""), key=lambda n: (n.name_type != "PA", n.name_id))
    if names:
        type(member).objects.filter(pk=member.pk).update(ipi_number=names[0].ipi[:11])
        member.ipi_number = names[0].ipi[:11]


# ------------------------------------------------------------------ opening an account with an IPI number or WIPO ID
OTP_MINUTES = 15
OTP_TRIES = 5


def _emails(party) -> list[str]:
    """Usable addresses only: one contact can hold two, or something that is not an address at all."""
    import re

    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email

    out = []
    for c in party.contacts or []:
        for v in re.findall(r"[^\s,;/<>()]+@[^\s,;/<>()]+", (c.get("value") or "").lower()):
            try:
                validate_email(v)
            except ValidationError:
                continue
            if v not in out:
                out.append(v)
    return out


def _mask(email: str) -> str:
    user, _, host = email.partition("@")
    name, _, tld = host.rpartition(".")
    return f"{user[:1]}{'*' * max(len(user) - 1, 2)}@{name[:1]}{'*' * max(len(name) - 1, 2)}.{tld}"


def _otp_key(party_id: int) -> str:
    return f"wipo-open:{party_id}"


def start_open_account(code: str, ip: str = "") -> dict:
    """Step 1: an existing ZAMCOPS member gives their IPI number or WIPO ID. A one-time code goes to the email WIPO Connect holds for them.
    Nothing about the record is shown, only a masked address, so a number on its own opens nothing."""
    import secrets

    from django.contrib.auth.hashers import make_password
    from django.core.cache import cache
    from apps.zcore.mail_design import send_notice

    from apps.zcore.ratelimit import hit

    from .models import WipoName

    if not hit(f"wipo-open-ip:{ip}", 60, 3600):
        raise WipoError("Too many tries. Try again in an hour.")
    party = find_party_by_code(code)
    if not party:
        raise WipoError("No ZAMCOPS member has that number. Check your IPI number or WIPO ID against your ZAMCOPS letter or IPI card.")
    linked = WipoName.objects.filter(party_id=party.party_id, match=WipoName.Match.CONFIRMED, member__isnull=False).select_related("member__user").first()
    if linked and linked.member.user.has_usable_password():
        raise WipoError("This member already has a portal account. Sign in, or use Forgot password.")
    emails = _emails(party)
    if not emails:
        return {"method": "office"}
    if not hit(f"wipo-open-party:{party.party_id}", 3, 3600):
        raise WipoError("A code was sent a short while ago. Check your email, or try again in an hour.")
    otp = f"{secrets.randbelow(10**6):06d}"
    cache.set(_otp_key(party.party_id), {"hash": make_password(otp), "email": emails[0], "tries": 0}, OTP_MINUTES * 60)
    send_notice(emails[0], "Your ZAMCOPS portal code", "Open your member account", "Enter this code in the portal to open your account.",
                f"It works for {OTP_MINUTES} minutes. If you did not ask for it, ignore this email: nobody can open your account without this code.", code=otp)
    return {"method": "email", "to": _mask(emails[0])}


def finish_open_account(code: str, otp: str, password: str, request=None):
    """Step 2: the code from the email and a new password. Opens (or takes over) the member's account and links it to the record."""
    from django.contrib.auth import get_user_model
    from django.contrib.auth.hashers import check_password
    from django.contrib.auth.password_validation import validate_password
    from django.core.cache import cache
    from django.core.exceptions import ValidationError

    from apps.accounts.models import Role
    from apps.memberships import services as ms
    from apps.memberships.models import Category
    from apps.memberships.normalize import normalize_phone

    from .models import WipoName

    party = find_party_by_code(code)
    st = cache.get(_otp_key(party.party_id)) if party else None
    if not st:
        raise WipoError("That code has expired. Ask for a new one.")
    if st["tries"] >= OTP_TRIES:
        cache.delete(_otp_key(party.party_id))
        raise WipoError("Too many wrong codes. Ask for a new one.")
    if not check_password((otp or "").strip(), st["hash"]):
        st["tries"] += 1
        cache.set(_otp_key(party.party_id), st, OTP_MINUTES * 60)
        raise WipoError("That code is not right. Check the email and try again.")
    email = st["email"]
    names = list(WipoName.objects.filter(party_id=party.party_id).order_by("name_id"))
    main = next((n for n in names if n.name_type == "PA"), names[0] if names else None)
    User = get_user_model()
    with transaction.atomic():
        linked = next((n.member for n in names if n.match == WipoName.Match.CONFIRMED and n.member_id), None)
        m = linked or Member.objects.select_related("user").filter(email__iexact=email).first()
        if m and m.user.has_usable_password():
            raise WipoError("An account already uses this email. Sign in, or use Forgot password.")
        if m is None:
            if User.objects.filter(email__iexact=email).exists():
                raise WipoError("This email belongs to a staff account. Contact ZAMCOPS.")
            phone = next((c["value"] for c in party.contacts or [] if "@" not in (c.get("value") or "")), "")
            if Member.objects.filter(phone_normalized=normalize_phone(phone)).exclude(phone_normalized="").exists():
                phone = ""  # a number shared with another member must not stop them opening the account
            user = User(username=email, email=email, role=Role.MEMBER)
            user.set_unusable_password()
            user.save()
            m = Member.objects.create(user=user, category=Category.PUBLISHER if party.party_type == "L" else Category.COMPOSER,
                                      status=Member.Status.PENDING_PAYMENT, legal_name=(main.full_name if main else party.main_id).title()[:200],
                                      email=email, phone=phone[:20], legacy_import=True, existing_member=True,
                                      is_legal_entity=party.party_type == "L", date_of_birth=party.birth_date)
            from apps.repertoire import services as rsvc

            rsvc.party_for_member(m)
        if m.user.email.lower() != email and not User.objects.filter(Q(username__iexact=email) | Q(email__iexact=email)).exclude(pk=m.user_id).exists():
            # They proved this address, so it is the one they sign in with and get codes at.
            m.user.username = m.user.email = email
            m.user.save(update_fields=["username", "email"])
            Member.objects.filter(pk=m.pk).update(email=email)
            m.email = email
        try:
            validate_password(password, m.user)
        except ValidationError as e:
            raise WipoError(" ".join(e.messages))
        m.user.set_password(password)
        m.user.save(update_fields=["password"])
        other = WipoName.objects.filter(party_id=party.party_id, match=WipoName.Match.CONFIRMED).exclude(member=m).exists()
        if other:
            raise WipoError("This record is linked to another account. Contact ZAMCOPS.")
        WipoName.objects.filter(party_id=party.party_id).update(member=m, match=WipoName.Match.CONFIRMED, matched_by=m.user, matched_at=timezone.now(),
                                                               match_note=f"Opened the account with {code.strip()[:40]} and a code sent to the email in WIPO Connect")
        copy_ipi(m, party.party_id)
        from .kyc import fill_member

        fill_member(m, party)  # what they wrote on their KYC form, so nobody types it twice
        ms.record_consent(m)
        audit.log(m.user, "wipo.open_account", m, f"{m.legal_name} opened their account from WIPO Connect party {party.party_id}", request, party_id=party.party_id)
    cache.delete(_otp_key(party.party_id))
    return m

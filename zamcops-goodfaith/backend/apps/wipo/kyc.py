"""Members' KYC form responses (the Google Form's Excel export): read them, match each person to a ZAMCOPS rights
owner, and put their newer e-mail, phone and address into the portal and WIPO Connect.

Matching is strict, because a wrong match would hand someone else's account e-mail to a stranger: the date of
birth must equal the owner's, and every word of the surname and first name (or the stage name, whole) must be among
that owner's names. Exactly one owner -> MATCHED and applied; several -> AMBIGUOUS; none -> UNMATCHED. Staff settle
the rest by hand. When one person answered more than once, only the newest answer is used."""
import hashlib
import logging
import re
from datetime import date, datetime

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from apps.zcore import audit

from . import countries, writer
from .models import KycRecord, WipoName, WipoParty

log = logging.getLogger(__name__)

# header (lower-case, trimmed) -> field; the form has "Mobile Number" twice: the member's, then next of kin's.
HEADERS = {
    "timestamp": "submitted_at", "choose one": "kind", "mobile money number": "mobile_money", "title": "title",
    "last name": "last_name", "first name": "first_name", "pseudonym/stage name": "stage_name", "date of birth": "birth_date",
    "nationality": "nationality", "id card(n.r.c/ passport)": "id_number", "postal address": "postal_address",
    "village/town/city": "town", "home address": "home_address", "country": "country", "email address": "email",
    "bank name": "bank_name", "account number": "bank_account", "branch": "bank_branch", "full name": "kin_name",
    "relationship": "kin_relationship",
}


class KycError(Exception):
    pass


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (datetime, date)):
        return v.date().isoformat() if isinstance(v, datetime) else v.isoformat()
    return re.sub(r"\s+", " ", str(v)).strip()


def _phone(v) -> str:
    """The first Zambian mobile number in the box, as +260XXXXXXXXX. Some people wrote two numbers in one box
    ("0962466244 0773962004", or the digits run together): only the first is kept. Anything else is dropped."""
    digits = re.sub(r"\D", "", _text(v))
    if len(digits) == 10 and digits[0] == "0":  # one ten-digit number, landlines included
        return "+260" + digits[1:]
    while digits:
        if digits.startswith("260") and len(digits) >= 12 and digits[3] in "79":
            return "+" + digits[:12]
        if digits.startswith("0") and len(digits) >= 10 and digits[1] in "79":
            return "+260" + digits[1:10]
        if len(digits) >= 9 and digits[0] in "79":
            return "+260" + digits[:9]
        digits = digits[1:] if digits[0] not in "079" or len(digits) < 9 else ""
    return ""


def _date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _text(v)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%m/%d/%Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _email(v) -> str:
    s = _text(v).lower().replace(" ", "")
    try:
        validate_email(s)
    except ValidationError:
        return ""
    return s


def words(s: str) -> set[str]:
    return {w for w in re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split() if len(w) > 1}


def read(fileobj, batch: str = "") -> list[dict]:
    """The rows of the first sheet as dicts of KycRecord fields."""
    import openpyxl

    try:
        wb = openpyxl.load_workbook(fileobj, read_only=True, data_only=True)
    except Exception as e:
        raise KycError("That is not an Excel (.xlsx) file the portal can read.") from e
    ws = wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = [(_text(h).lower()) for h in next(rows, ())]
    if "last name" not in header or "date of birth" not in header:
        raise KycError("The first sheet must be the KYC form responses, with Last Name and Date of birth columns.")
    cols, seen_mobile = {}, 0
    for i, h in enumerate(header):
        if h == "mobile number":
            cols[i] = "mobile" if seen_mobile == 0 else "kin_phone"
            seen_mobile += 1
        elif h.startswith("if member of a group"):
            cols[i] = "group_name"
        elif h in HEADERS:
            cols[i] = HEADERS[h]
    out = []
    for n, r in enumerate(rows, start=2):
        if not r or not any(c not in (None, "") for c in r):
            continue
        d = {"row": n, "batch": batch[:120]}
        for i, f in cols.items():
            v = r[i] if i < len(r) else None
            if f == "submitted_at":
                d[f] = timezone.make_aware(v) if isinstance(v, datetime) and timezone.is_naive(v) else (v if isinstance(v, datetime) else None)
            elif f == "birth_date":
                d[f] = _date(v)
            elif f in ("mobile", "mobile_money", "kin_phone"):
                d[f] = _phone(v)[:40]
            elif f == "email":
                d[f] = _email(v)
            else:
                d[f] = _text(v)[:KycRecord._meta.get_field(f).max_length]
        if not (d.get("last_name") or d.get("first_name")):
            continue
        key = "|".join(str(d.get(k) or "") for k in ("submitted_at", "last_name", "first_name", "birth_date", "email", "mobile"))
        d["fingerprint"] = hashlib.sha256(key.encode()).hexdigest()
        out.append(d)
    return out


def _party_words() -> dict[int, tuple[set, set]]:
    """party_id -> (all name words, whole pseudonyms)."""
    out: dict[int, tuple[set, set]] = {}
    for n in WipoName.objects.only("party_id", "name", "first_name", "name_type"):
        w, pg = out.setdefault(n.party_id, (set(), set()))
        w |= words(n.name) | words(n.first_name)
        if n.name_type == "PG":
            pg.add(" ".join(sorted(words(n.full_name))))
    return out


def match(rec: KycRecord, pw=None, by_dob=None) -> None:
    """Set rec.status/party/candidates by the strict rule in this module's docstring. Does not save."""
    pw = pw if pw is not None else _party_words()
    person = words(rec.last_name) | words(rec.first_name)
    stage = " ".join(sorted(words(rec.stage_name)))
    if by_dob is None:
        qs = WipoParty.objects.filter(birth_date=rec.birth_date) if rec.birth_date else WipoParty.objects.none()
        same_dob = list(qs)
    else:
        same_dob = by_dob.get(rec.birth_date, []) if rec.birth_date else []
    hits = []
    for p in same_dob:
        w, pg = pw.get(p.party_id, (set(), set()))
        if (person and person <= w) or (stage and stage in pg):
            hits.append(p)
    rec.party = None
    if len(hits) == 1:
        rec.status, rec.party, rec.candidates = KycRecord.Status.MATCHED, hits[0], []
        rec.match_note = "Name and date of birth" if person and person <= pw.get(hits[0].party_id, (set(), set()))[0] else "Stage name and date of birth"
        return
    if hits:
        rec.status, rec.match_note = KycRecord.Status.AMBIGUOUS, f"{len(hits)} owners share this name and date of birth"
        rec.candidates = [p.id for p in hits][:8]
        return
    rec.status = KycRecord.Status.UNMATCHED
    rec.match_note = "No date of birth on the form" if not rec.birth_date else "No owner with this name and date of birth"
    # possible owners by name alone, for staff to check
    if person:
        cand = [pid for pid, (w, _pg) in pw.items() if person <= w][:8]
        rec.candidates = list(WipoParty.objects.filter(party_id__in=cand).values_list("id", flat=True))
    else:
        rec.candidates = []


def import_rows(rows: list[dict]) -> dict:
    """Save new responses, keep only each person's newest, and match them. Returns counts."""
    new = 0
    for d in rows:
        _, created = KycRecord.objects.get_or_create(fingerprint=d["fingerprint"], defaults=d)
        new += created
    # one person, several answers: newest wins
    groups: dict[tuple, list[KycRecord]] = {}
    for r in KycRecord.objects.exclude(status__in=[KycRecord.Status.APPLIED, KycRecord.Status.SUCCESSOR]).order_by("-submitted_at", "-id"):
        groups.setdefault((" ".join(sorted(words(r.last_name) | words(r.first_name))), r.birth_date), []).append(r)
    pw = _party_words()
    by_dob: dict = {}
    for p in WipoParty.objects.exclude(birth_date=None):
        by_dob.setdefault(p.birth_date, []).append(p)
    for recs in groups.values():
        for old in recs[1:]:
            if old.status != KycRecord.Status.SUPERSEDED:
                old.status, old.match_note, old.party, old.candidates = KycRecord.Status.SUPERSEDED, "A newer response from this person is used", None, []
                old.save(update_fields=["status", "match_note", "party", "candidates"])
        head = recs[0]
        if head.status in (KycRecord.Status.MATCHED, KycRecord.Status.APPLIED) and head.match_note.startswith("Chosen by"):
            continue
        match(head, pw, by_dob)
        head.save(update_fields=["status", "party", "candidates", "match_note"])
    from .estate_claims import sync_from_kyc

    sync_from_kyc()
    counts = {s: KycRecord.objects.filter(status=s).count() for s in KycRecord.Status.values}
    return {"rows": len(rows), "new": new, "counts": counts}


def _member_for(party: WipoParty):
    n = WipoName.objects.filter(party_id=party.party_id, match=WipoName.Match.CONFIRMED, member__isnull=False).select_related("member__user").order_by("id").first()
    return n.member if n else None


def _id_type(number: str) -> str:
    """An NRC is six digits, two, then one. A passport is letters, then digits. Anything else is left for a person to say."""
    n = re.sub(r"[^A-Za-z0-9]", "", number)
    return "NRC" if re.fullmatch(r"\d{9}", n) else "PASSPORT" if re.fullmatch(r"[A-Za-z]{1,2}\d{6,8}", n) else ""


def _said(v) -> str:
    """What someone wrote, or nothing when they only wrote that there is nothing."""
    v = str(v or "").strip()
    return "" if v.strip(" .-/").lower() in {"", "n/a", "na", "nil", "none"} else v


def form_of(party: WipoParty) -> KycRecord | None:
    """The person's newest KYC form."""
    return KycRecord.objects.filter(party=party, status__in=[KycRecord.Status.APPLIED, KycRecord.Status.MATCHED]).order_by("-submitted_at", "-id").first()


def from_wipo(party: WipoParty) -> dict:
    """A member's details as WIPO Connect holds them, by portal field."""
    def contact(kind):
        return next((c["value"] for c in party.contacts or [] if c.get("value") and writer._is_kind(c.get("type"), kind)), "")

    number = next((i["value"] for i in party.identifiers or [] if re.search("NRC|NATIONAL|PASSPORT", (i.get("type") or "").upper()) and _id_type(i.get("value") or "")), "")
    return {"physical_address": next((_said(a.get("text")) for a in party.addresses or [] if _said(a.get("text"))), ""), "phone": _phone(contact("phone")),
            "email": _said(contact("email")), "date_of_birth": party.birth_date, "nationality": countries.people(party.nationality), "national_id_number": number}


def from_form(rec: KycRecord | None) -> dict:
    """The same details as the person gave them on their KYC form."""
    if not rec:
        return {}
    home = _said(rec.home_address)  # a town alone is not an address, and must not replace a full one
    return {"physical_address": ", ".join(x for x in [home, _said(rec.town)] if x) if home else "", "postal_address": _said(rec.postal_address), "phone": _phone(rec.mobile),
            "email": rec.email, "date_of_birth": rec.birth_date, "nationality": _said(rec.nationality), "stage_name": _said(rec.stage_name), "national_id_number": _said(rec.id_number)}


def _same(f: str, a, b) -> bool:
    if f == "phone":
        return _phone(a) == _phone(b)
    if f == "nationality" and countries.code_of(a) and countries.code_of(b):
        return countries.code_of(a) == countries.code_of(b)
    if f == "national_id_number":
        return re.sub(r"[^A-Za-z0-9]", "", str(a or "")).upper() == re.sub(r"[^A-Za-z0-9]", "", str(b or "")).upper()
    return " ".join(str(a or "").lower().split()) == " ".join(str(b or "").lower().split())


PERSON_ONLY = {"date_of_birth", "nationality", "stage_name", "national_id_number"}
MOVES = {"physical_address", "phone"}  # people move house and change numbers, so their own answer is newer than WIPO Connect's


def fill_member(member, party: WipoParty, rec: KycRecord | None = None) -> list[dict]:
    """Complete a portal record: from the KYC form where the person filled one in, otherwise from WIPO Connect.
    Only blank details are filled, except an address or phone that is still WIPO Connect's, which gives way to the KYC form's. Whatever the member or an
    officer put in stays. A phone or ID number another member already has is left out. Bank details stay with finance."""
    from apps.memberships.models import Member
    from apps.memberships.normalize import identity_hash, normalize_phone

    register, form = from_wipo(party), from_form(rec or form_of(party))
    others = Member.objects.exclude(pk=member.pk)
    changes = []
    for f in ("physical_address", "postal_address", "phone", "date_of_birth", "nationality", "stage_name", "national_id_number"):
        if member.is_publisher and f in PERSON_ONLY:
            continue
        old = getattr(member, f)
        if old and not (f in MOVES and form.get(f) and _same(f, old, register.get(f)) and not _same(f, old, form[f])):
            continue
        for source, v in (("KYC form", form.get(f)), ("WIPO Connect", register.get(f))):
            if not v or (old and source != "KYC form"):
                continue
            if f == "phone" and others.filter(phone_normalized=normalize_phone(v)).exists():
                continue
            if f == "national_id_number":
                kind = member.national_id_type or _id_type(v)
                if not re.search(r"\d{4}", v) or others.filter(identity_hash=identity_hash(kind or "ID", v)).exists():
                    continue
                member.national_id_type = kind
            setattr(member, f, v[:member._meta.get_field(f).max_length] if isinstance(v, str) else v)
            changes.append({"where": "portal", "field": f, "old": str(old or ""), "new": str(v), "source": source})
            break
    if changes:
        member.save()  # the whole record, so the duplicate checks are worked out again
        audit.log(None, "member.fill_details", member, "Completed: " + ", ".join(f"{c['field']} ({c['source']})" for c in changes))
    return changes


COMPARED = [("date_of_birth", "Date of birth"), ("national_id_number", "ID number"), ("phone", "Phone"), ("email", "Email"), ("nationality", "Nationality"),
            ("physical_address", "Address"), ("postal_address", "Postal address")]


def compare(member) -> dict | None:
    """WIPO Connect, the KYC form and the portal side by side, for an officer. None when the member has no WIPO Connect record."""
    name = WipoName.objects.filter(member=member, match=WipoName.Match.CONFIRMED).order_by("id").first()
    party = name and WipoParty.objects.filter(party_id=name.party_id).first()
    if not party:
        return None
    rec = form_of(party)
    register, form = from_wipo(party), from_form(rec)
    rows = []
    for f, label in COMPARED:
        if member.is_publisher and f in PERSON_ONLY:
            continue
        w, k, now = register.get(f), form.get(f), getattr(member, f)
        if w or k or now:
            rows.append({"label": label, "wipo": w or "", "wipo_keeps": f != "national_id_number", "kyc": k or "", "now": now or "", "differ": bool(w and k and not _same(f, w, k) and not (f == "physical_address" and words(k) <= words(w)))})
    return {"rows": rows, "kyc_on": rec.submitted_at if rec else None, "has_kyc": bool(rec), "synced_at": party.synced_at}


def fill_all() -> int:
    """Members who opened their account before their KYC details were carried over."""
    n = 0
    names = WipoName.objects.filter(match=WipoName.Match.CONFIRMED, member__legacy_import=True).select_related("member__user").order_by("member_id", "id")
    seen = set()
    for name in names:
        if name.member_id in seen:
            continue
        seen.add(name.member_id)
        party = WipoParty.objects.filter(party_id=name.party_id).first()
        try:
            with transaction.atomic():
                n += bool(party and fill_member(name.member, party))
        except Exception:  # one odd record must not stop the others
            log.exception("Member %s could not be completed", name.member_id)
    return n


def _portal(rec: KycRecord, member, changes: list) -> None:
    User = get_user_model()
    home = from_form(rec)["physical_address"]
    want = {"email": rec.email, "phone": rec.mobile, "physical_address": home, "postal_address": rec.postal_address}
    fields = []
    for f, v in want.items():
        if v and (getattr(member, f) or "").strip().lower() != v.lower():
            changes.append({"where": "portal", "field": f, "old": getattr(member, f) or "", "new": v})
            setattr(member, f, v[:20] if f == "phone" else v)
            fields.append(f)
    if "phone" in fields and hasattr(member, "phone_normalized"):
        from apps.memberships.normalize import normalize_phone

        member.phone_normalized = normalize_phone(member.phone)
        fields.append("phone_normalized")
    if fields:
        member.save(update_fields=fields)
    changes += fill_member(member, rec.party, rec)
    u = member.user
    # the sign-in e-mail moves too, unless the member already signs in (then they change it themselves)
    taken = User.objects.filter(email__iexact=rec.email).exclude(pk=u.pk).exists() or User.objects.filter(username__iexact=rec.email).exclude(pk=u.pk).exists()
    if rec.email and u.email.lower() != rec.email and not u.has_usable_password() and not taken:
        changes.append({"where": "portal", "field": "sign-in email", "old": u.email, "new": rec.email})
        upd = ["email"]
        if u.username.lower() == (u.email or "").lower():
            u.username = rec.email
            upd.append("username")
        u.email = rec.email
        u.save(update_fields=upd)


def _local_snapshot(party: WipoParty, rec: KycRecord) -> None:
    contacts = [c for c in party.contacts if not ((rec.email and writer._is_kind(c.get("type"), "email")) or (rec.mobile and writer._is_kind(c.get("type"), "phone")))]
    if rec.email:
        contacts.append({"type": "EMAIL", "value": rec.email, "name": ""})
    if rec.mobile:
        contacts.append({"type": "TEL", "value": rec.mobile, "name": ""})
    party.contacts = contacts
    text = ", ".join(x for x in [rec.home_address, rec.postal_address, rec.town] if x)
    if text:
        party.addresses = [{"type": (party.addresses[0].get("type") if party.addresses else ""), "text": text}] + party.addresses[1:]
    party.save(update_fields=["contacts", "addresses"])


def apply(rec: KycRecord, actor=None, session=None, request=None) -> KycRecord:
    """Put the response's details into the portal and WIPO Connect. `session` is an open writer session to reuse."""
    if not rec.party_id:
        raise KycError("Choose the rights owner first.")
    party = rec.party
    rec.mobile = _phone(rec.mobile)  # responses imported before the two-numbers fix
    changes: list = []
    member = _member_for(party)
    with transaction.atomic():
        if member:
            _portal(rec, member, changes)
    errors = []
    own = session is None
    src = None
    try:
        src = session or writer.open_session()
    except writer.WriteError as e:
        errors.append(str(e))
    if src:
        cur = src.conn.cursor()
        try:
            for kind, value in (("email", rec.email), ("phone", rec.mobile)):
                if not value:
                    continue
                try:
                    old, new = writer.upsert_contact(cur, party.party_id, kind, value)
                    src.conn.commit()
                    if old.lower() != new.lower():
                        changes.append({"where": "wipo", "field": kind, "old": old, "new": new})
                except Exception as e:
                    src.conn.rollback()
                    errors.append(f"{kind}: {e}")
            if rec.home_address or rec.postal_address or rec.town:
                try:
                    old, new = writer.upsert_address(cur, party.party_id, rec.home_address[:100], rec.postal_address[:100], rec.town[:60])
                    src.conn.commit()
                    if old.lower() != new.lower():
                        changes.append({"where": "wipo", "field": "address", "old": old, "new": new})
                except Exception as e:
                    src.conn.rollback()
                    errors.append(f"address: {e}")
            nation = countries.code_of(rec.nationality)
            if nation and party.party_type != "L":
                try:
                    old, new = writer.upsert_nationality(cur, party.party_id, nation)
                    src.conn.commit()
                    WipoParty.objects.filter(pk=party.pk).update(nationality=new)
                    if old != new:
                        changes.append({"where": "wipo", "field": "nationality", "old": countries.people(old) or old, "new": countries.people(new)})
                except Exception as e:
                    src.conn.rollback()
                    errors.append(f"nationality: {e}")
            elif _said(rec.nationality) and party.party_type != "L":
                errors.append("nationality: the portal could not tell which country is meant; set it in WIPO Connect")
        finally:
            cur.close()
            if own:
                src.close()
    if not errors or any(c["where"] == "wipo" for c in changes):
        _local_snapshot(party, rec)
    if rec.group_name:
        from .groups import from_kyc

        g = from_kyc(party, rec.group_name)
        if g and g.source == "KYC" and not any(c["field"] == "group" for c in changes):
            changes.append({"where": "portal", "field": "group", "old": "", "new": g.name})
    rec.status, rec.changes, rec.applied_at, rec.applied_by = KycRecord.Status.APPLIED, changes, timezone.now(), actor if getattr(actor, "pk", None) else None
    rec.wipo_error = "; ".join(errors)[:2000]
    rec.save(update_fields=["status", "changes", "applied_at", "applied_by", "wipo_error"])
    audit.log(actor, "wipo.kyc.apply", member or party, f"KYC update for {rec.full_name}: {len(changes)} change(s){' — WIPO Connect: ' + rec.wipo_error if errors else ''}",
              request, kyc=rec.id, party_id=party.party_id)
    return rec


def apply_matched(actor=None, limit: int = 100, request=None) -> dict:
    """Apply up to `limit` MATCHED responses with one WIPO Connect session. Returns {applied, left, failed}."""
    recs = list(KycRecord.objects.filter(status=KycRecord.Status.MATCHED).select_related("party")[:limit])
    session = None
    try:
        session = writer.open_session()
    except writer.WriteError:
        session = None
    done = failed = 0
    try:
        for r in recs:
            apply(r, actor, session, request)
            done += 1
            failed += bool(r.wipo_error)
    finally:
        if session:
            session.close()
    return {"applied": done, "failed": failed, "left": KycRecord.objects.filter(status=KycRecord.Status.MATCHED).count()}


def send_nationalities(write: bool = False) -> dict:
    """KYC forms applied before the portal could write nationality. Only a blank in WIPO Connect is filled; one that differs is counted and left."""
    out = {"sent": 0, "same": 0, "different": 0, "unclear": 0, "failed": 0}
    seen, todo = set(), []
    for rec in KycRecord.objects.filter(status=KycRecord.Status.APPLIED, party__isnull=False).exclude(party__party_type="L").select_related("party").order_by("-submitted_at", "-id"):
        if rec.party_id in seen or not _said(rec.nationality):
            continue
        seen.add(rec.party_id)
        code = countries.code_of(rec.nationality)
        if not code:
            out["unclear"] += 1
        elif rec.party.nationality:
            out["same" if rec.party.nationality == code else "different"] += 1
        else:
            todo.append((rec, code))
    if not write or not todo:
        return {**out, "sent": len(todo)}
    src = writer.open_session()
    cur = src.conn.cursor()
    try:
        for rec, code in todo:
            try:
                old, new = writer.upsert_nationality(cur, rec.party.party_id, code, replace=False)
                src.conn.commit()
            except Exception:  # one odd record must not stop the others
                src.conn.rollback()
                log.exception("Nationality for KYC form %s was not written", rec.pk)
                out["failed"] += 1
                continue
            WipoParty.objects.filter(pk=rec.party_id).update(nationality=new)
            out["different" if new != code else "same" if old else "sent"] += 1
            if not old:
                rec.changes = [*rec.changes, {"where": "wipo", "field": "nationality", "old": "", "new": countries.people(new)}]
                rec.save(update_fields=["changes"])
                audit.log(None, "wipo.kyc.nationality", rec.party, "Nationality from the KYC form written into WIPO Connect", kyc=rec.pk, party_id=rec.party.party_id)
    finally:
        cur.close()
        src.close()
    return out


def choose(rec: KycRecord, party: WipoParty, actor, request=None) -> KycRecord:
    rec.party, rec.status, rec.candidates = party, KycRecord.Status.MATCHED, []
    rec.match_note = f"Chosen by {getattr(actor, 'email', 'staff')}"[:200]
    rec.save(update_fields=["party", "status", "candidates", "match_note"])
    return apply(rec, actor, request=request)


def mark_successor(rec: KycRecord, party: WipoParty, actor, request=None) -> KycRecord:
    """This response is from the successor of a deceased owner: keep it with that owner, change nothing of theirs."""
    rec.party, rec.status, rec.candidates, rec.changes, rec.wipo_error = party, KycRecord.Status.SUCCESSOR, [], [], ""
    rec.match_note = f"Successor, recorded by {getattr(actor, 'email', 'staff')}"[:200]
    rec.save(update_fields=["party", "status", "candidates", "changes", "wipo_error", "match_note"])
    from .estate_claims import from_kyc

    from_kyc(rec)
    audit.log(actor, "wipo.kyc.successor", party, f"{rec.full_name} recorded as successor of {party.sort_name}", request, kyc=rec.id, party_id=party.party_id)
    return rec

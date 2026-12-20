"""Staff CSV import of existing members and their works — METADATA ONLY (no audio, no files).

One row per work; the member's columns are repeated on each of their rows. Members who are not yet in the
system are created INACTIVE (awaiting the activation fee). Their works are held as IMPORTED and are registered
only when staff activate the member after a confirmed payment. Members who are already active get their works
registered straight away. Shares on every work must total exactly 100%."""
import csv
import io
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import Role
from apps.memberships.models import Category, Member
from apps.memberships.normalize import normalize_name
from apps.zcore import audit
from apps.zcore.identifiers import clean_iswc

from . import services as svc
from .catalogue import MAX_ROWS, TYPES, _rows, _split
from .models import AlternativeTitle, Contribution, RightsClaim, Work

COLUMNS = ["member_email", "member_name", "member_phone", "member_category", "member_nrc", "title", "alternative_titles", "work_type", "language", "existing_iswc", "writers"]
ROLES = {"COMPOSER": Contribution.Role.COMPOSER, "AUTHOR": Contribution.Role.AUTHOR}
NOTE = "Registered from the ZAMCOPS legacy register (staff import)."


def template_csv() -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(COLUMNS)
    w.writerow(["mwila@example.com", "Mwila Tembo", "0971234567", "COMPOSER", "123456/10/1", "Kwacha Dance", "Alt Title", "SONG", "Bemba", "", "Mwila Tembo:COMPOSER:60|Mutale Lyric:AUTHOR:40"])
    return out.getvalue()


@dataclass
class Result:
    members_created: int = 0
    members_linked: int = 0
    works_held: int = 0
    works_registered: int = 0
    errors: list = field(default_factory=list)  # (row, title, problem)

    def error_csv(self) -> str:
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["row", "title", "problem"])
        w.writerows(self.errors)
        return out.getvalue()


def _parse_writers(text: str):
    people = []
    for chunk in _split(text):
        parts = [p.strip() for p in chunk.split(":")]
        if len(parts) != 3 or not parts[0]:
            raise ValueError(f"writer {chunk!r} must look like Name:COMPOSER:50")
        name, role, pct = parts
        if role.upper() not in ROLES:
            raise ValueError(f"writer role {role!r} must be COMPOSER or AUTHOR")
        try:
            pct = Decimal(pct)
        except InvalidOperation:
            raise ValueError(f"share for {name} must be a number")
        if not 0 < pct <= 100:
            raise ValueError(f"share for {name} must be between 0 and 100")
        people.append((name, ROLES[role.upper()], pct))
    if not people:
        raise ValueError("writers is required, e.g. Name:COMPOSER:60|Name:AUTHOR:40")
    if sum(p for _, _, p in people) != 100:
        raise ValueError(f"shares add up to {sum(p for _, _, p in people)}%, they must total exactly 100%")
    return people


def _member_for_row(row, officer, res, scope_ok):
    email = row.get("member_email", "").strip().lower()
    if not email or "@" not in email:
        raise ValueError("member_email is required")
    m = Member.objects.filter(email__iexact=email).first()
    if m:
        if not (m.status == Member.Status.ACTIVE or m.legacy_import):
            raise ValueError(f"{email} already has an account that is {m.get_status_display().lower()}; it cannot be used for an import")
        if not scope_ok(m.category):
            raise ValueError("this member's category is outside your role")
        return m, False
    name, phone = row.get("member_name", ""), row.get("member_phone", "")
    cat = row.get("member_category", "").upper()
    if not name or not phone:
        raise ValueError("a new member needs member_name and member_phone")
    if cat not in Category.values:
        raise ValueError(f"member_category must be one of {', '.join(Category.values)}")
    if not scope_ok(cat):
        raise ValueError("this member's category is outside your role")
    nrc = row.get("member_nrc", "")
    User = get_user_model()
    if User.objects.filter(email__iexact=email).exists():
        raise ValueError(f"{email} is already used by a staff or other account")
    user = User(username=email, email=email, role=Role.MEMBER)
    user.set_unusable_password()
    user.save()
    m = Member.objects.create(user=user, category=cat, status=Member.Status.PENDING_PAYMENT, legal_name=name, email=email, phone=phone, legacy_import=True, existing_member=True,
                              is_legal_entity=cat == Category.PUBLISHER, national_id_type="NRC" if nrc else "", national_id_number=nrc)
    svc.party_for_member(m)
    return m, True


def import_csv(filename: str, data: bytes, officer, request=None, scope_ok=lambda category: True) -> Result:
    res = Result()
    try:
        rows = list(_rows(filename, data))
    except ValueError as e:
        res.errors.append((0, "", str(e)))
        return res
    if len(rows) > MAX_ROWS:
        res.errors.append((0, "", f"Too many rows ({len(rows)}). Split the file into batches of {MAX_ROWS}."))
        return res
    seen: set[int] = set()
    new_ids: set[int] = set()
    parties: dict[str, object] = {}  # name key -> party, for members who appear in this file
    for n, row in enumerate(rows, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        title = row.get("title", "")
        try:
            with transaction.atomic():
                if not title:
                    raise ValueError("title is required")
                wt = TYPES.get((row.get("work_type") or "song").lower())
                if not wt:
                    raise ValueError(f"unknown work_type {row.get('work_type')!r}")
                iswc = row.get("existing_iswc", "")
                if iswc:
                    try:
                        iswc = clean_iswc(iswc)
                    except ValidationError as e:
                        raise ValueError(e.messages[0])
                people = _parse_writers(row.get("writers", ""))
                m, created = _member_for_row(row, officer, res, scope_ok)
                mp = svc.party_for_member(m)
                parties[normalize_name(m.legal_name)] = mp
                w = svc.create_work(m, title, imported=True, work_type=wt, language=row.get("language", ""))
                for a in _split(row.get("alternative_titles", "")):
                    AlternativeTitle.objects.create(work=w, title=a)
                for name, role, pct in people:
                    key = normalize_name(name)
                    party = parties.get(key) or svc.find_or_create_party(name)
                    svc.set_collaborator(w, party, role, pct, officer, source=RightsClaim.Source.IMPORT)
                if svc.reconcile(w)["status"] != "complete":
                    raise ValueError("ownership could not be completed: " + "; ".join(svc.reconcile(w)["issues"]))
                if iswc:
                    from . import iswc as iswc_mod

                    iswc_mod.declare_existing(w, iswc, officer)
                if m.status == Member.Status.ACTIVE:
                    Work.objects.filter(pk=w.pk).update(status=Work.Status.SUBMITTED, submitted_at=timezone.now())
                    w.refresh_from_db()
                    svc.approve_work(w, officer, NOTE, request)
                    res.works_registered += 1
                else:
                    Work.objects.filter(pk=w.pk).update(status=Work.Status.IMPORTED)
                    res.works_held += 1
                outcome = (created, m.pk)
            if outcome[0]:
                new_ids.add(outcome[1])
            elif outcome[1] not in seen and outcome[1] not in new_ids:
                res.members_linked += 1
            seen.add(outcome[1])
        except (ValueError, svc.RepertoireError, IntegrityError) as e:
            msg = "that phone number or ID already belongs to another member" if isinstance(e, IntegrityError) else str(e)
            res.errors.append((n, title, msg))
    res.members_created = len(new_ids)
    audit.log(officer, "import.csv", None, f"{filename}: {res.members_created} new members, {res.works_held} held, {res.works_registered} registered, {len(res.errors)} rows rejected", request)
    return res


def release_works(member: Member, officer, request=None) -> int:
    """Register the works that were held for this member. Called when staff activate them."""
    n = 0
    for w in member.submitted_works.filter(status=Work.Status.IMPORTED):
        Work.objects.filter(pk=w.pk).update(status=Work.Status.SUBMITTED, submitted_at=timezone.now())
        w.refresh_from_db()
        svc.approve_work(w, officer, NOTE, request)
        n += 1
    return n

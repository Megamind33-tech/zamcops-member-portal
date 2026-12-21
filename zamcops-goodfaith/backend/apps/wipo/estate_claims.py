"""Successors of late ZAMCOPS rights owners: their claims, staff approval, and the estates they then manage.

A claim comes from the KYC form (staff marked the response as a successor's) or from the successor's own portal
account. To approve, staff need the death certificate, proof of relationship and letters of administration. Approval
records the estate (making a portal record for the late owner if they had none), adds the claimant as an heir with
the share staff set, and gives the claimant's own account the late owner's record under "Estates I manage"."""
from decimal import Decimal, InvalidOperation

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.memberships import estates as est
from apps.memberships.models import Category, Member
from apps.zcore import audit

from .models import EstateClaim, KycRecord, WipoName, WipoParty

DOCS = ("death_certificate", "relationship_proof", "letters")
DOC_LABELS = {"death_certificate": "death certificate", "relationship_proof": "proof of relationship", "letters": "letters of administration"}


class ClaimError(Exception):
    pass


def from_kyc(rec: KycRecord) -> EstateClaim:
    c = EstateClaim.objects.filter(kyc=rec).first()
    if c:
        if c.party_id != rec.party_id and c.status == EstateClaim.Status.PENDING:
            c.party_id = rec.party_id
            c.save(update_fields=["party"])
        return c
    return EstateClaim.objects.create(party=rec.party, kyc=rec, name=rec.full_name[:200], phone=rec.mobile, email=rec.email,
                                      id_number=rec.id_number, note="From the KYC form")


def find_owner(code: str) -> WipoParty:
    code = (code or "").strip()
    p = WipoParty.objects.filter(main_id__iexact=code).first()
    if not p:
        n = WipoName.objects.filter(main_id__iexact=code).first() or (WipoName.objects.filter(ipi=code.zfill(11)).first() if code.isdigit() else None)
        p = WipoParty.objects.filter(party_id=n.party_id).first() if n else None
    if not p:
        raise ClaimError("No ZAMCOPS rights owner has that WIPO ID or IPI number. Check it on a statement, or ask ZAMCOPS.")
    return p


def submit(member: Member, code: str, data: dict, files, request=None) -> EstateClaim:
    """A signed-in successor claims a late owner's estate. A KYC claim for the same owner with their email or phone is reused."""
    p = find_owner(code)
    if WipoName.objects.filter(party_id=p.party_id, member=member, match=WipoName.Match.CONFIRMED).exists():
        raise ClaimError("That is your own record.")
    if EstateClaim.objects.filter(party=p, claimant=member).exclude(status=EstateClaim.Status.REJECTED).exists():
        raise ClaimError("You have already claimed this estate. You can add documents to that claim.")
    relationship = (data.get("relationship") or "").strip()[:60]
    if not relationship:
        raise ClaimError("Say how you are related to the late artist.")
    from apps.memberships.normalize import normalize_phone

    phone = normalize_phone(member.phone or "")
    c = (EstateClaim.objects.filter(party=p, claimant=None, status=EstateClaim.Status.PENDING, kyc__isnull=False)
         .filter(**{"email__iexact": member.email}).first()
         or next((x for x in EstateClaim.objects.filter(party=p, claimant=None, status=EstateClaim.Status.PENDING, kyc__isnull=False)
                  if phone and normalize_phone(x.phone or "") == phone), None))
    c = c or EstateClaim(party=p)
    c.claimant, c.name, c.relationship = member, member.legal_name[:200], relationship
    c.phone, c.email = member.phone or c.phone, member.email or c.email
    c.id_number = c.id_number or member.national_id_number
    if d := data.get("date_of_death"):
        c.date_of_death = _day(d)
    c.note = ((c.note + "\n") if c.note else "") + (data.get("note") or "").strip()[:1000]
    for f in DOCS:
        if files.get(f):
            setattr(c, f, files[f])
    c.full_clean(exclude=["party", "claimant", "kyc", "heir", "decided_by"])
    c.save()
    audit.log(member.user, "estate.claim", p, f"{member.legal_name} claims the estate of {p.sort_name} ({relationship})", request, claim=c.id)
    return c


def add_documents(c: EstateClaim, member: Member, data: dict, files, request=None) -> EstateClaim:
    if c.claimant_id != member.id:
        raise ClaimError("That is not your claim.")
    if c.status != EstateClaim.Status.PENDING:
        raise ClaimError("This claim is already decided.")
    changed = [f for f in DOCS if files.get(f)]
    for f in changed:
        setattr(c, f, files[f])
    if d := data.get("date_of_death"):
        c.date_of_death = _day(d)
    c.full_clean(exclude=["party", "claimant", "kyc", "heir", "decided_by"])
    c.save()
    audit.log(member.user, "estate.claim_docs", c.party, f"Added {', '.join(DOC_LABELS[f] for f in changed) or 'details'}", request, claim=c.id)
    return c


def _day(v):
    from datetime import date

    try:
        d = date.fromisoformat(str(v).strip()[:10])
    except ValueError as e:
        raise ClaimError("Write the date of death as YYYY-MM-DD.") from e
    if d > timezone.localdate():
        raise ClaimError("The date of death cannot be in the future.")
    return d


def missing(c: EstateClaim) -> list[str]:
    out = [DOC_LABELS[f] for f in DOCS if not getattr(c, f)]
    if not c.date_of_death:
        out.append("date of death")
    if not c.claimant_id:
        out.append("the successor's own portal account")
    return out


def _late_member(p: WipoParty) -> Member:
    """The late owner's portal record: the linked one, or a new one made for the estate (nobody signs in to it)."""
    n = WipoName.objects.filter(party_id=p.party_id, match=WipoName.Match.CONFIRMED, member__isnull=False).select_related("member").first()
    if n:
        return n.member
    from apps.accounts.models import Role

    User = get_user_model()
    login = f"estate-{p.party_id}@estates.zamcopsportal.invalid"
    user = User.objects.filter(username=login).first()
    if not user:
        user = User(username=login, email=login, role=Role.MEMBER, is_active=False)
        user.set_unusable_password()
        user.save()
    main = WipoName.objects.filter(party_id=p.party_id).order_by("name_type", "id").first()
    m = Member.objects.filter(user=user).first() or Member.objects.create(
        user=user, category=Category.PUBLISHER if p.party_type == "L" else Category.COMPOSER, status=Member.Status.PENDING_PAYMENT,
        legal_name=(main.full_name if main else p.sort_name or p.main_id).title()[:200], email=login, phone="", legacy_import=True,
        existing_member=True, is_legal_entity=p.party_type == "L", date_of_birth=p.birth_date)
    WipoName.objects.filter(party_id=p.party_id).update(member=m, match=WipoName.Match.CONFIRMED, matched_at=timezone.now(),
                                                       match_note="Portal record made when the estate was recorded")
    from .services import copy_ipi

    copy_ipi(m, p.party_id)
    return m


def approve(c: EstateClaim, officer, share, note: str = "", request=None) -> EstateClaim:
    if c.status != EstateClaim.Status.PENDING:
        raise ClaimError("This claim is already decided.")
    if gaps := missing(c):
        raise ClaimError("Still needed before approving: " + ", ".join(gaps) + ".")
    try:
        share = Decimal(str(share))
    except (InvalidOperation, TypeError) as e:
        raise ClaimError("Enter the heir's share as a percentage.") from e
    with transaction.atomic():
        late = _late_member(c.party)
        try:
            e = late.estate
        except Member.estate.RelatedObjectDoesNotExist:
            e = None
        try:
            if e is None:
                e = est.record_death(late, officer, date_of_death=c.date_of_death, certificate=c.death_certificate, letters=c.letters,
                                     executor_name=c.name, executor_phone=c.phone[:20], notes=f"Recorded from the successor claim of {c.name}")
            elif not e.letters_of_administration and c.letters:
                e.letters_of_administration = c.letters
                e.save(update_fields=["letters_of_administration"])
            h = est.add_heir(e, officer, name=c.name, relationship=c.relationship or "Successor", share=share, phone=c.phone[:20],
                             email=c.email if "@" in c.email else "", national_id_number=c.id_number, proof=c.relationship_proof)
        except est.EstateError as x:
            raise ClaimError(str(x)) from x
        h.member = c.claimant
        h.save(update_fields=["member"])
        c.status, c.share, c.heir, c.decided_by, c.decided_at, c.decision_note = EstateClaim.Status.APPROVED, share, h, officer, timezone.now(), note.strip()
        c.save(update_fields=["status", "share", "heir", "decided_by", "decided_at", "decision_note"])
        if c.death_certificate and not c.party.death_date:
            WipoParty.objects.filter(pk=c.party_id).update(death_date=c.date_of_death)
    audit.log(officer, "estate.claim_approve", late, f"{c.name} is heir of {late.legal_name} ({share}%)", request, claim=c.id)
    _tell(c, "Your estate claim is approved", f"You now manage the estate of {late.legal_name} in the portal, with a {share}% share.")
    return c


def reject(c: EstateClaim, officer, note: str, request=None) -> EstateClaim:
    if c.status != EstateClaim.Status.PENDING:
        raise ClaimError("This claim is already decided.")
    if not (note or "").strip():
        raise ClaimError("Say why, so the successor knows what to do.")
    c.status, c.decided_by, c.decided_at, c.decision_note = EstateClaim.Status.REJECTED, officer, timezone.now(), note.strip()
    c.save(update_fields=["status", "decided_by", "decided_at", "decision_note"])
    audit.log(officer, "estate.claim_reject", c.party, f"Claim of {c.name}: {note.strip()[:120]}", request, claim=c.id)
    _tell(c, "Your estate claim was not approved", note.strip())
    return c


def _tell(c: EstateClaim, title: str, body: str):
    if not c.claimant_id:
        return
    from apps.zcore.models import Notification

    try:
        Notification.objects.create(user=c.claimant.user, title=title[:120], body=body[:500], url="/estates")
    except Exception:  # noqa: BLE001 - a notice must never undo the decision
        pass


def managed_parties(member: Member) -> list[WipoParty]:
    """Late owners whose estate this member manages as an approved heir."""
    ids = EstateClaim.objects.filter(claimant=member, status=EstateClaim.Status.APPROVED).values("party")
    return list(WipoParty.objects.filter(pk__in=ids))

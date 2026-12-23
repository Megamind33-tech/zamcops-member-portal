"""Deceased members: record the death, name the heirs, pass the rights to them, pay them the royalties."""
import re
from decimal import ROUND_DOWN, Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.zcore import audit
from apps.zcore.uploads import validate_upload

from .models import Estate, Heir, Member

HUNDRED = Decimal("100")


class EstateError(Exception):
    pass


def _dec(v, what="share") -> Decimal:
    try:
        d = Decimal(str(v).strip().replace(",", ""))
    except (InvalidOperation, AttributeError):
        raise EstateError(f"Enter the {what} as a number.")
    if d.is_nan() or d.is_infinite():
        raise EstateError(f"Enter the {what} as a number.")
    return d.quantize(Decimal("0.01"))


@transaction.atomic
def record_death(member: Member, officer, *, date_of_death, certificate, executor_name="", executor_phone="", notes="", letters=None) -> Estate:
    from rest_framework.authtoken.models import Token

    from apps.royalties.models import PayoutRequest

    member = Member.objects.select_for_update().get(pk=member.pk)
    if hasattr(member, "estate"):
        raise EstateError("This member's death is already recorded.")
    if not certificate:
        raise EstateError("Attach the death certificate.")
    if date_of_death > timezone.localdate():
        raise EstateError("The date of death cannot be in the future.")
    for paper in filter(None, (certificate, letters)):
        validate_upload(paper, "document")
    e = Estate.objects.create(member=member, date_of_death=date_of_death, death_certificate=certificate, letters_of_administration=letters or "",
                              executor_name=(executor_name or "").strip()[:200], executor_phone=(executor_phone or "").strip()[:20], notes=(notes or "").strip(), recorded_by=officer)
    member.status = Member.Status.DECEASED
    member.save(update_fields=["status"])
    # Nobody signs in as a deceased member, and money waiting to go to their own account is stopped: it now belongs to the heirs.
    member.user.is_active = False
    member.user.save(update_fields=["is_active"])
    Token.objects.filter(user=member.user).delete()
    waiting = member.payout_requests.filter(status=PayoutRequest.Status.REQUESTED)
    stopped = waiting.count()
    waiting.update(status=PayoutRequest.Status.CANCELLED, processed_at=timezone.now(), reject_reason="Member deceased: paid to heirs instead.", processed_by=officer)
    audit.log(officer, "estate.record", member, f"{member.member_number}: died {date_of_death}", payouts_stopped=stopped)
    return e


def heirs_total(e: Estate) -> Decimal:
    return sum((h.share for h in e.heirs.all()), Decimal("0"))


def add_heir(e: Estate, officer, *, name, relationship, share, phone="", email="", national_id_number="", proof=None) -> Heir:
    if e.rights_passed_at:
        raise EstateError("The rights have already passed to the heirs. Record a change through a new assignment.")
    name, relationship = (name or "").strip(), (relationship or "").strip()
    if not name or not relationship:
        raise EstateError("Enter the heir's name and how they are related.")
    share = _dec(share)
    if not Decimal("0") < share <= HUNDRED:
        raise EstateError("A share is more than 0 and at most 100%.")
    if heirs_total(e) + share > HUNDRED:
        raise EstateError(f"Shares would add up to more than 100%. {HUNDRED - heirs_total(e)}% is left.")
    if proof:
        validate_upload(proof, "document")
    h = Heir.objects.create(estate=e, name=name[:200], relationship=relationship[:60], share=share, phone=(phone or "").strip()[:20], email=(email or "").strip(),
                            national_id_number=(national_id_number or "").strip()[:60], proof=proof or "")
    audit.log(officer, "estate.heir_add", e.member, f"{name} {share}%")
    return h


def remove_heir(h: Heir, officer):
    if h.estate.rights_passed_at:
        raise EstateError("The rights have already passed to the heirs.")
    if h.payouts.exists():
        raise EstateError("This heir has been paid; they cannot be removed.")
    audit.log(officer, "estate.heir_remove", h.estate.member, h.name)
    h.delete()


@transaction.atomic
def pass_rights(e: Estate, officer) -> int:
    """Each ownership claim the deceased held is superseded and split among the heirs by share (source SUCCESSION)."""
    from apps.repertoire.cases import open_cases_on
    from apps.repertoire.models import Party, RightsClaim as C
    from apps.repertoire.services import reconcile

    e = Estate.objects.select_for_update().get(pk=e.pk)
    if e.rights_passed_at:
        raise EstateError("The rights have already passed.")
    heirs = list(e.heirs.order_by("-share", "id"))
    if not heirs or heirs_total(e) != HUNDRED:
        raise EstateError(f"Heirs' shares must add up to exactly 100% (now {heirs_total(e)}%).")
    party = getattr(e.member, "party", None)
    claims = list(C.objects.filter(holder=party, superseded_at__isnull=True).exclude(kind=C.Kind.ADMIN_MANDATE).exclude(verification=C.Verification.REJECTED)) if party else []
    if claims and open_cases_on({c.work_id for c in claims}).exists():
        raise EstateError("A work of this member has an open dispute. Decide it first.")
    for h in heirs:
        if not h.party_id:
            h.party = Party.objects.create(name=h.name, email=h.email, notes=f"Heir of {e.member.legal_name} ({h.relationship})")
            h.save(update_fields=["party"])
    now, works = timezone.now(), set()
    for c in claims:
        left, first = c.percentage, None
        for i, h in enumerate(heirs):
            pct = left if i == len(heirs) - 1 else (c.percentage * h.share / HUNDRED).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
            left -= pct
            if pct <= 0:
                continue
            new = C.objects.create(work=c.work, kind=C.Kind.COPYRIGHT_OWNERSHIP, holder=h.party, percentage=pct, rights_category=c.rights_category, territory=c.territory,
                                   source=C.Source.SUCCESSION, assigned_from=c, created_by=officer, effective_from=e.date_of_death,
                                   verification=c.verification, approved_by=c.approved_by, approved_at=c.approved_at, note=f"Inherited from {e.member.legal_name}")
            first = first or new
        c.superseded_at, c.superseded_by = now, first
        c.save(update_fields=["superseded_at", "superseded_by"])
        works.add(c.work)
    for w in works:
        reconcile(w)
    e.rights_passed_at = now
    e.save(update_fields=["rights_passed_at"])
    audit.log(officer, "estate.pass_rights", e.member, f"{len(claims)} claims to {len(heirs)} heirs")
    return len(claims)


@transaction.atomic
def pay_heir(h: Heir, officer, *, amount, method, account_name, account_number, bank_name="", reference=""):
    """Record money the finance officer has already sent to an heir. It comes out of the estate's balance."""
    from apps.royalties import services as roy
    from apps.royalties.models import PayoutRequest

    member = Member.objects.select_for_update().get(pk=h.estate.member_id)
    if method not in PayoutRequest.Method.values:
        raise EstateError("Choose how the money was sent.")
    amount = _dec(amount, "amount")
    available = roy.balance(member)["available"]
    if amount <= 0 or amount > available:
        raise EstateError(f"Enter an amount between K0.01 and K{available:,.2f}.")
    reference, account_name, account_number = (reference or "").strip(), (account_name or "").strip(), re.sub(r"\s", "", account_number or "")
    if not reference or not account_name or not account_number:
        raise EstateError("Enter the account name, number and the payment reference.")
    r = PayoutRequest.objects.create(member=member, heir=h, amount=amount, method=method, account_name=account_name[:120], account_number=account_number[:40],
                                     bank_name=(bank_name or "").strip()[:80], status=PayoutRequest.Status.PAID, reference=reference[:80], processed_by=officer, processed_at=timezone.now())
    audit.log(officer, "estate.pay_heir", member, f"K{amount} to {h.name} ref {reference[:40]}")
    return r


def suggested_amounts(e: Estate) -> dict:
    from apps.royalties import services as roy

    available = roy.balance(e.member)["available"]
    return {h.id: (available * h.share / HUNDRED).quantize(Decimal("0.01"), rounding=ROUND_DOWN) for h in e.heirs.all()}

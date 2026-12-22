"""Payment lifecycle. The only code allowed to mark a payment SUCCEEDED is
`confirm_payment`, and it only does so from a provider-originated Verification."""
import logging
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.module_loading import import_string

from apps.zcore import audit
from apps.memberships.models import Member
from apps.memberships.tariffs import catalogue_fee, catalogue_service_fee, membership_price, membership_service_fee

from .models import Payment, Receipt, Refund, TechFeeEntry, Transaction

log = logging.getLogger(__name__)


class PaymentError(Exception):
    pass


def get_provider():
    return import_string(settings.PAYMENT_PROVIDER)()


def payments_open() -> bool:
    """False until a real provider is connected. The mock gateway counts only where it is switched on."""
    return get_provider().name != "mock" or settings.MOCK_PROVIDER_ENABLED


def amount_for(member: Member, purpose: str, song_count: int = 0, years: int = 1) -> Decimal:
    if purpose == Payment.Purpose.MEMBERSHIP_FIRST:
        if member.existing_member:
            from apps.memberships.services import registration_fee

            return registration_fee(member).amount
        return membership_price(member.category, years=years)
    if purpose == Payment.Purpose.MEMBERSHIP_RENEWAL:
        return membership_price(member.category, renewal=True, years=years)
    if purpose == Payment.Purpose.ACTIVATION:
        from apps.memberships.models import Tariff

        return Tariff.current(Tariff.Kind.ACTIVATION).amount
    if purpose in {Payment.Purpose.SONG, Payment.Purpose.ALBUM}:
        return settings.SERVICE_FEE_SONG_BLOCK
    return catalogue_fee(song_count)


def service_fee_for(member: Member, purpose: str, catalogue=None, years: int = 1) -> Decimal:
    """The portal's part of a payment, fixed when the payment is created."""
    if purpose in {Payment.Purpose.SONG, Payment.Purpose.ALBUM}:
        return settings.SERVICE_FEE_SONG_BLOCK
    if purpose == Payment.Purpose.CATALOGUE:  # only the blocks not covered by an earlier payment
        had = TechFeeEntry.objects.filter(payment__catalogue=catalogue, status=TechFeeEntry.Status.ACCRUED).aggregate(t=Sum("amount"))["t"] or Decimal("0.00")
        return max(catalogue_service_fee(catalogue.song_count) - had, Decimal("0.00"))
    if member.existing_member and purpose != Payment.Purpose.MEMBERSHIP_RENEWAL:
        return settings.SERVICE_FEE_MEMBER
    return membership_service_fee(member.category, purpose == Payment.Purpose.MEMBERSHIP_RENEWAL, years)


def start_payment(member: Member, purpose: str, catalogue=None, amount: Decimal | None = None, return_url: str = "", years: int = 1, work=None, album=None):
    """Create (or reuse the open) payment and ask the provider to initiate it.

    Reusing the open payment is the duplicate-payment guard: a double click or
    page refresh yields the same reference, never two charges."""
    if not payments_open():
        raise PaymentError("Online payment is not open yet. ZAMCOPS is connecting its payment provider. Your registration window is protected: nothing is charged and nothing is lost. We will tell you as soon as you can pay.")
    if amount is None:
        amount = amount_for(member, purpose, song_count=catalogue.song_count if catalogue else 0, years=years)
    if amount <= 0:
        raise PaymentError("Nothing to pay.")
    with transaction.atomic():
        existing = Payment.objects.select_for_update().filter(
            member=member, purpose=purpose, catalogue=catalogue, work=work, album=album, status=Payment.Status.PENDING
        ).first()
        if existing and existing.amount == amount:
            payment = existing
        else:
            if existing:  # amount changed (e.g. catalogue grew): retire the stale one
                existing.status = Payment.Status.CANCELLED
                existing.failure_reason = "Superseded: amount changed"
                existing.save(update_fields=["status", "failure_reason"])
            payment = Payment.objects.create(member=member, purpose=purpose, catalogue=catalogue, work=work, album=album, amount=amount, years=years,
                                             service_fee=min(service_fee_for(member, purpose, catalogue, years), amount))
        provider = get_provider()
        init = provider.initiate(payment, return_url)
        payment.provider = provider.name
        payment.provider_reference = init.provider_reference
        payment.save(update_fields=["provider", "provider_reference"])
    return payment, init


def confirm_payment(payment_id: int, verification, actor=None) -> Payment:
    """Apply a provider verdict. Idempotent and replay-safe."""
    with transaction.atomic():
        p = Payment.objects.select_for_update().select_related("member").get(pk=payment_id)
        if p.status not in {Payment.Status.PENDING, Payment.Status.FAILED}:
            return p  # already settled — replays change nothing
        if verification.state == "PENDING":
            return p
        if verification.state == "FAILED":
            p.status = Payment.Status.FAILED
            p.failure_reason = (verification.reason or "Payment failed")[:240]
            p.save(update_fields=["status", "failure_reason"])
            audit.log(actor, "payment.failed", p, p.failure_reason)
            return p
        if verification.state != "PAID":
            raise PaymentError(f"Unknown verification state {verification.state!r}")
        # Never trust amount/currency blindly: they must match what we asked for.
        if verification.amount != p.amount or (verification.currency and verification.currency != p.currency):
            p.status = Payment.Status.FAILED
            p.failure_reason = f"Amount mismatch: expected {p.currency} {p.amount}, provider reported {verification.currency} {verification.amount}"
            p.save(update_fields=["status", "failure_reason"])
            audit.log(actor, "payment.mismatch", p, p.failure_reason)
            return p
        if not verification.txn_id:
            raise PaymentError("Provider reported success without a transaction id")
        try:
            with transaction.atomic():
                Transaction.objects.create(
                    payment=p, kind=Transaction.Kind.CHARGE, amount=p.amount,
                    provider=p.provider, provider_txn_id=verification.txn_id, raw=verification.raw,
                )
        except IntegrityError:
            # that provider transaction was already applied to some payment
            p.status = Payment.Status.FAILED
            p.failure_reason = "Provider transaction id already used"
            p.save(update_fields=["status", "failure_reason"])
            audit.log(actor, "payment.replay_blocked", p, p.failure_reason)
            return p
        p.status = Payment.Status.SUCCEEDED
        p.verified_at = timezone.now()
        p.failure_reason = ""
        p.save(update_fields=["status", "verified_at", "failure_reason"])
        Receipt.issue(p)
        if p.service_fee > 0:
            TechFeeEntry.objects.create(payment=p, member=p.member, amount=p.service_fee)
        audit.log(actor, "payment.succeeded", p, f"{p.currency} {p.amount} ref {p.reference}")
        _fulfil(p)
    return p


def _fulfil(p: Payment):
    if p.purpose in {Payment.Purpose.MEMBERSHIP_FIRST, Payment.Purpose.MEMBERSHIP_RENEWAL}:
        from apps.memberships.services import on_membership_paid

        on_membership_paid(p)
    elif p.purpose == Payment.Purpose.ACTIVATION:
        from apps.memberships.services import on_activation_paid

        on_activation_paid(p)
    elif p.purpose == Payment.Purpose.CATALOGUE:
        from apps.repertoire.services import on_catalogue_paid

        on_catalogue_paid(p)
    elif p.purpose in {Payment.Purpose.SONG, Payment.Purpose.ALBUM}:
        from apps.repertoire.services import on_registration_paid

        on_registration_paid(p)


def verify_and_confirm(payment: Payment, actor=None) -> Payment:
    """Server-side check: ask the provider, then apply. Safe to call from a
    browser-return page — the browser's claim is never consulted."""
    return confirm_payment(payment.pk, get_provider().verify(payment), actor)


def handle_webhook(body: bytes, headers) -> Payment | None:
    parsed = get_provider().parse_webhook(body, headers)
    if not parsed:
        return None
    reference, verification = parsed
    try:
        p = Payment.objects.get(reference=reference)
    except Payment.DoesNotExist:
        return None
    return confirm_payment(p.pk, verification)


def record_refund(payment: Payment, amount: Decimal, reason: str, actor, external_reference: str = "") -> Refund:
    """Record a refund ZAMCOPS has issued. We do not move money."""
    if not reason.strip():
        raise PaymentError("A reason is required.")
    if payment.purpose in {Payment.Purpose.MEMBERSHIP_FIRST, Payment.Purpose.ACTIVATION}:
        raise PaymentError("Registration and activation fees are non-refundable.")
    with transaction.atomic():
        p = Payment.objects.select_for_update().get(pk=payment.pk)
        if amount <= 0 or amount > p.refundable:
            raise PaymentError(f"Refund must be between 0.01 and {p.refundable}.")
        r = Refund.objects.create(payment=p, amount=amount, reason=reason, recorded_by=actor, external_reference=external_reference)
        Transaction.objects.create(
            payment=p, kind=Transaction.Kind.REFUND, amount=amount, provider=p.provider or "manual",
            provider_txn_id=f"REFUND-{r.pk}", raw={"reason": reason},
        )
        p.status = Payment.Status.REFUNDED if p.refunded_total >= p.amount else Payment.Status.PARTIALLY_REFUNDED
        p.save(update_fields=["status"])
        if p.status == Payment.Status.REFUNDED:
            TechFeeEntry.objects.filter(payment=p, status=TechFeeEntry.Status.ACCRUED).update(status=TechFeeEntry.Status.REVERSED, reversed_at=timezone.now())
        audit.log(actor, "payment.refund", p, f"{amount} — {reason}")
    return r


def reconciliation_report(start, end):
    """Totals for finance, plus exceptions that need a human."""
    from django.db.models import Count

    txns = Transaction.objects.filter(created_at__date__gte=start, created_at__date__lte=end)
    charges = txns.filter(kind="CHARGE")
    refunds = txns.filter(kind="REFUND")
    by_purpose = list(
        charges.values("payment__purpose").annotate(n=Count("id"), total=Sum("amount")).order_by("payment__purpose")
    )
    gross = charges.aggregate(t=Sum("amount"))["t"] or Decimal("0")
    refunded = refunds.aggregate(t=Sum("amount"))["t"] or Decimal("0")
    tech = TechFeeEntry.objects.filter(accrued_at__date__gte=start, accrued_at__date__lte=end, status="ACCRUED").aggregate(t=Sum("amount"), n=Count("id"))
    succeeded_without_txn = Payment.objects.filter(status__in=["SUCCEEDED", "PARTIALLY_REFUNDED", "REFUNDED"], transactions__isnull=True)
    return {
        "gross": gross,
        "refunded": refunded,
        "net": gross - refunded,
        "by_purpose": by_purpose,
        "tech_fee_total": tech["t"] or Decimal("0"),
        "tech_fee_count": tech["n"],
        "unreconciled": txns.filter(reconciled_at__isnull=True).count(),
        "pending_payments": Payment.objects.filter(status="PENDING").count(),
        "failed_payments": Payment.objects.filter(status="FAILED", created_at__date__gte=start, created_at__date__lte=end).count(),
        "exceptions": list(succeeded_without_txn.values_list("reference", flat=True)),
    }


def mark_reconciled(transactions, actor, statement_reference: str):
    now = timezone.now()
    n = transactions.filter(reconciled_at__isnull=True).update(reconciled_at=now, reconciled_by=actor, statement_reference=statement_reference)
    audit.log(actor, "payments.reconcile", None, f"{n} transactions against {statement_reference}")
    return n

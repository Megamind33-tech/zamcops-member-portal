"""Payment lifecycle. The only code allowed to mark a payment SUCCEEDED is
`confirm_payment`, and it only does so from a provider-originated Verification."""
import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.module_loading import import_string

from apps.zcore import audit
from apps.memberships.models import Member
from apps.memberships.tariffs import block_price, catalogue_fee, catalogue_service_fee, membership_price, membership_service_fee

from .models import Payment, Receipt, Refund, TechFeeEntry, Transaction

log = logging.getLogger(__name__)


class PaymentError(Exception):
    pass


def get_provider():
    return import_string(settings.PAYMENT_PROVIDER)()


def payments_open(member: Member) -> bool:
    """Can this member pay online? The mock gateway counts only where it is switched on. With Lenco connected, only the
    named test accounts can pay until PAYMENTS_LIVE is on."""
    if get_provider().name == "mock":
        return settings.MOCK_PROVIDER_ENABLED
    from .providers.lenco import sandbox

    everyone = settings.PAYMENTS_LIVE and not sandbox()  # pretend money must never open to all members
    return bool(settings.LENCO_API_KEY) and (everyone or member.user.email.lower() in settings.PAYMENT_TEST_EMAILS)


def _settle_earlier(member, purpose, amount, **about):
    """Before replacing an open payment by one with another amount, make sure the member is not approving it right now."""
    old = Payment.objects.filter(member=member, purpose=purpose, status=Payment.Status.PENDING, charge_sent_at__isnull=False, **about).exclude(amount=amount).first()
    if not old:
        return
    v = get_provider().verify(old)
    if confirm_payment(old.pk, v).status == Payment.Status.SUCCEEDED:
        raise PaymentError("Your earlier payment has just been confirmed. Refresh the page.")
    if v.state == "PENDING" and not (v.raw.get("not_found") and _stale(old)):
        raise PaymentError("You already have a payment waiting for approval on your phone. Approve or decline it, then try again.")


def _stale(p: Payment) -> bool:
    return p.charge_sent_at is not None and timezone.now() - p.charge_sent_at > timedelta(minutes=5)


def amount_for(member: Member, purpose: str, song_count: int = 0, years: int = 1, blocks: int = 1) -> Decimal:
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
        return blocks * block_price()
    return catalogue_fee(song_count)


def service_fee_for(member: Member, purpose: str, catalogue=None, years: int = 1, blocks: int = 1) -> Decimal:
    """The portal's part of a payment, fixed when the payment is created."""
    if purpose in {Payment.Purpose.SONG, Payment.Purpose.ALBUM}:
        return blocks * settings.SERVICE_FEE_SONG_BLOCK
    if purpose == Payment.Purpose.CATALOGUE:  # only the blocks not covered by an earlier payment
        had = TechFeeEntry.objects.filter(payment__catalogue=catalogue, status=TechFeeEntry.Status.ACCRUED).aggregate(t=Sum("amount"))["t"] or Decimal("0.00")
        return max(catalogue_service_fee(catalogue.song_count) - had, Decimal("0.00"))
    if member.existing_member and purpose != Payment.Purpose.MEMBERSHIP_RENEWAL:
        return settings.SERVICE_FEE_MEMBER
    return membership_service_fee(member.category, purpose == Payment.Purpose.MEMBERSHIP_RENEWAL, years)


def start_payment(member: Member, purpose: str, catalogue=None, amount: Decimal | None = None, return_url: str = "", years: int = 1, work=None, album=None, blocks: int = 1):
    """Create (or reuse the open) payment and ask the provider to initiate it.

    Reusing the open payment is the duplicate-payment guard: a double click or
    page refresh yields the same reference, never two charges."""
    if not payments_open(member):
        raise PaymentError("Online payment is not open yet. ZAMCOPS is connecting its payment provider. Your registration window is protected: nothing is charged and nothing is lost. We will tell you as soon as you can pay.")
    if amount is None:
        amount = amount_for(member, purpose, song_count=catalogue.song_count if catalogue else 0, years=years, blocks=blocks)
    if amount <= 0:
        raise PaymentError("Nothing to pay.")
    _settle_earlier(member, purpose, amount, catalogue=catalogue, work=work, album=album)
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
            payment = Payment.objects.create(member=member, purpose=purpose, catalogue=catalogue, work=work, album=album, amount=amount, years=years, blocks=blocks,
                                             service_fee=min(service_fee_for(member, purpose, catalogue, years, blocks), amount))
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
        if p.service_fee > 0 and p.provider != "lenco-sandbox":  # pretend money earns nothing
            TechFeeEntry.objects.create(payment=p, member=p.member, amount=p.service_fee)
            from .shares import schedule

            transaction.on_commit(schedule)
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


def request_mobile_money(p: Payment, phone, operator: str) -> Payment:
    """Ask the member to approve this payment on their phone. Safe to repeat: one payment is one charge."""
    from .providers.lenco import OPERATORS, LencoError, clean_phone

    provider = get_provider()
    if not provider.name.startswith("lenco") or not payments_open(p.member):
        raise PaymentError("Mobile money is not open yet.")
    if p.status != Payment.Status.PENDING:
        raise PaymentError("This payment is closed. Go back and start again.")
    if operator not in OPERATORS:
        raise PaymentError("Choose Airtel, MTN or Zamtel.")
    try:
        phone = clean_phone(phone)
    except ValueError as e:
        raise PaymentError(str(e)) from None
    if p.charge_sent_at:
        v = provider.verify(p)
        if not v.raw.get("not_found"):
            return confirm_payment(p.pk, v)
    # Saved before the call: if the answer is lost, the portal still knows to ask Lenco what happened.
    p.charge_sent_at = timezone.now()
    p.provider = provider.name  # the system really asked: sandbox or live
    p.save(update_fields=["charge_sent_at", "provider"])
    try:
        v = provider.charge(p.reference, p.amount, phone, operator)
    except LencoError as e:
        log.warning("Lenco refused %s: %s %s", p.reference, e.status, e)
        if e.sure and "duplicate" not in str(e).lower():
            Payment.objects.filter(pk=p.pk).update(charge_sent_at=None)
            if e.status in {401, 403}:
                raise PaymentError("Online payment is not working right now. Nothing was charged. Please tell ZAMCOPS.") from None
            raise PaymentError("The payment was not accepted. Check the number and network, then try again. Nothing was charged.") from None
        v = None  # unknown or already sent: the page keeps asking
    if not getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        from .tasks import check_payment

        try:
            for minutes in (3, 15, 50):
                check_payment.apply_async((p.pk,), countdown=minutes * 60, retry=False, ignore_result=True)  # never keep the member waiting
        except Exception:  # the notice from Lenco and the page still settle it
            log.exception("Could not schedule payment checks for %s", p.reference)
    return confirm_payment(p.pk, v) if v else p


def retry_payment(p: Payment) -> Payment:
    """A fresh payment after a failed one, unless the same thing has been paid or started since."""
    if p.status != Payment.Status.FAILED:
        return p
    about = {"catalogue": p.catalogue, "work": p.work, "album": p.album}
    later = Payment.objects.filter(member=p.member, purpose=p.purpose, created_at__gt=p.created_at, **about).exclude(status__in=["FAILED", "CANCELLED"]).first()
    if later:
        return later
    v = get_provider().verify(p)
    last = confirm_payment(p.pk, v)  # a late success at the provider counts as paid
    if last.status != Payment.Status.FAILED:
        return last
    if v.state == "PAID":  # money arrived but did not match: a person must look, never charge again
        raise PaymentError(f"Your payment needs checking by ZAMCOPS. Do not pay again. Give them this number: {p.reference}.")
    fresh = p.purpose in {Payment.Purpose.SONG, Payment.Purpose.ALBUM}  # today's price, should it have changed since
    return start_payment(p.member, p.purpose, amount=None if fresh else p.amount, years=p.years, blocks=p.blocks, **about)[0]


RESEND_AFTER = timedelta(minutes=3)
NO_ANSWER = "No answer to the message. A new one was asked for."


def resend_payment(p: Payment) -> Payment:
    """For a prompt that got no answer: hand back a payment the member can send again.

    The provider is asked first, so money already taken is counted and never asked for twice. The unanswered
    payment is closed as failed, which a late approval still turns into a success."""
    if p.status == Payment.Status.FAILED:
        return retry_payment(p)
    if p.status != Payment.Status.PENDING or not p.charge_sent_at:
        return p
    if not payments_open(p.member):
        raise PaymentError("Mobile money is not open yet.")
    about = {"catalogue": p.catalogue, "work": p.work, "album": p.album}
    same = Payment.objects.filter(member=p.member, purpose=p.purpose, **about)
    later = same.filter(pk__gt=p.pk, status__in=[Payment.Status.PENDING, Payment.Status.SUCCEEDED]).order_by("-pk").first()
    if later:
        return later
    v = get_provider().verify(p)
    now_ = confirm_payment(p.pk, v)
    if now_.status == Payment.Status.FAILED:
        return retry_payment(now_)
    if now_.status != Payment.Status.PENDING:
        return now_
    if timezone.now() - p.charge_sent_at < RESEND_AFTER:
        raise PaymentError("The first message may still arrive. Wait 3 minutes, then send it again.")
    if v.raw.get("not_found"):  # the provider never got it: the same payment can be sent again
        Payment.objects.filter(pk=p.pk).update(charge_sent_at=None)
        now_.charge_sent_at = None
        return now_
    if not v.raw.get("status"):
        raise PaymentError("We could not check your first payment just now. Wait a minute and try again.")
    for old in same.filter(status=Payment.Status.FAILED, failure_reason=NO_ANSWER, pk__lt=p.pk):
        if confirm_payment(old.pk, get_provider().verify(old)).status == Payment.Status.SUCCEEDED:
            raise PaymentError("An earlier payment has just been confirmed. Do not pay again. Look under Payments.")
    with transaction.atomic():
        old = Payment.objects.select_for_update().get(pk=p.pk)  # two taps make one new payment
        if old.status == Payment.Status.PENDING:
            old.status, old.failure_reason = Payment.Status.FAILED, NO_ANSWER
            old.save(update_fields=["status", "failure_reason"])
        fresh = same.filter(pk__gt=p.pk, status=Payment.Status.PENDING).first()
        if not fresh:
            fresh = Payment.objects.create(member=p.member, purpose=p.purpose, amount=p.amount, currency=p.currency, years=p.years, blocks=p.blocks,
                                           service_fee=p.service_fee, provider=p.provider, **about)
            fresh.provider_reference = fresh.reference
            fresh.save(update_fields=["provider_reference"])
            audit.log(p.member.user, "payment.resend", fresh, f"New prompt after no answer to {p.reference}")
    return fresh


def handle_webhook(body: bytes, headers) -> bool:
    """True when the notice is genuine, even if it is not about a payment here: otherwise the provider keeps resending it."""
    parsed = get_provider().parse_webhook(body, headers)
    if not parsed:
        return False
    reference, verification = parsed
    p = Payment.objects.filter(reference=reference).first() if reference else None
    if p:
        confirm_payment(p.pk, verification)
    return True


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

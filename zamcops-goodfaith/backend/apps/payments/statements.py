"""The monthly service fee statement: what ZAMCOPS owes the portal's provider.

Money never moves here: payments/shares.py moves fees where the split is on, and those count as paid. A closed month never changes: a payment refunded later is taken off the month of the refund.
"""
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from django.utils import timezone

from apps.zcore import audit

from .models import Payment, ServiceFeeSettlement, TechFeeEntry
from .services import PaymentError
from .shares import _batches, split_on

LUSAKA = ZoneInfo("Africa/Lusaka")
ZERO = Decimal("0.00")


def this_month() -> date:
    return timezone.localdate(timezone=LUSAKA).replace(day=1)


def parse_month(value: str) -> date:
    if not value:
        return this_month()
    try:
        return datetime.strptime(value, "%Y-%m").date()
    except ValueError:
        raise PaymentError("Choose a month, for example 2026-12.") from None


def _bounds(month: date):
    after = date(month.year + month.month // 12, month.month % 12 + 1, 1)
    return tuple(datetime(d.year, d.month, 1, tzinfo=LUSAKA) for d in (month, after))


def entries(month: date):
    start, end = _bounds(month)
    qs = TechFeeEntry.objects.select_related("payment", "member")
    return qs.filter(accrued_at__gte=start, accrued_at__lt=end), qs.filter(reversed_at__gte=start, reversed_at__lt=end)


def runs(month: date):
    """Payment runs to members that finished in the month, with a fee."""
    start, end = _bounds(month)
    return _batches().filter(finished_at__gte=start, finished_at__lt=end, service_fee__gt=0)


def statement(month: date) -> dict:
    earned, reversed_ = entries(month)
    labels = dict(Payment.Purpose.choices)
    rows = earned.order_by().values("payment__purpose").annotate(n=Count("id"), total=Sum("amount")).order_by("payment__purpose")
    gross = earned.aggregate(t=Sum("amount"))["t"] or ZERO
    back = reversed_.aggregate(t=Sum("amount"))["t"] or ZERO
    moved = earned.filter(moved_at__isnull=False).aggregate(t=Sum("amount"))["t"] or ZERO
    paid_out = runs(month)
    lines = [{"label": labels[r["payment__purpose"]], "count": r["n"], "total": str(r["total"])} for r in rows]
    if fee := paid_out.aggregate(t=Sum("service_fee"))["t"]:
        lines.append({"label": "Paying members in bulk", "count": sum(b.items.filter(state="PAID").count() for b in paid_out), "total": str(fee)})
        gross += fee
        moved += paid_out.filter(moved_at__isnull=False).aggregate(t=Sum("service_fee"))["t"] or ZERO
    done = ServiceFeeSettlement.objects.filter(month=month).first()
    return {
        "month": f"{month:%Y-%m}", "closed": month < this_month(),
        "lines": lines,
        "earned": str(gross), "reversed": str(back), "moved": str(moved), "due": str(gross - back - moved), "split": split_on(),
        "settled": {"amount": str(done.amount), "reference": done.reference, "at": done.created_at} if done else None,
    }


def _to_move(month: date) -> bool:
    return entries(month)[0].filter(moved_at__isnull=True, status=TechFeeEntry.Status.ACCRUED, payment__provider="lenco").exists() or runs(month).filter(moved_at__isnull=True).exists()


def settle(month: date, reference: str, actor, request=None) -> ServiceFeeSettlement:
    """Record that ZAMCOPS has paid a finished month from its own bank account."""
    reference = str(reference or "").strip()
    if not reference:
        raise PaymentError("Enter the bank or mobile money reference.")
    if month >= this_month():
        raise PaymentError("This month is not finished yet.")
    # Asked for but not confirmed: it may still arrive, so paying the month by hand could pay it twice.
    if entries(month)[0].filter(moved_at__isnull=True, move_asked_at__isnull=False).exists() or runs(month).filter(moved_at__isnull=True, move_asked_at__isnull=False).exists() or (split_on() and _to_move(month)):
        raise PaymentError("Some fees of this month are still being moved by the portal. Try again tomorrow.")
    due = Decimal(statement(month)["due"])
    if due <= 0:
        raise PaymentError("Nothing is due for this month.")
    try:
        with transaction.atomic():
            s = ServiceFeeSettlement.objects.create(month=month, amount=due, reference=reference[:120], recorded_by=actor)
    except IntegrityError:
        raise PaymentError("This month is already recorded as paid.") from None
    audit.log(actor, "servicefee.settle", s, f"{month:%Y-%m}: ZMW {due} ref {s.reference}", request)
    return s

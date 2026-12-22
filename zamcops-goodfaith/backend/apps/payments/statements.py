"""The monthly service fee statement: what ZAMCOPS owes the portal's provider.

Money never moves here. A closed month never changes: a payment refunded later is taken off the month of the refund.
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


def statement(month: date) -> dict:
    earned, reversed_ = entries(month)
    labels = dict(Payment.Purpose.choices)
    rows = earned.order_by().values("payment__purpose").annotate(n=Count("id"), total=Sum("amount")).order_by("payment__purpose")
    gross = earned.aggregate(t=Sum("amount"))["t"] or ZERO
    back = reversed_.aggregate(t=Sum("amount"))["t"] or ZERO
    done = ServiceFeeSettlement.objects.filter(month=month).first()
    return {
        "month": f"{month:%Y-%m}", "closed": month < this_month(),
        "lines": [{"label": labels[r["payment__purpose"]], "count": r["n"], "total": str(r["total"])} for r in rows],
        "earned": str(gross), "reversed": str(back), "due": str(gross - back),
        "settled": {"amount": str(done.amount), "reference": done.reference, "at": done.created_at} if done else None,
    }


def settle(month: date, reference: str, actor, request=None) -> ServiceFeeSettlement:
    """Record that ZAMCOPS has paid a finished month from its own bank account."""
    reference = str(reference or "").strip()
    if not reference:
        raise PaymentError("Enter the bank or mobile money reference.")
    if month >= this_month():
        raise PaymentError("This month is not finished yet.")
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

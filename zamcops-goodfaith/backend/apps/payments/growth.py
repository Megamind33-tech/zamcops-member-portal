"""How money in and money out change from month to month, for the Payments page. Months follow the Lusaka clock.
Money in is ZAMCOPS's money: the portal service fee inside a payment is not counted (it has its own statement)."""
from calendar import monthrange
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.db.models import Case, Count, DecimalField, Exists, F, OuterRef, Sum, Value, When
from django.db.models.functions import TruncMonth
from django.utils import timezone

from apps.royalties.models import BankTransfer, PayoutRequest

from .models import Payment, Refund
from .statements import LUSAKA

ZERO = Decimal("0")
PAID = ["SUCCEEDED", "PARTIALLY_REFUNDED", "REFUNDED"]
PRETEND = "lenco-sandbox"


def _start(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=LUSAKA)


def _back(month: date, n: int) -> date:
    i = month.year * 12 + month.month - 1 - n
    return date(i // 12, i % 12 + 1, 1)


def _flows():
    """(rows, date field, sign) for each side. A refund lowers the month it was made in, so past months never change."""
    money_field = DecimalField(max_digits=10, decimal_places=2)
    # a refund in full gives the fee back too, so the last refund of such a payment takes off that much less
    last_of_full = When(~Exists(Refund.objects.filter(payment=OuterRef("payment"), pk__gt=OuterRef("pk"))), payment__status="REFUNDED", then=F("payment__service_fee"))
    return {
        "in": [(Payment.objects.filter(status__in=PAID, verified_at__isnull=False).exclude(provider=PRETEND).annotate(net=F("amount") - F("service_fee")), "verified_at", 1),
               (Refund.objects.exclude(payment__provider=PRETEND).annotate(net=F("amount") - Case(last_of_full, default=Value(ZERO), output_field=money_field)), "created_at", -1)],
        "out": [(PayoutRequest.objects.filter(status="PAID", processed_at__isnull=False).annotate(net=F("amount")), "processed_at", 1),
                (BankTransfer.objects.filter(state="PAID", finished_at__isnull=False).annotate(net=F("amount")), "finished_at", 1)],
    }


def _sum(flows, start=None, end=None, of=None) -> Decimal:
    total = ZERO
    for qs, field, sign in flows:
        if start:
            qs = qs.filter(**{f"{field}__gte": start})
        if end:
            qs = qs.filter(**{f"{field}__lt": end})
        total += sign * (qs.aggregate(t=of or Sum("net"))["t"] or ZERO)
    return total


def _this_month() -> date:
    return timezone.localdate(timezone=LUSAKA).replace(day=1)


def trend(flows, months: int, of=None) -> dict:
    """Each month's figure, and this month so far against the same days of last month. `of`: what to add up, amounts unless said."""
    today = timezone.localdate(timezone=LUSAKA)
    this = _this_month()
    first, last = _back(this, months - 1), _back(this, 1)
    amounts, counts = {}, {}
    for qs, field, sign in flows:
        rows = qs.filter(**{f"{field}__gte": _start(first)}).order_by().annotate(m=TruncMonth(field, tzinfo=LUSAKA)).values("m").annotate(n=Count("id"), t=of or Sum("net"))
        for r in rows:
            key = r["m"].date().replace(day=1)
            amounts[key] = amounts.get(key, ZERO) + sign * r["t"]
            counts[key] = counts.get(key, 0) + (r["n"] if sign > 0 else 0)
    same_day = date(last.year, last.month, min(today.day, monthrange(last.year, last.month)[1]))
    before = _sum(flows, _start(last), min(_start(same_day + timedelta(days=1)), _start(this)), of)
    now = amounts.get(this, ZERO)
    return {
        "months": [{"month": f"{m:%Y-%m}", "amount": str(amounts.get(m, ZERO)), "count": counts.get(m, 0)} for m in (_back(this, i) for i in range(months - 1, -1, -1))],
        "now": str(now), "before": str(before), "change": round((now - before) / before * 100) if before > 0 else None,
        "last_month": str(_sum(flows, _start(last), _start(this), of)), "all_time": str(_sum(flows, of=of)),
    }


def money(side: str, months: int) -> dict:
    return trend(_flows()[side], months)


def counted(qs, field: str, months: int) -> dict:
    """The same picture for things instead of money: new members, works sent in."""
    return trend([(qs.filter(**{f"{field}__isnull": False}), field, 1)], months, Count("id"))


def summary(side: str, months: int) -> dict:
    """The money, and what it was for."""
    flows = _flows()[side]
    start = _start(_back(_this_month(), months - 1))
    refunded = {"count": 0, "amount": "0"}
    if side == "in":
        labels = dict(Payment.Purpose.choices)
        parts = [{"label": labels[r["purpose"]], "count": r["n"], "amount": r["t"]}
                 for r in flows[0][0].filter(verified_at__gte=start).order_by().values("purpose").annotate(n=Count("id"), t=Sum("net"))]
        back = flows[1][0].filter(created_at__gte=start).aggregate(n=Count("id"), t=Sum("net"))
        refunded = {"count": back["n"], "amount": str(back["t"] or ZERO)}
    else:
        parts = [{"label": name, "count": r["n"], "amount": r["t"]} for (qs, f, _), name in zip(flows, ("Paid to members", "Sent to the ZAMCOPS bank account"))
                 if (r := qs.filter(**{f"{f}__gte": start}).aggregate(n=Count("id"), t=Sum("net")))["n"]]
    return {**trend(flows, months), "period": str(_sum(flows, start)), "parts": [{**p, "amount": str(p["amount"])} for p in sorted(parts, key=lambda p: -p["amount"])], "refunded": refunded}

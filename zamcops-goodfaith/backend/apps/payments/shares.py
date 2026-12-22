"""Moves the service fee of each paid payment from the main Lenco account to the service fee account.

Off unless both accounts are set and LENCO_SPLIT is on (deploy/lenco-setup.sh split). One fee is one Lenco transfer under
its own reference. Lenco refuses a repeated reference, and a new one is used only after Lenco itself says the last one
failed, so a fee cannot be moved twice.
"""
import logging
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from .models import ServiceFeeSettlement, TechFeeEntry
from .providers.lenco import LencoError, call, sandbox

log = logging.getLogger(__name__)


def split_on() -> bool:
    return bool(settings.LENCO_SPLIT and settings.LENCO_API_KEY and settings.LENCO_MAIN_ACCOUNT and settings.LENCO_FEE_ACCOUNT) and not sandbox()


def transfer(reference: str, amount: Decimal) -> dict:
    return call("POST", "/transfers/account", {"accountId": settings.LENCO_MAIN_ACCOUNT, "creditAccountId": settings.LENCO_FEE_ACCOUNT,
                                               "amount": float(amount), "reference": reference, "narration": "Portal service fee"})["data"]


def look_up(reference: str) -> dict:
    return call("GET", f"/transfers/status/{reference}")["data"]


def _month_paid(at) -> bool:
    from .statements import LUSAKA

    return ServiceFeeSettlement.objects.filter(month=at.astimezone(LUSAKA).date().replace(day=1)).exists()


def waiting():
    return TechFeeEntry.objects.select_related("payment").filter(moved_at__isnull=True, amount__gt=0, payment__provider="lenco")


def _batches():
    from apps.royalties.models import PayoutBatch

    return PayoutBatch.objects.filter(status="DONE")


def waiting_batches():
    """The fee on finished payment runs to members (royalties/payouts.py)."""
    return _batches().filter(moved_at__isnull=True, service_fee__gt=0)


def owed() -> Decimal:
    """Fees still in the main account, so not free to pay out."""
    a = waiting().filter(status=TechFeeEntry.Status.ACCRUED).aggregate(t=Sum("amount"))["t"] or 0
    return a + (waiting_batches().aggregate(t=Sum("service_fee"))["t"] or 0) if split_on() else Decimal("0")


def move(e: TechFeeEntry) -> str:
    rows = TechFeeEntry.objects.filter(pk=e.pk)
    return _move(e, rows, rows.filter(status=TechFeeEntry.Status.ACCRUED), f"SF-{e.payment.reference}", e.amount, e.accrued_at)


def move_batch(b) -> str:
    rows = _batches().filter(pk=b.pk)
    return _move(b, rows, rows, f"SF-RUN{b.pk}", b.service_fee, b.finished_at)


def _move(e, rows, open_rows, name: str, amount: Decimal, earned_at) -> str:
    """Returns moved, waiting, failed or skipped."""
    this = {"moved_at__isnull": True, "move_attempt": e.move_attempt}
    mine, ref, d = rows.filter(**this), f"{name}-{e.move_attempt}", None
    if e.move_asked_at:
        try:
            d = look_up(ref)
        except LencoError as x:
            if x.status != 404:
                return "waiting"
    if d is None:
        # Nothing at Lenco under this reference. A refunded fee stays put, and so does one ZAMCOPS already paid by hand.
        # Saved first: if the answer is lost, the next round asks Lenco before anything else.
        if _month_paid(earned_at) or not open_rows.filter(**this).update(move_asked_at=timezone.now(), move_note=""):
            return "skipped"
        try:
            d = transfer(ref, amount)
        except LencoError as x:
            log.warning("Service fee move %s: %s %s", ref, x.status, x)
            mine.update(move_note=str(x)[:200])
            if x.sure and "duplicate" not in str(x).lower():
                mine.update(move_asked_at=None)  # refused outright: nothing is on its way
            return "waiting"
    if d.get("status") == "successful":
        try:
            cost = Decimal(str(d.get("fee") or 0))
        except InvalidOperation:
            cost = Decimal("0")
        mine.update(moved_at=timezone.now(), move_reference=ref, move_cost=cost, move_note="")
        return "moved"
    if d.get("status") == "failed":
        mine.update(move_attempt=e.move_attempt + 1, move_asked_at=None, move_note=str(d.get("reasonForFailure") or "Lenco gave no reason")[:200])
        return "failed"
    return "waiting"


def move_all() -> dict:
    out = {"moved": 0, "waiting": 0, "failed": 0, "skipped": 0}
    if split_on():
        for e in waiting().order_by("accrued_at"):
            out[move(e)] += 1
        for b in waiting_batches().order_by("finished_at"):
            out[move_batch(b)] += 1
    return out


def schedule():
    """After a payment: once it has had time to settle, then again in case Lenco was busy."""
    if not split_on() or getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        return
    from .tasks import move_service_fees

    try:
        for minutes in (1, 2, 5, 15, 50):
            move_service_fees.apply_async(countdown=minutes * 60, retry=False, ignore_result=True)
    except Exception:  # the nightly run still moves it
        log.exception("Could not schedule the service fee move")

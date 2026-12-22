"""Moves the service fee of each paid payment from the main Lenco account to the service fee account.

Off unless both accounts are set and LENCO_SPLIT is on (deploy/lenco-setup.sh split). One fee is one Lenco transfer under
its own reference. Lenco refuses a repeated reference, and a new one is used only after Lenco itself says the last one
failed, so a fee cannot be moved twice.
"""
import logging
from decimal import Decimal, InvalidOperation

from django.conf import settings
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


def _month_paid(e: TechFeeEntry) -> bool:
    from .statements import LUSAKA

    return ServiceFeeSettlement.objects.filter(month=e.accrued_at.astimezone(LUSAKA).date().replace(day=1)).exists()


def waiting():
    return TechFeeEntry.objects.select_related("payment").filter(moved_at__isnull=True, amount__gt=0, payment__provider="lenco")


def move(e: TechFeeEntry) -> str:
    """Returns moved, waiting, failed or skipped."""
    mine = TechFeeEntry.objects.filter(pk=e.pk, moved_at__isnull=True, move_attempt=e.move_attempt)
    ref = f"SF-{e.payment.reference}-{e.move_attempt}"
    d = None
    if e.move_asked_at:
        try:
            d = look_up(ref)
        except LencoError as x:
            if x.status != 404:
                return "waiting"
    if d is None:
        # Nothing at Lenco under this reference. A refunded fee stays put, and so does one ZAMCOPS already paid by hand.
        if e.status != TechFeeEntry.Status.ACCRUED or _month_paid(e):
            return "skipped"
        # Saved first: if the answer is lost, the next round asks Lenco before anything else.
        if not mine.filter(status=TechFeeEntry.Status.ACCRUED).update(move_asked_at=timezone.now(), move_note=""):
            return "skipped"
        try:
            d = transfer(ref, e.amount)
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
    return out


def schedule():
    """After a payment: once it has had time to settle, then again in case Lenco was busy."""
    if not split_on() or getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        return
    from .tasks import move_service_fees

    try:
        for minutes in (1, 15, 50):
            move_service_fees.apply_async(countdown=minutes * 60, retry=False, ignore_result=True)
    except Exception:  # the nightly run still moves it
        log.exception("Could not schedule the service fee move")

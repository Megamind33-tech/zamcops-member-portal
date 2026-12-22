"""Send money from the payment account to ZAMCOPS's own bank account.

The general manager or a super administrator does it, with a password and a fresh sign-in code. The destination is one
account, set on the server by deploy/lenco-setup.sh bank and never by anyone signed in, so a stolen login cannot send
money anywhere else. One transfer at a time, saved before it is sent; a lost answer is looked up, never sent twice.
"""
import logging
import re
import secrets
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.payments.providers.lenco import LencoError, call, sandbox
from apps.zcore import audit

from .models import BankTransfer
from .payouts import _sign, banks, committed, lenco_balance
from .services import RoyaltyError, _money

log = logging.getLogger(__name__)
T = BankTransfer.State


def bank_on() -> bool:
    return bool(settings.LENCO_API_KEY and settings.LENCO_MAIN_ACCOUNT and settings.ZAMCOPS_BANK_ID and settings.ZAMCOPS_BANK_ACCOUNT) and not sandbox()


def holder(bank_id: str, number: str) -> str:
    return str(call("POST", "/resolve/bank-account", {"accountNumber": number, "bankId": bank_id, "country": "zm"})["data"]["accountName"] or "").strip()


def account() -> dict | None:
    """The one account money can go to, as staff see it. None when it is not set up or cannot be named now."""
    if not bank_on():
        return None
    key = f"zamcops-bank-{settings.ZAMCOPS_BANK_ID}-{settings.ZAMCOPS_BANK_ACCOUNT[-4:]}"
    if (d := cache.get(key)) is None:
        try:
            name = next(b["name"] for b in banks() if b["id"] == settings.ZAMCOPS_BANK_ID)
            d = {"bank": name, "hint": f"•••• {settings.ZAMCOPS_BANK_ACCOUNT[-4:]}", "holder": holder(settings.ZAMCOPS_BANK_ID, settings.ZAMCOPS_BANK_ACCOUNT)}
        except (LencoError, KeyError, TypeError, StopIteration):
            return None
        if not d["holder"]:
            return None
        cache.set(key, d, 86400)
    return d


def free(have: Decimal) -> Decimal:
    """What may leave: the balance less money released to members, payments on the way and charges due."""
    return max(have - committed(), Decimal("0"))


def send(actor, amount, note: str, password: str, code: str, request=None) -> BankTransfer:
    to = account()
    if not to:
        raise RoyaltyError("The ZAMCOPS bank account is not set up, or could not be checked. Nothing was sent.")
    amount = _money(amount)
    if amount <= 0:
        raise RoyaltyError("Enter an amount greater than zero.")
    _sign(actor, password, code)
    have = lenco_balance()
    try:
        with transaction.atomic():
            if amount > free(have):
                raise RoyaltyError(f"K{free(have):,.2f} can be sent now. The rest is released to members or due in charges.")
            t = BankTransfer.objects.create(amount=amount, note=(note or "").strip()[:200], created_by=actor, reference=f"ZB-{timezone.localdate():%Y%m%d}-{secrets.token_hex(4).upper()}",
                                            bank_id=settings.ZAMCOPS_BANK_ID, bank_name=to["bank"], account_hint=to["hint"])
            audit.log(actor, "banktransfer.send", t, f"K{amount} to {to['bank']} {to['hint']} ref {t.reference}", request)
            transaction.on_commit(lambda: schedule(t.pk, 0, 1, 3, 10, 50))
    except IntegrityError:
        raise RoyaltyError("Another transfer to the bank is still on its way. Wait until it finishes.") from None
    return t


def run(pk: int):
    """Send it, or ask what became of it. Safe to repeat."""
    t = BankTransfer.objects.filter(pk=pk, state=T.SENDING).first()
    if not t:
        return
    now, d = timezone.now(), None
    if t.asked_at:
        try:
            d = call("GET", f"/transfers/status/{t.reference}")["data"]
        except LencoError as e:
            if e.status != 404 or t.asked_at > now - timedelta(minutes=2):
                return
    if d is None:
        if t.bank_id != settings.ZAMCOPS_BANK_ID or not bank_on():
            return _end(t, T.FAILED, note="The ZAMCOPS bank account was changed")
        if not BankTransfer.objects.filter(pk=pk, state=T.SENDING, asked_at=t.asked_at).update(asked_at=now):
            return  # another worker has it
        try:
            d = call("POST", "/transfers/bank-account", {"accountId": settings.LENCO_MAIN_ACCOUNT, "amount": float(t.amount), "reference": t.reference, "narration": "ZAMCOPS transfer",
                                                         "country": "zm", "accountNumber": re.sub(r"\D", "", settings.ZAMCOPS_BANK_ACCOUNT), "bankId": t.bank_id})["data"]
        except LencoError as e:
            log.warning("Bank transfer %s: %s %s", t.reference, e.status, e)
            if e.sure and e.status not in {408, 429} and "duplicate" not in str(e).lower():
                _end(t, T.FAILED, note=str(e))
            return
    if d.get("status") == "successful":
        try:
            cost = Decimal(str(d.get("fee") or 0))
        except InvalidOperation:
            cost = Decimal("0")
        _end(t, T.PAID, cost=cost)
    elif d.get("status") == "failed":
        _end(t, T.FAILED, note=str(d.get("reasonForFailure") or "No reason was given"))


def _end(t: BankTransfer, state, note="", cost=Decimal("0")):
    if BankTransfer.objects.filter(pk=t.pk, state=T.SENDING).update(state=state, note_failed=note[:200], cost=cost, finished_at=timezone.now()):
        audit.log(t.created_by, f"banktransfer.{'sent' if state == T.PAID else 'failed'}", t, f"K{t.amount} ref {t.reference} {note}")


def run_all():
    for pk in BankTransfer.objects.filter(state=T.SENDING).values_list("pk", flat=True):
        run(pk)


def schedule(pk: int, *minutes):
    if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        return
    from .tasks import run_bank_transfer

    try:
        for m in minutes:
            run_bank_transfer.apply_async((pk,), countdown=m * 60, retry=False, ignore_result=True)
    except Exception:  # the Payments page asks again, and so does the nightly run
        log.exception("Could not schedule bank transfer %s", pk)

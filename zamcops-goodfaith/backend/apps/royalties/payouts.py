"""Pay many members from the ZAMCOPS Lenco account.

One officer prepares a run, Lenco names each account holder, and a different officer approves it with a fresh sign-in
code. Each member is one Lenco transfer under its own reference, saved before it is sent. A lost answer is looked up, and
Lenco refuses a repeated reference, so nobody is paid twice. A transfer that fails puts the request back in the queue.

Off unless deploy/lenco-setup.sh payouts has switched it on. Never on with Lenco's practice system: its pretend
transfers would mark real royalties as paid.
"""
import logging
import re
import secrets
from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Max, Sum
from django.utils import timezone

from apps.accounts.totp import verify_totp_code
from apps.memberships.models import Member
from apps.payments import shares
from apps.payments.providers.lenco import LencoError, call, clean_phone, sandbox
from apps.payments.statements import LUSAKA
from apps.zcore import audit
from apps.zcore.models import Notification

from .models import PayoutBatch, PayoutItem, PayoutRequest, RoyaltyEntry
from .services import METHOD_LABELS, ZERO, RoyaltyError

log = logging.getLogger(__name__)
MAX_ITEMS = 500
OPERATOR = {"MTN_MOMO": "mtn", "AIRTEL_MONEY": "airtel", "ZAMTEL_MONEY": "zamtel"}
I, B, P = PayoutItem.State, PayoutBatch.Status, PayoutRequest.Status


def payouts_on() -> bool:
    return bool(settings.LENCO_PAYOUTS and settings.LENCO_API_KEY and settings.LENCO_MAIN_ACCOUNT) and not sandbox()


def _need_on():
    if not payouts_on():
        raise RoyaltyError("Paying members from the portal is not switched on yet.")


# ------------------------------------------------------------------ choosing who to pay
def statements() -> list[dict]:
    rows = RoyaltyEntry.objects.exclude(batch="").order_by().values("batch").annotate(total=Sum("amount"), at=Max("created_at"), year=Max("year"), quarter=Max("quarter")).order_by("-at")[:12]
    return [{"code": r["batch"], "total": str(r["total"]), "at": r["at"], "period": f"Q{r['quarter']} {r['year']}"} for r in rows]


def _sums(qs) -> dict:
    return {r["member"]: r["t"] for r in qs.order_by().values("member").annotate(t=Sum("amount"))}


def statement_members(code: str) -> list[dict]:
    """Each member on an imported statement, what can be paid now, and where their last payout went."""
    on = _sums(RoyaltyEntry.objects.filter(batch=code)) if code else {}
    earned = _sums(RoyaltyEntry.objects.filter(member__in=on))
    used = _sums(PayoutRequest.objects.filter(member__in=on, status__in=[P.PAID, P.REQUESTED, P.SENDING]))
    last = {}
    for r in PayoutRequest.objects.filter(member__in=on, status=P.PAID, heir=None).order_by("processed_at"):
        last[r.member_id] = r
    out = []
    for m in Member.objects.filter(pk__in=on).order_by("legal_name"):
        amount = min(on[m.pk], earned.get(m.pk, ZERO) - used.get(m.pk, ZERO))
        r, why = last.get(m.pk), ""
        if amount <= 0:
            why = "Already paid or already in a request"
        elif not m.is_member:
            why = "Membership is not complete"
        elif not r:
            why = "No payment details yet. The member must ask for the first payout"
        out.append({"member": m, "amount": max(amount, ZERO), "last": r, "why_not": why})
    return out


@transaction.atomic
def prepare(actor, request_ids=(), statement: str = "", member_ids=(), request=None) -> PayoutBatch:
    _need_on()
    chosen = set(request_ids)
    if len(chosen) + len(set(member_ids)) > MAX_ITEMS:
        raise RoyaltyError(f"Choose at most {MAX_ITEMS} members at a time.")
    payouts = list(PayoutRequest.objects.select_for_update().filter(pk__in=chosen, status=P.REQUESTED).exclude(items__state__in=PayoutItem.LIVE).order_by("pk"))
    if len(payouts) != len(chosen):
        raise RoyaltyError("One of those requests has just been dealt with. Refresh the page and choose again.")
    if member_ids:
        list(Member.objects.select_for_update().filter(pk__in=member_ids).order_by("pk"))  # their balance cannot change underneath
        rows = {r["member"].pk: r for r in statement_members(statement)}
        for pk in sorted(set(member_ids)):
            r = rows.get(pk)
            if not r or r["why_not"]:
                raise RoyaltyError("One of those members can no longer be paid from this statement. Refresh the page and choose again.")
            d = r["last"]
            payouts.append(PayoutRequest.objects.create(member=r["member"], amount=r["amount"], method=d.method, account_name=d.account_name, account_number=d.account_number, bank_name=d.bank_name, prepared_by=actor))
    if not payouts:
        raise RoyaltyError("Choose at least one member to pay.")
    b = PayoutBatch.objects.create(created_by=actor)
    PayoutItem.objects.bulk_create([PayoutItem(batch=b, payout=p, amount=p.amount, reference=f"PO-{b.pk}-{p.pk}-{secrets.token_hex(3).upper()}") for p in payouts])
    audit.log(actor, "payoutrun.prepare", b, f"{len(payouts)} members, K{sum(p.amount for p in payouts)}", request)
    transaction.on_commit(lambda: schedule(b.pk, 0))
    return b


# ------------------------------------------------------------------ names, checked with Lenco
def banks() -> list[dict]:
    rows = cache.get("lenco-banks")
    if rows is None:
        rows = [{"id": str(b["id"]), "name": str(b["name"])} for b in call("GET", "/banks?country=zm")["data"]]
        cache.set("lenco-banks", rows, 86400)
    return rows


def _words(s: str) -> set:
    return set(re.findall(r"[a-z0-9]+", (s or "").lower()))


def find_bank(name: str) -> str:
    """Members type their bank's name. Only a single clear match counts; otherwise an officer chooses."""
    small = {"bank", "zambia", "plc", "limited", "ltd", "the", "of"}
    want = _words(name) - small
    hits = [b["id"] for b in banks() if want and want <= _words(b["name"])]
    exact = [b["id"] for b in banks() if want and want == _words(b["name"]) - small]
    return exact[0] if len(exact) == 1 else hits[0] if len(hits) == 1 else ""


def same_person(a: str, b: str) -> bool:
    x, y = _words(a), _words(b)
    return bool(x and y) and (x == y or len(x & y) >= 2)


def check_item(i: PayoutItem):
    p, name, note = i.payout, "", ""
    try:
        if p.method == "BANK":
            i.bank_id = i.bank_id or find_bank(p.bank_name)
            if not i.bank_id:
                note = "Choose the bank"
            else:
                name = call("POST", "/resolve/bank-account", {"accountNumber": re.sub(r"\D", "", p.account_number), "bankId": i.bank_id, "country": "zm"})["data"]["accountName"]
        else:
            name = call("POST", "/resolve/mobile-money", {"phone": clean_phone(p.account_number), "operator": OPERATOR[p.method], "country": "zm"})["data"]["accountName"]
    except LencoError as e:
        note = "Lenco does not find this account" if e.sure else "Lenco did not answer. Check again"
    except (ValueError, KeyError, TypeError):
        note = "Lenco could not name this account"
    name = str(name or "").strip()[:160]
    if not name and not note:
        note = "Lenco could not name this account"
    # Only while still being checked: an officer may have taken it out meanwhile.
    PayoutItem.objects.filter(pk=i.pk, state__in=[I.NEW, I.PROBLEM]).update(
        bank_id=i.bank_id, checked_name=name, name_differs=bool(name) and not same_person(name, p.member.legal_name), note=note, state=I.PROBLEM if note else I.OK)


def recheck(b: PayoutBatch, item_id, bank_id: str = ""):
    i = b.items.select_related("payout__member").filter(pk=item_id, state=I.PROBLEM).first()
    if not i or b.status != B.READY:
        raise RoyaltyError("That line has already been dealt with.")
    if bank_id:
        if bank_id not in {x["id"] for x in banks()}:
            raise RoyaltyError("Choose a bank from the list.")
        i.bank_id = bank_id
    check_item(i)


# ------------------------------------------------------------------ before approval: take out, cancel
def _release(items):
    """Lines leave a run. A member's own request waits again; one an officer made from a statement goes away."""
    for i in items:
        PayoutItem.objects.filter(pk=i.pk).update(state=I.REMOVED)
        _back(i.payout)


def _back(p: PayoutRequest):
    if p.prepared_by_id:
        PayoutRequest.objects.filter(pk=p.pk, status__in=[P.REQUESTED, P.SENDING]).update(status=P.CANCELLED, processed_at=timezone.now())
    else:
        PayoutRequest.objects.filter(pk=p.pk, status=P.SENDING).update(status=P.REQUESTED)


def _locked(pk) -> PayoutBatch:
    b = PayoutBatch.objects.select_for_update().get(pk=pk)
    if b.status not in {B.CHECKING, B.READY}:
        raise RoyaltyError("This payment has already been approved or cancelled.")
    return b


@transaction.atomic
def remove(batch_id, item_id, actor, request=None):
    b = _locked(batch_id)
    i = b.items.select_related("payout__member").filter(pk=item_id, state__in=PayoutItem.LIVE).first()
    if not i:
        raise RoyaltyError("That line has already been dealt with.")
    _release([i])
    audit.log(actor, "payoutrun.remove", b, f"{i.payout.member.member_number} K{i.amount}", request)
    if not b.items.filter(state__in=PayoutItem.LIVE).exists():
        PayoutBatch.objects.filter(pk=b.pk).update(status=B.CANCELLED)


@transaction.atomic
def cancel(batch_id, actor, request=None):
    b = _locked(batch_id)
    _release(b.items.select_related("payout").filter(state__in=PayoutItem.LIVE))
    PayoutBatch.objects.filter(pk=b.pk).update(status=B.CANCELLED)
    audit.log(actor, "payoutrun.cancel", b, "", request)


# ------------------------------------------------------------------ approval
def fee_on(total: Decimal, percent: Decimal) -> Decimal:
    return (total * percent / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)


def lenco_balance() -> Decimal:
    try:
        return Decimal(str(call("GET", f"/accounts/{settings.LENCO_MAIN_ACCOUNT}/balance")["data"]["availableBalance"]))
    except (LencoError, KeyError, TypeError, InvalidOperation):
        raise RoyaltyError("Lenco did not give the account balance. Nothing was sent. Try again in a few minutes.") from None


def _check_code(actor, code: str):
    key = f"payout-code-{actor.pk}"
    cache.add(key, 0, 900)
    if cache.incr(key) > 5:
        raise RoyaltyError("Too many wrong codes. Wait 15 minutes and try again.")
    if not actor.totp_secret or not verify_totp_code(actor.totp_secret, re.sub(r"\D", "", str(code or ""))):
        raise RoyaltyError("That code is not right. Enter the 6 digits your authenticator app shows now.")
    cache.delete(key)


def approve(batch_id, actor, code: str, names_ok: bool = False, request=None) -> PayoutBatch:
    _need_on()
    if PayoutBatch.objects.filter(pk=batch_id, created_by=actor).exists():
        raise RoyaltyError("You prepared this payment, so another officer must approve it.")
    _check_code(actor, code)
    have = lenco_balance()
    midnight = datetime.combine(timezone.localdate(timezone=LUSAKA), time(), tzinfo=LUSAKA)
    with transaction.atomic():
        list(PayoutBatch.objects.select_for_update().filter(status__in=[B.READY, B.SENDING]).order_by("pk"))  # approvals go one at a time, so two cannot spend the same money
        b = _locked(batch_id)
        items = list(b.items.select_related("payout").filter(state__in=PayoutItem.LIVE))
        if b.status != B.READY or not items or any(i.state != I.OK for i in items):
            raise RoyaltyError("Some lines still need attention. Fix them or take them out first.")
        ids = [i.payout_id for i in items]
        if len(list(PayoutRequest.objects.select_for_update().filter(pk__in=ids, status=P.REQUESTED).order_by("pk"))) != len(ids):
            raise RoyaltyError("A request in this payment was cancelled. Cancel this payment and prepare it again.")
        if any(i.name_differs for i in items) and not names_ok:
            raise RoyaltyError("Confirm that you checked the names that differ.")
        total = sum((i.amount for i in items), ZERO)
        today = PayoutItem.objects.filter(batch__approved_at__gte=midnight, state__in=[I.OK, I.SENDING, I.PAID]).aggregate(t=Sum("amount"))["t"] or ZERO
        if total + today > settings.PAYOUT_DAILY_LIMIT:
            raise RoyaltyError(f"The limit is K{settings.PAYOUT_DAILY_LIMIT:,.2f} a day and K{today:,.2f} is already approved today. Take some members out, or pay the rest tomorrow.")
        on_the_way = PayoutItem.objects.filter(batch__status=B.SENDING, state__in=[I.OK, I.SENDING]).aggregate(t=Sum("amount"))["t"] or ZERO
        if have < total + fee_on(total, settings.SERVICE_FEE_PAYOUT_PERCENT) + on_the_way + shares.owed():
            raise RoyaltyError("The Lenco account does not hold enough for this payment and the charges already due from it. Nothing was sent.")
        PayoutRequest.objects.filter(pk__in=ids).update(status=P.SENDING)
        b.status, b.approved_by, b.approved_at, b.fee_percent = B.SENDING, actor, timezone.now(), settings.SERVICE_FEE_PAYOUT_PERCENT
        b.save(update_fields=["status", "approved_by", "approved_at", "fee_percent"])
        audit.log(actor, "payoutrun.approve", b, f"{len(items)} members, K{total}", request)
        transaction.on_commit(lambda: schedule(b.pk, 0, 2, 5, 15, 50))
    return b


# ------------------------------------------------------------------ sending
def _transfer(i: PayoutItem) -> dict:
    p = i.payout
    body = {"accountId": settings.LENCO_MAIN_ACCOUNT, "amount": float(i.amount), "reference": i.reference, "narration": "ZAMCOPS royalties", "country": "zm"}
    if p.method == "BANK":
        return call("POST", "/transfers/bank-account", {**body, "accountNumber": re.sub(r"\D", "", p.account_number), "bankId": i.bank_id})["data"]
    return call("POST", "/transfers/mobile-money", {**body, "phone": clean_phone(p.account_number), "operator": OPERATOR[p.method]})["data"]


@transaction.atomic
def _paid(i: PayoutItem, d: dict):
    try:
        cost = Decimal(str(d.get("fee") or 0))
    except InvalidOperation:
        cost = ZERO
    if not PayoutItem.objects.filter(pk=i.pk, state=I.SENDING).update(state=I.PAID, cost=cost, note=""):
        return
    p = PayoutRequest.objects.select_related("member__user").get(pk=i.payout_id)
    p.status, p.reference, p.processed_by, p.processed_at = P.PAID, i.reference, i.batch.approved_by, timezone.now()
    p.save(update_fields=["status", "reference", "processed_by", "processed_at"])
    audit.log(i.batch.approved_by, "payout.paid", p, f"{p.member.member_number} K{p.amount} ref {i.reference}")
    Notification.objects.create(user=p.member.user, title="Payout sent", body=f"K{p.amount:,.2f} was paid to your {METHOD_LABELS[p.method]} ({p.account_hint}). Reference {p.reference}.", url="/royalties")


@transaction.atomic
def _failed(i: PayoutItem, why: str):
    if PayoutItem.objects.filter(pk=i.pk, state=I.SENDING).update(state=I.FAILED, note=(why or "Lenco gave no reason")[:200]):
        _back(i.payout)


def send_item(i: PayoutItem):
    now, d = timezone.now(), None
    if i.state == I.SENDING:
        try:
            d = call("GET", f"/transfers/status/{i.reference}")["data"]
        except LencoError as e:
            # Not at Lenco: the request never arrived. Give a slow one time, then send again under the same reference.
            if e.status != 404 or i.asked_at > now - timedelta(minutes=2):
                return
    if d is None:
        # Claimed first, so two workers cannot both send, and a lost answer is always looked up.
        if not PayoutItem.objects.filter(pk=i.pk, state=i.state, asked_at=i.asked_at, batch__status=B.SENDING).update(state=I.SENDING, asked_at=now):
            return
        try:
            d = _transfer(i)
        except LencoError as e:
            log.warning("Payout %s: %s %s", i.reference, e.status, e)
            if e.sure and e.status not in {408, 429} and "duplicate" not in str(e).lower():
                _failed(i, str(e))
            return
        except ValueError as e:
            return _failed(i, str(e))
    if d.get("status") == "successful":
        _paid(i, d)
    elif d.get("status") == "failed":
        _failed(i, str(d.get("reasonForFailure") or ""))


def _finish(b: PayoutBatch):
    if b.items.filter(state__in=PayoutItem.LIVE).exists():
        return
    total = b.items.filter(state=I.PAID).aggregate(t=Sum("amount"))["t"] or ZERO
    if PayoutBatch.objects.filter(pk=b.pk, status=B.SENDING).update(status=B.DONE, finished_at=timezone.now(), service_fee=fee_on(total, b.fee_percent)):
        shares.schedule()


def run(batch_id: int):
    """The next step of one run, whatever it is. Safe to repeat."""
    b = PayoutBatch.objects.filter(pk=batch_id).first()
    if not b:
        return
    items = b.items.select_related("payout__member", "batch__approved_by")
    if b.status == B.CHECKING:
        for i in items.filter(state=I.NEW):
            check_item(i)
        if not b.items.filter(state=I.NEW).exists():
            PayoutBatch.objects.filter(pk=b.pk, status=B.CHECKING).update(status=B.READY)
    elif b.status == B.SENDING:
        for i in items.filter(state__in=[I.OK, I.SENDING]):
            send_item(i)
        _finish(b)


def run_all():
    for pk in PayoutBatch.objects.filter(status__in=[B.CHECKING, B.SENDING]).values_list("pk", flat=True):
        run(pk)


def schedule(batch_id: int, *minutes):
    if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        return
    from .tasks import run_payout_batch

    try:
        for m in minutes:
            run_payout_batch.apply_async((batch_id,), countdown=m * 60, retry=False, ignore_result=True)
    except Exception:  # the page has a button for it, and the nightly run follows up
        log.exception("Could not schedule payout run %s", batch_id)

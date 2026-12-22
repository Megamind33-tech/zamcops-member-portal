import csv
import io
import re
import uuid
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.memberships.models import Member
from apps.memberships.normalize import normalize_phone
from apps.zcore import audit
from apps.zcore.models import Notification

from .models import PayoutItem, PayoutRequest, RoyaltyEntry

ZERO = Decimal("0.00")
MAX_IMPORT_ROWS = 5000


class RoyaltyError(Exception):
    pass


def _money(v) -> Decimal:
    try:
        d = Decimal(str(v).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        raise RoyaltyError("Enter the amount as a number, for example 250.00.")
    if d.is_nan() or d.is_infinite() or d.as_tuple().exponent < -2:
        raise RoyaltyError("Use at most two decimal places.")
    return d.quantize(Decimal("0.01"))


def balance(member: Member) -> dict:
    """earned = everything posted to the member. collected = paid out to them. requested = waiting to be paid. available = what they can still ask for."""
    earned = member.royalty_entries.aggregate(t=Sum("amount"))["t"] or ZERO
    by = dict(member.payout_requests.values_list("status").annotate(t=Sum("amount")))
    collected = by.get(PayoutRequest.Status.PAID) or ZERO
    requested = (by.get(PayoutRequest.Status.REQUESTED) or ZERO) + (by.get(PayoutRequest.Status.SENDING) or ZERO)
    return {"earned": earned, "collected": collected, "requested": requested, "available": earned - collected - requested}


def current_quarter(today=None) -> tuple[int, int]:
    d = today or timezone.localdate()
    return d.year, (d.month - 1) // 3 + 1


def quarter_series(member: Member, n: int = 6, today=None) -> list[dict]:
    """The last `n` quarters up to and including this one, oldest first, zero-filled so a new member sees "Q4 2026: K0"."""
    y, q = current_quarter(today)
    periods = []
    for _ in range(n):
        periods.append((y, q))
        q -= 1
        if q == 0:
            y, q = y - 1, 4
    periods.reverse()
    sums = {(r["year"], r["quarter"]): r["t"] for r in member.royalty_entries.values("year", "quarter").annotate(t=Sum("amount"))}
    return [{"year": y, "quarter": q, "label": f"Q{q} {y}", "amount": sums.get((y, q), ZERO)} for y, q in periods]


def _check_period(year, quarter):
    try:
        year, quarter = int(year), int(quarter)
    except (TypeError, ValueError):
        raise RoyaltyError("Year and quarter must be numbers.")
    if not 1 <= quarter <= 4:
        raise RoyaltyError("The quarter must be 1, 2, 3 or 4.")
    y, _ = current_quarter()
    if not 2000 <= year <= y + 1:
        raise RoyaltyError(f"The year must be between 2000 and {y + 1}.")
    return year, quarter


@transaction.atomic
def post_entry(member: Member, year, quarter, amount, description: str, actor, *, work=None, batch: str = "", notify: bool = True) -> RoyaltyEntry:
    year, quarter = _check_period(year, quarter)
    amount = _money(amount)
    if amount == 0:
        raise RoyaltyError("The amount cannot be zero.")
    if not member.member_number:
        raise RoyaltyError("Royalties can only be posted to a member who has a ZAMCOPS number.")
    description = (description or "").strip()[:200]
    if amount < 0:
        if not description:
            raise RoyaltyError("A correction needs a reason in the description.")
        Member.objects.select_for_update().get(pk=member.pk)
        if balance(member)["available"] + amount < 0:
            raise RoyaltyError("That correction is larger than the member's available balance. Handle it with the finance lead.")
    e = RoyaltyEntry.objects.create(member=member, year=year, quarter=quarter, amount=amount, description=description, work=work, batch=batch, posted_by=actor)
    audit.log(actor, "royalty.post", e, f"{member.member_number} Q{quarter} {year} {amount}", batch=batch)
    if notify and amount > 0:
        Notification.objects.create(user=member.user, title="Royalties received", body=f"K{amount:,.2f} was added to your royalties for Q{quarter} {year}.", url="/royalties")
    return e


def import_csv(raw: bytes, actor) -> dict:
    """member_number,year,quarter,amount,description. All or nothing: if any row is wrong, nothing is posted and every problem is listed."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise RoyaltyError("The file is not UTF-8 text. Save it as CSV (UTF-8) and try again.")
    reader = csv.DictReader(io.StringIO(text))
    want = {"member_number", "year", "quarter", "amount"}
    cols = {(c or "").strip().lower() for c in (reader.fieldnames or [])}
    if not want <= cols:
        raise RoyaltyError("The first row must have the headings member_number, year, quarter, amount and (optionally) description.")
    rows, problems = [], []
    for i, row in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        if not any(row.values()):
            continue
        if len(rows) >= MAX_IMPORT_ROWS:
            raise RoyaltyError(f"A file can hold at most {MAX_IMPORT_ROWS} rows. Split it and import in parts.")
        m = Member.objects.filter(member_number__iexact=row.get("member_number", "")).first()
        if not m:
            problems.append({"row": i, "problem": f"No member with number “{row.get('member_number', '')}”."})
            continue
        try:
            year, quarter = _check_period(row.get("year"), row.get("quarter"))
            amount = _money(row.get("amount"))
            if amount == 0:
                raise RoyaltyError("The amount cannot be zero.")
            if amount < 0 and not row.get("description"):
                raise RoyaltyError("A correction needs a reason in the description.")
        except RoyaltyError as e:
            problems.append({"row": i, "problem": str(e)})
            continue
        rows.append((m, year, quarter, amount, row.get("description", "")))
    if problems:
        return {"posted": 0, "total": ZERO, "problems": problems[:50], "more": max(0, len(problems) - 50)}
    if not rows:
        raise RoyaltyError("The file has no rows to import.")
    batch = uuid.uuid4().hex[:12]
    total = ZERO
    with transaction.atomic():
        for m, year, quarter, amount, desc in rows:
            post_entry(m, year, quarter, amount, desc, actor, batch=batch)
            total += amount
        audit.log(actor, "royalty.import", None, f"{len(rows)} rows, K{total}", batch=batch)
    return {"posted": len(rows), "total": total, "problems": [], "more": 0, "batch": batch}


METHOD_LABELS = dict(PayoutRequest.Method.choices)


@transaction.atomic
def request_payout(member: Member, amount, method: str, account_name: str, account_number: str, bank_name: str = "") -> PayoutRequest:
    if not member.is_member:
        raise RoyaltyError("You can ask for a payout once your membership is complete.")
    if method not in METHOD_LABELS:
        raise RoyaltyError("Choose how you want to be paid.")
    account_name = (account_name or "").strip()
    if len(account_name) < 2:
        raise RoyaltyError("Enter the name on the account.")
    number = (account_number or "").strip()
    if method == "BANK":
        bank_name = (bank_name or "").strip()
        if not bank_name:
            raise RoyaltyError("Enter the bank's name.")
        if not re.fullmatch(r"[0-9 -]{6,30}", number):
            raise RoyaltyError("Enter the bank account number (digits only).")
    else:
        bank_name = ""
        number = normalize_phone(number)
        if not re.fullmatch(r"\+260[0-9]{9}", number):
            raise RoyaltyError("Enter a Zambian mobile number, for example 097 123 4567.")
    amount = _money(amount)
    Member.objects.select_for_update().get(pk=member.pk)  # one request at a time per member, so two taps cannot overdraw
    available = balance(member)["available"]
    if amount <= 0:
        raise RoyaltyError("Enter an amount greater than zero.")
    if amount > available:
        raise RoyaltyError(f"You can ask for at most K{available:,.2f} right now.")
    r = PayoutRequest.objects.create(member=member, amount=amount, method=method, account_name=account_name, account_number=number, bank_name=bank_name)
    audit.log(member.user, "payout.request", r, f"{member.member_number} K{amount}")
    return r


def _not_in_a_run(req: PayoutRequest):
    if req.items.filter(state__in=PayoutItem.LIVE).exists():
        raise RoyaltyError("ZAMCOPS is already preparing this payment.")


@transaction.atomic
def cancel_payout(req: PayoutRequest, member: Member) -> PayoutRequest:
    req = PayoutRequest.objects.select_for_update().get(pk=req.pk, member=member)
    if req.status != PayoutRequest.Status.REQUESTED:
        raise RoyaltyError("Only a request that is still waiting can be cancelled.")
    _not_in_a_run(req)
    req.status = PayoutRequest.Status.CANCELLED
    req.processed_at = timezone.now()
    req.save(update_fields=["status", "processed_at"])
    audit.log(member.user, "payout.cancel", req, member.member_number or "")
    return req


@transaction.atomic
def mark_paid(req: PayoutRequest, actor, reference: str) -> PayoutRequest:
    req = PayoutRequest.objects.select_for_update().get(pk=req.pk)
    if req.status != PayoutRequest.Status.REQUESTED:
        raise RoyaltyError("This request has already been dealt with.")
    _not_in_a_run(req)
    reference = (reference or "").strip()
    if not reference:
        raise RoyaltyError("Enter the payment reference from the mobile-money or bank confirmation.")
    req.status, req.reference, req.processed_by, req.processed_at = PayoutRequest.Status.PAID, reference[:80], actor, timezone.now()
    req.save(update_fields=["status", "reference", "processed_by", "processed_at"])
    audit.log(actor, "payout.paid", req, f"{req.member.member_number} K{req.amount} ref {reference[:40]}")
    Notification.objects.create(user=req.member.user, title="Payout sent", body=f"K{req.amount:,.2f} was paid to your {METHOD_LABELS[req.method]} ({req.account_hint}). Reference {req.reference}.", url="/royalties")
    return req


@transaction.atomic
def reject_payout(req: PayoutRequest, actor, reason: str) -> PayoutRequest:
    req = PayoutRequest.objects.select_for_update().get(pk=req.pk)
    if req.status != PayoutRequest.Status.REQUESTED:
        raise RoyaltyError("This request has already been dealt with.")
    _not_in_a_run(req)
    reason = (reason or "").strip()
    if not reason:
        raise RoyaltyError("Tell the member why the request was declined.")
    req.status, req.reject_reason, req.processed_by, req.processed_at = PayoutRequest.Status.REJECTED, reason, actor, timezone.now()
    req.save(update_fields=["status", "reject_reason", "processed_by", "processed_at"])
    audit.log(actor, "payout.reject", req, f"{req.member.member_number} K{req.amount}: {reason[:80]}")
    Notification.objects.create(user=req.member.user, title="Payout request declined", body=f"Your request for K{req.amount:,.2f} was declined: {reason} The amount is back in your available balance.", url="/royalties")
    return req

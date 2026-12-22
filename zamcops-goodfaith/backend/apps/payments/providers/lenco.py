"""Lenco (Zambia): mobile money from Airtel, MTN and Zamtel into the ZAMCOPS Lenco account.

Docs: https://lenco-api.readme.io/v2.0/reference/get-started. One Payment is exactly one Lenco collection, under the
payment's own reference: Lenco refuses a second collection with the same reference, so a repeated tap or a lost
answer can never charge a member twice.
"""
import hashlib
import hmac
import json
import logging
import re
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation

from django.conf import settings

from .base import Initiation, PaymentProvider, Verification

log = logging.getLogger(__name__)
OPERATORS = {"airtel": "Airtel", "mtn": "MTN", "zamtel": "Zamtel"}


def sandbox() -> bool:
    """Lenco's practice system: pretend money only."""
    return "sandbox" in settings.LENCO_API_URL


class LencoError(Exception):
    """Lenco answered and refused, or could not be reached. `sure` = nothing was started."""

    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status
        self.sure = 400 <= status < 500


def call(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        settings.LENCO_API_URL.rstrip("/") + path, method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {settings.LENCO_API_KEY}", "Content-Type": "application/json", "Accept": "application/json", "User-Agent": "MemberPortal/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as r:  # noqa: S310 - fixed https address from settings
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            message = json.loads(e.read()).get("message") or ""
        except (ValueError, AttributeError):
            message = ""
        raise LencoError(message or f"HTTP {e.code}", e.code) from None
    except (OSError, ValueError):
        raise LencoError("Lenco could not be reached.") from None
    if not isinstance(d, dict) or not d.get("status"):
        raise LencoError((d.get("message") if isinstance(d, dict) else "") or "Lenco gave an answer the portal does not understand.")
    return d


def clean_phone(value) -> str:
    """0977 123 456, +260977123456 or 260977123456 → 0977123456."""
    n = re.sub(r"\D", "", str(value or ""))
    n = "0" + n[3:] if n.startswith("260") and len(n) == 12 else n
    if not re.fullmatch(r"0[5-9]\d{8}", n):
        raise ValueError("Enter a Zambian mobile number, for example 0977 123 456.")
    return n


def read(d: dict) -> Verification:
    state = {"successful": "PAID", "failed": "FAILED"}.get(d.get("status"), "PENDING")
    try:
        amount = Decimal(str(d.get("amount")))
    except InvalidOperation:
        amount = Decimal("0")
    # Kept for finance. The payer's name and phone number are left out on purpose.
    raw = {k: d.get(k) for k in ("id", "lencoReference", "status", "type", "amount", "fee", "bearer", "currency", "completedAt", "settlementStatus")}
    return Verification(state=state, txn_id=str(d.get("id") or ""), amount=amount, currency=d.get("currency") or "", reason=d.get("reasonForFailure") or "", raw=raw)


class LencoProvider(PaymentProvider):
    @property
    def name(self):
        return "lenco-sandbox" if sandbox() else "lenco"

    def initiate(self, payment, return_url):
        # Nothing is charged yet: the member first gives a number and network on the portal's own page.
        return Initiation(provider_reference=payment.reference, redirect_url=f"{settings.PUBLIC_SITE_URL.rstrip('/')}/pay/{payment.reference}")

    def charge(self, reference: str, amount: Decimal, phone: str, operator: str) -> Verification:
        """Send the approval prompt to the member's phone."""
        d = call("POST", "/collections/mobile-money", {"amount": float(amount), "reference": reference, "phone": phone, "operator": operator, "country": "zm", "bearer": "merchant"})
        return read(d["data"])

    def status(self, reference: str) -> Verification:
        try:
            return read(call("GET", f"/collections/status/{reference}")["data"])
        except LencoError as e:
            return Verification(state="PENDING", raw={"not_found": e.status == 404})

    def verify(self, payment):
        return self.status(payment.reference) if payment.charge_sent_at else Verification(state="PENDING", raw={"not_found": True})

    def parse_webhook(self, body, headers):
        # Lenco's guide signs with the SHA-256 of the API token. Its dashboard also shows a webhook secret, and the guide
        # does not say how that one is used, so it is accepted as it is and hashed. Each needs a secret only Lenco and we hold.
        hashed = [hashlib.sha256(k.encode()).hexdigest() for k in (settings.LENCO_API_KEY, settings.LENCO_WEBHOOK_SECRET) if k]
        keys = hashed + [k for k in (settings.LENCO_WEBHOOK_SECRET,) if k]
        given = str(headers.get("X-Lenco-Signature", "")).encode()
        if not any(hmac.compare_digest(hmac.new(k.encode(), body, hashlib.sha512).hexdigest().encode(), given) for k in keys):
            log.warning("Lenco webhook refused: %s", "the signature does not match" if given else "no signature")
            return None
        try:
            d = json.loads(body)
            event, data = str(d["event"]), d["data"]
            if not event.startswith("collection."):
                return "", Verification(state="PENDING")  # genuine, but not about a payment
            return str(data["reference"]), read(data)
        except (ValueError, KeyError, TypeError, AttributeError):
            return None

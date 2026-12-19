import hashlib
import hmac
import json
import secrets
from decimal import Decimal

from django.conf import settings
from django.urls import reverse

from .base import Initiation, PaymentProvider, Verification


class MockProvider(PaymentProvider):
    """A stand-in gateway for development and tests. It keeps its own ledger
    (MockCharge) that only the mock gateway page can change, and `verify` reads
    that ledger — exactly the shape of a real provider's status API."""

    name = "mock"

    def initiate(self, payment, return_url):
        from payments.models import MockCharge

        charge, _ = MockCharge.objects.get_or_create(
            reference=payment.reference, defaults={"amount": payment.amount, "currency": payment.currency}
        )
        return Initiation(
            provider_reference=f"MOCK-{charge.pk}",
            redirect_url=reverse("payments:mock_gateway", args=[payment.reference]),
        )

    def verify(self, payment):
        from payments.models import MockCharge

        try:
            c = MockCharge.objects.get(reference=payment.reference)
        except MockCharge.DoesNotExist:
            return Verification(state="PENDING")
        state = {"PAID": "PAID", "FAILED": "FAILED"}.get(c.state, "PENDING")
        return Verification(
            state=state,
            txn_id=c.txn_id,
            amount=Decimal(c.amount),
            currency=c.currency,
            reason="Declined at the mock gateway" if state == "FAILED" else "",
            raw={"mock_charge": c.pk, "state": c.state},
        )

    # -- the gateway page the mock "hosts" ---------------------------------
    @staticmethod
    def settle(reference: str, succeed: bool):
        from payments.models import MockCharge

        c = MockCharge.objects.get(reference=reference)
        if c.state == "OPEN":
            c.state = "PAID" if succeed else "FAILED"
            c.txn_id = f"MTX-{secrets.token_hex(5).upper()}" if succeed else ""
            c.save()
        return c

    # -- webhook ------------------------------------------------------------
    @staticmethod
    def sign(body: bytes) -> str:
        return hmac.new(settings.PAYMENT_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()

    def parse_webhook(self, body, headers):
        secret = settings.PAYMENT_WEBHOOK_SECRET
        sig = headers.get("X-Signature", "")
        if not secret or not hmac.compare_digest(sig, self.sign(body)):
            return None
        try:
            d = json.loads(body)
            ref = d["reference"]
        except (ValueError, KeyError):
            return None
        return ref, Verification(
            state=d.get("state", "PENDING"),
            txn_id=d.get("txn_id", ""),
            amount=Decimal(str(d.get("amount", "0"))),
            currency=d.get("currency", ""),
            raw=d,
        )

"""The seam between ZAMCOPS and a Zambian payment provider.

To integrate a real gateway (mobile money, card, bank), subclass
`PaymentProvider`, implement three methods, and point settings.PAYMENT_PROVIDER at
it. Nothing in memberships/ or repertoire/ changes.
"""
from dataclasses import dataclass, field
from decimal import Decimal


@dataclass
class Initiation:
    provider_reference: str
    redirect_url: str = ""  # where to send the member to pay, if the gateway hosts the page
    instructions: str = ""  # or text to show (e.g. a USSD prompt was sent)


@dataclass
class Verification:
    """What the provider itself reports about a charge. Built ONLY from a
    server-to-server call or a signature-verified webhook — never from the
    browser's return to a success page."""

    state: str  # "PAID" | "FAILED" | "PENDING"
    txn_id: str = ""
    amount: Decimal = Decimal("0.00")
    currency: str = ""
    reason: str = ""
    raw: dict = field(default_factory=dict)


class PaymentProvider:
    name = "base"

    def initiate(self, payment, return_url: str) -> Initiation:
        raise NotImplementedError

    def verify(self, payment) -> Verification:
        """Ask the provider, server-side, what became of this payment."""
        raise NotImplementedError

    def parse_webhook(self, body: bytes, headers) -> "tuple[str, Verification] | None":
        """Validate a provider notification's signature and return
        (payment_reference, Verification), or None if it is not authentic."""
        raise NotImplementedError

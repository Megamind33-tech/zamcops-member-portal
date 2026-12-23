import secrets
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.zcore.models import Sequence


def new_reference() -> str:
    return f"ZP-{timezone.now():%Y%m%d}-{secrets.token_hex(3).upper()}"


class Payment(models.Model):
    """One thing a member owes ZAMCOPS. Success is only ever set by
    payments.services.confirm_payment after the PROVIDER has said so."""

    class Purpose(models.TextChoices):
        MEMBERSHIP_FIRST = "MEMBERSHIP_FIRST", "Membership registration"
        MEMBERSHIP_RENEWAL = "MEMBERSHIP_RENEWAL", "Membership renewal"
        CATALOGUE = "CATALOGUE", "Publisher catalogue registration"
        ACTIVATION = "ACTIVATION", "Activation fee"
        SONG = "SONG", "Song registration"
        ALBUM = "ALBUM", "Album registration"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SUCCEEDED = "SUCCEEDED", "Paid"
        FAILED = "FAILED", "Failed"
        CANCELLED = "CANCELLED", "Cancelled"
        PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED", "Partially refunded"
        REFUNDED = "REFUNDED", "Refunded"

    reference = models.CharField(max_length=30, unique=True, default=new_reference)
    member = models.ForeignKey("memberships.Member", on_delete=models.PROTECT, related_name="payments")
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    catalogue = models.ForeignKey("repertoire.CatalogueSubmission", null=True, blank=True, on_delete=models.PROTECT, related_name="payments")
    work = models.ForeignKey("repertoire.Work", null=True, blank=True, on_delete=models.PROTECT, related_name="payments")
    album = models.ForeignKey("repertoire.Album", null=True, blank=True, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    years = models.PositiveSmallIntegerField(default=1, help_text="Membership years this pays for.")
    blocks = models.PositiveSmallIntegerField(default=1, help_text="Songs and albums: how many blocks of 10 songs this pays for.")
    service_fee = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"), help_text="The part of the amount that is the portal service fee.")
    currency = models.CharField(max_length=3, default="ZMW")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    provider = models.CharField(max_length=60, blank=True)
    provider_reference = models.CharField(max_length=120, blank=True)
    failure_reason = models.CharField(max_length=240, blank=True)
    charge_sent_at = models.DateTimeField(null=True, blank=True, help_text="When the member was first asked to approve this on their phone.")
    created_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # Duplicate-payment protection: a member can have only ONE open payment
            # for a given purpose (and catalogue) at a time.
            models.UniqueConstraint(
                fields=["member", "purpose"],
                condition=models.Q(status="PENDING", catalogue__isnull=True, work__isnull=True, album__isnull=True),
                name="one_pending_payment_per_purpose",
            ),
            models.UniqueConstraint(
                fields=["member", "purpose", "catalogue"],
                condition=models.Q(status="PENDING", catalogue__isnull=False),
                name="one_pending_payment_per_catalogue",
            ),
            models.UniqueConstraint(fields=["work"], condition=models.Q(status="PENDING", work__isnull=False), name="one_pending_payment_per_work"),
            models.UniqueConstraint(fields=["album"], condition=models.Q(status="PENDING", album__isnull=False), name="one_pending_payment_per_album"),
        ]

    def __str__(self):
        return f"{self.reference} · {self.currency} {self.amount} · {self.get_status_display()}"

    @property
    def about(self) -> str:
        """The catalogue, song or album this pays for, if any."""
        if self.catalogue_id:
            return self.catalogue.name
        return self.work.title if self.work_id else self.album.title if self.album_id else ""

    @property
    def refunded_total(self) -> Decimal:
        return self.refunds.aggregate(t=models.Sum("amount"))["t"] or Decimal("0.00")

    @property
    def refundable(self) -> Decimal:
        return self.amount - self.refunded_total if self.status in {"SUCCEEDED", "PARTIALLY_REFUNDED"} else Decimal("0.00")


class Transaction(models.Model):
    """What the provider told us. One CHARGE per successful payment, one REFUND
    per refund. Finance reconciles these against the provider's statement."""

    class Kind(models.TextChoices):
        CHARGE = "CHARGE", "Charge"
        REFUND = "REFUND", "Refund"

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="transactions")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    provider = models.CharField(max_length=60)
    provider_txn_id = models.CharField(max_length=120)
    raw = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reconciled_at = models.DateTimeField(null=True, blank=True)
    reconciled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    statement_reference = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # A provider transaction can be applied to ONE payment, ever — so a
            # replayed webhook or a double click can never credit twice.
            models.UniqueConstraint(fields=["provider", "provider_txn_id", "kind"], name="uniq_provider_txn")
        ]

    def __str__(self):
        return f"{self.get_kind_display()} {self.amount} ({self.provider_txn_id})"


class Receipt(models.Model):
    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, related_name="receipt")
    number = models.CharField(max_length=20, unique=True)
    issued_at = models.DateTimeField(auto_now_add=True)

    @classmethod
    def issue(cls, payment: Payment) -> "Receipt":
        return cls.objects.create(payment=payment, number=f"RCP-{Sequence.next('receipt'):06d}")

    def __str__(self):
        return self.number


class Refund(models.Model):
    """A refund ZAMCOPS has made (outside this system) and is recording here."""

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reason = models.CharField(max_length=300)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    external_reference = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class TechFeeEntry(models.Model):
    """The portal service fee inside one successful payment. ZAMCOPS holds the money
    and pays these monthly; see payments/statements.py."""

    class Status(models.TextChoices):
        ACCRUED = "ACCRUED", "Accrued"
        REVERSED = "REVERSED", "Reversed (payment refunded)"

    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, related_name="tech_fee")
    member = models.ForeignKey("memberships.Member", on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    currency = models.CharField(max_length=3, default="ZMW")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACCRUED)
    accrued_at = models.DateTimeField(auto_now_add=True)
    reversed_at = models.DateTimeField(null=True, blank=True)
    settled_at = models.DateTimeField(null=True, blank=True)
    # The automatic move to the service fee account; see payments/shares.py.
    move_attempt = models.PositiveSmallIntegerField(default=1)
    move_asked_at = models.DateTimeField(null=True, blank=True)
    moved_at = models.DateTimeField(null=True, blank=True)
    move_reference = models.CharField(max_length=60, blank=True)
    move_cost = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    move_note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-accrued_at"]
        verbose_name_plural = "technology fee entries"


class ServiceFeeSettlement(models.Model):
    """ZAMCOPS paid one month's service fees, from its own account."""

    month = models.DateField(unique=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reference = models.CharField(max_length=120)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-month"]

    def __str__(self):
        return f"{self.month:%B %Y}: ZMW {self.amount}"


class MockCharge(models.Model):
    """The mock provider's own books — stands in for a real gateway's records so
    that verification is genuinely server-side even in development."""

    reference = models.CharField(max_length=30, unique=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3)
    state = models.CharField(max_length=10, default="OPEN")  # OPEN | PAID | FAILED
    txn_id = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

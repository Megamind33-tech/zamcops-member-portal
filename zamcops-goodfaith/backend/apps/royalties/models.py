"""Royalty ledger. ZAMCOPS finance officers post what was collected for a member each quarter; members see the balance and ask to be paid.
The system records and tracks. It never moves money: an officer pays by mobile money or bank and then marks the request paid."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q


class RoyaltyEntry(models.Model):
    """One credit (or a correcting debit) to a member's balance for a calendar quarter. Entries are never edited or deleted."""

    member = models.ForeignKey("memberships.Member", on_delete=models.PROTECT, related_name="royalty_entries")
    year = models.PositiveSmallIntegerField()
    quarter = models.PositiveSmallIntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2, help_text="Positive = collected for the member. Negative = a correction, with the reason in the description.")
    description = models.CharField(max_length=200, blank=True)
    work = models.ForeignKey("repertoire.Work", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    batch = models.CharField(max_length=40, blank=True, help_text="Set for rows that came from one CSV import.")
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year", "-quarter", "-id"]
        verbose_name_plural = "royalty entries"
        constraints = [
            models.CheckConstraint(condition=Q(quarter__gte=1, quarter__lte=4), name="royalty_quarter_1_4"),
            models.CheckConstraint(condition=~Q(amount=Decimal("0")), name="royalty_amount_not_zero"),
        ]

    @property
    def period(self) -> str:
        return f"Q{self.quarter} {self.year}"

    def __str__(self):
        return f"{self.member_id} {self.period} {self.amount}"


class PayoutRequest(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "REQUESTED", "Requested"
        PAID = "PAID", "Paid"
        REJECTED = "REJECTED", "Declined"
        CANCELLED = "CANCELLED", "Cancelled"

    class Method(models.TextChoices):
        MTN = "MTN_MOMO", "MTN Mobile Money"
        AIRTEL = "AIRTEL_MONEY", "Airtel Money"
        ZAMTEL = "ZAMTEL_MONEY", "Zamtel Money"
        BANK = "BANK", "Bank transfer"

    member = models.ForeignKey("memberships.Member", on_delete=models.PROTECT, related_name="payout_requests")
    heir = models.ForeignKey("memberships.Heir", null=True, blank=True, on_delete=models.PROTECT, related_name="payouts", help_text="Set when an estate's royalties are paid to an heir.")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=14, choices=Method.choices)
    account_name = models.CharField(max_length=120)
    account_number = models.CharField(max_length=40)
    bank_name = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.REQUESTED, db_index=True)
    reference = models.CharField(max_length=80, blank=True, help_text="The mobile-money or bank reference of the payment the officer made.")
    reject_reason = models.TextField(blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    processed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-requested_at"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="payout_amount_positive")]

    @property
    def account_hint(self) -> str:
        n = self.account_number
        return ("•••• " + n[-4:]) if len(n) > 4 else n

    def __str__(self):
        return f"payout {self.pk} {self.amount} {self.status}"

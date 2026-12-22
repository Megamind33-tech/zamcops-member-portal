"""Royalty ledger. ZAMCOPS finance officers post what was collected for a member each quarter; members see the balance and ask to be paid.
An officer pays by mobile money or bank and marks the request paid, or pays many at once from the Lenco account: see payouts.py."""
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
        SENDING = "SENDING", "Being sent"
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
    priority = models.BooleanField(default=False, help_text="Pay before the others.")
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", help_text="Set when an officer made this from a statement, not the member.")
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


class PayoutRelease(models.Model):
    """Money the finance officer has agreed may be paid to members. The distributions officer pays from it, never beyond it."""

    amount = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    closed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-id"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="release_amount_positive")]


class PayoutBatch(models.Model):
    """One payment run: many members paid from the Lenco account, out of money another officer released."""

    class Status(models.TextChoices):
        CHECKING = "CHECKING", "Checking names"
        READY = "READY", "Ready to pay"
        SENDING = "SENDING", "Sending"
        DONE = "DONE", "Finished"
        CANCELLED = "CANCELLED", "Cancelled"

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.CHECKING, db_index=True)
    release = models.ForeignKey(PayoutRelease, null=True, on_delete=models.PROTECT, related_name="runs")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    approved_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    # The portal service fee on what was paid, moved like any other: see payments/shares.py. Super administrators only.
    fee_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    service_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    move_attempt = models.PositiveSmallIntegerField(default=1)
    move_asked_at = models.DateTimeField(null=True)
    moved_at = models.DateTimeField(null=True)
    move_reference = models.CharField(max_length=60, blank=True)
    move_cost = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    move_note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-id"]
        verbose_name_plural = "payout batches"


class PayoutItem(models.Model):
    """One member in one run: one Lenco transfer, under its own reference."""

    class State(models.TextChoices):
        NEW = "NEW", "Checking"
        PROBLEM = "PROBLEM", "Needs attention"
        OK = "OK", "Ready"
        SENDING = "SENDING", "Sending"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Not paid"
        REMOVED = "REMOVED", "Taken out"

    LIVE = ["NEW", "PROBLEM", "OK", "SENDING"]

    batch = models.ForeignKey(PayoutBatch, on_delete=models.PROTECT, related_name="items")
    payout = models.ForeignKey(PayoutRequest, on_delete=models.PROTECT, related_name="items")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    state = models.CharField(max_length=10, choices=State.choices, default=State.NEW)
    reference = models.CharField(max_length=60, unique=True)
    bank_id = models.CharField(max_length=40, blank=True)
    checked_name = models.CharField(max_length=160, blank=True, help_text="The account holder's name, from Lenco.")
    name_differs = models.BooleanField(default=False)
    note = models.CharField(max_length=200, blank=True)
    asked_at = models.DateTimeField(null=True)
    cost = models.DecimalField(max_digits=8, decimal_places=2, default=0)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["payout"], condition=Q(state__in=["NEW", "PROBLEM", "OK", "SENDING"]), name="payout_in_one_run")]


class BankTransfer(models.Model):
    """Money sent from the payment account to ZAMCOPS's own bank account."""

    class State(models.TextChoices):
        SENDING = "SENDING", "On its way"
        PAID = "PAID", "Sent"
        FAILED = "FAILED", "Not sent"

    amount = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=200, blank=True)
    reference = models.CharField(max_length=40, unique=True)
    bank_id = models.CharField(max_length=40)
    bank_name = models.CharField(max_length=120)
    account_hint = models.CharField(max_length=20)
    state = models.CharField(max_length=10, choices=State.choices, default=State.SENDING)
    note_failed = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    asked_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    cost = models.DecimalField(max_digits=8, decimal_places=2, default=0)

    class Meta:
        ordering = ["-id"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="bank_transfer_amount_positive"),
                       models.UniqueConstraint(fields=["state"], condition=Q(state="SENDING"), name="one_bank_transfer_at_a_time")]

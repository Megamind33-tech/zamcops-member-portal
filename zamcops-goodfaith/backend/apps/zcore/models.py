from django.conf import settings
from django.db import models, transaction


class Sequence(models.Model):
    """Gap-free counters for membership numbers, work references and receipts."""

    name = models.CharField(max_length=60, primary_key=True)
    value = models.PositiveBigIntegerField(default=0)

    @classmethod
    def next(cls, name: str) -> int:
        with transaction.atomic():
            row, _ = cls.objects.select_for_update().get_or_create(name=name)
            row.value += 1
            row.save(update_fields=["value"])
            return row.value


class AuditLog(models.Model):
    """Append-only record of what staff (and the system) did. Never edited."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    actor_label = models.CharField(max_length=200, blank=True)  # survives account deletion
    action = models.CharField(max_length=80, db_index=True)
    object_type = models.CharField(max_length=80, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    summary = models.CharField(max_length=400, blank=True)
    data = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["object_type", "object_id"])]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.actor_label or 'system'} {self.action}"


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="zam_notifications")
    title = models.CharField(max_length=160)
    body = models.TextField(blank=True)
    url = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class Mailing(models.Model):
    """One email written by staff and sent to many members."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SENDING = "SENDING", "Sending"
        PAUSED = "PAUSED", "Paused"
        STOPPED = "STOPPED", "Stopped"
        DONE = "DONE", "Sent"

    subject = models.CharField(max_length=150)
    body = models.TextField()
    audience = models.CharField(max_length=20)
    chosen = models.JSONField(default=list, blank=True, help_text="Ids of the people picked from the group: users, or rights owners for an invitation. Empty: the whole group.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    problem = models.CharField(max_length=300, blank=True, help_text="Why sending paused.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True, help_text="When the sender last worked on it.")

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return self.subject


class MailingRecipient(models.Model):
    """Fixed when sending starts, so each person gets a mailing once at most."""

    class Status(models.TextChoices):
        WAITING = "WAITING", "Waiting"
        TAKEN = "TAKEN", "Being sent"
        SENT = "SENT", "Sent"
        FAILED = "FAILED", "Failed"
        SKIPPED = "SKIPPED", "Left out"

    mailing = models.ForeignKey(Mailing, on_delete=models.CASCADE, related_name="recipients")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    party = models.ForeignKey("wipo.WipoParty", null=True, blank=True, on_delete=models.SET_NULL, related_name="+", help_text="Invitations: a rights owner without an account.")
    email = models.EmailField()
    name = models.CharField(max_length=200)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.WAITING)
    error = models.CharField(max_length=200, blank=True)
    taken_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["mailing", "user"], name="uniq_mailing_user"), models.UniqueConstraint(fields=["mailing", "party"], name="uniq_mailing_party")]
        indexes = [models.Index(fields=["mailing", "status"]), models.Index(fields=["status", "taken_at"])]


class EmailOptOut(models.Model):
    """Someone who asked for no more mailings. Codes and receipts they ask for are still sent."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="email_opt_out")
    created_at = models.DateTimeField(auto_now_add=True)


class EmailStop(models.Model):
    """An address that asked for no more email before its owner had an account."""

    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

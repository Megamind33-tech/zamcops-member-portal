from django.conf import settings
from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models, transaction


class ZamUserManager(UserManager):
    """Accounts are identified by email; `username` just mirrors it."""

    def create_user(self, email, password=None, **extra):
        return self._make(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True)
        return self._make(email, password, **extra)

    def _make(self, email, password, **extra):
        email = self.normalize_email(email or "").strip().lower()
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=email, username=email, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user


class User(AbstractUser):
    """A person who signs in: a rights holder or a ZAMCOPS officer.

    What an officer may do is decided by Django groups (see core.roles), not by
    a flag on this row, so a role is a set of permissions and can be audited.
    """

    email = models.EmailField(unique=True)
    objects = ZamUserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        if not self.username:
            self.username = self.email
        super().save(*args, **kwargs)

    def role_names(self):
        if self.is_superuser:
            return ["SUPER_ADMIN"]
        return list(self.groups.values_list("name", flat=True))

    def has_role(self, name: str) -> bool:
        return self.is_superuser or self.groups.filter(name=name).exists()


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
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=160)
    body = models.TextField(blank=True)
    url = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

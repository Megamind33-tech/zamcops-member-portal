from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    ARTIST = "artist", "Artist"
    MANAGER = "manager", "Manager"
    FINANCE = "finance", "Finance"
    AR = "ar", "A&R"
    ADMIN = "admin", "Admin"
    MEMBER = "member", "ZAMCOPS member"
    STAFF = "staff", "ZAMCOPS officer"


class User(AbstractUser):
    """
    Custom user model carrying the role that drives RBAC across every module
    (Gap 5 — Role-Based Operations Security). Every permission check in the
    app should key off `role`, not Django's built-in is_staff/is_superuser,
    so that Artist/Manager/Finance/A&R boundaries stay enforced consistently.
    """

    role = models.CharField(max_length=16, choices=Role.choices, default=Role.ARTIST)
    totp_secret = models.CharField(max_length=32, blank=True, default="")
    is_2fa_enabled = models.BooleanField(default=False)
    backup_codes = models.JSONField(default=list, blank=True)
    closed_pages = models.JSONField(default=list, blank=True)  # staff pages a super administrator closed for this officer (zcore.access)

    helps_recovery = models.BooleanField(default=False)  # chosen by a super administrator to confirm officers who lose their password (accounts.recovery)

    @property
    def requires_2fa(self) -> bool:
        return self.role in {Role.MANAGER, Role.FINANCE, Role.ADMIN, Role.STAFF}

    @property
    def must_enable_2fa(self) -> bool:
        return self.requires_2fa and not self.is_2fa_enabled

    @property
    def shown_name(self) -> str:
        """What other people see: the person's name, or their email until they add one."""
        return self.get_full_name() or self.email or self.username

    def set_name(self, name) -> None:
        """Raises ValueError with a message for the person if it is not a name."""
        name = " ".join(str(name or "").split())
        if not 2 <= len(name) <= 80 or "@" in name or not any(c.isalpha() for c in name) or not name.isprintable():
            raise ValueError("Write the person's full name, up to 80 letters.")
        self.first_name, _, self.last_name = name.partition(" ")

    def __str__(self) -> str:
        return f"{self.username} ({self.role})"

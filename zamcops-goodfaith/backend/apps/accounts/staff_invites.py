"""A new officer's invitation: a link sent to their own email, where they choose a password. It works once and for a limited time,
and an older link stops working when a new one is sent. Two-factor is still set up before the console opens."""
from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator

from apps.zcore.mail_design import send_notice

from .models import User


class _Tokens(PasswordResetTokenGenerator):
    key_salt = "zamcops.staff-invite"


tokens = _Tokens()  # tied to the stored password, so choosing one, or sending another invitation, ends the link
DAYS = settings.PASSWORD_RESET_TIMEOUT // 86400


def is_invited(user) -> bool:
    """Added, but has not chosen a password yet."""
    return user.is_staff and user.is_active and not user.is_2fa_enabled and not user.has_usable_password()


def send(user, inviter, roles: list[str]) -> None:
    """Closes any earlier password or link of theirs. Raises OSError if the email could not be sent."""
    user.set_unusable_password()
    user.save(update_fields=["password"])
    link = f"{settings.PUBLIC_SITE_URL.rstrip('/')}/staff/welcome#{user.pk}.{tokens.make_token(user)}"  # after a #, so it is never sent to a server or kept in its logs
    work = f" Your work there: {', '.join(roles)}." if roles else ""
    send_notice(user.email or user.username, "Your ZAMCOPS staff account", f"Welcome, {user.shown_name}",
                f"{inviter.shown_name} has added you to the ZAMCOPS staff console.{work} Press the button to choose your password.",
                f"You will also need an authenticator app on your phone, such as Google Authenticator. The link works once, for {DAYS} days. "
                "It is only for you, so do not forward this email. If you do not work with ZAMCOPS, ignore it.",
                link=("Set up my account", link), foot="You get this because a ZAMCOPS administrator added this address as staff.")


def find(value) -> User | None:
    """The officer whose unused invitation this is."""
    pk, _, token = str(value or "").partition(".")
    user = User.objects.filter(pk=pk).first() if pk.isascii() and pk.isdigit() and len(pk) < 12 else None
    return user if user and is_invited(user) and tokens.check_token(user, token) else None

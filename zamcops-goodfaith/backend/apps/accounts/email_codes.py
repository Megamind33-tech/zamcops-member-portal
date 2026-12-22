"""Six-digit codes by email, for members who do not use an authenticator app, and the browsers they have already proved are theirs."""
import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core import signing
from django.core.cache import cache

from apps.zcore.mail_design import send_notice
from apps.zcore.ratelimit import hit

from .models import Role

MINUTES = 15
TRIES = 5
PER_HOUR = 5
DEVICE_DAYS = 90
DEVICE_SALT = "zamcops.device"


class CodeError(Exception):
    pass


def mask(email: str) -> str:
    user, _, host = email.partition("@")
    name, _, tld = host.rpartition(".")
    return f"{user[:1]}{'*' * max(len(user) - 1, 2)}@{name[:1]}{'*' * max(len(name) - 1, 2)}.{tld}"


# ------------------------------------------------------------------ the codes
def send(purpose: str, user, subject: str, heading: str, before: str, warning: str) -> str:
    """Emails a fresh code (replacing the last one for this purpose) and returns the masked address."""
    if not hit(f"code:{purpose}:{user.pk}", PER_HOUR, 3600):
        raise CodeError("Several codes were sent already. Use the newest one, or try again in an hour.")
    otp = f"{secrets.randbelow(10**6):06d}"
    to = user.email or user.username
    send_notice(to, subject, heading, before, f"It works for {MINUTES} minutes. {warning}", code=otp)
    key = f"code:{purpose}:{user.pk}"
    cache.set(f"{key}:tries", 0, MINUTES * 60)
    cache.set(key, make_password(otp), MINUTES * 60)
    return mask(to)


def check(purpose: str, user, otp: str) -> None:
    """Raises CodeError unless this is the code we sent. A right code works once."""
    key = f"code:{purpose}:{user.pk}"
    stored = cache.get(key)
    try:
        tries = cache.incr(f"{key}:tries")  # counted before checking, so many guesses at once cannot slip past the limit
    except ValueError:
        stored = None
    if not stored:
        raise CodeError("That code has expired. Ask for a new one.")
    if tries > TRIES:
        cache.delete(key)
        raise CodeError("Too many wrong codes. Ask for a new one.")
    if not check_password("".join(str(otp or "").split()), stored):
        raise CodeError("That code is not right. Check the email and try again.")
    cache.delete(key)


# ------------------------------------------------------------------ browsers already proved
def _cookie(user) -> str:
    return f"zamcops_device_{user.pk}"


def trust_device(response, user):
    """Remember this browser for this member. A new password forgets every browser."""
    value = signing.dumps([user.pk, user.get_session_auth_hash()[:24]], salt=DEVICE_SALT)
    response.set_cookie(_cookie(user), value, max_age=DEVICE_DAYS * 86400, httponly=True, secure=not settings.DEBUG, samesite="Lax", path="/")
    return response


def is_trusted(request, user) -> bool:
    try:
        value = signing.loads(request.COOKIES.get(_cookie(user), ""), salt=DEVICE_SALT, max_age=DEVICE_DAYS * 86400)
    except signing.BadSignature:
        return False
    return value == [user.pk, user.get_session_auth_hash()[:24]]


def needs_code(request, user) -> bool:
    """A member signing in on a phone or computer we have not seen. Officers use an authenticator app instead."""
    from apps.zcore.mailing import ready

    return (settings.LOGIN_EMAIL_CODES and user.role == Role.MEMBER and not user.is_staff and "@" in user.email
            and not user.email.endswith(".invalid") and ready() and not is_trusted(request, user))

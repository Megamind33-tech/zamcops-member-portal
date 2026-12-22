"""An officer's lost password takes two people: the officer, with a code from their own email, and a senior officer,
who gets a different code, checks it is really them asking, and passes it on. The authenticator app is still asked for at sign-in."""
import logging
import secrets

from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.db.models import Q
from django.utils import timezone

from apps.zcore.mail_design import send_notice
from apps.zcore.ratelimit import hit
from apps.zcore.roles import GENERAL_MANAGER, ROLE_LABELS

from .email_codes import TRIES, CodeError
from .models import User

log = logging.getLogger(__name__)
MINUTES = 60  # long enough to find the senior officer and speak to them
PER_HOUR = 3


def _officers():
    return User.objects.filter(is_active=True, is_staff=True, is_2fa_enabled=True, email__contains="@").exclude(email__endswith=".invalid")


def seniors():
    """Super administrators, general managers, and officers a super administrator has chosen."""
    return _officers().filter(Q(is_superuser=True) | Q(groups__name=GENERAL_MANAGER) | Q(helps_recovery=True)).distinct()


def helpers(user) -> list[User]:
    """Who gets the second code: every other senior officer, or, if this is the only one, the other officers."""
    others = lambda qs: list(qs.exclude(pk=user.pk).exclude(email__iexact=user.email or user.username))  # noqa: E731
    return others(seniors()) or others(_officers())


def _title(u) -> str:
    if u.is_superuser:
        return ROLE_LABELS["SUPER_ADMIN"]
    names = set(u.groups.values_list("name", flat=True))
    return next((ROLE_LABELS[r] for r in (GENERAL_MANAGER, *ROLE_LABELS) if r in names), "Officer")


def begin(user) -> str:
    """The officer has proved their own email. Returns the ticket for the rest of this recovery."""
    ticket = secrets.token_urlsafe(32)
    cache.set(f"recover:{ticket}", user.pk, MINUTES * 60)
    return ticket


def who(ticket) -> User | None:
    pk = cache.get(f"recover:{ticket}") if ticket else None
    return User.objects.filter(pk=pk, is_active=True, is_staff=True, is_2fa_enabled=True).first() if pk else None


def ask(ticket, user) -> list[str]:
    """Emails each helper a code of their own, so the record shows whose was used. Returns their titles, never names or addresses."""
    people = helpers(user)
    if not people:
        raise CodeError("There is no other officer who can confirm it is you. Contact the people who run the portal.")
    if not hit(f"recover:{user.pk}", PER_HOUR, 3600):
        raise CodeError("Codes were sent already. Use the newest one, or try again in an hour.")
    codes, reached, taken = {}, [], set()
    email = user.email or user.username
    person = user.shown_name if user.shown_name == email else f"{user.shown_name} ({email})"
    for h in people:
        while (otp := f"{secrets.randbelow(10**6):06d}") in taken:
            pass
        taken.add(otp)
        try:
            send_notice(h.email, f"{user.shown_name} asks to recover a password", f"Is it really {user.shown_name}?",
                        f"Someone using the ZAMCOPS staff account of {person} has lost the password and needs your code to choose a new one. "
                        "Speak to them in person, or call them on a number you already have. Give the code only if you are sure it is them.",
                        f"It works for {MINUTES} minutes. Never give it to anyone outside ZAMCOPS, or by replying to an email. "
                        "If they did not ask for it, keep the code to yourself and tell a super administrator: someone else may be reading their email.",
                        code=otp, foot="You get this because you help ZAMCOPS officers who lose their password.")
        except OSError:
            log.exception("Recovery code to officer %s", h.pk)
            continue
        codes[h.pk] = make_password(otp)
        reached.append(_title(h))
    if not codes:
        raise OSError("no helper reached")
    cache.set(f"recover:{ticket}:tries", 0, MINUTES * 60)
    cache.set(f"recover:{ticket}:codes", codes, MINUTES * 60)
    cache.set(f"recover:{ticket}", user.pk, MINUTES * 60)
    return sorted(set(reached))


def check(ticket, user, otp) -> User:
    """The helper whose code this is. Raises CodeError for any other code."""
    codes = cache.get(f"recover:{ticket}:codes")
    try:
        tries = cache.incr(f"recover:{ticket}:tries")
    except ValueError:
        codes = None
    if not codes:
        raise CodeError("That code has expired. Start again.")
    if tries > TRIES:
        cache.delete(f"recover:{ticket}:codes")
        raise CodeError("Too many wrong codes. Start again.")
    otp = "".join(str(otp or "").split())
    pk = next((pk for pk, stored in codes.items() if check_password(otp, stored)), None)
    helper = next((h for h in helpers(user) if h.pk == pk), None)  # not if they were suspended since
    if helper is None:
        raise CodeError("That is not the code we sent to the senior officer. Check it with them and try again.")
    return helper


def finish(ticket, user, helper) -> None:
    cache.delete_many([f"recover:{ticket}", f"recover:{ticket}:codes", f"recover:{ticket}:tries"])
    when = timezone.localtime().strftime("%d %B %Y, %H:%M")
    for to in {user.email or user.username, helper.email}:
        try:
            send_notice(to, "A ZAMCOPS staff password was changed", "A password was changed",
                        f"{user.shown_name} chose a new password on {when}, confirmed with the code sent to {helper.shown_name}.",
                        "If this is wrong, tell a super administrator at once so they can suspend the account.", foot="You get this because you are a ZAMCOPS officer.")
        except OSError:
            log.exception("Password change notice")

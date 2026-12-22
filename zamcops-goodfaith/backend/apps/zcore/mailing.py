"""Bulk email to members: who gets it, what it looks like, and sending it within the provider's daily limit."""
import smtplib
import time
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import transaction
from django.utils import timezone
from django.utils.html import escape, linebreaks, urlize

from . import audit
from .models import EmailOptOut, Mailing, MailingRecipient

AUDIENCES = {
    "all": "Every member in the portal",
    "active": "Active members",
    "unpaid": "Members who have not paid their registration fee",
    "composers": "Composers",
    "authors": "Authors",
    "publishers": "Music publishers",
}
RESERVED = 50  # sends a day kept free for sign-in and link codes
BATCH = 50
STALLED = timedelta(minutes=45)
SALT = "zamcops.mail.optout"
R = MailingRecipient.Status


class MailingError(Exception):
    pass


def ready() -> bool:
    return not settings.EMAIL_BACKEND.endswith("console.EmailBackend")


def daily_limit() -> int | None:
    """Mailing emails allowed in any 24 hours; None when the plan has no daily limit."""
    n = settings.EMAIL_DAILY_LIMIT
    return None if n <= 0 else max(n - RESERVED, n // 2)


def left_today() -> int | None:
    limit = daily_limit()
    if limit is None:
        return None
    used = MailingRecipient.objects.filter(status__in=[R.SENT, R.TAKEN], taken_at__gte=timezone.now() - timedelta(hours=24)).count()
    return max(limit - used, 0)


def audience(key: str):
    from apps.memberships.models import Member

    if key not in AUDIENCES:
        raise MailingError("Choose who should get this email.")
    S = Member.Status
    qs = (Member.objects.filter(user__is_active=True, user__email_opt_out__isnull=True)
          .exclude(status__in=[S.DECEASED, S.SUSPENDED, S.REJECTED]).exclude(email="").exclude(email__endswith=".invalid"))
    if key == "active":
        qs = qs.filter(status=S.ACTIVE)
    elif key == "unpaid":
        qs = qs.filter(fee_paid_at__isnull=True)
    elif key != "all":
        qs = qs.filter(category=key[:-1].upper())
    return qs


# ------------------------------------------------------------------ the message
def token(user_id: int) -> str:
    return signing.dumps(user_id, salt=SALT)


def read_token(value: str) -> int | None:
    try:
        return int(signing.loads(value, salt=SALT))
    except (signing.BadSignature, TypeError, ValueError):
        return None


def build(m: Mailing, user_id: int, email: str, name: str, connection=None, test=False) -> EmailMultiAlternatives:
    site = settings.PUBLIC_SITE_URL.rstrip("/")
    t = token(user_id)
    page = f"{site}/unsubscribe?t={t}"
    text = m.body.replace("{name}", name)
    foot = "You get this because you have a ZAMCOPS member portal account."
    html = f"""<!doctype html><html><body style="margin:0;background:#f2f4f3;font-family:Arial,Helvetica,sans-serif;color:#13211b">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background:#ffffff">
<tr><td style="padding:24px 28px;border-bottom:6px solid #ff6a00"><img src="{escape(site)}/brand/zamcops-wordmark.png" alt="ZAMCOPS" width="153" height="36" style="display:block;border:0"></td></tr>
<tr><td style="padding:28px;font-size:16px;line-height:1.6">{linebreaks(urlize(text, nofollow=False, autoescape=True))}</td></tr>
<tr><td style="padding:20px 28px;background:#0a4a32;color:#ffffff;font-size:13px;line-height:1.6">Zambian Music Copyright Protection Society<br>{foot}<br><a href="{escape(page)}" style="color:#ffffff">Stop these emails</a></td></tr>
</table></td></tr></table></body></html>"""
    return EmailMultiAlternatives(
        ("[Test] " if test else "") + m.subject, f"{text}\n\n--\nZambian Music Copyright Protection Society\n{foot}\nStop these emails: {page}",
        settings.DEFAULT_FROM_EMAIL, [email], reply_to=[settings.EMAIL_REPLY_TO], connection=connection, alternatives=[(html, "text/html")],
        headers={"List-Unsubscribe": f"<{site}/api/zam/unsubscribe/?t={t}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"})


# ------------------------------------------------------------------ what staff do
def save_draft(m: Mailing | None, user, data, request=None) -> Mailing:
    if m and m.status != Mailing.Status.DRAFT:
        raise MailingError("This email has already been sent, so it cannot be changed.")
    subject = " ".join(str(data.get("subject") or "").split())
    body = str(data.get("body") or "").replace("\r\n", "\n").strip()
    if not subject or len(subject) > 150:
        raise MailingError("Write a subject of up to 150 characters.")
    if not body or len(body) > 20000:
        raise MailingError("Write a message of up to 20,000 characters.")
    key = str(data.get("audience") or "")
    audience(key)
    m = m or Mailing(created_by=user)
    m.subject, m.body, m.audience = subject, body, key
    m.save()
    return m


def send_test(m: Mailing, user):
    if not ready():
        raise MailingError("Email is not connected on the server yet.")
    try:
        build(m, user.pk, user.email, user.get_full_name() or user.email, test=True).send()
    except (smtplib.SMTPException, OSError) as e:
        raise MailingError(f"The email provider did not accept it: {_why(e)}") from e


def start(m: Mailing, user, count, request=None) -> Mailing:
    """Fix the list of people and start sending. `count` is the number the officer saw and agreed to."""
    if not ready():
        raise MailingError("Email is not connected on the server yet.")
    with transaction.atomic():
        m = Mailing.objects.select_for_update().get(pk=m.pk)
        if m.status != Mailing.Status.DRAFT:
            raise MailingError("This email has already been sent.")
        people = list(audience(m.audience).values_list("user_id", "email", "legal_name"))
        if not people:
            raise MailingError("Nobody is in that group.")
        if str(count) != str(len(people)):
            raise MailingError(f"The group changed: it is now {len(people)} people. Check and send again.")
        MailingRecipient.objects.bulk_create([MailingRecipient(mailing=m, user_id=u, email=e, name=n) for u, e, n in people], batch_size=500)
        m.status, m.sent_by, m.started_at, m.checked_at = Mailing.Status.SENDING, user, timezone.now(), timezone.now()
        m.save()
        audit.log(user, "email.send", m, f"Sent “{m.subject}” to {len(people)} people ({AUDIENCES[m.audience]})", request, count=len(people))
        _queue(m)
    return m


def stalled(m: Mailing) -> bool:
    return m.status == Mailing.Status.SENDING and (not m.checked_at or m.checked_at < timezone.now() - STALLED)


def resume(m: Mailing, user, request=None) -> Mailing:
    with transaction.atomic():
        m = Mailing.objects.select_for_update().get(pk=m.pk)
        if m.status not in (Mailing.Status.PAUSED, Mailing.Status.STOPPED) and not stalled(m):
            raise MailingError("This email is not paused.")
        m.status, m.problem, m.checked_at, m.finished_at = Mailing.Status.SENDING, "", timezone.now(), None
        m.save()
        audit.log(user, "email.resume", m, f"Continued sending “{m.subject}”", request)
        _queue(m)
    return m


def stop(m: Mailing, user, request=None) -> Mailing:
    if not Mailing.objects.filter(pk=m.pk, status__in=[Mailing.Status.SENDING, Mailing.Status.PAUSED]).update(status=Mailing.Status.STOPPED, problem=""):
        raise MailingError("This email is not being sent.")
    audit.log(user, "email.stop", m, f"Stopped sending “{m.subject}”", request)
    m.refresh_from_db()
    return m


def set_opt_out(user_id: int, out: bool):
    if out:
        EmailOptOut.objects.get_or_create(user_id=user_id)
    else:
        EmailOptOut.objects.filter(user_id=user_id).delete()


# ------------------------------------------------------------------ the background sender
def _queue(m: Mailing):
    from .tasks import send_mailing

    transaction.on_commit(lambda: send_mailing.delay(m.pk))


def _why(e: Exception) -> str:
    code = getattr(e, "smtp_code", None)
    msg = getattr(e, "smtp_error", b"")
    msg = msg.decode("utf-8", "replace") if isinstance(msg, bytes) else str(msg)
    return " ".join(f"{code or ''} {msg}".split())[:200] or "no answer from the mail server"


def run(mailing_id: int) -> str:
    """Send until everyone is done, the day's limit is reached, or the provider refuses. Returns "wait" when the rest must go later."""
    M = Mailing.Status
    me = MailingRecipient.objects.filter(mailing_id=mailing_id)
    # Taken long ago and never finished: the server stopped mid-send. It may have gone out, so it is not sent again.
    me.filter(status=R.TAKEN, taken_at__lt=timezone.now() - timedelta(minutes=30)).update(status=R.FAILED, error="Sending was interrupted. It may have arrived.")
    while True:
        if not Mailing.objects.filter(pk=mailing_id, status=M.SENDING).update(checked_at=timezone.now()):
            return "stopped"
        m = Mailing.objects.get(pk=mailing_id)
        me.filter(status=R.WAITING, user__email_opt_out__isnull=False).update(status=R.SKIPPED)
        left = left_today()
        rows = list(me.filter(status=R.WAITING)[: BATCH if left is None else min(BATCH, left)])
        if not rows:
            if me.filter(status=R.WAITING).exists():
                return "wait"
            if not me.filter(status=R.TAKEN).exists():
                Mailing.objects.filter(pk=mailing_id, status=M.SENDING).update(status=M.DONE, finished_at=timezone.now())
            return "done"
        conn = get_connection()
        try:
            conn.open()
            for r in rows:
                if not MailingRecipient.objects.filter(pk=r.pk, status=R.WAITING).update(status=R.TAKEN, taken_at=timezone.now()):
                    continue
                began = time.monotonic()
                mine = MailingRecipient.objects.filter(pk=r.pk)
                try:
                    build(m, r.user_id, r.email, r.name, conn).send()
                    mine.update(status=R.SENT)
                except smtplib.SMTPRecipientsRefused as e:
                    code, msg = next(iter(e.recipients.values()), (0, b""))
                    if 400 <= code < 500:  # "try later" or over the limit: not this person's fault
                        mine.update(status=R.WAITING, taken_at=None)
                        raise smtplib.SMTPResponseException(code, msg) from e
                    mine.update(status=R.FAILED, error="The address was refused.")
                except Exception:
                    mine.update(status=R.WAITING, taken_at=None)
                    raise
                time.sleep(max(1 / max(settings.EMAIL_PER_SECOND, 1) - (time.monotonic() - began), 0))
        except (smtplib.SMTPException, OSError) as e:
            Mailing.objects.filter(pk=mailing_id, status=M.SENDING).update(status=M.PAUSED, problem=f"The email provider stopped accepting mail: {_why(e)}"[:300])
            return "paused"
        finally:
            try:
                conn.close()
            except (smtplib.SMTPException, OSError):
                pass

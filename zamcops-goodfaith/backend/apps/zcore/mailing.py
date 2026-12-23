"""Bulk email to members: who gets it, what it looks like, and sending it within the provider's daily limit."""
import smtplib
import time
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.html import escape, linebreaks, urlize

from . import audit
from .mail_design import SOCIETY, frame
from .models import EmailOptOut, EmailStop, Mailing, MailingRecipient

AUDIENCES = {
    "all": "Every member in the portal",
    "active": "Active members",
    "unpaid": "Members who have not paid their registration fee",
    "composers": "Composers",
    "authors": "Authors",
    "publishers": "Music publishers",
    "unclaimed": "Added by ZAMCOPS from a list, account not opened yet",
    "invite": "Invitation: ZAMCOPS members with no portal account yet",
    "remind": "Reminder: invited over 7 days ago, still not opened",
}
INVITES = ("invite", "remind")  # people from WIPO Connect, who have no account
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

    if key not in AUDIENCES or key in INVITES:
        raise MailingError("Choose who should get this email.")
    S = Member.Status
    qs = (Member.objects.filter(user__is_active=True, user__email_opt_out__isnull=True)
          .exclude(status__in=[S.DECEASED, S.SUSPENDED, S.REJECTED]).exclude(email="").exclude(email__endswith=".invalid")
          .exclude(email__in=EmailStop.objects.values("email")))
    if key == "active":
        qs = qs.filter(status=S.ACTIVE)
    elif key == "unpaid":
        qs = qs.filter(fee_paid_at__isnull=True)
    elif key == "unclaimed":
        qs = qs.filter(legacy_import=True, user__password__startswith="!")
    elif key != "all":
        qs = qs.filter(category=key[:-1].upper())
    return qs


def sizes() -> dict:
    """How many people each group has now, and how the invitations stand."""
    from apps.wipo.invites import survey

    s = survey()
    n = {k: len(s[k]) if k in INVITES else audience(k).count() for k in AUDIENCES}
    return {"audiences": n, "invites": {k: v for k, v in s.items() if k not in INVITES}}


def group(key: str) -> list[tuple[int, str, str, str]]:
    """Everyone a group would reach now, by name: (id, name, email, number). The id is a rights owner's for an invitation, else a user's."""
    if key in INVITES:
        from apps.wipo.invites import survey

        people = [(p.party_id, p.name, p.email, p.ipi or p.wipo_id) for p in survey()[key]]
    else:
        people = [(u, n, e, no or "") for u, e, n, no in audience(key).values_list("user_id", "email", "legal_name", "member_number")]
    return sorted(people, key=lambda p: p[1].casefold())


def _recipients(m: Mailing) -> list[MailingRecipient]:
    which = "party_id" if m.audience in INVITES else "user_id"
    picked = set(m.chosen)
    return [MailingRecipient(mailing=m, email=e, name=n, **{which: i}) for i, n, e, _ in group(m.audience) if not picked or i in picked]


# ------------------------------------------------------------------ the message
def token(user_id: int) -> str:
    return signing.dumps(user_id, salt=SALT)


def party_token(party_id: int) -> str:
    return signing.dumps({"party": party_id}, salt=SALT)


def read_token(value: str) -> int | dict | None:
    """A user id, or {"party": id} for someone invited who has no account."""
    try:
        v = signing.loads(value, salt=SALT)
        return {"party": int(v["party"])} if isinstance(v, dict) else int(v)
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        return None


STEPS = ("Press the button. Your number is already filled in, so press “Send me a code”.",
         "Type the 6-digit code we email you, and choose a password. Your account is open.")
CARE = "ZAMCOPS will never phone or message you to ask for your password or your code."


def _invitation(who) -> tuple[str, str]:
    """The person's own numbers, the button and the two steps, the same in every invitation. Returns (html, text)."""
    from urllib.parse import quote

    link = f"{settings.PUBLIC_SITE_URL.rstrip('/')}/open-account?code={quote(who.wipo_id or who.ipi)}"
    rows = [(k, v) for k, v in (("Your IPI number", who.ipi), ("Your WIPO Connect ID", who.wipo_id)) if v]
    cells = "".join(f'<tr><td style="padding:14px 18px 2px;font-size:14px">{escape(k)}</td></tr><tr><td style="padding:0 18px 14px;font-size:22px;font-weight:bold">{escape(v)}</td></tr>' for k, v in rows)
    steps = "".join(f'<li style="margin:0 0 10px">{escape(x)}</li>' for x in STEPS)
    html = (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:8px 0 24px;background:#e3f3ea;color:#0a4a32">{cells}</table>'
            f'<p style="margin:0 0 24px"><a href="{escape(link)}" style="display:inline-block;padding:16px 28px;background:#0a4a32;color:#ffffff;font-size:18px;font-weight:bold;text-decoration:none">Open my account</a></p>'
            f'<h2 style="margin:0 0 12px;font-size:19px">2 steps</h2><ol style="margin:0 0 16px;padding-left:22px">{steps}</ol>'
            f'<p style="margin:0;font-size:14px">{escape(CARE)}</p>')
    text = "\n\n".join(["\n".join(f"{k}: {v}" for k, v in rows), f"Open my account: {link}", "\n".join(f"{i}. {x}" for i, x in enumerate(STEPS, 1)), CARE])
    return html, text


def build(m: Mailing, user_id: int | None, email: str, name: str, connection=None, test=False, party=None) -> EmailMultiAlternatives:
    site = settings.PUBLIC_SITE_URL.rstrip("/")
    t = token(user_id) if user_id else party_token(party.pk)
    page = f"{site}/unsubscribe?t={t}"
    text = m.body.replace("{name}", name)
    foot = "You get this because you have a ZAMCOPS member portal account."
    inner = linebreaks(urlize(text, nofollow=False, autoescape=True))
    if m.audience in INVITES:
        from apps.wipo.invites import Invitee, numbers

        # a test shows made-up numbers, never a real member's
        card, plain = _invitation(numbers(party) if party else Invitee(0, "", name, "00000000000", "133-00000-R"))
        foot = "You get this because ZAMCOPS holds this address for you as a member."
        inner, text = inner + card, f"{text}\n\n{plain}"
    html = frame(inner, f'{foot}<br><a href="{escape(page)}" style="color:#ffffff">Stop these emails</a>')
    return EmailMultiAlternatives(
        ("[Test] " if test else "") + m.subject, f"{text}\n\n--\n{SOCIETY}\n{foot}\nStop these emails: {page}",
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
    if key not in INVITES:
        audience(key)
    chosen = data.get("chosen") or []
    if not isinstance(chosen, list) or len(chosen) > 5000 or not all(type(i) is int for i in chosen):
        raise MailingError("Pick the people again.")
    m = m or Mailing(created_by=user)
    m.subject, m.body, m.audience, m.chosen = subject, body, key, sorted(set(chosen))
    m.save()
    return m


def send_test(m: Mailing, user):
    if not ready():
        raise MailingError("Email is not connected on the server yet.")
    try:
        build(m, user.pk, user.email, user.get_full_name() or user.email, test=True).send()
    except (smtplib.SMTPException, OSError) as e:
        raise MailingError(f"The email provider did not accept it: {_why(e)}") from e


def start(m: Mailing, user, count, request=None, limit=None) -> Mailing:
    """Fix the list of people and start sending. `count` is the size of the group the officer saw; `limit` sends to the first so many."""
    if not ready():
        raise MailingError("Email is not connected on the server yet.")
    with transaction.atomic():
        if m.audience in INVITES:  # one at a time, so two officers sending together never pick the same people
            list(Mailing.objects.select_for_update().filter(audience__in=INVITES).order_by("pk").values_list("pk", flat=True))
        m = Mailing.objects.select_for_update().get(pk=m.pk)
        if m.status != Mailing.Status.DRAFT:
            raise MailingError("This email has already been sent.")
        people = _recipients(m)
        if not people:
            raise MailingError("The people you picked can no longer get this email." if m.chosen else "Nobody is in that group.")
        if str(count) != str(len(people)):
            raise MailingError(f"The list changed: it is now {len(people)} people. Check and send again.")
        if limit not in (None, ""):
            if not str(limit).isdigit() or int(limit) < 1:
                raise MailingError("Write how many people to send to now.")
            people = people[: int(limit)]
        MailingRecipient.objects.bulk_create(people, batch_size=500)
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
        from apps.accounts.models import User

        EmailStop.objects.filter(email__in=[e.lower() for e in User.objects.filter(pk=user_id).values_list("email", flat=True)]).delete()


def set_party_stop(party_id: int, out: bool) -> bool:
    """Stops email to a rights owner who has no account. False when we no longer hold them or their address."""
    from apps.wipo.models import WipoParty
    from apps.wipo.services import _emails

    p = WipoParty.objects.filter(pk=party_id).first()
    emails = set(_emails(p)[:1]) if p else set()
    emails |= {e.lower() for e in MailingRecipient.objects.filter(party_id=party_id).values_list("email", flat=True)}
    if out:
        EmailStop.objects.bulk_create([EmailStop(email=e) for e in emails], ignore_conflicts=True)
    else:
        EmailStop.objects.filter(email__in=emails).delete()
    return bool(emails)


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
        me.filter(status=R.WAITING, email__in=EmailStop.objects.values("email")).update(status=R.SKIPPED)
        if m.audience in INVITES:  # sending can take days: leave out anyone who has opened their account, or is gone from WIPO Connect
            from apps.wipo.invites import already_sent, opened

            me.filter(status=R.WAITING).filter(Q(party__isnull=True) | Q(party__party_id__in=opened())).update(status=R.SKIPPED)
            again = already_sent(m, me.filter(status=R.WAITING).values("email"))
            me.filter(status=R.WAITING, email__in=again).update(status=R.SKIPPED)
        left = left_today()
        rows = list(me.filter(status=R.WAITING).select_related("party")[: BATCH if left is None else min(BATCH, left)])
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
                    build(m, r.user_id, r.email, r.name, conn, party=r.party).send()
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

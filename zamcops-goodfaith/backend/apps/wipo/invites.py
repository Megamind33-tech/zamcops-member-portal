"""Rights owners in WIPO Connect who can be emailed an invitation to open their portal account."""
from collections import Counter
from datetime import timedelta
from typing import NamedTuple

from django.utils import timezone

from apps.zcore.models import EmailStop, Mailing, MailingRecipient

from .models import WipoName, WipoParty
from .services import _emails

REMIND_AFTER = timedelta(days=7)
MOST_EMAILS = 3  # one invitation and two reminders, then we stop
INVITES = ("invite", "remind")
R = MailingRecipient.Status


class Invitee(NamedTuple):
    party_id: int  # WipoParty.pk
    email: str
    name: str
    ipi: str
    wipo_id: str


def opened(parties=None) -> set[int]:
    """WIPO party ids whose member has chosen a password."""
    qs = WipoName.objects.filter(match=WipoName.Match.CONFIRMED, member__isnull=False).exclude(member__user__password__startswith="!").exclude(member__user__password="")
    return set((qs if parties is None else qs.filter(party_id__in=parties)).values_list("party_id", flat=True))


def _names(parties) -> dict[int, WipoName]:
    out: dict[int, WipoName] = {}
    for n in WipoName.objects.filter(party_id__in=parties).order_by("name_id"):
        if n.party_id not in out or (n.name_type == "PA" and out[n.party_id].name_type != "PA"):
            out[n.party_id] = n
    return out


def _invitee(p, n, email) -> Invitee:
    return Invitee(p.pk, email, (n.full_name if n else p.sort_name).title()[:200], n.ipi if n else "", p.main_id)


class Sent:
    """What one person has been sent so far, over every invitation and reminder."""

    def __init__(self, party_id, email, name):
        self.party_id, self.email, self.name = party_id, email, name
        self.times, self.last, self.waiting, self.failed = 0, None, False, False


def sent_to() -> list[Sent]:
    out: dict = {}
    rows = (MailingRecipient.objects.filter(mailing__audience__in=INVITES).exclude(status=R.SKIPPED).order_by("id")
            .values_list("party_id", "email", "name", "status", "taken_at", "mailing__status"))
    for party, email, name, status, at, mailing in rows:
        if status == R.WAITING and mailing not in (Mailing.Status.SENDING, Mailing.Status.PAUSED):
            continue  # that sending was stopped before it reached them
        h = out.setdefault(party or email.lower(), Sent(party, email.lower(), name))
        h.email, h.name = email.lower(), name
        if status == R.WAITING:
            h.waiting = True
        elif status == R.FAILED:
            h.failed = True
        else:
            h.times, h.last, h.failed = h.times + 1, at, False
    return list(out.values())


def already_sent(mailing, emails) -> set[str]:
    """Of these addresses, those another sending has reached since: ever for an invitation, in the last week for a reminder."""
    qs = MailingRecipient.objects.filter(mailing__audience__in=INVITES, email__in=emails, status__in=[R.SENT, R.TAKEN]).exclude(mailing=mailing)
    if mailing.audience == "remind":
        qs = qs.filter(taken_at__gte=timezone.now() - REMIND_AFTER)
    return set(qs.values_list("email", flat=True))


STATES = {"invite": "Can be invited", "remind": "Can be reminded", "sent": "Invited, not opened yet", "queued": "Waiting to go", "opened": "Account opened",
          "enough": "Had an invitation and 2 reminders", "no_email": "No email address", "shared": "Shares an email address with another member",
          "taken": "This email address already has an account", "failed": "The email address did not work", "stopped": "Asked for no more emails",
          "no_number": "No IPI number or WIPO Connect ID"}


def directory() -> list[tuple[Invitee, str, Sent | None]]:
    """Every living rights owner, with where they stand (a key of STATES) and what they have been sent. The one place the rules are written."""
    from apps.accounts.models import User

    parties = list(WipoParty.objects.only("id", "party_id", "main_id", "contacts", "death_date", "sort_name"))
    done, names = opened(), _names(WipoParty.objects.values("party_id"))
    alive = [(p, (_emails(p) or [""])[0]) for p in parties if not p.death_date]
    shared = {e for e, n in Counter(e for _, e in alive if e).items() if n > 1}
    stopped = set(EmailStop.objects.values_list("email", flat=True))
    # someone signs in with this address already, so an account cannot be opened with it
    taken = {e.lower() for e in User.objects.exclude(password__startswith="!").exclude(email="").values_list("email", flat=True)}
    history = sent_to()
    by_party = {h.party_id: h for h in history if h.party_id}
    by_email = {h.email: h for h in history}  # someone copied from WIPO Connect again gets a new row here, but keeps their address

    def state(p, n, email, h) -> str:
        if p.party_id in done:
            return "opened"
        if not email:
            return "no_email"
        if email in shared:
            return "shared"
        if email in taken:
            return "taken"
        if email in stopped:
            return "stopped"
        if not (p.main_id or (n and n.ipi)):
            return "no_number"
        if h and (h.times or h.waiting):
            if h.times >= MOST_EMAILS:
                return "enough"
            return "queued" if h.waiting else "remind" if h.last < timezone.now() - REMIND_AFTER else "sent"
        # a corrected address is a new one, and is invited
        return "failed" if (f := by_email.get(email)) and f.failed else "invite"

    out = []
    for p, email in alive:
        n = names.get(p.party_id)
        h = by_party.get(p.pk) or by_email.get(email)
        out.append((_invitee(p, n, email), state(p, n, email, h), h))
    return out


def survey() -> dict:
    """Who can be invited, who can be reminded, and how many cannot be emailed and why."""
    people = directory()
    n = Counter(s for _, s, _ in people)
    return {"invite": [i for i, s, _ in people if s == "invite"], "remind": [i for i, s, _ in people if s == "remind"], "opened": len(opened()),
            "invited": sum(h.times > 0 for h in sent_to()), **{k: n[k] for k in ("no_email", "shared", "taken", "failed", "enough", "stopped", "no_number")}}


def numbers(party) -> Invitee:
    """The numbers for one email, read again when it is sent."""
    return _invitee(party, _names([party.party_id]).get(party.party_id), "")

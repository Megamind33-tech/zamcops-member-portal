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


def people_sent() -> list[dict]:
    """Everyone an invitation went to, newest first, with whether they have opened their account."""
    history = sent_to()
    parties = dict(WipoParty.objects.filter(pk__in=[h.party_id for h in history if h.party_id]).values_list("pk", "party_id"))
    done = opened()
    rows = []
    for h in history:
        state = "opened" if parties.get(h.party_id) in done else "waiting" if h.times else "queued" if h.waiting else "failed"
        rows.append({"id": h.party_id or h.email, "name": h.name, "email": h.email, "times": h.times, "last": h.last, "state": state})
    return [r for r in rows if not r["last"]] + sorted((r for r in rows if r["last"]), key=lambda r: r["last"], reverse=True)


def survey() -> dict:
    """Everyone sorted into who can be invited, who can be reminded, and how many cannot be emailed and why."""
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
    out = {"invite": [], "remind": [], "opened": len(done), "invited": sum(h.times > 0 for h in history), "no_email": 0, "shared": 0, "taken": 0, "failed": 0, "enough": 0}
    for p, email in alive:
        if p.party_id in done:
            continue
        n = names.get(p.party_id)
        if not email:
            out["no_email"] += 1
        elif email in shared:
            out["shared"] += 1
        elif email in taken:
            out["taken"] += 1
        elif email in stopped or not (p.main_id or (n and n.ipi)):
            continue
        elif (h := by_party.get(p.pk) or by_email.get(email)) and (h.times or h.waiting):
            if h.times >= MOST_EMAILS:
                out["enough"] += 1
            elif not h.waiting and h.last < timezone.now() - REMIND_AFTER:
                out["remind"].append(_invitee(p, n, email))
        elif (h := by_email.get(email)) and h.failed:  # a corrected address is a new one, and is invited
            out["failed"] += 1
        else:
            out["invite"].append(_invitee(p, n, email))
    return out


def numbers(party) -> Invitee:
    """The numbers for one email, read again when it is sent."""
    return _invitee(party, _names([party.party_id]).get(party.party_id), "")

"""Rights owners in WIPO Connect who can be emailed an invitation to open their portal account."""
from collections import Counter
from datetime import timedelta
from typing import NamedTuple

from django.db.models import Q
from django.utils import timezone

from apps.zcore.models import EmailStop, Mailing, MailingRecipient

from .models import WipoName, WipoParty
from .services import _emails

REMIND_AFTER = timedelta(days=7)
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
    live = Q(status__in=[R.SENT, R.TAKEN, R.FAILED]) | Q(status=R.WAITING, mailing__status__in=[Mailing.Status.SENDING, Mailing.Status.PAUSED])
    sent: dict[int, object] = {}
    failed = set()
    for pk, status, at in MailingRecipient.objects.filter(live, party__isnull=False).order_by("id").values_list("party_id", "status", "taken_at"):
        if status == R.FAILED:
            failed.add(pk)
        else:
            sent[pk] = at if status != R.WAITING else None
            failed.discard(pk)
    out = {"invite": [], "remind": [], "opened": len(done), "invited": len(sent), "no_email": 0, "shared": 0, "taken": 0, "failed": 0}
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
        elif p.pk in sent:
            if sent[p.pk] and sent[p.pk] < timezone.now() - REMIND_AFTER:
                out["remind"].append(_invitee(p, n, email))
        elif p.pk in failed:
            out["failed"] += 1
        else:
            out["invite"].append(_invitee(p, n, email))
    return out


def numbers(party) -> Invitee:
    """The numbers for one email, read again when it is sent."""
    return _invitee(party, _names([party.party_id]).get(party.party_id), "")

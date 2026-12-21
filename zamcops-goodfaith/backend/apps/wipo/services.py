"""What officers and members do with the WIPO Connect copy: confirm who is who, mark statement lines received, claim unpaid ones, and decide claims."""
from django.db import transaction
from django.utils import timezone

from apps.memberships.models import Member
from apps.zcore.models import Notification
from apps.royalties.models import RoyaltyEntry
from apps.zcore import audit

from .models import StatementClaim, StatementLine, WipoName


class WipoError(Exception):
    pass


def _notify(member, title, body, url=""):
    if member and getattr(member, "user_id", None):
        Notification.objects.create(user=member.user, title=title, body=body, url=url)


# ------------------------------------------------------------------ matching
@transaction.atomic
def confirm(name: WipoName, actor, member: Member | None = None, request=None) -> int:
    """Link a WIPO Connect party to a member. Every name of the same party follows, since statement lines can point at any of them."""
    member = member or name.member
    if member is None:
        raise WipoError("Choose the member this name belongs to.")
    other = WipoName.objects.filter(party_id=name.party_id, match=WipoName.Match.CONFIRMED).exclude(member=member).first()
    if other:
        raise WipoError(f"This WIPO Connect party is already linked to another member ({other.member}). Unlink it first.")
    now = timezone.now()
    n = WipoName.objects.filter(party_id=name.party_id).update(member=member, match=WipoName.Match.CONFIRMED, matched_by=actor, matched_at=now)
    audit.log(actor, "wipo.match.confirm", member, f"Linked WIPO Connect party {name.party_id} ({name.full_name}) to {member.legal_name}", request, party_id=name.party_id)
    if StatementLine.objects.filter(wipo_name__party_id=name.party_id).exists():
        _notify(member, "Your past statements are ready", "ZAMCOPS linked your WIPO Connect record. See each past distribution, tick what you received and claim what you did not.", "/statements")
    return n


@transaction.atomic
def reject(name: WipoName, actor, request=None) -> int:
    if name.match == WipoName.Match.CONFIRMED and StatementClaim.objects.filter(line__wipo_name__party_id=name.party_id).exists():
        raise WipoError("A member has already claimed lines on this record. Decide those claims before unlinking.")
    n = WipoName.objects.filter(party_id=name.party_id).update(member=None, match=WipoName.Match.REJECTED, matched_by=actor, matched_at=timezone.now())
    audit.log(actor, "wipo.match.reject", None, f"WIPO Connect party {name.party_id} ({name.full_name}) is not linked to a member", request, party_id=name.party_id)
    return n


# ------------------------------------------------------------------ member side
def member_lines(member: Member):
    return StatementLine.objects.filter(wipo_name__member=member, wipo_name__match=WipoName.Match.CONFIRMED).select_related("distribution", "wipo_name")


def _own_line(member: Member, pk) -> StatementLine:
    line = member_lines(member).filter(pk=pk).first()
    if not line:
        raise WipoError("That statement line is not yours.")
    return line


@transaction.atomic
def mark_received(member: Member, pk, received: bool = True) -> StatementLine:
    line = _own_line(member, pk)
    if line.state == StatementLine.State.CLAIMED:
        raise WipoError("You have a claim on this line. Finance will answer it.")
    line.state = StatementLine.State.RECEIVED if received else StatementLine.State.OPEN
    line.answered_at = timezone.now() if received else None
    line.save(update_fields=["state", "answered_at"])
    return line


@transaction.atomic
def mark_distribution_received(member: Member, distribution_id) -> int:
    return member_lines(member).filter(distribution_id=distribution_id, state=StatementLine.State.OPEN).update(state=StatementLine.State.RECEIVED, answered_at=timezone.now())


@transaction.atomic
def claim(member: Member, pk, note: str = "", request=None) -> StatementClaim:
    line = _own_line(member, pk)
    if line.state == StatementLine.State.CLAIMED:
        raise WipoError("You have already claimed this line.")
    if line.claims.filter(status=StatementClaim.Status.ACCEPTED).exists():
        raise WipoError("This line was already credited to your balance.")
    line.state, line.answered_at = StatementLine.State.CLAIMED, timezone.now()
    line.save(update_fields=["state", "answered_at"])
    c = StatementClaim.objects.create(line=line, member=member, note=(note or "").strip()[:2000])
    audit.log(member.user, "wipo.claim.open", member, f"Claimed K{line.amount} from {line.distribution.code}", request, line=line.id)
    return c


@transaction.atomic
def decide(c: StatementClaim, actor, accept: bool, note: str = "", request=None) -> StatementClaim:
    if c.status != StatementClaim.Status.OPEN:
        raise WipoError("This claim was already decided.")
    note = (note or "").strip()
    if not accept and not note:
        raise WipoError("Say why the claim is declined. The member will see it.")
    line = c.line
    d = line.distribution
    if accept:
        when = d.closed_date or timezone.localdate()
        c.royalty_entry = RoyaltyEntry.objects.create(
            member=c.member, year=when.year, quarter=(when.month - 1) // 3 + 1, amount=line.amount,
            description=f"Unpaid {d.code} {line.work_title or ''}".strip()[:200], batch=f"WIPO-{d.code}"[:40], posted_by=actor)
        c.status = StatementClaim.Status.ACCEPTED
        line.state = StatementLine.State.RECEIVED
    else:
        c.status = StatementClaim.Status.DECLINED
        line.state = StatementLine.State.OPEN
    line.answered_at = timezone.now()
    line.save(update_fields=["state", "answered_at"])
    c.decided_by, c.decided_at, c.decision_note = actor, timezone.now(), note
    c.save()
    audit.log(actor, "wipo.claim.accept" if accept else "wipo.claim.decline", c.member, f"{'Credited' if accept else 'Declined'} K{line.amount} from {d.code}", request, claim=c.id)
    _notify(c.member, "Your statement claim was " + ("credited" if accept else "declined"),
            f"K{line.amount} from {d.label}: " + ("added to your royalty balance. You can ask to be paid in Royalties." if accept else note), "/statements")
    return c

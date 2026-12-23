"""Recordings (ISRC), dispute cases and moving songs between publishers."""
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.utils import timezone

from apps.memberships.models import Member
from apps.zcore import audit
from apps.zcore.identifiers import clean_isrc
from apps.zcore.models import Notification, Sequence
from apps.zcore.uploads import KINDS, validate_upload

from .models import Contribution, Dispute, DisputeEntry, PublisherTransfer, Recording, RightsClaim, Work
from .services import RepertoireError, assign_claim, party_for_member, reconcile

C = RightsClaim
DISPUTE_DAYS = 30


def _notify(member, title, body, url=""):
    if member and getattr(member, "user_id", None):
        Notification.objects.create(user=member.user, title=title, body=body, url=url)


# ------------------------------------------------------------------ recordings
def add_recording(work: Work, actor, *, isrc: str, performer: str, title: str = "", release_year=None, label: str = "", duration_seconds=None) -> Recording:
    code = clean_isrc(isrc)
    performer = (performer or "").strip()
    if not performer:
        raise RepertoireError("Who performs this recording?")
    other = Recording.objects.filter(isrc=code).select_related("work").first()
    if other:
        raise RepertoireError(f"ISRC {code} is already listed on “{other.work.title}” ({other.work.reference}).")
    if release_year not in (None, ""):
        try:
            release_year = int(release_year)
        except (TypeError, ValueError):
            raise RepertoireError("Release year must be a year, for example 2024.")
        if not 1900 <= release_year <= timezone.localdate().year + 1:
            raise RepertoireError("That release year does not look right.")
    else:
        release_year = None
    r = Recording.objects.create(work=work, isrc=code, performer=performer[:200], title=(title or "").strip()[:200], release_year=release_year,
                                 label=(label or "").strip()[:200], duration_seconds=duration_seconds or None, added_by=actor)
    audit.log(actor, "recording.add", work, f"{work.reference} ISRC {code}")
    return r


def remove_recording(rec: Recording, actor):
    audit.log(actor, "recording.remove", rec.work, f"{rec.work.reference} ISRC {rec.isrc}")
    rec.delete()


# ------------------------------------------------------------------ disputes
def _label(user):
    if not user:
        return "System"
    m = getattr(user, "member", None) if not user.is_staff else None
    return f"ZAMCOPS · {user.get_full_name() or user.email}" if user.is_staff else (m.display_name if m else user.email)


def member_in_case(d: Dispute, member: Member) -> bool:
    if d.raised_by_id == member.user_id or d.work.submitted_by_id == member.id:
        return True
    party = getattr(member, "party", None)
    if not party:
        return False
    return d.claims.filter(holder=party).exists() or (d.contribution_id and d.contribution.party_id == party.id)


def member_disputes(member: Member):
    party = getattr(member, "party", None)
    from django.db.models import Q

    q = Q(raised_by=member.user) | Q(work__submitted_by=member)
    if party:
        q |= Q(claims__holder=party) | Q(contribution__party=party)
    return Dispute.objects.filter(q).distinct().select_related("work")


def _people(d: Dispute):
    """Every member in a case, the one who raised it included."""
    out = {d.work.submitted_by}
    raiser = getattr(d.raised_by, "member", None) if d.raised_by_id else None
    if raiser:
        out.add(raiser)
    for c in d.claims.select_related("holder__member"):
        if c.holder.member:
            out.add(c.holder.member)
    if d.contribution_id and d.contribution.party.member:
        out.add(d.contribution.party.member)
    return out


MAX_PROOFS = 10


def proof(kind="", file=None, link="") -> dict:
    """One piece of evidence, checked before anything is saved: a document, photo or recording, or a web link."""
    kind = kind if kind in DisputeEntry.Proof.values else DisputeEntry.Proof.OTHER
    link = (link or "").strip()
    if file:
        ext = file.name.rsplit(".", 1)[-1].lower()
        validate_upload(file, "audio" if ext in KINDS["audio"]["ext"] else "document")
    else:
        try:
            URLValidator(schemes=["http", "https"])(link)
        except ValidationError:
            raise RepertoireError("That link does not look right. It should start with https://")
        if len(link) > 500:
            raise RepertoireError("That link is too long.")
    return {"proof": kind, "file": file or "", "link": "" if file else link}


def _add_proofs(d, actor, proofs, kind=DisputeEntry.Kind.EVIDENCE):
    if len(proofs) > MAX_PROOFS:
        raise RepertoireError(f"Send at most {MAX_PROOFS} pieces of evidence at a time.")
    return [DisputeEntry.objects.create(dispute=d, kind=kind, author=actor, author_label=_label(actor), **p) for p in proofs]


@transaction.atomic
def open_dispute(work: Work, actor, reason: str, *, claims=(), contribution: Contribution | None = None, staff: bool = False, proofs=(), ground: str = "") -> Dispute:
    reason = (reason or "").strip()
    if not reason:
        raise RepertoireError("Say what is wrong, so ZAMCOPS can look into it.")
    claims = [c for c in claims if c.is_current]
    if contribution:
        existing = Dispute.objects.filter(contribution=contribution, status__in=[Dispute.Status.OPEN, Dispute.Status.UNDER_REVIEW]).first()
        if existing:
            add_entry(existing, actor, DisputeEntry.Kind.STATEMENT, reason, proofs)
            existing.claims.add(*claims)
            _mark_disputed(claims, reason)
            return existing
    d = Dispute.objects.create(reference=f"DSP-{timezone.localdate().year}-{Sequence.next('dispute'):05d}", work=work, contribution=contribution,
                               raised_by=actor, raised_by_staff=staff, reason=reason, ground=ground if ground in Dispute.Ground.values else "", deadline=timezone.localdate() + timedelta(days=DISPUTE_DAYS))
    d.claims.add(*claims)
    _mark_disputed(claims, reason)
    DisputeEntry.objects.create(dispute=d, kind=DisputeEntry.Kind.STATEMENT, text=reason, author=actor, author_label=_label(actor))
    _add_proofs(d, actor, proofs)
    audit.log(actor, "dispute.open", d, f"{d.reference} on {work.reference}: {reason[:120]}")
    for m in _people(d):
        if m.user_id != getattr(actor, "id", None):
            _notify(m, f"Dispute opened on “{work.title}”", f"Case {d.reference}. ZAMCOPS will decide by {d.deadline:%d %b %Y}. Add your side and any evidence in Disputes.", f"/disputes?case={d.pk}")
    reconcile(work)
    return d


def _mark_disputed(claims, note):
    for c in claims:
        c.verification, c.dispute_note = C.Verification.DISPUTED, note
        c.save(update_fields=["verification", "dispute_note"])


def _check_open(d: Dispute):
    if not d.is_open:
        raise RepertoireError("This case is closed.")


@transaction.atomic
def add_entry(d: Dispute, actor, kind: str, text: str = "", proofs=()):
    """Words and evidence added to an open case. Everyone else in the case is told."""
    _check_open(d)
    text = (text or "").strip()
    if not text and not proofs:
        raise RepertoireError("Write something or add a file or link.")
    if text:
        DisputeEntry.objects.create(dispute=d, kind=kind, text=text[:4000], author=actor, author_label=_label(actor))
    _add_proofs(d, actor, proofs, kind if kind == DisputeEntry.Kind.NOTE else DisputeEntry.Kind.EVIDENCE)
    audit.log(actor, f"dispute.{'evidence' if proofs else kind.lower()}", d, d.reference)
    for m in _people(d):
        if m.user_id != getattr(actor, "id", None):
            _notify(m, f"New in case {d.reference}", f"{_label(actor)} added to the case about “{d.work.title}”. Read it and reply in Disputes.", f"/disputes?case={d.pk}")


def start_review(d: Dispute, officer):
    if d.status != Dispute.Status.OPEN:
        raise RepertoireError("Only an open case can be put under review.")
    d.status = Dispute.Status.UNDER_REVIEW
    d.save(update_fields=["status"])
    audit.log(officer, "dispute.review", d, d.reference)


def extend_deadline(d: Dispute, officer, new_date, reason: str):
    _check_open(d)
    if not (reason or "").strip():
        raise RepertoireError("Say why the deadline moves.")
    if new_date <= timezone.localdate():
        raise RepertoireError("The new deadline must be in the future.")
    old = d.deadline
    d.deadline = new_date
    d.save(update_fields=["deadline"])
    DisputeEntry.objects.create(dispute=d, kind=DisputeEntry.Kind.NOTE, text=f"Deadline moved from {old:%d %b %Y} to {new_date:%d %b %Y}: {reason.strip()}", author=officer, author_label=_label(officer))
    audit.log(officer, "dispute.extend", d, f"{d.reference} → {new_date}")


def _release(claims, exclude: Dispute, reject_ids=()):
    """After a case closes: rejected claims stay rejected; others go back to unverified unless another open case still holds them."""
    for c in claims:
        if not c.is_current:
            continue
        if c.id in reject_ids:
            c.verification = C.Verification.REJECTED
        elif c.verification == C.Verification.DISPUTED and not c.disputes.exclude(pk=exclude.pk).filter(status__in=[Dispute.Status.OPEN, Dispute.Status.UNDER_REVIEW]).exists():
            c.verification = C.Verification.UNVERIFIED
        else:
            continue
        c.save(update_fields=["verification"])


@transaction.atomic
def decide(d: Dispute, officer, outcome: str, decision: str, reject_claim_ids=()) -> Dispute:
    d = Dispute.objects.select_for_update().get(pk=d.pk)
    _check_open(d)
    if outcome not in Dispute.Outcome.values:
        raise RepertoireError("Choose an outcome: upheld, dismissed or settled.")
    decision = (decision or "").strip()
    if not decision:
        raise RepertoireError("Write the decision and the reason for it. Both sides will read it.")
    claims = list(d.claims.all())
    ids = {int(i) for i in reject_claim_ids or ()}
    if ids - {c.id for c in claims}:
        raise RepertoireError("You can only remove claims that are part of this case.")
    _release(claims, d, ids)
    for c in claims:
        if c.id in ids:
            c.dispute_note = f"{c.dispute_note}\nRemoved by decision {d.reference}".strip()
            c.save(update_fields=["dispute_note"])
    d.status, d.outcome, d.decision, d.decided_by, d.decided_at = Dispute.Status.RESOLVED, outcome, decision, officer, timezone.now()
    d.save()
    audit.log(officer, "dispute.decide", d, f"{d.reference}: {outcome}", removed=sorted(ids))
    for m in _people(d):
        _notify(m, f"Decision on case {d.reference}", f"{d.get_outcome_display()}: {decision[:300]}", f"/disputes?case={d.pk}")
    reconcile(d.work)
    return d


@transaction.atomic
def withdraw(d: Dispute, user, note: str = ""):
    _check_open(d)
    if d.raised_by_id != user.id:
        raise RepertoireError("Only the person who raised this case can withdraw it.")
    _release(list(d.claims.all()), d)
    if d.contribution_id and d.contribution.confirmation == Contribution.Confirmation.DISPUTED:
        d.contribution.confirmation = Contribution.Confirmation.PENDING
        d.contribution.save(update_fields=["confirmation"])
    d.status, d.decision, d.decided_at = Dispute.Status.WITHDRAWN, (note or "Withdrawn by the person who raised it.").strip(), timezone.now()
    d.save()
    audit.log(user, "dispute.withdraw", d, d.reference)
    reconcile(d.work)


def open_cases_on(work_ids):
    return Dispute.objects.filter(work_id__in=work_ids, status__in=[Dispute.Status.OPEN, Dispute.Status.UNDER_REVIEW])


# ------------------------------------------------------------------ publisher transfers
PUB_KINDS = (C.Kind.PUBLISHER_OWNERSHIP, C.Kind.ADMIN_MANDATE)
LIVE = (PublisherTransfer.Status.AWAITING_RECEIVER, PublisherTransfer.Status.AWAITING_STAFF)


def publisher_claims(member: Member):
    return C.objects.filter(holder=party_for_member(member), kind__in=PUB_KINDS, superseded_at__isnull=True).exclude(verification=C.Verification.REJECTED)


def transferable_works(member: Member):
    return Work.objects.filter(pk__in=publisher_claims(member).values("work_id")).order_by("title")


@transaction.atomic
def request_transfer(sender: Member, receiver: Member, work_ids, effective_date, agreement, note: str = "") -> PublisherTransfer:
    if not sender.is_publisher:
        raise RepertoireError("Only a publisher can move songs to another publisher.")
    if not receiver.is_publisher or receiver.status != Member.Status.ACTIVE:
        raise RepertoireError("Choose an active ZAMCOPS publisher to receive the songs.")
    if receiver.pk == sender.pk:
        raise RepertoireError("Choose a different publisher.")
    if not agreement:
        raise RepertoireError("Attach the signed assignment agreement between the two publishers.")
    validate_upload(agreement, "document")
    ids = {int(i) for i in work_ids or ()}
    if not ids:
        raise RepertoireError("Pick at least one song.")
    mine = set(transferable_works(sender).filter(pk__in=ids).values_list("pk", flat=True))
    if ids - mine:
        raise RepertoireError("Some of those songs are not published by you.")
    busy = PublisherTransfer.objects.filter(status__in=LIVE, works__in=ids).first()
    if busy:
        raise RepertoireError(f"Some songs are already in transfer {busy.reference}.")
    if open_cases_on(ids).exists():
        raise RepertoireError("A song you picked has an open dispute. It can move once the case is decided.")
    if effective_date < timezone.localdate() - timedelta(days=365 * 5):
        raise RepertoireError("That effective date is too far in the past.")
    t = PublisherTransfer.objects.create(reference=f"TRF-{timezone.localdate().year}-{Sequence.next('transfer'):05d}", from_publisher=sender, to_publisher=receiver,
                                         effective_date=effective_date, agreement=agreement, note=(note or "").strip()[:300])
    t.works.set(ids)
    audit.log(sender.user, "transfer.request", t, f"{t.reference}: {len(ids)} songs to {receiver.display_name}")
    _notify(receiver, "Songs offered to you", f"{sender.display_name} wants to move {len(ids)} song(s) to you ({t.reference}). Accept or decline in Transfers.", "/transfers")
    return t


def answer_transfer(t: PublisherTransfer, member: Member, accept: bool, note: str = ""):
    if t.to_publisher_id != member.pk or t.status != PublisherTransfer.Status.AWAITING_RECEIVER:
        raise RepertoireError("This transfer is not waiting for you.")
    t.status = PublisherTransfer.Status.AWAITING_STAFF if accept else PublisherTransfer.Status.DECLINED
    t.receiver_answered_at = timezone.now()
    if not accept:
        t.decision_note = (note or "").strip()[:500]
    t.save()
    audit.log(member.user, "transfer.accept" if accept else "transfer.decline", t, t.reference)
    _notify(t.from_publisher, f"Transfer {t.reference} {'accepted' if accept else 'declined'}",
            f"{member.display_name} {'accepted. ZAMCOPS will now check and approve it' if accept else 'declined the songs'}.", "/transfers")


def cancel_transfer(t: PublisherTransfer, member: Member):
    if t.from_publisher_id != member.pk or t.status not in LIVE:
        raise RepertoireError("Only a transfer still in progress can be cancelled by the sender.")
    t.status = PublisherTransfer.Status.CANCELLED
    t.save(update_fields=["status"])
    audit.log(member.user, "transfer.cancel", t, t.reference)


@transaction.atomic
def approve_transfer(t: PublisherTransfer, officer, note: str = "") -> PublisherTransfer:
    t = PublisherTransfer.objects.select_for_update().get(pk=t.pk)
    if t.status != PublisherTransfer.Status.AWAITING_STAFF:
        raise RepertoireError("Only a transfer the receiving publisher accepted can be approved.")
    work_ids = list(t.works.values_list("pk", flat=True))
    if open_cases_on(work_ids).exists():
        raise RepertoireError("A song in this transfer has an open dispute. Decide it first.")
    src, dst = party_for_member(t.from_publisher), party_for_member(t.to_publisher)
    if not dst.is_publisher:
        dst.is_publisher = True
        dst.save(update_fields=["is_publisher"])
    moved = 0
    tag = f"Transfer {t.reference}"
    for c in C.objects.filter(work_id__in=work_ids, holder=src, kind__in=PUB_KINDS, superseded_at__isnull=True).exclude(verification=C.Verification.REJECTED):
        if c.verification == C.Verification.DISPUTED:
            raise RepertoireError(f"A claim on {c.work.reference} is disputed. Decide it first.")
        if c.kind == C.Kind.ADMIN_MANDATE:
            new = C.objects.create(work=c.work, kind=c.kind, holder=dst, percentage=c.percentage, rights_category=c.rights_category, territory=c.territory,
                                   source=C.Source.ASSIGNMENT, assigned_from=c, created_by=officer, note=tag, effective_from=t.effective_date)
            c.superseded_at, c.superseded_by = timezone.now(), new
            c.save(update_fields=["superseded_at", "superseded_by"])
            reconcile(c.work)
        else:
            new = assign_claim(c, dst, c.percentage, officer, note=tag)
            new.effective_from = t.effective_date
            new.save(update_fields=["effective_from"])
        moved += 1
    if not moved:
        raise RepertoireError("The sending publisher no longer holds any of these songs.")
    t.status, t.decided_by, t.decided_at, t.decision_note, t.claims_moved = PublisherTransfer.Status.APPROVED, officer, timezone.now(), (note or "").strip(), moved
    t.save()
    audit.log(officer, "transfer.approve", t, f"{t.reference}: {moved} claims moved")
    for m in (t.from_publisher, t.to_publisher):
        _notify(m, f"Transfer {t.reference} approved", f"{len(work_ids)} song(s) now sit with {t.to_publisher.display_name} from {t.effective_date:%d %b %Y}.", "/transfers")
    return t


def reject_transfer(t: PublisherTransfer, officer, note: str):
    if t.status not in LIVE:
        raise RepertoireError("This transfer is already closed.")
    if not (note or "").strip():
        raise RepertoireError("Give a reason. Both publishers will read it.")
    t.status, t.decided_by, t.decided_at, t.decision_note = PublisherTransfer.Status.REJECTED, officer, timezone.now(), note.strip()
    t.save()
    audit.log(officer, "transfer.reject", t, t.reference)
    for m in (t.from_publisher, t.to_publisher):
        _notify(m, f"Transfer {t.reference} not approved", note.strip()[:300], "/transfers")

"""ISWC state machine. Nothing here generates a number."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.zcore import audit
from apps.zcore.identifiers import clean_iswc
from apps.memberships.models import Tariff

from .models import ISWCEvent, ISWCRecord, Work

S = ISWCRecord.State
# which transitions are allowed
ALLOWED = {None: {S.EXISTING, S.PENDING}, S.EXISTING: {S.PENDING}, S.PENDING: {S.ASSIGNED, S.REJECTED}, S.REJECTED: {S.PENDING}, S.ASSIGNED: set()}


class ISWCError(Exception):
    pass


def billing_enabled() -> bool:
    """ISWC billing stays OFF until ZAMCOPS approves the tariff: needs both the explicit approval flag and an active tariff > 0."""
    return bool(settings.ISWC_BILLING_APPROVED) and Tariff.is_enabled(Tariff.Kind.ISWC_SERVICE)


def _move(rec: ISWCRecord, to, actor, note=""):
    frm = rec.state if rec.pk and rec.state else None
    if to not in ALLOWED.get(frm, set()):
        raise ISWCError(f"Cannot go from {frm or 'nothing'} to {to}.")
    rec.state = to
    rec.save()
    ISWCEvent.objects.create(record=rec, actor=actor, from_state=frm or "", to_state=to, note=note[:300])


def duplicates_of(iswc: str, exclude_work=None):
    qs = ISWCRecord.objects.filter(iswc=iswc).exclude(state=S.REJECTED)
    return qs.exclude(work=exclude_work) if exclude_work else qs


@transaction.atomic
def declare_existing(work: Work, iswc: str, actor=None) -> ISWCRecord:
    try:
        canonical = clean_iswc(iswc)
    except ValidationError as e:
        raise ISWCError(e.messages[0])
    if hasattr(work, "iswc"):
        raise ISWCError("This work already has an ISWC record.")
    rec = ISWCRecord(work=work, iswc=canonical)
    dup = duplicates_of(canonical, work)
    if dup.exists():
        rec.duplicate_flag = "Also declared on: " + ", ".join(d.work.reference for d in dup[:5])
    _move(rec, S.EXISTING, actor, "Declared by member")
    return rec


@transaction.atomic
def request_allocation(work: Work, actor=None) -> ISWCRecord:
    """Prepare a request for the ISWC agency. Only an APPROVED work is eligible — an
    incomplete record would be rejected. No fee is charged unless billing has been approved."""
    if work.status != Work.Status.APPROVED:
        raise ISWCError("Only approved works can be put forward for an ISWC.")
    rec = getattr(work, "iswc", None) or ISWCRecord(work=work)
    if rec.pk and rec.state == S.EXISTING:
        raise ISWCError("This work already has a declared ISWC.")
    if billing_enabled():
        raise ISWCError("ISWC billing is switched on but no payment flow is configured for it yet.")
    rec.requested_at = timezone.now()
    _move(rec, S.PENDING, actor, "Allocation requested")
    return rec


def request_payload(work: Work) -> dict:
    """The data the agency needs, ready for an officer to submit. We prepare; the agency allocates."""
    return {
        "reference": work.reference,
        "title": work.title,
        "alternative_titles": list(work.alt_titles.values_list("title", flat=True)),
        "creators": [{"name": c.party.name, "ipi": c.party.ipi_number, "role": c.get_role_display()} for c in work.contributions.select_related("party")],
    }


@transaction.atomic
def record_assigned(record: ISWCRecord, official_number: str, officer, agency_reference="", request=None):
    """The officer types in the number the OFFICIAL agency returned."""
    try:
        canonical = clean_iswc(official_number)
    except ValidationError as e:
        raise ISWCError(e.messages[0])
    if duplicates_of(canonical, record.work).exists():
        raise ISWCError("That ISWC is already recorded on another work.")
    record.iswc, record.agency_reference, record.allocated_at, record.duplicate_flag = canonical, agency_reference, timezone.now(), ""
    _move(record, S.ASSIGNED, officer, f"Official number recorded ({agency_reference})")
    audit.log(officer, "iswc.assigned", record, canonical, request)


@transaction.atomic
def record_rejected(record: ISWCRecord, reason: str, officer, request=None):
    if not reason.strip():
        raise ISWCError("A reason is required.")
    record.rejection_reason = reason
    _move(record, S.REJECTED, officer, reason)
    audit.log(officer, "iswc.rejected", record, reason, request)

"""Membership lifecycle: draft → pay → officer review → active → renew."""
import calendar
import logging
from datetime import timedelta
from datetime import date

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.zcore import audit
from apps.zcore.models import Notification, Sequence

from .models import CATEGORY_PREFIX, Category, Member, MembershipPeriod

log = logging.getLogger(__name__)


class MembershipError(Exception):
    pass


def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


# ---- duplicate prevention ------------------------------------------------
def find_duplicates(member: Member):
    """Exact matches (same ID / phone / email) are already blocked by DB
    constraints. This finds the *probable* duplicates: same name (any order) and
    date of birth, or same name and phone. Staff decide; nothing is auto-merged."""
    from django.db.models import Q

    q = Q(name_key=member.name_key)
    if member.date_of_birth:
        q &= Q(date_of_birth=member.date_of_birth)
    else:
        q &= Q(phone_normalized=member.phone_normalized)
    return Member.objects.filter(q).exclude(pk=member.pk).exclude(status__in=[Member.Status.DRAFT, Member.Status.REJECTED])


REQUIRED = {
    Category.COMPOSER: ["legal_name", "date_of_birth", "national_id_number", "phone", "email", "physical_address"],
    Category.AUTHOR: ["legal_name", "date_of_birth", "national_id_number", "phone", "email", "physical_address", "author_category"],
    Category.PUBLISHER: ["legal_name", "registration_number", "contact_person", "phone", "email", "physical_address"],
}


def missing_fields(member: Member) -> list[str]:
    out = [f for f in REQUIRED[member.category] if not getattr(member, f)]
    if not member.privacy_consent_at:
        out.append("privacy_consent_at")
    if member.is_publisher:
        if not member.representatives.exists():
            out.append("representatives")
        if not member.documents.filter(doc_type="BUSINESS_REG").exists():
            out.append("business_registration_document")
    elif not member.documents.filter(doc_type="ID").exists():
        out.append("id_document")
    if member.needs_id_back:
        out.append("id_back_document")
    return out


def record_consent(member: Member):
    member.privacy_consent_at = timezone.now()
    member.privacy_notice_version = settings.PRIVACY_NOTICE_VERSION
    member.save(update_fields=["privacy_consent_at", "privacy_notice_version"])


@transaction.atomic
def submit_application(member: Member, years: int = 1):
    """Draft → awaiting payment. Returns the payment to take."""
    from apps.payments.models import Payment
    from apps.payments.services import start_payment

    if member.status not in {Member.Status.DRAFT, Member.Status.PENDING_PAYMENT, Member.Status.REJECTED}:
        raise MembershipError("This application has already been submitted.")
    gaps = missing_fields(member)
    if gaps:
        raise MembershipError("Incomplete: " + ", ".join(gaps))
    dups = find_duplicates(member)
    if dups.exists():
        member.duplicate_flag = "Possible duplicate of: " + ", ".join(d.member_number or f"#{d.pk}" for d in dups[:5])
    if member.fee_paid_at:  # the fee for this window is already in; it is never charged twice
        _back_to_review(member)
        return None
    from django.db import transaction
    from apps.payments.services import PaymentError

    try:
        with transaction.atomic():  # if payment cannot start, the application stays a draft rather than half-submitted
            member.status = Member.Status.PENDING_PAYMENT
            member.save()
            payment, _ = start_payment(member, Payment.Purpose.MEMBERSHIP_FIRST, years=_years(member, years))
    except PaymentError as e:
        member.refresh_from_db()
        raise MembershipError(str(e)) from e
    return payment


def on_membership_paid(payment):
    """Called by payments.confirm_payment after a verified charge."""
    m = payment.member
    if payment.purpose == "MEMBERSHIP_FIRST":
        m.status = Member.Status.SUBMITTED
        m.submitted_at = timezone.now()
        m.fee_paid_at = m.fee_paid_at or payment.verified_at or timezone.now()
        m.save(update_fields=["status", "submitted_at", "fee_paid_at"])
        Notification.objects.create(user=m.user, title="Payment received", body="Your registration fee was received. Now register your first work: once ZAMCOPS approves it, your membership is given.")
    else:
        _extend(m, payment)


def on_activation_paid(payment):
    """The activation fee was confirmed by the provider (server-side). It is non-refundable.
    Members who claimed their WIPO Connect record are activated at once; others added by staff wait until staff activate them."""
    m = payment.member
    m.fee_paid_at = payment.verified_at or timezone.now()
    fields = ["fee_paid_at"]
    if m.status == Member.Status.LAPSED and not m.confirmed_at:  # re-paying after the window ran out starts a fresh window
        m.registration_deadline = add_months(timezone.localdate(), settings.REGISTRATION_WINDOW_MONTHS)
        # back to where they were: nobody fills in their application twice
        m.status = (Member.Status.ACTIVE if m.member_number else Member.Status.PENDING_PAYMENT if m.legacy_import
                    else Member.Status.SUBMITTED if m.submitted_at else Member.Status.DRAFT)
        fields += ["registration_deadline", "status"]
        if m.expires_on and m.expires_on < timezone.localdate():  # or the nightly check would close the account they just paid for
            m.expires_on = add_months(timezone.localdate(), settings.MEMBERSHIP_TERM_MONTHS)
            fields.append("expires_on")
    m.save(update_fields=fields)
    if admit_existing(m):
        return
    body = "Your activation fee was received. A ZAMCOPS officer will activate your account shortly." if m.legacy_import and m.status == Member.Status.PENDING_PAYMENT else "Your fee was received. Complete your registration by getting your first work approved."
    Notification.objects.create(user=m.user, title="Payment received", body=body)


def ready_to_activate(member: Member) -> bool:
    return bool(member.legacy_import and member.status == Member.Status.PENDING_PAYMENT
                and member.payments.filter(purpose="ACTIVATION", status__in=["SUCCEEDED", "PARTIALLY_REFUNDED"]).exists())


@transaction.atomic
def activate_imported(member: Member, officer, request=None):
    """Staff activate a member who was added from a CSV import — only once their activation fee is confirmed paid.
    Their imported works are then registered (approved) in the same step."""
    from apps.repertoire.legacy import release_works

    member = Member.objects.select_for_update().get(pk=member.pk)
    if not member.legacy_import or member.status != Member.Status.PENDING_PAYMENT:
        raise MembershipError("Only members added by ZAMCOPS staff and awaiting activation can be activated here.")
    paid = member.payments.filter(purpose="ACTIVATION", status__in=["SUCCEEDED", "PARTIALLY_REFUNDED"]).first()
    if not paid:
        raise MembershipError("The activation fee has not been paid. Accounts are activated only after a confirmed payment.")
    today = timezone.localdate()
    member.member_number = f"ZAMC-{CATEGORY_PREFIX[member.category]}-{Sequence.next('member_' + member.category):05d}"
    member.status = Member.Status.ACTIVE
    member.registered_on = today
    member.expires_on = add_months(today, settings.MEMBERSHIP_TERM_MONTHS)
    member.reviewed_by, member.reviewed_at = officer, timezone.now()
    member.save()
    MembershipPeriod.objects.create(member=member, starts_on=today, ends_on=member.expires_on, payment=paid)
    n = release_works(member, officer, request)
    audit.log(officer, "member.activate", member, f"{member.member_number}; {n} imported works registered", request)
    Notification.objects.create(user=member.user, title="Your account is active", body=f"Your membership number is {member.member_number}." + (f" {n} of your works are now registered." if n else ""))
    return member, n


def admit_existing(member: Member, officer=None, request=None) -> bool:
    """Someone imported from WIPO Connect is a ZAMCOPS member already: once their fee is confirmed they are active, with no officer and no first
    work to wait for. People who register through the portal go through applicant and candidate, and are never touched here.
    Never raises, because the payment stands whatever happens here; anyone left over stays under Claimed accounts."""
    try:
        with transaction.atomic():
            m = Member.objects.select_for_update().get(pk=member.pk)
            if m.confirmed_at or not m.fee_paid_at or m.status not in {Member.Status.PENDING_PAYMENT, Member.Status.ACTIVE} or not m.from_wipo:
                return False
            if m.status == Member.Status.PENDING_PAYMENT:
                activate_imported(m, officer, request)
            Member.objects.filter(pk=m.pk, confirmed_at__isnull=True).update(confirmed_at=timezone.now())
            return True
    except Exception:
        log.exception("Member %s has paid but could not be activated", member.pk)
        return False


def admit_waiting() -> int:
    return sum(admit_existing(m) for m in Member.objects.filter(legacy_import=True, fee_paid_at__isnull=False, confirmed_at__isnull=True))


def _extend(member: Member, payment=None):
    today = timezone.localdate()
    grace = settings.MEMBERSHIP_GRACE_DAYS
    old = member.expires_on
    start = old if old and (today - old).days <= grace else today
    end = add_months(start, settings.MEMBERSHIP_TERM_MONTHS * (payment.years if payment else 1))
    MembershipPeriod.objects.create(member=member, starts_on=start, ends_on=end, payment=payment, is_renewal=True)
    member.expires_on = end
    if member.status in {Member.Status.LAPSED, Member.Status.ACTIVE}:
        member.status = Member.Status.ACTIVE
    member.save(update_fields=["expires_on", "status"])
    Notification.objects.create(user=member.user, title="Membership renewed", body=f"Your membership runs until {end:%d %B %Y}.")


@transaction.atomic
def approve(member: Member, officer, request=None):
    member = Member.objects.select_for_update().get(pk=member.pk)
    if member.status != Member.Status.SUBMITTED:
        raise MembershipError("Only a paid, submitted application can be approved.")
    latest = {d.doc_type: d for d in member.documents.order_by("id")}  # a newer copy replaces a refused one
    if any(d.review == "REJECTED" for d in latest.values()):
        raise MembershipError("One of this person's documents was refused and not yet replaced. It must be put right before they can be given membership.")
    today = timezone.localdate()
    member.member_number = f"ZAMC-{CATEGORY_PREFIX[member.category]}-{Sequence.next('member_' + member.category):05d}"
    member.status = Member.Status.ACTIVE
    member.registered_on = today
    first = member.payments.filter(purpose="MEMBERSHIP_FIRST", status__in=["SUCCEEDED", "PARTIALLY_REFUNDED"]).first()
    member.expires_on = add_months(today, settings.MEMBERSHIP_TERM_MONTHS * (first.years if first else 1))
    member.reviewed_by, member.reviewed_at, member.rejection_reason = officer, timezone.now(), ""
    member.save()
    MembershipPeriod.objects.create(member=member, starts_on=today, ends_on=member.expires_on, payment=first)
    audit.log(officer, "member.approve", member, member.member_number, request)
    Notification.objects.create(user=member.user, title="Welcome to ZAMCOPS", body=f"You are now a candidate member. Your membership number is {member.member_number}.")
    return member


@transaction.atomic
def reject(member: Member, officer, reason: str, request=None):
    if not reason.strip():
        raise MembershipError("A reason is required.")
    if member.status != Member.Status.SUBMITTED:
        raise MembershipError("Only a submitted application can be rejected.")
    member.status = Member.Status.REJECTED
    member.rejection_reason, member.reviewed_by, member.reviewed_at = reason, officer, timezone.now()
    member.save()
    audit.log(officer, "member.reject", member, reason, request)
    Notification.objects.create(user=member.user, title="Your application needs changes", body=f"{reason} Correct it under My Membership and send it again. You do not pay again.", url="/membership")


def _back_to_review(member: Member):
    member.status, member.submitted_at, member.rejection_reason = Member.Status.SUBMITTED, timezone.now(), ""
    today = timezone.localdate()
    if member.registration_deadline and member.registration_deadline < today:  # the time ran out while it was with the other side
        member.registration_deadline = add_months(today, settings.REGISTRATION_WINDOW_MONTHS)
    member.save()


@transaction.atomic
def reopen(member: Member, officer, request=None):
    """An officer takes back a "Send back". The fee stays paid, so nobody pays twice."""
    member = Member.objects.select_for_update().get(pk=member.pk)
    if member.status != Member.Status.REJECTED or not member.fee_paid_at:
        raise MembershipError("Only a paid application that was sent back can be opened again.")
    _back_to_review(member)
    audit.log(officer, "member.reopen", member, member.legal_name, request)
    Notification.objects.create(user=member.user, title="Your application is open again", body="ZAMCOPS is looking at your application again. You can send in your works.")


def ask_for_id_back(member: Member, officer, request=None):
    """Ask, in the portal and by email, for the side of the NRC we do not have."""
    from apps.zcore.mail_design import send_notice

    if not member.needs_id_back:
        raise MembershipError("We already have everything we need for this person's ID.")
    title = "Add the back of your NRC"
    if Notification.objects.filter(user=member.user, title=title, created_at__gte=timezone.now() - timedelta(days=1)).exists():
        raise MembershipError("They were already asked in the last 24 hours.")
    body = "ZAMCOPS has the front of your NRC but not the back. Take a clear photo of the back and add it under My Membership, Supporting documents."
    Notification.objects.create(user=member.user, title=title, body=body, url="/membership")
    audit.log(officer, "member.ask_id_back", member, member.legal_name, request)
    try:
        send_notice(member.email, title, title, body)
    except Exception:  # the notice in the portal stays
        log.warning("NRC email could not be sent to member %s", member.pk)


def _years(member: Member, years) -> int:
    from .tariffs import clean_years

    try:
        return clean_years(member.category, years)
    except ValueError as e:
        raise MembershipError(str(e)) from e


def start_renewal(member: Member, years: int = 1):
    from apps.payments.models import Payment
    from apps.payments.services import start_payment

    if member.status not in {Member.Status.ACTIVE, Member.Status.LAPSED}:
        raise MembershipError("Only active or lapsed members can renew.")
    return start_payment(member, Payment.Purpose.MEMBERSHIP_RENEWAL, years=_years(member, years))[0]


def current_status(member: Member) -> str:
    """Active / due / grace / lapsed, from the dates (no scheduler needed)."""
    if member.status not in {Member.Status.ACTIVE, Member.Status.LAPSED} or not member.expires_on:
        return member.status
    days = (member.expires_on - timezone.localdate()).days
    if days >= 0:
        return "DUE_SOON" if days <= 60 else "ACTIVE"
    return "GRACE" if -days <= settings.MEMBERSHIP_GRACE_DAYS else "LAPSED"


def registration_fee(member: Member):
    """What this member pays to activate: the existing-member rate (K55) or the first-registration rate (K105; publishers K1,050)."""
    from .models import Tariff
    from .tariffs import membership_fee

    return Tariff.current(Tariff.Kind.ACTIVATION) if member.existing_member else membership_fee(member.category)


def confirm_membership(member: Member, officer=None, request=None):
    """The first approved work gives the membership: an applicant gets their number and becomes a candidate. Called when a work is approved."""
    if member.confirmed_at:
        return
    if member.status == Member.Status.REJECTED:
        raise MembershipError("This person's application was sent back, so their work cannot be approved. Open the application again first, under Applications.")
    if member.is_applicant:
        member = approve(member, officer, request)
        member.confirmed_at = timezone.now()
        member.save(update_fields=["confirmed_at"])
        return
    member.confirmed_at = timezone.now()
    member.save(update_fields=["confirmed_at"])
    Notification.objects.create(user=member.user, title="Registration complete", body="Your first work was approved. You are now a ZAMCOPS member.")


def sweep_registration_windows() -> int:
    """Lapse everyone whose window ran out before they completed registration (fee paid + a first approved work).
    The fee is non-refundable; to start again they pay it again. Nobody loses it while ZAMCOPS is the one they are waiting for:
    a work under review, or an account that is paid and not yet activated."""
    today = timezone.localdate()
    from django.db.models import Q

    from apps.repertoire.models import Work

    waiting = Q(pk__in=Work.objects.filter(status=Work.Status.SUBMITTED).values("submitted_by")) | Q(
        legacy_import=True, status=Member.Status.PENDING_PAYMENT, fee_paid_at__isnull=False)
    qs = Member.objects.filter(registration_deadline__lt=today).filter(Q(fee_paid_at__isnull=True) | Q(confirmed_at__isnull=True)).exclude(
        status__in=[Member.Status.LAPSED, Member.Status.REJECTED, Member.Status.SUSPENDED, Member.Status.DECEASED]).exclude(waiting)
    n = 0
    for m in qs:
        m.status = Member.Status.LAPSED
        m.save(update_fields=["status"])
        audit.log(None, "member.registration_lapsed", m, f"window ended {m.registration_deadline}; fee paid: {bool(m.fee_paid_at)}")
        Notification.objects.create(user=m.user, title="Registration window ended", body="The 3-month registration window ended before your registration was completed. The fee is non-refundable; pay it again to restart.")
        n += 1
    return n


def closes_on(member: Member) -> date | None:
    """The last day a membership can be renewed before the account closes."""
    return member.expires_on + timedelta(days=settings.MEMBERSHIP_GRACE_DAYS) if member.expires_on else None


def ended_memberships():
    """Full members whose renewal time has run out. Someone still completing registration has their own window."""
    cutoff = timezone.localdate() - timedelta(days=settings.MEMBERSHIP_GRACE_DAYS)
    return Member.objects.filter(status=Member.Status.ACTIVE, confirmed_at__isnull=False, expires_on__lt=cutoff)


def _tell(member: Member, title: str, body: str) -> bool:
    """Tell a member once, in the portal and by email. The title holds the date, so each year has its own."""
    from apps.zcore.mail_design import send_notice

    note, new = Notification.objects.get_or_create(user=member.user, title=title, defaults={"body": body})
    if new and member.user.has_usable_password():
        try:
            send_notice(member.email, title, title, body, "Sign in to the member portal and open My Membership to renew.")
        except Exception:  # the notice in the portal stays; one bad address must not stop the nightly job
            log.warning("Renewal email could not be sent to member %s", member.pk)
    return new


def sweep_lapsed() -> int:
    n = 0
    for m in ended_memberships().select_related("user"):
        if not Member.objects.filter(pk=m.pk, status=Member.Status.ACTIVE, expires_on=m.expires_on).update(status=Member.Status.LAPSED):
            continue  # renewed a moment ago
        audit.log(None, "member.lapsed", m, f"expired {m.expires_on}")
        _tell(m, f"Your ZAMCOPS membership ended on {m.expires_on:%d %B %Y}",
              "It was not renewed in time, so your account is closed for new work. Your works and royalties are safe. Renew to open everything again.")
        n += 1
    return n


def remind_renewals() -> int:
    """Once in the last 30 days, and once when it has ended but can still be renewed."""
    today = timezone.localdate()
    n = 0
    for m in Member.objects.filter(status=Member.Status.ACTIVE, confirmed_at__isnull=False, expires_on__lte=today + timedelta(days=30),
                                   expires_on__gte=today - timedelta(days=settings.MEMBERSHIP_GRACE_DAYS)).select_related("user"):
        if m.expires_on >= today:
            n += _tell(m, f"Your ZAMCOPS membership ends on {m.expires_on:%d %B %Y}", "Renew before then to keep your account open.")
        else:
            n += _tell(m, f"Renew your ZAMCOPS membership by {closes_on(m):%d %B %Y}",
                       f"It ended on {m.expires_on:%d %B %Y}. After {closes_on(m):%d %B %Y} your account closes until you renew.")
    return n


def set_photo(member, upload):
    """Store the member's portrait privately, cropped to a 4:5 portrait JPEG. Pillow re-encodes, which also strips location metadata."""
    from io import BytesIO

    from django.core.files.base import ContentFile
    from PIL import Image, ImageOps

    try:
        img = Image.open(upload)
        img.load()
    except Exception as e:
        raise MembershipError("That picture could not be read. Use a JPG, PNG or WebP photo.") from e
    if img.width < 200 or img.height < 200:
        raise MembershipError("That photo is too small. Use one at least 200 pixels wide and tall.")
    if img.width * img.height > 40_000_000:
        raise MembershipError("That image is too large. Use one under 40 megapixels.")
    img = ImageOps.exif_transpose(img).convert("RGB")
    out = BytesIO()
    ImageOps.fit(img, (640, 800), centering=(0.5, 0.35)).save(out, "JPEG", quality=88)
    if member.photo:
        member.photo.delete(save=False)
    member.photo.save(f"{member.pk}.jpg", ContentFile(out.getvalue()), save=False)
    member.save(update_fields=["photo"])

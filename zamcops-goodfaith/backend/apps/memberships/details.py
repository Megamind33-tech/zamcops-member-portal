"""What ZAMCOPS still needs from someone who is a member already, and asking them for it.

A member imported from WIPO Connect is active as soon as they pay, so their details and papers are completed afterwards.
They may fill in what is blank; what ZAMCOPS already holds is only changed by an officer."""
import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.zcore import audit
from apps.zcore.models import Notification

from .models import Category, Member, MemberDocument
from .services import REQUIRED, MembershipError

log = logging.getLogger(__name__)
D = MemberDocument.DocType
TITLE = "Complete your ZAMCOPS details"
REMIND_DAYS, REMINDERS = 7, 3
DOCS = {D.ID: "id_document", D.ID_BACK: "id_back_document", D.BUSINESS_REG: "business_registration_document"}
ONE_PAGE = ["PASSPORT", "OTHER"]
LABELS = {
    "legal_name": "legal name", "date_of_birth": "date of birth", "national_id_number": "NRC or passport number", "phone": "mobile number", "email": "email address",
    "physical_address": "home address", "nationality": "nationality", "author_category": "type of writing", "registration_number": "company registration number",
    "contact_person": "contact person", "representatives": "a company representative", "business_registration_document": "business registration document",
    "id_document": "photo of the NRC front, or passport", "id_back_document": "photo of the NRC back", "photo": "face photo for the ID card", "signature": "signature",
}


def _fields(category) -> list[str]:
    return REQUIRED[category] + ([] if category == Category.PUBLISHER else ["nationality"])


def still_needed(m: Member) -> list[str]:
    """Keys of LABELS. A document ZAMCOPS refused counts as missing until a new one is sent."""
    out = [f for f in _fields(m.category) if not getattr(m, f)]
    have = set(m.documents.exclude(review="REJECTED").values_list("doc_type", flat=True))
    if m.is_publisher:
        if not m.representatives.exists():
            out.append("representatives")
        want = [D.BUSINESS_REG]
    else:
        want = [D.ID] if m.national_id_type in ONE_PAGE else [D.ID, D.ID_BACK]
        if not m.photo:
            out.append("photo")
    out += [DOCS[t] for t in want if t not in have]
    if not m.signature:
        out.append("signature")
    return out


def incomplete() -> Q:
    """The same rule as still_needed, for a list of members."""
    def lacks(kind):
        return ~Exists(MemberDocument.objects.filter(member=OuterRef("pk"), doc_type=kind).exclude(review="REJECTED"))

    def blank(category):
        q = Q()
        for f in _fields(category):
            q |= Q(**{f"{f}__isnull": True}) if f == "date_of_birth" else Q(**{f: ""})
        return q

    person = Q(photo="") | lacks(D.ID) | (~Q(national_id_type__in=ONE_PAGE) & lacks(D.ID_BACK))
    company = Q(representatives__isnull=True) | lacks(D.BUSINESS_REG)
    return (Q(signature="") | (Q(category=Category.PUBLISHER) & (company | blank(Category.PUBLISHER)))
            | (~Q(category=Category.PUBLISHER) & person)
            | (Q(category=Category.COMPOSER) & blank(Category.COMPOSER)) | (Q(category=Category.AUTHOR) & blank(Category.AUTHOR)))


def can_fill(m: Member) -> list[str]:
    """Details an active member may still add themselves: only the blank ones."""
    if m.status != Member.Status.ACTIVE:
        return []
    out = [f for f in _fields(m.category) + ["postal_address"] if f != "email" and not getattr(m, f)]
    if not m.is_publisher and (not m.national_id_type or not m.national_id_number):
        out.append("national_id_type")
    return out


def in_words(keys) -> str:
    words = [LABELS[k] for k in keys]
    return ", ".join(words[:-1]) + " and " + words[-1] if len(words) > 1 else "".join(words)


def _asked(m: Member):
    return Notification.objects.filter(user=m.user, title=TITLE)


def _send(m: Member, keys) -> None:
    from apps.zcore.mail_design import send_notice

    body = f"ZAMCOPS still needs: {in_words(keys)}. Sign in and add them under My Membership. Your phone's camera is enough for the photos."
    Notification.objects.create(user=m.user, title=TITLE, body=body, url="/membership")
    if m.email and not m.email.endswith(".invalid"):
        try:
            send_notice(m.email, TITLE, TITLE, body, link=("Complete my details", settings.PUBLIC_SITE_URL.rstrip("/") + "/membership"))
        except Exception:  # the notice in the portal stays; one bad address must not stop the nightly job
            log.warning("Details email could not be sent to member %s", m.pk)


def ask(m: Member, officer, request=None) -> None:
    """An officer asks now."""
    keys = still_needed(m)
    if m.status != Member.Status.ACTIVE or not m.fee_paid_at:
        raise MembershipError("Only an active member can be asked.")
    if not keys:
        raise MembershipError("We already have everything we need from this person.")
    if _asked(m).filter(created_at__gte=timezone.now() - timedelta(days=1)).exists():
        raise MembershipError("They were already asked in the last 24 hours.")
    _send(m, keys)
    audit.log(officer, "member.ask_details", m, in_words(keys), request)


def remind() -> int:
    """Every night: active members with something missing are asked at once, then a week and two weeks later. After that an officer calls them."""
    from apps.zcore.mailing import left_today

    left, n = left_today(), 0
    since = timezone.now() - timedelta(days=REMIND_DAYS)
    for m in Member.objects.filter(incomplete(), status=Member.Status.ACTIVE, fee_paid_at__isnull=False, user__is_active=True).distinct().select_related("user").order_by("id"):
        if left is not None and n >= left:
            break  # the email plan's daily limit; the rest are asked the next night
        if not m.user.has_usable_password() or _asked(m).filter(created_at__gte=since).exists() or _asked(m).count() >= REMINDERS:
            continue
        if keys := still_needed(m):
            _send(m, keys)
            n += 1
    return n

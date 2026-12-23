import itertools
from datetime import date
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from apps.accounts.models import Role, User
from apps.memberships.models import Category, Member, MemberDocument, Representative
from apps.payments import services as pay
from apps.payments.models import Payment
from apps.payments.providers.mock import MockProvider

_n = itertools.count(1)


def make_user(email, password="x" * 12, **kw):
    kw.setdefault("role", Role.MEMBER)
    return User.objects.create_user(username=email.lower(), email=email.lower(), password=password, **kw)


def make_super(email, password="x" * 12):
    return User.objects.create_superuser(username=email.lower(), email=email.lower(), password=password, role=Role.STAFF)

PDF = b"%PDF-1.4 test"


def make_member(category=Category.COMPOSER, status=Member.Status.ACTIVE, **kw) -> Member:
    n = next(_n)
    u = make_user(f"m{n}@example.zm", "x" * 12)
    m = Member.objects.create(
        user=u, category=category, status=status, legal_name=kw.pop("legal_name", f"Member Number{n}"),
        date_of_birth=date(1990, 1, 1), national_id_type="NRC", national_id_number=f"{100000 + n}/10/1",
        phone=f"097{1000000 + n}", email=u.email, physical_address="Lusaka", author_category="LYRICIST" if category == "AUTHOR" else "",
        registration_number="PACRA1" if category == "PUBLISHER" else "", contact_person="Contact" if category == "PUBLISHER" else "",
        is_legal_entity=category == "PUBLISHER", **kw,
    )
    if status == Member.Status.ACTIVE and not kw.get("fee_paid_at"):  # an established, fully registered member
        from django.utils import timezone

        Member.objects.filter(pk=m.pk).update(fee_paid_at=timezone.now(), confirmed_at=timezone.now())
        m.refresh_from_db()
    return m


def complete_application(m: Member):
    from apps.memberships.services import record_consent

    record_consent(m)
    if m.is_publisher:
        Representative.objects.create(member=m, full_name="Director One", is_authorised_signatory=True)
        MemberDocument.objects.create(member=m, doc_type="BUSINESS_REG", file=SimpleUploadedFile("reg.pdf", PDF))
    else:
        MemberDocument.objects.create(member=m, doc_type="ID", file=SimpleUploadedFile("id.pdf", PDF))
        MemberDocument.objects.create(member=m, doc_type="ID_BACK", file=SimpleUploadedFile("back.pdf", PDF))


def settle(payment: Payment, ok=True) -> Payment:
    """Drive the mock gateway, then confirm the way the app does: by asking the provider."""
    MockProvider.settle(payment.reference, succeed=ok)
    return pay.verify_and_confirm(payment)


def activate(m: Member):
    """Take a member through the real flow to ACTIVE."""
    from apps.memberships import services as ms

    complete_application(m)
    m.status = Member.Status.DRAFT
    m.fee_paid_at = m.confirmed_at = None  # a new registrant: nothing paid yet
    m.save()
    p = ms.submit_application(m)
    settle(p)
    m.refresh_from_db()
    officer = make_super(f"o{next(_n)}@example.zm", "x" * 12)
    ms.approve(m, officer)
    m.refresh_from_db()
    ms.confirm_membership(m)  # stands in for a first approved work; tests of the unconfirmed state use ms.approve directly
    m.refresh_from_db()
    return m


class Base(TestCase):
    pass


ANSWERS = {"beat": "ME", "borrowed": "", "nobody_left": True}  # nobody else helped to make these songs


def submit_and_pay(client, url):
    """Submit a song or album; when a fee is due, pay it and return the item as it then stands."""
    if "/albums/" in url:
        client.post(f"{url}/credits/", ANSWERS, format="json")
    r = client.post(f"{url}/submit/", {"declared": True}, format="json")
    if "payment" not in r.data:
        return r
    ref = r.data["payment"]["reference"]
    client.post(f"/api/zam/payments/{ref}/pay/")
    settle(Payment.objects.get(reference=ref))
    return client.get(f"{url}/")

from datetime import date, timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.zcore.models import AuditLog
from apps.memberships import services as ms
from apps.memberships.models import Member, MemberDocument
from apps.payments.models import Payment

from .helpers import make_super, make_user, PDF, activate, complete_application, make_member, settle


class RegistrationTests(TestCase):
    def draft(self, cat):
        m = make_member(cat, status=Member.Status.DRAFT)
        return m

    def test_incomplete_application_cannot_be_submitted(self):
        m = self.draft("COMPOSER")
        with self.assertRaisesMessage(ms.MembershipError, "privacy_consent_at"):
            ms.submit_application(m)
        with self.assertRaisesMessage(ms.MembershipError, "id_document"):
            ms.submit_application(m)

    def test_composer_flow_k100_then_officer_approval_and_number(self):
        m = self.draft("COMPOSER")
        complete_application(m)
        p = ms.submit_application(m)
        self.assertEqual(p.amount, 105)
        m.refresh_from_db()
        self.assertEqual(m.status, "PENDING_PAYMENT")
        settle(p)
        m.refresh_from_db()
        self.assertEqual(m.status, "SUBMITTED")
        self.assertIsNone(m.member_number)  # no number until an officer approves
        officer = make_super("o@example.zm", "x" * 12)
        ms.approve(m, officer)
        m.refresh_from_db()
        self.assertRegex(m.member_number, r"^ZAMC-C-\d{5}$")
        self.assertEqual(m.status, "ACTIVE")
        self.assertEqual(m.expires_on.year, timezone.localdate().year + 1)
        self.assertTrue(AuditLog.objects.filter(action="member.approve").exists())

    def test_author_k100_and_publisher_k1000(self):
        a = self.draft("AUTHOR")
        complete_application(a)
        self.assertEqual(ms.submit_application(a).amount, 105)
        p = self.draft("PUBLISHER")
        complete_application(p)
        self.assertEqual(ms.submit_application(p).amount, 1050)

    def test_publisher_needs_representative_and_business_registration(self):
        p = self.draft("PUBLISHER")
        from apps.memberships.services import record_consent

        record_consent(p)
        with self.assertRaises(ms.MembershipError) as cm:
            ms.submit_application(p)
        self.assertIn("representatives", str(cm.exception))
        self.assertIn("business_registration_document", str(cm.exception))

    def test_member_numbers_are_unique_and_sequential_per_category(self):
        a, b = activate(make_member("COMPOSER", Member.Status.DRAFT)), activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.assertNotEqual(a.member_number, b.member_number)
        self.assertEqual(int(b.member_number[-5:]), int(a.member_number[-5:]) + 1)

    def test_cannot_approve_unpaid_or_with_rejected_document(self):
        m = self.draft("COMPOSER")
        officer = make_super("o@example.zm", "x" * 12)
        with self.assertRaises(ms.MembershipError):
            ms.approve(m, officer)
        complete_application(m)
        settle(ms.submit_application(m))
        MemberDocument.objects.filter(member=m).update(review="REJECTED")
        with self.assertRaises(ms.MembershipError):
            ms.approve(m, officer)

    def test_rejection_needs_a_reason_and_notifies(self):
        m = self.draft("COMPOSER")
        complete_application(m)
        settle(ms.submit_application(m))
        m.refresh_from_db()
        officer = make_super("o@example.zm", "x" * 12)
        with self.assertRaises(ms.MembershipError):
            ms.reject(m, officer, "  ")
        ms.reject(m, officer, "ID is unreadable")
        m.refresh_from_db()
        self.assertEqual(m.status, "REJECTED")
        self.assertEqual(m.user.zam_notifications.count(), 2)  # payment received + rejection

    def test_duplicate_id_phone_and_email_are_blocked_by_the_database(self):
        a = make_member("COMPOSER")
        for field, value in [("national_id_number", a.national_id_number), ("phone", a.phone), ("email", a.email.upper())]:
            u = make_user(f"dup{field}@example.zm", "x" * 12)
            kw = dict(user=u, category="COMPOSER", legal_name="Someone Else", phone="0977654321", email="other@example.zm",
                      national_id_type="NRC", national_id_number="999999/99/9")
            kw[field] = value
            with self.assertRaises(IntegrityError), transaction.atomic():
                Member.objects.create(**kw)

    def test_same_nrc_written_differently_is_still_a_duplicate(self):
        a = make_member("COMPOSER")
        u = make_user("x@example.zm", "x" * 12)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Member.objects.create(user=u, category="COMPOSER", legal_name="Z", phone="0975555555", email="x@example.zm",
                                  national_id_type="NRC", national_id_number=a.national_id_number.replace("/", " ").lower())

    def test_phone_formats_normalise(self):
        from apps.memberships.normalize import normalize_phone

        self.assertEqual({normalize_phone(p) for p in ["0977123456", "+260 977 123 456", "260977123456", "097-7123456"]}, {"+260977123456"})

    def test_probable_duplicate_by_name_and_birthdate_is_flagged_not_blocked(self):
        a = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Chanda Mulenga"))
        b = make_member("COMPOSER", Member.Status.DRAFT, legal_name="mulenga  CHANDA")
        complete_application(b)
        ms.submit_application(b)
        b.refresh_from_db()
        self.assertIn(a.member_number, b.duplicate_flag)
        self.assertEqual(b.status, "PENDING_PAYMENT")

    def test_consent_is_recorded_with_notice_version(self):
        m = self.draft("COMPOSER")
        ms.record_consent(m)
        self.assertIsNotNone(m.privacy_consent_at)
        self.assertTrue(m.privacy_notice_version)


class RenewalTests(TestCase):
    def setUp(self):
        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT))

    def renew(self):
        p = ms.start_renewal(self.m)
        settle(p)
        self.m.refresh_from_db()
        return p

    def test_renewal_fee_is_k50_and_continues_from_expiry(self):
        old = self.m.expires_on
        p = self.renew()
        self.assertEqual(p.amount, 50)
        self.assertEqual(self.m.expires_on.year, old.year + 1)
        self.assertEqual(self.m.expires_on.month, old.month)
        self.assertEqual(self.m.periods.count(), 2)

    def test_renewal_inside_grace_continues_old_term(self):
        Member.objects.filter(pk=self.m.pk).update(expires_on=timezone.localdate() - timedelta(days=10))
        self.m.refresh_from_db()
        old = self.m.expires_on
        self.renew()
        self.assertEqual(self.m.expires_on, ms.add_months(old, 12))

    def test_renewal_after_grace_starts_from_today(self):
        Member.objects.filter(pk=self.m.pk).update(expires_on=timezone.localdate() - timedelta(days=100), status="LAPSED")
        self.m.refresh_from_db()
        self.renew()
        self.assertEqual(self.m.status, "ACTIVE")
        self.assertEqual(self.m.expires_on, ms.add_months(timezone.localdate(), 12))

    def test_publisher_renewal_is_k1050_a_year(self):
        pub = activate(make_member("PUBLISHER", Member.Status.DRAFT))
        self.assertEqual(ms.start_renewal(pub).amount, 1050)
        before = pub.expires_on
        p = ms.start_renewal(pub, years=3)
        self.assertEqual((p.amount, p.years), (3150, 3))
        settle(p)
        pub.refresh_from_db()
        self.assertEqual(pub.expires_on, ms.add_months(before, 36))
        with self.assertRaises(ms.MembershipError):
            ms.start_renewal(self.m, years=2)

    def test_publisher_joining_for_two_years_is_approved_for_two(self):
        pub = make_member("PUBLISHER", Member.Status.DRAFT)
        complete_application(pub)
        p = ms.submit_application(pub, years=2)
        self.assertEqual(p.amount, 2100)
        settle(p)
        pub.refresh_from_db()
        pub = ms.approve(pub, None)
        self.assertEqual(pub.expires_on, ms.add_months(timezone.localdate(), 24))

    def test_cannot_renew_while_unapproved(self):
        m = make_member("COMPOSER", status=Member.Status.SUBMITTED)
        with self.assertRaises(ms.MembershipError):
            ms.start_renewal(m)

    def test_status_phases_and_sweep(self):
        today = timezone.localdate()
        for delta, want in [(120, "ACTIVE"), (30, "DUE_SOON"), (-5, "GRACE"), (-45, "LAPSED")]:
            Member.objects.filter(pk=self.m.pk).update(expires_on=today + timedelta(days=delta))
            self.m.refresh_from_db()
            self.assertEqual(ms.current_status(self.m), want, delta)
        self.assertEqual(ms.sweep_lapsed(), 1)
        self.m.refresh_from_db()
        self.assertEqual(self.m.status, "LAPSED")

    def test_composer_renewal_adds_no_service_fee(self):
        from apps.payments.models import TechFeeEntry

        self.renew()
        self.assertEqual(TechFeeEntry.objects.filter(member=self.m).count(), 1)  # the registration only

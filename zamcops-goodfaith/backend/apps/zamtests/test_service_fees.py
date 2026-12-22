"""The monthly service fee statement: closed months never change, and only the super admin sees or settles them."""
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.test import TestCase
from rest_framework.test import APIClient

from apps.payments import services as pay
from apps.payments import statements as st
from apps.payments.models import ServiceFeeSettlement, TechFeeEntry
from apps.zcore.models import AuditLog

from .helpers import make_member, make_super, settle
from .test_staff_api import cl, officer

URL = "/api/zam/staff/service-fees/"


def at(*a):
    return datetime(*a, tzinfo=ZoneInfo("Africa/Lusaka"))


class ServiceFeeStatementTests(TestCase):
    def setUp(self):
        self.p = settle(pay.start_payment(make_member("PUBLISHER"), "MEMBERSHIP_RENEWAL", years=2)[0])
        TechFeeEntry.objects.update(accrued_at=at(2026, 1, 31, 23, 30))  # still January in Lusaka
        boss = make_super("boss@example.zm")
        boss.is_2fa_enabled = True
        boss.save()
        self.fo = cl(boss)

    def test_month_totals_use_lusaka_time(self):
        d = self.fo.get(URL + "?month=2026-01").data
        self.assertEqual((d["due"], d["closed"], d["settled"], d["lines"][0]["count"]), ("80.00", True, None, 1))
        self.assertEqual(Decimal(self.fo.get(URL + "?month=2026-02").data["due"]), 0)

    def test_refund_comes_off_the_month_it_happened(self):
        pay.record_refund(self.p, self.p.amount, "Paid twice", None)
        TechFeeEntry.objects.update(reversed_at=at(2026, 3, 2))
        self.assertEqual(st.statement(st.parse_month("2026-01"))["due"], "80.00")
        self.assertEqual(st.statement(st.parse_month("2026-03"))["due"], "-80.00")

    def test_settle_once_with_a_reference(self):
        post = lambda **d: self.fo.post(URL, d, format="json")  # noqa: E731
        self.assertEqual(post(month="2026-01", reference=" ").status_code, 409)
        r = post(month="2026-01", reference="BANK-1")
        self.assertEqual((r.status_code, r.data["settled"]["amount"]), (200, "80.00"))
        self.assertEqual(post(month="2026-01", reference="BANK-2").status_code, 409)
        self.assertEqual(ServiceFeeSettlement.objects.get().reference, "BANK-1")
        self.assertTrue(AuditLog.objects.filter(action="servicefee.settle").exists())

    def test_cannot_settle_an_empty_or_unfinished_month(self):
        TechFeeEntry.objects.update(accrued_at=st.timezone.now())
        for m in ("", "2026-01", "2026-13", "nonsense"):
            self.assertEqual(self.fo.post(URL, {"month": m, "reference": "X"}, format="json").status_code, 409, m)

    def test_csv_lists_each_payment_without_names(self):
        body = self.fo.get("/api/zam/staff/service-fees.csv?month=2026-01").content.decode()
        self.assertIn(f"2026-01-31,{self.p.reference}", body)
        self.assertNotIn(self.p.member.legal_name, body)

    def test_super_admin_only(self):
        for c in (APIClient(), cl(officer("FINANCE_OFFICER")), cl(officer("MEMBERSHIP_OFFICER")), cl(self.p.member.user)):
            self.assertIn(c.get(URL).status_code, (401, 403))
            self.assertIn(c.post(URL, {"month": "2026-01", "reference": "X"}, format="json").status_code, (401, 403))

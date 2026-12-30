from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase

from apps.payments.models import Payment, Refund
from apps.payments.statements import LUSAKA
from apps.royalties.models import PayoutRequest

from .helpers import make_member, make_super
from .test_staff_api import S, cl, officer

NOW = datetime(2026, 3, 10, 9, tzinfo=LUSAKA)


class GrowthTests(TestCase):
    def setUp(self):
        self.m = make_member()
        self.c = cl(officer("GENERAL_MANAGER"))
        clock = patch("django.utils.timezone.now", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)

    def pay(self, amount, *at, status="SUCCEEDED", provider="x"):
        return Payment.objects.create(member=self.m, purpose="SONG", amount=Decimal(amount), status=status, provider=provider, verified_at=datetime(*at, tzinfo=LUSAKA))

    def get(self, **q):
        return self.c.get(f"{S}/payments/summary/", q).data

    def test_months_compare_the_same_days_and_follow_lusaka(self):
        self.pay("100", 2026, 2, 5)
        self.pay("300", 2026, 2, 20)  # later in last month than today is in this one
        self.pay("50", 2026, 3, 1, 0, 30)  # still February in London
        self.pay("100", 2026, 3, 9)
        self.pay("999", 2026, 3, 9, status="PENDING")
        self.pay("999", 2026, 3, 9, provider="lenco-sandbox")  # pretend money
        d = self.get(months=6)
        self.assertEqual([m["month"] for m in d["months"]], ["2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03"])
        self.assertEqual([Decimal(m["amount"]) for m in d["months"][-2:]], [400, 150])
        self.assertEqual((Decimal(d["now"]), Decimal(d["before"]), d["change"]), (150, 100, 50))
        self.assertEqual((Decimal(d["last_month"]), Decimal(d["all_time"])), (400, 550))
        self.assertEqual(d["parts"][0]["count"], 4)
        self.assertEqual(len(self.get(months=12)["months"]), 12)

    def test_a_refund_lowers_the_month_it_was_made_in(self):
        p = self.pay("100", 2026, 2, 5, status="PARTIALLY_REFUNDED")
        Refund.objects.filter(pk=Refund.objects.create(payment=p, amount=40, reason="x").pk).update(created_at=NOW)
        d = self.get(months=6)
        self.assertEqual([Decimal(m["amount"]) for m in d["months"][-2:]], [100, -40])
        self.assertEqual((Decimal(d["all_time"]), d["refunded"]["count"]), (60, 1))

    def test_the_overview_shows_only_what_the_officer_may_open(self):
        self.pay("100", 2026, 3, 9)
        url = f"{S}/overview/pulse/"
        d = self.c.get(url).data
        self.assertEqual((set(d), Decimal(d["money"]["now"]), len(d["money"]["months"])), ({"money", "oldest"}, 100, 6))
        self.assertEqual(set(cl(officer("MEMBERSHIP_OFFICER")).get(url).data), {"members", "oldest"})
        self.assertEqual(set(cl(officer("REPERTOIRE_OFFICER")).get(url).data), {"works", "oldest"})
        u = officer("FINANCE_OFFICER")
        u.closed_pages = ["payments"]
        u.save()
        self.assertEqual(set(cl(u).get(url).data), {"oldest"})
        boss = make_super("root@example.zm")
        boss.is_2fa_enabled = True
        boss.save()
        self.assertEqual(set(cl(boss).get(url).data), {"money", "members", "works", "activity", "oldest"})

    def test_money_out_and_who_may_see(self):
        PayoutRequest.objects.create(member=self.m, amount=70, method="MTN_MOMO", account_name="A", account_number="1", status="PAID", processed_at=NOW)
        d = self.get(side="out")
        self.assertEqual((Decimal(d["now"]), d["change"], d["parts"][0]["label"]), (70, None, "Paid to members"))
        self.assertNotIn("fee", str(d).lower())
        self.assertEqual(cl(officer("MEMBERSHIP_OFFICER")).get(f"{S}/payments/summary/").status_code, 403)

    def test_the_service_fee_is_not_counted_as_money_in(self):
        a = self.pay("237", 2026, 3, 2)
        Payment.objects.filter(pk=a.pk).update(service_fee=37)
        part = self.pay("237", 2026, 3, 3, status="PARTIALLY_REFUNDED")
        full = self.pay("237", 2026, 3, 4, status="REFUNDED")
        Payment.objects.filter(pk__in=[part.pk, full.pk]).update(service_fee=37)
        for p, amount in ((part, 50), (full, 100), (full, 137)):
            Refund.objects.filter(pk=Refund.objects.create(payment=p, amount=amount, reason="x").pk).update(created_at=NOW)
        d = self.get(months=6)
        # 200 kept from the first, 150 from the part refund, nothing from the full one
        self.assertEqual((Decimal(d["now"]), Decimal(d["all_time"]), Decimal(d["period"]), Decimal(d["parts"][0]["amount"])), (350, 350, 350, 600))
        self.assertEqual(Decimal(self.c.get(f"{S}/overview/pulse/").data["money"]["now"]), 350)

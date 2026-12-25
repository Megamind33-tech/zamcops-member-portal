"""People who claimed their account from the ZAMCOPS register: they show under Members once they pay, and staff see where the others are."""
from io import StringIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from apps.memberships import services as ms
from apps.memberships.models import Member
from apps.payments.models import Payment
from apps.wipo import sync
from apps.wipo.models import WipoName, WipoParty

from .helpers import make_member, settle
from .test_api import client_for
from .test_invites import API, PW, code
from .test_staff_api import S, cl, officer, submitted
from .test_wipo import fake_wipo


class ClaimedTests(TestCase):
    def setUp(self):
        cache.clear()
        sync.run(fake_wipo())
        WipoParty.objects.filter(party_id=10).update(main_id="133-10-R")
        self.c = cl(officer("MEMBERSHIP_OFFICER"))

    def claim(self):
        c = APIClient()
        c.post(f"{API}/open-account/", {"code": "133-10-R"})
        self.assertEqual(c.post(f"{API}/open-account/finish/", {"code": "133-10-R", "otp": code(), "password": PW, "consent": True}).status_code, 200)
        return Member.objects.get(email="chanda@example.zm")

    def pay(self, m, ok=True):
        r = client_for(m.user).post(f"{API}/me/activation/pay/")
        self.assertEqual(r.status_code, 201, r.data)
        settle(Payment.objects.get(reference=r.data["reference"]), ok=ok)

    def members(self, **q):
        return self.c.get(f"{S}/members/", q).data

    def stage(self, stage, **q):
        return self.c.get(f"{S}/members/claimed/", {"stage": stage, **q}).data

    def why(self, stage, m):
        return next((r["why"] for r in self.stage(stage)["results"] if r["id"] == m.id), None)

    def test_a_member_from_wipo_connect_is_a_full_member_and_active_once_the_payment_is_confirmed(self):
        before = self.stage("unclaimed")
        self.assertIn("Chanda Composer", [r["name"] for r in before["results"]])
        m = self.claim()
        self.assertEqual(m.standing, "Full member, fee not paid")
        self.assertEqual((self.members()["total"], self.why("unpaid", m), self.stage("unclaimed")["total"]), (0, "not_tried", before["total"] - 1))
        self.pay(m, ok=False)
        self.assertEqual(self.why("unpaid", m), "failed")
        self.assertEqual(self.c.post(f"{S}/members/{m.id}/activate/").status_code, 409)
        self.pay(m)
        m.refresh_from_db()
        self.assertEqual((m.status, m.standing, m.is_member, bool(m.member_number), m.full_member_on), ("ACTIVE", "Full member", True, True, None))
        d = self.members()
        self.assertEqual((d["total"], d["results"][0]["status_label"], d["results"][0]["waiting"], d["counts"]["WAITING"]), (1, "Full member", "", 0))
        self.assertEqual((d["results"][0]["works"], d["results"][0]["wipo_works"]), (0, 3))  # their songs are in WIPO Connect
        self.assertEqual(self.c.get(f"{S}/applications/{m.id}/").data["wipo"]["works"], 3)
        self.assertEqual((self.why("active", m), self.why("paid", m)), ("done", None))
        self.assertEqual(client_for(m.user).get(f"{API}/me/certificate.pdf").status_code, 200)

    def test_one_who_paid_before_this_is_put_right_by_the_command(self):
        m = self.claim()
        with patch("apps.memberships.services.admit_existing", return_value=False):
            self.pay(m)
        d = self.members()
        self.assertEqual((d["results"][0]["waiting"], d["counts"]["WAITING"], self.why("paid", m)), ("Paid, but not activated yet", 1, "activate"))
        self.assertTrue(self.c.get(f"{S}/applications/{m.id}/").data["can_activate"])
        self.assertEqual(self.c.get(f"{S}/overview/").data["imports_ready_to_activate"], 1)
        for n in (1, 0):
            out = StringIO()
            call_command("admit_existing", stdout=out)
            self.assertIn(f"{n} paid member(s) activated", out.getvalue())
        self.assertEqual(self.members()["results"][0]["status_label"], "Full member")

    def test_an_officer_can_still_press_activate(self):
        m = self.claim()
        with patch("apps.memberships.services.admit_existing", return_value=False):
            self.pay(m)
        self.assertEqual(self.c.post(f"{S}/members/{m.id}/activate/").status_code, 200)
        m.refresh_from_db()
        self.assertEqual((m.standing, m.is_member), ("Full member", True))

    def test_someone_who_registers_through_the_portal_stays_an_applicant_then_a_candidate(self):
        m = submitted()
        WipoName.objects.filter(party_id=10).update(member=m, match=WipoName.Match.CONFIRMED)  # even when linked later
        call_command("admit_existing", stdout=StringIO())
        m.refresh_from_db()
        self.assertEqual((m.status, m.standing, self.members()["total"], self.stage("paid")["total"]), ("SUBMITTED", "Applicant", 0, 0))
        ms.confirm_membership(m)
        m.refresh_from_db()
        self.assertEqual(m.standing, "Candidate")

    def test_reasons_search_and_download(self):
        a = make_member("COMPOSER", "PENDING_PAYMENT", legal_name="Half Done", legacy_import=True)
        b = make_member("COMPOSER", "LAPSED", legal_name="Out Oftime", legacy_import=True)
        d = self.stage("unpaid")
        self.assertEqual({r["why"]: r["count"] for r in d["reasons"]}, {"not_tried": 1, "window": 1})
        self.assertEqual([r["id"] for r in self.stage("unpaid", why="window")["results"]], [b.id])
        self.assertEqual([r["id"] for r in self.stage("unpaid", q="half")["results"]], [a.id])
        csv = self.c.get(f"{S}/members/claimed.csv", {"stage": "unpaid"}).content.decode()
        self.assertIn("Half Done", csv)
        self.assertIn("Out Oftime", csv)

    def test_officers_see_only_their_own_kind_of_member(self):
        m = self.claim()
        self.pay(m)
        po = cl(officer("PUBLISHER_OFFICER"))
        self.assertEqual(po.get(f"{S}/members/").data["total"], 0)
        self.assertEqual(po.get(f"{S}/members/claimed/").data["counts"]["active"], 0)
        self.assertEqual(po.post(f"{S}/members/{m.id}/activate/").status_code, 404)
        self.assertNotIn("Composer or author", {r["category_label"] for r in po.get(f"{S}/members/claimed/", {"stage": "unclaimed"}).data["results"]})
        self.assertEqual(cl(officer("FINANCE_OFFICER")).get(f"{S}/members/claimed/").status_code, 403)

    def test_wipo_names_stay_hidden_from_an_officer_whose_wipo_page_is_closed(self):
        u = officer("MEMBERSHIP_OFFICER", email="closed@example.zm")
        u.closed_pages = ["wipo"]
        u.save()
        self.assertEqual(cl(u).get(f"{S}/members/claimed/", {"stage": "unclaimed"}).data["total"], 0)

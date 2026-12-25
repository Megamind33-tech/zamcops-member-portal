from datetime import timedelta
from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.memberships import details
from apps.memberships import services as ms
from apps.memberships.models import Member
from apps.payments.models import Payment
from apps.repertoire import services as svc

from .helpers import make_member, settle
from .test_api import API, client_for


class EndedMembershipTests(TestCase):
    def setUp(self):
        self.m = make_member("COMPOSER", member_number="ZAMC-C-90001")
        self.w = svc.create_work(self.m, "Kwacha Dance")
        self.c = client_for(self.m.user)

    def ends(self, days):
        Member.objects.filter(pk=self.m.pk).update(expires_on=timezone.localdate() + timedelta(days=days))

    def nightly(self, *args):
        out = StringIO()
        call_command("sweep_registrations", *args, stdout=out)
        self.m.refresh_from_db()
        return out.getvalue()

    def test_open_through_the_extra_days_then_closed(self):
        self.ends(-30)
        self.nightly()
        self.assertEqual(self.m.status, "ACTIVE")
        self.assertEqual(self.c.post(f"{API}/works/", {"title": "New", "work_type": "SONG"}, format="json").status_code, 201)
        self.ends(-31)
        self.assertIn("1 membership(s) would be closed", self.nightly("--check"))
        self.assertEqual(self.m.status, "ACTIVE")
        self.nightly()
        self.assertEqual(self.m.status, "LAPSED")

    def test_ended_member_sees_works_but_changes_nothing_until_renewed(self):
        self.ends(-40)
        self.nightly()
        self.assertEqual(len(self.c.get(f"{API}/works/").data), 1)
        d = self.c.get(f"{API}/works/{self.w.pk}/")
        self.assertEqual((d.status_code, d.data["editable"]), (200, False))
        for path, body in (("works/", {"title": "New", "work_type": "SONG"}), (f"works/{self.w.pk}/submit/", {"declared": True}), (f"works/{self.w.pk}/youtube/", {"youtube_url": ""})):
            r = self.c.post(f"{API}/{path}", body, format="json")
            self.assertEqual(r.status_code, 403, path)
            self.assertIn("Renew", r.data["detail"])
        self.assertIn("royalties are safe", self.c.get(f"{API}/me/royalties/").data["cannot_request_reason"])
        self.assertEqual(self.c.get(f"{API}/me/certificate.pdf").status_code, 409)
        r = self.c.post(f"{API}/me/renew/", {}, format="json")
        self.assertEqual(r.status_code, 201)
        settle(Payment.objects.get(reference=r.data["reference"]))
        self.m.refresh_from_db()
        self.assertEqual((self.m.status, self.m.expires_on), ("ACTIVE", ms.add_months(timezone.localdate(), 12)))
        self.assertEqual(self.c.post(f"{API}/works/", {"title": "New", "work_type": "SONG"}, format="json").status_code, 201)
        self.nightly()
        self.assertEqual(self.m.status, "ACTIVE")

    def about_renewal(self):
        return [m for m in mail.outbox if m.subject != details.TITLE]  # the same night also asks for missing details

    def test_each_reminder_goes_once(self):
        for days, words in ((25, "ends on"), (-3, "Renew your"), (-31, "ended on")):
            mail.outbox.clear()
            self.ends(days)
            self.nightly()
            self.nightly()
            self.assertEqual(len(self.about_renewal()), 1, days)
            self.assertIn(words, self.about_renewal()[0].subject)
        mail.outbox.clear()
        Member.objects.filter(pk=self.m.pk).update(status="ACTIVE")
        self.ends(60)
        self.nightly()
        self.assertEqual(self.about_renewal(), [])

    def test_paying_again_after_the_window_is_not_undone_the_next_night(self):
        Member.objects.filter(pk=self.m.pk).update(status="LAPSED", confirmed_at=None, existing_member=True)
        self.ends(-60)
        r = self.c.post(f"{API}/me/activation/pay/")
        settle(Payment.objects.get(reference=r.data["reference"]))
        self.m.refresh_from_db()
        ms.confirm_membership(self.m)
        self.nightly()
        self.assertEqual(self.m.status, "ACTIVE")

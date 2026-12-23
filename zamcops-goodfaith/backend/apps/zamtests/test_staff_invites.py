"""A new officer gets an email, follows the link and chooses their own password; two-factor still comes before the console."""
import re
from datetime import datetime, timedelta
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts import staff_invites
from apps.accounts.models import User
from apps.zcore.models import AuditLog

from .helpers import make_member
from .test_invites import PW
from .test_staff_api import S, cl, officer
from .test_users import U, admin

I = "/api/auth/staff-invite/"


def link(n=-1):
    return re.search(r"/staff/welcome#(\S+)", mail.outbox[n].body).group(1)


class StaffInvitations(TestCase):
    def setUp(self):
        cache.clear()
        self.boss = admin()
        self.c = cl(self.boss)

    def add(self, email="jane@example.zm"):
        r = self.c.post(U, {"email": email, "name": "Jane Banda", "roles": ["FINANCE_OFFICER"]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r

    def accept(self, token, password=PW):
        return APIClient().post(I, {"invite": token, "password": password}, format="json")

    def test_invited_by_email_then_chooses_a_password(self):
        r = self.add()
        self.assertEqual((r.data["sent"], r.data["user"]["invited"], "temporary_password" in r.data), (True, True, False))
        self.assertEqual(mail.outbox[-1].to, ["jane@example.zm"])
        self.assertIn("Finance officer", mail.outbox[-1].body)
        t = link()
        self.assertIn(t, mail.outbox[-1].alternatives[0][0])
        self.assertNotIn(t, str(list(AuditLog.objects.values_list("summary", "data"))))
        self.assertEqual(APIClient().post(I, {"invite": t}, format="json").data, {"name": "Jane Banda", "email": "jane@example.zm"})  # looking does not use it up
        self.assertEqual(self.accept(t, "short").status_code, 400)
        r = self.accept(t)
        self.assertEqual(r.status_code, 200, r.data)
        me = APIClient()
        me.credentials(HTTP_AUTHORIZATION="Token " + r.data["token"])
        d = me.get(f"{S}/me/").data
        self.assertEqual((d["email"], d["two_factor"]), ("jane@example.zm", False))
        self.assertEqual(me.get(f"{S}/payments/").status_code, 403)  # nothing opens before two-factor
        self.assertEqual(self.accept(t, PW + "2").status_code, 400)  # once only
        u = User.objects.get(email="jane@example.zm")
        self.assertTrue(u.check_password(PW))
        self.assertFalse(self.c.get(f"{U}{u.pk}/").data["invited"])
        self.assertTrue(AuditLog.objects.filter(action="account.invite_accepted", actor=u).exists())

    def test_sending_again_ends_the_first_link(self):
        pk, first = self.add().data["user"]["id"], link()
        self.assertEqual(self.c.post(f"{U}{pk}/invite/").status_code, 200)
        self.assertNotEqual(first, link())
        self.assertEqual(self.accept(first).status_code, 400)
        self.assertEqual(self.accept(link()).status_code, 200)

    def test_links_that_do_not_work(self):
        pk, t = self.add().data["user"]["id"], link()
        other = officer("FINANCE_OFFICER", twofa=False)
        for bad in ("", "x", t[:-1] + ("a" if t[-1] != "a" else "b"), f"{other.pk}.{t.partition('.')[2]}", "9" * 30 + ".x", "²." + t):
            self.assertEqual(self.accept(bad).status_code, 400, bad)
        with mock.patch.object(staff_invites.tokens, "_now", return_value=datetime.now() + timedelta(days=staff_invites.DAYS, minutes=1)):
            self.assertEqual(self.accept(t).status_code, 400)
        self.c.post(f"{U}{pk}/suspend/")
        self.assertEqual(self.accept(t).status_code, 400)

    def test_who_can_be_invited(self):
        done = officer("FINANCE_OFFICER")
        self.assertEqual(self.c.post(f"{U}{done.pk}/invite/").status_code, 409)  # set up already: their password stays
        self.assertEqual(self.c.post(f"{U}{make_member().user_id}/invite/").status_code, 409)
        self.assertEqual(self.c.post(f"{U}{self.boss.pk}/invite/").status_code, 409)
        old = officer("REPERTOIRE_OFFICER", twofa=False)  # added earlier with a temporary password
        self.assertEqual(cl(done).post(f"{U}{old.pk}/invite/").status_code, 403)
        self.assertEqual(self.c.post(f"{U}{old.pk}/invite/").status_code, 200)
        self.assertEqual(self.accept(link()).status_code, 200)

    def test_email_that_does_not_go_out(self):
        with mock.patch("apps.accounts.staff_invites.send_notice", side_effect=OSError):
            r = self.add()
            self.assertFalse(r.data["sent"])
            old = officer("REPERTOIRE_OFFICER", twofa=False)
            old.set_password(PW)
            old.save()
            self.assertEqual(self.c.post(f"{U}{old.pk}/invite/").status_code, 503)
        old.refresh_from_db()
        self.assertTrue(old.check_password(PW))  # nothing changed
        self.assertEqual(self.c.post(f"{U}{r.data['user']['id']}/invite/").status_code, 200)

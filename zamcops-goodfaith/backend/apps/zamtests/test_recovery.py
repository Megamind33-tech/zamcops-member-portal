"""An officer who loses their password needs two codes, held by two people."""
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts import recovery
from apps.zcore.models import AuditLog

from .helpers import make_member
from .test_invites import PW, code, wrong
from .test_staff_api import S, cl, officer
from .test_users import U, admin

F, NEW = "/api/auth/forgot/", "another-l0ng-one!"


class TwoPersonRecovery(TestCase):
    def setUp(self):
        cache.clear()
        self.o = officer("FINANCE_OFFICER")
        self.o.set_password(PW)
        self.o.set_name("Finance Person")
        self.o.save()
        self.gm = officer("GENERAL_MANAGER")
        self.c = APIClient()

    def post(self, path, **body):
        return self.c.post(F + path, body, format="json")

    def own_code(self, u=None):
        self.post("", email=(u or self.o).email)
        self.assertEqual(mail.outbox[-1].to, [(u or self.o).email])
        return code()

    def ask(self, u=None):
        return self.post("ask/", email=(u or self.o).email, code=self.own_code(u))

    def test_both_codes_then_the_authenticator(self):
        old = cl(self.o)
        own = self.own_code()
        self.assertEqual(len(mail.outbox), 1)  # nobody senior is troubled until their own email is proved
        self.assertEqual(self.post("ask/", email=self.o.email, code=wrong(own)).status_code, 400)
        self.assertEqual(self.post("finish/", email=self.o.email, code=own, password=NEW).status_code, 400)  # one code is not enough
        r = self.post("ask/", email=self.o.email, code=own)
        self.assertEqual((r.status_code, r.data["sent_to"], mail.outbox[-1].to), (200, ["General manager"], [self.gm.email]))
        self.assertIn("Finance Person", mail.outbox[-1].body)
        self.assertNotIn(self.gm.email, str(r.data))
        t, second = r.data["ticket"], code()
        self.assertEqual(self.post("finish/", ticket=t, code=wrong(second), password=NEW).status_code, 400)
        self.assertEqual(self.post("finish/", ticket=t, code=second, password="short").status_code, 400)
        r = self.post("finish/", ticket=t, code=second, password=NEW)
        self.assertEqual((r.status_code, r.data, len(r.cookies)), (200, {"signed_in": False}, 0))
        self.assertEqual(old.get(f"{S}/me/").status_code, 401)
        self.assertEqual(self.post("finish/", ticket=t, code=second, password=NEW + "2").status_code, 400)
        self.assertTrue(self.c.post("/api/auth/login/", {"username": self.o.username, "password": NEW}, format="json").data["requires_2fa"])
        self.assertIn(self.gm.shown_name, AuditLog.objects.get(action="account.password_reset").summary)
        self.assertEqual({m.to[0] for m in mail.outbox[-2:]}, {self.o.email, self.gm.email})

    def test_who_gets_the_second_code(self):
        boss, chosen = admin(), officer("REPERTOIRE_OFFICER")
        plain = officer("MEMBERSHIP_OFFICER")
        r = cl(boss).post(f"{U}{chosen.id}/set_helper/", {"on": True}, format="json")
        self.assertTrue(r.data["user"]["helps_recovery"])
        self.assertEqual({h.pk for h in recovery.helpers(self.o)}, {self.gm.pk, boss.pk, chosen.pk})
        self.assertEqual({h.pk for h in recovery.helpers(boss)}, {self.gm.pk, chosen.pk})
        self.ask()
        self.assertEqual(len({code(-n) for n in (1, 2, 3)}), 3)  # each their own
        # the last senior officer is helped by the others
        for u in (boss, chosen):
            u.is_active = False
            u.save()
        self.assertEqual({h.pk for h in recovery.helpers(self.gm)}, {self.o.pk, plain.pk})
        self.assertEqual(cl(self.o).post(f"{U}{plain.id}/set_helper/", {"on": True}, format="json").status_code, 403)
        self.assertEqual(cl(admin("b@example.zm")).post(f"{U}{make_member().user_id}/set_helper/", {"on": True}, format="json").status_code, 409)

    def test_limits(self):
        t = self.ask().data["ticket"]
        second = code()
        for _ in range(5):
            self.post("finish/", ticket=t, code=wrong(second), password=NEW)
        self.assertEqual(self.post("finish/", ticket=t, code=second, password=NEW).status_code, 400)
        self.assertEqual(self.post("ask/", ticket=t).status_code, 200)  # send again
        again = code()
        self.gm.is_active = False
        self.gm.save()
        self.assertEqual(self.post("finish/", ticket=t, code=again, password=NEW).status_code, 400)  # suspended since
        self.assertEqual(self.post("ask/", ticket=t).status_code, 400)  # nobody left to ask
        self.gm.is_active = True
        self.gm.save()
        self.assertEqual(self.post("ask/", ticket=t).status_code, 200)
        self.assertEqual(self.post("ask/", ticket=t).status_code, 400)  # three an hour
        self.assertEqual(self.post("ask/", ticket="made-up").status_code, 400)

    def test_nothing_is_sent_for_other_accounts(self):
        off, m = officer("MEMBERSHIP_OFFICER", twofa=False), make_member()
        self.gm.is_active = False
        self.gm.save()
        for u in (off, self.gm):
            self.assertEqual(self.post("", email=u.email).data, {"detail": "sent"})
        self.assertEqual(mail.outbox, [])
        m.user.set_password(PW)
        m.user.save()
        self.assertEqual(self.post("ask/", email=m.user.email, code=self.own_code(m.user)).status_code, 400)  # members need one code only

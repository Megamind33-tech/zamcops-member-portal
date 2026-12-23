"""Invitations to rights owners without an account, emailed codes on a new phone, a forgotten password, and works with problems."""
import re
from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.authentication import COOKIE_NAME
from apps.accounts.models import User
from apps.wipo import sync
from apps.wipo.models import WipoCorrection, WipoParty, WipoShare, WipoWork
from apps.zcore import mailing as ml
from apps.zcore.models import EmailStop, Mailing, MailingRecipient

from .helpers import make_member
from .test_staff_api import cl, officer
from .test_wipo import IPI_A, fake_wipo

API, M = "/api/zam", "/api/zam/staff/mailings/"
PW = "a-long-passw0rd!"
BODY = {"subject": "Open your account", "body": "Dear {name},\n\nWelcome.", "audience": "invite"}


def code(n=-1):
    return re.search(r"^(\d{6})$", mail.outbox[n].body, re.M).group(1)


def wrong(otp):
    return "000000" if otp != "000000" else "111111"


@override_settings(EMAIL_DAILY_LIMIT=0)
class Invitations(TestCase):
    def setUp(self):
        cache.clear()
        sync.run(fake_wipo())
        self.c = cl(officer("MEMBERSHIP_OFFICER"))
        WipoParty.objects.filter(party_id=10).update(main_id="133-10-R")
        self.p = WipoParty.objects.get(party_id=10)

    def send(self, count, limit=None, **kw):
        r = self.c.post(M, {**BODY, **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        with self.captureOnCommitCallbacks(execute=True):
            s = self.c.post(f"{M}{r.data['id']}/send/", {"count": count, "limit": limit}, format="json")
        return Mailing.objects.get(pk=r.data["id"]), s

    def groups(self):
        d = self.c.get(M).data
        return {a["key"]: a["count"] for a in d["audiences"]}, d["invites"]

    def open_account(self):
        c = APIClient()
        self.assertEqual(c.post(f"{API}/open-account/", {"code": self.p.main_id}).data["method"], "email")
        r = c.post(f"{API}/open-account/finish/", {"code": self.p.main_id, "otp": code(), "password": PW, "consent": True})
        self.assertEqual(r.status_code, 200, r.data)
        return c

    def test_invitation_carries_their_own_numbers_and_link(self):
        g, inv = self.groups()
        self.assertEqual((g["invite"], g["remind"], inv["opened"]), (1, 0, 0))
        self.assertGreaterEqual(inv["no_email"], 1)
        _, r = self.send(1)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([m.to for m in mail.outbox], [["chanda@example.zm"]])
        for text in (mail.outbox[0].body, mail.outbox[0].alternatives[0][0]):
            for bit in ("Chanda Composer", IPI_A, self.p.main_id, f"/open-account?code={self.p.main_id}", "6-digit code"):
                self.assertIn(bit, text)
        self.assertNotIn("0977000000", mail.outbox[0].body)
        # nobody is invited twice; after a week they can be reminded
        self.assertEqual(self.groups()[0]["invite"], 0)
        self.assertEqual(self.groups()[0]["remind"], 0)
        MailingRecipient.objects.update(taken_at=timezone.now() - timedelta(days=8))
        self.assertEqual(self.groups()[0]["remind"], 1)
        # the link's number and the emailed code open the account; then there is nobody left to remind
        self.open_account()
        g, inv = self.groups()
        self.assertEqual((g["invite"], g["remind"], inv["opened"], inv["invited"]), (0, 0, 1, 1))

    def people(self, n):
        for i in range(n):
            WipoParty.objects.create(party_id=5000 + i, party_type="N", main_id=f"133-{5000 + i}-R", sort_name=f"PERSON {i}", contacts=[{"type": "HEMAIL", "value": f"p{i}@example.zm"}])

    def test_small_groups_never_reach_the_same_person_twice(self):
        self.people(6)
        self.assertEqual(self.send(7, limit=0)[1].status_code, 409)
        self.send(7, limit=3)
        self.assertEqual((len(mail.outbox), self.groups()[0]["invite"]), (3, 4))
        self.send(4, limit=3)
        self.send(1, limit=50)
        to = [m.to[0] for m in mail.outbox]
        self.assertEqual((len(to), len(set(to)), self.groups()[0]["invite"]), (7, 7, 0))
        # copied from WIPO Connect again under a new row: still not invited again
        MailingRecipient.objects.update(party=None)
        self.assertEqual(self.groups()[0]["invite"], 0)

    def test_a_stopped_sending_continued_later_leaves_out_those_reached_since(self):
        self.people(1)
        d = self.c.post(M, BODY, format="json").data
        self.c.post(f"{M}{d['id']}/send/", {"count": 2}, format="json")  # queued, not yet run
        self.assertEqual(self.groups()[0]["invite"], 0)
        self.c.post(f"{M}{d['id']}/stop/")
        self.send(2, limit=1)
        with self.captureOnCommitCallbacks(execute=True):
            self.c.post(f"{M}{d['id']}/resume/")
        to = [m.to[0] for m in mail.outbox]
        self.assertEqual((len(to), len(set(to))), (2, 2))

    def test_reminders_stop_after_two_and_the_list_shows_everyone(self):
        old = timezone.now() - timedelta(days=8)
        self.send(1)
        for _ in range(2):
            MailingRecipient.objects.update(taken_at=old)
            self.assertEqual(self.send(1, audience="remind")[1].status_code, 200)
            self.assertEqual(self.groups()[0]["remind"], 0)
        MailingRecipient.objects.update(taken_at=old)
        g, inv = self.groups()
        self.assertEqual((g["remind"], inv["enough"], inv["invited"]), (0, 1, 1))
        d = self.c.get(f"{M}people/?show=sent").data
        self.assertEqual((d["total"], d["results"][0]["times"], d["results"][0]["state"]), (1, 3, "enough"))
        self.open_account()
        self.assertEqual(self.c.get(f"{M}people/?show=opened").data["total"], 1)
        self.assertEqual(self.c.get(f"{M}people/?show=sent").data["total"], 0)

    def test_a_corrected_address_is_invited_again(self):
        self.send(1)
        MailingRecipient.objects.update(status="FAILED")
        g, inv = self.groups()
        self.assertEqual((g["invite"], inv["failed"]), (0, 1))
        self.assertEqual(self.c.get(f"{M}people/?show=cannot&q=chanda").data["results"][0]["state"], "failed")
        WipoParty.objects.filter(pk=self.p.pk).update(contacts=[{"type": "HEMAIL", "value": "right@example.zm"}])
        self.assertEqual(self.groups()[0]["invite"], 1)

    def test_a_test_email_shows_made_up_numbers(self):
        r = self.c.post(M, BODY, format="json")
        self.assertEqual(self.c.post(f"{M}{r.data['id']}/test/").status_code, 200)
        self.assertIn("133-00000-R", mail.outbox[0].body)
        self.assertNotIn(IPI_A, mail.outbox[0].body)

    def test_who_is_left_out(self):
        for change in ({"death_date": "2020-01-01"}, {"contacts": []}, {"contacts": [{"type": "HEMAIL", "value": "not an address @"}]}):
            WipoParty.objects.filter(pk=self.p.pk).update(**change)
            self.assertEqual(self.groups()[0]["invite"], 0, change)
            WipoParty.objects.filter(pk=self.p.pk).update(death_date=None, contacts=self.p.contacts)
        other = WipoParty.objects.get(party_id=12)
        WipoParty.objects.filter(pk=other.pk).update(contacts=[{"type": "HEMAIL", "value": "Chanda@example.zm"}])
        g, inv = self.groups()
        self.assertEqual((g["invite"], inv["shared"]), (0, 2))  # one address cannot open two accounts
        WipoParty.objects.filter(pk=other.pk).update(contacts=[])
        m = make_member()
        User.objects.filter(pk=m.user_id).update(email="chanda@example.zm")
        g, inv = self.groups()
        self.assertEqual((g["invite"], inv["taken"]), (0, 1))

    def test_opening_or_stopping_midway_is_respected(self):
        d = self.c.post(M, BODY, format="json").data
        self.c.post(f"{M}{d['id']}/send/", {"count": 1}, format="json")  # queued, not yet run
        self.open_account()
        n = len(mail.outbox)
        ml.run(d["id"])
        self.assertEqual((len(mail.outbox), MailingRecipient.objects.get().status), (n, "SKIPPED"))

    def test_stop_link_works_without_an_account(self):
        u = f"{API}/unsubscribe/"
        t = ml.party_token(self.p.pk)
        self.assertEqual(APIClient().post(f"{u}?t={t}").data, {"unsubscribed": True})
        self.assertEqual(self.groups()[0]["invite"], 0)
        self.assertEqual(APIClient().post(u, {"t": t, "undo": "1"}, format="json").data, {"unsubscribed": False})
        self.assertFalse(EmailStop.objects.exists())
        self.assertEqual(APIClient().post(f"{u}?t={ml.party_token(999999)}").status_code, 400)

    def test_many_people_behind_one_address_can_open_accounts(self):
        for i in range(12):
            r = APIClient().post(f"{API}/open-account/", {"code": "00000000000"}, REMOTE_ADDR="127.0.0.1", HTTP_X_FORWARDED_FOR=f"10.0.0.{i}")
            self.assertIn("No ZAMCOPS member", str(r.data))

    # ------------------------------------------------------------ works
    def test_works_show_their_problems_and_can_be_reported(self):
        c = self.open_account()
        ok, short, bare = WipoWork.objects.get(work_id=901), WipoWork.objects.get(work_id=902), WipoWork.objects.get(work_id=900)
        WipoShare.objects.filter(work=short, role="C").update(share=30)
        WipoShare.objects.filter(work=bare).update(share=None)
        WipoWork.objects.filter(pk=bare.pk).update(status="IN_CONFLICT")
        d = c.get(f"{API}/me/wipo/").data["works"]
        self.assertEqual(d["counts"], {"all": 3, "problems": 2, "no_iswc": 2})
        by = {w["id"]: w["problems"] for w in d["results"]}
        self.assertEqual(by[ok.pk], [])
        self.assertEqual(by[short.pk], ["The shares add up to 70%. They should add up to 100%."])
        self.assertEqual(len(by[bare.pk]), 2)
        self.assertEqual(c.get(f"{API}/me/wipo/?show=problems").data["works"]["total"], 2)
        self.assertEqual(c.get(f"{API}/me/wipo/?show=no_iswc").data["works"]["total"], 2)
        url = f"{API}/me/wipo/corrections/"
        say = {"work": short.pk, "proposed_value": "My share is 60%"}
        H = {"HTTP_X_REQUESTED_WITH": "zamcops"}
        self.assertEqual(c.post(url, say, format="json", **H).status_code, 403)  # not paid yet: they can look, not ask
        from apps.memberships.models import Member

        Member.objects.filter(email="chanda@example.zm").update(status="ACTIVE", fee_paid_at=timezone.now())
        self.assertEqual(c.post(url, say, format="json", **H).status_code, 201)
        self.assertEqual(c.post(url, say, format="json", **H).status_code, 409)
        other = WipoWork.objects.create(work_id=9999, title="Someone else’s")
        self.assertEqual(c.post(url, {**say, "work": other.pk}, format="json", **H).status_code, 404)  # not their work
        x = WipoCorrection.objects.get()
        self.assertEqual((x.kind, x.work_id), ("WORK", short.pk))
        row = next(w for w in c.get(f"{API}/me/wipo/").data["works"]["results"] if w["id"] == short.pk)
        self.assertEqual(row["reports"][0]["status"], "OPEN")


class SignInCodes(TestCase):
    def setUp(self):
        cache.clear()
        self.m = make_member()
        self.u = self.m.user
        self.u.set_password(PW)
        self.u.save()

    def login(self, c, password=PW):
        return c.post("/api/auth/login/", {"username": self.u.username, "password": password}, format="json")

    def verify(self, c, pending, otp):
        return c.post("/api/auth/code/verify/", {"pending_token": pending, "code": otp}, format="json")

    def test_new_phone_needs_the_emailed_code_and_is_then_remembered(self):
        c = APIClient()
        r = self.login(c)
        self.assertEqual((r.status_code, r.data["requires_code"]), (200, True))
        self.assertNotIn("token", r.data)
        self.assertNotIn(COOKIE_NAME, r.cookies)
        self.assertNotIn(self.u.email, str(r.data))
        self.assertEqual(mail.outbox[0].to, [self.u.email])
        self.assertEqual(self.verify(c, r.data["pending_token"], wrong(code())).status_code, 400)
        v = self.verify(c, r.data["pending_token"], code())
        self.assertIn("token", v.data)
        self.assertEqual(self.verify(APIClient(), r.data["pending_token"], code()).status_code, 400)  # works once
        self.assertIn("token", self.login(c).data)  # same phone: password only
        self.assertTrue(self.login(APIClient()).data["requires_code"])  # another phone: asked again
        self.assertEqual(len(mail.outbox), 2)

    def test_a_new_password_forgets_every_phone(self):
        c = APIClient()
        self.verify(c, self.login(c).data["pending_token"], code())
        self.u.set_password(PW + "2")
        self.u.save()
        self.assertTrue(self.login(c, PW + "2").data["requires_code"])

    def test_guessing_stops_after_five(self):
        c = APIClient()
        pending = self.login(c).data["pending_token"]
        for _ in range(5):
            self.verify(c, pending, wrong(code()))
        self.assertEqual(self.verify(c, pending, code()).status_code, 400)

    def test_someone_elses_phone_cookie_does_not_help(self):
        other = make_member().user
        other.set_password(PW)
        other.save()
        c = APIClient()
        self.verify(c, self.login(c).data["pending_token"], code())
        c.cookies[f"zamcops_device_{other.pk}"] = c.cookies[f"zamcops_device_{self.u.pk}"].value
        r = c.post("/api/auth/login/", {"username": other.username, "password": PW}, format="json")
        self.assertTrue(r.data["requires_code"])

    def test_officers_are_not_emailed_codes(self):
        o = officer("FINANCE_OFFICER")
        o.set_password(PW)
        o.save()
        r = APIClient().post("/api/auth/login/", {"username": o.username, "password": PW}, format="json")
        self.assertTrue(r.data["requires_2fa"])  # their authenticator app
        self.assertEqual(mail.outbox, [])

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend")
    def test_nobody_is_locked_out_when_email_is_not_connected(self):
        self.assertIn("token", self.login(APIClient()).data)

    def test_forgot_password(self):
        c, f = APIClient(), "/api/auth/forgot/"
        same = c.post(f, {"email": "nobody@example.zm"}, format="json")
        self.assertEqual((same.status_code, len(mail.outbox)), (200, 0))
        self.assertEqual(c.post(f, {"email": self.u.email.upper()}, format="json").data, same.data)
        old = APIClient()
        new = {"email": self.u.email, "code": code(), "password": "another-l0ng-one!"}
        self.assertEqual(c.post(f"{f}finish/", {**new, "code": wrong(code())}, format="json").status_code, 400)
        self.assertEqual(c.post(f"{f}finish/", {**new, "password": "short"}, format="json").status_code, 400)
        self.assertIn("token", c.post(f"{f}finish/", new, format="json").data)
        self.assertEqual(self.login(old).status_code, 400)  # the old password is gone
        self.assertEqual(c.post(f"{f}finish/", new, format="json").status_code, 400)  # the code works once


@override_settings(EMAIL_DAILY_LIMIT=0)
class FindingAndPicking(TestCase):
    def setUp(self):
        cache.clear()
        self.c = cl(officer("MEMBERSHIP_OFFICER"))
        self.p = [WipoParty.objects.create(party_id=7000 + i, party_type="N", main_id=f"133-{7000 + i}-R", sort_name=n, contacts=[{"type": "HEMAIL", "value": e}] if e else [])
                  for i, (n, e) in enumerate([("BANDA JOHN", "john@example.zm"), ("PHIRI MARY", "mary@example.zm"), ("ZULU PETER", "")])]

    def find(self, **q):
        r = self.c.get(f"{M}people/", q)
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def draft(self, **kw):
        return self.c.post(M, {**BODY, **kw}, format="json")

    def send(self, pk, count):
        with self.captureOnCommitCallbacks(execute=True):
            return self.c.post(f"{M}{pk}/send/", {"count": count}, format="json")

    def test_everyone_is_listed_with_where_they_stand(self):
        d = self.find()
        self.assertEqual([(r["name"], r["email"], r["state"]) for r in d["results"]], [("Banda John", "john@example.zm", "invite"), ("Phiri Mary", "mary@example.zm", "invite"), ("Zulu Peter", "", "no_email")])
        self.assertEqual((d["counts"]["invite"], d["counts"]["cannot"], d["counts"]["all"]), (2, 1, 3))
        for q in ("john banda", "MARY@", "7001"):
            self.assertEqual(self.find(q=q)["total"], 1, q)
        self.assertEqual([r["label"] for r in self.find(show="cannot")["results"]], ["No email address"])
        self.assertEqual(self.find(q="nobody")["total"], 0)
        self.assertEqual(cl(officer("FINANCE_OFFICER")).get(f"{M}people/").status_code, 403)

    def test_only_the_people_picked_are_invited(self):
        john, mary, peter = self.p
        r = self.draft(chosen=[mary.pk])
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual([x["name"] for x in self.c.get(M).data["results"][0]["chosen"]], ["Phiri Mary"])  # kept with the draft
        self.assertEqual(self.send(r.data["id"], 2).status_code, 409)
        self.assertEqual(self.send(r.data["id"], 1).status_code, 200)
        self.assertEqual([m.to for m in mail.outbox], [["mary@example.zm"]])
        self.assertIn(f"/open-account?code={mary.main_id}", mail.outbox[0].body)
        self.assertEqual([r["name"] for r in self.find(show="sent")["results"]], ["Phiri Mary"])
        self.assertEqual([(x["name"], x["state"]) for x in self.find(mailing=r.data["id"])["results"]], [("Phiri Mary", "SENT")])
        # picking someone again, or someone who cannot be emailed, sends nothing
        for who in (mary, peter):
            self.assertEqual(self.send(self.draft(chosen=[who.pk]).data["id"], 1).status_code, 409)
        self.assertEqual((len(mail.outbox), self.find(show="invite")["total"]), (1, 1))

    def test_members_are_picked_the_same_way(self):
        a, b = make_member(legal_name="Chanda One"), make_member(legal_name="Copper Two")
        self.assertEqual([r["id"] for r in self.find(audience="all", q="copper")["results"]], [b.user_id])
        r = self.draft(audience="all", chosen=[b.user_id])
        self.assertEqual(self.send(r.data["id"], 1).status_code, 200)
        self.assertEqual([m.to for m in mail.outbox], [[b.email]])
        self.assertEqual(self.c.get(f"{M}people/", {"audience": "nonsense"}).status_code, 400)
        for bad in ("x", ["1"], [True], {"a": 1}):
            self.assertEqual(self.draft(chosen=bad).status_code, 400, bad)

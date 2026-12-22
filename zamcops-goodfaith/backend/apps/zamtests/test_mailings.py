import smtplib
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.memberships.models import Member
from apps.zcore import mailing as ml
from apps.zcore.models import AuditLog, EmailOptOut, Mailing, MailingRecipient

from .helpers import make_member
from .test_staff_api import cl, officer

S = "/api/zam/staff/mailings/"
DRAFT = {"subject": "General meeting", "body": "Dear {name},\n\nThe meeting is on Friday. <b>Come</b>", "audience": "all"}


@override_settings(EMAIL_DAILY_LIMIT=0)
class Mailings(TestCase):
    def setUp(self):
        self.mo = officer("MEMBERSHIP_OFFICER")
        self.c = cl(self.mo)
        self.a, self.b = make_member(legal_name="Chanda One"), make_member(category="PUBLISHER", legal_name="Copper Two")

    def draft(self, **kw):
        r = self.c.post(S, {**DRAFT, **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return Mailing.objects.get(pk=r.data["id"])

    def send(self, m, count):
        with self.captureOnCommitCallbacks(execute=True):
            return self.c.post(f"{S}{m.pk}/send/", {"count": count}, format="json")

    def tally(self, m):
        return sorted(m.recipients.values_list("status", flat=True))

    def test_only_membership_officers(self):
        self.assertEqual(cl(officer("FINANCE_OFFICER")).get(S).status_code, 403)
        self.assertEqual(APIClient().get(S).status_code, 401)
        self.assertEqual(self.c.get(S).status_code, 200)

    def test_sends_to_each_person_once_with_name_and_stop_link(self):
        m = self.draft()
        r = self.send(m, 2)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual({x.to[0] for x in mail.outbox}, {self.a.email, self.b.email})
        self.assertTrue(all(len(x.to) == 1 and not x.cc and not x.bcc for x in mail.outbox))
        one = next(x for x in mail.outbox if x.to == [self.a.email])
        self.assertIn("Dear Chanda One", one.body)
        html = one.alternatives[0][0]
        self.assertIn("&lt;b&gt;Come&lt;/b&gt;", html)
        self.assertIn("/unsubscribe?t=", html)
        self.assertEqual(one.extra_headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")
        self.assertEqual(one.reply_to, ["info@zamcops.org"])
        m.refresh_from_db()
        self.assertEqual((m.status, self.tally(m)), ("DONE", ["SENT", "SENT"]))
        self.assertEqual(self.send(m, 2).status_code, 409)
        self.assertEqual(self.c.post(f"{S}{m.pk}/", DRAFT, format="json").status_code, 400)
        ml.run(m.pk)
        self.assertEqual(len(mail.outbox), 2)
        self.assertTrue(AuditLog.objects.filter(action="email.send").exists())

    def test_groups_leave_out_closed_accounts(self):
        make_member(status=Member.Status.DECEASED)
        make_member(status=Member.Status.SUSPENDED)
        self.a.user.is_active = False
        self.a.user.save()
        self.assertEqual(ml.audience("all").count(), 1)
        self.assertEqual((ml.audience("publishers").count(), ml.audience("composers").count()), (1, 0))
        unpaid = make_member(status=Member.Status.PENDING_PAYMENT)
        self.assertEqual(list(ml.audience("unpaid")), [unpaid])
        with self.assertRaises(ml.MailingError):
            ml.audience("nobody")

    def test_count_must_match_what_the_officer_saw(self):
        self.assertEqual(self.send(self.draft(), 1).status_code, 409)
        self.assertEqual(mail.outbox, [])

    def test_test_email_goes_to_the_officer_only(self):
        m = self.draft()
        self.assertEqual(self.c.post(f"{S}{m.pk}/test/").status_code, 200)
        self.assertEqual([x.to for x in mail.outbox], [[self.mo.email]])
        m.refresh_from_db()
        self.assertEqual(m.status, "DRAFT")

    def test_not_connected(self):
        m = self.draft()
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend"):
            self.assertEqual(self.send(m, 2).status_code, 409)
            self.assertFalse(self.c.get(S).data["ready"])

    @override_settings(EMAIL_DAILY_LIMIT=2)  # half is kept for codes
    def test_daily_limit_waits_and_then_goes_on(self):
        m = self.draft()
        self.send(m, 2)
        m.refresh_from_db()
        self.assertEqual((m.status, self.tally(m), len(mail.outbox)), ("SENDING", ["SENT", "WAITING"], 1))
        self.assertEqual(ml.run(m.pk), "wait")
        m.recipients.filter(status="SENT").update(taken_at=timezone.now() - timedelta(hours=25))
        ml.run(m.pk)
        m.refresh_from_db()
        self.assertEqual((m.status, len(mail.outbox)), ("DONE", 2))

    def test_provider_refusal_pauses_and_continue_finishes(self):
        m = self.draft()
        with mock.patch("django.core.mail.EmailMultiAlternatives.send", side_effect=smtplib.SMTPDataError(451, b"quota")):
            self.send(m, 2)
        m.refresh_from_db()
        self.assertEqual((m.status, self.tally(m)), ("PAUSED", ["WAITING", "WAITING"]))
        self.assertIn("quota", m.problem)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.c.post(f"{S}{m.pk}/resume/").status_code, 200)
        self.assertEqual(len(mail.outbox), 2)

    def test_one_bad_address_does_not_stop_the_rest(self):
        m, real = self.draft(), ml.EmailMultiAlternatives.send

        def send(msg, *a, **k):
            if msg.to == [self.a.email]:
                raise smtplib.SMTPRecipientsRefused({self.a.email: (550, b"no such user")})
            return real(msg, *a, **k)

        with mock.patch.object(ml.EmailMultiAlternatives, "send", send):
            self.send(m, 2)
        m.refresh_from_db()
        self.assertEqual((m.status, self.tally(m)), ("DONE", ["FAILED", "SENT"]))
        self.assertEqual(self.c.get(f"{S}{m.pk}/").data["failed"][0]["email"], self.a.email)

    def test_interrupted_send_is_not_repeated(self):
        m = self.draft()
        self.send(m, 2)
        m.recipients.filter(user=self.a.user).update(status="TAKEN", taken_at=timezone.now() - timedelta(hours=1))
        Mailing.objects.filter(pk=m.pk).update(status="SENDING")
        ml.run(m.pk)
        self.assertEqual((len(mail.outbox), self.tally(m)), (2, ["FAILED", "SENT"]))

    @override_settings(EMAIL_PER_SECOND=5)
    def test_speed_limit(self):
        m = self.draft()
        with mock.patch.object(ml.time, "sleep") as nap:
            self.send(m, 2)
        self.assertEqual(nap.call_count, 2)
        self.assertTrue(all(0 < c.args[0] <= 0.2 for c in nap.call_args_list))

    def test_stop(self):
        m = self.draft()
        self.c.post(f"{S}{m.pk}/send/", {"count": 2}, format="json")  # queued, not yet run
        self.assertEqual(self.c.post(f"{S}{m.pk}/stop/").status_code, 200)
        self.assertEqual(ml.run(m.pk), "stopped")
        self.assertEqual(mail.outbox, [])

    def test_unsubscribe_and_undo(self):
        u, c = "/api/zam/unsubscribe/", APIClient()
        self.assertEqual(c.post(f"{u}?t=wrong").status_code, 400)
        t = ml.token(self.a.user_id)
        self.assertEqual(c.get(f"{u}?t={t}").status_code, 405)  # mail scanners open links; that must not unsubscribe anyone
        self.assertEqual(c.post(f"{u}?t={t}", "List-Unsubscribe=One-Click", content_type="application/x-www-form-urlencoded").status_code, 200)
        self.assertEqual(ml.audience("all").count(), 1)
        c.post(u, {"t": t, "undo": "1"}, format="json")
        self.assertFalse(EmailOptOut.objects.exists())

    def test_unsubscribing_midway_is_respected(self):
        m = self.draft()
        self.c.post(f"{S}{m.pk}/send/", {"count": 2}, format="json")
        ml.set_opt_out(self.a.user_id, True)
        ml.run(m.pk)
        self.assertEqual((len(mail.outbox), sorted(self.tally(m))), (1, ["SENT", "SKIPPED"]))
        self.assertEqual(MailingRecipient.objects.count(), 2)


class BrandedNoticeTests(TestCase):
    def test_code_email_and_setup_test_are_branded(self):
        from django.core.management import call_command

        from apps.zcore.mail_design import send_notice

        send_notice("a@example.zm", "Code", "Open <b>", "Enter it.", "Ten minutes.", code="123456")
        call_command("send_branded_test", "b@example.zm", stdout=mock.Mock())
        for m in mail.outbox:
            html = m.alternatives[0][0]
            self.assertIn("/brand/zamcops-wordmark.png", html)
            self.assertIn("Zambian Music Copyright Protection Society", html)
            self.assertIn("Zambian Music Copyright Protection Society", m.body)
        self.assertIn(">123456<", mail.outbox[0].alternatives[0][0])
        self.assertIn("123456", mail.outbox[0].body)
        self.assertIn("Open &lt;b&gt;", mail.outbox[0].alternatives[0][0])

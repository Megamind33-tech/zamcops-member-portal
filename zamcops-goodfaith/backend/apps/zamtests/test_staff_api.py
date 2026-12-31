from datetime import timedelta
from decimal import Decimal

import pyotp
from django.contrib.auth.models import Group
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.accounts.models import Role
from apps.memberships import services as ms
from apps.memberships.models import Member
from apps.repertoire import services as svc
from apps.repertoire.models import ISWCRecord, Work
from apps.zcore.models import AuditLog

from .helpers import PDF, activate, complete_application, make_member, make_super, make_user, settle

S = "/api/zam/staff"


def officer(role, twofa=True, email=None):
    u = make_user(email or f"{role.lower()}@example.zm", role=Role.STAFF, is_staff=True)
    u.is_2fa_enabled = twofa
    u.save()
    u.groups.add(Group.objects.get(name=role))
    return u


def cl(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.get_or_create(user=user)[0].key)
    return c


def submitted(category="COMPOSER"):
    """A member who has applied and paid but is not yet approved."""
    m = make_member(category, Member.Status.DRAFT)
    complete_application(m)
    settle(ms.submit_application(m))
    m.refresh_from_db()
    return m


class AccessTests(TestCase):
    def test_two_factor_is_a_choice_for_members_and_never_for_staff(self):
        m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.assertIn("two_factor", [a["code"] for a in cl(m.user).get("/api/zam/me/dashboard/").data["next_actions"]])
        for u, status in ((m.user, 200), (officer("MEMBERSHIP_OFFICER"), 400)):
            u.set_password("long-enough-pw-1")
            u.is_2fa_enabled, u.totp_secret = True, "JBSWY3DPEHPK3PXP"
            u.save()
            r = cl(u).post("/api/auth/2fa/disable/", {"password": "long-enough-pw-1", "code": pyotp.TOTP(u.totp_secret).now()}, format="json")
            self.assertEqual(r.status_code, status, r.data)
        self.assertFalse(cl(m.user).get("/api/zam/me/").data["two_factor"])

    def test_two_factor_is_required_for_every_staff_endpoint(self):
        c = cl(officer("MEMBERSHIP_OFFICER", twofa=False))
        r = c.get(f"{S}/applications/")
        self.assertEqual((r.status_code, r.data["code"]), (403, "2fa_required"))
        self.assertEqual(c.get(f"{S}/overview/").status_code, 403)

    def test_members_and_anonymous_are_refused(self):
        m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.assertEqual(cl(m.user).get(f"{S}/applications/").status_code, 403)
        self.assertIn(APIClient().get(f"{S}/applications/").status_code, (401, 403))
        self.assertEqual(cl(m.user).get(f"{S}/me/").status_code, 403)

    def test_each_role_sees_only_its_areas(self):
        f, mo, ro = cl(officer("FINANCE_OFFICER")), cl(officer("MEMBERSHIP_OFFICER")), cl(officer("REPERTOIRE_OFFICER"))
        self.assertEqual(f.get(f"{S}/applications/").status_code, 403)
        self.assertEqual(f.get(f"{S}/works/").status_code, 403)
        self.assertEqual(f.get(f"{S}/payments/").status_code, 200)
        self.assertEqual(mo.get(f"{S}/payments/").status_code, 403)
        self.assertEqual(mo.get(f"{S}/works/").status_code, 403)
        self.assertEqual(ro.get(f"{S}/works/").status_code, 200)
        self.assertEqual(ro.get(f"{S}/iswc/").status_code, 200)
        self.assertEqual(ro.get(f"{S}/applications/").status_code, 403)
        for c in (f, mo, ro):
            self.assertEqual(c.get(f"{S}/audit/").status_code, 403)
        self.assertEqual(cl(make_super("root@example.zm")).get(f"{S}/audit/").status_code, 403)  # superuser without 2FA is still refused
        su = make_super("root2@example.zm")
        su.is_2fa_enabled = True
        su.save()
        self.assertEqual(cl(su).get(f"{S}/audit/").status_code, 200)

    def test_me_lists_roles_and_areas(self):
        d = cl(officer("FINANCE_OFFICER")).get(f"{S}/me/").data
        self.assertEqual([r["code"] for r in d["roles"]], ["FINANCE_OFFICER"])
        self.assertEqual({k for k, v in d["areas"].items() if v}, {"payments", "royalties", "pay_members", "estates", "estate_claims", "estate_pay", "kyc", "wipo", "wipo_claims"})


class ApplicationTests(TestCase):
    def test_membership_officer_reviews_person_applications_only(self):
        person, pub = submitted("COMPOSER"), submitted("PUBLISHER")
        mo = cl(officer("MEMBERSHIP_OFFICER"))
        ids = [x["id"] for x in mo.get(f"{S}/applications/").data["results"]]
        self.assertIn(person.id, ids)
        self.assertNotIn(pub.id, ids)
        self.assertEqual(mo.get(f"{S}/applications/{pub.id}/").status_code, 404)
        self.assertEqual(mo.post(f"{S}/applications/{pub.id}/reject/", {"reason": "x"}, format="json").status_code, 404)
        po = cl(officer("PUBLISHER_OFFICER"))
        self.assertEqual([x["id"] for x in po.get(f"{S}/applications/").data["results"]], [pub.id])

    def work_of(self, m, title="First Song"):
        """An applicant's finished song, waiting for review."""
        w = svc.create_work(m, title)
        me = svc.party_for_member(m)
        svc.add_contribution(w, me, "COMPOSER")
        svc.set_collaborator(w, me, "COMPOSER", Decimal("100"), m.user)
        Work.objects.filter(pk=w.pk).update(status="SUBMITTED")
        return w

    def test_the_first_approved_work_gives_membership(self):
        m = submitted()
        w = self.work_of(m)
        self.assertEqual((m.standing, m.member_number), ("Applicant", None))
        self.assertEqual(cl(officer("MEMBERSHIP_OFFICER")).post(f"{S}/applications/{m.id}/approve/").status_code, 404)  # no other way in
        ro = cl(officer("REPERTOIRE_OFFICER"))
        r = ro.post(f"{S}/works/{w.id}/approve/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        m.refresh_from_db()
        self.assertEqual((m.status, bool(m.member_number), m.is_member, m.standing), ("ACTIVE", True, True, "Candidate"))
        self.assertEqual(m.periods.count(), 1)
        number = m.member_number
        self.assertTrue(AuditLog.objects.filter(action="member.approve").exists())
        ro.post(f"{S}/works/{self.work_of(m, 'Second Song').id}/approve/", {}, format="json")
        m.refresh_from_db()
        self.assertEqual((m.member_number, m.periods.count()), (number, 1))  # given once
        # three years later they are a full member
        Member.objects.filter(pk=m.pk).update(registered_on=ms.add_months(timezone.localdate(), -36))
        m.refresh_from_db()
        self.assertEqual(m.standing, "Full member")

    def test_an_applicant_can_send_in_a_work_and_is_not_ended_while_it_is_reviewed(self):
        m = submitted()
        c = cl(m.user)
        self.assertEqual(c.post("/api/zam/works/", {"title": "Mine", "work_type": "SONG"}, format="json").status_code, 201)
        self.assertEqual(c.get("/api/zam/me/certificate.pdf").status_code, 409)
        self.assertFalse(c.get("/api/zam/me/royalties/").data["can_request"])
        w = self.work_of(m)
        Member.objects.filter(pk=m.pk).update(registration_deadline=timezone.localdate() - timedelta(days=1))
        self.assertEqual(ms.sweep_registration_windows(), 0)
        Work.objects.filter(pk=w.pk).update(status="REJECTED")
        self.assertEqual(ms.sweep_registration_windows(), 1)
        m.refresh_from_db()
        self.assertEqual(m.standing, "Lapsed")

    def test_a_sent_back_person_gets_no_membership_from_a_work(self):
        m = submitted()
        w = self.work_of(m)
        ms.reject(m, None, "Not the person on the ID")
        self.assertEqual(cl(officer("REPERTOIRE_OFFICER")).post(f"{S}/works/{w.id}/approve/", {}, format="json").status_code, 409)
        w.refresh_from_db()
        self.assertEqual(w.status, "SUBMITTED")

    def test_reject_needs_a_reason_and_tells_the_member(self):
        m = submitted()
        c = cl(officer("MEMBERSHIP_OFFICER"))
        self.assertEqual(c.post(f"{S}/applications/{m.id}/reject/", {"reason": " "}, format="json").status_code, 409)
        self.assertEqual(c.post(f"{S}/applications/{m.id}/reject/", {"reason": "NRC photo is unreadable"}, format="json").status_code, 200)
        m.refresh_from_db()
        self.assertEqual(m.status, "REJECTED")
        self.assertTrue(m.user.zam_notifications.filter(body__icontains="unreadable").exists())

    def test_a_sent_back_person_corrects_it_and_sends_it_again_without_paying(self):
        m = submitted()
        c = cl(officer("MEMBERSHIP_OFFICER"))
        paid = m.payments.count()
        c.post(f"{S}/applications/{m.id}/reject/", {"reason": "Wrong address"}, format="json")
        me = cl(m.user)
        self.assertEqual(me.patch("/api/zam/me/", {"physical_address": "Ndola"}, format="json").status_code, 200)
        self.assertEqual(me.post("/api/zam/me/documents/", {"doc_type": "ADDRESS", "file": SimpleUploadedFile("a.pdf", b"%PDF-1.4 a")}, format="multipart").status_code, 201)
        Member.objects.filter(pk=m.pk).update(registration_deadline=timezone.localdate() - timedelta(days=1))  # the window ran out meanwhile
        r = me.post("/api/zam/me/submit/", {}, format="json")
        self.assertTrue(r.data.get("submitted"), r.data)
        m.refresh_from_db()
        self.assertEqual((m.standing, m.rejection_reason, m.payments.count()), ("Applicant", "", paid))
        self.assertEqual(ms.sweep_registration_windows(), 0)

    def test_an_officer_can_open_a_sent_back_application_again(self):
        m = submitted()
        w = self.work_of(m)
        c = cl(officer("MEMBERSHIP_OFFICER"))
        self.assertEqual(c.post(f"{S}/applications/{m.id}/reopen/").status_code, 409)  # nothing to open
        c.post(f"{S}/applications/{m.id}/reject/", {"reason": "By mistake"}, format="json")
        self.assertEqual(cl(officer("FINANCE_OFFICER")).post(f"{S}/applications/{m.id}/reopen/").status_code, 403)
        self.assertEqual(c.post(f"{S}/applications/{m.id}/reopen/").status_code, 200)
        self.assertEqual(c.get(f"{S}/applications/{m.id}/").data["works_to_review"], [])  # works are for repertoire officers
        boss = make_super("root@example.zm")
        boss.is_2fa_enabled = True
        boss.save()
        self.assertEqual(cl(boss).get(f"{S}/applications/{m.id}/").data["works_to_review"][0]["id"], w.id)
        ro = cl(officer("REPERTOIRE_OFFICER"))
        self.assertTrue(ro.get(f"{S}/works/{w.id}/").data["gives_membership"])
        r = ro.post(f"{S}/works/{w.id}/approve/", {}, format="json")
        m.refresh_from_db()
        self.assertTrue(m.member_number)
        self.assertEqual(r.data["membership_given"], m.member_number)

    def test_an_nrc_needs_both_sides_and_an_officer_can_ask_for_the_back(self):
        m = submitted()
        c = cl(officer("MEMBERSHIP_OFFICER"))
        self.assertEqual(c.post(f"{S}/applications/{m.id}/ask-id-back/").status_code, 409)  # we have it
        m.documents.filter(doc_type="ID_BACK").delete()
        self.assertIn("id_back_document", ms.missing_fields(m))
        self.assertTrue(c.get(f"{S}/applications/{m.id}/").data["needs_id_back"])
        mail.outbox.clear()
        self.assertEqual(c.post(f"{S}/applications/{m.id}/ask-id-back/").status_code, 200)
        self.assertEqual(c.post(f"{S}/applications/{m.id}/ask-id-back/").status_code, 409)  # once a day
        self.assertEqual(len(mail.outbox), 1)
        Member.objects.filter(pk=m.pk).update(status="ACTIVE", confirmed_at=timezone.now())
        def add(kind):
            return cl(m.user).post("/api/zam/me/documents/", {"doc_type": kind, "file": SimpleUploadedFile("b.pdf", b"%PDF-1.4 b")}, format="multipart").status_code
        self.assertEqual((add("ID"), add("ID_BACK"), add("ID_BACK")), (409, 201, 409))  # a member may add the missing back, and nothing else
        m.national_id_type = "PASSPORT"
        m.documents.filter(doc_type="ID_BACK").delete()
        self.assertFalse(m.needs_id_back)

    def test_rejected_document_blocks_approval_and_detail_logs_a_view(self):
        m = submitted()
        c = cl(officer("MEMBERSHIP_OFFICER"))
        d = c.get(f"{S}/applications/{m.id}/").data
        self.assertTrue(AuditLog.objects.filter(action="member.view").exists())
        self.assertEqual(d["national_id_number"], m.national_id_number)  # officers see the NRC to verify it
        doc = d["documents"][0]["id"]
        self.assertEqual(c.post(f"{S}/documents/{doc}/review/", {"review": "REJECTED"}, format="json").status_code, 200)
        w = self.work_of(m)
        ro = cl(officer("REPERTOIRE_OFFICER"))
        self.assertEqual(ro.post(f"{S}/works/{w.id}/approve/", {}, format="json").status_code, 409)
        self.assertTrue(m.user.zam_notifications.filter(title="A document needs replacing").exists())
        up = cl(m.user).post("/api/zam/me/documents/", {"doc_type": m.documents.get(pk=doc).doc_type, "file": SimpleUploadedFile("id2.pdf", b"%PDF-1.4 new")}, format="multipart")
        self.assertEqual(up.status_code, 201, up.data)  # the member replaces it
        self.assertEqual(ro.post(f"{S}/works/{w.id}/approve/", {}, format="json").status_code, 200)
        self.assertEqual(c.post(f"{S}/documents/{doc}/review/", {"review": "NOPE"}, format="json").status_code, 400)

    def test_a_wrong_document_can_be_deleted_and_sent_again(self):
        m = submitted()
        c = cl(officer("MEMBERSHIP_OFFICER"))
        doc = m.documents.order_by("id").first()
        url, kind = f"{S}/documents/{doc.id}/delete/", doc.doc_type
        self.assertEqual(c.get(url).status_code, 405)
        self.assertEqual(cl(officer("FINANCE_OFFICER", email="f@example.zm")).post(url).status_code, 403)
        doc.review = "VERIFIED"
        doc.save()
        self.assertEqual(c.post(url).status_code, 409)
        doc.review = "PENDING"
        doc.save()
        stored = doc.file.name
        self.assertEqual(c.post(url).status_code, 200)
        self.assertFalse(m.documents.filter(pk=doc.pk).exists())
        self.assertFalse(doc.file.storage.exists(stored))
        self.assertTrue(m.user.zam_notifications.filter(title="A document was removed").exists())
        self.assertTrue(AuditLog.objects.filter(action="member_document.delete").exists())
        up = cl(m.user).post("/api/zam/me/documents/", {"doc_type": kind, "file": SimpleUploadedFile("n.pdf", b"%PDF-1.4 n")}, format="multipart")
        self.assertEqual(up.status_code, 201, up.data)

    def test_unpaid_application_cannot_be_approved(self):
        m = make_member("COMPOSER", Member.Status.DRAFT)
        complete_application(m)
        ms.submit_application(m)  # PENDING_PAYMENT, never paid
        with self.assertRaises(ms.MembershipError):
            ms.approve(m, None)
        with self.assertRaises(svc.RepertoireError):
            svc.create_work(m, "Too soon")

    def test_non_pending_statuses_are_listed_on_request(self):
        m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        c = cl(officer("MEMBERSHIP_OFFICER"))
        self.assertNotIn(m.id, [x["id"] for x in c.get(f"{S}/applications/").data["results"]])
        self.assertIn(m.id, [x["id"] for x in c.get(f"{S}/applications/?status=ACTIVE").data["results"]])
        self.assertIn(m.id, [x["id"] for x in c.get(f"{S}/applications/?status=ALL&q={m.member_number}").data["results"]])


def work_for(member, shares, receipt=True, title="Test Work"):
    from apps.repertoire.models import WorkDocument

    w = svc.create_work(member, title)
    for party, pct in shares:
        svc.set_collaborator(w, party, "COMPOSER", pct, member.user)
    if receipt:
        WorkDocument.objects.create(work=w, doc_type="STUDIO_RECEIPT", file=SimpleUploadedFile("r.pdf", PDF))
    if sum(p for _, p in shares) == 100:
        svc.submit_work(w)
    else:  # incomplete ownership can reach review only via a catalogue import or an older record
        Work.objects.filter(pk=w.pk).update(status="SUBMITTED")
        w.refresh_from_db()
    return w


class WorkReviewTests(TestCase):
    def setUp(self):
        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.me = svc.party_for_member(self.m)
        self.ro = cl(officer("REPERTOIRE_OFFICER"))

    def test_queue_detail_and_approve(self):
        w = work_for(self.m, [(self.me, 100)])
        row = self.ro.get(f"{S}/works/").data["results"][0]
        self.assertEqual((row["id"], row["ownership"], row["disputed"]), (w.id, "complete", False))
        d = self.ro.get(f"{S}/works/{w.id}/").data
        self.assertEqual(d["documents"][0]["doc_type"], "STUDIO_RECEIPT")
        self.assertEqual(self.ro.post(f"{S}/works/{w.id}/approve/", {}, format="json").status_code, 200)
        w.refresh_from_db()
        self.assertEqual(w.status, "APPROVED")
        self.assertTrue(w.claims.filter(verification="VERIFIED").exists())

    def test_incomplete_ownership_needs_a_written_note(self):
        w = work_for(self.m, [(self.me, 60)])
        self.assertEqual(self.ro.post(f"{S}/works/{w.id}/approve/", {}, format="json").status_code, 409)
        self.assertEqual(self.ro.post(f"{S}/works/{w.id}/approve/", {"note": "Co-writer to join; confirmed by phone"}, format="json").status_code, 200)
        w.refresh_from_db()
        self.assertIn("confirmed by phone", w.ownership_override_note)

    def test_dispute_blocks_approval_until_resolved(self):
        w = work_for(self.m, [(self.me, 100)])
        claim = w.claims.first()
        self.assertEqual(self.ro.post(f"{S}/claims/{claim.id}/dispute/", {"note": "Other party objects"}, format="json").status_code, 200)
        self.assertTrue(self.ro.get(f"{S}/works/").data["results"][0]["disputed"])
        self.assertEqual(self.ro.post(f"{S}/works/{w.id}/approve/", {"note": "x"}, format="json").status_code, 409)
        # an open case is decided in the case, with written reasons; the old shortcut is refused
        self.assertEqual(self.ro.post(f"{S}/claims/{claim.id}/resolve/", {"note": "Settled"}, format="json").status_code, 409)
        case = claim.disputes.get()
        self.assertEqual(self.ro.post(f"{S}/disputes/{case.id}/decide/", {"outcome": "SETTLED", "decision": "Settled"}, format="json").status_code, 200)
        self.assertEqual(self.ro.post(f"{S}/works/{w.id}/approve/", {}, format="json").status_code, 200)

    def test_reject_with_reason_and_claim_validation(self):
        w = work_for(self.m, [(self.me, 100)])
        self.assertEqual(self.ro.post(f"{S}/works/{w.id}/reject/", {"reason": ""}, format="json").status_code, 409)
        self.assertEqual(self.ro.post(f"{S}/works/{w.id}/reject/", {"reason": "Receipt is not legible"}, format="json").status_code, 200)
        self.assertEqual(self.ro.post(f"{S}/claims/{w.claims.first().id}/dispute/", {"note": ""}, format="json").status_code, 409)
        self.assertEqual(self.ro.post(f"{S}/claims/{w.claims.first().id}/explode/", {}, format="json").status_code, 404)
        w.refresh_from_db()
        self.assertEqual(w.status, "REJECTED")

    def test_member_dispute_shows_in_the_review_screen(self):
        other = activate(make_member("AUTHOR", Member.Status.DRAFT))
        w = work_for(self.m, [(self.me, 50), (svc.party_for_member(other), 50)])
        c = w.contributions.get(party__member=other)
        svc.respond_to_credit(other, c, "dispute", "I wrote none of this")
        d = self.ro.get(f"{S}/works/{w.id}/").data
        self.assertEqual(next(x for x in d["contributions"] if x["name"] == other.legal_name)["confirmation"], "DISPUTED")
        self.assertEqual(self.ro.post(f"{S}/works/{w.id}/approve/", {"note": "x"}, format="json").status_code, 409)

    def test_membership_officer_cannot_review_works(self):
        w = work_for(self.m, [(self.me, 100)])
        self.assertEqual(cl(officer("MEMBERSHIP_OFFICER")).post(f"{S}/works/{w.id}/approve/").status_code, 403)

    def test_staff_can_stream_the_studio_receipt_and_it_is_audited(self):
        w = work_for(self.m, [(self.me, 100)])
        doc = w.documents.first()
        r = self.ro.get(f"/api/zam/staff/files/work-document/{doc.id}/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="file.view", object_id=str(doc.id)).exists())


class IswcAndPaymentTests(TestCase):
    def setUp(self):
        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.w = work_for(self.m, [(svc.party_for_member(self.m), 100)])
        svc.approve_work(self.w, make_super("s@example.zm"))
        self.w.refresh_from_db()
        self.ro = cl(officer("REPERTOIRE_OFFICER"))

    def test_assign_only_a_valid_number_the_officer_types(self):
        from apps.repertoire import iswc

        rec = iswc.request_allocation(self.w, self.m.user)
        q = self.ro.get(f"{S}/iswc/").data["results"]
        self.assertEqual((q[0]["reference"], q[0]["state"]), (self.w.reference, "PENDING"))
        self.assertEqual(self.ro.post(f"{S}/iswc/{rec.id}/assign/", {"number": "T-034.524.680-9"}, format="json").status_code, 409)  # bad check digit
        self.assertEqual(self.ro.post(f"{S}/iswc/{rec.id}/assign/", {"number": "T-034.524.680-1", "agency_reference": "CISAC-1"}, format="json").status_code, 200)
        rec.refresh_from_db()
        self.assertEqual((rec.state, rec.iswc), ("ASSIGNED", "T-034.524.680-1"))
        self.assertEqual(self.ro.post(f"{S}/iswc/{rec.id}/reject/", {"reason": ""}, format="json").status_code, 409)

    def test_finance_lists_verifies_and_refunds(self):
        from apps.payments import services as pay_svc

        from .helpers import settle

        fo = cl(officer("FINANCE_OFFICER"))
        reg = self.m.payments.first()  # the registration fee: never refundable
        row = fo.get(f"{S}/payments/?q={reg.reference}").data["results"][0]
        self.assertEqual((row["status"], row["amount"], bool(row["receipt"]), "tech_fee" in row), ("SUCCEEDED", "105.00", True, False))
        self.assertEqual(fo.post(f"{S}/payments/{reg.reference}/refund/", {"amount": "105", "reason": "Please"}, format="json").status_code, 409)
        pay_ = settle(pay_svc.start_payment(self.m, "MEMBERSHIP_RENEWAL")[0])
        self.assertEqual(fo.post(f"{S}/payments/{pay_.reference}/refund/", {"amount": "500", "reason": "x"}, format="json").status_code, 409)  # more than paid
        self.assertEqual(fo.post(f"{S}/payments/{pay_.reference}/refund/", {"amount": "50", "reason": ""}, format="json").status_code, 409)
        r = fo.post(f"{S}/payments/{pay_.reference}/refund/", {"amount": "50", "reason": "Duplicate payment"}, format="json")
        self.assertEqual((r.status_code, r.data["status"]), (200, "REFUNDED"))  # tech fee reversed too
        self.assertTrue(AuditLog.objects.filter(action="payment.refund").exists())

    def test_staff_cannot_mark_a_pending_payment_paid(self):
        m = make_member("COMPOSER", Member.Status.DRAFT)
        complete_application(m)
        p = ms.submit_application(m)
        fo = cl(officer("FINANCE_OFFICER"))
        self.assertEqual(fo.post(f"{S}/payments/{p.reference}/verify/").data["status"], "PENDING")  # asks the provider, which has not been paid
        self.assertEqual(fo.post(f"{S}/payments/{p.reference}/mark-paid/").status_code, 404)

    def test_overview_counts_are_scoped(self):
        self.assertEqual(set(cl(officer("FINANCE_OFFICER")).get(f"{S}/overview/").data), {"payments_pending", "payments_failed", "payouts_waiting"})
        d = self.ro.get(f"{S}/overview/").data
        self.assertEqual(set(d), {"works_waiting", "works_disputed", "disputes_open", "disputes_overdue", "iswc_requests", "changes_asked", "shares_late"})


class PublisherSeparationTests(TestCase):
    """A publisher officer reviews publishers' works only; repertoire officers never see them (and vice versa)."""

    def setUp(self):
        from apps.repertoire.models import CatalogueSubmission

        self.person = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.pub = activate(make_member("PUBLISHER", Member.Status.DRAFT))
        self.pw = work_for(self.person, [(svc.party_for_member(self.person), 100)], title="Solo Song")
        self.cat = CatalogueSubmission.objects.create(publisher=self.pub, name="Kopala 2025", status="SUBMITTED")
        self.cws = []
        for i in range(3):
            w = svc.create_work(self.pub, f"Catalogue Song {i}")
            svc.add_contribution(w, svc.party_for_member(self.pub), "COMPOSER")
            w.catalogue, w.status = self.cat, "SUBMITTED"
            w.save()
            self.cws.append(w)
        self.po, self.ro = cl(officer("PUBLISHER_OFFICER")), cl(officer("REPERTOIRE_OFFICER"))

    def titles(self, c):
        return {r["title"] for r in c.get(f"{S}/works/?status=ALL").data["results"]}

    def test_each_officer_sees_only_their_side(self):
        self.assertEqual(self.titles(self.po), {"Catalogue Song 0", "Catalogue Song 1", "Catalogue Song 2"})
        self.assertEqual(self.titles(self.ro), {"Solo Song"})
        self.assertEqual(self.ro.get(f"{S}/works/{self.cws[0].id}/").status_code, 404)
        self.assertEqual(self.po.get(f"{S}/works/{self.pw.id}/").status_code, 404)
        self.assertEqual(self.ro.post(f"{S}/works/{self.cws[0].id}/reject/", {"reason": "x"}, format="json").status_code, 404)
        su = make_super("root@example.zm")
        su.is_2fa_enabled = True
        su.save()
        self.assertEqual(cl(su).get(f"{S}/works/?status=ALL").data["total"], 4)

    def test_catalogue_screens_are_publisher_officer_only(self):
        self.assertEqual(self.ro.get(f"{S}/catalogues/").status_code, 403)
        row = self.po.get(f"{S}/catalogues/").data["results"][0]
        self.assertEqual((row["name"], row["songs"], row["submitted"], row["approved"]), ("Kopala 2025", 3, 3, 0))
        d = self.po.get(f"{S}/catalogues/{self.cat.id}/?status=SUBMITTED").data
        self.assertEqual((d["counts"]["ALL"], d["total"], d["publisher"]), (3, 3, self.pub.display_name))

    def test_registered_and_submitted_lists_download_as_csv(self):
        svc.approve_work(self.cws[0], officer("PUBLISHER_OFFICER", email="p2@example.zm"), "catalogue import, ownership to follow")
        for status, n in (("APPROVED", 1), ("SUBMITTED", 2), ("ALL", 3)):
            r = self.po.get(f"{S}/catalogues/{self.cat.id}/export.csv?status={status}")
            self.assertEqual((r.status_code, r["Content-Type"]), (200, "text/csv"))
            rows = r.content.decode().strip().splitlines()
            self.assertEqual((len(rows) - 1, rows[0].split(",")[0]), (n, "reference"))
        self.assertEqual(self.ro.get(f"{S}/catalogues/{self.cat.id}/export.csv").status_code, 403)
        # scoped works export
        self.assertEqual(len(self.po.get(f"{S}/works/export.csv?status=ALL").content.decode().strip().splitlines()) - 1, 3)
        self.assertTrue(AuditLog.objects.filter(action="work.export").exists())

    def test_overview_is_scoped_and_officer_command_refuses_member_emails(self):
        self.assertEqual(self.po.get(f"{S}/overview/").data["works_waiting"], 3)
        self.assertEqual(self.ro.get(f"{S}/overview/").data["works_waiting"], 1)
        from django.core.management import call_command
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command("create_officer", email=self.pub.user.email, role=["PUBLISHER_OFFICER"])
        call_command("create_officer", email="newofficer@zamcops.test", name="Pat Officer", role=["PUBLISHER_OFFICER"], password="a-long-passw0rd!")
        from django.contrib.auth import get_user_model

        u = get_user_model().objects.get(email="newofficer@zamcops.test")
        self.assertEqual((u.is_staff, u.role, u.is_2fa_enabled, list(u.groups.values_list("name", flat=True))), (True, "staff", False, ["PUBLISHER_OFFICER"]))
        self.assertFalse(hasattr(u, "member"))

    def test_files_and_covers_follow_the_same_scope(self):
        from io import BytesIO

        from django.core.files.base import ContentFile
        from PIL import Image

        buf = BytesIO()
        Image.new("RGB", (40, 40), "red").save(buf, "JPEG")
        for w in (self.pw, self.cws[0]):
            w.artwork.save("f.jpg", ContentFile(buf.getvalue()))
            w.artwork_back.save("b.jpg", ContentFile(buf.getvalue()))
        for officer_client, mine, theirs in ((self.po, self.cws[0], self.pw), (self.ro, self.pw, self.cws[0])):
            self.assertEqual(officer_client.get(f"{S}/files/artwork/{mine.id}/").status_code, 200)
            self.assertEqual(officer_client.get(f"{S}/files/artwork/{mine.id}/?side=back").status_code, 200)
            self.assertEqual(officer_client.get(f"{S}/files/artwork/{theirs.id}/").status_code, 404)
        doc = self.pw.documents.first()
        self.assertEqual(self.ro.get(f"{S}/files/work-document/{doc.id}/").status_code, 200)
        self.assertEqual(self.po.get(f"{S}/files/work-document/{doc.id}/").status_code, 404)


class AlbumStaffTests(TestCase):
    def test_staff_see_the_albums_covers_and_receipt_once(self):
        from io import BytesIO

        from django.core.files.base import ContentFile
        from PIL import Image

        from apps.repertoire.models import Album

        m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        a = Album.objects.create(member=m, title="Kopala Nights")
        buf = BytesIO()
        Image.new("RGB", (40, 40), "red").save(buf, "JPEG")
        a.artwork.save("f.jpg", ContentFile(buf.getvalue()))
        a.artwork_thumb.save("t.jpg", ContentFile(buf.getvalue()))
        a.artwork_back.save("b.jpg", ContentFile(buf.getvalue()))
        a.receipt.save("r.pdf", ContentFile(PDF))
        w = svc.create_work(m, "Opener", album=a)
        svc.add_contribution(w, svc.party_for_member(m), "COMPOSER")
        svc.add_claim(w, "COPYRIGHT_OWNERSHIP", svc.party_for_member(m), 100)
        svc.submit_work(w)
        ro, po = cl(officer("REPERTOIRE_OFFICER")), cl(officer("PUBLISHER_OFFICER"))
        d = ro.get(f"{S}/works/{w.id}/").data
        self.assertEqual((d["has_artwork"], d["has_artwork_back"], d["studio_receipt"], d["album_receipt"], d["album"]["title"]), (True, True, True, True, "Kopala Nights"))
        self.assertEqual(ro.get(f"{S}/files/artwork/{w.id}/").status_code, 200)
        self.assertEqual(ro.get(f"{S}/files/artwork/{w.id}/?side=back").status_code, 200)
        self.assertEqual(ro.get(f"{S}/files/album-receipt/{a.id}/").status_code, 200)
        self.assertEqual(po.get(f"{S}/files/album-receipt/{a.id}/").status_code, 404)  # out of scope
        self.assertEqual(ro.get(f"{S}/works/export.csv?status=ALL").content.decode().splitlines()[1].split(",")[1], "Kopala Nights")

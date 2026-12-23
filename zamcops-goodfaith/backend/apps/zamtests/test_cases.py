"""IPI numbers, ISRC recordings, dispute cases, moving songs between publishers, and estates of deceased members."""
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from apps.memberships.models import Member
from apps.repertoire import cases
from apps.repertoire import services as svc
from apps.repertoire.models import Dispute, PublisherTransfer, RightsClaim, Work
from apps.royalties.models import PayoutRequest, RoyaltyEntry
from apps.zcore.identifiers import clean_ipi, clean_isrc

from .helpers import PDF, activate, make_member
from .test_staff_api import cl, officer

K = RightsClaim.Kind
API, S = "/api/zam", "/api/zam/staff"
IPI_A, IPI_B = "00012345624", "00098765409"


def pdf(name="doc.pdf"):
    return SimpleUploadedFile(name, PDF, content_type="application/pdf")


class Base(TestCase):
    def setUp(self):
        self.composer = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Chanda Composer"))
        self.other = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Mutale Writer"))
        self.pub_a = activate(make_member("PUBLISHER", Member.Status.DRAFT, legal_name="Copperbelt Music Ltd"))
        self.pub_b = activate(make_member("PUBLISHER", Member.Status.DRAFT, legal_name="Lusaka Songs Ltd"))
        self.cp, self.op = svc.party_for_member(self.composer), svc.party_for_member(self.other)
        self.ro = officer("REPERTOIRE_OFFICER")
        self.po = officer("PUBLISHER_OFFICER", email="pub@example.zm")

    def song(self, owner=None, title="Mwana Wanga", submit=True):
        owner = owner or self.composer
        w = svc.create_work(owner, title)
        p = svc.party_for_member(owner)
        svc.add_contribution(w, p, "COMPOSER")
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, p, 100)
        if submit:
            Work.objects.filter(pk=w.pk).update(status="SUBMITTED", submitted_at=timezone.now())
            w.refresh_from_db()
        return w


class IdentifierTests(Base):
    def test_ipi_check_digit(self):
        self.assertEqual(clean_ipi("0123456 24"), IPI_A)
        with self.assertRaises(ValidationError):
            clean_ipi("00012345625")

    def test_isrc_format_and_recordings(self):
        self.assertEqual(clean_isrc("zm-a01-25-00001"), "ZMA012500001")
        for bad in ("ZM-A01-25-0001", "1MA012500001", "ZMA01250000X"):
            with self.assertRaises(ValidationError):
                clean_isrc(bad)
        w = self.song()
        c = cl(self.composer.user)
        r = c.post(f"{API}/works/{w.id}/isrc/", {"isrc": "ZM-A01-25-00001", "performer": "Chanda", "release_year": 2025, "label": "Own label"}, format="json")
        self.assertEqual(r.status_code, 201)  # allowed after submission: releases come later
        self.assertEqual(r.data["isrc_recordings"][0]["isrc_display"], "ZM-A01-25-00001")
        other = self.song(self.other, "Another")
        r = cl(self.other.user).post(f"{API}/works/{other.id}/isrc/", {"isrc": "ZMA012500001", "performer": "X"}, format="json")
        self.assertEqual(r.status_code, 409)  # an ISRC identifies one recording
        self.assertEqual(cl(self.other.user).post(f"{API}/works/{w.id}/isrc/", {"isrc": "ZMA012500002", "performer": "X"}, format="json").status_code, 404)
        rid = c.get(f"{API}/works/{w.id}/").data["isrc_recordings"][0]["id"]
        self.assertEqual(c.post(f"{API}/works/{w.id}/isrc/{rid}/remove/").data["isrc_recordings"], [])

    def test_export_lists_ipi_publishers_and_isrc(self):
        w = self.song()
        self.cp.ipi_number = IPI_A
        self.cp.save()
        svc.add_claim(w, K.ADMIN_MANDATE, svc.party_for_member(self.pub_a), 100)
        cases.add_recording(w, None, isrc="ZMA012500009", performer="Chanda")
        body = cl(self.ro).get(f"{S}/works/export.csv").content.decode()
        self.assertIn(f"IPI {IPI_A}", body)
        self.assertIn("Copperbelt Music Ltd 100.00% (admin)", body)
        self.assertIn("ZMA012500009", body)


class DisputeTests(Base):
    def credited_song(self):
        """Composer lists Other as co-writer with a share; Other disputes the credit."""
        w = svc.create_work(self.composer, "Tiyende")
        svc.add_contribution(w, self.cp, "COMPOSER")
        svc.add_contribution(w, self.op, "AUTHOR")
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 70)
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.op, 30)
        Work.objects.filter(pk=w.pk).update(status="SUBMITTED", submitted_at=timezone.now())
        return w

    def test_disputing_a_credit_opens_a_case_that_blocks_approval(self):
        w = self.credited_song()
        con = w.contributions.get(party=self.op)
        r = cl(self.other.user).post(f"{API}/me/collaborations/{con.id}/respond/", {"action": "dispute", "note": "I wrote half the lyrics, not 30%"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        d = Dispute.objects.get(work=w)
        self.assertEqual((d.status, d.deadline), ("OPEN", timezone.localdate() + timedelta(days=30)))
        self.assertEqual(list(d.claims.values_list("holder", flat=True)), [self.op.id])
        w.refresh_from_db()
        with self.assertRaises(svc.RepertoireError):
            svc.approve_work(w, self.ro)
        # both sides see the case and can add evidence
        self.assertEqual([x["reference"] for x in cl(self.composer.user).get(f"{API}/me/disputes/").data], [d.reference])
        r = cl(self.composer.user).post(f"{API}/me/disputes/{d.id}/", {"text": "Split sheet attached", "file": pdf("split.pdf")}, format="multipart")
        self.assertEqual(r.data["entries"][-1]["kind"], "EVIDENCE")
        f = cl(self.other.user).get(API + r.data["entries"][-1]["file"])
        self.assertEqual(f.status_code, 200)
        stranger = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Nobody Else"))
        self.assertEqual(cl(stranger.user).get(f"{API}/me/disputes/{d.id}/").status_code, 404)
        # the officer decides; the disputed 30% claim is removed, the case closes, approval is possible again
        so = cl(self.ro)
        self.assertEqual(so.post(f"{S}/disputes/{d.id}/review/").data["status"], "UNDER_REVIEW")
        self.assertEqual(so.post(f"{S}/disputes/{d.id}/decide/", {"outcome": "UPHELD"}, format="json").status_code, 409)  # a decision needs reasons
        claim = d.claims.get()
        r = so.post(f"{S}/disputes/{d.id}/decide/", {"outcome": "UPHELD", "decision": "Split sheet shows 50/50.", "reject_claim_ids": [claim.id]}, format="json")
        self.assertEqual((r.status_code, r.data["status"], r.data["outcome"]), (200, "RESOLVED", "UPHELD"))
        claim.refresh_from_db()
        self.assertEqual(claim.verification, "REJECTED")
        self.assertEqual(so.post(f"{S}/disputes/{d.id}/", {"text": "late"}, format="json").status_code, 409)  # closed

    def test_anyone_can_dispute_a_registered_song_by_reference(self):
        w = self.song()
        c = cl(self.other.user)
        self.assertEqual(c.post(f"{API}/me/disputes/", {"work_reference": "ZW-9999999", "reason": "x"}, format="multipart").status_code, 404)
        r = c.post(f"{API}/me/disputes/", {"work_reference": w.reference, "reason": "This is my song, recorded 2019.", "file": pdf()}, format="multipart")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual([e["kind"] for e in r.data["entries"]], ["STATEMENT", "EVIDENCE"])
        self.assertEqual(RightsClaim.objects.get(work=w).verification, "DISPUTED")
        # the person who raised it can withdraw; the claim goes back to unverified
        r = c.post(f"{API}/me/disputes/{r.data['id']}/withdraw/")
        self.assertEqual(r.data["status"], "WITHDRAWN")
        self.assertEqual(RightsClaim.objects.get(work=w).verification, "UNVERIFIED")

    def test_deadline_overdue_and_extension(self):
        d = cases.open_dispute(self.song(), self.ro, "Officer saw two claims", claims=list(RightsClaim.objects.all()), staff=True)
        Dispute.objects.filter(pk=d.pk).update(deadline=timezone.localdate() - timedelta(days=1))
        so = cl(self.ro)
        self.assertEqual(so.get(f"{S}/disputes/?status=OVERDUE").data["total"], 1)
        self.assertEqual(so.get(f"{S}/overview/").data["disputes_overdue"], 1)
        new = (timezone.localdate() + timedelta(days=14)).isoformat()
        self.assertEqual(so.post(f"{S}/disputes/{d.id}/extend/", {"deadline": new}, format="json").status_code, 409)  # needs a reason
        r = so.post(f"{S}/disputes/{d.id}/extend/", {"deadline": new, "reason": "Waiting for the studio's records"}, format="json")
        self.assertEqual((r.data["deadline"], r.data["overdue"]), (date.fromisoformat(new), False))
        self.assertEqual(cl(officer("FINANCE_OFFICER")).get(f"{S}/disputes/").status_code, 403)


    def test_evidence_of_many_kinds(self):
        w = self.song()
        c = cl(self.other.user)
        mp3 = SimpleUploadedFile("demo.mp3", b"ID3" + b"0" * 40, content_type="audio/mpeg")
        r = c.post(f"{API}/me/disputes/", {"work_reference": w.reference.lower(), "ground": "TAKEN", "reason": "I recorded this in 2019.", "evidence": [pdf("split.pdf"), mp3],
                                           "evidence_kind": ["AGREEMENT", "RECORDING"], "link": ["https://example.com/watch"], "link_kind": ["RELEASE"]}, format="multipart")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual([(e["kind"], e["proof"]) for e in r.data["entries"]], [("STATEMENT", ""), ("EVIDENCE", "AGREEMENT"), ("EVIDENCE", "RECORDING"), ("EVIDENCE", "RELEASE")])
        self.assertEqual((r.data["evidence"], r.data["mine"], r.data["ground_label"]), (3, True, "Someone registered my song as theirs"))
        self.assertEqual(cl(self.composer.user).get(API + r.data["entries"][2]["file"]).status_code, 200)  # the other side can listen
        self.assertEqual(c.post(f"{API}/me/disputes/", {"work_reference": w.reference, "reason": "again"}, format="multipart").status_code, 409)  # one open case each

    def test_bad_evidence_is_refused_and_nothing_is_opened(self):
        w = self.song()
        c = cl(self.other.user)
        for extra in ({"evidence": [SimpleUploadedFile("x.exe", b"MZ")]}, {"evidence": [SimpleUploadedFile("x.pdf", b"MZ not a pdf")]}, {"link": ["javascript:alert(1)"]}, {"link": ["https://example.com/a"] * 11}):
            r = c.post(f"{API}/me/disputes/", {"work_reference": w.reference, "reason": "Mine", **extra}, format="multipart")
            self.assertIn(r.status_code, (400, 409), extra)
        self.assertFalse(Dispute.objects.exists())

    def test_the_submitter_can_dispute_a_share_on_their_own_song(self):
        w = self.credited_song()
        c = cl(self.composer.user)
        self.assertEqual(c.post(f"{API}/me/disputes/", {"work_id": w.id, "reason": "x"}, format="multipart").status_code, 400)  # must say which share
        claim = w.claims.get(holder=self.op)
        r = c.post(f"{API}/me/disputes/", {"work_id": w.id, "ground": "WRONG_SHARE", "reason": "We agreed 20%", "claim_ids": [claim.id]}, format="multipart")
        self.assertEqual((r.status_code, [x["id"] for x in r.data["claims"]]), (201, [claim.id]), r.data)
        draft = self.song(title="Draft", submit=False)
        self.assertEqual(c.post(f"{API}/me/disputes/", {"work_id": draft.id, "reason": "x"}, format="multipart").status_code, 409)

    def test_everyone_in_the_case_is_told(self):
        w = self.song()
        d = cases.open_dispute(w, self.other.user, "Mine", claims=list(w.claims.all()))
        told = lambda m: m.user.zam_notifications.filter(url=f"/disputes?case={d.pk}").count()
        self.assertEqual((told(self.composer), told(self.other)), (1, 0))
        cl(self.composer.user).post(f"{API}/me/disputes/{d.pk}/", {"text": "I wrote it"}, format="multipart")
        self.assertEqual((told(self.composer), told(self.other)), (1, 1))
        cl(self.ro).post(f"{S}/disputes/{d.pk}/", {"text": "Please send the split sheet"}, format="multipart")
        self.assertEqual((told(self.composer), told(self.other)), (2, 2))
        cases.decide(d, self.ro, "DISMISSED", "The registration stands.")
        self.assertEqual((told(self.composer), told(self.other)), (3, 3))  # the one who complained hears the decision too

    def test_the_general_manager_reads_every_case_but_does_not_decide(self):
        w = self.song()
        d = cases.open_dispute(w, self.other.user, "Mine", claims=list(w.claims.all()), proofs=[cases.proof("AGREEMENT", pdf())])
        gm = cl(officer("GENERAL_MANAGER", email="gm@example.zm"))
        self.assertEqual(gm.get(f"{S}/disputes/").data["results"][0]["evidence"], 1)
        self.assertEqual(gm.get(f"{S}/disputes/?status=NO_EVIDENCE").data["total"], 0)
        self.assertEqual(gm.get(f"{S}/disputes/summary/").data, {"open": 1, "late": 0, "no_evidence": 0, "decided": 0})
        r = gm.get(f"{S}/disputes/{d.pk}/")
        self.assertEqual((r.status_code, r.data["can_decide"], r.data["can_open_work"]), (200, False, False))
        self.assertEqual(gm.get(API + r.data["entries"][1]["file"]).status_code, 200)
        self.assertEqual(gm.get(f"{S}/overview/").data["disputes_open"], 1)
        self.assertIn("disputes_open", gm.get(f"{S}/overview/pulse/").data["oldest"])
        self.assertEqual(gm.post(f"{S}/disputes/{d.pk}/", {"text": "x"}, format="json").status_code, 403)
        self.assertEqual(gm.post(f"{S}/disputes/{d.pk}/decide/", {"outcome": "UPHELD", "decision": "x"}, format="json").status_code, 403)
        self.assertTrue(cl(self.ro).get(f"{S}/disputes/{d.pk}/").data["can_decide"])


class TransferTests(Base):
    def setUp(self):
        super().setUp()
        self.pa, self.pb = svc.party_for_member(self.pub_a), svc.party_for_member(self.pub_b)
        self.w1, self.w2 = self.song(title="One"), self.song(title="Two")
        for w in (self.w1, self.w2):
            svc.add_claim(w, K.PUBLISHER_OWNERSHIP, self.pa, 50, rights_category="MECHANICAL")
            svc.add_claim(w, K.ADMIN_MANDATE, self.pa, 100)

    def ask(self, works=None, **extra):
        data = {"to_member_number": self.pub_b.member_number, "work_ids": [w.id for w in works or (self.w1, self.w2)], "effective_date": "2026-01-01", "agreement": pdf("deed.pdf"), **extra}
        return cl(self.pub_a.user).post(f"{API}/me/transfers/", data, format="multipart")

    def test_full_transfer_supersedes_old_claims(self):
        r = cl(self.pub_a.user).get(f"{API}/me/transfers/")
        self.assertEqual({s["title"] for s in r.data["songs"]}, {"One", "Two"})
        r = self.ask()
        self.assertEqual((r.status_code, r.data["status"]), (201, "AWAITING_RECEIVER"), r.data)
        tid = r.data["id"]
        self.assertEqual(self.ask().status_code, 409)  # songs already in a transfer
        self.assertEqual(cl(self.ro).get(f"{S}/transfers/").status_code, 403)  # publisher officers only
        po = cl(self.po)
        self.assertEqual(po.post(f"{S}/transfers/{tid}/approve/").status_code, 409)  # receiver has not accepted
        self.assertEqual(cl(self.pub_a.user).post(f"{API}/me/transfers/{tid}/accept/").status_code, 409)  # only the receiver accepts
        self.assertEqual(cl(self.pub_b.user).post(f"{API}/me/transfers/{tid}/accept/").data["status"], "AWAITING_STAFF")
        self.assertEqual(po.get(f"{S}/transfers/{tid}/agreement/").status_code, 200)
        r = po.post(f"{S}/transfers/{tid}/approve/", {"note": "Deed checked"}, format="json")
        self.assertEqual((r.status_code, r.data["status"], r.data["claims_moved"]), (200, "APPROVED", 4), r.data)
        for w in (self.w1, self.w2):
            live = w.claims.filter(superseded_at__isnull=True)
            self.assertFalse(live.filter(holder=self.pa).exists())
            new = live.get(holder=self.pb, kind=K.PUBLISHER_OWNERSHIP)
            self.assertEqual((new.source, new.percentage, new.effective_from, new.assigned_from.holder_id), ("ASSIGNMENT", Decimal("50.00"), date(2026, 1, 1), self.pa.id))
            self.assertTrue(live.filter(holder=self.pb, kind=K.ADMIN_MANDATE).exists())
            self.assertEqual(w.claims.filter(holder=self.pa, superseded_at__isnull=False).count(), 2)  # history kept

    def test_rules(self):
        self.assertEqual(cl(self.composer.user).get(f"{API}/me/transfers/").status_code, 403)
        mine = self.song(self.other, "Not yours")
        self.assertEqual(self.ask([mine]).status_code, 409)
        self.assertEqual(self.ask(agreement="").status_code, 409)
        cases.open_dispute(self.w1, self.ro, "Ownership in question", claims=[], staff=True)
        self.assertEqual(self.ask([self.w1]).status_code, 409)  # disputed songs do not move
        r = self.ask([self.w2])
        self.assertEqual(cl(self.pub_b.user).post(f"{API}/me/transfers/{r.data['id']}/decline/", {"note": "No"}, format="json").data["status"], "DECLINED")
        r = self.ask([self.w2])
        self.assertEqual(cl(self.pub_a.user).post(f"{API}/me/transfers/{r.data['id']}/cancel/").data["status"], "CANCELLED")
        r = self.ask([self.w2])
        cl(self.pub_b.user).post(f"{API}/me/transfers/{r.data['id']}/accept/")
        po = cl(self.po)
        self.assertEqual(po.post(f"{S}/transfers/{r.data['id']}/reject/").status_code, 409)  # reason required
        self.assertEqual(po.post(f"{S}/transfers/{r.data['id']}/reject/", {"note": "Deed unsigned"}, format="json").data["status"], "REJECTED")
        self.assertEqual(PublisherTransfer.objects.count(), 3)


class EstateTests(Base):
    def test_death_heirs_succession_and_payment(self):
        w = self.song()
        RoyaltyEntry.objects.create(member=self.composer, year=2026, quarter=1, amount=Decimal("1000.00"))
        waiting = PayoutRequest.objects.create(member=self.composer, amount=Decimal("100"), method="MTN_MOMO", account_name="C", account_number="+260971234567")
        mo = cl(officer("MEMBERSHIP_OFFICER"))
        self.assertEqual(mo.get(f"{S}/estates/?find=Chanda").data[0]["id"], self.composer.id)
        self.assertEqual(mo.post(f"{S}/estates/", {"member_id": self.composer.id, "date_of_death": "2026-03-01"}, format="multipart").status_code, 409)  # certificate needed
        r = mo.post(f"{S}/estates/", {"member_id": self.composer.id, "date_of_death": "2026-03-01", "certificate": pdf("death.pdf"), "executor_name": "Mary Chanda"}, format="multipart")
        self.assertEqual(r.status_code, 201, r.data)
        eid = r.data["id"]
        self.composer.refresh_from_db()
        self.composer.user.refresh_from_db()
        self.assertEqual((self.composer.status, self.composer.user.is_active), ("DECEASED", False))
        waiting.refresh_from_db()
        self.assertEqual(waiting.status, "CANCELLED")  # money now goes to heirs
        self.assertEqual(mo.post(f"{S}/estates/", {"member_id": self.composer.id, "date_of_death": "2026-03-01", "certificate": pdf()}, format="multipart").status_code, 409)
        add = lambda name, share: mo.post(f"{S}/estates/{eid}/add_heir/", {"name": name, "relationship": "Child", "share": share, "proof": pdf()}, format="multipart")  # noqa: E731
        self.assertEqual(add("Mary Chanda", "60").status_code, 200)
        self.assertEqual(add("Too Much", "50").status_code, 409)
        self.assertEqual(mo.post(f"{S}/estates/{eid}/pass_rights/").status_code, 409)  # only 60%
        r = add("John Chanda", "40")
        self.assertEqual(r.data["heirs_total"], "100.00")
        r = mo.post(f"{S}/estates/{eid}/pass_rights/")
        self.assertEqual(r.status_code, 200, r.data)
        live = w.claims.filter(superseded_at__isnull=True).order_by("-percentage")
        self.assertEqual([(c.holder.name, c.percentage, c.source) for c in live], [("Mary Chanda", Decimal("60.00"), "SUCCESSION"), ("John Chanda", Decimal("40.00"), "SUCCESSION")])
        self.assertEqual(mo.post(f"{S}/estates/{eid}/pass_rights/").status_code, 409)
        # finance pays the heirs from the estate balance
        heirs = r.data["heirs"]
        self.assertEqual({h["name"]: h["suggested"] for h in heirs}, {"Mary Chanda": "600.00", "John Chanda": "400.00"})
        pay = {"heir_id": heirs[0]["id"], "amount": "600", "method": "MTN_MOMO", "account_name": "Mary Chanda", "account_number": "0971234567", "reference": "MP123"}
        self.assertEqual(mo.post(f"{S}/estates/{eid}/pay_heir/", pay, format="json").status_code, 403)
        fo = cl(officer("FINANCE_OFFICER"))
        self.assertEqual(fo.post(f"{S}/estates/{eid}/pay_heir/", {**pay, "amount": "5000"}, format="json").status_code, 409)
        r = fo.post(f"{S}/estates/{eid}/pay_heir/", pay, format="json")
        self.assertEqual((r.status_code, r.data["balance"]["available"]), (200, "400.00"))
        self.assertEqual(fo.get(f"{S}/estates/{eid}/file/certificate/").status_code, 200)


class IpiIssueTests(Base):
    def test_only_zamcops_issues_ipi_numbers(self):
        c = cl(self.composer.user)
        c.patch(f"{API}/me/", {"ipi_number": IPI_A}, format="json")
        self.composer.refresh_from_db()
        self.assertEqual(self.composer.ipi_number, "")  # a member cannot set their own
        self.assertEqual(cl(self.other.user).post(f"{S}/members/{self.composer.id}/ipi/", {"ipi_number": IPI_A}, format="json").status_code, 403)
        mo = cl(officer("MEMBERSHIP_OFFICER"))
        w = self.song()
        r = mo.post(f"{S}/members/{self.composer.id}/ipi/", {"ipi_number": IPI_A}, format="json")
        self.assertEqual((r.status_code, "no approved" in str(r.data)), (409, True))  # a song that is only sent is not enough
        self.assertFalse(mo.get(f"{S}/applications/{self.composer.id}/").data["can_issue_ipi"])
        Work.objects.filter(pk=w.pk).update(status="APPROVED")
        self.assertTrue(mo.get(f"{S}/applications/{self.composer.id}/").data["can_issue_ipi"])
        self.assertFalse(svc.has_approved_work(self.other))
        svc.add_contribution(w, svc.party_for_member(self.other), "AUTHOR")  # a credited co-writer counts too
        self.assertEqual(mo.post(f"{S}/members/{self.composer.id}/ipi/", {"ipi_number": "00012345625"}, format="json").status_code, 400)  # bad check digit
        r = mo.post(f"{S}/members/{self.composer.id}/ipi/", {"ipi_number": IPI_A}, format="json")
        self.assertEqual((r.status_code, r.data["ipi_number"]), (200, IPI_A))
        self.composer.refresh_from_db()
        self.cp.refresh_from_db()
        self.assertEqual((self.composer.ipi_number, self.cp.ipi_number, bool(self.composer.ipi_issued_at)), (IPI_A, IPI_A, True))
        self.assertEqual(c.get(f"{API}/me/").data["ipi_number"], IPI_A)  # the member sees it
        self.assertEqual(mo.post(f"{S}/members/{self.other.id}/ipi/", {"ipi_number": IPI_A}, format="json").status_code, 409)  # one IPI, one person
        self.assertEqual(mo.post(f"{S}/members/{self.composer.id}/ipi/", {"ipi_number": IPI_B}, format="json").status_code, 409)  # replacing needs a reason
        self.assertEqual(mo.post(f"{S}/members/{self.composer.id}/ipi/", {"ipi_number": IPI_B, "reason": "Typo at issue"}, format="json").status_code, 200)
        self.assertEqual(cl(self.ro).post(f"{S}/members/{self.other.id}/ipi/", {"ipi_number": IPI_A}, format="json").status_code, 200)  # any officer may issue

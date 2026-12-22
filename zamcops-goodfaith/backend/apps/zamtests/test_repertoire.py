from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import User
from apps.memberships.models import Member
from apps.payments.models import Payment
from apps.repertoire import catalogue as cat
from apps.repertoire import iswc as iswc_mod
from apps.repertoire import services as svc
from apps.repertoire.models import CatalogueSubmission, Contribution, ISWCRecord, RightsClaim, Work

from .helpers import make_super, make_user, activate, make_member, settle

K = RightsClaim.Kind
VALID_ISWC = "T-034.524.680-1"  # a well-formed example with a correct check digit


class WorkBase(TestCase):
    def setUp(self):
        self.composer = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Chanda Composer"))
        self.publisher = activate(make_member("PUBLISHER", Member.Status.DRAFT, legal_name="Copperbelt Music Ltd"))
        self.officer = make_super("rep@example.zm", "x" * 12)
        self.cp = svc.party_for_member(self.composer)
        self.pp = svc.party_for_member(self.publisher)
        self.nonmember = svc.find_or_create_party("Banda Lyricist")

    def work(self, owner=None):
        w = svc.create_work(owner or self.composer, "Mwana Wanga")
        svc.add_contribution(w, self.cp, "COMPOSER")
        svc.add_contribution(w, self.nonmember, "AUTHOR")
        return w

    def submit(self, w):
        """Put a work in review even with incomplete/conflicting ownership (as a catalogue import or an older record can be)."""
        from django.utils import timezone

        Work.objects.filter(pk=w.pk).update(status="SUBMITTED", submitted_at=timezone.now())
        w.refresh_from_db()
        return w


class WorkTests(WorkBase):
    def test_only_people_who_paid_can_register_works(self):
        m = make_member("COMPOSER", status=Member.Status.SUBMITTED)  # no payment recorded
        with self.assertRaises(svc.RepertoireError):
            svc.create_work(m, "Nope")

    def test_non_member_contributor_is_allowed(self):
        w = self.work()
        self.assertFalse(w.contributions.get(role="AUTHOR").party.is_member)

    def test_references_are_unique_and_sequential(self):
        a, b = self.work(), self.work()
        self.assertNotEqual(a.reference, b.reference)

    def test_duplicate_title_and_shared_creator_is_flagged(self):
        a = self.work()
        b = self.work()
        self.assertIn(a.reference, b.duplicate_flag)

    def test_work_needs_a_creator_to_submit(self):
        w = svc.create_work(self.composer, "No Creator")
        with self.assertRaises(svc.RepertoireError):
            svc.submit_work(w)

    def test_multi_contributor_work_keeps_authorship_ownership_and_administration_separate(self):
        w = self.work(owner=self.publisher)
        # authorship: two creators (above). ownership: split between composer, author-non-member and publisher.
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 40)
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.nonmember, 30)
        svc.add_claim(w, K.PUBLISHER_OWNERSHIP, self.pp, 30)
        # administration: a different publisher administers the composer's share only
        svc.add_claim(w, K.ADMIN_MANDATE, self.pp, 40)
        self.assertEqual(w.contributions.count(), 2)
        self.assertEqual(w.claims.filter(kind=K.ADMIN_MANDATE).count(), 1)
        r = svc.reconcile(w)
        self.assertEqual(r["status"], "complete", r["issues"])  # the 40% mandate did not count as ownership


class OwnershipTests(WorkBase):
    def test_no_claims_is_incomplete(self):
        self.assertEqual(svc.reconcile(self.work())["status"], "incomplete")

    def test_partial_total_is_incomplete(self):
        w = self.work()
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 60)
        r = svc.reconcile(w)
        self.assertEqual(r["status"], "incomplete")
        self.assertIn("60", r["issues"][0])

    def test_over_100_is_a_conflict_and_flags_claims(self):
        w = self.work()
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 70)
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.nonmember, 50)
        self.assertEqual(svc.reconcile(w)["status"], "conflict")
        self.assertEqual(w.claims.filter(conflict=True).count(), 2)

    def test_conflict_clears_when_fixed(self):
        w = self.work()
        a = svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 70)
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.nonmember, 50)
        svc.reject_claim(a, self.officer, "wrong split")
        self.assertEqual(w.claims.filter(conflict=True).count(), 0)

    def test_categories_and_territories_reconcile_separately(self):
        w = self.work()
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 100, rights_category="PERFORMING")
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 50, rights_category="MECHANICAL")
        r = svc.reconcile(w)
        self.assertEqual(r["status"], "incomplete")
        self.assertEqual(len(r["issues"]), 1)
        self.assertIn("Mechanical", r["issues"][0])

    def test_admin_mandate_never_counts_as_ownership(self):
        w = self.work()
        svc.add_claim(w, K.ADMIN_MANDATE, self.pp, 100)
        self.assertEqual(svc.reconcile(w)["status"], "incomplete")

    def test_publisher_ownership_requires_a_publisher(self):
        w = self.work()
        with self.assertRaises(svc.RepertoireError):
            svc.add_claim(w, K.PUBLISHER_OWNERSHIP, self.cp, 50)

    def test_share_bounds(self):
        w = self.work()
        for bad in (0, -5, 100.01):
            with self.assertRaises(svc.RepertoireError):
                svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, bad)


class ApprovalTests(WorkBase):
    def complete_work(self):
        w = self.work()
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 60)
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.nonmember, 40)
        return self.submit(w)

    def test_complete_undisputed_work_approves_and_verifies_claims(self):
        w = self.complete_work()
        svc.approve_work(w, self.officer)
        w.refresh_from_db()
        self.assertEqual(w.status, "APPROVED")
        self.assertFalse(w.claims.exclude(verification="VERIFIED").exists())
        self.assertEqual(w.reviewed_by, self.officer)

    def test_incomplete_ownership_needs_an_explicit_note(self):
        w = self.work()
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 60)
        self.submit(w)
        with self.assertRaises(svc.RepertoireError):
            svc.approve_work(w, self.officer)
        svc.approve_work(w, self.officer, override_note="Co-writer to be traced; agreed with member")
        w.refresh_from_db()
        self.assertEqual((w.status, bool(w.ownership_override_note)), ("APPROVED", True))

    def test_disputed_claim_is_never_auto_approved_even_with_override(self):
        w = self.complete_work()
        c = w.claims.first()
        svc.dispute_claim(c, self.officer, "Two people claim this share")
        for note in ("", "override anyway"):
            with self.assertRaises(svc.RepertoireError):
                svc.approve_work(w, self.officer, note)
        with self.assertRaises(svc.RepertoireError):
            svc.verify_claim(c, self.officer)
        with self.assertRaises(svc.RepertoireError):  # an open case must be decided, not quietly resolved
            svc.resolve_dispute(c, self.officer, "Split sheet received")
        from apps.repertoire import cases

        cases.decide(c.disputes.get(), self.officer, "DISMISSED", "Split sheet received")
        svc.approve_work(w, self.officer)
        w.refresh_from_db()
        self.assertEqual(w.status, "APPROVED")

    def test_conflict_cannot_be_overridden(self):
        w = self.work()
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 80)
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.nonmember, 80)
        self.submit(w)
        with self.assertRaises(svc.RepertoireError):
            svc.approve_work(w, self.officer, "just do it")

    def test_rejection_requires_reason_and_resubmission_possible(self):
        w = self.complete_work()
        with self.assertRaises(svc.RepertoireError):
            svc.reject_work(w, self.officer, "")
        svc.reject_work(w, self.officer, "Lyrics missing")
        w.refresh_from_db()
        self.assertEqual(w.rejection_reason, "Lyrics missing")
        svc.submit_work(w)  # member fixes and resubmits

    def test_cannot_approve_a_draft(self):
        w = self.work()
        with self.assertRaises(svc.RepertoireError):
            svc.approve_work(w, self.officer)


class AssignmentTests(WorkBase):
    def test_assignment_keeps_history_and_leaves_remainder(self):
        w = self.work()
        c = svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 100)
        new = svc.assign_claim(c, self.pp, 40, self.officer, note="Assigned under agreement dated 2026-03-01")
        c.refresh_from_db()
        self.assertIsNotNone(c.superseded_at)
        self.assertEqual(c.superseded_by, new)
        self.assertEqual(new.kind, K.PUBLISHER_OWNERSHIP)  # a publisher receives publisher ownership
        self.assertEqual(new.assigned_from, c)
        current = w.claims.filter(superseded_at__isnull=True)
        self.assertEqual(sorted(x.percentage for x in current), [Decimal("40.00"), Decimal("60.00")])
        self.assertEqual(w.claims.count(), 3)  # the original is never deleted
        self.assertEqual(svc.reconcile(w)["status"], "complete")

    def test_cannot_assign_more_than_held_or_a_mandate(self):
        w = self.work()
        c = svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 30)
        with self.assertRaises(svc.RepertoireError):
            svc.assign_claim(c, self.pp, 31, self.officer)
        m = svc.add_claim(w, K.ADMIN_MANDATE, self.pp, 30)
        with self.assertRaises(svc.RepertoireError):
            svc.assign_claim(m, self.cp, 30, self.officer)

    def test_superseded_claim_cannot_be_assigned_again(self):
        w = self.work()
        c = svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 100)
        svc.assign_claim(c, self.pp, 100, self.officer)
        with self.assertRaises(svc.RepertoireError):
            svc.assign_claim(c, self.pp, 10, self.officer)

    def test_administrator_is_not_assumed_to_own(self):
        w = self.work()
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 100)
        svc.add_claim(w, K.ADMIN_MANDATE, self.pp, 100)
        self.assertFalse(w.claims.filter(holder=self.pp, kind__in=[K.COPYRIGHT_OWNERSHIP, K.PUBLISHER_OWNERSHIP]).exists())
        self.assertEqual(svc.reconcile(w)["status"], "complete")


class ISWCTests(WorkBase):
    def approved(self):
        w = self.work()
        svc.add_claim(w, K.COPYRIGHT_OWNERSHIP, self.cp, 100)
        svc.submit_work(w)
        svc.approve_work(w, self.officer)
        w.refresh_from_db()
        return w

    def test_declare_existing_validates_format_and_check_digit(self):
        w = self.work()
        for bad in ("12345", "T-123.456.789-0", "T-034.524.680-9"):
            with self.assertRaises(iswc_mod.ISWCError, msg=bad):
                iswc_mod.declare_existing(w, bad)
        rec = iswc_mod.declare_existing(w, "t 034 524 680 1")
        self.assertEqual((rec.state, rec.iswc), ("EXISTING", VALID_ISWC))

    def test_existing_declared_by_member_is_not_official(self):
        rec = iswc_mod.declare_existing(self.work(), VALID_ISWC)
        self.assertNotEqual(rec.state, "ASSIGNED")

    def test_duplicate_iswc_is_flagged(self):
        a, b = self.work(), self.work()
        iswc_mod.declare_existing(a, VALID_ISWC)
        rec = iswc_mod.declare_existing(b, VALID_ISWC)
        self.assertIn(a.reference, rec.duplicate_flag)

    def test_allocation_requires_an_approved_work_and_invents_nothing(self):
        w = self.work()
        with self.assertRaises(iswc_mod.ISWCError):
            iswc_mod.request_allocation(w)
        w = self.approved()
        rec = iswc_mod.request_allocation(w, self.officer)
        self.assertEqual((rec.state, rec.iswc), ("PENDING", ""))  # still no number
        self.assertIn("title", iswc_mod.request_payload(w))

    def test_official_number_recorded_by_officer_and_history_kept(self):
        rec = iswc_mod.request_allocation(self.approved(), self.officer)
        iswc_mod.record_assigned(rec, "T-034.524.680-1", self.officer, agency_reference="AG-77")
        rec.refresh_from_db()
        self.assertEqual((rec.state, rec.iswc), ("ASSIGNED", VALID_ISWC))
        self.assertEqual([e.to_state for e in rec.events.all()], ["PENDING", "ASSIGNED"])

    def test_rejected_can_be_resubmitted_but_assigned_is_final(self):
        rec = iswc_mod.request_allocation(self.approved(), self.officer)
        with self.assertRaises(iswc_mod.ISWCError):
            iswc_mod.record_rejected(rec, " ", self.officer)
        iswc_mod.record_rejected(rec, "Missing creator IPI", self.officer)
        self.assertEqual(rec.state, "REJECTED")
        iswc_mod.request_allocation(rec.work, self.officer)
        rec.refresh_from_db()
        iswc_mod.record_assigned(rec, VALID_ISWC, self.officer)
        with self.assertRaises(iswc_mod.ISWCError):
            iswc_mod.record_rejected(rec, "too late", self.officer)

    def test_cannot_record_an_iswc_already_on_another_work(self):
        other = self.work()
        iswc_mod.declare_existing(other, VALID_ISWC)
        rec = iswc_mod.request_allocation(self.approved(), self.officer)
        with self.assertRaises(iswc_mod.ISWCError):
            iswc_mod.record_assigned(rec, VALID_ISWC, self.officer)

    def test_no_pending_to_existing_or_skipping_states(self):
        rec = iswc_mod.request_allocation(self.approved(), self.officer)
        with self.assertRaises(iswc_mod.ISWCError):
            iswc_mod._move(rec, ISWCRecord.State.EXISTING, None)

    def test_request_is_free_while_billing_is_off(self):
        w = self.approved()
        before = Payment.objects.count()
        iswc_mod.request_allocation(w, self.officer)
        self.assertEqual(Payment.objects.count(), before)


CSV = """title,alternative_titles,work_type,language,existing_iswc,composers,authors,publisher_share_percent
Song {n},Alt {n},SONG,Bemba,,Jane Banda | John Mwale,Peter Phiri,50
"""


def csv_with(count, extra=""):
    head = CSV.splitlines()[0]
    rows = [f"Song {i},Alt {i},SONG,Bemba,,Jane Banda | John Mwale,Peter Phiri,50" for i in range(count)]
    return ("\n".join([head] + rows) + "\n" + extra).encode()


class CatalogueTests(WorkBase):
    def make(self):
        return CatalogueSubmission.objects.create(publisher=self.publisher, name="2026 catalogue")

    def test_import_10_songs_costs_one_block_and_15_costs_two(self):
        c = self.make()
        res = cat.import_works(c, "list.csv", csv_with(10))
        self.assertEqual((res.created, res.errors), (10, []))
        self.assertEqual(c.fee_total, Decimal("254.00"))
        cat.import_works(c, "more.csv", csv_with(5))
        self.assertEqual((c.song_count, c.fee_total), (15, Decimal("508.00")))

    def test_import_reports_bad_rows_and_still_imports_good_ones(self):
        c = self.make()
        bad = "\n,,SONG,,,A | B,C,50\nNoCreators,,SONG,,,,,\nBadISWC,,SONG,,T-1,A,,\nBadType,,POEM,,,A,,\nBadShare,,SONG,,,A,,150"
        res = cat.import_works(c, "list.csv", csv_with(2, bad[1:] if False else bad))
        self.assertEqual(res.created, 2)
        self.assertEqual(len(res.errors), 5)
        report = res.error_csv()
        self.assertIn("title is required", report)
        self.assertIn("at least one composer or author", report)
        self.assertIn("ISWC", report)
        self.assertIn("work_type", report)
        self.assertIn("between 0 and 100", report)
        self.assertEqual(c.song_count, 2)

    def test_template_round_trips(self):
        c = self.make()
        res = cat.import_works(c, "t.csv", cat.template_csv().encode())
        self.assertEqual((res.created, res.errors), (1, []))

    def test_xlsx_import(self):
        import io

        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.append(cat.COLUMNS)
        ws.append(["Xlsx Song", "", "SONG", "English", "", "Jane Banda", "", ""])
        buf = io.BytesIO()
        wb.save(buf)
        res = cat.import_works(self.make(), "w.xlsx", buf.getvalue())
        self.assertEqual((res.created, res.errors), (1, []))

    def test_wrong_file_type_and_oversize_are_reported_not_crashed(self):
        c = self.make()
        self.assertTrue(cat.import_works(c, "w.pdf", b"x").errors)
        self.assertTrue(cat.import_works(c, "w.csv", csv_with(cat.MAX_ROWS + 1)).errors)

    def test_import_does_not_invent_writer_shares(self):
        c = self.make()
        cat.import_works(c, "list.csv", csv_with(1))
        w = c.works.get()
        self.assertEqual(w.claims.count(), 1)  # only the publisher's declared share
        self.assertEqual(svc.reconcile(w)["status"], "incomplete")

    def test_paying_submits_but_never_approves_and_each_work_is_reviewed_alone(self):
        c = self.make()
        cat.import_works(c, "list.csv", csv_with(12))
        p = cat.start_payment_for(c)
        self.assertEqual(p.amount, Decimal("508.00"))
        self.assertEqual(c.works.filter(status="SUBMITTED").count(), 0)  # nothing submitted before payment
        settle(p)
        c.refresh_from_db()
        self.assertEqual(c.status, "SUBMITTED")
        self.assertEqual(c.works.filter(status="SUBMITTED").count(), 12)
        self.assertFalse(c.works.filter(status="APPROVED").exists())
        w1, w2 = c.works.all()[:2]
        svc.reject_work(w1, self.officer, "Not eligible")
        w1.refresh_from_db(), w2.refresh_from_db()
        self.assertEqual((w1.status, w2.status), ("REJECTED", "SUBMITTED"))

    def test_catalogue_payment_is_independent_and_earns_one_block_fee(self):
        from apps.payments.models import TechFeeEntry

        c = self.make()
        cat.import_works(c, "list.csv", csv_with(3))
        settle(cat.start_payment_for(c))
        self.assertEqual(TechFeeEntry.objects.get(payment__purpose="CATALOGUE").amount, Decimal("4.00"))
        self.assertEqual(Payment.objects.filter(purpose="CATALOGUE").count(), 1)
        self.assertEqual(Payment.objects.filter(purpose="MEMBERSHIP_FIRST", member=self.publisher).count(), 1)  # membership: separate

    def test_adding_songs_after_payment_charges_only_the_difference(self):
        c = self.make()
        cat.import_works(c, "a.csv", csv_with(10))
        settle(cat.start_payment_for(c))
        self.assertEqual(c.fee_outstanding, 0)
        with self.assertRaises(svc.RepertoireError):
            cat.start_payment_for(c)
        cat.import_works(c, "b.csv", csv_with(1))  # 11th song -> second block
        self.assertEqual(c.fee_outstanding, Decimal("254.00"))
        p = cat.start_payment_for(c)
        self.assertEqual(p.amount, Decimal("254.00"))
        self.assertEqual(settle(p).tech_fee.amount, Decimal("4.00"))  # the new block only
        self.assertEqual(c.fee_outstanding, 0)

    def test_empty_catalogue_cannot_be_paid(self):
        with self.assertRaises(svc.RepertoireError):
            cat.start_payment_for(self.make())

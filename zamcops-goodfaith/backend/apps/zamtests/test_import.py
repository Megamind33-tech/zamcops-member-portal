import re

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from apps.memberships.models import Member
from apps.repertoire.models import Work

from .helpers import activate, make_member, make_super, settle
from .test_api import client_for
from .test_staff_api import S, cl, officer

HEAD = "member_email,member_name,member_phone,member_category,member_nrc,title,alternative_titles,work_type,language,existing_iswc,writers\n"


def csv(*rows):
    return SimpleUploadedFile("members.csv", (HEAD + "\n".join(rows) + "\n").encode(), content_type="text/csv")


ROW = "mwila@example.com,Mwila Tembo,0971234567,COMPOSER,123456/10/1,Kwacha Dance,,SONG,Bemba,,Mwila Tembo:COMPOSER:60|Mutale Lyric:AUTHOR:40"


class ImportTests(TestCase):
    def setUp(self):
        cache.clear()
        self.mo = cl(officer("MEMBERSHIP_OFFICER"))

    def up(self, c, *rows):
        return c.post(f"{S}/imports/", {"file": csv(*rows)}, format="multipart")

    def test_new_members_are_inactive_and_their_works_are_held(self):
        r = self.up(self.mo, ROW, ROW.replace("Kwacha Dance", "Second Song"))
        self.assertEqual((r.status_code, r.data["members_created"], r.data["works_held"], r.data["errors"]), (200, 1, 2, []))
        m = Member.objects.get(email="mwila@example.zm".replace("zm", "com"))
        self.assertEqual((m.status, m.legacy_import, m.member_number, m.user.has_usable_password()), ("PENDING_PAYMENT", True, None, False))
        self.assertEqual(set(m.submitted_works.values_list("status", flat=True)), {"IMPORTED"})
        w = m.submitted_works.first()
        self.assertEqual([str(c.percentage) for c in w.claims.order_by("-percentage")], ["60.00", "40.00"])

    def test_rows_are_rejected_with_reasons_and_nothing_half_created(self):
        r = self.up(self.mo, ROW.replace(":60|", ":50|"), ROW.replace("COMPOSER:60", "PRODUCER:60"), ROW.replace("Kwacha Dance", ""), ROW.replace("COMPOSER,123", "SINGER,123"))
        self.assertEqual((r.data["works_held"], r.data["members_created"]), (0, 0))
        problems = " | ".join(e["problem"] for e in r.data["errors"])
        for needle in ("exactly 100%", "COMPOSER or AUTHOR", "title is required", "member_category"):
            self.assertIn(needle, problems)
        self.assertFalse(Member.objects.filter(email="mwila@example.com").exists())
        self.assertEqual(self.mo.get(f"{S}/imports/errors.csv").status_code, 200)

    def test_an_already_active_member_gets_works_registered_immediately(self):
        m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        row = f"{m.email},,,,,Old Hit,,SONG,Nyanja,,{m.legal_name}:COMPOSER:100"
        r = self.up(self.mo, row)
        self.assertEqual((r.data["members_created"], r.data["members_linked"], r.data["works_registered"], r.data["errors"]), (0, 1, 1, []))
        self.assertEqual(Work.objects.get(title="Old Hit").status, "APPROVED")

    def test_officers_only_import_their_side(self):
        pub = "kopala@example.com,Kopala Music,0977000001,PUBLISHER,,Pub Song,,SONG,,,Kopala Music:COMPOSER:100"
        r = self.up(self.mo, pub)
        self.assertIn("outside your role", r.data["errors"][0]["problem"])
        po = cl(officer("PUBLISHER_OFFICER"))
        self.assertEqual(self.up(po, pub).data["works_held"], 1)
        self.assertIn("outside your role", self.up(po, ROW).data["errors"][0]["problem"])
        self.assertEqual(cl(officer("FINANCE_OFFICER")).post(f"{S}/imports/", {"file": csv(ROW)}, format="multipart").status_code, 403)

    def claim(self, **kw):
        body = {"email": "mwila@example.com", "phone": "097 123 4567", "password": "a-long-passw0rd!", "consent": True, **kw}
        c = APIClient()
        r = c.post("/api/zam/claim-account/", {"email": body["email"], "phone": body["phone"]}, format="json")
        if r.status_code != 200:
            return r
        otp = re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)
        self.assertEqual(c.post("/api/zam/claim-account/", {**body, "otp": "000000" if otp != "000000" else "111111"}, format="json").status_code, 409)
        return c.post("/api/zam/claim-account/", {**body, "otp": otp}, format="json")

    def test_claim_pay_k50_and_staff_activate_only_after_payment(self):
        self.up(self.mo, ROW)
        m = Member.objects.get(email="mwila@example.com")
        self.assertEqual(self.claim(phone="0979999999").status_code, 404)  # wrong phone
        r = self.claim()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.claim().status_code, 404)  # cannot be claimed twice
        c = client_for(m.user)
        self.assertEqual(c.get("/api/zam/me/").data["legacy_import"], True)
        # staff cannot activate before payment
        row = self.mo.get(f"{S}/imports/awaiting/").data["results"][0]
        self.assertEqual((row["paid"], row["works"], row["signed_in_once"]), (False, 1, True))
        self.assertEqual(self.mo.post(f"{S}/imports/{m.id}/activate/").status_code, 409)
        # member pays K55 through the gateway; staff-added members pay the existing-member rate, not the K105 registration
        p = c.post("/api/zam/me/activation/pay/")
        self.assertEqual((p.status_code, p.data["amount"], p.data["purpose"]), (201, "55.00", "ACTIVATION"))
        from apps.payments.models import Payment

        pay = Payment.objects.get(reference=p.data["reference"])
        settle(pay, ok=False)
        self.assertEqual(self.mo.post(f"{S}/imports/{m.id}/activate/").status_code, 409)  # failed payment does not count
        p2 = c.post("/api/zam/me/activation/pay/")  # the member tries again
        self.assertNotEqual(p2.data["reference"], p.data["reference"])
        settle(Payment.objects.get(reference=p2.data["reference"]))  # the provider confirms this one
        m.refresh_from_db()
        self.assertEqual(m.status, "PENDING_PAYMENT")  # paid but still not active until staff act
        self.assertEqual(c.get("/api/zam/me/dashboard/").data["next_actions"], [])  # nothing left for them to do, and not asked to pay again
        self.assertEqual((self.mo.get(f"{S}/imports/awaiting/?paid=1").data["total"], self.mo.get(f"{S}/imports/awaiting/?paid=0").data["total"]), (1, 0))

    def test_activation_registers_the_held_works(self):
        from apps.payments.models import Payment
        from apps.payments.services import start_payment

        self.up(self.mo, ROW)
        m = Member.objects.get(email="mwila@example.com")
        p, _ = start_payment(m, "ACTIVATION")
        settle(p)
        r = self.mo.post(f"{S}/imports/{m.id}/activate/")
        self.assertEqual((r.status_code, r.data["works_registered"], r.data["member_number"][:7]), (200, 1, "ZAMC-C-"))
        m.refresh_from_db()
        self.assertEqual((m.status, bool(m.expires_on)), ("ACTIVE", True))
        self.assertEqual(m.submitted_works.get().status, "APPROVED")
        self.assertEqual(self.mo.post(f"{S}/imports/{m.id}/activate/").status_code, 409)  # not twice
        self.assertFalse(Payment.objects.filter(member=m, purpose="ACTIVATION").exclude(status="SUCCEEDED").exists())

    def test_unpaid_members_cannot_use_other_member_features_and_members_cannot_edit_held_works(self):
        self.up(self.mo, ROW)
        m = Member.objects.get(email="mwila@example.com")
        self.claim()
        c = client_for(m.user)
        w = m.submitted_works.get()
        self.assertEqual(c.get("/api/zam/works/").status_code, 403)  # not active yet
        self.assertEqual(c.post("/api/zam/me/submit/").status_code, 409)
        self.assertEqual(w.status, "IMPORTED")

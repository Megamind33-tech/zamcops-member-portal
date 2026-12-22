import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image

from .helpers import activate, make_member, make_super
from .test_api import client_for
from .test_staff_api import cl, officer


def jpeg(w=500, h=600):
    b = io.BytesIO()
    Image.new("RGB", (w, h), (120, 90, 60)).save(b, "JPEG")
    return SimpleUploadedFile("me.jpg", b.getvalue(), content_type="image/jpeg")


class CardTests(TestCase):
    def setUp(self):
        self.m = activate(make_member(ipi_number="00123456789"))
        self.c = client_for(self.m.user)

    def test_card_needs_a_photo_then_prints_numbers(self):
        self.assertEqual(self.c.get("/api/zam/me/card.pdf").status_code, 409)
        self.assertEqual(self.c.get("/api/zam/me/card.png").status_code, 404)
        r = self.c.post("/api/zam/me/photo/", {"file": jpeg()}, format="multipart")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self.c.get("/api/zam/me/").json()["has_photo"])
        pdf = self.c.get("/api/zam/me/card.pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertEqual(self.c.get("/api/zam/me/card.png?side=back").status_code, 200)
        self.assertEqual(self.c.get("/api/zam/me/card.png").content[:4], b"\x89PNG")

    def test_bad_photo_rejected(self):
        bad = SimpleUploadedFile("x.jpg", b"not an image", content_type="image/jpeg")
        self.assertEqual(self.c.post("/api/zam/me/photo/", {"file": bad}, format="multipart").status_code, 400)
        self.assertEqual(self.c.post("/api/zam/me/photo/", {"file": jpeg(100, 100)}, format="multipart").status_code, 400)

    def test_photo_is_private_and_scoped(self):
        self.c.post("/api/zam/me/photo/", {"file": jpeg()}, format="multipart")
        other = client_for(make_member().user)
        self.assertEqual(other.get("/api/zam/me/photo/").status_code, 404)
        mo = cl(officer("MEMBERSHIP_OFFICER"))
        self.assertEqual(mo.get(f"/api/zam/staff/files/member-photo/{self.m.id}/").status_code, 200)
        po = cl(officer("PUBLISHER_OFFICER"))
        self.assertEqual(po.get(f"/api/zam/staff/files/member-photo/{self.m.id}/").status_code, 403)


class ClearanceTests(TestCase):
    def setUp(self):
        from apps.repertoire import services as svc

        from .helpers import activate
        self.m = activate(make_member())
        self.c = client_for(self.m.user)
        self.w = svc.create_work(self.m, "Clear Song", language="Bemba")
        svc.add_contribution(self.w, svc.party_for_member(self.m), "COMPOSER")
        svc.add_claim(self.w, "COPYRIGHT_OWNERSHIP", svc.party_for_member(self.m), 100)

    def test_letter_only_after_approval_and_verifiable(self):
        from apps.repertoire import services as svc

        self.assertEqual(self.c.get(f"/api/zam/works/{self.w.id}/clearance.pdf").status_code, 409)
        self.assertEqual(self.c.get(f"/api/zam/verify/work/{self.w.reference}/").status_code, 404)
        svc.submit_work(self.w)
        self.assertEqual(self.c.get(f"/api/zam/works/{self.w.id}/clearance.pdf").status_code, 409)
        svc.approve_work(self.w, officer("REPERTOIRE_OFFICER"))
        r = self.c.get(f"/api/zam/works/{self.w.id}/clearance.pdf")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"%PDF"))
        v = self.c.get(f"/api/zam/verify/work/{self.w.reference}/").json()
        self.assertTrue(v["valid"])
        self.assertEqual(v["clearance_number"], f"ZAMCOPS/CL/{self.w.reference}")
        self.assertNotIn("email", str(v))
        stranger = client_for(make_member().user)
        self.assertEqual(stranger.get(f"/api/zam/works/{self.w.id}/clearance.pdf").status_code, 404)


def png_data_url():
    import base64

    from PIL import ImageDraw

    im = Image.new("RGBA", (300, 100), (0, 0, 0, 0))
    ImageDraw.Draw(im).line([(10, 80), (90, 10), (150, 70), (280, 20)], fill=(10, 10, 80, 255), width=4)
    b = io.BytesIO()
    im.save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


class OfficialFormTests(TestCase):
    def test_blank_forms_are_the_societys_own_and_public(self):
        from rest_framework.test import APIClient

        anon = APIClient()
        for cat in ("composer", "author", "publisher"):
            r = anon.get(f"/api/zam/forms/membership-{cat}.pdf")
            self.assertEqual(r.status_code, 200, cat)
            self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertEqual(anon.get("/api/zam/forms/membership-licensee.pdf").status_code, 404)

    def test_application_form_is_filled_in_from_the_record(self):
        from pypdf import PdfReader

        m = make_member(legal_name="Chola Mwape")
        c = client_for(m.user)
        self.assertEqual(c.get("/api/zam/me/application.pdf").status_code, 409)  # never issued unsigned
        self.assertEqual(c.post("/api/zam/me/signature/", {"image": png_data_url()}, format="json").status_code, 200)
        r = c.get("/api/zam/me/application.pdf")
        self.assertEqual(r.status_code, 200)
        text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
        self.assertIn("Chola", text)
        self.assertIn("Mwape", text)

    def test_signature_then_deed_with_and_without_the_society_mark(self):
        from apps.memberships.models import OfficialSignature

        m = activate(make_member(legal_name="Chola Mwape"))
        c = client_for(m.user)
        self.assertEqual(c.get("/api/zam/me/deed.pdf").status_code, 409)  # no signature yet
        self.assertEqual(c.post("/api/zam/me/signature/", {"image": "data:image/png;base64,AAAA"}, format="json").status_code, 400)
        self.assertEqual(c.post("/api/zam/me/signature/", {"image": png_data_url()}, format="json").status_code, 200)
        self.assertTrue(c.get("/api/zam/me/").json()["has_signature"])
        r = c.get("/api/zam/me/deed.pdf")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["X-Society-Signed"], "0")  # nobody has uploaded the Board Secretary's mark: it is not invented
        su = make_super("sig@example.zm", "x" * 12)
        su.is_2fa_enabled = True
        su.save()
        admin = cl(su)
        ok = admin.post("/api/zam/staff/official-signatures/", {"office": "BOARD_SECRETARY", "officer_name": "A. Secretary", "image": png_data_url()}, format="json")
        self.assertEqual(ok.status_code, 200)
        self.assertNotIn("image", str(ok.json()))
        self.assertEqual(c.get("/api/zam/me/deed.pdf")["X-Society-Signed"], "1")
        self.assertTrue(OfficialSignature.get("BOARD_SECRETARY"))
        # a member cannot set the Society's signature
        self.assertEqual(c.post("/api/zam/staff/official-signatures/", {"office": "GENERAL_MANAGER", "officer_name": "x", "image": png_data_url()}, format="json").status_code, 403)

    def test_the_board_secretary_signs_the_certificate(self):
        import io

        from pypdf import PdfReader

        from apps.memberships.models import OfficialSignature
        from apps.zamapi import papers

        m = activate(make_member())

        def text():
            return PdfReader(io.BytesIO(papers.certificate(m))).pages[0].extract_text()

        OfficialSignature.objects.create(office="GENERAL_MANAGER", officer_name="G. Manager", image=png_data_url())
        self.assertIn("Board Secretary", text())  # nobody has uploaded it: an empty line for the office, no invented name
        self.assertNotIn("G. Manager", text())
        OfficialSignature.objects.create(office="BOARD_SECRETARY", officer_name="B. Secretary", image=png_data_url())
        self.assertIn("B. Secretary", text())
        self.assertIn("Board Secretary, ZAMCOPS", text())


class ReRegisterTests(TestCase):
    BODY = {"category": "COMPOSER", "legal_name": "Someone Else", "email": "dup@example.zm", "phone": "0977000111", "password": "a-long-passw0rd!", "consent": True}

    def test_existing_email_points_to_sign_in_without_leaking_details(self):
        from rest_framework.test import APIClient

        m0 = make_member(legal_name="Real Person")
        type(m0).objects.filter(pk=m0.pk).update(email="dup@example.zm")
        r = APIClient().post("/api/zam/register/", self.BODY, format="json")
        self.assertEqual(r.status_code, 400)
        txt = r.content.decode()
        self.assertIn("Sign in", txt)
        for secret in ("Real Person", "100", "0971"):
            self.assertNotIn(secret, txt)

    def test_imported_member_is_pointed_to_claim(self):
        from rest_framework.test import APIClient

        m = make_member()
        m.email = "dup@example.zm"
        m.legacy_import = True
        m.save()
        m.user.set_unusable_password()
        m.user.save()
        r = APIClient().post("/api/zam/register/", self.BODY, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Claim your account", r.content.decode())

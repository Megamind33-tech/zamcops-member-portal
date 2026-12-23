"""What a member shares must reach the staff console, and the payment step must say what it is doing."""
import base64
import io

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.accounts.models import Role
from apps.memberships.models import Member
from apps.zcore.models import AuditLog

from .helpers import PDF, make_user

API = "/api/zam"
PW = "a-long-passw0rd!"


def officer(role, email):
    u = make_user(email, role=Role.STAFF, is_staff=True)
    u.is_2fa_enabled = True
    u.save()
    u.groups.add(Group.objects.get(name=role))
    return u


def cl(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.get_or_create(user=user)[0].key)
    return c


def jpeg_bytes():
    b = io.BytesIO()
    Image.new("RGB", (300, 300), (200, 30, 30)).save(b, "JPEG")
    return b.getvalue()


def signature_data_url():
    b = io.BytesIO()
    Image.new("RGBA", (120, 40), (0, 0, 0, 255)).save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


class MemberSharesReachStaffTests(TestCase):
    def setUp(self):
        r = APIClient().post(f"{API}/register/", {"category": "COMPOSER", "legal_name": "Mwila Tembo", "email": "share@example.zm", "phone": "0971234567", "password": PW, "consent": True}, format="json")
        self.c = APIClient()
        self.c.credentials(HTTP_AUTHORIZATION="Token " + r.data["token"])
        self.m = Member.objects.get(email="share@example.zm")
        self.c.patch(f"{API}/me/", {"date_of_birth": "1990-05-01", "national_id_type": "NRC", "national_id_number": "123456/10/1", "physical_address": "Lusaka"}, format="json")
        self.c.post(f"{API}/me/documents/", {"doc_type": "ID", "file": SimpleUploadedFile("nrc.pdf", PDF)}, format="multipart")
        self.c.post(f"{API}/me/documents/", {"doc_type": "ID_BACK", "file": SimpleUploadedFile("nrc.pdf", PDF)}, format="multipart")
        self.assertEqual(self.c.post(f"{API}/me/photo/", {"file": SimpleUploadedFile("me.jpg", jpeg_bytes(), content_type="image/jpeg")}, format="multipart").status_code, 200)
        self.assertEqual(self.c.post(f"{API}/me/signature/", {"image": signature_data_url()}, format="json").status_code, 200)
        self.staff = cl(officer("MEMBERSHIP_OFFICER", "membership-officer@example.zm"))

    def test_membership_officer_sees_and_opens_everything_the_member_shared(self):
        self.c.post(f"{API}/me/submit/")  # fee is shown; settle it so the application reaches review
        from apps.payments.models import Payment
        p = Payment.objects.get(member=self.m)
        self.c.post(f"{API}/payments/{p.reference}/pay/")
        self.c.post(f"{API}/payments/{p.reference}/mock-settle/", {"outcome": "pay"}, format="json")
        self.c.post(f"{API}/payments/{p.reference}/verify/")

        detail = self.staff.get(f"{API}/staff/applications/{self.m.id}/").data
        self.assertTrue(detail["has_photo"])
        self.assertTrue(detail["has_signature"])
        self.assertEqual([d["type"] for d in detail["documents"]], ["ID", "ID_BACK"])

        doc = detail["documents"][0]["id"]
        self.assertEqual(self.staff.get(f"{API}/staff/files/member-document/{doc}/").status_code, 200)
        self.assertEqual(self.staff.get(f"{API}/staff/files/member-photo/{self.m.id}/").status_code, 200)
        sig = self.staff.get(f"{API}/staff/files/member-signature/{self.m.id}/")
        self.assertEqual(sig.status_code, 200)
        self.assertEqual(sig["Content-Type"], "image/png")
        self.assertTrue(AuditLog.objects.filter(action="file.view", object_id=str(self.m.id)).exists())

    def test_signature_is_refused_to_the_wrong_officers(self):
        publisher_officer = cl(officer("PUBLISHER_OFFICER", "publisher-officer@example.zm"))
        self.assertEqual(publisher_officer.get(f"{API}/staff/files/member-signature/{self.m.id}/").status_code, 403)
        self.assertEqual(cl(officer("REPERTOIRE_OFFICER", "repertoire-officer@example.zm")).get(f"{API}/staff/files/member-signature/{self.m.id}/").status_code, 403)


class ContinueToPaymentTests(TestCase):
    def setUp(self):
        r = APIClient().post(f"{API}/register/", {"category": "COMPOSER", "legal_name": "Pay Probe", "email": "pay@example.zm", "phone": "0971230000", "password": PW, "consent": True}, format="json")
        self.c = APIClient()
        self.c.credentials(HTTP_AUTHORIZATION="Token " + r.data["token"])
        self.m = Member.objects.get(email="pay@example.zm")
        self.c.patch(f"{API}/me/", {"date_of_birth": "1990-05-01", "national_id_type": "NRC", "national_id_number": "123456/10/1", "physical_address": "Lusaka"}, format="json")
        self.c.post(f"{API}/me/documents/", {"doc_type": "ID", "file": SimpleUploadedFile("nrc.pdf", PDF)}, format="multipart")
        self.c.post(f"{API}/me/documents/", {"doc_type": "ID_BACK", "file": SimpleUploadedFile("nrc.pdf", PDF)}, format="multipart")
        self.c.post(f"{API}/me/signature/", {"image": signature_data_url()}, format="json")

    def test_without_a_payment_provider_the_click_says_so_and_stays_a_draft(self):
        with override_settings(MOCK_PROVIDER_ENABLED=False):
            r = self.c.post(f"{API}/me/submit/")
        self.assertEqual(r.status_code, 409)
        self.assertIn("not open yet", r.data["detail"])
        self.assertEqual(self.c.get(f"{API}/me/").data["status"], "DRAFT")

    def test_continue_again_while_pending_reuses_the_same_payment(self):
        with override_settings(MOCK_PROVIDER_ENABLED=True):
            first = self.c.post(f"{API}/me/submit/").data["reference"]
            again = self.c.post(f"{API}/me/submit/")
        self.assertEqual((again.status_code, again.data["reference"]), (201, first))

    def test_missing_fields_are_listed_while_waiting_to_pay(self):
        with override_settings(MOCK_PROVIDER_ENABLED=True):
            ref = self.c.post(f"{API}/me/submit/").data["reference"]
        self.assertEqual(self.c.get(f"{API}/me/").data["status"], "PENDING_PAYMENT")
        self.c.patch(f"{API}/me/", {"physical_address": ""}, format="json")
        self.assertIn("physical_address", self.c.get(f"{API}/me/").data["missing"])
        self.assertTrue(ref)

    def test_paying_a_settled_payment_gives_no_redirect(self):
        with override_settings(MOCK_PROVIDER_ENABLED=True):
            ref = self.c.post(f"{API}/me/submit/").data["reference"]
            self.c.post(f"{API}/payments/{ref}/pay/")
            self.c.post(f"{API}/payments/{ref}/mock-settle/", {"outcome": "pay"}, format="json")
            self.c.post(f"{API}/payments/{ref}/verify/")
            r = self.c.post(f"{API}/payments/{ref}/pay/")
        self.assertEqual(r.data["redirect_url"], "")
        self.assertEqual(r.data["payment"]["status"], "SUCCEEDED")

    def test_fee_already_paid_submits_without_a_reference(self):
        from django.utils import timezone
        Member.objects.filter(pk=self.m.pk).update(fee_paid_at=timezone.now())
        with override_settings(MOCK_PROVIDER_ENABLED=True):
            r = self.c.post(f"{API}/me/submit/")
        self.assertEqual((r.status_code, r.data), (201, {"submitted": True, "status": "SUBMITTED"}))

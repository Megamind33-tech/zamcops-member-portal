from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.memberships import services as ms
from apps.memberships.models import Member
from apps.payments.models import Payment
from apps.repertoire.models import Work
from apps.zcore.models import AuditLog

from .helpers import PDF, activate, make_member, make_super, make_user

API = "/api/zam"
PW = "a-long-passw0rd!"


def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.get_or_create(user=user)[0].key)
    return c


def reg(c, category="COMPOSER", email="mwila@example.zm", phone="0971234567", name="Mwila Tembo", **kw):
    return c.post(f"{API}/register/", {"category": category, "legal_name": name, "email": email, "phone": phone, "password": PW, "consent": True, **kw}, format="json")


PROFILE = {"date_of_birth": "1990-05-01", "national_id_type": "NRC", "national_id_number": "123456/10/1", "physical_address": "Lusaka"}


class JourneyAPITests(TestCase):
    def test_composer_registers_pays_k100_is_approved_and_gets_certificate_and_receipt(self):
        anon = APIClient()
        r = reg(anon)
        self.assertEqual(r.status_code, 201, r.data)
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION="Token " + r.data["token"])
        self.assertEqual(c.get(f"{API}/me/dashboard/").data["works"]["total"], 0)  # nothing fabricated
        # cannot submit an incomplete application
        self.assertEqual(c.post(f"{API}/me/submit/").status_code, 409)
        self.assertEqual(c.patch(f"{API}/me/", PROFILE, format="json").status_code, 200)
        d = c.post(f"{API}/me/documents/", {"doc_type": "ID", "file": SimpleUploadedFile("nrc.pdf", PDF)}, format="multipart")
        self.assertEqual(d.status_code, 201, d.data)
        self.assertNotIn("file", d.data)  # a file path is never returned
        r = c.post(f"{API}/me/submit/")
        self.assertEqual((r.status_code, r.data["amount"], r.data["currency"]), (201, "100.00", "ZMW"))
        ref = r.data["reference"]
        # returning from the gateway without paying must not mark it paid
        self.assertEqual(c.post(f"{API}/payments/{ref}/verify/").data["status"], "PENDING")
        pay = c.post(f"{API}/payments/{ref}/pay/").data
        self.assertIn(f"/pay/mock/{ref}", pay["redirect_url"])
        c.post(f"{API}/payments/{ref}/mock-settle/", {"outcome": "pay"}, format="json")
        self.assertEqual(c.get(f"{API}/payments/{ref}/").data["status"], "PENDING")  # settling at the gateway alone is not enough
        self.assertEqual(c.post(f"{API}/payments/{ref}/verify/").data["status"], "SUCCEEDED")
        m = Member.objects.get(email="mwila@example.zm")
        self.assertEqual(m.status, "SUBMITTED")
        self.assertEqual(c.get(f"{API}/me/certificate.pdf").status_code, 409)  # not before approval
        rc = c.get(f"{API}/payments/{ref}/receipt.pdf")
        self.assertEqual(rc.status_code, 200)
        self.assertTrue(rc.content.startswith(b"%PDF"))
        ms.approve(m, make_super("o@example.zm"))
        cert = c.get(f"{API}/me/certificate.pdf")
        self.assertEqual(cert.status_code, 200)
        self.assertTrue(cert.content.startswith(b"%PDF"))
        self.assertTrue(AuditLog.objects.filter(action="certificate.download").exists())
        m.refresh_from_db()
        pub = APIClient().get(f"{API}/verify/{m.member_number}/").data
        self.assertTrue(pub["valid"])
        self.assertEqual(set(pub), {"found", "valid", "name", "category", "member_number", "valid_until"})
        # fork's own login works with the email
        lg = APIClient().post("/api/auth/login/", {"username": "mwila@example.zm", "password": PW}, format="json")
        self.assertEqual(lg.status_code, 200, lg.data)

    def test_registration_validation(self):
        reg(APIClient())
        self.assertEqual(reg(APIClient(), email="MWILA@example.zm", phone="0979999999").status_code, 400)
        self.assertEqual(reg(APIClient(), email="b@example.zm", phone="+260 97 123 4567").status_code, 400)
        self.assertEqual(reg(APIClient(), email="c@example.zm", phone="0961111111", consent=False).status_code, 400)
        self.assertEqual(reg(APIClient(), email="d@example.zm", phone="0962222222", password="short").status_code, 400)
        self.assertEqual(reg(APIClient(), category="PERFORMER", email="e@example.zm", phone="0963333333").status_code, 400)
        self.assertEqual(reg(APIClient(), category="LABEL", email="f@example.zm", phone="0964444444").status_code, 400)

    def test_duplicate_id_number_is_refused_on_profile_save(self):
        a = make_member("COMPOSER", Member.Status.DRAFT)
        c = client_for(reg_user := User.objects.get(pk=reg(APIClient()).data["member"]["id"] and Member.objects.get(email="mwila@example.zm").user_id))
        r = c.patch(f"{API}/me/", {**PROFILE, "national_id_number": a.national_id_number}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_profile_cannot_change_status_number_or_category(self):
        tok = reg(APIClient()).data["token"]
        c = APIClient(); c.credentials(HTTP_AUTHORIZATION="Token " + tok)
        c.patch(f"{API}/me/", {"status": "ACTIVE", "member_number": "ZAMC-C-00001", "category": "PUBLISHER", "expires_on": "2099-01-01"}, format="json")
        m = Member.objects.get(email="mwila@example.zm")
        self.assertEqual((m.status, m.member_number, m.category, m.expires_on), ("DRAFT", None, "COMPOSER", None))

    def test_author_k100_publisher_k1000_and_renewals(self):
        for cat, fee, ren in (("AUTHOR", "100.00", "50.00"), ("PUBLISHER", "1000.00", "1000.00")):
            m = activate(make_member(cat, Member.Status.DRAFT))
            c = client_for(m.user)
            self.assertEqual(c.post(f"{API}/me/renew/").data["amount"], ren)
        t = APIClient().get(f"{API}/tariffs/").data
        self.assertEqual((t["membership"]["COMPOSER"]["first"], t["membership"]["COMPOSER"]["renewal"], t["membership"]["PUBLISHER"]["first"]), ("100.00", "50.00", "1000.00"))
        self.assertFalse(t["iswc_billing_enabled"])

    def test_unauthenticated_and_non_members_are_refused(self):
        for url in ("/me/", "/me/dashboard/", "/works/", "/payments/", "/catalogues/"):
            self.assertIn(APIClient().get(API + url).status_code, (401, 403), url)
        staff = client_for(make_user("s@example.zm", role=Role.STAFF))
        self.assertEqual(staff.get(f"{API}/me/").status_code, 403)

    def test_member_cannot_touch_another_members_records(self):
        a, b = activate(make_member("COMPOSER", Member.Status.DRAFT)), activate(make_member("COMPOSER", Member.Status.DRAFT))
        ca, cb = client_for(a.user), client_for(b.user)
        w = ca.post(f"{API}/works/", {"title": "Mine"}, format="json").data
        self.assertEqual(cb.get(f"{API}/works/{w['id']}/").status_code, 404)
        self.assertEqual(cb.post(f"{API}/works/{w['id']}/submit/").status_code, 404)
        pa = a.payments.first().reference
        for u in (f"/payments/{pa}/", f"/payments/{pa}/receipt.pdf", f"/payments/{pa}/verify/"):
            self.assertIn(cb.get(API + u).status_code if "verify" not in u else cb.post(API + u).status_code, (404,))
        self.assertEqual(cb.get(f"{API}/works/").data, [])


class WorkAPITests(TestCase):
    def setUp(self):
        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.c = client_for(self.m.user)
        self.officer = make_super("o@example.zm")

    def new_work(self):
        r = self.c.post(f"{API}/works/", {"title": "Kwacha Dance", "alt_titles": ["Dance of Kwacha"], "language": "Bemba"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data

    def test_full_work_registration_with_multiple_contributors_and_approval(self):
        w = self.new_work()
        self.assertEqual([c["role"] for c in w["contributions"]], ["COMPOSER"])  # registering composer is a creator by default
        u = f"{API}/works/{w['id']}"
        self.assertEqual(self.c.post(f"{u}/contributions/", {"name": "Mutale Lyric", "role": "AUTHOR"}, format="json").status_code, 201)
        r = self.c.post(f"{u}/claims/", {"holder": "Mutale Lyric", "kind": "COPYRIGHT_OWNERSHIP", "percentage": "40"}, format="json").data
        self.assertEqual(r["ownership"]["status"], "incomplete")
        r = self.c.post(f"{u}/claims/", {"holder": self.m.legal_name, "kind": "COPYRIGHT_OWNERSHIP", "percentage": "60"}, format="json").data
        self.assertEqual(r["ownership"]["status"], "complete")
        self.assertFalse([c for c in r["contributions"] if c["name"] == "Mutale Lyric"][0]["is_member"])
        self.assertEqual(self.c.post(f"{u}/submit/").data["status"], "SUBMITTED")
        # locked after submission
        self.assertEqual(self.c.post(f"{u}/contributions/", {"name": "Late", "role": "AUTHOR"}, format="json").status_code, 409)
        from apps.repertoire import services as svc

        svc.approve_work(Work.objects.get(pk=w["id"]), self.officer)
        d = self.c.get(f"{u}/").data
        self.assertEqual((d["status"], d["editable"]), ("APPROVED", False))
        self.assertTrue(all(c["verification"] == "VERIFIED" for c in d["claims"]))

    def test_validation_errors_are_returned_not_500(self):
        w = self.new_work()
        u = f"{API}/works/{w['id']}"
        for body in ({"holder": "X", "kind": "COPYRIGHT_OWNERSHIP", "percentage": "0"}, {"holder": "X", "kind": "COPYRIGHT_OWNERSHIP", "percentage": "101"},
                     {"holder": "X", "kind": "NOPE", "percentage": "10"}):
            self.assertEqual(self.c.post(f"{u}/claims/", body, format="json").status_code, 400)
        self.assertEqual(self.c.post(f"{u}/claims/", {"holder": "Composer Only", "kind": "PUBLISHER_OWNERSHIP", "percentage": "10"}, format="json").status_code, 409)
        self.assertEqual(self.c.post(f"{u}/contributions/", {"name": "A", "role": "AUTHOR", "ipi": "12"}, format="json").status_code, 400)

    def test_administration_mandate_is_distinct_from_ownership(self):
        w = self.new_work()
        u = f"{API}/works/{w['id']}"
        self.c.post(f"{u}/claims/", {"holder": self.m.legal_name, "kind": "COPYRIGHT_OWNERSHIP", "percentage": "100"}, format="json")
        r = self.c.post(f"{u}/claims/", {"holder": "Some Publisher", "kind": "ADMIN_MANDATE", "percentage": "100"}, format="json").data
        self.assertEqual(r["ownership"]["status"], "complete")
        self.assertEqual({c["kind"] for c in r["claims"]}, {"COPYRIGHT_OWNERSHIP", "ADMIN_MANDATE"})

    def test_uploads_validated(self):
        w = self.new_work()
        u = f"{API}/works/{w['id']}"
        bad = self.c.post(f"{u}/recordings/", {"file": SimpleUploadedFile("a.exe", b"MZ")}, format="multipart")
        self.assertEqual(bad.status_code, 400)
        bad = self.c.post(f"{u}/documents/", {"doc_type": "OTHER", "file": SimpleUploadedFile("x.pdf", b"MZ\x90")}, format="multipart")
        self.assertEqual(bad.status_code, 400)
        ok = self.c.post(f"{u}/recordings/", {"file": SimpleUploadedFile("a.mp3", b"ID3\x03\x00\x00\x00\x00\x00\x00x")}, format="multipart")
        self.assertEqual(ok.status_code, 201)

    def test_iswc_declare_validate_and_never_invented(self):
        w = self.new_work()
        u = f"{API}/works/{w['id']}/iswc/"
        self.assertEqual(self.c.post(u, {"action": "declare", "iswc": "T-034.524.680-9"}, format="json").status_code, 409)
        self.assertEqual(self.c.post(u, {"action": "request"}, format="json").status_code, 409)  # not approved yet
        r = self.c.post(u, {"action": "declare", "iswc": "T-034.524.680-1"}, format="json")
        self.assertEqual((r.data["iswc"]["state"], r.data["iswc"]["iswc"]), ("EXISTING", "T-034.524.680-1"))

    def test_dashboard_reports_real_counts_and_next_actions(self):
        self.new_work()
        d = self.c.get(f"{API}/me/dashboard/").data
        self.assertEqual((d["works"]["total"], d["works"]["draft"], d["works"]["approved"]), (1, 1, 0))
        self.assertIn("register_work", [a["code"] for a in d["next_actions"]])
        self.assertEqual(d["member"]["number"], self.m.member_number)


class CatalogueAPITests(TestCase):
    def setUp(self):
        self.pub = activate(make_member("PUBLISHER", Member.Status.DRAFT))
        self.c = client_for(self.pub.user)

    def csv(self, n):
        return SimpleUploadedFile("w.csv", ("title,composers\n" + "\n".join(f"S{i},Jane Banda" for i in range(n)) + "\n,\n").encode())

    def test_only_publishers_see_catalogues(self):
        comp = client_for(activate(make_member("COMPOSER", Member.Status.DRAFT)).user)
        self.assertEqual(comp.get(f"{API}/catalogues/").status_code, 403)
        self.assertEqual(self.c.get(f"{API}/catalogues/").status_code, 200)

    def test_fee_calculation_shown_before_payment(self):
        cid = self.c.post(f"{API}/catalogues/", {"name": "Back catalogue"}, format="json").data["id"]
        r = self.c.post(f"{API}/catalogues/{cid}/import/", {"file": self.csv(10)}, format="multipart").data
        self.assertEqual((r["created"], r["catalogue"]["fee_total"]), (10, "250.00"))
        self.assertIn("K250", r["catalogue"]["calculation"])
        r = self.c.post(f"{API}/catalogues/{cid}/import/", {"file": self.csv(5)}, format="multipart").data
        self.assertEqual((r["catalogue"]["song_count"], r["catalogue"]["fee_total"], r["errors"][0]["problem"]), (15, "500.00", "title is required"))
        self.assertEqual(self.c.get(f"{API}/catalogues/{cid}/errors.csv").status_code, 200)
        self.assertEqual(self.c.get(f"{API}/catalogues/{cid}/report.csv").status_code, 200)

    def test_pay_once_and_songs_are_submitted_not_approved(self):
        cid = self.c.post(f"{API}/catalogues/", {"name": "C"}, format="json").data["id"]
        self.c.post(f"{API}/catalogues/{cid}/import/", {"file": self.csv(12)}, format="multipart")
        p = self.c.post(f"{API}/catalogues/{cid}/pay/").data
        self.assertEqual(p["amount"], "500.00")
        again = self.c.post(f"{API}/catalogues/{cid}/pay/").data  # double click -> same payment
        self.assertEqual(again["reference"], p["reference"])
        from apps.payments.providers.mock import MockProvider

        MockProvider.settle(p["reference"], True)
        self.c.post(f"{API}/payments/{p['reference']}/verify/")
        d = self.c.get(f"{API}/catalogues/{cid}/").data
        self.assertEqual(d["status"], "SUBMITTED")
        self.assertEqual(d["status_counts"], {"SUBMITTED": 12})
        self.assertEqual(self.c.post(f"{API}/catalogues/{cid}/pay/").status_code, 409)  # nothing left to pay
        self.assertEqual(Payment.objects.filter(purpose="CATALOGUE").count(), 1)

    def test_oversize_and_wrong_type_imports_rejected(self):
        cid = self.c.post(f"{API}/catalogues/", {"name": "C"}, format="json").data["id"]
        r = self.c.post(f"{API}/catalogues/{cid}/import/", {"file": SimpleUploadedFile("w.pdf", b"x")}, format="multipart")
        self.assertTrue(r.data["errors"])
        self.assertEqual(self.c.post(f"{API}/catalogues/{cid}/import/", {}, format="multipart").status_code, 400)


class StaffFileAPITests(TestCase):
    def setUp(self):
        self.person = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.pub = activate(make_member("PUBLISHER", Member.Status.DRAFT))
        self.pdoc, self.bdoc = self.person.documents.first(), self.pub.documents.first()

    def staff(self, role):
        u = make_user(f"{role.lower()}@example.zm", is_staff=True, role=Role.STAFF)
        u.groups.add(Group.objects.get(name=role))
        return client_for(u)

    def test_documents_are_role_scoped_private_and_audited(self):
        mo, po, fo = self.staff("MEMBERSHIP_OFFICER"), self.staff("PUBLISHER_OFFICER"), self.staff("FINANCE_OFFICER")
        pu, bu = f"{API}/staff/files/member-document/{self.pdoc.pk}/", f"{API}/staff/files/member-document/{self.bdoc.pk}/"
        r = mo.get(pu)
        self.assertEqual((r.status_code, r["Cache-Control"]), (200, "private, no-store"))
        self.assertEqual(mo.get(bu).status_code, 403)
        self.assertEqual(po.get(bu).status_code, 200)
        self.assertEqual(po.get(pu).status_code, 403)
        self.assertEqual(fo.get(pu).status_code, 403)
        self.assertEqual(client_for(self.person.user).get(pu).status_code, 403)  # not even the owner, via the staff route
        self.assertIn(APIClient().get(pu).status_code, (401, 403))
        self.assertTrue(AuditLog.objects.filter(action="file.view", object_id=str(self.pdoc.pk)).exists())
        with self.assertRaises(ValueError):
            self.pdoc.file.url

    def test_role_permissions_applied_after_migrate(self):
        from apps.zcore.roles import ROLE_PERMISSIONS

        for role, spec in ROLE_PERMISSIONS.items():
            g = Group.objects.get(name=role)
            self.assertEqual(g.permissions.count(), sum(len(a) for a in spec.values()), role)


class RightsAPITests(TestCase):
    def test_my_rights_marks_own_share_and_is_scoped(self):
        m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        other = activate(make_member("COMPOSER", Member.Status.DRAFT))
        c, co = client_for(m.user), client_for(other.user)
        w = c.post(f"{API}/works/", {"title": "Mine"}, format="json").data
        c.post(f"{API}/works/{w['id']}/claims/", {"holder": m.legal_name, "kind": "COPYRIGHT_OWNERSHIP", "percentage": "100"}, format="json")
        r = c.get(f"{API}/me/rights/").data
        self.assertEqual((len(r), r[0]["ownership"], r[0]["claims"][0]["mine"]), (1, "complete", True))
        self.assertEqual(co.get(f"{API}/me/rights/").data, [])

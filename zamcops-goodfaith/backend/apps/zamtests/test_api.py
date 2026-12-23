from django.contrib.auth.models import Group
from django.core.cache import cache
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

from .helpers import PDF, activate, make_member, make_super, make_user, submit_and_pay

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
        c.post(f"{API}/me/documents/", {"doc_type": "ID_BACK", "file": SimpleUploadedFile("nrc.pdf", PDF)}, format="multipart")
        self.assertEqual(d.status_code, 201, d.data)
        self.assertNotIn("file", d.data)  # a file path is never returned
        r = c.post(f"{API}/me/submit/")
        self.assertEqual((r.status_code, r.data["amount"], r.data["currency"]), (201, "105.00", "ZMW"))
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
        m.refresh_from_db()
        # approved application, but no approved work yet: not a member
        self.assertEqual(c.get(f"{API}/me/certificate.pdf").status_code, 409)
        self.assertFalse(APIClient().get(f"{API}/verify/{m.member_number}/").data["valid"])
        ms.confirm_membership(m)  # what approving the first work does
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
        for cat, fee, ren in (("AUTHOR", "105.00", "50.00"), ("PUBLISHER", "1050.00", "1040.00")):
            m = activate(make_member(cat, Member.Status.DRAFT))
            c = client_for(m.user)
            self.assertEqual(c.post(f"{API}/me/renew/").data["amount"], ren)
        t = APIClient().get(f"{API}/tariffs/").data
        self.assertEqual((t["membership"]["COMPOSER"]["first"], t["membership"]["COMPOSER"]["renewal"], t["membership"]["PUBLISHER"]["first"]), ("105.00", "50.00", "1050.00"))
        self.assertEqual((t["existing_member_fee"], t["registration_window_months"], t["fees_refundable"]), ("55.00", 3, False))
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
        self.assertEqual(submit_and_pay(self.c, u).status_code, 409)  # studio receipt is required
        self.c.post(f"{u}/documents/", {"doc_type": "STUDIO_RECEIPT", "file": SimpleUploadedFile("r.pdf", PDF)}, format="multipart")
        for side in ("front", "back"):
            self.c.post(f"{u}/artwork/", {"file": SimpleUploadedFile("c.png", png()), "side": side}, format="multipart")
        self.assertEqual(submit_and_pay(self.c, u).data["status"], "SUBMITTED")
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
        self.assertEqual((r["created"], r["catalogue"]["fee_total"]), (10, "254.00"))
        self.assertIn("K254", r["catalogue"]["calculation"])
        r = self.c.post(f"{API}/catalogues/{cid}/import/", {"file": self.csv(5)}, format="multipart").data
        self.assertEqual((r["catalogue"]["song_count"], r["catalogue"]["fee_total"], r["errors"][0]["problem"]), (15, "508.00", "title is required"))
        self.assertEqual(self.c.get(f"{API}/catalogues/{cid}/errors.csv").status_code, 200)
        self.assertEqual(self.c.get(f"{API}/catalogues/{cid}/report.csv").status_code, 200)

    def test_pay_once_and_songs_are_submitted_not_approved(self):
        cid = self.c.post(f"{API}/catalogues/", {"name": "C"}, format="json").data["id"]
        self.c.post(f"{API}/catalogues/{cid}/import/", {"file": self.csv(12)}, format="multipart")
        p = self.c.post(f"{API}/catalogues/{cid}/pay/", {"declared": True}, format="json").data
        self.assertEqual(p["amount"], "508.00")
        again = self.c.post(f"{API}/catalogues/{cid}/pay/", {"declared": True}, format="json").data  # double click -> same payment
        self.assertEqual(again["reference"], p["reference"])
        from apps.payments.providers.mock import MockProvider

        MockProvider.settle(p["reference"], True)
        self.c.post(f"{API}/payments/{p['reference']}/verify/")
        d = self.c.get(f"{API}/catalogues/{cid}/").data
        self.assertEqual(d["status"], "SUBMITTED")
        self.assertEqual(d["status_counts"], {"SUBMITTED": 12})
        self.assertEqual(self.c.post(f"{API}/catalogues/{cid}/pay/", {"declared": True}, format="json").status_code, 409)  # nothing left to pay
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



def png(w=900, h=600):
    from io import BytesIO

    from PIL import Image

    b = BytesIO()
    Image.new("RGB", (w, h), (170, 80, 30)).save(b, "PNG")
    return b.getvalue()


class CoWriterTests(TestCase):
    def setUp(self):
        # the NRC lookup limit is counted per user id in the shared cache; user ids repeat across tests
        cache.clear()
        self.me = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.mumba = activate(make_member("AUTHOR", Member.Status.DRAFT))
        self.mumba.legal_name, self.mumba.national_id_type, self.mumba.national_id_number = "Mumba Chanda", "NRC", "445566/10/1"
        self.mumba.save()
        self.c, self.cm = client_for(self.me.user), client_for(self.mumba.user)
        self.w = self.c.post(f"{API}/works/", {"title": "Featuring Mumba"}, format="json").data
        self.u = f"{API}/works/{self.w['id']}"

    def test_search_by_name_and_by_nrc_finds_members_only(self):
        r = self.c.get(f"{API}/members/search/", {"q": "mumba chan"}).data
        self.assertEqual([x["name"] for x in r["results"]], ["Mumba Chanda"])
        self.assertEqual(set(r["results"][0]), {"party_id", "name", "stage_name", "category", "category_label", "member_number"})  # no NRC/phone/email
        r = self.c.get(f"{API}/members/search/", {"q": "445566/10/1"}).data
        self.assertEqual((r["kind"], len(r["results"])), ("nrc", 1))
        self.assertEqual(self.c.get(f"{API}/members/search/", {"q": "999999/10/1"}).data["results"], [])  # a miss reveals nothing
        self.assertEqual(self.c.get(f"{API}/members/search/", {"q": "mw"}).data["results"], [])  # too short
        self.assertNotIn(self.me.legal_name, [x["name"] for x in self.c.get(f"{API}/members/search/", {"q": self.me.legal_name}).data["results"]])  # not yourself
        self.assertTrue(AuditLog.objects.filter(action="member.nrc_lookup").exists())

    def test_non_active_members_are_not_searchable(self):
        self.mumba.status = "SUSPENDED"
        self.mumba.save()
        self.assertEqual(self.c.get(f"{API}/members/search/", {"q": "Mumba Chanda"}).data["results"], [])
        self.assertEqual(self.c.get(f"{API}/members/search/", {"q": "445566/10/1"}).data["results"], [])

    def test_nrc_lookup_is_rate_limited(self):
        from django.core.cache import cache

        cache.clear()
        codes = [self.c.get(f"{API}/members/search/", {"q": f"{100000 + i}/10/1"}).status_code for i in range(17)]
        self.assertEqual(codes.count(429), 2)

    def test_credit_a_member_with_share_then_they_confirm_without_any_letter_or_nrc(self):
        mine = svc_party(self.me)
        r = self.c.post(f"{self.u}/collaborators/", {"party_id": mine, "role": "COMPOSER", "percentage": 60}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        pid = self.c.get(f"{API}/members/search/", {"q": "445566/10/1"}).data["results"][0]["party_id"]
        r = self.c.post(f"{self.u}/collaborators/", {"party_id": pid, "role": "AUTHOR", "percentage": 40}, format="json")
        self.assertIsNone(r.data["advice"])
        d = r.data
        self.assertEqual(d["ownership"]["status"], "complete")
        self.assertEqual({x["name"]: x["share"] for x in d["contributions"]}, {self.me.legal_name: "60.00", "Mumba Chanda": "40.00"})
        self.assertTrue(next(x for x in d["contributions"] if x["name"] == "Mumba Chanda")["is_member"])
        # Mumba sees nothing until the work is submitted
        self.assertEqual(self.cm.get(f"{API}/me/collaborations/").data, [])
        self.c.post(f"{self.u}/documents/", {"doc_type": "STUDIO_RECEIPT", "file": SimpleUploadedFile("r.pdf", PDF)}, format="multipart")
        for side in ("front", "back"):
            self.c.post(f"{self.u}/artwork/", {"file": SimpleUploadedFile("c.png", png()), "side": side}, format="multipart")
        self.assertEqual(submit_and_pay(self.c, self.u).status_code, 200)
        self.assertTrue(self.mumba.user.zam_notifications.filter(title="You were listed on a work").exists())
        req = self.cm.get(f"{API}/me/collaborations/").data
        self.assertEqual((len(req), req[0]["share"], req[0]["needs_match"], req[0]["confirmation"]), (1, "40.00", False, "PENDING"))
        self.assertEqual(self.cm.get(f"{API}/me/dashboard/").data["credit_requests"], 1)
        self.assertEqual(self.cm.post(f"{API}/me/collaborations/{req[0]['id']}/respond/", {"action": "confirm"}, format="json").status_code, 200)
        self.assertEqual(self.cm.get(f"{API}/me/collaborations/").data[0]["confirmation"], "CONFIRMED")
        self.assertEqual(self.cm.get(f"{API}/me/dashboard/").data["credit_requests"], 0)
        # the submitter sees the confirmation
        self.assertEqual(next(x for x in self.c.get(f"{self.u}/").data["contributions"] if x["name"] == "Mumba Chanda")["confirmation"], "CONFIRMED")

    def test_dispute_flags_the_claim_and_blocks_approval(self):
        from apps.repertoire import services as svc

        mine, pid = svc_party(self.me), svc_party(self.mumba)
        self.c.post(f"{self.u}/collaborators/", {"party_id": mine, "role": "COMPOSER", "percentage": 50}, format="json")
        self.c.post(f"{self.u}/collaborators/", {"party_id": pid, "role": "AUTHOR", "percentage": 50}, format="json")
        self.c.post(f"{self.u}/documents/", {"doc_type": "STUDIO_RECEIPT", "file": SimpleUploadedFile("r.pdf", PDF)}, format="multipart")
        for side in ("front", "back"):
            self.c.post(f"{self.u}/artwork/", {"file": SimpleUploadedFile("c.png", png()), "side": side}, format="multipart")
        submit_and_pay(self.c, self.u)
        cid = self.cm.get(f"{API}/me/collaborations/").data[0]["id"]
        self.assertEqual(self.cm.post(f"{API}/me/collaborations/{cid}/respond/", {"action": "dispute"}, format="json").status_code, 409)  # needs a reason
        self.assertEqual(self.cm.post(f"{API}/me/collaborations/{cid}/respond/", {"action": "dispute", "note": "I wrote none of this"}, format="json").status_code, 200)
        with self.assertRaises(svc.RepertoireError):
            svc.approve_work(Work.objects.get(pk=self.w["id"]), make_super("o@example.zm"))

    def test_only_the_named_person_can_respond(self):
        mine = svc_party(self.me)
        other = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.c.post(f"{self.u}/collaborators/", {"party_id": svc_party(self.mumba), "role": "AUTHOR", "percentage": 100}, format="json")
        self.c.post(f"{self.u}/documents/", {"doc_type": "STUDIO_RECEIPT", "file": SimpleUploadedFile("r.pdf", PDF)}, format="multipart")
        for side in ("front", "back"):
            self.c.post(f"{self.u}/artwork/", {"file": SimpleUploadedFile("c.png", png()), "side": side}, format="multipart")
        submit_and_pay(self.c, self.u)
        cid = self.cm.get(f"{API}/me/collaborations/").data[0]["id"]
        self.assertEqual(client_for(other.user).post(f"{API}/me/collaborations/{cid}/respond/", {"action": "confirm"}, format="json").status_code, 409)
        self.assertEqual(mine and self.c.post(f"{API}/me/collaborations/{cid}/respond/", {"action": "confirm"}, format="json").status_code, 409)  # not even the submitter

    def test_non_member_cowriter_gets_invite_advice_and_can_claim_after_registering(self):
        r = self.c.post(f"{self.u}/collaborators/", {"name": "Bwalya Kasonde", "role": "AUTHOR", "percentage": 30}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertIn("Register as a member", r.data["advice"]["message"])
        self.assertIn("wa.me", r.data["advice"]["whatsapp"])
        self.assertFalse(next(x for x in r.data["contributions"] if x["name"] == "Bwalya Kasonde")["is_member"])
        self.c.post(f"{self.u}/collaborators/", {"party_id": svc_party(self.me), "role": "COMPOSER", "percentage": 70}, format="json")
        self.c.post(f"{self.u}/documents/", {"doc_type": "STUDIO_RECEIPT", "file": SimpleUploadedFile("r.pdf", PDF)}, format="multipart")
        for side in ("front", "back"):
            self.c.post(f"{self.u}/artwork/", {"file": SimpleUploadedFile("c.png", png()), "side": side}, format="multipart")
        submit_and_pay(self.c, self.u)
        # Bwalya registers later with the same name and is approved
        b = make_member("AUTHOR", Member.Status.DRAFT)
        b.legal_name = "Kasonde Bwalya"  # word order differs on purpose
        b.save()
        activate(b)
        cb = client_for(b.user)
        req = cb.get(f"{API}/me/collaborations/").data
        self.assertEqual((len(req), req[0]["needs_match"], req[0]["share"]), (1, True, "30.00"))
        self.assertEqual(cb.post(f"{API}/me/collaborations/{req[0]['id']}/respond/", {"action": "confirm"}, format="json").status_code, 200)
        after = cb.get(f"{API}/me/collaborations/").data[0]
        self.assertEqual((after["needs_match"], after["confirmation"], after["share"]), (False, "CONFIRMED", "30.00"))  # credit moved onto their own record
        rights = cb.get(f"{API}/me/rights/").data
        self.assertEqual(rights, [])  # rights list is for their own submitted works

    def test_cannot_credit_a_suspended_member_or_bad_input(self):
        self.mumba.status = "SUSPENDED"
        self.mumba.save()
        self.assertEqual(self.c.post(f"{self.u}/collaborators/", {"party_id": svc_party(self.mumba), "role": "AUTHOR", "percentage": 10}, format="json").status_code, 400)
        for body in ({"name": "Ab", "role": "AUTHOR", "percentage": 10}, {"name": "Valid Name", "role": "NOPE", "percentage": 10},
                     {"name": "Valid Name", "role": "AUTHOR", "percentage": 0}, {"name": "Valid Name", "role": "AUTHOR", "percentage": "x"}, {"name": "Valid Name", "role": "AUTHOR", "percentage": 101}):
            self.assertEqual(self.c.post(f"{self.u}/collaborators/", body, format="json").status_code, 400, body)

    def test_re_adding_the_same_person_replaces_not_duplicates(self):
        for pct in (30, 55):
            self.c.post(f"{self.u}/collaborators/", {"name": "Bwalya Kasonde", "role": "AUTHOR", "percentage": pct}, format="json")
        d = self.c.get(f"{self.u}/").data
        self.assertEqual([x["share"] for x in d["contributions"] if x["name"] == "Bwalya Kasonde"], ["55.00"])

    def test_remove_collaborator_also_removes_their_share(self):
        d = self.c.post(f"{self.u}/collaborators/", {"name": "Bwalya Kasonde", "role": "AUTHOR", "percentage": 30}, format="json").data
        cid = next(x["id"] for x in d["contributions"] if x["name"] == "Bwalya Kasonde")
        d = self.c.delete(f"{self.u}/collaborators/{cid}/").data
        self.assertNotIn("Bwalya Kasonde", [x["name"] for x in d["contributions"]])
        self.assertEqual(d["claims"], [])


class ArtworkTests(TestCase):
    def setUp(self):
        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.c = client_for(self.m.user)
        self.w = self.c.post(f"{API}/works/", {"title": "Cover"}, format="json").data
        self.u = f"{API}/works/{self.w['id']}/artwork/"

    def test_upload_makes_a_480px_jpeg_thumbnail_and_is_private(self):
        from io import BytesIO

        from PIL import Image

        r = self.c.post(self.u, {"file": SimpleUploadedFile("cover.png", png())}, format="multipart")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(r.data["has_artwork"])
        g = self.c.get(self.u)
        self.assertEqual((g.status_code, g["Content-Type"]), (200, "image/jpeg"))
        self.assertEqual(Image.open(BytesIO(b"".join(g.streaming_content))).size, (480, 480))
        other = client_for(activate(make_member("COMPOSER", Member.Status.DRAFT)).user)
        self.assertEqual(other.get(self.u).status_code, 404)
        self.assertIn(APIClient().get(self.u).status_code, (401, 403))

    def test_rejects_fake_or_unreadable_images(self):
        self.assertEqual(self.c.post(self.u, {"file": SimpleUploadedFile("x.png", b"not an image at all")}, format="multipart").status_code, 400)
        self.assertEqual(self.c.post(self.u, {"file": SimpleUploadedFile("x.exe", b"MZ")}, format="multipart").status_code, 400)
        self.assertEqual(self.c.post(self.u, {}, format="multipart").status_code, 400)

    def test_remove_artwork(self):
        self.c.post(self.u, {"file": SimpleUploadedFile("cover.png", png())}, format="multipart")
        self.assertFalse(self.c.delete(self.u).data["has_artwork"])
        self.assertEqual(self.c.get(self.u).status_code, 404)


def svc_party(member):
    from apps.repertoire import services as svc

    return svc.party_for_member(member).id


class CoverAndBehalfTests(TestCase):
    def setUp(self):
        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.c = client_for(self.m.user)
        self.w = self.c.post(f"{API}/works/", {"title": "Cover Rules"}, format="json").data
        self.u = f"{API}/works/{self.w['id']}"
        self.c.post(f"{self.u}/documents/", {"doc_type": "STUDIO_RECEIPT", "file": SimpleUploadedFile("r.pdf", PDF)}, format="multipart")

    def up(self, side):
        return self.c.post(f"{self.u}/artwork/", {"file": SimpleUploadedFile("c.png", png()), "side": side}, format="multipart")

    def test_front_and_back_cover_are_both_required_to_submit(self):
        self.assertEqual(submit_and_pay(self.c, self.u).status_code, 409)
        self.up("front")
        r = submit_and_pay(self.c, self.u)
        self.assertEqual((r.status_code, "front and back" in r.data["detail"]), (409, True))
        d = self.up("back").data
        self.assertEqual((d["has_artwork"], d["has_artwork_back"]), (True, True))
        r = submit_and_pay(self.c, self.u)  # covers and receipt are in, but no shares declared yet
        self.assertEqual((r.status_code, "100%" in r.data["detail"]), (409, True))
        self.c.post(f"{self.u}/claims/", {"holder": self.m.legal_name, "kind": "COPYRIGHT_OWNERSHIP", "percentage": "60"}, format="json")
        self.assertEqual(submit_and_pay(self.c, self.u).status_code, 409)  # 60% is still not enough
        self.c.post(f"{self.u}/claims/", {"holder": "Mutale Lyric", "kind": "COPYRIGHT_OWNERSHIP", "percentage": "40"}, format="json")
        self.assertEqual(submit_and_pay(self.c, self.u).status_code, 200)

    def test_back_cover_can_be_fetched_and_removed_separately(self):
        self.up("front")
        self.up("back")
        self.assertEqual(self.c.get(f"{self.u}/artwork/?side=back").status_code, 200)
        d = self.c.delete(f"{self.u}/artwork/?side=back").data
        self.assertEqual((d["has_artwork"], d["has_artwork_back"]), (True, False))
        self.assertEqual(self.c.get(f"{self.u}/artwork/?side=back").status_code, 404)


class OnBehalfOfTests(TestCase):
    def setUp(self):
        self.pub = activate(make_member("PUBLISHER", Member.Status.DRAFT))
        self.writer = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.pending = make_member("COMPOSER", Member.Status.DRAFT)
        self.c = client_for(self.pub.user)

    def test_must_be_an_active_member(self):
        from apps.repertoire.services import party_for_member

        post = lambda pid: self.c.post(f"{API}/works/", {"title": "T", "on_behalf_of_party": pid}, format="json")
        self.assertEqual(post(party_for_member(self.pending).id).status_code, 409)
        self.assertEqual(post(party_for_member(self.pub).id).status_code, 409)
        self.assertEqual(post(999999).status_code, 409)
        r = post(party_for_member(self.writer).id)
        self.assertEqual((r.status_code, r.data["on_behalf_of"]), (201, self.writer.legal_name))


class AlbumTests(TestCase):
    """Covers and the studio receipt are uploaded once per album, never per track."""

    def setUp(self):
        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.c = client_for(self.m.user)
        self.a = self.c.post(f"{API}/albums/", {"title": "Kopala Nights"}, format="json").data
        self.u = f"{API}/albums/{self.a['id']}"

    def track(self, title):
        return self.c.post(f"{self.u}/tracks/", {"title": title}, format="json")

    def provide(self):
        for side in ("front", "back"):
            self.c.post(f"{self.u}/artwork/", {"file": SimpleUploadedFile("c.png", png()), "side": side}, format="multipart")
        return self.c.post(f"{self.u}/receipt/", {"file": SimpleUploadedFile("r.pdf", PDF)}, format="multipart")

    def test_at_most_ten_tracks(self):
        for i in range(10):
            self.assertEqual(self.track(f"Track {i}").status_code, 201)
        r = self.track("One too many")
        self.assertEqual((r.status_code, "10" in r.data["detail"]), (409, True))

    def test_submit_needs_covers_receipt_and_tracks_once_for_the_whole_album(self):
        r = submit_and_pay(self.c, self.u)
        self.assertEqual(r.status_code, 409)
        self.assertIn("front cover", r.data["detail"])
        t = self.track("Opener").data["tracks"][0]
        # a track cannot be submitted on its own, and takes no cover of its own
        self.assertEqual(self.c.post(f"{API}/works/{t['id']}/submit/", {"declared": True}, format="json").status_code, 409)
        self.assertEqual(self.c.post(f"{API}/works/{t['id']}/artwork/", {"file": SimpleUploadedFile("c.png", png())}, format="multipart").status_code, 409)
        d = self.provide().data
        self.assertEqual((d["has_artwork"], d["has_artwork_back"], d["has_receipt"], d["can_submit"]), (True, True, True, False))  # shares still missing
        # the track now shows the album's covers and receipt without any upload of its own
        w = self.c.get(f"{API}/works/{t['id']}/").data
        self.assertEqual((w["has_artwork"], w["has_artwork_back"], w["studio_receipt"], w["needs_receipt"]), (True, True, True, False))
        self.assertEqual(self.c.get(f"{API}/works/{t['id']}/artwork/").status_code, 200)
        d = self.track("Closer").data
        r = submit_and_pay(self.c, self.u)
        self.assertEqual(r.status_code, 409)
        self.assertIn("shares totalling 100%", r.data["detail"])
        for x in d["tracks"]:
            self.c.post(f"{API}/works/{x['id']}/claims/", {"holder": self.m.legal_name, "kind": "COPYRIGHT_OWNERSHIP", "percentage": "100"}, format="json")
        r = submit_and_pay(self.c, self.u)
        self.assertEqual((r.status_code, r.data["status"]), (200, "SUBMITTED"))
        self.assertEqual({x["status"] for x in r.data["tracks"]}, {"SUBMITTED"})
        # locked after submit
        self.assertEqual(self.track("Late").status_code, 409)
        self.assertEqual(self.c.post(f"{self.u}/artwork/", {"file": SimpleUploadedFile("c.png", png())}, format="multipart").status_code, 409)

    def test_a_track_without_writers_blocks_the_album(self):
        from apps.repertoire.models import Contribution

        t = self.track("Instrumental").data["tracks"][0]
        Contribution.objects.filter(work_id=t["id"]).delete()
        self.provide()
        self.assertIn("writers for", submit_and_pay(self.c, self.u).data["detail"])

    def test_only_the_owner_sees_the_album(self):
        other = client_for(activate(make_member("COMPOSER", Member.Status.DRAFT)).user)
        self.assertEqual(other.get(f"{self.u}/").status_code, 404)
        self.assertEqual(other.post(f"{self.u}/tracks/", {"title": "x"}, format="json").status_code, 404)


class MockSettleTests(TestCase):
    def test_mock_settle_before_payment_started_is_a_409_not_a_crash(self):
        c = APIClient()
        r = reg(c)
        c.credentials(HTTP_AUTHORIZATION="Token " + r.data["token"])
        m = Member.objects.get(email="mwila@example.zm")
        p = Payment.objects.create(member=m, purpose="MEMBERSHIP", amount="100.00", currency="ZMW")
        res = c.post(f"{API}/payments/{p.reference}/mock-settle/", {"outcome": "pay"}, format="json")
        self.assertEqual(res.status_code, 409)
        p.refresh_from_db()
        self.assertEqual(p.status, Payment.Status.PENDING)


class PaywallTests(TestCase):
    def test_existing_member_must_pay_k55_and_is_locked_until_then(self):
        m = make_member("COMPOSER", existing_member=True, fee_paid_at=None)
        Member.objects.filter(pk=m.pk).update(fee_paid_at=None, confirmed_at=None)
        c = client_for(m.user)
        self.assertEqual(c.get(f"{API}/works/").status_code, 403)  # locked before paying
        r = c.post(f"{API}/me/activation/pay/")
        self.assertEqual((r.status_code, r.data["amount"]), (201, "55.00"))
        from .helpers import settle

        settle(Payment.objects.get(reference=r.data["reference"]))
        m.refresh_from_db()
        self.assertIsNotNone(m.fee_paid_at)
        self.assertEqual(c.get(f"{API}/works/").status_code, 200)
        self.assertEqual(c.post(f"{API}/me/activation/pay/").status_code, 409)  # not charged twice

    def test_unfinished_registration_lapses_after_three_months_and_fee_is_forfeited(self):
        from datetime import timedelta

        from django.utils import timezone

        from .helpers import settle

        m = make_member("COMPOSER", existing_member=True)
        Member.objects.filter(pk=m.pk).update(confirmed_at=None, member_number="ZAMC-C-99999")  # paid, approved, but no approved work yet
        m.refresh_from_db()
        self.assertFalse(m.is_member)
        Member.objects.filter(pk=m.pk).update(registration_deadline=timezone.localdate() - timedelta(days=1))
        self.assertEqual(ms.sweep_registration_windows(), 1)
        m.refresh_from_db()
        self.assertEqual(m.status, "LAPSED")
        c = client_for(m.user)
        r = c.post(f"{API}/me/activation/pay/")  # must pay again to restart
        self.assertEqual((r.status_code, r.data["amount"]), (201, "55.00"))
        settle(Payment.objects.get(reference=r.data["reference"]))
        m.refresh_from_db()
        self.assertEqual(m.status, "ACTIVE")
        self.assertGreater(m.registration_deadline, timezone.localdate() + timedelta(days=80))

    def test_a_confirmed_member_who_paid_is_not_lapsed(self):
        from datetime import timedelta

        from django.utils import timezone

        m = make_member("COMPOSER")  # paid and confirmed
        Member.objects.filter(pk=m.pk).update(registration_deadline=timezone.localdate() - timedelta(days=5))
        self.assertEqual(ms.sweep_registration_windows(), 0)

    def test_first_approved_work_makes_a_member(self):
        m = make_member("COMPOSER")
        Member.objects.filter(pk=m.pk).update(confirmed_at=None)
        m.refresh_from_db()
        self.assertFalse(m.is_member)
        ms.confirm_membership(m)
        m.refresh_from_db()
        self.assertTrue(m.is_member)


class LockedUntilPaidTests(TestCase):
    def test_unpaid_existing_member_can_only_see_the_fee_and_pay(self):
        m = make_member("COMPOSER", existing_member=True)
        Member.objects.filter(pk=m.pk).update(fee_paid_at=None, confirmed_at=None)
        c = client_for(m.user)
        for path in ("me/notifications/", "me/documents/", "me/representatives/", "me/photo/", "me/card.pdf", "me/certificate.pdf", "me/application.pdf",
                     "me/deed.pdf", "me/signature/", "me/rights/", "works/", "members/search/?q=abc", "me/collaborations/"):
            self.assertEqual(c.get(f"{API}/{path}").status_code, 403, path)
        self.assertEqual(c.get(f"{API}/me/").status_code, 200)
        d = c.get(f"{API}/me/dashboard/")
        self.assertEqual((d.status_code, d.data["member"]["fee_due"]), (200, "55.00"))
        self.assertEqual(c.get(f"{API}/payments/").status_code, 200)
        self.assertEqual(c.post(f"{API}/me/activation/pay/").status_code, 201)

    def test_everything_opens_after_the_fee_is_verified(self):
        from .helpers import settle

        m = make_member("COMPOSER", existing_member=True)
        Member.objects.filter(pk=m.pk).update(fee_paid_at=None, confirmed_at=None)
        c = client_for(m.user)
        r = c.post(f"{API}/me/activation/pay/")
        settle(Payment.objects.get(reference=r.data["reference"]))
        for path in ("me/notifications/", "me/documents/", "works/", "me/rights/"):
            self.assertEqual(c.get(f"{API}/{path}").status_code, 200, path)

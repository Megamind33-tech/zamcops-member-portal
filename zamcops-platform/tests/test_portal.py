import re

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from core.models import AuditLog, User
from memberships.models import Member, MemberDocument
from payments.models import Payment
from repertoire.models import Work

from .helpers import PDF, activate, make_member, settle


def reg(c, slug, name="Mwila Tembo", email="mwila@example.zm", phone="0971234567"):
    return c.post(reverse("portal:register", args=[slug]), {"legal_name": name, "email": email, "phone": phone, "password": "a-long-passw0rd!", "consent": "on"})


class JourneyTests(TestCase):
    def test_composer_end_to_end_through_the_website(self):
        c = Client()
        self.assertEqual(c.get("/").status_code, 200)
        r = reg(c, "composer")
        self.assertRedirects(r, reverse("portal:application"))
        m = Member.objects.get(email="mwila@example.zm")
        self.assertEqual((m.status, m.category), ("DRAFT", "COMPOSER"))
        self.assertIsNotNone(m.privacy_consent_at)
        # cannot submit yet
        r = c.post(reverse("portal:application"), {"_do": "submit", "legal_name": "Mwila Tembo", "phone": "0971234567", "date_of_birth": "1990-05-01",
                   "national_id_type": "NRC", "national_id_number": "123456/10/1", "physical_address": "Lusaka"}, follow=True)
        self.assertContains(r, "Incomplete")
        # upload ID, then save & pay
        c.post(reverse("portal:application"), {"_do": "doc", "doc_type": "ID", "file": SimpleUploadedFile("nrc.pdf", PDF)})
        self.assertEqual(m.documents.count(), 1)
        r = c.post(reverse("portal:application"), {"_do": "submit", "legal_name": "Mwila Tembo", "phone": "0971234567", "date_of_birth": "1990-05-01",
                   "national_id_type": "NRC", "national_id_number": "123456/10/1", "physical_address": "Lusaka"})
        pay_url = r["Location"]
        self.assertIn("/payments/pay/", pay_url)
        p = Payment.objects.get()
        self.assertEqual(p.amount, 100)
        # the pay view redirects to the (mock) gateway
        gw = c.get(pay_url)["Location"]
        # returning to the status page WITHOUT paying must not mark it paid
        c.get(reverse("payments:status", args=[p.reference]))
        p.refresh_from_db()
        self.assertEqual(p.status, "PENDING")
        # approve at the gateway, then return
        c.post(gw, {"outcome": "pay"}, follow=True)  # the browser returns to our status page
        p.refresh_from_db()
        self.assertEqual(p.status, "SUCCEEDED")
        m.refresh_from_db()
        self.assertEqual(m.status, "SUBMITTED")
        self.assertContains(c.get(reverse("portal:dashboard")), "reviewing your application")
        self.assertEqual(c.get(reverse("portal:works")).status_code, 302)  # not active yet

    def test_registration_blocks_duplicates_and_weak_passwords(self):
        reg(Client(), "composer")
        r = reg(Client(), "composer", name="Other", email="MWILA@example.zm", phone="0979999999")
        self.assertContains(r, "already exists")
        r = reg(Client(), "composer", name="Other", email="other@example.zm", phone="+260 97 123 4567")
        self.assertContains(r, "already registered")
        r = Client().post(reverse("portal:register", args=["author"]), {"legal_name": "A", "email": "a@example.zm", "phone": "0961111111", "password": "short", "consent": "on"})
        self.assertEqual(Member.objects.filter(email="a@example.zm").count(), 0)
        r = Client().post(reverse("portal:register", args=["author"]), {"legal_name": "A", "email": "a@example.zm", "phone": "0961111111", "password": "a-long-passw0rd!"})
        self.assertEqual(Member.objects.filter(email="a@example.zm").count(), 0)  # consent is mandatory

    def test_only_three_categories_exist(self):
        self.assertEqual(Client().get("/join/performer/").status_code, 404)
        self.assertEqual(Client().get("/join/label/").status_code, 404)

    def test_member_cannot_see_anothers_work_payment_or_catalogue(self):
        a = activate(make_member("COMPOSER", Member.Status.DRAFT))
        b = activate(make_member("COMPOSER", Member.Status.DRAFT))
        from repertoire import services as svc

        w = svc.create_work(a, "Private")
        c = Client()
        c.force_login(b.user)
        self.assertEqual(c.get(reverse("portal:work", args=[w.pk])).status_code, 404)
        pa = a.payments.first()
        self.assertEqual(c.get(reverse("payments:receipt", args=[pa.reference])).status_code, 404)
        self.assertEqual(c.get(reverse("payments:status", args=[pa.reference])).status_code, 404)

    def test_work_registration_flow_in_the_browser(self):
        m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        c = Client()
        c.force_login(m.user)
        r = c.post(reverse("portal:work_new"), {"title": "Kwacha Dance", "work_type": "SONG", "language": "Bemba", "lyrics": "", "existing_cwr_reference": "", "alt_titles": "Dance of Kwacha"})
        w = Work.objects.get(title="Kwacha Dance")
        url = reverse("portal:work", args=[w.pk])
        self.assertEqual(w.contributions.get().role, "COMPOSER")  # the registering composer is a creator by default
        c.post(url, {"_do": "contrib", "name": "Mutale Lyric", "role": "AUTHOR"})
        c.post(url, {"_do": "claim", "holder": "Mutale Lyric", "kind": "COPYRIGHT_OWNERSHIP", "rights_category": "PERFORMING", "percentage": "40", "territory": "WORLD"})
        r = c.get(url)
        self.assertContains(r, "Incomplete")
        c.post(url, {"_do": "claim", "holder": m.legal_name, "kind": "COPYRIGHT_OWNERSHIP", "rights_category": "PERFORMING", "percentage": "60", "territory": "WORLD"})
        self.assertContains(c.get(url), "Complete")
        c.post(url, {"_do": "submit"})
        w.refresh_from_db()
        self.assertEqual(w.status, "SUBMITTED")
        # locked once submitted
        c.post(url, {"_do": "contrib", "name": "Late Addition", "role": "AUTHOR"})
        self.assertEqual(w.contributions.count(), 2)

    def test_audio_upload_rejects_executables_disguised_as_audio(self):
        m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        from repertoire import services as svc

        w = svc.create_work(m, "T")
        c = Client()
        c.force_login(m.user)
        r = c.post(reverse("portal:work", args=[w.pk]), {"_do": "audio", "file": SimpleUploadedFile("a.exe", b"MZ")})
        self.assertEqual(w.recordings.count(), 0)
        r = c.post(reverse("portal:work", args=[w.pk]), {"_do": "doc", "doc_type": "OTHER", "file": SimpleUploadedFile("fake.pdf", b"MZ\x90 not a pdf")})
        self.assertEqual(w.documents.count(), 0)
        c.post(reverse("portal:work", args=[w.pk]), {"_do": "audio", "file": SimpleUploadedFile("a.mp3", b"ID3\x03\x00\x00\x00\x00\x00\x00data")})
        self.assertEqual(w.recordings.count(), 1)

    def test_card_and_public_verification(self):
        m = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Card Holder"))
        c = Client()
        c.force_login(m.user)
        r = c.get(reverse("portal:card"))
        self.assertContains(r, m.member_number)
        self.assertContains(r, "<svg")
        pub = Client().get(reverse("portal:verify", args=[m.member_number]))
        self.assertContains(pub, "Valid")
        self.assertNotContains(pub, m.phone)
        self.assertNotContains(pub, m.email)
        self.assertNotContains(pub, m.national_id_number)
        self.assertEqual(Client().get(reverse("portal:verify", args=["ZAMC-C-99999"])).status_code, 404)

    def test_inactive_member_has_no_card(self):
        m = make_member("COMPOSER", status=Member.Status.SUBMITTED)
        c = Client()
        c.force_login(m.user)
        self.assertEqual(c.get(reverse("portal:card")).status_code, 302)

    def test_catalogue_pages_are_publisher_only(self):
        comp = activate(make_member("COMPOSER", Member.Status.DRAFT))
        c = Client()
        c.force_login(comp.user)
        self.assertEqual(c.get(reverse("portal:catalogues")).status_code, 404)

    def test_publisher_catalogue_through_the_website(self):
        pub = activate(make_member("PUBLISHER", Member.Status.DRAFT))
        c = Client()
        c.force_login(pub.user)
        self.assertEqual(c.get(reverse("portal:catalogue_template")).status_code, 200)
        r = c.post(reverse("portal:catalogues"), {"name": "Back catalogue"})
        url = r["Location"]
        rows = "title,composers\n" + "\n".join(f"S{i},Jane Banda" for i in range(15)) + "\n,\n"
        r = c.post(url, {"_do": "import", "file": SimpleUploadedFile("w.csv", rows.encode())})
        self.assertContains(r, "1 row(s) had problems")
        self.assertContains(r, "K500")
        self.assertEqual(c.get(reverse("portal:catalogue_errors")).status_code, 200)
        r = c.post(url, {"_do": "pay"})
        self.assertIn("/payments/pay/", r["Location"])
        self.assertEqual(Payment.objects.filter(purpose="CATALOGUE").get().amount, 500)

    def test_login_logout_and_unauthenticated_redirects(self):
        for name in ("portal:dashboard", "portal:works", "portal:card", "portal:application", "portal:payments"):
            self.assertEqual(Client().get(reverse(name)).status_code, 302, name)
        m = make_member("COMPOSER")
        m.user.set_password("a-long-passw0rd!")
        m.user.save()
        c = Client()
        self.assertTrue(c.login(username=m.email, password="a-long-passw0rd!"))
        self.assertFalse(Client().login(username=m.email, password="wrong"))

    def test_passwords_are_hashed(self):
        m = make_member("COMPOSER")
        self.assertTrue(m.user.password.startswith(("pbkdf2_", "argon2", "bcrypt")))

    def test_csrf_is_enforced(self):
        m = make_member("COMPOSER")
        c = Client(enforce_csrf_checks=True)
        c.force_login(m.user)
        self.assertEqual(c.post(reverse("portal:renew")).status_code, 403)

    def test_login_is_rate_limited_on_registration(self):
        from django.core.cache import cache

        cache.clear()
        c = Client()
        for i in range(21):
            r = c.post(reverse("portal:register", args=["composer"]), {})
        self.assertEqual(r.status_code, 429)
        cache.clear()


class StaffAccessTests(TestCase):
    def setUp(self):
        self.person = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.pub = activate(make_member("PUBLISHER", Member.Status.DRAFT))
        self.pdoc = self.person.documents.first()
        self.bdoc = self.pub.documents.first()

    def staff(self, role):
        u = User.objects.create_user(email=f"{role.lower()}@example.zm", password="x" * 12, is_staff=True)
        u.groups.add(Group.objects.get(name=role))
        c = Client()
        c.force_login(u)
        return c

    def test_roles_exist(self):
        self.assertEqual(set(Group.objects.values_list("name", flat=True)), {"MEMBERSHIP_OFFICER", "REPERTOIRE_OFFICER", "FINANCE_OFFICER", "PUBLISHER_OFFICER"})

    def test_identity_documents_are_not_public_or_member_reachable(self):
        url = reverse("staff_member_document", args=[self.pdoc.pk])
        self.assertEqual(Client().get(url).status_code, 302)  # anonymous -> login
        mc = Client()
        mc.force_login(self.person.user)
        self.assertEqual(mc.get(url).status_code, 403)  # even the owner uses the member portal, not the staff route
        with self.assertRaises(ValueError):
            self.pdoc.file.url  # the private storage has no URL at all

    def test_membership_officer_sees_person_files_not_publisher_files_and_vice_versa(self):
        mo, po = self.staff("MEMBERSHIP_OFFICER"), self.staff("PUBLISHER_OFFICER")
        pu, bu = reverse("staff_member_document", args=[self.pdoc.pk]), reverse("staff_member_document", args=[self.bdoc.pk])
        r = mo.get(pu)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Cache-Control"], "private, no-store")
        self.assertEqual(mo.get(bu).status_code, 403)
        self.assertEqual(po.get(bu).status_code, 200)
        self.assertEqual(po.get(pu).status_code, 403)

    def test_finance_officer_cannot_open_documents_and_file_access_is_audited(self):
        fo = self.staff("FINANCE_OFFICER")
        self.assertEqual(fo.get(reverse("staff_member_document", args=[self.pdoc.pk])).status_code, 403)
        self.staff("MEMBERSHIP_OFFICER").get(reverse("staff_member_document", args=[self.pdoc.pk]))
        self.assertTrue(AuditLog.objects.filter(action="file.view", object_id=str(self.pdoc.pk)).exists())

    def test_admin_scoping_by_role(self):
        po = self.staff("PUBLISHER_OFFICER")
        r = po.get("/staff/memberships/member/")
        self.assertContains(r, self.pub.legal_name)
        self.assertNotContains(r, self.person.legal_name)
        mo = self.staff("MEMBERSHIP_OFFICER")
        r = mo.get("/staff/memberships/member/")
        self.assertContains(r, self.person.legal_name)
        self.assertNotContains(r, self.pub.legal_name)

    def test_finance_officer_can_see_payments_but_not_edit_works_or_members(self):
        fo = self.staff("FINANCE_OFFICER")
        self.assertEqual(fo.get("/staff/payments/payment/").status_code, 200)
        self.assertEqual(fo.get("/staff/payments/transaction/").status_code, 200)
        self.assertEqual(fo.get("/staff/repertoire/work/").status_code, 403)
        self.assertEqual(fo.get("/staff/memberships/member/").status_code, 403)

    def test_repertoire_officer_cannot_see_payments_or_change_tariffs(self):
        ro = self.staff("REPERTOIRE_OFFICER")
        self.assertEqual(ro.get("/staff/repertoire/work/").status_code, 200)
        self.assertEqual(ro.get("/staff/payments/payment/").status_code, 403)
        self.assertEqual(ro.get("/staff/memberships/tariff/").status_code, 403)

    def test_only_super_admin_manages_users_and_the_audit_log_is_read_only(self):
        mo = self.staff("MEMBERSHIP_OFFICER")
        self.assertEqual(mo.get("/staff/core/user/").status_code, 403)
        su = User.objects.create_superuser(email="su@example.zm", password="x" * 12)
        c = Client()
        c.force_login(su)
        self.assertEqual(c.get("/staff/core/user/").status_code, 200)
        self.assertEqual(c.get("/staff/core/auditlog/").status_code, 200)
        self.assertEqual(c.get("/staff/core/auditlog/add/").status_code, 403)

    def test_admin_actions_are_logged_and_approve_action_works(self):
        m = make_member("COMPOSER", Member.Status.DRAFT)
        from tests.helpers import complete_application
        from memberships import services as ms

        complete_application(m)
        settle(ms.submit_application(m))
        mo = self.staff("MEMBERSHIP_OFFICER")
        mo.post("/staff/memberships/member/", {"action": "_approve", "_selected_action": [m.pk]})
        m.refresh_from_db()
        self.assertEqual(m.status, "ACTIVE")
        self.assertTrue(AuditLog.objects.filter(action="member.approve", actor__email="membership_officer@example.zm").exists())

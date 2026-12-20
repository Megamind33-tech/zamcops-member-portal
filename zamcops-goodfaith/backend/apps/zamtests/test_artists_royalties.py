import io
import zipfile
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image

from apps.memberships.models import Category, Member
from apps.repertoire import services as svc
from apps.royalties import services as roy
from apps.royalties.models import PayoutRequest

from .helpers import activate, make_member
from .test_api import client_for
from .test_card import jpeg, png_data_url
from .test_staff_api import cl, officer


class RosterTests(TestCase):
    def setUp(self):
        self.pub = activate(make_member(Category.PUBLISHER))
        self.c = client_for(self.pub.user)

    def test_publisher_adds_a_non_member_artist_and_sees_counts(self):
        r = self.c.post("/api/zam/me/artists/", {"name": "Mercy Banda", "stage_name": "Mercy B", "phone": "0971000111", "email": "mercy@example.zm"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        a = r.json()
        self.assertEqual(a["display_name"], "Mercy B")
        self.assertFalse(a["is_member"])
        self.assertEqual(a["works"], 0)
        # duplicate is refused
        self.assertEqual(self.c.post("/api/zam/me/artists/", {"name": "mercy banda"}, format="json").status_code, 409)
        # a work registered for her shows up in her counts and detail
        w = self.c.post("/api/zam/works/", {"title": "Mercy Song", "on_behalf_of_party": a["party_id"]}, format="json")
        self.assertEqual(w.status_code, 201, w.content)
        detail = self.c.get(f"/api/zam/me/artists/{a['id']}/").json()
        self.assertEqual(detail["works"], 1)
        self.assertEqual(detail["draft"], 1)
        self.assertEqual(detail["recent_works"][0]["title"], "Mercy Song")

    def test_adding_an_existing_member_links_them_without_making_anyone_a_member(self):
        writer = activate(make_member(Category.COMPOSER, legal_name="Known Writer"))
        pid = svc.party_for_member(writer).id
        r = self.c.post("/api/zam/me/artists/", {"party_id": pid}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.json()["is_member"])
        self.assertEqual(r.json()["member_number"], writer.member_number)
        # a person who is not an active member cannot be linked by id
        lone = svc.nonmember_party("Not A Member")
        self.assertEqual(self.c.post("/api/zam/me/artists/", {"party_id": lone.id}, format="json").status_code, 409)

    def test_rosters_are_private_and_only_for_publishers(self):
        a = self.c.post("/api/zam/me/artists/", {"name": "Private Artist"}, format="json").json()
        other_pub = client_for(activate(make_member(Category.PUBLISHER)).user)
        self.assertEqual(other_pub.get(f"/api/zam/me/artists/{a['id']}/").status_code, 404)
        self.assertEqual(other_pub.get("/api/zam/me/artists/").json(), [])
        composer = client_for(activate(make_member()).user)
        self.assertEqual(composer.get("/api/zam/me/artists/").status_code, 403)
        # another publisher cannot register a work for someone on a roster that is not theirs
        w = other_pub.post("/api/zam/works/", {"title": "Sneaky", "on_behalf_of_party": a["party_id"]}, format="json")
        self.assertEqual(w.status_code, 409)

    def test_removing_keeps_the_person_and_the_works(self):
        a = self.c.post("/api/zam/me/artists/", {"name": "Short Stay"}, format="json").json()
        self.c.post("/api/zam/works/", {"title": "Keep Me", "on_behalf_of_party": a["party_id"]}, format="json")
        self.assertEqual(self.c.delete(f"/api/zam/me/artists/{a['id']}/").status_code, 204)
        self.assertEqual(self.c.get("/api/zam/me/artists/").json(), [])
        self.assertEqual(self.pub.submitted_works.count(), 1)


class RoyaltyTests(TestCase):
    def setUp(self):
        self.m = activate(make_member())
        self.c = client_for(self.m.user)
        self.fin = officer("FINANCE_OFFICER")
        self.f = cl(self.fin)

    def post(self, amount, q=4, y=None, desc="Public performance"):
        from django.utils import timezone

        return roy.post_entry(self.m, y or timezone.localdate().year, q, amount, desc, self.fin)

    def test_a_new_member_sees_zeros_and_a_zero_filled_quarter_series(self):
        d = self.c.get("/api/zam/me/royalties/").json()
        self.assertEqual((d["earned"], d["collected"], d["available"]), ("0.00", "0.00", "0.00"))
        self.assertEqual(len(d["quarters"]), 6)
        self.assertTrue(d["this_quarter"]["label"].startswith("Q"))
        self.assertFalse(d["can_request"])

    def test_posting_updates_balance_and_notifies(self):
        from django.utils import timezone

        y, q = roy.current_quarter()
        r = self.f.post("/api/zam/staff/royalties/entries/", {"member_number": self.m.member_number, "year": y, "quarter": q, "amount": "250.50", "description": "Radio"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        d = self.c.get("/api/zam/me/royalties/").json()
        self.assertEqual(d["available"], "250.50")
        self.assertEqual(d["this_quarter"]["amount"], "250.50")
        self.assertTrue(d["can_request"])
        self.assertTrue(self.m.user.zam_notifications.filter(title="Royalties received").exists())

    def test_only_finance_officers_can_post_and_validation_holds(self):
        y, q = roy.current_quarter()
        body = {"member_number": self.m.member_number, "year": y, "quarter": q, "amount": "10"}
        self.assertEqual(self.c.post("/api/zam/staff/royalties/entries/", body, format="json").status_code, 403)  # a member
        self.assertEqual(cl(officer("MEMBERSHIP_OFFICER")).post("/api/zam/staff/royalties/entries/", body, format="json").status_code, 403)
        for bad in ({**body, "quarter": 5}, {**body, "amount": "0"}, {**body, "amount": "abc"}, {**body, "amount": "1.234"}, {**body, "year": 1999}, {**body, "member_number": "ZAMC-X-9"}):
            self.assertIn(self.f.post("/api/zam/staff/royalties/entries/", bad, format="json").status_code, (404, 409), bad)
        # 2FA is required for officers too
        nofa = cl(officer("FINANCE_OFFICER", twofa=False, email="fin2@example.zm"))
        self.assertEqual(nofa.post("/api/zam/staff/royalties/entries/", body, format="json").status_code, 403)

    def test_payout_flow_request_pay_and_balances(self):
        self.post("500.00")
        body = {"amount": "200", "method": "MTN_MOMO", "account_name": "Test Member", "account_number": "0971234567"}
        r = self.c.post("/api/zam/me/royalties/payouts/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        d = self.c.get("/api/zam/me/royalties/").json()
        self.assertEqual((d["available"], d["requested"], d["collected"]), ("300.00", "200.00", "0.00"))
        self.assertEqual(r.json()["account_hint"], "•••• 4567")
        # finance sees the full account, and must give a reference to mark it paid
        queue = self.f.get("/api/zam/staff/royalties/").json()
        self.assertEqual(queue["open"][0]["account_number"], "+260971234567")
        self.assertEqual(self.f.post(f"/api/zam/staff/royalties/payouts/{r.json()['id']}/pay/", {}, format="json").status_code, 409)
        ok = self.f.post(f"/api/zam/staff/royalties/payouts/{r.json()['id']}/pay/", {"reference": "MP240101.1234"}, format="json")
        self.assertEqual(ok.status_code, 200)
        d = self.c.get("/api/zam/me/royalties/").json()
        self.assertEqual((d["available"], d["requested"], d["collected"]), ("300.00", "0.00", "200.00"))
        # cannot be paid twice
        self.assertEqual(self.f.post(f"/api/zam/staff/royalties/payouts/{r.json()['id']}/pay/", {"reference": "again"}, format="json").status_code, 409)

    def test_cannot_overdraw_and_two_requests_cannot_exceed_the_balance(self):
        self.post("100.00")
        mk = lambda amt: self.c.post("/api/zam/me/royalties/payouts/", {"amount": amt, "method": "AIRTEL_MONEY", "account_name": "T M", "account_number": "0961234567"}, format="json")  # noqa: E731
        self.assertEqual(mk("100.01").status_code, 409)
        self.assertEqual(mk("0").status_code, 409)
        self.assertEqual(mk("-5").status_code, 409)
        self.assertEqual(mk("60").status_code, 201)
        self.assertEqual(mk("60").status_code, 409)  # only K40 is left to ask for
        self.assertEqual(mk("40").status_code, 201)

    def test_reject_and_cancel_return_the_money_to_available(self):
        self.post("100.00")
        body = {"amount": "100", "method": "BANK", "account_name": "T M", "account_number": "0123456789", "bank_name": "Zanaco"}
        r1 = self.c.post("/api/zam/me/royalties/payouts/", body, format="json").json()
        self.assertEqual(self.f.post(f"/api/zam/staff/royalties/payouts/{r1['id']}/reject/", {}, format="json").status_code, 409)  # a reason is required
        self.assertEqual(self.f.post(f"/api/zam/staff/royalties/payouts/{r1['id']}/reject/", {"reason": "Account name does not match."}, format="json").status_code, 200)
        self.assertEqual(self.c.get("/api/zam/me/royalties/").json()["available"], "100.00")
        r2 = self.c.post("/api/zam/me/royalties/payouts/", body, format="json").json()
        self.assertEqual(self.c.post(f"/api/zam/me/royalties/payouts/{r2['id']}/cancel/").status_code, 200)
        self.assertEqual(self.c.get("/api/zam/me/royalties/").json()["available"], "100.00")
        # someone else's request cannot be cancelled
        r3 = self.c.post("/api/zam/me/royalties/payouts/", body, format="json").json()
        other = client_for(activate(make_member()).user)
        self.assertEqual(other.post(f"/api/zam/me/royalties/payouts/{r3['id']}/cancel/").status_code, 404)

    def test_account_details_are_validated(self):
        self.post("100.00")
        base = {"amount": "10", "method": "MTN_MOMO", "account_name": "T M", "account_number": "0971234567"}
        bad = [{**base, "account_number": "12345"}, {**base, "method": "CASH"}, {**base, "account_name": ""},
               {**base, "method": "BANK", "account_number": "0123456789", "bank_name": ""}, {**base, "method": "BANK", "account_number": "abc"}]
        for b in bad:
            self.assertEqual(self.c.post("/api/zam/me/royalties/payouts/", b, format="json").status_code, 409, b)

    def test_a_member_whose_registration_is_not_complete_cannot_ask_for_money(self):
        self.post("50.00")
        Member.objects.filter(pk=self.m.pk).update(confirmed_at=None)
        r = self.c.post("/api/zam/me/royalties/payouts/", {"amount": "10", "method": "MTN_MOMO", "account_name": "T M", "account_number": "0971234567"}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertFalse(self.c.get("/api/zam/me/royalties/").json()["can_request"])

    def test_corrections_need_a_reason_and_cannot_overdraw(self):
        self.post("100.00")
        with self.assertRaises(roy.RoyaltyError):
            self.post("-10", desc="")
        with self.assertRaises(roy.RoyaltyError):
            self.post("-150", desc="Posted twice")
        self.post("-40", desc="Posted twice by mistake")
        self.assertEqual(self.c.get("/api/zam/me/royalties/").json()["available"], "60.00")

    def test_csv_import_is_all_or_nothing(self):
        y, q = roy.current_quarter()
        other = activate(make_member())
        good = f"member_number,year,quarter,amount,description\n{self.m.member_number},{y},{q},100.00,Radio\n{other.member_number},{y},{q},40,TV\n"
        r = self.f.post("/api/zam/staff/royalties/import/", {"file": SimpleUploadedFile("r.csv", good.encode())}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()["posted"], r.json()["total"]), (2, "140.00"))
        broken = f"member_number,year,quarter,amount\n{self.m.member_number},{y},{q},10\nNOPE-1,{y},{q},5\n{self.m.member_number},{y},9,5\n"
        r = self.f.post("/api/zam/staff/royalties/import/", {"file": SimpleUploadedFile("r.csv", broken.encode())}, format="multipart")
        self.assertEqual(r.json()["posted"], 0)
        self.assertEqual([p["row"] for p in r.json()["problems"]], [3, 4])
        self.assertEqual(self.c.get("/api/zam/me/royalties/").json()["earned"], "100.00")  # the broken file posted nothing
        nohead = self.f.post("/api/zam/staff/royalties/import/", {"file": SimpleUploadedFile("r.csv", b"a,b\n1,2\n")}, format="multipart")
        self.assertEqual(nohead.status_code, 400)


class FormAndPhotoTests(TestCase):
    def test_application_form_and_pack_need_a_signature(self):
        m = activate(make_member(legal_name="Pack Member"))
        c = client_for(m.user)
        self.assertEqual(c.get("/api/zam/me/application.pdf").status_code, 409)
        # unsigned: the pack still gives what it can, and says what is missing
        r = c.get("/api/zam/me/documents.zip")
        self.assertEqual(r.status_code, 200)
        names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
        self.assertNotIn("1-ZAMCOPS-application-form.pdf", names)
        self.assertIn("3-ZAMCOPS-membership-certificate.pdf", names)
        self.assertIn("Application form", r["X-Documents-Missing"].replace("%20", " "))
        self.assertEqual(c.post("/api/zam/me/signature/", {"image": png_data_url()}, format="json").status_code, 200)
        r = c.get("/api/zam/me/documents.zip")
        names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
        self.assertEqual(names[:3], ["1-ZAMCOPS-application-form.pdf", "2-ZAMCOPS-deed-of-assignment.pdf", "3-ZAMCOPS-membership-certificate.pdf"])
        for n in names:
            self.assertTrue(zipfile.ZipFile(io.BytesIO(r.content)).read(n).startswith(b"%PDF"), n)

    def test_pack_for_a_brand_new_applicant_is_empty_until_they_sign(self):
        m = make_member(Category.COMPOSER, Member.Status.DRAFT)
        c = client_for(m.user)
        self.assertEqual(c.get("/api/zam/me/documents.zip").status_code, 409)
        c.post("/api/zam/me/signature/", {"image": png_data_url()}, format="json")
        r = c.get("/api/zam/me/documents.zip")
        self.assertEqual(zipfile.ZipFile(io.BytesIO(r.content)).namelist(), ["1-ZAMCOPS-application-form.pdf"])

    def test_dashboard_prompts_for_a_signature(self):
        m = make_member(Category.COMPOSER, Member.Status.DRAFT)
        c = client_for(m.user)
        codes = [a["code"] for a in c.get("/api/zam/me/dashboard/").json()["next_actions"]]
        self.assertIn("sign_application", codes)
        c.post("/api/zam/me/signature/", {"image": png_data_url()}, format="json")
        self.assertNotIn("sign_application", [a["code"] for a in c.get("/api/zam/me/dashboard/").json()["next_actions"]])

    def test_phone_sized_photos_are_accepted(self):
        m = activate(make_member())
        c = client_for(m.user)
        big = io.BytesIO()
        Image.effect_noise((3400, 2600), 90).convert("RGB").save(big, "JPEG", quality=97)
        self.assertGreater(len(big.getvalue()), 8 * 1024 * 1024)  # the old limit would have refused this
        f = SimpleUploadedFile("phone.jpg", big.getvalue(), content_type="image/jpeg")
        self.assertEqual(c.post("/api/zam/me/photo/", {"file": f}, format="multipart").status_code, 200)


class NoProviderTests(TestCase):
    def test_paying_without_a_real_provider_says_so_instead_of_opening_the_test_page(self):
        from django.test import override_settings
        from apps.payments.services import PaymentError, start_payment
        from apps.payments.models import Payment
        m = make_member()
        with override_settings(MOCK_PROVIDER_ENABLED=False):
            with self.assertRaises(PaymentError) as cm:
                start_payment(m, Payment.Purpose.ACTIVATION, amount=Decimal("55"))
        self.assertIn("not open yet", str(cm.exception))


    def test_submitting_without_a_provider_is_a_clear_409_not_a_500(self):
        from django.test import override_settings
        from apps.memberships import services as ms
        from .helpers import complete_application
        m = make_member(status=Member.Status.DRAFT)
        complete_application(m)
        with override_settings(MOCK_PROVIDER_ENABLED=False), self.assertRaises(ms.MembershipError) as cm:
            ms.submit_application(m)
        self.assertIn("not open yet", str(cm.exception))
        m.refresh_from_db()
        self.assertEqual(m.status, Member.Status.DRAFT)

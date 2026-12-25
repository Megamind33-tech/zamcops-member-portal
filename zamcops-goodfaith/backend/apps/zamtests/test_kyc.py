"""KYC form responses: reading the Excel export, strict matching to ZAMCOPS rights owners, applying newer contact
details to the portal and WIPO Connect, and keeping bank/ID details to finance."""
import io
from datetime import date, datetime
from unittest import mock

import openpyxl
from django.test import TestCase, override_settings

from apps.memberships.models import Member
from apps.wipo import kyc, sync, writer
from apps.wipo.models import KycRecord, WipoName, WipoParty

from .helpers import activate, make_member
from .test_staff_api import cl, officer
from .test_wipo import fake_wipo

S = "/api/zam/staff"
HEAD = ["Timestamp", "Choose one ", "Mobile Money Number", "Title", "Last Name", "First Name", "Pseudonym/Stage Name", "Date of birth", "Nationality",
        "ID card(N.R.C/ PASSPORT)", "Postal Address", "Village/Town/City", "Home Address", "Country", "Mobile Number", "Email Address", "Bank Name",
        "Account Number", "Branch", "Full name", "Mobile Number", "Relationship", "IF MEMBER OF A GROUP REGISTERED UNDER ZAMCOPS KINDLY INDICATE THE NAME HERE.", "Declaration"]


def row(last, first, dob, email, mobile="0977111222", stage="", ts=datetime(2023, 4, 1, 9, 0)):
    return [ts, "An Individual Member", 260977111222.0, "Mr", last, first, stage, dob, "Zambian", "123456/10/1", "P.O. Box 1", "Lusaka", "Plot 5 Kabulonga",
            "Zambia", mobile, email, "Zanaco", 1234567890.0, "Cairo Road", "Mary Banda", "0966000000", "Sister", None, "I affirm"]


def xlsx(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(HEAD)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    buf.name = "kyc.xlsx"
    return buf


class KycTests(TestCase):
    def setUp(self):
        sync.run(fake_wipo())
        WipoParty.objects.filter(party_id=10).update(birth_date=date(1980, 5, 1))   # Chanda Composer, also "Chanda C"
        WipoParty.objects.filter(party_id=12).update(birth_date=date(1980, 5, 1))   # Copper Music Ltd
        self.mo = officer("MEMBERSHIP_OFFICER")

    def test_reads_the_form_export(self):
        rows = kyc.read(xlsx([row("Composer ", "Chanda", datetime(1980, 5, 1), " Chanda.New@Mail.com ", "0977 111 222")]))
        d = rows[0]
        self.assertEqual((d["last_name"], d["email"], d["mobile"], d["kin_phone"], d["birth_date"], d["bank_account"]),
                         ("Composer", "chanda.new@mail.com", "+260977111222", "+260966000000", date(1980, 5, 1), "1234567890"))
        self.assertEqual([kyc._phone(x) for x in ("09624662440773962004", "0962466244 / 0773962004", "0211 123456", "12345")],
                         ["+260962466244", "+260962466244", "+260211123456", ""])
        with self.assertRaises(kyc.KycError):
            kyc.read(io.BytesIO(b"not excel"))

    def test_strict_matching(self):
        rows = kyc.read(xlsx([
            row("Composer", "Chanda", datetime(1980, 5, 1), "a@mail.com"),                       # exact: name + DOB
            row("Composer", "Chanda", datetime(1990, 1, 1), "b@mail.com"),                       # name right, DOB wrong
            row("X", "Y", "01/05/1980", "c@mail.com", stage="Chanda C"),                          # stage name + DOB
            row("Composer", "Chanda", datetime(1980, 5, 1), "old@mail.com", ts=datetime(2023, 1, 1)),  # older answer, same person
        ]))
        res = kyc.import_rows(rows)
        self.assertEqual(res["new"], 4)
        by = {r.email: r for r in KycRecord.objects.all()}
        self.assertEqual((by["a@mail.com"].status, by["a@mail.com"].party.party_id), ("MATCHED", 10))
        self.assertEqual(by["b@mail.com"].status, "UNMATCHED")
        self.assertEqual(by["b@mail.com"].candidates, [WipoParty.objects.get(party_id=10).id])  # offered to staff, not applied
        self.assertEqual((by["c@mail.com"].status, by["c@mail.com"].match_note), ("MATCHED", "Stage name and date of birth"))
        self.assertEqual(by["old@mail.com"].status, "SUPERSEDED")
        # importing the same file again adds nothing
        self.assertEqual(kyc.import_rows(rows)["new"], 0)
        # two owners with the same name and date of birth: nobody is chosen
        WipoName.objects.create(name_id=999, party_id=12, name="Composer", first_name="Chanda", main_id="133-999-N", name_type="PA")
        kyc.import_rows([])
        self.assertEqual(KycRecord.objects.get(email="a@mail.com").status, "AMBIGUOUS")

    def test_apply_updates_portal_and_wipo_connect(self):
        m = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Chanda Composer"))
        m.user.set_unusable_password()
        m.user.save()
        WipoName.objects.filter(party_id=10).update(member=m, match=WipoName.Match.CONFIRMED)
        kyc.import_rows(kyc.read(xlsx([row("Composer", "Chanda", datetime(1980, 5, 1), "chanda.new@mail.com")])))
        calls = []
        with override_settings(WIPO_WRITE_ENABLED=True), \
                mock.patch("apps.wipo.writer.open_session", return_value=mock.MagicMock()), \
                mock.patch("apps.wipo.writer.upsert_contact", side_effect=lambda cur, pid, kind, v: calls.append((pid, kind, v)) or ("old", v)), \
                mock.patch("apps.wipo.writer.upsert_address", return_value=("Plot 12, Kabwata, Lusaka", "Plot 5 Kabulonga, P.O. Box 1, Lusaka")), \
                mock.patch("apps.wipo.writer.upsert_nationality", return_value=("0894", "0894")):
            r = cl(self.mo).post(f"{S}/wipo/kyc/apply/")
        self.assertEqual(r.data, {"applied": 1, "failed": 0, "left": 0}, r.data)
        self.assertEqual(calls, [(10, "email", "chanda.new@mail.com"), (10, "phone", "+260977111222")])
        m.refresh_from_db()
        m.user.refresh_from_db()
        self.assertEqual((m.email, m.phone, m.postal_address, m.user.email), ("chanda.new@mail.com", "+260977111222", "P.O. Box 1", "chanda.new@mail.com"))
        p = WipoParty.objects.get(party_id=10)
        self.assertIn({"type": "EMAIL", "value": "chanda.new@mail.com", "name": ""}, p.contacts)
        rec = KycRecord.objects.get()
        self.assertEqual(rec.status, "APPLIED")
        self.assertTrue(any(c["where"] == "wipo" and c["field"] == "address" for c in rec.changes))

    def test_member_who_signs_in_keeps_their_sign_in_email(self):
        m = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Chanda Composer"))
        before = m.user.email
        WipoName.objects.filter(party_id=10).update(member=m, match=WipoName.Match.CONFIRMED)
        kyc.import_rows(kyc.read(xlsx([row("Composer", "Chanda", datetime(1980, 5, 1), "chanda.new@mail.com")])))
        rec = kyc.apply(KycRecord.objects.get(), self.mo)  # WIPO writing off: portal still updated, the problem noted
        m.refresh_from_db()
        m.user.refresh_from_db()
        self.assertEqual((m.email, m.user.email), ("chanda.new@mail.com", before))
        self.assertIn("switched off", rec.wipo_error)

    def test_staff_upload_choose_and_finance_only_bank_details(self):
        c = cl(self.mo)
        r = c.post(f"{S}/wipo/kyc/", {"file": xlsx([row("Composer", "Chanda", datetime(1990, 1, 1), "b@mail.com")])}, format="multipart")
        self.assertEqual((r.status_code, r.data["counts"]["UNMATCHED"]), (201, 1), r.data)
        lst = c.get(f"{S}/wipo/kyc/", {"status": "UNMATCHED"}).data
        rec = lst["results"][0]
        self.assertNotIn("bank_account", rec)
        self.assertEqual(rec["candidates"][0]["main_id"], WipoParty.objects.get(party_id=10).main_id)
        r = c.post(f"{S}/wipo/kyc/{rec['id']}/", {"party": "133-101-N"}, format="json")  # a name number finds its owner
        self.assertEqual((r.status_code, r.data["status"], r.data["party"]["id"]), (200, "APPLIED", WipoParty.objects.get(party_id=10).id), r.data)
        self.assertEqual(c.post(f"{S}/wipo/kyc/{rec['id']}/", {"party": "133-0-N"}, format="json").status_code, 404)
        fo = officer("FINANCE_OFFICER")
        f = cl(fo).get(f"{S}/wipo/kyc/").data
        self.assertEqual((f["results"][0]["bank_account"], f["can_apply"]), ("1234567890", False))
        self.assertEqual(cl(fo).post(f"{S}/wipo/kyc/", {"file": xlsx([])}, format="multipart").status_code, 403)


class InsertTests(TestCase):
    """The insert refuses a table that needs a column the portal cannot fill."""

    def cur(self, cols):
        c = mock.MagicMock()
        c.fetchall.return_value = cols
        c.lastrowid = 77
        return c

    def test_insert(self):
        c = self.cur([("id_contact", "NO", None, "auto_increment"), ("value", "YES", None, ""), ("contact_type", "NO", None, ""), ("version", "NO", None, "")])
        self.assertEqual(writer._insert(c, "contact", {"value": "x@y.zm", "contact_type": "EMAIL", "email": "ignored"}), 77)
        sql, params = c.execute.call_args[0]
        self.assertIn("INSERT INTO `contact`", sql)
        self.assertNotIn("email", sql)
        self.assertEqual(sorted(params, key=str), sorted([0, "x@y.zm", "EMAIL"], key=str))
        c = self.cur([("id_contact", "NO", None, ""), ("value", "YES", None, "")])  # ids handed out by WIPO Connect itself
        with self.assertRaises(writer.WriteError):
            writer._insert(c, "contact", {"value": "x"})


class SuccessorTests(KycTests):
    def test_successor_is_kept_with_the_owner_without_changing_them(self):
        p = WipoParty.objects.get(party_id=10)
        before = list(p.contacts)
        kyc.import_rows(kyc.read(xlsx([row("Composer", "Mutale", datetime(2001, 2, 2), "heir@mail.com")])))
        rec = KycRecord.objects.get()
        c = cl(self.mo)
        r = c.post(f"{S}/wipo/kyc/{rec.id}/", {"party": "133-100-N", "as": "successor"}, format="json")
        self.assertEqual((r.status_code, r.data["status"], r.data["changes"]), (200, "SUCCESSOR", []), r.data)
        self.assertEqual(WipoParty.objects.get(pk=p.pk).contacts, before)
        s = c.get(f"{S}/wipo/members/{p.id}/").data["successors"]
        self.assertEqual((s[0]["name"], s[0]["email"]), ("Mutale Composer", "heir@mail.com"))
        self.assertNotIn("bank", s[0])
        self.assertEqual(cl(officer("FINANCE_OFFICER")).get(f"{S}/wipo/members/{p.id}/").data["successors"][0]["bank"], "Zanaco · 1234567890 · Cairo Road")
        kyc.import_rows([])  # a re-import does not undo it
        self.assertEqual(KycRecord.objects.get().status, "SUCCESSOR")


class GroupTests(KycTests):
    def test_kyc_group_staff_and_member_edits(self):
        p = WipoParty.objects.get(party_id=10)
        r = row("Composer", "Chanda", datetime(1980, 5, 1), "a@mail.com")
        r[22] = "  Mafken Band. "
        kyc.import_rows(kyc.read(xlsx([r])))
        rec = kyc.apply(KycRecord.objects.get(), self.mo)
        self.assertIn({"where": "portal", "field": "group", "old": "", "new": "Mafken Band"}, rec.changes)
        c = cl(self.mo)
        g = c.get(f"{S}/wipo/members/{p.id}/").data["groups"]
        self.assertEqual((g[0]["name"], g[0]["status"], g[0]["source"]), ("Mafken Band", "UNKNOWN", "KYC"))
        # staff complete it, and add a second group
        r = c.post(f"{S}/wipo/members/{p.id}/groups/{g[0]['id']}/", {"status": "DISBANDED", "joined_on": "2004-03-01"}, format="json")
        self.assertEqual((r.data["groups"][0]["status"], str(r.data["groups"][0]["joined_on"])), ("DISBANDED", "2004-03-01"), r.data)
        self.assertEqual(c.post(f"{S}/wipo/members/{p.id}/groups/", {"name": "mafken band"}, format="json").status_code, 400)  # already there
        self.assertEqual(c.post(f"{S}/wipo/members/{p.id}/groups/", {"name": "Choir", "joined_on": "2999-01-01"}, format="json").status_code, 400)
        self.assertEqual(len(c.post(f"{S}/wipo/members/{p.id}/groups/", {"name": "Lusaka Choir"}, format="json").data["groups"]), 2)
        # the linked member sees them and can change their own
        m = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Chanda Composer"))
        WipoName.objects.filter(party_id=10).update(member=m, match=WipoName.Match.CONFIRMED)
        mc = cl(m.user)
        self.assertEqual([x["name"] for x in mc.get("/api/zam/me/wipo/").data["groups"]], ["Lusaka Choir", "Mafken Band"])
        gid = mc.get("/api/zam/me/wipo/").data["groups"][0]["id"]
        self.assertEqual(mc.post(f"/api/zam/me/wipo/groups/{gid}/", {"delete": True}, format="json").data["groups"][0]["name"], "Mafken Band")
        other = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Someone Else"))
        self.assertEqual(cl(other.user).post("/api/zam/me/wipo/groups/", {"name": "X"}, format="json").status_code, 409)


class EstateClaimTests(KycTests):
    def doc(self, name="d.pdf"):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return SimpleUploadedFile(name, b"%PDF-1.4 test", content_type="application/pdf")

    def test_kyc_successor_signs_up_claims_and_is_approved(self):
        from apps.memberships.models import Estate
        from apps.wipo.models import EstateClaim

        p = WipoParty.objects.get(party_id=10)
        kyc.import_rows(kyc.read(xlsx([row("Composer", "Mutale", datetime(2001, 2, 2), "widow@mail.com")])))
        c = cl(self.mo)
        c.post(f"{S}/wipo/kyc/{KycRecord.objects.get().id}/", {"party": "133-100-N", "as": "successor"}, format="json")
        lst = c.get(f"{S}/estate-claims/").data
        self.assertEqual((lst["total"], lst["results"][0]["from_kyc"], lst["results"][0]["claimant"]), (1, True, None))
        # without an account it cannot be approved yet
        r = c.post(f"{S}/estate-claims/{lst['results'][0]['id']}/approve/", {"share": "100"}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertIn("own portal account", r.data["detail"] if "detail" in r.data else str(r.data))
        # the widow registers, claims with the late artist's WIPO ID; her KYC claim is reused
        w = make_member("COMPOSER", Member.Status.DRAFT, legal_name="Mutale Composer")
        Member.objects.filter(pk=w.pk).update(email="widow@mail.com")
        wc = cl(w.user)
        self.assertEqual(wc.post("/api/zam/me/estates/", {"code": "133-0-N", "relationship": "Wife"}).status_code, 409)
        r = wc.post("/api/zam/me/estates/", {"code": "133-100-N", "relationship": "Wife", "date_of_death": "2024-06-01",
                                              "death_certificate": self.doc(), "relationship_proof": self.doc("m.pdf")}, format="multipart")
        self.assertEqual((r.status_code, r.data["from_kyc"], r.data["missing"]), (201, True, ["letters of administration"]), r.data)
        self.assertEqual(EstateClaim.objects.count(), 1)
        cid = r.data["id"]
        self.assertEqual(wc.get(f"/api/zam/me/estates/{cid}/").data["claim"]["status"], "PENDING")  # no record before approval
        wc.post(f"/api/zam/me/estates/{cid}/", {"letters": self.doc("l.pdf")}, format="multipart")
        self.assertEqual(cl(officer("FINANCE_OFFICER")).post(f"{S}/estate-claims/{cid}/approve/", {"share": "100"}, format="json").status_code, 403)
        r = c.post(f"{S}/estate-claims/{cid}/approve/", {"share": "60"}, format="json")
        self.assertEqual((r.status_code, r.data["status"]), (200, "APPROVED"), r.data)
        e = Estate.objects.get()
        self.assertEqual((e.heirs.get().member_id, e.heirs.get().share, e.member.user.is_active), (w.id, 60, False))
        self.assertTrue(WipoName.objects.filter(party_id=10, member=e.member, match="CONFIRMED").exists())
        # she now sees the late artist's record
        d = wc.get("/api/zam/me/estates/").data
        self.assertEqual(d["managed"][0]["main_id"], p.main_id)
        rec = wc.get(f"/api/zam/me/estates/{cid}/").data
        self.assertEqual((rec["status"], rec["record"]["main_id"]), ("linked", p.main_id))
        # someone else cannot see it
        other = make_member("COMPOSER", Member.Status.DRAFT, legal_name="Nosy Person")
        self.assertEqual(cl(other.user).get(f"/api/zam/me/estates/{cid}/").status_code, 404)
        self.assertEqual(c.post(f"{S}/estate-claims/{cid}/reject/", {"note": "x"}, format="json").status_code, 409)

    def test_every_successor_answer_is_listed_and_staff_name_the_late_artist(self):
        r = row("Banda", "Grace", datetime(1970, 1, 1), "grace@mail.com")
        r[1] = "A Successor to a Deceased Member"
        kyc.import_rows(kyc.read(xlsx([r])))
        c = cl(self.mo)
        lst = c.get(f"{S}/estate-claims/").data
        self.assertEqual((lst["total"], lst["results"][0]["owner"]), (1, None))
        cid = lst["results"][0]["id"]
        self.assertIn("the late artist's WIPO ID", lst["results"][0]["missing"])
        self.assertEqual(c.post(f"{S}/estate-claims/{cid}/owner/", {"code": "133-100-N"}, format="json").data["owner"]["main_id"], WipoParty.objects.get(party_id=10).main_id)
        kyc.import_rows(kyc.read(xlsx([r])))  # importing again adds nothing
        self.assertEqual(c.get(f"{S}/estate-claims/").data["total"], 1)
        # she signs up and claims: her KYC claim is reused
        g = make_member("COMPOSER", Member.Status.DRAFT, legal_name="Grace Banda")
        Member.objects.filter(pk=g.pk).update(email="grace@mail.com")
        self.assertEqual(cl(g.user).post("/api/zam/me/estates/", {"code": "133-100-N", "relationship": "Wife"}, format="multipart").data["id"], cid)

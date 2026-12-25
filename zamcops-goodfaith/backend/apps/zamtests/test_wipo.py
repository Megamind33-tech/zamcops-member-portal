"""WIPO Connect link: copying names and closed statements (read-only), matching members, members ticking received or claiming, finance deciding."""
import sqlite3
from rest_framework.test import APIClient
from decimal import Decimal

from django.test import TestCase, override_settings

from apps.memberships.models import Member
from apps.royalties.models import RoyaltyEntry
from apps.wipo import sync
from apps.wipo.models import StatementClaim, StatementLine, WipoDistribution, WipoName
from apps.wipo.source import Source

from .helpers import activate, make_member
from .test_staff_api import cl, officer

API, S = "/api/zam", "/api/zam/staff"
IPI_A = "00012345624"

SCHEMA = """
CREATE TABLE interested_party (id_interested_party INTEGER PRIMARY KEY, type TEXT, deleted INTEGER);
CREATE TABLE name (id_name INTEGER PRIMARY KEY, fk_interested_party INTEGER, name TEXT, first_name TEXT, ipi_name_nr TEXT, deleted INTEGER, main_id TEXT, name_type TEXT);
CREATE TABLE work_date (fk_work INTEGER, code TEXT, date_value TEXT);
INSERT INTO work_date VALUES (900,'DECLARATION_DATE','2019-08-20');
CREATE TABLE distribution_status (id_distribution_status INTEGER PRIMARY KEY, code TEXT);
CREATE TABLE distribution (id_distribution INTEGER PRIMARY KEY, fk_status INTEGER, code TEXT, name TEXT, start_date TEXT, end_date TEXT, closed_date TEXT);
CREATE TABLE role (id_role INTEGER PRIMARY KEY, code TEXT);
CREATE TABLE work_allocation_share (id_work_allocation_share INTEGER PRIMARY KEY, fk_distribution INTEGER, fk_name INTEGER, fk_work INTEGER, fk_role INTEGER, sum_amount REAL, estimated_amount REAL, amount_type TEXT);
CREATE TABLE identifier (id_identifier INTEGER PRIMARY KEY, code TEXT);
CREATE TABLE work_identifier (fk_work INTEGER, fk_identifier INTEGER, value TEXT);
CREATE TABLE title (id_title INTEGER PRIMARY KEY, fk_type INTEGER, fk_work INTEGER, description TEXT);
CREATE TABLE cmo (id_cmo INTEGER PRIMARY KEY, name TEXT, code TEXT, ipd_code TEXT, acronym TEXT);
CREATE TABLE affiliation (id_affiliation INTEGER PRIMARY KEY, fk_interested_party INTEGER, fk_cmo INTEGER, start_date TEXT, end_date TEXT, signature_date TEXT, share_value REAL, territory_formula TEXT);
CREATE TABLE interested_party_status (id_interested_party_status INTEGER PRIMARY KEY, code TEXT);
CREATE TABLE address (id_address INTEGER PRIMARY KEY, line_1 TEXT, line_2 TEXT, line_3 TEXT, city TEXT, province TEXT, postcode TEXT, address_type TEXT);
CREATE TABLE interested_party_address (fk_interested_party INTEGER, fk_address INTEGER);
CREATE TABLE contact (id_contact INTEGER PRIMARY KEY, contact_type TEXT, value TEXT, phone_number TEXT, email TEXT, contact_name TEXT);
CREATE TABLE interested_party_contact (fk_interested_party INTEGER, fk_contact INTEGER);
CREATE TABLE territory (id_territory INTEGER PRIMARY KEY, code TEXT);
CREATE TABLE interested_party_territory (id_interested_party_territory INTEGER PRIMARY KEY, fk_interested_party INTEGER, fk_territory INTEGER, end_date TEXT);
INSERT INTO territory VALUES (245,'0894'),(246,'0716');
INSERT INTO interested_party_territory VALUES (1,10,246,'2001-01-01'),(2,10,245,NULL);
CREATE TABLE interested_party_identifier (fk_interested_party INTEGER, fk_identifier INTEGER, value TEXT);
CREATE TABLE work_status (id_work_status INTEGER PRIMARY KEY, code TEXT);
CREATE TABLE work (id_work INTEGER PRIMARY KEY, main_id TEXT, fk_status INTEGER, registration_date TEXT, deleted INTEGER);
CREATE TABLE ownership_view (id_ownership_view INTEGER PRIMARY KEY, fk_work INTEGER);
CREATE TABLE ownership_view_name (id_ownership_view_name INTEGER PRIMARY KEY, fk_ownership_view INTEGER, fk_name INTEGER, fk_role INTEGER, is_publisher INTEGER);
CREATE TABLE ownership_view_name_share (id_ownership_view_name_share INTEGER PRIMARY KEY, fk_ownership_view_name INTEGER, fk_right_type INTEGER, share_value REAL);
CREATE TABLE right_type (id_right_type INTEGER PRIMARY KEY, code TEXT);
INSERT INTO cmo VALUES (101,'Zambia Music Copyright Protection Society','133','133','ZAMCOPS'),(75,'Other Society','052','052','OTH');
INSERT INTO affiliation VALUES (1,10,101,'1996-05-01',NULL,'1996-05-01',100,'+2WL'),(2,12,101,'2001-07-01',NULL,NULL,100,'+2WL'),(3,11,75,'2005-02-10',NULL,NULL,100,'+2WL'),(4,11,101,'2001-01-01','2020-01-01',NULL,100,'+2WL'),(5,13,101,'2001-01-01',NULL,NULL,100,'+2WL');
INSERT INTO interested_party_status VALUES (3,'VALID');
INSERT INTO address VALUES (1,'Plot 12','Kabwata',NULL,'Lusaka',NULL,NULL,'Home');
INSERT INTO interested_party_address VALUES (10,1);
INSERT INTO contact VALUES (1,'HTEL','0977000000',NULL,NULL,NULL),(2,'HEMAIL','chanda@example.zm',NULL,NULL,NULL);
INSERT INTO interested_party_contact VALUES (10,1),(10,2);
INSERT INTO identifier VALUES (30,'IPBN');
INSERT INTO interested_party_identifier VALUES (10,30,'I-000000001-1');
INSERT INTO work_status VALUES (5,'VALID');
INSERT INTO work VALUES (900,'133-1-W',5,'2010-01-01',0),(901,'133-2-W',5,NULL,0),(902,'133-3-W',5,NULL,0),(905,'133-5-W',5,NULL,0);
INSERT INTO ownership_view VALUES (1,900),(2,901),(3,902),(4,905);
INSERT INTO ownership_view_name VALUES (1,1,100,6,0),(2,1,110,1,0),(3,2,101,1,0),(4,3,120,8,1),(5,3,100,6,0),(6,4,110,1,0);
INSERT INTO ownership_view_name_share VALUES (1,1,1,50),(2,2,1,50),(3,3,1,100),(4,4,1,40),(5,5,1,60),(6,6,1,100);
INSERT INTO right_type VALUES (1,'PER');
INSERT INTO distribution_status VALUES (2,'CLOSED'),(3,'DELETED'),(8,'DONE');
INSERT INTO role VALUES (1,'A'),(6,'C'),(8,'E');
INSERT INTO identifier VALUES (25,'ISWC');
INSERT INTO interested_party VALUES (10,'N',0),(11,'N',0),(12,'L',0),(13,'N',1);
INSERT INTO name VALUES (100,10,'Composer','Chanda','00012345624',0,'133-100-N','PA'),(101,10,'Chanda C','',NULL,0,'133-101-N','PG'),(110,11,'Banda','Joseph',NULL,0,'133-110-N','PA'),(120,12,'Copper Music Ltd','',NULL,0,'133-120-N','PA'),(130,13,'Gone','X',NULL,0,'133-130-N','PA');
INSERT INTO distribution VALUES (15,2,'133-8-D','2024 PR','2023-05-01','2024-04-30','2024-07-03'),(16,2,'133-9-D','SEPTEMBER DISTRIBUTION','2023-04-26','2024-09-30','2025-01-13'),
  (4,3,'23 WL 2','deleted one','2023-09-22','2023-09-28',NULL),(22,8,'133-15-D','2026 APRIL','2025-10-01','2026-03-31',NULL);
INSERT INTO work_allocation_share VALUES
  (1,15,100,900,1,4321.00,100.50,'DISTRIBUTABLE'),(2,15,100,900,6,20.00,20.00,'DISTRIBUTABLE'),(3,15,101,901,1,5.25,5.25,'DISTRIBUTABLE'),
  (4,15,110,900,1,40,40,'DISTRIBUTABLE'),(5,16,100,902,1,300,300,'DISTRIBUTABLE'),(6,16,120,902,8,60,60,'DISTRIBUTABLE'),
  (7,4,100,900,1,999,999,'DISTRIBUTABLE'),(8,22,100,900,1,777,777,'DISTRIBUTABLE'),(9,16,110,903,1,0,0,'DISTRIBUTABLE'),
  (10,15,100,900,1,500,50,'NO_SOCIETY'),(11,16,110,904,1,80,8,'UNKNOWN');
INSERT INTO work_identifier VALUES (900,25,'T1234567890');
INSERT INTO title VALUES (1,2,900,'Mwana (alt)'),(2,1,900,'Mwana Wanga'),(3,1,901,'Lusaka'),(4,1,902,'Copperbelt');
"""


def fake_wipo():
    c = sqlite3.connect(":memory:")
    c.executescript(SCHEMA)
    return Source(c)



class WipoTests(TestCase):
    def setUp(self):
        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Chanda Composer"))
        Member.objects.filter(pk=self.m.pk).update(ipi_number=IPI_A)
        self.other = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Joseph Banda"))
        self.mo = officer("MEMBERSHIP_OFFICER")
        self.fo = officer("FINANCE_OFFICER", email="fin@example.zm")
        self.run = sync.run(fake_wipo())

    def test_sync_copies_only_closed_statements_and_suggests_by_ipi(self):
        self.assertTrue(self.run.ok, self.run.error)
        self.assertEqual(self.run.names, 4)  # deleted party skipped
        self.assertEqual(self.run.distributions, 2)  # CLOSED only
        self.assertEqual(StatementLine.objects.count(), 5)  # shares summed per name+work; zero and non-distributable dropped
        self.assertEqual(sum(StatementLine.objects.filter(distribution__distribution_id=15).values_list("amount", flat=True)), Decimal("165.75"))
        l = StatementLine.objects.get(wipo_name__name_id=100, work_id=900)
        self.assertEqual((l.amount, l.iswc, l.work_title, set(l.roles.split(","))), (Decimal("120.50"), "T1234567890", "Mwana Wanga", {"A", "C"}))
        w = WipoName.objects.get(name_id=100)
        self.assertEqual((w.match, w.member_id), (WipoName.Match.SUGGESTED, self.m.id))
        self.assertEqual(WipoName.objects.get(name_id=110).match, WipoName.Match.NONE)  # no IPI: an officer links by hand
        # nothing visible to the member before an officer confirms
        self.assertEqual(cl(self.m.user).get(f"{API}/me/statements/").data, {"linked": False, "distributions": []})

    def test_resync_drops_lines_wipo_no_longer_pays(self):
        StatementLine.objects.create(distribution=WipoDistribution.objects.get(distribution_id=15), wipo_name=WipoName.objects.get(name_id=110), work_id=999, amount=Decimal("9"))
        sync.run(fake_wipo())
        self.assertFalse(StatementLine.objects.filter(work_id=999).exists())

    def test_resync_keeps_member_answers(self):
        w = WipoName.objects.get(name_id=100)
        cl(self.mo).post(f"{S}/wipo/names/{w.id}/confirm/", {}, format="json")
        l = StatementLine.objects.get(wipo_name=w, work_id=900)
        cl(self.m.user).post(f"{API}/me/statements/{l.id}/received/")
        r = sync.run(fake_wipo())
        self.assertTrue(r.ok)
        l.refresh_from_db()
        self.assertEqual((StatementLine.objects.count(), l.state), (5, "RECEIVED"))
        self.assertEqual(WipoName.objects.get(name_id=100).match, "CONFIRMED")

    def test_officer_confirms_then_member_ticks_and_claims(self):
        mo = cl(self.mo)
        w = WipoName.objects.get(name_id=100)
        self.assertEqual(mo.get(f"{S}/wipo/names/").data["results"][0]["id"], w.id)
        r = mo.post(f"{S}/wipo/names/{w.id}/confirm/", {}, format="json")
        self.assertEqual(r.data["match"], "CONFIRMED")
        self.assertEqual(WipoName.objects.get(name_id=101).member_id, self.m.id)  # other names of the same party follow
        c = cl(self.m.user)
        d = c.get(f"{API}/me/statements/").data
        self.assertTrue(d["linked"])
        self.assertEqual([g["code"] for g in d["distributions"]], ["133-9-D", "133-8-D"])
        self.assertEqual(d["distributions"][1]["total"], "125.75")
        old = d["distributions"][1]
        a, b = old["lines"]
        self.assertEqual(c.post(f"{API}/me/statements/{a['id']}/received/").data["state"], "RECEIVED")
        r = c.post(f"{API}/me/statements/{b['id']}/claim/", {"note": "Never paid"}, format="json")
        self.assertEqual((r.status_code, r.data["state"], r.data["claim"]["status"]), (200, "CLAIMED", "OPEN"))
        self.assertEqual(c.post(f"{API}/me/statements/{b['id']}/claim/").status_code, 409)
        self.assertEqual(c.post(f"{API}/me/statements/{b['id']}/received/").status_code, 409)
        # another member cannot touch these lines
        self.assertEqual(cl(self.other.user).post(f"{API}/me/statements/{a['id']}/received/").status_code, 409)
        # the whole newer distribution at once
        self.assertEqual(c.post(f"{API}/me/statements/distributions/{d['distributions'][0]['id']}/received/").data["updated"], 1)

        fo = cl(self.fo)
        q = fo.get(f"{S}/wipo/claims/").data["results"]
        self.assertEqual(len(q), 1)
        self.assertEqual(fo.post(f"{S}/wipo/claims/{q[0]['id']}/decline/", {}, format="json").status_code, 409)  # needs a reason
        r = fo.post(f"{S}/wipo/claims/{q[0]['id']}/accept/", {}, format="json")
        self.assertEqual(r.data["status"], "ACCEPTED")
        e = RoyaltyEntry.objects.get(member=self.m)
        self.assertEqual((e.amount, e.year, e.quarter), (Decimal("5.25"), 2024, 3))
        self.assertEqual(StatementLine.objects.get(pk=b["id"]).state, "RECEIVED")
        self.assertEqual(fo.post(f"{S}/wipo/claims/{q[0]['id']}/accept/").status_code, 409)

    def test_decline_reopens_line_and_roles_are_enforced(self):
        w = WipoName.objects.get(name_id=110)
        mo = cl(self.mo)
        self.assertEqual(mo.get(f"{S}/wipo/names/", {"find_member": "Banda"}).data[0]["id"], self.other.id)
        mo.post(f"{S}/wipo/names/{w.id}/confirm/", {"member_id": self.other.id}, format="json")
        c = cl(self.other.user)
        line = c.get(f"{API}/me/statements/").data["distributions"][0]["lines"][0]
        c.post(f"{API}/me/statements/{line['id']}/claim/")
        claim = StatementClaim.objects.get()
        self.assertEqual(mo.post(f"{S}/wipo/claims/{claim.id}/accept/").status_code, 403)  # finance only
        self.assertEqual(cl(self.fo).post(f"{S}/wipo/names/{w.id}/reject/").status_code, 403)
        r = cl(self.fo).post(f"{S}/wipo/claims/{claim.id}/decline/", {"note": "Paid by cheque 2024-08-01"}, format="json")
        self.assertEqual(r.data["status"], "DECLINED")
        self.assertEqual(StatementLine.objects.get(pk=line["id"]).state, "OPEN")
        # linked party with claims cannot be silently unlinked
        self.assertEqual(mo.post(f"{S}/wipo/names/{w.id}/reject/").status_code, 409)
        # one party cannot be linked to two members
        self.assertEqual(mo.post(f"{S}/wipo/names/{w.id}/confirm/", {"member_id": self.m.id}, format="json").status_code, 409)

    def test_status_page_and_unconfigured_sync(self):
        d = cl(self.fo).get(f"{S}/wipo/").data
        self.assertFalse(d["configured"])
        self.assertEqual((d["names"], d["lines"], d["last_run"]["ok"]), (3, 5, True))  # only ZAMCOPS members' names are counted
        self.assertEqual(cl(self.fo).post(f"{S}/wipo/").status_code, 503)
        self.assertEqual(cl(self.m.user).get(f"{S}/wipo/").status_code, 403)


class MembersRegisterTests(TestCase):
    def setUp(self):
        self.a = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Chanda Composer"))
        Member.objects.filter(pk=self.a.pk).update(ipi_number=IPI_A)
        self.b = activate(make_member("PUBLISHER", Member.Status.DRAFT, legal_name="Copper Music Ltd"))
        self.mo = officer("MEMBERSHIP_OFFICER")
        sync.run(fake_wipo())

    def test_list_filters_export_and_detail(self):
        c = cl(self.mo)
        d = c.get(f"{S}/members/").data
        self.assertEqual([r["name"] for r in d["results"]], ["Chanda Composer"])  # membership officers see writers, not publishers
        self.assertEqual(d["counts"]["ACTIVE"], 1)
        self.assertEqual(c.get(f"{S}/members/", {"ipi": "no"}).data["total"], 0)
        self.assertEqual(c.get(f"{S}/members/", {"q": IPI_A}).data["total"], 1)
        w = WipoName.objects.get(name_id=100)
        c.post(f"{S}/wipo/names/{w.id}/confirm/", {}, format="json")
        self.assertTrue(c.get(f"{S}/members/", {"wipo": "yes"}).data["results"][0]["wipo_linked"])
        det = c.get(f"{S}/applications/{self.a.id}/").data["wipo"]
        self.assertEqual((det["linked"], det["lines"], det["total"]), (True, 3, "425.75"))
        r = c.get(f"{S}/members/export.csv")
        self.assertIn("Chanda Composer", r.content.decode())
        self.assertNotIn("Copper Music", r.content.decode())
        self.assertEqual(cl(self.a.user).get(f"{S}/members/").status_code, 403)


class BrowseTests(TestCase):
    def setUp(self):
        self.fo = officer("FINANCE_OFFICER", email="fin@example.zm")
        sync.run(fake_wipo())

    def test_distribution_holders_and_statement(self):
        from apps.wipo.models import WipoDistribution

        c = cl(self.fo)
        d = WipoDistribution.objects.get(code="133-8-D")
        r = c.get(f"{S}/wipo/distributions/{d.id}/").data
        self.assertEqual((r["distribution"]["total"], r["distribution"]["holders"], r["total"]), ("165.75", 3, 3))
        self.assertEqual(r["results"][0]["full_name"], "Chanda Composer")  # largest first
        self.assertEqual(c.get(f"{S}/wipo/distributions/{d.id}/", {"q": "Banda"}).data["total"], 1)
        st = c.get(f"{S}/wipo/names/{r['results'][0]['name_id']}/statement/").data
        self.assertEqual([g["code"] for g in st["distributions"]], ["133-9-D", "133-8-D"])
        self.assertEqual(len(c.get(f"{S}/wipo/names/{r['results'][0]['name_id']}/statement/", {"distribution": d.id}).data["distributions"]), 1)
        self.assertEqual(c.get(f"{S}/wipo/names/", {"match": "ALL", "q": "Copper"}).data["total"], 1)


class MembersAndWorksTests(TestCase):
    def setUp(self):
        self.mo = officer("MEMBERSHIP_OFFICER")
        self.fo = officer("FINANCE_OFFICER", email="fin@example.zm")
        self.run = sync.run(fake_wipo())

    def test_only_open_zamcops_affiliations_become_members_with_details_and_works(self):
        from apps.wipo.models import WipoParty, WipoWork

        self.assertTrue(self.run.ok, self.run.error)
        # party 11 belongs to another society (its ZAMCOPS affiliation ended); party 13 is deleted
        self.assertEqual(sorted(WipoParty.objects.values_list("party_id", flat=True)), [10, 12])
        self.assertEqual((self.run.members, self.run.works), (2, 3))
        self.assertEqual(sorted(WipoWork.objects.values_list("work_id", flat=True)), [900, 901, 902])  # 905 has no member on it
        p = WipoParty.objects.get(party_id=10)
        self.assertEqual((p.society, p.ipi_base, p.status, str(p.affiliation_start), p.nationality), ("ZAMCOPS", "I-000000001-1", "", "1996-05-01", "0894"))
        self.assertEqual(p.addresses, [{"type": "Home", "text": "Plot 12, Kabwata, Lusaka"}])
        self.assertEqual({c["value"] for c in p.contacts}, {"0977000000", "chanda@example.zm"})
        w = WipoWork.objects.get(work_id=900)
        self.assertEqual((w.title, w.other_titles, w.iswc, w.main_id, w.status), ("Mwana Wanga", ["Mwana (alt)"], "T1234567890", "133-1-W", "VALID"))
        self.assertEqual(sorted((s.holder, s.role, s.right_type, str(s.share)) for s in w.shares.all()),
                         [("Chanda Composer", "C", "PER", "50.0000"), ("Joseph Banda", "A", "PER", "50.0000")])

    def test_staff_browse_member_and_work(self):
        from apps.wipo.models import WipoParty, WipoWork

        c = cl(self.fo)
        d = c.get(f"{S}/wipo/members/").data
        self.assertEqual((d["total"], d["counts"]["companies"], d["size"]), (2, 1, 50))
        row = next(r for r in d["results"] if r["party_id"] == 10)
        self.assertEqual((row["name"], row["ipi"], row["works"], row["international"]), ("Composer Chanda", IPI_A, 3, ["IPBN: I-000000001-1"]))
        self.assertEqual([n["main_id"] for n in row["names"]], ["133-100-N", "133-101-N"])
        for q in ("Copper", IPI_A, "133-101-N", "i-000000001-1", "0977000000"):
            self.assertEqual(c.get(f"{S}/wipo/members/", {"q": q}).data["total"], 1, q)
        self.assertEqual(c.get(f"{S}/wipo/members/", {"type": "L"}).data["results"][0]["party_id"], 12)
        self.assertEqual(c.get(f"{S}/wipo/members/", {"sort": "-name"}).data["results"][0]["party_id"], 12)
        m = c.get(f"{S}/wipo/members/{row['id']}/").data
        self.assertEqual((len(m["names"]), m["works"], m["history_total"]), (2, 3, "425.75"))
        self.assertEqual([(h["code"], h["total"]) for h in m["history"]], [("133-9-D", "300.00"), ("133-8-D", "125.75")])
        self.assertEqual(m["affiliations"][0], {"society": "ZAMCOPS", "start": "1996-05-01", "end": "", "signature": "1996-05-01", "share": "100.00", "territory": "+2WL"})
        # works register
        works = c.get(f"{S}/wipo/works/", {"party": row["id"]}).data
        self.assertEqual([x["title"] for x in works["results"]], ["Copperbelt", "Lusaka", "Mwana Wanga"])
        self.assertEqual(c.get(f"{S}/wipo/works/", {"party": row["id"], "role": "C"}).data["total"], 2)
        for q, n in (("mwana", 1), ("Mwana (alt)", 1), ("133-1-W", 1), ("T1234567890", 1), ("Banda", 1), ("133-120-N", 1), ("nothing", 0)):
            self.assertEqual(c.get(f"{S}/wipo/works/", {"q": q}).data["total"], n, q)
        self.assertEqual(c.get(f"{S}/wipo/works/", {"iswc": "no"}).data["total"], 2)
        w = c.get(f"{S}/wipo/works/{WipoWork.objects.get(work_id=900).id}/").data
        self.assertEqual((w["right_types"], w["totals"], w["dates"]), (["PER"], {"PER": "100.00"}, [{"type": "DECLARATION DATE", "date": "2019-08-20"}]))
        own = {o["holder"]: o for o in w["ownership"]}
        self.assertEqual((own["Chanda Composer"]["shares"], own["Chanda Composer"]["name_number"], own["Chanda Composer"]["member_id"]),
                         ({"PER": "50.00"}, "133-100-N", WipoParty.objects.get(party_id=10).id))
        self.assertIsNone(own["Joseph Banda"]["member_id"])
        self.assertEqual([h["code"] for h in w["history"]], ["133-8-D"])

    def test_corrections_are_recorded_not_written_to_wipo(self):
        from apps.wipo.models import WipoCorrection, WipoParty, WipoWork

        p = WipoParty.objects.get(party_id=10)
        w = WipoWork.objects.get(work_id=900)
        mo = cl(self.mo)
        self.assertEqual(mo.post(f"{S}/wipo/corrections/", {"kind": "PARTY", "id": p.id, "field": "email", "proposed_value": "chanda@example.zm"}, format="json").status_code, 409)  # unchanged
        self.assertEqual(mo.post(f"{S}/wipo/corrections/", {"kind": "PARTY", "id": p.id, "field": "bogus", "proposed_value": "x"}, format="json").status_code, 409)
        r = mo.post(f"{S}/wipo/corrections/", {"kind": "PARTY", "id": p.id, "field": "phone", "proposed_value": "0966111222", "reason": "Member called"}, format="json")
        self.assertEqual((r.status_code, r.data["current_value"], r.data["status"]), (201, "0977000000", "OPEN"))
        r2 = mo.post(f"{S}/wipo/corrections/", {"kind": "WORK", "id": w.id, "field": "title", "proposed_value": "Mwana Wanga (Remix)"}, format="json")
        self.assertEqual(r2.data["current_value"], "Mwana Wanga")
        # finance can look but not record
        self.assertEqual(cl(self.fo).post(f"{S}/wipo/corrections/", {"kind": "WORK", "id": w.id, "field": "iswc", "proposed_value": "T1"}, format="json").status_code, 403)
        self.assertEqual(cl(self.fo).get(f"{S}/wipo/corrections/").data["total"], 2)
        self.assertEqual(mo.get(f"{S}/wipo/members/", {"corrections": "open"}).data["total"], 1)
        self.assertEqual(mo.post(f"{S}/wipo/corrections/{r2.data['id']}/reject/", {}, format="json").status_code, 409)  # needs a reason
        self.assertEqual(mo.post(f"{S}/wipo/corrections/{r.data['id']}/done/", {"note": "Updated in WIPO Connect"}, format="json").data["status"], "DONE")
        self.assertEqual(mo.post(f"{S}/wipo/corrections/{r.data['id']}/done/").status_code, 409)
        # a re-sync keeps the copy as WIPO Connect has it, and keeps the corrections
        sync.run(fake_wipo())
        self.assertEqual(WipoCorrection.objects.count(), 2)
        self.assertEqual(WipoWork.objects.get(work_id=900).title, "Mwana Wanga")


class LinkAndWriteTests(TestCase):
    def setUp(self):
        self.mo = officer("MEMBERSHIP_OFFICER")
        self.run = sync.run(fake_wipo())

    def test_member_connects_with_a_code_when_their_name_matches(self):
        from django.core.cache import cache

        cache.clear()
        m = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Chanda Composer"))
        c = cl(m.user)
        self.assertEqual(c.get(f"{API}/me/wipo/").data, {"status": "none"})
        self.assertEqual(c.post(f"{API}/me/wipo/connect/", {"code": "133-999-N"}).status_code, 409)
        import re

        from django.core import mail

        r = c.post(f"{API}/me/wipo/connect/", {"code": "133-101-N"})
        self.assertEqual(r.data, {"status": "code_sent", "to": "c*****@e******.zm"}, r.data)
        self.assertEqual(WipoName.objects.get(name_id=100).match, WipoName.Match.NONE)  # nothing links before the code
        otp = re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)
        self.assertEqual(c.post(f"{API}/me/wipo/connect/", {"otp": "000000" if otp != "000000" else "111111"}).status_code, 409)
        # someone else cannot use this member's code
        other = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Intruder"))
        self.assertEqual(cl(other.user).post(f"{API}/me/wipo/connect/", {"otp": otp}).status_code, 409)
        r = c.post(f"{API}/me/wipo/connect/", {"otp": otp})
        self.assertEqual(r.data, {"status": "linked"}, r.data)
        m.refresh_from_db()
        self.assertTrue(m.existing_member)
        self.assertEqual(set(WipoName.objects.filter(party_id=10).values_list("match", flat=True)), {WipoName.Match.CONFIRMED})
        d = c.get(f"{API}/me/wipo/").data
        self.assertEqual((d["status"], d["record"]["names"][0]["main_id"], d["works"]["total"]), ("linked", "133-100-N", 3))
        # a member can ask for a correction to their own record; it waits for an officer
        r = c.post(f"{API}/me/wipo/corrections/", {"field": "birth_place", "proposed_value": "Kitwe"})
        self.assertEqual((r.status_code, r.data["status"]), (201, "OPEN"))

    def test_no_email_on_the_record_waits_for_an_officer_and_does_not_reveal_it(self):
        from django.core.cache import cache

        cache.clear()
        m = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Someone Else"))
        r = cl(m.user).post(f"{API}/me/wipo/connect/", {"code": "133-120-N"})
        self.assertEqual(r.data, {"status": "pending"})
        self.assertEqual(cl(m.user).get(f"{API}/me/wipo/").data, {"status": "pending"})
        self.assertEqual(WipoName.objects.get(name_id=120).match, WipoName.Match.SUGGESTED)

    def test_member_opens_their_account_with_ipi_and_an_emailed_code(self):
        import re

        from django.core import mail
        from django.core.cache import cache

        cache.clear()
        anon = APIClient()
        self.assertEqual(anon.post(f"{API}/open-account/", {"code": "00000000000"}).status_code, 409)
        r = anon.post(f"{API}/open-account/", {"code": IPI_A})
        self.assertEqual(r.data, {"method": "email", "to": "c*****@e******.zm"}, r.data)
        self.assertEqual(mail.outbox[0].to, ["chanda@example.zm"])
        otp = re.search(r"\b(\d{6})\b", mail.outbox[0].body).group(1)
        bad_ = anon.post(f"{API}/open-account/finish/", {"code": IPI_A, "otp": "000000" if otp != "000000" else "111111", "password": "a-long-passw0rd!", "consent": True})
        self.assertEqual(bad_.status_code, 409)
        r = anon.post(f"{API}/open-account/finish/", {"code": IPI_A, "otp": otp, "password": "a-long-passw0rd!", "consent": True})
        self.assertEqual(r.status_code, 200, r.data)
        m = Member.objects.get(email="chanda@example.zm")
        self.assertEqual((m.ipi_number, m.legacy_import, m.existing_member, m.status), (IPI_A, True, True, Member.Status.PENDING_PAYMENT))
        self.assertTrue(m.user.check_password("a-long-passw0rd!"))
        self.assertEqual(set(WipoName.objects.filter(party_id=10).values_list("member_id", "match")), {(m.id, WipoName.Match.CONFIRMED)})
        # the code works once; the account is now taken
        self.assertEqual(APIClient().post(f"{API}/open-account/", {"code": "133-100-N"}).status_code, 409)

    def test_no_email_in_wipo_sends_the_member_to_the_office(self):
        from django.core.cache import cache

        cache.clear()
        self.assertEqual(APIClient().post(f"{API}/open-account/", {"code": "133-120-N"}).data, {"method": "office"})

    def test_officer_link_fills_the_member_ipi(self):
        from apps.wipo import services as ws

        m = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Someone"))
        Member.objects.filter(pk=m.pk).update(ipi_number="")
        m.refresh_from_db()
        ws.confirm(WipoName.objects.get(name_id=101), self.mo, m)
        m.refresh_from_db()
        self.assertEqual(m.ipi_number, IPI_A)

    def test_ipi_with_a_bad_check_digit_still_suggests_a_match(self):
        from apps.wipo.sync import suggest_matches

        m = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Copper Owner"))
        WipoName.objects.filter(name_id=120).update(ipi="00099999999")
        Member.objects.filter(pk=m.pk).update(ipi_number="099999999")
        self.assertGreaterEqual(suggest_matches(), 1)
        self.assertEqual((WipoName.objects.get(name_id=120).member_id, WipoName.objects.get(name_id=120).match_note), (m.id, "Same IPI name number"))

    def test_officer_edit_writes_into_wipo_connect_when_enabled(self):
        from unittest import mock

        from apps.wipo.models import WipoCorrection, WipoParty

        p = WipoParty.objects.get(party_id=10)
        c = cl(self.mo)
        # switched off: the edit is kept as an open correction
        r = c.post(f"{S}/wipo/edit/", {"kind": "PARTY", "id": p.id, "field": "birth_place", "value": "Ndola"})
        self.assertEqual((r.status_code, r.data["status"], r.data["written"]), (201, "OPEN", False))
        with override_settings(WIPO_WRITE_ENABLED=True), mock.patch("apps.wipo.writer.write", return_value="Kabwe") as w:
            meta = c.get(f"{S}/wipo/members/{p.id}/").data
            self.assertTrue(meta["write_enabled"])
            self.assertTrue(next(f for f in meta["editable"] if f["code"] == "birth_place")["direct"])
            r = c.post(f"{S}/wipo/edit/", {"kind": "PARTY", "id": p.id, "field": "birth_place", "value": "Kabwe"})
            self.assertEqual((r.status_code, r.data["status"], r.data["written"]), (201, "DONE", True), r.data)
            w.assert_called_once()
            self.assertEqual(WipoParty.objects.get(pk=p.pk).birth_place, "Kabwe")
            # an open correction can be applied straight into WIPO Connect
            w.return_value = "Ndola"
            open_c = WipoCorrection.objects.get(status="OPEN")
            r = c.post(f"{S}/wipo/corrections/{open_c.id}/apply/")
            self.assertEqual((r.data["status"], r.data["written"]), ("DONE", True), r.data)
            self.assertEqual(WipoParty.objects.get(pk=p.pk).birth_place, "Ndola")
            # a field the portal cannot write stays a correction
            r = c.post(f"{S}/wipo/edit/", {"kind": "PARTY", "id": p.id, "field": "address", "value": "Plot 1"})
            self.assertEqual(r.data["status"], "OPEN")

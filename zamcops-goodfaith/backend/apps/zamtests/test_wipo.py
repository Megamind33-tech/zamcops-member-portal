"""WIPO Connect link: copying names and closed statements (read-only), matching members, members ticking received or claiming, finance deciding."""
import sqlite3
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
CREATE TABLE name (id_name INTEGER PRIMARY KEY, fk_interested_party INTEGER, name TEXT, first_name TEXT, ipi_name_nr TEXT, deleted INTEGER);
CREATE TABLE distribution_status (id_distribution_status INTEGER PRIMARY KEY, code TEXT);
CREATE TABLE distribution (id_distribution INTEGER PRIMARY KEY, fk_status INTEGER, code TEXT, name TEXT, start_date TEXT, end_date TEXT, closed_date TEXT);
CREATE TABLE role (id_role INTEGER PRIMARY KEY, code TEXT);
CREATE TABLE work_allocation_share (id_work_allocation_share INTEGER PRIMARY KEY, fk_distribution INTEGER, fk_name INTEGER, fk_work INTEGER, fk_role INTEGER, sum_amount REAL, estimated_amount REAL, amount_type TEXT);
CREATE TABLE identifier (id_identifier INTEGER PRIMARY KEY, code TEXT);
CREATE TABLE work_identifier (fk_work INTEGER, fk_identifier INTEGER, value TEXT);
CREATE TABLE title (id_title INTEGER PRIMARY KEY, fk_type INTEGER, fk_work INTEGER, description TEXT);
INSERT INTO distribution_status VALUES (2,'CLOSED'),(3,'DELETED'),(8,'DONE');
INSERT INTO role VALUES (1,'A'),(6,'C'),(8,'E');
INSERT INTO identifier VALUES (25,'ISWC');
INSERT INTO interested_party VALUES (10,'N',0),(11,'N',0),(12,'L',0),(13,'N',1);
INSERT INTO name VALUES (100,10,'Composer','Chanda','00012345624',0),(101,10,'Chanda C','',NULL,0),(110,11,'Banda','Joseph',NULL,0),(120,12,'Copper Music Ltd','',NULL,0),(130,13,'Gone','X',NULL,0);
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
        self.assertEqual((d["names"], d["lines"], d["last_run"]["ok"]), (4, 5, True))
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

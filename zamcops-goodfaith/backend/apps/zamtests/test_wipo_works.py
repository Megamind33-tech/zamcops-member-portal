"""Writing a work's titles, writers and shares into WIPO Connect. The tables are laid out as on the ZAMCOPS server.
Runs on SQLite; set WIPO_TEST_DB=mysql://root@/x?unix_socket=… to run the same tests on a real MySQL or MariaDB."""
import os
import re
import sqlite3
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.memberships.models import Member
from apps.wipo import kyc, sync, writer
from apps.wipo.models import KycRecord, WipoCorrection, WipoName, WipoParty, WipoShare, WipoWork
from apps.wipo.source import Source, open_source
from apps.zcore.models import Notification

from .helpers import activate, make_member
from .test_staff_api import S, cl, officer

TABLES = {
    "work_status": "id_work_status {pk}, code varchar(45)",
    "work": "id_work {pk}, fk_status bigint, user_update varchar(250), date_update datetime, last_update datetime, main_id varchar(50) NOT NULL, deleted bit(1) NOT NULL, dummy bit(1) NOT NULL, fl_refresh_ctx bit(1), fl_refresh_solr_index bit(1)",
    "title": "id_title {pk}, fk_type bigint, description varchar(500) NOT NULL, language varchar(40), user_insert varchar(250), date_insert datetime, user_update varchar(250), date_update datetime, fk_work bigint, subtitle varchar(255)",
    "identifier": "id_identifier {pk}, code varchar(45)",
    "work_identifier": "id_work_identifier {pk}, fk_work bigint, fk_identifier bigint, value varchar(255)",
    "name": "id_name {pk}, fk_interested_party bigint, name varchar(255), deleted bit(1)",
    "role": "id_role {pk}, code varchar(45)",
    "right_type": "id_right_type {pk}, code varchar(45)",
    "ownership_view": "id_ownership_view {pk}, fk_work bigint NOT NULL, territory_formula varchar(1024)",
    "ownership_view_name": "id_ownership_view_name {pk}, fk_ownership_view bigint, fk_name bigint, fk_role bigint, is_publisher bit(1), creator_ref_index bigint, ref_index bigint NOT NULL",
    "ownership_view_name_share": "id_ownership_view_name_share {pk}, fk_ownership_view_name bigint, fk_right_type bigint, share_value decimal(26,6)",
    "interested_party": "id_interested_party {pk}, type varchar(1)",
    "contact": "id_contact {pk}, contact_type varchar(20), value varchar(255), phone_number varchar(255), email varchar(255), contact_name varchar(255)",
    "interested_party_contact": "fk_interested_party bigint, fk_contact bigint",
    "territory": "id_territory {pk}, code varchar(20) NOT NULL, fk_type bigint, start_date date, end_date date, managed_by_cmo bit(1)",
    "interested_party_territory": "id_interested_party_territory {pk}, fk_interested_party bigint NOT NULL, fk_territory bigint NOT NULL, start_date datetime, end_date datetime, "
                                  "user_insert varchar(255), date_insert datetime, user_update varchar(255), date_update datetime",
    "ownership_additional_field": "id_ownership_additional_field {pk}, fk_ownership_view_name bigint",
    "contextual_view": "id_contextual_view {pk}, fk_work bigint, territory_formula varchar(255)",
    "contextual_view_detail": "id_contextual_view_detail {pk}, fk_contextual_view bigint, fk_name bigint",
    "contextual_view_share": "id_contextual_view_share {pk}, fk_contextual_view_detail bigint, right_category_code varchar(45), share_value decimal(26,6)",
}
ROWS = """
INSERT INTO work_status VALUES (5,'VALID'),(18,'SHARED');
INSERT INTO work (id_work, fk_status, main_id, deleted, dummy, fl_refresh_ctx, fl_refresh_solr_index) VALUES (900,5,'133-900-W',0,0,0,0),(901,5,'133-901-W',0,0,0,0);
INSERT INTO title (id_title, fk_type, description, fk_work) VALUES (1,221,'Mwana',900),(2,216,'Child',900),(3,221,'Other work',901),(4,221,'x',902);
INSERT INTO interested_party VALUES (10,'N'),(11,'N'),(12,'N');
INSERT INTO territory (id_territory, code) VALUES (245,'0894'),(246,'0716');
INSERT INTO interested_party_territory (id_interested_party_territory, fk_interested_party, fk_territory) VALUES (1,11,246);
INSERT INTO identifier VALUES (1,'ISWC');
INSERT INTO contact VALUES (1,'HEMAIL','other@example.zm',NULL,NULL,NULL);
INSERT INTO interested_party_contact VALUES (11,1);
INSERT INTO name VALUES (100,10,'SAMPLE',0),(110,11,'TESTER',0),(120,12,'WRITER',0),(130,13,'GONE',1);
INSERT INTO role VALUES (1,'A'),(6,'C'),(7,'CA'),(8,'E');
INSERT INTO right_type VALUES (1,'MEC'),(2,'PER');
INSERT INTO ownership_view VALUES (1,900,'+2WL');
INSERT INTO ownership_view_name VALUES (1,1,100,6,NULL,NULL,1),(2,1,110,1,NULL,NULL,2);
INSERT INTO ownership_view_name_share VALUES (1,1,1,72.5),(2,1,2,72.5),(3,2,1,27.5),(4,2,2,27.5);
INSERT INTO contextual_view VALUES (1,900,'+ZM');
INSERT INTO contextual_view_detail VALUES (1,1,100),(2,1,110);
INSERT INTO contextual_view_share VALUES (1,1,'MEC',72.5),(2,1,'PER',72.5),(3,2,'MEC',27.5),(4,2,'PER',27.5)"""


class Cursor:
    """SQLite spoken to as if it were MySQL."""

    def __init__(self, cur):
        self.cur = cur

    def execute(self, sql, params=()):
        if "information_schema" in sql:
            cols = self.cur.execute(f"PRAGMA table_info({params[0]})").fetchall()
            one = "is_nullable" not in sql
            rows = [(c[1],) if one else (c[1], "NO" if c[3] else "YES", c[4], "auto_increment" if c[5] else "") for c in cols]
            self.fetchall = lambda: rows
            return
        self.__dict__.pop("fetchall", None)
        if re.match(r"ROLLBACK|SET SESSION|START", sql):
            return
        self.cur.execute(sql.replace("%s", "?").replace(" FOR UPDATE", "").replace("NOW()", "datetime('now')"), [str(p) if isinstance(p, Decimal) else p.isoformat() if hasattr(p, "isoformat") else p for p in params])

    def __getattr__(self, k):
        return getattr(self.cur, k)


class Lite:
    def __init__(self, conn):
        self.conn = conn

    def cursor(self):
        return Cursor(self.conn.cursor())

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def close(self):
        pass


@override_settings(WIPO_WRITE_ENABLED=True, WIPO_DB_URL=os.environ.get("WIPO_TEST_DB", ""))
class WipoWorkWriteTests(TestCase):
    def setUp(self):
        real = os.environ.get("WIPO_TEST_DB")
        if real:
            src = writer._open()
            opened = open_source
        else:
            lite = Lite(sqlite3.connect(":memory:"))
            src, opened = Source(lite), lambda: Source(lite)
        p = mock.patch("apps.wipo.writer.open_source", side_effect=opened)
        p.start()
        self.addCleanup(p.stop)
        cur = src.conn.cursor()
        for t, cols in TABLES.items():
            cur.execute(f"DROP TABLE IF EXISTS {t}")
            cur.execute(f"CREATE TABLE {t} ({cols.format(pk='bigint NOT NULL AUTO_INCREMENT PRIMARY KEY' if real else 'INTEGER PRIMARY KEY')})")
        for s in ROWS.split(";\n"):
            cur.execute(s)
        src.conn.commit()
        src.close()
        self.opened = opened

        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name="Chanda Sample"))
        self.c, self.ro = cl(self.m.user), cl(officer("REPERTOIRE_OFFICER"))
        WipoParty.objects.create(party_id=10, sort_name="SAMPLE CHANDA", main_id="133-10-R")
        for nid, name, first in ((100, "SAMPLE", "CHANDA"), (110, "TESTER", "BWALYA"), (120, "WRITER", "MUTALE"), (130, "GONE", "MULENGA")):
            WipoName.objects.create(name_id=nid, party_id=nid // 10, name=name, first_name=first, main_id=f"133-{nid}-N", ipi=f"00000000{nid}")
        WipoName.objects.filter(name_id=100).update(member=self.m, match="CONFIRMED")
        self.w = WipoWork.objects.create(work_id=900, title="Mwana", main_id="133-900-W", other_titles=["Child"], status="VALID")
        for nid, holder, role, pct in ((100, "Chanda Sample", "C", "72.5"), (110, "Bwalya Tester", "A", "27.5")):
            for right in ("MEC", "PER"):
                WipoShare.objects.create(work=self.w, name_id=nid, party_id=nid // 10, holder=holder, role=role, right_type=right, share=Decimal(pct))

    def test_an_officer_adds_an_email_to_someone_who_has_none(self):
        p = WipoParty.objects.get(party_id=10)
        mo = cl(officer("MEMBERSHIP_OFFICER", email="mo@example.zm"))
        edit = lambda v: mo.post(f"{S}/wipo/edit/", {"kind": "PARTY", "id": p.id, "field": "email", "value": v}, format="json")  # noqa: E731
        self.assertEqual(edit("not an address").status_code, 409)
        sql = "SELECT c.email FROM interested_party_contact i JOIN contact c ON c.id_contact = i.fk_contact WHERE i.fk_interested_party = 10"
        for address in ("New@Example.zm", "newer@example.zm"):  # added, then changed in place
            r = edit(address)
            self.assertEqual((r.status_code, r.data["written"]), (201, True), r.data)
            self.assertEqual([x[0] for x in self.rows(sql)], [address.lower()])
        p.refresh_from_db()
        self.assertEqual([c["value"] for c in p.contacts], ["newer@example.zm"])
        self.assertNotIn(p.id, [x["id"] for x in mo.get(f"{S}/mailings/people/", {"show": "no_email"}).data["results"]])

    def rows(self, sql):
        src = self.opened()
        try:
            return [tuple(r.values()) for r in src.rows(sql)]
        finally:
            src.close()

    def held(self):
        got = self.rows("SELECT n.fk_name a, r.code b, t.code c, s.share_value d FROM ownership_view_name n JOIN role r ON r.id_role = n.fk_role JOIN ownership_view_name_share s "
                        "ON s.fk_ownership_view_name = n.id_ownership_view_name JOIN right_type t ON t.id_right_type = s.fk_right_type ORDER BY n.fk_name, t.code")
        return [(a, b, c, float(d)) for a, b, c, d in got]

    def flags(self):
        return [writer._on(x) for x in self.rows("SELECT fl_refresh_ctx, fl_refresh_solr_index FROM work WHERE id_work = 900")[0]]

    def edit(self, field, value):
        return self.ro.post(f"{S}/wipo/edit/", {"kind": "WORK", "id": self.w.pk, "field": field, "value": value}, format="json")

    def sharing(self):
        return sorted(self.ro.get(f"{S}/wipo/works/{self.w.pk}/").data["sharing"]["rows"], key=lambda r: r["name_id"])

    BOTH = staticmethod(lambda p: {"MEC": p, "PER": p})

    def test_an_approved_request_is_written_and_watched_until_wipo_connect_pays_on_it(self):
        rows = self.sharing()
        rows[0]["shares"], rows[1]["shares"] = self.BOTH("50"), self.BOTH("30")
        rows.append({"name": "Mutale Writer", "number": "133-120-N", "role": "CA", "shares": self.BOTH("20")})
        r = self.c.post(f"/api/zam/me/wipo/works/{self.w.pk}/", {"changes": {"shares": rows, "other_titles": "Child\nMwana Remix"}}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(len(self.held()), 4)  # nothing until an officer agrees
        for x in WipoCorrection.objects.all():
            r = self.ro.post(f"{S}/wipo/corrections/{x.pk}/apply/")
            self.assertEqual((r.status_code, r.data.get("written")), (200, True), r.data)
        self.assertEqual(self.held(), [(100, "C", "MEC", 50), (100, "C", "PER", 50), (110, "A", "MEC", 30), (110, "A", "PER", 30), (120, "CA", "MEC", 20), (120, "CA", "PER", 20)])
        self.assertEqual(self.rows("SELECT fk_type, description FROM title WHERE fk_work = 900 ORDER BY id_title"), [(221, "Mwana"), (216, "Child"), (216, "Mwana Remix")])
        self.assertEqual(self.flags(), [True, True])
        self.w.refresh_from_db()
        self.assertEqual((self.w.other_titles, self.w.shares.count()), (["Child", "Mwana Remix"], 6))
        self.assertEqual(Notification.objects.filter(user=self.m.user, title="Your change was made").count(), 2)

        x = WipoCorrection.objects.get(field="shares")
        src = self.opened()
        sync.check_recalculated(src)
        x.refresh_from_db()
        self.assertIsNone(x.recalculated_at)  # still paying on the old shares
        self.assertEqual(self.ro.get(f"{S}/overview/").data["shares_late"], 0)
        WipoCorrection.objects.filter(pk=x.pk).update(closed_at=x.closed_at.replace(year=x.closed_at.year - 1))
        self.assertEqual(self.ro.get(f"{S}/overview/").data["shares_late"], 1)
        self.assertEqual(self.ro.get(f"{S}/wipo/corrections/?status=LATE").data["total"], 1)
        src.close()

        w = writer._open()  # WIPO Connect does its part
        cur = w.conn.cursor()
        for sql in ("UPDATE contextual_view_share SET share_value = 50 WHERE fk_contextual_view_detail = 1", "UPDATE contextual_view_share SET share_value = 30 WHERE fk_contextual_view_detail = 2",
                    "INSERT INTO contextual_view_detail VALUES (3,1,120)", "INSERT INTO contextual_view_share VALUES (5,3,'PER',20),(6,3,'MEC',20)", "UPDATE work SET fl_refresh_ctx = 0"):
            cur.execute(sql)
        w.conn.commit()
        w.close()
        src = self.opened()
        sync.check_recalculated(src)
        src.close()
        x.refresh_from_db()
        self.assertIsNotNone(x.recalculated_at)

    def test_someone_is_taken_off_and_a_role_is_changed(self):
        rows = self.sharing()[:1]
        rows[0].update(role="CA", shares=self.BOTH("100"))
        r = self.edit("shares", rows)
        self.assertEqual((r.status_code, r.data["recalculating"]), (201, True), r.data)
        self.assertEqual(self.held(), [(100, "CA", "MEC", 100), (100, "CA", "PER", 100)])
        self.assertEqual(self.rows("SELECT COUNT(*) AS n FROM ownership_view_name_share"), [(2,)])

    def test_nothing_is_written_when_wipo_connect_has_moved_on(self):
        w = writer._open()
        w.conn.cursor().execute("UPDATE ownership_view_name_share SET share_value = 70 WHERE id_ownership_view_name_share = 1")
        w.conn.commit()
        w.close()
        before, rows = self.held(), self.sharing()
        rows[0]["shares"], rows[1]["shares"] = self.BOTH("50"), self.BOTH("50")
        r = self.edit("shares", rows)
        self.assertEqual(r.status_code, 409)
        self.assertIn("have changed", str(r.data))
        self.assertEqual((self.held(), self.flags(), WipoCorrection.objects.count()), (before, [False, False], 0))

    def test_people_are_never_guessed(self):
        before = self.held()
        for person, why in (({"name": "Mutale Writer"}, "not linked"), ({"name": "Someone Else", "number": "133-120-N"}, "does not belong"), ({"name": "Mulenga Gone", "number": "133-130-N"}, "no longer")):
            rows = self.sharing()
            rows[1] = {**person, "role": "A", "shares": self.BOTH("27.5")}
            r = self.edit("shares", rows)
            self.assertEqual(r.status_code, 409)
            self.assertIn(why, str(r.data))
        rows = self.sharing()
        rows[1]["role"] = "E"
        self.assertIn("publisher", str(self.edit("shares", rows).data))
        self.assertEqual(self.held(), before)

    def test_a_shared_work_or_one_with_several_views_is_left_to_wipo_connect(self):
        for sql in ("INSERT INTO ownership_view VALUES (2,900,'+US')", "UPDATE work SET fk_status = 18"):
            w = writer._open()
            w.conn.cursor().execute(sql)
            w.conn.commit()
            w.close()
            rows = self.sharing()
            rows[0]["shares"], rows[1]["shares"] = self.BOTH("50"), self.BOTH("50")
            self.assertEqual(self.edit("shares", rows).status_code, 409)

    def test_an_old_request_is_not_written_over_newer_shares(self):
        rows = self.sharing()
        rows[0]["shares"], rows[1]["shares"] = self.BOTH("10"), self.BOTH("90")
        self.c.post(f"/api/zam/me/wipo/works/{self.w.pk}/", {"changes": {"shares": rows}}, format="json")
        rows[0]["shares"], rows[1]["shares"] = self.BOTH("60"), self.BOTH("40")
        self.assertEqual(self.edit("shares", rows).status_code, 201)
        x = WipoCorrection.objects.get(status="OPEN")
        self.assertIn("has changed since", str(self.ro.post(f"{S}/wipo/corrections/{x.pk}/apply/").data))
        self.assertEqual(self.held()[0], (100, "C", "MEC", 60))

    def test_title_iswc_and_clearing_other_titles(self):
        self.assertEqual(self.edit("title", "Mwana Wanga").status_code, 201)
        self.assertEqual(self.edit("iswc", "T0345246801").status_code, 201)  # it had none: the row is added
        self.assertEqual(self.edit("other_titles", "").status_code, 201)
        self.assertEqual(self.rows("SELECT fk_type, description FROM title WHERE fk_work = 900"), [(221, "Mwana Wanga")])
        self.assertEqual(self.rows("SELECT fk_work, value FROM work_identifier"), [(900, "T0345246801")])
        self.assertEqual(self.flags(), [False, True])

    def nations(self):
        return [tuple(r) for r in self.rows("SELECT pt.fk_interested_party, t.code FROM interested_party_territory pt JOIN territory t ON t.id_territory = pt.fk_territory ORDER BY pt.fk_interested_party")]

    def answer(self, party_id, nationality, **kw):
        party, _ = WipoParty.objects.get_or_create(party_id=party_id, defaults={"sort_name": f"P{party_id}"})
        return KycRecord.objects.create(fingerprint=f"n{party_id}{nationality}", party=party, last_name="Sample", nationality=nationality, **kw)

    def test_a_kyc_form_writes_the_nationality(self):
        first = kyc.apply(self.answer(10, "ZAMBIAN "))
        self.assertEqual((first.wipo_error, self.nations()), ("", [(10, "0894"), (11, "0716")]))
        self.assertIn({"where": "wipo", "field": "nationality", "old": "", "new": "Zambian"}, first.changes)
        self.assertEqual(kyc.from_wipo(WipoParty.objects.get(party_id=10))["nationality"], "Zambian")
        self.assertEqual(kyc.apply(self.answer(11, "Zambia")).changes, [{"where": "wipo", "field": "nationality", "old": "Zimbabwean", "new": "Zambian"}])
        self.assertEqual(self.nations(), [(10, "0894"), (11, "0894")])  # changed, not added twice
        self.assertIn("could not tell", kyc.apply(self.answer(12, "Congolese")).wipo_error)
        self.assertIn("no single entry", kyc.apply(self.answer(12, "Kenyan")).wipo_error)
        self.assertEqual(len(self.nations()), 2)

    def test_forms_applied_earlier_only_fill_a_blank(self):
        for pid, said in ((10, "Zambian"), (11, "Zambian"), (12, "Zambian/British")):
            self.answer(pid, said, status="APPLIED")
        out = StringIO()
        call_command("kyc_nationality", stdout=out)
        self.assertIn("Would be written: 2", out.getvalue())
        self.assertEqual(self.nations(), [(11, "0716")])
        call_command("kyc_nationality", "--write", stdout=out)
        self.assertIn("\nWritten: 1\nAlready the same: 0\nDifferent, left as it is: 1\nCountry not clear on the form: 1\nFailed: 0", out.getvalue())
        self.assertEqual(self.nations(), [(10, "0894"), (11, "0716")])
        call_command("kyc_nationality", "--write", stdout=out)
        self.assertTrue(out.getvalue().endswith("Written: 0\nAlready the same: 1\nDifferent, left as it is: 1\nCountry not clear on the form: 1\nFailed: 0\n"))

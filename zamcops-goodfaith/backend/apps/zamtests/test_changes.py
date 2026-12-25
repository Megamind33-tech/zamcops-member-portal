"""Works of a member: seen by them and by officers, corrected on request or by an officer."""
from decimal import Decimal

from django.core import mail
from django.test import TestCase
from django.utils import timezone

from apps.memberships.models import Member
from apps.repertoire import services as svc
from apps.repertoire.models import Work
from apps.wipo.models import WipoCorrection, WipoName, WipoParty, WipoShare, WipoWork
from apps.zcore.models import Notification

from .helpers import activate, make_member
from .test_staff_api import S, cl, officer, work_for

API = "/api/zam"


class ChangeTests(TestCase):
    def setUp(self):
        self.m = self.active("Chanda Sample")
        self.other = self.active("Bwalya Sample")
        self.c, self.ro, self.mo = cl(self.m.user), cl(officer("REPERTOIRE_OFFICER")), cl(officer("MEMBERSHIP_OFFICER"))
        WipoParty.objects.create(party_id=10, sort_name="SAMPLE CHANDA", main_id="133-10-R")
        WipoName.objects.create(name_id=10, party_id=10, name="SAMPLE", first_name="CHANDA", member=self.m, match="CONFIRMED")
        self.w = WipoWork.objects.create(work_id=900, title="Mwana", main_id="133-900-W", other_titles=["Child"], status="VALID")
        for right in ("PR", "MR"):
            WipoShare.objects.create(work=self.w, name_id=10, party_id=10, holder="CHANDA SAMPLE", role="CA", right_type=right, share=100)

    def active(self, name):
        return activate(make_member("COMPOSER", Member.Status.DRAFT, legal_name=name))

    def song(self):
        w = work_for(self.m, [(svc.party_for_member(self.m), Decimal(60)), (svc.party_for_member(self.other), Decimal(40))], title="Lelo")
        svc.approve_work(w, officer("PUBLISHER_OFFICER"), "seen")
        w.refresh_from_db()
        return w

    def test_the_owner_sees_a_held_work_and_asks_for_changes(self):
        url = f"{API}/me/wipo/works/{self.w.pk}/"
        d = self.c.get(url).data
        self.assertEqual((d["title"], d["sharing"]["rights"], d["sharing"]["rows"][0]["shares"], d["can_ask"]), ("Mwana", ["MR", "PR"], {"MR": "100.00", "PR": "100.00"}, True))
        rows = [{"name": "CHANDA SAMPLE", "role": "CA", "shares": {"PR": "60", "MR": "60"}}, {"name": "Bwalya Sample", "role": "A", "shares": {"PR": "30", "MR": "40"}}]
        r = self.c.post(url, {"changes": {"shares": rows}}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertIn("PR shares add up to 90", str(r.data))
        rows[1]["shares"]["PR"] = "40"
        r = self.c.post(url, {"changes": {"title": "Mwana Wanga", "shares": rows, "other_titles": "Child"}, "reason": "My letter says so"}, format="json")
        self.assertEqual((r.status_code, len(r.data["requests"])), (201, 2))  # the other title was not different
        self.c.post(url, {"changes": {"title": "Mwana Wandi"}}, format="json")  # asking again replaces the first
        self.assertEqual(list(WipoCorrection.objects.filter(field="title").values_list("proposed_value", flat=True)), ["Mwana Wandi"])
        self.assertEqual(self.c.post(url, {"changes": {"title": "Mwana"}}, format="json").status_code, 409)
        self.assertEqual(self.c.post(url, {"changes": {"status": "VALID"}}, format="json").status_code, 409)
        self.w.refresh_from_db()
        self.assertEqual(self.w.title, "Mwana")  # nothing changes until ZAMCOPS says so
        WipoShare.objects.create(work=self.w, name_id=11, party_id=None, holder="UNKNOWN", role="A", right_type="PR", share=0)
        self.assertEqual(cl(self.other.user).get(url).status_code, 404)  # no record linked, and a share without an owner is nobody's
        self.assertEqual(self.ro.get(f"{S}/overview/").data["changes_asked"], 2)

    def test_the_owner_hears_the_answer(self):
        self.c.post(f"{API}/me/wipo/works/{self.w.pk}/", {"changes": {"iswc": "T-034.524.680-1"}}, format="json")
        x = self.ro.get(f"{S}/wipo/corrections/?status=ASKED").data["results"][0]
        self.assertTrue(x["asked"])
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.ro.post(f"{S}/wipo/corrections/{x['id']}/reject/", {"note": "That number is for another song"}, format="json").status_code, 200)
        n = Notification.objects.filter(user=self.m.user, title="Your change was not made").get()
        self.assertIn("another song", n.body)
        self.assertEqual(n.url, f"/wipo/works/{self.w.pk}")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.ro.get(f"{S}/overview/").data["changes_asked"], 0)

    def test_someone_who_has_not_paid_can_look_but_not_ask(self):
        Member.objects.filter(pk=self.m.pk).update(status="PENDING_PAYMENT")
        url = f"{API}/me/wipo/works/{self.w.pk}/"
        self.assertFalse(self.c.get(url).data["can_ask"])
        self.assertEqual(self.c.post(url, {"changes": {"title": "X"}}, format="json").status_code, 403)

    def test_an_officer_corrects_the_shares_of_a_held_work(self):
        rows = [{"name": "CHANDA SAMPLE", "role": "CA", "shares": {"PR": "50", "MR": "50"}}, {"name": "New Person", "role": "C", "shares": {"PR": "50", "MR": "50"}}]
        r = self.ro.post(f"{S}/wipo/edit/", {"kind": "WORK", "id": self.w.pk, "field": "shares", "value": rows}, format="json")
        self.assertEqual((r.status_code, r.data["status"], r.data["asked"]), (201, "OPEN", False), r.data)
        self.assertIn("New Person, Composer: ", r.data["proposed_value"])

    def test_a_song_is_changed_when_an_officer_agrees(self):
        w = self.song()
        url = f"{API}/works/{w.pk}/changes/"
        row = self.c.get(url).data["sharing"]["rows"]
        self.assertEqual([r["shares"]["Share"] for r in row], ["60.00", "40.00"])
        row[0]["shares"]["Share"], row[1]["shares"]["Share"] = "50", "30"
        row.append({"name": "Someone Outside", "role": "AUTHOR", "shares": {"Share": "20"}})
        self.assertEqual(self.c.post(url, {"changes": {"title": "Lelo Lyonse", "shares": row, "language": "Bemba"}}, format="json").status_code, 201)
        asked = {x["field"]: x for x in self.ro.get(f"{S}/wipo/corrections/?status=ASKED").data["results"]}
        self.assertEqual(set(asked), {"title", "shares", "language"})
        self.assertEqual(self.mo.get(f"{S}/wipo/corrections/?status=ASKED").data["total"], 0)  # songs follow the Works page
        self.assertEqual(self.ro.post(f"{S}/wipo/corrections/{asked['title']['id']}/apply/").status_code, 404)
        for x in asked.values():
            r = self.ro.post(f"{S}/works/{w.pk}/changes/{x['id']}/apply/")
            self.assertEqual(r.status_code, 200, r.data)
        w.refresh_from_db()
        self.assertEqual((w.title, w.title_key, w.language, w.status), ("Lelo Lyonse", "lelo lyonse", "Bemba", "APPROVED"))
        now = {c.holder.name: (c.percentage, c.verification) for c in w.claims.all() if c.is_current}
        self.assertEqual(now, {"Chanda Sample": (Decimal(50), "VERIFIED"), "Bwalya Sample": (Decimal(30), "VERIFIED"), "Someone Outside": (Decimal(20), "VERIFIED")})
        self.assertEqual(w.claims.filter(superseded_at__isnull=False).count(), 2)  # the old shares stay on record
        self.assertEqual(svc.reconcile(w)["status"], "complete")
        self.assertTrue(Notification.objects.filter(user=self.other.user, title="The shares on a song were changed").exists())
        self.assertEqual(Notification.objects.filter(user=self.m.user, title="Your change was made").count(), 3)

    def test_an_officer_changes_an_approved_song_at_once(self):
        w = self.song()
        url = f"{S}/works/{w.pk}/changes/"
        self.assertEqual(self.mo.post(url, {"field": "title", "value": "X"}, format="json").status_code, 403)
        r = self.ro.post(url, {"field": "other_titles", "value": "One\nTwo", "reason": "Letter"}, format="json")
        self.assertEqual((r.status_code, r.data["other_titles"], r.data["corrections"][0]["status"]), (200, ["One", "Two"], "DONE"))
        rows = r.data["sharing"]["rows"]
        third = self.active("Mutale Sample")
        rows[1] = {"name": "x", "number": third.member_number, "role": "ARRANGER", "shares": {"Share": "40"}}
        r = self.ro.post(url, {"field": "shares", "value": rows}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual({c.party.member_id for c in w.contributions.all()}, {self.m.pk, third.pk})
        self.assertEqual(w.claims.filter(superseded_at=None).count(), 2)
        for bad in ([{**rows[0], "shares": {"Share": "NaN"}}], [], "x", [{**rows[0], "party": 99999}], [{"name": "Abc", "number": "NOPE", "role": "AUTHOR", "shares": {"Share": "100"}}]):
            self.assertEqual(self.ro.post(url, {"field": "shares", "value": bad}, format="json").status_code, 409)

    def test_a_song_in_review_or_in_dispute_is_left_alone(self):
        w = work_for(self.m, [(svc.party_for_member(self.m), Decimal(100))], title="Draft song")
        self.assertEqual(self.ro.post(f"{S}/works/{w.pk}/changes/", {"field": "title", "value": "Other"}, format="json").status_code, 409)
        self.assertEqual(self.c.get(f"{API}/works/{w.pk}/changes/").status_code, 404)
        a = self.song()
        from apps.repertoire.models import Dispute

        Dispute.objects.create(work=a, deadline=timezone.localdate(), reference="D-1", status="OPEN")
        rows = self.ro.get(f"{S}/works/{a.pk}/changes/").data["sharing"]["rows"]
        rows[0]["shares"]["Share"], rows[1]["shares"]["Share"] = "10", "90"
        self.assertIn("D-1", str(self.ro.post(f"{S}/works/{a.pk}/changes/", {"field": "shares", "value": rows}, format="json").data))

    def test_an_officer_sees_every_work_on_the_members_record(self):
        w = self.song()
        url = f"{S}/members/{self.m.pk}/works/"
        d = self.mo.get(url).data
        self.assertEqual((d["from"], d["counts"], [x["title"] for x in d["results"]], d["can_open"]), ("wipo", {"wipo": 1, "portal": 1}, ["Mwana"], True))
        d = self.mo.get(url + "?from=portal").data
        self.assertEqual(([x["id"] for x in d["results"]], d["can_open"]), ([w.pk], False))  # a membership officer has no Works page
        self.assertEqual(self.mo.get(url + "?q=zzz").data["total"], 0)
        self.assertEqual(cl(officer("PUBLISHER_OFFICER", email="p2@example.zm")).get(url).status_code, 404)
        self.assertEqual(Work.objects.count(), 1)

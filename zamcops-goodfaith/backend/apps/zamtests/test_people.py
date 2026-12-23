"""Adding people to a song by the name they are known by: members, and rights owners already on the ZAMCOPS register."""
from django.test import TestCase

from apps.repertoire import services as svc
from apps.repertoire.models import Party, Work
from apps.wipo.models import WipoName, WipoParty
from apps.wipo.services import copy_ipi

from .helpers import make_member
from .test_api import API, client_for

IPI = "00012345624"


class PeopleTests(TestCase):
    def setUp(self):
        self.m = make_member("COMPOSER")
        self.c = client_for(self.m.user)
        WipoParty.objects.create(party_id=50, party_type="N", sort_name="TESTER MULENGA")
        WipoName.objects.create(name_id=500, party_id=50, name="TESTER", first_name="MULENGA", ipi=IPI, name_type="PA", main_id="133-500-N")
        WipoName.objects.create(name_id=501, party_id=50, name="FLAPDEE", name_type="PG", main_id="133-501-N")

    def search(self, q, **more):
        return self.c.get(f"{API}/members/search/", {"q": q, "register": 1, **more}).data["results"]

    def album(self):
        r = self.c.post(f"{API}/albums/", {"title": "Two", "songs": ["One", "Two"], "release_url": "https://www.boomplay.com/albums/9"}, format="json")
        return r.data["id"]

    def credit(self, pk):
        me = svc.party_for_member(self.m).id
        r = self.c.post(f"{API}/albums/{pk}/writers/", {"writers": [{"party_id": me, "role": "COMPOSER"}, {"register_id": 50, "role": "AUTHOR"}]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def test_stage_name_finds_the_register_and_never_shows_the_number(self):
        for q in ("Flapdee", "flap dee", "Flap D", "mulenga tester"):
            hits = self.search(q)
            self.assertEqual([(h["register_id"], h["name"]) for h in hits], [(50, "Mulenga Tester")], q)
            self.assertNotIn(IPI, str(hits))
        self.assertEqual(self.search("Flap D")[0]["stage_name"], "Flapdee")
        self.assertEqual(self.c.get(f"{API}/members/search/", {"q": "Flapdee"}).data["results"], [])  # places that need a member

    def test_a_linked_member_is_found_by_the_stage_name_on_the_register(self):
        other = make_member("AUTHOR")
        WipoName.objects.filter(party_id=50).update(member=other, match="CONFIRMED")
        self.assertEqual([h["party_id"] for h in self.search("Flap Dee")], [svc.party_for_member(other).id])

    def test_the_song_carries_their_record_and_becomes_theirs_when_they_open_an_account(self):
        pk = self.album()
        d = self.credit(pk)
        w = d["tracks"][0]["writers"][1]
        self.assertEqual((w["name"], w["on_register"], w["is_member"]), ("Mulenga Tester", True, False))
        self.credit(pk)
        p = Party.objects.get(wipo_party_id=50)  # one person, however often picked
        self.assertEqual(p.ipi_number, IPI)
        self.assertNotIn(IPI, str(self.c.get(f"{API}/works/{Work.objects.first().id}/").data))
        new = make_member("AUTHOR")
        mine = svc.party_for_member(new)
        WipoName.objects.filter(party_id=50).update(member=new, match="CONFIRMED")
        copy_ipi(new, 50)
        self.assertEqual((mine.contributions.count(), mine.claims.count(), p.contributions.count()), (2, 2, 0))
        self.assertEqual(new.ipi_number, IPI)

    def test_a_namesake_cannot_take_their_credit_and_unknown_records_are_refused(self):
        pk = self.album()
        self.credit(pk)
        Work.objects.update(status="SUBMITTED")
        namesake = make_member("AUTHOR", legal_name="Mulenga Tester")
        self.assertEqual(svc.collaboration_requests(namesake), [])
        self.assertNotEqual(svc.nonmember_party("Mulenga Tester").wipo_party_id, 50)
        r = self.c.post(f"{API}/albums/{pk}/writers/", {"writers": [{"register_id": 999, "role": "AUTHOR"}]}, format="json")
        self.assertEqual(r.status_code, 409)

"""Registering an artist's whole profile, and making sure that everyone who made the songs is declared and told."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from apps.memberships.models import SongDiscount
from apps.payments.models import Payment, TechFeeEntry
from apps.repertoire import credits, releases
from apps.repertoire import services as svc
from apps.repertoire.models import Album, Contribution, PerformerNotice, Recording, Work
from apps.wipo.models import WipoName, WipoParty, WipoShare, WipoWork

from .helpers import ANSWERS, make_member, make_super, settle, submit_and_pay
from .test_api import API, client_for, png

NAME = "Sample Star"
TOP = [("Kafue", []), ("Mango Tree", ["Guest Gee"]), ("Long Road", []), ("Long Road (Remix)", []), ("Old Hit", []), ("Copper Sun", ["Guest Gee"])]


def shops(top=TOP, extra=()):
    """A pretend Deezer (artist 9) and Apple Music (artist 90 is the same person, 91 only shares the name)."""
    def t(i, title, guests, lead=(9, NAME)):
        return {"id": i, "title": title, "artist": {"id": lead[0], "name": lead[1]}, "contributors": [{"name": lead[1]}, *({"name": g} for g in guests)]}

    def song(i, title, by=NAME):
        return {"wrapperType": "track", "kind": "song", "trackId": i, "trackName": title, "artistName": by, "releaseDate": "2021-05-01"}

    def answer(a, **q):
        if a.endswith("/artist/9"):
            return {"id": 9, "name": NAME, "picture_medium": "https://cdn-images.dzcdn.net/250x250.jpg", "nb_album": 3}
        if a.endswith("/search/artist"):
            return {"data": [{"id": 9, "name": NAME, "nb_album": 3}, {"id": 8, "name": "Nobody Alike", "nb_album": 1}]}
        if a.endswith("/artist/9/top"):
            return {"data": [t(i, x, g) for i, (x, g) in enumerate(top, 1)]}
        if a.endswith("/artist/9/albums"):
            return {"data": [{"id": 70, "title": "Kafue", "record_type": "single"}, {"id": 71, "title": "First Album", "record_type": "album", "release_date": "2019-01-01"}]}
        if a.endswith("/album/71/tracks"):
            return {"data": [{"id": 50, "title": "Deep Cut", "artist": {"id": 9, "name": NAME}}, {"id": 51, "title": "Not Theirs", "artist": {"id": 4, "name": "Someone"}},
                             {"id": 52, "title": f"Visitor (feat. {NAME})", "artist": {"id": 4, "name": "Host Artist"}}]}
        if "/track/" in a:
            n = int(a.rsplit("/", 1)[1])
            return {"isrc": f"ZMA0125{n:05d}", "artist": {"name": NAME}, "release_date": "2021-05-01", "album": {"cover_xl": "https://cdn-images.dzcdn.net/s.jpg"}}
        if a.endswith("itunes.apple.com/search"):
            return {"results": [{"artistId": 90, "artistName": NAME}, {"artistId": 91, "artistName": NAME}]}
        if a.endswith("itunes.apple.com/lookup") and q.get("entity") == "song":
            return {"results": {"90": [song(1, "Kafue"), song(2, "Long Road"), song(3, "Apple Only"), *extra], "91": [song(4, "Wrong Person")]}.get(q["id"], [])}
        return {}
    return patch.object(releases, "_get", side_effect=answer)


class TitleTests(SimpleTestCase):
    def test_guests_are_read_from_a_title(self):
        for title, names, bare in (("Samson (feat. T-Sean)", ["T-Sean"], "Samson"), ("Go ft. A & B and C", ["A", "B", "C"], "Go"), ("Go [Featuring A, B]", ["A", "B"], "Go"),
                                   ("Defeat", [], "Defeat"), ("Left Behind", [], "Left Behind")):
            self.assertEqual((releases.featured(title), releases.without_featured(title)), (names, bare))


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.m = make_member("COMPOSER", legal_name="Test Person", stage_name=NAME)
        self.c = client_for(self.m.user)
        self.guest = make_member("AUTHOR", legal_name="Guest Person", stage_name="Guest Gee")
        self.g = client_for(self.guest.user)
        su = make_super("boss@example.zm")
        su.is_2fa_enabled = True
        su.save()
        self.boss, self.staff = su, client_for(su)

    def post(self, path, data=None, c=None):
        return (c or self.c).post(f"{API}/{path}", data or {}, format="json")

    def scan(self):
        with shops():
            return self.post("profiles/find/", {"key": "deezer:9"}).data

    def start(self, keys, top=TOP):
        with shops(top), patch.object(releases, "cover", side_effect=lambda u: SimpleUploadedFile("c.png", png())):
            r = self.post("profiles/", {"key": "deezer:9", "url": "https://www.deezer.com/artist/9", "songs": keys})
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["id"]

    def alone(self, pk):
        return self.post(f"albums/{pk}/writers/", {"writers": [{"party_id": svc.party_for_member(self.m).id, "role": "COMPOSER_AUTHOR"}]}).data

    def pay(self, pk):
        with shops(), patch.object(releases, "cover", side_effect=lambda u: SimpleUploadedFile("c.png", png())), self.captureOnCommitCallbacks(execute=True):
            r = submit_and_pay(self.c, f"{API}/albums/{pk}")
        self.assertEqual(r.data.get("status"), "SUBMITTED", r.data)
        return r.data


class ProfileTests(Base):
    def test_a_link_or_a_name_leads_to_the_artist(self):
        with shops():
            r = self.post("profiles/find/", {"url": "https://www.deezer.com/en/artist/9"}).data
            self.assertEqual([(c["key"], c["name"]) for c in r["choices"]], [("deezer:9", NAME)])
            r = self.post("profiles/find/", {"name": "sample star"}).data
            self.assertEqual([c["key"] for c in r["choices"]], ["deezer:9"])  # the same name at Apple is not shown twice, others not at all
            r = self.post("profiles/find/", {"url": "https://www.boomplay.com/artists/123"}).data  # cannot be read: their own stage name is tried
            self.assertEqual((r["guess"], [c["key"] for c in r["choices"]]), (True, ["deezer:9"]))
            self.assertEqual(self.post("profiles/find/", {"key": "../9"}).status_code, 409)
            self.assertEqual(self.post("profiles/find/", {"url": "http://127.0.0.1/x"}).status_code, 409)

    def test_every_song_once_from_both_shops_and_never_another_artists(self):
        titles = [s["title"] for s in self.scan()["songs"]]
        self.assertEqual(titles, sorted(["Kafue", "Mango Tree", "Long Road", "Long Road (Remix)", "Old Hit", "Copper Sun", "Deep Cut", "Visitor", "Apple Only"], key=str.lower))

    def test_songs_are_sorted_by_what_zamcops_already_has(self):
        svc.create_work(self.m, "Copper Sun")  # started here, not sent
        Work.objects.filter(pk=svc.create_work(self.m, "KAFUE").pk).update(status="APPROVED")
        WipoParty.objects.create(party_id=5, party_type="N", sort_name="X")
        WipoName.objects.create(name_id=50, party_id=5, name="PERSON", first_name="TEST", member=self.m, match="CONFIRMED")
        WipoShare.objects.create(work=WipoWork.objects.create(work_id=1, title="OLD HIT"), name_id=50, party_id=5)
        WipoShare.objects.create(work=WipoWork.objects.create(work_id=2, title="DEEP CUT"), name_id=60, party_id=6)  # someone else's song of the same name
        theirs = svc.create_work(self.guest, "Mango", shop_key="deezer:2")
        Work.objects.filter(pk=theirs.pk).update(status="SUBMITTED")
        got = {s["title"]: s["group"] for s in self.scan()["songs"]}
        self.assertEqual(got, {"Kafue": "DONE", "Old Hit": "DONE", "Copper Sun": "STARTED", "Mango Tree": "CHECK", "Long Road (Remix)": "CHECK", "Visitor": "CHECK",
                               "Long Road": "NEW", "Deep Cut": "NEW", "Apple Only": "NEW"})

    def test_only_offered_songs_can_be_started(self):
        Work.objects.filter(pk=svc.create_work(self.m, "Kafue").pk).update(status="APPROVED")
        with shops():
            self.assertEqual(self.post("profiles/", {"key": "deezer:9", "songs": ["deezer:1", "deezer:999"]}).status_code, 409)
        self.assertEqual(Album.objects.count(), 0)

    def test_songs_are_counted_together_and_a_discount_lowers_only_the_societys_part(self):
        top = [(f"Song {i:02d}", []) for i in range(1, 26)]
        with shops(top):
            before = self.post("profiles/find/", {"key": "deezer:9"}).data["prices"]
        block = Decimal(before[0]["full"])
        self.assertEqual([before[i]["pay"] for i in (0, 9, 10, 24)], [str(block), str(block), str(block * 2), str(block * 3)])
        from apps.memberships.models import Tariff

        own = Tariff.current("CATALOGUE_BLOCK").amount
        r = self.post("staff/song-discounts/", {"rules": [{"min_songs": 20, "percent": "10"}, {"min_songs": 100, "percent": 20}]}, self.staff)
        self.assertEqual([x["percent"] for x in r.data], ["10", "20"])
        with shops(top):
            after = self.post("profiles/find/", {"key": "deezer:9"}).data["prices"]
        want = block * 3 - own * 3 / 10
        self.assertEqual((after[18]["pay"], Decimal(after[24]["pay"]), after[24]["full"]), (str(block * 2), want, str(block * 3)))
        pk = self.start([f"deezer:{i}" for i in range(1, 26)], top)
        self.alone(pk)
        self.assertEqual(Decimal(self.c.get(f"{API}/albums/{pk}/").data["fee"]), want)
        TechFeeEntry.objects.all().delete()
        self.pay(pk)
        from django.conf import settings

        self.assertEqual((Payment.objects.get(album_id=pk).amount, TechFeeEntry.objects.get().amount), (want, settings.SERVICE_FEE_SONG_BLOCK * 3))

    def test_a_single_or_album_gets_no_profile_discount(self):
        SongDiscount.objects.create(min_songs=2, percent=50)
        a = Album.objects.create(member=self.m, title="Two")
        svc.set_songs(a, [{"title": "A"}, {"title": "B"}])
        from apps.memberships.tariffs import block_price

        self.assertEqual(svc.registration_fee(a), block_price())

    def test_only_a_super_administrator_sets_discounts(self):
        for c in (self.c, self.g):
            self.assertIn(self.post("staff/song-discounts/", {"rules": []}, c).status_code, (403, 404))
        from .test_staff_api import officer

        self.assertEqual(client_for(officer("GENERAL_MANAGER")).get(f"{API}/staff/song-discounts/").status_code, 403)
        for bad in ([{"min_songs": 1, "percent": 5}], [{"min_songs": 5, "percent": 95}], [{"min_songs": 5, "percent": 5}] * 2, ["x"], [{"min_songs": 5, "percent": "NaN"}]):
            self.assertEqual(self.post("staff/song-discounts/", {"rules": bad}, self.staff).status_code, 400, bad)

    def test_after_payment_each_song_gets_its_code_and_cover_and_a_known_recording_is_flagged(self):
        old = svc.create_work(self.guest, "Something")
        Recording.objects.create(work=old, isrc="ZMA012500005", performer="X")
        pk = self.start(["deezer:1", "deezer:5"])
        self.alone(pk)
        self.assertFalse(Recording.objects.filter(work__album_id=pk).exists())
        self.pay(pk)
        one, five = Work.objects.filter(album_id=pk).order_by("shop_key")
        self.assertEqual((one.isrc_recordings.get().isrc, bool(one.artwork_thumb), one.listen_url), ("ZMA012500001", True, "https://www.deezer.com/track/1"))
        self.assertIn(old.reference, five.duplicate_flag)

    def test_the_officer_is_warned_when_the_profile_has_another_name(self):
        pk = self.start(["deezer:1"])
        self.alone(pk)
        self.pay(pk)
        w = Work.objects.get(album_id=pk)
        self.assertFalse(self.staff.get(f"{API}/staff/works/{w.id}/").data["release"]["other_name"])
        type(self.m).objects.filter(pk=self.m.pk).update(stage_name="Quite Different")
        self.assertTrue(self.staff.get(f"{API}/staff/works/{w.id}/").data["release"]["other_name"])


class DeclareTests(Base):
    def ready(self, keys=("deezer:1", "deezer:2", "deezer:6")):
        pk = self.start(list(keys))
        self.alone(pk)
        return pk

    def test_nothing_is_sent_until_every_question_is_answered(self):
        pk = self.ready()
        d = self.c.get(f"{API}/albums/{pk}/").data
        self.assertEqual([(p["name"], len(p["songs"]), p["answer"]) for p in d["help"]["performers"]], [("Guest Gee", 2, "")])
        self.assertEqual(len(d["missing"]), 4)
        self.assertEqual(self.post(f"albums/{pk}/submit/", {"declared": True}).status_code, 409)
        self.assertEqual(self.post(f"albums/{pk}/credits/", {"beat": "OTHER"}).data["missing"][1], "who made the beat")  # and who that was
        self.assertEqual(self.post(f"albums/{pk}/credits/", {"beat": "NOPE"}).status_code, 409)
        self.assertEqual(self.post(f"albums/{pk}/credits/", {}, self.g).status_code, 404)
        self.post(f"albums/{pk}/credits/", {"beat": "OTHER", "beat_by": "Beat Maker", "borrowed": "Old song by Y", "nobody_left": True})
        d = self.post(f"albums/{pk}/credits/", {"performer": "gee guest", "wrote": False}).data
        self.assertEqual((d["missing"], d["can_submit"]), ([], True))

    def test_a_guest_who_wrote_is_added_only_where_they_are_named(self):
        pk = self.ready()
        d = self.post(f"albums/{pk}/credits/", {"performer": "gee guest", "wrote": True, "party_id": svc.party_for_member(self.guest).id}).data
        self.assertEqual({t["title"]: [w["share"] for w in t["writers"]] for t in d["tracks"]}, {"Kafue": ["100.00"], "Mango Tree": ["50.00", "50.00"], "Copper Sun": ["50.00", "50.00"]})
        self.assertEqual(d["help"]["performers"][0]["answer"], "WROTE")
        self.assertEqual(self.alone(pk)["help"]["performers"][0]["answer"], "")  # taken off again: the question comes back

    def test_a_song_added_later_is_asked_about_too(self):
        pk = self.ready(["deezer:1"])
        self.post(f"albums/{pk}/credits/", ANSWERS)
        t = Work.objects.get(album_id=pk)
        r = self.post(f"albums/{pk}/songs/", {"songs": [{"id": t.id, "title": "Kafue ft. New Guest"}, {"title": "Extra"}]}).data
        self.assertFalse(r["help"]["nobody_left"])
        self.assertEqual([p["name"] for p in r["help"]["performers"]], ["New Guest"])

    def test_shares_the_member_set_shrink_together(self):
        a = Album.objects.create(member=self.m, title="A")
        svc.set_songs(a, [{"title": "One"}])
        w, x = a.tracks.get(), svc.nonmember_party("Third Person")
        svc.set_writers([w], [(svc.party_for_member(self.m), "COMPOSER", Decimal("70")), (x, "AUTHOR", Decimal("30"))])
        credits._make_room(w, svc.party_for_member(self.guest))
        self.assertEqual(sorted(w.claims.values_list("percentage", flat=True)), [Decimal("20.00"), Decimal("33.33"), Decimal("46.67")])

    def send(self, wrote):
        pk = self.ready(["deezer:2"])
        self.post(f"albums/{pk}/credits/", {"performer": "gee guest", "wrote": wrote, **({"party_id": svc.party_for_member(self.guest).id} if wrote else {})})
        mail.outbox.clear()
        self.pay(pk)
        return Work.objects.get(album_id=pk)

    def approve(self, w, note=""):
        return self.post(f"staff/works/{w.id}/approve/", {"note": note}, self.staff)

    def told_days_ago(self, n):
        then = timezone.now() - timedelta(days=n)
        Contribution.objects.filter(told_at__isnull=False).update(told_at=then)
        PerformerNotice.objects.all().update(told_at=then)

    def test_a_writer_is_told_what_they_lose_and_approval_waits_for_them(self):
        w = self.send(True)
        n = self.guest.user.zam_notifications.get()
        for words in ("50%", "If you do nothing, ZAMCOPS goes ahead", "bring proof"):
            self.assertIn(words, n.body)
        self.assertEqual([m.to for m in mail.outbox if "Confirm your share" in m.subject], [[self.guest.email]])
        r = self.approve(w)
        self.assertEqual((r.status_code, "can still answer until" in str(r.data)), (409, True))
        c = self.g.get(f"{API}/me/collaborations/").data[0]
        self.assertEqual(c["until"], timezone.localdate() + timedelta(days=7))
        self.post(f"me/collaborations/{c['id']}/respond/", {"action": "confirm"}, self.g)
        self.assertEqual(self.approve(w).status_code, 200)

    def test_silence_is_reminded_twice_then_zamcops_goes_ahead(self):
        w = self.send(True)
        sent = lambda: self.guest.user.zam_notifications.exclude(title="Complete your ZAMCOPS details").count()
        for day, total in ((1, 1), (3, 2), (3, 2), (5, 2), (6, 3), (6, 3)):
            self.told_days_ago(day)
            call_command("sweep_registrations", verbosity=0, stdout=open("/dev/null", "w"))
            self.assertEqual(sent(), total, day)
        self.assertEqual(self.approve(w).status_code, 409)
        self.told_days_ago(7)
        credits.remind()
        self.assertEqual((sent(), self.approve(w).status_code), (3, 200))

    def test_an_officer_may_go_ahead_sooner_with_a_reason(self):
        w = self.send(True)
        self.assertEqual(self.approve(w, "Confirmed by phone").status_code, 200)
        w.refresh_from_db()
        self.assertEqual(w.ownership_override_note, "Confirmed by phone")

    def test_a_guest_left_out_can_say_that_they_wrote(self):
        w = self.send(False)
        self.assertIn("none come to you", self.guest.user.zam_notifications.get().body)
        self.assertEqual(self.approve(w).status_code, 409)
        [n] = self.g.get(f"{API}/me/performer-notices/").data
        self.assertEqual(self.post(f"me/performer-notices/{n['id']}/", {"wrote": True}, self.g).status_code, 409)  # say what
        self.assertEqual(self.post(f"me/performer-notices/{n['id']}/", {"wrote": False}).status_code, 404)  # not the sender's to answer
        r = self.post(f"me/performer-notices/{n['id']}/", {"wrote": True, "note": "I wrote the second verse"}, self.g)
        self.assertTrue(r.data["case"])
        self.assertEqual(self.approve(w, "anyway").status_code, 409)  # an open dispute always stops it
        self.assertEqual(self.g.get(f"{API}/me/performer-notices/").data, [])

    def test_a_beat_maker_who_is_a_member_is_told_too(self):
        pk = self.ready(["deezer:1"])
        self.post(f"albums/{pk}/credits/", {"beat": "OTHER", "beat_by": "Unknown Hands & Guest Gee"})
        with shops(), patch.object(releases, "cover", return_value=None):
            r = self.c.post(f"{API}/albums/{pk}/credits/", {"borrowed": "", "nobody_left": True}, format="json")
            self.assertEqual(r.data["missing"], [])
            settle(Payment.objects.get(reference=self.post(f"albums/{pk}/submit/", {"declared": True}).data["payment"]["reference"]))
        self.assertEqual(list(PerformerNotice.objects.values_list("member", flat=True)), [self.guest.pk])

    def test_a_guest_who_agrees_ends_the_wait(self):
        w = self.send(False)
        [n] = self.g.get(f"{API}/me/performer-notices/").data
        self.post(f"me/performer-notices/{n['id']}/", {"wrote": False}, self.g)
        self.assertEqual(self.approve(w).status_code, 200)

    def test_two_members_with_one_name_are_not_guessed(self):
        make_member("AUTHOR", stage_name="Guest Gee")
        self.send(False)
        self.assertEqual(PerformerNotice.objects.count(), 0)

    def test_the_officer_sees_every_answer(self):
        w = self.send(False)
        d = self.staff.get(f"{API}/staff/works/{w.id}/").data["credits"]
        self.assertEqual((d["performers"], d["beat"], [(p["name"], p["as"], p["waiting"]) for p in d["asked"]]), ([{"name": "Guest Gee", "wrote": False}], "Made by the member", [("Guest Gee", "performer", True)]))

    def test_writers_without_an_account_get_words_to_share(self):
        pk = self.ready(["deezer:1"])
        self.post(f"albums/{pk}/writers/", {"writers": [{"party_id": svc.party_for_member(self.m).id, "role": "COMPOSER"}, {"name": "Outside Writer", "role": "AUTHOR"}]})
        d = self.pay(pk)
        self.assertEqual([x["name"] for x in d["to_tell"]], ["Outside Writer"])
        self.assertIn("If you do not", d["to_tell"][0]["message"])
        self.assertEqual(self.approve(Work.objects.get(album_id=pk)).status_code, 200)  # nobody to wait for

    def test_a_big_profile_stays_quick(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        top = [(f"Song {i:03d}", []) for i in range(1, 121)]
        pk = self.start([f"deezer:{i}" for i in range(1, 121)], top)
        self.alone(pk)
        with CaptureQueriesContext(connection, ) as q:
            self.c.get(f"{API}/albums/{pk}/")
        self.assertLess(len(q), 60)

"""The four easy steps: a link or the recordings, who wrote the songs, one tick, one payment."""
import json
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase

from apps.memberships.models import Member
from apps.payments import services as pay
from apps.payments.models import Payment, TechFeeEntry
from apps.repertoire import releases
from apps.repertoire import services as svc
from apps.repertoire.models import Album, Party, Work

from .helpers import ANSWERS, activate, make_member, make_super, settle, submit_and_pay
from .test_api import API, client_for, png

LINK = "https://www.boomplay.com/albums/123"
MP3 = b"ID3" + b"\x00" * 200


def shop(songs=2, n=77):
    """A pretend Deezer and Apple, answering by address."""
    def answer(address, **q):
        if address.endswith(f"/album/{n}"):
            return {"title": "Kafue Nights", "artist": {"name": "Test Artist"}, "release_date": "2025-04-01", "cover_xl": "https://cdn-images.dzcdn.net/x.jpg"}
        if address.endswith(f"/album/{n}/tracks"):
            return {"data": [{"id": i, "title": f"Song {i}"} for i in range(1, songs + 1)]}
        if address.endswith("/search/album"):
            return {"data": [{"id": n, "title": "Kafue Nights", "artist": {"name": "Test Artist"}, "nb_tracks": songs}, {"id": 5, "title": "Other thing", "artist": {"name": "X"}, "nb_tracks": 1}]}
        return {}
    return patch.object(releases, "_get", side_effect=answer)


class LinkTests(SimpleTestCase):
    def test_a_link_is_tidied_and_nonsense_refused(self):
        self.assertEqual(releases.clean_link("Listen to Kafue on Boomplay https://www.boomplay.com/albums/123"), LINK)
        self.assertEqual(releases.clean_link("boomplay.com/albums/123"), "https://boomplay.com/albums/123")
        for bad in ("hello there", "javascript:alert(1)", "http://127.0.0.1/x", "https://localhost/x", "https://me@evil.zm/", "ftp://a.zm/x"):
            with self.assertRaises(svc.RepertoireError, msg=bad):
                releases.clean_link(bad)

    def test_copies_of_one_link_share_a_key(self):
        self.assertEqual(releases.link_key(LINK), releases.link_key("https://boomplay.com/albums/123/?srModel=COPY"))
        self.assertNotEqual(releases.link_key("https://youtube.com/watch?v=a"), releases.link_key("https://youtube.com/watch?v=b"))

    def test_only_the_two_shops_picture_servers_are_read(self):
        with patch("urllib.request.urlopen") as net:
            for url in ("https://evil.zm/a.jpg", "http://cdn-images.dzcdn.net/a.jpg", "https://dzcdn.net.evil.zm/a.jpg", ""):
                self.assertIsNone(releases.cover(url))
            net.assert_not_called()

    def test_the_members_own_link_is_never_opened(self):
        cache.clear()
        with patch("urllib.request.urlopen", side_effect=OSError("down")) as net:
            self.assertEqual(releases.find(url=LINK), {"release": None, "choices": [], "title": "", "artist": ""})
            net.assert_not_called()
            self.assertEqual(releases.find(url=LINK, title="Kafue Nights")["choices"], [])  # a shop that is down is not an error
        self.assertTrue(all(c.args[0].full_url.startswith(("https://api.deezer.com/", "https://itunes.apple.com/")) for c in net.call_args_list))

    def test_equal_shares_always_make_exactly_100(self):
        for n in range(1, 21):
            self.assertEqual(sum(svc.equal_shares(n)), Decimal("100"))


class EasySubmitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.c = client_for(self.m.user)
        self.me = svc.party_for_member(self.m)
        self.officer = make_super("review@example.zm")
        self.officer.is_2fa_enabled = True
        self.officer.save()
        self.staff = client_for(self.officer)
        TechFeeEntry.objects.all().delete()
        mail.outbox.clear()

    def post(self, path, data=None, c=None):
        return (c or self.c).post(f"{API}/{path}", data or {}, format="json")

    def album(self, songs=2, cover=True, **kw):
        d = self.post("albums/", {"title": "Kafue Nights", "release_url": LINK, "songs": [f"Song {i}" for i in range(1, songs + 1)], **kw}).data
        if cover:
            self.c.post(f"{API}/albums/{d['id']}/artwork/", {"file": SimpleUploadedFile("c.png", png())}, format="multipart")
        return d["id"], f"{API}/albums/{d['id']}"

    def alone(self, pk):
        self.post(f"albums/{pk}/credits/", ANSWERS)
        return self.post(f"albums/{pk}/writers/", {"writers": [{"party_id": self.me.id, "role": "COMPOSER_AUTHOR"}]})

    def test_link_to_paid_in_four_calls(self):
        with shop(), patch.object(releases, "cover", return_value=SimpleUploadedFile("c.png", png())):
            r = self.post("releases/find/", {"url": "https://www.deezer.com/en/album/77"}).data
            self.assertEqual((r["release"]["title"], r["release"]["songs"], "cover" in r["release"]), ("Kafue Nights", ["Song 1", "Song 2"], False))
            a = self.post("albums/", {"title": r["release"]["title"], "artist": r["release"]["artist"], "release_url": r["url"], "release_key": r["release"]["key"], "songs": r["release"]["songs"]}).data
        self.assertEqual((a["has_artwork"], a["songs_listed"], a["track_count"], a["fee"]), (True, 2, 2, "254.00"))
        a = self.alone(a["id"]).data
        self.assertEqual((a["missing"], a["can_submit"], [t["writers"][0]["share"] for t in a["tracks"]]), ([], True, ["100.00", "100.00"]))
        r = submit_and_pay(self.c, f"{API}/albums/{a['id']}")
        self.assertEqual((r.data["status"], {t["status"] for t in r.data["tracks"]}, r.data["editable"]), ("SUBMITTED", {"SUBMITTED"}, False))

    def test_a_link_no_shop_knows_offers_likely_releases_by_title(self):
        with shop():
            self.assertEqual(self.post("releases/find/", {"url": LINK}).data["release"], None)
            r = self.post("releases/find/", {"url": LINK, "title": "kafue nights", "artist": "test artist"}).data
        self.assertEqual([c["key"] for c in r["choices"]], ["deezer:77"])
        with shop():
            self.assertEqual(self.post("releases/find/", {"key": "deezer:77"}).data["release"]["count"], 2)
            self.assertIsNone(self.post("releases/find/", {"key": "../../etc"}).data["release"])

    def test_writers_go_on_every_song_with_one_song_different(self):
        pk, u = self.album(3)
        self.post(f"albums/{pk}/credits/", ANSWERS)
        d = self.post(f"albums/{pk}/writers/", {"writers": [{"party_id": self.me.id, "role": "COMPOSER"}, {"name": "Mutale Lyric", "role": "AUTHOR"}, {"name": "Chanda Beat", "role": "ARRANGER"}]}).data
        self.assertEqual([[w["share"] for w in t["writers"]] for t in d["tracks"]], [["33.34", "33.33", "33.33"]] * 3)
        last = d["tracks"][2]["id"]
        d = self.post(f"albums/{pk}/writers/", {"songs": [last], "writers": [{"party_id": self.me.id, "role": "COMPOSER_AUTHOR", "share": "70"}, {"name": "Mutale Lyric", "role": "AUTHOR", "share": "30"}]}).data
        self.assertEqual(([len(t["writers"]) for t in d["tracks"]], d["missing"]), ([3, 3, 2], []))
        self.assertEqual({p["name"] for p in self.c.get(f"{API}/me/writers/").data}, {"Mutale Lyric", "Chanda Beat"})
        # someone from the list is picked by their id, and is not created again
        mutale = Party.objects.get(name="Mutale Lyric")
        self.assertEqual(self.post(f"albums/{pk}/writers/", {"writers": [{"party_id": mutale.id, "role": "AUTHOR"}]}).status_code, 200)

    def test_bad_writers_are_refused_and_change_nothing(self):
        pk, _ = self.album(1)
        self.alone(pk)
        me = {"party_id": self.me.id, "role": "COMPOSER"}
        stranger = Party.objects.create(name="Not Mine")
        for rows in ([], [{**me, "share": "60"}], [me, me], [{**me, "role": "DRUMS"}], [{"party_id": stranger.id, "role": "AUTHOR"}], [{"name": "X", "role": "AUTHOR"}],
                     [{**me, "share": "150"}, {"name": "Mutale Lyric", "role": "AUTHOR", "share": "-50"}], [{**me, "share": "NaN"}], ["x"]):
            self.assertIn(self.post(f"albums/{pk}/writers/", {"writers": rows}).status_code, (400, 409), rows)
        w = Work.objects.get(album_id=pk)
        self.assertEqual((w.contributions.count(), svc.reconcile(w)["status"]), (1, "complete"))

    def test_songs_can_be_renamed_added_and_removed(self):
        pk, _ = self.album(3)
        self.alone(pk)
        one, two, _ = Work.objects.filter(album_id=pk).order_by("id")
        d = self.post(f"albums/{pk}/songs/", {"songs": [{"id": one.id, "title": "New name"}, {"id": two.id, "title": two.title}, {"title": "Extra"}]}).data
        self.assertEqual([t["title"] for t in d["tracks"]], ["New name", "Song 2", "Extra"])
        self.assertEqual(d["missing"], ["writers for “Extra”"])
        self.assertEqual(len(d["tracks"][0]["writers"]), 1)  # kept
        self.assertEqual(self.post(f"albums/{pk}/songs/", {"songs": [{"title": " "}]}).status_code, 409)
        self.assertEqual(self.post(f"albums/{pk}/songs/", {"songs": [{"title": "x"}] * 101}).status_code, 409)

    def test_price_for_each_ten_songs(self):
        for n, fee in ((1, "254.00"), (10, "254.00"), (11, "508.00"), (21, "762.00")):
            pk, u = self.album(n, cover=False)
            self.assertEqual(self.c.get(f"{u}/").data["fee"], fee, n)

    def test_nothing_reaches_an_officer_before_payment_and_the_invoice_is_emailed_once(self):
        pk, u = self.album(11)
        self.alone(pk)
        with self.captureOnCommitCallbacks(execute=True):
            p = self.c.post(f"{u}/submit/", {"declared": True}, format="json").data["payment"]
            self.c.post(f"{u}/submit/", {"declared": True}, format="json")
        self.assertEqual(p["amount"], "508.00")
        self.assertEqual(self.staff.get(f"{API}/staff/works/").data["total"], 0)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("508.00", mail.outbox[0].body)
        self.assertIn(f"/pay/{p['reference']}", mail.outbox[0].body)
        settle(Payment.objects.get(reference=p["reference"]))
        self.assertEqual((self.staff.get(f"{API}/staff/works/").data["total"], str(TechFeeEntry.objects.get().amount)), (11, "8.00"))

    def test_songs_added_while_paying_cost_only_the_difference(self):
        pk, u = self.album(10)
        self.alone(pk)
        first = Payment.objects.get(reference=self.c.post(f"{u}/submit/", {"declared": True}, format="json").data["payment"]["reference"])
        rows = [{"id": t["id"], "title": t["title"]} for t in self.c.get(f"{u}/").data["tracks"]]
        self.post(f"albums/{pk}/songs/", {"songs": [*rows, {"title": "Eleventh"}]})
        self.alone(pk)
        settle(first)
        self.assertEqual((self.c.get(f"{u}/").data["status"], self.c.get(f"{u}/").data["fee"]), ("DRAFT", "254.00"))
        self.assertEqual(submit_and_pay(self.c, u).data["status"], "SUBMITTED")
        self.assertEqual(sum(p.amount for p in Payment.objects.filter(album_id=pk, status="SUCCEEDED")), Decimal("508.00"))

    def officer_counts(self, pk, n):
        return self.post(f"staff/works/{Work.objects.filter(album_id=pk).first().id}/album/", {"action": "count", "songs": n}, self.staff)

    def test_an_officer_finds_more_songs(self):
        pk, u = self.album(9)
        self.alone(pk)
        submit_and_pay(self.c, u)
        self.assertEqual(self.officer_counts(pk, 5).status_code, 409)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.officer_counts(pk, 12).data["songs_missing"], 3)
        self.assertIn("you sent 9", mail.outbox[-1].body)
        rows = [{"title": f"Late {i}"} for i in range(3)]
        self.assertEqual(self.post(f"albums/{pk}/songs/", {"songs": [*rows, {"title": "A fourth"}]}).status_code, 409)
        self.post(f"albums/{pk}/songs/", {"songs": rows})
        d = self.alone(pk).data
        self.assertEqual((d["track_count"], d["can_submit"], d["fee"]), (12, True, "254.00"))  # only the second ten
        d = submit_and_pay(self.c, u).data
        self.assertEqual((d["editable"], d["fee"], {t["status"] for t in d["tracks"]}), (False, "0.00", {"SUBMITTED"}))

    def test_missing_songs_inside_the_same_ten_are_free(self):
        pk, u = self.album(4)
        self.alone(pk)
        submit_and_pay(self.c, u)
        self.officer_counts(pk, 6)
        self.post(f"albums/{pk}/songs/", {"songs": [{"title": "Five"}, {"title": "Six"}]})
        self.assertEqual(self.alone(pk).data["fee"], "0.00")
        r = self.c.post(f"{u}/submit/", {"declared": True}, format="json")
        self.assertEqual((r.status_code, r.data["editable"], Payment.objects.filter(album_id=pk).count()), (200, False, 1))

    def test_an_album_paid_for_at_the_old_price_is_never_charged_again(self):
        pk, u = self.album(3)
        self.alone(pk)
        Payment.objects.create(member=self.m, purpose="ALBUM", album_id=pk, amount=Decimal("4.00"), status="SUCCEEDED")
        self.assertEqual(self.c.get(f"{u}/").data["fee"], "0.00")

    def test_retry_uses_todays_price(self):
        pk, u = self.album(1)
        old = Payment.objects.create(member=self.m, purpose="ALBUM", album_id=pk, amount=Decimal("4.00"), status="PENDING")
        pay.get_provider().initiate(old, "")
        settle(old, ok=False)
        old.refresh_from_db()
        self.assertEqual(pay.retry_payment(old).amount, Decimal("254.00"))

    def test_a_song_that_is_not_online_needs_its_recording(self):
        pk, u = self.album(1, release_url="")
        d = self.alone(pk).data
        self.assertEqual(d["missing"], ["the recording of “Song 1”"])
        t = d["tracks"][0]["id"]
        up = lambda data, name="s.mp3": self.c.post(f"{u}/songs/{t}/audio/", {"file": SimpleUploadedFile(name, data)}, format="multipart")
        self.assertEqual(up(b"%PDF-1.4", "s.pdf").status_code, 400)
        self.assertEqual((up(MP3).status_code, up(MP3).data["missing"]), (201, []))
        self.assertEqual(Work.objects.get(pk=t).recordings.count(), 1)  # replaced, not piled up
        self.c.delete(f"{u}/songs/{t}/audio/")
        d = self.post(f"albums/{pk}/details/", {"audio_url": "drive.google.com/drive/folders/abc"}).data
        self.assertEqual((d["missing"], d["audio_url"]), ([], "https://drive.google.com/drive/folders/abc"))

    def test_an_officer_asks_for_the_recordings(self):
        pk, u = self.album(1)
        self.alone(pk)
        submit_and_pay(self.c, u)
        w = Work.objects.get(album_id=pk)
        r = self.staff.get(f"{API}/staff/works/{w.id}/").data["release"]
        self.assertEqual((r["release_url"], r["songs_sent"], r["also_sent_by"]), (LINK, 1, []))
        self.post(f"staff/works/{w.id}/album/", {"action": "audio"}, self.staff)
        self.assertTrue(self.c.get(f"{u}/").data["audio_wanted"])
        self.assertEqual(self.c.post(f"{u}/songs/{w.id}/audio/", {"file": SimpleUploadedFile("s.mp3", MP3)}, format="multipart").status_code, 201)
        d = self.post(f"albums/{pk}/details/", {"title": "Sneaky", "release_url": "https://x.zm/1", "audio_url": ""}).data
        self.assertEqual((d["title"], d["release_url"], d["audio_wanted"]), ("Kafue Nights", LINK, False))  # locked once submitted

    def test_the_same_link_from_two_members_is_shown_to_the_officer(self):
        pk, u = self.album(1)
        self.alone(pk)
        submit_and_pay(self.c, u)
        other = activate(make_member("COMPOSER", Member.Status.DRAFT))
        a = Album.objects.create(member=other, title="Mine", release_url=LINK, link_key=releases.link_key(LINK))
        w = svc.create_work(other, "Mine", album=a)
        r = self.staff.get(f"{API}/staff/works/{w.id}/").data["release"]
        self.assertEqual([(x["member"], x["mine"]) for x in r["also_sent_by"]], [(self.m.display_name, False)])

    def test_other_members_and_members_who_are_not_staff_are_kept_out(self):
        pk, u = self.album(1)
        other = client_for(activate(make_member("COMPOSER", Member.Status.DRAFT)).user)
        for path in ("details", "songs", "writers", "submit"):
            self.assertEqual(self.post(f"albums/{pk}/{path}/", {"songs": [], "writers": [{}]}, other).status_code, 404, path)
        w = Work.objects.get(album_id=pk)
        self.assertEqual(other.post(f"{u}/songs/{w.id}/audio/", {}, format="multipart").status_code, 404)
        self.assertEqual(self.post(f"staff/works/{w.id}/album/", {"action": "audio"}).status_code, 403)

    def test_a_co_writer_gets_one_message_and_the_sender_is_not_asked(self):
        friend = make_member("AUTHOR")
        pk, u = self.album(3)
        self.post(f"albums/{pk}/writers/", {"writers": [{"party_id": self.me.id, "role": "COMPOSER"}, {"party_id": svc.party_for_member(friend).id, "role": "AUTHOR"}]})
        submit_and_pay(self.c, u)
        self.assertEqual([("3 songs" in n.body, n.title) for n in friend.user.zam_notifications.all()], [(True, "You are listed as a writer. Confirm your share")])
        w = Work.objects.filter(album_id=pk).first()
        self.assertEqual(dict(w.contributions.values_list("party__member", "confirmation")), {self.m.id: "CONFIRMED", friend.id: "PENDING"})

    def test_past_writers_are_only_your_own(self):
        pk, _ = self.album(1)
        self.post(f"albums/{pk}/writers/", {"writers": [{"name": "Mutale Lyric", "role": "AUTHOR"}]})
        other = client_for(activate(make_member("COMPOSER", Member.Status.DRAFT)).user)
        self.assertEqual(other.get(f"{API}/me/writers/").data, [])
        self.assertEqual(json.loads(self.c.get(f"{API}/me/writers/").content)[0]["name"], "Mutale Lyric")

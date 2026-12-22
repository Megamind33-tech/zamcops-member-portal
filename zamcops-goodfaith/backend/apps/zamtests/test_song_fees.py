"""One fee for a song registered alone or an album of up to 10. Never twice, and never while online payment is closed."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from apps.memberships.models import Member
from apps.payments import services as pay
from apps.payments.models import Payment, TechFeeEntry
from apps.repertoire import services as svc
from apps.repertoire.models import Work

from .helpers import activate, make_member, make_super, settle, submit_and_pay
from .test_api import API, PDF, client_for, png


class SongFeeTests(TestCase):
    def setUp(self):
        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.c = client_for(self.m.user)
        TechFeeEntry.objects.all().delete()

    def files(self, u, album=False):
        for side in ("front", "back"):
            self.c.post(f"{u}/artwork/", {"file": SimpleUploadedFile("c.png", png()), "side": side}, format="multipart")
        self.c.post(f"{u}/receipt/" if album else f"{u}/documents/", {"doc_type": "STUDIO_RECEIPT", "file": SimpleUploadedFile("r.pdf", PDF)}, format="multipart")

    def share(self, work_id):
        self.c.post(f"{API}/works/{work_id}/claims/", {"holder": self.m.legal_name, "kind": "COPYRIGHT_OWNERSHIP", "percentage": "100"}, format="json")

    def song(self, title="Alone"):
        w = Work.objects.get(pk=self.c.post(f"{API}/works/", {"title": title}, format="json").data["id"])
        self.files(f"{API}/works/{w.id}")
        self.share(w.id)
        return w, f"{API}/works/{w.id}"

    def test_song_alone_is_paid_for_then_submitted(self):
        w, u = self.song()
        self.assertEqual(self.c.get(f"{u}/").data["fee"], "4.00")
        p = self.c.post(f"{u}/submit/", {"declared": True}, format="json").data["payment"]
        self.assertEqual((p["amount"], p["about"], p["purpose_label"]), ("4.00", "Alone", "Song registration"))
        self.assertEqual(self.c.post(f"{u}/submit/", {"declared": True}, format="json").data["payment"]["reference"], p["reference"])  # a double tap is one payment
        w.refresh_from_db()
        self.assertEqual(w.status, "DRAFT")
        settle(Payment.objects.get(reference=p["reference"]))
        w.refresh_from_db()
        self.assertEqual((w.status, str(TechFeeEntry.objects.get().amount)), ("SUBMITTED", "4.00"))

    def test_two_songs_can_wait_for_payment_at_once(self):
        refs = {self.c.post(f"{self.song(t)[1]}/submit/", {"declared": True}, format="json").data["payment"]["reference"] for t in ("One", "Two")}
        self.assertEqual(len(refs), 2)

    def test_a_failed_payment_submits_nothing(self):
        w, u = self.song()
        settle(Payment.objects.get(reference=self.c.post(f"{u}/submit/", {"declared": True}, format="json").data["payment"]["reference"]), ok=False)
        w.refresh_from_db()
        self.assertEqual((w.status, TechFeeEntry.objects.count()), ("DRAFT", 0))

    def test_corrected_song_is_not_charged_again(self):
        w, u = self.song()
        submit_and_pay(self.c, u)
        w.refresh_from_db()
        svc.reject_work(w, make_super("o@example.zm"), "Fix the title")
        r = self.c.post(f"{u}/submit/", {"declared": True}, format="json")
        self.assertEqual((r.status_code, r.data["status"], TechFeeEntry.objects.count()), (200, "SUBMITTED", 1))

    def test_song_changed_while_paying_keeps_the_payment(self):
        w, u = self.song()
        p = Payment.objects.get(reference=self.c.post(f"{u}/submit/", {"declared": True}, format="json").data["payment"]["reference"])
        self.c.delete(f"{u}/artwork/?side=back")
        self.assertEqual(settle(p).status, "SUCCEEDED")
        w.refresh_from_db()
        self.assertEqual(w.status, "DRAFT")
        self.assertTrue(self.m.user.zam_notifications.filter(title="Paid, but not submitted yet").exists())
        self.files(u)
        self.assertEqual(self.c.post(f"{u}/submit/", {"declared": True}, format="json").data["status"], "SUBMITTED")

    def test_album_pays_once_for_all_its_songs(self):
        a = self.c.post(f"{API}/albums/", {"title": "Ten"}, format="json").data
        u = f"{API}/albums/{a['id']}"
        self.files(u, album=True)
        for t in ("A", "B", "C"):
            tracks = self.c.post(f"{u}/tracks/", {"title": t}, format="json").data["tracks"]
        for t in tracks:
            self.share(t["id"])
            self.assertEqual(self.c.get(f"{API}/works/{t['id']}/").data["fee"], "0.00")
        self.assertEqual(submit_and_pay(self.c, u).data["status"], "SUBMITTED")
        self.assertEqual(str(TechFeeEntry.objects.get().amount), "4.00")
        self.assertEqual(set(Work.objects.filter(album_id=a["id"]).values_list("status", flat=True)), {"SUBMITTED"})

    @override_settings(MOCK_PROVIDER_ENABLED=False)
    def test_songs_stay_free_until_online_payment_opens(self):
        self.assertFalse(pay.payments_open(self.m))
        _, u = self.song()
        self.assertEqual(self.c.get(f"{u}/").data["fee"], "0.00")
        self.assertEqual((self.c.post(f"{u}/submit/", {"declared": True}, format="json").status_code, Payment.objects.filter(purpose="SONG").count()), (200, 0))

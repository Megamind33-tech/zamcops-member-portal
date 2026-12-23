"""The letter of clearance: every writer, member number and share is on it, however many there are."""
import io
from decimal import Decimal
from types import SimpleNamespace as N

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.memberships.models import Member
from apps.payments.models import Payment
from apps.repertoire import services as svc
from apps.repertoire.models import Album, Work
from apps.zamapi import papers
from apps.zcore.models import AuditLog, Notification

from .helpers import ANSWERS, activate, make_member, make_super, submit_and_pay
from .test_api import API, PDF, client_for, png


def rows(items):
    return N(all=lambda: items, select_related=lambda *a: items)


def work(names, title="River Song"):
    people = [N(name=n, is_member=bool(k), id=i, member=N(member_number=k)) for i, (n, k, _) in enumerate(names)]
    return N(reference="ZW-2026-000001", reviewed_at=timezone.now(), created_at=None, submitted_by=N(legal_name="Test Writer", member_number="ZAMC-CO-00001"), title=title, alt_titles=rows([]),
             get_work_type_display=lambda: "Song", language="", declared_at=None, album_id=None, on_behalf_of_id=None, claims=rows([N(kind="COPYRIGHT_OWNERSHIP", is_current=True, holder_id=i, percentage=Decimal(x[2])) for i, x in enumerate(names)]),
             contributions=rows([N(party=p, get_role_display=lambda: "Composer") for p in people]))


class LetterTests(TestCase):
    def pages(self, *args):
        return [p.extract_text() for p in PdfReader(io.BytesIO(papers.song_letter(work(*args)))).pages]

    def test_names_numbers_and_shares(self):
        text = self.pages([("Test Writer", "ZAMC-CO-00001", "62.50"), ("Other <Writer>", "", "37.50")])
        self.assertEqual(len(text), 1)
        for part in ("Letter of Clearance", "River Song", "ZAMC-CO-00001", "62.5%", "Other <Writer>", "Not a member", "37.5%"):
            self.assertIn(part, text[0])

    def test_no_writer_is_lost_on_a_long_list(self):
        for n in (4, 5, 6, 7, 8, 9, 10, 25, 40):
            text = self.pages([(f"Writer {i:02} End", f"ZAMC-CO-{i:05}", "2.50") for i in range(n)], "A long title " * 19)
            for i in range(n):
                self.assertEqual(sum(t.count(f"Writer {i:02} End") for t in text), 1, (n, i))
            self.assertIn("Writer", text[-1])  # the signature never stands on a page alone
            self.assertIn("Board Secretary", text[-1])


class AlbumLetterTests(TestCase):
    """One letter for the album, only when every song is decided, and only what the member really confirmed."""

    def setUp(self):
        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.c = client_for(self.m.user)
        su = make_super("letters@example.zm", "x" * 12)
        su.is_2fa_enabled = True
        su.save()
        self.officer, self.staff = su, client_for(su)
        self.a = Album.objects.get(pk=self.c.post(f"{API}/albums/", {"title": "Songs of the Kafue"}, format="json").data["id"])
        self.u = f"{API}/albums/{self.a.pk}"
        for side in ("front", "back"):
            self.c.post(f"{self.u}/artwork/", {"file": SimpleUploadedFile("c.png", png()), "side": side}, format="multipart")
        self.c.post(f"{self.u}/details/", {"release_url": "https://www.boomplay.com/albums/7"}, format="json")
        for t in ("First Song", "Second Song", "Third Song"):
            self.c.post(f"{self.u}/tracks/", {"title": t}, format="json")
        for w in self.a.tracks.all():
            self.c.post(f"{API}/works/{w.pk}/claims/", {"holder": self.m.legal_name, "kind": "COPYRIGHT_OWNERSHIP", "percentage": "100"}, format="json")

    def submit(self, **data):
        """Ticked: submitted and paid for. Otherwise only the attempt."""
        return submit_and_pay(self.c, self.u) if data.get("declared") is True else self.c.post(f"{self.u}/submit/", data, format="json")

    def text(self, r):
        return " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages).split())

    def test_nothing_is_submitted_or_charged_without_the_tick(self):
        self.c.post(f"{self.u}/credits/", ANSWERS, format="json")
        for data in ({}, {"declared": False}, {"declared": "yes"}):
            self.assertEqual(self.submit(**data).status_code, 400)
        self.a.refresh_from_db()
        self.assertEqual((self.a.submitted_at, self.a.declared_at, Payment.objects.filter(purpose="ALBUM").count()), (None, None, 0))
        self.assertEqual(self.submit(declared=True).status_code, 200)
        self.assertEqual(self.a.tracks.filter(declared_at__isnull=False, status="SUBMITTED").count(), 3)
        self.assertTrue(AuditLog.objects.filter(action="declaration.accept").exists())

    def test_a_single_song_needs_the_tick_too(self):
        self.submit(declared=True)
        w = self.a.tracks.first()
        svc.reject_work(w, self.officer, "Fix the title")
        self.assertEqual(self.c.post(f"{API}/works/{w.pk}/submit/").status_code, 400)
        w.refresh_from_db()
        self.assertEqual(w.status, "REJECTED")
        self.assertEqual(self.c.post(f"{API}/works/{w.pk}/submit/", {"declared": True}, format="json").data["status"], "SUBMITTED")

    def test_the_letter_waits_for_every_song_and_lists_only_approved_ones(self):
        self.submit(declared=True)
        self.a.refresh_from_db()
        one, two, three = self.a.tracks.order_by("id")
        letter, check = f"{self.u}/clearance.pdf", f"{API}/verify/work/{self.a.reference}/"
        self.assertEqual(APIClient().get(check).status_code, 404)
        svc.approve_work(one, self.officer)
        svc.approve_work(two, self.officer)
        self.assertEqual(self.c.get(letter).status_code, 409)
        self.assertFalse(self.c.get(f"{self.u}/").data["letter"])
        self.assertEqual(self.c.get(f"{API}/works/{one.pk}/clearance.pdf").status_code, 200)  # a member in a hurry has the song's own letter
        svc.reject_work(three, self.officer, "Not yours")
        self.assertTrue(self.c.get(f"{self.u}/").data["letter"])
        self.assertTrue(Notification.objects.filter(user=self.m.user, title="Album letter ready").exists())
        text = self.text(self.c.get(letter))
        for part in ("Songs of the Kafue", "First Song", "Second Song", self.m.member_number, f"ZAMCOPS/CL/{self.a.reference}", "two (2) musical works", "confirmed that everything submitted is true", "Board Secretary"):
            self.assertIn(part, text)
        self.assertNotIn("Third Song", text)
        self.assertEqual([s["title"] for s in APIClient().get(check).data["songs"]], ["First Song", "Second Song"])
        self.assertEqual(self.staff.get(f"{API}/staff/works/{one.pk}/album-clearance.pdf").status_code, 200)
        self.assertEqual(self.c.get(f"{API}/staff/works/{one.pk}/album-clearance.pdf").status_code, 403)
        other = client_for(activate(make_member("AUTHOR", Member.Status.DRAFT)).user)
        self.assertEqual(other.get(letter).status_code, 404)

    def test_no_letter_when_every_song_was_refused(self):
        self.submit(declared=True)
        for w in self.a.tracks.all():
            svc.reject_work(w, self.officer, "No")
        self.assertEqual(self.c.get(f"{self.u}/clearance.pdf").status_code, 409)

    def test_an_older_song_never_claims_a_tick(self):
        self.submit(declared=True)
        w = self.a.tracks.first()
        svc.approve_work(w, self.officer)
        Work.objects.filter(pk=w.pk).update(declared_at=None)
        text = self.text(self.c.get(f"{API}/works/{w.pk}/clearance.pdf"))
        self.assertNotIn("confirmed that everything", text)
        self.assertIn("rests on the information", text)

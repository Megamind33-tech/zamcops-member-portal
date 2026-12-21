from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from apps.memberships.models import Member
from apps.repertoire import services as svc

from .helpers import activate, make_member
from .test_api import API, client_for


class YouTubeLinkTests(TestCase):
    def setUp(self):
        self.m = activate(make_member("COMPOSER", Member.Status.DRAFT))
        self.c = client_for(self.m.user)

    def test_only_youtube_links_are_accepted(self):
        self.assertEqual(svc.clean_youtube("youtu.be/abc123"), "https://youtu.be/abc123")
        self.assertEqual(svc.clean_youtube("https://www.youtube.com/watch?v=abc123"), "https://www.youtube.com/watch?v=abc123")
        self.assertEqual(svc.clean_youtube(""), "")
        for bad in ("https://evil.example/watch?v=1", "https://youtube.com.evil.example/x", "https://youtube.com/", "javascript:alert(1)"):
            with self.assertRaises(svc.RepertoireError):
                svc.clean_youtube(bad)

    def test_link_set_on_create_and_changed_later(self):
        w = self.c.post(f"{API}/works/", {"title": "Kwacha", "youtube_url": "https://youtu.be/abc123"}, format="json").data
        self.assertEqual(w["youtube_url"], "https://youtu.be/abc123")
        r = self.c.post(f"{API}/works/{w['id']}/youtube/", {"youtube_url": "https://example.com/x"}, format="json")
        self.assertEqual(r.status_code, 409)
        r = self.c.post(f"{API}/works/{w['id']}/youtube/", {"youtube_url": ""}, format="json")
        self.assertEqual(r.data["youtube_url"], "")

    def test_catalogue_rows_take_a_youtube_link(self):
        pub = activate(make_member("PUBLISHER", Member.Status.DRAFT))
        c = client_for(pub.user)
        cid = c.post(f"{API}/catalogues/", {"name": "C"}, format="json").data["id"]
        f = SimpleUploadedFile("w.csv", b"title,composers,youtube_link\nOne,Jane Banda,https://youtu.be/abc\nTwo,Jane Banda,https://vimeo.com/1\n")
        r = c.post(f"{API}/catalogues/{cid}/import/", {"file": f}, format="multipart").data
        self.assertEqual(r["created"], 1)
        self.assertIn("YouTube", r["errors"][0]["problem"])

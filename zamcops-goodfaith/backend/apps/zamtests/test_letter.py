"""The letter of clearance: every writer, member number and share is on it, however many there are."""
import io
from decimal import Decimal
from types import SimpleNamespace as N

from django.test import TestCase
from django.utils import timezone
from pypdf import PdfReader

from apps.zamapi import pdfs


def rows(items):
    return N(all=lambda: items, select_related=lambda *a: items)


def work(names, title="River Song"):
    people = [N(name=n, is_member=bool(k), id=i, member=N(member_number=k)) for i, (n, k, _) in enumerate(names)]
    return N(reference="ZW-2026-000001", reviewed_at=timezone.now(), created_at=None, submitted_by=N(legal_name="Test Writer", member_number="ZAMC-CO-00001"), title=title, alt_titles=rows([]),
             get_work_type_display=lambda: "Song", language="", album_id=None, on_behalf_of_id=None, claims=rows([N(kind="COPYRIGHT_OWNERSHIP", is_current=True, holder_id=i, percentage=Decimal(x[2])) for i, x in enumerate(names)]),
             contributions=rows([N(party=p, get_role_display=lambda: "Composer") for p in people]))


class LetterTests(TestCase):
    def pages(self, *args):
        return [p.extract_text() for p in PdfReader(io.BytesIO(pdfs.work_clearance_letter(work(*args)))).pages]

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
            self.assertIn("Authorised officer", text[-1])

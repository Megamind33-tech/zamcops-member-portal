"""A member's record is completed from their KYC form, and they are asked for whatever is still missing."""
from datetime import date, timedelta
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone

from apps.memberships import details
from apps.memberships.models import Member, MemberDocument
from apps.wipo import kyc
from apps.wipo.models import KycRecord, WipoName, WipoParty
from apps.zcore.models import Notification

from .helpers import make_member
from .test_api import client_for
from .test_claimed import ClaimedTests as Base
from .test_invites import API
from .test_staff_api import S


def answers(party, **kw):
    return KycRecord.objects.create(**{"fingerprint": f"f{KycRecord.objects.count()}", "party": party, "status": "APPLIED", "submitted_at": timezone.now(), "last_name": "Composer",
                                       "first_name": "Chanda", "birth_date": date(1980, 5, 1), "nationality": "Zambian", "id_number": "123456/10/1", "mobile": "+260977111222",
                                       "home_address": "Plot 5", "town": "Lusaka", "postal_address": "N/A", "bank_account": "1234567890", **kw})


def other(category="COMPOSER", **kw):
    m = make_member(category)
    for f, v in kw.items():
        setattr(m, f, v)
    m.save()
    return m


def pdf():
    return SimpleUploadedFile("id.pdf", b"%PDF-1.4 test", content_type="application/pdf")


class DetailsTests(Base):
    def setUp(self):
        super().setUp()
        self.party = WipoParty.objects.get(party_id=10)

    def active(self):
        m = self.claim()
        self.pay(m)
        m.refresh_from_db()
        self.assertEqual(m.status, "ACTIVE")
        return m

    def test_the_kyc_form_fills_the_record_when_they_open_the_account(self):
        answers(self.party)
        m = self.claim()
        self.assertEqual((m.nationality, m.national_id_type, m.national_id_number, m.physical_address, m.postal_address, m.date_of_birth),
                         ("Zambian", "NRC", "123456/10/1", "Plot 5, Lusaka", "", date(1980, 5, 1)))
        self.assertTrue(m.identity_hash)

    def test_someone_who_opened_it_before_is_completed_and_nothing_is_replaced(self):
        m = self.active()
        Member.objects.filter(pk=m.pk).update(nationality="Malawian", physical_address="", national_id_number="")
        answers(self.party)
        out = StringIO()
        call_command("fill_member_details", stdout=out)
        call_command("fill_member_details", stdout=out)
        self.assertIn("1 member", out.getvalue())
        self.assertIn("0 member", out.getvalue())
        m.refresh_from_db()
        self.assertEqual((m.nationality, m.physical_address, m.national_id_number), ("Malawian", "Plot 5, Lusaka", "123456/10/1"))

    def test_an_id_or_phone_of_another_member_is_left_out(self):
        other("COMPOSER", national_id_type="NRC", national_id_number="123456101", phone="0977111222")
        answers(self.party)
        m = self.claim()
        self.assertEqual((m.national_id_number, m.nationality), ("", "Zambian"))
        self.assertNotEqual(m.phone_normalized, "+260977111222")

    def test_a_phone_shared_with_another_member_does_not_stop_the_claim(self):
        other("COMPOSER", phone="0977111222")
        self.party.contacts = [{"type": "EMAIL", "value": "chanda@example.zm"}, {"type": "TEL", "value": "0977 111 222"}]
        self.party.save()
        self.assertEqual(self.claim().phone, "")

    def test_officers_and_the_member_see_when_they_registered_with_zamcops(self):
        self.party.affiliation_start = date(1998, 3, 4)
        self.party.save()
        m, ro = self.active(), self.c
        new = other(status="ACTIVE", registered_on=date(2026, 7, 1))
        rows = {r["id"]: r for r in ro.get(f"{S}/members/").data["results"]}
        self.assertEqual((rows[m.pk]["joined_on"], rows[m.pk]["registered_on"], rows[new.pk]["joined_on"]), (date(1998, 3, 4), timezone.localdate(), date(2026, 7, 1)))
        self.assertEqual(ro.get(f"{S}/applications/{m.pk}/").data["joined_on"], date(1998, 3, 4))
        self.assertEqual(client_for(m.user).get(f"{API}/me/").data["joined_on"], date(1998, 3, 4))
        self.assertIn("1998-03-04", ro.get(f"{S}/members/export.csv").content.decode())
        for wrong in (date(5201, 7, 12), date(1910, 12, 14)):  # still to come, and before they were born
            WipoParty.objects.filter(pk=self.party.pk).update(affiliation_start=wrong, birth_date=date(1980, 5, 1))
            d = ro.get(f"{S}/applications/{m.pk}/").data
            self.assertEqual((d["joined_on"], d["joined_wrong"]), (None, wrong))
        WipoParty.objects.update(affiliation_start=None)  # their portal date is not passed off as the day they joined
        self.assertIsNone(ro.get(f"{S}/applications/{m.pk}/").data["joined_on"])

    def register(self, address="Plot 1, Ndola", phone="0966000111"):
        self.party.addresses = [{"type": "", "text": address}]
        self.party.contacts = [{"type": "EMAIL", "value": "chanda@example.zm"}, {"type": "TEL", "value": phone}]
        self.party.save()

    def test_without_a_kyc_form_wipo_connect_fills_the_record(self):
        self.register()
        m = self.claim()
        self.assertEqual((m.physical_address, m.phone_normalized), ("Plot 1, Ndola", "+260966000111"))
        Member.objects.filter(pk=m.pk).update(physical_address="", phone="", phone_normalized="")  # opened before this
        self.assertEqual(kyc.fill_all(), 1)
        m.refresh_from_db()
        self.assertEqual((m.physical_address, m.phone), ("Plot 1, Ndola", "+260966000111"))

    def test_the_kyc_form_wins_over_wipo_connect_even_when_it_comes_later(self):
        self.register()
        m = self.claim()
        answers(self.party)
        self.assertEqual((kyc.fill_all(), kyc.fill_all()), (1, 0))
        m.refresh_from_db()
        self.assertEqual((m.physical_address, m.phone), ("Plot 5, Lusaka", "+260977111222"))

    def test_a_town_alone_does_not_replace_a_full_address(self):
        self.register()
        answers(self.party, home_address="")
        self.assertEqual(self.claim().physical_address, "Plot 1, Ndola")

    def test_what_the_member_or_an_officer_put_in_stays(self):
        self.register()
        m = self.claim()
        Member.objects.filter(pk=m.pk).update(physical_address="Plot 9, Kitwe")
        answers(self.party)
        kyc.fill_all()
        m.refresh_from_db()
        self.assertEqual(m.physical_address, "Plot 9, Kitwe")

    def test_an_officer_compares_the_two(self):
        self.register()
        answers(self.party)
        m = self.claim()
        d = self.c.get(f"{S}/applications/{m.id}/").data["sources"]
        row = next(r for r in d["rows"] if r["label"] == "Address")
        self.assertEqual((row["wipo"], row["kyc"], row["now"], row["differ"]), ("Plot 1, Ndola", "Plot 5, Lusaka", "Plot 5, Lusaka", True))
        self.assertTrue(d["has_kyc"])
        with patch("apps.zamapi.staff.can_open", lambda u, page: page != "wipo"):
            d = self.c.get(f"{S}/applications/{m.id}/").data["sources"]
        self.assertEqual({r["wipo"] for r in d["rows"]}, {""})

    def test_a_successors_answers_are_never_used(self):
        answers(self.party, status="SUCCESSOR")
        self.assertEqual(self.claim().national_id_number, "")

    def test_an_active_member_can_add_what_is_blank_and_nothing_else(self):
        WipoParty.objects.filter(pk=self.party.pk).update(nationality="")  # WIPO Connect has none to fill it from
        m = self.active()
        c = client_for(m.user)
        me = c.get(f"{API}/me/").data
        self.assertIn("national_id_number", me["can_fill"])
        self.assertLessEqual({"national_id_number", "nationality", "id_document", "id_back_document", "photo", "signature"}, set(me["still_needed"]))
        self.assertEqual(c.patch(f"{API}/me/", {"legal_name": "Someone Else"}).status_code, 409)
        self.assertEqual(c.patch(f"{API}/me/", {"nationality": "Zambian", "legal_name": "Someone Else"}).status_code, 409)
        r = c.patch(f"{API}/me/", {"nationality": "Zambian", "national_id_type": "NRC", "national_id_number": "222222/10/1"})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(c.patch(f"{API}/me/", {"national_id_number": "333333/10/1"}).status_code, 409)  # ZAMCOPS holds it now
        up = lambda kind: c.post(f"{API}/me/documents/", {"doc_type": kind, "file": pdf()}, format="multipart").status_code
        self.assertEqual([up("ID"), up("ID"), up("ID_BACK"), up("ADDRESS")], [201, 409, 201, 409])
        MemberDocument.objects.filter(member=m, doc_type="ID").update(review="REJECTED")
        self.assertIn("id_document", c.get(f"{API}/me/").data["still_needed"])
        self.assertEqual(up("ID"), 201)  # a refused one is replaced
        self.assertIn("complete_details", [a["code"] for a in c.get(f"{API}/me/dashboard/").data["next_actions"]])

    def test_reminders_go_three_times_a_week_apart_then_stop(self):
        m = self.active()
        mail.outbox.clear()
        sent = []
        for _ in range(5):
            sent += [details.remind(), details.remind()]
            Notification.objects.filter(user=m.user, title=details.TITLE).update(created_at=timezone.now() - timedelta(days=8))
        self.assertEqual(sent, [1, 0, 1, 0, 1, 0, 0, 0, 0, 0])
        self.assertEqual(len(mail.outbox), 3)
        self.assertIn("photo of the NRC back", mail.outbox[0].body)
        self.assertIn("/membership", mail.outbox[0].body)

    def test_an_officer_sees_what_is_missing_and_asks(self):
        m = self.active()
        d = self.c.get(f"{S}/applications/{m.id}/").data
        self.assertIn("face photo for the ID card", d["still_needed"])
        self.assertIn(m.id, [r["id"] for r in self.members(details="missing")["results"]])
        self.assertEqual(self.c.post(f"{S}/applications/{m.id}/ask-details/").status_code, 200)
        self.assertEqual(self.c.post(f"{S}/applications/{m.id}/ask-details/").status_code, 409)  # once a day

    def test_the_list_follows_the_same_rule_as_the_record(self):
        for cat in ["COMPOSER", "AUTHOR", "PUBLISHER"]:
            make_member(cat)
        full = other("COMPOSER", national_id_type="PASSPORT", nationality="Zambian")
        MemberDocument.objects.get_or_create(member=full, doc_type="ID", defaults={"file": "x.pdf"})
        Member.objects.filter(pk=full.pk).update(photo="p.jpg", signature="s.png")
        self.active()
        listed = set(Member.objects.filter(details.incomplete()).values_list("pk", flat=True))
        self.assertEqual(listed, {m.pk for m in Member.objects.all() if details.still_needed(m)})
        self.assertNotIn(full.pk, listed)


for name in [n for n in dir(Base) if n.startswith("test_")]:
    setattr(DetailsTests, name, None)  # only the helpers are borrowed
del Base

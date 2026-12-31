"""Lenco mobile money. Lenco itself is replaced by `fake`; no request leaves the tests."""
import hashlib
import hmac
import json
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.memberships.models import Member
from apps.payments import services as pay
from apps.payments.models import Payment, TechFeeEntry, Transaction
from apps.payments.providers.lenco import LencoError, clean_phone

from .helpers import make_member
from .test_api import API, client_for

KEY = "test-key"
ON = {"PAYMENT_PROVIDER": "apps.payments.providers.lenco.LencoProvider", "LENCO_API_KEY": KEY, "PAYMENTS_LIVE": True, "MOCK_PROVIDER_ENABLED": False}


@override_settings(**ON)
class LencoTests(TestCase):
    def setUp(self):
        self.m = make_member("COMPOSER", status=Member.Status.PENDING_PAYMENT)
        self.c = client_for(self.m.user)
        self.sent, self.books, self.answer = [], {}, None
        p = patch("apps.payments.providers.lenco.call", self.fake)
        p.start()
        self.addCleanup(p.stop)

    def fake(self, method, path, body=None):
        if method == "POST":
            self.sent.append(body)
            if self.answer:
                raise self.answer
            if body["reference"] in self.books:
                raise LencoError("Duplicate reference", 400)
            self.books[body["reference"]] = {"id": f"id-{len(self.sent)}", "reference": body["reference"], "amount": f"{body['amount']:.2f}", "currency": "ZMW", "status": "pay-offline",
                                             "mobileMoneyDetails": {"phone": body["phone"], "accountName": "Private Name"}}
            return {"data": self.books[body["reference"]]}
        ref = path.rsplit("/", 1)[1]
        if ref not in self.books:
            raise LencoError("Payment details was not found", 404)
        return {"data": self.books[ref]}

    def new(self):
        return pay.start_payment(self.m, "MEMBERSHIP_FIRST")[0]

    def ask(self, p, phone="0977 123 456", operator="airtel"):
        return self.c.post(f"{API}/payments/{p.reference}/mobile-money/", {"phone": phone, "operator": operator}, format="json")

    def verify(self, p):
        return self.c.post(f"{API}/payments/{p.reference}/verify/").data["status"]

    def test_member_approves_on_the_phone(self):
        p = self.new()
        self.assertIn(f"/pay/{p.reference}", self.c.post(f"{API}/payments/{p.reference}/pay/").data["redirect_url"])
        self.assertEqual(self.sent, [])  # opening the page charges nothing
        r = self.ask(p, "+260977123456")
        self.assertEqual((r.status_code, r.data["status"], r.data["waiting"]), (200, "PENDING", True))
        self.assertEqual({k: self.sent[0][k] for k in ("amount", "phone", "operator", "country", "bearer")}, {"amount": 105.0, "phone": "0977123456", "operator": "airtel", "country": "zm", "bearer": "merchant"})
        self.assertEqual(self.verify(p), "PENDING")
        self.books[p.reference]["status"] = "successful"
        self.assertEqual(self.verify(p), "SUCCEEDED")
        self.assertNotIn("Private Name", json.dumps(Transaction.objects.get().raw))

    def test_second_tap_sends_no_second_prompt(self):
        p = self.new()
        self.ask(p)
        self.ask(p)
        self.assertEqual(len(self.sent), 1)

    def test_lost_answer_is_not_a_second_charge(self):
        p = self.new()
        self.answer = LencoError("Lenco could not be reached.")
        self.assertEqual(self.ask(p).data["waiting"], True)
        self.answer = None
        self.books[p.reference] = {"id": "x", "reference": p.reference, "amount": "105.00", "currency": "ZMW", "status": "successful"}
        self.assertEqual(self.ask(p).data["status"], "SUCCEEDED")
        self.assertEqual(len(self.sent), 1)

    def test_refused_number_can_be_corrected(self):
        p = self.new()
        self.answer = LencoError("Invalid mobile number", 400)
        self.assertEqual(self.ask(p).status_code, 409)
        self.answer = None
        self.assertEqual(self.ask(p).data["waiting"], True)

    def test_bad_input_never_reaches_lenco(self):
        p = self.new()
        for phone, op in (("12", "airtel"), ("", "mtn"), ("0977123456", "tnm"), ("0977123456", "")):
            self.assertEqual(self.ask(p, phone, op).status_code, 409)
        self.assertEqual(self.sent, [])
        self.assertEqual(clean_phone("260 96 1111111"), "0961111111")

    def test_failed_payment_can_be_tried_again(self):
        p = self.new()
        self.ask(p)
        self.books[p.reference].update(status="failed", reasonForFailure="Not enough funds")
        self.assertEqual(self.verify(p), "FAILED")
        again = self.c.post(f"{API}/payments/{p.reference}/retry/").data
        self.assertEqual((again["status"], again["amount"], again["reference"] != p.reference), ("PENDING", "105.00", True))
        self.assertEqual(self.c.post(f"{API}/payments/{p.reference}/retry/").data["reference"], again["reference"])

    def test_an_unanswered_prompt_can_be_sent_again(self):
        p = self.new()
        self.ask(p)
        resend = lambda x: self.c.post(f"{API}/payments/{x.reference}/resend/")  # noqa: E731
        self.assertEqual(resend(p).status_code, 409)  # too soon
        Payment.objects.update(charge_sent_at=timezone.now() - timedelta(minutes=4))
        new = resend(p).data
        self.assertEqual((new["status"], new["waiting"], new["amount"], new["reference"] != p.reference), ("PENDING", False, "105.00", True))
        self.assertEqual(resend(p).data["reference"], new["reference"])  # a second tap makes no third payment
        self.assertEqual(len(self.sent), 1)  # nothing is charged until the member presses Pay
        self.books[p.reference]["status"] = "successful"  # the first one is approved late: still counted
        self.assertEqual(self.verify(p), "SUCCEEDED")
        self.assertEqual(Payment.objects.get(reference=new["reference"]).status, "PENDING")

    def test_money_already_taken_is_never_asked_for_again(self):
        p = self.new()
        self.ask(p)
        Payment.objects.update(charge_sent_at=timezone.now() - timedelta(minutes=4))
        self.books[p.reference]["status"] = "successful"
        r = self.c.post(f"{API}/payments/{p.reference}/resend/").data
        self.assertEqual((r["status"], r["reference"], Payment.objects.count()), ("SUCCEEDED", p.reference, 1))

    def test_a_prompt_lenco_never_got_is_sent_on_the_same_payment(self):
        p = self.new()
        self.ask(p)
        self.books.clear()
        Payment.objects.update(charge_sent_at=timezone.now() - timedelta(minutes=4))
        r = self.c.post(f"{API}/payments/{p.reference}/resend/").data
        self.assertEqual((r["reference"], r["waiting"]), (p.reference, False))

    def test_wrong_amount_is_never_charged_again(self):
        p = self.new()
        self.ask(p)
        self.books[p.reference].update(status="successful", amount="1.00")
        self.assertEqual(self.verify(p), "FAILED")
        self.assertEqual(self.c.post(f"{API}/payments/{p.reference}/retry/").status_code, 409)

    def test_new_amount_waits_for_the_open_prompt(self):
        p = self.new()
        self.ask(p)
        with self.assertRaises(pay.PaymentError):
            pay.start_payment(self.m, "MEMBERSHIP_FIRST", amount=p.amount + 1)
        self.books.clear()  # Lenco never received it
        Payment.objects.update(charge_sent_at=timezone.now() - timedelta(minutes=10))
        self.assertNotEqual(pay.start_payment(self.m, "MEMBERSHIP_FIRST", amount=p.amount + 1)[0].pk, p.pk)

    def hook(self, data, event="collection.successful", key=KEY):
        body = json.dumps({"event": event, "data": data}).encode()
        sig = hmac.new(hashlib.sha256(key.encode()).hexdigest().encode(), body, hashlib.sha512).hexdigest()
        return self.client.post(f"{API}/payments/webhook/", body, content_type="application/json", headers={"X-Lenco-Signature": sig}).status_code

    def test_webhook(self):
        p = self.new()
        data = {"id": "w1", "reference": p.reference, "amount": "105.00", "currency": "ZMW", "status": "successful"}
        self.assertEqual(self.hook(data, key="forged"), 400)
        p.refresh_from_db()
        self.assertEqual(p.status, "PENDING")
        self.assertEqual((self.hook(data), self.hook(data)), (200, 200))
        p.refresh_from_db()
        self.assertEqual((p.status, Transaction.objects.count()), ("SUCCEEDED", 1))
        self.assertEqual(self.hook({"id": "t"}, "transfer.successful"), 200)  # genuine, not ours: accepted so it is not resent
        self.assertEqual(self.hook({**data, "reference": "TEST-1"}), 200)

    def test_webhook_signed_with_the_dashboard_secret(self):
        p = self.new()
        body = json.dumps({"event": "collection.successful", "data": {"id": "w1", "reference": p.reference, "amount": "105.00", "currency": "ZMW", "status": "successful"}}).encode()

        def post(key):
            sig = hmac.new(key.encode(), body, hashlib.sha512).hexdigest()
            return self.client.post(f"{API}/payments/webhook/", body, content_type="application/json", headers={"X-Lenco-Signature": sig}).status_code

        hashed = hashlib.sha256(b"hook-secret").hexdigest()
        self.assertEqual((post("hook-secret"), post(""), post(hashlib.sha256(b"").hexdigest())), (400, 400, 400))  # not saved on the server yet
        with self.settings(LENCO_WEBHOOK_SECRET="hook-secret"):
            self.assertEqual((post("other"), post("hook-secret"), post(hashed)), (400, 200, 200))
        p.refresh_from_db()
        self.assertEqual(p.status, "SUCCEEDED")

    def test_only_test_accounts_can_pay_before_going_live(self):
        with self.settings(PAYMENTS_LIVE=False, PAYMENT_TEST_EMAILS=["someone@example.zm"]):
            self.assertFalse(pay.payments_open(self.m))
            with self.assertRaises(pay.PaymentError):
                self.new()
        with self.settings(PAYMENTS_LIVE=False, PAYMENT_TEST_EMAILS=[self.m.user.email]):
            self.assertEqual(self.new().status, "PENDING")
        with self.settings(LENCO_API_KEY=""):
            self.assertFalse(pay.payments_open(self.m))

    def test_sandbox_is_for_test_accounts_and_earns_nothing(self):
        with self.settings(LENCO_API_URL="https://sandbox.lenco.co/access/v2"):
            self.assertFalse(pay.payments_open(self.m))  # even with PAYMENTS_LIVE on
            with self.settings(PAYMENT_TEST_EMAILS=[self.m.user.email]):
                p = self.new()
                self.ask(p)
                self.books[p.reference]["status"] = "successful"
                self.assertEqual(self.verify(p), "SUCCEEDED")
        p.refresh_from_db()
        self.assertEqual((p.provider, TechFeeEntry.objects.count()), ("lenco-sandbox", 0))

    def test_payment_opened_in_the_sandbox_but_paid_live_counts(self):
        with self.settings(LENCO_API_URL="https://sandbox.lenco.co/access/v2", PAYMENT_TEST_EMAILS=[self.m.user.email]):
            p = self.new()
        self.ask(p)
        p.refresh_from_db()
        self.assertEqual(p.provider, "lenco")

    def test_another_member_cannot_use_the_payment(self):
        p = self.new()
        other = client_for(make_member("AUTHOR").user)
        for u in ("mobile-money", "retry"):
            self.assertEqual(other.post(f"{API}/payments/{p.reference}/{u}/", {"phone": "0977123456", "operator": "airtel"}, format="json").status_code, 404)

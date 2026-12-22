"""Moving the service fee to its own account: exactly once, whatever Lenco answers. Lenco is replaced by `fake`."""
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.payments import services as pay
from apps.payments import shares
from apps.payments import statements as st
from apps.payments.models import Payment, TechFeeEntry
from apps.payments.providers.base import Verification
from apps.payments.providers.lenco import LencoError

from .helpers import make_member
from .test_lenco import ON

SPLIT = {**ON, "LENCO_API_URL": "https://api.lenco.co/access/v2", "LENCO_MAIN_ACCOUNT": "main", "LENCO_FEE_ACCOUNT": "fees", "LENCO_SPLIT": True}


@override_settings(**SPLIT)
class SplitTests(TestCase):
    def setUp(self):
        self.sent, self.books, self.answer, self.state = [], {}, None, "successful"
        p = patch("apps.payments.shares.call", self.fake)
        p.start()
        self.addCleanup(p.stop)
        self.p = pay.start_payment(make_member("PUBLISHER"), "MEMBERSHIP_RENEWAL", years=2)[0]
        pay.confirm_payment(self.p.pk, Verification(state="PAID", txn_id="t1", amount=self.p.amount, currency="ZMW"))

    def fake(self, method, path, body=None):
        if method == "GET":
            ref = path.rsplit("/", 1)[1]
            if ref not in self.books:
                raise LencoError("Transfer was not found", 404)
            return {"data": self.books[ref]}
        self.sent.append(body)
        if body["reference"] in self.books:
            raise LencoError("Duplicate reference", 400)
        if self.answer != "refused":
            self.books[body["reference"]] = {"status": self.state, "fee": "0.00", "reasonForFailure": None}
        if self.answer:
            raise LencoError("Insufficient funds", 400) if self.answer == "refused" else LencoError("Lenco could not be reached.")
        return {"data": self.books[body["reference"]]}

    def entry(self):
        return TechFeeEntry.objects.get()

    def test_moves_only_the_fee_and_only_once(self):
        self.assertEqual(shares.move_all()["moved"], 1)
        self.assertEqual(shares.move_all()["moved"], 0)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual({k: self.sent[0][k] for k in ("accountId", "creditAccountId", "amount")}, {"accountId": "main", "creditAccountId": "fees", "amount": 80.0})
        s = st.statement(st.this_month())
        self.assertEqual([Decimal(s[k]) for k in ("earned", "moved", "due")], [80, 80, 0])

    def test_lost_answer_is_looked_up_not_sent_again(self):
        self.answer = "lost"
        self.assertEqual(shares.move_all()["waiting"], 1)
        self.assertEqual(shares.move_all()["moved"], 1)
        self.assertEqual(len(self.sent), 1)

    def test_two_workers_at_once(self):
        a, b = self.entry(), self.entry()
        self.assertEqual(shares.move(a), "moved")
        self.assertEqual(shares.move(b), "skipped")
        self.assertEqual(len(self.sent), 1)

    def test_refused_is_tried_again_under_the_same_reference(self):
        self.answer = "refused"
        shares.move_all()
        self.assertEqual((self.entry().move_note, self.entry().move_asked_at), ("Insufficient funds", None))
        self.answer = None
        self.assertEqual(shares.move_all()["moved"], 1)
        self.assertEqual(len({b["reference"] for b in self.sent}), 1)

    def test_new_reference_only_after_lenco_says_failed(self):
        self.state = "pending"
        shares.move_all()
        shares.move_all()
        self.assertEqual(len(self.sent), 1)
        self.books[self.sent[0]["reference"]]["status"] = "failed"
        self.state = "successful"
        self.assertEqual(shares.move_all()["failed"], 1)
        self.assertEqual(shares.move_all()["moved"], 1)
        self.assertEqual(len({b["reference"] for b in self.sent}), 2)

    def test_refunded_first_stays_refunded_later_is_owed_back(self):
        paid = Payment.objects.get()
        shares.move_all()
        pay.record_refund(paid, paid.amount, "Paid twice", None)
        self.assertEqual(Decimal(st.statement(st.this_month())["due"]), -80)

    def test_refunded_before_the_move_is_not_moved(self):
        paid = Payment.objects.get()
        pay.record_refund(paid, paid.amount, "Paid twice", None)
        self.assertEqual(shares.move_all()["skipped"], 1)
        self.assertEqual(self.sent, [])

    def test_month_paid_by_hand_is_not_moved_and_a_moving_month_is_not_paid(self):
        TechFeeEntry.objects.update(accrued_at=st._bounds(st.parse_month("2026-01"))[0])
        jan = st.parse_month("2026-01")
        with self.assertRaises(pay.PaymentError):
            st.settle(jan, "BANK-1", None)
        with self.settings(LENCO_SPLIT=False):
            st.settle(jan, "BANK-1", None)
        self.assertEqual(shares.move_all()["skipped"], 1)
        self.assertEqual(self.sent, [])

    def test_off_in_the_sandbox_and_until_switched_on(self):
        for off in ({"LENCO_SPLIT": False}, {"LENCO_FEE_ACCOUNT": ""}, {"LENCO_API_URL": "https://sandbox.lenco.co/access/v2"}):
            with self.settings(**off):
                shares.move_all()
        self.assertEqual(self.sent, [])

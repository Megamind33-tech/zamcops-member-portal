import json
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings

from apps.zcore.models import AuditLog
from apps.memberships.models import Member
from apps.payments import services as pay
from apps.payments.models import MockCharge, Payment, Receipt, TechFeeEntry, Transaction
from apps.payments.providers.base import Verification
from apps.payments.providers.mock import MockProvider

from .helpers import make_member, settle


class PaymentTests(TestCase):
    def setUp(self):
        self.m = make_member("COMPOSER", status=Member.Status.PENDING_PAYMENT)

    def new(self, member=None, purpose="MEMBERSHIP_FIRST"):
        return pay.start_payment(member or self.m, purpose)[0]

    def test_amount_comes_from_the_tariff(self):
        self.assertEqual(self.new().amount, Decimal("105.00"))
        pub = make_member("PUBLISHER", status=Member.Status.PENDING_PAYMENT)
        self.assertEqual(self.new(pub).amount, Decimal("1050.00"))
        old = make_member("COMPOSER", status=Member.Status.PENDING_PAYMENT, existing_member=True)
        self.assertEqual(self.new(old).amount, Decimal("55.00"))  # existing members pay K55

    def test_browser_return_does_not_mark_paid(self):
        p = self.new()
        # the member "returns from the gateway" without having paid
        p = pay.verify_and_confirm(p)
        self.assertEqual(p.status, "PENDING")
        self.assertFalse(Transaction.objects.exists())
        self.assertFalse(Receipt.objects.exists())

    def test_server_side_verified_success(self):
        p = settle(self.new())
        self.assertEqual(p.status, "SUCCEEDED")
        self.assertEqual(p.transactions.count(), 1)
        self.assertTrue(p.receipt.number.startswith("RCP-"))
        self.m.refresh_from_db()
        self.assertEqual(self.m.status, "SUBMITTED")

    def test_failed_payment_leaves_member_unpaid_and_can_retry(self):
        p = settle(self.new(), ok=False)
        self.assertEqual(p.status, "FAILED")
        self.m.refresh_from_db()
        self.assertEqual(self.m.status, "PENDING_PAYMENT")
        again = self.new()
        self.assertNotEqual(again.pk, p.pk)
        self.assertEqual(settle(again).status, "SUCCEEDED")

    def test_double_start_reuses_the_open_payment(self):
        a, b = self.new(), self.new()
        self.assertEqual(a.pk, b.pk)
        self.assertEqual(Payment.objects.count(), 1)

    def test_db_refuses_two_open_payments(self):
        self.new()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Payment.objects.create(member=self.m, purpose="MEMBERSHIP_FIRST", amount=100)

    def test_confirm_is_idempotent(self):
        p = settle(self.new())
        v = Verification(state="PAID", txn_id="X1", amount=p.amount, currency="ZMW")
        pay.confirm_payment(p.pk, v)
        pay.confirm_payment(p.pk, v)
        self.assertEqual(p.transactions.count(), 1)
        self.assertEqual(Receipt.objects.count(), 1)
        self.assertEqual(TechFeeEntry.objects.count(), 1)

    def test_replayed_provider_txn_cannot_pay_a_second_payment(self):
        p1 = settle(self.new())
        other = make_member("AUTHOR", status=Member.Status.PENDING_PAYMENT)
        p2 = self.new(other)
        txn = p1.transactions.first().provider_txn_id
        out = pay.confirm_payment(p2.pk, Verification(state="PAID", txn_id=txn, amount=p2.amount, currency="ZMW"))
        self.assertEqual(out.status, "FAILED")
        other.refresh_from_db()
        self.assertEqual(other.status, "PENDING_PAYMENT")

    def test_amount_mismatch_is_not_accepted(self):
        p = self.new()
        out = pay.confirm_payment(p.pk, Verification(state="PAID", txn_id="T9", amount=Decimal("1.00"), currency="ZMW"))
        self.assertEqual(out.status, "FAILED")
        self.assertIn("mismatch", out.failure_reason.lower())

    def test_success_without_txn_id_is_an_error(self):
        p = self.new()
        with self.assertRaises(pay.PaymentError):
            pay.confirm_payment(p.pk, Verification(state="PAID", txn_id="", amount=p.amount, currency="ZMW"))

    def test_webhook_needs_valid_signature(self):
        p = self.new()
        MockProvider.settle(p.reference, True)
        c = MockCharge.objects.get(reference=p.reference)
        body = json.dumps({"reference": p.reference, "state": "PAID", "txn_id": c.txn_id, "amount": "105.00", "currency": "ZMW"}).encode()
        self.assertFalse(pay.handle_webhook(body, {"X-Signature": "bad"}))
        p.refresh_from_db()
        self.assertEqual(p.status, "PENDING")
        with self.settings(PAYMENT_WEBHOOK_SECRET="s3cret"):
            self.assertTrue(pay.handle_webhook(body, {"X-Signature": MockProvider.sign(body)}))
        p.refresh_from_db()
        self.assertEqual(p.status, "SUCCEEDED")

    def test_webhook_refused_when_no_secret_configured(self):
        with self.settings(PAYMENT_WEBHOOK_SECRET=""):
            self.assertFalse(pay.handle_webhook(b"{}", {"X-Signature": MockProvider.sign(b"{}")}))

    def test_service_fee_by_kind_of_payment(self):
        def fee(p):
            return settle(p).tech_fee.amount

        self.assertEqual(fee(self.new()), Decimal("3.00"))
        self.assertEqual(fee(self.new(make_member("AUTHOR", status=Member.Status.PENDING_PAYMENT))), Decimal("3.00"))
        self.assertEqual(fee(self.new(make_member("COMPOSER", status=Member.Status.PENDING_PAYMENT, existing_member=True), "ACTIVATION")), Decimal("3.00"))
        pub = make_member("PUBLISHER", status=Member.Status.PENDING_PAYMENT)
        self.assertEqual(fee(pay.start_payment(pub, "MEMBERSHIP_FIRST", years=3)[0]), Decimal("120.00"))

    def test_composer_renewal_has_no_service_fee(self):
        settle(self.new(purpose="MEMBERSHIP_RENEWAL"))
        self.assertFalse(TechFeeEntry.objects.exists())

    def test_failed_payment_earns_nothing(self):
        settle(self.new(), ok=False)
        self.assertFalse(TechFeeEntry.objects.exists())

    def test_tech_fee_is_not_charged_to_the_member(self):
        p = settle(self.new())
        self.assertEqual(p.amount, Decimal("105.00"))  # member pays the tariff, nothing added

    def test_registration_and_activation_fees_are_non_refundable(self):
        for purpose in ("MEMBERSHIP_FIRST", "ACTIVATION"):
            p = settle(self.new(purpose=purpose))
            self.assertEqual(p.status, "SUCCEEDED")
            with self.assertRaises(pay.PaymentError):
                pay.record_refund(p, Decimal("1"), "please", None)
            p.refresh_from_db()
            self.assertEqual((p.status, p.refunded_total), ("SUCCEEDED", Decimal("0")))

    def test_refund_rules_and_tech_fee_reversal(self):
        p = settle(self.new(make_member("PUBLISHER"), "MEMBERSHIP_RENEWAL"))  # renewals can still be refunded; registration fees cannot
        with self.assertRaises(pay.PaymentError):
            pay.record_refund(p, Decimal("1051"), "too much", None)
        with self.assertRaises(pay.PaymentError):
            pay.record_refund(p, Decimal("10"), "  ", None)
        pay.record_refund(p, Decimal("20"), "partial", None)
        p.refresh_from_db()
        self.assertEqual(p.status, "PARTIALLY_REFUNDED")
        self.assertEqual(p.refundable, Decimal("1020.00"))
        self.assertEqual(TechFeeEntry.objects.get().status, "ACCRUED")
        pay.record_refund(p, Decimal("1020"), "rest", None)
        p.refresh_from_db()
        self.assertEqual(p.status, "REFUNDED")
        self.assertEqual(TechFeeEntry.objects.get().status, "REVERSED")
        with self.assertRaises(pay.PaymentError):
            pay.record_refund(p, Decimal("1"), "again", None)

    def test_reconciliation_report(self):
        from django.utils import timezone

        p = settle(self.new(purpose="MEMBERSHIP_RENEWAL"))
        pay.record_refund(p, Decimal("25"), "goodwill", None)
        today = timezone.localdate()
        r = pay.reconciliation_report(today, today)
        self.assertEqual(r["gross"], Decimal("50.00"))
        self.assertEqual(r["refunded"], Decimal("25.00"))
        self.assertEqual(r["net"], Decimal("25.00"))
        self.assertEqual(r["tech_fee_count"], 0)
        self.assertEqual(r["unreconciled"], 2)
        n = pay.mark_reconciled(Transaction.objects.all(), None, "STMT-1")
        self.assertEqual(n, 2)
        self.assertEqual(pay.reconciliation_report(today, today)["unreconciled"], 0)
        self.assertEqual(r["exceptions"], [])

    def test_payment_events_are_audited(self):
        settle(self.new())
        self.assertTrue(AuditLog.objects.filter(action="payment.succeeded").exists())

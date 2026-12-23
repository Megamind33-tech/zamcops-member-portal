"""Paying members from the Lenco account. Lenco is replaced by `fake`; no figure here is a real one."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pyotp
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings

from apps.payments import shares
from apps.payments import statements as st
from apps.payments.providers.lenco import LencoError
from apps.royalties import bank
from apps.royalties import payouts as po
from apps.royalties import services as roy
from apps.royalties.models import BankTransfer, PayoutBatch, PayoutItem, PayoutRequest

from .helpers import make_member, make_super
from .test_split import SPLIT
from .test_staff_api import S, cl, officer

PW = "x" * 12
ON = {**SPLIT, "LENCO_PAYOUTS": True, "PAYOUT_DAILY_LIMIT": Decimal("1000"), "SERVICE_FEE_PAYOUT_PERCENT": Decimal("4")}


@override_settings(**ON)
class PayoutBase(TestCase):
    def setUp(self):
        cache.clear()
        self.sent, self.books, self.names, self.mode, self.state, self.balance = [], {}, {}, "", "successful", "5000.00"
        for where in ("apps.royalties.payouts.call", "apps.payments.shares.call"):
            p = patch(where, self.fake)
            p.start()
            self.addCleanup(p.stop)
        self.a, self.b = officer("FINANCE_OFFICER"), officer("DISTRIBUTION_OFFICER")
        for u in (self.a, self.b):
            u.totp_secret = pyotp.random_base32()
            u.save()
        self.r = po.release(self.a, "1500", "December", PW, self.code(self.a))
        self.members = [make_member(legal_name=f"Mary Banda{n}", member_number=f"ZAMC-T-{n}") for n in "XY"]
        for n, m in enumerate(self.members):
            roy.post_entry(m, 2026, 1, 100 + n, "", self.a, batch="stmt1")

    def fake(self, method, path, body=None):
        if path.startswith("/resolve/"):
            key = body.get("phone") or body["accountNumber"]
            if self.names.get(key) == "unknown":
                raise LencoError("Account details was not found", 400)
            return {"data": {"accountName": self.names.get(key, "BANDAX MARY")}}
        if path.startswith("/banks"):
            return {"data": [{"id": "1", "name": "Zanaco"}, {"id": "2", "name": "Absa Bank"}]}
        if path.endswith("/balance"):
            return {"data": {"availableBalance": self.balance, "ledgerBalance": self.balance}}
        if method == "GET":
            ref = path.rsplit("/", 1)[1]
            if ref not in self.books:
                raise LencoError("Transfer was not found", 404)
            return {"data": self.books[ref]}
        self.sent.append((path, body))
        if body["reference"] in self.books:
            raise LencoError("Duplicate reference", 400)
        if self.mode == "refused":
            raise LencoError("Restriction on debit account", 400)
        if self.mode != "never arrived":
            self.books[body["reference"]] = {"status": self.state, "fee": "1.00", "reasonForFailure": "Wrong number" if self.state == "failed" else None}
        if self.mode:
            raise LencoError("Lenco could not be reached.")
        return {"data": self.books[body["reference"]]}

    def ask(self, m, amount="50", method="MTN_MOMO", number="0961111111", bank=""):
        return roy.request_payout(m, amount, method, m.legal_name, number, bank)

    def code(self, u=None):
        return pyotp.TOTP((u or self.b).totp_secret).now()

    def ready(self, *requests):
        b = po.prepare(self.b, self.r.pk, [r.pk for r in requests])
        po.run(b.pk)
        b.refresh_from_db()
        return b

    def approved(self, *requests):
        b = self.ready(*requests)
        po.approve(b.pk, self.b, PW, self.code(), True)
        return b

    def members_paid(self):
        return [x for x in self.sent if x[0] != "/transfers/account"]


@override_settings(**ON)
class PayoutTests(PayoutBase):
    def test_whole_flow_through_the_api(self):
        r1, r2 = self.ask(self.members[0]), self.ask(self.members[1], "60", "BANK", "1234567890", "ZANACO plc")
        d = cl(self.b).post(f"{S}/pay-members/", {"release": self.r.pk, "requests": [r1.pk, r2.pk]}, format="json").data
        self.assertEqual((d["status"], d["count"], d["total"]), ("CHECKING", 2, "110.00"))
        po.run(d["id"])
        url = f"{S}/pay-members/{d['id']}/"
        rows = cl(self.b).get(url).data["items"]
        self.assertEqual([(i["state"], i["name_differs"]) for i in rows], [("OK", False), ("OK", True)])
        self.assertEqual(cl(self.a).post(f"{url}approve/", {"password": PW, "code": self.code(self.a), "names_ok": True}, format="json").status_code, 403)
        self.assertIn("not right", cl(self.b).post(f"{url}approve/", {"code": self.code(), "names_ok": True}, format="json").data["detail"])
        self.assertIn("not right", cl(self.b).post(f"{url}approve/", {"password": PW, "code": "000", "names_ok": True}, format="json").data["detail"])
        self.assertIn("names that differ", cl(self.b).post(f"{url}approve/", {"password": PW, "code": self.code()}, format="json").data["detail"])
        self.assertEqual(self.sent, [])
        self.assertEqual(cl(self.b).post(f"{url}approve/", {"password": PW, "code": self.code(), "names_ok": True}, format="json").data["status"], "SENDING")
        self.assertEqual(roy.balance(self.members[0])["requested"], 50)
        po.run(d["id"])
        self.assertEqual([p for p, _ in self.sent], ["/transfers/mobile-money", "/transfers/bank-account"])
        self.assertEqual((self.sent[0][1]["phone"], self.sent[0][1]["operator"], self.sent[1][1]["bankId"], self.sent[1][1]["accountId"]), ("0961111111", "mtn", "1", "main"))
        r1.refresh_from_db()
        self.assertEqual((r1.status, r1.processed_by, roy.balance(self.members[0])["available"]), ("PAID", self.b, 50))
        self.assertEqual(PayoutBatch.objects.get().status, "DONE")
        po.run(d["id"])
        self.assertEqual(len(self.sent), 2)

    def test_the_fee_is_on_top_and_moves_once(self):
        b = self.approved(self.ask(self.members[0]))
        po.run(b.pk)
        self.assertEqual(self.sent[0][1]["amount"], 50.0)  # the member gets it all
        self.assertEqual(shares.move_all()["moved"], 1)
        self.assertEqual(shares.move_all()["moved"], 0)
        self.assertEqual([(x["creditAccountId"], x["amount"]) for p, x in self.sent if p == "/transfers/account"], [("fees", 2.0)])
        s = st.statement(st.this_month())
        self.assertEqual([Decimal(s[k]) for k in ("earned", "moved", "due")], [2, 2, 0])

    def test_lost_answer_is_looked_up_not_paid_again(self):
        b = self.approved(self.ask(self.members[0]))
        self.mode = "lost"
        po.run(b.pk)
        self.mode = ""
        po.run(b.pk)
        self.assertEqual((len(self.sent), PayoutItem.objects.get().state), (1, "PAID"))

    def test_a_request_that_never_arrived_goes_again_under_the_same_reference(self):
        b = self.approved(self.ask(self.members[0]))
        self.mode = "never arrived"
        po.run(b.pk)
        self.mode = ""
        po.run(b.pk)
        self.assertEqual(len(self.sent), 1)  # too soon to be sure
        i = PayoutItem.objects.get()
        PayoutItem.objects.update(asked_at=i.asked_at - timedelta(minutes=5))
        po.run(b.pk)
        self.assertEqual((len(self.sent), len({x["reference"] for _, x in self.sent}), PayoutItem.objects.get().state), (2, 1, "PAID"))

    def test_two_workers_send_once(self):
        self.approved(self.ask(self.members[0]))
        x, y = PayoutItem.objects.get(), PayoutItem.objects.get()
        po.send_item(x)
        po.send_item(y)
        self.assertEqual(len(self.sent), 1)

    def test_failed_goes_back_to_the_queue_without_a_fee(self):
        for self.state, self.mode in (("failed", ""), ("successful", "refused")):
            r = PayoutRequest.objects.first() or self.ask(self.members[0])
            b = self.approved(r)
            po.run(b.pk)
            r.refresh_from_db()
            b.refresh_from_db()
            self.assertEqual((r.status, b.status, b.service_fee), ("REQUESTED", "DONE", 0))

    def test_a_request_can_only_be_in_one_payment_and_not_dealt_with_twice(self):
        r = self.ask(self.members[0])
        b = self.ready(r)
        for f in (lambda: po.prepare(self.b, self.r.pk, [r.pk]), lambda: roy.mark_paid(r, self.a, "x"), lambda: roy.reject_payout(r, self.a, "x"), lambda: roy.cancel_payout(r, r.member)):
            with self.assertRaises(roy.RoyaltyError):
                f()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PayoutItem.objects.create(batch=b, payout=r, amount=1, reference="second")
        po.cancel(b.pk, self.a)
        roy.cancel_payout(r, r.member)

    def test_from_a_statement(self):
        m1, m2 = self.members
        first = self.ask(m1, "10")
        roy.mark_paid(first, self.a, "by hand")
        rows = cl(self.a).get(f"{S}/pay-members/statement/stmt1/").data
        self.assertEqual([(r["amount"], bool(r["why_not"])) for r in rows], [("90.00", False), ("101.00", True)])
        with self.assertRaises(roy.RoyaltyError):
            po.prepare(self.b, self.r.pk, statement="stmt1", member_ids=[m2.pk])
        b = po.prepare(self.b, self.r.pk, statement="stmt1", member_ids=[m1.pk])
        self.assertEqual(roy.balance(m1)["available"], 0)
        with self.assertRaises(roy.RoyaltyError):
            po.prepare(self.b, self.r.pk, statement="stmt1", member_ids=[m1.pk])
        po.cancel(b.pk, self.a)
        self.assertEqual(roy.balance(m1)["available"], 90)

    def test_limit_balance_and_owed_fees_stop_an_approval(self):
        b = self.ready(self.ask(self.members[0]))
        for change in ({"PAYOUT_DAILY_LIMIT": Decimal("49")}, {"LENCO_PAYOUTS": False}, {"LENCO_API_URL": "https://sandbox.lenco.co/access/v2"}):
            with self.settings(**change), self.assertRaises(roy.RoyaltyError):
                po.approve(b.pk, self.b, PW, self.code(), True)
        self.balance = "51.99"  # the payment fits, the charge on it does not
        with self.assertRaisesMessage(roy.RoyaltyError, "does not hold enough"):
            po.approve(b.pk, self.b, PW, self.code(), True)
        self.balance = "52.00"
        po.approve(b.pk, self.b, PW, self.code(), True)

    def test_problem_lines_must_be_fixed_or_taken_out(self):
        self.names["0961111111"] = "unknown"
        r1, r2 = self.ask(self.members[0]), self.ask(self.members[1], "60", "BANK", "1234567890", "My bank")
        b = self.ready(r1, r2)
        i1, i2 = b.items.all()
        self.assertEqual((i1.state, i2.note), ("PROBLEM", "Choose the bank"))
        with self.assertRaises(roy.RoyaltyError):
            po.approve(b.pk, self.b, PW, self.code(), True)
        c = cl(self.b)
        self.assertEqual(c.post(f"{S}/pay-members/{b.pk}/recheck/", {"item": i2.pk, "bank_id": "99"}, format="json").status_code, 409)
        c.post(f"{S}/pay-members/{b.pk}/recheck/", {"item": i2.pk, "bank_id": "2"}, format="json")
        d = c.post(f"{S}/pay-members/{b.pk}/remove/", {"item": i1.pk}, format="json").data
        self.assertEqual([(i["state"], i["amount"]) for i in d["items"]], [("OK", "60.00")])
        po.approve(b.pk, self.b, PW, self.code(), True)

    def test_wrong_codes_lock_and_a_deceased_member_is_not_paid(self):
        r = self.ask(self.members[0])
        b = self.ready(r)
        PayoutRequest.objects.update(status="CANCELLED")  # what recording a death does
        with self.assertRaisesMessage(roy.RoyaltyError, "was cancelled"):
            po.approve(b.pk, self.b, PW, self.code(), True)
        for _ in range(5):
            with self.assertRaises(roy.RoyaltyError):
                po.approve(b.pk, self.b, PW, "12", True)
        with self.assertRaisesMessage(roy.RoyaltyError, "Too many"):
            po.approve(b.pk, self.b, PW, self.code(), True)

    def test_who_can_see_and_do_what(self):
        a, b = cl(self.a), cl(self.b)
        self.assertEqual(cl(officer("MEMBERSHIP_OFFICER")).get(f"{S}/pay-members/").status_code, 403)
        self.assertEqual({k for k, v in b.get(f"{S}/me/").data["areas"].items() if v}, {"pay_members"})
        for path in ("payments/", "payments/balance/", "payments/out/", "royalties/", "members/", "service-fees/"):
            self.assertEqual(b.get(f"{S}/{path}").status_code, 403, path)
        self.assertEqual(b.post(f"{S}/pay-members/releases/", {"amount": "5"}, format="json").status_code, 403)
        r = self.ask(self.members[0])
        self.assertEqual(a.post(f"{S}/pay-members/", {"release": self.r.pk, "requests": [r.pk]}, format="json").status_code, 403)
        run = self.approved(r)
        po.run(run.pk)
        self.assertNotIn("fee", str(a.get(f"{S}/pay-members/{run.pk}/").data))
        out = a.get(f"{S}/payments/out/").data
        self.assertEqual([(x["amount"], x["status"]) for x in out["results"]], [("50.00", "PAID")])
        self.assertEqual(a.get(f"{S}/payments/balance/").data, {"available": "5000.00", "bank": None})

    def test_only_released_money_can_be_paid(self):
        r1, r2 = self.ask(self.members[0], "60"), self.ask(self.members[1], "60")
        po.close_release(self.r.pk, self.a)
        with self.assertRaisesMessage(roy.RoyaltyError, "has not released"):
            po.prepare(self.b, self.r.pk, [r1.pk])
        d = {"amount": "100", "password": PW, "code": self.code(self.a)}
        c = cl(self.a)
        self.assertEqual(c.post(f"{S}/pay-members/releases/", {**d, "password": "no"}, format="json").status_code, 409)
        self.assertEqual(c.post(f"{S}/pay-members/releases/", {**d, "amount": "5000.01"}, format="json").status_code, 409)
        self.r = po.PayoutRelease.objects.get(pk=c.post(f"{S}/pay-members/releases/", d, format="json").data["id"])
        with self.assertRaisesMessage(roy.RoyaltyError, "only K100.00"):
            po.prepare(self.b, self.r.pk, [r1.pk, r2.pk])
        b = self.ready(r1)
        with self.assertRaisesMessage(roy.RoyaltyError, "only K40.00"):
            po.prepare(self.b, self.r.pk, [r2.pk])
        c.post(f"{S}/pay-members/releases/", {"stop": self.r.pk}, format="json")
        with self.assertRaisesMessage(roy.RoyaltyError, "stopped"):
            po.approve(b.pk, self.b, PW, self.code(), True)
        self.assertEqual(c.post(f"{S}/pay-members/{b.pk}/cancel/").data["status"], "CANCELLED")
        self.assertEqual(po.left(self.r), 100)
        self.assertEqual(self.sent, [])

    def test_whoever_released_the_money_cannot_pay_it_out(self):
        boss = make_super("boss@example.zm")
        boss.totp_secret, boss.is_2fa_enabled = pyotp.random_base32(), True
        boss.save()
        self.r = po.release(boss, "100", "", PW, self.code(boss))
        b = self.ready(self.ask(self.members[0]))
        with self.assertRaisesMessage(roy.RoyaltyError, "a different officer"):
            po.approve(b.pk, boss, PW, self.code(boss), True)
        po.approve(b.pk, self.b, PW, self.code(), True)

    def test_paid_first_goes_to_the_top(self):
        r1, r2 = self.ask(self.members[0]), self.ask(self.members[1])
        c = cl(self.b)
        self.assertEqual(c.post(f"{S}/pay-members/requests/{r2.pk}/priority/", {"on": True}, format="json").status_code, 200)
        self.assertEqual([x["id"] for x in c.get(f"{S}/pay-members/").data["requests"]], [r2.pk, r1.pk])


BANK = {"ZAMCOPS_BANK_ID": "2", "ZAMCOPS_BANK_ACCOUNT": "9990001234"}


@override_settings(**ON, **BANK)
class BankTransferTests(PayoutBase):
    """The general manager sends money to ZAMCOPS's own bank account."""

    def setUp(self):
        super().setUp()
        p = patch("apps.royalties.bank.call", self.fake)
        p.start()
        self.addCleanup(p.stop)
        self.gm = officer("GENERAL_MANAGER")
        self.gm.totp_secret = pyotp.random_base32()
        self.gm.save()

    def give(self, amount="100", who=None, **over):
        u = who or self.gm
        return cl(u).post(f"{S}/payments/bank/", {"amount": amount, "note": "Rent", "password": PW, "code": self.code(u), **over}, format="json")

    def test_manager_sends_to_the_one_account(self):
        d = cl(self.gm).get(f"{S}/payments/balance/").data
        self.assertEqual((d["bank"]["bank"], d["bank"]["hint"], d["bank"]["holder"]), ("Absa Bank", "•••• 1234", "BANDAX MARY"))
        r = self.give(account_number="555", bank_id="1")  # a destination sent by the browser counts for nothing
        self.assertEqual(r.status_code, 201, r.data)
        t = BankTransfer.objects.get()
        bank.run(t.pk)
        bank.run(t.pk)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual((self.sent[0][0], self.sent[0][1]["accountNumber"], self.sent[0][1]["bankId"], self.sent[0][1]["amount"]), ("/transfers/bank-account", "9990001234", "2", 100.0))
        out = cl(self.a).get(f"{S}/payments/out/").data["results"]
        self.assertEqual([(x["kind"], x["to"], x["amount"], x["status"]) for x in out], [("bank", "Absa Bank", "100.00", "PAID")])
        self.assertNotIn("9990001234", str(out))

    def test_only_the_manager_with_password_and_code(self):
        for u in (self.a, self.b):
            self.assertEqual(self.give(who=u).status_code, 403)
        self.assertIsNone(cl(self.a).get(f"{S}/payments/balance/").data["bank"])
        self.assertEqual(self.give(password="no").status_code, 409)
        self.assertEqual(self.give(code="000").status_code, 409)
        self.assertEqual(BankTransfer.objects.count(), 0)
        self.assertTrue(cl(self.gm).get(f"{S}/me/").data["areas"]["payments"])
        self.assertEqual(cl(self.gm).get(f"{S}/service-fees/").status_code, 403)
        for path in ("service-fees.csv", "users/", "audit/"):
            self.assertEqual(cl(self.gm).get(f"{S}/{path}").status_code, 403, path)
        self.assertFalse(self.gm.has_perm("memberships.view_tariff"))  # the bare prices would show what is added to them
        self.assertFalse(self.gm.has_perm("payments.view_techfeeentry"))

    def test_money_for_members_stays(self):
        free = Decimal("5000") - Decimal("1500") - Decimal("60")  # 1500 released, 4 per cent of it due on top
        self.assertEqual(self.give(str(free + Decimal("0.01"))).status_code, 409)
        self.assertEqual(self.give(str(free)).status_code, 201)
        with self.assertRaisesMessage(roy.RoyaltyError, "does not hold enough"):
            po.release(self.a, "1", "", PW, self.code(self.a))

    def test_one_at_a_time_and_a_lost_answer_is_looked_up(self):
        self.mode = "lost"
        self.assertEqual(self.give().status_code, 201)
        self.assertIn("still on its way", self.give().data["detail"])
        t = BankTransfer.objects.get()
        bank.run(t.pk)
        t.refresh_from_db()
        self.assertEqual(t.state, "SENDING")
        self.mode = ""
        bank.run_all()
        t.refresh_from_db()
        self.assertEqual((t.state, len(self.sent)), ("PAID", 1))

    def test_a_refusal_frees_the_money(self):
        self.mode = "refused"
        self.give()
        bank.run_all()
        t = BankTransfer.objects.get()
        self.assertEqual((t.state, t.note_failed), ("FAILED", "Restriction on debit account"))
        self.assertEqual(self.give().status_code, 201)

    @override_settings(ZAMCOPS_BANK_ID="")
    def test_off_until_set_up(self):
        self.assertEqual(self.give().status_code, 409)

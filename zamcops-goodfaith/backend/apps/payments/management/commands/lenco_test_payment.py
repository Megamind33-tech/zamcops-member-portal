import secrets
import time
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.payments.providers.lenco import OPERATORS, LencoError, LencoProvider, clean_phone, sandbox


class Command(BaseCommand):
    help = "Take one small payment into the Lenco account and show the result and Lenco's charge. Real money unless this is the sandbox."

    def handle(self, *args, **o):
        if not settings.LENCO_API_KEY:
            raise CommandError("There is no Lenco key on this server. Run deploy/lenco-setup.sh.")
        if sandbox():
            self.stdout.write("Lenco sandbox: pretend money. Use 0961111111 (mtn) or 0971111111 (airtel) to succeed, 0962222222 (mtn) to fail.")
        else:
            self.stdout.write("This takes REAL money from your phone into the Lenco account.")
        try:
            amount = Decimal(input("Amount in kwacha (Enter for 5): ").strip() or "5")
            phone = clean_phone(input("Mobile money number: "))
        except InvalidOperation:
            raise CommandError("The amount must be a number. Nothing was charged.")
        except ValueError as e:
            raise CommandError(f"{e} Nothing was charged.")
        if not 0 < amount <= 50 or amount != amount.quantize(Decimal("0.01")):
            raise CommandError("Choose an amount up to K50. Nothing was charged.")
        operator = input("Network (airtel, mtn or zamtel): ").strip().lower()
        if operator not in OPERATORS:
            raise CommandError("Type airtel, mtn or zamtel. Nothing was charged.")
        if input(f"Take K{amount} from {phone}? Type yes: ").strip().lower() != "yes":
            raise CommandError("Stopped. Nothing was charged.")
        ref, provider = f"TEST-{secrets.token_hex(5).upper()}", LencoProvider()
        try:
            v = provider.charge(ref, amount, phone, operator)
        except LencoError as e:
            if e.sure:
                raise CommandError(f"Lenco refused it: {e}. Nothing was charged.")
            self.stdout.write(f"No clear answer yet ({e}). Checking.")
            v = provider.status(ref)
        self.stdout.write(f"Reference {ref}. " + ("Waiting for the sandbox." if sandbox() else "Now approve it on your phone."))
        for _ in range(36):
            if v.state != "PENDING":
                break
            time.sleep(5)
            v = provider.status(ref)
        if v.state == "PAID":
            self.stdout.write(f"PAID. Received {v.currency} {v.amount}. Lenco's charge: {v.raw.get('fee') or 'not shown yet'}. Settlement: {v.raw.get('settlementStatus') or 'not shown yet'}.")
        elif v.state == "FAILED":
            raise CommandError(f"Not paid: {v.reason or 'no reason given'}.")
        else:
            raise CommandError(f"Still waiting after 3 minutes. Look for {ref} in the Lenco dashboard.")

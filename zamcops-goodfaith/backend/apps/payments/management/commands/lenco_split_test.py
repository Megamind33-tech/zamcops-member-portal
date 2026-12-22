import secrets
import time
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.payments.providers.lenco import LencoError
from apps.payments.shares import look_up, transfer


class Command(BaseCommand):
    help = "Move K1 of REAL money from the main account to the service fee account, to prove the token may do it."

    def handle(self, *args, **o):
        if not (settings.LENCO_MAIN_ACCOUNT and settings.LENCO_FEE_ACCOUNT):
            raise CommandError("The two accounts are not set. Run deploy/lenco-setup.sh split.")
        ref = f"SFTEST-{secrets.token_hex(5).upper()}"
        try:
            d = transfer(ref, Decimal("1"))
        except LencoError as e:
            if e.sure:
                raise CommandError(f"Lenco refused the move: {e}. Nothing was moved.")
            d = {}
        for _ in range(24):
            if d.get("status") in {"successful", "failed"}:
                break
            time.sleep(5)
            try:
                d = look_up(ref)
            except LencoError:
                pass
        if d.get("status") != "successful":
            raise CommandError(f"The K1 did not arrive: {d.get('reasonForFailure') or 'no answer yet'}. Look for {ref} in Lenco.")
        self.stdout.write(f"MOVED. K1 reached the service fee account. Lenco's charge for the move: {d.get('fee') or '0'}. Reference {ref}.")

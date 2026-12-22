from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.payments.providers.lenco import LencoError, call, sandbox


class Command(BaseCommand):
    help = "Read-only: check the Lenco key and show which accounts it opens. No money moves."

    def handle(self, *args, **o):
        if not settings.LENCO_API_KEY:
            raise CommandError("There is no Lenco key on this server. Run deploy/lenco-setup.sh.")
        try:
            rows = call("GET", "/accounts")["data"]
        except LencoError as e:
            raise CommandError(f"Lenco refused the key or could not be reached: {e}")
        self.stdout.write("System: " + ("Lenco sandbox, pretend money." if sandbox() else "Lenco live, REAL money."))
        self.stdout.write(f"Lenco accepted the key. Accounts: {len(rows)}")
        for a in rows:
            self.stdout.write(f"  {(a.get('details') or {}).get('accountName') or 'no name'}: {a.get('type')}, {a.get('currency')}, {a.get('status')}")
        self.stdout.write("Payments are open to " + ("every member." if settings.PAYMENTS_LIVE and not sandbox() else f"{len(settings.PAYMENT_TEST_EMAILS)} test account(s) only."))

from django.core.management.base import BaseCommand, CommandError

from apps.payments.providers.lenco import LencoError, call


class Command(BaseCommand):
    help = "Read-only, for deploy/lenco-setup.sh: list the Lenco accounts, or the account a finished payment landed in."

    def add_arguments(self, parser):
        parser.add_argument("--payment", default="", help="A payment reference")

    def handle(self, *args, **o):
        try:
            if o["payment"]:
                s = call("GET", f"/collections/status/{o['payment']}")["data"].get("settlement") or {}
                self.stdout.write(str(s.get("accountId") or ""))
                return
            for a in call("GET", "/accounts")["data"]:
                self.stdout.write(f"{a['id']}|{(a.get('details') or {}).get('accountName') or 'no name'}")
        except LencoError as e:
            raise CommandError(str(e))

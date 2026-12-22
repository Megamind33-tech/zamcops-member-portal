import sys

from django.core.management.base import BaseCommand, CommandError

from apps.payments.providers.lenco import LencoError
from apps.royalties.bank import holder
from apps.royalties.payouts import banks


class Command(BaseCommand):
    help = "Read-only, for deploy/lenco-setup.sh: list banks by name, or name the holder of the account number typed on standard input."

    def add_arguments(self, parser):
        parser.add_argument("--find", default="")
        parser.add_argument("--bank", default="")

    def handle(self, *args, **o):
        try:
            if o["bank"]:
                self.stdout.write(holder(o["bank"], sys.stdin.readline().strip()))
                return
            for b in banks():
                if o["find"].lower() in b["name"].lower():
                    self.stdout.write(f"{b['id']}|{b['name']}")
        except (LencoError, KeyError, TypeError) as e:
            raise CommandError(str(e))

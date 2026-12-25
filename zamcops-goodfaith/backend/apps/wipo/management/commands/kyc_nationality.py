from django.core.management.base import BaseCommand, CommandError

from apps.wipo import kyc, writer


class Command(BaseCommand):
    help = "Write the nationality from KYC forms already applied into WIPO Connect, where WIPO Connect has none. Only counts unless --write is given."

    def add_arguments(self, parser):
        parser.add_argument("--write", action="store_true")

    def handle(self, *args, **opts):
        try:
            r = kyc.send_nationalities(opts["write"])
        except writer.WriteError as e:
            raise CommandError(str(e)) from e
        self.stdout.write(f"{'Written' if opts['write'] else 'Would be written'}: {r['sent']}")
        self.stdout.write(f"Already the same: {r['same']}")
        self.stdout.write(f"Different, left as it is: {r['different']}")
        self.stdout.write(f"Country not clear on the form: {r['unclear']}")
        self.stdout.write(f"Failed: {r['failed']}")

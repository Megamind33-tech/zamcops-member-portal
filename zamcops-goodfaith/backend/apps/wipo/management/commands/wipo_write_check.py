from django.core.management.base import BaseCommand

from apps.wipo import writer


class Command(BaseCommand):
    help = "Check, without changing anything, which fields the portal can write into WIPO Connect."

    def handle(self, *args, **opts):
        self.stdout.write(f"WIPO_WRITE_ENABLED = {writer.enabled()}")
        for line in writer.check():
            self.stdout.write(line)

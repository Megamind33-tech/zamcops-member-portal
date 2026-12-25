from django.core.management.base import BaseCommand

from apps.memberships import services as ms


class Command(BaseCommand):
    help = "Activate members imported from WIPO Connect whose fee is confirmed and who are still waiting. Safe to run again; runs each time the server starts."

    def handle(self, *args, **opts):
        self.stdout.write(f"{ms.admit_waiting()} paid member(s) activated")

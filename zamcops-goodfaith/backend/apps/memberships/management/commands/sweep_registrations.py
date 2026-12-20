from django.core.management.base import BaseCommand

from apps.memberships import services as ms


class Command(BaseCommand):
    help = "Lapse members whose 3-month registration window ended before they paid the fee and had a first work approved. Run daily."

    def handle(self, *args, **opts):
        self.stdout.write(f"{ms.sweep_registration_windows()} registration(s) lapsed")

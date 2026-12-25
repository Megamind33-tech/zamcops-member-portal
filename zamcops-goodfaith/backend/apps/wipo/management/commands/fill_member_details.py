from django.core.management.base import BaseCommand

from apps.wipo import kyc


class Command(BaseCommand):
    help = "Fill blank details of members imported from WIPO Connect from their KYC form, or else from WIPO Connect. Safe to run again; runs each time the server starts."

    def handle(self, *args, **opts):
        self.stdout.write(f"{kyc.fill_all()} member record(s) completed from the KYC forms and WIPO Connect")

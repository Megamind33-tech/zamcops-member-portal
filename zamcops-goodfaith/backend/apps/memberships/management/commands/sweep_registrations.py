from django.core.management.base import BaseCommand

from apps.memberships import services as ms


class Command(BaseCommand):
    help = ("The nightly membership check: ends registrations not completed within 3 months, reminds members to renew, "
            "and closes memberships not renewed within the extra days after they end.")

    def add_arguments(self, parser):
        parser.add_argument("--check", action="store_true", help="Only say how many memberships would be closed; change nothing.")

    def handle(self, *args, **opts):
        if opts["check"]:
            self.stdout.write(f"{ms.ended_memberships().count()} membership(s) would be closed. Nothing was changed.")
            return
        self.stdout.write(f"{ms.sweep_registration_windows()} registration(s) lapsed")
        self.stdout.write(f"{ms.sweep_lapsed()} membership(s) closed")
        self.stdout.write(f"{ms.remind_renewals()} renewal reminder(s)")

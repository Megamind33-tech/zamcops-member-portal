from django.core.management.base import BaseCommand

from apps.memberships import services as ms


class Command(BaseCommand):
    help = ("The nightly membership check: ends registrations not completed within 3 months, reminds members to renew, "
            "closes memberships not renewed within the extra days after they end, asks members for missing details, and reminds people named on songs to answer.")

    def add_arguments(self, parser):
        parser.add_argument("--check", action="store_true", help="Only say how many memberships would be closed; change nothing.")

    def handle(self, *args, **opts):
        if opts["check"]:
            self.stdout.write(f"{ms.ended_memberships().count()} membership(s) would be closed. Nothing was changed.")
            return
        self.stdout.write(f"{ms.admit_waiting()} paid member(s) activated")
        self.stdout.write(f"{ms.sweep_registration_windows()} registration(s) lapsed")
        self.stdout.write(f"{ms.sweep_lapsed()} membership(s) closed")
        self.stdout.write(f"{ms.remind_renewals()} renewal reminder(s)")
        from apps.memberships import details
        from apps.wipo import kyc

        self.stdout.write(f"{kyc.fill_all()} member record(s) completed from the KYC forms and WIPO Connect")
        self.stdout.write(f"{details.remind()} member(s) asked to complete their details")
        from apps.repertoire.credits import remind

        self.stdout.write(f"{remind()} reminder(s) to people named on songs")

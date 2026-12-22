from django.core.management.base import BaseCommand

from apps.payments.shares import move_all, split_on, waiting, waiting_batches
from apps.royalties.payouts import run_all
from apps.royalties.bank import run_all as run_bank


class Command(BaseCommand):
    help = "Follow up payment runs to members, then move every service fee still waiting. Runs nightly; safe to run at any time."

    def handle(self, *args, **o):
        run_all()
        run_bank()
        if not split_on():
            self.stdout.write("The split is off. Nothing was moved.")
            return
        r = move_all()
        self.stdout.write(f"Moved {r['moved']}, waiting {r['waiting']}, failed {r['failed']}, not needed {r['skipped']}.")
        for e in waiting().exclude(move_note="")[:10]:
            self.stdout.write(f"  {e.payment.reference}: {e.move_note}")
        for b in waiting_batches().exclude(move_note="")[:10]:
            self.stdout.write(f"  Payment run {b.pk}: {b.move_note}")

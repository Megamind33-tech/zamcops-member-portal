from django.core.management.base import BaseCommand

from apps.accounts.models import User
from apps.zcore.mail_design import send_notice


class Command(BaseCommand):
    help = "Tell every super administrator that the nightly backup failed. Run by deploy/backup.sh."

    def add_arguments(self, parser):
        parser.add_argument("step")

    def handle(self, *args, **o):
        sent, failed = 0, None
        for to in User.objects.filter(is_active=True, is_superuser=True, email__contains="@").values_list("email", flat=True):
            try:
                send_notice(to, "The ZAMCOPS portal backup failed", "Last night's backup failed", f"It stopped while {o['step']}.",
                            "The portal is still working and earlier backups are kept. Please tell the person who looks after the server today.",
                            foot="You get this because you are a super administrator of the ZAMCOPS portal.")
                sent += 1
            except Exception as e:  # one bad address must not keep the others from hearing
                failed = e
        if failed and not sent:
            raise failed
        self.stdout.write(f"Sent to {sent}.")

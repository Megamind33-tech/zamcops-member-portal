from django.core.management.base import BaseCommand

from apps.zcore.mail_design import send_notice


class Command(BaseCommand):
    help = "Send one test email in the ZAMCOPS design, to check the mail settings."

    def add_arguments(self, parser):
        parser.add_argument("to")

    def handle(self, *args, **o):
        send_notice(o["to"], "Your ZAMCOPS portal email is working", "Email is connected", "The ZAMCOPS member portal can now send email.",
                    "Members will get their account codes and ZAMCOPS notices in this design.", foot="You get this because someone tested the portal's email settings.")
        self.stdout.write("Sent.")

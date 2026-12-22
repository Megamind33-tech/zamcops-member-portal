from django.core import mail
from django.core.management import call_command
from django.test import TestCase

from .helpers import make_super
from .test_staff_api import officer


class BackupFailedTests(TestCase):
    def test_only_active_super_administrators_hear_of_it(self):
        make_super("one@example.zm")
        gone = make_super("gone@example.zm")
        gone.is_active = False
        gone.save()
        officer("FINANCE_OFFICER", email="money@example.zm")
        call_command("backup_failed", "copying the database to the storage")
        self.assertEqual([m.to for m in mail.outbox], [["one@example.zm"]])
        self.assertIn("copying the database to the storage", mail.outbox[0].body)

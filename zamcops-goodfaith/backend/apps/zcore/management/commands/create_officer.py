"""Create a ZAMCOPS staff officer (never a member). They sign in at /staff and must set up two-factor before using the console.

    manage.py create_officer --email name@zamcops.org --name "Full Name" --role PUBLISHER_OFFICER [--password ...]
"""
import secrets

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError

ROLES = ["MEMBERSHIP_OFFICER", "PUBLISHER_OFFICER", "REPERTOIRE_OFFICER", "FINANCE_OFFICER", "DISTRIBUTION_OFFICER", "GENERAL_MANAGER"]


class Command(BaseCommand):
    help = "Create a staff officer account with one or more officer roles."

    def add_arguments(self, p):
        p.add_argument("--email", required=True)
        p.add_argument("--name", default="")
        p.add_argument("--role", action="append", required=True, choices=ROLES)
        p.add_argument("--password", default="")

    def handle(self, *a, **o):
        User = get_user_model()
        email = o["email"].strip().lower()
        user = User.objects.filter(email__iexact=email).first()
        if user and getattr(user, "member", None):
            raise CommandError("That email belongs to a member. Staff accounts are separate: use a different email.")
        created = user is None
        pw = o["password"] or secrets.token_urlsafe(12)
        if created:
            user = User(email=email, username=email)
        first, _, last = o["name"].partition(" ")
        user.first_name, user.last_name = first, last
        user.role, user.is_staff = "staff", True
        if created or o["password"]:
            user.set_password(pw)
        user.save()
        for r in o["role"]:
            user.groups.add(Group.objects.get_or_create(name=r)[0])
        self.stdout.write(self.style.SUCCESS(f"{'Created' if created else 'Updated'} {email} with {', '.join(o['role'])}."))
        if created or o["password"]:
            self.stdout.write(f"Temporary password: {pw}\nThey sign in at /staff/login and set up two-factor first.")

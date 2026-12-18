import secrets

from django.core.management.base import BaseCommand, CommandError

from accounts.models import User


class Command(BaseCommand):
    help = "Create the owner (super admin) account. Prints a one-time temporary password."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--password", help="Optional; a strong random password is generated if omitted")

    def handle(self, email, password=None, **opts):
        email = email.lower().strip()
        if User.objects.filter(email=email).exists():
            raise CommandError("A user with that email already exists.")
        pw = password or secrets.token_urlsafe(14)
        User.objects.create_superuser(email=email, password=pw)
        self.stdout.write(self.style.SUCCESS(f"Owner account created: {email}"))
        if not password:
            self.stdout.write(f"Temporary password: {pw}")
        self.stdout.write("Sign in at /staff/ with your email and password.")

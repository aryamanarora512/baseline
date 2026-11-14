"""Signs a simulator in during development, without a password.

    python manage.py dev_token 5

Issues an ordinary per-device token for that account and prints only the token, for a
Debug build launched with BASELINE_DEV_TOKEN set. It refuses unless DEBUG is on, so it
can't run on a deployed server. Logging out in the app revokes it like any other token.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from knox.models import AuthToken

from accounts.models import User


class Command(BaseCommand):
    help = "Development only: issues a sign-in token for an account, to hand to a Debug build."

    def add_arguments(self, parser):
        parser.add_argument("user_id", type=int)

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("dev_token only runs with DEBUG on, for local development.")
        user = User.objects.filter(pk=options["user_id"], is_active=True).first()
        if user is None:
            raise CommandError("No active account with that id.")
        _, token = AuthToken.objects.create(user)
        self.stdout.write(token)

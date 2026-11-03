"""Load invented FIT activities into one account, clearly labeled, for local exploration.

    python manage.py make_fit_fixtures --out ../fixtures/fit
    python manage.py load_synthetic_activities --email you@example.com --folder ../fixtures/fit

Every activity is named "Synthetic …" and carries a note saying it's invented,
so it can't be mistaken for real training. They go through the same parser and
save path as an upload. Delete them in the app, or run with --remove.
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError

from accounts.models import Profile, User
from training.fit_import import parse_fit
from training.importing import save_import
from training.models import Activity, ImportedFile
from training.progress import Settings

PREFIX = "Synthetic "
NOTE = "Invented test data from make_fit_fixtures. Not a real workout."  # also used by load_synthetic_year


class Command(BaseCommand):
    help = "Import synthetic FIT fixtures into an account, labeled as synthetic."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--folder", default="../fixtures/fit")
        parser.add_argument("--remove", action="store_true", help="Delete this account's synthetic activities instead.")

    def handle(self, *args, email, folder, remove, **options):
        try:
            user = User.objects.get(email=email.strip().lower())
        except User.DoesNotExist:
            raise CommandError(f"No account uses {email}. Sign up in the app first.")

        if remove:
            count = Activity.objects.filter(owner=user, notes=NOTE).count()
            ImportedFile.objects.filter(owner=user, activities__notes=NOTE).distinct().delete()
            Activity.objects.filter(owner=user, notes=NOTE).delete()  # synthetic lifting has no file
            self.stdout.write(f"Removed {count} synthetic activities.")
            return

        paths = sorted(Path(folder).glob("synthetic-*.fit"))
        if not paths:
            raise CommandError(f"No synthetic-*.fit files in {folder}. Run make_fit_fixtures first.")
        settings = Settings.from_profile(Profile.for_user(user))
        added = skipped = 0
        for path in paths:
            data = path.read_bytes()
            try:
                added += len(save_import(user, path.name, data, parse_fit(data), settings, name_prefix=PREFIX, notes=NOTE))
            except IntegrityError:
                skipped += 1
        self.stdout.write(f"Added {added} synthetic activities from {len(paths) - skipped} files ({skipped} already imported).")

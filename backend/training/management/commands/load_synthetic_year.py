"""Import a year of invented multisport training into an account, labelled synthetic.

    python manage.py load_synthetic_year --email you@example.com [--replace]

Every activity is named "Synthetic …" and noted as invented. Remove them all with
    python manage.py load_synthetic_activities --email you@example.com --remove
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import Profile, User
from training.fit_import import parse_fit
from training.importing import default_name, save_import
from training.models import Activity, ImportedFile, StrengthSet
from training.progress import Settings
from training.synthetic_year import plan_year

from .load_synthetic_activities import NOTE, PREFIX


def remove_synthetic(user) -> int:
    count = Activity.objects.filter(owner=user, notes=NOTE).count()
    ImportedFile.objects.filter(owner=user, activities__notes=NOTE).distinct().delete()
    Activity.objects.filter(owner=user, notes=NOTE).delete()  # logged sessions have no file
    return count


class Command(BaseCommand):
    help = "Import a year of synthetic multisport training into an account, labelled synthetic."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--replace", action="store_true", help="Remove this account's synthetic activities first.")

    def handle(self, *args, email, replace, **options):
        try:
            user = User.objects.get(email=email.strip().lower())
        except User.DoesNotExist:
            raise CommandError(f"No account uses {email}. Sign up in the app first.")
        if Activity.objects.filter(owner=user, notes=NOTE).exists():
            if not replace:
                raise CommandError("This account already has synthetic activities. Add --replace to swap them.")
            self.stdout.write(f"Removed {remove_synthetic(user)} existing synthetic activities.")

        settings = Settings.from_profile(Profile.for_user(user))
        today = timezone.now().astimezone(settings.time_zone).date()
        plan = plan_year(today)
        imported = skipped = 0
        for name, data in plan.files:
            try:
                imported += len(save_import(user, name, data, parse_fit(data), settings, name_prefix=PREFIX, notes=NOTE))
            except IntegrityError:
                skipped += 1
        with transaction.atomic():
            for started_at, sets in plan.lifts:
                activity = Activity.objects.create(
                    owner=user, sport=Activity.Sport.STRENGTH, source=Activity.Source.MANUAL, started_at=started_at,
                    name=PREFIX + default_name("strength", started_at, settings), notes=NOTE)
                StrengthSet.objects.bulk_create([
                    StrengthSet(activity=activity, position=i, exercise=exercise, weight_kg=kg, reps=reps)
                    for i, (exercise, kg, reps) in enumerate(sets)
                ])
        self.stdout.write(f"Added {imported} synthetic activities from {len(plan.files) - skipped} files and "
                          f"{len(plan.lifts)} synthetic lifting sessions.")

"""The sample athlete: a year of invented training in an account of its own, so the analysis has
something to work on before anyone has added theirs. Kept apart from real accounts, and
labelled: the athlete's name says sample, and every activity is named "Synthetic …"."""

from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.db import transaction
from django.utils import timezone

from accounts.models import Profile, User
from training import plan_service, synthetic_year
from training.models import Activity, FtpRecord
from training.progress import Settings

EMAIL = "sample@baseline.invalid"
STALE_AFTER = timedelta(days=4)  # after this the year no longer ends "yesterday", so it's made again
FTP_WEEKS = (0, 14, 27, 40, 50)  # when the invented athlete tested, along synthetic_year's season
SETUP = {
    "goals": [{"sport": "cycling", "role": "primary", "kind": "faster"}, {"sport": "strength", "role": "secondary", "kind": "stronger"},
              {"sport": "running", "role": "maintain", "kind": ""}],
    "experience": "experienced", "recent_sessions_per_week": 5, "weekly_minutes": 480, "equipment": "full_gym",
    "days": [{"weekday": day, "time_of_day": "morning"} for day in (0, 1, 2, 4, 5, 6)],
}


def sample_athlete(time_zone: str) -> User:
    """The account, made or refreshed if needed. It has no password: only the app can open it."""
    user = User.objects.filter(email=EMAIL).first()
    if user:
        latest = Activity.objects.filter(owner=user).order_by("-started_at").values_list("started_at", flat=True).first()
        if latest and timezone.now() - latest < STALE_AFTER:
            return user
        user.delete()
    with transaction.atomic():
        return _create(time_zone)


def _create(time_zone: str) -> User:
    user = User.objects.create_user(email=EMAIL, password=None)
    profile = Profile(user=user, display_name="Sam (sample athlete)", time_zone=time_zone, primary_sport="triathlon",
                      additional_sports=["strength"], threshold_hr=synthetic_year.THRESHOLD_HR, max_hr=187, setup_complete=True)
    profile.full_clean(exclude=["user"])
    profile.save()
    call_command("load_synthetic_year", email=EMAIL, stdout=StringIO())
    settings = Settings.from_profile(profile)
    today = timezone.now().astimezone(settings.time_zone).date()
    first = today - timedelta(days=today.weekday(), weeks=synthetic_year.WEEKS - 1)
    FtpRecord.objects.bulk_create([
        FtpRecord(owner=user, watts=round(synthetic_year._ftp(week)), effective_date=first + timedelta(weeks=week),
                  source=FtpRecord.Source.TEST, note="Invented, with the rest of the sample year")
        for week in FTP_WEEKS])
    plan_service.save_setup(user, SETUP)
    plan_service.commit_plan(user, today, settings.week_start)
    return user

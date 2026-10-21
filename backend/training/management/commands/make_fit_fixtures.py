"""Write a set of synthetic FIT files for trying the import flow locally.

    python manage.py make_fit_fixtures --out ../fixtures/fit

Dates are relative to today so the files land inside the Progress chart's range.
Every file is invented test data (see training/fixtures.py).
"""

from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from django.core.management.base import BaseCommand

from training.fixtures import FitBuilder, single


class Command(BaseCommand):
    help = "Write synthetic FIT activity files (invented workouts) for local testing."

    def add_arguments(self, parser):
        parser.add_argument("--out", default="../fixtures/fit")
        parser.add_argument("--weeks", type=int, default=6)

    def handle(self, *args, out, weeks, **options):
        folder = Path(out)
        folder.mkdir(parents=True, exist_ok=True)
        today = datetime.now(timezone.utc).date()
        monday = today - timedelta(days=today.weekday())
        files = {}
        for w in range(weeks, 0, -1):
            week = monday - timedelta(weeks=w)
            at = lambda day, hour: datetime.combine(week + timedelta(days=day), time(hour), timezone.utc)  # noqa: E731
            tag = week.isoformat()
            files[f"synthetic-{tag}-ride-outdoor.fit"] = single("ride", at(1, 11), 75 + 5 * w, 30 + w, ascent_m=300 + 20 * w)
            files[f"synthetic-{tag}-ride-indoor.fit"] = single("ride", at(3, 22), 60, 32, sub_sport="virtual_activity")
            files[f"synthetic-{tag}-swim-25yd.fit"] = single(
                "pool_swim", at(2, 12), 25, "yd",
                [("swim", 20 + w % 3, 16), ("rest", 60), ("swim", 21, 32), ("rest", 45), ("drill", 30, 8)],
            )
            files[f"synthetic-{tag}-run.fit"] = single("run", at(5, 13), 45, 8.5, ascent_m=60)
        last = monday - timedelta(weeks=1)
        files[f"synthetic-{last.isoformat()}-swim-50m.fit"] = single(
            "pool_swim", datetime.combine(last + timedelta(days=4), time(12), timezone.utc), 50, "m",
            [("swim", 45, 10), ("rest", 90), ("swim", 46, 10)],
        )
        brick = FitBuilder(created=datetime.combine(last + timedelta(days=6), time(12), timezone.utc))
        t = brick.open_water(brick.created, 30, 1500)
        t = brick.transition(t, 150)
        t = brick.ride(t, 80, 40, ascent_m=250)
        t = brick.transition(t, 90)
        brick.run(t, 45, 10)
        files[f"synthetic-{last.isoformat()}-triathlon.fit"] = brick.to_bytes()

        for name, data in files.items():
            (folder / name).write_bytes(data)
        self.stdout.write(f"Wrote {len(files)} synthetic FIT files to {folder.resolve()}")

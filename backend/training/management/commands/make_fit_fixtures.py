"""Write a set of synthetic FIT files for trying the import flow locally.

    python manage.py make_fit_fixtures --out ../fixtures/fit

Dates are relative to today so the files land inside the Progress chart's range.
Every file is invented test data (see training/fixtures.py).
"""

from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from django.core.management.base import BaseCommand

from training.fixtures import FitBuilder, single
from training.workouts import WORKOUTS

# Thursday sessions, oldest week first: a varied rotation of quality work.
QUALITY_ROTATION = ["threshold_2x15", "sweet_spot_3x10", "vo2max_5x3", "forty_twenty", "sweet_spot_3x10", "threshold_2x15"]
SYNTHETIC_FTP = 250
SYNTHETIC_THRESHOLD_HR = 165


def powered(start, fractions, **kwargs) -> bytes:
    builder = FitBuilder(created=start)
    builder.powered_ride(start, fractions, ftp=SYNTHETIC_FTP, threshold_hr=SYNTHETIC_THRESHOLD_HR, **kwargs)
    return builder.to_bytes()


class Command(BaseCommand):
    help = "Write synthetic FIT activity files (invented workouts) for local testing."

    def add_arguments(self, parser):
        parser.add_argument("--out", default="../fixtures/fit")
        parser.add_argument("--weeks", type=int, default=6)
        parser.add_argument("--recent", action="store_true",
                            help="Also write a threshold ride dated yesterday (to see the after-a-hard-session rule).")

    def handle(self, *args, out, weeks, recent, **options):
        folder = Path(out)
        folder.mkdir(parents=True, exist_ok=True)
        today = datetime.now(timezone.utc).date()
        monday = today - timedelta(days=today.weekday())
        files = {}
        for w in range(weeks, 0, -1):
            week = monday - timedelta(weeks=w)
            at = lambda day, hour: datetime.combine(week + timedelta(days=day), time(hour), timezone.utc)  # noqa: E731
            tag = week.isoformat()
            endurance = WORKOUTS["endurance_90"].fractions()
            files[f"synthetic-{tag}-ride-outdoor.fit"] = powered(
                at(1, 11), endurance, km=44 + w, sub_sport="road", seed=w * 10 + 1,
                pause_at=2700 if w % 2 else None, pause_s=240 if w % 2 else 0, dropouts=4)
            quality = QUALITY_ROTATION[(weeks - w) % len(QUALITY_ROTATION)]
            files[f"synthetic-{tag}-ride-indoor-{quality}.fit"] = powered(
                at(3, 22), WORKOUTS[quality].fractions(), sub_sport="virtual_activity", seed=w * 10 + 2)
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
        t = brick.powered_ride(t, [0.72] * 4800, ftp=SYNTHETIC_FTP, threshold_hr=SYNTHETIC_THRESHOLD_HR, km=40, seed=99)
        t = brick.transition(t, 90)
        brick.run(t, 45, 10)
        files[f"synthetic-{last.isoformat()}-triathlon.fit"] = brick.to_bytes()
        if recent:
            yesterday = today - timedelta(days=1)
            files[f"synthetic-{yesterday.isoformat()}-ride-threshold.fit"] = powered(
                datetime.combine(yesterday, time(17), timezone.utc), WORKOUTS["threshold_2x15"].fractions(),
                sub_sport="virtual_activity", seed=7)

        for name, data in files.items():
            (folder / name).write_bytes(data)
        self.stdout.write(f"Wrote {len(files)} synthetic FIT files to {folder.resolve()} "
                          f"(rides generated for FTP {SYNTHETIC_FTP} W, threshold heart rate {SYNTHETIC_THRESHOLD_HR} bpm)")

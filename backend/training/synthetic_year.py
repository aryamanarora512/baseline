"""A year of invented multisport training, for designing and demonstrating the app.

Everything here is synthetic. Activities are named "Synthetic …" and carry a
note saying so. Endurance sessions are written as genuine FIT files and
imported through the normal path (save_import), so they exercise the same code
as real files. Weightlifting sessions are created as logged sessions.

The season, oldest first: base (winter), build (spring), race season with two
triathlons (summer), then an easier autumn. There is a two-week break, recovery
weeks, and skipped sessions, so the year isn't unrealistically perfect.
"""

import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from .fixtures import FitBuilder
from .strength import KG_PER_LB
from .workouts import WORKOUTS

WEEKS = 52
THRESHOLD_HR = 165


@dataclass
class YearPlan:
    files: list[tuple[str, bytes]] = field(default_factory=list)
    lifts: list[tuple[datetime, list[tuple[str, float, int]]]] = field(default_factory=list)  # (start, [(exercise, kg, reps)])


def _phase(week: int) -> str:
    if week < 12:
        return "base"
    if week < 24:
        return "build"
    if week < 40:
        return "race"
    return "autumn"


def _ftp(week: int) -> float:
    """200 W rising to 242 W at the end of the race season, easing to 234 W."""
    if week <= 40:
        return 200 + 42 * (week / 40) ** 0.8
    return 242 - (week - 40) * 0.7


def _easy_pace(week: int) -> float:
    """Seconds per km at 145 bpm: 5:45 improving to about 5:18."""
    progress = min(week, 44) / 44
    return 345 - 27 * progress ** 0.9 + (max(0, week - 44) * 0.6)


def _ride_fractions(kind: str, rng: random.Random, minutes: int, sprints: bool) -> list[float]:
    if kind in WORKOUTS:
        return WORKOUTS[kind].fractions()
    base = [0.62 + 0.04 * rng.random()] * (minutes * 60)
    if sprints:  # a few 10-second sprints for the short end of the power curve
        for start in (1200, 2400, 3600):
            if start + 10 < len(base):
                base[start:start + 10] = [3.1 + 0.3 * rng.random()] * 10
    if kind == "hills":  # 4 × 5-minute climbs
        for i in range(4):
            start = 1800 + i * 900
            if start + 300 < len(base):
                base[start:start + 300] = [1.06 + 0.03 * rng.random()] * 300
    return base


def _ride(plan: YearPlan, start: datetime, kind: str, *, ftp: float, minutes: int, sub_sport: str,
          km: float | None, seed: int, sprints: bool = False) -> None:
    rng = random.Random(seed)
    builder = FitBuilder(created=start)
    builder.powered_ride(start, _ride_fractions(kind, rng, minutes, sprints), ftp=round(ftp),
                         threshold_hr=THRESHOLD_HR, km=km, sub_sport=sub_sport, seed=seed)
    plan.files.append((f"synthetic-year-{start:%Y-%m-%d}-ride-{kind}.fit", builder.to_bytes()))


def _run(plan: YearPlan, start: datetime, week: int, *, minutes: int, avg_hr: int, seed: int) -> None:
    rng = random.Random(seed)
    pace = _easy_pace(week) - (avg_hr - 145) * 4.5 + rng.gauss(0, 6)  # harder runs are faster
    km = round(minutes * 60 / pace, 2)
    builder = FitBuilder(created=start)
    builder.recorded_run(start, minutes, km, avg_hr=avg_hr, ascent_m=round(km * 8), seed=seed)
    plan.files.append((f"synthetic-year-{start:%Y-%m-%d}-run.fit", builder.to_bytes()))


def _swim(plan: YearPlan, start: datetime, week: int, rng: random.Random) -> None:
    per_length = 24.5 - 3.5 * min(week, 44) / 44 + rng.gauss(0, 0.4)
    swim = [("swim", round(per_length), 16), ("rest", 45), ("swim", round(per_length + 1), 24),
            ("rest", 60), ("drill", round(per_length + 6), 8), ("swim", round(per_length - 1), 12)]
    builder = FitBuilder(created=start)
    builder.pool_swim(start, 25, "yd", swim)
    plan.files.append((f"synthetic-year-{start:%Y-%m-%d}-swim.fit", builder.to_bytes()))


def _triathlon(plan: YearPlan, start: datetime, ftp: float, week: int) -> None:
    builder = FitBuilder(created=start)
    t = builder.open_water(start, 28, 1500)
    t = builder.transition(t, 140)
    t = builder.powered_ride(t, [0.86] * 3900, ftp=round(ftp), threshold_hr=THRESHOLD_HR, km=40, seed=week)
    t = builder.transition(t, 75)
    builder.recorded_run(t, 46, 10, avg_hr=166, seed=week)
    plan.files.append((f"synthetic-year-{start:%Y-%m-%d}-triathlon.fit", builder.to_bytes()))


# Lifting --------------------------------------------------------------------

# Estimated one-rep max (lb) at the start and at the peak, for loaded exercises.
LIFT_E1RM = {"squat": (185, 265), "romanian_deadlift": (175, 245), "bench_press": (145, 190),
             "row": (125, 165), "shoulder_press": (32, 47)}  # shoulder press: per dumbbell
DAY_A = ("squat", "pull_up", "shoulder_press")
DAY_B = ("romanian_deadlift", "row", "bench_press", "nordic_curl")
SCHEME = {"base": (3, 8), "build": (4, 5), "race": (3, 3), "autumn": (3, 8)}


def _lift_session(week: int, day: tuple[str, ...], rng: random.Random) -> list[tuple[str, float, int]]:
    sets_n, reps = SCHEME[_phase(week)]
    progress = min(week, 36) / 36 - max(0, week - 44) * 0.01
    out = []
    for exercise in day:
        if exercise == "pull_up":
            top = round(6 + 6 * progress)
            for i in range(3):
                added = 10 if _phase(week) == "build" and i == 0 else 0
                out.append((exercise, added * KG_PER_LB, max(3, top - i - (3 if added else 0))))
            continue
        if exercise == "nordic_curl":
            for i in range(3):
                out.append((exercise, 0.0, max(2, round(3 + 5 * progress) - i)))
            continue
        start, peak = LIFT_E1RM[exercise]
        e1rm = start + (peak - start) * progress + rng.gauss(0, 2)
        step = 2.5 if exercise == "shoulder_press" else 5
        weight = round(e1rm / (1 + reps / 30) / step) * step
        for i in range(sets_n):
            out.append((exercise, weight * KG_PER_LB, reps if i < sets_n - 1 else max(1, reps - rng.choice([0, 0, 1]))))
    return out


def plan_year(today: date, seed: int = 7) -> YearPlan:
    """Sessions from 52 weeks ago up to yesterday."""
    rng = random.Random(seed)
    plan = YearPlan()
    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=WEEKS - 1)
    races = {28, 37}  # two triathlons in the race season
    breaks = {31, 32}  # a two-week break (travel)

    for week in range(WEEKS):
        week_start = first + timedelta(weeks=week)
        phase = _phase(week)
        recovery = week % 4 == 3
        ftp = _ftp(week)

        def at(day: int, hour: int, minute: int = 0) -> datetime | None:
            when = datetime.combine(week_start + timedelta(days=day), time(hour, minute), timezone.utc)
            return when if when.date() < today else None

        def skip(probability: float = 0.12) -> bool:
            return week in breaks or rng.random() < probability

        # Monday and Friday: weightlifting (Monday only in the race season).
        for day, exercises in ((0, DAY_A), (4, DAY_B)):
            if day == 4 and phase == "race":
                continue
            if (start := at(day, 11, 30)) and not skip(0.15):
                plan.lifts.append((start, _lift_session(week, exercises, rng)))

        # Tuesday: indoor quality ride (endurance in recovery weeks).
        if (start := at(1, 22)) and not skip():
            rotation = {"base": ["sweet_spot_3x10", "endurance_60"], "build": ["threshold_2x15", "vo2max_5x3"],
                        "race": ["forty_twenty", "threshold_2x15", "vo2max_5x3"], "autumn": ["sweet_spot_3x10", "endurance_60"]}[phase]
            kind = "endurance_60" if recovery else rotation[week % len(rotation)]
            _ride(plan, start, kind, ftp=ftp, minutes=60, sub_sport="virtual_activity", km=None, seed=week * 10 + 1)

        # Wednesday: easy run.
        if (start := at(2, 12)) and not skip():
            _run(plan, start, week, minutes=35 + rng.randint(0, 15), avg_hr=140 + rng.randint(0, 8), seed=week * 10 + 2)

        # Thursday: pool swim.
        if (start := at(3, 7)) and not skip(0.18):
            _swim(plan, start, week, rng)

        # Saturday: long outdoor ride, or the race on race weeks.
        if week in races:
            if start := at(5, 8):
                _triathlon(plan, start, ftp, week)
        elif (start := at(5, 9)) and not skip(0.1):
            minutes = round((90 + 15 * (week % 6)) * (0.6 if recovery else 1) * (0.75 if phase == "autumn" else 1))
            kind = "hills" if phase == "build" and not recovery else "long"
            _ride(plan, start, kind, ftp=ftp, minutes=minutes, sub_sport="road", km=round(minutes / 60 * 29, 1),
                  seed=week * 10 + 3, sprints=week % 3 == 0)

        # Sunday: long run, or a brick (ride straight into a run) in the race season.
        if phase == "race" and not recovery and week not in races:
            if (start := at(6, 9)) and not skip(0.15):
                _ride(plan, start, "long", ftp=ftp, minutes=75, sub_sport="road", km=37, seed=week * 10 + 4)
                _run(plan, start + timedelta(minutes=79), week, minutes=25, avg_hr=152, seed=week * 10 + 5)
        elif (start := at(6, 10)) and not skip():
            _run(plan, start, week, minutes=round((60 + 5 * (week % 5)) * (0.7 if recovery else 1)),
                 avg_hr=144 + rng.randint(0, 6), seed=week * 10 + 6)
    return plan

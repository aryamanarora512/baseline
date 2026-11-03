"""Triathlon: how training time splits across swim, bike, and run, week by week,
and how brick workouts (a ride straight into a run) compare.

Pure functions. Time is timer time; transitions are never counted as training.
A brick is a ride followed by a run that starts within 20 minutes of the ride
ending, on the same day (a multisport file's legs always qualify).
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import units
from .progress import Settings, week_of

CALCULATION_VERSION = "triathlon-1"
RANGES = {"12w": 12, "6m": 26, "1y": 52}
DISCIPLINES = ("swimming", "cycling", "running")
LABELS = {"swimming": "Swim", "cycling": "Bike", "running": "Run"}
BRICK_GAP = timedelta(minutes=20)


@dataclass(frozen=True)
class Leg:
    activity_id: int
    sport: str
    local_date: date
    started_at: datetime
    timer_s: float | None
    elapsed_s: float | None
    distance_m: float | None
    weighted_power: float | None
    avg_hr: float | None
    group: str | None


def build_balance(legs: list[Leg], settings: Settings, *, today: date, range_key: str) -> dict:
    weeks = RANGES[range_key]
    current = week_of(today, settings.week_start)
    first = current - timedelta(weeks=weeks - 1)
    minutes: dict[date, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for leg in legs:
        week = week_of(leg.local_date, settings.week_start)
        if leg.sport in DISCIPLINES and first <= week <= current and leg.timer_s:
            minutes[week][leg.sport] += leg.timer_s / 60

    rows = []
    for i in range(weeks):
        week = first + timedelta(weeks=i)
        values = minutes.get(week, {})
        rows.append({
            "start": week.isoformat(), "label": f"{week:%b} {week.day}", "in_progress": week == current,
            "minutes": {sport: round(values.get(sport, 0)) for sport in DISCIPLINES},
        })
    totals = {sport: sum(r["minutes"][sport] for r in rows) for sport in DISCIPLINES}
    grand = sum(totals.values())
    shares = [{"sport": sport, "label": LABELS[sport], "minutes": totals[sport],
               "hours_display": units.format_duration(totals[sport] * 60) if totals[sport] else "0 min",
               "share": round(totals[sport] / grand, 3) if grand else 0.0} for sport in DISCIPLINES]

    return {
        "range": range_key,
        "ranges": [{"key": k, "label": label} for k, label in (("12w", "12 weeks"), ("6m", "6 months"), ("1y", "1 year"))],
        "weeks": rows,
        "shares": shares,
        "bricks": _bricks([l for l in legs if first <= l.local_date <= today], settings),
        "definition": ("Weekly timer time per discipline, stacked. Pool swims include rest between sets, because the "
                       "watch timer keeps running. Transitions aren't counted."),
        "calculation_version": CALCULATION_VERSION,
    }


def _bricks(legs: list[Leg], settings: Settings) -> list[dict]:
    rides = sorted((l for l in legs if l.sport == "cycling"), key=lambda l: l.started_at)
    runs = sorted((l for l in legs if l.sport == "running"), key=lambda l: l.started_at)
    out = []
    for ride in rides:
        ride_end = ride.started_at + timedelta(seconds=ride.elapsed_s or ride.timer_s or 0)
        run = next((r for r in runs if ride_end <= r.started_at <= ride_end + BRICK_GAP
                    or (ride.group and r.group == ride.group and r.started_at > ride.started_at)), None)
        if run is None:
            continue
        transition = max(0.0, (run.started_at - ride_end).total_seconds())
        pace = (run.timer_s / units.from_metres(run.distance_m, settings.distance_unit)
                if run.timer_s and run.distance_m else None)
        out.append({
            "date": ride.local_date.isoformat(), "label": f"{ride.local_date:%b} {ride.local_date.day}",
            "ride_activity_id": ride.activity_id, "run_activity_id": run.activity_id,
            "bike": {"weighted_power": round(ride.weighted_power) if ride.weighted_power else None,
                     "heart_rate": round(ride.avg_hr) if ride.avg_hr else None,
                     "duration": units.format_duration(ride.timer_s) if ride.timer_s else None},
            "transition": units.format_duration(transition) if transition >= 1 else "Under a second",
            "run": {"pace": f"{round(pace) // 60}:{round(pace) % 60:02d} /{settings.distance_unit}" if pace else None,
                    "heart_rate": round(run.avg_hr) if run.avg_hr else None,
                    "duration": units.format_duration(run.timer_s) if run.timer_s else None},
        })
    return list(reversed(out))

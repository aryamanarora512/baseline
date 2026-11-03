"""Running: pace against heart rate, run by run.

The question it answers: are you running faster at the same effort? Each run
is one point (moving pace, average heart rate). The comparison uses only runs
in the same 10-bpm heart-rate band, earlier half against later half, and pace
is combined by total time and distance, never by averaging paces.

Pure functions. Runs without heart rate or distance are counted and left out.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from . import units

CALCULATION_VERSION = "running-1"
RANGES = {"3m": 91, "6m": 182, "1y": 365, "all": None}
RANGE_LABELS = {"3m": "last 3 months", "6m": "last 6 months", "1y": "last year", "all": "all time"}
BAND_BPM = 10
MIN_RUNS_PER_HALF = 2


@dataclass(frozen=True)
class Run:
    activity_id: int
    local_date: date
    name: str
    distance_m: float | None
    timer_s: float | None
    elapsed_s: float | None
    avg_hr: float | None


def _pace(seconds: float, metres: float, unit: str) -> float:
    """Seconds per km or per mile."""
    return seconds / units.from_metres(metres, unit)


def format_pace(seconds_per_unit: float, unit: str) -> str:
    total = round(seconds_per_unit)
    return f"{total // 60}:{total % 60:02d} /{unit}"


def build_explorer(runs: list[Run], *, today: date, range_key: str, unit: str) -> dict:
    days = RANGES[range_key]
    start = None if days is None else today - timedelta(days=days - 1)
    in_range = sorted((r for r in runs if (start is None or r.local_date >= start) and r.local_date <= today),
                      key=lambda r: r.local_date)
    usable = [r for r in in_range if r.avg_hr and r.distance_m and r.timer_s]
    left_out = len(in_range) - len(usable)

    points = []
    for index, run in enumerate(usable):
        pace = _pace(run.timer_s, run.distance_m, unit)
        points.append({
            "activity_id": run.activity_id, "date": run.local_date.isoformat(),
            "label": f"{run.local_date:%b} {run.local_date.day}", "name": run.name,
            "pace": round(pace, 1), "pace_display": format_pace(pace, unit),
            "elapsed_pace_display": format_pace(_pace(run.elapsed_s, run.distance_m, unit), unit)
            if run.elapsed_s and run.elapsed_s > run.timer_s + 30 else None,
            "heart_rate": round(run.avg_hr),
            "distance_display": units.format_distance(run.distance_m, unit),
            # 0 for the oldest run in range, 1 for the newest: the app shades points by it.
            "recency": round(index / (len(usable) - 1), 3) if len(usable) > 1 else 1.0,
        })

    return {
        "range": range_key,
        "range_label": RANGE_LABELS[range_key],
        "ranges": [{"key": k, "label": v} for k, v in RANGE_LABELS.items()],
        "unit": unit,
        "points": points,
        "comparison": _compare(usable, unit),
        "left_out": left_out,
        "left_out_reason": "Runs without heart rate or distance can't be placed." if left_out else None,
        "definition": ("Each point is a run: its moving pace (time with the timer running ÷ distance) and average heart "
                       "rate. Further right is faster. Points further right at the same height mean faster running at "
                       "the same effort. Heat, hills, and fatigue move points too."),
        "calculation_version": CALCULATION_VERSION,
    }


def _compare(runs: list[Run], unit: str) -> dict | None:
    """Earlier half vs later half of the runs in the busiest heart-rate band."""
    bands: dict[int, list[Run]] = {}
    for run in runs:
        bands.setdefault(int(run.avg_hr // BAND_BPM * BAND_BPM), []).append(run)
    if not bands:
        return None
    low, members = max(bands.items(), key=lambda item: len(item[1]))
    half = len(members) // 2
    earlier, later = members[:half], members[half:]
    band = f"{low}–{low + BAND_BPM - 1} bpm"
    if len(earlier) < MIN_RUNS_PER_HALF or len(later) < MIN_RUNS_PER_HALF:
        return {"band": band, "sentence": f"Not enough runs at {band} to compare yet; it needs at least "
                                          f"{2 * MIN_RUNS_PER_HALF}.", "change_seconds": None}

    def combined(group):
        return _pace(sum(r.timer_s for r in group), sum(r.distance_m for r in group), unit)

    before, after = combined(earlier), combined(later)
    change = after - before
    when = (f"{earlier[0].local_date:%b} {earlier[0].local_date.day}–{earlier[-1].local_date:%b} {earlier[-1].local_date.day}",
            f"{later[0].local_date:%b} {later[0].local_date.day}–{later[-1].local_date:%b} {later[-1].local_date.day}")
    if abs(change) < 3:
        verdict = f"At {band}, your pace held at about {format_pace(after, unit)}"
    else:
        verdict = (f"At {band}, you ran {abs(round(change))} s/{unit} {'faster' if change < 0 else 'slower'}: "
                   f"{format_pace(before, unit)} → {format_pace(after, unit)}")
    return {
        "band": band,
        "sentence": f"{verdict} ({len(earlier)} runs {when[0]} vs {len(later)} runs {when[1]}).",
        "change_seconds": round(change, 1),
        "before": format_pace(before, unit),
        "after": format_pace(after, unit),
    }

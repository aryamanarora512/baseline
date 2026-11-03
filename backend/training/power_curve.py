"""The cycling power curve and the performance fingerprint.

The power curve is the best average power you held for every duration from
1 second to 4 hours, over a period. Each point comes from one ride, which is
named, so it can always be inspected. The fingerprint compares four durations
(5 s, 1 min, 5 min, 20 min) with a comparison curve: the previous period of the
same length, or your all-time records.

Pure functions; the curve per ride is computed at import (ride_analysis.power_curve).
"""

from dataclasses import dataclass
from datetime import date, timedelta

from .ride_analysis import CURVE_DURATIONS_S

CALCULATION_VERSION = "curve-1"
FINGERPRINT_S = (5, 60, 300, 1200)
PHRASES = {5: "5-second", 60: "1-minute", 300: "5-minute", 1200: "20-minute"}
RANGES = {"1m": 30, "3m": 91, "1y": 365, "all": None}
RANGE_LABELS = {"1m": "last 30 days", "3m": "last 3 months", "1y": "last year", "all": "all time"}
UNCHANGED_PERCENT = 2.0  # changes smaller than this read as "unchanged"


@dataclass(frozen=True)
class RideCurve:
    activity_id: int
    local_date: date
    name: str
    curve: dict[int, float]  # seconds → watts


def duration_label(seconds: int) -> str:
    if seconds < 60 or seconds % 60:
        return f"{seconds} s"
    if seconds < 3600:
        return f"{seconds // 60} min"
    hours = seconds / 3600
    return f"{hours:g} h"


def best_curve(rides: list[RideCurve]) -> dict[int, tuple[float, RideCurve]]:
    best: dict[int, tuple[float, RideCurve]] = {}
    for ride in rides:
        for seconds, watts in ride.curve.items():
            if seconds not in best or watts > best[seconds][0]:
                best[seconds] = (watts, ride)
    return best


def _status(current: float | None, comparison: float | None) -> tuple[str, float | None]:
    if current is None:
        return "none", None
    if comparison is None:
        return "new", None
    change = (current - comparison) / comparison * 100
    if abs(change) < UNCHANGED_PERCENT:
        return "same", change
    return ("up" if change > 0 else "down"), change


def _sentence(tiles: list[dict], comparison_label: str) -> str | None:
    ups = [t for t in tiles if t["status"] == "up"]
    downs = [t for t in tiles if t["status"] == "down"]
    sames = [t for t in tiles if t["status"] == "same"]
    if not (ups or downs or sames):
        return None

    def names(group):
        labels = [t["phrase"] for t in group]
        return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]

    clauses = []
    if ups:
        clauses.append(f"your {names(ups)} power improved")
    if downs:
        clauses.append(f"your {names(downs)} best{'s' if len(downs) > 1 else ''} dropped")
    if sames:
        clauses.append(f"your {names(sames)} best{'s' if len(sames) > 1 else ''} stayed about the same")
    if len(clauses) == 1:
        text = clauses[0]
    else:
        text = ", ".join(clauses[:-1]) + ", while " + clauses[-1]
    return f"Compared with {comparison_label.lower()}, {text}."


def build_power_curve(rides: list[RideCurve], *, today: date, range_key: str, compare: str) -> dict:
    """`compare` is "previous" (the period before, same length) or "records" (all time up to the period)."""
    days = RANGES[range_key]
    start = None if days is None else today - timedelta(days=days - 1)
    in_period = [r for r in rides if (start is None or r.local_date >= start) and r.local_date <= today]
    if compare == "previous" and start is not None:
        previous_start = start - timedelta(days=days)
        comparison_rides = [r for r in rides if previous_start <= r.local_date < start]
        comparison_label = f"the {days} days before"
    else:
        compare = "records"
        comparison_rides = [r for r in rides if r.local_date <= today]
        comparison_label = "your all-time records"

    current = best_curve(in_period)
    comparison = best_curve(comparison_rides)

    def ride_ref(entry):
        if entry is None:
            return None
        watts, ride = entry
        return {"watts": round(watts), "activity_id": ride.activity_id, "date": ride.local_date.isoformat(),
                "label": f"{ride.local_date:%b} {ride.local_date.day}", "name": ride.name}

    points = [{
        "seconds": seconds,
        "label": duration_label(seconds),
        "current": ride_ref(current.get(seconds)),
        "comparison": ride_ref(comparison.get(seconds)),
    } for seconds in CURVE_DURATIONS_S if seconds in current or seconds in comparison]

    tiles = []
    for seconds in FINGERPRINT_S:
        now = current.get(seconds)
        then = comparison.get(seconds)
        status, change = _status(now[0] if now else None, then[0] if then else None)
        tiles.append({
            "seconds": seconds, "label": duration_label(seconds), "phrase": PHRASES[seconds],
            "current": ride_ref(now), "comparison": ride_ref(then),
            "status": status, "change_percent": None if change is None else round(change, 1),
        })

    return {
        "range": range_key,
        "range_label": RANGE_LABELS[range_key],
        "ranges": [{"key": k, "label": v} for k, v in RANGE_LABELS.items()],
        "compare": compare,
        "comparison_label": comparison_label[0].upper() + comparison_label[1:],
        "rides_in_period": len(in_period),
        "points": points,
        "fingerprint": tiles,
        # Against all-time records the current period can only match or trail, so no verdict sentence.
        "sentence": _sentence(tiles, comparison_label) if compare == "previous" else None,
        "definition": ("The best average power you held for each duration, from rides with a power meter. Each point "
                       "comes from one ride's continuous recording; nothing is stitched across a stop."),
        "calculation_version": CALCULATION_VERSION,
    }

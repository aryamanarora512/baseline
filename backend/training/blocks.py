"""Training block time machine: two periods side by side.

For each sport: sessions, time, and distance in block A and block B, with the
change. For cycling, the best 5 s, 1 min, 5 min, and 20 min power in each block
(from each ride's power curve). For running, pace combined by total time and
distance. Every block lists the sessions behind its numbers.

Pure functions. Blocks of different lengths are compared per week, and say so.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from . import units
from .power_curve import FINGERPRINT_S, duration_label

CALCULATION_VERSION = "blocks-1"
SPORTS = ("cycling", "running", "swimming", "strength")
SPORT_LABELS = {"cycling": "Cycling", "running": "Running", "swimming": "Swimming", "strength": "Weightlifting"}
MAX_LISTED = 60


@dataclass(frozen=True)
class Entry:
    activity_id: int
    local_date: date
    sport: str
    name: str
    timer_s: float | None
    distance_m: float | None
    curve: dict[int, float] = field(default_factory=dict)
    sets: int = 0


def _block(entries: list[Entry], start: date, end: date) -> list[Entry]:
    return sorted((e for e in entries if start <= e.local_date <= end), key=lambda e: e.local_date, reverse=True)


def _change(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or a == 0:
        return None
    return round((b - a) / a * 100, 1)


def compare_blocks(entries: list[Entry], a: tuple[date, date], b: tuple[date, date], *,
                   distance_unit: str, swim_unit: str) -> dict:
    block_a, block_b = _block(entries, *a), _block(entries, *b)
    weeks_a = ((a[1] - a[0]).days + 1) / 7
    weeks_b = ((b[1] - b[0]).days + 1) / 7
    per_week = abs(weeks_a - weeks_b) > 0.5  # different lengths: compare weekly rates

    def scale(value, weeks):
        return value / weeks if per_week else value

    sports = []
    for sport in SPORTS:
        in_a = [e for e in block_a if e.sport == sport]
        in_b = [e for e in block_b if e.sport == sport]
        if not in_a and not in_b:
            continue
        unit = swim_unit if sport == "swimming" else distance_unit
        rows = [_row("Sessions", scale(len(in_a), weeks_a), scale(len(in_b), weeks_b), lambda v: f"{v:.1f}" if per_week else f"{v:.0f}")]
        if sport == "strength":
            rows.append(_row("Sets", scale(sum(e.sets for e in in_a), weeks_a), scale(sum(e.sets for e in in_b), weeks_b),
                             lambda v: f"{v:.0f}"))
        else:
            time_a = sum(e.timer_s or 0 for e in in_a)
            time_b = sum(e.timer_s or 0 for e in in_b)
            rows.append(_row("Time", scale(time_a, weeks_a), scale(time_b, weeks_b), units.format_duration))
            dist_a = sum(e.distance_m or 0 for e in in_a)
            dist_b = sum(e.distance_m or 0 for e in in_b)
            if dist_a or dist_b:
                rows.append(_row("Distance", scale(dist_a, weeks_a), scale(dist_b, weeks_b),
                                 lambda m: units.format_distance(m, unit)))
        if sport == "running":
            rows.append(_pace_row(in_a, in_b, distance_unit))
        sports.append({"sport": sport, "label": SPORT_LABELS[sport], "rows": [r for r in rows if r]})

    efforts = []
    for seconds in FINGERPRINT_S:
        best_a = max(((e.curve[seconds], e) for e in block_a if seconds in e.curve), default=None, key=lambda p: p[0])
        best_b = max(((e.curve[seconds], e) for e in block_b if seconds in e.curve), default=None, key=lambda p: p[0])
        if best_a or best_b:
            efforts.append({
                "label": duration_label(seconds),
                "a": f"{round(best_a[0])} W" if best_a else None, "a_activity_id": best_a[1].activity_id if best_a else None,
                "b": f"{round(best_b[0])} W" if best_b else None, "b_activity_id": best_b[1].activity_id if best_b else None,
                "change_percent": _change(best_a[0] if best_a else None, best_b[0] if best_b else None),
            })

    def listing(block):
        return [{"activity_id": e.activity_id, "date": e.local_date.isoformat(),
                 "label": f"{e.local_date:%b} {e.local_date.day}", "sport": e.sport, "name": e.name}
                for e in block[:MAX_LISTED]]

    return {
        "a": {"start": a[0].isoformat(), "end": a[1].isoformat(), "label": _label(*a), "sessions": len(block_a),
              "activities": listing(block_a)},
        "b": {"start": b[0].isoformat(), "end": b[1].isoformat(), "label": _label(*b), "sessions": len(block_b),
              "activities": listing(block_b)},
        "per_week": per_week,
        "sports": sports,
        "best_efforts": efforts,
        "note": ("The blocks are different lengths, so sessions, time, and distance are per week." if per_week else None),
        "calculation_version": CALCULATION_VERSION,
    }


def _row(label: str, a: float, b: float, fmt) -> dict:
    return {"label": label, "a": fmt(a) if a else "—", "b": fmt(b) if b else "—", "change_percent": _change(a or None, b or None)}


def _pace_row(in_a: list[Entry], in_b: list[Entry], unit: str) -> dict | None:
    def pace(group):
        timed = [e for e in group if e.timer_s and e.distance_m]
        if not timed:
            return None
        return sum(e.timer_s for e in timed) / units.from_metres(sum(e.distance_m for e in timed), unit)

    pa, pb = pace(in_a), pace(in_b)
    if pa is None and pb is None:
        return None

    def fmt(p):
        return f"{round(p) // 60}:{round(p) % 60:02d} /{unit}" if p else "—"

    # For pace, lower is better, so the change is reported the other way round.
    change = None if pa is None or pb is None else round((pa - pb) / pa * 100, 1)
    return {"label": "Pace", "a": fmt(pa), "b": fmt(pb), "change_percent": change}


def _label(start: date, end: date) -> str:
    if start.year == end.year:
        return f"{start:%b} {start.day} – {end:%b} {end.day}, {end.year}"
    return f"{start:%b} {start.day}, {start.year} – {end:%b} {end.day}, {end.year}"

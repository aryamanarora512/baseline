"""Weekly progress series and the evidence behind each week.

Pure functions: activities and the athlete's settings go in, plain dicts come
out. No database or HTTP code here, so every rule is easy to test. The app
displays these results; it never recomputes them.

Conventions (also in docs/METRICS.md):
- An activity belongs to the week containing its local start date in the
  athlete's time zone. It is never split across weeks.
- A week with no activities is "none recorded", not confirmed rest.
- An activity missing the metric is excluded with a reason, never counted as 0.
- The current week is marked in progress and never compared with a full week.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

from . import units
from .models import Activity

CALCULATION_VERSION = "progress-1"
RANGES = {"8w": 8, "12w": 12, "6m": 26, "1y": 52}
DEFAULT_RANGE = "12w"
ROLLING_WEEKS = 4

SPORT_ACTIVITIES = {
    "cycling": ["cycling"],
    "running": ["running"],
    "swimming": ["swimming"],
    "triathlon": ["swimming", "cycling", "running"],
}
NOUNS = {
    "cycling": ("ride", "rides"),
    "running": ("run", "runs"),
    "swimming": ("swim", "swims"),
    "triathlon": ("session", "sessions"),
}
DISCIPLINE_LABELS = {"swimming": "Swim", "cycling": "Bike", "running": "Run"}


@dataclass(frozen=True)
class Settings:
    time_zone: ZoneInfo
    week_start: int  # 0 = Monday, 6 = Sunday
    distance_unit: str  # km or mi
    swim_unit: str  # yd or m
    weight_unit: str = "kg"  # kg or lb

    @classmethod
    def from_profile(cls, profile) -> "Settings":
        return cls(
            time_zone=ZoneInfo(profile.time_zone),
            week_start=0 if profile.week_start == "monday" else 6,
            distance_unit=profile.distance_unit,
            swim_unit=profile.swim_unit,
            weight_unit=profile.weight_unit,
        )


def local_date(activity: Activity, settings: Settings) -> date:
    return activity.started_at.astimezone(settings.time_zone).date()


def week_of(day: date, week_start: int) -> date:
    return day - timedelta(days=(day.weekday() - week_start) % 7)


def plural(count: int, noun: tuple[str, str]) -> str:
    return f"{count} {noun[0] if count == 1 else noun[1]}"


# ---------------------------------------------------------------- metrics

@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    kind: str  # "total", "count", "pace", or "stacked"
    definition: str
    unit: Callable[[Settings], str]
    value: Callable[[Activity], float | None] = lambda a: 1.0
    missing: str = ""
    chart: Callable[[float, Settings], float] = lambda v, s: v
    fmt: Callable[[float, Settings], str] = lambda v, s: f"{v:g}"


def _distance_metric(noun: str, swim: bool = False) -> Metric:
    unit = (lambda s: s.swim_unit) if swim else (lambda s: s.distance_unit)
    included = "including drills; pool and open water both count" if swim else (
        "indoor and virtual distance included unless you turn it off"
    )
    return Metric(
        key="distance", label="Distance", kind="total", unit=unit,
        definition=f"Sum of recorded {noun} distance in each week ({included}). "
                   f"A {noun} without a recorded distance isn't counted.",
        value=lambda a: a.distance_m, missing="No distance recorded",
        chart=lambda v, s: units.from_metres(v, unit(s)),
        fmt=lambda v, s: units.format_distance(v, unit(s)),
    )


def _time_metric(noun: str) -> Metric:
    return Metric(
        key="time", label="Time", kind="total", unit=lambda s: "h",
        definition=f"Sum of each {noun}'s timer time (moving time, excluding auto-pause) in each week. "
                   f"A {noun} with only elapsed time isn't counted.",
        value=lambda a: a.timer_seconds, missing="No timer time recorded (elapsed time is not substituted)",
        chart=lambda v, s: units.hours(v), fmt=lambda v, s: units.format_duration(v),
    )


def _elevation_metric(noun: str) -> Metric:
    unit = lambda s: units.elevation_unit(s.distance_unit)  # noqa: E731
    return Metric(
        key="elevation", label="Elevation", kind="total", unit=unit,
        definition=f"Sum of recorded elevation gain in each week. A {noun} without elevation data isn't counted.",
        value=lambda a: a.elevation_gain_m, missing="No elevation gain recorded",
        chart=lambda v, s: units.from_metres(v, unit(s)),
        fmt=lambda v, s: f"{round(units.from_metres(v, unit(s))):,} {unit(s)}",
    )


def _sessions_metric(nouns: tuple[str, str], stacked: bool = False) -> Metric:
    return Metric(
        key="sessions", label="Sessions", kind="stacked" if stacked else "count", unit=lambda s: "sessions",
        definition=f"Number of {nouns[1]} recorded in each week" + (" by discipline; transitions aren't counted." if stacked else "."),
        fmt=lambda v, s: plural(int(v), nouns) if float(v).is_integer() else f"{v:.1f} {nouns[1]}",
    )


METRICS: dict[str, list[Metric]] = {
    "cycling": [_distance_metric("ride"), _time_metric("ride"), _elevation_metric("ride"), _sessions_metric(NOUNS["cycling"])],
    "running": [_distance_metric("run"), _time_metric("run"), _elevation_metric("run"), _sessions_metric(NOUNS["running"])],
    "swimming": [
        _distance_metric("swim", swim=True),
        Metric(
            key="active_time", label="Active time", kind="total", unit=lambda s: "h",
            definition="Sum of time spent swimming in each week, excluding rest and lengths marked as drills. "
                       "A swim without per-length timing isn't counted.",
            value=lambda a: a.active_swim_seconds, missing="No active swimming time (rest can't be separated)",
            chart=lambda v, s: units.hours(v), fmt=lambda v, s: units.format_duration(v),
        ),
        Metric(
            key="pace", label="Active pace", kind="pace", unit=lambda s: f"/100 {s.swim_unit}",
            definition="Total active swimming time divided by the distance swum in that time, per 100 units, "
                       "for swims in one pool setup. Rest and drill lengths are excluded, and swims are combined "
                       "by total time and distance, never by averaging each swim's pace. Lower is faster, "
                       "but a faster mixed-session pace is not by itself a sign of better fitness.",
            chart=lambda v, s: v, fmt=lambda v, s: units.format_pace(v, s.swim_unit),
        ),
        _sessions_metric(NOUNS["swimming"]),
    ],
    "triathlon": [
        Metric(
            key="time", label="Training time", kind="stacked", unit=lambda s: "h",
            definition="Weekly time by discipline, using each session's timer time. For pool swims the timer "
                       "includes rest between sets. Transitions aren't included. Distances are never added "
                       "across sports.",
            value=lambda a: a.timer_seconds, missing="No timer time recorded (elapsed time is not substituted)",
            chart=lambda v, s: units.hours(v), fmt=lambda v, s: units.format_duration(v),
        ),
        _sessions_metric(NOUNS["triathlon"], stacked=True),
    ],
}


def metric_for(sport: str, key: str) -> Metric | None:
    return next((m for m in METRICS.get(sport, []) if m.key == key), None)


# ---------------------------------------------------------------- pool contexts (swim pace)

def pool_context(activity: Activity) -> tuple[str, str] | None:
    """('pool-25yd', '25 yd pool') for a pool swim with a known pool length."""
    if activity.environment != "pool" or not activity.pool_length_m or activity.pool_length_unit not in ("m", "yd"):
        return None
    length = round(units.from_metres(activity.pool_length_m, activity.pool_length_unit), 1)
    text = f"{length:g}"
    return f"pool-{text}{activity.pool_length_unit}", f"{text} {activity.pool_length_unit} pool"


def _pace_ineligible(activity: Activity) -> str | None:
    """Why a swim can't contribute to active pace at all, or None if it can."""
    if activity.environment == "open_water":
        return "Open water isn't combined with pool pace"
    if pool_context(activity) is None:
        return "Pool length unknown" if activity.environment == "pool" else "Not recorded as a pool swim"
    if not activity.active_swim_seconds or not activity.pace_distance_m:
        return "No active swimming time (rest can't be separated)"
    return None


def _pace_exclusion(activity: Activity, context: str | None) -> str | None:
    """Pace is only ever computed within one pool setup; different pools are never blended."""
    reason = _pace_ineligible(activity)
    if reason:
        return reason
    found = pool_context(activity)
    if found[0] != context:
        return f"Different pool setup ({found[1]})"
    return None


# ---------------------------------------------------------------- one week

@dataclass
class Row:
    activity: Activity
    included: bool
    contribution: float | None = None
    reason: str | None = None


@dataclass
class WeekResult:
    value: float | None
    segments: dict[str, float] = field(default_factory=dict)
    rows: list[Row] = field(default_factory=list)
    pace_seconds: float = 0.0
    pace_metres: float = 0.0


def summarise(metric: Metric, activities: list[Activity], settings: Settings, context: str | None) -> WeekResult:
    if metric.kind == "pace":
        rows, seconds, metres = [], 0.0, 0.0
        for a in activities:
            reason = _pace_exclusion(a, context)
            rows.append(Row(a, reason is None, a.pace_distance_m if reason is None else None, reason))
            if reason is None:
                seconds += a.active_swim_seconds
                metres += a.pace_distance_m
        per_100 = None
        if metres > 0:
            per_100 = seconds / units.from_metres(metres, settings.swim_unit) * 100
        return WeekResult(per_100, rows=rows, pace_seconds=seconds, pace_metres=metres)

    rows, total, segments = [], None, defaultdict(float)
    for a in activities:
        value = metric.value(a)
        if value is None:
            rows.append(Row(a, False, None, metric.missing))
            continue
        rows.append(Row(a, True, value))
        total = (total or 0.0) + value
        if metric.kind == "stacked":
            segments[a.sport] += value
    return WeekResult(total, dict(segments), rows)


# ---------------------------------------------------------------- the series

def _filter(activities, sport: str, include_indoor: bool) -> tuple[list[Activity], list[Activity]]:
    """Activities counted for this sport, and indoor ones left out by the filter."""
    wanted = set(SPORT_ACTIVITIES[sport])
    kept, left_out = [], []
    for a in activities:
        if a.sport not in wanted:
            continue
        if not include_indoor and a.environment == "indoor":
            left_out.append(a)
        else:
            kept.append(a)
    return kept, left_out


def _week_label(start: date) -> str:
    return f"{start:%b} {start.day}"


def _period_label(start: date, end: date) -> str:
    if start.month == end.month:
        return f"{start:%b} {start.day}–{end.day}"
    return f"{start:%b} {start.day} – {end:%b} {end.day}"


def build_progress(
    activities: list[Activity],
    sport: str,
    metric: Metric,
    range_key: str,
    today: date,
    settings: Settings,
    *,
    context: str | None = None,
    include_indoor: bool = True,
) -> dict:
    noun = NOUNS[sport]
    weeks_n = RANGES[range_key]
    current = week_of(today, settings.week_start)
    first = current - timedelta(weeks=weeks_n - 1)
    earliest = first - timedelta(weeks=ROLLING_WEEKS - 1)  # extra history so early weeks get a rolling mean

    all_for_sport, _ = _filter(activities, sport, True)
    kept, indoor_left_out = _filter(activities, sport, include_indoor)
    by_week: dict[date, list[Activity]] = defaultdict(list)
    for a in kept:
        wk = week_of(local_date(a, settings), settings.week_start)
        if earliest <= wk <= current:
            by_week[wk].append(a)
    in_range = [a for wk, acts in by_week.items() if wk >= first for a in acts]

    contexts = []
    if metric.kind == "pace":
        contexts, context = _pace_contexts(in_range, context, settings)

    results = {wk: summarise(metric, by_week.get(wk, []), settings, context)
               for wk in (earliest + timedelta(weeks=i) for i in range(weeks_n + ROLLING_WEEKS - 1))}

    weeks = []
    for i in range(weeks_n):
        start = first + timedelta(weeks=i)
        weeks.append(_week_entry(metric, sport, start, results, by_week.get(start, []), settings, current, include_indoor))

    transitions = [a for a in activities if a.sport == "transition" and first <= week_of(local_date(a, settings), settings.week_start) <= current]
    indoor_in_range = [a for a in indoor_left_out if first <= week_of(local_date(a, settings), settings.week_start) <= current]

    return {
        "sport": sport,
        "metric": {
            "key": metric.key, "label": metric.label, "kind": metric.kind,
            "unit": metric.unit(settings), "definition": metric.definition,
        },
        "metrics": _availability(sport, in_range, settings),
        "range": {"key": range_key, "start": first.isoformat(), "end": (current + timedelta(days=6)).isoformat()},
        "time_zone": settings.time_zone.key,
        "week_starts_on": "monday" if settings.week_start == 0 else "sunday",
        "has_activities": bool(all_for_sport),
        "weeks": weeks,
        "rolling_mean_label": f"{ROLLING_WEEKS}-week mean of recorded totals" if metric.kind != "pace" else None,
        "headline": _headline(metric, sport, weeks, results, first, current, in_range, settings, context, contexts),
        "observation": _observation(metric, sport, weeks, results, first, current, settings, contexts, context),
        "contexts": contexts,
        "context": context,
        "filters": _filters(sport, include_indoor, kept, indoor_in_range, first, current, settings),
        "summaries": _discipline_summaries(in_range, settings) if sport == "triathlon" else [],
        "disclosures": [plural(len(transitions), ("transition", "transitions"))
                        + (" in this period isn't" if len(transitions) == 1 else " in this period aren't")
                        + " counted as training."] if sport == "triathlon" and transitions else [],
        "calculation_version": CALCULATION_VERSION,
    }


def _week_entry(metric, sport, start, results, acts, settings, current, include_indoor) -> dict:
    result = results[start]
    in_progress = start == current
    noun = NOUNS[sport]
    status = "none_recorded" if not acts else ("recorded" if result.value is not None else "no_values")
    notes = []
    excluded = [r for r in result.rows if not r.included]
    if excluded:
        reasons = defaultdict(int)
        for r in excluded:
            reasons[r.reason] += 1
        notes += [f"{plural(n, noun)} not included: {reason.lower()}." for reason, n in reasons.items()]
    indoor = [r for r in result.rows if r.included and r.activity.environment == "indoor"]
    if include_indoor and indoor and metric.key == "distance":
        notes.append(f"Includes {plural(len(indoor), noun)} recorded indoors"
                     f" ({metric.fmt(sum(r.contribution for r in indoor), settings)}).")
    if in_progress:
        notes.append("Week in progress.")

    entry = {
        "start": start.isoformat(),
        "end": (start + timedelta(days=6)).isoformat(),
        "label": _week_label(start),
        "period": _period_label(start, start + timedelta(days=6)),
        "in_progress": in_progress,
        "status": status,
        "value": metric.chart(result.value, settings) if result.value is not None else None,
        "display": metric.fmt(result.value, settings) if result.value is not None else (
            f"No {noun[1]} recorded" if status == "none_recorded" else "Not available"),
        "activity_count": len(acts),
        "included_count": len(result.rows) - len(excluded),
        "notes": notes,
        "segments": [
            {"key": key, "label": DISCIPLINE_LABELS[key], "value": metric.chart(result.segments.get(key, 0.0), settings),
             "display": metric.fmt(result.segments.get(key, 0.0), settings)}
            for key in SPORT_ACTIVITIES["triathlon"]
        ] if metric.kind == "stacked" else [],
        "rolling_mean": None,
        "rolling_mean_display": None,
    }
    mean = _rolling_mean(metric, start, results, current)
    if mean is not None:
        entry["rolling_mean"] = metric.chart(mean, settings)
        entry["rolling_mean_display"] = metric.fmt(mean, settings)
    return entry


def _recorded_total(result: WeekResult) -> float | None:
    """A week's recorded total for averaging: 0 when nothing was recorded, None
    when activities exist but none has this measurement (unknown, not zero)."""
    return 0.0 if not result.rows else result.value


def _rolling_mean(metric: Metric, start: date, results: dict, current: date) -> float | None:
    if metric.kind == "pace" or start >= current:
        return None  # only complete weeks; the week in progress would drag the mean down
    window = [start - timedelta(weeks=i) for i in range(ROLLING_WEEKS)]
    values = [_recorded_total(results[wk]) for wk in window if wk in results]
    if len(values) < ROLLING_WEEKS or any(v is None for v in values):
        return None
    return sum(values) / ROLLING_WEEKS


def _headline(metric, sport, weeks, results, first, current, in_range, settings, context, contexts) -> dict:
    noun = NOUNS[sport]
    if metric.kind == "pace":
        period = summarise(metric, in_range, settings, context)
        label = next((c["label"] for c in contexts if c["key"] == context), None)
        return {
            "label": f"Active pace, {label}" if label else "Active pace",
            "display": metric.fmt(period.value, settings) if period.value is not None else "Not available",
            "period": f"{_range_name(len(weeks))}: {_period_label(first, current + timedelta(days=6))}",
            "change": None,
            "current": None,
        }
    last, previous = current - timedelta(weeks=1), current - timedelta(weeks=2)
    last_entry = next(w for w in weeks if w["start"] == last.isoformat())
    last_value, previous_value = results[last].value, results[previous].value
    change = None
    if last_value is not None and previous_value is not None:
        delta = last_value - previous_value
        sign = "+" if delta > 0 else "−" if delta < 0 else "±"
        change = f"{sign}{metric.fmt(abs(delta), settings)} vs {_period_label(previous, previous + timedelta(days=6))}"
    elif last_value is not None and not results[previous].rows:
        change = f"No {noun[1]} recorded the week before"
    current_entry = weeks[-1]
    return {
        "label": f"{metric.label}, last complete week",
        "display": last_entry["display"],
        "period": last_entry["period"],
        "change": change,
        "current": {"label": "This week so far (in progress)", "display": current_entry["display"]},
    }


def _range_name(n: int) -> str:
    return {8: "8 weeks", 12: "12 weeks", 26: "6 months", 52: "1 year"}.get(n, f"{n} weeks")


def _observation(metric, sport, weeks, results, first, current, settings, contexts, context) -> str | None:
    """A factual sentence about the complete weeks in range. No judgement of good or bad."""
    noun = NOUNS[sport]
    complete = [first + timedelta(weeks=i) for i in range(len(weeks) - 1)]
    rows = [r for wk in complete for r in results[wk].rows]
    if not rows:
        return None
    n_weeks = len(complete)
    empty = sum(1 for wk in complete if not results[wk].rows)
    tail = f" {empty} of those weeks have no recorded {noun[1]}." if empty else ""

    if metric.kind == "pace":
        period_rows = [r for r in rows if r.included]
        if not period_rows:
            return None
        seconds = sum(r.activity.active_swim_seconds for r in period_rows)
        metres = sum(r.activity.pace_distance_m for r in period_rows)
        swum = sum(r.activity.distance_m or 0 for r in period_rows)
        label = next(c["label"] for c in contexts if c["key"] == context)
        pace = seconds / units.from_metres(metres, settings.swim_unit) * 100
        excluded = len(rows) - len(period_rows)
        other = f" {plural(excluded, noun)} in other conditions or without lap timing aren't included." if excluded else ""
        return (f"Across {plural(len(period_rows), noun)} in a {label} over the last {n_weeks} complete weeks, "
                f"active pace was {metric.fmt(pace, settings)}, from "
                f"{units.format_distance(metres, settings.swim_unit)} of {units.format_distance(swum, settings.swim_unit)} swum."
                f"{other}")

    if metric.kind == "stacked" and metric.key == "time":
        parts = []
        for key in SPORT_ACTIVITIES["triathlon"]:
            seconds = sum(results[wk].segments.get(key, 0.0) for wk in complete)
            parts.append(f"{DISCIPLINE_LABELS[key].lower()} {units.format_duration(seconds)}")
        return f"Over the last {n_weeks} complete weeks you recorded {', '.join(parts)}. Transitions aren't included.{tail}"

    included = [r for r in rows if r.included]
    if metric.kind in ("count", "stacked"):
        return f"Over the last {n_weeks} complete weeks you recorded {plural(len(rows), noun)}.{tail}"
    if not included:
        return None
    total = sum(r.contribution for r in included)
    return (f"Over the last {n_weeks} complete weeks you recorded {metric.fmt(total, settings)} "
            f"across {plural(len(included), noun)}.{tail}")


def _pace_contexts(in_range: list[Activity], requested: str | None, settings: Settings) -> tuple[list[dict], str | None]:
    totals: dict[str, dict] = {}
    for a in in_range:
        found = pool_context(a)
        if found is None or not a.active_swim_seconds or not a.pace_distance_m:
            continue
        entry = totals.setdefault(found[0], {"key": found[0], "label": found[1], "sessions": 0, "metres": 0.0})
        entry["sessions"] += 1
        entry["metres"] += a.pace_distance_m
    ordered = sorted(totals.values(), key=lambda c: -c["metres"])
    contexts = [{"key": c["key"], "label": c["label"], "sessions": c["sessions"]} for c in ordered]
    keys = [c["key"] for c in contexts]
    chosen = requested if requested in keys else (keys[0] if keys else None)
    return contexts, chosen


def _availability(sport: str, in_range: list[Activity], settings: Settings) -> list[dict]:
    noun = NOUNS[sport]
    out = []
    for m in METRICS[sport]:
        if m.kind in ("count",) or m.key == "sessions":
            available, reason = bool(in_range), None
        elif m.kind == "pace":
            available = any(_pace_ineligible(a) is None for a in in_range)
            reason = None if available else (
                "No swims in this period have per-length timing, so rest can't be separated from swimming. "
                "Pool swims imported from a watch usually include it; for a manual swim, enter the time spent swimming.")
        else:
            available = any(m.value(a) is not None for a in in_range)
            reason = None if available else f"None of the {noun[1]} in this period include this measurement."
        if not in_range:
            reason = f"No {noun[1]} recorded in this period."
        out.append({"key": m.key, "label": m.label, "available": available, "reason": reason})
    return out


def _filters(sport, include_indoor, kept, indoor_left_out, first, current, settings) -> dict:
    if sport not in ("cycling", "running"):
        return {}
    noun = NOUNS[sport]
    in_range = [a for a in kept if first <= week_of(local_date(a, settings), settings.week_start) <= current]
    indoor_count = len(indoor_left_out) if not include_indoor else sum(1 for a in in_range if a.environment == "indoor")
    return {
        "include_indoor": include_indoor,
        "indoor_count": indoor_count,
        "indoor_label": f"Include indoor {noun[1]} ({indoor_count})",
    }


def _discipline_summaries(in_range: list[Activity], settings: Settings) -> list[dict]:
    """Distance per discipline, each in its own unit. Never summed across sports."""
    out = []
    for key in SPORT_ACTIVITIES["triathlon"]:
        acts = [a for a in in_range if a.sport == key]
        known = [a.distance_m for a in acts if a.distance_m is not None]
        unit = settings.swim_unit if key == "swimming" else settings.distance_unit
        out.append({
            "key": key,
            "label": DISCIPLINE_LABELS[key],
            "display": units.format_distance(sum(known), unit) if known else "No distance recorded",
            "sessions": len(acts),
            "missing_distance": len(acts) - len(known),
        })
    return out


def build_week_detail(activities, sport, metric, week: date, today: date, settings, *, context=None, include_indoor=True) -> dict:
    """Evidence for one week: every activity, whether it counted, and why not."""
    kept, _ = _filter(activities, sport, include_indoor)
    acts = [a for a in kept if week_of(local_date(a, settings), settings.week_start) == week]
    result = summarise(metric, acts, settings, context)
    today_week = week_of(today, settings.week_start)
    rows = sorted(result.rows, key=lambda r: r.activity.started_at)
    return {
        "start": week.isoformat(),
        "end": (week + timedelta(days=6)).isoformat(),
        "period": _period_label(week, week + timedelta(days=6)),
        "in_progress": week >= today_week,
        "metric": {"key": metric.key, "label": metric.label, "definition": metric.definition},
        "display": metric.fmt(result.value, settings) if result.value is not None else (
            f"No {NOUNS[sport][1]} recorded" if not acts else "Not available"),
        "segments": [
            {"key": k, "label": DISCIPLINE_LABELS[k], "display": metric.fmt(result.segments.get(k, 0.0), settings)}
            for k in SPORT_ACTIVITIES["triathlon"]
        ] if metric.kind == "stacked" else [],
        "activities": [
            {
                "id": r.activity.id,
                "name": r.activity.name,
                "sport": r.activity.sport,
                "local_date": local_date(r.activity, settings).isoformat(),
                "included": r.included,
                "contribution": (metric.fmt(r.contribution, settings) if r.contribution is not None
                                 and metric.kind not in ("pace", "count") and metric.key != "sessions" else None),
                "reason": r.reason,
            }
            for r in rows
        ],
        "summaries": _discipline_summaries(acts, settings) if sport == "triathlon" else [],
    }

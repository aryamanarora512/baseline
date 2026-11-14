"""Am I moving toward my goals? One measure per goal, from recorded training only.

Pure functions. Each goal gets the measure that actually answers it, a plain verdict
with published thresholds, and the weeks behind it. There's no combined score, and a
goal without enough data says so rather than guessing.

Verdicts compare the last 4 weeks with the 4 before, except where noted:
- Longest session: improving above +5%, slipping below −5%, otherwise holding.
- Pace at the same heart rate: 3 s per km or mile either way counts as a change.
- Power at the same heart rate: 3 W either way.
- Estimated one-rep max (Epley, sets of 10 reps or fewer): 2% either way.
- Maintained sports: time per week at 80% or more of the 4 weeks before; a lift at
  97.5% or more of its best at the same reps in the 8 weeks before.
Heat, hills, sleep, and equipment move these numbers too.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from math import exp

from . import running, strength, units
from .cycling_trend import _covered as covered
from .exercises import Exercise
from .progress import week_of

CALCULATION_VERSION = "goals-1"
WEEKS_SHOWN = 12
PERIOD = timedelta(days=28)
SMOOTHING_WEEKS = 1.25
BRIDGE_WEEKS = 2
VERDICT_LABELS = {"improving": "Improving", "holding": "Holding", "slipping": "Slipping", "maintained": "Maintained",
                  "too_early": "Too early to say"}


@dataclass(frozen=True)
class Recorded:
    """What a goal needs from one recorded session."""
    local_date: date
    minutes: float | None = None
    distance_m: float | None = None


def _weeks(today: date, week_start: int) -> list[date]:
    current = week_of(today, week_start)
    return [current - timedelta(weeks=WEEKS_SHOWN - 1 - i) for i in range(WEEKS_SHOWN)]


def _pooled(data: dict[date, tuple[float, float]], weeks: list[date], format_value) -> list[dict]:
    """Each week's (weight, amount), its real value, and a curve from pooling
    neighbouring weeks with a Gaussian kernel. The curve never runs past the data."""
    points = []
    known = list(data)
    for week in weeks:
        entry = data.get(week)
        value = entry[1] / entry[0] if entry and entry[0] else None
        trend = None
        if known and covered(week, known, BRIDGE_WEEKS):
            weight = amount = 0.0
            for other, (w, a) in data.items():
                kernel = exp(-(((other - week).days / 7) ** 2) / (2 * SMOOTHING_WEEKS ** 2))
                weight += kernel * w
                amount += kernel * a
            trend = amount / weight if weight else None
        points.append({"week": week.isoformat(), "value": None if value is None else round(value, 2),
                       "trend": None if trend is None else round(trend, 2),
                       "display": None if value is None else format_value(value)})
    return points


def _result(title: str, value: str | None, caption: str, change: str | None, verdict: str, *, points=None,
            lower_is_better=False, definition: str, evidence: str | None = None) -> dict:
    return {"title": title, "value": value, "caption": caption, "change": change, "verdict": verdict,
            "verdict_label": VERDICT_LABELS[verdict], "lower_is_better": lower_is_better, "points": points or [],
            "definition": definition, "evidence": evidence}


def _span(sessions) -> str | None:
    if not sessions:
        return None
    first, last = min(s.local_date for s in sessions), max(s.local_date for s in sessions)
    return f"{len(sessions)} session{'s' if len(sessions) != 1 else ''}, {first:%b} {first.day}–{last:%b} {last.day}"


def pace_at_effort(runs: list[running.Run], *, today: date, week_start: int, unit: str) -> dict:
    """Are you faster at the same heart rate? Uses running.py's own band and comparison."""
    title = "Pace at the same heart rate"
    definition = ("Moving pace on your runs in your most common 10-bpm heart-rate band, combined by total time and distance. "
                  "Higher on the chart is faster.")
    start = today - timedelta(weeks=WEEKS_SHOWN)
    usable = [r for r in runs if r.avg_hr and r.distance_m and r.timer_s and start <= r.local_date <= today]
    comparison = running.build_explorer(runs, today=today, range_key="3m", unit=unit)["comparison"]
    if not usable or comparison is None:
        return _result(title, None, "Needs runs with heart rate", None, "too_early", lower_is_better=True, definition=definition)
    low = int(comparison["band"].split("–")[0])
    in_band = [r for r in usable if low <= r.avg_hr < low + running.BAND_BPM]
    data: dict[date, tuple[float, float]] = {}
    for run in in_band:
        week = week_of(run.local_date, week_start)
        old = data.get(week, (0.0, 0.0))
        data[week] = (old[0] + units.from_metres(run.distance_m, unit), old[1] + run.timer_s)
    points = _pooled(data, _weeks(today, week_start), lambda v: running.format_pace(v, unit))
    change_seconds = comparison.get("change_seconds")
    if change_seconds is None:
        verdict, change = "too_early", None
    else:
        verdict = "improving" if change_seconds <= -3 else "slipping" if change_seconds >= 3 else "holding"
        change = "Same pace" if verdict == "holding" else f"{'−' if change_seconds < 0 else '+'}{abs(round(change_seconds))} s"
    value = comparison.get("after") or running.format_pace(sum(r.timer_s for r in in_band) / units.from_metres(sum(r.distance_m for r in in_band), unit), unit)
    return _result(title, value, f"at {comparison['band']}", change, verdict, points=points, lower_is_better=True,
                   definition=definition, evidence=f"{len(in_band)} runs in the last {WEEKS_SHOWN} weeks")


def _longest(sessions: list[Recorded], *, today: date, week_start: int, title: str, measure, format_value, definition: str, delta) -> dict:
    usable = [s for s in sessions if measure(s)]
    recent = [measure(s) for s in usable if today - PERIOD < s.local_date <= today]
    before = [measure(s) for s in usable if today - 2 * PERIOD < s.local_date <= today - PERIOD]
    data: dict[date, tuple[float, float]] = {}
    for session in usable:
        week = week_of(session.local_date, week_start)
        data[week] = (1.0, max(data.get(week, (1.0, 0.0))[1], measure(session)))
    weeks = _weeks(today, week_start)
    points = _pooled({w: d for w, d in data.items() if w >= weeks[0]}, weeks, format_value)
    if not recent:
        return _result(title, None, "Nothing in the last 4 weeks", None, "too_early", points=points, definition=definition)
    best, previous = max(recent), max(before) if before else None
    if previous is None:
        verdict, change = "too_early", None
    else:
        ratio = best / previous
        verdict = "improving" if ratio > 1.05 else "slipping" if ratio < 0.95 else "holding"
        change = "Same" if verdict == "holding" else delta(best - previous)
    return _result(title, format_value(best), "in the last 4 weeks", change, verdict, points=points, definition=definition,
                   evidence=_span([s for s in usable if today - PERIOD < s.local_date <= today]))


def longest_run(runs: list[Recorded], *, today: date, week_start: int, unit: str) -> dict:
    def signed(metres: float) -> str:
        return f"{'+' if metres > 0 else '−'}{units.format_distance(abs(metres), unit)}"

    return _longest(runs, today=today, week_start=week_start, title="Longest run", measure=lambda r: r.distance_m,
                    format_value=lambda v: units.format_distance(v, unit), delta=signed,
                    definition="Your longest run each week by distance, compared over 4-week periods.")


def longest_ride(rides: list[Recorded], *, today: date, week_start: int) -> dict:
    def label(minutes: float) -> str:
        whole = round(minutes)
        return f"{whole // 60} h {whole % 60:02d}" if whole >= 60 else f"{whole} min"

    def signed(minutes: float) -> str:
        return f"{'+' if minutes > 0 else '−'}{abs(round(minutes))} min"

    return _longest(rides, today=today, week_start=week_start, title="Longest ride", measure=lambda r: r.minutes,
                    format_value=label, delta=signed,
                    definition="Your longest ride each week by moving time, so indoor rides count, compared over 4-week periods.")


def time_kept_up(sessions: list[Recorded], *, today: date, week_start: int, noun: str) -> dict:
    title = f"{noun} time per week"
    definition = (f"Average {noun.lower()} time per week over the last 4 weeks. It counts as maintained at 80% or more of "
                  "the 4 weeks before.")

    def label(minutes: float) -> str:
        whole = round(minutes)
        return f"{whole // 60} h {whole % 60:02d}" if whole >= 60 else f"{whole} min"

    usable = [s for s in sessions if s.minutes]
    recent = sum(s.minutes for s in usable if today - PERIOD < s.local_date <= today) / 4
    before = sum(s.minutes for s in usable if today - 2 * PERIOD < s.local_date <= today - PERIOD) / 4
    weeks = _weeks(today, week_start)
    totals: dict[date, tuple[float, float]] = {week: (1.0, 0.0) for week in weeks} if usable else {}
    for session in usable:
        week = week_of(session.local_date, week_start)
        if week in totals:
            totals[week] = (1.0, totals[week][1] + session.minutes)
    points = _pooled(totals, weeks, label)
    if not usable or (not recent and not before):
        return _result(title, None, "Nothing recorded lately", None, "too_early", points=points, definition=definition)
    if not before:
        return _result(title, label(recent), "a week, last 4 weeks", None, "too_early", points=points, definition=definition)
    verdict = "maintained" if recent >= 0.8 * before else "slipping"
    return _result(title, label(recent), "a week, last 4 weeks", None, verdict, points=points, definition=definition,
                   evidence=_span([s for s in usable if today - PERIOD < s.local_date <= today]))


def power_at_effort(trend: dict) -> dict:
    """Power at zone 2 heart rate when it can be worked out, otherwise weighted power."""
    series = {s["key"]: s for s in trend["series"]}
    chosen = series["zone2"] if series["zone2"]["available"] else series["weighted"]
    is_zone2 = chosen is series["zone2"]
    title = "Power at zone 2 heart rate" if is_zone2 else "Weighted power"
    definition = ("Average power while your heart rate was in zone 2, pooled across each week's rides. More power at the same "
                  "heart rate is what aerobic fitness looks like." if is_zone2 else
                  "Weighted power, pooled across each week's rides. Set a threshold heart rate to see power at the same effort.")
    points = [{"week": p["start"], "value": p["value"], "trend": p["trend"], "display": p["display"]}
              for p in chosen["points"][-WEEKS_SHOWN:]]
    if not chosen["available"]:
        return _result("Power", None, "Needs rides with a power meter", None, "too_early", points=points, definition=definition)
    watts = chosen["change_watts"]
    verdict = "too_early" if watts is None else "improving" if watts >= 3 else "slipping" if watts <= -3 else "holding"
    change = None if watts is None else "Same power" if verdict == "holding" else f"{'+' if watts > 0 else '−'}{abs(watts)} W"
    return _result(title, chosen["latest_display"], "latest week", change, verdict, points=points, definition=definition)


def _main_lift(lifts: dict[str, list[strength.ExerciseSession]], catalog: dict[str, Exercise], today: date) -> tuple[Exercise, list] | None:
    """The loaded lift logged most in the last 12 weeks, or the most-logged lift at all."""
    start = today - timedelta(weeks=WEEKS_SHOWN)
    counts = Counter({key: sum(s.local_date >= start for s in sessions) for key, sessions in lifts.items() if key in catalog})
    if not counts:
        return None
    order = list(catalog)
    loaded = [key for key in counts if not catalog[key].bodyweight and counts[key]]
    pool = loaded or [key for key in counts if counts[key]] or list(counts)
    key = min(pool, key=lambda k: (-counts[k], order.index(k)))
    return catalog[key], sorted(lifts[key], key=lambda s: s.started_at)


def lift_strength(lifts: dict[str, list[strength.ExerciseSession]], catalog: dict[str, Exercise], *, today: date, week_start: int, unit: str) -> dict:
    definition = ("Epley's formula, weight × (1 + reps ÷ 30), on your best set of 10 reps or fewer. It's an estimate, not a "
                  "lift you did. Bodyweight moves count reps instead.")
    main = _main_lift(lifts, catalog, today)
    if main is None:
        return _result("Strength", None, "Log a session to start this", None, "too_early", definition=definition)
    exercise, sessions = main
    name = exercise.name.split(" (")[0]
    if exercise.bodyweight:
        return _bodyweight_result(exercise, sessions, today=today, week_start=week_start)

    def best(session) -> float | None:
        estimates = [strength.estimated_one_rep_max(s.weight_kg, s.reps) for s in session.sets]
        return max((e for e in estimates if e), default=None)

    def label(kg: float) -> str:
        return strength.format_weight(kg, unit)

    data: dict[date, tuple[float, float]] = {}
    for session in sessions:
        value = best(session)
        if value:
            week = week_of(session.local_date, week_start)
            data[week] = (1.0, max(data.get(week, (1.0, 0.0))[1], value))
    weeks = _weeks(today, week_start)
    points = _pooled({w: d for w, d in data.items() if w >= weeks[0]}, weeks, label)
    recent = [best(s) for s in sessions if today - PERIOD < s.local_date <= today and best(s)]
    before = [best(s) for s in sessions if today - 2 * PERIOD < s.local_date <= today - PERIOD and best(s)]
    title = f"{name} · estimated 1RM"
    if not recent:
        return _result(title, None, "No recent sets to estimate from", None, "too_early", points=points, definition=definition)
    current = max(recent)
    if not before:
        return _result(title, label(current), "in the last 4 weeks", None, "too_early", points=points, definition=definition)
    ratio = current / max(before)
    verdict = "improving" if ratio >= 1.02 else "slipping" if ratio <= 0.98 else "holding"
    difference = strength.from_kg(current - max(before), unit)
    change = "Same" if verdict == "holding" else f"{'+' if difference > 0 else '−'}{abs(round(difference))} {unit}"
    return _result(title, label(current), "in the last 4 weeks", change, verdict, points=points, definition=definition,
                   evidence=f"{len(recent)} sessions in the last 4 weeks")


def _bodyweight_result(exercise: Exercise, sessions: list, *, today: date, week_start: int) -> dict:
    name = exercise.name.split(" (")[0]
    title = f"{name} · most reps"

    def reps(session) -> int:
        return max((s.reps for s in session.sets if s.weight_kg == 0), default=0)

    data: dict[date, tuple[float, float]] = {}
    for session in sessions:
        if reps(session):
            week = week_of(session.local_date, week_start)
            data[week] = (1.0, max(data.get(week, (1.0, 0.0))[1], reps(session)))
    weeks = _weeks(today, week_start)
    points = _pooled({w: d for w, d in data.items() if w >= weeks[0]}, weeks, lambda v: f"{round(v)} reps")
    recent = [reps(s) for s in sessions if today - PERIOD < s.local_date <= today and reps(s)]
    before = [reps(s) for s in sessions if today - 2 * PERIOD < s.local_date <= today - PERIOD and reps(s)]
    definition = "Most repetitions in one set at body weight."
    if not recent:
        return _result(title, None, "No recent sets", None, "too_early", points=points, definition=definition)
    if not before:
        return _result(title, f"{max(recent)} reps", "in the last 4 weeks", None, "too_early", points=points, definition=definition)
    difference = max(recent) - max(before)
    verdict = "improving" if difference > 0 else "slipping" if difference < 0 else "holding"
    return _result(title, f"{max(recent)} reps", "in the last 4 weeks", "Same" if not difference else f"{difference:+d}".replace("-", "−"),
                   verdict, points=points, definition=definition)


def lift_maintained(lifts: dict[str, list[strength.ExerciseSession]], catalog: dict[str, Exercise], *, today: date, unit: str) -> dict:
    """The same reps at about the same weight. Recorded lifts only, nothing estimated."""
    definition = ("The heaviest weight in your latest session at your usual reps, against your best at those reps in the 8 "
                  "weeks before. It counts as maintained at 97.5% or more.")
    main = _main_lift(lifts, catalog, today)
    if main is None:
        return _result("Strength", None, "Log a session to start this", None, "too_early", definition=definition)
    exercise, sessions = main
    name = exercise.name.split(" (")[0]
    recent = [s for s in sessions if s.local_date > today - timedelta(days=56)]
    if not recent:
        return _result(name, None, "No sets in the last 8 weeks", None, "too_early", definition=definition)
    if exercise.bodyweight:
        latest = recent[-1]
        reps = max(s.reps for s in latest.sets)
        before = [s.reps for session in recent[:-1] for s in session.sets]
        verdict = "too_early" if not before else "maintained" if reps >= max(before) * 0.9 else "slipping"
        return _result(name, f"{reps} reps", "latest session", None, verdict, definition=definition)
    tops = [max(s.sets, key=lambda x: (x.weight_kg, x.reps)).reps for s in recent]
    usual = Counter(tops).most_common(1)[0][0]
    title = f"{name} · {usual} reps"

    def best_at(session) -> float | None:
        return max((s.weight_kg for s in session.sets if s.reps >= usual and s.weight_kg > 0), default=None)

    latest = next((s for s in reversed(recent) if best_at(s)), None)
    if latest is None:
        return _result(title, None, "No recent sets at those reps", None, "too_early", definition=definition)
    earlier = [best_at(s) for s in recent if s is not latest and best_at(s)]
    current = best_at(latest)
    value = strength.format_weight(current, unit)
    if not earlier:
        return _result(title, value, "latest matching best", None, "too_early", definition=definition)
    verdict = "maintained" if current >= 0.975 * max(earlier) else "slipping"
    return _result(title, value, "latest matching best", None, verdict, definition=definition,
                   evidence=f"{len(recent)} sessions in the last 8 weeks")


def insight(goal: dict) -> str:
    """One short sentence about a goal, from its own measure and verdict. Nothing else."""
    title = goal["title"].replace(" · ", " ")
    value, change, verdict = goal["value"], goal["change"], goal["verdict"]
    if value is None:
        return f"Nothing recorded yet for {goal['goal_label'].lower()}. Your next sessions start this chart."
    if verdict in ("improving", "slipping"):
        return f"{title} is {verdict}: {value}" + (f", {change}." if change else ".")
    if verdict == "holding":
        return f"{title} is holding at {value}."
    if verdict == "maintained":
        return f"{title} is maintained at {value}."
    return f"{title} is {value} so far. It's too early to call a trend."

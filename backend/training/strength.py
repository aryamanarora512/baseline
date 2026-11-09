"""Weightlifting progress, one exercise at a time.

Pure functions: logged sets and the athlete's settings go in, plain dicts come
out. The app displays these results; it never recomputes them.

Conventions (also in docs/METRICS.md):
- Weights are stored in kilograms and shown in the athlete's weight unit.
- A session's value for a metric comes only from that session's sets of that
  exercise. Exercises are never combined.
- Estimated one-rep max uses only sets of 10 or fewer reps. A session whose
  sets were all longer has no estimate, and says why; it never counts as 0.
- Bodyweight exercises have no estimated max: it would need body weight, which
  stays on the athlete's phone (decision 026).
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Callable

from .exercises import EXERCISES, LIBRARY_VERSION, Exercise

CALCULATION_VERSION = "strength-1"
KG_PER_LB = 0.45359237
E1RM_MAX_REPS = 10
RANGES = {"1m": 31, "3m": 92, "6m": 183, "1y": 366, "all": None}  # days, ending today
RANGE_LABELS = {"1m": "last month", "3m": "last 3 months", "6m": "last 6 months", "1y": "last year", "all": "all time"}
DEFAULT_RANGE = "3m"
SPARKLINE_SESSIONS = 12


# Units ---------------------------------------------------------------------

def to_kg(value: float, unit: str) -> float:
    return value * KG_PER_LB if unit == "lb" else value


def from_kg(kg: float, unit: str) -> float:
    return kg / KG_PER_LB if unit == "lb" else kg


def _number(value: float) -> str:
    """One decimal at most, without a trailing .0: 135, 132.5, 61.2."""
    rounded = round(value, 1)
    return f"{rounded:,.0f}" if rounded == int(rounded) else f"{rounded:,.1f}"


def format_weight(kg: float, unit: str) -> str:
    return f"{_number(from_kg(kg, unit))} {unit}"


# Sets and sessions ---------------------------------------------------------

@dataclass(frozen=True)
class LoggedSet:
    weight_kg: float
    reps: int


@dataclass(frozen=True)
class ExerciseSession:
    """One session's sets of one exercise."""

    activity_id: int
    started_at: datetime
    local_date: date
    name: str
    sets: tuple[LoggedSet, ...]


def estimated_one_rep_max(weight_kg: float, reps: int) -> float | None:
    """Epley's formula, weight × (1 + reps ÷ 30). A single is the weight itself.

    Estimates drift as reps rise, so sets above 10 reps give no estimate.
    """
    if reps < 1 or reps > E1RM_MAX_REPS or weight_kg <= 0:
        return None
    return weight_kg if reps == 1 else weight_kg * (1 + reps / 30)


def set_label(logged: LoggedSet, exercise: Exercise, unit: str) -> str:
    if exercise.bodyweight:
        load = "Body weight" if logged.weight_kg == 0 else f"+{format_weight(logged.weight_kg, unit)}"
    else:
        load = format_weight(logged.weight_kg, unit)
    return f"{load} × {logged.reps}"


# Metrics -------------------------------------------------------------------

@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    kind: str  # weight, volume, or reps
    definition: str
    value: Callable[[tuple[LoggedSet, ...]], float | None]  # kilograms, kilogram-reps, or reps
    missing_reason: str  # why one session has no value


def _best_estimate(sets):
    estimates = [e for s in sets if (e := estimated_one_rep_max(s.weight_kg, s.reps)) is not None]
    return max(estimates) if estimates else None


def _heaviest(sets):
    loaded = [s.weight_kg for s in sets if s.weight_kg > 0]
    return max(loaded) if loaded else None


def _volume(sets):
    return sum(s.weight_kg * s.reps for s in sets)


def _most_bodyweight_reps(sets):
    unloaded = [s.reps for s in sets if s.weight_kg == 0]
    return max(unloaded) if unloaded else None


def _total_reps(sets):
    return sum(s.reps for s in sets)


E1RM = Metric(
    "e1rm", "Estimated 1RM", "weight",
    f"The heaviest single you could probably lift, estimated from each set of {E1RM_MAX_REPS} or fewer reps with "
    "Epley's formula: weight × (1 + reps ÷ 30). Each session shows its best set's estimate. It's an estimate, "
    "not a tested max.",
    _best_estimate, f"Every set had more than {E1RM_MAX_REPS} reps, too many for a reliable estimate.",
)
HEAVIEST = Metric(
    "heaviest", "Heaviest weight", "weight",
    "The heaviest weight in any set of the session, regardless of reps.",
    _heaviest, "No set had a weight.",
)
VOLUME = Metric(
    "volume", "Volume", "volume",
    "Weight × reps, added up over every set of the session. It rises with more sets as well as heavier ones.",
    _volume, "",
)
MOST_REPS = Metric(
    "most_reps", "Most reps", "reps",
    "The most repetitions in one set at body weight alone. Sets with added weight are left out, because "
    "reps with a vest or belt aren't comparable; they're under Heaviest added weight.",
    _most_bodyweight_reps, "Every set had added weight, so there's no body-weight-only set to compare.",
)
TOTAL_REPS = Metric(
    "total_reps", "Total reps", "reps",
    "Repetitions added up over every set of the session.",
    _total_reps, "",
)
HEAVIEST_ADDED = Metric(
    "heaviest", "Heaviest added weight", "weight",
    "The most weight added to your body in any set of the session, such as a belt or vest.",
    _heaviest, "No added weight in this session.",
)


def metrics_for(exercise: Exercise) -> list[Metric]:
    """The first metric is the default."""
    return [MOST_REPS, TOTAL_REPS, HEAVIEST_ADDED] if exercise.bodyweight else [E1RM, HEAVIEST, VOLUME]


def metric_for(exercise: Exercise, key: str | None) -> Metric | None:
    options = metrics_for(exercise)
    if not key:
        return options[0]
    return next((m for m in options if m.key == key), None)


def _in_display_units(metric: Metric, value: float, unit: str) -> float:
    return value if metric.kind == "reps" else from_kg(value, unit)


def format_value(metric: Metric, value: float, unit: str) -> str:
    if metric.kind == "reps":
        return f"{value:,.0f} reps" if value != 1 else "1 rep"
    if metric.kind == "volume":
        return f"{from_kg(value, unit):,.0f} {unit}"
    return format_weight(value, unit)


def _change(metric: Metric, first: float, latest: float, unit: str, since: date) -> str:
    difference = _in_display_units(metric, latest, unit) - _in_display_units(metric, first, unit)
    when = _short_date(since)
    if round(difference, 1) == 0:
        return f"Same as on {when}"
    amount = (f"{abs(difference):,.0f} reps" if metric.kind == "reps"
              else f"{_number(abs(difference))} {unit}")
    return f"{'Up' if difference > 0 else 'Down'} {amount} from {when}"


def _short_date(day: date) -> str:
    return f"{day:%b} {day.day}"


# Series --------------------------------------------------------------------

def _range_start(range_key: str, today: date) -> date | None:
    days = RANGES[range_key]
    return None if days is None else today - timedelta(days=days - 1)


def _point(metric: Metric, session: ExerciseSession, exercise: Exercise, unit: str) -> dict:
    value = metric.value(session.sets)
    return {
        "activity_id": session.activity_id,
        "date": session.local_date.isoformat(),
        "label": _short_date(session.local_date),
        "name": session.name,
        "value": None if value is None else round(_in_display_units(metric, value, unit), 2),
        "display": None if value is None else format_value(metric, value, unit),
        "missing_reason": None if value is not None else metric.missing_reason,
        "sets": [set_label(s, exercise, unit) for s in session.sets],
    }


def build_exercise_progress(
    exercise: Exercise, sessions: list[ExerciseSession], metric: Metric, range_key: str, today: date, unit: str,
) -> dict:
    """Every session of one exercise in the range, the chosen metric per session,
    and a headline that compares only sessions that have a value."""
    start = _range_start(range_key, today)
    ordered = sorted(sessions, key=lambda s: s.started_at)
    in_range = [s for s in ordered if start is None or s.local_date >= start]
    points = [_point(metric, s, exercise, unit) for s in in_range]
    valued = [(s, p) for s, p in zip(in_range, points) if p["value"] is not None]

    headline = None
    if valued:
        latest_session, latest = valued[-1]
        first_session, _ = valued[0]
        best_session, best = max(valued, key=lambda pair: pair[1]["value"])
        headline = {
            "label": metric.label,
            "display": latest["display"],
            "date": latest["label"],
            "change": (_change(metric, metric.value(first_session.sets), metric.value(latest_session.sets), unit,
                               first_session.local_date) if len(valued) > 1 else None),
            "best": _best_line(best_session is latest_session, best, range_key) if len(valued) > 1 else None,
        }

    disclosures = []
    if missing := len(points) - len(valued):
        disclosures.append(f"{missing} session{'s' if missing != 1 else ''} in this range "
                           f"{'have' if missing != 1 else 'has'} no value: {metric.missing_reason}")
    if exercise.equipment == "dumbbell" and metric.kind != "reps":
        disclosures.append("Weights are per dumbbell.")

    return {
        "exercise": exercise_info(exercise),
        "metric": {"key": metric.key, "label": metric.label, "kind": metric.kind, "definition": metric.definition,
                   "unit": "reps" if metric.kind == "reps" else unit},
        "metrics": [_availability(m, in_range) for m in metrics_for(exercise)],
        "range": range_key,
        "range_label": RANGE_LABELS[range_key],
        "ranges": [{"key": key, "label": label} for key, label in RANGE_LABELS.items()],
        "has_sessions": bool(ordered),
        "headline": headline,
        "points": points,
        "history": list(reversed(points)),
        "rep_records": rep_records(exercise, ordered, unit),
        "records": record_timeline(exercise, ordered, unit),
        "disclosures": disclosures,
        "calculation_version": CALCULATION_VERSION,
        "library_version": LIBRARY_VERSION,
    }


# Rep records -------------------------------------------------------------

REP_TARGETS = (1, 3, 5, 8, 10)
TIMELINE_LENGTH = 12


def rep_records(exercise: Exercise, sessions: list[ExerciseSession], unit: str) -> list[dict] | None:
    """The heaviest weight actually lifted for at least N reps, for each N in
    REP_TARGETS. Recorded lifts only: nothing here is estimated. None for
    bodyweight exercises, whose records are rep counts (see record_timeline)."""
    if exercise.bodyweight:
        return None
    out = []
    for target in REP_TARGETS:
        best: tuple[float, ExerciseSession, LoggedSet] | None = None
        for session in sorted(sessions, key=lambda s: s.started_at):
            for logged in session.sets:
                if logged.reps >= target and logged.weight_kg > 0 and (best is None or logged.weight_kg > best[0]):
                    best = (logged.weight_kg, session, logged)
        out.append({
            "reps": target,
            "label": f"{target} rep{'s' if target != 1 else ''}",
            "weight": format_weight(best[0], unit) if best else None,
            "date": _short_date(best[1].local_date) if best else None,
            "activity_id": best[1].activity_id if best else None,
            "set": set_label(best[2], exercise, unit) if best else None,
        })
    return out


def record_timeline(exercise: Exercise, sessions: list[ExerciseSession], unit: str) -> list[dict]:
    """Every session that set a record, newest first: a heavier weight for one of
    the rep targets, or (bodyweight exercises) more reps at body weight alone."""
    events = []
    best: dict[int, float] = {}
    most_reps = 0
    for session in sorted(sessions, key=lambda s: s.started_at):
        if exercise.bodyweight:
            reps = max((s.reps for s in session.sets if s.weight_kg == 0), default=0)
            if reps > most_reps:
                events.append(_event(session, exercise, f"{reps} reps at body weight",
                                     f"was {most_reps}" if most_reps else "first record"))
                most_reps = reps
            continue
        improved = []
        for target in REP_TARGETS:
            heaviest = max((s.weight_kg for s in session.sets if s.reps >= target and s.weight_kg > 0), default=None)
            if heaviest is not None and heaviest > best.get(target, 0):
                improved.append((target, heaviest, best.get(target)))
                best[target] = heaviest
        if improved:
            # One event per session, naming the highest rep count that improved.
            target, weight, previous = max(improved, key=lambda item: item[0])
            others = len(improved) - 1
            detail = f"was {format_weight(previous, unit)}" if previous else "first record"
            if others:
                detail += f"; {others} more rep record{'s' if others > 1 else ''} that day"
            events.append(_event(session, exercise, f"{format_weight(weight, unit)} for {target} rep{'s' if target > 1 else ''}", detail))
    return list(reversed(events))[:TIMELINE_LENGTH]


def _event(session: ExerciseSession, exercise: Exercise, record: str, detail: str) -> dict:
    return {"date": session.local_date.isoformat(), "label": _short_date(session.local_date),
            "activity_id": session.activity_id, "exercise": exercise.name, "exercise_key": exercise.key,
            "record": record, "detail": detail}


# Next session's target -----------------------------------------------------
#
# Double progression: each session, one more rep at the same weight. At the top
# of the rep range, add weight and drop back to the reps that give about the same
# estimated max, so 190 × 7 → 190 × 8 → 200 × 6. A target always comes from what
# was actually lifted, so a missed target is simply tried again.

REP_RANGE = (6, 8)
BODYWEIGHT_TOP_REPS = 12  # at body weight, add reps up to here, then add load
LOWER_BODY_LIFTS = {"squat", "romanian_deadlift"}
HOLD_AFTER_DAYS = 14  # after this long away, repeat the last numbers
EASE_BACK_AFTER_DAYS = 28  # after this long, start about 10% lighter
EASE_BACK = 0.9
TARGET_WINDOW = timedelta(weeks=8)
EQUIPMENT_ORDER = {"barbell": 0, "dumbbell": 1, "bodyweight": 2}


def _load_step(exercise: Exercise, unit: str) -> float:
    if exercise.key in LOWER_BODY_LIFTS:
        return 10 if unit == "lb" else 5
    return 5 if unit == "lb" else 2.5


def _on_grid(weight: float, unit: str) -> float:
    """The nearest weight the dial can show: 2.5 lb or 0.5 kg steps."""
    grid = 2.5 if unit == "lb" else 0.5
    return round(weight / grid) * grid


def next_target(exercise: Exercise, session: ExerciseSession, today: date, unit: str,
                rep_range: tuple[int, int] = REP_RANGE) -> dict:
    """What to lift next time, from the top set of the last session of this exercise, in
    the session's rep range."""
    top = max(session.sets, key=lambda s: (s.weight_kg, s.reps))
    weight = _on_grid(from_kg(top.weight_kg, unit), unit)
    reps = top.reps
    away = (today - session.local_date).days
    low, high = rep_range

    if away > EASE_BACK_AFTER_DAYS:
        if weight == 0:
            reps = max(1, reps - 2)
        else:
            weight = _on_grid(weight * EASE_BACK, unit)
    elif away > HOLD_AFTER_DAYS:
        pass
    elif weight == 0:
        if reps >= BODYWEIGHT_TOP_REPS:
            weight, reps = _load_step(exercise, unit), low
        else:
            reps += 1
    elif reps < high:
        reps += 1
    else:
        heavier = weight + _load_step(exercise, unit)
        same_max = weight * (1 + reps / 30)
        reps = max(low, min(high, int(30 * (same_max / heavier - 1))))
        weight = heavier

    name = exercise.name.split(" (")[0]
    if exercise.bodyweight:
        display = f"{name} × {reps}" if weight == 0 else f"{name} +{_number(weight)} × {reps}"
    else:
        display = f"{name} {_number(weight)} × {reps}"
    return {"exercise": exercise.key, "name": name, "weight": weight, "reps": reps, "unit": unit, "display": display,
            "based_on": f"{set_label(top, exercise, unit)} on {_short_date(session.local_date)}"}


def next_lift_target(sessions_by_exercise: dict[str, list[ExerciseSession]], today: date, unit: str) -> dict | None:
    """The target for the lift most due. Among exercises from the last 8 weeks
    (those done at least twice, if any), the longest since it was trained; ties go
    to barbell lifts, then the one done most often. Alternating sessions therefore
    rotate by themselves."""
    start = today - TARGET_WINDOW
    known = {key: sessions for key, sessions in sessions_by_exercise.items() if key in EXERCISES and sessions}
    if not known:
        return None
    recent = {key: [s for s in sessions if s.local_date >= start] for key, sessions in known.items()}
    regular = {key: sessions for key, sessions in recent.items() if len(sessions) >= 2}
    pool = regular or {key: sessions for key, sessions in recent.items() if sessions}
    order = list(EXERCISES)
    if not pool:  # nothing lately: the last thing they did
        key = max(known, key=lambda k: max(s.started_at for s in known[k]))
        return next_target(EXERCISES[key], max(known[key], key=lambda s: s.started_at), today, unit)
    key = min(pool, key=lambda k: (max(s.local_date for s in pool[k]), EQUIPMENT_ORDER[EXERCISES[k].equipment],
                                   -len(pool[k]), order.index(k)))
    return next_target(EXERCISES[key], max(pool[key], key=lambda s: s.started_at), today, unit)


def _best_line(latest_is_best: bool, best: dict, range_key: str) -> str:
    if latest_is_best:
        return f"Your best in the {RANGE_LABELS[range_key]}."
    return f"Best in the {RANGE_LABELS[range_key]}: {best['display']} on {best['label']}"


def _availability(metric: Metric, sessions: list[ExerciseSession]) -> dict:
    available = any(metric.value(s.sets) is not None for s in sessions)
    return {"key": metric.key, "label": metric.label, "available": available,
            "reason": None if available or not sessions else metric.missing_reason}


def build_overview(sessions_by_exercise: dict[str, list[ExerciseSession]], unit: str) -> dict:
    """Every exercise the athlete has logged, most recently trained first, with
    its default metric's latest value and a sparkline of recent sessions."""
    rows = []
    for key, sessions in sessions_by_exercise.items():
        exercise = EXERCISES.get(key)
        if exercise is None or not sessions:
            continue
        metric = metrics_for(exercise)[0]
        ordered = sorted(sessions, key=lambda s: s.started_at)
        points = [_point(metric, s, exercise, unit) for s in ordered]
        valued = [p for p in points if p["value"] is not None]
        last = ordered[-1]
        rows.append({
            "exercise": exercise_info(exercise),
            "metric": {"key": metric.key, "label": metric.label},
            "latest": valued[-1]["display"] if valued else None,
            "latest_date": valued[-1]["label"] if valued else None,
            "last_session": _short_date(last.local_date),
            "last_sets": points[-1]["sets"],
            "sessions": len(ordered),
            "sparkline": [p["value"] for p in valued[-SPARKLINE_SESSIONS:]],
            "_sort": last.started_at,
        })
    rows.sort(key=lambda row: row.pop("_sort"), reverse=True)
    recent = sorted(
        (event for key, sessions in sessions_by_exercise.items() if key in EXERCISES
         for event in record_timeline(EXERCISES[key], sessions, unit)),
        key=lambda event: event["date"], reverse=True,
    )[:8]
    return {"exercises": rows, "recent_records": recent, "weight_unit": unit, "calculation_version": CALCULATION_VERSION}


def exercise_info(exercise: Exercise) -> dict:
    return {
        "key": exercise.key,
        "name": exercise.name,
        "primary": list(exercise.primary),
        "secondary": list(exercise.secondary),
        "equipment": exercise.equipment,
        "bodyweight": exercise.bodyweight,
        "how_to_log": exercise.how_to_log,
    }

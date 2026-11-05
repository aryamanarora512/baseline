"""Two short sentences per sport: how it's going, and what the next session
should be. Written by rules from facts Baseline has already calculated, so
every number can be traced; a language model can later reword the same facts.

Pure functions. "Recent" is the last 4 weeks (28 days), compared with the 4
weeks before. Sentences stay short (about 15 words) by design.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from . import thresholds

CALCULATION_VERSION = "overview-1"
PERIOD = timedelta(days=28)


@dataclass(frozen=True)
class Session:
    """What the overview needs from one recorded session."""
    local_date: date
    sport: str
    minutes: float | None = None
    distance_m: float | None = None
    avg_power: float | None = None
    power_seconds: float | None = None
    intensity_rank: int | None = None  # 1 recovery … 5 VO2max (effort.INTENSITY_RANK)
    active_swim_s: float | None = None
    pace_distance_m: float | None = None
    pool: str | None = None


@dataclass(frozen=True)
class NextUp:
    when: str  # "Tomorrow", "Thursday", "Today evening"
    title: str  # "Intervals ride"
    focus: str


@dataclass
class Context:
    today: date
    sessions: list[Session]
    distance_unit: str = "km"
    swim_unit: str = "yd"
    weight_unit: str = "lb"
    next_session: dict[str, NextUp] = field(default_factory=dict)  # by sport
    ride_suggestion: tuple[str, str, bool] | None = None  # (workout name, short reason, is it hard) from the engine
    ftp_set: bool = False
    ftp: int | None = None
    threshold_hr: int | None = None
    lift_target: dict | None = None  # strength.next_lift_target
    records: list[dict] = field(default_factory=list)  # strength.record_timeline events, newest first
    pace_comparison: dict | None = None  # running.build_explorer()["comparison"]


def _periods(ctx: Context, sport: str) -> tuple[list[Session], list[Session]]:
    mine = [s for s in ctx.sessions if s.sport == sport and s.local_date <= ctx.today]
    recent = [s for s in mine if s.local_date > ctx.today - PERIOD]
    before = [s for s in mine if ctx.today - 2 * PERIOD < s.local_date <= ctx.today - PERIOD]
    return recent, before


def _hours(sessions: list[Session]) -> float:
    return sum(s.minutes or 0 for s in sessions) / 60


def _change(now: float, then: float) -> float | None:
    return None if not then else (now - then) / then * 100


def _hours_sentence(recent: list[Session], before: list[Session], verb: str) -> str:
    now, then = _hours(recent), _hours(before)
    if not before:
        return f"You {verb} {now:.0f} h in the last 4 weeks."
    diff = now - then
    if abs(diff) < 0.5:
        return f"You {verb} {now:.0f} h in the last 4 weeks, the same as the 4 before."
    return f"You {verb} {now:.0f} h in the last 4 weeks, {abs(diff):.0f} h {'more' if diff > 0 else 'less'} than the 4 before."


def _next_label(ctx: Context, sport: str, noun: str) -> str:
    up = ctx.next_session.get(sport)
    if not up:
        return f"Next {noun}"
    when = up.when if up.when.split()[0] not in ("Today", "Tomorrow") else up.when[0].lower() + up.when[1:]
    return f"Next {noun} ({when})"


QUALITY = {"intervals", "tempo"}
EASY = {"easy", "endurance", "technique"}


def _planned(ctx: Context, sport: str) -> str | None:
    up = ctx.next_session.get(sport)
    return up.focus if up else None


# Cycling --------------------------------------------------------------------

def _average_power(sessions: list[Session]) -> float | None:
    timed = [s for s in sessions if s.avg_power and s.power_seconds]
    if not timed:
        return None
    return sum(s.avg_power * s.power_seconds for s in timed) / sum(s.power_seconds for s in timed)


def cycling(ctx: Context) -> list[str]:
    recent, before = _periods(ctx, "cycling")
    if not recent and not before:
        return ["No rides yet.", "Import a ride or log one to get an overview here."]
    now, then = _average_power(recent), _average_power(before)
    if now and then:
        change = _change(now, then)
        trend = "about the same as" if abs(change) < 2 else f"{'up' if change > 0 else 'down'} {abs(change):.0f}% on"
        first = f"Your rides averaged {now:.0f} W over the last 4 weeks, {trend} the 4 before."
    elif now:
        first = f"Your rides averaged {now:.0f} W over the last 4 weeks."
    else:
        first = _hours_sentence(recent, before, "rode")

    return [first, f"{_next_label(ctx, 'cycling', 'ride')}: {cycling_advice(ctx)}."]


def cycling_advice(ctx: Context) -> str:
    """The planned ride, kept or adjusted by the next-workout engine."""
    plan = _planned(ctx, "cycling")
    if not ctx.ride_suggestion:
        if plan:
            return f"{plan} ride as planned" if ctx.ftp_set else f"{plan} ride as planned; set your FTP for targets"
        return "set your FTP to get a suggested workout" if not ctx.ftp_set else "an endurance ride"
    name, reason, hard = ctx.ride_suggestion
    if plan in QUALITY:
        return f"{name}, {reason}" if hard else f"swap the intervals for {name.lower()}, {reason}"
    if plan == "long":
        return "long and steady in zone 2, as planned" if hard or "recover" not in reason else f"shorten it to {name.lower()}, {reason}"
    if plan in EASY:
        return f"{plan} as planned, in zone 2" if hard or "recover" not in reason else f"{name.lower()}, {reason}"
    return f"{name}, {reason}"


# Running --------------------------------------------------------------------

def running(ctx: Context) -> list[str]:
    recent, before = _periods(ctx, "running")
    if not recent and not before:
        return ["No runs yet.", "Import a run or log one to get an overview here."]
    comparison = ctx.pace_comparison or {}
    change = comparison.get("change_seconds")
    if change is not None and abs(change) >= 3:
        first = (f"At {comparison['band']} you run {comparison['after']}, "
                 f"{abs(round(change))} s {'faster' if change < 0 else 'slower'} than earlier.")
    else:
        km = sum(s.distance_m or 0 for s in recent) / (1609.344 if ctx.distance_unit == "mi" else 1000)
        first = f"You ran {km:.0f} {ctx.distance_unit} in the last 4 weeks." if km else _hours_sentence(recent, before, "ran")

    return [first, f"{_next_label(ctx, 'running', 'run')}: {running_advice(ctx)}."]


def running_advice(ctx: Context) -> str:
    """The planned run, kept or adjusted by how recent runs went."""
    recent, _ = _periods(ctx, "running")
    last10 = [s for s in recent if (ctx.today - s.local_date).days < 10]
    latest = max(recent, key=lambda s: s.local_date, default=None)
    hard_yesterday = bool(latest and (ctx.today - latest.local_date).days <= 1 and (latest.intensity_rank or 0) >= 3)
    no_quality = not any((s.intensity_rank or 0) >= 3 for s in last10)
    plan = _planned(ctx, "running")
    if plan in QUALITY:
        return "swap it for an easy run; your last run was hard" if hard_yesterday else f"{plan} as planned, controlled"
    if plan == "long":
        return "long and easy, as planned"
    if plan in EASY:
        return "easy as planned, with a few strides at the end" if no_quality and not hard_yesterday else "easy, in zone 2"
    if hard_yesterday:
        return "keep it easy, in zone 2"
    if not any((s.minutes or 0) >= 75 for s in last10):
        return "a long, easy run"
    return "add a tempo block or some strides" if no_quality else "an easy aerobic run"


# Swimming -------------------------------------------------------------------

def _swim_pace(sessions: list[Session], pool: str, unit: str) -> float | None:
    timed = [s for s in sessions if s.pool == pool and s.active_swim_s and s.pace_distance_m]
    if not timed:
        return None
    distance = sum(s.pace_distance_m for s in timed) / (0.9144 if unit == "yd" else 1.0)
    return sum(s.active_swim_s for s in timed) / distance * 100


def _pace_text(seconds: float, unit: str) -> str:
    total = round(seconds)
    return f"{total // 60}:{total % 60:02d} /100 {unit}"


def swimming(ctx: Context) -> list[str]:
    recent, before = _periods(ctx, "swimming")
    if not recent and not before:
        return ["No swims yet.", "Import a swim or log one to get an overview here."]
    pools = [s.pool for s in recent if s.pool]
    pool = max(set(pools), key=pools.count) if pools else None
    now = _swim_pace(recent, pool, ctx.swim_unit) if pool else None
    then = _swim_pace(before, pool, ctx.swim_unit) if pool else None
    if now and then and abs(now - then) >= 1:
        first = (f"Your swim pace is {_pace_text(now, ctx.swim_unit)}, "
                 f"{abs(now - then):.0f} s {'faster' if now < then else 'slower'} than the 4 weeks before.")
    elif now:
        first = f"Your swim pace is {_pace_text(now, ctx.swim_unit)} over the last 4 weeks."
    else:
        first = _hours_sentence(recent, before, "swam")
    return [first, f"{_next_label(ctx, 'swimming', 'swim')}: {swimming_advice(ctx)}."]


def swimming_advice(ctx: Context) -> str:
    """The planned swim, kept or adjusted by how often you've swum lately."""
    recent, _ = _periods(ctx, "swimming")
    rusty = len([s for s in recent if (ctx.today - s.local_date).days < 14]) < 2
    plan = _planned(ctx, "swimming")
    if plan in QUALITY:
        return "intervals, with generous rest after a quiet fortnight" if rusty else "intervals as planned, like 8 × 100"
    if plan in EASY or plan == "long":
        return f"{plan} as planned, with steady 100s" if plan != "technique" else "technique as planned, then steady 100s"
    return "steady 100s and technique, to rebuild feel" if rusty else "an interval set, like 8 × 100 with short rest"


# Weightlifting --------------------------------------------------------------

def strength(ctx: Context) -> list[str]:
    recent, before = _periods(ctx, "strength")
    if not recent and not before:
        return ["No lifting sessions yet.", "Tap + and log one to start your records."]
    month = [r for r in ctx.records if date.fromisoformat(r["date"]) > ctx.today - PERIOD]
    if month:
        best = month[0]
        first = (f"{len(month)} new record{'s' if len(month) != 1 else ''} in 4 weeks; "
                 f"latest: {best['exercise'].split(' (')[0].lower()}, {best['record']}.")
    else:
        first = f"{len(recent)} lifting sessions in 4 weeks, with no new records."
    return [first, f"{_next_label(ctx, 'strength', 'lift')}: {strength_advice(ctx)}."]


def strength_advice(ctx: Context) -> str:
    if ctx.lift_target:
        display = ctx.lift_target["display"]
        return display[0].lower() + display[1:]
    return "log your sets so Baseline can set targets"


# Triathlon ------------------------------------------------------------------

LABELS = {"swimming": "swim", "cycling": "bike", "running": "run"}


def triathlon(ctx: Context) -> list[str]:
    totals = {sport: _hours(_periods(ctx, sport)[0]) for sport in LABELS}
    grand = sum(totals.values())
    if not grand:
        return ["No swims, rides, or runs in the last 4 weeks.", "Your next session will start the picture."]
    shares = {sport: hours / grand for sport, hours in totals.items()}
    order = sorted(shares, key=lambda s: -shares[s])
    first = "Last 4 weeks: " + ", ".join(f"{LABELS[s]} {shares[s] * 100:.0f}%" for s in order) + " of your time."
    lowest = order[-1]
    up = ctx.next_session.get(lowest)
    if shares[lowest] < 0.15:
        where = f"keep {up.when}'s {LABELS[lowest]}" if up and not up.when.startswith("Today") else f"add one {LABELS[lowest]} this week"
        second = f"Your {LABELS[lowest]} is the smallest share; {where}."
    else:
        second = "Your three disciplines are well balanced; keep the week as it is."
    return [first, second]


WRITERS = {"cycling": cycling, "running": running, "swimming": swimming, "strength": strength, "triathlon": triathlon}


# The next session card: one short, concrete line ---------------------------

def _zone2_power(ctx: Context) -> str:
    zones = thresholds.power_zones(ctx.ftp)
    return f"Zone 2, {zones[1]['range']}" if zones else "Zone 2"


def _hr_zone(ctx: Context, zone: int, label: str) -> str:
    zones = thresholds.hr_zones(ctx.threshold_hr, None)
    return f"{label}, {zones[zone - 1]['range']}" if zones else label


def _cycling_target(ctx: Context) -> str:
    plan = _planned(ctx, "cycling")
    if plan in QUALITY:
        if not ctx.ride_suggestion:
            return plan.capitalize()
        name, _, hard = ctx.ride_suggestion
        return name if hard else f"{name} instead"
    if ctx.ride_suggestion:
        name, reason, hard = ctx.ride_suggestion
        if plan is None or (not hard and "recover" in reason):
            return name if plan is None else f"{name} instead"
    return _zone2_power(ctx)


def _running_target(ctx: Context) -> str:
    plan = _planned(ctx, "running")
    recent, _ = _periods(ctx, "running")
    latest = max(recent, key=lambda s: s.local_date, default=None)
    hard_yesterday = bool(latest and (ctx.today - latest.local_date).days <= 1 and (latest.intensity_rank or 0) >= 3)
    if plan in QUALITY and not hard_yesterday:
        return _hr_zone(ctx, 3, "Tempo") if plan == "tempo" else _hr_zone(ctx, 4, "Intervals")
    return ("Easy instead, zone 2" if plan in QUALITY else _hr_zone(ctx, 2, "Zone 2"))


def _swimming_target(ctx: Context) -> str:
    plan = _planned(ctx, "swimming")
    recent, _ = _periods(ctx, "swimming")
    rusty = len([s for s in recent if (ctx.today - s.local_date).days < 14]) < 2
    if plan in QUALITY:
        return "8 × 100, generous rest" if rusty else "8 × 100, short rest"
    return "Drills, then steady 100s" if plan == "technique" else "Steady 100s"


def card_target(ctx: Context, sport: str) -> str | None:
    """The next session card's one line, such as "Squat 190 × 7". None when there's nothing to go on."""
    if sport == "strength":
        return ctx.lift_target["display"] if ctx.lift_target else None
    return {"cycling": _cycling_target, "running": _running_target, "swimming": _swimming_target}[sport](ctx)

# Short reasons for each next-workout rule (training/next_workout.py).
RULE_REASONS = {
    "build-history": "to build a base of regular rides",
    "two-hard-sessions": "to recover after two hard days",
    "after-hard-session": "after your last hard ride",
    "unknown-last-ride": "since your last ride's effort is unknown",
    "returning": "to ease back in",
    "quality-due": "since your last hard ride was a few days ago",
    "between-hard-sessions": "as an easy day between hard ones",
}

"""Builds a training week from what an athlete told Baseline.

Pure and deterministic: the same input always gives the same week. The steps, in
order, are the rules a person could check by hand:

1. How many sessions: limited by the days available, experience, and how often
   they train now (at most one more than recently).
2. Which sessions: one per sport first, then shared by goal. Hard sessions are
   limited by experience; beginners have none.
3. How long: every session starts at its minimum, and the time budget is spent in
   order of priority. If even the minimums don't fit, the lowest-priority sessions
   are left out and the plan says so. The budget is a limit, not a target.
4. Which days: every arrangement is scored, and the lowest penalty wins. A week
   has at most 5,040 arrangements, so no solver is needed. Two hard sessions need
   at least four sessions a week, and four days always include two apart, so hard
   sessions are never side by side.
5. Weeks: three steady weeks, then a lighter one. Missed sessions are never made up.

This chooses a sensible, feasible week. It doesn't claim to be the best possible
one, and it never reads or writes the database (see plan_service.py).
"""

from dataclasses import dataclass
from datetime import date, timedelta
from itertools import permutations

from .plan_templates import PLANNABLE_SPORTS, TEMPLATES, Template, structure

VERSION = "planner-1"
WEEKS = 4
RECOVERY_WEEK = 3  # the last of the four, counting from 0
RECOVERY_SHARE = 0.7
STEP_MINUTES = 5
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
SPORT_NAMES = {"running": "running", "cycling": "cycling", "strength": "lifting"}

# Sessions a week: never below the first number or above the second.
SESSION_LIMITS = {"new": (2, 3), "some": (3, 5), "experienced": (3, 6)}
ASSUMED_RECENT = {"new": 1, "some": 2, "experienced": 3}
HARD_LIMIT = {"new": 0, "some": 1, "experienced": 2}
NEW_ATHLETE_SHARE = 0.75  # beginners' sessions are this share of the usual length
ROLE_WEIGHT = {"primary": 3, "secondary": 2, "maintain": 1}
ROLE_ORDER = {"primary": 0, "secondary": 1, "maintain": 2}

EASY = {"running": "run_easy", "cycling": "ride_endurance"}
LONG = {"running": "run_long", "cycling": "ride_long"}
QUALITY = {"running": {"some": "run_intervals", "experienced": "run_threshold"},
           "cycling": {"some": "ride_tempo", "experienced": "ride_threshold"}}


@dataclass(frozen=True)
class Goal:
    sport: str
    role: str  # primary, secondary, or maintain
    kind: str = ""  # further, faster, stronger


@dataclass(frozen=True)
class Day:
    weekday: int
    time_of_day: str = ""


@dataclass(frozen=True)
class Setup:
    goals: tuple[Goal, ...]
    experience: str
    weekly_minutes: int
    days: tuple[Day, ...]
    equipment: str = "full_gym"
    recent_sessions_per_week: int | None = None
    recent_source: str = "assumed"  # entered, recorded, or assumed
    longest_session_minutes: int | None = None
    has_ftp: bool = False
    has_lifts: bool = False


@dataclass(frozen=True)
class Slot:
    weekday: int
    sport: str
    template_key: str
    minutes: int
    time_of_day: str
    role: str


@dataclass(frozen=True)
class Result:
    status: str  # ready, no_days, or too_little_time
    message: str | None
    slots: tuple[Slot, ...]
    budget_minutes: int
    assumptions: tuple[str, ...]
    notes: tuple[str, ...]

    @property
    def planned_minutes(self) -> int:
        return sum(s.minutes for s in self.slots)


@dataclass(frozen=True)
class DatedSession:
    date: date
    week_index: int
    recovery_week: bool
    time_of_day: str
    template: Template
    minutes: int
    structure: dict


def hours_label(minutes: int) -> str:
    """e.g. "5 h", "3 h 5 min", "45 min"."""
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h {rest} min" if rest else f"{hours} h"


# 1 and 2: which sessions ----------------------------------------------------

def session_limit(setup: Setup) -> int:
    lowest, highest = SESSION_LIMITS[setup.experience]
    recent = setup.recent_sessions_per_week if setup.recent_sessions_per_week is not None else ASSUMED_RECENT[setup.experience]
    limit = min(highest, max(lowest, recent + 1))
    return min(len(setup.days), max(limit, len(setup.goals)))  # every chosen sport, if the days allow


def _sequence(goal: Goal, experience: str) -> list[str]:
    """This sport's sessions, in the order they get added to the week."""
    if goal.sport == "strength":
        return {"primary": ["lift_a", "lift_b", "lift_a"], "secondary": ["lift_a", "lift_b"], "maintain": ["lift_a"]}[goal.role]
    easy, long = EASY[goal.sport], LONG[goal.sport]
    if goal.role == "maintain":
        return [easy]
    quality = QUALITY[goal.sport].get(experience)
    if quality is None:
        return [easy, long, easy]
    return [easy, quality, long, easy, easy] if goal.kind == "faster" else [easy, long, quality, easy, easy]


def _fits_longest(template: Template, setup: Setup) -> bool:
    return setup.longest_session_minutes is None or template.min_minutes <= setup.longest_session_minutes


def _pick_sessions(setup: Setup, goals: list[Goal], limit: int) -> list[tuple[Goal, Template]]:
    """Sessions in priority order: one for each sport, then shared out by goal."""
    queues = {g.sport: _sequence(g, setup.experience) for g in goals}
    taken = {g.sport: 0 for g in goals}
    hard_left = HARD_LIMIT[setup.experience]
    picks: list[tuple[Goal, Template]] = []

    def add(goal: Goal) -> None:
        nonlocal hard_left
        template = TEMPLATES[queues[goal.sport][taken[goal.sport]]]
        taken[goal.sport] += 1
        # A hard session over the limit, or a long one that's too long, becomes the easy one.
        if goal.sport in EASY and ((template.intensity == "hard" and hard_left == 0) or not _fits_longest(template, setup)):
            template = TEMPLATES[EASY[goal.sport]]
        if template.intensity == "hard":
            hard_left -= 1
        picks.append((goal, template))

    for goal in goals[:limit]:
        add(goal)
    while len(picks) < limit:
        open_goals = [g for g in goals if taken[g.sport] < len(queues[g.sport])]
        if not open_goals:
            break
        add(max(open_goals, key=lambda g: (ROLE_WEIGHT[g.role] / (taken[g.sport] + 1), -taken[g.sport], -ROLE_ORDER[g.role])))
    return picks


# 3: how long ----------------------------------------------------------------

def round_down(minutes: float) -> int:
    return int(minutes // STEP_MINUTES) * STEP_MINUTES


def _limits(template: Template, setup: Setup) -> tuple[int, int, int]:
    """(shortest, usual, longest) minutes for this athlete."""
    usual, longest = template.default_minutes, template.max_minutes
    if setup.experience == "new":
        usual = longest = max(template.min_minutes, round_down(usual * NEW_ATHLETE_SHARE))
    if setup.longest_session_minutes is not None:
        usual, longest = min(usual, setup.longest_session_minutes), min(longest, setup.longest_session_minutes)
    return template.min_minutes, usual, longest


def _assign_minutes(picks: list[tuple[Goal, Template]], setup: Setup) -> list[int]:
    """Spends the budget in priority order. Sessions grow past their usual length
    only for athletes who already train this often, in turn, long sessions first."""
    budget = setup.weekly_minutes
    limits = [_limits(t, setup) for _, t in picks]
    minutes = [low for low, _, _ in limits]
    left = budget - sum(minutes)
    for i, (_, usual, _) in enumerate(limits):
        give = min(usual - minutes[i], round_down(left))
        minutes[i] += give
        left -= give
    recent = setup.recent_sessions_per_week or 0
    if setup.experience != "new" and recent >= len(picks):
        order = sorted(range(len(picks)), key=lambda i: (not picks[i][1].is_long, i))
        while left >= STEP_MINUTES:
            growing = [i for i in order if minutes[i] < limits[i][2]]
            if not growing:
                break
            minutes[growing[0]] += STEP_MINUTES
            left -= STEP_MINUTES
            order = order[1:] + order[:1]
    return minutes


# 4: which days --------------------------------------------------------------

def _next_to(a: int, b: int) -> bool:
    return (a - b) % 7 in (1, 6)


def _day_after(a: int, b: int) -> bool:
    """Whether b is the day after a. Weeks repeat, so Sunday is followed by Monday."""
    return (b - a) % 7 == 1


def penalty(templates: list[Template], days: list[int] | tuple[int, ...], weekend_free: bool) -> int:
    """How much a week's arrangement breaks the spacing rules. Lower is better."""
    score = 0
    for i, a in enumerate(templates):
        if a.is_long and weekend_free and days[i] < 5:
            score += 4
        for j, b in enumerate(templates):
            if i >= j:
                continue
            if _next_to(days[i], days[j]):
                a_hard, b_hard = a.intensity == "hard", b.intensity == "hard"
                if a_hard and b_hard:
                    score += 100
                elif (a_hard and b.is_long) or (b_hard and a.is_long):
                    score += 60
                elif a.is_long and b.is_long:
                    score += 20
                if a.sport == b.sport:
                    score += 30 if a.sport == "strength" else 6
            for first, second, day_one, day_two in ((a, b, days[i], days[j]), (b, a, days[j], days[i])):
                if first.sport == "strength" and _day_after(day_one, day_two) and (second.intensity == "hard" or second.is_long):
                    score += 8  # tired legs before the session that matters most
    return score


def _arrange(picks: list[tuple[Goal, Template]], weekdays: list[int]) -> tuple[int, ...]:
    weekend_free = any(day >= 5 for day in weekdays)
    templates = [t for _, t in picks]
    best, best_score = None, None
    for days in permutations(weekdays, len(picks)):
        score = penalty(templates, days, weekend_free)
        if best_score is None or score < best_score:  # the first of equals, so ties are stable
            best, best_score = days, score
    return best


# The week -------------------------------------------------------------------

def _assumptions(setup: Setup, picks: list[tuple[Goal, Template]]) -> list[str]:
    recent = setup.recent_sessions_per_week
    lines = []
    if setup.recent_source == "recorded":
        lines.append(f"You train about {recent} times a week, from your last 4 weeks.")
    elif setup.recent_source == "entered" and recent == 0:
        lines.append("You aren’t training regularly yet, as you said.")
    elif setup.recent_source == "entered":
        lines.append(f"You train about {recent} times a week, as you said.")
    else:
        lines.append(f"You train about {ASSUMED_RECENT[setup.experience]} times a week. This is an assumption.")
    hard = sum(1 for _, t in picks if t.intensity == "hard")
    lines.append("No hard sessions yet." if hard == 0 else f"{'One hard session' if hard == 1 else f'{hard} hard sessions'} a week.")
    sports = {g.sport for g, _ in picks}
    if "strength" in sports and not setup.has_lifts:
        lines.append("Pick weights you could lift 2 more times. Targets start after you log a session.")
    if "cycling" in sports and not setup.has_ftp:
        lines.append("Rides go by feel until you set an FTP.")
    if "strength" in sports and setup.equipment == "bodyweight":
        lines.append("Body-weight sessions need a pull-up bar and somewhere to anchor your feet.")
    return lines


def build(setup: Setup) -> Result:
    budget = setup.weekly_minutes
    if not setup.days:
        return Result("no_days", "Choose at least one day you can train.", (), budget, (), ())
    goals = sorted((g for g in setup.goals if g.sport in PLANNABLE_SPORTS), key=lambda g: ROLE_ORDER[g.role])
    weekdays = sorted(d.weekday for d in setup.days)
    picks = _pick_sessions(setup, goals, session_limit(setup))

    notes = []
    left_out_for_days = [g.sport for g in goals if g.sport not in {p[0].sport for p in picks}]
    if left_out_for_days:
        verb = "isn’t" if len(left_out_for_days) == 1 else "aren’t"
        notes.append(f"{len(weekdays)} {'day doesn’t' if len(weekdays) == 1 else 'days don’t'} fit every sport, "
                     f"so {' and '.join(SPORT_NAMES[s] for s in left_out_for_days)} {verb} in this plan.")

    shortest = sum(t.min_minutes for _, t in picks)
    dropped = 0
    while picks and shortest > budget:
        shortest -= picks.pop()[1].min_minutes
        dropped += 1
    if not picks:
        return Result("too_little_time", f"{hours_label(budget)} a week is too short for a session. Try at least 30 minutes.",
                      (), budget, (), ())
    if dropped:
        notes.append(f"{hours_label(budget)} a week fits {len(picks)} {'session' if len(picks) == 1 else 'sessions'}, "
                     "so the ones for your main goal come first.")

    days = _arrange(picks, weekdays)
    minutes = _assign_minutes(picks, setup)
    time_of_day = {d.weekday: d.time_of_day for d in setup.days}
    slots = sorted((Slot(day, goal.sport, template.key, mins, time_of_day[day], goal.role)
                    for (goal, template), day, mins in zip(picks, days, minutes)), key=lambda s: s.weekday)

    planned = sum(minutes)
    if planned <= 0.8 * budget and not dropped:
        notes.append(f"{hours_label(planned)} planned. The other {hours_label(budget - planned)} of your week stays free.")
    return Result("ready", None, tuple(slots), budget, tuple(_assumptions(setup, picks)), tuple(notes))


def _lift_sets(setup: Setup, role: str, minutes: int, recovery: bool) -> int:
    sets = 2 if setup.experience == "new" or role == "maintain" or minutes < 40 else 3
    return max(1, sets - 1) if recovery else sets


def session_for(slot: Slot, setup: Setup, *, recovery: bool) -> tuple[Template, int, dict]:
    """A slot as it runs in a given week. The lighter week swaps hard for easy and shortens the rest."""
    template, minutes = TEMPLATES[slot.template_key], slot.minutes
    if recovery:
        if template.intensity == "hard":
            template = TEMPLATES[EASY[slot.sport]]
        minutes = max(template.min_minutes, round_down(minutes * RECOVERY_SHARE))
    sets = _lift_sets(setup, slot.role, minutes, recovery)
    return template, minutes, structure(template, minutes, equipment=setup.equipment, sets=sets)


def expand(result: Result, setup: Setup, start: date, week_start: int) -> list[DatedSession]:
    """The plan's sessions from `start` to the end of its last week. A plan started
    midweek simply begins with what's left of that week."""
    first_week = start - timedelta(days=(start.weekday() - week_start) % 7)
    sessions = []
    for week in range(WEEKS):
        recovery = week == RECOVERY_WEEK
        for slot in result.slots:
            day = first_week + timedelta(weeks=week, days=(slot.weekday - week_start) % 7)
            if day < start:
                continue
            template, minutes, built = session_for(slot, setup, recovery=recovery)
            sessions.append(DatedSession(day, week, recovery, slot.time_of_day, template, minutes, built))
    return sorted(sessions, key=lambda s: s.date)


def plan_end(start: date, week_start: int) -> date:
    first_week = start - timedelta(days=(start.weekday() - week_start) % 7)
    return first_week + timedelta(weeks=WEEKS, days=-1)


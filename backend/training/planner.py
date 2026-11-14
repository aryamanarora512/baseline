"""Builds a training week from what an athlete told Baseline.

Pure and deterministic: the same input always gives the same week. The steps, in
order, are the rules a person could check by hand:

1. How many sessions: limited by the days available, experience, and how often
   they train now (at most one more than recently).
2. Which sessions: one per sport first, then shared by goal. Hard sessions are
   limited by experience; beginners have none. Each comes from the session library
   (plan_templates.py), and one the athlete isn't ready for yet becomes its listed
   alternative, which the plan says.
3. How long: every session starts at its minimum, and the time budget is spent in
   order of priority. If even the minimums don't fit, the lowest-priority sessions
   are left out and the plan says so. The budget is a limit, not a target. A
   maintenance session is never longer than the main goal's longest, and no run is
   more than 10% longer than the longest run recorded in the last 30 days.
4. Which days: every arrangement is scored, and the lowest penalty wins. A week
   has at most 5,040 arrangements, so no solver is needed. Two hard sessions need
   at least four sessions a week, and four days always include two apart, so hard
   sessions are never side by side.
5. Weeks: three building weeks, then a lighter one. Hard sessions do more work each
   week in the same time (their ladder), and long sessions grow toward their full
   length. Missed sessions are never made up.

Every rule here is tied to an entry in the coach's knowledge library, named beside it.

This chooses a sensible, feasible week. It doesn't claim to be the best possible
one, and it never reads or writes the database (see plan_service.py).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import permutations

from .plan_templates import EXPERIENCE_ORDER, PLANNABLE_SPORTS, TEMPLATES, Template, structure

VERSION = "planner-2"
WEEKS = 4
RECOVERY_WEEK = 3  # the last of the four, counting from 0
BUILD_WEEK_SHOWN = 1  # a plan preview shows the second week, the first one that is always whole
RECOVERY_SHARE = 0.7
LONG_BUILD = (0.9, 0.95, 1.0)  # long sessions grow toward full length over the building weeks
SPIKE_LIMIT = 1.10  # running.long_run: no run more than 10% past the longest of the last 30 days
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
# Hard sessions by sport, experience, and goal, in the order they're added. Recreational
# athletes get the moderate, pyramidal kind first (shared.intensity_distribution); only
# experienced athletes going faster get a second, harder one (cycling.vo2_intervals, running.intervals).
QUALITY = {
    ("running", "some", "further"): ("run_tempo",), ("running", "some", "faster"): ("run_threshold",),
    ("running", "experienced", "further"): ("run_threshold",), ("running", "experienced", "faster"): ("run_threshold", "run_vo2_4x4"),
    ("cycling", "some", "further"): ("ride_tempo",), ("cycling", "some", "faster"): ("ride_sweet_spot",),
    ("cycling", "experienced", "further"): ("ride_threshold",), ("cycling", "experienced", "faster"): ("ride_threshold", "ride_vo2_4x4"),
}
SECOND_EASY = {"running": "run_easy_strides", "cycling": "ride_endurance"}
MAINTAIN = {"running": "run_maintain", "cycling": "ride_maintain"}  # shared.endurance_maintenance: keep some intensity
LIFT_SEQUENCE = {"primary": ("lift_a", "lift_b", "lift_a"), "secondary": ("lift_a", "lift_b"), "maintain": ("lift_maintain",)}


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
    longest_recent: dict[str, int] = field(default_factory=dict)  # sport -> minutes, last 30 days, recorded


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


def _sequence(goal: Goal, setup: Setup, endurance_first: bool) -> list[str]:
    """This sport's sessions, in the order they get added to the week."""
    experience = setup.experience
    if goal.sport == "strength":
        sequence = list(LIFT_SEQUENCE[goal.role])
        if goal.role == "primary" and experience == "experienced":
            sequence[0] = "lift_heavy"  # lifting.strength_vs_size: heavier loads for strength
        elif goal.role == "secondary" and endurance_first:
            sequence[0] = "lift_endurance"  # cycling.strength_for_cyclists, running.strength_for_runners
        return sequence
    easy, long = EASY[goal.sport], LONG[goal.sport]
    if goal.role == "maintain":
        return [easy] if experience == "new" else [MAINTAIN[goal.sport], easy]
    if experience == "new":
        first = "run_walk_run" if goal.sport == "running" and not setup.recent_sessions_per_week else easy
        return [first, long, easy]
    hard = QUALITY[(goal.sport, experience, goal.kind or "further")]
    second = hard[1] if len(hard) > 1 else SECOND_EASY[goal.sport]
    if goal.kind == "faster":
        return [easy, hard[0], long, second, easy]
    return [easy, long, hard[0], SECOND_EASY[goal.sport], easy]


def spike_cap(sport: str, setup: Setup) -> int | None:
    """The longest a session of this sport may be, from what was recorded lately. None if nothing was."""
    longest = setup.longest_recent.get(sport)
    if sport != "running" or not longest:
        return None
    return max(round_down(longest * SPIKE_LIMIT), round_down(longest), STEP_MINUTES)


def unsuited(template: Template, setup: Setup) -> str | None:
    """Why a session doesn't suit this athlete yet, or None if it does."""
    needs = template.requires
    recent = setup.recent_sessions_per_week if setup.recent_sessions_per_week is not None else ASSUMED_RECENT[setup.experience]
    if EXPERIENCE_ORDER.index(setup.experience) < EXPERIENCE_ORDER.index(needs.experience):
        return "more experience"
    if recent < needs.recent_sessions:
        return f"{needs.recent_sessions} sessions a week already"
    if needs.ftp and not setup.has_ftp:
        return "an FTP"
    if needs.lifts and not setup.has_lifts:
        return "a logged lifting session"
    if setup.equipment not in needs.equipment:
        return "a full gym"
    for limit in (setup.longest_session_minutes, spike_cap(template.sport, setup)):
        if limit is not None and template.min_minutes > limit:
            return f"room for {template.min_minutes} minutes"
    return None


def choose(key: str, setup: Setup) -> tuple[Template, str | None]:
    """The session, or its first alternative that suits, with a note when it had to change."""
    wanted = TEMPLATES[key]
    reason = unsuited(wanted, setup)
    if reason is None:
        return wanted, None
    for alternative in wanted.alternatives:
        template = TEMPLATES[alternative]
        if unsuited(template, setup) is None:
            return template, f"{wanted.title} needs {reason}, so this plan uses {template.title.lower()} instead."
    easiest = TEMPLATES[EASY[wanted.sport]] if wanted.sport in EASY else wanted
    return easiest, f"{wanted.title} needs {reason}, so this plan uses {easiest.title.lower()} instead."


def _pick_sessions(setup: Setup, goals: list[Goal], limit: int) -> tuple[list[tuple[Goal, Template]], list[str]]:
    """Sessions in priority order: one for each sport, then shared out by goal."""
    endurance_first = goals[0].sport in EASY
    queues = {g.sport: _sequence(g, setup, endurance_first) for g in goals}
    taken = {g.sport: 0 for g in goals}
    hard_left = HARD_LIMIT[setup.experience]
    picks: list[tuple[Goal, Template]] = []
    notes: list[str] = []

    def add(goal: Goal) -> None:
        nonlocal hard_left
        template, note = choose(queues[goal.sport][taken[goal.sport]], setup)
        taken[goal.sport] += 1
        if template.intensity == "hard" and hard_left == 0:  # over the limit: the easy one
            template, note = TEMPLATES[EASY[goal.sport]], None
        if template.intensity == "hard":
            hard_left -= 1
        if note and note not in notes:
            notes.append(note)
        picks.append((goal, template))

    for goal in goals[:limit]:
        add(goal)
    while len(picks) < limit:
        open_goals = [g for g in goals if taken[g.sport] < len(queues[g.sport])]
        if not open_goals:
            break
        add(max(open_goals, key=lambda g: (ROLE_WEIGHT[g.role] / (taken[g.sport] + 1), -taken[g.sport], -ROLE_ORDER[g.role])))
    return picks, notes


# 3: how long ----------------------------------------------------------------

def round_down(minutes: float) -> int:
    return int(minutes // STEP_MINUTES) * STEP_MINUTES


def _limits(template: Template, setup: Setup) -> tuple[int, int, int]:
    """(shortest, usual, longest) minutes for this athlete."""
    usual, longest = template.default_minutes, template.max_minutes
    if setup.experience == "new":
        usual = longest = max(template.min_minutes, round_down(usual * NEW_ATHLETE_SHARE))
    for limit in (setup.longest_session_minutes, spike_cap(template.sport, setup)):
        if limit is not None:
            usual, longest = min(usual, limit), min(longest, limit)
    return template.min_minutes, min(usual, longest), longest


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
    # A maintenance session never outgrows the main goal's longest (shared.endurance_maintenance).
    main = [m for (goal, _), m in zip(picks, minutes) if goal.role == "primary"]
    if main:
        for i, (goal, template) in enumerate(picks):
            if goal.role == "maintain":
                minutes[i] = max(template.min_minutes, min(minutes[i], max(main)))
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
    cap = spike_cap("running", setup)
    if cap is not None and "running" in sports:
        lines.append(f"No run goes past {hours_label(cap)}, about 10% over your longest run in the last 30 days.")
    return lines


def build(setup: Setup) -> Result:
    budget = setup.weekly_minutes
    if not setup.days:
        return Result("no_days", "Choose at least one day you can train.", (), budget, (), ())
    goals = sorted((g for g in setup.goals if g.sport in PLANNABLE_SPORTS), key=lambda g: ROLE_ORDER[g.role])
    weekdays = sorted(d.weekday for d in setup.days)
    picks, notes = _pick_sessions(setup, goals, session_limit(setup))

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


def session_for(slot: Slot, setup: Setup, *, recovery: bool, week: int = BUILD_WEEK_SHOWN) -> tuple[Template, int, dict]:
    """A slot as it runs in a given week. Building weeks step up the hard sessions' work and
    the long sessions' length; the lighter week swaps hard for easy and shortens the rest."""
    template, minutes = TEMPLATES[slot.template_key], slot.minutes
    step = None if template.build is None or not template.ladder else min(week, len(LONG_BUILD) - 1)
    if recovery:
        if template.intensity == "hard":
            template = TEMPLATES[EASY[slot.sport]]
        minutes, step = max(template.min_minutes, round_down(minutes * RECOVERY_SHARE)), None
    elif template.is_long:
        minutes = max(template.min_minutes, round_down(minutes * LONG_BUILD[min(week, len(LONG_BUILD) - 1)]))
    sets = _lift_sets(setup, slot.role, minutes, recovery)
    return template, minutes, structure(template, minutes, equipment=setup.equipment, sets=sets, step=step)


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
            template, minutes, built = session_for(slot, setup, recovery=recovery, week=week)
            sessions.append(DatedSession(day, week, recovery, slot.time_of_day, template, minutes, built))
    return sorted(sessions, key=lambda s: s.date)


def plan_end(start: date, week_start: int) -> date:
    first_week = start - timedelta(days=(start.weekday() - week_start) % 7)
    return first_week + timedelta(weeks=WEEKS, days=-1)

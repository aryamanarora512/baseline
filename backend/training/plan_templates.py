"""The small library of sessions the planner chooses from.

Every session Baseline can put in a plan is defined here, in version control, so
it can be read and reviewed. Effort is how a block should feel (1 very easy to 5
very hard), which works for anyone. Rides also carry a share of FTP, shown as
watts only when the athlete has an FTP. Nothing here is a claim that a session is
the best one for a person; these are ordinary, conservative building blocks.

To add a sport later: add its templates here and its sequence in planner.py.
"""

from dataclasses import dataclass
from typing import Callable

from .exercises import EXERCISES
from .strength import BODYWEIGHT_TOP_REPS, REP_RANGE

LIBRARY_VERSION = "templates-1"
PLANNABLE_SPORTS = ("running", "cycling", "strength")

TALK = "Easy. You could hold a conversation."
ZONE_2 = (0.56, 0.75)
SPIN = (0.45, 0.55)


@dataclass(frozen=True)
class Segment:
    label: str
    minutes: int
    effort: int
    cue: str
    power: tuple[float, float] | None = None  # share of FTP; rides only


@dataclass(frozen=True)
class Template:
    key: str
    sport: str
    title: str
    focus: str  # a WeeklySession focus
    intensity: str  # easy, moderate, or hard. Hard sessions are limited and spread out.
    min_minutes: int
    default_minutes: int
    max_minutes: int
    purpose: str
    build: Callable[[int], list[Segment]] | None = None  # None for lifting

    @property
    def is_long(self) -> bool:
        return self.focus == "long"


# Running -------------------------------------------------------------------

def _steady_run(minutes: int) -> list[Segment]:
    cool = 3 if minutes < 30 else 5
    return [Segment("Warm-up", 5, 1, "Walk, then jog gently."),
            Segment("Steady", minutes - 5 - cool, 2, f"{TALK} Walk breaks are fine."),
            Segment("Cool-down", cool, 1, "Slow to a walk.")]


def _repeats(minutes: int, warm: int, on: Segment, off: Segment, *, fewest: int, most: int, cool_label: str, cool_cue: str,
             warm_cue: str, cool_power=None, warm_power=None) -> list[Segment]:
    """A warm-up, repeats that fill the session, and whatever remains as the cool-down."""
    count = max(fewest, min(most, (minutes - warm - 5) // (on.minutes + off.minutes)))
    blocks = [Segment("Warm-up", warm, 2 if warm_power is None else 1, warm_cue, warm_power)]
    for _ in range(count):
        blocks += [on, off]
    blocks.append(Segment(cool_label, minutes - warm - count * (on.minutes + off.minutes), 1, cool_cue, cool_power))
    return blocks


def _run_intervals(minutes: int) -> list[Segment]:
    return _repeats(minutes, 10, Segment("Quick", 2, 4, "Controlled, not a sprint."),
                    Segment("Recover", 2, 1, "Walk or jog until your breathing settles."),
                    fewest=3, most=8, cool_label="Cool-down", cool_cue="Slow to a walk.", warm_cue="Jog gently.")


def _run_threshold(minutes: int) -> list[Segment]:
    return _repeats(minutes, 10, Segment("Comfortably hard", 8, 4, "A pace you could hold for about an hour."),
                    Segment("Recover", 3, 1, "Jog easily."),
                    fewest=2, most=4, cool_label="Cool-down", cool_cue="Slow to a walk.", warm_cue="Jog gently.")


# Cycling -------------------------------------------------------------------

def _steady_ride(minutes: int) -> list[Segment]:
    warm = 10 if minutes >= 60 else 5
    return [Segment("Warm-up", warm, 1, "Spin lightly.", SPIN),
            Segment("Steady", minutes - warm - 5, 2, TALK, ZONE_2),
            Segment("Cool-down", 5, 1, "Spin lightly.", SPIN)]


def _ride_tempo(minutes: int) -> list[Segment]:
    return _repeats(minutes, 10, Segment("Tempo", 10, 3, "Steady pressure. Talking takes effort.", (0.76, 0.90)),
                    Segment("Recover", 5, 1, "Spin lightly.", SPIN),
                    fewest=2, most=4, cool_label="Cool-down", cool_cue="Spin lightly.", warm_cue="Spin lightly.",
                    cool_power=SPIN, warm_power=SPIN)


def _ride_threshold(minutes: int) -> list[Segment]:
    return _repeats(minutes, 10, Segment("Threshold", 10, 4, "Hard, but you could keep going for a while.", (0.95, 1.05)),
                    Segment("Recover", 5, 1, "Spin lightly.", SPIN),
                    fewest=2, most=4, cool_label="Cool-down", cool_cue="Spin lightly.", warm_cue="Spin lightly.",
                    cool_power=SPIN, warm_power=SPIN)


TEMPLATES: dict[str, Template] = {t.key: t for t in [
    Template("run_easy", "running", "Easy run", "easy", "easy", 20, 35, 60, "Easy time on your feet.", _steady_run),
    Template("run_long", "running", "Long run", "long", "easy", 40, 60, 120, "Your longest run of the week, at an easy pace.", _steady_run),
    Template("run_intervals", "running", "Short intervals", "intervals", "hard", 30, 40, 50, "Short, quick efforts with plenty of recovery.", _run_intervals),
    Template("run_threshold", "running", "Threshold run", "tempo", "hard", 40, 50, 70, "Comfortably hard blocks with short recoveries.", _run_threshold),
    Template("ride_endurance", "cycling", "Endurance ride", "endurance", "easy", 30, 50, 90, "Steady riding at a conversational effort.", _steady_ride),
    Template("ride_long", "cycling", "Long ride", "long", "easy", 60, 90, 180, "Your longest ride of the week, at an easy effort.", _steady_ride),
    Template("ride_tempo", "cycling", "Tempo ride", "tempo", "hard", 45, 60, 75, "Steady blocks that take some concentration.", _ride_tempo),
    Template("ride_threshold", "cycling", "Threshold ride", "tempo", "hard", 45, 60, 90, "Hard, sustained blocks with short recoveries.", _ride_threshold),
    Template("lift_a", "strength", "Full body A", "strength", "moderate", 30, 45, 60, "Squat, push, and pull."),
    Template("lift_b", "strength", "Full body B", "strength", "moderate", 30, 45, 60, "Hinge, press, and pull."),
]}


# Lifting -------------------------------------------------------------------

# In order of priority: shorter sessions use the first three.
LIFTS = {
    "full_gym": {"lift_a": ("squat", "bench_press", "row", "nordic_curl"),
                 "lift_b": ("romanian_deadlift", "shoulder_press", "pull_up", "nordic_curl")},
    "dumbbells": {"lift_a": ("goblet_squat", "push_up", "dumbbell_row", "shoulder_press"),
                  "lift_b": ("dumbbell_rdl", "shoulder_press", "dumbbell_row", "push_up")},
    "bodyweight": {"lift_a": ("split_squat", "push_up", "pull_up", "nordic_curl"),
                   "lift_b": ("nordic_curl", "push_up", "split_squat", "pull_up")},
}
LIFT_CUE = "Stop each set with about 2 reps left in you."
FOURTH_LIFT_FROM_MINUTES = 55
LOADED_REPS = f"{REP_RANGE[0]}–{REP_RANGE[1]}"
BODYWEIGHT_REPS = f"{REP_RANGE[0]}–{BODYWEIGHT_TOP_REPS}"


def lift_structure(template_key: str, minutes: int, equipment: str, sets: int) -> dict:
    keys = LIFTS[equipment][template_key]
    keys = keys if minutes >= FOURTH_LIFT_FROM_MINUTES else keys[:3]
    return {"cue": LIFT_CUE, "exercises": [
        {"key": key, "sets": sets, "reps": BODYWEIGHT_REPS if EXERCISES[key].bodyweight else LOADED_REPS} for key in keys]}


def structure(template: Template, minutes: int, *, equipment: str, sets: int) -> dict:
    """What gets saved with a planned session. Plain data, so it can be stored and sent."""
    if template.build is None:
        return lift_structure(template.key, minutes, equipment, sets)
    return {"segments": [{"label": s.label, "minutes": s.minutes, "effort": s.effort, "cue": s.cue,
                          "power": list(s.power) if s.power else None} for s in template.build(minutes)]}

"""The library of sessions the planner chooses from.

Every session Baseline can put in a plan is defined here, in version control, so it can
be read and reviewed. Each one says what it's for, what an athlete needs before it's
suitable, what to use instead when they don't have that yet, and which entries in the
coach's knowledge library it rests on. `evidence` is "studied" when one of those entries
cites research on that kind of session, and "convention" when it's ordinary coaching
practice. Nothing here claims a session is the best one for a person.

Effort is how a block should feel (1 very easy to 5 very hard), which works for anyone.
Rides also carry a share of FTP, shown as watts only when the athlete has an FTP.

Hard sessions build across a block through their ladder: each rung is a main set of
repeats × (work, recovery) minutes, in order of increasing work. A session uses the
highest rung that fits its time in the third week, and the rungs below it in the first
two, so the work grows while the session stays the same length.

To add a sport later: add its templates here and its sequence in planner.py.
"""

from dataclasses import dataclass, replace
from typing import Callable

from .exercises import EXERCISES
from .strength import BODYWEIGHT_TOP_REPS, REP_RANGE

LIBRARY_VERSION = "templates-2"
PLANNABLE_SPORTS = ("running", "cycling", "strength")
EXPERIENCE_ORDER = ("new", "some", "experienced")
BUILD_WEEKS = 3  # the weeks of a block before the lighter one

TALK = "Easy. You could hold a conversation."
ZONE_2 = (0.56, 0.75)
SPIN = (0.45, 0.55)
TEMPO = (0.76, 0.90)
SWEET_SPOT = (0.88, 0.93)
THRESHOLD = (0.95, 1.05)
VO2 = (1.06, 1.20)


@dataclass(frozen=True)
class Segment:
    label: str
    minutes: int
    effort: int
    cue: str
    power: tuple[float, float] | None = None  # share of FTP; rides only


@dataclass(frozen=True)
class Rung:
    """One version of a main set: `repeats` × (`on` minutes of work, `off` minutes of recovery)."""
    repeats: int
    on: int
    off: int

    @property
    def work(self) -> int:
        return self.repeats * self.on

    @property
    def span(self) -> int:
        return self.repeats * (self.on + self.off)


@dataclass(frozen=True)
class Requires:
    """What an athlete needs before a session suits them. Recent sessions are per week,
    recorded or as they said."""
    experience: str = "new"
    recent_sessions: int = 0
    ftp: bool = False
    lifts: bool = False  # something logged, so lift targets can start from it
    equipment: tuple[str, ...] = ("full_gym", "dumbbells", "bodyweight")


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
    build: Callable[[int, int | None], list[Segment]] | None = None  # (minutes, week step); None for lifting
    concepts: tuple[str, ...] = ()
    requires: Requires = Requires()
    alternatives: tuple[str, ...] = ()  # in order, for when this one doesn't suit yet
    evidence: str = "convention"  # or "studied"
    rep_range: tuple[int, int] = REP_RANGE  # lifting only
    ladder: tuple[Rung, ...] = ()

    @property
    def is_long(self) -> bool:
        return self.focus == "long"


def rung_for(ladder: tuple[Rung, ...], room: int, step: int | None) -> Rung:
    """The rung for this week. `room` is the time the main set can take. With no step
    (a session saved before blocks built), the highest that fits."""
    fits = [r for r in ladder if r.span <= room] or [ladder[0]]
    top = len(fits) - 1
    if step is None:
        return fits[top]
    return fits[max(0, min(top, top - (BUILD_WEEKS - 1) + step))]


def _main_set(minutes: int, step: int | None, *, warm: Segment, on: Segment, off: Segment | None, ladder: tuple[Rung, ...],
              cool: Segment, steady: Segment | None = None) -> list[Segment]:
    """A warm-up, this week's rung, and a cool-down. Spare time beyond a longer cool-down
    becomes steady easy riding or running before it, so nothing is left unaccounted for."""
    rung = rung_for(ladder, minutes - warm.minutes - cool.minutes, step)
    blocks = [warm]
    for _ in range(rung.repeats):
        blocks.append(replace(on, minutes=rung.on))
        if off and rung.off:
            blocks.append(replace(off, minutes=rung.off))
    spare = minutes - warm.minutes - rung.span - cool.minutes
    if steady and spare > 10:
        blocks.append(replace(steady, minutes=spare))
        spare = 0
    blocks.append(replace(cool, minutes=cool.minutes + spare))
    return blocks


def _with_ladder(ladder: tuple[Rung, ...], **parts) -> tuple[Callable[[int, int | None], list[Segment]], tuple[Rung, ...]]:
    return (lambda minutes, step=None: _main_set(minutes, step, ladder=ladder, **parts)), ladder


# Running -------------------------------------------------------------------

def _steady_run(minutes: int, step: int | None = None) -> list[Segment]:
    cool = 3 if minutes < 30 else 5
    return [Segment("Warm-up", 5, 1, "Walk, then jog gently."),
            Segment("Steady", minutes - 5 - cool, 2, f"{TALK} Walk breaks are fine."),
            Segment("Cool-down", cool, 1, "Slow to a walk.")]


def _recovery_run(minutes: int, step: int | None = None) -> list[Segment]:
    return [Segment("Easy jog", minutes - 3, 1, "Slower than feels natural. Walk whenever you like."),
            Segment("Walk", 3, 1, "Walk to finish.")]


def _walk_run(minutes: int, step: int | None = None) -> list[Segment]:
    return [Segment("Warm-up", 5, 1, "Walk briskly."),
            Segment("Run and walk", minutes - 10, 2, "Run gently for 1–2 minutes, then walk for 1. Repeat."),
            Segment("Cool-down", 5, 1, "Walk.")]


def _strides_run(minutes: int, step: int | None = None) -> list[Segment]:
    return [Segment("Warm-up", 5, 1, "Walk, then jog gently."),
            Segment("Steady", minutes - 15, 2, TALK),
            Segment("Strides", 5, 3, "4–6 relaxed 20-second pick-ups, walking back between. Quick, not sprinting."),
            Segment("Cool-down", 5, 1, "Slow to a walk.")]


RUN_WARM = Segment("Warm-up", 10, 2, "Jog gently.")
RUN_COOL = Segment("Cool-down", 5, 1, "Slow to a walk.")
RUN_STEADY = Segment("Steady", 0, 2, TALK)
RUN_RECOVER = Segment("Recover", 0, 1, "Walk or jog until your breathing settles.")

_run_tempo, TEMPO_RUN_LADDER = _with_ladder(
    tuple(Rung(1, m, 0) for m in (15, 20, 25, 30, 35, 40)), warm=RUN_WARM, cool=RUN_COOL, steady=RUN_STEADY, off=None,
    on=Segment("Tempo", 0, 3, "Steady and strong. Talking takes effort, but you're in control."))
_run_threshold, THRESHOLD_RUN_LADDER = _with_ladder(
    (Rung(2, 8, 3), Rung(2, 9, 3), Rung(2, 10, 3), Rung(3, 8, 3), Rung(3, 10, 3), Rung(4, 8, 3), Rung(3, 12, 3), Rung(4, 10, 3)),
    warm=RUN_WARM, cool=RUN_COOL, steady=RUN_STEADY, off=replace(RUN_RECOVER, cue="Jog easily."),
    on=Segment("Comfortably hard", 0, 4, "A pace you could hold for about an hour."))
_run_intervals, INTERVAL_RUN_LADDER = _with_ladder(
    tuple(Rung(n, 2, 2) for n in range(3, 9)), warm=RUN_WARM, cool=RUN_COOL, steady=RUN_STEADY, off=RUN_RECOVER,
    on=Segment("Quick", 0, 4, "Controlled, not a sprint."))
_run_four_by_four, FOUR_BY_FOUR_RUN_LADDER = _with_ladder(
    (Rung(2, 4, 3), Rung(3, 4, 3), Rung(4, 4, 3)), warm=RUN_WARM, cool=RUN_COOL, steady=RUN_STEADY,
    off=replace(RUN_RECOVER, cue="Jog easily, keep moving."),
    on=Segment("Hard", 0, 5, "Hard but even: a pace you could hold for about 4 minutes and no longer."))
_run_maintain, MAINTAIN_RUN_LADDER = _with_ladder(
    (Rung(2, 5, 3), Rung(3, 5, 3), Rung(3, 6, 3), Rung(4, 5, 3)), warm=RUN_WARM, cool=RUN_COOL, steady=RUN_STEADY,
    off=replace(RUN_RECOVER, cue="Jog easily."), on=Segment("Tempo", 0, 3, "Steady and strong. Talking takes effort."))


# Cycling -------------------------------------------------------------------

def _steady_ride(minutes: int, step: int | None = None) -> list[Segment]:
    warm = 10 if minutes >= 60 else 5
    return [Segment("Warm-up", warm, 1, "Spin lightly.", SPIN),
            Segment("Steady", minutes - warm - 5, 2, TALK, ZONE_2),
            Segment("Cool-down", 5, 1, "Spin lightly.", SPIN)]


def _recovery_ride(minutes: int, step: int | None = None) -> list[Segment]:
    return [Segment("Easy spin", minutes, 1, "Very light pressure. You should finish fresher than you started.", SPIN)]


RIDE_WARM = Segment("Warm-up", 10, 1, "Spin lightly.", SPIN)
RIDE_COOL = Segment("Cool-down", 5, 1, "Spin lightly.", SPIN)
RIDE_STEADY = Segment("Steady", 0, 2, TALK, ZONE_2)
RIDE_RECOVER = Segment("Recover", 0, 1, "Spin lightly.", SPIN)

_ride_tempo, TEMPO_RIDE_LADDER = _with_ladder(
    (Rung(2, 8, 4), Rung(2, 10, 5), Rung(2, 12, 5), Rung(3, 10, 5), Rung(2, 20, 5), Rung(3, 15, 5), Rung(4, 15, 5)),
    warm=RIDE_WARM, cool=RIDE_COOL, steady=RIDE_STEADY, off=RIDE_RECOVER,
    on=Segment("Tempo", 0, 3, "Steady pressure. Talking takes effort.", TEMPO))
_ride_sweet_spot, SWEET_SPOT_LADDER = _with_ladder(
    (Rung(2, 8, 4), Rung(2, 10, 5), Rung(3, 10, 5), Rung(2, 20, 5), Rung(3, 15, 5), Rung(3, 20, 5)),
    warm=RIDE_WARM, cool=RIDE_COOL, steady=RIDE_STEADY, off=RIDE_RECOVER,
    on=Segment("Sweet spot", 0, 4, "Just below threshold: hard, steady, and sustainable.", SWEET_SPOT))
_ride_threshold, THRESHOLD_RIDE_LADDER = _with_ladder(
    (Rung(2, 8, 4), Rung(2, 10, 5), Rung(3, 10, 5), Rung(3, 12, 5), Rung(3, 15, 5)),
    warm=RIDE_WARM, cool=RIDE_COOL, steady=RIDE_STEADY, off=RIDE_RECOVER,
    on=Segment("Threshold", 0, 4, "Hard, but you could keep going for a while.", THRESHOLD))
_ride_four_by_four, FOUR_BY_FOUR_RIDE_LADDER = _with_ladder(
    (Rung(3, 4, 3), Rung(4, 4, 3), Rung(5, 4, 3), Rung(6, 4, 3)),
    warm=replace(RIDE_WARM, minutes=15, cue="Spin lightly, then a few short pick-ups."), cool=RIDE_COOL, steady=RIDE_STEADY,
    off=replace(RIDE_RECOVER, cue="Spin very easily."),
    on=Segment("Hard", 0, 5, "Hard but even: you could hold it for about 4 minutes and no longer.", VO2))
_ride_thirty_fifteen, THIRTY_FIFTEEN_LADDER = _with_ladder(
    (Rung(2, 6, 4), Rung(2, 8, 4), Rung(3, 8, 4), Rung(3, 10, 4)),
    warm=replace(RIDE_WARM, minutes=15, cue="Spin lightly, then a few short pick-ups."), cool=RIDE_COOL, steady=RIDE_STEADY,
    off=replace(RIDE_RECOVER, cue="Spin very easily between sets."),
    on=Segment("30/15 set", 0, 5, "30 seconds hard, 15 seconds easy, repeated for the whole set."))
_ride_maintain, MAINTAIN_RIDE_LADDER = _with_ladder(
    (Rung(2, 8, 4), Rung(2, 10, 5), Rung(3, 8, 4), Rung(3, 10, 5)),
    warm=RIDE_WARM, cool=RIDE_COOL, steady=RIDE_STEADY, off=RIDE_RECOVER,
    on=Segment("Tempo", 0, 3, "Steady pressure. Talking takes effort.", TEMPO))

SOME = Requires(experience="some")
REGULAR = Requires(experience="some", recent_sessions=3)
SEASONED = Requires(experience="experienced", recent_sessions=4)

TEMPLATES: dict[str, Template] = {t.key: t for t in [
    # Running
    Template("run_recovery", "running", "Recovery jog", "easy", "easy", 20, 25, 35,
             "Very easy running that adds time on your feet without adding much fatigue.", _recovery_run,
             concepts=("shared.recovery", "running.easy_running")),
    Template("run_walk_run", "running", "Walk–run", "easy", "easy", 20, 30, 45,
             "Running in short pieces with walking between, to build up gently.", _walk_run,
             concepts=("running.easy_running", "running.weekly_volume")),
    Template("run_easy", "running", "Easy run", "easy", "easy", 20, 35, 60, "Easy time on your feet.", _steady_run,
             concepts=("running.easy_running",), alternatives=("run_walk_run",)),
    Template("run_easy_strides", "running", "Easy run with strides", "easy", "easy", 30, 40, 60,
             "An easy run with a few relaxed pick-ups at the end, to keep your stride quick.", _strides_run,
             concepts=("running.easy_running", "running.economy"), requires=SOME, alternatives=("run_easy",)),
    Template("run_long", "running", "Long run", "long", "easy", 40, 60, 120, "Your longest run of the week, at an easy pace.", _steady_run,
             concepts=("running.long_run", "running.easy_running"), alternatives=("run_easy",), evidence="studied"),
    Template("run_tempo", "running", "Tempo run", "tempo", "hard", 35, 45, 70,
             "One steady, strong block. Practice at holding a pace that takes effort.", _run_tempo,
             concepts=("running.threshold_tempo", "shared.intensity_distribution"), requires=SOME, alternatives=("run_easy",),
             evidence="studied", ladder=TEMPO_RUN_LADDER),
    Template("run_threshold", "running", "Threshold run", "tempo", "hard", 40, 50, 70, "Comfortably hard blocks with short recoveries.",
             _run_threshold, concepts=("running.threshold_tempo", "shared.intensity_distribution"), requires=REGULAR,
             alternatives=("run_tempo", "run_easy"), evidence="studied", ladder=THRESHOLD_RUN_LADDER),
    Template("run_intervals", "running", "Short intervals", "intervals", "hard", 30, 40, 50, "Short, quick efforts with plenty of recovery.",
             _run_intervals, concepts=("running.intervals",), requires=REGULAR, alternatives=("run_tempo", "run_easy"),
             evidence="studied", ladder=INTERVAL_RUN_LADDER),
    Template("run_vo2_4x4", "running", "4 × 4 intervals", "intervals", "hard", 35, 45, 55,
             "Four-minute hard efforts with three minutes easy, to raise your aerobic ceiling.", _run_four_by_four,
             concepts=("running.intervals",), requires=SEASONED, alternatives=("run_intervals", "run_threshold", "run_easy"),
             evidence="studied", ladder=FOUR_BY_FOUR_RUN_LADDER),
    Template("run_maintain", "running", "Steady maintenance run", "tempo", "moderate", 35, 40, 50,
             "Short, steady blocks that hold your running fitness on little time.", _run_maintain,
             concepts=("shared.endurance_maintenance",), requires=SOME, alternatives=("run_easy",), evidence="studied",
             ladder=MAINTAIN_RUN_LADDER),
    # Cycling
    Template("ride_recovery", "cycling", "Recovery spin", "easy", "easy", 20, 30, 45, "Very easy pedalling that leaves you fresher.",
             _recovery_ride, concepts=("shared.recovery",)),
    Template("ride_endurance", "cycling", "Endurance ride", "endurance", "easy", 30, 50, 90, "Steady riding at a conversational effort.",
             _steady_ride, concepts=("cycling.aerobic_zone2",), alternatives=("ride_recovery",)),
    Template("ride_long", "cycling", "Long ride", "long", "easy", 60, 90, 180, "Your longest ride of the week, at an easy effort.",
             _steady_ride, concepts=("cycling.aerobic_zone2",), alternatives=("ride_endurance",)),
    Template("ride_tempo", "cycling", "Tempo ride", "tempo", "hard", 45, 60, 75, "Steady blocks that take some concentration.", _ride_tempo,
             concepts=("cycling.threshold_work",), requires=SOME, alternatives=("ride_endurance",), ladder=TEMPO_RIDE_LADDER),
    Template("ride_sweet_spot", "cycling", "Sweet spot ride", "tempo", "hard", 45, 60, 90,
             "Long blocks just below threshold, to build the power you can hold.", _ride_sweet_spot,
             concepts=("cycling.threshold_work", "cycling.ftp"), requires=Requires(experience="some", ftp=True),
             alternatives=("ride_tempo", "ride_endurance"), ladder=SWEET_SPOT_LADDER),
    Template("ride_threshold", "cycling", "Threshold ride", "tempo", "hard", 45, 60, 90, "Hard, sustained blocks with short recoveries.",
             _ride_threshold, concepts=("cycling.threshold_work", "cycling.ftp"), requires=REGULAR,
             alternatives=("ride_tempo", "ride_endurance"), ladder=THRESHOLD_RIDE_LADDER),
    Template("ride_vo2_4x4", "cycling", "4 × 4 intervals", "intervals", "hard", 45, 60, 75,
             "Four-minute hard efforts with three minutes easy, to raise your aerobic ceiling.", _ride_four_by_four,
             concepts=("cycling.vo2_intervals",), requires=SEASONED, alternatives=("ride_30_15", "ride_threshold", "ride_endurance"),
             evidence="studied", ladder=FOUR_BY_FOUR_RIDE_LADDER),
    Template("ride_30_15", "cycling", "30/15 intervals", "intervals", "hard", 40, 50, 70,
             "Sets of 30 seconds hard and 15 easy, to spend time near your aerobic ceiling.", _ride_thirty_fifteen,
             concepts=("cycling.vo2_intervals",), requires=SEASONED, alternatives=("ride_threshold", "ride_endurance"),
             evidence="studied", ladder=THIRTY_FIFTEEN_LADDER),
    Template("ride_maintain", "cycling", "Steady maintenance ride", "tempo", "moderate", 40, 45, 60,
             "Short, steady blocks that hold your riding fitness on little time.", _ride_maintain,
             concepts=("shared.endurance_maintenance",), requires=SOME, alternatives=("ride_endurance",), evidence="studied",
             ladder=MAINTAIN_RIDE_LADDER),
    # Lifting
    Template("lift_a", "strength", "Full body A", "strength", "moderate", 30, 45, 60, "Squat, push, and pull.",
             concepts=("lifting.progressive_overload", "lifting.rir_rpe"), evidence="studied"),
    Template("lift_b", "strength", "Full body B", "strength", "moderate", 30, 45, 60, "Hinge, press, and pull.",
             concepts=("lifting.progressive_overload", "lifting.rir_rpe"), evidence="studied"),
    Template("lift_heavy", "strength", "Heavy full body", "strength", "moderate", 35, 50, 60,
             "Fewer, heavier reps on the main lifts, for strength.",
             concepts=("lifting.strength_vs_size", "lifting.progressive_overload"),
             requires=Requires(experience="some", lifts=True, equipment=("full_gym",)), alternatives=("lift_a",), evidence="studied",
             rep_range=(4, 6)),
    Template("lift_endurance", "strength", "Strength for endurance", "strength", "moderate", 30, 40, 50,
             "Heavy lower-body lifts that support running and riding.",
             concepts=("cycling.strength_for_cyclists", "running.strength_for_runners", "shared.concurrent_training"),
             requires=Requires(experience="some", lifts=True, equipment=("full_gym",)), alternatives=("lift_a",), evidence="studied",
             rep_range=(4, 6)),
    Template("lift_maintain", "strength", "Strength maintenance", "strength", "moderate", 30, 35, 45,
             "The main lifts at the same weights, to hold your strength on little time.", concepts=("lifting.maintenance",),
             evidence="studied"),
]}


# Lifting -------------------------------------------------------------------

# In order of priority: shorter sessions use the first three.
LIFTS = {
    "full_gym": {"lift_a": ("squat", "bench_press", "row", "nordic_curl"),
                 "lift_b": ("romanian_deadlift", "shoulder_press", "pull_up", "nordic_curl"),
                 "lift_heavy": ("squat", "bench_press", "row", "romanian_deadlift"),
                 "lift_endurance": ("squat", "romanian_deadlift", "split_squat", "pull_up"),
                 "lift_maintain": ("squat", "bench_press", "row", "romanian_deadlift")},
    "dumbbells": {"lift_a": ("goblet_squat", "push_up", "dumbbell_row", "shoulder_press"),
                  "lift_b": ("dumbbell_rdl", "shoulder_press", "dumbbell_row", "push_up"),
                  "lift_maintain": ("goblet_squat", "push_up", "dumbbell_row", "dumbbell_rdl")},
    "bodyweight": {"lift_a": ("split_squat", "push_up", "pull_up", "nordic_curl"),
                   "lift_b": ("nordic_curl", "push_up", "split_squat", "pull_up"),
                   "lift_maintain": ("split_squat", "push_up", "pull_up", "nordic_curl")},
}
LIFT_CUE = "Stop each set with about 2 reps left in you."
FOURTH_LIFT_FROM_MINUTES = 55


def lift_structure(template_key: str, minutes: int, equipment: str, sets: int) -> dict:
    template = TEMPLATES[template_key]
    keys = LIFTS[equipment][template_key]
    keys = keys if minutes >= FOURTH_LIFT_FROM_MINUTES else keys[:3]
    low, high = template.rep_range
    return {"cue": LIFT_CUE, "exercises": [
        {"key": key, "sets": sets, "reps": f"{low}–{BODYWEIGHT_TOP_REPS}" if EXERCISES[key].bodyweight else f"{low}–{high}",
         "rep_range": [low, high]} for key in keys]}


def structure(template: Template, minutes: int, *, equipment: str, sets: int, step: int | None = None) -> dict:
    """What gets saved with a planned session. Plain data, so it can be stored and sent.
    `step` is the week of the block, which sets the rung; it's kept so an edit can reuse it."""
    if template.build is None:
        return lift_structure(template.key, minutes, equipment, sets)
    return {"step": step, "segments": [{"label": s.label, "minutes": s.minutes, "effort": s.effort, "cue": s.cue,
                                        "power": list(s.power) if s.power else None} for s in template.build(minutes, step)]}

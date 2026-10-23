"""Structured cycling workouts, defined as steps relative to FTP.

Each workout's planned intensity and load are estimated by running its
second-by-second target power through the same `ride_analysis` functions used
for recorded rides, so planned and recorded numbers mean the same thing.
"""

from dataclasses import dataclass

from . import ride_analysis, units

LIBRARY_VERSION = "workouts-1"


@dataclass(frozen=True)
class Step:
    seconds: int
    start: float  # fraction of FTP at the start of the step
    end: float  # fraction of FTP at the end (equal to start for a steady step)
    label: str


@dataclass(frozen=True)
class Workout:
    key: str
    name: str
    category: str  # recovery, endurance, sweet_spot, threshold, vo2max
    summary: str
    purpose: str
    steps: tuple[Step, ...]

    @property
    def seconds(self) -> int:
        return sum(s.seconds for s in self.steps)

    def fractions(self) -> list[float]:
        """Target power for every second, as a fraction of FTP."""
        out: list[float] = []
        for step in self.steps:
            for i in range(step.seconds):
                out.append(step.start + (step.end - step.start) * (i + 0.5) / step.seconds)
        return out


def _steady(minutes: float, fraction: float, label: str) -> Step:
    return Step(round(minutes * 60), fraction, fraction, label)


def _ramp(minutes: float, start: float, end: float, label: str) -> Step:
    return Step(round(minutes * 60), start, end, label)


def _repeat(times: int, *steps: Step) -> tuple[Step, ...]:
    return tuple(step for _ in range(times) for step in steps)


WARM_UP = (_ramp(10, 0.50, 0.70, "Warm-up"),)
COOL_DOWN = (_ramp(6, 0.60, 0.45, "Cool-down"),)
FORTY_TWENTY_SET = _repeat(8, Step(40, 1.20, 1.20, "40 s on"), Step(20, 0.50, 0.50, "20 s off"))

WORKOUTS = {w.key: w for w in [
    Workout(
        "recovery_30", "Recovery spin", "recovery",
        "30 minutes of very easy pedalling.",
        "Keeps you moving without adding fatigue. Spin lightly; the point is to feel better afterwards, not to train hard.",
        (_steady(30, 0.50, "Easy spin"),),
    ),
    Workout(
        "endurance_60", "Endurance 60", "endurance",
        "An hour of steady, conversational riding.",
        "Builds aerobic base at a pace you could hold while talking. Easy enough to recover from quickly.",
        (_ramp(10, 0.50, 0.65, "Warm-up"), _steady(45, 0.68, "Steady endurance"), _steady(5, 0.50, "Cool-down")),
    ),
    Workout(
        "endurance_90", "Endurance 90", "endurance",
        "Ninety minutes of steady, conversational riding.",
        "A longer aerobic ride for base fitness. Keep it easy enough to talk throughout.",
        (_ramp(10, 0.50, 0.65, "Warm-up"), _steady(75, 0.68, "Steady endurance"), _steady(5, 0.50, "Cool-down")),
    ),
    Workout(
        "sweet_spot_3x10", "Sweet spot 3 × 10", "sweet_spot",
        "Three 10-minute blocks just below threshold.",
        "Sustained work at 88–92% of FTP: hard enough to build endurance at higher power, easy enough to recover from in a day or two.",
        WARM_UP + _repeat(3, _steady(10, 0.90, "Sweet spot"), _steady(5, 0.55, "Recover")) + COOL_DOWN,
    ),
    Workout(
        "threshold_2x15", "Threshold 2 × 15", "threshold",
        "Two 15-minute efforts at about FTP.",
        "Long efforts at threshold build the power you can sustain for races and hard group rides.",
        WARM_UP + (_steady(3, 0.55, "Settle"), _steady(15, 0.98, "Threshold"), _steady(6, 0.55, "Recover"),
                   _steady(15, 0.98, "Threshold")) + COOL_DOWN,
    ),
    Workout(
        "vo2max_5x3", "VO2max 5 × 3", "vo2max",
        "Five 3-minute efforts well above FTP.",
        "Short, very hard efforts raise the ceiling of your aerobic system. Equal recovery keeps each effort high quality.",
        WARM_UP + (_steady(3, 0.55, "Settle"),) + _repeat(5, _steady(3, 1.15, "VO2max"), _steady(3, 0.50, "Recover")) + COOL_DOWN,
    ),
    Workout(
        "forty_twenty", "40/20 efforts", "vo2max",
        "Three sets of eight 40-second efforts with 20-second recoveries.",
        "Short repeats just above maximal aerobic power. Splitting the work into 40 seconds on and 20 off lets you "
        "accumulate more time at high intensity than one continuous effort would.",
        (_ramp(6, 0.50, 0.70, "Warm-up"), _steady(3, 0.75, "Warm-up"), _steady(3, 0.90, "Warm-up"), _steady(4, 0.55, "Settle"))
        + FORTY_TWENTY_SET + (_steady(6, 0.55, "Recover between sets"),)
        + FORTY_TWENTY_SET + (_steady(6, 0.55, "Recover between sets"),)
        + FORTY_TWENTY_SET + COOL_DOWN,
    ),
]}

QUALITY_WORKOUT = {"sweet_spot": "sweet_spot_3x10", "threshold": "threshold_2x15", "vo2max": "forty_twenty"}


def zone_for(fraction: float) -> int:
    for number, _, upper in ride_analysis.POWER_ZONES:
        if upper is None or fraction < upper:
            return number
    return 7


def estimate(workout: Workout) -> tuple[float, float]:
    """Planned (intensity, load). FTP-independent: both are relative to FTP."""
    fractions = workout.fractions()
    segments = ride_analysis.resample(list(range(len(fractions))), fractions)
    weighted = ride_analysis.weighted_power(segments)
    return weighted, ride_analysis.load(len(fractions), weighted, 1.0)


def payload(workout: Workout, ftp: int | None) -> dict:
    """The workout for display. Watts are included when an FTP is known."""
    planned_intensity, planned_load = estimate(workout)
    steps, start = [], 0
    for step in workout.steps:
        steps.append({
            "start_s": start,
            "seconds": step.seconds,
            "start_pct": round(step.start * 100, 1),
            "end_pct": round(step.end * 100, 1),
            "zone": zone_for((step.start + step.end) / 2),
            "label": step.label,
            "watts": (f"{round(step.start * ftp)}–{round(step.end * ftp)} W" if step.start != step.end
                      else f"{round(step.start * ftp)} W") if ftp else None,
            "description": _describe(step, ftp),
        })
        start += step.seconds
    return {
        "key": workout.key,
        "name": workout.name,
        "category": workout.category,
        "summary": workout.summary,
        "purpose": workout.purpose,
        "seconds": workout.seconds,
        "duration": units.format_duration(workout.seconds),
        "planned_intensity": round(planned_intensity, 2),
        "planned_load": round(planned_load),
        "ftp": ftp,
        "steps": steps,
        "outline": _outline(workout),
        "library_version": LIBRARY_VERSION,
    }


def _describe(step: Step, ftp: int | None) -> str:
    length = units.format_duration(step.seconds)
    if step.start == step.end:
        target = f"{round(step.start * 100)}% FTP" + (f" ({round(step.start * ftp)} W)" if ftp else "")
    else:
        target = f"{round(step.start * 100)}→{round(step.end * 100)}% FTP" + (
            f" ({round(step.start * ftp)}→{round(step.end * ftp)} W)" if ftp else "")
    return f"{step.label}: {length} at {target}"


def _outline(workout: Workout) -> list[str]:
    """Readable step list with repeats collapsed, e.g. '8 × (40 s on, 20 s off)'."""
    lines: list[str] = []
    steps = list(workout.steps)
    i = 0
    while i < len(steps):
        # Find the shortest pattern (1 or 2 steps) repeated from here.
        for width in (2, 1):
            pattern = steps[i:i + width]
            if len(pattern) < width:
                continue
            count = 1
            while steps[i + count * width:i + (count + 1) * width] == pattern:
                count += 1
            if count > 1:
                inner = ", ".join(f"{units.format_duration(s.seconds)} at {round(s.start * 100)}%" for s in pattern)
                lines.append(f"{count} × ({inner})")
                i += count * width
                break
        else:
            s = steps[i]
            pct = f"{round(s.start * 100)}%" if s.start == s.end else f"{round(s.start * 100)}→{round(s.end * 100)}%"
            lines.append(f"{s.label}: {units.format_duration(s.seconds)} at {pct}")
            i += 1
    return lines

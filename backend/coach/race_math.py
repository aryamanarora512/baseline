"""What an athlete's race targets mean in numbers, worked out by code so a reply never
has to invent them.

"A sub-4:30 Ironman bike split" becomes 180.2 km at 40.0 km/h. "A 2:50 marathon" becomes
4:02 per km. A time the athlete already did ("I ran a 3:05 marathon last spring") is a result,
kept apart from the targets. A time with no distance or unit, such as "my pace was 4:34", is
reported as ambiguous rather than guessed. Everything here reads only the athlete's own words.
"""

import re
from dataclasses import dataclass, field

KM_PER_MILE = 1.609344

# Leg distances in km. Triathlon legs follow the standard race distances.
EVENTS = {
    "ironman": ("Ironman", {"swim": 3.8, "bike": 180.2, "run": 42.2}),
    "70.3": ("70.3 (half Ironman)", {"swim": 1.9, "bike": 90.0, "run": 21.1}),
    "olympic": ("Olympic-distance triathlon", {"swim": 1.5, "bike": 40.0, "run": 10.0}),
    "sprint": ("sprint triathlon", {"swim": 0.75, "bike": 20.0, "run": 5.0}),
    "marathon": ("marathon", {"run": 42.195}),
    "half_marathon": ("half marathon", {"run": 21.0975}),
    "10k": ("10k", {"run": 10.0}),
    "5k": ("5k", {"run": 5.0}),
}
TRIATHLONS = {"ironman", "70.3", "olympic", "sprint"}

EVENT_WORDS = [
    ("70.3", r"\b70\.3\b|\bhalf[- ]?iron\s?man\b|\bhalf[- ]?ironman\b"),
    ("ironman", r"\b(full[- ])?iron\s?man\b|\b140\.6\b"),
    ("olympic", r"\bolympic(?:[- ]distance)?\s+(?:tri|triathlon)\b"),
    ("sprint", r"\bsprint\s+(?:tri|triathlon)\b"),
    ("half_marathon", r"\bhalf[- ]marathon\b"),
    ("marathon", r"\bmarathon\b"),
    ("10k", r"\b10\s?k\b"),
    ("5k", r"\b5\s?k\b"),
]
LEG_WORDS = {
    "bike": re.compile(r"\b(bike|biking|ride|riding|cycl\w*)\b"),
    "run": re.compile(r"\b(run|running|marathon)\b"),
    "swim": re.compile(r"\b(swim\w*)\b"),
}
TIME = re.compile(r"(?:\bsub[- ]?|\bunder\s+|\bbelow\s+|\bin\s+)?(?<![\d:.])(\d{1,2}):(\d{2})(?::(\d{2}))?(?![\d:])")
PACE_UNIT = re.compile(r"/\s?(km|k|mi|mile|100\s?m?)\b|\bper\s+(km|kilometre|kilometer|k|mile|mi|100\s?m?)\b|\bmin(?:ute)?s?/(km|mi)\b")
PACE_WORD = re.compile(r"\bpace\b")
# Words that make a time something already done, not something to aim for.
PAST = re.compile(r"\b(ran|raced|rode|swam|did|finished|clocked|managed|last (year|spring|summer|fall|autumn|winter|month|season|week|time)|"
                  r"pb|pr|personal best|best time|my time was|previous(ly)?|used to)\b")
# Where a clause ends: a sentence stop (not the dot in "70.3"), a comma, "and", or "but".
CLAUSE_END = re.compile(r"[!?;]|\.(?!\d)|,\s|\s(?:and|but)\s")
# Speeds and paces that a target can sensibly mean, so "4:30" over 180 km reads as hours.
PLAUSIBLE = {"bike": (12.0, 60.0), "run": (2.4, 15.0), "swim": (0.9, 4.0)}  # km/h for bike, min/km for run, min/100 m for swim


@dataclass
class Target:
    leg: str
    seconds: int
    written: str
    event: str | None
    distance_km: float | None


@dataclass
class RaceReading:
    event: str | None = None
    targets: list[Target] = field(default_factory=list)
    results: list[Target] = field(default_factory=list)  # times already done, which show current fitness
    ambiguous: list[str] = field(default_factory=list)  # times written without enough to know what they mean


def _clock(seconds: float, *, hours: bool) -> str:
    seconds = round(seconds)
    if hours:
        return f"{seconds // 3600}:{seconds % 3600 // 60:02d}"
    return f"{seconds // 60}:{seconds % 60:02d}"


def _event_in(lowered: str) -> str | None:
    found = [(m.start(), key) for key, pattern in EVENT_WORDS for m in [re.search(pattern, lowered)] if m]
    keys = {key for _, key in found}
    # In a triathlon, "marathon" is the run leg, not a race of its own.
    for tri in ("70.3", "ironman", "olympic", "sprint"):
        if tri in keys:
            return tri
    return min(found)[1] if found else None


def _leg_near(lowered: str, start: int, end: int, event: str | None) -> str | None:
    window_after, window_before = lowered[end:end + 40], lowered[max(0, start - 30):start]
    best = None
    for leg, pattern in LEG_WORDS.items():
        for text, offset in ((window_after, 0), (window_before[::-1], 1)):
            source = window_after if offset == 0 else window_before
            match = pattern.search(source)
            if match:
                distance = match.start() if offset == 0 else len(source) - match.end()
                if best is None or distance < best[0]:
                    best = (distance, leg)
    if best:
        return best[1]
    if event and event not in TRIATHLONS:
        return "run"
    return None


def _seconds(match: re.Match, leg: str, distance: float | None) -> int | None:
    a, b, c = match.group(1), match.group(2), match.group(3)
    if c is not None:
        return int(a) * 3600 + int(b) * 60 + int(c)
    as_hours, as_minutes = int(a) * 3600 + int(b) * 60, int(a) * 60 + int(b)
    if distance is None:
        return None
    for candidate in (as_hours, as_minutes):
        low, high = PLAUSIBLE[leg]
        value = (distance / (candidate / 3600)) if leg == "bike" else (candidate / 60 / distance if leg == "run" else candidate / 60 / (distance * 10))
        if low <= value <= high:
            return candidate
    return None


def _clause_around(lowered: str, start: int, end: int) -> str:
    left = max((m.end() for m in CLAUSE_END.finditer(lowered, 0, start)), default=0)
    right = next((m.start() for m in CLAUSE_END.finditer(lowered, end)), len(lowered))
    return lowered[left:right]


def read(text: str) -> RaceReading:
    lowered = text.lower().replace("’", "'")
    reading = RaceReading(event=_event_in(lowered))
    for match in TIME.finditer(lowered):
        leg = _leg_near(lowered, match.start(), match.end(), reading.event)
        clause = lowered[max(0, match.start() - 30):match.end() + 30]
        if PACE_WORD.search(clause) and not PACE_UNIT.search(clause):
            reading.ambiguous.append(match.group(0).strip())
            continue
        if PACE_UNIT.search(lowered[match.end():match.end() + 12]):
            continue  # a pace with its unit is already clear and needs no working out
        clause = _clause_around(lowered, match.start(), match.end())
        past = bool(PAST.search(clause))
        event = reading.event
        if past:
            # "I ran a 3:05 marathon" is a marathon of its own, even when the goal is an Ironman.
            named = _event_in(clause)
            if named and named not in TRIATHLONS:
                event, leg = named, "run"
        distance = EVENTS[event][1].get(leg) if event and leg else None
        seconds = _seconds(match, leg, distance) if leg else None
        if seconds is None:
            reading.ambiguous.append(match.group(0).strip())
            continue
        written = f"{match.group(1)}:{match.group(2)}" + (f":{match.group(3)}" if match.group(3) else "")
        (reading.results if past else reading.targets).append(Target(leg, seconds, written, event, distance))
    return reading


def _worked_out(target: Target, miles: bool) -> str:
    hours = target.seconds / 3600
    if target.leg == "bike":
        speed = target.distance_km / hours
        return (f"A {target.written} bike split over {target.distance_km} km means averaging {speed:.1f} km/h"
                + (f" ({speed / KM_PER_MILE:.1f} mph)." if miles else "."))
    if target.leg == "run":
        per_km = target.seconds / target.distance_km
        return (f"A {target.written} run over {target.distance_km} km means {_clock(per_km, hours=False)} per km"
                f" ({_clock(per_km * KM_PER_MILE, hours=False)} per mile).")
    per_100 = target.seconds / (target.distance_km * 10)
    return f"A {target.written} swim over {target.distance_km} km means {_clock(per_100, hours=False)} per 100 m."


def facts(reading: RaceReading, *, miles: bool = False) -> list[str]:
    """Plain sentences for a model to work from, every number already worked out."""
    lines = []
    if reading.event:
        name, legs = EVENTS[reading.event]
        if reading.event in TRIATHLONS:
            lines.append(f"The race named is an {name}: swim {legs['swim']} km, bike {legs['bike']} km, run {legs['run']} km. "
                         "Targets for different legs of it belong to one race: don't ask the athlete to choose between them.")
        else:
            lines.append(f"The race named is a {name} ({legs['run']} km).")
    for target in reading.targets:
        if target.distance_km is not None:
            lines.append(_worked_out(target, miles))
    for result in reading.results:
        if result.distance_km is not None:
            lines.append("A result the athlete already has, not a target: " + _worked_out(result, miles)[0].lower()
                         + _worked_out(result, miles)[1:] + " It shows where their fitness is now.")
    legs = {t.leg: t for t in reading.targets if t.distance_km}
    if reading.event in TRIATHLONS and "bike" in legs and "run" in legs:
        together = legs["bike"].seconds + legs["run"].seconds
        lines.append(f"The bike and run targets add up to {_clock(together, hours=True)}, before the swim and transitions. "
                     "The bike is ridden first, so how hard it's ridden decides how fresh the legs are for the run.")
    if reading.targets:
        lines.append("To judge targets like these, the most useful things to know are which race and when, and recent race "
                     "results or long sessions that show the athlete's current fitness.")
    for written in reading.ambiguous:
        lines.append(f"The athlete wrote {written} without enough to know what it measures: it could be a pace per km or per mile, "
                     "or a finish time, and the activity or distance may be unclear. Don't assume which, and don't judge it until they say.")
    return lines

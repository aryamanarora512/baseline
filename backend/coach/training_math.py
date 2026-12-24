"""The numbers behind lifting and FTP advice, worked out by code (decision 063).

The coach's model explains, chooses, and asks. It doesn't calculate: a sentence with a number
that isn't in its facts is taken out (coach/dialogue.py). So when an athlete asks how to get
a stronger squat or a higher FTP, this works out what a coach would from their numbers:
- From a lift ("I squat 100 kg for 5", or their best logged set): an estimated one-rep max
  by the app's own formula (Epley, training/strength.py), and the weights for sets of 4–6
  and 6–8 that leave about 2 reps in reserve, as Baseline's lifts do.
- From an FTP (said in the conversation, or saved): the watt ranges of the zones the planner
  uses (training/plan_templates.py), and how its sweet-spot, threshold, and 4 × 4 sessions
  grow, with what an athlete needs before each one suits them.
- When a number is missing, a fact says so, so the model asks for it instead of guessing.

Every rule here is one the planner already uses, so what the coach says and what a plan
would schedule agree.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from training import plan_templates, strength
from training.exercises import EXERCISES
from training.models import StrengthSet

IN_RESERVE = 2  # reps left at the end of a set (library: lifting.strength_vs_size, "In Baseline")
HEAVY = (4, 6)  # plan_templates: lift_heavy and lift_endurance
LOGGED_WINDOW = timedelta(weeks=8)

# How an athlete names a lift, and the catalog key when the catalog has it.
LIFTS = [
    ("front squat", r"front squats?", None),
    ("squat", r"(?:back |barbell )?squat(?:s|ting)?", "squat"),
    ("bench press", r"bench(?:ing)?(?: press(?:ing)?)?", "bench_press"),
    ("Romanian deadlift", r"romanian deadlifts?|\brdls?\b", "romanian_deadlift"),
    ("deadlift", r"(?<!romanian )deadlift(?:s|ing)?", None),
    ("overhead press", r"(?:overhead|shoulder|military) press(?:ing)?|\bohp\b", "shoulder_press"),
    ("row", r"(?:barbell |bent[- ]over )?rows?(?!\w)", "row"),
]
LIFT = re.compile(r"\b(" + "|".join(f"(?:{pattern})" for _, pattern, _ in LIFTS) + r")\b", re.IGNORECASE)
STRENGTH_WORDS = re.compile(r"\b(stronger|strength|lift(?:s|ing)?|1 ?rm|one[- ]rep max|weights)\b", re.IGNORECASE)
FTP_WORDS = re.compile(r"\b(ftp|functional threshold|threshold power|watts?|power)\b", re.IGNORECASE)
RIDE_GOAL = re.compile(r"\b(bike|cycling|cyclist|ride|riding)\b[^.?!]{0,40}\b(faster|stronger|improve|better|fitter|raise|build)\b|"
                       r"\b(faster|stronger|improve|better|fitter|raise|build)\b[^.?!]{0,40}\b(bike|cycling|ride|riding)\b",
                       re.IGNORECASE)

SENTENCE = re.compile(r"[!?;\n]|\.(?!\d)")
CLAUSE = re.compile(r",\s|\s(?:and|but|while|plus)\s", re.IGNORECASE)
UNIT = r"(kgs?|kilos?|kilograms?|lbs?|pounds?)"
WEIGHT = re.compile(rf"(?<![\d.])(\d{{2,3}}(?:\.\d+)?)\s*{UNIT}?(?![\d])(?!\s*(?:w|watts?|min|minutes|km|mi|miles|bpm|%)\b)", re.IGNORECASE)
SETS_BY_REPS = re.compile(r"(?<![\d.])(\d{1,2})\s*[x×]\s*(\d{1,2})(?![\d.]|\s*(?:kg|lb|kilo|pound))", re.IGNORECASE)
REPS = [re.compile(p, re.IGNORECASE) for p in (
    r"(?<![\d.])(\d{1,2})\s*[x×]\s*(?=\d{2,3}(?:\.\d+)?\s*(?:kgs?|kilos?|lbs?|pounds?)?\b)",  # 5 × 100 kg
    r"[x×*]\s*(\d{1,2})\b(?!\s*(?:kg|lb|kilo|pound))",
    r"\bfor\s+(\d{1,2})\b(?!\s*(?:kg|lb|kilo|pound|min|minute|sec|second|week|day|hour|month|year))",
    r"\b(\d{1,2})\s*(?:reps?|repetitions)\b",
    r"\bfor\s+(a\s+)?(single|double|triple)\b",
)]
WORD_REPS = {"single": 1, "double": 2, "triple": 3}
MAX_WORDS = re.compile(r"\b(1\s?rm|one[- ]rep(?:etition)?[- ]max|max(?:imum)?|pr|pb|personal (?:best|record))\b", re.IGNORECASE)
FTP_SAID = re.compile(r"\bftp\b[\s:=~]*(?:(?:is|of|at|was|around|about|roughly|currently|now|sits|right)\s+){0,4}~?(\d{2,3})\s*(?:w|watts?)?\b|"
                      r"\b(\d{2,3})\s*(?:w|watts?)\s+ftp\b", re.IGNORECASE)


@dataclass(frozen=True)
class LiftSaid:
    lift: str  # how Baseline names it
    key: str | None  # the catalog key, when there is one
    weight_kg: float | None
    reps: int | None
    unit: str  # what the athlete used, or their app's unit when they gave none
    unit_assumed: bool
    quote: str


def _clauses(text: str) -> list[tuple[str, str | None]]:
    """Each clause with the lift it's about: the one it names, or else the one named earlier
    in the same sentence ("I've squatted for years, my best is 100 kg for 5")."""
    out = []
    for sentence in SENTENCE.split(text):
        named = None
        for clause in CLAUSE.split(sentence):
            clause = clause.strip()
            if not clause:
                continue
            match = LIFT.search(clause)
            if match:
                named = match.group(1)
            elif FTP_WORDS.search(clause) or re.search(r"\b(weigh|body ?weight|run|ride|swim)\b", clause, re.IGNORECASE):
                named = None  # a clause about something else ends the lift's sentence
            out.append((clause, named))
    return out


def _lift_name(match: str) -> tuple[str, str | None]:
    for name, pattern, key in LIFTS:
        if re.fullmatch(pattern, match, re.IGNORECASE):
            return name, key
    return match.lower(), None


def _unit(word: str | None) -> str | None:
    if not word:
        return None
    return "lb" if word.lower().startswith(("lb", "pound")) else "kg"


def read_lifts(text: str, default_unit: str = "kg") -> list[LiftSaid]:
    """The lifts the athlete gave numbers for, one per lift (the last one said wins)."""
    units_named = {_unit(m.group(2)) for m in WEIGHT.finditer(text) if m.group(2)}
    found: dict[str, LiftSaid] = {}
    for clause, named in _clauses(text):
        if not named:
            continue
        name, key = _lift_name(named)
        reps = None
        rest = clause
        sets_reps = SETS_BY_REPS.search(clause)
        if sets_reps and int(sets_reps.group(1)) <= 10:
            reps = int(sets_reps.group(2))
            rest = clause[:sets_reps.start()] + " " + clause[sets_reps.end():]
        else:
            for pattern in REPS:
                match = pattern.search(clause)
                if match:
                    value = match.group(match.lastindex)
                    reps = WORD_REPS.get(value.lower(), None) if not value.isdigit() else int(value)
                    rest = clause[:match.start()] + " " + clause[match.end():]
                    break
        weights = [m for m in WEIGHT.finditer(rest) if 20 <= float(m.group(1)) <= 600]
        if not weights:
            continue
        with_unit = [m for m in weights if m.group(2)]
        weight = (with_unit or weights)[0]
        if reps is None and MAX_WORDS.search(clause):
            reps = 1
        unit = _unit(weight.group(2))
        assumed = unit is None
        if assumed:
            unit = next(iter(units_named)) if len(units_named) == 1 else default_unit
        value = float(weight.group(1))
        if name in found and found[name].reps and not reps:
            continue  # a complete reading isn't replaced by a weight alone
        found[name] = LiftSaid(name, key, strength.to_kg(value, unit), reps if reps and 1 <= reps <= 30 else None,
                               unit, assumed, clause[:160])
    return list(found.values())


def read_ftp(text: str) -> int | None:
    """An FTP the athlete stated, in watts."""
    for match in FTP_SAID.finditer(text):
        watts = int(match.group(1) or match.group(2))
        if 80 <= watts <= 500:
            return watts
    return None


def logged_lifts(user, today: date) -> dict[str, tuple[float, int, date]]:
    """Each catalog lift's best logged set in the last 8 weeks, by estimated max:
    (kilograms, reps, day). Sets of more than 10 reps are left out, as the app's own
    estimate leaves them out."""
    best: dict[str, tuple[float, float, int, date]] = {}
    sets = StrengthSet.objects.filter(activity__owner=user, activity__started_at__date__gte=today - LOGGED_WINDOW)
    for key, kg, reps, started in sets.values_list("exercise", "weight_kg", "reps", "activity__started_at"):
        estimate = strength.estimated_one_rep_max(kg, reps)
        if key not in EXERCISES or EXERCISES[key].bodyweight or estimate is None:
            continue
        if key not in best or estimate > best[key][0]:
            best[key] = (estimate, kg, reps, started.date())
    return {key: (kg, reps, day) for key, (_, kg, reps, day) in best.items()}


# Facts -----------------------------------------------------------------------------

def _shown(kg: float, unit: str) -> str:
    value = strength.from_kg(kg, unit)
    step = 5 if unit == "lb" else 2.5
    return f"{round(value / step) * step:g} {unit}"


def _working(e1rm_kg: float, reps: int) -> float:
    """The weight for a set of `reps` that leaves IN_RESERVE in the tank, by Epley."""
    return e1rm_kg / (1 + (reps + IN_RESERVE) / 30)


def _helpers(key: str | None) -> str | None:
    """What Baseline's own gym sessions pair the lift with, among exercises that train the same
    muscles, most often paired first. This is the plans' choice, not a ranking from research."""
    if key not in EXERCISES:
        return None
    lift = EXERCISES[key]
    muscles = set(lift.primary) | set(lift.secondary)
    paired: dict[str, int] = {}
    for session in plan_templates.LIFTS["full_gym"].values():
        if key in session:
            for other in session:
                if other != key and set(EXERCISES[other].primary) & muscles:
                    paired[other] = paired.get(other, 0) + 1
    ranked = sorted(paired, key=lambda k: (-len(set(EXERCISES[k].primary) & set(lift.primary)), -paired[k], k))[:3]
    where = "Baseline's gym sessions pair the {name} with"
    if not ranked:  # no session pairs it with anything similar: the catalog's exercises for the same muscles
        ranked = sorted((e.key for e in EXERCISES.values() if e.key != key and set(e.primary) & muscles),
                        key=lambda k: (-len(set(EXERCISES[k].primary) & set(lift.primary)), k))[:3]
        where = "Exercises in Baseline's catalog for the same muscles as the {name}"
    if not ranked:
        return None
    name = _display(lift.name.split(" (")[0])
    parts = [f"{EXERCISES[k].name} ({', '.join(m.lower() for m in EXERCISES[k].primary)})" for k in ranked]
    return (where.format(name=name) + ": " + "; ".join(parts) + f". For a stronger {name}, name the {name} itself "
            f"first, then one or two of these as supporting work, saying what each adds.")


def _display(name: str) -> str:
    """A lift's name inside a sentence: lower case, except the names of places and people."""
    return name if name.startswith("Romanian") else name.lower()


def lift_facts(lift: str, key: str | None, kg: float | None, reps: int | None, unit: str, *, where: str) -> list[str]:
    name = _display(lift)
    if kg is None:
        return []
    if reps is None:
        return [f"{where} {name} {_shown(kg, unit)}, but not for how many reps. A weight without reps can't be turned into "
                f"working weights: ask how many reps that was (or whether it's a one-rep max)."]
    estimate = strength.estimated_one_rep_max(kg, reps)
    if estimate is None:
        return [f"{where} {name} {_shown(kg, unit)} × {reps}. Sets of more than {strength.E1RM_MAX_REPS} reps don't give a "
                f"reliable one-rep max, so ask for a heavier set of 10 or fewer before giving weights."]
    low, high = HEAVY
    plain_low, plain_high = strength.REP_RANGE
    lines = [
        f"{where} {name} {_shown(kg, unit)} × {reps}. Estimated one-rep max: about {_shown(estimate, unit)} "
        f"(Epley's formula, weight × (1 + reps ÷ 30), as the app uses). It's an estimate, not a tested max.",
        f"Working weights from that, leaving about {IN_RESERVE} reps in reserve as Baseline's lifts do: sets of {low}–{high} at about "
        f"{_shown(_working(estimate, high), unit)} to {_shown(_working(estimate, low), unit)} (heavier, for strength); sets of "
        f"{plain_low}–{plain_high} at about {_shown(_working(estimate, plain_high), unit)} to {_shown(_working(estimate, plain_low), unit)}. "
        f"80% of the estimated max is {_shown(0.8 * estimate, unit)}.",
    ]
    if key in EXERCISES:
        step = strength._load_step(EXERCISES[key], unit)
        lines.append(f"How Baseline progresses a lift: one more rep each session at the same weight; at the top of the range, add "
                     f"{step:g} {unit} and drop back to the bottom of the range.")
    return lines


def _ladder(name: str, ladder, needs: str) -> str:
    first, last = ladder[0], ladder[-1]
    return f"{name}: starts at {first.repeats} × {first.on} min and grows over the weeks to {last.repeats} × {last.on} min. {needs}"


def ftp_facts(ftp: int | None, *, said: bool) -> list[str]:
    if not ftp:
        return ["No FTP is known. Watt targets need one: ask whether they know their FTP, and if they don't, suggest a 20-minute "
                "or ramp test. Until then, describe effort by feel, not watts."]
    def band(share: tuple[float, float]) -> str:
        return f"{round(share[0] * ftp)}–{round(share[1] * ftp)} W ({round(share[0] * 100)}–{round(share[1] * 100)}% of FTP)"
    where = "The athlete said their FTP is" if said else "Their saved FTP is"
    return [
        f"{where} {ftp} W. Baseline's zones from it: easy endurance (zone 2) {band(plan_templates.ZONE_2)}; tempo "
        f"{band(plan_templates.TEMPO)}; sweet spot {band(plan_templates.SWEET_SPOT)}; threshold {band(plan_templates.THRESHOLD)}; "
        f"VO2max efforts {band(plan_templates.VO2)}.",
        "Baseline's FTP-building rides: " + " ".join([
            _ladder("sweet spot", plan_templates.SWEET_SPOT_LADDER, "Needs some riding experience and an FTP."),
            _ladder("threshold", plan_templates.THRESHOLD_RIDE_LADDER, "Needs about 3 sessions a week lately."),
            _ladder("4 × 4 intervals", plan_templates.FOUR_BY_FOUR_RIDE_LADDER,
                    "Only for experienced riders doing about 4 sessions a week, never next to another hard day."),
        ]) + " Easy endurance riding makes up most of the rest.",
    ]


def facts(said: str, *, user=None, today: date | None = None, saved_ftp: int | None = None, unit: str = "kg") -> list[str]:
    """Facts for whatever the conversation is about: lifts, FTP, or both. Nothing when it's
    about neither."""
    lines: list[str] = []
    stated = read_lifts(said, unit)
    named = {m.group(1) for m in LIFT.finditer(said)}
    wants_lifts = bool(named) or bool(STRENGTH_WORDS.search(said))
    if wants_lifts:
        logged = logged_lifts(user, today) if user is not None and today else {}
        covered = set()
        for lift in stated:
            where = "The athlete said:"
            if lift.unit_assumed:
                where = f"The athlete gave no unit, so this assumes {lift.unit}, the unit their app uses. They said:"
            lines += lift_facts(lift.lift, lift.key, lift.weight_kg, lift.reps, lift.unit, where=where)
            covered.add(lift.key or lift.lift)
        for match in named:
            name, key = _lift_name(match)
            if (key or name) in covered:
                continue
            covered.add(key or name)
            if key in logged:
                kg, reps, day = logged[key]
                lines += lift_facts(name, key, kg, reps, unit, where=f"From their log, their best recent set ({day:%B} {day.day}):")
                lines.append(f"That {name} number is from their log. Check it's still current before relying on it.")
            else:
                lines.append(f"The athlete hasn't given a current {name} (a weight and how many reps). Working weights need it: "
                             f"ask for a recent hard set. Until then, describe sets, reps, and effort without weights.")
        if named:
            for match in named:
                helper = _helpers(_lift_name(match)[1])
                if helper and helper not in lines:
                    lines.append(helper)
    ftp_said = read_ftp(said)
    if ftp_said or FTP_WORDS.search(said) or RIDE_GOAL.search(said):
        lines += ftp_facts(ftp_said or saved_ftp, said=bool(ftp_said))
    if wants_lifts and (ftp_said or FTP_WORDS.search(said) or RIDE_GOAL.search(said)):
        lines.append("When lifting and riding are both trained: Baseline's plans avoid lifting the day before a hard or long "
                     "session, because heavy lower-body work can leave the legs tired for a key ride.")
    return lines

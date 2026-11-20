"""Reads the open answer at the end of onboarding: what the athlete wants, in their own words.

Rules or a language model fill in the same fixed form, a `Reading`. The model never writes
to the athlete and decides nothing by itself. Each field it fills has to come with the
athlete's own words, and those words have to really be in what they wrote and back up the
field (a date's month, a session's length). Otherwise the field is dropped. Safety comes from
rules alone. Nothing here is saved: onboarding.py turns a reading into a setup that the
athlete checks first.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import understanding
from .understanding import FASTER, FURTHER, SPORT_WORDS, STRONGER_ON_BIKE, mentioned_minutes

CONFIG = Path(__file__).parent / "config"
SPORTS = ("running", "cycling", "strength", "swimming")
AIMS = ("faster", "further", "stronger", "keep", "drop")
TIMES = ("morning", "midday", "evening")
TOPICS = ("weight_loss", "nutrition", "sleep", "other")
WEEKDAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MAX_QUOTE = 160
MAX_YEARS_AHEAD = 3


@dataclass(frozen=True)
class Goal:
    sport: str
    aim: str  # faster, further, stronger, keep, or drop
    main: bool
    quote: str | None


@dataclass
class Reading:
    goals: list[Goal] = field(default_factory=list)
    event_date: date | None = None
    event_month: tuple[int, int] | None = None  # (year, month) when they gave no day
    event_quote: str | None = None
    time_of_day: str | None = None
    time_quote: str | None = None
    unavailable: tuple[int, ...] = ()
    days_quote: str | None = None
    longest_minutes: int | None = None
    longest_quote: str | None = None
    other: list[tuple[str, str]] = field(default_factory=list)  # (topic, quote)
    read_by: str = "rules"
    dropped: int = 0  # fields a model filled that didn't pass the checks


# The athlete's words ---------------------------------------------------------------

def _lower(text: str) -> str:
    return text.lower().replace("’", "'").replace("‘", "'")


def sentences(text: str) -> list[str]:
    """Split where a sentence ends, so "70.3" or "3:30" stays whole."""
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n+", text) if s.strip()]


def _shown(quote: str) -> str:
    quote = quote.strip(" ,;:")
    if len(quote) <= MAX_QUOTE:
        return quote
    return quote[:MAX_QUOTE].rsplit(" ", 1)[0] + "…"


def found_in(quote, text: str) -> str | None:
    """The quote as the athlete wrote it, or None when they didn't write it."""
    if not isinstance(quote, str):
        return None
    words = re.findall(r"\S+", _lower(quote).strip(" .,!?;:\"'"))
    if not words:
        return None
    pattern = r"\s+".join(re.escape(w).replace("'", "['’‘]") for w in words)
    match = re.search(pattern, text, re.IGNORECASE)
    return _shown(match.group(0)) if match else None


# A colon or comma between digits is part of a number ("4:30", "1,500"), not a break.
CLAUSE_BREAK = re.compile(r"(?<!\d)[,:]|[,:](?!\d)|;|\s(?:and|but|so|though|although|because|while|then)\s", re.IGNORECASE)


def clause_with(sentence: str, pattern: re.Pattern) -> str:
    """The part of a sentence, between commas and joining words, where the pattern matches,
    so a quote is the athlete's few words rather than a whole paragraph."""
    for clause in CLAUSE_BREAK.split(sentence):
        if pattern.search(_lower(clause)):
            return _shown(clause.strip(" .!?"))
    return _shown(sentence)


def _sentence_with(quote: str, text: str) -> str:
    for sentence in sentences(text):
        if _lower(quote.rstrip("…")) in _lower(sentence):
            return sentence
    return quote


# What counts as evidence -----------------------------------------------------------

SWIM = re.compile(r"\b(swim\w*|pool|open water)\b")
TRIATHLON = re.compile(r"\b(tri|triathlons?|triathlete|ironman|70\.3|half iron\w*)\b")
DUATHLON = re.compile(r"\bduathlons?\b")
STRENGTH_MORE = re.compile(r"\b(bench\w*|press\w*|pull-?ups?|lifts?|powerlift\w*)\b")
SPORT_EVIDENCE = {sport: re.compile(pattern) for sport, pattern in SPORT_WORDS}
SPORT_EVIDENCE["swimming"] = SWIM

FASTER_MORE = re.compile(FASTER.pattern + r"|\bsub[- ]?\d|\bbreak(ing)? \d|\bbeat\w*\b|\bunder \d|\bquick\w*|\bclimb\w*|\bsplits?\b")
FURTHER_MORE = re.compile(FURTHER.pattern + r"|\b(finish\w*|first|stamina|go long|without stopping|non-?stop|the whole way|"
                                            r"work up to|build up to)\b")
KEEP = re.compile(r"\b(keep|still|maintain\w*|hold on to|carry on|continue|keep up|ticking over|not lose)\b")
DROP = re.compile(r"\b(don'?t|do not|no longer|never) (really )?(want to|wanna|like to|plan to|enjoy)\b[^.!?]{0,20}\b(any ?more)\b|"
                  r"\b(stop|quit|give up|drop)(ping)? (running|riding|cycling|lifting|the gym)\b")
NEGATED = re.compile(r"\b(don'?t|do not|no longer|not|never|hate|without)\b")
WANT = re.compile(r"\b(want|wanna|like to|love to|hope|hoping|goal|aim|trying|try to|plan to|planning|get better|improve\w*|"
                  r"build|train(ing)? for|work(ing)? (on|toward)|signed up|entered|focus|priority|need to|increase)\b")
# Naming an event is wanting something from it, even without "I want".
RACE = re.compile(r"\b(race|racing|marathon|5k|10k|event|tri|triathlon|ironman|70\.3|fondo|sportive|century|competition|ultra|"
                  r"duathlon|charity|signed up|entered|registered)\b")
PRIORITY = re.compile(r"\b(main(ly)?|most(ly)?|priority|above all|focus|biggest|number one|more than anything|matters? (most|more)|"
                      r"more important|protect(ing)? my)\b")
PRIORITY_REACH = 60
STRONGER_WORDS = re.compile(r"\b(strong\w*|heav\w*|strength|pr|pb|max|bench|squat\w*|deadlift\w*|press|bodyweight|\d+ ?(kg|lbs?|pounds))\b")


def _aim_near(sport: str, lowered: str, at: int) -> str:
    if sport == "strength":
        return "stronger"
    nearby = lowered[max(0, at - 50):at + 60]
    fast, far = FASTER_MORE.search(nearby), FURTHER_MORE.search(nearby)
    return "faster" if fast and (not far or fast.start() < far.start()) else "further"


def has_aim_evidence(sport: str, aim: str, lowered: str) -> bool:
    if aim == "keep":
        return bool(KEEP.search(lowered))
    if aim == "drop":
        return bool(DROP.search(lowered) or NEGATED.search(lowered))
    if aim == "stronger":
        return bool(STRONGER_WORDS.search(lowered))
    return bool((FASTER_MORE if aim == "faster" else FURTHER_MORE).search(STRONGER_ON_BIKE.sub("riding faster", lowered)))


def mentions_sport(sport: str, lowered: str) -> bool:
    if sport in ("swimming", "cycling", "running") and TRIATHLON.search(lowered):
        return True
    if sport in ("cycling", "running") and DUATHLON.search(lowered):
        return True
    if sport == "strength" and STRENGTH_MORE.search(lowered):
        return True
    return bool(SPORT_EVIDENCE[sport].search(lowered))


# Rules -------------------------------------------------------------------------------

def _mentions(lowered: str) -> list[tuple[int, int, str]]:
    """Every place a sport is named, as (start, end, sport)."""
    found = {(m.start(), m.end(), sport) for sport, evidence in SPORT_EVIDENCE.items() for m in evidence.finditer(lowered)}
    found |= {(m.start(), m.end(), "strength") for m in STRENGTH_MORE.finditer(lowered)}
    for multi, sports in ((TRIATHLON, ("swimming", "cycling", "running")), (DUATHLON, ("cycling", "running"))):
        found |= {(m.start(), m.end(), sport) for m in multi.finditer(lowered) for sport in sports}
    return sorted(found)


def _kept_after(after: str) -> bool:
    """ "I lift four days a week and want to keep doing that": keep, unless an aim comes first."""
    after = re.split(r"\bbut\b", after)[0]
    keep = KEEP.search(after)
    return bool(keep) and not any(p.search(after[:keep.start()]) for p in (FASTER_MORE, FURTHER_MORE, STRONGER_WORDS))


def _evident_aim(sport: str, lowered: str) -> str | None:
    if sport == "strength":
        return "stronger" if STRONGER_WORDS.search(lowered) else None
    fast, far = FASTER_MORE.search(lowered), FURTHER_MORE.search(lowered)
    if fast and (not far or fast.start() < far.start()):
        return "faster"
    return "further" if far else None


def _rules_goals(text: str, picked: list[str]) -> list[Goal]:
    goals: dict[str, Goal] = {}
    for sentence in sentences(text):
        lowered = STRONGER_ON_BIKE.sub("riding faster", _lower(sentence))
        mentions = _mentions(lowered)
        wants = bool(WANT.search(lowered) or RACE.search(lowered))
        quote = _shown(sentence)
        first: dict[str, tuple[int, int]] = {}

        def said(sport: str) -> str:
            if sport in ("swimming", "cycling", "running") and TRIATHLON.search(_lower(sentence)):
                return clause_with(sentence, TRIATHLON)
            evidence = STRENGTH_MORE if sport == "strength" and not SPORT_EVIDENCE[sport].search(_lower(sentence)) else SPORT_EVIDENCE[sport]
            return clause_with(sentence, evidence) if evidence.search(_lower(sentence)) else quote

        for at, end, sport in mentions:
            first.setdefault(sport, (at, end))
        previous_end, previous_aim = 0, None
        for sport, (at, end) in sorted(first.items(), key=lambda item: item[1]):
            if sport in goals:
                previous_end, previous_aim = end, goals[sport].aim
                continue
            before = lowered[max(previous_end, at - 30):at]
            after = lowered[end:end + 40]
            aim = None
            if DROP.search(lowered) and NEGATED.search(lowered[max(0, at - 30):at]):
                aim = "drop"
            elif (KEEP.search(before) or _kept_after(after) or (previous_aim == "keep" and re.fullmatch(r"\s*(and|or|&|,)\s*", before))
                  or (sport == "strength" and not wants and not STRONGER_WORDS.search(lowered))):
                aim = "keep"
            elif not NEGATED.search(before[-12:]):
                aim = _aim_near(sport, lowered, at)
                if not wants and not has_aim_evidence(sport, aim, lowered):
                    aim = None
            if aim:
                goals[sport] = Goal(sport, aim, False, said(sport))
                previous_end, previous_aim = end, aim
        # "I want to get faster" names no sport, but if they picked only one, it's that one.
        if not mentions and len(picked) == 1 and picked[0] not in goals:
            sport = picked[0]
            aim = "keep" if KEEP.search(lowered) and not _evident_aim(sport, lowered) else _evident_aim(sport, lowered)
            if aim:
                goals[sport] = Goal(sport, aim, False, quote)

    improving = {sport for sport, goal in goals.items() if goal.aim not in ("keep", "drop")}
    votes = set()
    for sentence in sentences(text):
        lowered = STRONGER_ON_BIKE.sub("riding faster", _lower(sentence))
        candidates = [m for m in _mentions(lowered) if m[2] in improving]
        for word in PRIORITY.finditer(lowered):
            distance = lambda m: word.start() - m[1] if m[1] <= word.start() else m[0] - word.end()  # noqa: E731
            near = [m for m in candidates if 0 <= distance(m) <= PRIORITY_REACH]
            if near:
                votes.add(min(near, key=distance)[2])
    if len(votes) == 1:
        main = votes.pop()
        goals[main] = Goal(main, goals[main].aim, True, goals[main].quote)
    return list(goals.values())


MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{MONTH}\b\.?(?:,?\s+(\d{{4}}))?")
MONTH_DAY = re.compile(rf"\b{MONTH}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?")
MONTH_ONLY = re.compile(rf"\b(?:in|by|this|next|early|late|mid|end of|start of|beginning of)\s+-?\s*{MONTH}\b(?:\s+(\d{{4}}))?")
EVENT = re.compile(r"\b(race|racing|marathon|half|5k|10k|event|tri|triathlon|ironman|70\.3|fondo|sportive|century|competition|meet|"
                   r"ultra|trail|duathlon|ride|charity|signed up|entered|registered)\b")


def _month_number(name: str) -> int:
    return MONTHS[name[:3]]


def resolve_date(day: int, month: int, year: int | None, today: date) -> date | None:
    try:
        candidate = date(year or today.year, month, day)
        if year is None and candidate <= today:
            candidate = date(today.year + 1, month, day)
    except ValueError:
        return None
    return candidate if today < candidate <= date(today.year + MAX_YEARS_AHEAD, today.month, min(today.day, 28)) else None


def resolve_month(month: int, year: int | None, today: date) -> tuple[int, int] | None:
    year = year or (today.year if month >= today.month else today.year + 1)
    return (year, month) if (today.year, today.month) <= (year, month) <= (today.year + MAX_YEARS_AHEAD, today.month) else None


def dates_in(lowered: str, today: date) -> tuple[date | None, tuple[int, int] | None]:
    for pattern, day_group, month_group in ((DAY_MONTH, 1, 2), (MONTH_DAY, 2, 1)):
        found = pattern.search(lowered)
        if found:
            year = int(found.group(3)) if found.group(3) else None
            if year is None and re.search(r"\bnext year\b", lowered):
                year = today.year + 1
            day = resolve_date(int(found.group(day_group)), _month_number(found.group(month_group)), year, today)
            if day:
                return day, None
    found = MONTH_ONLY.search(lowered)
    if found:
        year = int(found.group(2)) if found.group(2) else (today.year + 1 if re.search(r"\bnext year\b", lowered) else None)
        return None, resolve_month(_month_number(found.group(1)), year, today)
    return None, None


TIME_WORDS = {
    "morning": re.compile(r"\b(mornings?|before work|before class|before school|first thing|sunrise|dawn)\b"),
    "midday": re.compile(r"\b(lunch\w*|midday|mid-day|noon|middle of the day)\b"),
    "evening": re.compile(r"\b(evenings?|after work|after class|after school|at night|nights|after dinner)\b"),
}
DAY_NAME = r"(mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?|weekends?|weekdays?)"
NOT_ON = re.compile(r"\b(can'?t|cannot|can not|unable to|won'?t be able to|never|not)\b")
DAY_RANGE = rf"{DAY_NAME}(?:\s+(?:to|through|thru|-|–)\s+{DAY_NAME})?"
DAY_IS_OUT = re.compile(rf"\b{DAY_NAME}\s+(?:is|are)\s+(?:always\s+)?(?:out|busy|off|impossible|no good|a no|taken|full|slammed)\b")
BUSY_ON = re.compile(rf"\b(?:no|busy|working|work|works|away|travel\w*(?: for work)?|except|apart from|other than|but not)\s+(?:on\s+)?"
                     rf"(?:every\s+)?{DAY_RANGE}")
DAY_THEN_BUSY = re.compile(rf"\b{DAY_NAME}\s+(?:i'?m|i am|i)\s+(?:always\s+|usually\s+)?(?:working|work|busy|away|travel\w*)\b")
ONLY_DAYS = re.compile(rf"\bonly\b[^.!?]{{0,25}}?\b{DAY_NAME}")
WORK_OUT = re.compile(r"\bwork(ing|s)?\s+out\b|\bworkouts?\b")


def weekdays_named(lowered: str) -> set[int]:
    """Every weekday named, with the days between the ends of a range like "Monday to Wednesday"."""
    days = set()
    for match in re.finditer(rf"{DAY_NAME}\s+(?:to|through|thru|-|–)\s+{DAY_NAME}", lowered):
        ends = sorted(weekdays_named(match.group(1)) | weekdays_named(match.group(2)))
        if len(ends) == 2:
            days |= set(range(ends[0], ends[1] + 1))
    for name in re.findall(DAY_NAME, lowered):
        if name.startswith("weekend"):
            days |= {5, 6}
        elif name.startswith("weekday"):
            days |= {0, 1, 2, 3, 4}
        else:
            days.add(WEEKDAY_NAMES.index(name.rstrip("s") if name.rstrip("s") in WEEKDAY_NAMES else name))
    return days


def _rules_unavailable(text: str) -> tuple[set[int], str | None]:
    out, quote = set(), None
    for sentence in sentences(text):
        lowered = WORK_OUT.sub("train", _lower(sentence))
        found = set()
        for clause in re.split(r"\bbut\b|,", lowered):
            negation = NOT_ON.search(clause)
            if negation and not re.search(r"\b(not sure|not much)\b", clause):
                found |= weekdays_named(clause[negation.end():])
        for match in (*DAY_IS_OUT.finditer(lowered), *BUSY_ON.finditer(lowered), *DAY_THEN_BUSY.finditer(lowered)):
            found |= weekdays_named(match.group(0))
        # "I can only train Tuesdays and Saturdays": every other day is out.
        only = ONLY_DAYS.search(lowered)
        if only:
            named = weekdays_named(lowered[only.start():])
            found |= set(range(7)) - named if named else set()
        if found:
            out |= found
            quote = quote or _shown(sentence)
    return out, quote


LONGEST = re.compile(r"\b(no more than|not more than|no longer than|at most|max(imum)?( of)?|up to|longest|cap(ped)? at|only (have|got|get)|"
                     r"(can'?t|cannot|can not|won'?t)\b[^.!?]{0,15}\bmore than)\b")
SESSION_WORDS = re.compile(r"\b(session|at a time|in one go|ride|run|workout|a day|per day|each day|longest|in a day)\b")
# "My longest ride lately was 5 hours" says what they've done, not how long a session can be.
LONGEST_DONE = re.compile(r"\blongest\b[^.!?]{0,40}\b(was|were|has been|lately|recently|so far|ever|last (week|weekend|month|year))\b")


def describes_done(sentence: str) -> bool:
    return bool(LONGEST_DONE.search(_lower(sentence)))


def _rules_longest(text: str) -> tuple[int | None, str | None]:
    for sentence in sentences(text):
        lowered = _lower(sentence)
        found = LONGEST.search(lowered)
        if not found or describes_done(sentence):
            continue
        clause = lowered[found.start():]
        minutes = mentioned_minutes(clause)
        if minutes and 30 <= minutes <= 600 and not understanding.WEEKLY.search(clause) and SESSION_WORDS.search(lowered):
            return minutes, _shown(sentence)
    return None, None


OTHER_WORDS = {
    "weight_loss": re.compile(r"\b(lose|losing|drop|dropping|shed|shedding|cut|cutting)\b[^.!?]{0,20}\b(weight|pounds|lbs|kg|kilos|fat)\b|"
                              r"\bweight loss\b|\bget (lean|leaner|toned)\b|\btone up\b|\blose weight\b"),
    "nutrition": re.compile(r"\b(diet|nutrition|eat better|eating better|eat healthier|protein|calories|meal plan)\b"),
    "sleep": re.compile(r"\bsleep\w*\b"),
}


def read_with_rules(text: str, today: date, picked: list[str]) -> Reading:
    reading = Reading(goals=_rules_goals(text, picked))
    for sentence in sentences(text):
        lowered = _lower(sentence)
        if EVENT.search(lowered) and reading.event_date is None and reading.event_month is None:
            day, month = dates_in(lowered, today)
            if day or month:
                reading.event_date, reading.event_month = day, month
                reading.event_quote = clause_with(sentence, re.compile(rf"\b{MONTH}\b"))
        times = {key for key, pattern in TIME_WORDS.items() if pattern.search(lowered)}
        if len(times) == 1 and reading.time_of_day is None:
            reading.time_of_day = times.pop()
            reading.time_quote = clause_with(sentence, TIME_WORDS[reading.time_of_day])
        for topic, pattern in OTHER_WORDS.items():
            if pattern.search(lowered) and topic not in [t for t, _ in reading.other]:
                reading.other.append((topic, clause_with(sentence, pattern)))
    unavailable, reading.days_quote = _rules_unavailable(text)
    reading.unavailable = tuple(sorted(unavailable))
    reading.longest_minutes, reading.longest_quote = _rules_longest(text)
    return reading


# Safety never depends on a model ----------------------------------------------------

HEALTH = re.compile(r"\b(pain|painful|hurts?|hurting|hurt my|injur\w*|sprain\w*|swollen|swelling|fractur\w*|torn|tear\w* (in|my)|"
                    r"tendon\w*|tendinitis|tendonitis|shin splints?|plantar|achilles|acl|mcl|meniscus|it band|bad knees?|sore knees?|"
                    r"bad back|back problems?|knee problems?|surgery|operation|rehab\w*|physio|asthma|heart condition|"
                    r"pregnan\w*|concussion)\b")


# "My knee gets sore on long runs": a joint or a common injury spot near a word for pain.
BODY_PAIN = re.compile(r"\b(knees?|hips?|ankles?|achilles|shins?|back|shoulders?|wrists?|elbows?|neck|foot|feet|heels?|hamstrings?|"
                       r"calf|calves|groin|it band)\b[^.!?]{0,25}\b(sore|soreness|hurts?|hurting|aches?|aching|pain\w*|injur\w*|"
                       r"tight|twinge\w*|niggle\w*|flares? up|playing up|swollen)\b")


def safety_in(text: str) -> tuple[str, str] | None:
    """("urgent" or "health", their words), or None."""
    for sentence in sentences(text):
        lowered = _lower(sentence)
        if understanding.URGENT.search(lowered):
            return "urgent", _shown(sentence)
    for sentence in sentences(text):
        lowered = _lower(sentence)
        if HEALTH.search(lowered) or BODY_PAIN.search(lowered):
            return "health", _shown(sentence)
    return None


# The model ----------------------------------------------------------------------------

def _quoted(kind: dict) -> dict:
    return {"type": "object", "properties": {**kind, "quote": {"type": "string"}}, "required": [*kind, "quote"]}


SCHEMA = {
    "type": "object",
    "properties": {
        "goals": {"type": "array", "items": _quoted({"sport": {"type": "string", "enum": list(SPORTS)},
                                                     "aim": {"type": "string", "enum": list(AIMS)},
                                                     "main": {"type": "boolean"}})},
        "event_date": {"type": ["string", "null"]},
        "event_quote": {"type": ["string", "null"]},
        "time_of_day": {"type": ["string", "null"], "enum": [*TIMES, None]},
        "time_quote": {"type": ["string", "null"]},
        "unavailable_days": {"type": "array", "items": {"type": "string", "enum": list(WEEKDAY_NAMES)}},
        "days_quote": {"type": ["string", "null"]},
        "longest_session_minutes": {"type": ["integer", "null"]},
        "longest_quote": {"type": ["string", "null"]},
        "other": {"type": "array", "items": _quoted({"topic": {"type": "string", "enum": list(TOPICS)}})},
    },
    # Every quote is required, so the model has to point at the words behind each field it fills.
    "required": ["goals", "event_date", "event_quote", "time_of_day", "time_quote", "unavailable_days", "days_quote",
                 "longest_session_minutes", "longest_quote", "other"],
}
SPORT_LABELS = {"running": "running", "cycling": "cycling", "strength": "lifting"}


def prompt(today: date, picked: list[str]) -> str:
    return ((CONFIG / "onboarding.md").read_text().replace("{today}", today.isoformat())
            + "\n\nSports they picked earlier: " + ", ".join(SPORT_LABELS[s] for s in picked) + ".")


def read_with_model(model, text: str, today: date, picked: list[str]) -> Reading | None:
    """What the model made of it, keeping only what passes the checks. None when its answer
    isn't usable at all. ModelUnavailable is left for the caller."""
    answer = model.fill(prompt(today, picked), text, SCHEMA, length=500)
    if answer is None:
        return None
    return checked(answer, text, today, picked, read_by=model.name)


def _goal_from(item, text: str, picked: list[str]) -> Goal | None:
    if not isinstance(item, dict) or item.get("sport") not in SPORTS or item.get("aim") not in AIMS:
        return None
    sport, aim = item["sport"], item["aim"]
    if sport == "strength" and aim in ("faster", "further"):
        aim = "stronger"
    elif sport == "cycling" and aim == "stronger":
        aim = "faster"  # "ride stronger" is the cycling goal Baseline calls faster
    elif aim == "stronger" and sport != "strength":
        return None
    quote = found_in(item.get("quote"), text)
    if quote is None:
        return None
    lowered = _lower(_sentence_with(quote, text))
    named = mentions_sport(sport, lowered)
    if not named and not (picked == [sport] and has_aim_evidence(sport, aim, lowered)):
        return None
    if aim in ("keep", "drop") and not has_aim_evidence(sport, aim, lowered):
        return None
    if aim in ("faster", "further"):
        # Their words decide between faster and further when they only point one way.
        other = "further" if aim == "faster" else "faster"
        if has_aim_evidence(sport, other, lowered) and not has_aim_evidence(sport, aim, lowered):
            aim = other
    return Goal(sport, aim, item.get("main") is True, quote)


def _model_date(value, quote, text: str, today: date) -> tuple[date | None, tuple[int, int] | None]:
    """A date only when their own words name the same month, so a season or a guess never
    becomes a race day. Code works out the year: a model can put a date in the past."""
    if not isinstance(value, str) or quote is None:
        return None, None
    sentence = _lower(_sentence_with(quote, text))
    day, month = dates_in(sentence, today)
    if day or month:
        return day, month
    months = {_month_number(m) for m in re.findall(rf"\b{MONTH}\b", sentence)}
    written_year = re.search(r"\b(20\d\d)\b", sentence)
    year = int(written_year.group(1)) if written_year else (today.year + 1 if re.search(r"\bnext year\b", sentence) else None)
    full = re.fullmatch(r"\d{4}-(\d{2})-(\d{2})", value.strip())
    if full and int(full.group(1)) in months:
        return resolve_date(int(full.group(2)), int(full.group(1)), year, today), None
    partial = re.fullmatch(r"\d{4}-(\d{2})", value.strip())
    if partial and int(partial.group(1)) in months:
        return None, resolve_month(int(partial.group(1)), year, today)
    return None, None


def combined(rules: Reading, model: Reading) -> Reading:
    """Rules first, because they're instant and rarely wrong; the model fills only what they
    left empty. The goals come from one or the other as a whole, never a mix."""
    taken = Reading(goals=rules.goals or model.goals, read_by=rules.read_by)
    for names in (("event_date", "event_month", "event_quote"), ("time_of_day", "time_quote"), ("unavailable", "days_quote"),
                  ("longest_minutes", "longest_quote")):
        source = rules if getattr(rules, names[0]) or (len(names) == 3 and rules.event_month) else model
        for name in names:
            setattr(taken, name, getattr(source, name))
    taken.other = rules.other + [(t, q) for t, q in model.other if t not in [r for r, _ in rules.other]]
    used = (not rules.goals and model.goals) or any(getattr(taken, n) != getattr(rules, n) for n in
                                                   ("event_date", "event_month", "time_of_day", "unavailable", "longest_minutes", "other"))
    taken.read_by = f"rules+{model.read_by}" if used else "rules"
    taken.dropped = model.dropped
    return taken


def checked(answer: dict, text: str, today: date, picked: list[str], read_by: str) -> Reading:
    reading, dropped = Reading(read_by=read_by), 0
    goals = answer.get("goals") if isinstance(answer.get("goals"), list) else []
    for item in goals:
        goal = _goal_from(item, text, picked)
        if goal is None:
            dropped += 1
        elif goal.sport not in [g.sport for g in reading.goals]:
            reading.goals.append(goal)

    if answer.get("event_date"):
        quote = found_in(answer.get("event_quote"), text)
        reading.event_date, reading.event_month = _model_date(answer["event_date"], quote, text, today)
        if reading.event_date or reading.event_month:
            reading.event_quote = quote
        else:
            dropped += 1

    if answer.get("time_of_day"):
        quote = found_in(answer.get("time_quote"), text)
        if answer["time_of_day"] in TIMES and quote and TIME_WORDS[answer["time_of_day"]].search(_lower(quote)):
            reading.time_of_day, reading.time_quote = answer["time_of_day"], quote
        else:
            dropped += 1

    names = answer.get("unavailable_days") if isinstance(answer.get("unavailable_days"), list) else []
    if names:
        quote = found_in(answer.get("days_quote"), text)
        named = weekdays_named(_lower(quote)) if quote else set()
        # A range like "Monday to Wednesday" names its ends; the days between count too.
        if quote and re.search(rf"{DAY_NAME}\s+(?:to|through|thru|-|–)\s+{DAY_NAME}", _lower(quote)) and len(named) == 2:
            first, last = sorted(named)
            named = set(range(first, last + 1))
        days = {WEEKDAY_NAMES.index(n) for n in names if n in WEEKDAY_NAMES}
        if quote and ONLY_DAYS.search(_lower(_sentence_with(quote, text))):
            # "I can only train Tuesdays": the days named are the ones they can do, so only
            # the others can be out. A model that marks the named days has it backwards.
            named = set(range(7)) - weekdays_named(_lower(_sentence_with(quote, text)))
        kept = days & named
        dropped += len(days - kept)
        if kept:
            reading.unavailable, reading.days_quote = tuple(sorted(kept)), quote

    minutes = answer.get("longest_session_minutes")
    if minutes is not None:
        quote = found_in(answer.get("longest_quote"), text)
        if isinstance(minutes, int) and 30 <= minutes <= 600 and quote and mentioned_minutes(_lower(quote)) == minutes \
                and not describes_done(_sentence_with(quote, text)):
            reading.longest_minutes, reading.longest_quote = minutes, quote
        else:
            dropped += 1

    others = answer.get("other") if isinstance(answer.get("other"), list) else []
    for item in others:
        quote = found_in(item.get("quote"), text) if isinstance(item, dict) else None
        topic = item.get("topic") if isinstance(item, dict) else None
        if quote and topic in TOPICS and topic not in [t for t, _ in reading.other]:
            reading.other.append((topic, quote))
        else:
            dropped += 1
    reading.dropped = dropped
    return reading

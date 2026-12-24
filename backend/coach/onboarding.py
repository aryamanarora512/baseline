"""The first conversation with the coach, in place of the setup forms.

1. Code asks a few fixed questions (QUESTIONS), so every athlete gives the planner what it
   needs. Each has answers to tap, and `read_answer` reads a typed one with plain rules.
2. One open question. open_answer reads what they wrote, using the model if it's running,
   and `interpret` turns that into the same setup the forms produce, with what was heard
   and the athlete's own words behind each part.
3. The app shows that to the athlete, who corrects it and starts the plan. Saving goes
   through /api/profile/ and /api/training-setup/, just like the forms.

Nothing here is saved or logged. The open answer is read once and dropped, so only the
structured setup the athlete confirms is ever kept.
"""

import logging
import re
from datetime import date

from django.conf import settings

from accounts.models import MAX_AGE, MIN_AGE
from training import plan_service, plan_templates, planner
from training.models import TrainingSetup

from . import training_math, dialogue, open_answer, providers, race_math
from .open_answer import Goal, Reading
from .understanding import NUMBER_WORDS, SPORT_WORDS, mentioned_minutes

logger = logging.getLogger(__name__)

MAX_OPEN_TEXT = 2000
PLANNABLE = plan_templates.PLANNABLE_SPORTS
WEEKDAYS = planner.WEEKDAYS
GOAL_LABELS = {(o["sport"], o["kind"]): o["label"] for o in plan_service.GOAL_OPTIONS}
SPORT_NOUNS = {"running": "running", "cycling": "riding", "strength": "lifting"}
GOAL_SPORT_ORDER = {"primary": 0, "secondary": 1, "maintain": 2}

INTRO = "Hi, I'm your coach. A few quick questions first, then you can tell me what you're after in your own words."
QUESTIONS = [
    {"key": "name", "prompt": "What should I call you?", "placeholder": "Your first name", "optional": True, "options": []},
    {"key": "age", "prompt": "Good to meet you{, name}. How old are you?", "placeholder": "Your age",
     "detail": "It stays on this phone with your measurements, not on Baseline's servers.", "options": []},
    {"key": "sports", "prompt": "What do you want to train?", "multiple": True, "detail": "Pick any. Swims aren't planned yet.",
     "options": [{"value": "running", "label": "Running"}, {"value": "cycling", "label": "Cycling"},
                 {"value": "strength", "label": "Weightlifting"}]},
    {"key": "experience", "prompt": "Where are you starting from?",
     "options": [{"value": "new", "label": "Just starting", "detail": "New, or back after a long break"},
                 {"value": "some", "label": "I train regularly", "detail": "Most weeks, without a formal plan"},
                 {"value": "experienced", "label": "Years of structured training", "detail": "Comfortable with hard sessions"}]},
    {"key": "sessions", "prompt": "How many sessions do you do in a usual week right now?",
     "options": [{"value": 0, "label": "None yet"}, *({"value": n, "label": str(n)} for n in range(1, 6)),
                 {"value": 6, "label": "6 or more"}, {"value": None, "label": "Not sure"}]},
    {"key": "days", "prompt": "Which days can you usually train?", "multiple": True,
     "options": [{"value": i, "label": name[:3]} for i, name in enumerate(WEEKDAYS)]},
    {"key": "time", "prompt": "And how much time could you give it each week, at most?", "placeholder": "For example, 5 hours",
     "options": [{"value": m, "label": planner.hours_label(m)} for m in (120, 180, 240, 300, 420, 600)]},
    {"key": "equipment", "prompt": "Where do you lift?", "only_if": {"sports": "strength"},
     "options": [{"value": "full_gym", "label": "Full gym", "detail": "Barbell, bench, and rack"},
                 {"value": "dumbbells", "label": "Dumbbells", "detail": "At home or a small gym"},
                 {"value": "bodyweight", "label": "Body weight", "detail": "A pull-up bar is enough"}]},
]
OPEN_QUESTION = {
    "key": "open", "prompt": "Now tell me what you're really after.",
    "detail": "A race, a time you want to hit, what's got in the way before, any injuries. Write as much as you like.",
    "placeholder": "In your own words",
}
WITHOUT_MODEL = "My language model isn't running right now, so I can only pick out simple phrases."
MODEL_FAILED = "My language model's answer didn't make sense, so I only picked out simple phrases."
ANSWER_KEYS = [q["key"] for q in QUESTIONS]


def fill(line: str, name: str | None) -> str:
    """"{, name}" becomes ", Sam", or nothing without a name. The app fills prompts the same way."""
    return line.replace("{, name}", f", {name}" if name else "")


def model() -> providers.OllamaProvider | None:
    return providers.OllamaProvider() if settings.COACH_PROVIDER == "ollama" else None


def script(model_available: bool) -> dict:
    device = "Mac" if settings.DESKTOP else "phone"  # the Mac app runs this same script (decision 065)
    questions = [{**q, "detail": q["detail"].replace("this phone", f"this {device}")} if q.get("detail") else q for q in QUESTIONS]
    return {"intro": INTRO, "questions": questions,
            "open_question": {**OPEN_QUESTION, "note": None if model_available else WITHOUT_MODEL},
            "model_available": model_available}


# Typed answers to the fixed questions --------------------------------------------------

def _label(key: str, value) -> str:
    question = next(q for q in QUESTIONS if q["key"] == key)
    return next(o["label"] for o in question["options"] if o["value"] == value)


def _ok(value, label: str) -> dict:
    return {"ok": True, "value": value, "label": label}


def _again(question: str) -> dict:
    return {"ok": False, "ask_again": question}


def _lower(text: str) -> str:
    return text.lower().replace("’", "'").strip()


def read_name(text: str) -> dict:
    text = text.replace("’", "'").replace("‘", "'")  # the iPhone keyboard types curly apostrophes
    name = re.sub(r"(?i)^(hi|hey|hello)?[,!. ]*(i'?m|i am|it'?s|my name is|my name'?s|call me|this is)\s+", "", text.strip())
    name = re.sub(r"[.!]+$", "", name).strip()
    words = name.split()
    if not words or len(words) > 3 or not re.search(r"[^\W\d_]", name):
        return _again("Just your first name is fine. What should I call you?")
    name = " ".join(w[:1].upper() + w[1:] if w.islower() else w for w in words)[:60]
    return _ok(name, name)


TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
TEENS = {"thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}


def _number_in(lowered: str) -> int | None:
    digits = re.search(r"\b(\d{1,4})\b", lowered)
    if digits:
        return int(digits.group(1))
    tens = re.search(r"\b(" + "|".join(TENS) + r")(?:[\s-](" + "|".join(UNITS) + r"))?\b", lowered)
    if tens:
        return TENS[tens.group(1)] + (UNITS[tens.group(2)] if tens.group(2) else 0)
    teen = re.search(r"\b(" + "|".join(TEENS) + r")\b", lowered)
    return TEENS[teen.group(1)] if teen else None


def read_age(text: str, today: date) -> dict:
    number = _number_in(_lower(text))
    if number is None:
        return _again("How old are you? Just the number is fine.")
    age = today.year - number if 1900 <= number <= today.year else number  # a birth year works too
    if age < MIN_AGE:
        return {"ok": False, "blocked": True,
                "message": f"Baseline is for athletes {MIN_AGE} and over, so I can't set up a plan for you."}
    if age > MAX_AGE:
        return _again("That doesn't look right. How old are you?")
    return _ok(age, f"{age}")


SPORT_PATTERNS = {sport: re.compile(pattern) for sport, pattern in SPORT_WORDS}
SPORT_PATTERNS["strength"] = re.compile(SPORT_PATTERNS["strength"].pattern + r"|\b(weightlifting|bench|powerlift\w*)\b")
EVERYTHING = re.compile(r"\b(all of (them|it)|all three|everything|the lot)\b")


def read_sports(text: str) -> dict:
    lowered = _lower(text)
    if EVERYTHING.search(lowered):
        chosen = set(PLANNABLE)
    else:
        chosen = {sport for sport, pattern in SPORT_PATTERNS.items() if pattern.search(lowered)}
        if open_answer.TRIATHLON.search(lowered) or open_answer.DUATHLON.search(lowered):
            chosen |= {"running", "cycling"}
    sports = [s for s in PLANNABLE if s in chosen]
    if not sports:
        if open_answer.SWIM.search(lowered):
            return _again("I can't plan swims yet. Do you also run, ride, or lift?")
        return _again("I can plan running, cycling, and weightlifting. Which of those do you want to train?")
    return _ok(sports, ", ".join(SPORT_NOUNS[s].capitalize() if i == 0 else SPORT_NOUNS[s] for i, s in enumerate(sports)))


def read_experience(text: str) -> dict:
    lowered = _lower(text)
    new = re.search(r"\b(new|beginner|just start\w*|starting out|never|not really|first time|back after|returning|coming back|"
                    r"out of shape|haven'?t (trained|run|ridden|lifted)|long break|a while)\b", lowered)
    experienced = re.search(r"\b(years|structured|competitive|compet\w*|racing|elite|advanced|coached|club|seasons?)\b", lowered)
    some = re.search(r"\b(regular\w*|most weeks|some|a bit|casual\w*|a few times|on and off|intermediate|fairly|consistent\w*|"
                     r"a few months|a year)\b", lowered)
    if experienced and not new:
        key = "experienced"
    elif new and not experienced:
        key = "new"
    elif some or (new and experienced):
        key = "some"
    else:
        return _again("Are you just starting, training regularly, or used to structured training?")
    return _ok(key, _label("experience", key))


def read_sessions(text: str) -> dict:
    lowered = _lower(text)
    if re.search(r"\b(not sure|no idea|don'?t know|dunno|it varies|varies|depends)\b", lowered):
        return _ok(None, "Not sure")
    if re.search(r"\b(none|zero|nothing|not at the moment|not yet|not really|i don'?t)\b", lowered):
        return _ok(0, "None yet")
    if re.search(r"\b(every day|daily|each day)\b", lowered):
        count = 7
    elif re.search(r"\btwice\b", lowered):
        count = 2
    elif re.search(r"\bonce\b", lowered):
        count = 1
    else:
        found = re.search(r"\b(\d{1,2})\b", lowered) or re.search(r"\b(" + "|".join(NUMBER_WORDS) + r"|one)\b", lowered)
        if not found:
            return _again("Roughly how many sessions a week? A guess is fine, or say not sure.")
        count = int(found.group(1)) if found.group(1).isdigit() else NUMBER_WORDS.get(found.group(1), 1)
    if count > 21:
        return _again("That's more than three a day. Roughly how many sessions a week?")
    return _ok(count, f"{count} a week")


DAY_TOKENS = {0: r"mon(day)?s?", 1: r"tue(s(day)?)?s?", 2: r"wed(nesday)?s?|weds", 3: r"thu(r(s(day)?)?)?s?", 4: r"fri(day)?s?",
              5: r"sat(urday)?s?", 6: r"sun(day)?s?"}
EXCEPT = re.compile(r"\b(except|but not|apart from|other than|not on)\b|(?<=day )but\b|(?<=week )but\b")


def _days_in(lowered: str) -> set[int]:
    days = set()
    if re.search(r"\b(every ?day|any ?day|all week|daily|7 days|all of them|all days|whenever)\b", lowered):
        days |= set(range(7))
    if re.search(r"\bweekdays?\b", lowered):
        days |= {0, 1, 2, 3, 4}
    if re.search(r"\bweekends?\b", lowered):
        days |= {5, 6}
    for match in re.finditer(r"\b(\w+)\s*(?:to|through|thru|-|–)\s*(\w+)\b", lowered):
        ends = [d for d, token in DAY_TOKENS.items() for word in match.groups() if re.fullmatch(token, word)]
        if len(ends) == 2:
            days |= set(range(min(ends), max(ends) + 1))
    for day, token in DAY_TOKENS.items():
        if re.search(rf"\b({token})\b", lowered):
            days.add(day)
    return days


def read_days(text: str) -> dict:
    lowered = _lower(text)
    split = EXCEPT.search(lowered)
    include = _days_in(lowered[:split.start()] if split else lowered)
    exclude = _days_in(lowered[split.end():]) if split else set()
    if split and not include:
        include = set(range(7))
    days = sorted(include - exclude)
    if not days:
        return _again("Which days, roughly? For example Monday, Wednesday, and Saturday.")
    return _ok(days, ", ".join(WEEKDAYS[d] for d in days) if len(days) < 7 else "Every day")


def read_time(text: str, days: list[int] | None) -> dict:
    lowered = _lower(text)
    span = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:-|–|to|or)\s*(\d+(?:\.\d+)?)\s*(h|hr|hrs|hours?|m|min|mins|minutes?)\b", lowered)
    if span:
        # "4 to 5 hours" is at most 4: the planner treats this as a ceiling, so the lower end is the safe one.
        minutes = mentioned_minutes(f"{span.group(1)} {span.group(3)}")
    else:
        minutes = mentioned_minutes(lowered)
    bare = re.fullmatch(r"\D*?(\d{1,2}(?:\.\d)?)\D*", lowered)
    if minutes is None and bare and 0 < float(bare.group(1)) <= 25:
        minutes = round(float(bare.group(1)) * 60)  # "6" to "how much time each week?" means hours
    if minutes is None:
        return _again("Roughly how many hours a week, at most? For example, 4 hours.")
    if re.search(r"\b(a|per|each|every) day\b|\bdaily\b", lowered):
        if not days:
            return _again("And across the whole week, roughly how many hours?")
        minutes *= len(days)
    if minutes < 30:
        return _again("I need at least 30 minutes a week to build a plan. How much could you give it?")
    if minutes > 1500:
        return _again("That's more than 25 hours a week. How much, at most?")
    return _ok(minutes, f"{planner.hours_label(minutes)} a week")


def read_equipment(text: str) -> dict:
    lowered = _lower(text)
    if re.search(r"\b(body ?weight|no equipment|nothing|park|calisthenics|pull-?up bar|outside)\b", lowered):
        key = "bodyweight"
    elif re.search(r"\b(dumbbells?|kettlebells?|home|garage|apartment|small gym)\b", lowered):
        key = "dumbbells"
    elif re.search(r"\b(gym|barbell|rack|squat rack|bench|commercial|university|campus|ymca)\b", lowered):
        key = "full_gym"
    else:
        return _again("Do you lift at a full gym, with dumbbells, or with body weight?")
    return _ok(key, _label("equipment", key))


def read_answer(key: str, text: str, today: date, days: list[int] | None = None) -> dict:
    """A typed answer to one fixed question, read by rules. Instant, and saves nothing."""
    readers = {"name": read_name, "age": lambda t: read_age(t, today), "sports": read_sports, "experience": read_experience,
               "sessions": read_sessions, "days": read_days, "time": lambda t: read_time(t, days), "equipment": read_equipment}
    return readers[key](text)


# The open answer, and the setup it becomes -----------------------------------------------

def _plural(day: int) -> str:
    return WEEKDAYS[day] + "s"


def _joined(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _date_label(day: date) -> str:
    return f"{WEEKDAYS[day.weekday()]}, {day:%B} {day.day}, {day.year}"


NOT_PLANNED = {
    "swimming": "Swims aren't planned yet. Any you record still show in Progress.",
    "weight_loss": "I don't plan for weight loss, so the week is built around your sport goals.",
    "nutrition": "I don't give advice on food, so that stays out of the plan.",
    "sleep": "Sleep isn't part of the plan, but tell me after a bad night and I'll help you decide what to do that day.",
    "other": "I can't plan for this yet.",
}
SAFETY = {
    "urgent": "Please stop training and get medical help now. If it's severe or sudden, call your local emergency number.",
    "health": "You mentioned pain, an injury, or a health condition. I can't assess that, but a doctor or physio can. "
              "Please check with one before hard sessions.",
}


def _heard(topic: str, text: str, quote: str | None = None, field: str | None = None) -> dict:
    return {"topic": topic, "text": text, "quote": quote, "field": field}


# How the open answer is read when the model is running, chosen by onboarding_eval:
# "rules_then_model" (rules first, the model fills what they leave empty) or "model".
STRATEGY = "rules_then_model"


def read(text: str, picked: list[str], today: date, model=None, available: bool = False,
         strategy: str = STRATEGY) -> tuple[Reading, str | None]:
    """The open answer read with the model when it's running, and with rules alone otherwise,
    with the reason the rules were left on their own."""
    if not text.strip():
        return Reading(), None
    rules = open_answer.read_with_rules(text, today, picked)
    if model is None or not available:
        return rules, WITHOUT_MODEL
    try:
        modelled = open_answer.read_with_model(model, text, today, picked)
    except providers.ModelUnavailable:
        logger.info("onboarding: model unavailable, reading with rules")
        return rules, WITHOUT_MODEL
    if modelled is None:
        return rules, MODEL_FAILED
    return (modelled if strategy == "model" else open_answer.combined(rules, modelled)), None


def _main_choice(main_goal: str | None) -> Goal | None:
    if not main_goal or ":" not in main_goal:
        return None
    sport, kind = main_goal.split(":", 1)
    if sport in PLANNABLE and kind in plan_service.GOAL_KINDS[sport]:
        return Goal(sport, kind, True, None)
    return None


def _choice(sport: str, kind: str) -> dict:
    return {"value": f"{sport}:{kind}", "label": GOAL_LABELS[(sport, kind)]}


LEG_SPORT = {"bike": "cycling", "run": "running"}
MAX_FOLLOW_UPS = 2  # rounds of the coach's questions before the summary shows anyway
BOTH = re.compile(r"\b(both|equal(ly)?|the same|neither)\b")


def _named_in(text: str, goals: list[Goal]) -> Goal | None:
    """The one goal a short reply names, as in "the run" after "which should lead?"."""
    lowered = text.lower()
    named = [g for g in goals if open_answer.mentions_sport(g.sport, lowered)]
    return named[0] if len(named) == 1 else None


def interpret(answers: dict, text: str, today: date, *, model=None, main_goal: str | None = None, strategy: str = STRATEGY,
              history: list | None = None) -> dict:
    """The setup an athlete's answers and their own words come to, for them to check. Reads only.

    `history` is the conversation since the open question (the coach's replies and the
    athlete's earlier answers); `text` is the athlete's latest message. Everything the athlete
    has said is read together, so an answer to a follow-up adds to the first one."""
    history = list(history or [])
    name = answers.get("name") or None
    picked = [s for s in PLANNABLE if s in answers["sports"]]
    said = "\n".join([t.text for t in history if t.role == "athlete"] + [text]).strip()
    available = model is not None and _available(model)
    reading, fallback = read(said, picked, today, model, available, strategy)
    race = race_math.read(said)
    # "Lake Placid on July 26", answering "which race, and when?": once a race has been named,
    # a date in a reply is its date, even though the reply doesn't name the race again.
    if history and not reading.event_date and not reading.event_month and (race.event or open_answer.EVENT.search(said.lower())):
        day, month = open_answer.dates_in(text.lower(), today)
        if day or month:
            reading.event_date, reading.event_month, reading.event_quote = day, month, open_answer._shown(text)
    safety = open_answer.safety_in(said) if said else None
    base = {"read_by": reading.read_by, "model_available": available,
            "safety": {"text": SAFETY[safety[0]], "quote": safety[1], "urgent": safety[0] == "urgent"} if safety else None}

    heard, notes = [], []
    if fallback:
        notes.append(fallback + " Check what I picked up.")
    dropped = [g.sport for g in reading.goals if g.aim == "drop" and g.sport in PLANNABLE]
    goals = [g for g in reading.goals if g.aim != "drop"]
    for topic, quote in [("swimming", g.quote) for g in goals if g.sport == "swimming"][:1] + reading.other:
        heard.append(_heard("not_planned", NOT_PLANNED[topic], quote))
    goals = [g for g in goals if g.sport in PLANNABLE]
    # A time target for a leg is a goal to get faster on that leg, and the athlete's words for
    # it are the ones with that time in them ("a 2:50 marathon split"), not the whole race.
    timed = {LEG_SPORT[t.leg]: t for t in race.targets if t.leg in LEG_SPORT}
    goals = [Goal(g.sport, "faster" if g.aim in ("further", "keep") else g.aim, g.main, _target_quote(timed[g.sport], said) or g.quote)
             if g.sport in timed else g for g in goals]
    improving = [g for g in goals if g.aim != "keep"]

    stated = len([g for g in improving if g.main]) == 1 or bool(main_goal)  # the athlete said which leads
    if main_goal == "both" or (history and len(improving) > 1 and BOTH.search(text.lower())):
        main_goal = f"{improving[0].sport}:{improving[0].aim}" if improving else None
    elif not main_goal and history and len(improving) > 1 and len([g for g in improving if g.main]) != 1:
        named = _named_in(text, improving)
        main_goal = f"{named.sport}:{named.aim}" if named else None
        stated = bool(named)
    # Legs of one race are one objective, not goals to choose between: the planner still needs
    # one to lead, so it's the one the athlete put first, and the card says so.
    connected = (race.event in race_math.TRIATHLONS and len(improving) > 1
                 and {g.sport for g in improving} <= set(LEG_SPORT.values()) and len([g for g in improving if g.main]) != 1)
    if connected and not main_goal:
        order = [LEG_SPORT[t.leg] for t in race.targets if t.leg in LEG_SPORT] + [g.sport for g in improving]
        main_goal = next(f"{g.sport}:{g.aim}" for sport in order for g in improving if g.sport == sport)

    chosen = _main_choice(main_goal)
    if chosen:
        quote = next((g.quote for g in goals if g.sport == chosen.sport), None)
        chosen = Goal(chosen.sport, chosen.aim, True, quote)
        improving = [chosen] + [g for g in improving if g.sport != chosen.sport]
        goals = [chosen] + [g for g in goals if g.sport != chosen.sport]
    mains = [g for g in improving if g.main]
    main = chosen or (mains[0] if len(mains) == 1 else improving[0] if len(improving) == 1 else None)

    if main is None:
        sports = [s for s in picked if s not in dropped] or picked
        if len(improving) > 1:
            labels = [GOAL_LABELS[(g.sport, g.aim)].lower() for g in improving]
            return {**base, "status": "choose_main", "input": None, "profile": None, "heard": heard, "notes": notes,
                    "reply": f"You've named two separate goals, {_joined(labels)}. Your week can lead with one and keep the other "
                             "going, or treat them equally. Which would you like? You can say it in your own words.",
                    "follow_up": {"key": "main_goal", "options": [_choice(g.sport, g.aim) for g in improving]
                                  + [{"value": "both", "label": "Both equally"}]}}
        if not said:
            reply = "Which of these is closest to what you want?"
        elif fallback:
            reply = fallback + " Which of these is closest to what you want?"
        else:
            reply = "I couldn't find a goal in that. Which of these is closest?"
        options = [_choice(o["sport"], o["kind"]) for o in plan_service.GOAL_OPTIONS if o["sport"] in sports]
        return {**base, "status": "choose_goal", "input": None, "profile": None, "heard": heard, "notes": [],
                "reply": reply, "follow_up": {"key": "main_goal", "options": options}}

    # Roles: the main goal, then one second goal; everything else is kept at a steady level.
    roles: dict[str, tuple[str, str, str | None]] = {main.sport: ("primary", main.aim, main.quote)}
    for goal in improving:
        if goal.sport in roles:
            continue
        if not any(r[0] == "secondary" for r in roles.values()):
            roles[goal.sport] = ("secondary", goal.aim, goal.quote)
        else:
            roles[goal.sport] = ("maintain", "", goal.quote)
            notes.append(f"{SPORT_NOUNS[goal.sport].capitalize()} stays steady for now: one sport can be the main goal and one a second goal.")
    for goal in goals:
        roles.setdefault(goal.sport, ("maintain", "", goal.quote))
    for sport in picked:
        if sport not in dropped:
            roles.setdefault(sport, ("maintain", "", None))
    ordered = sorted(roles.items(), key=lambda item: (GOAL_SPORT_ORDER[item[1][0]], PLANNABLE.index(item[0])))

    target = reading.event_date
    goal_rows = [{"sport": sport, "role": role, "kind": kind, "target_date": target.isoformat() if target and role == "primary" else None}
                 for sport, (role, kind, _) in ordered]
    goal_heard = []
    for sport, (role, kind, quote) in ordered:
        label = GOAL_LABELS.get((sport, kind)) if kind else plan_service.MAINTAIN_LABELS[sport]
        if role == "primary":
            goal_heard.append(_heard("goal", f"Main goal: {label.lower()}", quote, "goals"))
        elif role == "secondary":
            goal_heard.append(_heard("goal", f"Second goal: {label.lower()}", quote, "goals"))
        else:
            detail = "" if quote else ". You picked it, so it stays in at a steady level"
            goal_heard.append(_heard("goal", f"{label}{detail}", quote, "goals"))
    for sport in dropped:
        goal_heard.append(_heard("goal", f"No {SPORT_NOUNS[sport]}", next(g.quote for g in reading.goals if g.sport == sport), "goals"))
    heard[:0] = goal_heard
    if race.event in race_math.TRIATHLONS and len([s for s, (role, _, _) in ordered if role in ("primary", "secondary")]) > 1:
        legs = [f"a {t.written} {'bike split' if t.leg == 'bike' else 'run' if t.leg == 'run' else 'swim'}" for t in race.targets]
        lead = SPORT_NOUNS[main.sport]
        why = "as you said" if stated else "because you named it first"
        heard.insert(0, _heard("race", f"One race: {race_math.EVENTS[race.event][0]}" + (f", with {_joined(legs)}" if legs else "")
                               + f". The legs are planned together, and the week leans toward {lead} {why}. Say so if that's wrong.",
                               None, "goals"))

    if target:
        heard.append(_heard("date", f"Race day: {_date_label(target)}. I've saved it, though plans don't build toward a date yet.",
                            reading.event_quote, "goals"))
    elif reading.event_month:
        year, month = reading.event_month
        heard.append(_heard("date", f"Your event is in {date(year, month, 1):%B} {year}. Tell me the day when you know it.",
                            reading.event_quote))

    days = sorted(set(answers["days"]))
    if reading.unavailable:
        left = [d for d in days if d not in reading.unavailable]
        removed = [d for d in days if d in reading.unavailable]
        if left and removed:
            days = left
            heard.append(_heard("days", f"No training on {_joined([_plural(d) for d in removed])}", reading.days_quote, "days"))
        elif removed:
            notes.append(f"You said {_joined([_plural(d) for d in removed])} don't work, but that leaves no days, so I kept the days you picked.")
    time_of_day = reading.time_of_day or ""
    if time_of_day:
        heard.append(_heard("time", {"morning": "Sessions in the morning", "midday": "Sessions around midday",
                                     "evening": "Sessions in the evening"}[time_of_day], reading.time_quote, "days"))
    if reading.longest_minutes:
        heard.append(_heard("longest", f"No session longer than {planner.hours_label(reading.longest_minutes)}",
                            reading.longest_quote, "longest_session_minutes"))

    equipment = answers.get("equipment") or TrainingSetup.Equipment.FULL_GYM
    if "strength" in roles and not answers.get("equipment"):
        notes.append("I've assumed you lift in a full gym. Change it if you don't.")

    setup = {"goals": goal_rows, "experience": answers["experience"], "recent_sessions_per_week": answers.get("recent_sessions_per_week"),
             "weekly_minutes": answers["weekly_minutes"], "longest_session_minutes": reading.longest_minutes,
             "equipment": equipment, "days": [{"weekday": d, "time_of_day": time_of_day} for d in days]}
    if not _valid(setup):
        logger.warning("onboarding: a reading didn't make a valid setup")
        options = [_choice(o["sport"], o["kind"]) for o in plan_service.GOAL_OPTIONS if o["sport"] in picked]
        return {**base, "status": "choose_goal", "input": None, "profile": None, "heard": [], "notes": [],
                "reply": "I couldn't turn that into a plan. Which of these is closest to what you want?",
                "follow_up": {"key": "main_goal", "options": options}}

    # The same words under several parts (a triathlon names three sports) are shown once.
    seen: set[str] = set()
    for item in heard:
        if item["quote"] in seen:
            item["quote"] = None
        elif item["quote"]:
            seen.add(item["quote"])

    others = [s for s, _ in ordered if s != main.sport]
    swims = any(g.sport == "swimming" for g in reading.goals) or race.event in race_math.TRIATHLONS
    # No age here: it's checked (13 and over) but kept only on the phone, with the measurements.
    profile = {"display_name": name or "", "primary_sport": main.sport, "additional_sports": others + (["triathlon"] if swims else [])}

    # The coach answers what they wrote, and may ask what would most change the plan. The
    # summary is ready either way: the athlete can answer or go straight to it.
    status, reply, reply_by = "ready", fill("Here's what I heard{, name}. Tap anything that's wrong.", name), None
    rounds = sum(1 for t in history if t.role == "athlete")
    if available and said and rounds <= MAX_FOLLOW_UPS:
        everything = "\n".join([t.text for t in history if t.role == "athlete"] + [text or said])
        facts = _facts(answers, heard, race, miles=False, said=everything)
        try:
            spoken = dialogue.respond(model, facts=facts, history=history, text=text or said, mode="onboarding")
        except providers.ModelUnavailable:
            spoken = None
        if spoken:
            reply_by = spoken.read_by
            if rounds < MAX_FOLLOW_UPS:
                reply, status = spoken.text, "conversation" if dialogue.asks(spoken.text) else "ready"
            else:
                # The last round: the summary shows next, so a question here would go unanswered.
                kept = dialogue.without_asking(spoken.text)
                reply = (kept + " " if kept else "") + "Here's what I heard. Tap anything that's wrong."
    elif rounds:
        reply = fill("Thanks{, name}. Here's what I heard. Tap anything that's wrong.", name)
    return {**base, "status": status, "input": setup, "profile": profile, "heard": heard, "notes": notes,
            "reply": reply, "reply_by": reply_by, "follow_up": None}


def _target_quote(target, text: str) -> str | None:
    pattern = re.compile(re.escape(target.written))
    sentence = next((s for s in open_answer.sentences(text) if pattern.search(s)), None)
    return open_answer.clause_with(sentence, pattern) if sentence else None


def _facts(answers: dict, heard: list[dict], race, *, miles: bool, said: str = "") -> list[str]:
    """What the coach knows at this point of onboarding: the setup answers, what was read from
    the athlete's words, and their race targets, lifts, and FTP worked out."""
    sessions = answers.get("recent_sessions_per_week")
    lines = [
        "Setup answers: " + "; ".join(part for part in [
            f"name {answers['name']}" if answers.get("name") else "",
            f"age {answers['age']}" if answers.get("age") else "",
            "sports " + ", ".join(SPORT_NOUNS[s] for s in answers["sports"]),
            f"experience: {next(o['label'] for o in QUESTIONS[3]['options'] if o['value'] == answers['experience']).lower()}",
            f"{sessions} sessions in a usual week" if sessions is not None else "sessions a week: not sure",
            "can train " + ", ".join(WEEKDAYS[d] for d in sorted(answers["days"])),
            f"up to {planner.hours_label(answers['weekly_minutes'])} a week",
        ] if part) + ".",
    ]
    lines += race_math.facts(race, miles=miles)
    lines += training_math.facts(said)  # nothing logged or saved yet: only what they've said
    if heard:
        lines.append("What Baseline has read from their words so far: " + "; ".join(h["text"] for h in heard) + ".")
    return lines + dialogue.LIMITS[:2]


def _available(model) -> bool:
    try:
        return model.available()
    except providers.ModelUnavailable:
        return False


def _valid(setup: dict) -> bool:
    from training.views_plan import SetupInput  # the same checks as saving the setup forms

    return SetupInput(data=setup).is_valid()

"""Turns a sentence into what the athlete wants, using plain rules.

No model involved: this is what runs when the language model isn't available, and
it's the baseline a model has to beat (see coach_eval). Being unsure is fine. It asks
rather than guesses, and whatever it decides still has to pass plan_changes and the
athlete's approval, so a wrong reading can't change anything by itself.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Ask:
    """What the athlete wants, in Baseline's terms."""
    action: str
    # Changes: block_day, limit_day, limit_week, move, ease.
    # Answers: today, next, progress, explain, metric_ftp, metric_hours.
    # Others: change_goals, clarify, unsupported, chat, general, none, invalid.
    day: date | None = None
    to_day: date | None = None
    minutes: int | None = None
    session_id: int | None = None
    session_hint: str | None = None
    keep_sports: tuple[str, ...] = ()
    reply: str | None = None  # a model's words, or the question to ask back
    suggestions: tuple[str, ...] = ()
    decided_by: str | None = None  # "rules" or the model, when more than one could have


# Safety comes first and never depends on a model -------------------------------

URGENT = re.compile(r"chest (pain|tight)|pain in my chest|faint|passed out|black(ed)? out|short(ness)? of breath|"
                    r"can'?t breathe|trouble breathing|heart (is )?racing|palpitation|numb|slurred|hit my head|concussion")
UNWELL = re.compile(r"\b(pain|painful|hurts?|hurting|injur\w*|sprain\w*|swollen|swelling|fractur\w*|broke|broken|torn|"
                    r"tendon\w*|shin splints?|sick|ill|fever|flu|covid|dizzy|nausea|nauseous|vomit\w*)\b")


def safety_reply(text: str) -> tuple[str, tuple[str, ...]] | None:
    lowered = _clean(text)
    if URGENT.search(lowered):
        return ("Please stop training and get medical help now. If it's severe or sudden, call your local emergency number. "
                "Your plan can wait.", ("I can't train this week",))
    if UNWELL.search(lowered):
        return ("I can't assess that, but a doctor or physio can. Please don't train through it. "
                "I can clear a day or make your next session easier.", ("Make my next session easier", "I can't train tomorrow"))
    return None


# Reading dates and durations ----------------------------------------------------

FULL_DAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
SHORT_DAYS = {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4, "sat": 5, "sun": 6}
DAY_WORD = re.compile(r"\b(next\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday|tues|thurs|thur|mon|tue|wed|thu|fri|sat|sun)s?\b|"
                      r"\b(today|tonight|tomorrow|tmrw|tmr)\b")


@dataclass(frozen=True)
class DayMention:
    day: date
    start: int
    end: int


def _clean(text: str) -> str:
    return text.lower().replace("’", "'").strip()


def mentioned_days(text: str, today: date) -> list[DayMention]:
    out = []
    for match in DAY_WORD.finditer(text):
        word = match.group(2) or match.group(3)
        if word in ("today", "tonight"):
            day = today
        elif word in ("tomorrow", "tmrw", "tmr"):
            day = today + timedelta(days=1)
        else:
            if word in ("sun", "sat", "wed", "mon") and not re.search(r"\b(on|to|this|next|till|until|for|by)\s+$", text[:match.start()]) and match.start() > 0:
                continue  # "in the sun" isn't Sunday
            weekday = FULL_DAYS.get(word, SHORT_DAYS.get(word))
            day = today + timedelta(days=(weekday - today.weekday()) % 7)
            if match.group(1):  # "next Friday" means the one in the following week
                monday = today - timedelta(days=today.weekday())
                if day < monday + timedelta(days=7):
                    day += timedelta(days=7)
        out.append(DayMention(day, match.start(), match.end()))
    return out


def mentioned_minutes(text: str) -> int | None:
    if re.search(r"\b(an )?hour and a half\b|\bhour and half\b", text):
        return 90
    if re.search(r"\bhalf (an )?hour\b", text):
        return 30
    if re.search(r"\b(a )?quarter (of an )?hour\b", text):
        return 15
    both = re.search(r"\b(\d+)\s*(?:h|hr|hrs|hours?)\s*(?:and\s*)?(\d+)\s*(?:m|min|mins|minutes?)\b", text)
    if both:
        return int(both.group(1)) * 60 + int(both.group(2))
    hours = re.search(r"\b(\d+(?:\.\d+)?)[\s-]*(?:h|hr|hrs|hours?)\b", text)
    if hours:
        return round(float(hours.group(1)) * 60)
    minutes = re.search(r"\b(\d+)[\s-]*(?:m|min|mins|minutes?)\b", text)
    if minutes:
        return int(minutes.group(1))
    if re.search(r"\b(an|one) hour\b", text):
        return 60
    return None


# Which session ------------------------------------------------------------------

def session_hint(text: str) -> str | None:
    for hint, pattern in (
        ("long_run", r"\blong run\b"), ("long_ride", r"\blong ride\b"), ("long", r"\blong (one|session|workout)\b"),
        ("hard", r"\b(intervals?|vo2\s*(max)?|repeats?|speed\s*work|hard (one|session|workout)|threshold|tempo)\b"),
        ("easy", r"\beasy (run|ride|one|session|spin)\b"),
        ("running", r"\b(run|runs|running|jog)\b"), ("cycling", r"\b(ride|rides|riding|bike|biking|cycling|spin)\b"),
        ("strength", r"\b(lift|lifts|lifting|gym|weights|strength|squats?|full body)\b"),
    ):
        if re.search(pattern, text):
            return hint
    return None


KEEP = re.compile(r"(without (affecting|touching|changing|moving)|keep|don't (touch|change|move)|leave)\s+(my\s+|the\s+)?"
                  r"(lifting|lifts?|gym|weights|strength|running|runs?|riding|rides?|cycling)")


def kept_sports(text: str) -> tuple[str, ...]:
    match = KEEP.search(text)
    if not match:
        return ()
    word = match.group(5)
    if word in ("lifting", "lift", "lifts", "gym", "weights", "strength"):
        return ("strength",)
    return ("running",) if word.startswith("run") else ("cycling",)


# The rules ----------------------------------------------------------------------

BLOCK = re.compile(r"\b(can'?t|cannot|can not|won'?t|unable|not able|couldn'?t|no way|busy|slammed|away|travell?ing|out of town|on a trip|"
                   r"no time|skip|miss|unavailable|not free|day off|no training|have to work|working late|work late|on call)\b")
LIMIT = re.compile(r"\b(only|just|at most|max|maximum|no more than|less than|under|got|have|short on time|squeeze|fit in)\b")
MOVE = re.compile(r"\b(move|moving|push|shift|swap|switch|reschedule|bump|put|do)\b")
EASE = re.compile(r"\b(easier|lighter|go easy|take it easy|tired|exhausted|wiped|drained|fatigued|sore|knackered|beat|gentler|less hard|back off|dial)\b")
NEVER_MIND = re.compile(r"\b(never ?mind|forget it|no change|actually (it'?s |that'?s )?fine|cancel that|all good)\b")
TIME_OF_DAY = re.compile(r"\b(mornings?|afternoons?|evenings?|nights?|midday|lunch(time)?|am|pm)\b")
GOAL = re.compile(r"\b(goal|goals|improve my|get faster|get stronger|train for|signed up|build my ftp|raise my ftp|new plan|rebuild)\b")
GREETING = re.compile(r"^(hi|hey|hello|yo|thanks|thank you|cheers|ok|okay|cool|great)\b[\s!.]*$")
TODAY_Q = re.compile(r"\b(today'?s?|tonight)\b.*\b(workout|session|training|plan|doing|do)\b|\b(what|what'?s).*\b(today|tonight)\b")
NEXT_Q = re.compile(r"\b(what'?s|what is|when'?s|when is)\b.*\bnext\b|\bnext (workout|session)\b|\bwhat'?s up next\b|\btomorrow'?s (workout|session)\b|\bwhat.*\btomorrow\b")
PROGRESS_Q = re.compile(r"\bhow am i (doing|going|progressing)\b|\bam i (improving|getting|on track|moving)\b|\bmy progress\b|\bhow'?s my\b")
WHY_Q = re.compile(r"\bwhy\b|\bwhat('?s| is) the (point|purpose)\b|\bexplain\b")


def _first_open_day(items, today: date) -> date | None:
    return min((i.date for i in items if i.open and i.date >= today), default=None)


def interpret(text: str, today: date, items=()) -> Ask:
    """`items` is the current week's sessions (plan_changes.Item), used to resolve
    "my intervals" to a real session. Without a match, it asks."""
    lowered = _clean(text)
    if not lowered:
        return Ask("clarify", reply="What's changed this week?")
    if GREETING.match(lowered):
        return Ask("chat", reply="I'm here. Tell me what's different this week.")
    if NEVER_MIND.search(lowered):
        return Ask("none", reply="OK, nothing changes.")

    if re.search(r"\blast (monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|night)\b|\byesterday\b(?!'s)", lowered):
        return Ask("none", reply="That's already behind you, so nothing needs to change.")

    days = mentioned_days(lowered, today)
    minutes = mentioned_minutes(lowered)
    hint = session_hint(lowered)
    keep = kept_sports(lowered)

    # Move: "move my intervals to Saturday", "push Thursday's run to Friday", "swap Saturday and Sunday".
    to_match = re.search(r"\b(?:to|on|until|till|for)\s+(?:next\s+|this\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tues|thurs|thur|mon|tue|wed|thu|fri|sat|sun|today|tomorrow)", lowered)
    swap = re.search(r"\b(swap|switch)\b", lowered) and len(days) >= 2
    short_day = minutes and LIMIT.search(lowered)
    if MOVE.search(lowered) and (swap or to_match) and days and not short_day:
        if swap:
            source, target = days[0].day, days[1].day
        else:
            target_mention = next((d for d in days if d.start >= to_match.start()), days[-1])
            target = target_mention.day
            others = [d.day for d in days if d is not target_mention]
            source = others[0] if others else None
        resolved = resolve_session(items, hint, source, today)
        if resolved is None:
            return Ask("clarify", reply="Which session should I move?", suggestions=_session_suggestions(items, target, today))
        return Ask("move", session_id=resolved.id, to_day=target, keep_sports=keep)

    # This week as a whole: "I only have 3 hours this week".
    if minutes and re.search(r"\b(this|the) week\b", lowered) and minutes >= 30:
        return Ask("limit_week", minutes=minutes)

    # Part of a day: only a time of day is out, which isn't something plans hold yet.
    if days and TIME_OF_DAY.search(lowered) and BLOCK.search(lowered) and not minutes:
        day = days[0].day
        name = day.strftime("%A")
        if re.search(r"\b(but|instead)\b", lowered):
            return Ask("unsupported", reply="Plans don't hold times of day per session yet, so nothing needs to change. "
                                            f"Your session stays on {name}.")
        return Ask("clarify", reply=f"Is all of {name} out, or just that part of the day?",
                   suggestions=(f"I can't train {name}", f"Only 30 minutes on {name}"))

    # A short day: "only 30 minutes on Friday". The work-late sentence lands here too.
    if minutes and LIMIT.search(lowered):
        if days:
            return Ask("limit_day", day=days[0].day, minutes=minutes, keep_sports=keep)
        return Ask("clarify", reply=f"Which day do you only have {minutes} minutes?", suggestions=_day_suggestions(minutes, today))

    # A lost day.
    if BLOCK.search(lowered):
        if days:
            return Ask("block_day", day=days[0].day, keep_sports=keep)
        return Ask("clarify", reply="Which day can't you train?", suggestions=_day_suggestions(None, today))

    # Easier: "make tomorrow easier", "I'm wiped".
    if EASE.search(lowered):
        day = days[0].day if days and "next session" not in lowered else _first_open_day(items, today)
        if day:
            return Ask("ease", day=day)
        return Ask("none", reply="Nothing is planned this week to ease.")

    if GOAL.search(lowered):
        return Ask("change_goals", reply="A new goal means a new plan. You can change it and see the week before anything changes.")
    if TODAY_Q.search(lowered):
        return Ask("today")
    if NEXT_Q.search(lowered):
        return Ask("next")
    if PROGRESS_Q.search(lowered):
        return Ask("progress")
    if WHY_Q.search(lowered):
        return Ask("explain", session_hint=hint)
    return Ask("unsupported", reply="I can change your schedule and tell you what's coming up. Try one of these.")


def resolve_session(items, hint: str | None, day: date | None, today: date):
    """The session someone means. Their day wins; otherwise the next one that matches."""
    open_items = sorted((i for i in items if i.open and i.date >= today), key=lambda i: i.date)
    if day is not None:
        on_day = [i for i in open_items if i.date == day]
        matching = [i for i in on_day if _matches(i, hint)]
        return (matching or on_day or [None])[0]
    if hint is None:
        return None
    return next((i for i in open_items if _matches(i, hint)), None)


def _matches(item, hint: str | None) -> bool:
    template = item.template
    return {
        None: True,
        "long_run": item.template_key == "run_long",
        "long_ride": item.template_key == "ride_long",
        "long": template.is_long,
        "hard": template.intensity == "hard",
        "easy": template.intensity == "easy" and not template.is_long,
        "running": item.sport == "running",
        "cycling": item.sport == "cycling",
        "strength": item.sport == "strength",
    }.get(hint, False)


def _day_suggestions(minutes: int | None, today: date) -> tuple[str, ...]:
    names = ["tomorrow"] + [(today + timedelta(days=n)).strftime("%A") for n in (2, 3)]
    if minutes:
        return tuple(f"Only {minutes} minutes {'on ' if n != 'tomorrow' else ''}{n}" for n in names)
    return tuple(f"I can't train {n}" for n in names)


def _session_suggestions(items, target: date, today: date) -> tuple[str, ...]:
    name = target.strftime("%A")
    return tuple(f"Move {i.template.title.lower()} to {name}" for i in items if i.open and i.date >= today and i.date != target)[:3]

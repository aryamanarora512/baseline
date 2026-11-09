"""What a language model can ask for: one action, in a fixed form.

The model doesn't call anything or write what the athlete reads. Ollama holds its answer
to this schema, and everything in it is checked here like any outside input: a bad date
or an unknown session becomes `invalid`, never a guess. Each action maps to one rule in
plan_changes or one answer from recorded data. Saving a change isn't an action at all:
only the athlete's tap on Approve can do that.
"""

import re
from datetime import date

from .understanding import Ask

INTENTS = ["no_training_on_day", "limit_minutes_on_day", "move_session", "make_session_easier", "limit_week_minutes",
           "question_today", "question_next", "question_progress", "question_session", "question_ftp",
           "question_recent_training", "change_goal", "general_question", "nothing",
           "question_readiness", "design_workout", "recovery_routine", "question_improve", "question_triathlon"]
SPORTS = ["running", "cycling", "strength"]
WORKOUT_KINDS = ["recovery", "easy", "long", "tempo", "sweet_spot", "threshold", "vo2", "hard", "heavy", "strides"]
PERIODS = ["this_week", "last_week", "month"]

ACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": INTENTS},
        "date": {"type": ["string", "null"]},
        "minutes": {"type": ["integer", "null"]},
        "session_id": {"type": ["integer", "null"]},
        "to_date": {"type": ["string", "null"]},
        "keep_sports": {"type": "array", "items": {"type": "string", "enum": ["running", "cycling", "strength"]}},
        "sport": {"type": ["string", "null"], "enum": [*SPORTS, None]},
        "kind": {"type": ["string", "null"], "enum": [*WORKOUT_KINDS, None]},
        "period": {"type": ["string", "null"], "enum": [*PERIODS, None]},
    },
    "required": ["intent"],
}

DECLINE = "I don't have reviewed material on that, so I won't guess. I can talk about training for running, cycling, and lifting."
MAX_NOTES = 2

ANSWERS = {"question_today": "today", "question_next": "next", "question_progress": "progress",
           "question_ftp": "metric_ftp", "question_recent_training": "metric_hours"}


def passage_schema(concept_ids: list[str]) -> dict:
    """Which entry answers the question, and which of its notes. Those are all it can name."""
    return {"type": "object", "properties": {"entry": {"type": "string", "enum": [*concept_ids, "none"]},
                                             "notes": {"type": "array", "items": {"type": "integer"}}},
            "required": ["entry", "notes"]}


def answer_from_choice(choice, hits) -> Ask | None:
    """A model's choice of passage as an answer, in the library's own words. None if it's unusable."""
    if not isinstance(choice, dict):
        return None
    if choice.get("entry") == "none":
        return Ask("chat", reply=DECLINE)
    concept = next((h.concept for h in hits if h.concept.id == choice.get("entry")), None)
    numbers = choice.get("notes")
    if concept is None or not isinstance(numbers, list):
        return None
    wanted = [n for n in dict.fromkeys(numbers) if isinstance(n, int) and 1 <= n <= len(concept.important_notes)][:MAX_NOTES]
    notes = [concept.important_notes[n - 1] for n in wanted] or [concept.important_notes[0]]
    return Ask("knowledge", reply=" ".join((concept.definition, *notes)), used=(concept.id,))


def _date(value) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def ask_from_action(action: dict, context) -> Ask:
    """A model's answer as an Ask, with everything checked. Anything wrong is `invalid`."""
    intent = action.get("intent")
    keep = tuple(s for s in (action.get("keep_sports") or []) if s in ("running", "cycling", "strength"))
    items = {i.id: i for i in context.items}
    session_id = _int(action.get("session_id"))
    if intent == "no_training_on_day":
        day = _date(action.get("date"))
        return Ask("block_day", day=day, keep_sports=keep) if day else Ask("invalid")
    if intent == "limit_minutes_on_day":
        day, minutes = _date(action.get("date")), _int(action.get("minutes"))
        return Ask("limit_day", day=day, minutes=minutes, keep_sports=keep) if day and minutes and 0 < minutes <= 600 else Ask("invalid")
    if intent == "move_session":
        to_day = _date(action.get("to_date"))
        return Ask("move", session_id=session_id, to_day=to_day, keep_sports=keep) if session_id in items and to_day else Ask("invalid")
    if intent == "make_session_easier":
        if session_id in items:
            return Ask("ease", day=items[session_id].date)
        day = _date(action.get("date"))
        if day:
            return Ask("ease", day=day)
        upcoming = [i.date for i in context.items if i.open and i.date >= context.today]
        return Ask("ease", day=min(upcoming)) if upcoming else Ask("invalid")
    if intent == "limit_week_minutes":
        minutes = _int(action.get("minutes"))
        return Ask("limit_week", minutes=minutes) if minutes and 0 < minutes <= 1500 else Ask("invalid")
    sport = action.get("sport") if action.get("sport") in SPORTS else None
    if intent == "question_progress":
        return Ask("progress", sport=sport)
    if intent == "question_recent_training":
        return Ask("recent", period=action.get("period") if action.get("period") in PERIODS else "month", sport=sport)
    if intent == "question_readiness":
        # Only the day comes from the model. What they did is read from their own words by the rules,
        # so nothing the model writes reaches the athlete.
        day = _date(action.get("date"))
        return Ask("readiness", day=day if day and day >= context.today else None)
    if intent == "design_workout":
        minutes = _int(action.get("minutes"))
        kind = action.get("kind") if action.get("kind") in WORKOUT_KINDS else None
        return Ask("workout", sport=sport, kind=kind, minutes=minutes if minutes and 10 <= minutes <= 300 else None,
                   day=_date(action.get("date")))
    if intent == "recovery_routine":
        return Ask("recovery")
    if intent == "question_improve":
        return Ask("improve", sport=sport, kind="stronger" if sport == "strength" else "faster")
    if intent == "question_triathlon":
        return Ask("triathlon")
    if intent in ANSWERS:
        return Ask(ANSWERS[intent])
    if intent == "question_session":
        return Ask("explain", session_id=session_id if session_id in items else None)
    if intent == "change_goal":
        return Ask("change_goals", reply="A new goal means a new plan. You can change it and see the week before anything changes.")
    if intent == "general_question":
        return Ask("general")
    if intent == "nothing":
        return Ask("none")
    return Ask("invalid")


NUMBER = re.compile(r"\d+(?:[.:]\d+)?")


def numbers_are_grounded(reply: str, sources: list[str]) -> bool:
    """Every number a model writes has to appear in what it was given. It's a blunt
    check, and that's the point: a made-up pace or weight can't reach the athlete."""
    known = set(NUMBER.findall(" ".join(sources)))
    return all(number in known for number in NUMBER.findall(reply))

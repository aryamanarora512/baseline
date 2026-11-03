"""The athlete's usual week, and the next session in it.

Pure functions. A day's sessions run morning, midday, unspecified, evening. A
session counts as done today when a recorded activity of the same sport exists
today (one recorded activity per scheduled session, in order).
"""

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

CALCULATION_VERSION = "schedule-1"
SPORTS = ("cycling", "running", "swimming", "strength")
SPORT_NOUNS = {"cycling": "ride", "running": "run", "swimming": "swim", "strength": "lift"}
FOCUS_LABELS = {"easy": "Easy", "endurance": "Endurance", "long": "Long", "tempo": "Tempo", "intervals": "Intervals",
                "technique": "Technique", "strength": "Strength"}
TIME_ORDER = {"morning": 0, "midday": 1, "": 2, "evening": 3}
TIME_LABELS = {"morning": "Morning", "midday": "Midday", "evening": "Evening", "": ""}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True)
class Planned:
    weekday: int
    position: int
    sport: str
    focus: str
    minutes: int | None
    time_of_day: str


def title(session: Planned) -> str:
    """e.g. "Intervals ride", "Long run", "Strength session"."""
    if session.sport == "strength":
        return "Strength session"
    return f"{FOCUS_LABELS.get(session.focus, session.focus)} {SPORT_NOUNS[session.sport]}"


def when(day: date, today: date) -> str:
    offset = (day - today).days
    if offset == 0:
        return "Today"
    if offset == 1:
        return "Tomorrow"
    return WEEKDAYS[day.weekday()]


def _ordered(sessions: list[Planned]) -> list[Planned]:
    return sorted(sessions, key=lambda s: (TIME_ORDER.get(s.time_of_day, 2), s.position))


def upcoming(template: list[Planned], today: date, done_today: Counter, days: int = 8) -> list[tuple[date, Planned]]:
    """Scheduled sessions from today on, skipping today's sessions that are already done."""
    out = []
    remaining_done = Counter(done_today)
    for offset in range(days):
        day = today + timedelta(days=offset)
        for session in _ordered([s for s in template if s.weekday == day.weekday()]):
            if offset == 0 and remaining_done[session.sport] > 0:
                remaining_done[session.sport] -= 1
                continue
            out.append((day, session))
    return out


def payload(day: date, session: Planned, today: date) -> dict:
    parts = [when(day, today)]
    if session.time_of_day:
        parts.append(TIME_LABELS[session.time_of_day].lower())
    return {
        "date": day.isoformat(),
        "when": " ".join(parts) if len(parts) == 1 else f"{parts[0]} {parts[1]}",
        "weekday": WEEKDAYS[day.weekday()],
        "time_of_day": session.time_of_day,
        "sport": session.sport,
        "focus": session.focus,
        "focus_label": FOCUS_LABELS.get(session.focus, session.focus),
        "minutes": session.minutes,
        "title": title(session),
    }

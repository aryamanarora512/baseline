"""The training calendar: the last 8 weeks (shown as 4 rows of two weeks), one
square per day, its colour from the day's effort points (training/effort.py),
plus streaks and last week's hours.

Pure functions: scored sessions and the athlete's settings go in, plain dicts
come out.
- A day belongs to the athlete's local calendar (Profile → Time zone).
- A day's effort is the sum of its sessions' effort points, so a morning swim
  and an evening run add up. Transitions between multisport legs are never training.
- A streak counts weeks in a row with at least one session, ending with the
  current week if it already has one (otherwise with last week, so a streak
  isn't lost on Monday morning). It looks at all history, not just 60 days.
"""

from collections import defaultdict
from datetime import date, timedelta

from . import effort
from .progress import Settings, week_of

CALCULATION_VERSION = "calendar-3"
WINDOW_WEEKS = 8  # whole weeks, starting on the profile's week start, ending with this one
WINDOW_DAYS = WINDOW_WEEKS * 7  # the most days the window can hold


def _streaks(active_weeks: set[date], current_week: date) -> tuple[int, int]:
    """(current streak, longest streak) in weeks."""
    longest = run = 0
    previous = None
    for week in sorted(active_weeks):
        run = run + 1 if previous is not None and week - previous == timedelta(weeks=1) else 1
        longest = max(longest, run)
        previous = week
    end = current_week if current_week in active_weeks else current_week - timedelta(weeks=1)
    current = 0
    while end in active_weeks:
        current += 1
        end -= timedelta(weeks=1)
    return current, longest


def _short(day: date) -> str:
    return f"{day:%a} {day:%b} {day.day}"


def build_calendar(scored: list[tuple[date, dict]], all_session_days: list[date], settings: Settings,
                   today: date) -> dict:
    """`scored` is (local date, effort.session_effort result) for sessions in the
    window; `all_session_days` is every session's local date, for streaks."""
    current_week = week_of(today, settings.week_start)
    first = current_week - timedelta(weeks=WINDOW_WEEKS - 1)
    by_day: dict[date, list[dict]] = defaultdict(list)
    for day, session in scored:
        if first <= day <= today:
            by_day[day].append(session)

    days = []
    for offset in range((today - first).days + 1):  # days after today haven't happened
        day = first + timedelta(days=offset)
        sessions = sorted(by_day.get(day, []), key=lambda s: s["points"] or 0, reverse=True)
        points = sum(s["points"] or 0 for s in sessions)
        days.append({
            "date": day.isoformat(),
            "label": _short(day),
            "sessions": len(sessions),
            "points": points,
            "minutes": sum(s["minutes"] or 0 for s in sessions),
            "shade": effort.shade(points, len(sessions)),
            "level": effort.level(points, len(sessions)),
            "items": sessions,
        })

    in_window = [s for d in days for s in d["items"]]
    weekly: dict[date, int] = defaultdict(int)
    for d in days:
        weekly[week_of(date.fromisoformat(d["date"]), settings.week_start)] += d["points"]
    # Complete weeks wholly inside the window, for "your usual week".
    complete = [points for week, points in weekly.items() if week >= first and week < current_week]
    usual = round(sum(complete) / len(complete)) if complete else None
    active_weeks = {week_of(day, settings.week_start) for day in all_session_days if day <= today}
    current_streak, longest_streak = _streaks(active_weeks, current_week)
    hardest = max((d for d in days if d["sessions"]), key=lambda d: d["points"], default=None)
    by_sport: dict[str, int] = defaultdict(int)
    for s in in_window:
        by_sport[s["sport"]] += s["points"] or 0
    total = sum(d["points"] for d in days)
    last_week = current_week - timedelta(weeks=1)
    last_week_minutes = sum(d["minutes"] for d in days if week_of(date.fromisoformat(d["date"]), settings.week_start) == last_week)

    return {
        "first_day": first.isoformat(),
        "today": today.isoformat(),
        "week_start": "monday" if settings.week_start == 0 else "sunday",
        "window_weeks": WINDOW_WEEKS,
        "days": days,
        "summary": {
            "sessions": len(in_window),
            "active_days": sum(1 for d in days if d["sessions"]),
            "points": total,
            "hours": round(sum(d["minutes"] for d in days) / 60),
            # The last complete week (Monday to Sunday, or Sunday to Saturday).
            "last_week_hours": round(last_week_minutes / 60, 1),
            "last_week_label": f"{last_week:%b} {last_week.day}–{last_week + timedelta(days=6):%b} {(last_week + timedelta(days=6)).day}",
            "this_week_points": weekly.get(current_week, 0),
            "usual_week_points": usual,
            "current_streak_weeks": current_streak,
            "longest_streak_weeks": longest_streak,
            "hardest_day": None if hardest is None else {"date": hardest["date"], "label": hardest["label"],
                                                         "points": hardest["points"]},
            "by_sport": [{"sport": sport, "label": effort.SPORT_NOUNS.get(sport, sport), "points": points,
                          "share": round(points / total, 3) if total else 0.0}
                         for sport, points in sorted(by_sport.items(), key=lambda item: -item[1])],
            "assumed_sessions": sum(1 for s in in_window if s["basis"] == "assumed"),
        },
        "scale": {"cap": effort.SHADE_CAP, "levels": list(effort.LEVELS)},
        "definition": (
            "Each square is a day; brighter means more training. Effort points combine time and intensity: rides with "
            "power use hours × intensity² × 100 (an hour at FTP = 100), sessions with heart rate use time in each "
            "heart-rate zone, and lifting counts 3 points per set. Swimming counts double and running 1.5×, because "
            "an hour of each is harder than an hour of riding. A day adds up all its sessions."),
        "calculation_version": f"{CALCULATION_VERSION}, {effort.CALCULATION_VERSION}",
    }

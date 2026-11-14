"""Checks a whole plan before it's shown or saved, whoever asked for it.

planner.py is built to keep these rules; this checks the result anyway, the way
plan_changes.validate checks every edit. A plan that fails isn't saved, and the reason
says which rule broke. Pure: sessions go in, problems come out.
"""

from collections import defaultdict

from . import planner
from .plan_templates import TEMPLATES


def problems(setup: planner.Setup, sessions: list[planner.DatedSession]) -> list[str]:
    found: list[str] = []
    sports = {g.sport for g in setup.goals}
    weeks: dict[int, list[planner.DatedSession]] = defaultdict(list)
    for session in sessions:
        weeks[session.week_index].append(session)
        template = session.template
        if TEMPLATES.get(template.key) is not template:
            found.append(f"{template.key} isn't in the session library.")
            continue
        if template.sport not in sports:
            found.append(f"{template.title} is for a sport with no goal.")
        if not template.min_minutes <= session.minutes <= template.max_minutes:
            found.append(f"{template.title} runs {session.minutes} minutes, outside {template.min_minutes}–{template.max_minutes}.")
        segments = session.structure.get("segments")
        if segments is not None and (sum(s["minutes"] for s in segments) != session.minutes or any(s["minutes"] < 1 for s in segments)):
            found.append(f"{template.title}'s blocks don't add up to {session.minutes} minutes.")
        reason = planner.unsuited(template, setup)
        if reason and template.key not in (planner.EASY.get(template.sport), "lift_a", "lift_b"):
            found.append(f"{template.title} needs {reason}.")
        cap = planner.spike_cap(template.sport, setup)
        if cap is not None and session.minutes > max(cap, template.min_minutes):
            found.append(f"{template.title} is more than 10% past the longest recent run.")
    hard_days = sorted(s.date for s in sessions if s.template.intensity == "hard")
    if any((b - a).days == 1 for a, b in zip(hard_days, hard_days[1:])):
        found.append("Two hard sessions are on consecutive days.")
    for index, week in weeks.items():
        if sum(s.minutes for s in week) > setup.weekly_minutes:
            found.append(f"Week {index + 1} is over the weekly time.")
        if sum(s.template.intensity == "hard" for s in week) > planner.HARD_LIMIT[setup.experience]:
            found.append(f"Week {index + 1} has more hard sessions than this experience allows.")
    if planner.RECOVERY_WEEK in weeks and weeks[planner.RECOVERY_WEEK]:
        light = weeks[planner.RECOVERY_WEEK]
        heaviest = max((weeks[i] for i in range(planner.RECOVERY_WEEK) if weeks[i]), key=lambda w: sum(s.minutes for s in w), default=None)
        if heaviest and any(s.template.intensity == "hard" for s in light):
            found.append("The lighter week has a hard session.")
        if heaviest and sum(s.minutes for s in light) > sum(s.minutes for s in heaviest):
            found.append("The lighter week is longer than the building weeks.")
    return found

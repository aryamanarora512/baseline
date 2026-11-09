"""Scores whole plans against checks that come from the knowledge library.

    python manage.py plan_eval --snapshot    save this planner's plans for the fixed athletes
    python manage.py plan_eval               score every saved snapshot side by side

The athletes are invented and fixed, so two planners always face the same people. It never
touches the database. These checks show a plan follows the rules we chose. They can't show
that anyone gets fitter: only real training over months could do that.
"""

import json
from datetime import date
from itertools import product
from pathlib import Path

from django.core.management.base import BaseCommand

from training import planner

HERE = Path(__file__).resolve().parents[2] / "evals" / "results"
START = date(2026, 11, 2)  # a Monday, so every plan has four full weeks
GOALS = {
    "ride_stronger_lift": (("cycling", "primary", "faster"), ("strength", "secondary", "stronger")),
    "ride_further": (("cycling", "primary", "further"),),
    "run_faster_keep_riding": (("running", "primary", "faster"), ("cycling", "maintain", "")),
    "run_further_keep_lifting": (("running", "primary", "further"), ("strength", "maintain", "")),
    "get_stronger_keep_running": (("strength", "primary", "stronger"), ("running", "maintain", "")),
}
DAYS = {"three": (1, 3, 5), "four": (0, 2, 4, 5), "six": (0, 1, 2, 3, 5, 6)}
BUDGETS = (150, 240, 360, 540)
EXPERIENCE = {"new": 1, "some": 3, "experienced": 5}
LONGEST_RECORDED_RUN = {"new": 25, "some": 45, "experienced": 70}
CAP = 1.10


def athletes():
    for experience, (goal, goals), (days_name, days), budget in product(EXPERIENCE, GOALS.items(), DAYS.items(), BUDGETS):
        yield {"name": f"{experience}/{goal}/{days_name}/{budget}", "experience": experience, "goals": goals, "days": days, "budget": budget,
               "recent": EXPERIENCE[experience], "longest_run": LONGEST_RECORDED_RUN[experience]}


def _setup(athlete: dict) -> planner.Setup:
    extra = {}
    if "longest_recent" in planner.Setup.__dataclass_fields__:  # older planners didn't read this
        extra["longest_recent"] = {"running": athlete["longest_run"]}
    return planner.Setup(goals=tuple(planner.Goal(*g) for g in athlete["goals"]), experience=athlete["experience"],
                         weekly_minutes=athlete["budget"], days=tuple(planner.Day(d) for d in athlete["days"]),
                         recent_sessions_per_week=athlete["recent"], recent_source="recorded", has_ftp=True, has_lifts=True, **extra)


def snapshot() -> dict:
    plans = {}
    for athlete in athletes():
        setup = _setup(athlete)
        result = planner.build(setup)
        sessions = planner.expand(result, setup, START, 0) if result.status == "ready" else []
        plans[athlete["name"]] = [{"date": s.date.isoformat(), "week": s.week_index, "recovery": s.recovery_week, "key": s.template.key,
                                   "sport": s.template.sport, "intensity": s.template.intensity, "long": s.template.is_long, "minutes": s.minutes,
                                   "work": sum(b["minutes"] for b in s.structure.get("segments", []) if b["effort"] >= 3),
                                   "segments_total": sum(b["minutes"] for b in s.structure.get("segments", [])),
                                   "sets": sum(e["sets"] for e in s.structure.get("exercises", []))} for s in sessions]
    return plans


def _week(sessions: list[dict], week: int) -> list[dict]:
    return [s for s in sessions if s["week"] == week]


def checks(athlete: dict, sessions: list[dict]) -> dict[str, bool | None]:
    """True passes, False fails, None doesn't apply to this athlete."""
    primary = athlete["goals"][0]
    hard = [s for s in sessions if s["intensity"] == "hard"]
    hard_by_week = [sum(s["work"] for s in hard if s["week"] == w) for w in range(3)]
    maintained = [g[0] for g in athlete["goals"] if g[1] == "maintain" and g[0] != "strength"]
    keeps_intensity = None
    if maintained and athlete["experience"] != "new":
        chosen = [s for s in _week(sessions, 0) if s["sport"] == maintained[0]]
        keeps_intensity = any(s["work"] > 0 for s in chosen) if chosen else None
    weeks = [_week(sessions, w) for w in range(4)]
    totals = [sum(s["minutes"] for s in w) for w in weeks]
    days_hard = sorted(date.fromisoformat(s["date"]) for s in hard)
    return {
        # Hard rules: any planner has to keep these.
        "within_budget": all(t <= athlete["budget"] for t in totals),
        "no_hard_side_by_side": all((b - a).days > 1 for a, b in zip(days_hard, days_hard[1:])),
        "blocks_fill_session": all(s["segments_total"] in (0, s["minutes"]) for s in sessions),
        # Lighter in time, or, when everything is already at its shortest, in sets.
        "lighter_last_week": (totals[3] < max(totals[:3]) or (totals[3] == max(totals[:3]) and sum(s["sets"] for s in weeks[3]) < max(
            sum(s["sets"] for s in w) for w in weeks[:3]))) if sessions else None,
        # From the knowledge library.
        "hard_work_progresses": hard_by_week[2] > hard_by_week[0] if any(hard_by_week) else None,  # lifting.progressive_overload, cycling.vo2_intervals
        "run_within_10pct_of_longest": all(s["minutes"] <= round(athlete["longest_run"] * CAP) for s in sessions if s["sport"] == "running"),  # running.long_run
        "maintenance_keeps_intensity": keeps_intensity,  # shared.endurance_maintenance
        "new_athletes_no_hard_work": (not hard) if athlete["experience"] == "new" else None,
        "strength_goal_twice_a_week": sum(s["sport"] == "strength" for s in weeks[0]) >= 2 if primary[0] == "strength" and len(athlete["days"]) >= 3 else None,  # lifting.frequency
        "main_goal_gets_most_time": (sum(s["minutes"] for s in weeks[0] if s["sport"] == primary[0]) >= max(
            (sum(s["minutes"] for s in weeks[0] if s["sport"] == g[0]) for g in athlete["goals"]), default=0)) if sessions else None,
    }


def score(plans: dict) -> dict:
    tally: dict[str, list[int]] = {}
    failures: dict[str, list[str]] = {}
    for athlete in athletes():
        for name, passed in checks(athlete, plans[athlete["name"]]).items():
            if passed is None:
                continue
            tally.setdefault(name, [0, 0])
            tally[name][0] += bool(passed)
            tally[name][1] += 1
            if not passed:
                failures.setdefault(name, []).append(athlete["name"])
    return {"tally": tally, "failures": failures}


class Command(BaseCommand):
    help = "Scores plans for a fixed set of invented athletes."

    def add_arguments(self, parser):
        parser.add_argument("--snapshot", action="store_true", help="Save this planner's plans.")
        parser.add_argument("--show-failures", action="store_true")

    def handle(self, *args, **options):
        HERE.mkdir(exist_ok=True)
        if options["snapshot"]:
            (HERE / f"plans-{planner.VERSION}.json").write_text(json.dumps(snapshot(), indent=0) + "\n")
            self.stdout.write(f"Saved plans-{planner.VERSION}.json")
        scored = {path.stem.removeprefix("plans-"): score(json.loads(path.read_text())) for path in sorted(HERE.glob("plans-*.json"))}
        names = sorted({n for s in scored.values() for n in s["tally"]})
        self.stdout.write(f"{'':34}" + "".join(f"{v:>14}" for v in scored))
        for name in names:
            self.stdout.write(f"{name:34}" + "".join(f"{'/'.join(map(str, s['tally'].get(name, ['-', '-']))):>14}" for s in scored.values()))
        if options["show_failures"]:
            for version, result in scored.items():
                for name, who in result["failures"].items():
                    self.stdout.write(f"{version} {name}: {len(who)} e.g. {who[:4]}")

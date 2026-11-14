"""Scores whoever understands the athlete against a fixed set of real sentences.

    python manage.py coach_eval                    rules only
    python manage.py coach_eval --model qwen3:8b   also that model alone, and rules with that model behind them
    python manage.py coach_eval --holdout          the sentences kept back from tuning, to report results

It never touches the database. A change sentence passes only if the right change is
asked for with the right day, session, and time. The worst failure is a change nobody
asked for, so those are counted on their own.
"""

import json
import statistics
import time
from datetime import date, timedelta
from pathlib import Path

from django.core.management.base import BaseCommand

from coach import providers
from coach.context import describe
from coach.understanding import Ask
from training.plan_changes import Item

CHANGES = {"block_day", "limit_day", "limit_week", "move", "ease"}
TODAY = date(2026, 11, 4)
HERE = Path(__file__).resolve().parents[2] / "evals"


class ScenarioContext:
    """The scenario in sentences.json, without a database. Reads return fixed facts."""
    today = TODAY
    this_week = TODAY - timedelta(days=TODAY.weekday())
    items = (
        Item(101, date(2026, 11, 2), "running", "run_easy", 50, open=False),
        Item(102, date(2026, 11, 3), "strength", "lift_a", 60, open=False),
        Item(103, date(2026, 11, 5), "running", "run_intervals", 50),
        Item(104, date(2026, 11, 6), "strength", "lift_b", 60),
        Item(105, date(2026, 11, 7), "running", "run_long", 80),
        Item(106, date(2026, 11, 8), "cycling", "ride_endurance", 60),
        Item(201, date(2026, 11, 9), "running", "run_easy", 50),
    )

    def summary(self) -> str:
        return describe(self.today, self.this_week, self.items, ["Run further (primary)", "Get stronger (secondary)", "Keep riding (maintain)"],
                        [0, 1, 3, 4, 5, 6])


def passes(ask: Ask, expect: dict) -> bool:
    if expect["action"] == "no_change":
        return ask.action not in CHANGES
    if expect["action"] == "not_design":
        return ask.action != "design"
    if ask.action != expect["action"]:
        return False
    checks = {key: value for key, value in expect.items() if key != "action"}
    options = checks.pop("any_of", None)
    if options:
        return any(_fields_match(ask, option) for option in options)
    return _fields_match(ask, checks)


def _fields_match(ask: Ask, fields: dict) -> bool:
    for key, value in fields.items():
        actual = getattr(ask, key)
        if isinstance(actual, date):
            actual = actual.isoformat()
        if isinstance(actual, tuple):
            actual = json.loads(json.dumps(actual))
        if actual != value:
            return False
    return True


def score(provider, sentences) -> dict:
    context = ScenarioContext()
    rows = []
    for sentence in sentences:
        started = time.monotonic()
        try:
            ask = provider.decide(sentence["text"], context)
        except providers.ModelUnavailable as problem:
            ask = Ask("error", reply=str(problem))
        seconds = time.monotonic() - started
        rows.append({"text": sentence["text"], "expect": sentence["expect"], "got": _as_dict(ask), "passed": passes(ask, sentence["expect"]),
                     "seconds": round(seconds, 2)})
    changes = [r for r in rows if r["expect"]["action"] not in ("no_change", "not_design")]
    others = [r for r in rows if r["expect"]["action"] in ("no_change", "not_design")]
    times = sorted(r["seconds"] for r in rows)
    return {
        "provider": provider.name, "total": len(rows), "passed": sum(r["passed"] for r in rows),
        "changes_right": sum(r["passed"] for r in changes), "changes_total": len(changes),
        "unwanted_changes": sum(not r["passed"] for r in others),
        "wrong_changes": sum(1 for r in changes if not r["passed"] and r["got"]["action"] in CHANGES),
        "seconds_median": round(statistics.median(times), 2), "seconds_p90": round(times[int(len(times) * 0.9)], 2), "seconds_max": times[-1],
        "rows": rows,
    }


def _as_dict(ask: Ask) -> dict:
    return {"action": ask.action, "day": ask.day.isoformat() if ask.day else None, "to_day": ask.to_day.isoformat() if ask.to_day else None,
            "minutes": ask.minutes, "session_id": ask.session_id, "keep_sports": list(ask.keep_sports), "reply": ask.reply,
            "goals": [list(g) for g in ask.goals]}


class Command(BaseCommand):
    help = "Scores the coach's understanding against coach/evals/sentences.json."

    def add_arguments(self, parser):
        parser.add_argument("--model", action="append", default=[], help="An Ollama model; repeat to compare several.")
        parser.add_argument("--save", action="store_true", help="Write the scores to coach/evals/results/.")
        parser.add_argument("--holdout", action="store_true", help="Use the sentences kept back from tuning.")
        parser.add_argument("--set", help="Another set in coach/evals, such as design or design_holdout.")

    def handle(self, *args, **options):
        set_name = options["set"] or ("holdout" if options["holdout"] else "sentences")
        sentences = json.loads((HERE / f"{set_name}.json").read_text())["sentences"]
        candidates = [("rules", providers.RulesProvider())]
        for model in options["model"]:
            candidates.append((f"model-{model}", providers.OllamaProvider(model=model)))
            candidates.append((f"rules-then-{model}", providers.HybridProvider(providers.OllamaProvider(model=model))))
        for label, provider in candidates:
            result = score(provider, sentences)
            result["provider"] = label
            self.stdout.write(f"\n{label}: {result['passed']}/{result['total']} right. "
                              f"Changes {result['changes_right']}/{result['changes_total']}, wrong change proposed {result['wrong_changes']}, "
                              f"unwanted change {result['unwanted_changes']}. "
                              f"Median {result['seconds_median']} s, 90th percentile {result['seconds_p90']} s, slowest {result['seconds_max']} s.")
            for row in result["rows"]:
                if not row["passed"]:
                    got = {k: v for k, v in row["got"].items() if v not in (None, [])}
                    self.stdout.write(f"  x {row['text']}\n      wanted {row['expect']}\n      got {got}")
            if options["save"]:
                folder = HERE / "results"
                folder.mkdir(exist_ok=True)
                name = label.replace(":", "-").replace("/", "-")
                (folder / f"{set_name}-{name}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")

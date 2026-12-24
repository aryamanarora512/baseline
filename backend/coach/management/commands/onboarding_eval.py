"""Scores how well the open answer at the end of onboarding is read, against fixed cases.

    python manage.py onboarding_eval                    rules only
    python manage.py onboarding_eval --model qwen3:8b   also the model, with rules behind it
    python manage.py onboarding_eval --holdout          the cases kept back from tuning, to report

It never touches the database. A case passes only if every part of the setup comes out as
expected: the goals and their roles, the race date, days, time of day, longest session,
safety, and what can't be planned. The worst failure is something the athlete never said,
so fields filled when nothing was expected are counted on their own, as invented.
"""

import json
import statistics
import time
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand

from coach import onboarding, providers

HERE = Path(__file__).resolve().parents[2] / "evals"
ANSWERS = {"experience": "some", "recent_sessions_per_week": 3, "weekly_minutes": 300, "days": list(range(7))}
FIELDS = ("status", "goals", "choices", "target_date", "event_month", "time_of_day", "days_removed", "longest", "safety", "not_planned")
EMPTY = {"status": "ready", "goals": None, "choices": None, "target_date": None, "event_month": None, "time_of_day": None,
         "days_removed": [], "longest": None, "safety": False, "not_planned": []}


def outcome(result: dict, case: dict) -> dict:
    """The parts of a result the cases describe, in the cases' terms."""
    # Since decision 061 the coach may reply with a question ("conversation") while the summary
    # is already made, and the athlete can go straight to it. This scores how the answer was
    # read, so that counts as ready; the reply itself is scored by dialogue_eval.
    status = "ready" if result["status"] == "conversation" else result["status"]
    got = dict(EMPTY, status=status)
    if status == "choose_main":
        got["choices"] = sorted(o["value"] for o in result["follow_up"]["options"])
    if status == "ready":
        setup = result["input"]
        got["goals"] = sorted([g["sport"], g["role"], g["kind"]] for g in setup["goals"])
        primary = next(g for g in setup["goals"] if g["role"] == "primary")
        got["target_date"] = primary["target_date"]
        month = next((h for h in result["heard"] if h["topic"] == "date" and "Tell me the day" in h["text"]), None)
        if month:
            got["event_month"] = _month(month["text"], case)
        got["time_of_day"] = setup["days"][0]["time_of_day"] or None
        got["days_removed"] = sorted(set(case.get("answers", {}).get("days", ANSWERS["days"])) - {d["weekday"] for d in setup["days"]})
        got["longest"] = setup["longest_session_minutes"]
        got["not_planned"] = sorted(_topic(h["text"]) for h in result["heard"] if h["topic"] == "not_planned")
    got["safety"] = result["safety"] is not None
    return got


def _topic(text: str) -> str:
    return next(topic for topic, line in onboarding.NOT_PLANNED.items() if line == text)


def _month(text: str, case: dict) -> str:
    from datetime import datetime
    words = text.split(" is in ")[1].split(".")[0]
    return datetime.strptime(words, "%B %Y").strftime("%Y-%m")


def expected(case: dict) -> dict:
    want = dict(EMPTY, **case["expect"])
    for key in ("goals", "choices", "days_removed", "not_planned"):
        if want[key] is not None:
            want[key] = sorted(want[key])
    return want


def score(model, cases: list[dict], today: date, strategy: str = onboarding.STRATEGY) -> dict:
    rows = []
    for case in cases:
        answers = {**ANSWERS, "sports": case["sports"], **case.get("answers", {})}
        started = time.monotonic()
        result = onboarding.interpret(answers, case["text"], today, model=model, main_goal=case.get("main_goal"), strategy=strategy)
        seconds = round(time.monotonic() - started, 2)
        got, want = outcome(result, case), expected(case)
        wrong = [f for f in FIELDS if got[f] != want[f]]
        invented = [f for f in wrong if want[f] in (None, [], False) and f not in ("goals", "choices", "status")]
        rows.append({"text": case["text"], "read_by": result["read_by"], "passed": not wrong, "wrong": wrong, "invented": invented,
                     "got": {f: got[f] for f in wrong}, "want": {f: want[f] for f in wrong}, "seconds": seconds})
    times = sorted(r["seconds"] for r in rows)
    return {"total": len(rows), "passed": sum(r["passed"] for r in rows), "invented": sum(len(r["invented"]) for r in rows),
            "goals_right": sum("goals" not in r["wrong"] and "status" not in r["wrong"] for r in rows),
            "read_by_rules": sum(r["read_by"] == "rules" for r in rows),
            "used_model": sum(r["read_by"] not in ("rules",) for r in rows),
            "seconds_median": statistics.median(times), "seconds_max": times[-1], "rows": rows}


class Command(BaseCommand):
    help = "Scores how onboarding reads open answers, against coach/evals/onboarding_answers.json."

    def add_arguments(self, parser):
        parser.add_argument("--model", action="append", default=[], help="An Ollama model; repeat to compare several.")
        parser.add_argument("--holdout", action="store_true", help="Use the cases kept back from tuning.")
        parser.add_argument("--save", action="store_true", help="Write the scores to coach/evals/results/.")

    def handle(self, *args, **options):
        set_name = "onboarding_holdout" if options["holdout"] else "onboarding_answers"
        data = json.loads((HERE / f"{set_name}.json").read_text())
        today = date.fromisoformat(data["today"])
        candidates = [("rules", None, onboarding.STRATEGY)]
        for name in options["model"]:
            model = providers.OllamaProvider(model=name)
            candidates += [(f"model-{name}", model, "model"), (f"rules-then-{name}", model, "rules_then_model")]
        for label, model, strategy in candidates:
            if model is not None and not model.available():
                self.stdout.write(f"\n{label}: the model isn't running, so it wasn't scored.")
                continue
            result = score(model, data["cases"], today, strategy)
            self.stdout.write(f"\n{label}: {result['passed']}/{result['total']} fully right, goals right in {result['goals_right']}, "
                              f"invented {result['invented']}, read by rules {result['read_by_rules']}. "
                              f"Median {result['seconds_median']} s, slowest {result['seconds_max']} s.")
            for row in result["rows"]:
                if not row["passed"]:
                    self.stdout.write(f"  x {row['text']}\n      wanted {row['want']}\n      got    {row['got']}")
            if options["save"]:
                folder = HERE / "results"
                folder.mkdir(exist_ok=True)
                (folder / f"{set_name}-{label.replace(':', '-')}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")

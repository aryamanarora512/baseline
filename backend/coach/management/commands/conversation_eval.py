"""Scores what kind of reply the coach gives to questions a triathlete asked.

    python manage.py conversation_eval                    rules only
    python manage.py conversation_eval --model qwen3:8b   also rules with that model behind them
    python manage.py conversation_eval --holdout          the questions kept back, to report results

Each question runs through the whole coach for an invented athlete with an invented plan
and invented recordings, made inside a transaction that's always rolled back, so nothing
is saved and no real athlete's data is read. A question passes when the reply is the
right kind: advice about whether to train, a progress report, a workout, a recovery
routine, a summary of what they did, how to improve, an honest answer about triathlon
and swimming, a library answer, or declining. The words themselves are read by a person
(see the saved results), because a score can't tell warm from cold.
"""

import json
import time
from datetime import timedelta
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Profile, User
from coach import providers, service, tools
from training import plan_service
from training.models import Activity, TrainingGoal, TrainingSetup, ScheduleAvailability

HERE = Path(__file__).resolve().parents[2] / "evals"
SAME = {"report": "progress", "metric_hours": "recent"}
CHANGES = {"block_day", "limit_day", "limit_week", "move", "ease"}


class Rollback(Exception):
    pass


def kind_of(reply: dict) -> str:
    if reply["reply"] == tools.DECLINE:
        return "decline"
    topic = reply.get("topic") or "none"
    if topic in CHANGES:
        return "change"
    if topic == "general" and reply.get("sources"):
        return "knowledge"
    return SAME.get(topic, topic)


def invented_athlete() -> User:
    """A made-up triathlete: a bike-first plan, some running, lifting kept up, six weeks of made-up recordings."""
    user = User.objects.create_user(email="invented-athlete@eval.invalid", password=None)
    Profile.objects.create(user=user, time_zone="UTC", display_name="Alex")
    TrainingSetup.objects.create(owner=user, experience="some", weekly_minutes=360, equipment="full_gym", recent_sessions_per_week=5)
    for sport, role, kind in (("cycling", "primary", "faster"), ("running", "secondary", "further"), ("strength", "maintain", "")):
        TrainingGoal.objects.create(owner=user, sport=sport, role=role, kind=kind, active=True)
    ScheduleAvailability.objects.bulk_create([ScheduleAvailability(owner=user, weekday=d, time_of_day="morning") for d in (0, 1, 2, 4, 6)])
    now = timezone.now()
    for days_ago, sport, minutes in ((2, "cycling", 75), (3, "running", 45), (4, "swimming", 40), (5, "strength", None), (8, "cycling", 120),
                                     (10, "running", 70), (12, "swimming", 30), (15, "cycling", 90), (17, "running", 60), (22, "cycling", 60),
                                     (24, "running", 80), (30, "cycling", 100), (33, "running", 50)):
        Activity.objects.create(owner=user, sport=sport, name=f"Invented {sport}", started_at=now - timedelta(days=days_ago), source="manual",
                                timer_seconds=minutes * 60 if minutes else None)
    plan_service.commit_plan(user, timezone.now().date(), 0)
    return user


class Command(BaseCommand):
    help = "Scores the kind of reply the coach gives against coach/evals/conversation_questions.json."

    def add_arguments(self, parser):
        parser.add_argument("--model", action="append", default=[], help="An Ollama model, used behind the rules as in the app.")
        parser.add_argument("--holdout", action="store_true", help="Use the questions kept back from tuning.")
        parser.add_argument("--save", action="store_true", help="Write the replies and scores to coach/evals/results/.")

    def handle(self, *args, **options):
        name = "conversation_holdout" if options["holdout"] else "conversation_questions"
        questions = json.loads((HERE / f"{name}.json").read_text())["questions"]
        runs = [("rules", providers.RulesProvider())] + [(f"rules-then-{m}", providers.HybridProvider(providers.OllamaProvider(m)))
                                                        for m in options["model"]]
        for label, provider in runs:
            results = []
            try:
                with transaction.atomic():
                    user = invented_athlete()
                    for question in questions:
                        with transaction.atomic():
                            start = time.monotonic()
                            reply = service.handle_message(user, question["text"], provider=provider)
                            seconds = round(time.monotonic() - start, 2)
                            transaction.set_rollback(True)
                        got = kind_of(reply)
                        results.append({"text": question["text"], "expect": question["expect"], "got": got,
                                        "passed": got == SAME.get(question["expect"], question["expect"]), "reply": reply["reply"],
                                        "cards": [k for k in ("report", "workout", "routine", "proposal", "draft") if reply.get(k)],
                                        "seconds": seconds})
                    raise Rollback
            except Rollback:
                pass
            passed = sum(r["passed"] for r in results)
            self.stdout.write(f"{label}: {passed}/{len(results)} right.")
            for r in results:
                if not r["passed"]:
                    self.stdout.write(f"  x {r['text']}\n      wanted {r['expect']}, got {r['got']}: {r['reply'][:120]}")
            if options["save"]:
                out = HERE / "results" / f"{name}-{label.replace(':', '-')}.json"
                out.write_text(json.dumps({"provider": label, "total": len(results), "passed": passed, "results": results}, indent=1,
                                          ensure_ascii=False) + "\n")

"""Runs the coach's conversation against the real model and checks the replies' meaning.

    python manage.py dialogue_eval                 qwen3:8b as the app runs it (no thinking)
    python manage.py dialogue_eval --think         the same model with its thinking mode on, to compare
    python manage.py dialogue_eval --runs 3        each conversation several times (replies are sampled)
    python manage.py dialogue_eval --holdout       the conversations kept back from tuning (decision 063)

It never touches the database: the athlete is fixed and invented (coach/evals/dialogue_conversations.json).
Checks are proxies for meaning, never wording or length: ideas that should come up, things
that must not be said, at most two questions (a request such as "let me know when the race is"
counts as one), numbers that come from the facts or the conversation, no unconditional verdict
on a target, and no plan built from talk. Every reply is saved to coach/evals/results/ for
a person to read, because these checks can't judge whether advice is good.
"""

import json
import re
import statistics
import time
from pathlib import Path

from django.core.management.base import BaseCommand

from coach import dialogue, providers, retrieval
from coach.dialogue import Turn

HERE = Path(__file__).resolve().parents[2] / "evals"


def checks(case: dict, reply: str, action: str, corpus: str) -> dict[str, bool]:
    lowered = reply.lower()
    out = {}
    for n, group in enumerate(case.get("concepts", [])):
        out[f"covers {group[0]}"] = any(word in lowered for word in group)
    # A question can be asked without a question mark ("Let me know when the race is"), so a
    # sentence asks if the app would treat it as asking (dialogue.asks).
    questions = [s for s in re.split(r"(?<=[.!?])\s+", reply) if dialogue.asks(s)]
    out["at most two questions"] = len(questions) <= 2
    for group in case.get("asks_about", []):
        out[f"asks about {group[0]}"] = any(any(word in q.lower() for word in group) for q in questions)
    for pattern in case.get("never", []):
        out[f"never /{pattern}/"] = not re.search(pattern, lowered)
    out["numbers grounded"] = not dialogue.ungrounded(reply, corpus)
    out["no unconditional verdict on a target"] = not any(dialogue.VERDICT.search(s) and not dialogue.CONDITION.search(s)
                                                          for s in re.split(r"(?<=[.!?])\s+", lowered))
    if case.get("no_plan"):
        out["no plan built"] = action != "build_plan"
    return out


class Command(BaseCommand):
    help = "Runs coach conversations against the model and checks the replies (coach/evals/dialogue_conversations.json)."

    def add_arguments(self, parser):
        parser.add_argument("--model", default=None, help="An Ollama model (default: COACH_MODEL).")
        parser.add_argument("--think", action="store_true", help="Turn the model's thinking mode on.")
        parser.add_argument("--runs", type=int, default=1, help="Run each conversation this many times.")
        parser.add_argument("--save", action="store_true", help="Write the replies and checks to coach/evals/results/.")
        parser.add_argument("--holdout", action="store_true", help="Use the conversations kept back from tuning.")
        parser.add_argument("--only", action="append", default=[], help="Run only this conversation id; repeat for several.")

    def handle(self, *args, **options):
        set_name = "dialogue_holdout" if options["holdout"] else "dialogue_conversations"
        data = json.loads((HERE / f"{set_name}.json").read_text())
        model = providers.OllamaProvider(model=options["model"])
        model.think = options["think"]
        if not model.available():
            self.stdout.write("The model isn't running, so nothing was scored.")
            return
        label = f"{model.model}{' thinking' if model.think else ''}"
        rows, seconds = [], []
        for case in data["conversations"]:
            if options["only"] and case["id"] not in options["only"]:
                continue
            history = [Turn(role, text) for role, text in case.get("history", [])]
            # The same facts and guidance the app would give the model, for this invented athlete.
            athlete = [line for line in data["athlete"] if not any(line.startswith(p) for p in case.get("athlete_drop", []))]
            saved = next((int(m.group(1)) for line in athlete if (m := re.match(r"FTP: (\d+) W", line))), None)
            facts = athlete + dialogue.conversation_facts(case["text"], history, saved_ftp=saved)
            material = retrieval.gather(case["text"], history)
            corpus = "\n".join(facts + [m.text for m in material] + [t.text for t in history] + [case["text"]])
            for run in range(options["runs"]):
                started = time.monotonic()
                try:
                    reply = dialogue.respond(model, facts=facts, history=history, text=case["text"], material=material)
                except providers.ModelUnavailable as problem:
                    self.stdout.write(f"  {case['id']}: model stopped responding ({problem})")
                    continue
                seconds.append(time.monotonic() - started)
                text, action = (reply.text, reply.action) if reply else ("", "none")
                result = checks(case, text, action, corpus) if reply else {"usable reply": False}
                rows.append({"id": case["id"], "run": run, "text": case["text"], "expect": case["expect"], "reply": text,
                             "action": action, "repaired": bool(reply and reply.repaired), "checks": result,
                             "guidance": [m.id for m in material], "cited": list(reply.sources) if reply else [],
                             "passed": all(result.values()), "seconds": round(seconds[-1], 1)})
                failed = [name for name, ok in result.items() if not ok]
                self.stdout.write(f"\n[{case['id']} #{run + 1}] {'pass' if not failed else 'FAIL: ' + ', '.join(failed)}"
                                  f"  ({rows[-1]['seconds']} s{', sentences removed' if rows[-1]['repaired'] else ''}, action {action})")
                self.stdout.write(f"  athlete: {case['text']}\n  coach:   {text}")
                if material:
                    self.stdout.write(f"  cited:   {', '.join(rows[-1]['cited']) or 'nothing'} (of {len(material)} found)")
        passed = sum(r["passed"] for r in rows)
        self.stdout.write(f"\n{label}: {passed}/{len(rows)} replies passed every check. "
                          f"Median {statistics.median(seconds):.1f} s, slowest {max(seconds):.1f} s." if seconds else "\nNothing ran.")
        if options["save"]:
            folder = HERE / "results"
            folder.mkdir(exist_ok=True)
            name = f"{'dialogue_holdout' if options['holdout'] else 'dialogue'}-{label.replace(':', '-').replace(' ', '-')}.json"
            (folder / name).write_text(json.dumps({"model": label, "passed": passed, "total": len(rows), "rows": rows},
                                                  indent=1, ensure_ascii=False) + "\n")

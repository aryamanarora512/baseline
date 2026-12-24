"""Prompts for supervised fine-tuning, in exactly the form the app sends them (decision 062).

    python manage.py coach_sft_export out.jsonl                    the tuning conversations, no replies
    python manage.py coach_sft_export out.jsonl --draft            with the current model's reply as a draft to edit

Each line is one example: the messages the model would get (instructions, facts, guidance,
the conversation so far, and the athlete's message) and the JSON form its answer must take.
`reply` is empty, or a draft, and `approved` is false. A person writes or corrects each reply
and sets `approved` to true; only approved lines belong in a training set.

The rules this keeps (docs/COACH_KNOWLEDGE.md, "Training the AI"):
- Only invented conversations from coach/evals go in. Nothing an athlete said is ever exported.
- The held-back sets are refused, so they stay a fair test of a fine-tuned model.
- A model's reply is only ever a draft. Unverified answers are never marked approved.
"""

import json
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from coach import dialogue, providers, retrieval
from coach.dialogue import Turn

HERE = Path(__file__).resolve().parents[2] / "evals"


class Command(BaseCommand):
    help = "Writes fine-tuning prompts from the invented tuning conversations, for a person to answer."

    def add_arguments(self, parser):
        parser.add_argument("out", help="Where to write the examples, as JSON lines.")
        parser.add_argument("--set", default="dialogue_conversations", help="A conversation set in coach/evals.")
        parser.add_argument("--draft", action="store_true", help="Add the current model's reply as a draft to correct.")

    def handle(self, *args, **options):
        if "holdout" in options["set"]:
            raise CommandError("Held-back sets stay out of training, so they can still test the result.")
        data = json.loads((HERE / f"{options['set']}.json").read_text())
        model = providers.OllamaProvider() if options["draft"] else None
        if model and not model.available():
            raise CommandError("The model isn't running, so there's nothing to draft with.")
        lines = []
        for case in data["conversations"]:
            history = [Turn(role, text) for role, text in case.get("history", [])]
            athlete = [line for line in data["athlete"] if not any(line.startswith(p) for p in case.get("athlete_drop", []))]
            saved = next((int(m.group(1)) for line in athlete if (m := re.match(r"FTP: (\d+) W", line))), None)
            facts = athlete + dialogue.conversation_facts(case["text"], history, saved_ftp=saved)
            material = retrieval.gather(case["text"], history)
            draft = None
            if model:
                reply = dialogue.respond(model, facts=facts, history=history, text=case["text"], material=material)
                draft = {"reply": reply.text, "action": reply.action, "sources": list(reply.sources)} if reply else None
            lines.append({"id": case["id"], "expect": case["expect"],
                          "messages": dialogue.messages(facts, history, case["text"], "coach", material),
                          "format": dialogue.CITED_SCHEMA if material else dialogue.SCHEMA,
                          "answer": draft or {"reply": "", "action": "none", "sources": []},
                          "draft_by": model.name if draft else None, "approved": False})
        Path(options["out"]).write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines))
        self.stdout.write(f"Wrote {len(lines)} examples to {options['out']}. None is approved: a person writes or checks each answer.")

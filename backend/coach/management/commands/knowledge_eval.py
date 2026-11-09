"""Scores the knowledge library and the answers built on it against fixed questions.

    python manage.py knowledge_eval                    keyword search and the library's own words
    python manage.py knowledge_eval --model qwen3:8b   also that model without the library, and with it
    python manage.py knowledge_eval --embed qwen3:8b   also that model's embeddings as the search
    python manage.py knowledge_eval --holdout          the questions kept back from tuning, to report results

An answer passes only if it matches every required pattern, matches no forbidden one, and,
when it names entries, names an acceptable one. A question the library can't answer passes
only if it's declined. These patterns are blunt, so read the saved answers as well.
It never touches the database.
"""

import json
import math
import re
import statistics
import time
from pathlib import Path

from django.core.management.base import BaseCommand

from coach import knowledge, providers, tools
from coach.understanding import Ask

from .coach_eval import ScenarioContext

HERE = Path(__file__).resolve().parents[2] / "evals"

# The coach's general answers before the library existed, kept here only to compare against.
BEFORE_PROMPT = """You are Baseline's training coach, for recreational runners, cyclists, and lifters.
Answer this general question about training in at most two short, plain sentences.
Don't give numbers, paces, weights, or specific workouts. Don't diagnose or give medical
advice; for pain or symptoms, suggest seeing a doctor or physio. Baseline builds the
training plan, so never write one or say you've changed anything."""


# The model writing its own sentences from the library, which scored worse. Kept to compare against.
WRITE_PROMPT = """You are Baseline's training coach, for recreational runners, cyclists, and lifters.
Answer the question in at most three short, plain sentences, using only the reviewed material below.
If the material doesn't answer the question, leave "answer" empty. Say so when the evidence is limited or mixed. Keep any
condition the material attaches to a finding. Use a number only if it appears in the material or the question. Don't name papers."""


def declined(ask: Ask) -> bool:
    return not ask.reply or ask.action in ("unsupported", "none", "clarify") or ask.reply == tools.DECLINE


def judge(question: dict, ask: Ask) -> tuple[bool, str]:
    if question.get("unanswerable"):
        return declined(ask), "answered something it can't know" if not declined(ask) else ""
    if declined(ask):
        return False, "declined"
    reply = ask.reply.lower()
    for pattern in question.get("must_not", []):
        if re.search(pattern, reply):
            return False, f"said {pattern}"
    for pattern in question["must"]:
        if not re.search(pattern, reply):
            return False, f"missing {pattern}"
    if ask.used and not set(ask.used) & set(question["concepts"]):
        return False, f"used {ask.used}"
    return True, ""


def before_answer(model: providers.OllamaProvider, text: str, context) -> Ask:
    reply = model._chat(BEFORE_PROMPT, text, length=90)
    if reply and tools.numbers_are_grounded(reply, [context.summary(), text]):
        return Ask("chat", reply=reply)
    return Ask("none")


def written_answer(model: providers.OllamaProvider, text: str) -> Ask:
    hits = knowledge.search(text)
    if not hits:
        return Ask("chat", reply=tools.DECLINE)
    material = knowledge.material(hits)
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
    try:
        reply = (json.loads(model._chat(f"{WRITE_PROMPT}\n\nReviewed material:\n{material}", text, schema=schema, length=170)).get("answer") or "").strip()
    except ValueError:
        reply = ""
    if reply and tools.numbers_are_grounded(reply, [material, text]):
        return Ask("knowledge", reply=reply, used=(hits[0].concept.id,))
    return providers.library_answer(hits, text)


def score_answers(name: str, answer, questions: list[dict]) -> dict:
    rows = []
    for question in questions:
        started = time.monotonic()
        try:
            ask = answer(question["text"])
        except providers.ModelUnavailable as problem:
            ask = Ask("error", reply=None, decided_by=str(problem))
        seconds = round(time.monotonic() - started, 2)
        passed, why = judge(question, ask)
        rows.append({"text": question["text"], "reply": ask.reply, "action": ask.action, "used": list(ask.used), "passed": passed, "why": why, "seconds": seconds})
    answerable = [r for r, q in zip(rows, questions) if not q.get("unanswerable")]
    outside = [r for r, q in zip(rows, questions) if q.get("unanswerable")]
    times = sorted(r["seconds"] for r in rows)
    return {"name": name, "answerable_right": sum(r["passed"] for r in answerable), "answerable_total": len(answerable),
            "declined_right": sum(r["passed"] for r in outside), "declined_total": len(outside),
            "seconds_median": round(statistics.median(times), 2), "seconds_max": times[-1], "rows": rows}


def score_search(search, questions: list[dict]) -> dict:
    first = found = answered_wrongly = 0
    answerable = [q for q in questions if not q.get("unanswerable")]
    misses = []
    for question in questions:
        ids = search(question["text"])
        if question.get("unanswerable"):
            answered_wrongly += bool(ids)
            continue
        first += bool(ids) and ids[0] in question["concepts"]
        hit = bool(set(ids) & set(question["concepts"]))
        found += hit
        if not hit:
            misses.append(question["text"])
    return {"first": first, "within_three": found, "total": len(answerable), "answered_wrongly": answered_wrongly, "outside": len(questions) - len(answerable), "misses": misses}


def embeddings_search(model: str, threshold: float):
    """Search by a model's embeddings, for comparison only."""
    transport = providers._post
    lib = knowledge.library()
    documents = [f"{c.concept}. {c.definition} {' '.join(c.keywords)}" for c in lib.served]
    vectors = transport("/api/embed", {"model": model, "input": documents, "keep_alive": "30m"}, 300)["embeddings"]

    def cosine(a, b):
        return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))

    def search(text: str) -> list[str]:
        query = transport("/api/embed", {"model": model, "input": [text], "keep_alive": "30m"}, 60)["embeddings"][0]
        ranked = sorted(zip(lib.served, vectors), key=lambda pair: -cosine(query, pair[1]))
        best = cosine(query, ranked[0][1])
        return [c.id for c, _ in ranked[:3]] if best >= threshold else []
    return search


class Command(BaseCommand):
    help = "Scores knowledge search and answers against coach/evals/knowledge_*.json."

    def add_arguments(self, parser):
        parser.add_argument("--model", help="An Ollama model to answer with.")
        parser.add_argument("--embed", help="An Ollama model to search by embeddings with.")
        parser.add_argument("--embed-threshold", type=float, default=0.0)
        parser.add_argument("--holdout", action="store_true", help="Use the questions kept back from tuning.")
        parser.add_argument("--save", action="store_true", help="Write the scores to coach/evals/results/.")
        parser.add_argument("--show", action="store_true", help="Print every answer.")

    def handle(self, *args, **options):
        set_name = "knowledge_holdout" if options["holdout"] else "knowledge_questions"
        questions = json.loads((HERE / f"{set_name}.json").read_text())["questions"]
        context = ScenarioContext()
        self.stdout.write(f"{len(knowledge.library().served)} entries, {len(questions)} questions.\n")

        result = score_search(lambda text: [h.concept.id for h in knowledge.search(text)], questions)
        self.stdout.write(f"Keyword search: first {result['first']}/{result['total']}, within three {result['within_three']}/{result['total']}, "
                          f"wrongly answered {result['answered_wrongly']}/{result['outside']}. Missed: {result['misses']}")
        if options["embed"]:
            result = score_search(embeddings_search(options["embed"], options["embed_threshold"]), questions)
            self.stdout.write(f"Embeddings ({options['embed']}, threshold {options['embed_threshold']}): first {result['first']}/{result['total']}, "
                              f"within three {result['within_three']}/{result['total']}, wrongly answered {result['answered_wrongly']}/{result['outside']}.")

        rules = providers.RulesProvider()
        runs = [("library-alone", lambda text: rules.decide(text, context))]
        if options["model"]:
            model = providers.OllamaProvider(model=options["model"])
            hybrid = providers.HybridProvider(model)
            runs = [(f"model-alone-{options['model']}", lambda text: before_answer(model, text, context)), *runs,
                    (f"library-model-writes-{options['model']}", lambda text: written_answer(model, text)),
                    (f"library-model-picks-{options['model']}", lambda text: hybrid.decide(text, context))]
        for name, answer in runs:
            scored = score_answers(name, answer, questions)
            self.stdout.write(f"\n{name}: answers {scored['answerable_right']}/{scored['answerable_total']}, "
                              f"declined {scored['declined_right']}/{scored['declined_total']}. Median {scored['seconds_median']} s, slowest {scored['seconds_max']} s.")
            for row in scored["rows"]:
                if options["show"] or not row["passed"]:
                    mark = "ok" if row["passed"] else "x "
                    self.stdout.write(f"  {mark} {row['text']}\n      [{row['action']} {row['used']}] {row['reply']}\n      {row['why']}")
            if options["save"]:
                folder = HERE / "results"
                folder.mkdir(exist_ok=True)
                (folder / f"{set_name}-{name.replace(':', '-')}.json").write_text(json.dumps(scored, indent=1, ensure_ascii=False) + "\n")

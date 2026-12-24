"""Who understands the athlete: a language model through Ollama, plain rules, or both.

All of them give back an `Ask`. None can touch the database: what they ask for still goes
through plan_changes and the athlete's approval.

The coach uses both, because that's what scored best (docs/DECISIONS.md): rules answer
straight away when a sentence is clear, and the model handles whatever they can't place.
If the model can't be reached, the rules carry on alone and the app says so.
"""

import json
import logging
import urllib.request
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from django.conf import settings

from . import knowledge, tools, understanding
from .understanding import Ask

logger = logging.getLogger(__name__)
CONFIG = Path(__file__).parent / "config"
UNSURE = {"unsupported", "clarify"}
DECLINE = tools.DECLINE


class ModelUnavailable(Exception):
    """The model couldn't be reached, timed out, or answered with something unusable."""


def looks_for_knowledge(ask: Ask, text: str) -> bool:
    """Whether what the rules made of a sentence should give way to the library."""
    if understanding.asks_own_data(text):
        return False
    if ask.action == "unsupported":
        return understanding.is_general_question(text) and not understanding.mentions_schedule(text)
    if ask.action == "explain":
        return not understanding.names_a_session(text)
    if ask.action == "change_goals":
        return not understanding.states_a_goal(text)
    if ask.action in ("today", "next"):
        return text.strip().lower().startswith("should i")
    return ask.action == "clarify" and understanding.is_general_question(text)


def library_answer(hits: list[knowledge.Hit], text: str) -> Ask:
    """The library's own words, chosen without a model. This always works."""
    return Ask("knowledge", reply=knowledge.plain_answer(hits[0], text), used=(hits[0].concept.id,))


class RulesProvider:
    name = "rules"
    uses_model = False

    def available(self) -> bool:
        return True

    def decide(self, text: str, context) -> Ask:
        ruled = replace(understanding.interpret(text, context.today, context.items), decided_by=self.name)
        if looks_for_knowledge(ruled, text):
            hits = knowledge.search(text)
            if hits:
                return replace(library_answer(hits, text), decided_by=self.name)
        return ruled


def _post(path: str, body: dict, timeout: float) -> dict:
    request = urllib.request.Request(settings.OLLAMA_URL + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


class OllamaProvider:
    uses_model = True

    def __init__(self, model: str | None = None, transport: Callable[[str, dict, float], dict] = _post):
        self.model = model or settings.COACH_MODEL
        self.transport = transport

    @property
    def name(self) -> str:
        return f"ollama:{self.model}"

    def available(self) -> bool:
        try:
            with urllib.request.urlopen(settings.OLLAMA_URL + "/api/tags", timeout=1.5) as response:
                return self.model in [m.get("name") for m in json.loads(response.read()).get("models", [])]
        except (OSError, ValueError):
            return False

    def warm_up(self) -> None:
        """Loads the model so the first question isn't the slow one. Best effort."""
        try:
            self.transport("/api/generate", {"model": self.model, "keep_alive": "30m"}, settings.OLLAMA_TIMEOUT_SECONDS)
        except (OSError, ValueError):
            logger.info("coach model warm-up failed")

    def _chat(self, system: str, text: str, *, schema: dict | None = None, length: int = 120) -> str:
        body = {"model": self.model, "stream": False, "think": False, "keep_alive": "30m",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
                "options": {"temperature": 0, "presence_penalty": 0, "num_ctx": 4096, "num_predict": length}}
        if schema:
            body["format"] = schema
        try:
            answer = self.transport("/api/chat", body, settings.OLLAMA_TIMEOUT_SECONDS)
        except (OSError, ValueError) as problem:
            raise ModelUnavailable(str(problem)) from problem
        return ((answer.get("message") or {}).get("content") or "").strip()

    # Qwen's recommended sampling for its non-thinking mode (Qwen3 and Qwen3.5), used where the
    # model writes to the athlete. Greedy decoding (temperature 0, no penalty) stays for reading a
    # sentence into a fixed form; Qwen3.5's Ollama defaults would otherwise add a presence penalty.
    # The context is larger than 056's because retrieved guidance now comes with the facts.
    CONVERSATION_OPTIONS = {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0, "presence_penalty": 1.5, "num_ctx": 12288}

    def converse(self, messages: list[dict], schema: dict, *, length: int = 700) -> dict | None:
        """A whole conversation (system, then alternating user and assistant turns) answered
        in a fixed JSON form. None when the answer isn't a JSON object."""
        thinking = getattr(self, "think", False)  # only dialogue_eval turns this on, to compare
        options = {**self.CONVERSATION_OPTIONS, "temperature": 0.6, "top_p": 0.95} if thinking else self.CONVERSATION_OPTIONS
        body = {"model": self.model, "stream": False, "think": thinking, "keep_alive": "30m", "messages": messages,
                "format": schema, "options": {**options, "num_predict": length * 4 if thinking else length}}
        try:
            answer = self.transport("/api/chat", body, settings.OLLAMA_TIMEOUT_SECONDS)
        except (OSError, ValueError) as problem:
            raise ModelUnavailable(str(problem)) from problem
        try:
            value = json.loads(((answer.get("message") or {}).get("content") or "").strip())
        except ValueError:
            return None
        return value if isinstance(value, dict) else None

    def fill(self, system: str, text: str, schema: dict, *, length: int = 400) -> dict | None:
        """The model's answer to a fixed form, as parsed JSON. None when it isn't usable.
        Whoever asks still checks every field; this only says the answer is a JSON object."""
        try:
            value = json.loads(self._chat(system, text, schema=schema, length=length))
        except ValueError:
            return None
        return value if isinstance(value, dict) else None

    def decide(self, text: str, context) -> Ask:
        system = (CONFIG / "understanding.md").read_text() + "\n\nFacts:\n" + context.summary()
        content = self._chat(system, text, schema=tools.ACTION_SCHEMA)
        try:
            action = json.loads(content)
        except ValueError:
            return Ask("invalid")
        if not isinstance(action, dict):
            return Ask("invalid")
        ask = tools.ask_from_action(action, context)
        if ask.action != "general":
            return ask
        return self._general_answer(text, context)

    def _general_answer(self, text: str, context) -> Ask:
        hits = knowledge.search(text)
        return self.knowledge_answer(hits, text) if hits else Ask("chat", reply=DECLINE)

    def knowledge_answer(self, hits: list[knowledge.Hit], text: str) -> Ask:
        """The model points at reviewed passages and never writes to the athlete, so what a
        person reviewed is exactly what gets read. Writing its own sentences scored worse
        (docs/DECISIONS.md). Anything unusable falls back to the library's own choice."""
        system = (CONFIG / "choosing.md").read_text() + "\n\nEntries:\n" + knowledge.material(hits)
        schema = tools.passage_schema([h.concept.id for h in hits])
        try:
            choice = json.loads(self._chat(system, text, schema=schema, length=60))
        except ValueError:
            return library_answer(hits, text)
        return tools.answer_from_choice(choice, hits) or library_answer(hits, text)


class HybridProvider:
    """Rules first, because they're instant and rarely wrong. The model takes what they can't place."""
    uses_model = True

    def __init__(self, model: OllamaProvider | None = None):
        self.model = model or OllamaProvider()
        self.rules = RulesProvider()

    @property
    def name(self) -> str:
        return self.model.name

    def available(self) -> bool:
        return self.model.available()

    def warm_up(self) -> None:
        self.model.warm_up()

    def decide(self, text: str, context) -> Ask:
        ruled = replace(understanding.interpret(text, context.today, context.items), decided_by=self.rules.name)
        if looks_for_knowledge(ruled, text):
            hits = knowledge.search(text)
            if hits:
                return replace(self.model.knowledge_answer(hits, text), decided_by=self.model.name)
        if ruled.action not in UNSURE:
            return ruled
        modelled = self.model.decide(text, context)  # may raise ModelUnavailable, for the caller to handle
        if modelled.action in ("invalid", "none"):
            return ruled
        return replace(modelled, decided_by=self.model.name)


def current_provider():
    return HybridProvider() if settings.COACH_PROVIDER == "ollama" else RulesProvider()

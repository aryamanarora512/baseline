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

from . import tools, understanding
from .understanding import Ask

logger = logging.getLogger(__name__)
CONFIG = Path(__file__).parent / "config"
UNSURE = {"unsupported", "clarify"}


class ModelUnavailable(Exception):
    """The model couldn't be reached, timed out, or answered with something unusable."""


class RulesProvider:
    name = "rules"
    uses_model = False

    def available(self) -> bool:
        return True

    def decide(self, text: str, context) -> Ask:
        return replace(understanding.interpret(text, context.today, context.items), decided_by=self.name)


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
                "options": {"temperature": 0, "num_ctx": 4096, "num_predict": length}}
        if schema:
            body["format"] = schema
        try:
            answer = self.transport("/api/chat", body, settings.OLLAMA_TIMEOUT_SECONDS)
        except (OSError, ValueError) as problem:
            raise ModelUnavailable(str(problem)) from problem
        return ((answer.get("message") or {}).get("content") or "").strip()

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
        """The one place a model's words reach the athlete, so they get checked first."""
        reply = self._chat((CONFIG / "answering.md").read_text(), text, length=90)
        if reply and tools.numbers_are_grounded(reply, [context.summary(), text]):
            return Ask("chat", reply=reply)
        return Ask("none")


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
        ruled = self.rules.decide(text, context)
        if ruled.action not in UNSURE:
            return ruled
        modelled = self.model.decide(text, context)  # may raise ModelUnavailable, for the caller to handle
        if modelled.action in ("invalid", "none"):
            return ruled
        return replace(modelled, decided_by=self.model.name)


def current_provider():
    return HybridProvider() if settings.COACH_PROVIDER == "ollama" else RulesProvider()

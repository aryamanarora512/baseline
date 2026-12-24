"""The coach in conversation: replies the model writes from the athlete's facts and the
conversation so far.

This is the one place the model writes to the athlete (decision 061). What keeps it honest:
- Facts come from code. The athlete's plan, recent training, FTP and setup are read here,
  race targets are worked out by race_math, and lifts and FTP by training_math, so the model
  has numbers to use instead of numbers to invent.
- Guidance comes from retrieval (coach/retrieval.py): the library entries and the coach's
  own documents that match the message, which the reply cites (decision 063).
- Every number in a reply is checked against those facts and the conversation. A reply with
  numbers they don't support is written again, and if it still has them, those sentences go.
- Talking changes nothing. The model can say a change to this week looks wanted
  ("change_schedule"), and then the rules work out the change and hold it for approval as
  before. Asking for a plan to be built only offers to build one.
- Safety replies come before any of this, from rules (understanding.safety_reply).

Nothing here is stored: the conversation comes from the app with each message.
"""

import json
import re
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from accounts.models import Profile
from training import plan_service, planner
from training.models import Activity, TrainingGoal, TrainingSetup

from . import race_math, retrieval, training_math

CONFIG = Path(__file__).parent / "config"
ACTIONS = ("none", "change_schedule", "build_plan")
SCHEMA = {"type": "object",
          "properties": {"reply": {"type": "string"}, "action": {"type": "string", "enum": list(ACTIONS)}},
          "required": ["reply", "action"]}
# With guidance to draw on, the reply also says which pieces it used.
CITED_SCHEMA = {"type": "object",
                "properties": {**SCHEMA["properties"], "sources": {"type": "array", "items": {"type": "string"}, "maxItems": 6}},
                "required": ["reply", "action", "sources"]}
MAX_HISTORY = 10
MAX_TURN = 800
MAX_REPLY = 2400  # room for a method for two goals; cut at a sentence end
LIMITS = [
    "Baseline plans running, cycling, and lifting. It can't plan swims yet; swims the athlete records still count in Progress.",
    "Plans don't build toward a race date yet: they run in four-week blocks, the last one lighter.",
    "You can't change the plan yourself. A change to this week's sessions is proposed and the athlete approves it in the app.",
]


@dataclass(frozen=True)
class Turn:
    role: str  # "athlete" or "coach"
    text: str


@dataclass
class Reply:
    text: str
    action: str
    read_by: str
    repaired: bool = False  # sentences that still broke a rule after the rewrite were taken out
    sources: tuple[str, ...] = ()  # the guidance it says it used, only ids it was given


# Facts -------------------------------------------------------------------------------

def athlete_facts(context) -> list[str]:
    """What the coach knows about this athlete, all from their own rows."""
    user = context.user
    profile = Profile.for_user(user)
    lines = []
    first = (profile.display_name or "").split(" ")[0]
    if first:
        lines.append(f"The athlete's first name is {first}.")
    lines.append(re.sub(r"id \d+: ", "", context.summary()))
    setup = TrainingSetup.objects.filter(owner=user).first()
    if setup:
        longest = f", sessions up to {planner.hours_label(setup.longest_session_minutes)}" if setup.longest_session_minutes else ""
        lines.append(f"Experience: {setup.get_experience_display().lower()}. Time for training: up to "
                     f"{planner.hours_label(setup.weekly_minutes)} a week{longest}.")
    for goal in TrainingGoal.objects.filter(owner=user, active=True, target_date__isnull=False):
        lines.append(f"Race date saved for {plan_service.goal_label(goal).lower()}: {goal.target_date:%B} {goal.target_date.day}, "
                     f"{goal.target_date.year}.")
    since = context.today - timedelta(days=28)
    recent = Activity.objects.filter(owner=user, started_at__date__gte=since).exclude(sport="transition")
    by_sport: dict[str, list[int]] = {}
    for sport, seconds in recent.values_list("sport", "timer_seconds"):
        by_sport.setdefault(sport, []).append(seconds or 0)
    if by_sport:
        # Totals for all four weeks, with the weekly average beside them: a total alone reads as a week.
        parts = [f"{sport} about {planner.hours_label(max(5, 5 * round(sum(times) / 60 / 4 / 5)))} a week "
                 f"({len(times)} sessions and {planner.hours_label(round(sum(times) / 60))} over the 4 weeks)" for sport, times in sorted(by_sport.items())]
        lines.append("Recorded training, as a weekly average over the last 4 weeks: " + "; ".join(parts) + ".")
    else:
        lines.append("No training recorded in the last 4 weeks.")
    for sport, minutes in plan_service.longest_recent(user).items():
        lines.append(f"Longest {sport} session in the last 30 days: {planner.hours_label(minutes)}.")
    ftp = context.read_metric("ftp").get("ftp_watts")
    lines.append(f"FTP: {ftp} W." if ftp else "No FTP set.")
    if profile.threshold_hr:
        lines.append(f"Threshold heart rate: {profile.threshold_hr} bpm.")
    lines.append("Distances are shown in miles." if profile.distance_unit == "mi" else "Distances are shown in km.")
    return lines + LIMITS


# "May" only with a capital, so "I may be tired" isn't taken for a date.
WHEN_WORDS = re.compile(r"\b((?i:january|february|march|april|june|july|august|september|october|november|december)|May|"
                        r"(?i:next (week|month|year|spring|summer|fall|autumn|winter)))\b")


def conversation_facts(text: str, history: list[Turn], *, miles: bool = False, saved_ftp: int | None = None,
                       weight_unit: str = "kg", user=None, today=None) -> list[str]:
    """Race targets in anything the athlete has said, worked out; lifts and FTP worked out
    the same way (training_math); and anything they've already said about when, quoted, so
    the reply uses it instead of asking again."""
    said = "\n".join([t.text for t in history if t.role == "athlete"] + [text])
    lines = race_math.facts(race_math.read(said), miles=miles)
    lines += training_math.facts(said, user=user, today=today, saved_ftp=saved_ftp, unit=weight_unit)
    for turn in history:
        if turn.role != "athlete":
            continue
        for sentence in _sentences(turn.text):
            if WHEN_WORDS.search(sentence):
                lines.append(f"Earlier in this conversation the athlete said: \"{sentence[:200]}\" Use it; don't ask for it again.")
    return lines


# Numbers must come from somewhere ----------------------------------------------------

TIME = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})(?::(\d{2}))?(?![\d:])")
NUMBER = re.compile(r"(?<![\d.:])(\d+(?:\.\d+)?)(?![\d:])")


def _numbers(text: str) -> tuple[set[str], list[float]]:
    times = {f"{int(m.group(1))}:{m.group(2)}" + (f":{m.group(3)}" if m.group(3) else "") for m in TIME.finditer(text)}
    rest = TIME.sub(" ", text)
    return times, [float(n) for n in NUMBER.findall(rest.replace(",", ""))]


def ungrounded(reply: str, corpus: str) -> list[str]:
    """Numbers in the reply that the facts and the conversation don't contain. Small counts
    ("two questions") and years don't need a source."""
    known_times, known_numbers = _numbers(corpus)
    times, numbers = _numbers(reply)
    missing = [t for t in times if t not in known_times]
    for n in numbers:
        if (n.is_integer() and n <= 12) or (n.is_integer() and 2020 <= n <= 2040):
            continue
        if not any(abs(n - k) < 0.051 or (n.is_integer() and round(k) == n) for k in known_numbers):
            missing.append(f"{n:g}")
    return missing


# Known ways a reply goes wrong, checked by code like the numbers are ----------------------

MONTHS = r"(january|february|march|april|may|june|july|august|september|october|november|december)"
CHOOSE = re.compile(r"\b(prioriti[sz]\w*|prefer|focus (more )?on|more important|matters? more|which (one )?(matters|comes)|or vice versa|"
                    r"more (concerned|worried|focused|interested)|care (more|most)|(bigger|main|top) priority)\b")
PUSH = re.compile(r"\b(great|good|love|glad|nice)\b[^.!?]{0,15}\byou'?re (still )?push|\bkeep pushing\b|"
                  r"\bpush(ing)? through\b(?![^.]{0,50}\b(cost|risk|could|won'?t|isn'?t|might|usually))")
EXHAUSTED = re.compile(r"\b(exhausted|wrecked|knackered|drained|wiped|burnt out|burned out|tired|fatigued)\b")
RE_ASK_DATE = re.compile(r"\b(when is (your|the) race|what month|which month|when('s| is) it)\b")
# Calling a target doable or not, which needs more than a chat to judge, unless it's said as a condition.
VERDICT = re.compile(r"\b(doable|achievable|realistic|unrealistic|within (your )?reach|out of reach|impossible|not possible|"
                     r"very possible|easily)\b")
CONDITION = re.compile(r"\b(if|whether|depends?|depending|could|might|may|hard to say|too early|without knowing|once|until)\b")
# Calling a method proven or the best, which the library's entries don't do: they say what was
# studied, in whom, and what's only a convention (sweet spot is one).
OVERCLAIM = re.compile(r"\b(most proven|proven (way|method)|scientifically proven|is proven|are proven|best (way|method)|most effective (way|method)|"
                       r"guarantee[sd]?|always works|science says)\b")


def _sentences(text: str) -> list[str]:
    return [s for s, _ in _pieces(text)]


def _pieces(text: str) -> list[tuple[str, str]]:
    """Sentences (and list lines) with the space after each, so a reply can be put back
    together with its line breaks after a sentence is taken out."""
    parts = re.split(r"((?<=[.!?])[ \t]+|[ \t]*\n\s*)", text.strip())
    pieces = list(zip(parts[0::2], parts[1::2] + [""]))
    return [(s, gap) for s, gap in pieces if s.strip()]


def _join(pieces: list[tuple[str, str]]) -> str:
    return "".join(s + gap for s, gap in pieces).strip()


def _wrong_with(sentence: str, facts_text: str, history: list[Turn], text: str) -> str | None:
    """What's wrong with one sentence of a reply that code can tell for sure, as a note for a
    rewrite, or None. Every check is about a single sentence, so a sentence that's still
    wrong after the rewrite can be taken out on its own."""
    lowered = sentence.lower().replace("’", "'")
    asking = lowered.rstrip().endswith("?")
    if asking and "belong to one race" in facts_text and CHOOSE.search(lowered) and re.search(r"\b(bike|ride|split)\b", lowered) \
            and re.search(r"\b(run|marathon)\b", lowered):
        return ("Don't ask them to choose or prioritise between the bike and run targets: they're one race. "
                "Ask about the race and their current fitness instead.")
    for value in re.findall(r"The athlete wrote (\S+) without enough to know what it measures", facts_text):
        if re.search(rf"{re.escape(value)}\s*(per|/)\s*(km|kilomet\w*|mile|mi)\b(?!\s*or\b)", lowered) or \
                re.search(rf"{re.escape(value)}\b[^.?!]{{0,25}}\b(solid|good|great|strong|fast|slow|benchmark|impressive|decent)\b", lowered):
            return f"They didn't say what {value} measures. Don't assume per km or per mile, and don't judge it: ask what it is."
    if VERDICT.search(lowered) and not CONDITION.search(lowered):
        return ("Don't call the target doable, realistic, or out of reach: there isn't enough to judge that yet. "
                "Say what it depends on instead.")
    if OVERCLAIM.search(lowered):
        return ("Don't call a method proven, guaranteed, or the best. Say what the guidance says about its evidence, "
                "including when it's only a coaching convention.")
    if EXHAUSTED.search(text.lower()) and PUSH.search(lowered):
        return "They're exhausted. Don't praise pushing through it: say what each option costs and gains."
    month = re.search(MONTHS, " ".join(t.text for t in history if t.role == "athlete").lower())
    if asking and month and RE_ASK_DATE.search(lowered):
        return f"They already told you the race is in {month.group(1).capitalize()}. Use it; don't ask again."
    return None


def problems(reply: str, facts: list[str], history: list[Turn], text: str) -> list[str]:
    """What's wrong with a reply that code can tell for sure, as notes for a rewrite."""
    facts_text = "\n".join(facts)
    notes = [_wrong_with(s, facts_text, history, text) for s in _sentences(reply)]
    return list(dict.fromkeys(n for n in notes if n))


# Openers the instructions rule out ("No opening praise, no 'Got it'"), taken off when the
# model writes them anyway: they say nothing, and a rewrite for them would cost seconds.
FILLER = re.compile(r"^(?i:got it|understood|great (?:question|goal)|sure(?: thing)?|okay|ok|absolutely|love (?:it|that)|sounds good|"
                    r"thanks for (?:the update|sharing(?: that)?|that|letting me know))"
                    r"(,\s*[A-Z][a-z]+)?(\s*[—–-]\s*|[.!,:]\s+)")  # "Got it, Sam." goes with the name
# A reply asks for something with a question mark or with words like these, and either way
# the athlete should get the chance to answer.
ASKING = re.compile(r"\?|\b(i'?ll need to know|i need to know|i'?d need to know|let me know|tell me|it would help to know|"
                    r"(could|can) you (share|tell)|if you (can )?(share|provide|give me|send)|if you know (your|it|them)\b|(i|we)(?:'d| would| will|'ll)? need (your|a|to know))\b",
                    re.IGNORECASE)


def asks(text: str) -> bool:
    return bool(ASKING.search(text.replace("’", "'")))


def without_asking(text: str) -> str:
    """The reply without the sentences that ask for something."""
    return _join([(s, gap) for s, gap in _pieces(text) if not asks(s)])


def _drop_wrong(reply: str, corpus: str, facts: list[str], history: list[Turn], text: str) -> str:
    """The reply without the sentences that still break a rule: a number with no source, or
    one of the problems above. Losing a sentence is better than telling the athlete something
    made up or judged without grounds."""
    facts_text = "\n".join(facts)
    return _join([(s, gap) for s, gap in _pieces(reply) if not ungrounded(s, corpus) and not _wrong_with(s, facts_text, history, text)])


# The design rules (docs/DESIGN.md) have no bold or italic, and a chat bubble has no headings.
MARKDOWN = re.compile(r"\*\*(.+?)\*\*|__(.+?)__|(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])")


def plain(text: str) -> str:
    text = MARKDOWN.sub(lambda m: next(g for g in m.groups() if g is not None), text)
    text = re.sub(r"^\s{0,3}#{1,6}\s+", "", text, flags=re.MULTILINE)
    return re.sub(r"^\s*[*•]\s+", "- ", text, flags=re.MULTILINE)


def clip(text: str, limit: int = MAX_REPLY) -> str:
    """At most `limit` characters, ending at a sentence or line, never mid-word."""
    if len(text) <= limit:
        return text
    kept = []
    for sentence, gap in _pieces(text):
        if len(_join(kept + [(sentence, "")])) > limit:
            break
        kept.append((sentence, gap))
    return _join(kept) or text[:limit].rsplit(" ", 1)[0]


# The reply ------------------------------------------------------------------------------

def _parse(answer, given: set[str] = frozenset()) -> tuple[str, str, tuple[str, ...]] | None:
    if not isinstance(answer, dict):
        return None
    reply, action = answer.get("reply"), answer.get("action")
    if not isinstance(reply, str) or not reply.strip():
        return None
    cited = answer.get("sources")
    cited = tuple(dict.fromkeys(c for c in cited if isinstance(c, str) and c in given)) if isinstance(cited, list) else ()
    return plain(reply.strip()), action if action in ACTIONS else "none", cited


def prompt(facts: list[str], mode: str, material=()) -> str:
    system = (CONFIG / "dialogue.md").read_text()
    if mode == "onboarding":
        system += "\n" + (CONFIG / "dialogue_onboarding.md").read_text()
    return system + "\nFacts:\n" + "\n".join(f"- {line}" for line in facts) + "\n" + retrieval.as_prompt(list(material))


def messages(facts: list[str], history: list[Turn], text: str, mode: str, material=()) -> list[dict]:
    turns = [{"role": "user" if t.role == "athlete" else "assistant", "content": t.text[:MAX_TURN]}
             for t in history[-MAX_HISTORY:] if t.text.strip()]
    return [{"role": "system", "content": prompt(facts, mode, material)}, *turns, {"role": "user", "content": text}]


def respond(model, *, facts: list[str], history: list[Turn], text: str, mode: str = "coach", material=()) -> Reply | None:
    """The model's reply, checked. None when its answer can't be used, so the caller falls
    back. ModelUnavailable is left for the caller. `material` is the guidance retrieval found
    (retrieval.gather); numbers in it count as grounded, like the facts."""
    material = list(material)
    given = {m.id for m in material}
    schema = CITED_SCHEMA if material else SCHEMA
    asked = messages(facts, history, text, mode, material)
    parsed = _parse(model.converse(asked, schema), given)
    if parsed is None:
        return None
    reply, action, cited = parsed
    corpus = "\n".join(facts + [m.text for m in material] + [t.text for t in history] + [text])
    repaired = False
    wrong = problems(reply, facts, history, text)
    numbers = ungrounded(reply, corpus)
    if numbers:
        wrong.append(f"It used numbers that aren't in the facts or the conversation: {', '.join(numbers)}. Leave them out.")
    if wrong:
        # One rewrite with what was wrong; the better of the two is kept.
        note = "(A note from Baseline, not the athlete. Write your reply again. " + " ".join(wrong) + ")"
        first = {"reply": reply, "action": action, **({"sources": list(cited)} if material else {})}
        again = _parse(model.converse([*asked, {"role": "assistant", "content": json.dumps(first)},
                                       {"role": "user", "content": note}], schema), given)
        if again and len(problems(again[0], facts, history, text)) + bool(ungrounded(again[0], corpus)) < len(wrong):
            reply, action, cited = again
        if ungrounded(reply, corpus) or problems(reply, facts, history, text):
            reply, repaired = _drop_wrong(reply, corpus, facts, history, text), True
    trimmed = FILLER.sub("", reply, count=1)
    if trimmed and trimmed != reply:
        reply = trimmed[0].upper() + trimmed[1:]
    if not reply:
        return None
    return Reply(clip(reply), "none" if mode == "onboarding" else action, model.name, repaired, cited)

"""Baseline's training knowledge: small, versioned entries written from cited research,
and finding the right ones for a question.

The entries live in coach/library/ as plain files, so they can be read, reviewed, and
corrected without retraining anything. Search is keyword ranking (BM25). It needs no
download and always gives the same answer, and `manage.py knowledge_eval` compares it with
embeddings. A question the library can't really answer gets no result, not the nearest one.

An entry is "source_checked" once its abstract has been read and it's been written from that,
and "reviewed" only after a person has signed it off. Drafts are never served.
"""

import math
import re
import tomllib
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

LIBRARY_DIR = Path(__file__).parent / "library"
SPORTS = {"cycling", "running", "strength", "shared"}
STATUSES = {"draft", "source_checked", "reviewed"}
SERVED = {"source_checked", "reviewed"}
EVIDENCE = {"review", "trial", "observational", "study", "expert", "convention"}
SOURCE_KINDS = EVIDENCE - {"convention"}
RESULTS = 3
MIN_SCORE = 4.0  # below this, the library doesn't really know
MIN_COVERAGE = 0.2
K1, B = 1.2, 0.4  # short documents, so length counts for little

STOP_WORDS = set("""a about after again all also am an and any are as at be because been before being but by can could did do does doing
done for from get getting go going got had has have having how i if i'm in into is isn't it it's its just like me more most much my of
on one or other our out over really should so some than that that's the their them then there these they this to too up us very want
was way we were what what's when where which while who why will with would you your worth good any best better thing things need
sure know tell mean means true make made every necessary actually always matter matters""".split())
# Topics the library doesn't cover. A question about these gets no answer, however well its other words match.
OUT_OF_SCOPE_WORDS = """protein creatine caffeine keto diet eat drink supplement carb hydrate food meal nutrition swim swimm
golf yoga shoe buy price dollar brake physio doctor"""

# Different words for the same thing, so a question finds an entry however it's asked.
PHRASES = [
    (r"functional threshold power", "ftp"), (r"zone[ -]?(?:2|two)\b|\bz2\b", "zone2"), (r"one[ -]rep(?:etition)?[ -]max(?:imum)?|\be1rm\b|\b1 ?rm\b", "onerepmax"),
    (r"reps? in reserve|reps? left|repetitions in reserve", "rir"), (r"perceived exertion", "rpe"), (r"w[ -]?prime|\bw'", "wprime"),
    (r"critical power", "criticalpower"), (r"critical speed", "criticalspeed"), (r"talk(?:ing)? test", "talktest"),
    (r"\b4 ?x ?4\b|4 × 4|four by four", "fourbyfour"), (r"sweet[ -]?spot", "sweetspot"), (r"max(?:imum|imal)? heart rate|\bhr ?max\b|\bmhr\b|\bmax hr\b", "maxheartrate"),
    (r"\bvo2 ?max\b|\bvo2\b", "vo2max"), (r"\b10 ?(?:%|percent|per cent)\b", "tenpercent"), (r"\bplyos?\b|plyometrics?", "plyometric"),
    (r"\bperiodi[sz](?:ation|ed|ing|e)\b", "periodization"), (r"\bpolari[sz]ed\b", "polarized"), (r"\bmileage\b|\bkm per week\b|\bmiles per week\b", "volume"),
    (r"\bgains\b|\bhypertrophy\b|\bmuscle size\b|\bbuild(?:ing)? muscle\b", "musclegrowth"), (r"\b(?:rest|easy) weeks?\b|\bweek off\b", "deload"),
    (r"\bcardio\b", "endurance"), (r"\bbike\b|\bbiking\b|\bride\b|\brides\b|\briding\b|\bcyclists?\b", "cycling"),
    (r"\bweights\b|\bgym\b", "lifting"), (r"\bsore\b|\bsoreness\b|\bdoms\b", "soreness"),
]
SUFFIXES = (("ies", "y"), ("ing", ""), ("ers", ""), ("er", ""), ("ed", ""), ("es", ""), ("s", ""))
FIELD_WEIGHTS = (("concept", 3), ("keywords", 3), ("definition", 2), ("purpose", 1), ("important_notes", 1))
SPORT_WORDS = {"cycling": {"cycling", "ftp"}, "running": {"run", "marathon", "volume"}, "strength": {"lift", "lifting", "squat", "bench", "rep", "set", "onerepmax"}}


class LibraryError(Exception):
    """An entry or source that can't be used. Tests catch this before anything ships."""


@dataclass(frozen=True)
class Source:
    pubmed_id: str
    title: str
    journal: str
    year: int
    doi: str
    kind: str
    design: str
    read: str

    @property
    def url(self) -> str:
        return f"https://pubmed.ncbi.nlm.nih.gov/{self.pubmed_id}/"


@dataclass(frozen=True)
class Concept:
    id: str
    sport: str
    concept: str
    definition: str
    purpose: tuple[str, ...]
    important_notes: tuple[str, ...]
    in_baseline: str
    keywords: tuple[str, ...]
    evidence: str
    sources: tuple[str, ...]
    status: str
    version: int


@dataclass(frozen=True)
class Hit:
    concept: Concept
    score: float
    coverage: float  # how much of the question's meaning this entry matched


def _stem(word: str) -> str:
    if len(word) <= 3 or word.isdigit():
        return word
    for suffix, replacement in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)] + replacement
            break
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "aeiousl":  # running -> runn -> run
        word = word[:-1]
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


OUT_OF_SCOPE = {_stem(word) for word in OUT_OF_SCOPE_WORDS.split()}
TITLE_BONUS = 3.0  # a question that names an entry's concept outright


def tokens(text: str) -> list[str]:
    lowered = text.lower().replace("’", "'")
    for pattern, replacement in PHRASES:
        lowered = re.sub(pattern, f" {replacement} ", lowered)
    words = re.findall(r"\d+/\d+|[a-z0-9]+(?:'[a-z]+)?", lowered)
    return [_stem(w) for w in words if w not in STOP_WORDS and not w.isdigit()]


def _load_sources(directory: Path) -> dict[str, Source]:
    with (directory / "sources.toml").open("rb") as file:
        raw = tomllib.load(file)["source"]
    sources = {}
    for pubmed_id, fields in raw.items():
        if fields["kind"] not in SOURCE_KINDS:
            raise LibraryError(f"Source {pubmed_id} has an unknown kind: {fields['kind']}")
        sources[pubmed_id] = Source(pubmed_id=pubmed_id, **fields)
    return sources


def _concept(fields: dict, known_sources: dict[str, Source]) -> Concept:
    name = fields.get("id", "?")
    expected = set(Concept.__dataclass_fields__)
    if set(fields) != expected:
        raise LibraryError(f"{name}: fields differ from the schema: {sorted(set(fields) ^ expected)}")
    if fields["sport"] not in SPORTS:
        raise LibraryError(f"{name}: unknown sport {fields['sport']}")
    if fields["status"] not in STATUSES:
        raise LibraryError(f"{name}: unknown status {fields['status']}")
    if fields["evidence"] not in EVIDENCE:
        raise LibraryError(f"{name}: unknown evidence {fields['evidence']}")
    if not fields["sources"] and fields["evidence"] != "convention":
        raise LibraryError(f"{name}: only a convention can go without a source")
    for source in fields["sources"]:
        if source not in known_sources:
            raise LibraryError(f"{name}: cites {source}, which isn't in sources.toml")
    if not fields["definition"] or not fields["important_notes"]:
        raise LibraryError(f"{name}: needs a definition and at least one note")
    return Concept(**{k: tuple(v) if isinstance(v, list) else v for k, v in fields.items()})


class Library:
    """The entries as loaded and checked, with a search index over the ones that can be served."""

    def __init__(self, directory: Path = LIBRARY_DIR):
        self.sources = _load_sources(directory)
        self.concepts: dict[str, Concept] = {}
        for path in sorted(directory.glob("*.toml")):
            if path.name == "sources.toml":
                continue
            with path.open("rb") as file:
                for fields in tomllib.load(file).get("concept", []):
                    concept = _concept(fields, self.sources)
                    if concept.id in self.concepts:
                        raise LibraryError(f"{concept.id} appears twice")
                    self.concepts[concept.id] = concept
        self.served = [c for c in self.concepts.values() if c.status in SERVED]
        self._documents = {c.id: Counter(self._document(c)) for c in self.served}
        self._titles = {c.id: tokens(re.sub(r"\(.*?\)", "", c.concept)) for c in self.served}
        self._lengths = {key: sum(doc.values()) for key, doc in self._documents.items()}
        self._average = sum(self._lengths.values()) / max(1, len(self._lengths))
        frequency = Counter(word for doc in self._documents.values() for word in doc)
        count = len(self._documents)
        self._idf = {word: math.log(1 + (count - n + 0.5) / (n + 0.5)) for word, n in frequency.items()}
        self._unseen_idf = math.log(1 + (count + 0.5) / 0.5)

    @staticmethod
    def _document(concept: Concept) -> list[str]:
        words: list[str] = []
        for field, weight in FIELD_WEIGHTS:
            value = getattr(concept, field)
            text = value if isinstance(value, str) else " ".join(value)
            words += tokens(text) * weight
        return words

    def search(self, text: str, limit: int = RESULTS) -> list[Hit]:
        query = list(dict.fromkeys(tokens(text)))
        if not query or OUT_OF_SCOPE & set(query):
            return []
        total = sum(self._idf.get(word, self._unseen_idf) for word in query)
        named = {sport for sport, words in SPORT_WORDS.items() if words & set(query)}
        hits = []
        for concept in self.served:
            document, length = self._documents[concept.id], self._lengths[concept.id]
            matched = [word for word in query if word in document]
            if not matched:
                continue
            score = sum(self._idf[word] * document[word] * (K1 + 1) / (document[word] + K1 * (1 - B + B * length / self._average)) for word in matched)
            if set(self._titles[concept.id]) <= set(query):
                score += TITLE_BONUS
            if named and concept.sport != "shared":
                score *= 1.15 if concept.sport in named else 0.8
            hits.append(Hit(concept, score, sum(self._idf[word] for word in matched) / total))
        hits.sort(key=lambda h: (-h.score, h.concept.id))
        if not hits or hits[0].score < MIN_SCORE or hits[0].coverage < MIN_COVERAGE:
            return []
        return [h for h in hits[:limit] if h.coverage >= MIN_COVERAGE]

    def key_notes(self, concept: Concept, text: str) -> tuple[str, ...]:
        """The first note, which is the most important, and whichever other speaks most to the question."""
        query = set(tokens(text))
        def overlap(note: str) -> float:
            return sum(self._idf.get(word, 0) for word in set(tokens(note)) & query)
        first, *others = concept.important_notes
        closest = max(others, key=overlap, default=None)
        return (first, closest) if closest and overlap(closest) > 0 else (first,)


@lru_cache(maxsize=1)
def library() -> Library:
    return Library()


def search(text: str, limit: int = RESULTS) -> list[Hit]:
    return library().search(text, limit)


def plain_answer(hit: Hit, text: str) -> str:
    """An answer in the library's own words. It needs no model, so it always works."""
    return " ".join((hit.concept.definition, *library().key_notes(hit.concept, text)))


def material(hits: list[Hit]) -> str:
    """The entries as a model reads them."""
    blocks = []
    for hit in hits:
        concept = hit.concept
        notes = "\n".join(f"{n}. {note}" for n, note in enumerate(concept.important_notes, 1))
        blocks.append(f"[{concept.id}] {concept.concept}\n{concept.definition}\nNotes:\n{notes}\nIn Baseline: {concept.in_baseline}")
    return "\n\n".join(blocks)


def citations(concept_ids) -> list[dict]:
    """What the app shows under an answer: the entries used and the papers behind them."""
    lib = library()
    seen, out = set(), []
    for concept_id in concept_ids:
        concept = lib.concepts[concept_id]
        for pubmed_id in concept.sources:
            if pubmed_id in seen:
                continue
            seen.add(pubmed_id)
            source = lib.sources[pubmed_id]
            out.append({"concept": concept.concept, "title": source.title, "journal": source.journal, "year": source.year,
                        "design": source.design, "url": source.url, "reviewed": concept.status == "reviewed"})
    return out

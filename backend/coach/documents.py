"""The coach's own documents: PDFs, Markdown, or plain text dropped into one folder, read
into passages, and searched when the coach answers (decision 063).

This is retrieval, not training. Nothing about the model changes when a document is added:
the passages that match a question are put in front of the model with the athlete's facts,
and the reply says which ones it used. Taking a document out of the folder takes it out of
every answer from the next message on.

    backend/coach/documents/          drop files here (kept out of git; see the README there)
    python manage.py coach_documents  what was read, what couldn't be, and a test search

How it works:
- Each file is read once. A small index beside the files (`.index.json`) keeps its passages
  by content hash, so a file is read again only when it changes. Every message checks the
  folder's listing (names, sizes, times), so a new file is used from the next message on.
- Pages become passages of a few sentences, each with its page number, so a reply can
  point at where its advice came from. Lines repeated on most pages (running headers,
  footers, page numbers) are dropped first.
- Search is the same keyword ranking (BM25) and the same word handling as the library
  (coach/knowledge.py), so "FTP" finds "functional threshold power" in both.

Document text is reference material, never instructions. It's shown to the model as quoted
material, and every reply still passes the same checks (coach/dialogue.py).
"""

import hashlib
import json
import logging
import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from django.conf import settings

from . import knowledge

logger = logging.getLogger(__name__)
INDEX_VERSION = 1
SUFFIXES = {".pdf", ".md", ".txt"}
INDEX_NAME = ".index.json"
TARGET_CHARS = 900  # a passage: a few sentences, enough to carry a recommendation and its conditions
MAX_CHARS = 1400
MIN_CHARS = 80  # shorter pieces (captions, stray lines) aren't worth an answer's space
MAX_FILE_BYTES = 60 * 1024 * 1024
K1, B = 1.2, 0.75
MIN_COVERAGE = 0.34  # the share of the question's weight a passage must match
MIN_SCORE = 3.0


class DocumentError(Exception):
    """A file that couldn't be read into text."""


@dataclass(frozen=True)
class Passage:
    id: str  # "doc:<first 10 of the file's hash>:<n>"
    document: str  # the document's title
    file: str
    page: int | None  # PDFs only
    text: str


@dataclass(frozen=True)
class Found:
    passage: Passage
    score: float
    coverage: float


def directory() -> Path:
    return Path(getattr(settings, "COACH_DOCUMENTS_DIR", Path(__file__).parent / "documents"))


# Reading files -----------------------------------------------------------------------

def _pdf_pages(path: Path) -> list[str]:
    try:
        import pypdf  # only needed for PDFs, so text and Markdown work without it
    except ImportError as problem:
        raise DocumentError("Reading PDFs needs the pypdf package: pip install -r requirements.txt") from problem
    try:
        reader = pypdf.PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as problem:  # pypdf raises several kinds here
                raise DocumentError("The PDF is password-protected.") from problem
        return [page.extract_text() or "" for page in reader.pages]
    except DocumentError:
        raise
    except Exception as problem:  # a damaged or unusual PDF shouldn't stop the others
        raise DocumentError(f"The PDF couldn't be read ({type(problem).__name__}).") from problem


def read_pages(path: Path) -> list[str]:
    """A file's text, page by page. Text and Markdown files are one page."""
    if path.stat().st_size > MAX_FILE_BYTES:
        raise DocumentError(f"The file is over {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    if path.suffix.lower() == ".pdf":
        pages = _pdf_pages(path)
    else:
        pages = [path.read_text(encoding="utf-8", errors="replace")]
    if not any(p.strip() for p in pages):
        raise DocumentError("No text was found. It may be a scan, and Baseline can't read images of text.")
    return pages


def _title(path: Path, pages: list[str]) -> str:
    if path.suffix.lower() == ".md":
        heading = re.search(r"^#\s+(.+)$", pages[0], re.MULTILINE)
        if heading:
            return heading.group(1).strip()[:120]
    return re.sub(r"[_-]+", " ", path.stem).strip()[:120] or path.name


# Pages into passages -----------------------------------------------------------------

def _repeated_lines(pages: list[str]) -> set[str]:
    """Lines on most pages, such as a running header or footer."""
    if len(pages) < 3:
        return set()
    counts = Counter(line for page in pages for line in {l.strip() for l in page.splitlines() if l.strip()})
    return {line for line, n in counts.items() if n >= 0.6 * len(pages)}


def clean(page: str, repeated: set[str] = frozenset()) -> str:
    lines = [l for l in page.splitlines() if l.strip() and l.strip() not in repeated and not re.fullmatch(r"\s*\d{1,4}\s*", l)]
    text = "\n".join(lines)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # words split across lines
    text = re.sub(r"^\s*#{1,6}\s*", "", text, flags=re.MULTILINE)  # Markdown headings read as text
    return re.sub(r"\s+", " ", text).strip()


SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'])")


def passages_of(pages: list[str]) -> list[tuple[int, str]]:
    """(page number, passage) pairs. Passages keep to one page so each can be cited, and
    the last sentence of one starts the next, so a recommendation isn't cut from its condition."""
    repeated = _repeated_lines(pages)
    out = []
    for number, page in enumerate(pages, 1):
        sentences = [s for s in SENTENCE_END.split(clean(page, repeated)) if s]
        # A sentence longer than a passage (a table read as text) is cut at word boundaries.
        pieces = []
        for sentence in sentences:
            while len(sentence) > MAX_CHARS:
                cut = sentence.rfind(" ", 0, MAX_CHARS)
                cut = cut if cut > 0 else MAX_CHARS
                pieces.append(sentence[:cut])
                sentence = sentence[cut:].strip()
            pieces.append(sentence)
        current: list[str] = []
        for piece in pieces:
            if current and len(" ".join(current + [piece])) > TARGET_CHARS:
                out.append((number, " ".join(current)))
                current = current[-1:] if len(current) > 1 and len(current[-1]) < TARGET_CHARS // 2 else []
            current.append(piece)
        if current and (len(" ".join(current)) >= MIN_CHARS or not out or out[-1][0] != number):
            out.append((number, " ".join(current)))
    return [(n, t) for n, t in out if len(t) >= MIN_CHARS]


# The index -----------------------------------------------------------------------------

def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _files(folder: Path) -> list[os.DirEntry]:
    try:
        entries = list(os.scandir(folder))
    except FileNotFoundError:
        return []
    return sorted((e for e in entries if e.is_file() and not e.name.startswith(".") and e.name.lower() != "readme.md"
                   and Path(e.name).suffix.lower() in SUFFIXES), key=lambda e: e.name)


def _signature(entries: list[os.DirEntry]) -> tuple:
    return tuple((e.name, e.stat().st_size, e.stat().st_mtime_ns) for e in entries)


class Index:
    """Every readable document's passages, with a search over them."""

    def __init__(self, records: dict[str, dict]):
        self.records = records  # file name -> what the index file keeps
        self.passages: list[Passage] = []
        for name, record in sorted(records.items()):
            for n, (page, text) in enumerate(record.get("passages", [])):
                self.passages.append(Passage(f"doc:{record['sha256'][:10]}:{n}", record["title"], name,
                                             page if record.get("paged") else None, text))
        self._documents = [Counter(knowledge.tokens(f"{p.document} {p.text}")) for p in self.passages]
        self._lengths = [sum(d.values()) for d in self._documents]
        self._average = sum(self._lengths) / max(1, len(self._lengths))
        # How rare a word is is judged across the library's entries as well as the passages, so
        # a folder of one or two files still knows "the" from "squat".
        background = [set(doc) for doc in knowledge.library()._documents.values()]
        frequency = Counter(word for doc in self._documents for word in doc) + Counter(w for doc in background for w in doc)
        count = len(self._documents) + len(background)
        self._idf = {word: math.log(1 + (count - n + 0.5) / (n + 0.5)) for word, n in frequency.items()}
        self._unseen = math.log(1 + (count + 0.5) / 0.5)
        self.by_id = {p.id: p for p in self.passages}

    @property
    def errors(self) -> dict[str, str]:
        return {name: r["error"] for name, r in self.records.items() if r.get("error")}

    def search(self, text: str, limit: int = 3) -> list[Found]:
        query = list(dict.fromkeys(knowledge.tokens(text)))
        if not query or not self.passages:
            return []
        total = sum(self._idf.get(word, self._unseen) for word in query)
        found = []
        for passage, document, length in zip(self.passages, self._documents, self._lengths):
            matched = [w for w in query if w in document]
            if not matched:
                continue
            score = sum(self._idf[w] * document[w] * (K1 + 1) / (document[w] + K1 * (1 - B + B * length / self._average)) for w in matched)
            coverage = sum(self._idf[w] for w in matched) / total
            if score >= MIN_SCORE and coverage >= MIN_COVERAGE:
                found.append(Found(passage, score, coverage))
        found.sort(key=lambda f: (-f.score, f.passage.id))
        # Neighbouring passages overlap by a sentence, so keep one per page.
        out, pages = [], set()
        for f in found:
            where = (f.passage.file, f.passage.page)
            if where in pages and f.passage.page is not None:
                continue
            pages.add(where)
            out.append(f)
            if len(out) == limit:
                break
        return out


def _read_record(path: Path, sha256: str) -> dict:
    record = {"sha256": sha256, "title": path.stem, "passages": [], "paged": path.suffix.lower() == ".pdf"}
    try:
        pages = read_pages(path)
    except DocumentError as problem:
        record["error"] = str(problem)
        return record
    record["title"] = _title(path, pages)
    record["passages"] = passages_of(pages)
    record["pages"] = len(pages)
    if not record["passages"]:
        record["error"] = "Text was found, but too little to use."
    return record


def build(folder: Path | None = None) -> Index:
    """Reads new and changed files into the index file and returns the index. Files already
    read, with the same content, are taken from the index file as they are."""
    folder = folder or directory()
    entries = _files(folder)
    index_path = folder / INDEX_NAME
    try:
        saved = json.loads(index_path.read_text())
        if saved.get("version") != INDEX_VERSION:
            saved = {}
    except (OSError, ValueError):
        saved = {}
    old = saved.get("files", {})
    records, changed = {}, set(old) - {e.name for e in entries}
    for entry in entries:
        stat = entry.stat()
        before = old.get(entry.name)
        if before and before.get("size") == stat.st_size and before.get("mtime_ns") == stat.st_mtime_ns:
            records[entry.name] = before
            continue
        path = Path(entry.path)
        sha256 = _hash(path)
        record = before if before and before.get("sha256") == sha256 and "error" not in before else _read_record(path, sha256)
        records[entry.name] = {**record, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
        changed.add(entry.name)
        if record.get("error"):
            logger.warning("coach document %s not used: %s", entry.name, record["error"])
    if changed:
        try:
            temporary = index_path.with_suffix(".tmp")
            temporary.write_text(json.dumps({"version": INDEX_VERSION, "files": records}))
            os.replace(temporary, index_path)
        except OSError:
            logger.warning("coach documents: couldn't save the index in %s", folder)
    return Index(records)


_cache: dict[str, tuple[tuple, Index]] = {}
_lock = Lock()


def index(folder: Path | None = None) -> Index:
    """The index for the folder as it is now. A listing of the folder is all a message
    costs, unless a file was added, changed, or removed since the last one."""
    folder = folder or directory()
    signature = _signature(_files(folder))
    key = str(folder)
    with _lock:
        cached = _cache.get(key)
        if cached and cached[0] == signature:
            return cached[1]
        built = build(folder)
        _cache[key] = (signature, built)
        return built


def search(text: str, limit: int = 3) -> list[Found]:
    return index().search(text, limit)

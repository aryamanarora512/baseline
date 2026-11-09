"""Checks the knowledge library, and with --online, that every citation is what it says.

    python manage.py knowledge_check            every entry and source loads and links up
    python manage.py knowledge_check --online   also compares each title with PubMed's record

The online check reads public PubMed records only and sends nothing about any athlete.
"""

import json
import re
import urllib.parse
import urllib.request
from collections import Counter

from django.core.management.base import BaseCommand, CommandError

from coach import knowledge
from training.plan_templates import TEMPLATES

SUMMARY = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?"


def _plain(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


class Command(BaseCommand):
    help = "Checks coach/library/: entries, sources, and links from the session library."

    def add_arguments(self, parser):
        parser.add_argument("--online", action="store_true", help="Compare every title with its PubMed record.")

    def handle(self, *args, **options):
        try:
            lib = knowledge.Library()
        except knowledge.LibraryError as problem:
            raise CommandError(str(problem)) from problem
        statuses = Counter(c.status for c in lib.concepts.values())
        evidence = Counter(c.evidence for c in lib.concepts.values())
        self.stdout.write(f"{len(lib.concepts)} entries ({dict(statuses)}), {len(lib.sources)} sources. Evidence: {dict(evidence)}.")
        missing = sorted({c for t in TEMPLATES.values() for c in t.concepts} - set(lib.concepts))
        if missing:
            raise CommandError(f"Sessions cite entries that don't exist: {missing}")
        self.stdout.write(f"{len(TEMPLATES)} sessions, each linked to entries that exist.")
        if not options["online"]:
            return
        ids = list(lib.sources)
        url = SUMMARY + urllib.parse.urlencode({"db": "pubmed", "retmode": "json", "id": ",".join(ids)})
        with urllib.request.urlopen(url, timeout=30) as response:
            records = json.loads(response.read())["result"]
        wrong = [i for i in ids if _plain(records.get(i, {}).get("title", "")) != _plain(lib.sources[i].title)
                 or str(lib.sources[i].year) != records.get(i, {}).get("pubdate", "")[:4]]
        if wrong:
            raise CommandError(f"These don't match PubMed: {wrong}")
        self.stdout.write(f"All {len(ids)} titles and years match PubMed.")

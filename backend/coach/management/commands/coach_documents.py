"""What the coach's documents folder holds, as the coach reads it (decision 063).

    python manage.py coach_documents                          each file: passages, pages, or why it can't be used
    python manage.py coach_documents --search "squat sets"    what a question would find, library and documents

Reading happens here and on the first message after a file changes, so running this after
adding a file also saves the next athlete the wait.
"""

from django.core.management.base import BaseCommand

from coach import documents, retrieval


class Command(BaseCommand):
    help = "Reads the coach's documents folder and shows what the coach can use from it."

    def add_arguments(self, parser):
        parser.add_argument("--search", help="A question, to see which library entries and passages it finds.")

    def handle(self, *args, **options):
        folder = documents.directory()
        index = documents.index()
        self.stdout.write(f"Folder: {folder}")
        if not index.records:
            self.stdout.write("No documents yet. Drop PDFs, .md, or .txt files into the folder.")
        for name, record in sorted(index.records.items()):
            if record.get("error"):
                self.stdout.write(f"  x {name}: {record['error']}")
            else:
                pages = f", {record['pages']} pages" if record.get("paged") else ""
                self.stdout.write(f"  ✓ {name}: \"{record['title']}\", {len(record['passages'])} passages{pages}")
        if options["search"]:
            self.stdout.write(f"\nFor \"{options['search']}\":")
            found = retrieval.gather(options["search"])
            if not found:
                self.stdout.write("  nothing close enough")
            for material in found:
                self.stdout.write(f"  [{material.id}] {material.heading}\n      {material.text[:220].replace(chr(10), ' ')}…")

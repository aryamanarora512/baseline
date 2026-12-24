# The coach's documents

Drop PDFs, Markdown (`.md`), or plain text (`.txt`) here, and the coach draws on them when it
answers in conversation, from the next message on. Take a file out and it stops being used.
Nothing else in this folder is committed: books and papers may be copyrighted or private.

This is retrieval, not training (decision 063). When an athlete asks something, the passages
that match it are put in front of the model next to the athlete's own numbers, the reply
lists the passages it used, and the app shows them under the reply with the page.

    python manage.py coach_documents                 what was read, and what couldn't be
    python manage.py coach_documents --search "how heavy should I squat"

What works best:
- PDFs with real text. A scanned PDF is images of pages, and Baseline can't read those yet:
  `coach_documents` will say so.
- Writing that states its recommendations in sentences, with the conditions next to them
  ("for trained lifters, 3–5 sets of…"). Passages are a few sentences long, so a rule split
  across a table and a footnote is harder to find.
- Your own coaching notes as Markdown are as good as a book: start the file with a `# Title`.

PDFs need the `pypdf` package (`pip install -r requirements.txt`). Text and Markdown don't.

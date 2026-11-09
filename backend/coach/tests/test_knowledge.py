"""The knowledge library: every entry checked, every citation real, and search that
declines rather than guesses."""

import shutil
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from coach import knowledge, providers
from coach.management.commands.coach_eval import ScenarioContext
from training.plan_templates import TEMPLATES

ENTRY = '''
[[concept]]
id = "running.test"
sport = "running"
concept = "Zorbing intervals"
definition = "Zorbing intervals are a test."
purpose = ["Testing"]
important_notes = ["Only a test."]
in_baseline = "Nothing."
keywords = ["zorbing"]
evidence = "convention"
sources = []
status = "{status}"
version = 1
'''


class LibraryTests(SimpleTestCase):
    def test_every_entry_loads_and_every_source_is_cited(self):
        lib = knowledge.library()
        self.assertGreaterEqual(len(lib.served), 30)
        cited = {source for concept in lib.concepts.values() for source in concept.sources}
        self.assertEqual(cited, set(lib.sources))

    def test_every_source_is_a_pubmed_record_read_as_an_abstract(self):
        for source in knowledge.library().sources.values():
            self.assertTrue(source.pubmed_id.isdigit())
            self.assertEqual(source.read, "abstract")
            self.assertTrue(source.url.startswith("https://pubmed.ncbi.nlm.nih.gov/"))

    def test_every_session_rests_on_entries_that_exist(self):
        concepts = knowledge.library().concepts
        for template in TEMPLATES.values():
            self.assertTrue(template.concepts, template.key)
            for concept_id in template.concepts:
                self.assertIn(concept_id, concepts, template.key)
            if template.evidence == "studied":
                self.assertTrue(any(concepts[c].sources for c in template.concepts), template.key)

    def _library_with(self, text: str) -> knowledge.Library:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        for path in knowledge.LIBRARY_DIR.glob("*.toml"):
            shutil.copy(path, folder / path.name)
        (folder / "test.toml").write_text(text)
        return knowledge.Library(folder)

    def test_a_draft_is_never_served(self):
        lib = self._library_with(ENTRY.format(status="draft"))
        self.assertIn("running.test", lib.concepts)
        self.assertEqual(lib.search("what is zorbing"), [])

    def test_a_checked_entry_is(self):
        lib = self._library_with(ENTRY.format(status="source_checked"))
        self.assertEqual(lib.search("what is zorbing")[0].concept.id, "running.test")

    def test_an_unknown_source_or_field_is_refused(self):
        with self.assertRaises(knowledge.LibraryError):
            self._library_with(ENTRY.format(status="source_checked").replace("sources = []", 'sources = ["123"]'))
        with self.assertRaises(knowledge.LibraryError):
            self._library_with(ENTRY.format(status="source_checked") + 'extra = "no"\n')
        with self.assertRaises(knowledge.LibraryError):
            self._library_with(ENTRY.format(status="source_checked").replace('evidence = "convention"', 'evidence = "review"'))


class SearchTests(SimpleTestCase):
    def test_finds_the_entry_a_question_is_about(self):
        for question, expected in (("what is zone 2 training", "cycling.aerobic_zone2"), ("is 80/20 training best", "shared.intensity_distribution"),
                                   ("how many sets a week do I need", "lifting.sets_and_volume"),
                                   ("is the 10 percent rule real", "running.weekly_volume")):
            self.assertEqual(knowledge.search(question)[0].concept.id, expected, question)

    def test_declines_what_it_doesnt_cover(self):
        for question in ("what protein powder should I buy", "is creatine safe", "what's the capital of France", "how do I swim faster"):
            self.assertEqual(knowledge.search(question), [], question)

    def test_an_answer_without_a_model_is_the_library_word_for_word(self):
        hit = knowledge.search("do I need to lift to failure")[0]
        answer = knowledge.plain_answer(hit, "do I need to lift to failure")
        self.assertTrue(answer.startswith(hit.concept.definition))
        remainder = answer.removeprefix(hit.concept.definition).strip()
        self.assertTrue(all(note in hit.concept.important_notes for note in knowledge.library().key_notes(hit.concept, "failure")))
        self.assertIn(hit.concept.important_notes[0], remainder)


class RoutingTests(SimpleTestCase):
    """Which sentences reach the library, without a model."""

    def decide(self, text):
        return providers.RulesProvider().decide(text, ScenarioContext())

    def test_a_general_question_gets_the_library(self):
        for text in ("Is 80/20 training best?", "Why do I need easy days?", "should I lift heavy or light to get stronger",
                     "does being sore mean the workout worked"):
            self.assertEqual(self.decide(text).action, "knowledge", text)

    def test_their_own_plan_and_numbers_dont(self):
        self.assertEqual(self.decide("Why is my long run so long?").action, "explain")
        self.assertNotEqual(self.decide("what's my FTP?").action, "knowledge")
        self.assertEqual(self.decide("I want to improve my cycling FTP").action, "design")
        self.assertEqual(self.decide("I want a new goal").action, "change_goals")

    def test_a_question_about_soreness_never_proposes_a_change(self):
        self.assertNotIn(self.decide("does being sore mean the workout worked").action, ("ease", "block_day", "limit_day"))

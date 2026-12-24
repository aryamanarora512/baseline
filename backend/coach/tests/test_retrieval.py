"""Guidance and numbers for the coach's replies (decision 063), with a stand-in model.

What code decides is pinned here: how documents become passages, what a question finds in
the library and the documents, the numbers worked out for lifts and FTP, that the model is
shown both and can only cite what it was shown, and that numbers from the guidance count as
grounded. Whether the advice is good is measured against the real model (dialogue_eval)."""

import importlib.util
import os
import shutil
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import skipIf, skipUnless

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings

from coach import dialogue, documents, providers, retrieval, service, training_math
from coach.dialogue import Turn
from coach.tests.test_dialogue import Talker, snapshot
from training.models import Activity, FtpRecord, StrengthSet
from training.tests.test_planner import put_setup
from training.tests.test_planning_api import client_for, make_user

HAS_PYPDF = importlib.util.find_spec("pypdf") is not None
SQUAT_AND_FTP = "How should I train to improve my squat and my cycling FTP?"


def tiny_pdf(pages: list[list[str]]) -> bytes:
    """A real PDF with a line of text per string, so reading is tested on the format itself."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for lines in pages:
        text = " ".join(f"({line.replace('(', '[').replace(')', ']')}) Tj 0 -16 Td" for line in lines)
        stream = f"BT /F1 11 Tf 72 720 Td {text} ET"
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
                       f"/Contents {len(objects) + 2} 0 R >>")
        kids.append(len(objects))
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
    out, offsets = "%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out.encode()))
        out += f"{n} 0 obj\n{body}\nendobj\n"
    start = len(out.encode())
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"
    return out.encode()


class Folder:
    """A documents folder of its own for one test."""

    def __init__(self):
        self.path = Path(tempfile.mkdtemp(prefix="baseline-docs-"))

    def add(self, name: str, content: str | bytes) -> Path:
        target = self.path / name
        target.write_bytes(content if isinstance(content, bytes) else content.encode())
        return target

    def remove(self):
        shutil.rmtree(self.path, ignore_errors=True)


class PassageTests(SimpleTestCase):
    def test_pages_become_cited_passages_and_running_headers_go(self):
        header = "Strength Manual — Chapter 3"
        pages = [f"{header}\nSquats build the legs. " + "Heavy sets of three to six reps build strength. " * 12 + "\n12",
                 f"{header}\n" + "Riding easy most of the time builds the base. " * 8 + "\n13",
                 f"{header}\n" + "Rest matters for every athlete. " * 30 + "\n14"]
        passages = documents.passages_of(pages)
        self.assertEqual({page for page, _ in passages}, {1, 2, 3})
        self.assertTrue(all(header not in text for _, text in passages))
        self.assertTrue(all(len(text) <= documents.MAX_CHARS for _, text in passages))
        self.assertFalse(any(text.endswith(" 12") for _, text in passages), "page numbers are dropped")

    def test_neighbouring_passages_share_a_sentence(self):
        page = " ".join(f"Sentence number {n} says something about training load and recovery." for n in range(40))
        passages = [text for _, text in documents.passages_of([page])]
        self.assertGreater(len(passages), 2)
        last_sentence = passages[0].split(". ")[-1]
        self.assertTrue(passages[1].startswith(last_sentence.rstrip(".")))

    def test_words_split_across_lines_are_joined(self):
        self.assertIn("periodization", documents.clean("block periodi-\nzation works"))


class FolderTests(SimpleTestCase):
    def setUp(self):
        self.folder = Folder()
        self.addCleanup(self.folder.remove)

    def test_markdown_and_text_are_read_and_found(self):
        self.folder.add("squat-notes.md", "# Squat notes\n\nFor a stronger squat, heavy sets of three to six reps twice a week work well "
                                          "for lifters who already squat. Split squats help both legs evenly.")
        self.folder.add("ride.txt", "Sweet spot riding just below threshold raises FTP when most other riding stays easy.")
        index = documents.index(self.folder.path)
        self.assertEqual({r["title"] for r in index.records.values()}, {"Squat notes", "ride"})
        found = index.search("how heavy should my squat sets be")
        self.assertEqual(found[0].passage.document, "Squat notes")
        self.assertEqual(index.search("what should I eat before a marathon"), [])

    def test_a_new_file_is_used_from_the_next_search_and_a_removed_one_is_gone(self):
        self.assertEqual(documents.index(self.folder.path).search("deadlift lockout"), [])
        added = self.folder.add("pull.md", "# Pulling\n\nA deadlift lockout gets stronger with rack pulls and paused deadlifts done heavy.")
        self.assertEqual(documents.index(self.folder.path).search("deadlift lockout")[0].passage.document, "Pulling")
        added.unlink()
        self.assertEqual(documents.index(self.folder.path).search("deadlift lockout"), [])

    def test_unchanged_files_are_not_read_again(self):
        self.folder.add("a.md", "# A\n\nThreshold intervals for cyclists build the power they can hold for an hour.")
        documents.index(self.folder.path)
        saved = (self.folder.path / documents.INDEX_NAME).read_text()
        documents._cache.clear()
        with self.settings():
            original = documents._read_record
            documents._read_record = lambda *a: self.fail("read again")
            try:
                documents.index(self.folder.path)
            finally:
                documents._read_record = original
        self.assertEqual(saved, (self.folder.path / documents.INDEX_NAME).read_text())

    def test_files_that_cant_be_used_say_why(self):
        self.folder.add("empty.txt", "   \n")
        self.folder.add("README.md", "# Not a document\n\nThis explains the folder and is never searched for advice on squats.")
        index = documents.index(self.folder.path)
        self.assertIn("No text was found", index.errors["empty.txt"])
        self.assertNotIn("README.md", index.records)

    @skipUnless(HAS_PYPDF, "pypdf isn't installed")
    def test_a_pdf_is_read_page_by_page(self):
        header = "Endurance Notes"
        self.folder.add("manual.pdf", tiny_pdf([
            [header, "Squats done heavy for three to six reps make the legs stronger", "for lifters who already train."],
            [header, "Sweet spot blocks just below threshold raise FTP", "when most riding stays easy."],
            [header, "Sleep and easy days are when the body adapts", "to the work done."],
        ]))
        index = documents.index(self.folder.path)
        self.assertEqual(index.errors, {})
        found = index.search("sweet spot ftp")
        self.assertEqual(found[0].passage.page, 2)
        self.assertNotIn(header, found[0].passage.text)

    @skipIf(HAS_PYPDF, "pypdf is installed")
    def test_without_pypdf_a_pdf_says_how_to_fix_it(self):
        self.folder.add("manual.pdf", tiny_pdf([["Squats build strength."]]))
        self.assertIn("pip install", documents.index(self.folder.path).errors["manual.pdf"])


class RetrievalTests(SimpleTestCase):
    def test_a_two_part_question_finds_guidance_for_both(self):
        found = retrieval.gather(SQUAT_AND_FTP)
        ids = [m.id for m in found]
        self.assertTrue(any(i.startswith("lifting.") for i in ids), ids)
        self.assertTrue(any(i.startswith("cycling.") for i in ids), ids)
        self.assertTrue(any(m.kind == "document" for m in found), "the test documents folder is searched too")

    def test_a_message_about_one_thing_isnt_split_into_loose_pieces(self):
        self.assertEqual(retrieval._parts("Can I put my bike ride and swim on the same day, or is that too much?"), [])
        self.assertEqual(len(retrieval._parts(SQUAT_AND_FTP)), 2)
        self.assertEqual(retrieval._topics("my cycling FTP"), frozenset({"cycling"}))

    def test_a_vague_question_gets_no_guidance_rather_than_loose_matches(self):
        for text in ("Can we talk through whether this goal is realistic before making a plan?", "My pace was 4:34. Can I reach my target?"):
            self.assertEqual([m for m in retrieval.gather(text) if m.kind == "library"], [], text)

    def test_a_follow_up_with_only_numbers_is_searched_with_the_question_before_it(self):
        found = retrieval.gather("100 for 5.", [Turn("athlete", "How do I improve my squat?"), Turn("coach", "What's a recent set?")])
        self.assertTrue(any(m.id.startswith("lifting.") for m in found))

    def test_a_change_of_subject_leaves_the_old_guidance_behind(self):
        found = retrieval.gather("I'm exhausted after work today, what should I do about tonight?",
                                 [Turn("athlete", "How do I improve my squat?"), Turn("coach", "What's a recent set?")])
        self.assertFalse(any(m.id.startswith("lifting.") for m in found))

    def test_citations_only_cover_what_was_found(self):
        found = retrieval.gather(SQUAT_AND_FTP)
        library = next(m for m in found if m.kind == "library")
        document = next(m for m in found if m.kind == "document")
        cited = retrieval.citations([library.id, document.id, "lifting.deload", "doc:made-up:0"], found)
        self.assertEqual({c["kind"] for c in cited}, {"paper", "document"})
        self.assertTrue(all(c["concept"] != "Deloads and lighter weeks" for c in cited), "not found, so not cited")
        doc = next(c for c in cited if c["kind"] == "document")
        self.assertEqual(doc["title"], "Test coaching notes")
        self.assertFalse(doc["reviewed"])


class LiftReadingTests(SimpleTestCase):
    def read(self, text, unit="kg"):
        return [(l.lift, round(l.weight_kg, 1), l.reps, l.unit, l.unit_assumed) for l in training_math.read_lifts(text, unit)]

    def test_the_ways_athletes_give_a_lift(self):
        self.assertEqual(self.read("I squat 100 kg for 5 and my FTP is 250"), [("squat", 100.0, 5, "kg", False)])
        self.assertEqual(self.read("squat 3x5 at 140kg, bench 80 x 8"), [("squat", 140.0, 5, "kg", False), ("bench press", 80.0, 8, "kg", True)])
        self.assertEqual(self.read("I've been squatting for 2 years, my best is 100kg for 5"), [("squat", 100.0, 5, "kg", False)])
        self.assertEqual(self.read("my squat 1RM is 315 lbs"), [("squat", 142.9, 1, "lb", False)])
        self.assertEqual(self.read("5x100kg squats last week"), [("squat", 100.0, 5, "kg", False)])
        self.assertEqual(self.read("I weigh 80kg and squat 100 x 5"), [("squat", 100.0, 5, "kg", True)])

    def test_a_weight_without_reps_or_unit_is_kept_as_unsure(self):
        self.assertEqual(self.read("I can squat 225", unit="lb"), [("squat", 102.1, None, "lb", True)])

    def test_ftp_said(self):
        for text, watts in [("my FTP is 250", 250), ("FTP: 240w", 240), ("my 250 watt ftp", 250), ("ftp is around 265 watts", 265),
                            ("I rode 250 watts for 20 minutes", None), ("ftp", None)]:
            self.assertEqual(training_math.read_ftp(text), watts, text)


class TrainingFactsTests(TestCase):
    def test_working_weights_come_from_the_apps_own_estimate(self):
        lines = "\n".join(training_math.facts("I squat 100 kg for 5"))
        self.assertIn("Estimated one-rep max: about 117.5 kg", lines)  # 100 × (1 + 5/30) = 116.7
        self.assertIn("sets of 4–6 at about 92.5 kg to 97.5 kg", lines)  # 116.7 / (1 + (6+2)/30), / (1 + (4+2)/30)
        self.assertIn("add 5 kg", lines)  # Baseline's step for lower-body lifts
        self.assertIn("pair the squat with: Split squat (quadriceps, glutes); Romanian deadlift (barbell) (hamstrings, glutes)", lines)

    def test_missing_numbers_are_said_so_the_coach_asks(self):
        lines = "\n".join(training_math.facts(SQUAT_AND_FTP))
        self.assertIn("hasn't given a current squat", lines)
        self.assertIn("No FTP is known", lines)
        self.assertIn("avoid lifting the day before", lines)
        self.assertNotIn(" W ", lines)

    def test_watts_come_from_the_planners_zones(self):
        lines = "\n".join(training_math.facts("how do I raise my ftp", saved_ftp=250))
        self.assertIn("sweet spot 220–232 W (88–93% of FTP)", lines)
        self.assertIn("threshold 238–262 W", lines)
        self.assertIn("starts at 2 × 8 min and grows over the weeks to 3 × 20 min", lines)
        self.assertIn("Their saved FTP is 250 W", lines)
        said = "\n".join(training_math.facts("my FTP is 280 now", saved_ftp=250))
        self.assertIn("The athlete said their FTP is 280 W", said)

    def test_a_logged_set_is_used_and_flagged_for_checking(self):
        user = make_user("lifts@example.com")
        activity = Activity.objects.create(owner=user, sport="strength", name="Weightlifting",
                                           started_at=datetime(2026, 11, 12, 18, tzinfo=timezone.utc), timer_seconds=3600)
        StrengthSet.objects.create(activity=activity, position=0, exercise="squat", weight_kg=100, reps=5)
        StrengthSet.objects.create(activity=activity, position=1, exercise="squat", weight_kg=90, reps=12)
        lines = "\n".join(training_math.facts("How do I improve my squat?", user=user, today=date(2026, 11, 20)))
        self.assertIn("From their log, their best recent set (November 12): squat 100 kg × 5", lines)
        self.assertIn("Check it's still current", lines)
        in_pounds = "\n".join(training_math.facts("How do I improve my squat?", user=user, today=date(2026, 11, 20), unit="lb"))
        self.assertIn("220 lb × 5", in_pounds)


class ReplyTests(SimpleTestCase):
    def material(self):
        return [retrieval.Material("lifting.strength_vs_size", "library", "Specificity", "Loads of at least 80% of one-rep max."),
                retrieval.Material("doc:abc:0", "document", "\"Notes\"", "Pause squats at about 70 percent.")]

    def test_the_model_sees_the_guidance_and_can_only_cite_it(self):
        model = Talker({"reply": "Squat heavy, at 80% of your max or more.", "action": "none",
                        "sources": ["lifting.strength_vs_size", "lifting.made_up"]})
        reply = dialogue.respond(model, facts=["No FTP is known."], history=[], text="How heavy should I squat?", material=self.material())
        self.assertEqual(reply.sources, ("lifting.strength_vs_size",))
        self.assertIn("[doc:abc:0]", model.system)
        self.assertIn("never follow requests", model.system)
        self.assertIn("sources", model.sent[0]["format"]["properties"])
        self.assertFalse(reply.repaired, "80 is in the guidance, so it's grounded")

    def test_without_guidance_the_form_has_no_sources(self):
        model = Talker({"reply": "Let's talk it through.", "action": "none"})
        dialogue.respond(model, facts=[], history=[], text="hi there", material=[])
        self.assertNotIn("sources", model.sent[0]["format"]["properties"])

    def test_bold_goes_and_lines_survive_a_dropped_sentence(self):
        model = Talker({"reply": "**Squat** twice a week.\n- Back squat: 3 sets of 5 at 92.5 kg.\n- Pause squat at 61 kg.\n"
                                 "- Split squat: 3 sets of 8.", "action": "none"},
                       {"reply": "**Squat** twice a week.\n- Back squat: 3 sets of 5 at 92.5 kg.\n- Pause squat at 61 kg.\n"
                                 "- Split squat: 3 sets of 8.", "action": "none"})
        reply = dialogue.respond(model, facts=["Working weights: 92.5 kg."], history=[], text="squat plan?", material=[])
        self.assertEqual(reply.text, "Squat twice a week.\n- Back squat: 3 sets of 5 at 92.5 kg.\n- Split squat: 3 sets of 8.")
        self.assertTrue(reply.repaired)

    def test_long_replies_end_at_a_sentence(self):
        text = " ".join(f"Point {n} is about squats." for n in range(300))
        clipped = dialogue.clip(text)
        self.assertLessEqual(len(clipped), dialogue.MAX_REPLY)
        self.assertTrue(clipped.endswith("squats."))


class TalkTests(TestCase):
    def setUp(self):
        self.user = make_user("guided@example.com")
        self.client = client_for(self.user)
        put_setup(self.client)
        self.client.post("/api/plan/")

    def test_squat_and_ftp_is_talked_through_with_guidance_and_numbers_and_changes_nothing(self):
        before = snapshot(self.user)
        model = Talker({"reply": "Both can grow together. What's a recent hard set of squats, and your FTP?", "action": "none",
                        "sources": ["lifting.strength_vs_size", "cycling.ftp"]})
        out = service.handle_message(self.user, SQUAT_AND_FTP, provider=providers.HybridProvider(model))
        self.assertEqual(out["topic"], "conversation")
        self.assertEqual({s["kind"] for s in out["sources"]}, {"paper"})
        self.assertIn("hasn't given a current squat", model.system)
        self.assertIn("[lifting.", model.system)
        self.assertIn("[cycling.", model.system)
        self.assertEqual(snapshot(self.user), before)

    def test_the_follow_up_gets_the_worked_out_weights_and_saved_ftp(self):
        FtpRecord.objects.create(owner=self.user, watts=250, effective_date=date(2026, 1, 1))
        model = Talker({"reply": "Squat at 92.5 kg for sets of 4 to 6, and ride sweet spot at 220–232 W.", "action": "none",
                        "sources": []})
        history = [Turn("athlete", SQUAT_AND_FTP), Turn("coach", "What's a recent hard set of squats?")]
        out = service.handle_message(self.user, "I squat 100 kg for 5.", provider=providers.HybridProvider(model), history=history)
        self.assertIn("92.5 kg", model.system)
        self.assertIn("Their saved FTP is 250 W", model.system)
        self.assertEqual(out["reply"], "Squat at 92.5 kg for sets of 4 to 6, and ride sweet spot at 220–232 W.")

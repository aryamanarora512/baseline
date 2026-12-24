"""The coach through its API: propose, approve, undo. Nothing changes without approval."""

import json
from datetime import timedelta

from django.test import Client, override_settings
from django.test import TestCase
from django.utils import timezone

from coach import knowledge, providers, service, tools
from coach.models import CoachActionProposal
from training.models import Activity, FtpRecord, PlannedSession, ScheduleConstraint, TrainingPlan
from training.plan_templates import TEMPLATES
from training.tests.test_planner import SETUP_BODY, put_setup
from training.tests.test_planning_api import client_for, days_ago, make_user, post_json


def every_day(goals=None):
    return {**SETUP_BODY, "days": [{"weekday": d, "time_of_day": "morning"} for d in range(7)], "recent_sessions_per_week": 5,
            "goals": goals or SETUP_BODY["goals"]}


def today():
    return timezone.now().date()


def snapshot():
    return list(PlannedSession.objects.order_by("id").values_list("id", "date", "minutes", "template_key", "status"))


@override_settings(COACH_PROVIDER="rules")
class CoachFlowTests(TestCase):
    def setUp(self):
        self.user = make_user("coach@example.com")
        self.client = client_for(self.user)
        put_setup(self.client, every_day())
        self.client.post("/api/plan/")

    def say(self, text):
        return post_json(self.client, "/api/coach/message/", {"text": text}).json()

    def next_open(self):
        return PlannedSession.objects.filter(owner=self.user, date__gt=today(), status="planned").order_by("date").first()

    def _day_word(self, session):
        return session.date.strftime("%A")

    def test_nothing_changes_until_approved(self):
        before = snapshot()
        session = self.next_open()
        reply = self.say(f"I can't train {self._day_word(session)}")
        self.assertIsNotNone(reply["proposal"])
        self.assertEqual(snapshot(), before, "proposing must not change the plan")
        self.assertFalse(ScheduleConstraint.objects.filter(owner=self.user).exists())

    def test_approve_then_undo(self):
        before = snapshot()
        session = self.next_open()
        proposal = self.say(f"I can't train {self._day_word(session)}")["proposal"]
        approved = post_json(self.client, f"/api/coach/proposals/{proposal['id']}/approve/", {})
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.json()["status"], "approved")
        self.assertNotEqual(snapshot(), before)
        self.assertTrue(ScheduleConstraint.objects.filter(owner=self.user, date=session.date, max_minutes=None).exists())
        last = self.client.get("/api/plan/").json()["last_change"]
        self.assertEqual(last["id"], proposal["id"])

        undone = post_json(self.client, f"/api/coach/proposals/{proposal['id']}/undo/", {})
        self.assertEqual(undone.json()["status"], "undone")
        self.assertEqual(snapshot(), before)
        self.assertFalse(ScheduleConstraint.objects.filter(owner=self.user).exists())
        self.assertIsNone(self.client.get("/api/plan/").json()["last_change"])

    def test_a_moved_session_says_so(self):
        session = self.next_open()
        proposal = self.say(f"I can't train {self._day_word(session)}")["proposal"]
        post_json(self.client, f"/api/coach/proposals/{proposal['id']}/approve/", {})
        session.refresh_from_db()
        if session.status == "planned":
            self.assertTrue(session.change_note)

    def test_decline_changes_nothing(self):
        before = snapshot()
        session = self.next_open()
        proposal = self.say(f"I can't train {self._day_word(session)}")["proposal"]
        declined = post_json(self.client, f"/api/coach/proposals/{proposal['id']}/decline/", {})
        self.assertEqual(declined.json()["status"], "declined")
        self.assertEqual(snapshot(), before)
        again = post_json(self.client, f"/api/coach/proposals/{proposal['id']}/approve/", {})
        self.assertEqual(again.status_code, 409)

    def test_a_stale_proposal_is_refused(self):
        session = self.next_open()
        proposal = self.say(f"I can't train {self._day_word(session)}")["proposal"]
        moved_id = proposal["changes"][0]["session_id"]
        PlannedSession.objects.filter(pk=moved_id).update(minutes=F_MINUTES)
        before = snapshot()
        response = post_json(self.client, f"/api/coach/proposals/{proposal['id']}/approve/", {})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(snapshot(), before)
        self.assertEqual(CoachActionProposal.objects.get(pk=proposal["id"]).status, "expired")

    def test_undo_is_refused_when_things_have_moved_on(self):
        session = self.next_open()
        proposal = self.say(f"I can't train {self._day_word(session)}")["proposal"]
        post_json(self.client, f"/api/coach/proposals/{proposal['id']}/approve/", {})
        moved_id = proposal["changes"][0]["session_id"]
        PlannedSession.objects.filter(pk=moved_id).update(status="completed")
        self.assertEqual(post_json(self.client, f"/api/coach/proposals/{proposal['id']}/undo/", {}).status_code, 409)

    def test_a_blocked_day_is_respected_afterwards(self):
        # Uses a full week later in the plan, so this holds whichever weekday the tests run on.
        first, second = PlannedSession.objects.filter(owner=self.user, week_index=2, status="planned").order_by("date")[:2]
        ScheduleConstraint.objects.create(owner=self.user, date=second.date, max_minutes=None)
        reply = post_json(self.client, "/api/coach/move/", {"session_id": first.id, "date": second.date.isoformat()}).json()
        self.assertIsNone(reply["proposal"])
        self.assertIn("unavailable", reply["reply"])

    def test_the_board_shows_before_and_after(self):
        session = self.next_open()
        proposal = self.say(f"Only 20 minutes on {self._day_word(session)}")["proposal"]
        self.assertEqual(len(proposal["days"]), 7)
        ids = {s["id"] for s in proposal["before"]}
        self.assertIn(session.id, ids)
        self.assertTrue(proposal["changes"])
        changed = proposal["changes"][0]
        self.assertIn(changed["kind"], ("moved", "shortened", "eased", "dropped"))

    def test_questions_are_answered_from_real_data(self):
        reply = self.say("What's next?")
        self.assertIsNone(reply["proposal"])
        self.assertIn("Next is", reply["reply"])
        goal = self.say("How am I doing?")
        self.assertIn("too early", goal["reply"].lower())

    def test_symptoms_come_before_anything_else(self):
        before = snapshot()
        reply = self.say("My knee hurts, can't train Thursday")
        self.assertTrue(reply["safety"])
        self.assertIsNone(reply["proposal"])
        self.assertEqual(snapshot(), before)

    def test_empty_and_long_messages(self):
        self.assertEqual(post_json(self.client, "/api/coach/message/", {"text": ""}).status_code, 400)
        self.assertEqual(post_json(self.client, "/api/coach/message/", {"text": "x" * 501}).status_code, 400)
        self.assertEqual(post_json(self.client, "/api/coach/message/", {"text": "hi", "context": "x" * 241}).status_code, 400)
        self.assertEqual(post_json(self.client, "/api/coach/message/", {"text": "What's next?", "context": "A line from Today."}).status_code, 200)

    def test_export_includes_changes(self):
        session = self.next_open()
        proposal = self.say(f"I can't train {self._day_word(session)}")["proposal"]
        post_json(self.client, f"/api/coach/proposals/{proposal['id']}/approve/", {})
        export = self.client.get("/api/account/export/").json()
        self.assertEqual(export["coach_changes"][0]["status"], "approved")
        self.assertEqual(len(export["schedule_constraints"]), 1)


F_MINUTES = 33


@override_settings(COACH_PROVIDER="rules")
class NoPlanTests(TestCase):
    def test_says_there_is_no_plan(self):
        client = client_for(make_user("noplan@example.com"))
        reply = post_json(client, "/api/coach/message/", {"text": "I can't train Friday"}).json()
        self.assertEqual(reply["action"], "build_plan")
        self.assertIsNone(reply["proposal"])
        status = client.get("/api/coach/").json()
        self.assertFalse(status["has_plan"])


@override_settings(COACH_PROVIDER="rules")
class IsolationTests(TestCase):
    def setUp(self):
        self.theirs = make_user("theirs@example.com")
        self.their_client = client_for(self.theirs)
        put_setup(self.their_client, every_day())
        self.their_client.post("/api/plan/")
        self.my_client = client_for(make_user("mine@example.com"))
        session = PlannedSession.objects.filter(owner=self.theirs, date__gt=today(), status="planned").order_by("date").first()
        self.session = session
        self.proposal = post_json(self.their_client, "/api/coach/message/", {"text": f"I can't train {session.date:%A}"}).json()["proposal"]

    def test_their_proposal_is_out_of_reach(self):
        for action in ("approve", "decline", "undo"):
            self.assertEqual(post_json(self.my_client, f"/api/coach/proposals/{self.proposal['id']}/{action}/", {}).status_code, 404)
        self.assertEqual(CoachActionProposal.objects.get(pk=self.proposal["id"]).status, "pending")

    def test_their_session_cant_be_moved(self):
        response = post_json(self.my_client, "/api/coach/move/", {"session_id": self.session.id, "date": (today() + timedelta(days=1)).isoformat()})
        self.assertEqual(response.status_code, 404)

    def test_signed_out_is_refused(self):
        self.assertEqual(Client().get("/api/coach/").status_code, 401)
        self.assertEqual(post_json(Client(), "/api/coach/message/", {"text": "hi"}).status_code, 401)


def fake_model(*answers):
    """A stand-in for Ollama that returns these answers in order."""
    remaining = list(answers)

    def transport(path, body, timeout):
        # Out of answers, it behaves like a model that stopped responding.
        answer = remaining.pop(0) if remaining else OSError("no more answers")
        if isinstance(answer, Exception):
            raise answer
        return {"message": {"content": answer if isinstance(answer, str) else json.dumps(answer)}}

    return providers.OllamaProvider(model="fake", transport=transport)


class ModelTests(TestCase):
    """The model is tested with a stand-in, so the suite needs no model installed."""

    def setUp(self):
        self.user = make_user("model@example.com")
        self.client = client_for(self.user)
        put_setup(self.client, every_day())
        self.client.post("/api/plan/")
        self.session = PlannedSession.objects.filter(owner=self.user, date__gt=today(), status="planned").order_by("date").first()

    def handle(self, text, provider):
        return service.handle_message(self.user, text, provider=provider)

    def test_a_model_action_becomes_a_proposal_and_changes_nothing(self):
        before = snapshot()
        reply = self.handle("rough day ahead", fake_model({"intent": "no_training_on_day", "date": self.session.date.isoformat()}))
        self.assertIsNotNone(reply["proposal"])
        self.assertEqual(snapshot(), before)
        self.assertEqual(CoachActionProposal.objects.get(pk=reply["proposal"]["id"]).source, "ollama:fake")

    def test_invalid_output_falls_back_to_the_rules(self):
        for bad in ("not json", {"intent": "delete_everything"}, {"intent": "no_training_on_day", "date": "someday"},
                    {"intent": "move_session", "session_id": 999999, "to_date": "2030-01-01"},
                    {"intent": "limit_minutes_on_day", "date": self.session.date.isoformat(), "minutes": -5}, ["a", "list"]):
            before = snapshot()
            reply = self.handle("gibberish words", fake_model(bad))
            self.assertIsNone(reply["proposal"], bad)
            self.assertEqual(reply["source"], "rules", bad)
            self.assertEqual(snapshot(), before, bad)

    def test_an_impossible_change_from_a_model_is_refused_by_the_rules(self):
        past = (today() - timedelta(days=10)).isoformat()
        reply = self.handle("whatever", fake_model({"intent": "no_training_on_day", "date": past}))
        self.assertIsNone(reply["proposal"])

    def test_someone_elses_session_cant_be_named(self):
        other = make_user("other@example.com")
        other_client = client_for(other)
        put_setup(other_client, every_day())
        other_client.post("/api/plan/")
        theirs = PlannedSession.objects.filter(owner=other).first()
        reply = self.handle("hmm", fake_model({"intent": "move_session", "session_id": theirs.id, "to_date": self.session.date.isoformat()}))
        self.assertIsNone(reply["proposal"])

    def test_model_unavailable_keeps_working_and_says_so(self):
        reply = self.handle(f"I can't train {self.session.date:%A}", providers.HybridProvider(fake_model(OSError("down"))))
        self.assertIsNotNone(reply["proposal"], "rules handle clear sentences without a model")
        self.assertEqual(reply["source"], "rules", "the record says what actually decided")
        down = self.handle("sunday's a no go, family stuff", providers.HybridProvider(fake_model(OSError("down"))))
        self.assertFalse(down["model_available"])
        self.assertEqual(down["source"], "rules")
        self.assertIsNone(down["proposal"])

    def test_rules_answer_first_without_calling_the_model(self):
        model = fake_model()  # any call would raise IndexError
        reply = self.handle(f"I can't train {self.session.date:%A}", providers.HybridProvider(model))
        self.assertIsNotNone(reply["proposal"])

    def test_the_model_takes_what_rules_cant_place(self):
        hybrid = providers.HybridProvider(fake_model({"intent": "no_training_on_day", "date": self.session.date.isoformat()}))
        reply = self.handle("that day's a write-off", hybrid)
        self.assertIsNotNone(reply["proposal"])
        self.assertEqual(reply["source"], "ollama:fake")

    def test_the_model_only_points_at_reviewed_words(self):
        reply = self.handle("why do easy days matter?", providers.HybridProvider(fake_model({"entry": "running.easy_running", "notes": [2]})))
        entry = knowledge.library().concepts["running.easy_running"]
        self.assertEqual(reply["reply"], f"{entry.definition} {entry.important_notes[1]}")
        self.assertEqual(reply["sources"][0]["url"], "https://pubmed.ncbi.nlm.nih.gov/39616560/")

    def test_words_of_its_own_never_reach_the_athlete(self):
        reply = self.handle("why do easy days matter?", providers.HybridProvider(fake_model("Run at 5:30 per km for 47 minutes.")))
        self.assertNotIn("5:30", reply["reply"])
        self.assertIn(knowledge.library().concepts["running.easy_running"].definition, reply["reply"])

    def test_an_entry_it_was_not_offered_is_ignored(self):
        reply = self.handle("why do easy days matter?", providers.HybridProvider(fake_model({"entry": "lifting.deload", "notes": [1]})))
        self.assertIn(knowledge.library().concepts["running.easy_running"].definition, reply["reply"])

    def test_it_can_turn_down_a_question_the_library_only_seems_to_match(self):
        reply = self.handle("why do easy days matter?", providers.HybridProvider(fake_model({"entry": "none", "notes": []})))
        self.assertEqual(reply["reply"], tools.DECLINE)
        self.assertEqual(reply["sources"], [])

    def test_an_answer_applies_the_entry_to_their_own_numbers(self):
        FtpRecord.objects.create(owner=self.user, watts=240, effective_date=today(), source="entered")
        reply = self.handle("what is zone 2 training?", providers.RulesProvider())
        self.assertTrue(reply["reply"].endswith("With your FTP of 240 W, Baseline sets easy riding at 134–180 W."))

    def test_a_question_about_their_own_numbers_skips_the_library(self):
        reply = self.handle("what's my ftp?", providers.HybridProvider(fake_model({"intent": "question_ftp"})))
        self.assertIn("FTP", reply["reply"])
        self.assertEqual(reply["sources"], [])

    def test_the_line_they_tapped_reaches_the_model(self):
        seen = []

        def transport(path, body, timeout):
            seen.append(body["messages"][0]["content"])
            return {"message": {"content": json.dumps({"intent": "nothing"})}}

        model = providers.OllamaProvider(model="fake", transport=transport)
        service.handle_message(self.user, "why is that?", provider=model, note="Longest run is slipping: 13.9 km.")
        self.assertIn("Longest run is slipping", seen[0])

    def test_symptoms_never_reach_the_model(self):
        model = fake_model()  # any call would raise IndexError
        reply = self.handle("my knee hurts", model)
        self.assertTrue(reply["safety"])

    def test_shortening_rebuilds_the_session_to_match(self):
        # An exact date from the stand-in model, so this holds whichever weekday the tests run on.
        session = PlannedSession.objects.filter(owner=self.user, template_key="run_easy", date__gt=today(), status="planned").order_by("date").first()
        before = session.minutes
        reply = self.handle("short day", fake_model({"intent": "limit_minutes_on_day", "date": session.date.isoformat(), "minutes": 20}))
        post_json(self.client, f"/api/coach/proposals/{reply['proposal']['id']}/approve/", {})
        session.refresh_from_db()
        self.assertEqual(session.minutes, 20)
        self.assertEqual(sum(s["minutes"] for s in session.structure["segments"]), 20)
        self.assertEqual(session.change_note, f"Was {before} min")

    def test_every_saved_session_stays_valid(self):
        reply = self.handle("x", fake_model({"intent": "make_session_easier", "session_id": self.session.id}))
        if reply["proposal"]:
            post_json(self.client, f"/api/coach/proposals/{reply['proposal']['id']}/approve/", {})
        for session in PlannedSession.objects.filter(owner=self.user):
            self.assertIn(session.template_key, TEMPLATES)


class RecordedTrainingTests(TestCase):
    @override_settings(COACH_PROVIDER="rules")
    def test_changes_never_touch_recorded_training(self):
        user = make_user("recorded@example.com")
        client = client_for(user)
        Activity.objects.create(owner=user, sport="running", name="Run", started_at=days_ago(2), source="manual", timer_seconds=1800)
        put_setup(client, every_day())
        client.post("/api/plan/")
        session = PlannedSession.objects.filter(owner=user, date__gt=today(), status="planned").order_by("date").first()
        proposal = post_json(client, "/api/coach/message/", {"text": f"I can't train {session.date:%A}"}).json()["proposal"]
        post_json(client, f"/api/coach/proposals/{proposal['id']}/approve/", {})
        self.assertEqual(Activity.objects.filter(owner=user).count(), 1)
        self.assertEqual(TrainingPlan.objects.filter(owner=user).count(), 1)

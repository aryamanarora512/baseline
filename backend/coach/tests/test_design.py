"""A new plan from one sentence: understood, built, checked, explained, and never saved
until the athlete starts it."""

from django.test import TestCase, override_settings

from coach import service
from training.models import PlannedSession, TrainingGoal, TrainingPlan
from training.tests.test_planner import put_setup
from training.tests.test_planning_api import client_for, make_user

ASK = "Build me a plan: I want to improve my cycling FTP, but I only have four hours a week and I also lift twice."
GOAL_ONLY = "I want to improve my cycling FTP, but I only have four hours a week and I also lift twice."


@override_settings(COACH_PROVIDER="rules")
class DesignTests(TestCase):
    def setUp(self):
        self.user = make_user("design@example.com")
        self.client = client_for(self.user)

    def test_one_sentence_becomes_a_week_to_review(self):
        put_setup(self.client)
        reply = service.handle_message(self.user, ASK)
        self.assertEqual(reply["action"], "review_plan")
        draft = reply["draft"]
        self.assertEqual(draft["input"]["goals"][:2], [{"sport": "cycling", "role": "primary", "kind": "faster"},
                                                         {"sport": "strength", "role": "secondary", "kind": "stronger"}])
        self.assertEqual(draft["input"]["weekly_minutes"], 240)
        self.assertEqual(draft["proposal"]["status"], "ready")
        self.assertLessEqual(draft["proposal"]["planned_minutes"], 240)
        self.assertTrue(draft["reasons"])
        self.assertTrue(reply["sources"])
        self.assertIn("Nothing changes until you start it", reply["reply"])

    def test_nothing_is_saved_until_they_start_it(self):
        put_setup(self.client)
        self.client.post("/api/plan/")
        goals = list(TrainingGoal.objects.filter(owner=self.user, active=True).values_list("sport", "role", "kind"))
        plans, sessions = TrainingPlan.objects.count(), PlannedSession.objects.count()
        service.handle_message(self.user, ASK)
        self.assertEqual(list(TrainingGoal.objects.filter(owner=self.user, active=True).values_list("sport", "role", "kind")), goals)
        self.assertEqual((TrainingPlan.objects.count(), PlannedSession.objects.count()), (plans, sessions))

    def test_starting_it_builds_the_week_it_showed(self):
        put_setup(self.client)
        draft = service.handle_message(self.user, ASK)["draft"]
        self.assertEqual(self.client.put("/api/training-setup/", draft["input"], content_type="application/json").status_code, 200)
        self.assertEqual(self.client.post("/api/plan/").status_code, 201)
        week = PlannedSession.objects.filter(owner=self.user, week_index=1).order_by("date")
        self.assertEqual([(s.date.weekday(), s.template_key, s.minutes) for s in week],
                         [(d["weekday"], d["session"]["template_key"], d["session"]["minutes"]) for d in draft["proposal"]["days"]])

    def test_a_sport_they_had_and_didnt_mention_stays_as_maintenance(self):
        put_setup(self.client)  # running and lifting
        draft = service.handle_message(self.user, "Build me a plan to ride further, 5 hours a week")["draft"]
        self.assertIn({"sport": "running", "role": "maintain", "kind": ""}, draft["input"]["goals"])
        self.assertTrue(any("Running stays in as maintenance" in line for line in draft["tradeoffs"]))

    def test_naming_a_goal_offers_a_plan_and_builds_nothing(self):
        put_setup(self.client)
        reply = service.handle_message(self.user, GOAL_ONLY)
        self.assertIsNone(reply["draft"])
        self.assertEqual(reply["topic"], "design_offer")
        offer = reply["suggestions"][0]
        self.assertTrue(offer.startswith("Build me a plan to "))
        self.assertIsNotNone(service.handle_message(self.user, offer)["draft"], "tapping the offer builds the week")

    def test_without_saved_days_it_asks_for_them_first(self):
        reply = service.handle_message(self.user, ASK)
        self.assertEqual(reply["action"], "build_plan")
        self.assertIsNone(reply["draft"])

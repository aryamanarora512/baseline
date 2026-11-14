"""The coach as a training partner: should I still train, how am I doing, a workout,
recovery, what I did, and how to improve. Replies come from real data, and anything that
would change the week is only ever proposed."""

from datetime import date, timedelta

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from accounts.models import Profile
from coach import conversation, service, understanding
from coach.providers import RulesProvider
from coach.context import CoachContext
from training import plan_changes
from training.models import Activity, PlannedSession
from training.plan_templates import TEMPLATES
from training.tests.test_planner import SETUP_BODY, put_setup
from training.tests.test_planning_api import client_for, days_ago, make_user, post_json

SUNDAY = date(2026, 11, 8)


def ask(text, today=SUNDAY):
    return understanding.interpret(text, today)


class UnderstandingTests(SimpleTestCase):
    def test_a_game_and_a_question_is_about_readiness_not_time(self):
        a = ask("I just played soccer for 2 hours today. (Not all of it was super intense). "
                "Should I skip my threshold bike tomorrow and rest, or should I continue?")
        self.assertEqual(a.action, "readiness")
        self.assertEqual((a.activity, a.minutes, a.effort, a.day), ("soccer", 120, "mixed", SUNDAY + timedelta(days=1)))
        self.assertEqual(a.kind, "threshold")

    def test_sleep_hours_are_not_training_minutes(self):
        a = ask("I slept 5 hours last night, should I still train tomorrow?")
        self.assertEqual((a.action, a.sleep_hours, a.minutes), ("readiness", 5.0, None))

    def test_how_they_feel_today_asks_about_today(self):
        self.assertEqual(ask("Feeling flat today, should I skip?").day, SUNDAY)
        self.assertIsNone(ask("I did a hard group ride today, what now?").day)  # their next session

    def test_heavy_lifting_is_not_heavy_legs(self):
        self.assertNotEqual(ask("should I lift heavy or light to get stronger").action, "readiness")
        self.assertEqual(ask("My legs are heavy after yesterday, should I still ride tomorrow?").cues, ("heavy",))

    def test_a_workout_request(self):
        a = ask("Can you design me a threshold bike workout for tomorrow? I have an hour")
        self.assertEqual((a.action, a.sport, a.kind, a.minutes, a.day), ("workout", "cycling", "threshold", 60, SUNDAY + timedelta(days=1)))
        self.assertEqual(ask("Design a workout for me").action, "workout")
        self.assertEqual(ask("Put a 60 minute sweet spot ride on Friday").day, date(2026, 11, 13))

    def test_their_own_workout_is_still_a_schedule_change(self):
        self.assertNotEqual(ask("Make my workout easier").action, "workout")
        self.assertEqual(ask("I can't train tomorrow").action, "block_day")
        self.assertEqual(ask("Only 30 minutes on Friday").action, "limit_day")

    def test_recovery_recent_progress_improve(self):
        self.assertEqual(ask("Give me a 15 minute recovery routine").action, "recovery")
        self.assertEqual(ask("What did I do last week?").period, "last_week")
        self.assertEqual(ask("How much have I trained this week?").period, "this_week")
        balanced = ask("Is my training balanced between swim, bike and run?")
        self.assertEqual((balanced.action, balanced.period, balanced.sport), ("recent", "month", None))
        self.assertEqual(ask("How's my running going?").sport, "running")
        improve = ask("How do I improve my FTP in 1 month?")
        self.assertEqual((improve.action, improve.sport, improve.weeks), ("improve", "cycling", 4))

    def test_triathlon_and_swimming(self):
        for text in ("I swam 3k this morning, does that count?", "Can you add a swim to my plan?", "Should I do brick workouts?",
                     "I have a sprint triathlon in 6 weeks, can you build me a plan?"):
            self.assertEqual(ask(text).action, "triathlon", text)

    def test_several_days_away_is_said_plainly(self):
        a = ask("I'm travelling Tuesday to Thursday")
        self.assertEqual(a.action, "none")
        self.assertEqual(a.suggestions, ("I can't train Tuesday", "I can't train Wednesday", "I can't train Thursday"))

    def test_an_easy_run_feeling_easy_is_a_question_not_a_request_for_more(self):
        self.assertNotEqual(ask("My run felt really easy, can I go harder next time?").action, "more")
        self.assertEqual(ask("I'm feeling great, can I do more this week?").action, "more")


class SwapTests(SimpleTestCase):
    def week(self):
        monday = date(2031, 3, 3)
        items = (plan_changes.Item(1, monday, "cycling", "ride_endurance", 90),
                 plan_changes.Item(2, monday + timedelta(days=1), "running", "run_easy", 45),
                 plan_changes.Item(3, monday + timedelta(days=4), "cycling", "ride_tempo", 75))
        return plan_changes.Week(today=monday, start=monday, end=monday + timedelta(days=6), items=items,
                                 usual_days=frozenset(range(7)), budget_minutes=300)

    def test_a_swap_keeps_the_day_and_says_what_it_costs(self):
        change = plan_changes.swap_session(self.week(), 1, "ride_threshold", 60)
        self.assertEqual(change.status, "ready")
        self.assertIn("2 hard sessions this week instead of 1", change.explanation)
        plan_changes.validate(self.week(), change)

    def test_a_swap_never_changes_sport(self):
        self.assertEqual(plan_changes.swap_session(self.week(), 2, "ride_threshold", 60).status, "not_possible")


def every_day():
    return {**SETUP_BODY, "days": [{"weekday": d, "time_of_day": "morning"} for d in range(7)], "recent_sessions_per_week": 5,
            "goals": [{"sport": "cycling", "role": "primary", "kind": "faster"}, {"sport": "running", "role": "secondary", "kind": "further"}],
            "weekly_minutes": 300}


@override_settings(COACH_PROVIDER="rules")
class ReplyTests(TestCase):
    def setUp(self):
        self.user = make_user("partner@example.com")
        Profile.objects.filter(user=self.user).update(display_name="Sam Rivers")
        self.client = client_for(self.user)
        put_setup(self.client, every_day())
        self.client.post("/api/plan/")
        self.today = timezone.now().date()

    def say(self, text):
        return post_json(self.client, "/api/coach/message/", {"text": text}).json()

    def sessions(self):
        return list(PlannedSession.objects.filter(owner=self.user, status="planned", date__gt=self.today,
                                                  date__lte=self.today + timedelta(days=13)).order_by("date"))

    def snapshot(self):
        return list(PlannedSession.objects.order_by("id").values_list("id", "date", "minutes", "template_key", "status"))

    def day_word(self, day):
        return day.strftime("%A") if (day - self.today).days > 1 else "tomorrow"

    def test_a_rest_day_is_named_and_recovery_offered(self):
        planned = {s.date for s in PlannedSession.objects.filter(owner=self.user)}
        rest = next((self.today + timedelta(days=n) for n in range(1, 7) if self.today + timedelta(days=n) not in planned), None)
        if rest is None:
            self.skipTest("this plan has no rest day this week")
        reply = self.say(f"I played soccer for 2 hours, should I rest {self.day_word(rest)}?")
        self.assertIn("rest day anyway, Sam", reply["reply"])
        self.assertIn("Show me the recovery routine", reply["suggestions"])
        self.assertIsNone(reply["proposal"])

    def test_a_hard_day_after_a_big_game_is_eased_only_with_approval(self):
        hard = next(s for s in self.sessions() if TEMPLATES[s.template_key].intensity == "hard")
        before = self.snapshot()
        reply = service.handle_message(self.user, "I played 2 hours of soccer, really intense. Should I still do tomorrow's session?",
                                       provider=RulesProvider(), today=hard.date - timedelta(days=1))
        self.assertEqual(reply["topic"], "readiness")
        self.assertIsNotNone(reply["proposal"])
        self.assertIn("without two hard days in a row", reply["reply"])
        self.assertEqual(self.snapshot(), before)

    def test_a_short_night_never_claims_a_second_session(self):
        hard = next(s for s in self.sessions() if TEMPLATES[s.template_key].intensity == "hard")
        reply = service.handle_message(self.user, "Slept maybe 4 hours, should I still train tomorrow?",
                                       provider=RulesProvider(), today=hard.date - timedelta(days=1))
        self.assertIn("without asking too much after a short night", reply["reply"])
        self.assertNotIn("two", reply["reply"])

    def test_a_hard_day_well_after_the_game_stays(self):
        hard = next(s for s in self.sessions() if TEMPLATES[s.template_key].intensity == "hard")
        reply = service.handle_message(self.user, f"I played 2 hours of soccer, really intense. Should I still do {hard.date.strftime('%A')}'s session?",
                                       provider=RulesProvider(), today=hard.date - timedelta(days=3))
        self.assertIsNone(reply["proposal"])
        self.assertIn("3 days away", reply["reply"])

    def test_an_easy_day_stays(self):
        easy = next(s for s in self.sessions() if TEMPLATES[s.template_key].intensity == "easy" and not TEMPLATES[s.template_key].is_long
                    and s.sport != "strength")
        reply = self.say(f"I went for a 40 minute easy hike, should I still go {self.day_word(easy.date)}?")
        self.assertIsNone(reply["proposal"])
        self.assertIn("is easy, so go ahead", reply["reply"])

    def test_how_am_i_doing_is_a_report_with_charts(self):
        Activity.objects.create(owner=self.user, sport="cycling", name="Ride", started_at=days_ago(3), source="manual", timer_seconds=3600)
        Activity.objects.create(owner=self.user, sport="swimming", name="Swim", started_at=days_ago(10), source="manual", timer_seconds=1800)
        reply = self.say("How am I doing?")
        self.assertEqual(reply["topic"], "progress")
        self.assertIn("Here's where you are, Sam.", reply["reply"])
        report = reply["report"]
        self.assertEqual({e["sport"] for e in report["volume"]["entries"]}, {"cycling", "swimming"})
        self.assertEqual(len(report["goals"]), 2)
        self.assertEqual(report["block"]["week"], 1)

    def test_a_designed_workout_swaps_in_only_with_approval(self):
        ride = next(s for s in self.sessions() if s.sport == "cycling")
        before = self.snapshot()
        reply = self.say(f"Design me a threshold bike workout for {self.day_word(ride.date)}, 60 minutes")
        self.assertEqual(reply["workout"]["template_key"], "ride_threshold")
        self.assertTrue(reply["workout"]["segments"])
        self.assertEqual(self.snapshot(), before)
        proposal = reply["proposal"]
        if ride.template_key != "ride_threshold":
            self.assertEqual(proposal["changes"][0]["kind"], "swapped")
            post_json(self.client, f"/api/coach/proposals/{proposal['id']}/approve/", {})
            ride.refresh_from_db()
            self.assertEqual((ride.template_key, ride.minutes), ("ride_threshold", 60))

    def test_a_workout_with_nothing_said_asks_what_kind(self):
        reply = self.say("Design a workout for me")
        self.assertIsNone(reply["workout"])
        self.assertIn("Design a hard bike workout, 60 minutes", reply["suggestions"])

    def test_recovery_is_fifteen_minutes_with_its_sources(self):
        reply = self.say("Give me a 15 minute recovery routine")
        self.assertEqual(sum(step["minutes"] for step in reply["routine"]["steps"]), 15)
        self.assertEqual({s["concept"] for s in reply["sources"]}, {"Recovering after a hard session"})

    def test_what_i_did_counts_real_activities(self):
        Activity.objects.create(owner=self.user, sport="running", name="Run", started_at=days_ago(0), source="manual", timer_seconds=1800)
        reply = self.say("How much have I trained this week?")
        self.assertIn("a run (30 min)", reply["reply"])

    def test_swims_count_but_never_reach_the_plan(self):
        reply = self.say("I swam 3k this morning, does that count?")
        self.assertIn("doesn't schedule swims", reply["reply"])
        self.assertIsNone(reply["proposal"])

    def test_improving_ftp_shows_a_session_and_its_evidence(self):
        reply = self.say("How do I improve my FTP in 1 month?")
        self.assertTrue(reply["reply"].startswith("A month is short, Sam"))
        self.assertIsNotNone(reply["workout"])
        self.assertIn("VO2max and short intervals", {s["concept"] for s in reply["sources"]})


class WordingTests(SimpleTestCase):
    def test_a_cue_reads_as_one_sentence(self):
        segments = [{"label": "Warm-up", "minutes": 10, "effort": 2, "cue": "Easy.", "target": None},
                    {"label": "Tempo", "minutes": 25, "effort": 3, "cue": "Steady and strong. Talking takes effort.", "target": None},
                    {"label": "Cool-down", "minutes": 10, "effort": 1, "cue": "Easy.", "target": None}]
        self.assertEqual(conversation._main_set(segments), "The main set is 25 minutes tempo (steady and strong, talking takes effort).")


class NoNameTests(SimpleTestCase):
    def test_a_name_is_worked_in_or_left_out(self):
        self.assertEqual(conversation._named("Tomorrow's a rest day anyway, so there's nothing to skip.", "Aryaman"),
                         "Tomorrow's a rest day anyway, Aryaman, so there's nothing to skip.")
        self.assertEqual(conversation._named("Here's a quick one.", None), "Here's a quick one.")

"""Am I moving toward my goals? Each measure against known numbers, and never a guess."""

from datetime import date, datetime, timedelta, timezone

from django.test import SimpleTestCase, TestCase

from training import goal_progress, running, strength
from training.exercises import EXERCISES
from training.goal_progress import Recorded
from training.models import Activity, StrengthSet
from training.tests.test_planner import SETUP_BODY, put_setup
from training.tests.test_planning_api import client_for, days_ago, make_user

TODAY = date(2026, 11, 4)


def ago(days):
    return TODAY - timedelta(days=days)


def run(activity_id, days, km, minutes, hr=145):
    return running.Run(activity_id, ago(days), "Run", km * 1000, minutes * 60, minutes * 60, hr)


def lift(days, *sets):
    day = ago(days)
    return strength.ExerciseSession(days, datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc), day, "Gym",
                                    tuple(strength.LoggedSet(w, r) for w, r in sets))


class PaceTests(SimpleTestCase):
    def _result(self, runs):
        return goal_progress.pace_at_effort(runs, today=TODAY, week_start=0, unit="km")

    def test_faster_at_the_same_heart_rate_is_improving(self):
        runs = [run(i, 70 - i * 10, 8, 48) for i in range(4)] + [run(10 + i, 30 - i * 10, 8, 44) for i in range(3)]
        result = self._result(runs)
        self.assertEqual(result["verdict"], "improving")
        self.assertTrue(result["change"].startswith("−"))
        self.assertTrue(result["lower_is_better"])
        self.assertIn("bpm", result["caption"])

    def test_no_heart_rate_says_so(self):
        result = self._result([run(1, 3, 8, 48, hr=None)])
        self.assertEqual(result["verdict"], "too_early")
        self.assertIsNone(result["value"])

    def test_curve_never_runs_past_the_data(self):
        result = self._result([run(i, 40 - i * 7, 8, 48) for i in range(3)])
        last_with_data = max(i for i, p in enumerate(result["points"]) if p["value"] is not None)
        self.assertTrue(all(p["trend"] is None for p in result["points"][last_with_data + 1:]))


class LongestTests(SimpleTestCase):
    def test_run_further_compares_four_week_periods(self):
        runs = [Recorded(ago(40), 60, 10_000), Recorded(ago(10), 75, 12_000)]
        result = goal_progress.longest_run(runs, today=TODAY, week_start=0, unit="km")
        self.assertEqual(result["verdict"], "improving")
        self.assertEqual(result["value"], "12.0 km")
        self.assertIn("+2", result["change"])

    def test_within_five_percent_is_holding(self):
        runs = [Recorded(ago(40), 60, 10_000), Recorded(ago(10), 60, 10_200)]
        self.assertEqual(goal_progress.longest_run(runs, today=TODAY, week_start=0, unit="km")["verdict"], "holding")

    def test_nothing_earlier_is_too_early(self):
        result = goal_progress.longest_run([Recorded(ago(10), 60, 10_000)], today=TODAY, week_start=0, unit="km")
        self.assertEqual(result["verdict"], "too_early")
        self.assertEqual(result["value"], "10.0 km")

    def test_a_ride_without_distance_still_counts_by_time(self):
        result = goal_progress.longest_ride([Recorded(ago(5), 95, None)], today=TODAY, week_start=0)
        self.assertEqual(result["value"], "1 h 35")


class MaintainTests(SimpleTestCase):
    def test_kept_up_is_maintained(self):
        rides = [Recorded(ago(40), 120), Recorded(ago(10), 100)]
        self.assertEqual(goal_progress.time_kept_up(rides, today=TODAY, week_start=0, noun="Riding")["verdict"], "maintained")

    def test_a_big_drop_is_slipping(self):
        rides = [Recorded(ago(40), 240), Recorded(ago(10), 60)]
        self.assertEqual(goal_progress.time_kept_up(rides, today=TODAY, week_start=0, noun="Riding")["verdict"], "slipping")

    def test_missing_isnt_zero(self):
        self.assertEqual(goal_progress.time_kept_up([], today=TODAY, week_start=0, noun="Riding")["verdict"], "too_early")

    def test_lift_at_the_same_reps(self):
        lifts = {"squat": [lift(30, (100, 5)), lift(3, (100, 5))]}
        result = goal_progress.lift_maintained(lifts, EXERCISES, today=TODAY, unit="kg")
        self.assertEqual((result["title"], result["value"], result["verdict"]), ("Squat · 5 reps", "100 kg", "maintained"))

    def test_a_lighter_lift_is_slipping(self):
        lifts = {"squat": [lift(30, (100, 5)), lift(3, (90, 5))]}
        self.assertEqual(goal_progress.lift_maintained(lifts, EXERCISES, today=TODAY, unit="kg")["verdict"], "slipping")


class StrengthTests(SimpleTestCase):
    def test_estimate_names_its_method_and_compares(self):
        lifts = {"squat": [lift(40, (100, 5)), lift(5, (110, 5))]}
        result = goal_progress.lift_strength(lifts, EXERCISES, today=TODAY, week_start=0, unit="kg")
        self.assertIn("estimated 1RM", result["title"])
        self.assertIn("Epley", result["definition"])
        self.assertEqual(result["verdict"], "improving")

    def test_no_lifts_is_honest(self):
        result = goal_progress.lift_strength({}, EXERCISES, today=TODAY, week_start=0, unit="kg")
        self.assertEqual(result["verdict"], "too_early")
        self.assertIsNone(result["value"])

    def test_the_most_logged_lift_is_chosen(self):
        lifts = {"squat": [lift(5, (100, 5))], "row": [lift(3, (60, 8)), lift(6, (60, 8))]}
        self.assertTrue(goal_progress.lift_strength(lifts, EXERCISES, today=TODAY, week_start=0, unit="kg")["title"].startswith("Row"))

    def test_bodyweight_only_counts_reps(self):
        lifts = {"pull_up": [lift(40, (0, 6)), lift(5, (0, 8))]}
        result = goal_progress.lift_strength(lifts, EXERCISES, today=TODAY, week_start=0, unit="kg")
        self.assertEqual((result["value"], result["verdict"]), ("8 reps", "improving"))


class InsightTests(SimpleTestCase):
    def _goal(self, **fields):
        return {"title": "Longest run", "goal_label": "Run further", "value": "13.9 km", "change": "−1.1 km", "verdict": "slipping", **fields}

    def test_each_verdict_reads_plainly_and_stays_short(self):
        for fields, expected in (({}, "Longest run is slipping: 13.9 km, −1.1 km."),
                                 ({"verdict": "improving", "change": "+2 km"}, "Longest run is improving: 13.9 km, +2 km."),
                                 ({"verdict": "holding", "change": "Same"}, "Longest run is holding at 13.9 km."),
                                 ({"verdict": "maintained", "change": None}, "Longest run is maintained at 13.9 km."),
                                 ({"verdict": "too_early", "change": None}, "Longest run is 13.9 km so far. It's too early to call a trend."),
                                 ({"verdict": "too_early", "value": None, "change": None}, "Nothing recorded yet for run further. Your next sessions start this chart.")):
            text = goal_progress.insight(self._goal(**fields))
            self.assertEqual(text, expected)
            self.assertLess(len(text.split()), 20)

    def test_the_longest_titles_stay_under_twenty_words(self):
        text = goal_progress.insight(self._goal(title="Power at zone 2 heart rate", value="148 W", change="+12 W", verdict="improving"))
        self.assertLess(len(text.split()), 20)


class GoalsApiTests(TestCase):
    def setUp(self):
        self.user = make_user("goals-progress@example.com")
        self.client = client_for(self.user)

    def test_no_goals_yet(self):
        self.assertEqual(self.client.get("/api/progress/goals/").json()["status"], "no_goals")

    def test_goals_come_most_important_first_with_a_block(self):
        Activity.objects.create(owner=self.user, sport="running", name="Run", started_at=days_ago(2), source="manual", timer_seconds=3600, distance_m=10000)
        gym = Activity.objects.create(owner=self.user, sport="strength", name="Gym", started_at=days_ago(3), source="manual")
        StrengthSet.objects.create(activity=gym, position=0, exercise="squat", weight_kg=100, reps=5)
        put_setup(self.client, SETUP_BODY)
        self.client.post("/api/plan/")
        payload = self.client.get("/api/progress/goals/").json()
        self.assertEqual(payload["status"], "ready")
        self.assertEqual([g["role"] for g in payload["goals"]], ["primary", "secondary"])
        self.assertEqual(payload["goals"][0]["role_label"], "PRIMARY GOAL · RUNNING")
        self.assertEqual(payload["block"]["of"], len(payload["block"]["weeks"]))
        self.assertTrue(any(w["current"] for w in payload["block"]["weeks"]))

    def test_other_athletes_data_never_counts(self):
        other = make_user("someone-else@example.com")
        Activity.objects.create(owner=other, sport="running", name="Theirs", started_at=days_ago(2), source="manual", timer_seconds=3600, distance_m=42000)
        put_setup(self.client, SETUP_BODY)
        payload = self.client.get("/api/progress/goals/").json()
        self.assertIsNone(payload["goals"][0]["value"])

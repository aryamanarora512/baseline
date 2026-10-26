"""Weightlifting progress calculations (pure functions, no database)."""

from datetime import date, datetime, timezone

from django.test import SimpleTestCase

from training import strength
from training.exercises import EXERCISES
from training.strength import ExerciseSession, LoggedSet

SQUAT = EXERCISES["squat"]
PULL_UP = EXERCISES["pull_up"]
PRESS = EXERCISES["shoulder_press"]
TODAY = date(2026, 10, 26)


def lb(value):
    return strength.to_kg(value, "lb")


def session(day: date, *sets, activity_id=None):
    return ExerciseSession(
        activity_id=activity_id or day.toordinal(),
        started_at=datetime(day.year, day.month, day.day, 18, tzinfo=timezone.utc),
        local_date=day, name="Evening lift",
        sets=tuple(LoggedSet(weight, reps) for weight, reps in sets),
    )


class UnitTests(SimpleTestCase):
    def test_pounds_round_trip_exactly_for_display(self):
        self.assertEqual(strength.format_weight(lb(135), "lb"), "135 lb")
        self.assertEqual(strength.format_weight(lb(132.5), "lb"), "132.5 lb")
        self.assertEqual(strength.format_weight(61.25, "kg"), "61.2 kg")
        self.assertEqual(strength.format_weight(lb(1000), "lb"), "1,000 lb")


class EstimatedMaxTests(SimpleTestCase):
    def test_epley_formula(self):
        self.assertAlmostEqual(strength.estimated_one_rep_max(100, 5), 100 * (1 + 5 / 30))
        self.assertAlmostEqual(strength.estimated_one_rep_max(100, 10), 100 * (1 + 10 / 30))

    def test_a_single_is_the_weight_itself(self):
        self.assertEqual(strength.estimated_one_rep_max(140, 1), 140)

    def test_no_estimate_above_ten_reps_or_without_load(self):
        self.assertIsNone(strength.estimated_one_rep_max(60, 11))
        self.assertIsNone(strength.estimated_one_rep_max(0, 5))

    def test_session_value_is_the_best_set_not_the_heaviest(self):
        # 100 × 8 (est. 126.7) beats 110 × 2 (est. 117.3).
        sets = (LoggedSet(110, 2), LoggedSet(100, 8))
        self.assertAlmostEqual(strength.E1RM.value(sets), 100 * (1 + 8 / 30))
        self.assertEqual(strength.HEAVIEST.value(sets), 110)

    def test_volume_adds_weight_times_reps(self):
        self.assertEqual(strength.VOLUME.value((LoggedSet(100, 5), LoggedSet(80, 10))), 1300)


class MetricChoiceTests(SimpleTestCase):
    def test_loaded_exercises_default_to_estimated_max(self):
        self.assertEqual([m.key for m in strength.metrics_for(SQUAT)], ["e1rm", "heaviest", "volume"])

    def test_bodyweight_exercises_have_no_estimated_max(self):
        # It would need body weight, which stays on the phone.
        self.assertEqual([m.key for m in strength.metrics_for(PULL_UP)], ["most_reps", "total_reps", "heaviest"])
        self.assertIsNone(strength.metric_for(PULL_UP, "e1rm"))

    def test_bodyweight_sets_are_labelled_by_added_load(self):
        self.assertEqual(strength.set_label(LoggedSet(0, 12), PULL_UP, "lb"), "Body weight × 12")
        self.assertEqual(strength.set_label(LoggedSet(lb(25), 6), PULL_UP, "lb"), "+25 lb × 6")


class ExerciseProgressTests(SimpleTestCase):
    def build(self, sessions, metric_key=None, range_key="3m", exercise=SQUAT, unit="lb"):
        metric = strength.metric_for(exercise, metric_key)
        return strength.build_exercise_progress(exercise, sessions, metric, range_key, TODAY, unit)

    def test_points_in_order_with_change_and_best(self):
        result = self.build([
            session(date(2026, 10, 20), (lb(185), 5)),
            session(date(2026, 9, 1), (lb(165), 5)),
            session(date(2026, 10, 6), (lb(195), 3), (lb(175), 5)),
        ], "heaviest")
        self.assertEqual([p["date"] for p in result["points"]], ["2026-09-01", "2026-10-06", "2026-10-20"])
        self.assertEqual([p["value"] for p in result["points"]], [165, 195, 185])
        self.assertEqual(result["headline"]["display"], "185 lb")
        self.assertEqual(result["headline"]["change"], "Up 20 lb from Sep 1")
        self.assertEqual(result["headline"]["best"], "Best in the last 3 months: 195 lb on Oct 6")
        self.assertEqual(result["history"][0]["date"], "2026-10-20")  # newest first
        self.assertEqual(result["points"][1]["sets"], ["195 lb × 3", "175 lb × 5"])

    def test_latest_best_is_not_repeated(self):
        result = self.build([session(date(2026, 10, 1), (100, 5)), session(date(2026, 10, 8), (110, 5))], "heaviest")
        self.assertEqual(result["headline"]["best"], "Your best in the last 3 months.")

    def test_range_excludes_older_sessions(self):
        result = self.build([session(date(2026, 5, 1), (100, 5)), session(date(2026, 10, 1), (100, 5))], range_key="1m")
        self.assertEqual(len(result["points"]), 1)
        self.assertTrue(result["has_sessions"])

    def test_session_without_an_estimate_is_disclosed_not_zero(self):
        result = self.build([session(date(2026, 10, 1), (100, 5)), session(date(2026, 10, 8), (60, 15))])
        missing = result["points"][1]
        self.assertIsNone(missing["value"])
        self.assertIn("more than 10 reps", missing["missing_reason"])
        self.assertIn("1 session in this range has no value", result["disclosures"][0])
        self.assertIsNone(result["headline"]["change"])  # only one session has a value

    def test_one_session_has_no_change_or_best(self):
        result = self.build([session(date(2026, 10, 1), (100, 5))])
        self.assertIsNone(result["headline"]["change"])
        self.assertIsNone(result["headline"]["best"])

    def test_dumbbell_weights_are_disclosed_as_per_dumbbell(self):
        result = self.build([session(date(2026, 10, 1), (lb(40), 8))], exercise=PRESS)
        self.assertIn("Weights are per dumbbell.", result["disclosures"])

    def test_most_reps_counts_only_body_weight_sets(self):
        result = self.build([
            session(date(2026, 10, 1), (0, 10), (lb(10), 6)),
            session(date(2026, 10, 8), (lb(15), 5)),  # weighted only: not comparable
        ], exercise=PULL_UP)
        self.assertEqual([p["value"] for p in result["points"]], [10, None])
        self.assertIn("added weight", result["points"][1]["missing_reason"])
        heaviest = self.build([session(date(2026, 10, 8), (lb(15), 5))], "heaviest", exercise=PULL_UP)
        self.assertEqual(heaviest["headline"]["display"], "15 lb")

    def test_added_weight_metric_unavailable_without_added_weight(self):
        result = self.build([session(date(2026, 10, 1), (0, 10), (0, 8))], exercise=PULL_UP)
        availability = {m["key"]: m["available"] for m in result["metrics"]}
        self.assertEqual(availability, {"most_reps": True, "total_reps": True, "heaviest": False})
        self.assertEqual(result["headline"]["display"], "10 reps")

    def test_empty_history(self):
        result = self.build([])
        self.assertFalse(result["has_sessions"])
        self.assertIsNone(result["headline"])


class OverviewTests(SimpleTestCase):
    def test_most_recently_trained_first_with_sparkline(self):
        overview = strength.build_overview({
            "squat": [session(date(2026, 10, 1), (100, 5)), session(date(2026, 10, 8), (105, 5))],
            "pull_up": [session(date(2026, 10, 20), (0, 9))],
        }, "kg")
        self.assertEqual([row["exercise"]["key"] for row in overview["exercises"]], ["pull_up", "squat"])
        squat = overview["exercises"][1]
        self.assertEqual(squat["sessions"], 2)
        self.assertEqual(squat["sparkline"], [round(100 * (1 + 5 / 30), 2), 122.5])
        self.assertEqual(squat["latest"], "122.5 kg")
        self.assertEqual(squat["last_sets"], ["105 kg × 5"])

"""The planning rules, scenario by scenario (no database needed)."""

from datetime import date, timedelta

from django.test import SimpleTestCase

from training import ride_analysis as ra
from training.next_workout import RideFacts, classify, recommend
from training.workouts import WORKOUTS, estimate, payload

TODAY = date(2026, 10, 22)  # a Thursday


def ride(days_ago: int, category: str, name: str = "Ride", ident: int | None = None) -> RideFacts:
    return RideFacts(ident or days_ago + 1, name, TODAY - timedelta(days=days_ago), 3600, category, "power", 0.7, "test")


def summary_for(watts: list[float], hr: list[float] | None = None) -> dict:
    return ra.summarise(list(range(len(watts))), watts, hr, None)


class ClassificationTests(SimpleTestCase):
    def test_power_categories(self):
        ftp = 250
        cases = {
            "recovery": [125] * 1800,
            "endurance": [170] * 3600,
            "sweet_spot": [215] * 3600,
            "threshold": [150] * 600 + [245] * 1200 + [150] * 600,
            "vo2max": ([290] * 180 + [120] * 180) * 5,
        }
        for expected, watts in cases.items():
            with self.subTest(expected=expected):
                category, basis, _, _ = classify(summary_for(watts), ftp, None, len(watts))
                self.assertEqual((category, basis), (expected, "power"))

    def test_heart_rate_is_used_without_power_and_unknown_stays_unknown(self):
        hr_only = ra.summarise(list(range(3600)), None, [150] * 3600, None)
        self.assertEqual(classify(hr_only, 250, 170, 3600)[:2], ("sweet_spot", "heart rate"))  # 88% of threshold
        category, basis, _, why = classify(hr_only, 250, None, 3600)
        self.assertEqual((category, basis), ("unknown", "none"))
        self.assertIn("threshold heart rate", why)
        self.assertEqual(classify(None, 250, 170, 3600)[0], "unknown")

    def test_power_without_ftp_is_unknown(self):
        category, _, _, why = classify(summary_for([200] * 3600), None, None, 3600)
        self.assertEqual(category, "unknown")
        self.assertIn("no FTP", why)


class RuleTests(SimpleTestCase):
    def test_sparse_history_suggests_endurance_not_intensity(self):
        decision = recommend([ride(3, "threshold")], TODAY)
        self.assertEqual((decision.rule_id, decision.workout_key), ("build-history", "endurance_60"))
        self.assertEqual(decision.support["level"], "insufficient")

    def test_after_a_threshold_session_comes_an_easy_ride(self):
        # The example from the brief: a threshold session yesterday → zone 2 / recovery today.
        decision = recommend([ride(1, "threshold", "Threshold 2 × 15"), ride(3, "endurance"), ride(5, "endurance")], TODAY)
        self.assertEqual((decision.rule_id, decision.workout_key), ("after-hard-session", "endurance_60"))
        self.assertIn("Threshold 2 × 15 yesterday", decision.headline)
        today_hard = recommend([ride(0, "vo2max"), ride(3, "endurance"), ride(5, "endurance")], TODAY)
        self.assertEqual(today_hard.workout_key, "recovery_30")

    def test_two_hard_sessions_in_three_days_means_recovery(self):
        decision = recommend([ride(0, "endurance"), ride(1, "threshold"), ride(2, "vo2max"), ride(6, "endurance")], TODAY)
        self.assertEqual((decision.rule_id, decision.workout_key), ("two-hard-sessions", "recovery_30"))

    def test_quality_session_rotates_to_the_least_recent_type(self):
        rides = [ride(1, "endurance"), ride(3, "endurance"), ride(4, "threshold"), ride(8, "endurance"), ride(11, "sweet_spot")]
        decision = recommend(rides, TODAY)
        self.assertEqual(decision.rule_id, "quality-due")
        self.assertEqual(decision.workout_key, "forty_twenty")  # VO2max: never done
        self.assertIn("VO2max is the one you've done least recently", decision.reasons[0].replace("vo2max", "VO2max"))
        self.assertTrue(all(key in WORKOUTS or key == "rest" for key, _ in decision.alternatives))

    def test_easy_day_between_hard_sessions(self):
        decision = recommend([ride(0, "endurance"), ride(1, "threshold"), ride(4, "endurance")], TODAY)
        self.assertEqual((decision.rule_id, decision.workout_key), ("between-hard-sessions", "endurance_60"))

    def test_unknown_last_ride_is_handled_cautiously_and_disclosed(self):
        decision = recommend([ride(1, "unknown"), ride(3, "endurance"), ride(5, "endurance")], TODAY)
        self.assertEqual(decision.rule_id, "unknown-last-ride")
        self.assertTrue(any("unknown" in limit for limit in decision.limits))

    def test_long_break_eases_back_in(self):
        decision = recommend([ride(9, "threshold"), ride(12, "endurance")], TODAY)
        self.assertEqual(decision.rule_id, "returning")  # last ride 9 days ago, even though it was hard
        decision = recommend([ride(16, "endurance"), ride(20, "endurance")], TODAY)
        self.assertEqual(decision.rule_id, "build-history")  # nothing in the last 14 days
        decision = recommend([ride(8, "endurance"), ride(10, "endurance"), ride(12, "endurance")], TODAY)
        self.assertEqual((decision.rule_id, decision.workout_key), ("returning", "endurance_60"))

    def test_future_rides_are_ignored_and_limits_are_always_present(self):
        decision = recommend([ride(-1, "threshold"), ride(2, "endurance"), ride(4, "endurance")], TODAY)
        self.assertNotIn(TODAY + timedelta(days=1), [r.local_date for r in decision.evidence])
        self.assertTrue(any("coach" in limit for limit in decision.limits))


class WorkoutTests(SimpleTestCase):
    def test_steady_workout_estimate_matches_hand_calculation(self):
        intensity, load = estimate(WORKOUTS["recovery_30"])
        self.assertAlmostEqual(intensity, 0.50)
        self.assertAlmostEqual(load, 0.5 * 0.5 ** 2 * 100)  # 30 min at 50% → 12.5

    def test_forty_twenty_structure_and_payload(self):
        workout = WORKOUTS["forty_twenty"]
        on = [s for s in workout.steps if s.label == "40 s on"]
        self.assertEqual(len(on), 24)
        data = payload(workout, 285)
        self.assertEqual(data["steps"][0]["watts"], "142–200 W")  # 50→70% of 285
        self.assertIn("8 × (40 s at 120%, 20 s at 50%)", data["outline"])
        self.assertGreater(data["planned_intensity"], 0.8)
        self.assertIsNone(payload(workout, None)["steps"][0]["watts"])

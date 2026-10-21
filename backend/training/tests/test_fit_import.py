"""FIT parsing against synthetic files written with Garmin's encoder."""

from datetime import datetime, timezone

from django.test import SimpleTestCase

from training.fit_import import MAX_FIT_BYTES, FitImportError, parse_fit
from training.fixtures import YARD, FitBuilder, single

START = datetime(2026, 10, 6, 12, 0, tzinfo=timezone.utc)


class PoolSwimTests(SimpleTestCase):
    def test_rest_and_drills_are_excluded_from_active_time_but_drills_count_as_distance(self):
        data = single("pool_swim", START, 25, "yd", [("swim", 20, 4), ("rest", 60), ("drill", 30, 2), ("swim", 22, 4)])
        swim = parse_fit(data).sessions[0]
        self.assertEqual(swim.environment, "pool")
        self.assertEqual(swim.pool_length_unit, "yd")
        self.assertAlmostEqual(swim.distance_m, 10 * 25 * YARD)  # all 10 active lengths, drills included
        self.assertAlmostEqual(swim.pace_distance_m, 8 * 25 * YARD)  # 8 freestyle lengths
        self.assertEqual(swim.active_swim_seconds, 4 * 20 + 4 * 22)  # no rest, no drills
        self.assertEqual(swim.timer_seconds, 80 + 60 + 60 + 88)  # the timer ran through the rest
        self.assertIn("lengths_excluded_from_pace", swim.quality_flags)

    def test_open_water_has_no_active_pace(self):
        swim = parse_fit(single("open_water", START, 30, 1500)).sessions[0]
        self.assertEqual(swim.environment, "open_water")
        self.assertIsNone(swim.active_swim_seconds)
        self.assertIn("no_length_data", swim.quality_flags)


class SessionTests(SimpleTestCase):
    def test_ride_fields_and_settings(self):
        ride = parse_fit(single("ride", START, 60, 30, ascent_m=420, paused_minutes=5)).sessions[0]
        self.assertEqual((ride.sport, ride.environment, ride.is_virtual), ("cycling", "outdoor", False))
        self.assertEqual((ride.timer_seconds, ride.elapsed_seconds), (3600, 3900))
        self.assertEqual((ride.distance_m, ride.elevation_gain_m), (30000, 420))
        self.assertEqual(ride.started_at, START)

        virtual = parse_fit(single("ride", START, 60, 30, sub_sport="virtual_activity")).sessions[0]
        self.assertEqual((virtual.environment, virtual.is_virtual), ("indoor", True))
        unknown = parse_fit(single("ride", START, 60, 30, sub_sport="generic")).sessions[0]
        self.assertEqual(unknown.environment, "")  # unknown stays unknown

    def test_missing_timer_time_is_flagged_not_filled_in(self):
        ride = parse_fit(single("ride", START, 60, 30, timer=False)).sessions[0]
        self.assertIsNone(ride.timer_seconds)
        self.assertEqual(ride.elapsed_seconds, 3600)
        self.assertIn("elapsed_time_only", ride.quality_flags)

    def test_multisport_file_yields_each_leg_including_transitions(self):
        b = FitBuilder(created=START)
        t = b.open_water(START, 30, 1500)
        t = b.transition(t, 120)
        b.ride(t, 60, 30)
        parsed = parse_fit(b.to_bytes())
        self.assertEqual([s.sport for s in parsed.sessions], ["swimming", "transition", "cycling"])

    def test_unsupported_sessions_are_skipped_with_a_reason(self):
        b = FitBuilder(created=START)
        b.ride(START, 60, 30)
        b._session(START, "walking", "generic", 600, 600)
        parsed = parse_fit(b.to_bytes())
        self.assertEqual(len(parsed.sessions), 1)
        self.assertIn("walking", parsed.skipped[0])


class RejectionTests(SimpleTestCase):
    def test_damaged_file_is_rejected(self):
        data = bytearray(single("ride", START, 60, 30))
        data[30] ^= 0xFF
        with self.assertRaisesMessage(FitImportError, "checksum"):
            parse_fit(bytes(data))

    def test_non_fit_and_oversized_files_are_rejected(self):
        with self.assertRaisesMessage(FitImportError, "isn't a FIT file"):
            parse_fit(b"<gpx>not a fit file</gpx>")
        with self.assertRaisesMessage(FitImportError, "larger than 10 MB"):
            parse_fit(b"\0" * (MAX_FIT_BYTES + 1))

"""Hand-checkable cases for ride analysis: pauses, missing data, and the formulas."""

from django.test import SimpleTestCase

from training import ride_analysis as ra


def steady(seconds: int, watts: float, start: int = 0):
    return list(range(start, start + seconds)), [watts] * seconds


class ResampleTests(SimpleTestCase):
    def test_dropped_sample_is_held_but_a_pause_starts_a_new_segment(self):
        offsets = [0, 1, 3, 4, 20, 21]  # 2 is dropped; 4 → 20 is a pause
        segments = ra.resample(offsets, [100, 110, 130, 140, 200, 210])
        self.assertEqual([s.start for s in segments], [0, 20])
        self.assertEqual(segments[0].values, [100, 110, 110, 130, 140])  # second 2 holds 110
        self.assertEqual(segments[1].values, [200, 210])
        self.assertEqual(ra.recorded_seconds(segments), 7)  # the 15-second pause isn't counted

    def test_missing_is_not_zero_and_zero_is_real(self):
        # A one-second dropout is held; a recorded 0 W is a real zero.
        segments = ra.resample([0, 1, 2, 3], [200, None, 0, 200])
        self.assertEqual(ra.known(segments), [200, 200, 0, 200])
        # A dropout longer than 5 s becomes missing after 5 s, and missing never counts as zero.
        long_gap = ra.resample(list(range(12)), [200] + [None] * 10 + [100])
        self.assertEqual(long_gap[0].values, [200] * 6 + [None] * 5 + [100])
        self.assertAlmostEqual(ra.average(long_gap), (6 * 200 + 100) / 7)

    def test_irregular_timestamps_are_time_weighted(self):
        # 100 W for 9 seconds (one sample, held) then 300 W for 1 second: 120 W, not 200 W.
        segments = ra.resample([0, 1, 4, 9, 10], [100, 100, 100, 100, 300])
        self.assertEqual(len(segments[0].values), 11)
        self.assertAlmostEqual(ra.average(segments), (10 * 100 + 300) / 11)


class PowerMetricTests(SimpleTestCase):
    def test_weighted_power_of_a_steady_ride_equals_its_power(self):
        segments = ra.resample(*steady(600, 220))
        self.assertAlmostEqual(ra.weighted_power(segments), 220)

    def test_weighted_power_rewards_variability(self):
        # Alternating 60 s at 300 W and 60 s at 100 W: average 200 W, weighted well above it.
        values = ([300] * 60 + [100] * 60) * 10
        segments = ra.resample(list(range(len(values))), values)
        self.assertAlmostEqual(ra.average(segments), 200)
        self.assertGreater(ra.weighted_power(segments), 230)

    def test_no_rolling_window_spans_a_pause_or_a_missing_second(self):
        # Two 20-second efforts at 400 W separated by a pause: no 30-second window exists.
        offsets = list(range(0, 20)) + list(range(100, 120))
        segments = ra.resample(offsets, [400] * 40)
        self.assertIsNone(ra.peak(segments, 30))
        self.assertIsNone(ra.weighted_power(segments))
        self.assertEqual(ra.peak(segments, 20), 400)
        # A 10-second sensor dropout inside a 50-second effort leaves no complete 30-second window.
        with_gap = ra.resample(list(range(50)), [400] * 20 + [None] * 10 + [400] * 20)
        self.assertIsNone(ra.peak(with_gap, 30))
        # A one-second dropout is held, so the window survives.
        brief = ra.resample(list(range(40)), [400] * 20 + [None] + [400] * 19)
        self.assertEqual(ra.peak(brief, 30), 400)

    def test_intensity_and_load(self):
        self.assertEqual(ra.load(3600, 250, 250), 100)  # one hour at FTP
        self.assertAlmostEqual(ra.load(5400, 175, 250), 1.5 * 0.7 ** 2 * 100)
        self.assertAlmostEqual(ra.intensity(225, 250), 0.9)

    def test_zone_times_come_from_the_histogram_for_any_ftp(self):
        offsets, _ = steady(300, 0)
        values = [130] * 100 + [240] * 100 + [400] * 100
        hist = ra.histogram(ra.resample(offsets, values))
        zones = {z["zone"]: z["seconds"] for z in ra.zone_seconds(hist, 250, ra.POWER_ZONES)}
        # 130/250 = 0.52 → Z1; 240/250 = 0.96 → Z4; 400/250 = 1.60 → Z7
        self.assertEqual((zones[1], zones[4], zones[7]), (100, 100, 100))
        rezoned = {z["zone"]: z["seconds"] for z in ra.zone_seconds(hist, 300, ra.POWER_ZONES)}
        # With FTP 300: 0.43 → Z1, 0.80 → Z3, 1.33 → Z6
        self.assertEqual((rezoned[1], rezoned[3], rezoned[6]), (100, 100, 100))


class DecouplingTests(SimpleTestCase):
    def test_heart_rate_drift_at_steady_power(self):
        n = 3600
        offsets = list(range(n))
        power = [200] * n
        hr = [140] * (n // 2) + [147] * (n // 2)  # 5% higher in the second half
        summary = ra.summarise(offsets, power, hr, None)
        self.assertTrue(summary["decoupling"]["available"])
        self.assertAlmostEqual(summary["decoupling"]["percent"], (1 - 140 / 147) * 100, places=6)

    def test_not_reported_for_short_or_variable_rides(self):
        short = ra.summarise(list(range(1200)), [200] * 1200, [140] * 1200, None)
        self.assertFalse(short["decoupling"]["available"])
        values = ([400] * 30 + [100] * 30) * 60
        intervals = ra.summarise(list(range(len(values))), values, [150] * len(values), None)
        self.assertFalse(intervals["decoupling"]["available"])
        self.assertIn("variable", intervals["decoupling"]["reason"])
        # A structured threshold session (2 × 15 min with recoveries) isn't steady enough either.
        from training.workouts import WORKOUTS
        threshold = [f * 250 for f in WORKOUTS["threshold_2x15"].fractions()]
        session = ra.summarise(list(range(len(threshold))), threshold, [150] * len(threshold), None)
        self.assertFalse(session["decoupling"]["available"])


class SummaryAndChartTests(SimpleTestCase):
    def test_summary_without_power_keeps_heart_rate(self):
        summary = ra.summarise(list(range(600)), None, [130] * 600, [0] * 100 + [90] * 500)
        self.assertIsNone(summary["power"])
        self.assertEqual(summary["heart_rate"]["average"], 130)
        self.assertEqual(summary["cadence"]["average_pedalling"], 90)  # coasting excluded
        self.assertFalse(summary["decoupling"]["available"])

    def test_chart_series_is_bounded_and_breaks_at_pauses(self):
        offsets = list(range(0, 3000)) + list(range(3600, 7200))
        values = [200] * len(offsets)
        series = ra.chart_series(offsets, {"power": values}, max_points=600)
        self.assertLessEqual(len(series["t"]), 610)
        self.assertEqual(sorted(set(series["segment"])), [0, 1])
        self.assertTrue(all(v == 200 for v in series["power"]))

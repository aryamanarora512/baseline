"""Power by heart-rate zone week by week, the FTP estimate, the zone 2 target, and tips."""

from datetime import date, datetime, timedelta, timezone

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase

from training import cycling_trend, ftp_estimate, ride_analysis
from training.tests.test_planning_api import client_for, days_ago, make_user, post_json, ride_file

TODAY = date(2026, 11, 4)  # a Wednesday
THIS_WEEK = date(2026, 11, 2)
THRESHOLD = 170  # zone 2 is 117–142 bpm, zone 3+ is 143 and above


def ride(day, *, minutes=60, watts=150, bpm=130, weighted=None, category="endurance", ride_id=None, best_20min=None):
    seconds = minutes * 60
    return cycling_trend.Ride(ride_id or day.toordinal(), day, "Ride", minutes, best_20min, weighted or watts, seconds,
                              {bpm: (seconds, seconds * watts)}, category)


def build(rides, range_key="3m", threshold_hr=THRESHOLD, ftp_history=()):
    return cycling_trend.build_trend(rides, today=TODAY, range_key=range_key, week_start=0, threshold_hr=threshold_hr,
                                     ftp_history=list(ftp_history))


def series(result, key):
    return next(s for s in result["series"] if s["key"] == key)


def point(result, key, week):
    return next(p for p in series(result, key)["points"] if p["start"] == week.isoformat())


def weeks_ago(n, day=1):
    return THIS_WEEK - timedelta(weeks=n) + timedelta(days=day)


class PowerByHeartRateTests(SimpleTestCase):
    def test_pedalling_seconds_only(self):
        offsets = list(range(6))
        power = ride_analysis.resample(offsets, [100, 200, 0, 300, 300, 300])
        hr = ride_analysis.resample(offsets, [120, 120, 120, 130, 130, 130])
        bins = ride_analysis.power_by_heart_rate(power, hr)
        self.assertEqual(bins, {"120": [2, 300.0], "130": [3, 900.0]})  # the 0 W second isn't pedalling

    def test_summary_has_bins_only_with_both_channels(self):
        offsets = list(range(120))
        both = ride_analysis.summarise(offsets, [200] * 120, [140] * 120, None)
        self.assertEqual(both["power_by_hr"], {"140": [120, 24000.0]})
        self.assertEqual(ride_analysis.summarise(offsets, [200] * 120, None, None)["power_by_hr"], {})


class WeeklySeriesTests(SimpleTestCase):
    def test_a_week_pools_by_time_not_by_ride(self):
        week = weeks_ago(1)
        result = build([ride(week, minutes=60, watts=200), ride(week + timedelta(days=1), minutes=30, watts=100)])
        self.assertAlmostEqual(point(result, "zone2", weeks_ago(1, 0))["value"], 166.7, places=1)

    def test_zones_stay_separate(self):
        result = build([ride(weeks_ago(1), watts=150, bpm=130), ride(weeks_ago(1, 2), watts=240, bpm=150)])
        monday = weeks_ago(1, 0)
        self.assertEqual((point(result, "zone2", monday)["value"], point(result, "zone3", monday)["value"]), (150, 240))

    def test_zone_edges_match_the_heart_rate_zones(self):
        # 69% and 84% of 170 are 117.3 and 142.8.
        edges = [ride(weeks_ago(1, d), bpm=bpm, watts=watts) for d, (bpm, watts) in enumerate([(117, 100), (118, 150), (142, 150), (143, 300)])]
        monday = weeks_ago(1, 0)
        result = build(edges)
        self.assertEqual(point(result, "zone2", monday)["value"], 150)  # 117 bpm is below zone 2
        self.assertEqual(point(result, "zone3", monday)["value"], 300)

    def test_weighted_power_pools_by_the_fourth_power(self):
        result = build([ride(weeks_ago(1), weighted=200), ride(weeks_ago(1, 2), weighted=300)])
        expected = ((200 ** 4 + 300 ** 4) / 2) ** 0.25
        self.assertAlmostEqual(point(result, "weighted", weeks_ago(1, 0))["value"], expected, places=1)

    def test_too_little_time_has_no_value_not_zero(self):
        result = build([ride(weeks_ago(1), minutes=5, bpm=130), ride(weeks_ago(2), minutes=5, bpm=150)])
        self.assertIsNone(point(result, "zone2", weeks_ago(1, 0))["value"])
        self.assertEqual(point(result, "zone3", weeks_ago(2, 0))["value"], 150)  # 5 minutes is enough at zone 3+

    def test_without_threshold_heart_rate_only_weighted_is_available(self):
        result = build([ride(weeks_ago(1))], threshold_hr=None)
        self.assertFalse(series(result, "zone2")["available"])
        self.assertEqual(series(result, "zone2")["reason"], "Needs your threshold heart rate.")
        self.assertTrue(series(result, "weighted")["available"])
        self.assertIn("threshold heart rate", result["prompt"])

    def test_rides_are_listed_under_their_week(self):
        result = build([ride(weeks_ago(1), ride_id=7)])
        week = next(w for w in result["weeks"] if w["start"] == weeks_ago(1, 0).isoformat())
        self.assertEqual([r["activity_id"] for r in week["rides"]], [7])
        self.assertTrue(result["weeks"][-1]["in_progress"])


class SmoothingTests(SimpleTestCase):
    def test_constant_power_stays_constant(self):
        result = build([ride(weeks_ago(w), watts=180) for w in range(8)])
        self.assertTrue(all(abs(p["trend"] - 180) < 0.01 for p in series(result, "zone2")["points"] if p["trend"]))

    def test_a_spike_is_softened_but_the_real_number_is_kept(self):
        result = build([ride(weeks_ago(w), watts=260 if w == 4 else 200) for w in range(9)])
        spike = point(result, "zone2", weeks_ago(4, 0))
        beside = point(result, "zone2", weeks_ago(3, 0))
        self.assertEqual(spike["value"], 260)
        self.assertLess(spike["trend"], 240)
        self.assertGreater(beside["trend"], 200)

    def test_longer_weeks_count_for_more(self):
        result = build([ride(weeks_ago(2), minutes=240, watts=200), ride(weeks_ago(1), minutes=15, watts=100)])
        self.assertGreater(point(result, "zone2", weeks_ago(1, 0))["trend"], 150)

    def test_never_extends_past_the_data(self):
        result = build([ride(weeks_ago(w)) for w in (6, 5, 4)])
        self.assertIsNone(point(result, "zone2", weeks_ago(7, 0))["trend"])
        self.assertIsNone(point(result, "zone2", weeks_ago(3, 0))["trend"])

    def test_bridges_short_gaps_but_not_long_ones(self):
        short = build([ride(weeks_ago(w)) for w in (8, 6)])
        self.assertIsNotNone(point(short, "zone2", weeks_ago(7, 0))["trend"])
        self.assertIsNone(point(short, "zone2", weeks_ago(7, 0))["value"])
        long = build([ride(weeks_ago(w)) for w in (9, 3)])
        self.assertIsNone(point(long, "zone2", weeks_ago(6, 0))["trend"])

    def test_a_gap_is_crossed_whole_or_not_at_all(self):
        # Three empty weeks is too many for zone 2, including at the gap's middle week.
        result = build([ride(weeks_ago(w)) for w in (8, 4)])
        self.assertEqual([point(result, "zone2", weeks_ago(w, 0))["trend"] for w in (7, 6, 5)], [None, None, None])

    def test_hard_riding_bridges_further_because_it_is_sparse(self):
        def hard(*weeks):
            return build([ride(weeks_ago(w), bpm=150) for w in weeks])

        self.assertIsNotNone(point(hard(8, 4), "zone3", weeks_ago(6, 0))["trend"])
        self.assertIsNone(point(hard(10, 4), "zone3", weeks_ago(7, 0))["trend"])

    def test_earlier_rides_still_shape_the_left_edge(self):
        before = [ride(weeks_ago(14), watts=300), ride(weeks_ago(13), watts=300)]
        inside = [ride(weeks_ago(12), watts=200), ride(weeks_ago(11), watts=200)]
        self.assertGreater(point(build(before + inside), "zone2", weeks_ago(12, 0))["trend"],
                           point(build(inside), "zone2", weeks_ago(12, 0))["trend"])

    def test_change_compares_the_curve_and_needs_four_weeks(self):
        rising = build([ride(weeks_ago(w), watts=220 - 5 * w) for w in range(6)])
        zone2 = series(rising, "zone2")
        self.assertGreater(zone2["change_watts"], 10)
        self.assertTrue(zone2["change"].startswith("+"))
        self.assertIsNone(series(build([ride(weeks_ago(1))]), "zone2")["change"])
        flat = series(build([ride(weeks_ago(w), watts=200) for w in range(6)]), "zone2")
        self.assertTrue(flat["change"].startswith("Same since"))


def hr_only_evidence(days, bins):
    return ftp_estimate.Evidence(1, TODAY - timedelta(days=days), "Ride", None, bins)


class FtpEstimateTests(SimpleTestCase):
    def test_zone_tables_line_up_at_the_top_of_each_zone(self):
        self.assertAlmostEqual(ftp_estimate.ftp_share(0.84), 0.76)
        self.assertAlmostEqual(ftp_estimate.ftp_share(0.95), 0.91)
        self.assertIsNone(ftp_estimate.ftp_share(0.60))  # recovery says little about FTP
        self.assertIsNone(ftp_estimate.ftp_share(1.10))

    def test_recovers_the_ftp_from_easy_riding(self):
        # An athlete with FTP 240 riding at 80% of threshold heart rate (136 bpm).
        share = ftp_estimate.ftp_share(136 / 170)
        bins = {136: (3600, 3600 * 240 * share)}
        found = ftp_estimate.estimate([hr_only_evidence(3, bins)], TODAY, 170)
        self.assertEqual((found["value"], found["method"]), (240, "heart rate"))

    def test_needs_half_an_hour_and_a_threshold(self):
        bins = {136: (600, 600 * 170.0)}
        self.assertIsNone(ftp_estimate.estimate([hr_only_evidence(3, bins)], TODAY, 170))
        self.assertIsNone(ftp_estimate.estimate([hr_only_evidence(3, {136: (3600, 3600 * 170.0)})], TODAY, None))

    def test_old_rides_are_ignored(self):
        self.assertIsNone(ftp_estimate.estimate([hr_only_evidence(60, {136: (3600, 3600 * 170.0)})], TODAY, 170))

    def test_the_higher_reading_wins(self):
        bins = {136: (3600, 3600 * 170.0)}  # reads about 240 W
        easy = ftp_estimate.Evidence(1, TODAY, "Ride", 150, bins)
        self.assertEqual(ftp_estimate.estimate([easy], TODAY, 170)["method"], "heart rate")
        hard = ftp_estimate.Evidence(2, TODAY, "Race", 300, bins)
        found = ftp_estimate.estimate([hard], TODAY, 170)
        self.assertEqual((found["value"], found["method"], found["activity_id"]), (285, "best 20 minutes", 2))
        self.assertIn("Race", found["explanation"])


class FtpAndTargetTests(SimpleTestCase):
    def test_setting_gives_the_zone2_target(self):
        history = [(date(2026, 9, 1), 250, "Entered by you")]
        result = build([ride(weeks_ago(1), best_20min=280)], ftp_history=history)
        self.assertEqual(result["zone2_target"]["range"], "140–189 W")
        self.assertIn("250 W", result["zone2_target"]["basis"])
        self.assertEqual(result["ftp"]["estimate"]["value"], 266)
        self.assertEqual(result["ftp"]["comparison"], "16 W above your 250 W setting")

    def test_estimate_gives_the_target_without_a_setting(self):
        result = build([ride(weeks_ago(1), best_20min=263)])
        self.assertEqual(result["zone2_target"]["basis"], "From the estimate")
        self.assertIsNone(result["ftp"]["setting_watts"])

    def test_no_power_means_no_estimate_or_target(self):
        result = build([cycling_trend.Ride(1, weeks_ago(1), "Ride", 60)], threshold_hr=None)
        self.assertIsNone(result["ftp"]["estimate"])
        self.assertIsNone(result["zone2_target"])


class TipTests(SimpleTestCase):
    def tips(self, rides, **kwargs):
        options = {"threshold_hr": THRESHOLD, "ftp": 250, "estimate": None, "zone2_range": "140–189 W", "zone2_change": None}
        return cycling_trend.improvement_tips(rides, TODAY, **{**options, **kwargs})

    def recent(self, *categories, minutes=120):
        return [ride(TODAY - timedelta(days=i + 1), category=c, minutes=minutes) for i, c in enumerate(categories)]

    def ids(self, *args, **kwargs):
        return [t["id"] for t in self.tips(*args, **kwargs)]

    def test_at_most_two_short_tips(self):
        cases = [self.tips([]), self.tips(self.recent("vo2max", "threshold", "vo2max", "threshold")),
                 self.tips(self.recent("endurance", "endurance", "endurance"), estimate={"value": 300}, zone2_change=-9)]
        for tips in cases:
            self.assertLessEqual(len(tips), 2)
            for tip in tips:
                self.assertLessEqual(len(tip["text"].split()), 20, tip["text"])

    def test_no_recent_rides(self):
        self.assertEqual(self.ids([])[0], "restart")

    def test_too_few_rides(self):
        self.assertEqual(self.ids(self.recent("endurance", "endurance"))[0], "ride-more-often")

    def test_too_many_hard_rides(self):
        rides = self.recent("vo2max", "threshold", "vo2max", "endurance", "threshold", "vo2max")
        self.assertEqual(self.ids(rides)[0], "too-hard")

    def test_no_hard_rides_names_the_watts(self):
        rides = self.recent(*["endurance"] * 6)
        tip = self.tips(rides)[0]
        self.assertEqual(tip["id"], "add-quality")
        self.assertIn("220–230 W", tip["text"])

    def test_little_zone2_time_names_the_target(self):
        rides = self.recent("endurance", "vo2max", "endurance", "threshold", "endurance", "endurance", minutes=30)
        tips = self.tips(rides)
        self.assertEqual(tips[0]["id"], "more-zone2")
        self.assertIn("140–189 W", tips[0]["text"])

    def test_ftp_setting_far_from_the_estimate(self):
        rides = self.recent("endurance", "vo2max", "endurance", "threshold", "endurance", "endurance")
        self.assertEqual(self.ids(rides, estimate={"value": 275})[0], "update-ftp")
        self.assertEqual(self.ids(rides, estimate={"value": 220})[0], "check-ftp")
        self.assertNotIn("update-ftp", self.ids(rides, estimate={"value": 255}))

    def test_zone2_trend(self):
        rides = self.recent("endurance", "vo2max", "endurance", "threshold", "endurance", "endurance")
        self.assertEqual(self.ids(rides, zone2_change=8)[0], "zone2-rising")
        self.assertEqual(self.ids(rides, zone2_change=-8)[0], "zone2-falling")
        self.assertEqual(self.ids(rides)[0], "keep-going")


class PowerTrendApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("rider@example.com")
        self.client = client_for(self.user)

    def upload(self, client=None):
        response = (client or self.client).post("/api/imports/fit/", {"file": SimpleUploadedFile("r.fit", ride_file(days_ago(3), "endurance_90"))})
        self.assertEqual(response.status_code, 201, response.content)

    def test_series_from_an_imported_ride(self):
        post_json(self.client, "/api/ftp/", {"watts": 250})
        self.client.patch("/api/profile/", '{"threshold_hr": 165}', content_type="application/json")
        self.upload()
        trend = self.client.get("/api/cycling/power-trend/", {"range": "3m"}).json()
        self.assertEqual(len(trend["weeks"]), 13)
        zone2 = series(trend, "zone2")
        self.assertTrue(zone2["available"])
        self.assertEqual(sum(1 for p in zone2["points"] if p["value"]), 1)
        self.assertIsNone(trend["prompt"])
        self.assertEqual(trend["zone2_target"]["range"], "140–189 W")
        self.assertIn(trend["ftp"]["estimate"]["method"], ("heart rate", "best 20 minutes"))
        self.assertTrue(1 <= len(trend["tips"]) <= 2)

    def test_training_zones_suggests_the_same_ftp(self):
        self.client.patch("/api/profile/", '{"threshold_hr": 165}', content_type="application/json")
        self.upload()
        trend = self.client.get("/api/cycling/power-trend/").json()
        zones = self.client.get("/api/thresholds/ftp/").json()
        self.assertEqual(trend["ftp"]["estimate"]["value"], zones["estimate"]["value"])

    def test_bad_range_and_isolation(self):
        self.assertEqual(self.client.get("/api/cycling/power-trend/", {"range": "2w"}).status_code, 400)
        self.upload()
        other = client_for(make_user("other@example.com"))
        trend = other.get("/api/cycling/power-trend/").json()
        self.assertFalse(any(s["available"] for s in trend["series"]))
        self.assertIsNone(trend["ftp"]["estimate"])

"""Training-zone markers, estimates, and zones: pure calculations and the API."""

import json
from datetime import date, timedelta

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase

from training import thresholds
from training.models import FtpRecord
from training.tests.test_planning_api import client_for, days_ago, make_user, post_json, ride_file
from training.thresholds import Ride

TODAY = date(2026, 10, 28)


def steady_ride(day: date, *, seconds=1800, watts=200, bpm=160, ride_id=None, heart_rate=None) -> Ride:
    return Ride(activity_id=ride_id or day.toordinal(), local_date=day, name="Morning ride",
                offsets=list(range(seconds)), power=[watts] * seconds,
                heart_rate=heart_rate if heart_rate is not None else [bpm] * seconds)


def markers(ride, hr_target=160, threshold_hr=None):
    return thresholds.ride_markers(ride, hr_target=hr_target, threshold_hr=threshold_hr)


class RideMarkerTests(SimpleTestCase):
    def test_steady_ride(self):
        m = markers(steady_ride(TODAY))
        self.assertEqual((m["best_20min"], m["best_5min"], m["power_at_hr"]), (200, 200, 200))
        self.assertEqual((m["hr_20min"], m["max_hr"]), (160, 160))

    def test_power_at_heart_rate_needs_five_minutes_near_the_target(self):
        self.assertIsNone(markers(steady_ride(TODAY, bpm=150))["power_at_hr"])  # never within 3 bpm of 160
        self.assertEqual(markers(steady_ride(TODAY, bpm=150), hr_target=152)["power_at_hr"], 200)
        self.assertIsNone(markers(steady_ride(TODAY, seconds=240))["power_at_hr"])  # only 4 minutes

    def test_zone_two_power_uses_threshold_heart_rate(self):
        ride = steady_ride(TODAY, bpm=150)
        self.assertIsNone(markers(ride)["zone2_power"])  # no threshold heart rate set
        self.assertEqual(markers(ride, threshold_hr=180)["zone2_power"], 200)  # zone 2 is 124–151 bpm
        self.assertIsNone(markers(ride, threshold_hr=170)["zone2_power"])  # 150 bpm is above 142 there

    def test_a_single_heart_rate_spike_is_not_the_maximum(self):
        heart_rate = [160] * 1800
        heart_rate[900] = 230  # a strap losing contact
        self.assertLess(markers(steady_ride(TODAY, heart_rate=heart_rate))["max_hr"], 180)

    def test_zero_heart_rate_is_missing_not_zero(self):
        heart_rate = [0] * 600 + [150] * 1500
        m = markers(steady_ride(TODAY, seconds=2100, heart_rate=heart_rate))
        self.assertEqual(m["hr_20min"], 150)

    def test_ride_without_heart_rate(self):
        m = markers(Ride(1, TODAY, "Ride", list(range(1800)), [200] * 1800, None))
        self.assertEqual(m["best_20min"], 200)
        self.assertIsNone(m["power_at_hr"])
        self.assertIsNone(m["max_hr"])


class TrendTests(SimpleTestCase):
    def build(self, metric, rides, range_key="6m", current=None, threshold_hr=None):
        return thresholds.build_trends(metric, rides, range_key=range_key, today=TODAY, hr_target=160,
                                       threshold_hr=threshold_hr, current=current)

    def test_series_in_order_with_change(self):
        result = self.build("ftp", [steady_ride(TODAY - timedelta(days=3), watts=240),
                                    steady_ride(TODAY - timedelta(days=30), watts=220)])
        best = result["markers"][0]
        self.assertEqual(best["key"], "best_20min")
        self.assertEqual([p["value"] for p in best["points"]], [220, 240])
        self.assertEqual(best["summary"]["change"], "Up 20 W from Sep 28")

    def test_rides_without_a_marker_are_counted_not_zero(self):
        result = self.build("ftp", [steady_ride(TODAY, bpm=130), steady_ride(TODAY - timedelta(days=2))])
        power_at_hr = next(m for m in result["markers"] if m["key"] == "power_at_hr")
        self.assertEqual(len(power_at_hr["points"]), 1)
        self.assertEqual(power_at_hr["missing"], 1)
        self.assertIn("near 160 bpm", power_at_hr["missing_reason"])

    def test_ftp_estimate_is_95_percent_of_the_best_recent_20_minutes(self):
        old = steady_ride(TODAY - timedelta(days=60), watts=300)  # outside the 6-week window
        result = self.build("ftp", [old, steady_ride(TODAY - timedelta(days=5), watts=240)], current=220)
        self.assertEqual(result["estimate"]["value"], 228)
        self.assertEqual(result["estimate"]["comparison"], "8 W above your current setting.")
        self.assertEqual(len(result["markers"][0]["points"]), 2)  # the old ride is still on the chart

    def test_no_estimate_without_recent_rides(self):
        result = self.build("ftp", [steady_ride(TODAY - timedelta(days=60))])
        self.assertIsNone(result["estimate"])

    def test_heart_rate_estimates(self):
        rides = [steady_ride(TODAY - timedelta(days=10), bpm=171), steady_ride(TODAY - timedelta(days=200), bpm=188)]
        self.assertEqual(self.build("threshold_hr", rides)["estimate"]["value"], 171)
        self.assertEqual(self.build("max_hr", rides)["estimate"]["value"], 188)  # max looks back a year

    def test_range_limits_the_chart(self):
        result = self.build("max_hr", [steady_ride(TODAY - timedelta(days=200))], range_key="3m")
        self.assertEqual(result["markers"][0]["points"], [])
        self.assertEqual(result["rides_in_range"], 0)


class ZoneTests(SimpleTestCase):
    def test_heart_rate_zones_from_threshold_with_share_of_max(self):
        zones = thresholds.hr_zones(170, 195)
        self.assertEqual([(z["lower"], z["upper"]) for z in zones],
                         [(None, 116), (117, 142), (143, 161), (162, 179), (180, None)])
        self.assertEqual(zones[1]["of_threshold"], "69–84% of threshold")
        self.assertEqual(zones[1]["of_max"], "60–73% of max")
        self.assertIsNone(thresholds.hr_zones(170, None)[0]["of_max"])
        self.assertIsNone(thresholds.hr_zones(None, 195))

    def test_power_zones_from_ftp(self):
        zones = thresholds.power_zones(250)
        self.assertEqual(zones[1]["range"], "140–189 W")
        self.assertEqual(zones[-1]["range"], "378+ W")


class ThresholdApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("rider@example.com")
        self.client = client_for(self.user)

    def upload(self, data, client=None):
        response = (client or self.client).post("/api/imports/fit/", {"file": SimpleUploadedFile("ride.fit", data)})
        self.assertEqual(response.status_code, 201, response.content)

    def patch_profile(self, **body):
        return self.client.patch("/api/profile/", json.dumps(body), content_type="application/json")

    def test_overview_before_and_after_settings(self):
        empty = self.client.get("/api/thresholds/").json()
        self.assertEqual((empty["ftp"], empty["threshold_hr"], empty["max_hr"], empty["hr_zones"]), (None, None, None, None))
        post_json(self.client, "/api/ftp/", {"watts": 250})
        self.assertEqual(self.patch_profile(threshold_hr=165, max_hr=190).status_code, 200)
        overview = self.client.get("/api/thresholds/").json()
        self.assertEqual(overview["ftp"]["watts"], 250)
        self.assertEqual(len(overview["hr_zones"]), 5)
        self.assertEqual(len(overview["power_zones"]), 7)

    def test_max_heart_rate_validation(self):
        self.assertEqual(self.patch_profile(max_hr=300).status_code, 400)
        self.patch_profile(max_hr=180)
        self.assertEqual(self.patch_profile(threshold_hr=185).status_code, 400)  # threshold must be below max
        self.assertEqual(self.patch_profile(max_hr=None).status_code, 200)

    def test_ftp_trends_from_an_imported_ride(self):
        post_json(self.client, "/api/ftp/", {"watts": 240, "effective_date": days_ago(30).date().isoformat()})
        self.patch_profile(threshold_hr=165)
        self.upload(ride_file(days_ago(2), "endurance_60"))
        trends = self.client.get("/api/thresholds/ftp/").json()
        best = trends["markers"][0]
        self.assertEqual(len(best["points"]), 1)
        self.assertGreater(best["points"][0]["value"], 100)
        self.assertEqual(trends["setting_history"][0]["value"], 240)
        self.assertEqual(trends["current"], 240)
        self.assertIsNotNone(trends["estimate"])
        self.assertEqual(len(trends["zones"]), 7)

    def test_an_estimate_can_be_saved_as_ftp(self):
        response = post_json(self.client, "/api/ftp/", {"watts": 231, "source": "estimate"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["source_label"], "Estimated from your rides")
        self.assertEqual(FtpRecord.objects.get().source, "estimate")

    def test_bad_requests(self):
        self.assertEqual(self.client.get("/api/thresholds/vo2/").status_code, 404)
        self.assertEqual(self.client.get("/api/thresholds/ftp/", {"range": "2w"}).status_code, 400)
        self.assertEqual(self.client.get("/api/thresholds/ftp/", {"hr": "250"}).status_code, 400)

    def test_other_athletes_rides_are_never_used(self):
        other = client_for(make_user("other@example.com"))
        self.upload(ride_file(days_ago(2), "endurance_60"), client=other)
        trends = self.client.get("/api/thresholds/max_hr/").json()
        self.assertEqual(trends["markers"][0]["points"], [])
        self.assertIsNone(trends["estimate"])

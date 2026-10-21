"""Hand-checkable cases for the weekly progress rules (no database needed)."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from training import progress
from training.models import Activity
from training.progress import Settings, build_progress, build_week_detail, metric_for, week_of

UTC = timezone.utc
YARD = 0.9144
SETTINGS = Settings(time_zone=ZoneInfo("UTC"), week_start=0, distance_unit="km", swim_unit="yd")
TODAY = date(2026, 10, 14)  # a Wednesday: the week of Oct 12 is in progress
_ids = iter(range(1, 10_000))


def act(sport, when, **fields) -> Activity:
    return Activity(id=next(_ids), sport=sport, name=f"{sport} {when:%m-%d}", started_at=when, **fields)


def ride(day: date, km=None, minutes=60, **fields):
    return act("cycling", datetime(day.year, day.month, day.day, 12, tzinfo=UTC),
               distance_m=km * 1000 if km is not None else None, timer_seconds=minutes * 60, **fields)


def pool_swim(day: date, yards: float, active_seconds: float, pool_yards=25, unit="yd", **fields):
    pool_m = pool_yards * (YARD if unit == "yd" else 1)
    return act("swimming", datetime(day.year, day.month, day.day, 7, tzinfo=UTC), environment="pool",
               pool_length_m=pool_m, pool_length_unit=unit, distance_m=yards * YARD,
               pace_distance_m=yards * YARD, active_swim_seconds=active_seconds, timer_seconds=active_seconds + 120, **fields)


def series(activities, sport="cycling", metric="distance", settings=SETTINGS, today=TODAY, **kwargs):
    return build_progress(activities, sport, metric_for(sport, metric), "8w", today, settings, **kwargs)


def week(result, start: str) -> dict:
    return next(w for w in result["weeks"] if w["start"] == start)


class WeekBoundaryTests(SimpleTestCase):
    def test_activity_belongs_to_its_local_start_date_across_a_dst_change(self):
        # 23:30 on Sunday 1 Nov in New York (clocks went back that morning) is Monday 04:30 UTC.
        late_sunday = act("cycling", datetime(2026, 11, 2, 4, 30, tzinfo=UTC))
        new_york = Settings(ZoneInfo("America/New_York"), 0, "mi", "yd")
        self.assertEqual(progress.local_date(late_sunday, new_york), date(2026, 11, 1))
        self.assertEqual(week_of(date(2026, 11, 1), 0), date(2026, 10, 26))  # Monday weeks
        self.assertEqual(week_of(date(2026, 11, 1), 6), date(2026, 11, 1))  # Sunday weeks

    def test_time_zone_moves_an_activity_into_the_next_week(self):
        # Sunday 16:00 UTC is already Monday 01:00 in Tokyo.
        tokyo = Settings(ZoneInfo("Asia/Tokyo"), 0, "km", "m")
        a = ride(date(2026, 10, 11), km=30)
        a.started_at = datetime(2026, 10, 11, 16, 0, tzinfo=UTC)
        self.assertEqual(week(series([a]), "2026-10-05")["value"], 30.0)
        self.assertEqual(week(series([a], settings=tokyo), "2026-10-12")["value"], 30.0)
        self.assertEqual(week(series([a], settings=tokyo), "2026-10-05")["status"], "none_recorded")


class VolumeTests(SimpleTestCase):
    def test_missing_measurements_are_excluded_not_zero(self):
        result = series([ride(date(2026, 10, 6), km=20), ride(date(2026, 10, 7), km=None),
                         ride(date(2026, 9, 29), km=None)])
        with_one_known = week(result, "2026-10-05")
        self.assertEqual(with_one_known["value"], 20.0)
        self.assertEqual(with_one_known["included_count"], 1)
        self.assertIn("1 ride not included: no distance recorded.", with_one_known["notes"])
        only_unknown = week(result, "2026-09-28")
        self.assertIsNone(only_unknown["value"])
        self.assertEqual(only_unknown["status"], "no_values")
        self.assertEqual(only_unknown["display"], "Not available")
        self.assertEqual(week(result, "2026-09-21")["status"], "none_recorded")

    def test_elapsed_time_is_never_substituted_for_moving_time(self):
        elapsed_only = ride(date(2026, 10, 6), km=20, minutes=60, elapsed_seconds=4000)
        elapsed_only.timer_seconds = None
        result = series([elapsed_only], metric="time")
        self.assertIsNone(week(result, "2026-10-05")["value"])
        self.assertIn("timer time", week(result, "2026-10-05")["notes"][0])

    def test_current_week_is_in_progress_and_headline_uses_complete_weeks(self):
        result = series([ride(date(2026, 9, 29), km=40), ride(date(2026, 10, 6), km=50), ride(date(2026, 10, 13), km=15)])
        self.assertTrue(result["weeks"][-1]["in_progress"])
        self.assertIsNone(result["weeks"][-1]["rolling_mean"])
        headline = result["headline"]
        self.assertEqual(headline["display"], "50.0 km")
        self.assertEqual(headline["period"], "Oct 5–11")
        self.assertEqual(headline["change"], "+10.0 km vs Sep 28 – Oct 4")
        self.assertEqual(headline["current"]["display"], "15.0 km")

    def test_rolling_mean_uses_four_complete_weeks_and_counts_empty_weeks_as_zero_recorded(self):
        rides = [ride(date(2026, 9, 15), km=10), ride(date(2026, 9, 22), km=20), ride(date(2026, 10, 6), km=50)]
        result = series(rides)
        # Weeks of Sep 15, 22, 29 (none recorded), Oct 5: (10 + 20 + 0 + 50) / 4
        self.assertEqual(week(result, "2026-10-05")["rolling_mean"], 20.0)

    def test_indoor_rides_can_be_left_out(self):
        rides = [ride(date(2026, 10, 6), km=40, environment="outdoor"),
                 ride(date(2026, 10, 7), km=30, environment="indoor", is_virtual=True)]
        included = series(rides)
        self.assertEqual(week(included, "2026-10-05")["value"], 70.0)
        self.assertIn("Includes 1 ride recorded indoors (30.0 km).", week(included, "2026-10-05")["notes"])
        excluded = series(rides, include_indoor=False)
        self.assertEqual(week(excluded, "2026-10-05")["value"], 40.0)
        self.assertEqual(excluded["filters"]["indoor_count"], 1)


class SwimPaceTests(SimpleTestCase):
    def test_pace_is_weighted_by_time_and_distance_not_averaged(self):
        # 100 yd in 60 s and 200 yd in 180 s: 240 s / 300 yd = 80 s per 100 yd (1:20),
        # not the unweighted mean of 1:00 and 1:30 (1:15).
        swims = [pool_swim(date(2026, 10, 6), 100, 60), pool_swim(date(2026, 10, 8), 200, 180)]
        result = series(swims, sport="swimming", metric="pace")
        self.assertAlmostEqual(week(result, "2026-10-05")["value"], 80.0, places=6)
        self.assertEqual(week(result, "2026-10-05")["display"], "1:20 /100 yd")

    def test_different_pools_and_open_water_are_never_blended(self):
        swims = [
            pool_swim(date(2026, 10, 6), 2000, 1600),
            pool_swim(date(2026, 10, 7), 1000, 700, pool_yards=50, unit="m"),
            act("swimming", datetime(2026, 10, 8, 7, tzinfo=UTC), environment="open_water", distance_m=1500),
        ]
        result = series(swims, sport="swimming", metric="pace")
        self.assertEqual([c["key"] for c in result["contexts"]], ["pool-25yd", "pool-50m"])
        self.assertEqual(result["context"], "pool-25yd")
        self.assertEqual(week(result, "2026-10-05")["display"], "1:20 /100 yd")
        detail = build_week_detail(swims, "swimming", metric_for("swimming", "pace"), date(2026, 10, 5), TODAY,
                                   SETTINGS, context="pool-25yd")
        reasons = {a["reason"] for a in detail["activities"] if not a["included"]}
        self.assertEqual(reasons, {"Different pool setup (50 m pool)", "Open water isn't combined with pool pace"})

    def test_pace_is_unavailable_without_active_time(self):
        no_timing = act("swimming", datetime(2026, 10, 6, 7, tzinfo=UTC), environment="pool",
                        pool_length_m=25 * YARD, pool_length_unit="yd", distance_m=1000, timer_seconds=1800)
        result = series([no_timing], sport="swimming", metric="pace")
        pace = next(m for m in result["metrics"] if m["key"] == "pace")
        self.assertFalse(pace["available"])
        self.assertIn("rest can't be separated", pace["reason"])
        self.assertTrue(next(m for m in result["metrics"] if m["key"] == "distance")["available"])


class TriathlonTests(SimpleTestCase):
    def test_legs_are_counted_once_and_transitions_are_left_out(self):
        start = datetime(2026, 10, 10, 12, tzinfo=UTC)
        legs = [
            act("swimming", start, timer_seconds=1800, distance_m=1500, environment="open_water"),
            act("transition", start, timer_seconds=150),
            act("cycling", start, timer_seconds=4800, distance_m=40000),
            act("running", start, timer_seconds=2700, distance_m=10000),
        ]
        result = series(legs, sport="triathlon", metric="time")
        w = week(result, "2026-10-05")
        self.assertEqual(w["display"], "2 h 35 min")  # 1800 + 4800 + 2700 s; the 150 s transition is excluded
        self.assertEqual([s["display"] for s in w["segments"]], ["30 min", "1 h 20 min", "45 min"])
        self.assertEqual(result["disclosures"], ["1 transition in this period isn't counted as training."])
        distances = {s["key"]: s["display"] for s in result["summaries"]}
        self.assertEqual(distances, {"swimming": "1,640 yd", "cycling": "40.0 km", "running": "10.0 km"})

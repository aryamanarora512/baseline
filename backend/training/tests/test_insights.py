"""The training page's analytics: constellation, power curve, running explorer,
triathlon balance, block comparison, rep records, and their API."""

import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase

from training import blocks, calendar, effort, power_curve, ride_analysis, running, strength, triathlon
from training.exercises import EXERCISES
from training.progress import Settings
from training.tests.test_planning_api import client_for, days_ago, make_user, post_json, ride_file

SETTINGS = Settings(time_zone=ZoneInfo("UTC"), week_start=0, distance_unit="km", swim_unit="yd")
TODAY = date(2026, 10, 30)  # a Friday


class PowerCurveCalculationTests(SimpleTestCase):
    def test_curve_never_bridges_a_pause(self):
        offsets = list(range(300)) + list(range(400, 700))  # two 5-minute stretches with a stop between
        segments = ride_analysis.resample(offsets, [200] * 300 + [300] * 300)
        curve = ride_analysis.power_curve(segments)
        self.assertEqual(curve["300"], 300)
        self.assertNotIn("420", curve)  # no 7 continuous minutes anywhere

    def test_curve_matches_peaks(self):
        segments = ride_analysis.resample(list(range(1500)), [100 + (i % 60) for i in range(1500)])
        curve = ride_analysis.power_curve(segments)
        for seconds in (5, 60, 300, 1200):
            self.assertAlmostEqual(curve[str(seconds)], ride_analysis.peak(segments, seconds))


def ride(day, curve, activity_id=None):
    return power_curve.RideCurve(activity_id or day.toordinal(), day, "Ride", curve)


class PowerCurveTests(SimpleTestCase):
    def test_best_per_duration_names_its_ride(self):
        a = ride(TODAY - timedelta(days=5), {5: 800, 300: 250}, 1)
        b = ride(TODAY - timedelta(days=2), {5: 700, 300: 270}, 2)
        result = power_curve.build_power_curve([a, b], today=TODAY, range_key="1m", compare="records")
        by_label = {p["label"]: p for p in result["points"]}
        self.assertEqual(by_label["5 s"]["current"]["activity_id"], 1)
        self.assertEqual(by_label["5 min"]["current"]["watts"], 270)

    def test_fingerprint_and_sentence(self):
        before = ride(TODAY - timedelta(days=50), {5: 800, 60: 400, 300: 250, 1200: 220})
        now = ride(TODAY - timedelta(days=3), {5: 805, 60: 380, 300: 270, 1200: 221})
        result = power_curve.build_power_curve([before, now], today=TODAY, range_key="1m", compare="previous")
        statuses = {t["label"]: t["status"] for t in result["fingerprint"]}
        self.assertEqual(statuses, {"5 s": "same", "1 min": "down", "5 min": "up", "20 min": "same"})
        self.assertEqual(result["sentence"], "Compared with the 30 days before, your 5-minute power improved, your "
                                             "1-minute best dropped, while your 5-second and 20-minute bests stayed about the same.")

    def test_records_comparison_has_no_verdict(self):
        result = power_curve.build_power_curve([ride(TODAY, {5: 800})], today=TODAY, range_key="1m", compare="records")
        self.assertIsNone(result["sentence"])

    def test_duration_labels(self):
        self.assertEqual([power_curve.duration_label(s) for s in (5, 90, 300, 3600, 5400)],
                         ["5 s", "90 s", "5 min", "1 h", "1.5 h"])


def summary_with_power(weighted, seconds):
    return {"power": {"weighted": weighted, "known_s": seconds, "histogram": {str(round(weighted)): seconds}}}


def summary_with_hr(bpm, seconds):
    return {"heart_rate": {"average": bpm, "known_s": seconds, "histogram": {str(bpm): seconds}}}


def scored(sport, *, minutes=60, summary=None, ftp=None, threshold_hr=None, sets=0, day=TODAY, activity_id=1):
    return effort.session_effort(effort.SessionInput(activity_id, sport, sport, day, minutes * 60 if minutes else None,
                                                     summary, ftp, threshold_hr, sets))


class EffortTests(SimpleTestCase):
    def test_intensity_orders_rides_the_athlete_described(self):
        recovery = scored("cycling", minutes=120, summary=summary_with_power(137.5, 7200), ftp=250)  # intensity 0.55
        zone2 = scored("cycling", minutes=120, summary=summary_with_power(170, 7200), ftp=250)  # 0.68
        vo2 = scored("cycling", minutes=90, summary=summary_with_power(212.5, 5400), ftp=250)  # 0.85
        self.assertEqual([recovery["points"], zone2["points"], vo2["points"]], [61, 92, 108])  # 2 × 0.55² × 100 = 60.5
        self.assertLess(recovery["points"], zone2["points"])
        self.assertLess(zone2["points"], vo2["points"])
        self.assertEqual((recovery["intensity"], zone2["intensity"]), ("recovery", "endurance"))
        self.assertEqual(recovery["basis"], "power")

    def test_sport_weights(self):
        ride = scored("cycling", summary=summary_with_hr(140, 3600), threshold_hr=170)
        run = scored("running", summary=summary_with_hr(140, 3600), threshold_hr=170)
        swim = scored("swimming", summary=summary_with_hr(140, 3600), threshold_hr=170)
        self.assertEqual(ride["base_points"], run["base_points"])
        self.assertEqual((run["points"], swim["points"]), (round(ride["base_points"] * 1.5), round(ride["base_points"] * 2)))
        # An hour of swimming counts almost as much as two hours of the same effort on the bike.
        two_hour_ride = scored("cycling", minutes=120, summary=summary_with_hr(140, 7200), threshold_hr=170)
        self.assertEqual(swim["points"], two_hour_ride["points"])

    def test_heart_rate_zones_score_per_hour(self):
        # 140 bpm with threshold 170 is 82%: zone 2, 45 points per hour.
        self.assertEqual(scored("cycling", summary=summary_with_hr(140, 3600), threshold_hr=170)["points"], 45)
        self.assertEqual(scored("cycling", summary=summary_with_hr(175, 3600), threshold_hr=170)["points"], 95)

    def test_power_beats_heart_rate_and_falls_back_honestly(self):
        both = {**summary_with_power(200, 3600), **summary_with_hr(150, 3600)}
        self.assertEqual(scored("cycling", summary=both, ftp=200, threshold_hr=170)["basis"], "power")
        self.assertEqual(scored("cycling", summary=both, threshold_hr=170)["basis"], "heart rate")  # no FTP
        assumed = scored("swimming", minutes=30)
        self.assertEqual((assumed["basis"], assumed["points"], assumed["intensity_label"]), ("assumed", 45, "Not measured"))
        self.assertIn("assumed", assumed["detail"])
        no_time = scored("running", minutes=None)
        self.assertIsNone(no_time["points"])

    def test_lifting_counts_sets(self):
        lift = scored("strength", minutes=None, sets=20)
        self.assertEqual((lift["points"], lift["basis"]), (60, "sets"))

    def test_shade_and_levels(self):
        self.assertEqual(effort.shade(0, 0), 0)
        self.assertEqual(effort.shade(5, 1), effort.SHADE_FLOOR)  # a light day still shows
        self.assertEqual(effort.shade(500, 1), 1.0)
        self.assertLess(effort.shade(60, 1), effort.shade(92, 1))
        self.assertEqual([effort.level(p, 1) for p in (10, 40, 89, 90, 150)], [1, 2, 2, 3, 4])


class CalendarTests(SimpleTestCase):
    def test_eight_weeks_with_sessions_added_up(self):
        swim = scored("swimming", minutes=30, day=TODAY, activity_id=1)
        run = scored("running", minutes=40, summary=summary_with_hr(150, 2400), threshold_hr=170, day=TODAY, activity_id=2)
        last_week = TODAY - timedelta(days=7)
        ride = scored("cycling", minutes=150, day=last_week, activity_id=3)
        result = calendar.build_calendar([(TODAY, swim), (TODAY, run), (last_week, ride)], [TODAY], SETTINGS, TODAY)
        # Eight whole weeks from a Monday, ending today (a Friday): 7 weeks + 5 days.
        self.assertEqual(len(result["days"]), 7 * 7 + 5)
        first = date.fromisoformat(result["days"][0]["date"])
        self.assertEqual((first.weekday(), first), (0, TODAY - timedelta(days=TODAY.weekday(), weeks=7)))
        self.assertEqual(result["summary"]["last_week_hours"], 2.5)  # this week's sessions don't count
        self.assertEqual(result["summary"]["last_week_label"], "Oct 19–Oct 25")
        today = result["days"][-1]
        self.assertEqual(today["points"], swim["points"] + run["points"])
        self.assertEqual([item["activity_id"] for item in today["items"]], [2, 1])  # hardest first
        self.assertEqual(result["summary"]["hardest_day"]["date"], TODAY.isoformat())
        self.assertEqual(result["summary"]["assumed_sessions"], 2)  # the swim and last week's ride have no sensors

    def test_streaks_look_at_all_history(self):
        weeks = [TODAY - timedelta(weeks=w) for w in (0, 1, 2, 4, 5, 6, 7, 20)]
        result = calendar.build_calendar([], weeks, SETTINGS, TODAY)
        self.assertEqual((result["summary"]["current_streak_weeks"], result["summary"]["longest_streak_weeks"]), (3, 4))

    def test_a_streak_survives_until_the_week_is_over(self):
        monday = TODAY - timedelta(days=TODAY.weekday())
        days = [monday - timedelta(days=d) for d in (3, 10)]  # last two weeks only
        self.assertEqual(calendar.build_calendar([], days, SETTINGS, TODAY)["summary"]["current_streak_weeks"], 2)


def run(day, minutes, km, hr, activity_id=None):
    return running.Run(activity_id or day.toordinal(), day, "Run", km * 1000, minutes * 60, minutes * 60, hr)


class RunningTests(SimpleTestCase):
    def test_pace_combined_by_time_and_distance_within_one_band(self):
        runs = [run(TODAY - timedelta(days=60), 60, 10, 145), run(TODAY - timedelta(days=50), 30, 5, 142),
                run(TODAY - timedelta(days=20), 55, 10, 146), run(TODAY - timedelta(days=10), 27.5, 5, 141),
                run(TODAY - timedelta(days=5), 30, 6, 170)]  # a hard run in another band
        result = running.build_explorer(runs, today=TODAY, range_key="3m", unit="km")
        comparison = result["comparison"]
        self.assertEqual(comparison["band"], "140–149 bpm")
        self.assertEqual((comparison["before"], comparison["after"]), ("6:00 /km", "5:30 /km"))
        self.assertEqual(comparison["change_seconds"], -30)
        self.assertEqual(len(result["points"]), 5)

    def test_runs_without_heart_rate_are_left_out(self):
        result = running.build_explorer([run(TODAY, 30, 5, None)], today=TODAY, range_key="3m", unit="km")
        self.assertEqual(result["points"], [])
        self.assertEqual(result["left_out"], 1)


def leg(sport, start, minutes, *, distance=None, group=None, activity_id=None):
    return triathlon.Leg(activity_id or int(start.timestamp()), sport, start.date(), start, minutes * 60, minutes * 60,
                         distance, 200 if sport == "cycling" else None, 150, group)


class TriathlonTests(SimpleTestCase):
    def test_shares_and_bricks(self):
        ride_start = datetime(2026, 10, 24, 9, tzinfo=timezone.utc)
        legs = [leg("cycling", ride_start, 60), leg("running", ride_start + timedelta(minutes=64), 30, distance=6000),
                leg("swimming", datetime(2026, 10, 22, 7, tzinfo=timezone.utc), 30),
                leg("running", datetime(2026, 10, 25, 9, tzinfo=timezone.utc), 60, distance=11000)]
        result = triathlon.build_balance(legs, SETTINGS, today=TODAY, range_key="12w")
        shares = {s["sport"]: s["share"] for s in result["shares"]}
        self.assertEqual(shares, {"swimming": 0.167, "cycling": 0.333, "running": 0.5})
        self.assertEqual(len(result["bricks"]), 1)  # the next day's run is not a brick
        brick = result["bricks"][0]
        self.assertEqual((brick["transition"], brick["run"]["pace"]), ("4 min", "5:00 /km"))


def entry(day, sport, *, minutes=60, km=None, curve=None, sets=0):
    return blocks.Entry(day.toordinal() * 10 + len(sport), day, sport, sport, minutes * 60 if minutes else None,
                        km * 1000 if km else None, curve or {}, sets)


class BlockTests(SimpleTestCase):
    def test_compare_two_months(self):
        a, b = (date(2026, 8, 1), date(2026, 8, 31)), (date(2026, 9, 1), date(2026, 9, 30))
        entries = [entry(date(2026, 8, 5), "cycling", km=30, curve={300: 250}),
                   entry(date(2026, 9, 5), "cycling", km=40, curve={300: 275}),
                   entry(date(2026, 9, 6), "cycling", km=40, curve={300: 260}),
                   entry(date(2026, 8, 7), "running", minutes=60, km=10), entry(date(2026, 9, 7), "running", minutes=50, km=10),
                   entry(date(2026, 9, 8), "strength", minutes=None, sets=12)]
        result = blocks.compare_blocks(entries, a, b, distance_unit="km", swim_unit="yd")
        self.assertFalse(result["per_week"])
        cycling = next(s for s in result["sports"] if s["sport"] == "cycling")
        self.assertEqual(cycling["rows"][0], {"label": "Sessions", "a": "1", "b": "2", "change_percent": 100.0})
        pace = next(r for r in next(s for s in result["sports"] if s["sport"] == "running")["rows"] if r["label"] == "Pace")
        self.assertEqual((pace["a"], pace["b"], pace["change_percent"]), ("6:00 /km", "5:00 /km", 16.7))  # faster is positive
        five = next(e for e in result["best_efforts"] if e["label"] == "5 min")
        self.assertEqual((five["a"], five["b"], five["change_percent"]), ("250 W", "275 W", 10.0))

    def test_blocks_of_different_lengths_compare_per_week(self):
        result = blocks.compare_blocks([], (date(2026, 1, 1), date(2026, 1, 7)), (date(2026, 2, 1), date(2026, 2, 28)),
                                       distance_unit="km", swim_unit="yd")
        self.assertTrue(result["per_week"])
        self.assertIn("per week", result["note"])


class RepRecordTests(SimpleTestCase):
    def test_records_are_recorded_lifts_for_at_least_n_reps(self):
        squat = EXERCISES["squat"]
        sessions = [strength.ExerciseSession(1, datetime(2026, 9, 1, tzinfo=timezone.utc), date(2026, 9, 1), "Lift",
                                             (strength.LoggedSet(100, 8), strength.LoggedSet(110, 5))),
                    strength.ExerciseSession(2, datetime(2026, 10, 1, tzinfo=timezone.utc), date(2026, 10, 1), "Lift",
                                             (strength.LoggedSet(120, 3),))]
        records = {r["reps"]: r["weight"] for r in strength.rep_records(squat, sessions, "kg")}
        self.assertEqual(records, {1: "120 kg", 3: "120 kg", 5: "110 kg", 8: "100 kg", 10: None})
        timeline = strength.record_timeline(squat, sessions, "kg")
        self.assertEqual([e["record"] for e in timeline], ["120 kg for 3 reps", "100 kg for 8 reps"])
        self.assertIn("was 110 kg", timeline[0]["detail"])

    def test_bodyweight_records_are_reps(self):
        pull_up = EXERCISES["pull_up"]
        sessions = [strength.ExerciseSession(i, datetime(2026, 9, i, tzinfo=timezone.utc), date(2026, 9, i), "Lift",
                                             (strength.LoggedSet(0, reps),)) for i, reps in ((1, 8), (2, 7), (3, 10))]
        self.assertIsNone(strength.rep_records(pull_up, sessions, "kg"))
        self.assertEqual([e["record"] for e in strength.record_timeline(pull_up, sessions, "kg")],
                         ["10 reps at body weight", "8 reps at body weight"])


def lift_session(day, *sets, unit="lb"):
    return strength.ExerciseSession(day.toordinal(), datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc), day, "Lift",
                                    tuple(strength.LoggedSet(strength.to_kg(w, unit), r) for w, r in sets))


class NextTargetTests(SimpleTestCase):
    def target(self, key, *sets, unit="lb", days=3):
        return strength.next_target(EXERCISES[key], lift_session(TODAY - timedelta(days=days), *sets, unit=unit), TODAY, unit)

    def test_the_athletes_progression(self):
        self.assertEqual(self.target("squat", (190, 6))["display"], "Squat 190 × 7")
        self.assertEqual(self.target("squat", (190, 7))["display"], "Squat 190 × 8")
        self.assertEqual(self.target("squat", (190, 8))["display"], "Squat 200 × 6")
        self.assertEqual(self.target("squat", (200, 6))["display"], "Squat 200 × 7")

    def test_a_missed_target_is_tried_again(self):
        # Aimed for 190 × 8, managed 7: the next target comes from what was lifted.
        self.assertEqual(self.target("squat", (190, 7))["display"], "Squat 190 × 8")

    def test_the_top_set_counts_not_the_back_off_sets(self):
        self.assertEqual(self.target("squat", (185, 8), (205, 3), (185, 6))["display"], "Squat 205 × 4")

    def test_load_steps_by_lift_and_unit(self):
        self.assertEqual(self.target("row", (135, 8))["display"], "Row 140 × 6")
        self.assertEqual(self.target("shoulder_press", (40, 8))["display"], "Shoulder press 45 × 6")
        self.assertEqual(self.target("squat", (85, 8), unit="kg")["display"], "Squat 90 × 6")
        self.assertEqual(self.target("bench_press", (60, 8), unit="kg")["display"], "Bench press 62.5 × 6")

    def test_well_above_the_range_keeps_more_reps(self):
        self.assertEqual(self.target("row", (135, 10))["display"], "Row 140 × 8")

    def test_bodyweight_adds_reps_then_load(self):
        self.assertEqual(self.target("pull_up", (0, 9))["display"], "Pull-up × 10")
        self.assertEqual(self.target("pull_up", (0, 12))["display"], "Pull-up +5 × 6")
        self.assertEqual(self.target("pull_up", (10, 6), (0, 10))["display"], "Pull-up +10 × 7")

    def test_time_away_holds_or_eases_back(self):
        self.assertEqual(self.target("squat", (190, 8), days=20)["display"], "Squat 190 × 8")
        self.assertEqual(self.target("squat", (190, 8), days=40)["display"], "Squat 170 × 8")
        self.assertEqual(self.target("pull_up", (0, 9), days=40)["display"], "Pull-up × 7")

    def test_the_most_due_lift_is_chosen(self):
        def days_ago_(n, *sets):
            return lift_session(TODAY - timedelta(days=n), *sets)

        # Alternating sessions: squat and pull-up were 3 days ago, row yesterday.
        sessions = {"squat": [days_ago_(10, (190, 6)), days_ago_(3, (190, 6))],
                    "pull_up": [days_ago_(10, (0, 8)), days_ago_(3, (0, 8))],
                    "row": [days_ago_(8, (135, 6)), days_ago_(1, (135, 6))]}
        self.assertEqual(strength.next_lift_target(sessions, TODAY, "lb")["display"], "Squat 190 × 7")  # barbell beats pull-up
        # An exercise tried once long ago doesn't take over.
        sessions["bench_press"] = [days_ago_(45, (135, 6))]
        self.assertEqual(strength.next_lift_target(sessions, TODAY, "lb")["exercise"], "squat")
        self.assertIsNone(strength.next_lift_target({}, TODAY, "lb"))

    def test_only_old_history_uses_the_latest_lift_and_eases_back(self):
        sessions = {"squat": [lift_session(TODAY - timedelta(days=100), (200, 6))]}
        self.assertEqual(strength.next_lift_target(sessions, TODAY, "lb")["display"], "Squat 180 × 6")


class InsightApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("rider@example.com")
        self.client = client_for(self.user)
        response = self.client.post("/api/imports/fit/", {"file": SimpleUploadedFile("ride.fit", ride_file(days_ago(3), "vo2max_5x3"))})
        self.assertEqual(response.status_code, 201)
        post_json(self.client, "/api/strength/sessions/", {"started_at": days_ago(2).isoformat(), "weight_unit": "kg",
                                                          "sets": [{"exercise": "squat", "weight": 100, "reps": 5}]})

    def test_endpoints(self):
        cal = self.client.get("/api/training/calendar/").json()
        self.assertEqual(cal["summary"]["sessions"], 2)
        bases = {item["sport"]: item["basis"] for day in cal["days"] for item in day["items"]}
        self.assertEqual(bases, {"cycling": "assumed", "strength": "sets"})  # no FTP or threshold heart rate set
        curve = self.client.get("/api/cycling/power-curve/", {"range": "1m", "compare": "records"}).json()
        self.assertGreater(next(p for p in curve["points"] if p["seconds"] == 180)["current"]["watts"], 250)
        self.assertEqual(self.client.get("/api/running/explorer/").json()["points"], [])
        self.assertEqual(len(self.client.get("/api/triathlon/balance/").json()["weeks"]), 12)
        today = days_ago(0).date()
        blocks_ = self.client.get("/api/blocks/compare/", {
            "a_start": (today - timedelta(days=60)).isoformat(), "a_end": (today - timedelta(days=31)).isoformat(),
            "b_start": (today - timedelta(days=30)).isoformat(), "b_end": today.isoformat()}).json()
        self.assertEqual(blocks_["b"]["sessions"], 2)

    def test_bad_parameters(self):
        self.assertEqual(self.client.get("/api/cycling/power-curve/", {"range": "2w"}).status_code, 400)
        self.assertEqual(self.client.get("/api/cycling/power-curve/", {"compare": "friends"}).status_code, 400)
        self.assertEqual(self.client.get("/api/blocks/compare/", {"a_start": "x"}).status_code, 400)
        self.assertEqual(self.client.get("/api/blocks/compare/", {"a_start": "2026-02-01", "a_end": "2026-01-01",
                                                                  "b_start": "2026-01-01", "b_end": "2026-01-02"}).status_code, 400)

    def test_other_athletes_never_appear(self):
        other = client_for(make_user("other@example.com"))
        self.assertEqual(other.get("/api/training/calendar/").json()["summary"]["sessions"], 0)
        self.assertEqual(other.get("/api/cycling/power-curve/", {"range": "all"}).json()["points"], [])

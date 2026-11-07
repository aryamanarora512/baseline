"""The weekly schedule, the next session, the per-sport overview, and the cycling power trend."""

import json
from collections import Counter
from datetime import date, timedelta

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.utils import timezone as dj_timezone

from training import cycling_trend, overview, schedule
from training.tests.test_planning_api import client_for, days_ago, make_user, post_json, ride_file

TODAY = date(2026, 10, 30)  # a Friday


def planned(weekday, sport, focus, time_of_day="", position=0, minutes=60):
    return schedule.Planned(weekday, position, sport, focus, minutes, time_of_day)


class ScheduleTests(SimpleTestCase):
    WEEK = [planned(4, "running", "easy", "evening"), planned(4, "swimming", "technique", "morning", position=1),
            planned(5, "cycling", "long", "morning"), planned(0, "strength", "strength")]

    def test_order_within_a_day_is_by_time_of_day(self):
        first = schedule.upcoming(self.WEEK, TODAY, Counter())
        self.assertEqual([(d, s.sport) for d, s in first[:3]],
                         [(TODAY, "swimming"), (TODAY, "running"), (TODAY + timedelta(days=1), "cycling")])

    def test_sessions_done_today_are_skipped(self):
        first = schedule.upcoming(self.WEEK, TODAY, Counter({"swimming": 1}))
        self.assertEqual(first[0][1].sport, "running")

    def test_labels(self):
        day, session = schedule.upcoming(self.WEEK, TODAY, Counter({"swimming": 1, "running": 1}))[0]
        info = schedule.payload(day, session, TODAY)
        self.assertEqual((info["when"], info["title"]), ("Tomorrow morning", "Long ride"))
        self.assertEqual(schedule.title(planned(0, "strength", "strength")), "Strength session")


def ctx(sessions=(), **kwargs):
    return overview.Context(today=TODAY, sessions=list(sessions), **kwargs)


def ride(days_ago_, watts, seconds=3600):
    return overview.Session(TODAY - timedelta(days=days_ago_), "cycling", minutes=seconds / 60, avg_power=watts, power_seconds=seconds)


class OverviewTests(SimpleTestCase):
    def test_cycling_power_trend_and_plan_aware_advice(self):
        rides = [ride(3, 160), ride(10, 150), ride(35, 140), ride(40, 140)]
        up = {"cycling": overview.NextUp("Tomorrow", "Intervals ride", "intervals")}
        hard = ctx(rides, next_session=up, ftp_set=True, ride_suggestion=("Threshold 2 × 15", "since your last hard ride was a few days ago", True))
        first, second = overview.cycling(hard)
        self.assertEqual(first, "Your rides averaged 155 W over the last 4 weeks, up 11% on the 4 before.")
        self.assertEqual(second, "Next ride (tomorrow): Threshold 2 × 15, since your last hard ride was a few days ago.")
        tired = ctx(rides, next_session=up, ftp_set=True, ride_suggestion=("Recovery spin", "to recover after two hard days", False))
        self.assertIn("swap the intervals for recovery spin", overview.cycling(tired)[1])
        long_ride = ctx(rides, next_session={"cycling": overview.NextUp("Saturday", "Long ride", "long")}, ftp_set=True,
                        ride_suggestion=("Threshold 2 × 15", "since your last hard ride was a few days ago", True))
        self.assertIn("as planned", overview.cycling(long_ride)[1])

    def test_sentences_stay_short(self):
        rides = [ride(3, 160), ride(35, 140)]
        for sport, writer in overview.WRITERS.items():
            for sentence in writer(ctx(rides, ftp_set=False)):
                self.assertLessEqual(len(sentence.split()), 20, (sport, sentence))

    def test_running_eases_off_after_a_hard_run(self):
        runs = [overview.Session(TODAY - timedelta(days=1), "running", minutes=40, distance_m=8000, intensity_rank=4)]
        plan = {"running": overview.NextUp("Today", "Intervals run", "intervals")}
        self.assertEqual(overview.running(ctx(runs, next_session=plan))[1],
                         "Next run (today): swap it for an easy run; your last run was hard.")

    def test_strength_sentence_names_the_target(self):
        lifts = [overview.Session(TODAY - timedelta(days=2), "strength")]
        target = {"display": "Squat 190 × 7"}
        plan = {"strength": overview.NextUp("Today", "Strength session", "strength")}
        self.assertEqual(overview.strength(ctx(lifts, lift_target=target, next_session=plan))[1], "Next lift (today): squat 190 × 7.")

    def test_card_lines_are_short_and_concrete(self):
        def line(sport, focus, **kwargs):
            plan = {sport: overview.NextUp("Today", "Session", focus)}
            return overview.card_target(ctx(next_session=plan, **kwargs), sport)

        self.assertEqual(line("strength", "strength", lift_target={"display": "Squat 190 × 7"}), "Squat 190 × 7")
        self.assertIsNone(line("strength", "strength"))
        self.assertEqual(line("cycling", "long", ftp=250), "Zone 2, 140–189 W")
        self.assertEqual(line("cycling", "long"), "Zone 2")
        hard = ("Threshold 2 × 15", "since your last hard ride was a few days ago", True)
        tired = ("Recovery spin", "to recover after two hard days", False)
        self.assertEqual(line("cycling", "intervals", ride_suggestion=hard, ftp=250), "Threshold 2 × 15")
        self.assertEqual(line("cycling", "intervals", ride_suggestion=tired, ftp=250), "Recovery spin instead")
        self.assertEqual(line("cycling", "long", ride_suggestion=tired, ftp=250), "Recovery spin instead")
        self.assertEqual(line("running", "easy", threshold_hr=165), "Zone 2, 114–138 bpm")
        self.assertEqual(line("running", "tempo", threshold_hr=165), "Tempo, 139–156 bpm")
        self.assertEqual(line("swimming", "technique"), "Drills, then steady 100s")
        self.assertEqual(line("swimming", "intervals"), "8 × 100, generous rest")

    def test_running_card_eases_off_after_a_hard_run(self):
        runs = [overview.Session(TODAY - timedelta(days=1), "running", minutes=40, intensity_rank=4)]
        plan = {"running": overview.NextUp("Today", "Tempo run", "tempo")}
        self.assertEqual(overview.card_target(ctx(runs, next_session=plan), "running"), "Easy instead, zone 2")

    def test_empty_sports_say_so(self):
        self.assertEqual(overview.swimming(ctx())[0], "No swims yet.")


def trend_ride(days, best20):
    day = TODAY - timedelta(days=days)
    return cycling_trend.Ride(days, day, "Ride", 60, best20)


class PowerTrendTests(SimpleTestCase):
    def test_projection_extends_a_rising_trend(self):
        rides = [trend_ride(7 * w + 1, 230 - 2 * w) for w in range(8)]  # +2 W a week, newest highest
        result = cycling_trend.projection(rides, TODAY, current_ftp=220)
        self.assertTrue(result["available"])
        self.assertEqual(result["per_week"], 1.9)  # 95% of 2 W
        self.assertGreater(result["watts"], 220)
        self.assertIn("If the trend holds", result["text"])

    def test_no_projection_when_flat_sparse_or_too_steep(self):
        flat = [trend_ride(7 * w + 1, 230) for w in range(8)]
        self.assertFalse(cycling_trend.projection(flat, TODAY, 220)["available"])
        sparse = [trend_ride(1, 250), trend_ride(9, 240)]
        self.assertIn("Not enough", cycling_trend.projection(sparse, TODAY, 220)["text"])
        steep = [trend_ride(7 * w + 1, 300 - 12 * w) for w in range(8)]
        self.assertIn("faster than a trend can be trusted", cycling_trend.projection(steep, TODAY, 220)["text"])


class CoachApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("rider@example.com")
        self.client = client_for(self.user)

    def put_week(self, days):
        return self.client.put("/api/schedule/week/", json.dumps({"days": days}), content_type="application/json")

    def test_schedule_round_trip_and_next_session(self):
        self.assertEqual(self.client.get("/api/next-session/").json()["status"], "no_schedule")
        every_day = [{"weekday": d, "sessions": [{"sport": "running", "focus": "easy", "minutes": 40}]} for d in range(7)]
        response = self.put_week(every_day)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["days"][3]["sessions"]), 1)
        nxt = self.client.get("/api/next-session/").json()
        self.assertEqual((nxt["status"], nxt["session"]["sport"], nxt["session"]["day_label"]), ("ready", "running", None))
        self.assertEqual(nxt["session"]["target"], "Zone 2")  # no threshold heart rate set
        self.assertNotIn("after", nxt)

    def test_next_session_names_the_day_unless_it_is_today(self):
        tomorrow = (dj_timezone.now().date() + timedelta(days=1)).weekday()
        self.put_week([{"weekday": tomorrow, "sessions": [{"sport": "swimming", "focus": "technique"}]}])
        self.assertEqual(self.client.get("/api/next-session/").json()["session"]["day_label"], "Tomorrow")

    def test_next_lift_target_comes_from_the_last_session(self):
        self.user.profile.weight_unit = "lb"
        self.user.profile.save()
        self.put_week([{"weekday": d, "sessions": [{"sport": "strength", "focus": "strength"}]} for d in range(7)])
        self.assertIsNone(self.client.get("/api/next-session/").json()["session"]["target"])
        for days, reps in ((9, 6), (2, 6)):
            response = post_json(self.client, "/api/strength/sessions/", {
                "started_at": days_ago(days).isoformat(), "weight_unit": "lb",
                "sets": [{"exercise": "squat", "weight": 190, "reps": reps}]})
            self.assertEqual(response.status_code, 201)
        self.assertEqual(self.client.get("/api/next-session/").json()["session"]["target"], "Squat 190 × 7")
        self.assertIn("squat 190 × 7", self.client.get("/api/overview/strength/").json()["sentences"][1])

    def test_schedule_validation(self):
        self.assertEqual(self.put_week([{"weekday": 1, "sessions": []}, {"weekday": 1, "sessions": []}]).status_code, 400)
        self.assertEqual(self.put_week([{"weekday": 1, "sessions": [{"sport": "rowing", "focus": "easy"}]}]).status_code, 400)
        too_many = [{"sport": "running", "focus": "easy"}] * 5
        self.assertEqual(self.put_week([{"weekday": 1, "sessions": too_many}]).status_code, 400)

    def test_overview_and_power_trend(self):
        post_json(self.client, "/api/ftp/", {"watts": 250})
        upload = self.client.post("/api/imports/fit/", {"file": SimpleUploadedFile("r.fit", ride_file(days_ago(2), "endurance_60"))})
        self.assertEqual(upload.status_code, 201)
        cycling = self.client.get("/api/overview/cycling/").json()
        self.assertEqual(len(cycling["sentences"]), 2)
        self.assertIn("W over the last 4 weeks", cycling["sentences"][0])
        trend = self.client.get("/api/cycling/power-trend/").json()
        self.assertEqual(len(trend["weeks"]), 26)
        weighted = next(s for s in trend["series"] if s["key"] == "weighted")
        self.assertEqual(len([p for p in weighted["points"] if p["value"]]), 1)
        self.assertEqual(trend["ftp"]["setting_watts"], 250)
        self.assertEqual(self.client.get("/api/overview/rowing/").status_code, 404)
        self.assertEqual(self.client.get("/api/cycling/power-trend/", {"range": "2w"}).status_code, 400)

    def test_other_athletes_schedules_are_separate(self):
        self.put_week([{"weekday": d, "sessions": [{"sport": "running", "focus": "easy"}]} for d in range(7)])
        other = client_for(make_user("other@example.com"))
        self.assertEqual(other.get("/api/next-session/").json()["status"], "no_schedule")
        self.assertEqual(sum(len(d["sessions"]) for d in other.get("/api/schedule/week/").json()["days"]), 0)

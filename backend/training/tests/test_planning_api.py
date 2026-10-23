"""Ride analysis, FTP, next-workout, and schedule endpoints."""

import json
from datetime import datetime, time, timedelta, timezone

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.utils import timezone as dj_timezone
from knox.models import AuthToken

from accounts.models import Profile, User
from training.fixtures import FitBuilder
from training.models import Activity, ActivityStream, PlannedWorkout, Recommendation
from training.workouts import WORKOUTS

UTC = timezone.utc


def make_user(email):
    user = User.objects.create_user(email=email, password="quiet-harbour-71")
    Profile.objects.create(user=user, time_zone="UTC")
    return user


def client_for(user):
    _, token = AuthToken.objects.create(user)
    return Client(headers={"Authorization": f"Token {token}"})


def days_ago(n, hour=12):
    today = dj_timezone.now().astimezone(UTC).date()
    return datetime.combine(today - timedelta(days=n), time(hour), UTC)


def ride_file(start, workout_key, **kwargs) -> bytes:
    builder = FitBuilder(created=start)
    builder.powered_ride(start, WORKOUTS[workout_key].fractions(), ftp=250, threshold_hr=165, **kwargs)
    return builder.to_bytes()


def post_json(client, url, body):
    return client.post(url, json.dumps(body), content_type="application/json")


class PlanningTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("rider@example.com")
        self.client = client_for(self.user)

    def upload(self, data, name="ride.fit", client=None):
        response = (client or self.client).post("/api/imports/fit/", {"file": SimpleUploadedFile(name, data)})
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()["activities"][0]["id"]

    def set_ftp(self, watts=250, client=None, **extra):
        return post_json(client or self.client, "/api/ftp/", {"watts": watts, **extra})


class AnalysisTests(PlanningTestCase):
    def test_imported_ride_is_analysed_with_zones_once_ftp_and_threshold_are_set(self):
        ride_id = self.upload(ride_file(days_ago(2), "threshold_2x15", pause_at=1800, pause_s=180, seed=1))
        stream = ActivityStream.objects.get(activity_id=ride_id)
        self.assertEqual(len(stream.offsets), WORKOUTS["threshold_2x15"].seconds)

        before = self.client.get(f"/api/activities/{ride_id}/analysis/").json()
        self.assertTrue(before["available"])
        self.assertIsNone(before["power_zones"])
        self.assertIn("Set your FTP", " ".join(before["limits"]))
        self.assertEqual(before["classification"]["category"], "unknown")

        self.set_ftp(250, effective_date=(days_ago(10).date()).isoformat())
        self.client.patch("/api/profile/", json.dumps({"threshold_hr": 165}), content_type="application/json")
        after = self.client.get(f"/api/activities/{ride_id}/analysis/").json()
        keys = {m["key"] for m in after["metrics"]}
        self.assertTrue({"average_power", "weighted_power", "intensity", "load", "average_hr", "efficiency"} <= keys)
        self.assertEqual(len(after["power_zones"]), 7)
        self.assertEqual(len(after["hr_zones"]), 5)
        self.assertEqual(after["classification"]["category"], "threshold")
        self.assertEqual(sorted(set(after["series"]["segment"])), [0, 1])  # the café stop breaks the line
        self.assertLessEqual(len(after["series"]["t"]), 610)

    def test_manual_activity_has_no_analysis(self):
        manual = post_json(self.client, "/api/activities/", {"sport": "cycling", "started_at": days_ago(1).isoformat(),
                                                             "distance": 20, "distance_unit": "km", "timer_seconds": 3600}).json()
        response = self.client.get(f"/api/activities/{manual['id']}/analysis/").json()
        self.assertFalse(response["available"])
        self.assertFalse(manual["has_samples"])

    def test_ftp_on_the_ride_date_is_used(self):
        ride_id = self.upload(ride_file(days_ago(5), "endurance_60", seed=2))
        self.set_ftp(200, effective_date=days_ago(30).date().isoformat())
        self.set_ftp(300, effective_date=days_ago(1).date().isoformat())  # set after the ride
        analysis = self.client.get(f"/api/activities/{ride_id}/analysis/").json()
        self.assertEqual(analysis["ftp"]["watts"], 200)


class NextWorkoutTests(PlanningTestCase):
    def test_needs_ftp_first(self):
        data = self.client.get("/api/next-workout/").json()
        self.assertEqual(data["status"], "needs_ftp")
        self.assertIsNone(data["recommendation"])

    def test_after_a_threshold_ride_yesterday_it_suggests_an_easy_ride_and_explains_why(self):
        self.set_ftp(250, effective_date=days_ago(30).date().isoformat())
        self.upload(ride_file(days_ago(5), "endurance_90", seed=3), "a.fit")
        self.upload(ride_file(days_ago(3), "endurance_60", seed=4), "b.fit")
        self.upload(ride_file(days_ago(1), "threshold_2x15", seed=5), "c.fit")
        data = self.client.get("/api/next-workout/").json()
        rec = data["recommendation"]
        self.assertEqual((rec["rule"]["id"], rec["workout"]["key"]), ("after-hard-session", "endurance_60"))
        self.assertIn("yesterday", rec["headline"])
        self.assertEqual(rec["evidence"][0]["category"], "threshold")
        self.assertTrue(rec["limits"])
        self.assertIn("W", rec["workout"]["steps"][1]["watts"])  # watts from the current FTP

    def test_the_same_situation_is_logged_once_and_responses_are_recorded(self):
        self.set_ftp(250)
        first = self.client.get("/api/next-workout/").json()["recommendation"]
        second = self.client.get("/api/next-workout/").json()["recommendation"]
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(Recommendation.objects.count(), 1)

        response = post_json(self.client, "/api/schedule/", {
            "workout_key": first["alternatives"][0]["key"], "date": dj_timezone.now().date().isoformat(),
            "recommendation_id": first["id"]})
        self.assertEqual(response.status_code, 201, response.content)
        log = Recommendation.objects.get()
        self.assertEqual((log.response, log.chosen_workout_key), ("accepted", first["alternatives"][0]["key"]))
        self.assertEqual(self.client.get("/api/next-workout/").json()["scheduled"][0]["when"], "Today")

    def test_dismissing_is_recorded(self):
        self.set_ftp(250)
        rec = self.client.get("/api/next-workout/").json()["recommendation"]
        self.assertEqual(post_json(self.client, f"/api/recommendations/{rec['id']}/response/", {"response": "dismissed"}).status_code, 204)
        self.assertEqual(Recommendation.objects.get().response, "dismissed")

    def test_workout_preview_uses_a_given_ftp(self):
        data = self.client.get("/api/workouts/forty_twenty/", {"ftp": 285}).json()
        on = next(s for s in data["steps"] if s["label"] == "40 s on")
        self.assertEqual(on["watts"], "342 W")  # 120% of 285
        self.assertEqual(self.client.get("/api/workouts/forty_twenty/", {"ftp": 9999}).status_code, 400)
        self.assertEqual(self.client.get("/api/workouts/not_a_workout/").status_code, 404)


class ScheduleAndIsolationTests(PlanningTestCase):
    def test_schedule_rejects_past_dates_and_unknown_workouts(self):
        yesterday = (dj_timezone.now().date() - timedelta(days=1)).isoformat()
        self.assertEqual(post_json(self.client, "/api/schedule/", {"workout_key": "endurance_60", "date": yesterday}).status_code, 400)
        self.assertEqual(post_json(self.client, "/api/schedule/", {"workout_key": "nope", "date": dj_timezone.now().date().isoformat()}).status_code, 400)

    def test_other_athletes_cannot_see_or_change_your_data(self):
        ride_id = self.upload(ride_file(days_ago(2), "endurance_60", seed=6))
        self.set_ftp(250)
        rec = self.client.get("/api/next-workout/").json()["recommendation"]
        planned = post_json(self.client, "/api/schedule/", {"workout_key": "endurance_60", "date": dj_timezone.now().date().isoformat()}).json()
        ftp_id = self.client.get("/api/ftp/").json()["current"]["id"]

        other = client_for(make_user("other@example.com"))
        self.assertEqual(other.get(f"/api/activities/{ride_id}/analysis/").status_code, 404)
        self.assertEqual(post_json(other, f"/api/recommendations/{rec['id']}/response/", {"response": "dismissed"}).status_code, 404)
        self.assertEqual(other.delete(f"/api/schedule/{planned['id']}/").status_code, 404)
        self.assertEqual(other.delete(f"/api/ftp/{ftp_id}/").status_code, 404)
        self.assertEqual(post_json(other, "/api/schedule/", {"workout_key": "endurance_60", "date": dj_timezone.now().date().isoformat(),
                                                             "recommendation_id": rec["id"]}).status_code, 404)
        self.assertEqual(other.get("/api/schedule/").json(), [])
        self.assertIsNone(other.get("/api/ftp/").json()["current"])
        self.assertTrue(PlannedWorkout.objects.filter(pk=planned["id"]).exists())

    def test_export_includes_ftp_schedule_and_recommendations(self):
        self.set_ftp(260)
        rec = self.client.get("/api/next-workout/").json()["recommendation"]
        post_json(self.client, f"/api/recommendations/{rec['id']}/response/", {"response": "dismissed"})
        export = self.client.get("/api/account/export/").json()
        self.assertEqual(export["ftp_history"][0]["watts"], 260)
        self.assertEqual(export["recommendations"][0]["response"], "dismissed")

    def test_deleting_a_ride_removes_its_samples(self):
        ride_id = self.upload(ride_file(days_ago(2), "recovery_30", seed=8))
        self.client.delete(f"/api/activities/{ride_id}/")
        self.assertFalse(Activity.objects.filter(pk=ride_id).exists())
        self.assertFalse(ActivityStream.objects.exists())

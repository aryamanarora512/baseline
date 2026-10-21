"""Activities, import, and progress endpoints, exercised the way the iOS app calls them."""

import json
from datetime import datetime, time, timedelta, timezone

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from knox.models import AuthToken

from accounts.models import Profile, User
from training.fixtures import FitBuilder, single
from training.models import Activity, ImportedFile

UTC = timezone.utc


def make_user(email):
    user = User.objects.create_user(email=email, password="quiet-harbour-71")
    Profile.objects.create(user=user, distance_unit="km", swim_unit="yd")
    return user


def client_for(user) -> Client:
    _, token = AuthToken.objects.create(user)
    return Client(headers={"Authorization": f"Token {token}"})


def last_week_at(day: int, hour: int = 12) -> datetime:
    """A time in the previous complete Monday-based week (UTC), so tests don't depend on today's weekday."""
    today = datetime.now(UTC).date()
    monday = today - timedelta(days=today.weekday()) - timedelta(weeks=1)
    return datetime.combine(monday + timedelta(days=day), time(hour), UTC)


def upload(client, data: bytes, name="ride.fit", preview=False):
    url = "/api/imports/fit/preview/" if preview else "/api/imports/fit/"
    return client.post(url, {"file": SimpleUploadedFile(name, data, content_type="application/octet-stream")})


def manual(client, **fields):
    body = {"sport": "cycling", "started_at": last_week_at(1).isoformat(), "distance": 20, "distance_unit": "km",
            "timer_seconds": 3600, **fields}
    return client.post("/api/activities/", json.dumps(body), content_type="application/json")


def last_complete_week(client, **params):
    query = {"sport": "cycling", "metric": "distance", "range": "8w", **params}
    data = client.get("/api/progress/", query).json()
    return data, data["weeks"][-2]


class APITestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.alice = make_user("alice@example.com")
        self.client = client_for(self.alice)


class ImportTests(APITestCase):
    def test_importing_a_ride_updates_progress(self):
        response = upload(self.client, single("ride", last_week_at(2), 90, 42.5, ascent_m=300))
        self.assertEqual(response.status_code, 201, response.content)
        activity = response.json()["activities"][0]
        self.assertEqual((activity["sport"], activity["source"]), ("cycling", "fit"))
        self.assertEqual(activity["display"]["distance"], "42.5 km")
        self.assertEqual(activity["source_detail"]["file_name"], "ride.fit")
        _, week = last_complete_week(self.client)
        self.assertEqual(week["display"], "42.5 km")

    def test_same_file_twice_is_rejected_and_totals_do_not_change(self):
        data = single("ride", last_week_at(2), 90, 42.5)
        upload(self.client, data)
        again = upload(self.client, data, name="renamed.fit")
        self.assertEqual(again.status_code, 409)
        self.assertEqual(Activity.objects.count(), 1)
        self.assertEqual(last_complete_week(self.client)[1]["display"], "42.5 km")

    def test_damaged_or_wrong_files_leave_nothing_behind(self):
        damaged = bytearray(single("ride", last_week_at(2), 90, 42.5))
        damaged[30] ^= 0xFF
        for data, name in [(bytes(damaged), "ride.fit"), (b"PK\x03\x04zip", "export.zip"), (b"junk", "ride.fit")]:
            with self.subTest(name=name):
                response = upload(self.client, data, name=name)
                self.assertEqual(response.status_code, 400)
                self.assertTrue(response.json()["detail"])
        self.assertFalse(ImportedFile.objects.exists())
        self.assertFalse(Activity.objects.exists())

    def test_preview_saves_nothing_and_flags_possible_duplicates(self):
        manual(self.client, started_at=last_week_at(2, 12).isoformat())
        response = upload(self.client, single("ride", last_week_at(2, 12) + timedelta(minutes=3), 90, 42.5), preview=True)
        self.assertEqual(response.status_code, 200)
        session = response.json()["sessions"][0]
        self.assertEqual(len(session["possible_duplicates"]), 1)
        self.assertEqual(session["possible_duplicates"][0]["source"], "Logged manually")
        self.assertIsNone(response.json()["already_imported"])
        self.assertEqual(Activity.objects.filter(source="fit").count(), 0)

    def test_multisport_legs_count_once_and_transitions_are_disclosed(self):
        b = FitBuilder(created=last_week_at(5))
        t = b.open_water(last_week_at(5), 30, 1500)
        t = b.transition(t, 120)
        t = b.ride(t, 80, 40)
        t = b.transition(t, 60)
        b.run(t, 45, 10)
        imported = upload(self.client, b.to_bytes(), name="race.fit").json()["activities"]
        self.assertEqual(len(imported), 5)
        self.assertEqual(len({a["multisport_group"] for a in imported}), 1)
        data, week = last_complete_week(self.client, sport="triathlon", metric="time")
        self.assertEqual(week["display"], "2 h 35 min")
        self.assertEqual(data["disclosures"], ["2 transitions in this period aren't counted as training."])

    def test_deleting_the_last_activity_of_a_file_allows_reimport(self):
        data = single("ride", last_week_at(2), 90, 42.5)
        activity_id = upload(self.client, data).json()["activities"][0]["id"]
        self.assertEqual(self.client.delete(f"/api/activities/{activity_id}/").status_code, 204)
        self.assertFalse(ImportedFile.objects.exists())
        self.assertEqual(last_complete_week(self.client)[1]["status"], "none_recorded")
        self.assertEqual(upload(self.client, data).status_code, 201)


class ManualActivityTests(APITestCase):
    def test_manual_swim_converts_units_and_supports_pace(self):
        response = manual(self.client, sport="swimming", distance=2000, distance_unit="yd", environment="pool",
                          pool_length=25, pool_length_unit="yd", timer_seconds=2700, active_swim_seconds=1800)
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertEqual(body["display"]["distance"], "2,000 yd")
        self.assertEqual(body["display"]["pace"], "1:30 /100 yd")
        _, week = last_complete_week(self.client, sport="swimming", metric="pace")
        self.assertEqual(week["display"], "1:30 /100 yd")

    def test_validation_explains_what_is_wrong(self):
        cases = [
            ({"sport": "swimming", "distance": None}, "distance"),
            ({"timer_seconds": 4000, "elapsed_seconds": 3000}, "timer_seconds"),
            ({"sport": "cycling", "environment": "pool"}, "environment"),
            ({"sport": "swimming", "distance": 1000, "distance_unit": "yd", "timer_seconds": 600,
              "active_swim_seconds": 900}, "active_swim_seconds"),
        ]
        for fields, field in cases:
            with self.subTest(field=field):
                response = manual(self.client, **fields)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json())

    def test_editing_and_deleting_change_the_chart(self):
        activity_id = manual(self.client).json()["id"]
        self.assertEqual(last_complete_week(self.client)[1]["display"], "20.0 km")

        replacement = {"sport": "cycling", "started_at": last_week_at(1).isoformat(), "distance": 35,
                       "distance_unit": "km", "timer_seconds": 3600}
        response = self.client.put(f"/api/activities/{activity_id}/", json.dumps(replacement), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(last_complete_week(self.client)[1]["display"], "35.0 km")

        self.client.patch(f"/api/activities/{activity_id}/", json.dumps({"environment": "indoor"}), content_type="application/json")
        self.assertEqual(last_complete_week(self.client, include_indoor="false")[1]["status"], "none_recorded")

        self.client.delete(f"/api/activities/{activity_id}/")
        self.assertEqual(last_complete_week(self.client)[1]["status"], "none_recorded")

    def test_imported_measurements_cannot_be_overwritten(self):
        activity_id = upload(self.client, single("ride", last_week_at(2), 90, 42.5)).json()["activities"][0]["id"]
        response = self.client.put(f"/api/activities/{activity_id}/", json.dumps(
            {"sport": "cycling", "started_at": last_week_at(2).isoformat(), "distance": 100, "distance_unit": "km"}),
            content_type="application/json")
        self.assertEqual(response.status_code, 400)
        renamed = self.client.patch(f"/api/activities/{activity_id}/", json.dumps({"name": "Club ride"}), content_type="application/json")
        self.assertEqual(renamed.json()["name"], "Club ride")


class ProgressSettingsTests(APITestCase):
    def test_week_start_setting_regroups_activities(self):
        sunday = last_week_at(6)  # the Sunday that ends last Monday-based week
        manual(self.client, started_at=sunday.isoformat())
        _, monday_week = last_complete_week(self.client)
        self.assertEqual(monday_week["display"], "20.0 km")

        Profile.objects.filter(user=self.alice).update(week_start="sunday")
        data = self.client.get("/api/progress/", {"sport": "cycling", "metric": "distance", "range": "8w"}).json()
        self.assertEqual(data["week_starts_on"], "sunday")
        sunday_week = next(w for w in data["weeks"] if w["start"] == sunday.date().isoformat())
        self.assertEqual(sunday_week["display"], "20.0 km")

    def test_bad_parameters_are_explained(self):
        for params, field in [({"sport": "golf"}, "sport"), ({"sport": "cycling", "metric": "pace"}, "metric"),
                              ({"sport": "cycling", "range": "3d"}, "range")]:
            with self.subTest(params=params):
                response = self.client.get("/api/progress/", params)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json())
        not_a_week_start = last_week_at(2).date().isoformat()
        response = self.client.get("/api/progress/week/", {"sport": "cycling", "metric": "distance", "week": not_a_week_start})
        self.assertEqual(response.status_code, 400)


class IsolationTests(APITestCase):
    def setUp(self):
        super().setUp()
        self.alice_ride = manual(self.client, name="Alice's ride").json()["id"]
        self.bob = make_user("bob@example.com")
        self.bob_client = client_for(self.bob)

    def test_another_athletes_activities_are_not_found(self):
        url = f"/api/activities/{self.alice_ride}/"
        self.assertEqual(self.bob_client.get(url).status_code, 404)
        self.assertEqual(self.bob_client.patch(url, json.dumps({"name": "x"}), content_type="application/json").status_code, 404)
        self.assertEqual(self.bob_client.delete(url).status_code, 404)
        self.assertTrue(Activity.objects.filter(pk=self.alice_ride, name="Alice's ride").exists())

    def test_lists_progress_and_evidence_only_include_your_own_activities(self):
        self.assertEqual(self.bob_client.get("/api/activities/").json()["count"], 0)
        data, week = last_complete_week(self.bob_client)
        self.assertFalse(data["has_activities"])
        self.assertEqual(week["status"], "none_recorded")
        evidence = self.bob_client.get("/api/progress/week/", {"sport": "cycling", "metric": "distance", "week": week["start"]}).json()
        self.assertEqual(evidence["activities"], [])

    def test_export_contains_only_your_own_activities_and_files(self):
        upload(self.client, single("ride", last_week_at(2), 90, 42.5), name="alice-ride.fit")
        upload(self.bob_client, single("run", last_week_at(3), 40, 8.0), name="bob-run.fit")
        export = self.client.get("/api/account/export/").json()
        self.assertEqual(export["format_version"], 2)
        self.assertEqual(sorted(a["name"] for a in export["activities"]), ["Afternoon ride", "Alice's ride"])
        self.assertEqual([f["file_name"] for f in export["imported_files"]], ["alice-ride.fit"])
        self.assertNotIn("bob-run.fit", json.dumps(export))

    def test_the_same_file_can_be_imported_by_two_athletes(self):
        data = single("ride", last_week_at(2), 90, 42.5)
        self.assertEqual(upload(self.client, data).status_code, 201)
        self.assertEqual(upload(self.bob_client, data).status_code, 201)

    def test_requests_without_a_token_are_unauthorized(self):
        anonymous = Client()
        self.assertEqual(anonymous.get("/api/activities/").status_code, 401)
        self.assertEqual(anonymous.get("/api/progress/", {"sport": "cycling"}).status_code, 401)
        self.assertEqual(upload(anonymous, b"x").status_code, 401)

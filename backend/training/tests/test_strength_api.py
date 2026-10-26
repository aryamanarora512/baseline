"""Weightlifting endpoints: logging sessions, the catalog, and progress per exercise."""

import json

from django.core.cache import cache
from django.test import TestCase

from training.models import Activity, StrengthSet
from training.tests.test_planning_api import client_for, days_ago, make_user, post_json


def session_body(*sets, unit="lb", **extra):
    return {"started_at": days_ago(1, hour=18).isoformat(), "weight_unit": unit,
            "sets": [{"exercise": e, "weight": w, "reps": r} for e, w, r in sets], **extra}


class StrengthApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("lifter@example.com")
        self.client = client_for(self.user)

    def log(self, *sets, client=None, **extra):
        response = post_json(client or self.client, "/api/strength/sessions/", session_body(*sets, **extra))
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def test_logging_a_session_stores_kilograms_in_order(self):
        created = self.log(("squat", 135, 8), ("squat", 155, 5), ("pull_up", 0, 10))
        self.assertEqual(created["sport"], "strength")
        self.assertEqual(created["name"], "Evening lift")
        self.assertEqual(created["strength"]["summary"], "2 exercises · 3 sets")
        self.assertEqual([g["name"] for g in created["strength"]["exercises"]], ["Squat (barbell)", "Pull-up"])
        self.assertEqual(created["strength"]["exercises"][0]["sets"][1]["display"], "70.3 kg × 5")  # profile unit is kg
        rows = list(StrengthSet.objects.filter(activity_id=created["id"]))
        self.assertEqual([r.position for r in rows], [0, 1, 2])
        self.assertAlmostEqual(rows[0].weight_kg, 61.235, places=3)
        self.assertIsNone(Activity.objects.get(pk=created["id"]).distance_m)  # never a fake distance or time

    def test_sets_display_in_the_profile_unit(self):
        self.user.profile.weight_unit = "lb"
        self.user.profile.save()
        created = self.log(("squat", 135, 8))
        self.assertEqual(created["strength"]["exercises"][0]["sets"][0]["display"], "135 lb × 8")

    def test_rejects_empty_unknown_or_impossible_sets(self):
        cases = [
            (session_body(), "sets"),
            (session_body(("deadlift_machine", 100, 5)), "sets"),
            (session_body(("squat", 0, 5)), "sets"),  # a barbell lift needs a weight
            (session_body(("squat", 2000, 5)), "sets"),  # over any recorded lift: a unit mix-up
            (session_body(("squat", 100, 0)), "sets"),
        ]
        for body, field in cases:
            response = post_json(self.client, "/api/strength/sessions/", body)
            self.assertEqual(response.status_code, 400, body)
            self.assertIn(field, response.json())
        self.assertFalse(Activity.objects.exists())

    def test_rejects_a_session_in_the_future(self):
        body = session_body(("squat", 100, 5), started_at=days_ago(-2).isoformat())
        self.assertEqual(post_json(self.client, "/api/strength/sessions/", body).status_code, 400)

    def test_bodyweight_exercise_accepts_zero_added_weight(self):
        self.log(("nordic_curl", 0, 6))

    def test_replacing_a_session_replaces_every_set(self):
        created = self.log(("squat", 100, 5), ("squat", 100, 5), unit="kg")
        body = session_body(("row", 60, 10), unit="kg", name="Pull day", notes="Felt strong")
        response = self.client.put(f"/api/strength/sessions/{created['id']}/", json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["name"], "Pull day")
        self.assertEqual(list(StrengthSet.objects.values_list("exercise", "reps")), [("row", 10)])

    def test_generic_activity_put_does_not_touch_sets(self):
        created = self.log(("squat", 100, 5), unit="kg")
        response = self.client.put(f"/api/activities/{created['id']}/", json.dumps({"sport": "running"}),
                                   content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(StrengthSet.objects.count(), 1)

    def test_deleting_the_activity_deletes_its_sets(self):
        created = self.log(("squat", 100, 5), unit="kg")
        self.assertEqual(self.client.delete(f"/api/activities/{created['id']}/").status_code, 204)
        self.assertFalse(StrengthSet.objects.exists())

    def test_sessions_appear_in_activities_with_their_sets(self):
        self.log(("squat", 100, 5), unit="kg")
        listed = self.client.get("/api/activities/", {"sport": "strength"}).json()
        self.assertEqual(listed["count"], 1)
        self.assertEqual(listed["results"][0]["strength"]["set_count"], 1)
        # Endurance activities carry no strength block.
        post_json(self.client, "/api/activities/", {"sport": "running", "started_at": days_ago(2).isoformat(),
                                                    "distance": 5, "distance_unit": "km"})
        run = self.client.get("/api/activities/", {"sport": "running"}).json()["results"][0]
        self.assertIsNone(run["strength"])

    def test_catalog_includes_last_session_to_prefill(self):
        self.log(("squat", 100, 5), ("squat", 105, 3), unit="kg")
        catalog = self.client.get("/api/strength/exercises/").json()
        self.assertEqual([e["key"] for e in catalog["exercises"]][:5],
                         ["squat", "pull_up", "nordic_curl", "shoulder_press", "row"])
        squat = catalog["exercises"][0]
        self.assertEqual([(s["weight"], s["reps"]) for s in squat["last"]["sets"]], [(100, 5), (105, 3)])
        self.assertIsNone(catalog["exercises"][1]["last"])

    def test_progress_per_exercise(self):
        self.log(("squat", 100, 5), unit="kg")
        self.log(("squat", 110, 5), ("bench_press", 80, 5), unit="kg", started_at=days_ago(1, hour=20).isoformat())
        overview = self.client.get("/api/strength/progress/").json()
        self.assertEqual({row["exercise"]["key"] for row in overview["exercises"]}, {"squat", "bench_press"})
        detail = self.client.get("/api/strength/progress/squat/", {"metric": "heaviest", "range": "1m"}).json()
        self.assertEqual([p["value"] for p in detail["points"]], [100, 110])
        self.assertEqual(detail["headline"]["display"], "110 kg")
        self.assertEqual(self.client.get("/api/strength/progress/squat/", {"metric": "most_reps"}).status_code, 400)
        self.assertEqual(self.client.get("/api/strength/progress/squat/", {"range": "2w"}).status_code, 400)
        self.assertEqual(self.client.get("/api/strength/progress/curl_machine/").status_code, 404)

    def test_athletes_never_see_each_others_sets(self):
        created = self.log(("squat", 100, 5), unit="kg")
        other = client_for(make_user("other@example.com"))
        self.assertEqual(other.get("/api/strength/progress/").json()["exercises"], [])
        self.assertIsNone(other.get("/api/strength/exercises/").json()["exercises"][0]["last"])
        self.assertEqual(other.get("/api/strength/progress/squat/").json()["points"], [])
        response = other.put(f"/api/strength/sessions/{created['id']}/", json.dumps(session_body(("squat", 1, 1))),
                             content_type="application/json")
        self.assertEqual(response.status_code, 404)

    def test_export_includes_sets(self):
        self.log(("pull_up", 0, 12))
        export = self.client.get("/api/account/export/").json()
        self.assertEqual(export["format_version"], 4)
        self.assertEqual(export["activities"][0]["strength"]["exercises"][0]["sets"][0]["reps"], 12)

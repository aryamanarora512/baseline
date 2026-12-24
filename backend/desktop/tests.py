"""The Mac app's additions (decision 065): there only when it's the Mac app, open only to it, and
never mixing the invented athlete with a real one."""

import json
import os
import re
from unittest import mock

from django.conf import settings
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import include, path

from accounts.models import User
from accounts.urls import api_urlpatterns, page_urlpatterns
from desktop.mail import LINK, OpenInBrowser
from desktop.sample import EMAIL, sample_athlete
from training.management.commands.load_synthetic_activities import NOTE, PREFIX
from training import fit_format, fit_import, fixtures
from training.models import Activity, FtpRecord, PlannedSession
from training.tests.test_planning_api import client_for, make_user

urlpatterns = [path("api/", include(api_urlpatterns)), path("api/", include("training.urls")), *page_urlpatterns,
               path("api/desktop/", include("desktop.urls"))]


class OnlyOnTheMacTests(TestCase):
    def test_a_deployed_api_has_no_such_address(self):
        self.assertFalse(settings.DESKTOP)
        self.assertEqual(self.client.post("/api/desktop/sample-athlete/").status_code, 404)

    def test_onboarding_says_where_the_age_really_stays(self):
        from coach import onboarding
        age = lambda: next(q for q in onboarding.script(False)["questions"] if q["key"] == "age")["detail"]
        self.assertIn("this phone", age())
        with override_settings(DESKTOP=True):
            self.assertIn("this Mac", age())
            self.assertNotIn("phone", age())


@override_settings(ROOT_URLCONF="desktop.tests")
class SampleAthleteTests(TestCase):
    def setUp(self):  # the Mac app has Baseline's own FIT reader, not Garmin's SDK
        for module, names in ((fit_import, ("Decoder", "Stream")), (fixtures, ("Encoder",))):
            patch = mock.patch.multiple(module, **{name: getattr(fit_format, name) for name in names})
            patch.start()
            self.addCleanup(patch.stop)

    def open(self, **headers):
        return self.client.post("/api/desktop/sample-athlete/", json.dumps({"time_zone": "America/New_York"}),
                                content_type="application/json", headers=headers)

    def test_only_the_app_that_started_the_server_can_open_it(self):
        with mock.patch.dict(os.environ, {"BASELINE_DESKTOP_SECRET": "this-launch"}):
            self.assertEqual(self.open().status_code, 403)
            self.assertEqual(self.open(**{"X-Baseline-Launch": "a-guess"}).status_code, 403)
        with mock.patch.dict(os.environ, {"BASELINE_DESKTOP_SECRET": ""}):  # no secret never means no lock
            self.assertEqual(self.open(**{"X-Baseline-Launch": ""}).status_code, 403)
        self.assertFalse(User.objects.filter(email=EMAIL).exists())

    def test_a_labelled_year_a_plan_and_nobody_elses_data(self):
        someone = make_user("real@example.com")
        with mock.patch.dict(os.environ, {"BASELINE_DESKTOP_SECRET": "this-launch"}):
            opened = self.open(**{"X-Baseline-Launch": "this-launch"})
        self.assertEqual(opened.status_code, 200)
        self.assertIn("sample", opened.json()["account"]["profile"]["display_name"])
        sample = User.objects.get(email=EMAIL)
        activities = Activity.objects.filter(owner=sample)
        self.assertGreater(activities.count(), 200)
        self.assertFalse(activities.exclude(name__startswith=PREFIX).exists())
        self.assertFalse(activities.exclude(notes=NOTE).exists())
        self.assertTrue(all("Invented" in record.note for record in FtpRecord.objects.filter(owner=sample)))
        self.assertTrue(PlannedSession.objects.filter(owner=sample).exists())
        self.assertFalse(sample.has_usable_password())
        self.assertEqual(Activity.objects.filter(owner=someone).count(), 0)
        self.assertEqual(client_for(sample).get("/api/today/").json()["status"], "ready")

        # Opened again the same week, it's the same year, not a second one.
        count = activities.count()
        self.assertEqual(sample_athlete("UTC").pk, sample.pk)
        self.assertEqual(activities.count(), count)


@override_settings(ROOT_URLCONF="desktop.tests", ALLOWED_HOSTS=["127.0.0.1"])
class ResetWithoutEmailTests(TestCase):
    def test_the_link_opens_in_the_browser_and_works(self):
        make_user("local@example.com")
        self.client.post("/api/auth/password-reset/", json.dumps({"email": "local@example.com"}), content_type="application/json",
                         headers={"host": "127.0.0.1:51000"})
        with mock.patch("desktop.mail.subprocess.run") as run:
            self.assertEqual(OpenInBrowser().send_messages(mail.outbox), 1)
        program, link = run.call_args.args[0]
        self.assertEqual(program, "/usr/bin/open")
        page = self.client.get(re.sub(r"^http://[^/]+", "", link), follow=True, headers={"host": "127.0.0.1:51000"})
        self.assertContains(page, "Choose a new password")

    def test_it_opens_nothing_but_its_own_reset_page(self):
        for body in ("http://127.0.0.1:51000/admin/", "https://example.com/reset-password/a/b/", "file:///Applications"):
            self.assertIsNone(LINK.search(body), body)

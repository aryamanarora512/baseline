import json
import re
from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from knox.models import AuthToken

from .models import Profile, User
from .sports import visible_views

PASSWORD = "quiet-harbour-71"


def make_user(email, password=PASSWORD):
    user = User.objects.create_user(email=email, password=password)
    Profile.objects.create(user=user)
    return user


def device(token: str | None = None) -> Client:
    """A client that behaves like one signed-in iOS device."""
    return Client(headers={"Authorization": f"Token {token}"}) if token else Client()


def signed_in(user) -> Client:
    _, token = AuthToken.objects.create(user)
    return device(token)


def post_json(client, url, data=None):
    return client.post(url, json.dumps(data or {}), content_type="application/json")


def patch_json(client, url, data):
    return client.patch(url, json.dumps(data), content_type="application/json")


def delete_json(client, url, data):
    return client.delete(url, json.dumps(data), content_type="application/json")


class APITestCase(TestCase):
    def setUp(self):
        cache.clear()  # throttle counters live in the cache


class VisibleViewsTests(SimpleTestCase):
    def test_triathlon_expands_to_swim_bike_run(self):
        self.assertEqual(visible_views("triathlon", []), ["triathlon", "swimming", "cycling", "running"])

    def test_primary_first_without_duplicates(self):
        self.assertEqual(
            visible_views("strength", ["running", "triathlon"]),
            ["strength", "running", "triathlon", "swimming", "cycling"],
        )

    def test_nothing_selected(self):
        self.assertEqual(visible_views("", []), [])


class SignupAndLoginTests(APITestCase):
    def test_signup_returns_a_working_token_and_an_empty_profile(self):
        response = post_json(Client(), "/api/auth/signup/", {"email": " Athlete@Example.com ", "password": PASSWORD})
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["account"]["email"], "athlete@example.com")
        self.assertEqual(body["account"]["profile"]["primary_sport"], "")
        self.assertFalse(body["account"]["profile"]["setup_complete"])

        me = device(body["token"]).get("/api/account/")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["email"], "athlete@example.com")

    def test_only_a_hash_of_the_token_is_stored(self):
        token = post_json(Client(), "/api/auth/signup/", {"email": "a@example.com", "password": PASSWORD}).json()["token"]
        stored = AuthToken.objects.get()
        self.assertNotEqual(stored.digest, token)
        self.assertNotIn(token, stored.digest)

    def test_duplicate_email_is_rejected_case_insensitively(self):
        make_user("athlete@example.com")
        response = post_json(Client(), "/api/auth/signup/", {"email": "ATHLETE@example.com", "password": PASSWORD})
        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.json())
        self.assertEqual(User.objects.count(), 1)

    def test_weak_password_is_rejected_with_reasons(self):
        response = post_json(Client(), "/api/auth/signup/", {"email": "a@example.com", "password": "password"})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(response.json()["password"])
        self.assertFalse(User.objects.exists())

    def test_login_failure_does_not_reveal_whether_email_exists(self):
        make_user("athlete@example.com")
        wrong_password = post_json(Client(), "/api/auth/login/", {"email": "athlete@example.com", "password": "nope-nope-nope"})
        unknown_email = post_json(Client(), "/api/auth/login/", {"email": "nobody@example.com", "password": "nope-nope-nope"})
        self.assertEqual(wrong_password.status_code, 400)
        self.assertEqual(wrong_password.json(), unknown_email.json())
        self.assertNotIn("token", wrong_password.json())

    def test_logout_revokes_only_this_devices_token(self):
        make_user("athlete@example.com")
        credentials = {"email": "ATHLETE@example.com", "password": PASSWORD}
        phone = device(post_json(Client(), "/api/auth/login/", credentials).json()["token"])
        tablet = device(post_json(Client(), "/api/auth/login/", credentials).json()["token"])

        self.assertEqual(post_json(phone, "/api/auth/logout/").status_code, 204)
        self.assertEqual(phone.get("/api/profile/").status_code, 401)
        self.assertEqual(tablet.get("/api/profile/").status_code, 200)

    def test_expired_token_is_rejected(self):
        user = make_user("athlete@example.com")
        instance, token = AuthToken.objects.create(user)
        AuthToken.objects.filter(pk=instance.pk).update(expiry=timezone.now() - timedelta(minutes=1))
        self.assertEqual(device(token).get("/api/profile/").status_code, 401)

    def test_login_attempts_are_rate_limited(self):
        make_user("athlete@example.com")
        statuses = [
            post_json(Client(), "/api/auth/login/", {"email": "athlete@example.com", "password": "wrong-guess-1"}).status_code
            for _ in range(11)
        ]
        self.assertEqual(statuses[-1], 429)

    def test_api_ignores_browser_session_cookies(self):
        # Only the Authorization header authenticates, so a cookie a browser sends
        # automatically can't act on the API (which is why the API needs no CSRF token).
        browser = Client()
        browser.force_login(make_user("athlete@example.com"))
        self.assertEqual(browser.get("/api/profile/").status_code, 401)


class ProfileTests(APITestCase):
    def setUp(self):
        super().setUp()
        self.client = signed_in(make_user("athlete@example.com"))

    def test_update_profile_and_sports(self):
        response = patch_json(self.client, "/api/profile/", {
            "display_name": "  Sam  ",
            "time_zone": "America/New_York",
            "distance_unit": "mi",
            "weight_unit": "lb",
            "primary_sport": "triathlon",
            "additional_sports": ["strength", "triathlon", "strength"],
            "powerlifting_emphasis": True,
        })
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual(body["display_name"], "Sam")
        self.assertEqual(body["additional_sports"], ["strength"])
        self.assertEqual(body["views"], ["triathlon", "swimming", "cycling", "running", "strength"])

    def test_invalid_values_are_rejected(self):
        for field, value in [("time_zone", "Mars/Olympus"), ("distance_unit", "furlong"), ("primary_sport", "swimming")]:
            with self.subTest(field=field):
                response = patch_json(self.client, "/api/profile/", {field: value})
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json())

    def test_additional_sports_need_a_primary(self):
        response = patch_json(self.client, "/api/profile/", {"additional_sports": ["running"]})
        self.assertEqual(response.status_code, 400)

    def test_changing_primary_sport_later(self):
        patch_json(self.client, "/api/profile/", {"primary_sport": "cycling", "additional_sports": ["running"]})
        response = patch_json(self.client, "/api/profile/", {"primary_sport": "running"})
        self.assertEqual(response.json()["additional_sports"], [])
        self.assertEqual(response.json()["views"], ["running"])


class AccountIsolationTests(APITestCase):
    def setUp(self):
        super().setUp()
        self.alice = make_user("alice@example.com")
        self.bob = make_user("bob@example.com")
        patch_json(signed_in(self.alice), "/api/profile/", {"display_name": "Alice", "goal": "Sub-5 70.3"})

    def test_each_user_sees_only_their_own_profile_and_export(self):
        bob = signed_in(self.bob)
        self.assertEqual(bob.get("/api/profile/").json()["display_name"], "")

        export = bob.get("/api/account/export/")
        self.assertEqual(export.status_code, 200)
        self.assertIn("attachment", export["Content-Disposition"])
        self.assertEqual(export.json()["account"]["email"], "bob@example.com")
        self.assertNotIn("Alice", export.content.decode())

    def test_updates_never_touch_another_users_profile(self):
        patch_json(signed_in(self.bob), "/api/profile/", {"display_name": "Bob"})
        self.alice.profile.refresh_from_db()
        self.assertEqual(self.alice.profile.display_name, "Alice")

    def test_missing_or_made_up_tokens_are_unauthorized(self):
        for client in (device(), device("not-a-real-token")):
            with self.subTest(client=client):
                self.assertEqual(client.get("/api/profile/").status_code, 401)
                self.assertEqual(client.get("/api/account/export/").status_code, 401)
                self.assertEqual(delete_json(client, "/api/account/", {"password": PASSWORD}).status_code, 401)


class AccountDeletionTests(APITestCase):
    def setUp(self):
        super().setUp()
        self.alice = make_user("alice@example.com")
        self.bob = make_user("bob@example.com")
        self.client = signed_in(self.alice)

    def test_wrong_password_keeps_account(self):
        self.assertEqual(delete_json(self.client, "/api/account/", {"password": "not-my-password"}).status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.alice.pk).exists())

    def test_deletion_removes_account_profile_and_tokens_only_for_that_user(self):
        bob = signed_in(self.bob)
        self.assertEqual(delete_json(self.client, "/api/account/", {"password": PASSWORD}).status_code, 204)
        self.assertFalse(User.objects.filter(pk=self.alice.pk).exists())
        self.assertFalse(Profile.objects.filter(user_id=self.alice.pk).exists())
        self.assertFalse(AuthToken.objects.filter(user_id=self.alice.pk).exists())
        self.assertEqual(self.client.get("/api/account/").status_code, 401)
        self.assertEqual(bob.get("/api/account/").status_code, 200)


class PasswordResetTests(APITestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user("athlete@example.com")

    def request_reset_link(self):
        post_json(Client(), "/api/auth/password-reset/", {"email": "athlete@example.com"})
        return re.search(r"https?://[^/\s]+(/reset-password/\S+)", mail.outbox[-1].body).group(1)

    def submit_new_password(self, browser, link, password):
        form_url = browser.get(link).url  # Django swaps the token in the URL for one held in the session
        return browser.post(form_url, {"new_password1": password, "new_password2": password})

    def test_unknown_email_gets_identical_response_and_no_email(self):
        known = post_json(Client(), "/api/auth/password-reset/", {"email": "athlete@example.com"})
        unknown = post_json(Client(), "/api/auth/password-reset/", {"email": "nobody@example.com"})
        self.assertEqual(known.json(), unknown.json())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["athlete@example.com"])

    def test_reset_page_changes_password_once_and_signs_out_every_device(self):
        phone = signed_in(self.user)
        link = self.request_reset_link()

        response = self.submit_new_password(Client(), link, "brighter-morning-58")
        self.assertRedirects(response, "/reset-password/done/")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("brighter-morning-58"))
        self.assertEqual(phone.get("/api/profile/").status_code, 401)

        reused = Client().get(link, follow=True)
        self.assertFalse(reused.context["validlink"])

    def test_weak_new_password_is_rejected_and_nothing_changes(self):
        phone = signed_in(self.user)
        response = self.submit_new_password(Client(), self.request_reset_link(), "12345678")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))
        self.assertEqual(phone.get("/api/profile/").status_code, 200)

    def test_tampered_link_shows_expired_page(self):
        response = Client().get("/reset-password/not-a-uid/abc-def/")
        self.assertFalse(response.context["validlink"])


class DevTokenTests(TestCase):
    """Development sign-in for a simulator: never on a deployed server."""

    def test_it_refuses_without_debug(self):
        from django.core.management import CommandError, call_command
        user = User.objects.create_user(email="dev@example.com", password="unused-dev-pw-48")
        with override_settings(DEBUG=False), self.assertRaises(CommandError):
            call_command("dev_token", user.pk)

    def test_with_debug_it_issues_an_ordinary_token(self):
        from io import StringIO

        from django.core.management import call_command
        user = User.objects.create_user(email="dev@example.com", password="unused-dev-pw-48")
        out = StringIO()
        with override_settings(DEBUG=True):
            call_command("dev_token", user.pk, stdout=out)
        response = self.client.get("/api/account/", HTTP_AUTHORIZATION=f"Token {out.getvalue().strip()}")
        self.assertEqual(response.status_code, 200)

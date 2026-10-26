from django.test import TestCase, override_settings


class HealthCheckTests(TestCase):
    def test_reports_ok_when_the_database_is_reachable(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertEqual(response["Cache-Control"], "no-store")

    @override_settings(ALLOWED_HOSTS=["api.example.com"], SECURE_SSL_REDIRECT=True)
    def test_answers_platform_checks_over_http_with_an_internal_host(self):
        response = self.client.get("/healthz", headers={"Host": "10.0.0.7:8000"})
        self.assertEqual(response.status_code, 200)

    @override_settings(ALLOWED_HOSTS=["api.example.com"], SECURE_SSL_REDIRECT=True)
    def test_other_urls_still_get_the_host_check_and_https_redirect(self):
        self.assertEqual(self.client.get("/api/account/", headers={"Host": "10.0.0.7"}).status_code, 400)
        response = self.client.get("/api/account/", headers={"Host": "api.example.com"})
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], "https://api.example.com/api/account/")

    @override_settings(ALLOWED_HOSTS=["api.example.com"], SECURE_SSL_REDIRECT=True,
                       SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"))
    def test_requests_forwarded_as_https_by_the_proxy_are_not_redirected(self):
        response = self.client.get(
            "/api/account/", headers={"Host": "api.example.com", "X-Forwarded-Proto": "https"}
        )
        self.assertEqual(response.status_code, 401)  # reached the API, which wants a token

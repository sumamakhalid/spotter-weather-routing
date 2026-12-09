"""HTTP-level tests (run with: python manage.py test)."""

from datetime import datetime, timezone
from unittest import mock

from django.test import SimpleTestCase

from planner.services.http import ProviderError


class Views(SimpleTestCase):
    def test_health(self):
        self.assertEqual(self.client.get("/api/health").json(), {"ok": True})

    def test_plan_validation_error_is_400(self):
        r = self.client.post("/api/plan", data={"origin": None}, content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("error", r.json())

    def test_provider_failure_is_502(self):
        start = datetime.now(timezone.utc).isoformat()
        body = {"points": [[-100, 40]], "start": start, "load_lb": 0}
        with mock.patch("planner.services.planner.heatmap", side_effect=ProviderError("Open-Meteo", "down")):
            r = self.client.post("/api/heatmap", data=body, content_type="application/json")
        self.assertEqual(r.status_code, 502)

    def test_rate_limit_is_503_with_clear_message(self):
        start = datetime.now(timezone.utc).isoformat()
        body = {"points": [[-100, 40]], "start": start, "load_lb": 0}
        err = ProviderError("Open-Meteo", "HTTP 429", 429)
        with mock.patch("planner.services.planner.heatmap", side_effect=err):
            r = self.client.post("/api/heatmap", data=body, content_type="application/json")
        self.assertEqual(r.status_code, 503)
        self.assertIn("wait a minute", r.json()["error"])

    def test_get_not_allowed_on_plan(self):
        self.assertEqual(self.client.get("/api/plan").status_code, 405)

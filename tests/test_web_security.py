import base64
import importlib
import os
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class TestWebSecurity(unittest.TestCase):
    def setUp(self):
        fake_council = ModuleType("council.orchestrator")
        fake_council.AgentCouncil = lambda: self.fail("A test must not construct a provider client")
        with patch.dict(sys.modules, {"council.orchestrator": fake_council, "posthog": ModuleType("posthog")}):
            self.module = importlib.import_module("app")
        self.client = self.module.app.test_client()
        self.password = "local-test-long-password-example"
        self.auth = {"Authorization": "Basic " + base64.b64encode(
            ("operator:" + self.password).encode()
        ).decode()}

    def test_operator_gate_refuses_unconfigured_and_missing_credentials(self):
        with patch.dict(os.environ, {"COUNCIL_WEB_PASSWORD": ""}):
            self.assertEqual(self.client.get("/").status_code, 503)
        with patch.dict(os.environ, {"COUNCIL_WEB_PASSWORD": self.password}):
            self.assertEqual(self.client.post("/api/deliberate", json={"question": "Test"}).status_code, 401)
            self.assertEqual(self.client.get("/api/progress/local-fixture").status_code, 401)
            self.assertEqual(self.client.post("/api/deliberate", json={"question": "Test"},
                             headers={**self.auth, "Origin": "https://unrelated.example.net"}).status_code, 403)

    def test_legitimate_localized_page_and_unknown_locale(self):
        with patch.dict(os.environ, {"COUNCIL_WEB_PASSWORD": self.password}):
            self.client.set_cookie("locale", "pt")
            localized = self.client.get("/", headers=self.auth)
            self.assertEqual(localized.status_code, 200)
            self.assertRegex(localized.text, r'lang="pt(?:-BR)?"')
            self.client.set_cookie("locale", "unrecognized-language")
            fallback = self.client.get("/", headers=self.auth)
            self.assertEqual(fallback.status_code, 200)
            self.assertRegex(fallback.text, r'lang="en(?:-US)?"')
            self.assertEqual(self.client.post("/api/deliberate", headers=self.auth,
                             json={"question": "A" * 70000}).status_code, 413)

    def test_authorized_operator_can_deliberate_with_mock_model(self):
        fake_model = ModuleType("model")
        fake_model.quick_poll = lambda **_: "Fixture recommendation"
        self.module.last_request_time.clear()
        with patch.dict(os.environ, {"COUNCIL_WEB_PASSWORD": self.password}), patch.object(
            self.module, "get_council", return_value=fake_model
        ):
            response = self.client.post("/api/deliberate", headers=self.auth,
                                        json={"question": "Test question?", "agents": ["fixture"]})
            self.assertEqual(response.status_code, 200)
            self.assertIn("Fixture recommendation", response.get_json()["recommendation"])

"""Configuration, registration JSON, headers and the bundled API contract."""

import json
from pathlib import Path
import unittest

from partner.common import PILOT_SCOPES
from tests.support import CLIENT_ID, ORIGIN, csrf, make_app

ROOT = Path(__file__).resolve().parents[1]


class WebTests(unittest.TestCase):
    def setUp(self):
        self.app = make_app(self)
        self.http = self.app.test_client()

    def test_production_registration_json(self):
        data = self.http.get("/onboarding.json", base_url=ORIGIN).json
        self.assertEqual(data["id"], CLIENT_ID)
        self.assertEqual(data["redirect_uris"], [ORIGIN + "/oidc/callback"])
        self.assertEqual(data["scopes"], list(PILOT_SCOPES))
        self.assertEqual(data["policy_uri"], ORIGIN + "/privacy")
        self.assertEqual(data["tos_uri"], ORIGIN + "/terms")
        self.assertEqual(data["logo_uri"], ORIGIN + "/static/logo.svg")
        self.assertNotIn("secret", data)
        self.assertNotIn("development", data)
        for retired in ("direction_a", "direction_b", "joint", "partner_id"):
            self.assertNotIn(retired, data)
        for path in ("/privacy", "/terms", "/static/logo.svg"):
            response = self.http.get(path, base_url=ORIGIN)
            self.assertEqual(response.status_code, 200)
            response.close()

    def test_development_registration_json_for_loopback(self):
        app = make_app(self, PARTNER_ORIGIN="http://localhost:8088", MUSECAT_SCOPES="openid profile")
        data = app.test_client().get("/onboarding.json", base_url="http://localhost:8088").json
        self.assertEqual(data["redirect_uris"], ["http://localhost:8088/oidc/callback"])
        self.assertTrue(data["development"])
        self.assertEqual(data["allowed_user_ids"], [])
        self.assertEqual(data["scopes"], ["openid", "profile"])
        self.assertNotIn("policy_uri", data)

    def test_configuration_is_validated(self):
        for overrides in (
            {"PARTNER_ORIGIN": "http://partner.example"},
            {"PARTNER_ORIGIN": ORIGIN + "/"},
            {"MUSECAT_ISSUER": "http://db-dev.musecat.app"},
            {"MUSECAT_CLIENT_ID": ""},
            {"MUSECAT_CLIENT_ID": "Bad ID"},
            {"SESSION_SECRET": "short"},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                make_app(self, **overrides)

    def test_security_headers_and_csrf(self):
        response = self.http.get("/", base_url=ORIGIN)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
        self.assertIn("form-action 'self' https://db-dev.musecat.app", response.headers["Content-Security-Policy"])
        token = csrf(self.http)
        self.assertEqual(
            self.http.post("/logout", base_url=ORIGIN, data={"csrf": token}, headers={"Origin": "https://evil.example"}).status_code,
            403,
        )
        self.assertEqual(self.http.post("/logout", base_url=ORIGIN, data={"csrf": "wrong"}).status_code, 403)

    def test_home_lists_requested_scopes_and_no_retired_flows(self):
        text = self.http.get("/", base_url=ORIGIN).text
        for scope in PILOT_SCOPES:
            self.assertIn(scope, text)
        for retired in ("account:access", "/connect/joint", "/account-actions", "/api-examples", "nearby", "alice"):
            self.assertNotIn(retired, text)

    def test_language_selection(self):
        token = csrf(self.http)
        for target, status in (("/", 302), ("/privacy", 302), ("https://evil.example/", 400), ("/oidc/callback", 400)):
            response = self.http.post(
                "/language", base_url=ORIGIN, data={"csrf": token, "locale": "ko", "next": target}
            )
            self.assertEqual(response.status_code, status, target)
        self.assertIn('lang="ko"', self.http.get("/", base_url=ORIGIN).text)
        self.assertIn("뮤즈캣으로 로그인", self.http.get("/", base_url=ORIGIN).text)

    def test_openapi_snapshot_covers_every_endpoint_the_sample_calls(self):
        spec = json.loads((ROOT / "partner/developer-openapi.json").read_text())
        self.assertEqual(spec["info"]["title"], "Musecat Developer API")
        used = {
            "/.well-known/openid-configuration": "get",
            "/oauth/authorize": "get",
            "/oauth/token": "post",
            "/oauth/revoke": "post",
            "/oauth/userinfo": "get",
            "/oauth/jwks": "get",
            "/developer/v1/me": "get",
            "/developer/v1/me/games": "get",
            "/developer/v1/me/favorites": "get",
            "/developer/v1/me/visits": "get",
            "/developer/v1/arcade": "get",
        }
        for path, method in used.items():
            self.assertIn(method, spec["paths"].get(path, {}), path)
        for retired in ("/developer/v1/arcades/nearby", "/developer/v1/account/user/me"):
            self.assertNotIn(retired, spec["paths"])
        self.assertNotIn("account:access", json.dumps(spec))
        served = self.http.get("/developer-openapi.json", base_url=ORIGIN)
        self.assertEqual(served.json["paths"].keys(), spec["paths"].keys())

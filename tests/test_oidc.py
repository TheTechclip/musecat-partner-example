"""Cryptographic verification, one-use callbacks, scopes and read-only resources."""

import json
import time
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from partner.common import PILOT_SCOPES, ProtocolError, ledger
from partner.oidc import validate_id_token
from partner.worker import deliver
from tests.support import CLIENT_ID, ORIGIN, SECRET, csrf, make_app

ALL = " ".join(PILOT_SCOPES)
SUB = "app-specific-subject"
PROFILE = {
    "sub": SUB,
    "preferred_username": "catlover",
    "nickname": "고양이",
    "picture": "https://db-dev.musecat.app/oauth/picture/nyan/avatar.webp",
    "profile": "https://preview.musecat.app/p/catlover",
    "musecat_level": 12,
    "musecat_country": "KR",
}


class OIDCTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(cls.key.public_key()))
        cls.jwk.update(kid="test-key", alg="RS256", use="sig")

    def setUp(self):
        self.app = make_app(self)
        self.http = self.app.test_client()
        self.issuer = self.app.config["MUSECAT_ISSUER"]
        self.metadata = {
            "issuer": self.issuer,
            "scopes_supported": list(PILOT_SCOPES),
            **{
                key: self.issuer + path
                for key, path in {
                    "authorization_endpoint": "/oauth/authorize",
                    "token_endpoint": "/oauth/token",
                    "userinfo_endpoint": "/oauth/userinfo",
                    "jwks_uri": "/oauth/jwks",
                }.items()
            },
        }

    def post(self, path, form=None):
        form = dict(form or {})
        form.setdefault("csrf", csrf(self.http))
        return self.http.post(
            path, base_url=ORIGIN, data=form, headers={"Origin": ORIGIN}
        )

    def token(self, overrides=None):
        claims = {
            "iss": self.issuer,
            "sub": SUB,
            "aud": CLIENT_ID,
            "iat": int(time.time()),
            "exp": int(time.time()) + 600,
            "nonce": "nonce",
        }
        claims.update(overrides or {})
        return jwt.encode(
            claims, self.key, algorithm="RS256", headers={"kid": "test-key"}
        )

    def start(self):
        with patch("partner.oidc.remote", return_value=self.metadata):
            response = self.post("/oidc/login")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.startswith(self.issuer + "/oauth/authorize?"))
        query = parse_qs(urlsplit(response.location).query)
        self.assertEqual(query["scope"], [ALL])
        self.assertEqual(query["client_id"], [CLIENT_ID])
        self.assertEqual(query["redirect_uri"], [ORIGIN + "/oidc/callback"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        return query

    def finish(self, query, identity=None, token_overrides=None):
        token = {
            "token_type": "Bearer",
            "scope": ALL,
            "expires_in": 600,
            "access_token": "oidc-access",
            "refresh_token": "oidc-refresh",
            "id_token": self.token({"nonce": query["nonce"][0]}),
        }
        token.update(token_overrides or {})
        values = [
            token,
            {"keys": [self.jwk]},
            identity if identity is not None else dict(PROFILE),
        ]
        with patch("partner.oidc.remote", side_effect=values) as remote:
            response = self.http.get(
                "/oidc/callback",
                base_url=ORIGIN,
                query_string={
                    "code": "code",
                    "state": query["state"][0],
                    "iss": self.issuer,
                },
            )
        if remote.call_args_list:
            exchange = remote.call_args_list[0]
            self.assertEqual(exchange.args[:2], ("POST", "/oauth/token"))
            self.assertEqual(exchange.args[2]["redirect_uri"], ORIGIN + "/oidc/callback")
        return response

    def handle(self):
        with self.http.session_transaction(base_url=ORIGIN) as sess:
            return sess.get("oidc_session")

    def login_record(self):
        with self.app.app_context(), ledger().transaction() as tx:
            return ledger().get(tx, "oidc_session", self.handle())

    def test_login_verifies_identity_and_keeps_tokens_server_side(self):
        with self.http.session_transaction(base_url=ORIGIN) as sess:
            original_sid = sess.get("sid")
        query = self.start()
        response = self.finish(query)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
        with self.http.session_transaction(base_url=ORIGIN) as sess:
            self.assertTrue(sess["user"].startswith("oidc:"))
            self.assertNotEqual(sess["sid"], original_sid)
            self.assertNotIn("oidc-access", str(dict(sess)))
            self.assertNotIn("oidc-refresh", str(dict(sess)))
        login = self.login_record()
        self.assertEqual(login["sub"], SUB)
        self.assertEqual(login["scopes"], list(PILOT_SCOPES))
        self.assertEqual(login["profile"]["musecat_level"], 12)
        self.assertEqual(login["profile"]["profile"], PROFILE["profile"])
        self.assertEqual(login["profile"]["picture"], PROFILE["picture"])
        home = self.http.get("/", base_url=ORIGIN).text
        self.assertIn("고양이", home)
        self.assertIn("catlover", home)
        self.assertNotIn("oidc-access", home)
        with patch("partner.oidc.remote") as remote:
            replay = self.http.get(
                "/oidc/callback",
                base_url=ORIGIN,
                query_string={
                    "code": "code",
                    "state": query["state"][0],
                    "iss": self.issuer,
                },
            )
            self.assertEqual(replay.status_code, 400)
            remote.assert_not_called()
        handle = self.handle()
        self.post("/logout")
        with self.app.app_context(), ledger().transaction() as tx:
            self.assertIsNone(ledger().get(tx, "oidc_session", handle))
        with patch("partner.worker.remote", return_value={}) as remote:
            self.assertEqual(deliver(self.app), 1)
            self.assertEqual(
                remote.call_args.args, ("POST", "/oauth/revoke", {"token": "oidc-refresh"})
            )

    def test_untrusted_profile_values_are_not_displayed(self):
        identity = dict(
            PROFILE,
            picture="https://evil.example/oauth/picture/nyan/x.png",
            profile="javascript:alert(1)",
            musecat_level=True,
            musecat_country="Korea",
            nickname="x" * 500,
        )
        self.assertEqual(self.finish(self.start(), identity=identity).status_code, 302)
        profile = self.login_record()["profile"]
        self.assertEqual(
            profile,
            {
                "preferred_username": "catlover",
                "nickname": None,
                "picture": None,
                "profile": None,
                "musecat_level": None,
                "musecat_country": None,
            },
        )

    def test_requested_scopes_come_from_configuration(self):
        self.app.config["MUSECAT_SCOPES"] = "openid favorites:read"
        with patch("partner.oidc.remote", return_value=self.metadata):
            response = self.post("/oidc/login")
        self.assertEqual(
            parse_qs(urlsplit(response.location).query)["scope"], ["openid favorites:read"]
        )
        with patch("partner.oidc.remote", return_value=dict(self.metadata, scopes_supported=["openid"])):
            self.assertEqual(self.post("/oidc/login").status_code, 400)

    def test_scope_configuration_is_validated(self):
        for bad in ("profile", "openid account:access", "openid openid", "openid arcade:write"):
            with self.subTest(scopes=bad), self.assertRaises(ValueError):
                make_app(self, MUSECAT_SCOPES=bad)
        self.assertEqual(
            make_app(self, MUSECAT_SCOPES="visits:read openid").config["MUSECAT_SCOPES"],
            "openid visits:read",
        )

    def test_partial_and_excess_token_scopes(self):
        query = self.start()
        self.assertEqual(
            self.finish(
                query, identity={"sub": SUB}, token_overrides={"scope": "openid games:read"}
            ).status_code,
            302,
        )
        login = self.login_record()
        self.assertEqual(login["scopes"], ["openid", "games:read"])
        self.assertIsNone(login["profile"])
        home = self.http.get("/", base_url=ORIGIN).text
        self.assertIn("favorites:read", home)  # shown as not granted
        with patch("partner.oidc.remote") as remote:
            self.assertEqual(self.post("/musecat/favorites").status_code, 403)
            self.assertEqual(self.post("/musecat/arcade", {"id": "abc"}).status_code, 403)
            remote.assert_not_called()
        for scope in ("openid profile account:access", "profile games:read", "openid openid"):
            with self.subTest(scope=scope):
                response = self.finish(self.start(), token_overrides={"scope": scope})
                self.assertEqual(response.status_code, 502)

    def test_reads_use_the_bearer_token_and_check_subject(self):
        self.finish(self.start())
        cases = {
            "profile": ("/developer/v1/me", dict(PROFILE), "catlover"),
            "games": (
                "/developer/v1/me/games",
                {"sub": SUB, "items": [{"id": "g1", "name": "CHUNITHM", "short_name": "CHUNI"}]},
                "CHUNITHM",
            ),
            "favorites": (
                "/developer/v1/me/favorites",
                {"sub": SUB, "items": [{"id": "a1", "name": "Sydney Arcade", "country": "AU", "closed": False}]},
                "Sydney Arcade",
            ),
            "visits": (
                "/developer/v1/me/visits",
                {
                    "sub": SUB,
                    "total_visits": 7,
                    "distinct_arcades": 2,
                    "countries": [{"country": "KR", "arcade_count": 2, "visit_count": 7}],
                    "arcades": [{"id": "a2", "name": "Seoul Arcade", "visit_count": 5, "last_visit_day": "2026-12-01"}],
                },
                "2026-12-01",
            ),
        }
        for name, (path, body, shown) in cases.items():
            with self.subTest(resource=name):
                with patch("partner.oidc.remote", return_value=body) as remote:
                    response = self.post("/musecat/" + name)
                self.assertEqual(response.status_code, 200)
                self.assertIn(shown, response.text)
                remote.assert_called_once_with("GET", path, token="oidc-access")
                with patch("partner.oidc.remote", return_value=dict(body, sub="other")):
                    self.assertEqual(self.post("/musecat/" + name).status_code, 502)
        self.assertEqual(self.post("/musecat/unknown").status_code, 404)
        self.assertEqual(self.post("/musecat/games", {"csrf": "wrong"}).status_code, 403)

    def test_arcade_detail_lookup(self):
        self.finish(self.start())
        detail = {
            "admin": {"id": "arcade_123", "country": "AU", "closed": False},
            "basic": {"name": "Sydney Arcade", "address": "123 George St"},
            "game": {"items": [{"version": {"en": "Version A", "kr": "버전 A"}}]},
        }
        with patch("partner.oidc.remote", return_value=detail) as remote:
            response = self.post("/musecat/arcade", {"id": "arcade_123"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Sydney Arcade", response.text)
        remote.assert_called_once_with(
            "GET", "/developer/v1/arcade?id=arcade_123&expand=basic%2Cgame", token="oidc-access"
        )
        with patch("partner.oidc.remote") as remote:
            for bad in ("", "a/b", "a&id=b", "x" * 65):
                self.assertEqual(self.post("/musecat/arcade", {"id": bad}).status_code, 400)
            remote.assert_not_called()

    def test_nearby_is_partner_preview_only_and_degrades(self):
        self.finish(self.start())
        home = self.http.get("/", base_url=ORIGIN).text
        self.assertIn("Partner preview only", home)
        nearby = {"items": [{"id": "a1", "basic": {"name": "Seoul Arcade"}, "distance": 1.25}]}
        with patch("partner.oidc.remote", return_value=nearby) as remote:
            response = self.post("/musecat/nearby")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Seoul Arcade", response.text)
        self.assertIn("1.2 km", response.text)
        remote.assert_called_once_with(
            "GET",
            "/developer/v1/arcades/nearby?lat=37.5665&lon=126.978&distance_limit=5",
            token="oidc-access",
        )
        # The pilot server has no nearby endpoint: show a note, keep the login.
        with patch("partner.oidc.remote", side_effect=ProtocolError("not_found", 404)):
            response = self.post("/musecat/nearby")
        self.assertEqual(response.status_code, 200)
        self.assertIn("HTTP 404", response.text)
        self.assertIsNotNone(self.handle())
        with patch("partner.oidc.remote", side_effect=ProtocolError("musecat_unavailable", 503)):
            self.assertEqual(self.post("/musecat/nearby").status_code, 503)

    def test_nearby_requires_arcade_read(self):
        self.finish(self.start(), token_overrides={"scope": "openid profile"})
        self.assertNotIn("Partner preview only", self.http.get("/", base_url=ORIGIN).text)
        with patch("partner.oidc.remote") as remote:
            self.assertEqual(self.post("/musecat/nearby").status_code, 403)
            remote.assert_not_called()

    def test_revoked_upstream_token_ends_local_login(self):
        self.finish(self.start())
        with patch("partner.oidc.remote", side_effect=ProtocolError("invalid_token", 401)):
            self.assertEqual(self.post("/musecat/games").status_code, 401)
        self.assertIsNone(self.handle())
        self.assertEqual(self.post("/musecat/games").status_code, 401)

    def test_reads_require_login(self):
        with patch("partner.oidc.remote") as remote:
            self.assertEqual(self.post("/musecat/profile").status_code, 401)
            remote.assert_not_called()

    def test_rejects_wrong_claims_and_signatures(self):
        cases = [
            {"iss": self.issuer + "/wrong"},
            {"aud": "other"},
            {"aud": [CLIENT_ID, "other"]},
            {"azp": "other"},
            {"nonce": "wrong"},
            {"nonce": "한글"},
            {"sub": ""},
            {"exp": int(time.time()) - 60},
            {"iat": int(time.time()) + 120},
            {"exp": int(time.time()) + 1200},
            {"iat": None},
            {"iat": True},
        ]
        for override in cases:
            with self.subTest(override=override), self.assertRaises(ProtocolError):
                validate_id_token(
                    self.token(override),
                    {"keys": [self.jwk]},
                    "nonce",
                    CLIENT_ID,
                    self.issuer,
                )
        with self.assertRaises(ProtocolError):
            validate_id_token(self.token(), {"keys": []}, "nonce", CLIENT_ID, self.issuer)
        with self.assertRaises(ProtocolError):
            validate_id_token(
                jwt.encode(
                    {"sub": "sub"},
                    "s" * 32,
                    algorithm="HS256",
                    headers={"kid": "test-key"},
                ),
                {"keys": [self.jwk]},
                "nonce",
                CLIENT_ID,
                self.issuer,
            )

    def test_bad_userinfo_revokes_issued_tokens(self):
        response = self.finish(self.start(), identity=dict(PROFILE, sub="different"))
        self.assertEqual(response.status_code, 502)
        with self.app.app_context(), ledger().transaction() as tx:
            self.assertEqual(ledger().items(tx, "oidc_session"), [])
            jobs = ledger().items(tx, "outbox")
            self.assertEqual(jobs[0][1]["kind"], "oidc")
            self.assertEqual(jobs[0][1]["token"], "oidc-refresh")

    def test_state_is_browser_bound_and_denial_is_one_use(self):
        query = self.start()
        other = self.app.test_client()
        with patch("partner.oidc.remote") as remote:
            response = other.get(
                "/oidc/callback",
                base_url=ORIGIN,
                query_string={
                    "code": "code",
                    "state": query["state"][0],
                    "iss": self.issuer,
                },
            )
            self.assertEqual(response.status_code, 400)
            remote.assert_not_called()
        denied = self.http.get(
            "/oidc/callback",
            base_url=ORIGIN,
            query_string={
                "error": "access_denied",
                "state": query["state"][0],
                "iss": self.issuer,
            },
        )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.finish(query).status_code, 400)

    def test_callback_rejects_wrong_issuer_and_duplicates(self):
        query = self.start()
        with patch("partner.oidc.remote") as remote:
            response = self.http.get(
                "/oidc/callback",
                base_url=ORIGIN,
                query_string={"code": "code", "state": query["state"][0], "iss": "https://evil.example"},
            )
            self.assertEqual(response.status_code, 400)
            response = self.http.get(
                "/oidc/callback?code=a&code=b&state=" + query["state"][0], base_url=ORIGIN
            )
            self.assertEqual(response.status_code, 400)
            remote.assert_not_called()

    def test_expiry_ends_local_session_without_revoking(self):
        self.assertEqual(self.finish(self.start()).status_code, 302)
        handle = self.handle()
        with self.app.app_context(), ledger().transaction() as tx:
            value = ledger().get(tx, "oidc_session", handle)
            value["expires_at"] = 0
            ledger().put(tx, "oidc_session", handle, value, int(time.time()) + 1000)
        self.http.get("/", base_url=ORIGIN)
        with self.http.session_transaction(base_url=ORIGIN) as sess:
            self.assertNotIn("user", sess)
        # Revoking would revoke the whole grant, also on the user's other devices.
        self.assertEqual(self.outbox(), [])

    def outbox(self):
        with self.app.app_context(), ledger().transaction() as tx:
            return ledger().items(tx, "outbox")

    def test_relogin_keeps_reused_grant_and_drops_old_session(self):
        # Revoking any token revokes the whole Musecat grant, including the
        # tokens of the login that just reused it.
        self.assertEqual(self.finish(self.start()).status_code, 302)
        first = self.handle()
        self.assertEqual(self.finish(self.start()).status_code, 302)
        self.assertNotEqual(self.handle(), first)
        self.assertEqual(self.outbox(), [])
        with self.app.app_context(), ledger().transaction() as tx:
            self.assertIsNone(ledger().get(tx, "oidc_session", first))

    def test_login_cancels_queued_revocation_for_same_account(self):
        self.assertEqual(self.finish(self.start()).status_code, 302)
        self.post("/logout")
        self.assertEqual(len(self.outbox()), 1)
        # Consent was skipped because the worker had not revoked yet: the late
        # revocation must not kill this new login.
        self.assertEqual(self.finish(self.start()).status_code, 302)
        self.assertEqual(self.outbox(), [])

    def test_worker_keeps_original_expiry(self):
        self.finish(self.start())
        self.post("/logout")
        with self.app.app_context(), ledger().transaction() as tx:
            (jid, job), = ledger().items(tx, "outbox")
            job["expires"] = int(time.time()) - 1
            ledger().put(tx, "outbox", jid, job, int(time.time()) + 1000)
        with patch("partner.worker.remote", side_effect=ProtocolError("musecat_unavailable", 503)):
            deliver(self.app)
        self.assertEqual(self.outbox(), [])

    def test_login_as_another_account_revokes_previous_grant(self):
        self.assertEqual(self.finish(self.start()).status_code, 302)
        query = self.start()
        other = self.token({"nonce": query["nonce"][0], "sub": "other-sub"})
        response = self.finish(
            query, identity=dict(PROFILE, sub="other-sub"), token_overrides={"id_token": other}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(self.outbox()), 1)

    def test_worker_backs_off_and_keeps_client_binding(self):
        self.finish(self.start())
        self.post("/logout")
        with patch("partner.worker.remote", side_effect=ProtocolError("musecat_unavailable", 503)):
            self.assertEqual(deliver(self.app), 0)
        with self.app.app_context(), ledger().transaction() as tx:
            (_, job), = ledger().items(tx, "outbox")
            self.assertEqual(job["attempts"], 1)
            self.assertGreater(job["next"], int(time.time()))
            job["next"] = 0
            job["client_id"] = "other_client"
            ledger().put(tx, "outbox", _, job, int(time.time()) + 1000)
        with patch("partner.worker.remote") as remote:
            self.assertEqual(deliver(self.app), 0)
            remote.assert_not_called()

    def test_malformed_upstream_is_a_recoverable_error(self):
        with patch("partner.oidc.remote", return_value=[]):
            self.assertEqual(self.post("/oidc/login").status_code, 502)
        for bad in [{"token_type": []}, {"scope": {}}, {"expires_in": True}, {"expires_in": 3600}]:
            response = self.finish(self.start(), token_overrides=bad)
            self.assertEqual(response.status_code, 502)

    def test_sign_in_disabled_without_secret(self):
        app = make_app(self, MUSECAT_CLIENT_SECRET="")
        http = app.test_client()
        self.assertIn("disabled", http.get("/", base_url=ORIGIN).text)
        token = csrf(http)
        response = http.post(
            "/oidc/login", base_url=ORIGIN, data={"csrf": token}, headers={"Origin": ORIGIN}
        )
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(SECRET, response.text)

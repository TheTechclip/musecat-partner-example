import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, request

from .common import PILOT_SCOPES, ProtocolError, csrf
from .storage import Ledger
from .i18n import init_i18n

DEFAULT_SCOPES = "openid profile games:read favorites:read visits:read arcade:read"


def requested_scopes(value):
    """Parse MUSECAT_SCOPES: a duplicate-free subset of the pilot scopes with openid."""
    scopes = value.split()
    if (
        "openid" not in scopes
        or len(set(scopes)) != len(scopes)
        or not set(scopes) <= set(PILOT_SCOPES)
    ):
        raise ValueError(
            "MUSECAT_SCOPES must include openid and only use: " + " ".join(PILOT_SCOPES)
        )
    # Keep a stable, documented order regardless of configuration order.
    return " ".join(scope for scope in PILOT_SCOPES if scope in scopes)


def create_app(overrides=None):
    app = Flask(__name__)
    app.json.ensure_ascii = False
    names = [
        "PARTNER_ORIGIN",
        "MUSECAT_CLIENT_ID",
        "MUSECAT_CLIENT_SECRET",
        "SESSION_SECRET",
        "DATA_KEY",
    ]
    app.config.update({name: os.environ.get(name, "") for name in names})
    app.config.update(
        MUSECAT_ISSUER=os.environ.get(
            "MUSECAT_ISSUER", "https://db-dev.musecat.app"
        ).rstrip("/"),
        MUSECAT_WEB_ORIGIN=os.environ.get(
            "MUSECAT_WEB_ORIGIN", "https://preview.musecat.app"
        ).rstrip("/"),
        MUSECAT_SCOPES=os.environ.get("MUSECAT_SCOPES", DEFAULT_SCOPES),
        DATA_DIR=os.environ.get("DATA_DIR", "/data"),
        MAX_CONTENT_LENGTH=16384,
    )
    app.config.update(overrides or {})
    for name in ["PARTNER_ORIGIN", "MUSECAT_ISSUER", "MUSECAT_WEB_ORIGIN"]:
        parsed = urlsplit(app.config[name])
        local_origin = (
            name == "PARTNER_ORIGIN"
            and parsed.scheme == "http"
            and parsed.hostname in {"localhost", "127.0.0.1"}
        )
        if (
            (parsed.scheme != "https" and not local_origin)
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                name
                + " must be an HTTPS origin (or a local HTTP partner origin) without a trailing slash"
            )
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,127}", app.config["MUSECAT_CLIENT_ID"]):
        raise ValueError("MUSECAT_CLIENT_ID is required; run scripts/init-env.py")
    if len(app.config["SESSION_SECRET"]) < 32:
        raise ValueError(
            "SESSION_SECRET must contain at least 32 random characters; run scripts/init-env.py"
        )
    app.config["MUSECAT_SCOPES"] = requested_scopes(app.config["MUSECAT_SCOPES"])
    app.config.update(
        SECRET_KEY=app.config["SESSION_SECRET"],
        SESSION_COOKIE_SECURE=urlsplit(app.config["PARTNER_ORIGIN"]).scheme == "https",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        TRUSTED_HOSTS=[urlsplit(app.config["PARTNER_ORIGIN"]).hostname, "localhost"],
        SESSION_COOKIE_NAME="sample_session",
    )
    Path(app.config["DATA_DIR"]).mkdir(parents=True, exist_ok=True)
    app.extensions["ledger"] = Ledger(
        str(Path(app.config["DATA_DIR"]) / "sample.db"), app.config["DATA_KEY"]
    )
    app.context_processor(
        lambda: {
            "csrf": csrf,
            "origin": app.config["PARTNER_ORIGIN"],
            "musecat_web": app.config["MUSECAT_WEB_ORIGIN"],
        }
    )

    init_i18n(app)

    @app.errorhandler(ProtocolError)
    def error(exc):
        from .recovery import error_response

        return error_response(exc)

    @app.after_request
    def headers(response):
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer"
                if request.path == "/oidc/callback"
                else "same-origin",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; style-src 'self'; img-src 'self' "
                + app.config["MUSECAT_ISSUER"]
                + "; frame-ancestors 'none'; form-action 'self' "
                + app.config["MUSECAT_ISSUER"]
                + " "
                + app.config["MUSECAT_WEB_ORIGIN"],
            }
        )
        return response

    from . import oidc, web

    app.register_blueprint(web.bp)
    app.register_blueprint(oidc.bp)
    return app

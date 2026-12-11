from pathlib import Path
from urllib.parse import urlsplit

from flask import Blueprint, Response, current_app, g, jsonify, redirect, render_template, request, session

from .common import PILOT_SCOPES, ProtocolError, ledger, require_csrf
from .i18n import LANGUAGES

bp = Blueprint("web", __name__)
OPENAPI = Path(__file__).with_name("developer-openapi.json")


@bp.get("/health")
def health():
    return jsonify(status="ok")


@bp.get("/")
def home():
    with ledger().transaction() as tx:
        pending = len(ledger().items(tx, "outbox"))
    return render_template(
        "index.html",
        login=g.oidc_login,
        pending=pending,
        requested=current_app.config["MUSECAT_SCOPES"].split(),
        ready=bool(current_app.config["MUSECAT_CLIENT_SECRET"]),
    )


@bp.post("/logout")
def logout():
    require_csrf()
    from .oidc import end_session

    end_session()
    session.clear()
    session["locale"] = g.locale
    return redirect("/")


@bp.get("/onboarding.json")
def onboarding():
    """Registration request for the Musecat operator (one MUSECAT_OAUTH_CLIENTS entry).

    The operator adds the server secret and, for a development client, the Musecat
    user IDs allowed to test it. The secret is never part of this document.
    """
    origin = current_app.config["PARTNER_ORIGIN"]
    https = urlsplit(origin).scheme == "https"
    form = {
        "id": current_app.config["MUSECAT_CLIENT_ID"],
        "name": "Musecat Partner Example",
        "description": "Shows your Musecat profile, games, favorite arcades and visit summary.",
        "redirect_uris": [origin + "/oidc/callback"],
        "scopes": current_app.config["MUSECAT_SCOPES"].split(),
    }
    if https:
        # Consent-page links must be HTTPS; policy_uri is required for production.
        form.update(
            logo_uri=origin + "/static/logo.svg",
            policy_uri=origin + "/privacy",
            tos_uri=origin + "/terms",
        )
    else:
        # Loopback HTTP callbacks are accepted only for development clients.
        form.update(development=True, allowed_user_ids=[])
    return jsonify(form)


@bp.get("/privacy")
def privacy():
    return render_template("policy.html", kind="privacy", scopes=PILOT_SCOPES)


@bp.get("/terms")
def terms():
    return render_template("policy.html", kind="terms", scopes=PILOT_SCOPES)


@bp.get("/developer-openapi.json")
def openapi():
    return Response(OPENAPI.read_bytes(), mimetype="application/json")


@bp.post("/language")
def language():
    require_csrf()
    selected = request.form.get("locale")
    target = request.form.get("next", "/")
    parsed = urlsplit(target)
    if (
        selected not in LANGUAGES
        or parsed.scheme
        or parsed.netloc
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("/", "/privacy", "/terms")
    ):
        raise ProtocolError("invalid_request")
    session["locale"] = selected
    return redirect(target)

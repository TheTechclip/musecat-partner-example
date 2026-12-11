"""Sign in with Musecat: verified identity, server-held tokens and read-only APIs."""

import hmac
import re
import urllib.parse

import jwt
from flask import Blueprint, current_app, g, redirect, render_template, request, session

from .common import (
    FAMILY,
    PILOT_SCOPES,
    ProtocolError,
    challenge,
    client_credentials,
    ledger,
    now,
    opaque,
    profile_link,
    profile_picture,
    reject_duplicates,
    remote,
    require_csrf,
)
from .storage import digest

bp = Blueprint("oidc", __name__)

# Read-only resources of the pilot: name -> (required scope, Musecat path).
RESOURCES = {
    "profile": ("profile", "/developer/v1/me"),
    "games": ("games:read", "/developer/v1/me/games"),
    "favorites": ("favorites:read", "/developer/v1/me/favorites"),
    "visits": ("visits:read", "/developer/v1/me/visits"),
}
ARCADE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
COUNTRY = re.compile(r"[A-Z]{2}")


def callback():
    return current_app.config["PARTNER_ORIGIN"] + "/oidc/callback"


def requested():
    return current_app.config["MUSECAT_SCOPES"].split()


def validate_id_token(token, jwks, nonce, client_id, issuer):
    try:
        if not isinstance(token, str) or len(token) > 16384:
            raise ValueError("invalid token size")
        header = jwt.get_unverified_header(token)
        if (
            header.get("alg") != "RS256"
            or not isinstance(header.get("kid"), str)
            or header.get("crit")
        ):
            raise ValueError("unsupported header")
        keys = [key for key in jwks["keys"] if key.get("kid") == header["kid"]]
        if (
            len(keys) != 1
            or keys[0].get("kty") != "RSA"
            or keys[0].get("use", "sig") != "sig"
            or keys[0].get("alg", "RS256") != "RS256"
        ):
            raise ValueError("unsupported key")
        key = jwt.PyJWK.from_dict(keys[0], algorithm="RS256").key
        if key.key_size < 2048:
            raise ValueError("weak key")
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=client_id,
            issuer=issuer,
            options={
                "require": ["iss", "aud", "sub", "iat", "exp", "nonce"],
                "strict_aud": True,
            },
            leeway=30,
        )
        if (
            not isinstance(claims["sub"], str)
            or not claims["sub"]
            or len(claims["sub"]) > 512
        ):
            raise ValueError("invalid subject")
        if (
            any(type(claims[k]) is not int for k in ["iat", "exp"])
            or not 0 < claims["exp"] - claims["iat"] <= 600
        ):
            raise ValueError("invalid lifetime")
        if claims.get("azp", client_id) != client_id:
            raise ValueError("invalid authorized party")
    except (jwt.PyJWTError, ValueError, TypeError, KeyError, AttributeError):
        raise ProtocolError("invalid_id_token", 400) from None
    if (
        not isinstance(claims["nonce"], str)
        or not claims["nonce"].isascii()
        or not hmac.compare_digest(claims["nonce"], nonce)
    ):
        raise ProtocolError("invalid_nonce", 400)
    return claims


def text_claim(value, limit=128):
    return value if isinstance(value, str) and 0 < len(value) <= limit else None


def profile_claims(identity):
    """Keep only the documented `profile` claims, each validated for display."""
    level = identity.get("musecat_level")
    country = identity.get("musecat_country")
    return {
        "preferred_username": text_claim(identity.get("preferred_username")),
        "nickname": text_claim(identity.get("nickname")),
        "picture": profile_picture(identity.get("picture")),
        "profile": profile_link(identity.get("profile")),
        "musecat_level": level
        if type(level) is int and 0 <= level <= 100000
        else None,
        "musecat_country": country
        if isinstance(country, str) and COUNTRY.fullmatch(country)
        else None,
    }


def queue_revocation(tx, token, client_id, key=None, sub=None):
    """Durably revoke the grant; the worker retries until Musecat confirms."""
    ledger().put(
        tx,
        "outbox",
        "oidc-" + (key or opaque()),
        {
            "kind": "oidc",
            "client_id": client_id,
            "sub": sub,
            "token": token,
            "next": now(),
            "attempts": 0,
            "expires": now() + FAMILY,
        },
        now() + FAMILY,
    )


def cancel_revocations(tx, client_id, sub):
    """A new login reused this account's grant: a queued revocation of an older token
    would revoke it too (revoking any token revokes the whole Musecat grant)."""
    for jid, job in ledger().items(tx, "outbox"):
        if job.get("kind") == "oidc" and (job.get("client_id"), job.get("sub")) == (client_id, sub):
            ledger().delete(tx, "outbox", jid)


def end_session(revoke=True, replaced_by=None):
    """End the local login. Revoking any token revokes the whole Musecat grant, for
    every device. So only an explicit sign-out, or a login as a different account,
    revokes; idle expiry and a new login for the same client and subject
    (replaced_by=(client_id, sub)) only drop the local session."""
    handle = session.pop("oidc_session", None)
    session.pop("user", None)
    if not handle:
        return
    with ledger().transaction() as tx:
        login = ledger().get(tx, "oidc_session", handle)
        if login:
            # Local access ends and the revocation is queued in one transaction.
            ledger().delete(tx, "oidc_session", handle)
            if revoke and replaced_by != (login["client_id"], login["sub"]):
                queue_revocation(
                    tx,
                    login["revocation_token"],
                    login["client_id"],
                    digest(handle),
                    login["sub"],
                )


@bp.before_app_request
def load_session():
    g.oidc_login = None
    handle = session.get("oidc_session")
    if not handle:
        return
    with ledger().transaction() as tx:
        login = ledger().get(tx, "oidc_session", handle)
    if (
        not login
        or login["expires_at"] <= now()
        or login["uid"] != session.get("user")
        or login["client_id"] != current_app.config["MUSECAT_CLIENT_ID"]
    ):
        # Idle expiry: the user did not ask to disconnect the app.
        end_session(revoke=False)
        return
    g.oidc_login = login


def require_login():
    if not g.oidc_login:
        raise ProtocolError("login_required", 401)
    return g.oidc_login


@bp.post("/oidc/login")
def start():
    require_csrf()
    client_id, _ = client_credentials()
    issuer = current_app.config["MUSECAT_ISSUER"]
    discovery = remote("GET", "/.well-known/openid-configuration")
    expected = {
        "issuer": issuer,
        "authorization_endpoint": issuer + "/oauth/authorize",
        "token_endpoint": issuer + "/oauth/token",
        "userinfo_endpoint": issuer + "/oauth/userinfo",
        "jwks_uri": issuer + "/oauth/jwks",
    }
    if not isinstance(discovery, dict) or any(
        discovery.get(k) != value for k, value in expected.items()
    ):
        raise ProtocolError("invalid_oidc_metadata", 502)
    supported = discovery.get("scopes_supported")
    if isinstance(supported, list) and not set(requested()) <= set(supported):
        raise ProtocolError("invalid_scope", 400)
    state, verifier, nonce = opaque(), opaque(), opaque()
    session.setdefault("sid", opaque())
    with ledger().transaction() as tx:
        ledger().put(
            tx,
            "oidc_attempt",
            digest(state),
            {
                "session": session["sid"],
                "verifier": verifier,
                "nonce": nonce,
                "client_id": client_id,
                "scope": " ".join(requested()),
            },
            now() + 300,
        )
    return redirect(
        discovery["authorization_endpoint"]
        + "?"
        + urllib.parse.urlencode(
            {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": callback(),
                "scope": " ".join(requested()),
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge(verifier),
                "code_challenge_method": "S256",
            }
        )
    )


@bp.get("/oidc/callback")
def complete():
    reject_duplicates(request.args)
    state = request.args.get("state", "")
    with ledger().transaction() as tx:
        attempt = ledger().get(tx, "oidc_attempt", digest(state))
        if not attempt or attempt["session"] != session.get("sid"):
            raise ProtocolError("invalid_state")
        # A callback, including denial, is one-use; network ambiguity requires a new flow.
        ledger().delete(tx, "oidc_attempt", digest(state))
    client_id, _ = client_credentials()
    if (
        attempt["client_id"] != client_id
        or request.args.get("iss") != current_app.config["MUSECAT_ISSUER"]
    ):
        raise ProtocolError("invalid_request")
    if request.args.get("error"):
        if request.args.get("code"):
            raise ProtocolError("invalid_request")
        raise ProtocolError("access_denied", 403)
    code = request.args.get("code", "")
    if not code or len(code) > 512:
        raise ProtocolError("invalid_request")
    token = remote(
        "POST",
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": callback(),
            "code_verifier": attempt["verifier"],
        },
    )
    if not isinstance(token, dict):
        raise ProtocolError("invalid_musecat_token", 502)
    refresh, access = token.get("refresh_token"), token.get("access_token")
    valid_refresh = isinstance(refresh, str) and 0 < len(refresh) <= 512
    valid_access = isinstance(access, str) and 0 < len(access) <= 512
    revocation_token = refresh if valid_refresh else access if valid_access else None
    try:
        granted = token.get("scope")
        granted = granted.split() if isinstance(granted, str) else None
        if (
            not isinstance(token.get("token_type"), str)
            or token["token_type"].lower() != "bearer"
            or granted is None
            # Musecat returns only what the user approved: never more than requested,
            # and always the openid scope this login depends on.
            or "openid" not in granted
            or len(set(granted)) != len(granted)
            or not set(granted) <= set(attempt["scope"].split())
            or type(token.get("expires_in")) is not int
            or not 0 < token["expires_in"] <= 600
            or not valid_access
            or (refresh is not None and not valid_refresh)
        ):
            raise ProtocolError("invalid_musecat_token", 502)
        claims = validate_id_token(
            token.get("id_token", ""),
            remote("GET", "/oauth/jwks"),
            attempt["nonce"],
            client_id,
            current_app.config["MUSECAT_ISSUER"],
        )
        identity = remote("GET", "/oauth/userinfo", token=access)
        if not isinstance(identity, dict) or identity.get("sub") != claims["sub"]:
            raise ProtocolError("invalid_musecat_identity", 502)
    except ProtocolError:
        if revocation_token:
            with ledger().transaction() as tx:
                queue_revocation(tx, revocation_token, client_id)
        raise
    end_session(replaced_by=(client_id, claims["sub"]))
    locale = session.get("locale")
    session.clear()
    handle = opaque()
    # Local identity: issuer + app-specific subject. Never merge by name or username.
    uid = "oidc:" + digest(current_app.config["MUSECAT_ISSUER"] + "\x00" + claims["sub"])
    with ledger().transaction() as tx:
        cancel_revocations(tx, client_id, claims["sub"])
        ledger().put(
            tx,
            "oidc_session",
            handle,
            {
                "uid": uid,
                "client_id": client_id,
                "sub": claims["sub"],
                "scopes": [scope for scope in PILOT_SCOPES if scope in granted],
                "profile": profile_claims(identity)
                if "profile" in granted
                else None,
                "access": access,
                "revocation_token": revocation_token,
                "expires_at": min(now() + token["expires_in"], claims["exp"]),
            },
            now() + FAMILY,
        )
    session.update(user=uid, oidc_session=handle, sid=opaque())
    if locale:
        session["locale"] = locale
    return redirect("/")


def read(path, login):
    try:
        return remote("GET", path, token=login["access"])
    except ProtocolError as exc:
        if exc.code == "invalid_token":
            # Revoked or expired upstream: end the local login instead of retrying.
            end_session(revoke=False)
        raise


@bp.post("/musecat/<name>")
def resource(name):
    require_csrf()
    if name not in RESOURCES:
        raise ProtocolError("not_found", 404)
    login = require_login()
    scope, path = RESOURCES[name]
    if scope not in login["scopes"]:
        raise ProtocolError("scope_not_granted", 403)
    data = read(path, login)
    if not isinstance(data, dict) or data.get("sub") != login["sub"]:
        raise ProtocolError("invalid_musecat_identity", 502)
    return render_template(
        "musecat-data.html",
        kind=name,
        data=data,
        profile=profile_claims(data) if name == "profile" else None,
        arcade_read="arcade:read" in login["scopes"],
    )


# Partner preview only: nearby search exists in the external partner sandbox, not in
# the pilot API. A server without it answers 404/405, shown as a short note.
NEARBY = "/developer/v1/arcades/nearby?lat=37.5665&lon=126.978&distance_limit=5"


@bp.post("/musecat/nearby")
def nearby():
    require_csrf()
    login = require_login()
    if "arcade:read" not in login["scopes"]:
        raise ProtocolError("scope_not_granted", 403)
    try:
        # A fixed demo point (Seoul, 5 km); the user's location is never requested.
        data = read(NEARBY, login)
    except ProtocolError as exc:
        if exc.code != "not_found":
            raise
        return render_template(
            "musecat-data.html", kind="nearby", data=None, unavailable=True
        )
    if not isinstance(data, (dict, list)):
        raise ProtocolError("invalid_musecat_response", 502)
    return render_template(
        "musecat-data.html", kind="nearby", data=data, arcade_read=True
    )


@bp.post("/musecat/arcade")
def arcade():
    require_csrf()
    login = require_login()
    if "arcade:read" not in login["scopes"]:
        raise ProtocolError("scope_not_granted", 403)
    arcade_id = request.form.get("id", "").strip()
    if not ARCADE_ID.fullmatch(arcade_id):
        raise ProtocolError("invalid_request")
    data = read(
        "/developer/v1/arcade?"
        + urllib.parse.urlencode({"id": arcade_id, "expand": "basic,game"}),
        login,
    )
    if not isinstance(data, dict):
        raise ProtocolError("invalid_musecat_response", 502)
    return render_template(
        "musecat-data.html", kind="arcade", data=data, arcade_read=True
    )

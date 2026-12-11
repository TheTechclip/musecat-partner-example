import base64
import hmac
import json
import secrets
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from flask import current_app, request, session

from .storage import digest

# The complete Sign in with Musecat pilot scope list, in display order. Every scope
# is read-only; there is no account:access, write or partner-records scope.
PILOT_SCOPES = (
    "openid",
    "profile",
    "games:read",
    "favorites:read",
    "visits:read",
    "arcade:read",
)
# Musecat refresh-token families last 30 days; queued revocations live as long.
FAMILY = 30 * 24 * 3600


class ProtocolError(Exception):
    def __init__(self, code, status=400, retry_after=None):
        self.code, self.status = code, status
        self.retry_after = retry_after


def ledger():
    return current_app.extensions["ledger"]


def now():
    return int(time.time())


def opaque():
    return secrets.token_urlsafe(32)


def challenge(verifier):
    return (
        base64.urlsafe_b64encode(bytes.fromhex(digest(verifier))).decode().rstrip("=")
    )


def csrf():
    session.setdefault("csrf", opaque())
    return session["csrf"]


def require_csrf():
    if request.headers.get("Origin") not in (
        None,
        current_app.config["PARTNER_ORIGIN"],
    ):
        raise ProtocolError("invalid_origin", 403)
    if not hmac.compare_digest(
        request.form.get("csrf", ""), session.get("csrf", opaque())
    ):
        raise ProtocolError("invalid_csrf", 403)


def reject_duplicates(values):
    if any(len(values.getlist(key)) != 1 for key in values):
        raise ProtocolError("invalid_request")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def client_credentials():
    cid = current_app.config.get("MUSECAT_CLIENT_ID", "")
    secret = current_app.config.get("MUSECAT_CLIENT_SECRET", "")
    if not cid or not secret:
        raise ProtocolError("oidc_configuration_required", 503)
    return cid, secret


def remote(method, path, body=None, token=None):
    """Only call the configured Musecat issuer; never follow redirects or log bodies.

    A body is always sent form-encoded with HTTP Basic client authentication
    (the token and revocation endpoints); reads authenticate with a bearer token.
    """
    url = current_app.config["MUSECAT_ISSUER"] + path
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        cid, secret = client_credentials()
        # OAuth 2.0 (RFC 6749 §2.3.1): form-encode each part before base64.
        basic = urllib.parse.quote_plus(cid) + ":" + urllib.parse.quote_plus(secret)
        headers["Authorization"] = "Basic " + base64.b64encode(basic.encode()).decode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        data = urllib.parse.urlencode(body).encode()
    try:
        with urllib.request.build_opener(NoRedirect).open(
            urllib.request.Request(url, data=data, headers=headers, method=method),
            timeout=10,
        ) as response:
            raw = response.read(262145)
            if len(raw) > 262144:
                raise ProtocolError("musecat_response_too_large", 502)
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        from .recovery import upstream_error

        raise upstream_error(exc) from None
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError):
        raise ProtocolError("musecat_unavailable", 503) from None
    except (ValueError, UnicodeError):
        raise ProtocolError("invalid_musecat_response", 502) from None


def profile_picture(value):
    """Display only the configured Musecat issuer's public file URLs."""
    if not isinstance(value, str) or len(value) > 2048:
        return None
    parsed, issuer = (
        urllib.parse.urlsplit(value),
        urllib.parse.urlsplit(current_app.config["MUSECAT_ISSUER"]),
    )
    if (
        parsed.scheme == "https"
        and parsed.netloc == issuer.netloc
        and not parsed.username
        and not parsed.password
        and not parsed.fragment
        and parsed.path.startswith("/oauth/picture/")
    ):
        return value
    return None


def profile_link(value):
    """Link only to a public profile page on the configured Musecat web origin."""
    if not isinstance(value, str) or len(value) > 2048:
        return None
    parsed, web = (
        urllib.parse.urlsplit(value),
        urllib.parse.urlsplit(current_app.config["MUSECAT_WEB_ORIGIN"]),
    )
    if (
        parsed.scheme == "https"
        and parsed.netloc == web.netloc
        and not parsed.username
        and not parsed.password
        and not parsed.query
        and not parsed.fragment
        and parsed.path.startswith("/p/")
    ):
        return value
    return None

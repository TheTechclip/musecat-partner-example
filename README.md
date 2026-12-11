# Musecat Partner Example

[English](README.md) · [한국어](README.ko.md) · [日本語](README.ja.md)

A runnable **development and testing sample** for **Sign in with Musecat**, the read-only OpenID Connect pilot. Python + Flask + SQLite, Docker Compose, optional Caddy HTTPS, MIT license. It is a learning example for a confidential server-side client, not an OAuth/OIDC provider.

The sample signs a person in with Musecat, verifies the ID token and UserInfo, keeps tokens encrypted on the server, and — with the person's consent — reads their profile, games, favorite arcades, visit summary and public arcade details. Every permission is read-only.

> **Retired:** earlier versions demonstrated an ecosystem draft (`account:access`, Directions A/B, Joint connections, partner game records, account action forms). None of these exist in the pilot and they were removed from this sample. The last version with them is commit `83dc905`.

## Scopes and endpoints

| Scope | What the app receives | Endpoint |
| --- | --- | --- |
| `openid` (required) | App-specific stable `sub`; no email or Musecat user ID | ID token, `/oauth/userinfo` |
| `profile` | `preferred_username`, `nickname`, `picture`, `profile` link, `musecat_level`, `musecat_country` | `/oauth/userinfo`, `GET /developer/v1/me` |
| `games:read` | Games the account plays | `GET /developer/v1/me/games` |
| `favorites:read` | Favorite arcades in the user's order | `GET /developer/v1/me/favorites` |
| `visits:read` | Per-arcade visit counts and last visit day, per-country totals (no timeline) | `GET /developer/v1/me/visits` |
| `arcade:read` | One public arcade's details at a time | `GET /developer/v1/arcade?id=` |

Protocol endpoints on the issuer: `/.well-known/openid-configuration`, `/oauth/authorize`, `/oauth/token`, `/oauth/revoke`, `/oauth/userinfo`, `/oauth/jwks`. Bulk arcade listing and nearby search are not part of the pilot API.

The consent screen is all-or-nothing and previews the user's actual values. Approved items are shared even when the user keeps them private on their public Musecat profile. Signing in again while the app is still connected with the same scopes skips the consent screen. Requesting a new scope, or any registration change, asks again. Revoking any token revokes the whole grant, on every device, so the sample revokes only on Sign out or a login as a different account. Idle expiry only ends the local login, and a new login for the same account replaces the old local session and cancels that account's queued revocations.

Choose what to request with `MUSECAT_SCOPES` (default: all six). It must include `openid` and may only list scopes the app is registered for. If Musecat returns fewer scopes than requested, the sample accepts the subset, disables the reads it was not granted and shows which scopes are missing.

## 1. Run locally

Requires Docker Compose and Python 3 for initialization. See also [local development against a real Musecat server](docs/local-development.md).

```sh
git clone https://github.com/TheTechclip/musecat-partner-example.git
cd musecat-partner-example
python3 scripts/init-env.py
docker compose up -d --build
```

The script creates `.env` with a random `MUSECAT_CLIENT_ID`, session secret and encryption key, preserving existing values. `.env` is excluded from Git and the Docker build context. Open **http://localhost:8088**. `PARTNER_ORIGIN=http://localhost:8088` is the default and is only valid for a **development** client (exact loopback HTTP callback). An `.env` from the retired A/B/Joint sample is not rewritten: move it aside and run the script again.

For a fixed domain, point DNS at your server, set `PARTNER_ORIGIN=https://your-domain.example` and `PARTNER_HOST=your-domain.example`, and run `docker compose --profile https up -d --build`. An existing HTTPS proxy can route to `app:8080` without Caddy.

## 2. Register the app

During the pilot the Musecat operator registers each client (`MUSECAT_OAUTH_CLIENTS`); there is no self-service registration.

1. Open `/onboarding.json`. It is one `MUSECAT_OAUTH_CLIENTS` entry without the secret: `id` (= `MUSECAT_CLIENT_ID`), `name`, `description`, the exact `redirect_uris` (`<PARTNER_ORIGIN>/oidc/callback`) and `scopes` (= `MUSECAT_SCOPES`).
   - HTTPS origin: also `logo_uri`, `policy_uri` (**required for production clients**) and `tos_uri`, served by this sample at `/static/logo.svg`, `/privacy` and `/terms`. Replace them with your own pages for a real service.
   - Loopback HTTP origin: `development: true` and an empty `allowed_user_ids`. Tell the operator which Musecat accounts may test; a development client only works for those accounts.
2. Send it to the Musecat operator. The operator adds a random server secret and configures the client.
3. Put the secret you receive in `.env` as `MUSECAT_CLIENT_SECRET` and recreate the containers: `docker compose up -d --build --force-recreate`. Keep the secret server-side; never put it in issues, screenshots or frontend code.

Changing callbacks or scopes later is a registration change: send the updated JSON, and users consent again.

## 3. Try it

1. Choose **Sign in with Musecat**. Sign in to Musecat, review the preview and continue.
2. Back on the sample you see your nickname, avatar, level, country and profile link (with `profile`), the app-specific `sub`, and the granted scopes.
3. Use **Profile**, **Games**, **Favorite arcades** and **Visit summary** to call the `/developer/v1/me*` endpoints. Favorites and visits link to **Details**, which reads `/developer/v1/arcade` (with `arcade:read`). You can also enter an arcade ID directly.
   - **Nearby arcades** (*partner preview only*, with `arcade:read`) calls `/developer/v1/arcades/nearby` around a fixed point in Seoul (5 km); your location is never requested. Only the external partner preview sandbox offers this endpoint. Elsewhere Musecat answers 404 and the sample shows a short note instead.
4. Choose **Sign out** (`POST /logout`). Local access ends immediately; the worker revokes the refresh token through the encrypted persistent outbox, retrying with backoff. This does not sign you out of Musecat. Keep the worker running.
5. Sign in again: Sign out disconnected the app, so Musecat asks for consent again. While the app stays connected (for example after the 10-minute local login simply expires) a new login with the same scopes returns without the consent screen.

`/developer-openapi.json` serves the bundled pilot API contract.

## How the login is verified

- PKCE S256, session-bound one-use `state` and `nonce`, and the callback `iss` must equal `MUSECAT_ISSUER` before the code is exchanged. Duplicated callback parameters are rejected; a callback (including a denial) cannot be replayed.
- Discovery metadata must match the configured issuer's endpoints exactly.
- The ID token must be RS256 with a `kid` found in the issuer's JWKS (RSA, ≥ 2048 bits); `iss`, `aud` (exactly the client ID), `azp` if present, `iat`, `exp` (lifetime ≤ 10 minutes) and `nonce` are checked.
- The token response must be a Bearer token with `expires_in` ≤ 600 and a `scope` that contains `openid` and nothing beyond the request.
- UserInfo `sub` must equal the ID token's `sub`. Every `/developer/v1/me*` response must carry the same `sub`.
- Displayed profile values are bounded: the avatar only from the issuer's `/oauth/picture/`, the profile link only to `MUSECAT_WEB_ORIGIN/p/…`, level an integer, country a two-letter code.
- Local identity is a hash of issuer plus `sub`, never a nickname or username match. Tokens stay encrypted on the server and never reach the browser.
- The local login lasts at most 10 minutes (and no longer than token expiry) with no silent refresh. An upstream `invalid_token` (revoked or expired grant) ends the local login.
- If verification fails after tokens were issued, they are queued for revocation.

See [the implementation](partner/oidc.py) and [PyJWT's validation API](https://pyjwt.readthedocs.io/en/stable/api.html).

## Error recovery

Browser routes display a translated cause and next action with the stable error code and HTTP status: wrong origin, client/secret/scope configuration, callback mismatch, verification failure, expired code, denied consent, scope not granted, arcade or endpoint not found, rate limit (with a bounded `Retry-After`), ended login and unavailable service. Upstream error descriptions are never shown. `/onboarding.json`, `/developer-openapi.json` and `/health` always answer JSON; `?format=json` forces JSON on browser routes. Do not replay a callback or authorization code. See [recovery handling](partner/recovery.py).

## Structure and verification

| File | Responsibility |
| --- | --- |
| `partner/oidc.py` | Login, ID token/UserInfo verification, session, read-only API calls |
| `partner/web.py` | Home, sign-out, registration JSON, policy pages, API contract, language |
| `partner/common.py` | Pilot scope list, CSRF, issuer-only HTTP client, display validation |
| `partner/storage.py` | Fernet-encrypted SQLite ledger |
| `partner/worker.py` | Durable revocation queue with exponential backoff |
| `partner/recovery.py` | Translated browser recovery with unchanged JSON error codes |
| `partner/i18n.py` | English, Korean and Japanese interface catalog |
| `partner/developer-openapi.json` | Pilot Developer API contract snapshot |

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
docker compose config --quiet
```

Docker uses Python 3.13; local tests need the packages in `requirements.txt`. Tests cover PKCE/state/nonce binding, ID token rejection cases, UserInfo and resource `sub` checks, partial and excess scopes, configuration validation, each read endpoint, arcade ID validation, token revocation on logout, expiry and failure, worker backoff, CSRF/Origin checks, registration JSON, language selection, recovery pages and that the bundled contract contains every endpoint the sample calls. CI runs tests, Compose validation and a Docker build.

To refresh the contract snapshot from a deployment (YAML conversion is a development task, not a runtime dependency):

```sh
.venv/bin/pip install -r requirements-dev.txt
curl --fail --silent --show-error https://db-dev.musecat.app/developer/openapi.yaml -o /tmp/musecat-developer-openapi.yaml
.venv/bin/python scripts/update-api-schema.py /tmp/musecat-developer-openapi.yaml
.venv/bin/python -m unittest discover -s tests -v
```

The current snapshot comes from Backend Core `main` (`2b273c9`, `docs/developer-openapi.yaml`). The Musecat reference at `<issuer>/developer` and `<issuer>/developer/sign-in-with-musecat.md` is authoritative.

## Implementation boundaries

- One confidential client; no registration, password, email or real-account storage beyond the current login.
- Raw secrets live in environment variables. Stored tokens and PKCE verifiers are encrypted; state lookup keys use SHA-256. Preserve `DATA_KEY` and `SESSION_SECRET` across restarts and never publish the key with the database.
- Login attempt: 5 minutes. Local login: ≤ 10 minutes. Queued revocations are retried for up to 30 days (5 seconds up to 5 minutes between attempts), then dropped.
- HTTP access logging is disabled: callback URLs carry short-lived codes. Do not collect them in logs or analytics.
- The sample never retries a code exchange and does not automatically repeat reads after HTTP 429.

Dependencies: [Flask](https://pypi.org/project/Flask/), [cryptography](https://pypi.org/project/cryptography/), [PyJWT](https://pypi.org/project/PyJWT/), [gunicorn](https://pypi.org/project/gunicorn/).

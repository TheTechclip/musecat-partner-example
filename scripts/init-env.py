#!/usr/bin/env python3
"""Generate local-only sample secrets. Existing values are preserved."""

import base64
import os
from pathlib import Path
import secrets

root = Path(__file__).resolve().parent.parent
path = root / ".env"
lines = (path if path.exists() else root / ".env.example").read_text().splitlines()
LEGACY = ("PARTNER_ID=", "MUSECAT_LOGIN_CLIENT_ID=", "PARTNER_TO_MUSECAT_KEY=")
if any(line.startswith(LEGACY) for line in lines):
    raise SystemExit(
        ".env uses the retired A/B/Joint layout. Move it aside and run this script "
        "again; the read-only pilot uses one client (MUSECAT_CLIENT_ID/SECRET)."
    )
for key, value in [
    ("MUSECAT_CLIENT_ID", "change_me"),
    ("MUSECAT_CLIENT_SECRET", ""),
    (
        "MUSECAT_SCOPES",
        "openid profile games:read favorites:read visits:read arcade:read",
    ),
    ("SESSION_SECRET", ""),
    ("DATA_KEY", ""),
]:
    if not any(line.startswith(key + "=") for line in lines):
        lines.append(key + "=" + value)
generated = []
for line in lines:
    if "=" in line and not line.startswith("#"):
        key, value = line.split("=", 1)
        if key == "MUSECAT_CLIENT_ID" and value in ("", "change_me"):
            value = "example_" + secrets.token_hex(4)
        elif key == "SESSION_SECRET" and not value:
            value = secrets.token_urlsafe(32)
        elif key == "DATA_KEY" and not value:
            value = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
        line = key + "=" + value
    generated.append(line)
os.umask(0o077)
path.write_text("\n".join(generated) + "\n")
path.chmod(0o600)
print(
    "Prepared .env (existing values preserved). Set PARTNER_ORIGIN, then send "
    "/onboarding.json to the Musecat operator and put the issued secret in "
    "MUSECAT_CLIENT_SECRET."
)

"""Durable token revocation delivery; run as one separate Compose service."""

import time

from . import create_app
from .common import ProtocolError, ledger, now, remote


def deliver(app):
    with app.app_context():
        with ledger().transaction() as tx:
            jobs = ledger().items(tx, "outbox")
        delivered = 0
        for jid, job in jobs:
            if job["next"] > now():
                continue
            try:
                if job.get("kind") != "oidc":
                    # Jobs left by the retired ecosystem sample cannot be delivered.
                    with ledger().transaction() as tx:
                        ledger().delete(tx, "outbox", jid)
                    continue
                if job["client_id"] != app.config.get("MUSECAT_CLIENT_ID"):
                    raise ProtocolError("oidc_configuration_required", 503)
                remote("POST", "/oauth/revoke", {"token": job["token"]})
                with ledger().transaction() as tx:
                    ledger().delete(tx, "outbox", jid)
                delivered += 1
            except ProtocolError:
                job["attempts"] += 1
                job["next"] = now() + min(300, 5 * 2 ** min(job["attempts"], 6))
                with ledger().transaction() as tx:
                    ledger().put(tx, "outbox", jid, job, job.get("expires", now() + 86400))
        with ledger().transaction() as tx:
            ledger().prune(tx)
        return delivered


if __name__ == "__main__":
    application = create_app()
    while True:
        deliver(application)
        time.sleep(5)

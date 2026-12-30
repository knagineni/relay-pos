"""Commit staff decisions before local execution or dispatch through the Temporal worker."""

import os

from relay.pos.models import Invalid

from .steps import run_local


class TransactionService:
    def __init__(self, store):
        self.store = store
        self.mode = "temporal" if os.getenv("RELAY_TEMPORAL_ADDRESS") else "local"
        if self.mode == "temporal" and not store.dsn:
            raise RuntimeError("Temporal requires RELAY_POSTGRES_DSN")

    def execute(self, sale):
        if sale["state"] != "PROCESSING":
            return sale
        if sale["executor"] != self.mode:
            raise Invalid("Resume on the original transaction engine.")
        if self.mode == "temporal":
            # The worker discovers approved sales by polling the committed ledger.
            return sale
        try:
            return run_local(self.store, sale)
        except Exception:
            import logging

            logging.exception("Execution suspended for %s", sale["id"])
            return self.store.view(sale["id"])

    def decide(self, sid, body, actor, verification):
        return self.execute(
            self.store.begin(sid, body.version, body.decision, actor, verification, self.mode)
        )

    def recover(self, sid, actor):
        return self.execute(self.store.begin_recovery(sid, actor, self.mode))

"""Commit staff decisions before local execution or dispatch through the Temporal worker."""

import os

from relay.contracts import RuleViolation

from .steps import run_local


class OrderExecutionService:
    def __init__(self, store):
        self.store = store
        self.mode = "temporal" if os.getenv("RELAY_TEMPORAL_ADDRESS") else "local"
        if self.mode == "temporal" and not store.dsn:
            raise RuntimeError("Temporal requires RELAY_POSTGRES_DSN")

    def execute(self, sale):
        if sale["state"] != "PROCESSING":
            return sale
        if sale["executor"] != self.mode:
            raise RuleViolation("Resume on the original transaction engine.")
        if self.mode == "temporal":
            # The worker discovers approved sales by polling the committed ledger.
            return sale
        try:
            return run_local(self.store, sale)
        except Exception:
            import logging

            logging.exception("Execution suspended for %s", sale["id"])
            return self.store.checkout_details(sale["id"])

    def decide(self, sid, version, decision, actor="preview", verification=None):
        return self.execute(
            self.store.record_quote_decision(sid, version, decision, actor, verification, self.mode)
        )

    def recover(self, sid, actor="preview", *, verification=None):
        return self.execute(
            self.store.prepare_order_recovery(sid, actor, self.mode, verification=verification)
        )

"""Local synthetic duplicate-submit benchmark. Never targets a deployed application."""

import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from relay.commerce.cart import CartDraft
from relay.commerce.ledger import CommerceLedger
from relay.order_execution.steps import run_local


def main():
    with tempfile.TemporaryDirectory() as tmp:
        store = CommerceLedger(Path(tmp) / "benchmark.db")
        ids = []
        for customer in store.workspace_snapshot()["customers"][:40]:
            if customer["locked"]:
                continue
            account = customer["id"]
            draft = CartDraft(account=account, items=[{"action": "add", "sku": "own", "plan": "Plus"}])
            store.save_quote(draft, account)
            ids.append(account)
        def approve(sid):
            return run_local(store, store.record_quote_decision(sid, 1, "approve"))

        start = time.monotonic()
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(approve, ids * 3))
        elapsed = time.monotonic() - start
        receipts = {r["receipt"] for r in results}
        assert None not in receipts and len(receipts) == len(ids)
        with store.tx(False) as con:
            for table in ("payments", "approvals"):
                assert con.execute("SELECT count(*) FROM " + table).fetchone()[0] == len(ids)
        print(f"{len(results)} approvals, {len(receipts)} unique captures, {elapsed:.2f} seconds")


if __name__ == "__main__":
    main()

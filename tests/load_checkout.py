"""Local synthetic duplicate-submit benchmark. Never targets a deployed application."""

import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from relay.pos.models import Draft
from relay.pos.store import Store


def main():
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "benchmark.db")
        ids = []
        for customer in store.snapshot()["customers"][:40]:
            if customer["locked"]:
                continue
            account = customer["id"]
            draft = Draft(account=account, items=[{"action": "add", "sku": "own", "plan": "Plus"}])
            store.quote(draft, account)
            ids.append(account)
        start = time.monotonic()
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda sid: store.decide(sid, 1, "approve"), ids * 3))
        elapsed = time.monotonic() - start
        receipts = {r["receipt"] for r in results}
        assert None not in receipts and len(receipts) == len(ids)
        with store.tx(False) as con:
            for table in ("payments", "approvals"):
                assert con.execute("SELECT count(*) FROM " + table).fetchone()[0] == len(ids)
        print(f"{len(results)} approvals, {len(receipts)} unique captures, {elapsed:.2f} seconds")


if __name__ == "__main__":
    main()

"""Opt-in integration with an ephemeral PostgreSQL cluster, Temporal and HTTP provider."""

import asyncio
import os
import socket
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(
    os.getenv("RELAY_INTEGRATION") == "1", "Set RELAY_INTEGRATION=1 for isolated PG and Temporal"
)
class Enterprise(unittest.IsolatedAsyncioTestCase):
    async def test_worker(self):
        import pgserver
        import uvicorn
        from temporalio.testing import WorkflowEnvironment

        from relay.providers.order_operations import factory
        from relay.events.kafka_publisher import publish_one
        from relay.commerce.cart import CartDraft
        from relay.commerce.ledger import CommerceLedger
        from relay.order_execution.worker import dispatch, serve

        with tempfile.TemporaryDirectory() as tmp:
            pg = pgserver.get_server(Path(tmp) / "postgres")
            try:
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1", 0))
                    with patch.dict(
                        os.environ,
                        RELAY_PROVIDER_TOKEN="a" * 32,
                        RELAY_PROVIDER_DB=tmp + "/provider.db",
                        RELAY_PROVIDER_URL="http://127.0.0.1:%d" % sock.getsockname()[1],
                    ):
                        server = uvicorn.Server(uvicorn.Config(factory(), log_level="error"))
                        thread = threading.Thread(
                            target=server.run, kwargs={"sockets": [sock]}, daemon=True
                        )
                        thread.start()
                        try:
                            for _ in range(100):
                                if server.started:
                                    break
                                await asyncio.sleep(0.05)
                            self.assertTrue(server.started)
                            store = CommerceLedger(dsn=pg.get_uri())
                            other = CommerceLedger(dsn=pg.get_uri(), store_id="015")
                            cart = CartDraft(
                                account="AC-1001",
                                scenario="provision",
                                items=[
                                    dict(
                                        action="upgrade",
                                        line="L001-1",
                                        sku="air",
                                        plan="Plus",
                                        trade="good",
                                        promo=True,
                                    )
                                ],
                            )
                            store.save_quote(cart, "sample")

                            class AckProducer:
                                def produce(self, topic, key, value, on_delivery):
                                    on_delivery(None, None)

                                def flush(self, timeout):
                                    return 0

                            self.assertTrue(publish_one(store, AckProducer(), "relay.sales.v1"))
                            approved = await asyncio.gather(
                                *(
                                    asyncio.to_thread(
                                        store.record_quote_decision, "sample", 1, "approve", executor="temporal"
                                    )
                                    for _ in range(4)
                                )
                            )
                            self.assertEqual(len({s["workflow"] for s in approved}), 1)
                            tools = Path(".relay/test-tools").resolve()
                            tools.mkdir(exist_ok=True, parents=True)
                            async with await WorkflowEnvironment.start_local(
                                download_dest_dir=str(tools)
                            ) as env:
                                # Commit and submit before starting the worker.
                                await dispatch(env.client, store, approved[0])
                                await dispatch(env.client, store, approved[1])
                                for phase in ("PROVISION_PENDING", "COMPLETE"):
                                    worker = asyncio.create_task(
                                        serve(env.client, CommerceLedger(dsn=pg.get_uri()))
                                    )
                                    try:
                                        for _ in range(200):
                                            if worker.done():
                                                await worker
                                            sale = await asyncio.to_thread(store.checkout_details, "sample")
                                            if sale["state"] == phase:
                                                break
                                            await asyncio.sleep(0.1)
                                        self.assertEqual(sale["state"], phase, sale["events"])
                                    finally:
                                        worker.cancel()
                                        await asyncio.gather(worker, return_exceptions=True)
                                    if phase == "PROVISION_PENDING":
                                        self.assertIsNone(sale["receipt"])
                                        store.prepare_order_recovery("sample", executor="temporal")
                                self.assertTrue(sale["receipt"])
                                self.assertEqual(other.workspace_snapshot()["sales"], [])
                                self.assertEqual(store.workspace_snapshot()["devices"]["air"]["stock"], 11)
                                with store.tx(False) as db:
                                    for table in (
                                        "payments",
                                        "approvals",
                                        "inventory_reservations",
                                    ):
                                        self.assertEqual(
                                            db.execute("SELECT count(*) FROM " + table).fetchone()[
                                                0
                                            ],
                                            1,
                                        )

                                # Restore only into a new database in this temporary cluster.
                                import psycopg
                                from pgserver._commands import POSTGRES_BIN_PATH

                                with psycopg.connect(pg.get_uri(), autocommit=True) as admin:
                                    admin.execute("CREATE DATABASE drill")
                                dump = tmp + "/ledger.dump"
                                subprocess.run(
                                    [
                                        POSTGRES_BIN_PATH / "pg_dump",
                                        "-Fc",
                                        "-n",
                                        "relay_014",
                                        "-f",
                                        dump,
                                        pg.get_uri(),
                                    ],
                                    check=True,
                                )
                                subprocess.run(
                                    [
                                        POSTGRES_BIN_PATH / "pg_restore",
                                        "--exit-on-error",
                                        "-d",
                                        pg.get_uri("drill"),
                                        dump,
                                    ],
                                    check=True,
                                )
                                restored = CommerceLedger(dsn=pg.get_uri("drill"))
                                self.assertEqual(
                                    restored.checkout_details("sample")["receipt"], sale["receipt"]
                                )
                                self.assertEqual(
                                    restored.checkout_details("sample")["events"], sale["events"],
                                )
                        finally:
                            server.should_exit = True
                            thread.join(5)
            finally:
                pg.cleanup()

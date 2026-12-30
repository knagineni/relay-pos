"""Durable dispatch from the transaction journal. Safe to restart after lost responses."""

import asyncio
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor

from temporalio import activity
from temporalio.client import Client
from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.worker import Worker

from relay.commerce.ledger import CommerceLedger

from .temporal_checkout import Checkout
from .steps import transition


class Activities:
    def __init__(self, store):
        self.store = store

    @activity.defn(name="relay.transition")
    def advance(self, sale: str, generation: int, step: str) -> dict:
        result = transition(self.store, sale, generation, step)
        return {k: result.get(k) for k in ("state", "generation", "step")}


def queue(store):
    return "relay-" + store.store_id


def pending(store):
    with store.tx(False) as con:
        return [
            json.loads(row[0])
            for row in con.execute("SELECT detail FROM sales WHERE state='PROCESSING'")
        ]


async def dispatch(client, store, sale):
    if sale.get("executor") != "temporal":
        return
    try:
        # The persisted workflow ID is stable for retries within a recovery generation.
        await client.start_workflow(
            Checkout.run,
            args=[sale["id"], sale["generation"], sale["step"]],
            id=sale["workflow"],
            task_queue=queue(store),
            id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
        )
    except WorkflowAlreadyStartedError:
        # Worker death leaves a running workflow. A terminal failure requires explicit recovery.
        return


async def serve(client, store):
    with ThreadPoolExecutor(max_workers=8) as pool:
        async with Worker(
            client,
            task_queue=queue(store),
            activities=[Activities(store).advance],
            workflows=[Checkout],
            activity_executor=pool,
        ):
            while True:
                try:
                    for sale in await asyncio.to_thread(pending, store):
                        await dispatch(client, store, sale)
                except Exception:
                    logging.exception("Dispatch paused. Retrying committed sales.")
                await asyncio.sleep(1)


async def main():
    store = CommerceLedger()
    if not store.dsn:
        raise RuntimeError("Set RELAY_POSTGRES_DSN for the worker")
    await serve(await Client.connect(os.environ["RELAY_TEMPORAL_ADDRESS"]), store)


if __name__ == "__main__":
    asyncio.run(main())

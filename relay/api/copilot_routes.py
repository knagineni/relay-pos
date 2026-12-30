"""Connect the staff Copilot routes and store views to local or remote assistance."""

import logging
import os
import re
from importlib.util import find_spec

import httpx
from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from relay.copilot.ollama import MODEL, installed
from relay.access.service_credentials import AccountScope
from relay.telemetry import span

from .client_disconnect import until_disconnect
from relay.copilot.contracts import CopilotQuestion

SALE_REFERENCE = re.compile(r"\bS-[a-f0-9]{24}\b")
LOGGER = logging.getLogger("relay")


class Copilot:
    def __init__(self, index, store, access, remote):
        self.index = index
        self.store = store
        self.access = access
        self.remote = remote

    def attach(self, api):
        api.get("/api/gemma")(self.gemma_status)
        api.post("/api/assist")(self.assistant)

    def enabled(self):
        return os.getenv("RELAY_DISABLE_AI") != "1" and (
            self.remote is not None or all(find_spec(module) for module in ("mcp", "langgraph"))
        )

    def engine(self):
        return "LangGraph" if self.enabled() else "Disabled"

    def gemma_status(self, request: Request):
        request.state.actor.require("assist")
        if not self.enabled():
            return {"model": MODEL, "available": False}
        if self.remote:
            try:
                return self.remote.gemma_status()
            except httpx.HTTPError:
                return {"model": MODEL, "available": False}
        return {"model": MODEL, "available": installed()}

    def add_recent_runs(self, request, snapshot, account):
        if not self.remote or not self.enabled() or "assist" not in snapshot["staff"]["permissions"]:
            return
        actor = request.state.actor
        visible_account = next(
            (
                customer["id"] for customer in snapshot["customers"]
                if not customer.get("masked") and (actor.restricted or customer["id"] == account)
            ),
            None,
        )
        if not visible_account:
            return

        scope = AccountScope(store=self.store.store_id, actor=actor.name, account=visible_account)
        try:
            runs = self.remote.recent_runs(scope)
        except httpx.HTTPError:
            # Account and order views remain available during a Copilot outage.
            return
        snapshot["traces"] = sorted(
            [*snapshot["traces"], *runs], key=lambda run: run["time"], reverse=True,
        )[:40]

    def remote_proposal(self, scope, sale_key, run):
        # Saved quotes and locally recorded runs can be resolved while Copilot is offline.
        if not self.remote or not run or self.store.has_checkout_record(sale_key):
            return None
        if self.store.find_copilot_run(scope.account, run):
            return None
        try:
            return self.remote.lookup_run(scope, run)
        except httpx.HTTPError as error:
            raise HTTPException(
                503, "Copilot is unavailable. Start a manual quote or try again."
            ) from error

    def assist_scope(self, request, account):
        verification = self.access.check(request, account, "assist")
        if verification is None:
            with self.store.tx(False) as connection:
                self.store.read_account(connection, account)
        return AccountScope(
            store=self.store.store_id, actor=request.state.actor.name, account=account,
            verification=verification,
        )

    async def assistant(self, request: Request, body: CopilotQuestion):
        scope = await run_in_threadpool(self.assist_scope, request, body.account)
        if not self.enabled():
            raise HTTPException(503, "Copilot disabled. Checkout remains available.")
        if not body.sale and (match := SALE_REFERENCE.search(body.question)):
            body = body.model_copy(update={"sale": match[0]})
        try:
            with span("copilot.assist") as observation:
                try:
                    result = await until_disconnect(request, self.run(scope, body))
                except HTTPException as error:
                    if error.status_code == 499 and observation is not None:
                        observation.set_attribute("copilot.status", "cancelled")
                    raise
                if observation is not None:
                    for field in ("status", "tool_attempts", "duration_ms"):
                        observation.set_attribute(f"copilot.{field}", result[field])
                return result
        except HTTPException:
            raise
        except Exception as error:
            LOGGER.exception("Copilot failed")
            raise HTTPException(503, "Copilot unavailable. Checkout remains available.") from error

    async def run(self, scope, body):
        if self.remote:
            return await self.remote.assist(scope, body)

        from relay.copilot.workflow import assist

        return await assist(self.store, self.index, body, actor=scope.actor)

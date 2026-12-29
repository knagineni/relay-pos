"""Staff APIs and read-only agent entry point. No model is loaded for checkout."""

import logging
import os
import re
from importlib.util import find_spec

import httpx
from fastapi import HTTPException, Request

from relay.gemma import MODEL, installed
from relay.pos.models import Draft
from relay.security.issue import redeem
from relay.service_auth import Scope
from relay.telemetry import span
from relay.workflows.service import TransactionService

from .connection import until_disconnect
from .schemas import Decision, NewAccount, Question, Submit, Verification


def attach(api, index, store, access, *, remote=None):
    service = TransactionService(store)

    def ai_enabled():
        return os.getenv("RELAY_DISABLE_AI") != "1" and (remote is not None or find_spec("mcp") is not None)

    def scope_for(request, account, permission=None):
        ref = access.check(request, account, permission)
        return Scope(
            store=store.store_id, actor=request.state.actor.name, account=account, verification=ref,
        )

    @api.get("/api/gemma")
    def gemma_status(request: Request):
        request.state.actor.require("assist")
        if ai_enabled() and remote:
            try:
                return remote.gemma_status()
            except httpx.HTTPError:
                return {"model": MODEL, "available": False}
        return {"model": MODEL, "available": ai_enabled() and installed()}

    @api.get("/api/store")
    def data(request: Request, account: str = "AC-1001"):
        snapshot = access.visible(request, store.snapshot())
        if remote and ai_enabled() and "assist" in snapshot["staff"]["permissions"]:
            actor = request.state.actor
            visible = next(
                (c for c in snapshot["customers"] if not c.get("masked") and
                 (actor.restricted or c["id"] == account)),
                None,
            )
            if visible:
                scope = Scope(
                    store=store.store_id, actor=actor.name, account=visible["id"],
                )
                try:
                    runs = remote.recent_runs(scope)
                    snapshot["traces"] = sorted(
                        [*snapshot["traces"], *runs], key=lambda run: run["time"], reverse=True,
                    )[:40]
                except httpx.HTTPError:
                    pass  # Order and account views remain available during a Copilot outage.
        return {
            **snapshot,
            "mode": index.mode,
            "engine": ("LangGraph" if find_spec("langgraph") else "Python preview")
            if ai_enabled()
            else "Disabled",
            "executor": service.mode,
            "ledger": "PostgreSQL" if store.dsn else "SQLite",
        }

    @api.post("/api/verify")
    def verify(request: Request, body: Verification):
        return redeem(store, request.state.actor.name, body.account, body.code)

    @api.post("/api/customers")
    def create(request: Request, customer: NewAccount):
        request.state.actor.require("sell")
        return store.onboard(customer.name, customer.region)

    @api.post("/api/estimate")
    def estimate(request: Request, draft: Draft):
        access.check(request, draft.account, "sell")
        return store.quote(draft)

    @api.post("/api/quotes")
    def save(request: Request, req: Submit):
        scope = scope_for(request, req.draft.account, "sell")
        proposal = None
        if remote and req.run:
            with store.tx(False) as db:
                saved = db.execute("SELECT 1 FROM sales WHERE id=?", (req.key,)).fetchone()
            if not saved and not store.prior_run(req.draft.account, req.run):
                try:
                    proposal = remote.lookup_run(scope, req.run)
                except httpx.HTTPError as exc:
                    raise HTTPException(503, "Copilot is unavailable. Start a manual quote or try again.") from exc
        return store.quote(req.draft, req.key, actor=scope.actor, run=req.run, proposal_record=proposal)

    @api.get("/api/sales/{sid}")
    def view(request: Request, sid: str):
        sale = store.view(sid)
        access.check(request, sale["account"])
        return sale

    @api.post("/api/sales/{sid}/decision")
    def decide(request: Request, sid: str, body: Decision):
        sale = store.view(sid)
        ref = access.check(request, sale["account"], "sell")
        if request.state.actor.restricted and body.decision == "approve" and not body.consent:
            raise HTTPException(403, "Explicit customer consent required.")
        with span("sale.decision", sale=sid):
            return service.decide(sid, body, request.state.actor.name, ref)

    @api.post("/api/sales/{sid}/recover")
    def recover(request: Request, sid: str):
        access.check(request, store.view(sid)["account"], "recover")
        with span("sale.recover", sale=sid):
            return service.recover(sid, request.state.actor.name)

    @api.get("/api/events")
    def events(request: Request, after: int = 0):
        request.state.actor.require("events")
        with store.tx(False) as db:
            return [
                {"offset": i, "sale": s, "kind": k, "at": ts}
                for i, s, k, ts in db.execute(
                    "SELECT id,sale,kind,ts FROM outbox_events WHERE id>? ORDER BY id LIMIT 100",
                    (after,),
                )
            ]

    @api.post("/api/assist")
    async def assistant(request: Request, req: Question):
        scope = scope_for(request, req.account, "assist")
        if not ai_enabled():
            raise HTTPException(503, "Copilot disabled. Checkout remains available.")
        match = re.search(r"\bS-[a-f0-9]{24}\b", req.question)
        if not req.sale and match:
            req = req.model_copy(update={"sale": match[0]})
        with store.tx(False) as db:
            store.customer(db, req.account)
        try:
            with span("copilot.assist") as observation:
                if remote:
                    work = remote.assist(scope, req)
                else:
                    from relay.langgraph.workflow import assist

                    work = assist(store, index, req, actor=scope.actor)
                try:
                    result = await until_disconnect(request, work)
                except HTTPException as exc:
                    if exc.status_code == 499 and observation is not None:
                        observation.set_attribute("copilot.status", "cancelled")
                    raise
                if observation is not None:
                    observation.set_attribute("copilot.status", result["status"])
                    observation.set_attribute("copilot.tool_attempts", result["tool_attempts"])
                    observation.set_attribute("copilot.duration_ms", result["duration_ms"])
                return result
        except HTTPException:
            raise
        except Exception as exc:
            logging.getLogger("relay").exception("Copilot failed")
            raise HTTPException(503, "Copilot unavailable. Checkout remains available.") from exc

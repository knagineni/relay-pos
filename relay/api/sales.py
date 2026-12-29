"""Staff APIs and read-only agent entry point. No model is loaded for checkout."""

import asyncio
import logging
import os
import re
from importlib.util import find_spec

from fastapi import HTTPException, Request

from relay.pos.models import Draft
from relay.security.issue import redeem
from relay.telemetry import span
from relay.workflows.service import TransactionService

from .schemas import Decision, NewAccount, Question, Submit, Verification


def attach(api, index, store, access):
    service = TransactionService(store)

    def ai_enabled():
        return os.getenv("RELAY_DISABLE_AI") != "1" and find_spec("mcp") is not None

    @api.get("/api/gemma")
    def gemma_status(request: Request):
        from relay.gemma import MODEL, installed

        request.state.actor.require("assist")
        return {"model": MODEL, "available": ai_enabled() and installed()}

    @api.get("/api/store")
    def data(request: Request):
        return {
            **access.visible(request, store.snapshot()),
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
        access.check(request, req.draft.account, "sell")
        return store.quote(req.draft, req.key, actor=request.state.actor.name, run=req.run)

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
            result = service.decide(sid, body, request.state.actor.name, ref)
            return result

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
        access.check(request, req.account, "assist")
        if not ai_enabled():
            raise HTTPException(503, "Copilot disabled. Checkout remains available.")
        match = re.search(r"\bS-[a-f0-9]{24}\b", req.question)
        if not req.sale and match:
            req = req.model_copy(update={"sale": match[0]})
        with store.tx(False) as db:
            store.customer(db, req.account)
        try:
            from relay.langgraph.workflow import assist

            with span("copilot.assist"):
                return await asyncio.wait_for(assist(store, index, req), timeout=125)
        except asyncio.TimeoutError:
            raise HTTPException(504, "Copilot timed out. Try again with Gemma disabled.")
        except Exception as exc:
            logging.getLogger("relay").exception("Copilot failed")
            raise HTTPException(503, "Copilot unavailable. Checkout remains available.") from exc

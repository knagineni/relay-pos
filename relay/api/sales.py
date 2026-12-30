"""Expose store data, quote revisions, checkout decisions and order recovery."""

from fastapi import HTTPException, Request

from relay.pos.models import Draft
from relay.security.issue import redeem
from relay.service_auth import Scope
from relay.telemetry import span
from relay.workflows.service import TransactionService

from .schemas import Decision, NewAccount, Submit, Verification


def attach(api, index, store, access, copilot):
    service = TransactionService(store)

    @api.get("/api/store")
    def data(request: Request, account: str = "AC-1001"):
        snapshot = access.visible(request, store.snapshot())
        copilot.add_recent_runs(request, snapshot, account)
        return {
            **snapshot,
            "mode": index.mode,
            "engine": copilot.engine(),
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
        # Cart edits can request a fresh estimate without creating an order.
        access.check(request, draft.account, "sell")
        return store.estimate(draft)

    @api.post("/api/quotes")
    def save(request: Request, body: Submit):
        verification = access.check(request, body.draft.account, "sell")
        scope = Scope(
            store=store.store_id, actor=request.state.actor.name,
            account=body.draft.account, verification=verification,
        )
        proposal = copilot.remote_proposal(scope, body.key, body.run)
        return store.quote(
            body.draft, body.key, actor=scope.actor, run=body.run, proposal_record=proposal,
        )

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

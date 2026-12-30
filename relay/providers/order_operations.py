"""Retry-safe synthetic payment, order and eSIM provider. No customer or card data."""

import json
import os
import secrets
import sqlite3
import uuid
from contextlib import closing
from typing import Literal

import httpx
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from relay.api import health
from relay.local_storage import database_path
from relay.telemetry import carrier, span

OUTCOMES = {
    "AUTHORIZE": {"OK", "DECLINED", "UNKNOWN"},
    "ORDER": {"OK", "REJECTED"},
    "PROVISION": {"OK", "TIMEOUT", "REJECTED"},
    "RECONCILE": {"CAPTURED", "NO_CHARGE"},
}


class Operation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: str = Field(min_length=1, max_length=160)
    action: Literal[
        "AUTHORIZE", "ORDER", "PROVISION", "RETRY", "VERIFY", "CAPTURE", "VOID", "RECONCILE"
    ]
    amount: int = Field(ge=0)
    scenario: str


def parse_response(response, action):
    response.raise_for_status()
    result = response.json()
    if not isinstance(result, dict):
        raise ValueError("Invalid provider response")
    ref, status = result.get("ref"), result.get("status")
    if (not isinstance(ref, str) or not ref.strip() or len(ref) > 160
            or not isinstance(status, str) or status not in OUTCOMES.get(action, {"OK"})):
        raise ValueError("Invalid provider response")
    return {"ref": ref, "status": status}


def execute(con, op):
    """Return the saved outcome for a repeated reference and action."""
    key = op.reference + ":" + op.action
    payload = op.model_dump_json()

    def lookup(action):
        row = con.execute(
            "SELECT request,response FROM provider_results WHERE ref=?",
            (op.reference + ":" + action,),
        ).fetchone()
        if row:
            previous = Operation.model_validate_json(row[0])
            if previous.amount != op.amount or previous.scenario != op.scenario:
                raise ValueError("Conflicting operation")
            return json.loads(row[1])
        return None

    def status(action):
        return (lookup(action) or {}).get("status")

    cached = lookup(op.action)
    if cached:
        return cached
    action = op.action
    outcome = "OK"
    if action == "AUTHORIZE":
        outcome = {"decline": "DECLINED", "unknown": "UNKNOWN"}.get(op.scenario, "OK")
    elif action == "RECONCILE":
        if status("CAPTURE"):
            outcome = "CAPTURED"
        elif status("AUTHORIZE") == "UNKNOWN":
            outcome = "NO_CHARGE"
        else:
            raise ValueError("No uncertain payment to reconcile")
    elif status("AUTHORIZE") != "OK" or status("VOID"):
        raise ValueError("No active authorization")
    elif action == "VOID":
        if status("CAPTURE"):
            raise ValueError("Already captured")
    elif action == "ORDER":
        if op.scenario == "order":
            outcome = "REJECTED"
    elif status("ORDER") != "OK":
        raise ValueError("No accepted order")
    elif action == "PROVISION":
        outcome = {"provision": "TIMEOUT", "reject": "REJECTED"}.get(op.scenario, "OK")
    elif action == "RETRY":
        if status("PROVISION") != "TIMEOUT":
            raise ValueError("Provisioning retry unavailable")
    elif action == "VERIFY":
        if "OK" not in (status("PROVISION"), status("RETRY")):
            raise ValueError("Service inactive")
    elif action == "CAPTURE" and status("VERIFY") != "OK":
        raise ValueError("Activation unverified")
    result = {"status": outcome, "ref": uuid.uuid4().hex}
    con.execute("INSERT INTO provider_results VALUES (?,?,?)", (key, payload, json.dumps(result)))
    return result


def invoke(con, sale, action):
    # The sale correlation stays stable across checkout generations and provider transports.
    op = Operation(
        reference=sale["correlation"],
        action=action,
        amount=sale["quote"]["due"],
        scenario=sale["draft"]["scenario"],
    )
    if endpoint := os.getenv("RELAY_MULESOFT_OPERATIONS_URL"):
        from .mulesoft_operations import invoke as invoke_mulesoft

        return invoke_mulesoft(endpoint, op)
    endpoint = os.getenv("RELAY_PROVIDER_URL")
    if not endpoint:
        return execute(con, op)
    response = httpx.post(
        endpoint.rstrip("/") + "/operations",
        json=op.model_dump(),
        headers={**carrier(), "Authorization": "Bearer " + os.environ["RELAY_PROVIDER_TOKEN"]},
        timeout=4,
        trust_env=False,
    )
    return parse_response(response, action)


def factory():
    token = os.environ["RELAY_PROVIDER_TOKEN"]
    if len(token) < 24:
        raise RuntimeError("Use a private provider token of at least 24 characters")
    path = os.getenv("RELAY_PROVIDER_DB") or database_path("provider.sqlite3")
    app = FastAPI(docs_url=None, openapi_url=None)
    with closing(sqlite3.connect(path, timeout=10)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute(
            "CREATE TABLE IF NOT EXISTS provider_results(ref TEXT PRIMARY KEY, request TEXT, response TEXT)"
        )

    def check_ready():
        with closing(sqlite3.connect(path, timeout=2)) as db:
            db.execute("SELECT ref, request, response FROM provider_results LIMIT 0")

    health.attach(app, check_ready, legacy=True)

    @app.post("/operations")
    def run(
        op: Operation,
        authorization: str = Header(default=""),
        traceparent: str = Header(default=""),
    ):
        if not secrets.compare_digest(authorization.encode(), ("Bearer " + token).encode()):
            raise HTTPException(403, "Provider authentication required")
        with (
            span(
                "provider." + op.action,
                parent={"traceparent": traceparent} if traceparent else None,
                correlation=op.reference,
            ),
            closing(sqlite3.connect(path, timeout=10)) as db,
            db,
        ):
            db.execute("BEGIN IMMEDIATE")
            try:
                return execute(db, op)
            except ValueError as exc:
                raise HTTPException(409, "Provider precondition failed") from exc

    return app

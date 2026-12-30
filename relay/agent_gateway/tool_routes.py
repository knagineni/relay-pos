"""Serve platform-specific, read-only tools backed by the existing private Commerce API."""

import os
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from itsdangerous import BadData

from relay.api import health
from relay.copilot.commerce_tools import CommerceTools
from relay.access.service_credentials import COPILOT_TOKEN_ENV, service_token

from .connector_keys import KEY_HEADER, Platform, verified_scope
from .tool_contracts import CartPreview, CartRequest, OrderInvestigation, OrderRequest, SalesContext

microsoft = APIRouter(prefix="/v1/microsoft")
salesforce = APIRouter(prefix="/v1/salesforce")
key_header = APIKeyHeader(name=KEY_HEADER, auto_error=False, scheme_name="RelayKey")


def commerce_for(platform):
    async def authorized_tools(request: Request, key: str | None = Depends(key_header)):
        if not key or len(key) > 2048:
            raise HTTPException(401, "A Relay connector key is required.")
        try:
            scope = verified_scope(request.app.state.scope_secret, platform, key)
        except (BadData, ValueError) as exc:
            raise HTTPException(401, "The Relay connector key is invalid or expired.") from exc
        return CommerceTools(request.app.state.commerce, scope)

    return authorized_tools


microsoft_tools = Depends(commerce_for(Platform.MICROSOFT))
salesforce_tools = Depends(commerce_for(Platform.SALESFORCE))


@microsoft.get("/sales-context", operation_id="GetRelaySalesContext")
async def sales_context(tools: CommerceTools = microsoft_tools) -> SalesContext:
    """Read the verified account's lines, plan allowances, stocked devices and regional offers."""
    account = await tools.account_summary()
    catalog = await tools.store_catalog()
    return SalesContext(
        account=tools.scope.account,
        locked=account["locked"],
        current_monthly_cents=account["bill"],
        lines=[{k: line[k] for k in ("id", "status", "plan", "device")} for line in account["lines"]],
        plans=[
            {"id": key, "name": plan["name"], "data_gb": plan["gb"], "service_cents": plan["price"]}
            for key, plan in catalog["plans"].items()
        ],
        devices=[
            {
                "sku": sku, "name": device["name"], "storage": device["storage"],
                "color": device["color"], "price_cents": device["price"],
                "in_stock": sku == "own" or (device["stock"] or 0) > 0,
            }
            for sku, device in catalog["devices"].items()
        ],
        offers=catalog["offers"],
    )


@microsoft.post("/cart-preview", operation_id="PreviewRelayCart")
async def cart_preview(body: CartRequest, tools: CommerceTools = microsoft_tools) -> CartPreview:
    """Price a candidate cart and check its data allowance and whole-account monthly budget."""
    catalog = await tools.store_catalog()
    result = await tools.preview_cart([item.model_dump() for item in body.items])
    if "error" in result:
        raise HTTPException(409, result["error"])
    quote = result["quote"]
    return CartPreview(
        account=tools.scope.account,
        currency="USD",
        monthly_cents=quote["monthly"],
        due_today_cents=quote["due"],
        after_financing_cents=quote["after"],
        meets_data_requirement=all(
            catalog["plans"][row["plan"]]["gb"] >= body.minimum_data_gb for row in quote["rows"]
        ),
        within_monthly_budget=quote["monthly"] <= body.maximum_monthly_cents,
        lines=[
            {"line": row["line"], "device": row["device"], "plan": row["plan"],
             "monthly_cents": row["monthly"]}
            for row in quote["rows"]
        ],
        draft_items=body.items,
    )


ORDER_GUIDANCE = {
    "AWAITING_APPROVAL": "Review the current quote and obtain customer consent in Relay.",
    "PROCESSING": "Monitor the existing order in Relay and check for progress before taking action.",
    "REVIEW": "Escalate for payment reconciliation in Relay Support before taking further action.",
    "PROVISION_PENDING": "Open Relay Support to review the existing order and its eSIM provisioning retry.",
    "ACTIVATION_PENDING": "Open Relay Support to review the activation-only retry for this order.",
    "COMPLETE": "Confirm service with the customer and use the existing receipt.",
}


@salesforce.post("/order-investigation", operation_id="InvestigateRelayOrder")
async def order_investigation(
    body: OrderRequest, tools: CommerceTools = salesforce_tools,
) -> OrderInvestigation:
    """Read order evidence and prepare a private Salesforce case note for staff review."""
    result = await tools.inspect_order(body.sale_id)
    if "error" in result:
        raise HTTPException(404, "No matching order on the verified account.")
    state = result["state"]
    guidance = ORDER_GUIDANCE.get(state, "Review the order timeline in Relay before advising the customer.")
    receipt = result["receipt"] or ""
    return OrderInvestigation(
        sale_id=body.sale_id,
        state=state,
        receipt=receipt,
        next_step=guidance,
        events=[{"kind": event["kind"], "unix_time": event["time"]} for event in result["events"][-20:]],
        case_note=f"Relay order {body.sale_id}. Status: {state}. Next step: {guidance}",
    )


def create_app(commerce_url, commerce_token, scope_secret, *, transport=None):
    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(
            base_url=commerce_url, headers={"Authorization": "Bearer " + commerce_token},
            timeout=4, trust_env=False, transport=transport,
        ) as client:
            app.state.commerce = client
            yield

    app = FastAPI(
        title="Relay Agent Gateway", version="1.0",
        docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan,
    )
    app.state.scope_secret = scope_secret

    @app.middleware("http")
    async def disable_caching(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(httpx.HTTPError)
    async def commerce_error(request, exc):
        if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 403:
            return JSONResponse({"detail": "Verify the account again and renew the connector key."}, 403)
        return JSONResponse({"detail": "Relay Commerce is temporarily unavailable."}, 503)

    async def check_ready():
        response = await app.state.commerce.get(health.READY, timeout=2)
        response.raise_for_status()

    health.attach(app, check_ready, legacy=True)
    app.include_router(microsoft)
    app.include_router(salesforce)
    return app


def factory():
    commerce_token = service_token(COPILOT_TOKEN_ENV)
    scope_secret = service_token("RELAY_AGENT_SCOPE_SECRET")
    if scope_secret == commerce_token:
        raise RuntimeError("Set a distinct RELAY_AGENT_SCOPE_SECRET.")
    return create_app(os.environ["RELAY_COMMERCE_URL"], commerce_token, scope_secret)

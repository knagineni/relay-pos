"""Assemble the API with a shared policy index and transaction store."""

import os
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from relay.pos.models import Invalid
from relay.pos.store import Store
from relay.security.access import Access

from . import assets, policies, sales


def create_app(index, store=None):
    api = FastAPI(title="Relay POS", version="1.0", redoc_url=None)
    api.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[
            "localhost",
            "127.0.0.1",
            "testserver",
            os.getenv("RELAY_HOST") or os.getenv("RENDER_EXTERNAL_HOSTNAME", "localhost"),
        ],
    )
    store = store or Store()
    access = Access(store)

    @api.middleware("http")
    async def guard(request: Request, call_next):
        actor = await access.authenticate(request)
        if not actor:
            return PlainTextResponse(
                "Staff login required", 401, headers={"WWW-Authenticate": "Basic"}
            )
        request.state.actor = actor
        if request.method == "POST":
            origin = request.headers.get("origin")
            if origin and urlsplit(origin).netloc != request.headers.get("host"):
                return PlainTextResponse("Origin rejected", 403)
            if not request.headers.get("content-type", "").startswith("application/json"):
                return PlainTextResponse("JSON required", 415)
        result = await call_next(request)
        result.headers["Cache-Control"] = "no-store"
        result.headers["X-Content-Type-Options"] = "nosniff"
        result.headers["X-Frame-Options"] = "SAMEORIGIN"
        return result

    @api.exception_handler(Invalid)
    async def invalid(request, err):
        return JSONResponse({"detail": str(err)}, status_code=409)

    sales.attach(api, index, store, access)
    policies.attach(api, index)
    assets.attach(api)
    return api

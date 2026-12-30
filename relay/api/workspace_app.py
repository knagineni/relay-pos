"""Assemble the API with a shared policy index and transaction store."""

import os
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from relay.copilot.contracts import TOOLS_PREFIX
from relay.contracts import RuleViolation
from relay.commerce.ledger import CommerceLedger
from relay.access.account_access import AccountAccess
from relay.access.service_credentials import copilot_tokens

from . import account_tool_routes, commerce_routes, health, policy_routes, workspace_assets
from .copilot_routes import Copilot


def create_app(index, store=None):
    api = FastAPI(title="Relay POS", version="1.0", redoc_url=None)
    public_host = (
        os.getenv("RELAY_HOST")
        or os.getenv("RENDER_EXTERNAL_HOSTNAME")
        or urlsplit(os.getenv("RELAY_PUBLIC_URL", "")).hostname
    )
    hosts = ["localhost", "127.0.0.1", "testserver"]
    hosts.extend(host for host in (public_host, os.getenv("RELAY_INTERNAL_HOST")) if host)
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    store = store or CommerceLedger()
    access = AccountAccess(store)
    health.attach(api, store.check_ready, index.check_ready)
    remote = None
    if url := os.getenv("RELAY_COPILOT_URL"):
        from relay.copilot.service_client import CopilotClient

        commerce_token, copilot_token = copilot_tokens()
        remote = CopilotClient(url, commerce_token)
        account_tool_routes.attach(api, index, store, access, copilot_token)

    @api.middleware("http")
    async def guard(request: Request, call_next):
        if request.method == "GET" and request.url.path in (health.LIVE, health.READY):
            return await call_next(request)
        if remote and request.url.path.startswith(TOOLS_PREFIX):
            # Private tool routes validate their service credential and account scope.
            return await call_next(request)
        if access.oidc and access.oidc.local and (
            not request.client
            or request.client.host != "127.0.0.1"
            or request.headers.get("host") != urlsplit(access.oidc.public_url).netloc
        ):
            return PlainTextResponse("Local sign-in requires loopback access", 403)
        if access.oidc and request.url.path.startswith("/auth/"):
            return await call_next(request)
        actor = await access.authenticate(request)
        if not actor:
            if access.oidc:
                if request.url.path == "/":
                    target = "/auth/signed-out" if request.session.get("relay_signed_out") else "/auth/login"
                    return RedirectResponse(target, status_code=303, headers={"Cache-Control": "no-store"})
                return PlainTextResponse(
                    "Sign in required", 401, headers={"X-Login-URL": "/auth/login"}
                )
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

    @api.exception_handler(RuleViolation)
    async def invalid(request, err):
        return JSONResponse({"detail": str(err)}, status_code=409)

    copilot = Copilot(index, store, access, remote)
    copilot.attach(api)
    commerce_routes.attach(api, index, store, access, copilot)
    policy_routes.attach(api, index)
    workspace_assets.attach(api)
    if access.oidc:
        access.oidc.attach(api)
        api.add_middleware(
            SessionMiddleware,
            secret_key=access.oidc.session_secret,
            session_cookie="relay_session",
            max_age=900,
            same_site="lax",
            https_only=not access.oidc.local,
        )
    return api

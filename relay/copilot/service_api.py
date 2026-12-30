"""Private Copilot API. The service has no Commerce database credentials."""

import os
from functools import partial

from fastapi import FastAPI, HTTPException, Request

from relay.api import health
from relay.api.client_disconnect import until_disconnect
from relay.copilot.ollama import MODEL, installed
from relay.copilot.workflow import assist
from relay.access.service_credentials import AccountScope, copilot_tokens, require_service

from .commerce_tools import remote_tools
from .contracts import GEMMA_PATH, RECENT_RUNS_PATH, RUN_LOOKUP_PATH, RUNS_PATH, RunLookup, RunRequest
from .run_history import CopilotRunHistory


def create_app(history, commerce_url, inbound_token, commerce_token, *, transport=None):
    api = FastAPI(title="Relay Copilot", docs_url=None, redoc_url=None, openapi_url=None)
    health.attach(api, history.check_ready, legacy=True)

    @api.get(GEMMA_PATH)
    def gemma(request: Request):
        require_service(request, inbound_token)
        return {"model": MODEL, "available": installed()}

    @api.post(RUNS_PATH)
    async def run(request: Request, body: RunRequest):
        require_service(request, inbound_token)
        if body.question.account != body.scope.account:
            raise HTTPException(403, "Wrong account.")
        open_tools = partial(
            remote_tools, commerce_url, commerce_token, body.scope, transport=transport,
        )
        work = assist(
            history.scoped(body.scope), None, body.question, actor=body.scope.actor, open_tools=open_tools,
        )
        return await until_disconnect(request, work)

    @api.post(RECENT_RUNS_PATH)
    def recent(request: Request, scope: AccountScope):
        require_service(request, inbound_token)
        return history.scoped(scope).recent()

    @api.post(RUN_LOOKUP_PATH)
    def lookup(request: Request, body: RunLookup):
        require_service(request, inbound_token)
        return history.scoped(body.scope).find_copilot_run(body.scope.account, body.run)

    return api


def factory():
    commerce_token, copilot_token = copilot_tokens()
    return create_app(
        CopilotRunHistory(os.getenv("RELAY_COPILOT_DB", ".relay/copilot.sqlite3")),
        os.environ["RELAY_COMMERCE_URL"], commerce_token, copilot_token,
    )

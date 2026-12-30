"""Only explicitly listed tools are registered, even as provider methods evolve."""

import asyncio
import os
from functools import wraps
from inspect import iscoroutinefunction
from threading import BoundedSemaphore

from mcp.server.fastmcp import FastMCP

from relay.policies.index import Index
from relay.commerce.ledger import CommerceLedger
from relay.commerce.account_queries import DOMAINS, AccountTools

PLANNING = ("check_stock", "find_eligible_offers")
DEFAULT = ("account_summary", "store_catalog", "search_policies", "preview_cart", "inspect_order")
COPILOT_TOOL_WORKERS = BoundedSemaphore(8)


def nonblocking_tool(fn):
    """Keep a blocked database or retrieval call off the graph event loop."""
    @wraps(fn)
    async def call(**kwargs):
        def invoke():
            if not COPILOT_TOOL_WORKERS.acquire(blocking=False):
                raise RuntimeError("Copilot tools are busy")
            try:
                return fn(**kwargs)
            finally:
                COPILOT_TOOL_WORKERS.release()

        return await asyncio.to_thread(invoke)

    return call


def server_for(store, index, account, domain=None, *, planner=False):
    return build_server(AccountTools(store, index, account), domain, planner=planner)


def build_server(tools, domain=None, *, planner=False):
    server = FastMCP("Relay " + (domain or "retail") + " tools")
    names = DOMAINS[domain] if domain else DEFAULT
    if planner:
        names = names + PLANNING
    for name in names:
        fn = getattr(tools, name)
        server.add_tool(nonblocking_tool(fn) if planner and not iscoroutinefunction(fn) else fn)
    return server


def main():
    server_for(
        CommerceLedger(),
        Index(os.getenv("RELAY_MODE", "preview")),
        os.getenv("RELAY_ACCOUNT", "AC-1001"),
        os.getenv("RELAY_MCP_DOMAIN"),
    ).run(transport="stdio")

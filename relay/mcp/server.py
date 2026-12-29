"""Only explicitly listed tools are registered, even as provider methods evolve."""

import os

from mcp.server.fastmcp import FastMCP

from relay.knowledge.index import Index
from relay.pos.store import Store
from relay.tools.domains import DOMAINS, DomainTools

PLANNING = ("check_stock", "find_eligible_offers")
DEFAULT = ("account_summary", "store_catalog", "search_policies", "preview_cart", "inspect_order")


def server_for(store, index, account, domain=None, *, planner=False):
    tools = DomainTools(store, index, account)
    server = FastMCP("Relay " + (domain or "retail") + " tools")
    names = DOMAINS[domain] if domain else DEFAULT
    if planner:
        names = names + PLANNING
    for name in names:
        server.add_tool(getattr(tools, name))
    return server


def main():
    server_for(
        Store(),
        Index(os.getenv("RELAY_MODE", "preview")),
        os.getenv("RELAY_ACCOUNT", "AC-1001"),
        os.getenv("RELAY_MCP_DOMAIN"),
    ).run(transport="stdio")

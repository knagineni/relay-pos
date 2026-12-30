"""MCP tools backed exclusively by Commerce's private read API."""

from contextlib import asynccontextmanager

import httpx

from relay.mcp.tool_session import connected_tools
from relay.mcp.tool_server import build_server

from .contracts import TOOLS_PREFIX


class CommerceTools:
    def __init__(self, client, scope):
        self.client = client
        self.scope = scope

    async def invoke(self, tool, **kwargs):
        response = await self.client.post(
            TOOLS_PREFIX + tool,
            json={"scope": self.scope.model_dump(), **kwargs},
        )
        response.raise_for_status()
        return response.json()

    async def account_summary(self) -> dict:
        """Read the verified customer's lines and bill."""
        return await self.invoke("account_summary")

    async def store_catalog(self) -> dict:
        """Read the store catalog and plans."""
        return await self.invoke("store_catalog")

    async def find_eligible_offers(self) -> dict:
        """Read regional offers."""
        return await self.invoke("find_eligible_offers")

    async def check_stock(self) -> dict:
        """Read available quantities."""
        return await self.invoke("check_stock")

    async def preview_cart(self, items: list[dict]) -> dict:
        """Price a cart without saving a quote."""
        return await self.invoke("preview_cart", items=items)

    async def search_policies(self, question: str) -> dict:
        """Retrieve policies for the selected account's region."""
        return await self.invoke("search_policies", question=question)

    async def inspect_order(self, sale_id: str) -> dict:
        """Read evidence for an order on the selected account."""
        return await self.invoke("inspect_order", sale_id=sale_id)


@asynccontextmanager
async def remote_tools(url, token, scope, trace, *, transport=None):
    async with httpx.AsyncClient(
        base_url=url, headers={"Authorization": "Bearer " + token},
        timeout=4, trust_env=False, transport=transport,
    ) as client:
        server = build_server(CommerceTools(client, scope), planner=True)
        async with connected_tools(server, trace) as call:
            yield call

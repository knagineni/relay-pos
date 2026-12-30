"""One in-process MCP session per copilot question."""

import json
from contextlib import asynccontextmanager

from mcp.shared.memory import create_connected_server_and_client_session

from relay.contracts import RuleViolation
from relay.telemetry import span

from .tool_server import server_for


@asynccontextmanager
async def tool_session(store, index, account, trace):
    async with connected_tools(server_for(store, index, account, planner=True), trace) as call:
        yield call


@asynccontextmanager
async def connected_tools(server, trace):
    async with create_connected_server_and_client_session(server) as session:
        available = {t.name for t in (await session.list_tools()).tools}

        async def call(name, **kwargs):
            if name not in available:
                raise RuleViolation("Tool unavailable.")
            with span("mcp." + name):
                result = await session.call_tool(name, kwargs)
            if result.isError:
                raise RuleViolation("Tool failed. Check account or search input.")
            trace("MCP", name)
            return (
                result.structuredContent
                if result.structuredContent is not None
                else json.loads(result.content[0].text)
            )

        yield call

"""Launch the MCP entry point as a subprocess and exercise its stdio protocol."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPWire(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        with tempfile.TemporaryDirectory() as d:
            server = Path(__file__).resolve().parents[1] / "tools_server.py"
            params = StdioServerParameters(
                command=sys.executable, args=[str(server)],
                env={"RELAY_MODE":"preview","RELAY_DB":os.path.join(d,"test.db")})
            async with stdio_client(params) as (read, write):
                async with ClientSession(read,write) as session:
                    await session.initialize()
                    names={x.name for x in (await session.list_tools()).tools}
                    self.assertEqual(names,{"account_summary","store_catalog","search_policies",
                                            "inspect_order","preview_cart"})
                    r=await session.call_tool("search_policies",{"question":"ACT-502"})
                    self.assertEqual(r.structuredContent["results"][0]["code"],"ACT-502")

"""MCP client hub: persistent stdio sessions to the three MCP servers, exposed as LangChain tools
via langchain-mcp-adapters. Every call has a timeout; failures raise MCPUnavailable so the
workflow can fall back in-process (and the SRE/RCA agents see the incident)."""
import asyncio
import json
import sys
from contextlib import AsyncExitStack

from src.config import ROOT, settings

SERVERS = {
    "clinical-terminology": "src.mcp_servers.clinical_terminology",
    "azure-cosmos-graph": "src.mcp_servers.azure_cosmos_graph",
    "telemetry-store": "src.mcp_servers.telemetry_store",
}


class MCPUnavailable(Exception):
    pass


class MCPHub:
    def __init__(self):
        self.stack: AsyncExitStack | None = None
        self.tools: dict[str, dict] = {}   # server -> {tool_name: langchain tool}
        self.up: dict[str, bool] = {}
        self.fault_delay_s = 0.0           # fault injection (SRE/RCA demo)

    async def start(self):
        from langchain_mcp_adapters.tools import load_mcp_tools
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        self.stack = AsyncExitStack()
        for name, module in SERVERS.items():
            try:
                params = StdioServerParameters(command=sys.executable, args=["-m", module],
                                               cwd=str(ROOT))
                read, write = await self.stack.enter_async_context(stdio_client(params))
                session = await self.stack.enter_async_context(ClientSession(read, write))
                await asyncio.wait_for(session.initialize(), 60)
                tools = await load_mcp_tools(session)
                self.tools[name] = {t.name: t for t in tools}
                self.up[name] = True
            except Exception as e:  # server failed to start -> in-process fallback
                self.up[name] = False
                print(f"[mcp] {name} unavailable: {e!r}", file=sys.stderr)

    async def stop(self):
        if self.stack:
            await self.stack.aclose()

    def langchain_tools(self) -> list:
        return [t for ts in self.tools.values() for t in ts.values()]

    async def call(self, server: str, tool: str, args: dict, timeout: float | None = None):
        if not self.up.get(server):
            raise MCPUnavailable(f"{server} down")
        try:
            if self.fault_delay_s:
                await asyncio.sleep(self.fault_delay_s)
            res = await asyncio.wait_for(self.tools[server][tool].ainvoke(args), timeout or settings.mcp_timeout_s)
        except asyncio.TimeoutError as e:
            raise MCPUnavailable(f"{server}.{tool} timeout") from e
        except Exception as e:
            raise MCPUnavailable(f"{server}.{tool} error: {e!r}") from e
        if isinstance(res, list):  # content blocks
            res = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in res)
        return json.loads(res) if isinstance(res, str) else res


hub = MCPHub()

"""MCP server: mcp-telemetry-store (incident & metric querying) - used by the RCA agent."""
import json

from mcp.server.fastmcp import FastMCP

from src.agents.observability import INCIDENTS, TRACES, read_jsonl

mcp = FastMCP("mcp-telemetry-store")


@mcp.tool()
def query_metrics(limit: int = 100) -> str:
    """Return recent query traces (latency, tokens, cache, faithfulness) as JSON."""
    return json.dumps(read_jsonl(TRACES, limit))


@mcp.tool()
def list_incidents(limit: int = 50) -> str:
    """Return recent SRE incidents (circuit-breaker, 429, throttling, MCP timeouts)."""
    return json.dumps(read_jsonl(INCIDENTS, limit))


if __name__ == "__main__":
    mcp.run()

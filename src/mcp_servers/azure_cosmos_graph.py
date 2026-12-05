"""MCP server: mcp-azure-cosmos-graph (Cypher/Gremlin-style subgraph traversal).
Serves the tenant-partitioned property graph (local snapshot; Cosmos DB adapter in src/graph/azure.py).
Every call requires tenant_id (partition key)."""
import json

import numpy as np
from mcp.server.fastmcp import FastMCP

from src.graph.retrieval import retrieve_subgraph

mcp = FastMCP("mcp-azure-cosmos-graph")


@mcp.tool()
def traverse_subgraph(tenant_id: str, query: str, seeds: list[str], max_hops: int, query_vector: list[float]) -> str:
    """1-3 hop typed-edge traversal from seed node IDs; returns pruned top-K triples and source chunks."""
    sub = retrieve_subgraph(tenant_id, query, np.asarray(query_vector, dtype="float32"), max_hops=max_hops,
                            seeds=seeds or None)
    hops = sub["max_hops"]
    sub["gremlin"] = f"g.V().has('hospital_tenant_id','{tenant_id}').hasId(within({json.dumps(sub['seeds'])})).repeat(both().simplePath()).times({hops}).path()"
    sub["cypher"] = f"MATCH p=(s)-[*1..{hops}]-(t) WHERE s.id IN {json.dumps(sub['seeds'])} AND s.tenant='{tenant_id}' RETURN p"
    return json.dumps(sub)


if __name__ == "__main__":
    mcp.run()

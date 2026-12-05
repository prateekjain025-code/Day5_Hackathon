"""MCP server: mcp-clinical-terminology (ICD-10 / RxNorm code lookup + canonical entity resolution)."""
import json

from mcp.server.fastmcp import FastMCP

from src.ingestion.normalizer import get_resolver

mcp = FastMCP("mcp-clinical-terminology")


@mcp.tool()
def lookup_code(term: str) -> str:
    """Look up a drug brand/generic name, ICD-10 or RxNorm code and return the canonical node."""
    r = get_resolver()
    nid = r.resolve(term)
    if not nid:
        return json.dumps({"found": False, "term": term})
    m = r.meta[nid]
    codes = [a for a in m["aliases"] if a.startswith(("rxnorm", "icd-10")) or (a[:1].isalpha() and a[1:3].isdigit())]
    return json.dumps({"found": True, "node_id": nid, "type": m["type"], "canonical_name": m["name"],
                       "aliases": m["aliases"], "codes": codes})


@mcp.tool()
def normalize_entities(text: str) -> str:
    """Find all canonical clinical entities mentioned in free text."""
    r = get_resolver()
    return json.dumps([{"node_id": n, "name": r.meta[n]["name"], "type": r.meta[n]["type"]} for n in r.find_all(text)])


if __name__ == "__main__":
    mcp.run()

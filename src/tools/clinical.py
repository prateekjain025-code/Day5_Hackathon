"""LangChain custom tools bound to the LangGraph reasoning node."""
import json
import re

from langchain_core.tools import tool

from src.config import settings
from src.tools.phi import redact

_CITE = re.compile(r"\[Source:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]")
_STOP = set("the a an of and or to in is are for with by on be as at it this that from under must not may".split())


@tool
def phi_redaction_scrubber(text: str) -> str:
    """Redact PHI (names, MRN, SSN, phone, email, DOB, address, Aadhaar, card numbers) per HIPAA/DISHA."""
    return redact(text)[0]


@tool
def multi_hop_subgraph_retriever(seed_entities: list[str], max_hops: int = 2, tenant_id: str = "") -> str:
    """Traverse 1-3 hops from canonical seed entities (names, brands or codes) in the tenant's clinical
    knowledge graph and return the pruned top-K triples + source chunks as JSON."""
    from src.graph.index import embed
    from src.graph.retrieval import retrieve_subgraph
    from src.ingestion.normalizer import get_resolver
    tenant = tenant_id or settings.hospital_tenant_id
    r = get_resolver()
    ids = [r.resolve(s) or s for s in seed_entities]
    q = " ".join(seed_entities)
    sub = retrieve_subgraph(tenant, q, embed([q])[0], max_hops=max_hops, seeds=ids)
    return json.dumps(sub)


def _terms(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9\-\.]+", s.lower()) if w not in _STOP and len(w) > 2}


def verify_citations(claim: str, subgraph_context: str) -> dict:
    """Deterministic grounding check: every claim needs >=1 citation; each citation must exist in the
    retrieved context; claim content terms must overlap the cited evidence."""
    cites = _CITE.findall(claim)
    body = _CITE.sub("", claim)
    if not cites:
        return {"supported": False, "reason": "no inline citation", "citations": 0, "valid_citations": 0, "overlap": 0.0}
    valid, evidence = 0, []
    ctx_blocks = re.split(r"\n(?=\[Source:)|\n\n", subgraph_context)
    for doc, node in cites:
        pat = f"[Source: {doc.strip()} | {node.strip()}]"
        hit = [b for b in ctx_blocks if b.startswith(pat)]
        if hit:
            valid += 1
            evidence.extend(hit)
    ev_terms = _terms(" ".join(evidence))
    ct = _terms(body)
    overlap = len(ct & ev_terms) / max(len(ct), 1)
    ok = valid == len(cites) and overlap >= 0.5
    return {"supported": ok, "citations": len(cites), "valid_citations": valid, "overlap": round(overlap, 2),
            "reason": "ok" if ok else ("invalid citation" if valid < len(cites) else "low evidence overlap")}


@tool
def citation_verifier(claim: str, subgraph_context: str) -> dict:
    """Verify a claim is supported by its inline [Source: Doc_ID | Node/Edge_ID] citations in the context."""
    return verify_citations(claim, subgraph_context)


TOOLS = [phi_redaction_scrubber, multi_hop_subgraph_retriever, citation_verifier]

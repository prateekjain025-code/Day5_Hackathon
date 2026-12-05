import operator
from typing import Annotated, Any, TypedDict


def merge_dict(a: dict, b: dict) -> dict:
    return {**(a or {}), **(b or {})}


class GraphRAGState(TypedDict, total=False):
    # input
    query: str
    tenant: str
    trace_id: str
    requested_hops: int
    gold_chunks: list          # eval only (context recall)
    t0: float
    # guard / SRE
    blocked: bool
    block_category: str
    circuit: str
    max_hops: int
    cache_hops: int
    retry: bool
    model: str
    sre_reasons: list
    degraded: bool
    # retrieval
    qvec: Any
    seeds: list
    seed_names: list
    lexical_ids: list
    subgraph: dict
    context_text: str
    cache_hit: bool
    cache_similarity: float
    # synthesis / verification
    answer: str
    mode: str
    faithfulness: float
    context_recall: float
    retries: int
    unsupported: list
    phi_redactions: list
    # telemetry
    timings: Annotated[dict, merge_dict]
    mcp_calls: Annotated[list, operator.add]
    mcp_timeouts: int
    token_stats: dict
    status: str
    total_ms: float
    trace: dict

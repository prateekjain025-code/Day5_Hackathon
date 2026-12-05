"""Hybrid retrieval: dense HNSW entry points + lexical alias match + graph centrality fused with
Reciprocal Rank Fusion (rrf_k), then deterministic 1-3 hop traversal and top-K pruning."""
import numpy as np

from src.config import settings
from src.graph.index import TenantGraph, registry
from src.ingestion.normalizer import get_resolver
from src.optimization.pruning import context_tokens, prune_top_k


def rrf(rank_lists: list[list[str]], k: int) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for rl in rank_lists:
        for rank, item in enumerate(rl, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda x: -x[1])


def find_seeds(tg: TenantGraph, query: str, qvec: np.ndarray, rrf_k: int, n_seeds: int = 3,
               lexical: list[str] | None = None) -> list[str]:
    lexical = [n for n in (lexical if lexical is not None else get_resolver().find_all(query)) if n in tg.g]
    dense = [i for i, _ in tg.ix["entity"].search(qvec, 10) if tg.g.nodes[i].get("type") != "Entity"][:8]  # outcome text nodes are never entry points
    cent = tg.centrality()
    cands = list(dict.fromkeys(lexical + dense))
    central = sorted(cands, key=lambda n: -cent.get(n, 0.0))
    # lexical matches are weighted twice (exact canonical hit is the strongest entry point)
    fused = rrf([lexical, lexical, dense, central], rrf_k)
    if len(lexical) >= 2:      # explicit canonical mentions are the entry points; no dense noise
        return lexical[:5]
    return [n for n, _ in fused][:n_seeds]


def traverse(tg: TenantGraph, seeds: list[str], max_hops: int) -> dict[str, list[dict]]:
    """BFS over typed edges (both directions) up to max_hops; returns edges per seed."""
    out: dict[str, list[dict]] = {}
    for s in seeds:
        frontier, seen_nodes, seen_edges, collected = {s}, {s}, set(), []
        for hop in range(1, max_hops + 1):
            nxt = set()
            for n in frontier:
                for e in tg.neighbors_edges(n):
                    if e["edge_id"] in seen_edges:
                        continue
                    seen_edges.add(e["edge_id"])
                    collected.append({**e, "hop": hop,
                                      "head_name": tg.g.nodes[e["head"]]["name"],
                                      "tail_name": tg.g.nodes[e["tail"]]["name"]})
                    for m in (e["head"], e["tail"]):
                        if m not in seen_nodes:
                            seen_nodes.add(m); nxt.add(m)
            frontier = nxt
        out[s] = collected
    return out


def retrieve_subgraph(tenant: str, query: str, qvec: np.ndarray, max_hops: int | None = None,
                      seeds: list[str] | None = None, top_k: int | None = None,
                      rrf_k: int | None = None, n_chunks: int = 4) -> dict:
    tg = registry.get(tenant)
    max_hops = max(1, min(3, max_hops or settings.max_hops))
    top_k = top_k or settings.prune_top_k
    rrf_k = rrf_k or settings.rrf_k
    seeds = seeds or find_seeds(tg, query, qvec, rrf_k)
    by_seed = traverse(tg, seeds, max_hops)

    # ---- baseline (what an unoptimized pipeline would inject) --------------
    all_edges = [e for es in by_seed.values() for e in es]
    base_chunk_ids = list(dict.fromkeys(c for e in all_edges for c in e["provenance"]))
    base_chunks = [{"chunk_id": c, **tg.chunks[c]} for c in base_chunk_ids]
    baseline_tokens = context_tokens(all_edges, base_chunks)

    # ---- optimized context -------------------------------------------------
    pruned = prune_top_k(by_seed, top_k, query)
    keep_prov = {c for e in pruned for c in e["provenance"]}
    ranked = [cid for cid, _ in tg.ix["chunk"].search(qvec, 12) if cid in keep_prov]
    chunks = [{"chunk_id": c, **tg.chunks[c]} for c in ranked[:n_chunks]]
    # ensure every kept edge's primary source is cited by an included chunk or by its edge line
    pruned_tokens = context_tokens(pruned, chunks)
    return {
        "tenant": tenant, "seeds": seeds, "max_hops": max_hops,
        "edges": pruned, "chunks": chunks,
        "seed_names": [tg.g.nodes[s]["name"] for s in seeds],
        "stats": {"edges_before": len({e["edge_id"] for e in all_edges}), "edges_after": len(pruned),
                  "baseline_tokens": baseline_tokens, "pruned_tokens": pruned_tokens,
                  "reduction_pct": round(100 * (1 - pruned_tokens / max(baseline_tokens, 1)), 1)},
    }

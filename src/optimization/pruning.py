"""Token optimization #1: subgraph pruning & top-K edge filtering (prune low-weight edges and
duplicate triples before LLM context injection)."""
from src.ingestion.normalizer import count_tokens


def edge_line(e: dict) -> str:
    doc = e["doc_ids"][0] if e.get("doc_ids") else "unknown"
    return (f"[Source: {doc} | {e['edge_id']}] {e['head_name']} --{e['relation']}--> {e['tail_name']} "
            f"(weight={e['weight']}, hop={e['hop']})")


def chunk_block(c: dict) -> str:
    return f"[Source: {c['doc_id']} | {c['chunk_id']}]\n{c['text']}"


def render_context(edges: list[dict], chunks: list[dict]) -> str:
    return ("## Graph triples\n" + "\n".join(edge_line(e) for e in edges)
            + "\n\n## Source chunks\n" + "\n\n".join(chunk_block(c) for c in chunks))


def dedupe(edges: list[dict]) -> list[dict]:
    """Drop duplicate triples, including mirrored symmetric edges (A-INTERACTS-B == B-INTERACTS-A)."""
    seen, out = set(), []
    for e in edges:
        key = (frozenset((e["head"], e["tail"])) if e["relation"] == "INTERACTS_WITH" else (e["head"], e["tail"]), e["relation"])
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out


HOP_DECAY = 0.6


_STOP = set("the a an of and or to in is are for with by on be as at it this that from what which why does do how who".split())


def query_terms(text: str) -> set[str]:
    import re
    return {w for w in re.findall(r"[a-z0-9\-]+", text.lower()) if w not in _STOP and len(w) > 2}


def edge_score(e: dict, seed_set: set[str], qterms: set[str] | None = None) -> float:
    """Path-decayed edge weight: salience * 0.6^(hop-1), boosted when the edge touches a query seed or its
    endpoint names overlap the question terms."""
    s = e["weight"] * (HOP_DECAY ** (e["hop"] - 1)) * (1.5 if ({e["head"], e["tail"]} & seed_set) else 1.0)
    if qterms:
        s *= 1 + 0.4 * min(2, len(qterms & query_terms(f"{e['head_name']} {e['relation'].replace('_', ' ')} {e['tail_name']}")))
    return s


def prune_top_k(edges_by_seed: dict[str, list[dict]], top_k: int, query: str = "") -> list[dict]:
    """Keep the top_k highest-scoring triples per seed entity, then dedupe across seeds."""
    seed_set, qt = set(edges_by_seed), query_terms(query)
    kept: list[dict] = []
    for seed, es in edges_by_seed.items():
        es = sorted(dedupe(es), key=lambda e: (-edge_score(e, seed_set, qt), e["hop"], e["edge_id"]))
        kept.extend(es[:top_k])
    return dedupe(sorted(kept, key=lambda e: (e["hop"], -e["weight"], e["edge_id"])))


def context_tokens(edges: list[dict], chunks: list[dict]) -> int:
    return count_tokens(render_context(edges, chunks))

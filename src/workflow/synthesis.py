"""Answer synthesis. Claude path (temp 0.0, CO-STAR system prompt, bound tools) or a deterministic
extractive path that composes cited statements and multi-hop chains straight from verified triples."""
import itertools

import networkx as nx

from src.ingestion.ontology import RELATION_PHRASES

REL_TEXT = {v: k for k, v in reversed(list(RELATION_PHRASES.items()))}
REL_TEXT["INHIBITS"] = "inhibits"
DISCLAIMER = ("Compliance note: this is an evidence-grounded policy and drug-safety summary for governance review; "
              "it is not a diagnosis or a prescription.")
NO_EVIDENCE = "Insufficient verified evidence in the knowledge graph."


def cite(e: dict) -> str:
    doc = e["doc_ids"][0] if e.get("doc_ids") else "unknown"
    return f"[Source: {doc} | {e['edge_id']}]"


def statement(e: dict) -> str:
    return f"{e['head_name']} {REL_TEXT.get(e['relation'], e['relation'].lower())} {e['tail_name']} {cite(e)}"


def chains(edges: list[dict], seeds: list[str], max_hops: int = 3, per_pair: int = 2) -> list[tuple[str, list[dict]]]:
    """Typed paths (<= max_hops) between seed pairs inside the pruned subgraph: the multi-hop reasoning chains.
    Returns [(start_node, [edges...])] with direction preserved on each edge."""
    g = nx.Graph()
    for e in edges:
        if not g.has_edge(e["head"], e["tail"]) or e["weight"] > g[e["head"]][e["tail"]]["e"]["weight"]:
            g.add_edge(e["head"], e["tail"], e=e)
    out = []
    for a, b in itertools.combinations([s for s in seeds if s in g], 2):
        paths = sorted(nx.all_simple_paths(g, a, b, cutoff=max_hops),
                       key=lambda p: (len(p) > 2, -sum(g[u][v]["e"]["weight"] for u, v in zip(p, p[1:])) / (len(p) - 1), len(p)))
        # prefer the mechanistic (>=2 hop) path over the direct edge so reasoning chains add information
        paths = sorted(paths[:6], key=lambda p: (-(len(p) > 2 and len(p) <= 3), len(p)))
        for p in paths[:per_pair]:
            out.append((a, [g[u][v]["e"] for u, v in zip(p, p[1:])]))
    return out


from src.optimization.pruning import query_terms as _terms  # noqa: E402


def edges_name(edges: list[dict], node: str) -> str:
    for e in edges:
        if e["head"] == node:
            return e["head_name"]
        if e["tail"] == node:
            return e["tail_name"]
    return node


def extractive_answer(query: str, sub: dict, max_lines: int = 14) -> str:
    edges, seeds = sub.get("edges", []), sub.get("seeds", [])
    if not edges:
        return NO_EVIDENCE
    ch = chains(edges, seeds)
    in_chain = {e["edge_id"] for _, c in ch for e in c}
    seed_set = set(seeds)
    qterms = _terms(query)

    def overlap(e):  # lexical relevance of the statement to the question
        return len(qterms & _terms(f"{e['head_name']} {REL_TEXT.get(e['relation'], '')} {e['tail_name']}"))

    ranked = sorted(edges, key=lambda e: (e["edge_id"] not in in_chain, -overlap(e), not ({e["head"], e["tail"]} & seed_set),
                                          e["hop"], -e["weight"]))
    relevant = [e for e in ranked if e["edge_id"] in in_chain or ({e["head"], e["tail"]} & seed_set) or overlap(e) >= 2]
    lines = [f"{i}. {statement(e)}" for i, e in enumerate((relevant or ranked)[:max_lines], 1)]
    out = [f"Evidence-grounded findings (seed entities: {', '.join(sub.get('seed_names', []))}; "
           f"traversal radius: {sub.get('max_hops')} hop(s)):"] + lines
    if ch:
        out.append("Multi-hop chains:")
        for start, c in ch[:5]:
            cur, parts = start, [edges_name(edges, start)]
            for e in c:
                rel = REL_TEXT.get(e["relation"], e["relation"].lower())
                if e["head"] == cur:
                    parts.append(f"-[{rel}]-> {e['tail_name']} {cite(e)}"); cur = e["tail"]
                else:
                    parts.append(f"<-[{rel}]- {e['head_name']} {cite(e)}"); cur = e["head"]
            out.append("- " + " ".join(parts))
    out.append(DISCLAIMER)
    return "\n".join(out)


async def llm_answer(llm, system: str, query: str, context: str, tools: list) -> str:
    """Claude synthesis with bound custom tools (bounded tool loop)."""
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
    bound = llm.bind_tools(tools)
    by_name = {t.name: t for t in tools}
    msgs = [SystemMessage(system), HumanMessage(f"Question: {query}\n\nVerified context:\n{context}")]
    for _ in range(3):
        resp = await bound.ainvoke(msgs)
        msgs.append(resp)
        if not getattr(resp, "tool_calls", None):
            c = resp.content
            return c if isinstance(c, str) else "".join(b.get("text", "") for b in c if isinstance(b, dict))
        for tc in resp.tool_calls:
            res = await by_name[tc["name"]].ainvoke(tc["args"])
            msgs.append(ToolMessage(content=str(res), tool_call_id=tc["id"]))
    return NO_EVIDENCE

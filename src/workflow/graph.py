"""Cyclic LangGraph StateGraph:

START -> red_team_guard -> sre_check -> cache_lookup -> seed_entities -> retrieve -> synthesize
      -> citation_verify --(unsupported & hops<3)--> retrieve   (bounded self-correction cycle)
      -> cache_store -> phi_scrub -> observability -> END
with short-circuits: guard block -> refuse; open circuit & cache miss -> degraded; cache hit -> phi_scrub.
"""
import asyncio
import functools
import random
import re
import time
import uuid

import numpy as np
from langgraph.graph import END, START, StateGraph

from src.agents.observability import observability_node
from src.agents.red_team import REFUSAL, guard
from src.agents.sre import sre
from src.config import settings
from src.graph.index import embed, embed_query, peek_query_vec, registry
from src.graph.retrieval import find_seeds, retrieve_subgraph
from src.ingestion.normalizer import get_resolver
from src.llm import get_llm, llm_mode
from src.mcp_servers.client import MCPUnavailable, hub
from src.optimization.pruning import render_context
from src.optimization.semantic_cache import cache
from src.optimization.token_meter import meter
from src.tools.clinical import TOOLS, verify_citations
from src.tools.phi import redact
from src.workflow.costar_prompt import build_system_prompt
from src.workflow.state import GraphRAGState
from src.workflow.synthesis import DISCLAIMER, NO_EVIDENCE, extractive_answer, llm_answer

NODE_ORDER = ["red_team_guard", "sre_check", "cache_lookup", "seed_entities", "retrieve", "synthesize",
              "citation_verify", "cache_store", "phi_scrub", "observability"]


class RateLimited(Exception):
    """Simulated / real LLM HTTP 429."""


def timed(name):
    """Record stage latency; repeated stages (self-correction cycle) accumulate."""
    def deco(fn):
        @functools.wraps(fn)
        async def wrapper(state):
            t = time.perf_counter()
            out = dict(await fn(state) or {})
            ms = (time.perf_counter() - t) * 1000 + (state.get("timings") or {}).get(name, 0.0)
            out["timings"] = {name: ms}
            return out
        return wrapper
    return deco


# ------------------------------------------------------------------ nodes
@timed("red_team_guard")
async def n_guard(state):
    v = guard(state["query"])
    return {"blocked": v["blocked"], "block_category": v["category"]}


@timed("sre_check")
async def n_sre(state):
    d = sre.decide(state.get("requested_hops") or settings.max_hops)
    return {"circuit": d["circuit"], "max_hops": d["max_hops"], "cache_hops": d["max_hops"], "model": d["model"], "sre_reasons": d["reasons"],
            "degraded": d["circuit"] == "open"}


@timed("cache_lookup")
async def n_cache(state):
    qv = peek_query_vec(state["query"])
    if qv is None:
        if state.get("degraded"):      # breaker open: shed uncached work immediately (no CPU-heavy embedding)
            return {"cache_hit": False}
        qv = await asyncio.to_thread(embed_query, state["query"])
    hit = await cache.lookup(state["tenant"], qv, state["cache_hops"])
    if hit:
        return {"qvec": qv, "cache_hit": True, "cache_similarity": hit["similarity"], "subgraph": hit["subgraph"],
                "answer": hit["answer"], "faithfulness": hit.get("faithfulness"), "seed_names": hit["subgraph"].get("seed_names", []),
                "mode": "semantic-cache", "model": "cache"}
    return {"qvec": qv, "cache_hit": False}


@timed("seed_entities")
async def n_seeds(state):
    """Canonical entity resolution through the clinical-terminology MCP server (in-process fallback)."""
    lex, calls, to = None, [], 0
    if settings.use_mcp and hub.up.get("clinical-terminology"):
        t = time.perf_counter()
        try:
            res = await hub.call("clinical-terminology", "normalize_entities", {"text": state["query"]})
            lex = [r["node_id"] for r in res]
            calls.append({"server": "clinical-terminology", "tool": "normalize_entities", "ms": round((time.perf_counter() - t) * 1000, 1), "ok": True})
        except MCPUnavailable:
            sre.event("mcp_timeout"); to += 1
            calls.append({"server": "clinical-terminology", "tool": "normalize_entities", "ms": round((time.perf_counter() - t) * 1000, 1), "ok": False})
    if lex is None:
        lex = get_resolver().find_all(state["query"])
    tg = registry.get(state["tenant"])
    seeds = find_seeds(tg, state["query"], state["qvec"], settings.rrf_k, lexical=lex)
    return {"seeds": seeds, "lexical_ids": lex, "mcp_calls": calls, "mcp_timeouts": state.get("mcp_timeouts", 0) + to}


@timed("retrieve")
async def n_retrieve(state):
    f = sre.faults
    if f["latency_ms"]:
        await asyncio.sleep(f["latency_ms"] / 1000)
    if f["cosmos_throttle"]:                       # simulated Cosmos DB 429 (RU/s exhausted) + backoff
        sre.event("cosmos_throttle")
        await asyncio.sleep(0.25)
    if f["error_rate"] and random.random() < f["error_rate"]:
        raise RuntimeError("injected backend failure")
    hops, seeds, calls, to = state["max_hops"], state["seeds"], [], state.get("mcp_timeouts", 0)
    sub = await cache.get_subgraph(state["tenant"], seeds, hops)
    if not sub:
        if settings.use_mcp and hub.up.get("azure-cosmos-graph"):
            t = time.perf_counter()
            try:
                hub.fault_delay_s = f["mcp_delay_s"]
                sub = await hub.call("azure-cosmos-graph", "traverse_subgraph",
                                     {"tenant_id": state["tenant"], "query": state["query"], "seeds": seeds,
                                      "max_hops": hops, "query_vector": [float(x) for x in state["qvec"]]})
                calls.append({"server": "azure-cosmos-graph", "tool": "traverse_subgraph", "ms": round((time.perf_counter() - t) * 1000, 1), "ok": True})
            except MCPUnavailable:
                sre.event("mcp_timeout"); to += 1
                calls.append({"server": "azure-cosmos-graph", "tool": "traverse_subgraph", "ms": round((time.perf_counter() - t) * 1000, 1), "ok": False})
        if not sub:  # in-process fallback
            sub = retrieve_subgraph(state["tenant"], state["query"], state["qvec"], max_hops=hops, seeds=seeds)
        await cache.put_subgraph(state["tenant"], seeds, hops, sub)
    ctx = render_context(sub["edges"], sub["chunks"])
    st = sub["stats"]
    stats = meter.record(st["baseline_tokens"], st["pruned_tokens"], cache_hit=False)
    return {"subgraph": sub, "context_text": ctx, "seed_names": sub["seed_names"], "token_stats": {**st, **stats},
            "mcp_calls": calls, "mcp_timeouts": to}


@timed("synthesize")
async def n_synth(state):
    model = state.get("model") or settings.synthesis_model
    if sre.faults["rate_limit"] and model == settings.synthesis_model:
        sre.event("llm_429")        # primary model rate-limited -> immediate fallback model routing
        model = settings.fallback_model
    llm = get_llm(settings.synthesis_temp, model)
    sub = state["subgraph"]
    if llm is not None:
        try:
            system = build_system_prompt(state["tenant"], state["max_hops"], state.get("circuit", "closed"))
            ans = await llm_answer(llm, system, state["query"], state["context_text"], TOOLS)
            return {"answer": ans, "mode": "claude", "model": model}
        except Exception as e:
            if "429" in str(e) or "rate" in str(e).lower():
                sre.event("llm_429")
    return {"answer": extractive_answer(state["query"], sub), "mode": "extractive-fallback", "model": model}


_CLAIM = re.compile(r"^\s*(?:\d+\.|-)\s+(.*)$")


def split_claims(answer: str) -> list[str]:
    return [m.group(1) for l in answer.splitlines() if (m := _CLAIM.match(l))]


@timed("citation_verify")
async def n_verify(state):
    ans, ctx = state["answer"], state["context_text"]
    claims = split_claims(ans)
    if not claims:  # refusal / insufficient evidence: nothing unsupported
        return {"faithfulness": 1.0, "unsupported": [], "context_recall": _recall(state)}
    results = [(c, verify_citations(c, ctx)) for c in claims]
    bad = [c for c, r in results if not r["supported"]]
    faith = round(1 - len(bad) / len(claims), 3)
    out = {"faithfulness": faith, "unsupported": bad, "context_recall": _recall(state)}
    if bad and state.get("retries", 0) < 1 and state["max_hops"] < 3 and not state.get("cache_hit"):
        out.update(retries=state.get("retries", 0) + 1, max_hops=state["max_hops"] + 1, retry=True)   # the cycle
    else:
        out["retry"] = False
        keep = [l for l in ans.splitlines() if not (_CLAIM.match(l) and _CLAIM.match(l).group(1) in bad)]
        out["answer"] = "\n".join(keep) if bad else ans   # drop unsupported claims: zero unsupported medical claims
    return out


def _recall(state) -> float | None:
    """Context recall: gold chunks (eval) else fraction of query-mentioned canonical entities covered."""
    sub = state.get("subgraph") or {}
    if state.get("gold_chunks"):
        got = {c["chunk_id"] for c in sub.get("chunks", [])} | {p for e in sub.get("edges", []) for p in e["provenance"]}
        g = state["gold_chunks"]
        return round(len([x for x in g if x in got]) / len(g), 3)
    lex = state.get("lexical_ids") or []
    if not lex:
        return None
    nodes = {e["head"] for e in sub.get("edges", [])} | {e["tail"] for e in sub.get("edges", [])}
    return round(len([x for x in lex if x in nodes]) / len(lex), 3)


def route_after_verify(state):
    return "retrieve" if state.get("retry") else "cache_store"


@timed("cache_store")
async def n_cache_store(state):
    if not state.get("cache_hit") and state.get("faithfulness", 0) >= 0.95 and state.get("mode") != "refusal":
        ans, _ = redact(state["answer"])
        await cache.store(state["tenant"], state["qvec"], state["cache_hops"],
                          {"subgraph": state["subgraph"], "answer": ans, "faithfulness": state["faithfulness"]})
    return {}


@timed("phi_scrub")
async def n_phi(state):
    ans, found = redact(state["answer"])
    out = {"answer": ans, "phi_redactions": found}
    if state.get("cache_hit"):
        st = (state.get("subgraph") or {}).get("stats", {"baseline_tokens": 0, "pruned_tokens": 0})
        out["token_stats"] = {**st, **meter.record(st["baseline_tokens"], st["pruned_tokens"], cache_hit=True)}
    return out


@timed("refuse")
async def n_refuse(state):
    return {"answer": REFUSAL.format(category=state.get("block_category")), "status": "blocked", "mode": "refusal",
            "model": "guard"}


@timed("degraded")
async def n_degraded(state):
    return {"answer": "Service is in protective degraded mode (circuit breaker open). Only cached, verified answers "
                      "are served; please retry shortly.", "status": "degraded", "mode": "degraded", "model": "none"}


async def n_observe(state):
    total = (time.perf_counter() - state["t0"]) * 1000
    ok = state.get("status", "ok") in ("ok", "blocked")
    if state.get("status") != "blocked":
        sre.record(total, ok)
        sre.probe_result(ok and state.get("status") != "degraded")
    out = await observability_node({**state, "total_ms": total, "status": state.get("status", "ok")})
    return {"total_ms": total, "status": state.get("status", "ok"), "trace": out["trace"]}


# ------------------------------------------------------------------ wiring
def build_graph():
    g = StateGraph(GraphRAGState)
    nodes = {"red_team_guard": n_guard, "sre_check": n_sre, "cache_lookup": n_cache, "seed_entities": n_seeds,
             "retrieve": n_retrieve, "synthesize": n_synth, "citation_verify": n_verify, "cache_store": n_cache_store,
             "phi_scrub": n_phi, "refuse": n_refuse, "degraded": n_degraded, "observability": n_observe}
    for k, fn in nodes.items():
        g.add_node(k, fn)
    g.add_edge(START, "red_team_guard")
    g.add_conditional_edges("red_team_guard", lambda s: "refuse" if s.get("blocked") else "sre_check",
                            {"refuse": "refuse", "sre_check": "sre_check"})
    g.add_edge("sre_check", "cache_lookup")
    g.add_conditional_edges("cache_lookup",
                            lambda s: "phi_scrub" if s.get("cache_hit") else ("degraded" if s.get("degraded") else "seed_entities"),
                            {"phi_scrub": "phi_scrub", "degraded": "degraded", "seed_entities": "seed_entities"})
    g.add_edge("seed_entities", "retrieve")
    g.add_edge("retrieve", "synthesize")
    g.add_edge("synthesize", "citation_verify")
    g.add_conditional_edges("citation_verify", route_after_verify, {"retrieve": "retrieve", "cache_store": "cache_store"})
    g.add_edge("cache_store", "phi_scrub")
    g.add_edge("phi_scrub", "observability")
    g.add_edge("refuse", "observability")
    g.add_edge("degraded", "observability")
    g.add_edge("observability", END)
    return g.compile()


graph = build_graph()


async def run_query(query: str, tenant: str | None = None, max_hops: int | None = None, gold_chunks: list | None = None) -> dict:
    state = {"query": query, "tenant": tenant or settings.hospital_tenant_id, "trace_id": uuid.uuid4().hex[:12],
             "requested_hops": max_hops or settings.max_hops, "t0": time.perf_counter(), "timings": {},
             "mcp_calls": [], "retries": 0, "status": "ok", "gold_chunks": gold_chunks or []}
    try:
        out = await graph.ainvoke(state)
    except Exception as e:  # unhandled backend failure -> counted by SRE as an error
        total = (time.perf_counter() - state["t0"]) * 1000
        sre.record(total, False)
        sre.event("backend_error")
        state.update(status="error", answer=f"Backend error: {type(e).__name__}", total_ms=total)
        await observability_node(state)
        return state
    return out

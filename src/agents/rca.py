"""Agent 3 - RCA: event-driven diagnostic LangGraph subgraph triggered by SRE alerts.
collect -> correlate -> draft -> write. Output: markdown RCA report with remediation steps."""
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

import numpy as np
from langgraph.graph import END, START, StateGraph

from src.agents.observability import INCIDENTS, TRACES, read_jsonl, recent_traces
from src.config import ROOT, settings

REPORT = ROOT / "docs" / "RCA_report.md"
ARCHIVE = ROOT / "docs" / "rca"


class RCAState(TypedDict, total=False):
    alert: dict
    traces: list
    incidents: list
    findings: dict
    markdown: str
    path: str


async def collect(s: RCAState) -> dict:
    traces = recent_traces(1000) or read_jsonl(TRACES, 1000)
    cutoff = time.time() - 600          # correlate only the last 10 minutes of telemetry
    # Prefer MCP telemetry store when available (the RCA agent's external data connector)
    try:
        from src.mcp_servers.client import hub
        if hub.up.get("telemetry-store"):
            traces = await hub.call("telemetry-store", "query_metrics", {"limit": 1000}, timeout=3) or traces
            incidents = await hub.call("telemetry-store", "list_incidents", {"limit": 100}, timeout=3)
            return {"traces": [t for t in traces if t.get("ts", 0) >= cutoff],
                    "incidents": [i for i in incidents if i.get("ts", 0) >= cutoff]}
    except Exception:
        pass
    return {"traces": [t for t in traces if t.get("ts", 0) >= cutoff],
            "incidents": [i for i in read_jsonl(INCIDENTS, 100) if i.get("ts", 0) >= cutoff]}


async def correlate(s: RCAState) -> dict:
    tr = [t for t in s["traces"] if not t.get("blocked")]
    f: dict = {"n": len(tr)}
    if not tr:
        return {"findings": f}
    stages: dict[str, list[float]] = {}
    for t in tr:
        for k, v in (t.get("stage_latency_ms") or {}).items():
            stages.setdefault(k, []).append(v)
    f["stage_mean_ms"] = {k: round(float(np.mean(v)), 1) for k, v in stages.items()}
    f["dominant_stage"] = max(f["stage_mean_ms"], key=f["stage_mean_ms"].get) if stages else None
    cold = [t for t in tr if not t.get("cache_hit")]
    slow = sorted(tr, key=lambda t: -t["total_ms"])[: max(3, len(tr) // 10)]   # slowest decile = where the pain is
    sm: dict[str, list[float]] = {}
    for t in slow:
        for k, v in (t.get("stage_latency_ms") or {}).items():
            sm.setdefault(k, []).append(v)
    f["slow_stage_mean_ms"] = {k: round(float(np.mean(v)), 1) for k, v in sm.items()}
    f["slow_dominant_stage"] = max(f["slow_stage_mean_ms"], key=f["slow_stage_mean_ms"].get) if sm else None
    f["cold_requests"] = len(cold)
    f["alert_text"] = f"{s['alert'].get('type', '')} {s['alert'].get('detail', '')}".lower()
    tot = [t["total_ms"] for t in tr]
    f["p50_ms"], f["p95_ms"] = round(float(np.percentile(tot, 50)), 1), round(float(np.percentile(tot, 95)), 1)
    f["error_count"] = sum(1 for t in tr if t.get("status") != "ok")
    f["mcp_timeouts"] = sum(t.get("mcp_timeouts", 0) for t in tr)
    f["hop_dist"] = dict(Counter(t.get("max_hops") for t in tr))
    f["cache_hit_ratio"] = round(sum(1 for t in tr if t.get("cache_hit")) / len(tr), 3)
    fa = [t["faithfulness"] for t in tr if t.get("faithfulness") is not None]
    f["mean_faithfulness"] = round(float(np.mean(fa)), 3) if fa else None
    f["low_faith"] = sum(1 for x in fa if x < 0.95)
    f["models"] = dict(Counter(t.get("model") for t in tr))
    inc = Counter(i.get("type") for i in s["incidents"])
    f["incident_counts"] = dict(inc)
    # ---- ranked hypotheses -------------------------------------------------
    hyp = []
    at = f["alert_text"]
    if "429" in at and "llm" in at:
        hyp.append((0.85, "LLM provider rate limiting (HTTP 429) forced fallback-model routing",
                    "Request higher quota for the primary model, add client-side token-bucket throttling, raise semantic-cache hit ratio."))
    if "cosmos" in at:
        hyp.append((0.8, "Cosmos DB RU/s throttling (HTTP 429) during graph reads",
                    "Raise autoscale max RU/s, check hospital_tenant_id partition-key skew, cache 2-hop subgraphs in Redis."))
    if "inflight" in at:
        hyp.append((0.7, "Concurrency exceeded per-replica capacity (CPU-bound embedding + traversal)",
                    "Lower the Container Apps HTTP-concurrency scale rule, raise max replicas, keep SRE hop throttling enabled."))
    if f["error_count"] and "circuit_open" in at and "error_rate=0.00" not in at:
        hyp.append((0.8, f"Elevated backend error rate ({f['error_count']} failed of {f['n']} analysed requests) tripped the circuit breaker",
                    "Check dependency health (Cosmos DB, MCP servers, LLM API) and application logs for the failing stage; the breaker half-opens "
                    "automatically after the cooldown and closes on a successful probe."))
    if "> 80% of" in at:
        hyp.append((0.7, "P95 latency budget breach", "Inspect slow-decile stage breakdown below; scale out or throttle hops."))
    if f["slow_dominant_stage"] in ("retrieve", "cache_lookup", "seed_entities") and f["slow_stage_mean_ms"].get(f["slow_dominant_stage"], 0) > 500:
        hyp.append((0.75, f"Slowest requests are dominated by the '{f['slow_dominant_stage']}' stage "
                          f"({f['slow_stage_mean_ms'][f['slow_dominant_stage']]} ms mean in the slowest decile)",
                    "Cap max_hops at 1-2, keep top-K pruning at 15, pre-warm the subgraph cache, check graph store latency / MCP connector health."))
    if (inc.get("llm_429") or f["models"].get(settings.fallback_model)) and not ("429" in at and "llm" in at):
        hyp.append((0.85, "LLM provider rate limiting (HTTP 429) on the primary model",
                    "Request fallback-model quota, add token-bucket client-side throttling, cache more aggressively."))
    if inc.get("cosmos_throttle") and "cosmos" not in at:
        hyp.append((0.8, "Cosmos DB RU/s throttling (HTTP 429) during graph reads",
                    "Raise autoscale max RU/s, confirm hospital_tenant_id partition key distribution, cache 2-hop subgraphs in Redis."))
    if f["mcp_timeouts"] or inc.get("mcp_timeout"):
        hyp.append((0.75, "MCP tool timeouts (graph traversal connector)",
                    "Scale the MCP server, lower mcp_timeout_s with retry/backoff, keep the in-process fallback enabled."))
    if f["dominant_stage"] == "retrieve" and f["stage_mean_ms"].get("retrieve", 0) > 500 and f["slow_dominant_stage"] != "retrieve":
        hyp.append((0.7, "Graph traversal dominates latency (retrieve stage)",
                    "Cap max_hops at 1-2, keep top-K pruning at 15, pre-warm subgraph cache for frequent seeds."))
    if f["dominant_stage"] == "synthesize":
        hyp.append((0.6, "LLM synthesis dominates latency",
                    "Reduce context via pruning, route to the smaller fallback model, raise semantic-cache hit ratio."))
    if f["low_faith"]:
        hyp.append((0.55, "Faithfulness regressions (unsupported claims / missing citations)",
                    "Inspect retrieval seeds for the affected traces, increase max_hops by 1 for those intents, tighten citation verifier."))
    if inc.get("circuit_open"):
        hyp.append((0.65, "Sustained overload tripped the circuit breaker (error rate / P95 over budget)",
                    "Scale out Azure Container Apps replicas (KEDA http rule), verify autoscale max, review the load profile."))
    if not hyp:
        hyp.append((0.3, "No dominant fault detected in the telemetry window", "Continue monitoring; widen the window."))
    f["hypotheses"] = sorted(hyp, key=lambda h: -h[0])
    return {"findings": f}


async def draft(s: RCAState) -> dict:
    f, a = s["findings"], s["alert"]
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    md = [f"# Root Cause Analysis Report", "",
          f"- **Generated:** {ts}", f"- **Trigger (SRE alert):** `{a.get('type')}` - {a.get('detail')}",
          f"- **Traces analysed:** {f.get('n', 0)}", "", "## 1. Summary"]
    if not f.get("n"):
        md += ["No traces were available in the telemetry window; no correlation possible.", ""]
    else:
        top = f["hypotheses"][0]
        md += [f"Most likely root cause (confidence {top[0]:.0%}): **{top[1]}**.", "",
               "## 2. Evidence", "", "| Metric | Value |", "|---|---|",
               f"| P50 / P95 latency | {f['p50_ms']} ms / {f['p95_ms']} ms (budget {settings.p95_threshold_ms:.0f} ms) |",
               f"| Failed requests | {f['error_count']} |", f"| MCP tool timeouts | {f['mcp_timeouts']} |",
               f"| Cache hit ratio | {f['cache_hit_ratio']} |", f"| Mean faithfulness | {f['mean_faithfulness']} |",
               f"| Cold (non-cache) requests | {f['cold_requests']} |",
               f"| Slowest-decile dominant stage | {f['slow_dominant_stage']} {f['slow_stage_mean_ms'].get(f['slow_dominant_stage'])} ms |",
               f"| max_hops distribution | {f['hop_dist']} |", f"| Model routing | {f['models']} |",
               f"| Incident counts | {f['incident_counts']} |", "",
               "### Stage-level mean latency (ms)", "", "| Stage | Mean ms |", "|---|---|"]
        md += [f"| {k} | {v} |" for k, v in sorted(f["stage_mean_ms"].items(), key=lambda x: -x[1])]
        md += ["", f"Dominant stage: **{f['dominant_stage']}**.", "", "## 3. Ranked hypotheses", ""]
        md += [f"{i}. ({c:.0%}) {h}" for i, (c, h, _) in enumerate(f["hypotheses"], 1)]
        md += ["", "## 4. Remediation steps", ""]
        md += [f"{i}. {r}" for i, (_, _, r) in enumerate(f["hypotheses"], 1)]
        md += ["", "## 5. Automated mitigations already applied by the SRE agent", "",
               "- max_hops throttled 3/2 -> 1 under latency, load or throttling signals.",
               "- Fallback model routing on LLM HTTP 429.", "- Circuit breaker (closed -> open -> half-open) on overload.", ""]
    md += ["## 6. Follow-ups", "", "- Re-run `tests/load/k6_stress_test.js` after remediation and compare P95.",
           "- Attach this report to the incident ticket; review in the weekly SRE sync.", ""]
    return {"markdown": "\n".join(md)}


async def write(s: RCAState) -> dict:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(s["markdown"])
    p = ARCHIVE / f"RCA_{int(time.time())}.md"
    p.write_text(s["markdown"])
    return {"path": str(REPORT)}


def build_rca_graph():
    g = StateGraph(RCAState)
    for n, fn in [("collect", collect), ("correlate", correlate), ("draft", draft), ("write", write)]:
        g.add_node(n, fn)
    g.add_edge(START, "collect"); g.add_edge("collect", "correlate")
    g.add_edge("correlate", "draft"); g.add_edge("draft", "write"); g.add_edge("write", END)
    return g.compile()


_rca = build_rca_graph()


async def run_rca(alert: dict) -> dict:
    return await _rca.ainvoke({"alert": alert})

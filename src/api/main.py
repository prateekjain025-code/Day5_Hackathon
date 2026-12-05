"""FastAPI service: query API + web UI + observability/SRE/RCA endpoints.
Run: uvicorn src.api.main:app --port 8000   ->  http://localhost:8000"""
import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from src.agents import observability as obs
from src.agents.rca import REPORT, run_rca
from src.agents.sre import sre
from src.config import HYPERPARAMETER_KEYS, ROOT, hyperparameters, settings
from src.graph.index import embed, registry
from src.llm import llm_mode
from src.mcp_servers.client import hub
from src.optimization.semantic_cache import cache
from src.optimization.token_meter import meter
from src.workflow.graph import NODE_ORDER, run_query

UI_DIR = ROOT / "src" / "ui"
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await asyncio.to_thread(embed, ["warm-up"])           # load bge once
    for t in registry.store.tenants():
        registry.get(t)
    await cache.connect()
    if settings.use_mcp:
        await hub.start()
    sre.on_alert = run_rca                                # SRE alert -> RCA diagnostic subgraph
    yield
    await hub.stop()


app = FastAPI(title="Healthcare Graph RAG", version="1.0", lifespan=lifespan)


class QueryRequest(BaseModel):
    query: str = Field(min_length=3, max_length=4000)
    tenant_id: str | None = None
    max_hops: int | None = Field(default=None, ge=1, le=3)


def admin(x_admin_token: str = Header(default="")):
    if ADMIN_TOKEN and x_admin_token != ADMIN_TOKEN:
        raise HTTPException(401, "admin token required")


@app.post("/query")
async def query(req: QueryRequest, x_tenant_id: str | None = Header(default=None)):
    tenant = req.tenant_id or x_tenant_id or settings.hospital_tenant_id
    if tenant not in registry.store.tenants():
        raise HTTPException(404, f"unknown tenant '{tenant}'")
    if sre.inflight > settings.max_inflight * 4:          # load shedding last resort
        sre.event("shed")
        return JSONResponse({"status": "shed", "answer": "Overloaded; retry later."}, 503, headers={"Retry-After": "2"})
    sre.inflight += 1
    try:
        s = await run_query(req.query, tenant, req.max_hops)
    finally:
        sre.inflight -= 1
    tr = s.get("trace") or {}
    sub = s.get("subgraph") or {}
    return {
        "trace_id": s.get("trace_id"), "status": s.get("status", "ok"), "answer": s.get("answer"),
        "mode": s.get("mode"), "model": s.get("model"), "circuit": s.get("circuit"),
        "cache_hit": s.get("cache_hit", False), "cache_similarity": s.get("cache_similarity"),
        "max_hops": s.get("max_hops"), "sre_reasons": s.get("sre_reasons", []),
        "faithfulness": s.get("faithfulness"), "context_recall": s.get("context_recall"),
        "seeds": s.get("seed_names", []), "total_ms": round(s.get("total_ms", 0), 1),
        "stage_latency_ms": tr.get("stage_latency_ms", {}), "token_stats": s.get("token_stats", {}),
        "mcp_calls": s.get("mcp_calls", []), "blocked": s.get("blocked", False), "block_category": s.get("block_category"),
        "path": [n for n in NODE_ORDER + ["refuse", "degraded"] if n in (tr.get("stage_latency_ms") or {})],
        "highlight_nodes": sorted({x for e in sub.get("edges", []) for x in (e["head"], e["tail"])}),
        "edges": [{"id": e["edge_id"], "head": e["head_name"], "relation": e["relation"], "tail": e["tail_name"],
                   "weight": e["weight"], "hop": e["hop"], "doc": (e["doc_ids"] or ["?"])[0]} for e in sub.get("edges", [])],
    }


@app.get("/health")
async def health():
    return {"status": "ok", "llm_mode": llm_mode(), "tenants": registry.store.tenants(), "mcp": hub.up,
            "cache_backend": cache.backend, "circuit": sre.state}


@app.get("/graph")
async def graph_view(tenant_id: str | None = None):
    tg = registry.get(tenant_id or settings.hospital_tenant_id)
    nodes = [{"id": n, "name": d["name"], "type": d["type"], "degree": tg.g.degree(n)} for n, d in tg.g.nodes(data=True)]
    seen, links = set(), []
    for e in tg.edges.values():
        k = (e["head"], e["relation"], e["tail"])
        if e["edge_id"].endswith("r"):
            continue
        links.append({"source": e["head"], "target": e["tail"], "relation": e["relation"], "weight": e["weight"], "id": e["edge_id"]})
    return {"tenant": tg.tenant, "nodes": nodes, "links": links, "communities": len(tg.communities)}


DAG_MERMAID = """flowchart TD
  START([START]) --> red_team_guard
  red_team_guard -->|blocked| refuse
  red_team_guard -->|clean| sre_check
  sre_check --> cache_lookup
  cache_lookup -->|hit| phi_scrub
  cache_lookup -->|circuit open + miss| degraded
  cache_lookup -->|miss| seed_entities
  seed_entities --> retrieve
  retrieve --> synthesize
  synthesize --> citation_verify
  citation_verify -->|unsupported and hops<3: cycle| retrieve
  citation_verify -->|verified| cache_store
  cache_store --> phi_scrub
  phi_scrub --> observability
  refuse --> observability
  degraded --> observability
  observability --> END([END])
  observability -.async.-> telemetry[(Cosmos / JSONL traces)]
  sre_check -.alert.-> rca{{RCA diagnostic subgraph}}
  rca --> report[docs/RCA_report.md]
  retrieve -.MCP.-> mcp1[[mcp-azure-cosmos-graph]]
  seed_entities -.MCP.-> mcp2[[mcp-clinical-terminology]]
  rca -.MCP.-> mcp3[[mcp-telemetry-store]]"""


@app.get("/dag")
async def dag():
    return {"mermaid": DAG_MERMAID, "nodes": NODE_ORDER + ["refuse", "degraded"]}


def _load(path: Path):
    return json.loads(path.read_text()) if path.exists() else None


@app.get("/metrics")
async def metrics():
    traces = obs.recent_traces(200)
    last = traces[-1] if traces else None
    stages: dict[str, list] = {}
    for t in traces[-50:]:
        for k, v in (t.get("stage_latency_ms") or {}).items():
            stages.setdefault(k, []).append(v)
    return {
        "hyperparameters": hyperparameters(), "llm_mode": llm_mode(), "sre": sre.status(),
        "observability": obs.rolling(), "cache": await cache.stats(), "tokens": meter.summary(),
        "stage_mean_ms": {k: round(sum(v) / len(v), 1) for k, v in stages.items()},
        "last_trace": last, "mcp": hub.up,
        "kpi_report": _load(ROOT / "eval" / "kpi_report.json"),
        "red_team_report": _load(ROOT / "tests" / "red_team" / "asr_report.json"),
    }


@app.get("/incidents")
async def incidents(limit: int = 50):
    return obs.read_jsonl(obs.INCIDENTS, limit)


@app.get("/traces")
async def traces(limit: int = 50):
    return obs.recent_traces(limit)


@app.get("/rca/latest", response_class=PlainTextResponse)
async def rca_latest():
    return REPORT.read_text() if REPORT.exists() else "No RCA report yet. Trigger an SRE alert (Ops tab -> inject fault) or POST /rca/run."


@app.post("/rca/run", dependencies=[Depends(admin)])
async def rca_run():
    await run_rca({"type": "manual", "detail": "operator-requested RCA"})
    return {"path": str(REPORT)}


class Fault(BaseModel):
    latency_ms: int | None = Field(default=None, ge=0, le=20000)
    rate_limit: bool | None = None
    cosmos_throttle: bool | None = None
    error_rate: float | None = Field(default=None, ge=0, le=1)
    mcp_delay_s: float | None = Field(default=None, ge=0, le=30)


@app.post("/admin/fault", dependencies=[Depends(admin)])
async def set_fault(f: Fault):
    sre.faults.update({k: v for k, v in f.model_dump().items() if v is not None})
    return sre.faults


@app.post("/admin/reset", dependencies=[Depends(admin)])
async def reset(flush_cache: bool = False):
    sre.reset(); obs.reset()
    if flush_cache:
        await cache.flush()
    return {"ok": True}


@app.get("/config")
async def get_config():
    return hyperparameters()


@app.post("/config", dependencies=[Depends(admin)])
async def set_config(body: dict):
    ranges = {"max_hops": (1, 3), "prune_top_k": (1, 100), "rrf_k": (1, 1000), "cache_cosine_threshold": (0.5, 1.0),
              "synthesis_temp": (0.0, 1.0), "extraction_temp": (0.0, 1.0)}
    for k, v in body.items():
        if k not in HYPERPARAMETER_KEYS or k in ("chunk_size", "chunk_overlap"):   # chunking needs re-ingestion
            raise HTTPException(400, f"'{k}' is not runtime-configurable")
        lo, hi = ranges[k]
        if not lo <= float(v) <= hi:
            raise HTTPException(400, f"{k} must be in [{lo}, {hi}]")
        setattr(settings, k, type(getattr(settings, k))(v))
    return hyperparameters()


@app.get("/")
async def index():
    return FileResponse(UI_DIR / "index.html")

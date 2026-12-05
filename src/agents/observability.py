"""Agent 1 - Observability: asynchronous post-execution telemetry node.
Streams structured JSON traces (stage latencies, token burn, cache hit, rolling faithfulness/recall)
to JSONL (local mirror of Azure Cosmos DB/Monitor). Traces never contain raw PHI."""
import asyncio
import json
import threading
import time
from collections import deque
from pathlib import Path

from src.config import settings
from src.tools.phi import redact

TELEMETRY_DIR = Path(settings.data_dir) / "telemetry"
TRACES = TELEMETRY_DIR / "traces.jsonl"
INCIDENTS = TELEMETRY_DIR / "incidents.jsonl"

_lock = threading.Lock()
_recent: deque = deque(maxlen=500)


def _append(path: Path, rec: dict):
    TELEMETRY_DIR.mkdir(parents=True, exist_ok=True)
    with _lock, open(path, "a") as f:
        f.write(json.dumps(rec) + "\n")


def read_jsonl(path: Path, limit: int = 200) -> list[dict]:
    if not path.exists():
        return []
    lines = path.read_text().splitlines()[-limit:]
    return [json.loads(l) for l in lines if l.strip()]


def build_trace(state: dict) -> dict:
    t = state.get("timings", {})
    return {
        "ts": time.time(), "trace_id": state.get("trace_id"), "tenant": state.get("tenant"),
        "query": redact(state.get("query", ""))[0][:200],
        "status": state.get("status", "ok"), "blocked": state.get("blocked", False),
        "block_category": state.get("block_category"),
        "stage_latency_ms": {k: round(v, 1) for k, v in t.items()},
        "total_ms": round(state.get("total_ms", 0.0), 1),
        "tokens": state.get("token_stats", {}),
        "cache_hit": state.get("cache_hit", False),
        "max_hops": state.get("max_hops"), "model": state.get("model"),
        "mcp_calls": state.get("mcp_calls", []), "mcp_timeouts": state.get("mcp_timeouts", 0),
        "faithfulness": state.get("faithfulness"), "context_recall": state.get("context_recall"),
        "retries": state.get("retries", 0), "seeds": state.get("seed_names", []),
        "circuit": state.get("circuit"), "mode": state.get("mode"),
    }


def record_incident(inc: dict):
    _append(INCIDENTS, {"ts": time.time(), **inc})


async def observability_node(state: dict) -> dict:
    """Fire-and-forget: the user response never waits on telemetry I/O."""
    trace = build_trace(state)
    _recent.append(trace)
    asyncio.get_running_loop().run_in_executor(None, _append, TRACES, trace)
    return {"trace": trace}


def rolling(window: int = 100) -> dict:
    rec = list(_recent)[-window:]
    if not rec:
        return {"n": 0}
    f = [r["faithfulness"] for r in rec if r.get("faithfulness") is not None]
    c = [r["context_recall"] for r in rec if r.get("context_recall") is not None]
    return {
        "n": len(rec),
        "cache_hit_ratio": round(sum(r["cache_hit"] for r in rec) / len(rec), 3),
        "rolling_faithfulness": round(sum(f) / len(f), 3) if f else None,
        "rolling_context_recall": round(sum(c) / len(c), 3) if c else None,
        "tokens_burn": sum((r.get("tokens") or {}).get("prompt_tokens", 0) for r in rec),
    }


def recent_traces(n: int = 50) -> list[dict]:
    return list(_recent)[-n:]


def reset():
    _recent.clear()
    for p in (TRACES, INCIDENTS):
        if p.exists():
            p.write_text("")

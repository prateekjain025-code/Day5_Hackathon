"""Agent 2 - SRE: continuous health-check & circuit-breaker node.
Watches P95 latency, LLM 429s, Cosmos RU/s throttling and error rate. Actions: fallback model routing,
max_hops 3->1 throttling, circuit breaker (closed -> open -> half_open). Opens RCA on alerts."""
import asyncio
import threading
import time
from collections import deque

import numpy as np

from src.agents.observability import record_incident
from src.config import settings


class SREAgent:
    def __init__(self):
        self.lock = threading.Lock()
        self.window: deque = deque(maxlen=settings.sre_window)   # (ts, latency_ms, ok)
        self.events: deque = deque(maxlen=200)                   # (ts, kind)
        self.state = "closed"
        self.opened_at = 0.0
        self.inflight = 0
        self.alerts: list[dict] = []
        self.on_alert = None         # async callback -> RCA agent
        self._last_alert: dict[str, float] = {}
        self.faults = {"latency_ms": 0, "rate_limit": False, "cosmos_throttle": False, "error_rate": 0.0, "mcp_delay_s": 0.0}

    # ---- signals -----------------------------------------------------------
    def event(self, kind: str):
        with self.lock:
            self.events.append((time.time(), kind))

    def record(self, latency_ms: float, ok: bool):
        with self.lock:
            self.window.append((time.time(), latency_ms, ok))

    def count(self, kind: str, seconds: float = 30) -> int:
        now = time.time()
        return sum(1 for ts, k in self.events if k == kind and now - ts <= seconds)

    def _recent(self, seconds: float = 60.0) -> list:
        now = time.time()
        with self.lock:
            return [w for w in self.window if now - w[0] <= seconds]

    def p95(self) -> float:
        """P95 over the last 60 s; needs >= 20 samples so one cold start cannot trip protections."""
        lat = [l for _, l, _ in self._recent()]
        return float(np.percentile(lat, 95)) if len(lat) >= 20 else 0.0

    def error_rate(self, n: int = 20) -> float:
        recent = self._recent()[-n:]
        return (sum(1 for _, _, ok in recent if not ok) / len(recent)) if len(recent) >= 10 else 0.0

    # ---- decision ----------------------------------------------------------
    def decide(self, requested_hops: int) -> dict:
        now = time.time()
        reasons, hops, model = [], requested_hops, settings.synthesis_model
        p95, err = self.p95(), self.error_rate()
        if self.state == "open" and now - self.opened_at >= settings.breaker_cooldown_s:
            self.state = "half_open"
        if self.state == "closed" and (err >= settings.breaker_error_rate or p95 > 2 * settings.p95_threshold_ms):
            self.state, self.opened_at = "open", now
            self._alert("circuit_open", f"circuit breaker OPEN (p95={p95:.0f}ms, error_rate={err:.2f})")
        if p95 > 0.8 * settings.p95_threshold_ms:
            hops = 1; reasons.append(f"p95 {p95:.0f}ms > 80% of {settings.p95_threshold_ms:.0f}ms budget")
        if self.count("llm_429") >= 3:
            model = settings.fallback_model; hops = min(hops, 1)
            reasons.append("LLM HTTP 429 rate-limit -> fallback model routing")
        if self.count("cosmos_throttle") >= 3:
            hops = 1; reasons.append("Cosmos DB RU/s throttling -> max_hops=1")
        if self.inflight > 0.75 * settings.max_inflight:
            hops = 1; reasons.append(f"inflight={self.inflight} high load")
        if hops < requested_hops:
            self._alert("hop_throttle", "; ".join(reasons))
        return {"circuit": self.state, "max_hops": hops, "model": model, "reasons": reasons, "p95_ms": round(p95, 1)}

    def probe_result(self, ok: bool):
        """Half-open probe outcome closes or re-opens the breaker."""
        if self.state == "half_open":
            if ok:
                self.state = "closed"; self.window.clear()
                record_incident({"type": "circuit_closed", "detail": "probe succeeded"})
            else:
                self.state, self.opened_at = "open", time.time()

    def _alert(self, kind: str, detail: str, notify: bool = True):
        now = time.time()
        a = {"type": kind, "detail": detail, "ts": now}
        if not self.alerts or self.alerts[-1]["type"] != kind or now - self.alerts[-1]["ts"] > 10:
            self.alerts.append(a); self.alerts[:] = self.alerts[-50:]
            record_incident({"type": kind, "detail": detail})
        if notify and self.on_alert and now - self._last_alert.get(kind, 0) > 20:
            self._last_alert[kind] = now
            try:   # debounce 3 s so the RCA agent sees the evidence that follows the alert
                asyncio.get_running_loop().create_task(self._delayed(a))
            except RuntimeError:
                pass

    async def _delayed(self, a: dict, delay: float = 3.0):
        await asyncio.sleep(delay)
        await self.on_alert(a)

    def status(self) -> dict:
        return {"circuit": self.state, "p95_ms": round(self.p95(), 1), "error_rate": round(self.error_rate(), 3),
                "inflight": self.inflight, "llm_429_30s": self.count("llm_429"),
                "cosmos_throttle_30s": self.count("cosmos_throttle"), "mcp_timeouts_30s": self.count("mcp_timeout"),
                "faults": dict(self.faults), "recent_alerts": self.alerts[-10:]}

    def reset(self):
        self.window.clear(); self.events.clear(); self.alerts.clear()
        self.state, self.inflight = "closed", 0
        self.faults.update({"latency_ms": 0, "rate_limit": False, "cosmos_throttle": False, "error_rate": 0.0, "mcp_delay_s": 0.0})


sre = SREAgent()

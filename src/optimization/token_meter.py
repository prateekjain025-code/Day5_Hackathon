"""Token optimization accounting: logs exact token-reduction percentages per query and cumulatively."""
import json
import threading
from pathlib import Path

from src.config import settings


class TokenMeter:
    def __init__(self):
        self.lock = threading.Lock()
        self.baseline = 0
        self.optimized = 0
        self.by_mech = {"pruning": [0, 0], "cache": [0, 0]}  # [baseline, optimized]
        self.queries = 0

    def record(self, baseline_tokens: int, pruned_tokens: int, cache_hit: bool) -> dict:
        """baseline = unpruned context; pruned = after top-K pruning; cache hit => 0 LLM prompt tokens."""
        sent = 0 if cache_hit else pruned_tokens
        with self.lock:
            self.queries += 1
            self.baseline += baseline_tokens
            self.optimized += sent
            if cache_hit:
                self.by_mech["cache"][0] += pruned_tokens
                self.by_mech["cache"][1] += 0
            else:
                self.by_mech["pruning"][0] += baseline_tokens
                self.by_mech["pruning"][1] += pruned_tokens
        return {
            "baseline_tokens": baseline_tokens, "prompt_tokens": sent,
            "reduction_pct": round(100 * (1 - sent / max(baseline_tokens, 1)), 1),
            "mechanism": "semantic_cache+pruning" if cache_hit else "subgraph_pruning",
        }

    def summary(self) -> dict:
        with self.lock:
            pr = self.by_mech["pruning"]
            return {
                "queries": self.queries, "baseline_tokens": self.baseline, "optimized_tokens": self.optimized,
                "cumulative_reduction_pct": round(100 * (1 - self.optimized / max(self.baseline, 1)), 1),
                "pruning_only_reduction_pct": round(100 * (1 - pr[1] / max(pr[0], 1)), 1) if pr[0] else 0.0,
            }


meter = TokenMeter()

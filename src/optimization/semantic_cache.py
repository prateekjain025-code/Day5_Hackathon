"""Token optimization #2: semantic & subgraph caching in Redis.
- Semantic cache: query embedding cosine >= 0.94 (tenant + hop-scoped) serves the cached subgraph+answer.
- Subgraph cache: exact (tenant, seeds, hops) key caches traversal results.
Falls back to fakeredis when no Redis server is reachable (reported via .backend)."""
import json
import time

import numpy as np

from src.config import settings


class SemanticCache:
    def __init__(self):
        self.r = None
        self.backend = "uninitialised"
        self._mirror: dict[str, list[tuple[str, np.ndarray]]] = {}  # tenant -> [(key, vec)]

    async def connect(self):
        import redis.asyncio as aioredis
        try:
            r = aioredis.from_url(settings.redis_url, socket_connect_timeout=0.5)
            await r.ping()
            self.r, self.backend = r, "redis"
        except Exception:
            import fakeredis
            self.r, self.backend = fakeredis.FakeAsyncRedis(), "fakeredis"
        return self

    async def _ensure(self):
        if self.r is None:
            await self.connect()

    async def lookup(self, tenant: str, qvec: np.ndarray, max_hops: int):
        await self._ensure()
        thr = settings.cache_cosine_threshold
        best, best_key = 0.0, None
        for key, vec, hops in self._mirror.get(tenant, []):
            if hops != max_hops:
                continue
            sim = float(np.dot(qvec, vec))
            if sim > best:
                best, best_key = sim, key
        if best_key and best >= thr:
            raw = await self.r.get(best_key)
            if raw:
                await self.r.incr("stats:hits")
                return {**json.loads(raw), "similarity": round(best, 4)}
        await self.r.incr("stats:misses")
        return None

    async def store(self, tenant: str, qvec: np.ndarray, max_hops: int, payload: dict, ttl: int = 3600):
        await self._ensure()
        key = f"sem:{tenant}:{max_hops}:{int(time.time() * 1000)}:{len(self._mirror.get(tenant, []))}"
        await self.r.set(key, json.dumps(payload), ex=ttl)
        self._mirror.setdefault(tenant, []).append((key, qvec.copy(), max_hops))

    async def get_subgraph(self, tenant: str, seeds: list[str], hops: int):
        await self._ensure()
        raw = await self.r.get(f"sub:{tenant}:{','.join(sorted(seeds))}:{hops}")
        if raw:
            await self.r.incr("stats:sub_hits")
        return json.loads(raw) if raw else None

    async def put_subgraph(self, tenant: str, seeds: list[str], hops: int, sub: dict, ttl: int = 3600):
        await self._ensure()
        await self.r.set(f"sub:{tenant}:{','.join(sorted(seeds))}:{hops}", json.dumps(sub), ex=ttl)

    async def stats(self) -> dict:
        await self._ensure()
        h = int(await self.r.get("stats:hits") or 0)
        m = int(await self.r.get("stats:misses") or 0)
        return {"backend": self.backend, "hits": h, "misses": m,
                "hit_ratio": round(h / (h + m), 3) if h + m else 0.0,
                "subgraph_hits": int(await self.r.get("stats:sub_hits") or 0)}

    async def flush(self):
        await self._ensure()
        await self.r.flushall()
        self._mirror.clear()


cache = SemanticCache()

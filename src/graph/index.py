"""Step 5: hybrid property graph + HNSW vector indexes (3 granularities), tenant-partitioned.
GraphIndex is the in-memory serving structure; snapshots are persisted via a GraphStore
(local FS now, Azure Blob + Cosmos DB adapters in src/graph/azure.py)."""
import json
import pickle
import threading
from collections import OrderedDict, defaultdict
from pathlib import Path

import hnswlib
import networkx as nx
import numpy as np

from src.config import settings

_embedder = None
_embed_lock = threading.Lock()


def embed(texts: list[str]) -> np.ndarray:
    """BAAI/bge-base-en-v1.5 dense embeddings, L2-normalised (cosine == dot)."""
    global _embedder
    with _embed_lock:
        if _embedder is None:
            from sentence_transformers import SentenceTransformer
            _embedder = SentenceTransformer(settings.embedding_model)
        return np.asarray(_embedder.encode(texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False), dtype="float32")


_qcache: "OrderedDict[str, np.ndarray]" = OrderedDict()
QCACHE_MAX = 5000
_qlock = threading.Lock()


def _qkey(q: str) -> str:
    return " ".join(q.lower().split())


def peek_query_vec(q: str):
    """Token optimization: frequent query embeddings are cached (skips the ~70 ms bge forward pass)."""
    with _qlock:
        v = _qcache.get(_qkey(q))
        if v is not None:
            _qcache.move_to_end(_qkey(q))
        return v


def embed_query(q: str) -> np.ndarray:
    v = peek_query_vec(q)
    if v is None:
        v = embed([q])[0]
        with _qlock:
            _qcache[_qkey(q)] = v
            if len(_qcache) > QCACHE_MAX:
                _qcache.popitem(last=False)
    return v


class HNSW:
    def __init__(self, dim: int = 768):
        self.dim, self.ids, self.index = dim, [], None

    def build(self, ids: list[str], vecs: np.ndarray):
        self.ids = ids
        self.index = hnswlib.Index(space="cosine", dim=self.dim)
        self.index.init_index(max_elements=max(len(ids), 1), ef_construction=200, M=16)
        if ids:
            self.index.add_items(vecs, list(range(len(ids))))
        self.index.set_ef(64)
        self.vecs = vecs

    def search(self, q: np.ndarray, k: int = 5) -> list[tuple[str, float]]:
        if not self.ids:
            return []
        k = min(k, len(self.ids))
        labels, dists = self.index.knn_query(q.reshape(1, -1), k=k)
        return [(self.ids[int(l)], 1.0 - float(d)) for l, d in zip(labels[0], dists[0])]


class TenantGraph:
    """One tenant's property graph + vector indexes (hard isolation boundary)."""

    def __init__(self, tenant: str):
        self.tenant = tenant
        self.g = nx.MultiDiGraph()       # Entity -> typed edge -> Entity
        self.edges: dict[str, dict] = {}  # edge_id -> {head, relation, tail, weight, provenance[], doc_ids[]}
        self.chunks: dict[str, dict] = {}  # chunk_id -> {doc_id, section, text, tokens, entity_ids}
        self.entity_chunks: dict[str, list[str]] = defaultdict(list)  # entity -> chunks (pointer 2)
        self.communities: dict[str, dict] = {}
        self.ix = {"entity": HNSW(), "community": HNSW(), "chunk": HNSW()}

    # ---- traversal -------------------------------------------------------
    def neighbors_edges(self, node: str) -> list[dict]:
        out = []
        for _, _, k, d in self.g.out_edges(node, keys=True, data=True):
            out.append(self.edges[k])
        for _, _, k, d in self.g.in_edges(node, keys=True, data=True):
            out.append(self.edges[k])
        return out

    def centrality(self) -> dict[str, float]:
        if not hasattr(self, "_cent"):
            self._cent = nx.degree_centrality(nx.Graph(self.g)) if self.g.number_of_nodes() > 1 else {}
        return self._cent

    # ---- persistence -----------------------------------------------------
    def to_snapshot(self) -> dict:
        return {
            "tenant": self.tenant,
            "nodes": {n: dict(d) for n, d in self.g.nodes(data=True)},
            "edges": self.edges, "chunks": self.chunks,
            "entity_chunks": dict(self.entity_chunks), "communities": self.communities,
            "vec": {k: (v.ids, v.vecs) for k, v in self.ix.items()},
        }

    @classmethod
    def from_snapshot(cls, s: dict) -> "TenantGraph":
        t = cls(s["tenant"])
        for n, d in s["nodes"].items():
            t.g.add_node(n, **d)
        t.edges = s["edges"]
        for eid, e in t.edges.items():
            t.g.add_edge(e["head"], e["tail"], key=eid, relation=e["relation"], weight=e["weight"])
        t.chunks, t.communities = s["chunks"], s["communities"]
        t.entity_chunks = defaultdict(list, s["entity_chunks"])
        for k, (ids, vecs) in s["vec"].items():
            t.ix[k].build(ids, vecs)
        return t


class LocalGraphStore:
    """Graph snapshots on local disk (mirrors the Azure Blob snapshot layout)."""

    def __init__(self, root: str | None = None):
        self.root = Path(root or settings.data_dir) / "snapshots"
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, tg: TenantGraph):
        with open(self.root / f"{tg.tenant}.pkl", "wb") as f:
            pickle.dump(tg.to_snapshot(), f)
        (self.root / f"{tg.tenant}.json").write_text(json.dumps(
            {"nodes": tg.to_snapshot()["nodes"], "edges": tg.edges}, indent=1))

    def load(self, tenant: str) -> TenantGraph | None:
        p = self.root / f"{tenant}.pkl"
        if not p.exists():
            return None
        return TenantGraph.from_snapshot(pickle.loads(p.read_bytes()))

    def tenants(self) -> list[str]:
        return sorted(p.stem for p in self.root.glob("*.pkl"))


class GraphRegistry:
    """Serves tenant graphs. Every read takes a tenant id: cross-tenant access is impossible
    by construction (separate graphs/indexes), mirroring Cosmos partitioning by hospital_tenant_id."""

    def __init__(self, store=None):
        self.store = store or LocalGraphStore()
        self._g: dict[str, TenantGraph] = {}

    def get(self, tenant: str) -> TenantGraph:
        if tenant not in self._g:
            tg = self.store.load(tenant)
            if tg is None:
                raise KeyError(f"unknown tenant '{tenant}' (run ingestion)")
            self._g[tenant] = tg
        return self._g[tenant]

    def reload(self):
        self._g.clear()


registry = GraphRegistry()

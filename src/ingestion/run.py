"""Ingestion pipeline Steps 1-6:  python -m src.ingestion.run [--sample]"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

import networkx as nx
import numpy as np

from src.config import settings
from src.graph.index import LocalGraphStore, TenantGraph, embed
from src.ingestion.chunker import chunk_document
from src.ingestion.extractor import extract
from src.ingestion.loaders import LocalBlobStore, load_document
from src.ingestion.normalizer import get_resolver
from src.ingestion.ontology import ENTITIES, RELATION_WEIGHTS, SYMMETRIC


def entity_description(tg: TenantGraph, nid: str) -> str:
    r = get_resolver()
    meta = r.meta.get(nid)
    name = tg.g.nodes[nid].get("name", nid)
    aliases = ", ".join(meta["aliases"]) if meta else ""
    rels = []
    for e in tg.neighbors_edges(nid)[:12]:
        rels.append(f"{tg.g.nodes[e['head']].get('name')} {e['relation'].lower().replace('_', ' ')} {tg.g.nodes[e['tail']].get('name')}")
    return f"{name} ({tg.g.nodes[nid].get('type')}). Also known as: {aliases}. " + "; ".join(rels)


def build_communities(tg: TenantGraph):
    """Hierarchical community summaries (Louvain over the undirected graph)."""
    ug = nx.Graph()
    for e in tg.edges.values():
        ug.add_edge(e["head"], e["tail"], weight=e["weight"])
    if ug.number_of_nodes() == 0:
        return
    comms = nx.community.louvain_communities(ug, weight="weight", seed=42)
    for i, members in enumerate(sorted(comms, key=lambda s: sorted(s))):
        cid = f"{tg.tenant}:comm{i:02d}"
        es = [e for e in tg.edges.values() if e["head"] in members and e["tail"] in members]
        es.sort(key=lambda e: -e["weight"])
        lines = [f"{tg.g.nodes[e['head']]['name']} {e['relation'].lower().replace('_', ' ')} {tg.g.nodes[e['tail']]['name']}" for e in es[:10]]
        summary = f"Community of {', '.join(sorted(tg.g.nodes[m]['name'] for m in members))}. Key relations: " + "; ".join(lines)
        tg.communities[cid] = {"members": sorted(members), "summary": summary}


def ingest_tenant(tenant: str, blob: LocalBlobStore) -> TenantGraph:
    tg = TenantGraph(tenant)
    r = get_resolver()
    edge_acc: dict[tuple, dict] = {}
    for fname in blob.list(tenant):
        doc_id = Path(fname).stem
        text = load_document(fname, blob.read(tenant, fname))
        for ch in chunk_document(doc_id, text):
            tg.chunks[ch.chunk_id] = {"doc_id": doc_id, "section": ch.section, "text": ch.text,
                                      "tokens": ch.tokens, "entity_ids": []}
            for t in extract(ch):
                h, ht, hn = r.node_for(t.head)
                tl, tt, tn = r.node_for(t.tail)
                if h == tl:
                    continue  # code/alias self-reference, captured in entity aliases instead
                for nid, ty, nm in ((h, ht, hn), (tl, tt, tn)):
                    if nid not in tg.g:
                        tg.g.add_node(nid, type=ty, name=nm, tenant=tenant)
                key = (h, t.relation, tl)
                e = edge_acc.setdefault(key, {"head": h, "relation": t.relation, "tail": tl, "mentions": 0,
                                              "provenance": [], "doc_ids": []})
                e["mentions"] += 1
                if t.provenance not in e["provenance"]:
                    e["provenance"].append(t.provenance)
                if doc_id not in e["doc_ids"]:
                    e["doc_ids"].append(doc_id)
                for nid in (h, tl):
                    if nid not in tg.chunks[ch.chunk_id]["entity_ids"]:
                        tg.chunks[ch.chunk_id]["entity_ids"].append(nid)
                    if ch.chunk_id not in tg.entity_chunks[nid]:
                        tg.entity_chunks[nid].append(ch.chunk_id)
    # edges (weight = base clinical salience, boosted slightly by repeated evidence)
    for i, (key, e) in enumerate(sorted(edge_acc.items())):
        eid = f"E{i:03d}"
        e["weight"] = round(min(1.0, RELATION_WEIGHTS.get(e["relation"], 0.2) + 0.02 * (e["mentions"] - 1)), 3)
        e["edge_id"] = eid
        tg.edges[eid] = e
        tg.g.add_edge(e["head"], e["tail"], key=eid, relation=e["relation"], weight=e["weight"])
        if e["relation"] in SYMMETRIC:
            tg.g.add_edge(e["tail"], e["head"], key=eid + "r", relation=e["relation"], weight=e["weight"])
            tg.edges[eid + "r"] = {**e, "edge_id": eid + "r", "head": e["tail"], "tail": e["head"]}
    build_communities(tg)
    # ---- Step 4: multi-granularity embeddings + Step 5: HNSW ------------------
    ent_ids = sorted(tg.g.nodes)
    tg.ix["entity"].build(ent_ids, embed([entity_description(tg, n) for n in ent_ids]))
    cids = sorted(tg.communities)
    tg.ix["community"].build(cids, embed([tg.communities[c]["summary"] for c in cids]) if cids else np.zeros((0, 768), "float32"))
    chids = sorted(tg.chunks)
    tg.ix["chunk"].build(chids, embed([tg.chunks[c]["text"] for c in chids]))
    return tg


def main():
    sample_dir = Path(settings.data_dir) / "sample"
    if not sample_dir.exists():
        import runpy
        runpy.run_path(str(Path(settings.data_dir) / "make_sample.py"), run_name="__main__")
    blob, store = LocalBlobStore(sample_dir), LocalGraphStore()
    for tenant in blob.tenants():
        tg = ingest_tenant(tenant, blob)
        store.save(tg)
        rel = Counter(e["relation"] for e in tg.edges.values())
        print(f"[{tenant}] nodes={tg.g.number_of_nodes()} edges={len(tg.edges)} chunks={len(tg.chunks)} "
              f"communities={len(tg.communities)}  relations={dict(rel)}")


if __name__ == "__main__":
    main()

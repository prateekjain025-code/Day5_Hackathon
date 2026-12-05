# Architecture

```mermaid
flowchart LR
  subgraph Ingestion[Steps 1-6 ingestion]
    A[PDF / DOCX / FHIR JSON<br/>Blob store] --> B[Loaders + PHI redaction]
    B --> C[Entity-aware chunker<br/>500 tok / 50 overlap]
    C --> D[Triple extractor<br/>Claude T=0.1 / rule grammar]
    D --> E[Canonical resolver<br/>brand-generic-ICD10-RxNorm]
    E --> F[(Property graph<br/>typed edges + weights)]
    C --> G[bge-base-en-v1.5<br/>3-level embeddings]
    G --> H[(HNSW: entity / community / chunk)]
    F --> I[Louvain community summaries]
    F & H --> J[(Tenant snapshot<br/>Blob + Cosmos /hospital_tenant_id)]
  end
  subgraph Serving[LangGraph StateGraph]
    Q[POST /query] --> RT[red_team_guard] --> SRE[sre_check] --> CL[cache_lookup]
    CL -->|hit cos>=0.94| PH
    CL -->|miss| SE[seed_entities<br/>MCP terminology] --> RV[retrieve<br/>MCP cosmos-graph]
    RV --> SY[synthesize<br/>CO-STAR, T=0.0] --> CV[citation_verify]
    CV -->|unsupported, hops<3| RV
    CV --> CS[cache_store] --> PH[phi_scrub] --> OB[observability async]
  end
  J --> RV
  SRE -. alert .-> RCA[RCA subgraph] --> R[docs/RCA_report.md]
  OB --> T[(traces.jsonl / Cosmos)] --> RCA
```

## Hybrid retrieval
1. Entry points: lexical canonical match (via `mcp-clinical-terminology`) + dense HNSW over entity embeddings + degree centrality, fused with RRF (`rrf_k=60`).
2. Deterministic BFS over typed edges, 1-3 hops (SRE can throttle to 1).
3. Pruning: per seed keep top-15 by path-decayed weight (`w * 0.6^(hop-1)`, boosted for seed-touching / query-term-matching edges); dedupe mirrored triples; keep only the top-4 provenance chunks by query similarity.
4. Context rendered with `[Source: Doc_ID | Edge_ID]` prefixes that the citation verifier checks.

## Token optimization (all three logged)
| Mechanism | Where | Telemetry |
|---|---|---|
| Subgraph pruning / top-K | `src/optimization/pruning.py` | `token_stats.baseline_tokens -> pruned_tokens`, `reduction_pct` per query |
| Semantic + subgraph + query-embedding cache (Redis, cosine 0.94) | `src/optimization/semantic_cache.py`, `src/graph/index.py` | hit ratio, cache-hit queries send 0 prompt tokens |
| Codebase graph (graphify AST map) | `graphify-out/` (dev time) | avoids full-file context stuffing while building |

## Agents
| Agent | Hook | Code |
|---|---|---|
| Red Team | pre-retrieval guard node + batch harness | `src/agents/red_team.py`, `tests/red_team/` |
| SRE | `sre_check` node + post-query `record()`; circuit closed/open/half-open, hop throttle, fallback model | `src/agents/sre.py` |
| Observability | async post-execution node | `src/agents/observability.py` |
| RCA | LangGraph subgraph (collect -> correlate -> draft -> write), triggered by SRE alerts, reads telemetry via `mcp-telemetry-store` | `src/agents/rca.py` |

## Tenant isolation
Each tenant has a separate `TenantGraph` (graph + 3 HNSW indexes); every API/MCP/cache call takes a tenant id; Cosmos containers are partitioned by `/hospital_tenant_id`. Unit test `test_tenant_isolation_and_e2e` proves two tenants with conflicting facts never mix.

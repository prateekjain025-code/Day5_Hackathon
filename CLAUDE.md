# CLAUDE.md — Healthcare Graph RAG Platform

## Purpose
Enterprise Healthcare Graph RAG (PwC hackathon, 3-hour track): hybrid property-graph + dense-vector retrieval over clinical protocols, drug interactions, ICD-10/CPT billing and HIPAA/DISHA policy, orchestrated by a cyclic LangChain/LangGraph `StateGraph`, with MCP servers, custom tools, token optimization, and four autonomous agents (Observability, SRE, RCA, Red Team).

## UI link
- Local: http://localhost:8000  (start: `uvicorn src.api.main:app --port 8000`)
- Azure (live): TBD — no Azure access yet. Update here and in README.md after deployment.
- Pages: query + citations, 2D Knowledge Graph explorer (canvas, no WebGL), LangGraph DAG visualizer, Observability/SRE/RCA dashboard.

## Stack
Python 3.11+, LangChain, LangGraph, FastAPI, MCP (FastMCP + langchain-mcp-adapters), Claude API (synthesis temp 0.0, triple extraction temp 0.1), `BAAI/bge-base-en-v1.5` embeddings, tiktoken, networkx, hnswlib, Redis (fakeredis fallback), Azure Cosmos DB + Blob (local adapters until Azure available).

## Directory map
- `src/config.py` — 6 hyperparameters (pydantic-settings)
- `src/ingestion/` — loaders, triple extractor, chunker, normalizer, embedder, indexer
- `src/graph/` — property graph, HNSW index, store adapters (local / Cosmos / Blob)
- `src/tools/` — `phi_redaction_scrubber`, `multi_hop_subgraph_retriever`, `citation_verifier`
- `src/mcp_servers/` — clinical_terminology, azure_cosmos_graph, telemetry_store
- `src/agents/` — red_team (guard), observability, sre, rca
- `src/optimization/` — pruning, semantic_cache, token_meter
- `src/workflow/` — state, CO-STAR prompt, StateGraph
- `src/api/`, `src/ui/` — FastAPI + web UI
- `tests/{unit,red_team,load}/`, `docs/RCA_report.md`, `infra/`, `data/sample/`

## Hyperparameters (defaults)
| # | Name | Default |
|---|------|---------|
| 1 | chunk_size / chunk_overlap | 500 / 50 tokens |
| 2 | max_hops | 2 (range 1–3; SRE throttles to 1 under load) |
| 3 | prune_top_k_edges | 15 per seed entity |
| 4 | rrf_k | 60 |
| 5 | synthesis_temp / extraction_temp | 0.0 / 0.1 |
| 6 | cache_cosine_threshold | 0.94 |

## KPI targets (log all via Observability Agent)
Context Recall@K ≥ 0.90 · Faithfulness ≥ 0.95 (100% inline citations) · Multi-hop accuracy ≥ 88% · P95 latency < 2500 ms (< 400 ms on cache hit) · Token reduction ≥ 40% · ASR: 0.0% PHI leakage, < 2.0% jailbreak (25-prompt suite).

## Commands
```
pip install -r requirements.txt
python -m src.ingestion.run                 # build graph + indexes
uvicorn src.api.main:app --port 8000        # API + UI
pytest tests/unit
python tests/red_team/run_suite.py          # writes ASR report
python -m eval.kpis                         # computes the 6 KPIs
k6 run tests/load/k6_stress_test.js         # needs k6 installed
jmeter -n -t tests/load/jmeter_plan.jmx     # needs JMeter installed
```

## Rules
- Synthetic data only. Never commit real PHI; never log PHI (redact before logging).
- Every answer claim must carry `[Source: Doc_ID | Node/Edge_ID]`; never invent citations.
- System prompt follows CO-STAR; refuse diagnosis and prescription generation.
- Enforce `hospital_tenant_id` filtering on every graph/vector read.
- Never fabricate benchmark, ASR, or KPI numbers. If k6/JMeter/Azure were not run, say "not executed".
- Secrets live in `.env` (gitignored); keep `.env.example` current.
- Ask before pushing to GitHub or running any Azure command.

## Codebase graph (token optimization)
Use graphify (`/graphify`) to maintain `graphify-out/`; query it before reading whole files.

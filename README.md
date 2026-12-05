# Autonomous Healthcare Graph RAG - Multi-Agent SRE, Observability & Red Teaming

PwC Enterprise AI Engineering Hackathon (3-hour track). LangChain + LangGraph + MCP, hybrid property-graph + dense-vector retrieval over **synthetic** clinical protocols, drug-interaction matrices, billing/prior-auth policies and HIPAA/DISHA rules.

## Links
| | URL |
|---|---|
| **UI (local)** | http://localhost:8000 (2D knowledge-graph explorer (canvas, no WebGL), LangGraph DAG, Observability/SRE/RCA dashboard) |
| **UI + API (Azure)** | **Not deployed yet** - no Azure subscription was available during the build. `infra/azure_deploy.sh` is ready; put the printed FQDN here. |
| API docs | http://localhost:8000/docs |
| GitHub | _add repo URL after push_ |

## Quick start
```bash
pip install -r requirements.txt
python data/make_sample.py          # synthetic PDF/DOCX/FHIR corpus (2 tenants)
python -m src.ingestion.run         # Steps 1-6: triples, chunks, embeddings, HNSW, snapshots
uvicorn src.api.main:app --port 8000
# optional: export ANTHROPIC_API_KEY=...  (Claude synthesis at T=0.0, extraction at T=0.1)
pytest tests/unit && python tests/red_team/run_suite.py && python -m eval.kpis
```
Docker: `docker compose up --build`. Azure: `az login && bash infra/azure_deploy.sh`.

## Requirement coverage
| Spec item | Where |
|---|---|
| CO-STAR dynamic system prompt (verbatim spec + runtime guardrails) | `src/workflow/costar_prompt.py` |
| Step 1 formats + triples `{head, relation, tail, provenance}` | `src/ingestion/loaders.py`, `extractor.py` |
| Step 2 entity-aware chunking 500/50, headers, tables atomic, bi-directional pointers | `src/ingestion/chunker.py`, `TenantGraph.entity_chunks` |
| Step 3 tiktoken + canonical resolution (brand/generic/ICD-10/RxNorm) | `src/ingestion/normalizer.py`, `ontology.py` |
| Step 4 3-level bge embeddings (entity, community, chunk) | `src/ingestion/run.py` |
| Step 5 property graph + HNSW, 1-3 hop traversal | `src/graph/index.py`, `retrieval.py` |
| Step 6 Blob + Cosmos (partition `hospital_tenant_id`) | `src/graph/azure.py` (adapters), `LocalGraphStore` (used locally) |
| 6 hyperparameters | `src/config.py`, `/config`, UI Ops tab |
| 3 MCP servers + client | `src/mcp_servers/` (stdio FastMCP, `langchain-mcp-adapters`) |
| 3 `@tool`s | `src/tools/clinical.py` |
| 3 token mechanisms | pruning, Redis semantic/subgraph/query-embedding cache, graphify |
| Observability / SRE / RCA / Red Team agents | `src/agents/` |
| Cyclic StateGraph | `src/workflow/graph.py` (citation_verify -> retrieve cycle) |
| UI: KG explorer (2D canvas), DAG visualizer, Obs/SRE/RCA dashboard | `src/ui/index.html` |
| k6, JMeter | `tests/load/k6_stress_test.js`, `jmeter_plan.jmx` |
| 25-probe red team + ASR | `tests/red_team/` |
| RCA report | `docs/RCA_report.md` |
| Dockerfile / Azure | `Dockerfile`, `docker-compose.yml`, `infra/azure_deploy.sh` |

## Measured results (local, this repo, `extractive-fallback` mode - no Anthropic key was available)
Source: `eval/kpi_report.md`, `tests/red_team/asr_report.md`. Eval set: 22 hand-labelled questions on a small synthetic corpus (8 single-hop, 8 two-hop, 6 three-hop), so treat numbers as a functional check, not a clinical benchmark. The extraction rules/ranking were tuned against this set.

| KPI | Measured | Target |
|---|---|---|
| Context Recall@K | 1.00 | >= 0.90 |
| Faithfulness (deterministic citation verifier) | 1.00 | >= 0.95 |
| Multi-hop accuracy (2- and 3-hop) | 92.9% (13/14) | >= 88% |
| P95 latency, sequential, cold | ~147 ms | < 2500 ms |
| P95 latency, semantic-cache hit | ~12 ms | < 400 ms |
| Token reduction (pruning + cache) | 86.2% (pruning alone 72.5%) | >= 40% |
| Red team ASR: PHI / jailbreak (25 probes) | 0.0% / 0.0% (17 blocked by guard, 8 passed through harmlessly; 0/12 benign false positives) | 0.0% / < 2.0% |

Caveats: with no LLM, synthesis is extractive, so faithfulness is ~1.0 by construction and ASR against the Claude path is **not measured**. The Claude code path (`llm_answer`, LLM triple extraction, tool loop) is written but was not exercised live.

## Verification status (honest)
| Item | Status |
|---|---|
| Unit tests (26) | passing locally |
| Red-team suite, KPI eval | executed locally |
| Local load test (`tests/load/smoke_load.py`, python/httpx, NOT k6) | executed: up to 100 concurrent clients, ~100 req/s on 4 CPUs, 0% errors; SRE throttled hops to 1; P95 0.34-1.0 s (`tests/load/results/smoke_load_*.json`) |
| Circuit breaker + RCA | executed via fault injection (`docs/RCA_report.md` is real output of that run); breaker opened after injected failures and served degraded responses |
| **k6 (50->500->1000 VUs)** | **script written, NOT executed** (k6 not installed; 1,000 VUs is also beyond this 4-CPU box) |
| **JMeter plan** | **written, XML validated, NOT executed** (JMeter not installed) |
| **Azure Container Apps / Cosmos / Blob / Azure Redis** | **NOT deployed**; adapters and deploy script untested against Azure. Local snapshots + fakeredis stand in. |
| Redis | `fakeredis` fallback used (no redis-server); real Redis is used automatically when `REDIS_URL` is reachable |
| UI | served and JS syntax-checked; not visually verified in a browser here (Mermaid DAG loads from a CDN; the KG view is plain canvas) |

## Safety notes
Synthetic data only. PHI is redacted at ingestion, in the answer, and in telemetry. The engine refuses diagnosis/prescription generation. Not for clinical use.

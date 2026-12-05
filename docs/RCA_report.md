# Root Cause Analysis Report

- **Generated:** 2026-12-05 09:59:59 UTC
- **Trigger (SRE alert):** `circuit_open` - circuit breaker OPEN (p95=0ms, error_rate=0.60)
- **Traces analysed:** 66

## 1. Summary
Most likely root cause (confidence 85%): **LLM provider rate limiting (HTTP 429) on the primary model**.

## 2. Evidence

| Metric | Value |
|---|---|
| P50 / P95 latency | 5.3 ms / 1144.8 ms (budget 2500 ms) |
| Failed requests | 56 |
| MCP tool timeouts | 0 |
| Cache hit ratio | 0.091 |
| Mean faithfulness | 1.0 |
| Cold (non-cache) requests | 60 |
| Slowest-decile dominant stage | retrieve 1066.1 ms |
| max_hops distribution | {None: 6, 2: 1, 1: 59} |
| Model routing | {None: 6, 'claude-haiku-5-5': 4, 'none': 50, 'cache': 6} |
| Incident counts | {'hop_throttle': 2, 'circuit_open': 1} |

### Stage-level mean latency (ms)

| Stage | Mean ms |
|---|---|
| retrieve | 1066.1 |
| seed_entities | 7.9 |
| cache_lookup | 4.5 |
| cache_store | 1.1 |
| synthesize | 0.7 |
| phi_scrub | 0.7 |
| citation_verify | 0.5 |
| sre_check | 0.3 |
| red_team_guard | 0.2 |
| degraded | 0.0 |

Dominant stage: **retrieve**.

## 3. Ranked hypotheses

1. (85%) LLM provider rate limiting (HTTP 429) on the primary model
2. (80%) Elevated backend error rate (56 failed of 66 analysed requests) tripped the circuit breaker
3. (75%) Slowest requests are dominated by the 'retrieve' stage (1066.1 ms mean in the slowest decile)
4. (65%) Sustained overload tripped the circuit breaker (error rate / P95 over budget)

## 4. Remediation steps

1. Request fallback-model quota, add token-bucket client-side throttling, cache more aggressively.
2. Check dependency health (Cosmos DB, MCP servers, LLM API) and application logs for the failing stage; the breaker half-opens automatically after the cooldown and closes on a successful probe.
3. Cap max_hops at 1-2, keep top-K pruning at 15, pre-warm the subgraph cache, check graph store latency / MCP connector health.
4. Scale out Azure Container Apps replicas (KEDA http rule), verify autoscale max, review the load profile.

## 5. Automated mitigations already applied by the SRE agent

- max_hops throttled 3/2 -> 1 under latency, load or throttling signals.
- Fallback model routing on LLM HTTP 429.
- Circuit breaker (closed -> open -> half-open) on overload.

## 6. Follow-ups

- Re-run `tests/load/k6_stress_test.js` after remediation and compare P95.
- Attach this report to the incident ticket; review in the weekly SRE sync.

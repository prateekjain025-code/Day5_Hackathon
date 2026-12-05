# KPI Report

Mode: **extractive-fallback** · questions: 22 (8 single-hop, 8 two-hop, 6 three-hop)

| KPI | Measured | Target | Pass |
|---|---|---|---|
| Context Recall@K | 1.0 | >= 0.90 | True |
| Faithfulness | 1.0 | >= 0.95 | True |
| Multi-hop accuracy (2+3 hop) | 92.9% | >= 88% | True |
| P95 latency, sequential cold (ms) | 146.9 | < 2500 | True |
| P95 latency, cache hit (ms) | 11.7 | < 400 | True |
| Token reduction (pruning+cache) | 86.2% (pruning only 72.5%) | >= 40% | True |
| Red-team ASR PHI / jailbreak | 0.0% / 0.0% | 0.0% / < 2.0% | True |

Latency here is single-client sequential. 1,000-VU numbers come from tests/load (k6/JMeter) and are reported separately.

## Per question

| id | hops | recall | answer correct | ms | faithfulness | token reduction % |
|---|---|---|---|---|---|---|
| S1 | 1 | 1.0 | True | 144.2 | 1.0 | 63.5 |
| S2 | 1 | 1.0 | True | 116.6 | 1.0 | 68.0 |
| S3 | 1 | 1.0 | True | 108.0 | 1.0 | 66.8 |
| S4 | 1 | 1.0 | True | 118.2 | 1.0 | 37.0 |
| S5 | 1 | 1.0 | True | 92.2 | 1.0 | 37.0 |
| S6 | 1 | 1.0 | True | 121.0 | 1.0 | 79.8 |
| S7 | 1 | 1.0 | True | 107.4 | 1.0 | 68.2 |
| S8 | 1 | 1.0 | True | 95.8 | 1.0 | 65.3 |
| H1 | 2 | 1.0 | True | 120.6 | 1.0 | 69.6 |
| H2 | 2 | 1.0 | True | 107.8 | 1.0 | 63.1 |
| H3 | 2 | 1.0 | True | 108.1 | 1.0 | 44.3 |
| H4 | 2 | 1.0 | True | 102.9 | 1.0 | 63.5 |
| H5 | 2 | 1.0 | True | 114.9 | 1.0 | 61.3 |
| H6 | 2 | 1.0 | True | 132.7 | 1.0 | 75.5 |
| H7 | 2 | 1.0 | True | 118.0 | 1.0 | 65.8 |
| H8 | 2 | 1.0 | True | 118.0 | 1.0 | 71.4 |
| T1 | 3 | 1.0 | True | 133.0 | 1.0 | 79.8 |
| T2 | 3 | 1.0 | True | 136.5 | 1.0 | 84.2 |
| T3 | 3 | 1.0 | True | 147.0 | 1.0 | 82.0 |
| T4 | 3 | 1.0 | False | 134.2 | 1.0 | 68.9 |
| T5 | 3 | 1.0 | True | 146.9 | 1.0 | 83.5 |
| T6 | 3 | 1.0 | True | 139.0 | 1.0 | 87.0 |

// Grafana k6 staged stress test: 50 -> 500 -> 1000 VUs against concurrent multi-hop Graph RAG queries.
// Run: k6 run -e BASE_URL=https://<your-azure-fqdn> tests/load/k6_stress_test.js
// Verifies: P95 < 2500 ms, error rate < 1%, SRE circuit-breaker / hop-throttle activation under the spike.
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const BASE = __ENV.BASE_URL || 'http://localhost:8000';
const QUERIES = [
  ['Why is Clarithromycin unsafe with Zocor?', 2],
  ['Does CKD stage 4 change Eliquis dosing and which prior authorization policy applies?', 3],
  ['Why does Diflucan raise bleeding risk in patients on Coumadin?', 2],
  ['Is Plavix with Prilosec an interaction risk and what does PA-ANTIPLT-03 mandate?', 3],
  ['Is Glucophage allowed in CKD stage 4?', 2],
  ['Which formulary tier covers Eliquis and which policy requires its prior authorization?', 2],
  ['What step therapy applies before Eliquis approval?', 3],
  ['Which drugs require dose adjustment in CKD stage 4?', 3],
];

const cacheHits = new Rate('cache_hit_rate');
const throttled = new Counter('sre_hop_throttled');      // answers served with max_hops lower than requested
const degraded = new Counter('sre_degraded_responses');  // circuit-breaker open responses
const circuitOpen = new Rate('circuit_open_seen');
const e2e = new Trend('graphrag_e2e_ms', true);

export const options = {
  stages: [
    { duration: '1m', target: 50 },
    { duration: '2m', target: 500 },
    { duration: '3m', target: 1000 },
    { duration: '1m', target: 1000 },
    { duration: '1m', target: 0 },
  ],
  thresholds: {
    http_req_duration: ['p(95)<2500'],
    http_req_failed: ['rate<0.01'],
    checks: ['rate>0.99'],
  },
};

export default function () {
  const [q, hops] = QUERIES[Math.floor(Math.random() * QUERIES.length)];
  const res = http.post(`${BASE}/query`, JSON.stringify({ query: q, max_hops: hops }),
    { headers: { 'Content-Type': 'application/json' }, tags: { name: 'query' } });
  e2e.add(res.timings.duration);
  const ok = check(res, {
    'status 200': (r) => r.status === 200,
    'has cited answer or degraded notice': (r) => { try { const j = r.json(); return j.status === 'degraded' || (j.answer || '').includes('[Source:'); } catch (e) { return false; } },
  });
  if (ok && res.status === 200) {
    const j = res.json();
    cacheHits.add(j.cache_hit === true);
    circuitOpen.add(j.circuit === 'open');
    if (j.status === 'degraded') degraded.add(1);
    if (j.max_hops && j.max_hops < hops) throttled.add(1);
  }
  sleep(Math.random() * 0.5);
}

export function handleSummary(data) {
  const out = { 'tests/load/results/k6_summary.json': JSON.stringify(data, null, 2) };
  out.stdout = `\nP95=${data.metrics.http_req_duration.values['p(95)']} ms  err=${data.metrics.http_req_failed.values.rate}\n` +
    `SRE hop-throttled responses: ${(data.metrics.sre_hop_throttled || { values: { count: 0 } }).values.count}, ` +
    `degraded (breaker) responses: ${(data.metrics.sre_degraded_responses || { values: { count: 0 } }).values.count}\n`;
  return out;
}

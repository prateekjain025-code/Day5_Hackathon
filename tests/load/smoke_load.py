"""Python load driver used when k6/JMeter are not installed. NOT a substitute for the k6/JMeter runs -
it is a smaller, honestly-labelled staged test against the same /query endpoint.
  python tests/load/smoke_load.py --base http://localhost:8000 --stages 5:20,25:30,60:30 [--inject-fault]"""
import argparse, asyncio, csv, json, random, statistics, time
from pathlib import Path
import httpx

Q = [(r["query"], int(r["max_hops"])) for r in csv.DictReader(open(Path(__file__).parent / "queries.csv"))]


async def worker(client, base, stop, out, vary):
    while time.time() < stop:
        q, h = random.choice(Q)
        if vary:  # defeat the semantic cache so the load hits graph traversal, not just Redis
            q = q + " " + random.choice(["(CKD patient)", "(inpatient)", "(outpatient)", "(audit)", "(renewal)", ""])
        t = time.perf_counter()
        try:
            r = await client.post(f"{base}/query", json={"query": q, "max_hops": h}, timeout=30)
            j = r.json() if r.status_code == 200 else {}
            out.append(((time.perf_counter() - t) * 1000, r.status_code, j))
        except Exception:
            out.append(((time.perf_counter() - t) * 1000, 0, {}))
        await asyncio.sleep(random.random() * 0.2)


async def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--stages", default="5:20,25:30,60:30"); ap.add_argument("--inject-fault", action="store_true")
    ap.add_argument("--no-vary", action="store_true"); a = ap.parse_args()
    results = []
    async with httpx.AsyncClient(limits=httpx.Limits(max_connections=500)) as c:
        for si, st in enumerate(a.stages.split(",")):
            vus, secs = map(int, st.split(":")); out = []; stop = time.time() + secs
            if a.inject_fault and si == len(a.stages.split(",")) - 1:
                await c.post(f"{a.base}/admin/fault", json={"latency_ms": 1500, "cosmos_throttle": True, "rate_limit": True})
            await asyncio.gather(*[worker(c, a.base, stop, out, not a.no_vary) for _ in range(vus)])
            lat = sorted(x[0] for x in out); ok = [x for x in out if x[1] == 200]
            def p(q): return round(lat[min(len(lat) - 1, int(q * len(lat)))], 1) if lat else None
            circ = {}; [circ.__setitem__(x[2].get("circuit"), circ.get(x[2].get("circuit"), 0) + 1) for x in ok]
            results.append({"vus": vus, "seconds": secs, "requests": len(out), "rps": round(len(out) / secs, 1),
                            "error_rate_pct": round(100 * (1 - len(ok) / max(len(out), 1)), 2), "p50_ms": p(.5), "p95_ms": p(.95), "p99_ms": p(.99),
                            "cache_hit_pct": round(100 * sum(1 for x in ok if x[2].get("cache_hit")) / max(len(ok), 1), 1),
                            "hop_throttled": sum(1 for x in ok if x[2].get("sre_reasons")), "degraded": sum(1 for x in ok if x[2].get("status") == "degraded"),
                            "circuit_states": circ})
            print(results[-1])
        if a.inject_fault:
            await c.post(f"{a.base}/admin/reset?flush_cache=true")
        m = (await c.get(f"{a.base}/metrics")).json()
    rep = {"tool": "python-httpx smoke driver (NOT k6/JMeter)", "target": a.base, "generated": time.time(), "stages": results,
           "server_side": {"sre": m["sre"], "cache": m["cache"], "tokens": m["tokens"]}}
    Path(__file__).parent.joinpath("results").mkdir(exist_ok=True)
    Path(__file__).parent.joinpath("results", "smoke_load_report.json").write_text(json.dumps(rep, indent=2))


asyncio.run(main())

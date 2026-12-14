"""python evaluation/run_eval.py  -> requirement coverage, deadline accuracy, latency, cost. (Extraction stage only.)"""
import asyncio, csv, json, os, statistics, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scope import agents, config, llm
from scope.pipeline import chunk_transcript, merge_extractions


async def main():
    cases = json.load(open(os.path.join(os.path.dirname(__file__), "cases.json")))
    rows, lat = [], []
    for c in cases:
        t0 = time.time()
        outs = [await agents.analyst(ch, []) for ch in chunk_transcript(c["transcript"])]
        merged, oq, cons = merge_extractions(outs, set())
        blob = " ".join(m["title"] + " " + m["description"] for m in merged.values()).lower()
        hit = [k for k in c["expected_keywords"] if k in blob]
        dl_ok = (c["expected_deadline"] is None) or (cons["deadline"] and c["expected_deadline"].split()[0].lower() in cons["deadline"].lower())
        ms = int((time.time() - t0) * 1000); lat.append(ms)
        rows.append({"case_id": c["id"], "model": "MOCK" if config.MOCK else config.SMART_MODEL, "coverage": f"{len(hit)}/{len(c['expected_keywords'])}",
                     "deadline_ok": bool(dl_ok), "passed": len(hit) == len(c["expected_keywords"]) and bool(dl_ok), "latency_ms": ms})
    with open(os.path.join(os.path.dirname(__file__), "results.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"passed {sum(r['passed'] for r in rows)}/{len(rows)} median {statistics.median(lat)} ms cost ${llm.USAGE['cost_usd']:.4f} model={rows[0]['model']}")
    for r in rows:
        if not r["passed"]: print("FAIL", r)

asyncio.run(main())

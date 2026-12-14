"""Run: python -m kb.evaluate  -> prints + writes evaluation/results.csv.
Measures retrieval hit@3, answer status correctness (answer vs abstain), latency and cost."""
import asyncio
import csv
import json
import statistics
from . import config, db, llm
from .answer import answer_question
from .retrieve import index
from .ingest import load_samples


async def main() -> None:
    if not db.q("SELECT 1 FROM chunks LIMIT 1"):
        load_samples(config.TASK / "data" / "samples.json")
    cases = json.load(open(config.TASK / "kb" / "eval_cases.json"))
    rows, lat = [], []
    for c in cases:
        r = await answer_question(c["question"], escalate=False)
        urls = [s["url"] for s in r["sources"]]
        if c["should_abstain"]:
            ok = r["status"] == "insufficient_evidence"
        else:
            ok = r["status"] == "answered" and c["expected_url"] in urls[:3]
        lat.append(r["latency_ms"])
        rows.append({"case_id": c["id"], "model": "MOCK" if config.MOCK else config.SMART_MODEL, "question": c["question"],
                     "expected": "ABSTAIN" if c["should_abstain"] else c["expected_url"], "actual_status": r["status"],
                     "actual_sources": ";".join(urls[:3]), "passed": ok, "latency_ms": r["latency_ms"]})
    out = config.TASK / "evaluation_results.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    p = sum(r["passed"] for r in rows)
    print(f"passed {p}/{len(rows)}  median latency {statistics.median(lat)} ms  cost ${llm.USAGE['cost_usd']:.4f}  "
          f"({'MOCK mode - add an API key for real answer quality' if config.MOCK else config.SMART_MODEL})")
    for r in rows:
        if not r["passed"]:
            print("FAIL", r["case_id"], r["question"], r["actual_status"], r["actual_sources"])
    print("results ->", out)


if __name__ == "__main__":
    asyncio.run(main())

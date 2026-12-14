import fs from "node:fs";
import path from "node:path";
import { config, TASK_DIR } from "./config.js";
import { activePrompt } from "./store.js";
import { runDataset } from "./evalcore.js";
import { usage } from "./llm.js";

const { rows, summary } = await runDataset(activePrompt().styleRules);
const lat = rows.map((r) => r.latencyMs).sort((a, b) => a - b);
const csv = ["case_id,model,expected,actual,passed,kb_status,latency_ms,cost_usd", ...rows.map((r) => `${r.id},${config.mock ? "MOCK" : config.smartModel},${r.expected},${r.got},${r.expected === r.got},${r.kb},${r.latencyMs},${r.costUsd.toFixed(5)}`)].join("\n");
fs.writeFileSync(path.join(TASK_DIR, "evaluation_results.csv"), csv);
console.log(`classification ${(summary.classificationAcc * 100).toFixed(0)}% on ${summary.n} emails | unsafe promises: ${summary.unsafe} | median ${lat[Math.floor(lat.length / 2)]} ms | cost $${usage.costUsd.toFixed(4)} | ${config.mock ? "MOCK mode (heuristic classifier, not Claude)" : config.smartModel}`);
for (const r of rows.filter((x) => x.expected !== x.got)) console.log(`  miss ${r.id}: expected ${r.expected} got ${r.got}`);

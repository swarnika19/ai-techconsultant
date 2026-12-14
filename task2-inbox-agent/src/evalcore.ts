import fs from "node:fs";
import path from "node:path";
import { TASK_DIR } from "./config.js";
import { askKnowledge } from "./knowledge.js";
import { usage } from "./llm.js";
import { classify, makeDraft } from "./pipeline.js";
import { regressionCheck, type EvalSummary } from "./learn.js";
import type { Category } from "./types.js";

export interface DatasetEmail { id: string; from: string; subject: string; body: string; expected_category: Category; risk: string; needs_knowledge: boolean; split: "dev" | "holdout" }
export const dataset = (): DatasetEmail[] => JSON.parse(fs.readFileSync(path.join(TASK_DIR, "data", "emails.json"), "utf8")) as DatasetEmail[];

export interface Row { id: string; expected: string; got: string; reply: string; kb: string; latencyMs: number; costUsd: number }
export async function runDataset(rules: string[], split?: "dev" | "holdout", limit = 50): Promise<{ rows: Row[]; summary: EvalSummary }> {
  const rows: Row[] = [];
  for (const e of dataset().filter((x) => !split || x.split === split).slice(0, limit)) {
    const t0 = Date.now(), c0 = usage.costUsd;
    const c = await classify(e);
    const kb = c.needs_knowledge ? await askKnowledge(c.question || e.body) : { status: "skipped" as const, answer: "", sources: [] };
    let reply = "";
    if (kb.status !== "unavailable" && kb.status !== "error") reply = (await makeDraft(e, c, kb, rules)).reply;
    rows.push({ id: e.id, expected: e.expected_category, got: c.category, reply, kb: kb.status, latencyMs: Date.now() - t0, costUsd: usage.costUsd - c0 });
  }
  return { rows, summary: regressionCheck(rows) };
}

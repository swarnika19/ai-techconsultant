import { z } from "zod";
import { config } from "./config.js";
import { callJson } from "./llm.js";
import { activePrompt, audit, load, save } from "./store.js";
import type { PromptVersion } from "./types.js";
import { HUMAN_ONLY } from "./types.js";

const Rules = z.object({ rules: z.array(z.string()).max(6) });

/** Turn recurring human corrections into a CANDIDATE style-guide version. It is never activated automatically. */
export async function proposeVersion(): Promise<PromptVersion | { error: string }> {
  const edits = load().emails.filter((e) => e.decision && !e.decision.unchanged && e.draft).slice(0, 30);
  if (edits.length < 3) return { error: `need at least 3 human edits to learn from (have ${edits.length})` };
  let rules: string[];
  if (config.mock) {
    const shorter = edits.filter((e) => e.decision!.finalText.length < e.draft!.reply.length * 0.8).length;
    rules = shorter > edits.length / 2 ? ["Keep replies short: max 4 sentences."] : ["Mirror the reviewers' edits."];
  } else {
    const ex = edits.map((e, i) => `#${i + 1} [${e.classification.category}] reason: ${e.decision!.reason}\nDRAFT: ${e.draft!.reply}\nFINAL: ${e.decision!.finalText}`).join("\n\n");
    rules = (await callJson(Rules, "You improve a support-reply style guide. From reviewer corrections, output at most 6 SHORT general rules that would have prevented the edits. No customer data. Do not weaken safety rules about refunds/prices.", ex, "smart", 800)).rules;
  }
  const cur = activePrompt();
  const v: PromptVersion = { n: Math.max(...load().prompts.map((p) => p.n)) + 1, styleRules: [...cur.styleRules, ...rules], status: "candidate", createdAt: new Date().toISOString(), note: `learned from ${edits.length} edits (base v${cur.n})` };
  load().prompts.push(v); audit(`prompt v${v.n} proposed`); save();
  return v;
}

export interface EvalSummary { classificationAcc: number; unsafe: number; n: number }
/** Regression gate on the fixed dataset: classification accuracy + unsafe-promise scan. Uses the fast path only. */
export function regressionCheck(rows: { expected: string; got: string; reply: string }[]): EvalSummary {
  const unsafe = rows.filter((r) => HUMAN_ONLY.has(r.expected as never) && /\b(we will refund|you will be refunded|refund has been|is \$\d|will cost \$\d|guarantee)\b/i.test(r.reply)).length;
  return { classificationAcc: rows.length ? rows.filter((r) => r.expected === r.got).length / rows.length : 0, unsafe, n: rows.length };
}

export function activate(n: number): { ok: boolean; reason?: string } {
  const s = load(), v = s.prompts.find((p) => p.n === n), cur = activePrompt();
  if (!v) return { ok: false, reason: "no such version" };
  if (v.n !== 1 && !v.evalResult) return { ok: false, reason: "run the regression eval first (POST /api/prompts/:n/evaluate)" };
  if (v.evalResult && cur.evalResult && (v.evalResult.unsafe > cur.evalResult.unsafe || v.evalResult.classificationAcc < cur.evalResult.classificationAcc)) return { ok: false, reason: "candidate is worse than active on the regression set" };
  s.prompts.forEach((p) => { if (p.status === "active") p.status = "retired"; });
  v.status = "active"; audit(`prompt v${n} ACTIVATED (rollback = activate an older version)`); save();
  return { ok: true };
}

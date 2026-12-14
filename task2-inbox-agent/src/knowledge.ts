import { config } from "./config.js";
import type { KbInfo } from "./types.js";

/** Typed client for the Task 1 API. Never imports Task 1 code. */
export async function askKnowledge(question: string, context = ""): Promise<KbInfo> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (config.kbKey) headers["X-API-Key"] = config.kbKey;
  let lastError = "";
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const r = await fetch(`${config.kbUrl}/query`, {
        method: "POST", headers, signal: AbortSignal.timeout(180_000),
        body: JSON.stringify({ question: question.slice(0, 1900), context: context.slice(0, 3000) }),
      });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const d = (await r.json()) as { status: string; answer: string; error?: string; sources: { title: string; url: string; relevance?: number }[] };
      if (d.status === "error") return { status: "error", answer: "", sources: [], error: d.error ?? "knowledge service AI error" };
      const status = d.status === "answered" ? "answered" : "insufficient_evidence";
      return { status, answer: d.answer, sources: d.sources ?? [] };
    } catch (e) {
      lastError = String(e).slice(0, 200);
      await new Promise((res) => setTimeout(res, 1000));
    }
  }
  return { status: "unavailable", answer: "", sources: [], error: lastError };
}
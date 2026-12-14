import type { z } from "zod";
import { config } from "./config.js";

export const usage = { calls: 0, inputTokens: 0, outputTokens: 0, costUsd: 0 };
let lastCall = 0;
let chain: Promise<void> = Promise.resolve();
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Free tiers allow ~10-15 requests/minute: space calls out (serialised) instead of failing. */
function throttle(): Promise<void> {
  const next = chain.then(async () => {
    const wait = 60_000 / Math.max(config.rpm, 1) - (Date.now() - lastCall);
    if (wait > 0) await sleep(wait);
    lastCall = Date.now();
  });
  chain = next.catch(() => undefined);
  return next;
}

async function chat(system: string, user: string, tier: "fast" | "smart", maxTokens: number): Promise<string> {
  const model = tier === "fast" ? config.fastModel : config.smartModel;
  const anthropic = config.provider === "anthropic";
  const url = anthropic ? `${config.baseUrl}/v1/messages` : `${config.baseUrl.replace(/\/$/, "")}/chat/completions`;
  const headers: Record<string, string> = anthropic
    ? { "x-api-key": config.apiKey, "anthropic-version": "2023-06-01", "content-type": "application/json" }
    : { Authorization: `Bearer ${config.apiKey}`, "content-type": "application/json" };
  const body: Record<string, unknown> = anthropic
    ? { model, max_tokens: maxTokens, system, messages: [{ role: "user", content: user }] }
    : { model, temperature: 0.2, max_tokens: maxTokens * (config.provider === "gemini" ? 3 : 1), messages: [{ role: "system", content: system }, { role: "user", content: user }] };
  if (config.provider === "gemini") body["reasoning_effort"] = "low";
  let last = "unknown";
  for (let attempt = 0; attempt < 3; attempt++) {
    await throttle();
    try {
      const r = await fetch(url, { method: "POST", headers, body: JSON.stringify(body), signal: AbortSignal.timeout(60_000) });
      if (r.ok) {
        const d = (await r.json()) as { choices?: { message?: { content?: string } }[]; content?: { type: string; text?: string }[]; usage?: Record<string, number> };
        const tin = d.usage?.prompt_tokens ?? d.usage?.input_tokens ?? 0, tout = d.usage?.completion_tokens ?? d.usage?.output_tokens ?? 0;
        const [pin, pout] = config.prices[tier];
        usage.calls++; usage.inputTokens += tin; usage.outputTokens += tout; usage.costUsd += (tin * pin + tout * pout) / 1e6;
        return anthropic ? (d.content ?? []).map((b) => b.text ?? "").join("") : d.choices?.[0]?.message?.content ?? "";
      }
      const text = await r.text();
      last = `HTTP ${r.status}: ${text.slice(0, 200)}`;
      if (r.status === 400 && /reasoning/i.test(text) && "reasoning_effort" in body) { delete body["reasoning_effort"]; continue; }
      if (![429, 500, 502, 503, 504].includes(r.status)) break;
      await sleep(Math.min(Math.max(Number(r.headers.get("retry-after") ?? 0) * 1000, 5000 * (attempt + 1)), 30_000));
    } catch (e) { last = String(e).slice(0, 200); await sleep(2000); }
  }
  throw new Error(`LLM call failed (${config.provider}): ${last}`);
}

export async function callJson<T>(schema: z.ZodType<T>, system: string, user: string, tier: "fast" | "smart", maxTokens = 1200): Promise<T> {
  if (config.mock) throw new Error("callJson used in MOCK mode");
  let err = "";
  for (let attempt = 0; attempt < 2; attempt++) {
    const text = await chat(system + "\nReturn ONLY one JSON object, no markdown.", user + (err ? `\n\nYour previous output was invalid: ${err}` : ""), tier, maxTokens);
    try {
      const m = /\{[\s\S]*\}/.exec(text);
      if (!m) throw new Error("no JSON found");
      return schema.parse(JSON.parse(m[0]));
    } catch (e) { err = String(e).slice(0, 300); }
  }
  throw new Error("model returned invalid JSON twice: " + err);
}
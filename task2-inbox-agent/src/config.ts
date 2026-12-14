import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
export const TASK_DIR = path.resolve(here, "..");
const envFile = path.resolve(TASK_DIR, "..", ".env");
if (fs.existsSync(envFile)) {
  for (const line of fs.readFileSync(envFile, "utf8").split(/\r?\n/)) {
    const m = /^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$/.exec(line);
    if (m && m[1] && m[2] && !process.env[m[1]]) process.env[m[1]] = m[2].replace(/^["']|["']$/g, "");
  }
}
const DEFAULTS: Record<string, { base: string; fast: string; smart: string; rpm: number }> = {
  gemini: { base: "https://generativelanguage.googleapis.com/v1beta/openai", fast: "gemini-2.5-flash-lite", smart: "gemini-2.5-flash-lite", rpm: 12 },
  groq: { base: "https://api.groq.com/openai/v1", fast: "llama-3.1-8b-instant", smart: "llama-3.3-70b-versatile", rpm: 25 },
  openrouter: { base: "https://openrouter.ai/api/v1", fast: "meta-llama/llama-3.3-70b-instruct:free", smart: "meta-llama/llama-3.3-70b-instruct:free", rpm: 15 },
  ollama: { base: "http://localhost:11434/v1", fast: "llama3.2", smart: "llama3.2", rpm: 600 },
  anthropic: { base: "https://api.anthropic.com", fast: "claude-haiku-5-5", smart: "claude-sonnet-5-5", rpm: 50 },
};
const provider = (process.env.LLM_PROVIDER ?? "gemini").toLowerCase();
const d = DEFAULTS[provider] ?? DEFAULTS["gemini"]!;
const apiKey = process.env.LLM_API_KEY || (provider === "anthropic" ? process.env.ANTHROPIC_API_KEY ?? "" : "") || (provider === "ollama" ? "ollama" : "");
export const config = {
  provider,
  baseUrl: process.env.LLM_BASE_URL ?? d.base,
  apiKey,
  mock: process.env.MOCK_LLM === "1" || !apiKey,
  fastModel: process.env.FAST_MODEL ?? d.fast,
  smartModel: process.env.SMART_MODEL ?? d.smart,
  rpm: Number(process.env.LLM_RPM ?? d.rpm),
  kbUrl: process.env.KB_URL ?? "http://127.0.0.1:8001",
  kbKey: process.env.KB_API_KEY ?? "",
  port: Number(process.env.INBOX_PORT ?? 8002),
  storeFile: process.env.INBOX_STORE ?? path.join(TASK_DIR, "data", "store.json"),
  streakNeeded: 20,
  // USD per million tokens (input, output). Free providers cost 0; Anthropic values are PLACEHOLDERS.
  prices: (provider === "anthropic" ? { fast: [1, 5], smart: [3, 15] } : { fast: [0, 0], smart: [0, 0] }) as Record<"fast" | "smart", [number, number]>,
};

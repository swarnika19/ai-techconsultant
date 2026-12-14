import fs from "node:fs";
import path from "node:path";
import { config } from "./config.js";
import type { Store } from "./types.js";

let cache: Store | null = null;
const fresh = (): Store => ({
  emails: [], categoryState: {}, audit: [],
  prompts: [{ n: 1, styleRules: ["Be warm, clear and concise.", "Use short paragraphs and numbered steps for instructions."], status: "active", createdAt: new Date().toISOString(), note: "initial" }],
});
export function load(): Store {
  if (cache) return cache;
  cache = fs.existsSync(config.storeFile) ? (JSON.parse(fs.readFileSync(config.storeFile, "utf8")) as Store) : fresh();
  return cache;
}
export function save(): void {
  const s = load();
  fs.mkdirSync(path.dirname(config.storeFile), { recursive: true });
  const tmp = config.storeFile + ".tmp";
  fs.writeFileSync(tmp, JSON.stringify(s, null, 1));
  fs.renameSync(tmp, config.storeFile);
}
export function audit(event: string): void { load().audit.push({ at: new Date().toISOString(), event }); }
export function resetForTests(): void { cache = fresh(); }
export const activePrompt = () => load().prompts.find((p) => p.status === "active") ?? load().prompts[0]!;

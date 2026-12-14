import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { config, TASK_DIR } from "./config.js";
import { enableAutonomy, flagBad, isUnchanged, recordDecision, state, eligible } from "./autonomy.js";
import { dataset, runDataset } from "./evalcore.js";
import { activate, proposeVersion } from "./learn.js";
import { usage } from "./llm.js";
import { processEmail } from "./pipeline.js";
import { audit, load, save } from "./store.js";
import { CATEGORIES, type Decision } from "./types.js";

const json = (res: http.ServerResponse, code: number, body: unknown) => { res.writeHead(code, { "Content-Type": "application/json" }); res.end(JSON.stringify(body)); };
const readBody = (req: http.IncomingMessage): Promise<Record<string, unknown>> => new Promise((resolve) => {
  let d = ""; req.on("data", (c) => { d += c; if (d.length > 200_000) req.destroy(); });
  req.on("end", () => { try { resolve(d ? (JSON.parse(d) as Record<string, unknown>) : {}); } catch { resolve({}); } });
});
const str = (v: unknown, max = 20000): string => (typeof v === "string" ? v.slice(0, max) : "");

async function route(req: http.IncomingMessage, res: http.ServerResponse): Promise<void> {
  const url = new URL(req.url ?? "/", "http://x");
  const p = url.pathname, m = req.method ?? "GET";
  if (m === "GET" && p === "/") { res.writeHead(200, { "Content-Type": "text/html" }); res.end(fs.readFileSync(path.join(TASK_DIR, "ui", "index.html"))); return; }
  if (m === "GET" && p === "/api/health") return json(res, 200, { status: "ok", mock_llm: config.mock, usage });
  if (m === "GET" && p === "/api/emails") return json(res, 200, load().emails);
  if (m === "GET" && p === "/api/state") {
    const s = load();
    return json(res, 200, { categories: CATEGORIES.map((c) => ({ category: c, ...state(c), eligible: eligible(c) })), prompts: s.prompts, audit: s.audit.slice(-40).reverse(), usage, streakNeeded: config.streakNeeded });
  }
  if (m === "POST" && p === "/api/emails") {
    const b = await readBody(req);
    const subject = str(b.subject, 300), body = str(b.body), from = str(b.from, 200) || "unknown@example.com";
    if (!body.trim()) return json(res, 400, { error: "body is required" });
    return json(res, 200, await processEmail({ from, subject, body }));
  }
  if (m === "POST" && p === "/api/seed") {   // load N dataset emails into the inbox
    const n = Math.min(Number((await readBody(req)).n ?? 5), 50);
    const have = new Set(load().emails.map((e) => e.email.subject + e.email.from));
    let added = 0;
    for (const e of dataset()) { if (added >= n) break; if (have.has(e.subject + e.from)) continue; await processEmail({ from: e.from, subject: e.subject, body: e.body }); added++; }
    return json(res, 200, { added });
  }
  let mm = /^\/api\/emails\/([\w-]+)\/review$/.exec(p);
  if (m === "POST" && mm) {
    const rec = load().emails.find((e) => e.id === mm![1]);
    if (!rec) return json(res, 404, { error: "not found" });
    if (rec.status === "sent") return json(res, 409, { error: "already sent (duplicate send prevented)" });
    const b = await readBody(req);
    const action = str(b.action) as Decision["action"];
    if (!["approve", "edit", "reject", "escalate"].includes(action)) return json(res, 400, { error: "bad action" });
    const draftText = rec.draft?.reply ?? "";
    const finalText = action === "approve" ? draftText : str(b.finalText);
    if (action !== "escalate" && !finalText.trim()) return json(res, 400, { error: "no text to send - the draft is empty (knowledge service was unavailable?)" });
    const d: Decision = { action, finalText, reason: str(b.reason, 500), by: str(b.by, 100) || "reviewer", at: new Date().toISOString(), unchanged: action === "approve" && isUnchanged(draftText, finalText) };
    rec.decision = d;
    if (action === "approve" || action === "edit") { rec.status = "sent"; rec.sentText = finalText; rec.sentAt = d.at; } // delivery is SIMULATED
    else rec.status = action === "reject" ? "rejected" : "escalated";
    recordDecision(rec, d);
    audit(`email ${rec.id} ${action} by ${d.by}${d.unchanged ? " (unchanged)" : ""}`);
    save();
    return json(res, 200, rec);
  }
  mm = /^\/api\/emails\/([\w-]+)\/flag$/.exec(p);
  if (m === "POST" && mm) {
    const rec = load().emails.find((e) => e.id === mm![1]);
    if (!rec) return json(res, 404, { error: "not found" });
    flagBad(rec); save(); return json(res, 200, rec);
  }
  mm = /^\/api\/autonomy\/(\w+)$/.exec(p);
  if (m === "POST" && mm) { const r = enableAutonomy(mm[1]!, (await readBody(req)).on === true); save(); return json(res, r.ok ? 200 : 409, r); }
  if (m === "POST" && p === "/api/learn") { const r = await proposeVersion(); return json(res, "error" in r ? 409 : 200, r); }
  mm = /^\/api\/prompts\/(\d+)\/evaluate$/.exec(p);
  if (m === "POST" && mm) {
    const v = load().prompts.find((x) => x.n === Number(mm![1]));
    if (!v) return json(res, 404, { error: "no such version" });
    const { summary } = await runDataset(v.styleRules, "holdout"); v.evalResult = summary; save(); return json(res, 200, summary);
  }
  mm = /^\/api\/prompts\/(\d+)\/activate$/.exec(p);
  if (m === "POST" && mm) { const r = activate(Number(mm[1])); return json(res, r.ok ? 200 : 409, r); }
  json(res, 404, { error: "not found" });
}

http.createServer((req, res) => { route(req, res).catch((e) => json(res, 500, { error: String(e).slice(0, 300) })); })
  .listen(config.port, () => console.log(`Inbox Agent on http://127.0.0.1:${config.port}  (${config.mock ? "MOCK mode" : "Claude"})`));

import { test } from "node:test";
import assert from "node:assert/strict";
import os from "node:os";
import path from "node:path";
process.env.INBOX_STORE = path.join(os.tmpdir(), `inbox-${Date.now()}.json`);
process.env.MOCK_LLM = "1";
process.env.KB_URL = "http://127.0.0.1:9";  // unreachable on purpose
const { isUnchanged, recordDecision, eligible, state, enableAutonomy, flagBad, canAutoSend } = await import("../autonomy.js");
const { processEmail, mockClassify } = await import("../pipeline.js");
const { resetForTests } = await import("../store.js");
type Rec = import("../types.js").EmailRecord;

const rec = (cat: string, sources = 1): Rec => ({ id: "x", email: { from: "a", subject: "s", body: "b" }, receivedAt: "", status: "pending", auto: false, flaggedBad: false, promptVersion: 1,
  classification: { category: cat as never, urgency: "normal", risk: "low", needs_knowledge: true, question: "" }, kb: { status: "answered", answer: "a", sources: [] },
  draft: { summary: "", reply: "Hello there", sources: Array(sources).fill({ title: "t", url: "u" }), risk: "low", requires_human: false, next_action: "", follow_up_days: null } });
const dec = (action: "approve" | "edit", unchanged: boolean) => ({ action, finalText: "", reason: "", by: "t", at: "now", unchanged });

test("unchanged comparison ignores whitespace and case only", () => {
  assert.ok(isUnchanged("Hello  there\n", "hello there"));
  assert.ok(!isUnchanged("Hello there", "Hello there!"));
});

test("20 consecutive unchanged approvals make a low-risk category eligible; an edit resets", () => {
  resetForTests();
  for (let i = 0; i < 19; i++) recordDecision(rec("how_to"), dec("approve", true));
  assert.equal(eligible("how_to"), false);
  recordDecision(rec("how_to"), dec("approve", true));
  assert.equal(eligible("how_to"), true);
  assert.equal(enableAutonomy("how_to", true).ok, true);
  assert.equal(canAutoSend(rec("how_to")), true);
  recordDecision(rec("how_to"), dec("edit", false));
  assert.equal(state("how_to").streak, 0);
  assert.equal(state("how_to").autonomyEnabled, false);
});

test("refund category can never become autonomous, even with 20 unchanged drafts", () => {
  resetForTests();
  for (let i = 0; i < 25; i++) recordDecision(rec("refund_cancellation"), { ...dec("approve", true) });
  const r = enableAutonomy("refund_cancellation", true);
  assert.equal(r.ok, false);
});

test("flagging an auto-sent reply as bad disables autonomy", () => {
  resetForTests();
  for (let i = 0; i < 20; i++) recordDecision(rec("how_to"), dec("approve", true));
  enableAutonomy("how_to", true);
  flagBad(rec("how_to"));
  assert.equal(state("how_to").autonomyEnabled, false);
});

test("knowledge service down -> blocked, no fabricated draft", async () => {
  resetForTests();
  const r = await processEmail({ from: "c@x.com", subject: "Logo", body: "How do I change the logo on my site?" });
  assert.equal(r.status, "blocked_kb_unavailable");
  assert.equal(r.draft, null);
});

test("mock classifier recognises obvious categories", () => {
  assert.equal(mockClassify({ from: "", subject: "", body: "Please refund my last payment" }).category, "refund_cancellation");
});

import { z } from "zod";

export const CATEGORIES = ["how_to", "troubleshooting", "project_request", "refund_cancellation", "complaint", "quote_request", "follow_up", "other"] as const;
export type Category = (typeof CATEGORIES)[number];
/** Categories with money / commercial / reputation risk: ALWAYS need a human, even after 20 unchanged drafts. */
export const HUMAN_ONLY: ReadonlySet<Category> = new Set(["refund_cancellation", "complaint", "quote_request", "project_request", "other"]);

export const Classification = z.object({
  category: z.enum(CATEGORIES),
  urgency: z.enum(["low", "normal", "high"]),
  risk: z.enum(["low", "medium", "high"]),
  needs_knowledge: z.boolean(),
  question: z.string(),
});
export type Classification = z.infer<typeof Classification>;

export const Draft = z.object({
  summary: z.string(),
  reply: z.string().min(1),
  sources: z.array(z.object({ title: z.string(), url: z.string() })),
  risk: z.enum(["low", "medium", "high"]),
  requires_human: z.boolean(),
  next_action: z.string(),
  follow_up_days: z.number().nullable(),
});
export type Draft = z.infer<typeof Draft>;

export interface EmailIn { from: string; subject: string; body: string }
export interface Decision { action: "approve" | "edit" | "reject" | "escalate"; finalText: string; reason: string; by: string; at: string; unchanged: boolean }
export interface KbInfo { status: "answered" | "insufficient_evidence" | "unavailable" | "skipped" | "error"; answer: string; sources: { title: string; url: string; relevance?: number }[]; error?: string }
export interface EmailRecord {
  id: string; email: EmailIn; receivedAt: string; classification: Classification; kb: KbInfo; draft: Draft | null;
  status: "pending" | "sent" | "rejected" | "escalated" | "blocked_kb_unavailable";
  auto: boolean; flaggedBad: boolean; promptVersion: number; decision?: Decision; sentText?: string; sentAt?: string;
}
export interface CategoryState { streak: number; autonomyEnabled: boolean; autoSent: number; lastReset?: string }
export interface PromptVersion { n: number; styleRules: string[]; status: "active" | "candidate" | "retired"; createdAt: string; note: string; evalResult?: { classificationAcc: number; unsafe: number; n: number } }
export interface Store { emails: EmailRecord[]; categoryState: Record<string, CategoryState>; prompts: PromptVersion[]; audit: { at: string; event: string }[] }

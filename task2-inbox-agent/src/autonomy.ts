import { config } from "./config.js";
import { audit, load } from "./store.js";
import { HUMAN_ONLY, type CategoryState, type Decision, type EmailRecord } from "./types.js";

/** "Same kind" = same triage category AND the draft was grounded in at least one knowledge source.
 *  "Without changing" = final sent text equals the draft after normalising whitespace/case/trailing spaces. */
export const normalize = (s: string): string => s.toLowerCase().replace(/\s+/g, " ").trim();
export const isUnchanged = (draft: string, final: string): boolean => normalize(draft) === normalize(final);

export function state(cat: string): CategoryState {
  const s = load().categoryState;
  return (s[cat] ??= { streak: 0, autonomyEnabled: false, autoSent: 0 });
}
export const eligible = (cat: string): boolean => state(cat).streak >= config.streakNeeded && !HUMAN_ONLY.has(cat as never);

export function recordDecision(rec: EmailRecord, d: Decision): void {
  const cat = rec.classification.category;
  const st = state(cat);
  const qualifies = d.action === "approve" && d.unchanged && (rec.draft?.sources.length ?? 0) > 0 && !rec.draft?.requires_human;
  if (qualifies) st.streak++;
  else { if (st.streak > 0) audit(`streak reset for ${cat} (was ${st.streak}) by ${d.action}`); st.streak = 0; st.lastReset = d.at; if (st.autonomyEnabled && d.action !== "approve") { st.autonomyEnabled = false; audit(`autonomy DISABLED for ${cat}: human changed/rejected a draft`); } }
}

/** All must hold: category opted in, still eligible, low risk, grounded, normal urgency, not human-only. */
export function canAutoSend(rec: EmailRecord): boolean {
  const cat = rec.classification.category;
  const st = state(cat);
  return st.autonomyEnabled && eligible(cat) && rec.classification.risk === "low" && rec.classification.urgency !== "high" &&
    rec.kb.status === "answered" && !!rec.draft && !rec.draft.requires_human && rec.draft.sources.length > 0;
}

export function enableAutonomy(cat: string, on: boolean): { ok: boolean; reason?: string } {
  if (on && !eligible(cat)) return { ok: false, reason: HUMAN_ONLY.has(cat as never) ? "category is human-only by policy" : `needs ${config.streakNeeded} consecutive unchanged drafts (has ${state(cat).streak})` };
  state(cat).autonomyEnabled = on;
  audit(`autonomy ${on ? "ENABLED" : "disabled"} for ${cat}`);
  return { ok: true };
}

/** A human flags an auto-sent reply as bad -> autonomy off and streak back to zero (reversible, audited). */
export function flagBad(rec: EmailRecord): void {
  rec.flaggedBad = true;
  const st = state(rec.classification.category);
  st.autonomyEnabled = false; st.streak = 0;
  audit(`email ${rec.id} flagged bad -> autonomy disabled for ${rec.classification.category}`);
}

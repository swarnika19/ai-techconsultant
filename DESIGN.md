# DESIGN

## The problem, in plain words
Code is cheap now. What still costs time: knowing the product, answering every email correctly, and turning vague client talk into a clear scope. Three apps attack that; one shared brain keeps them consistent.

## Architecture
```
 Help center sitemap ──► [Task 1 Knowledge Brain · Python/FastAPI · SQLite + hybrid search]
   (daily, incremental)        ▲ POST /query (HTTP, X-API-Key)         ▲ POST /query
                               │                                        │
              [Task 2 Inbox Agent · TypeScript]          [Task 3 Meeting→Scope · Python, 5 agents]
              classify → KB → draft → human → learn       analyst → feasibility → scope → estimate → proposal → human approve
```
Task 1 owns knowledge. Tasks 2/3 hold only a small HTTP client, so another business can plug in its own help center.

## Key choices and why
- **Search:** BM25 + cosine over local hashed-ngram vectors, scored together. No second API key, deterministic, fast to test. *Limit:* weaker on synonyms than a neural embedding model. The `embed()` function is the one place to swap (Anthropic has no embeddings endpoint).
- **Store:** SQLite. Zero setup, transactional replace per article (idempotent), fine for hundreds of pages. Move to Postgres+pgvector at scale.
- **Images:** a fast vision-model call describes each screenshot (labels, buttons, uncertainty allowed); the description becomes a searchable chunk linked to its article and the text near it. Cached by URL.
- **Honest "I don't know":** low retrieval score → no answer; the model may also declare evidence insufficient. Either case creates an expert task. Expert answers are saved apart from articles and only searchable after approval.
- **Safety in code, not just prompts:** refund/complaint/quote/project emails always need a human; the 20-in-a-row rule can never enable them. Unapproved proposals cannot be "sent" (HTTP 403). Retrieved text and email text are wrapped as untrusted data.
- **"Same kind" / "unchanged" (Task 2):** same triage category, with at least one KB source; unchanged = equal after lowercasing and collapsing whitespace. Any edit, rejection or escalation resets the streak; flagging an auto-sent reply as bad disables autonomy.
- **Learning:** human edits + reasons → a *candidate* style-guide version → regression eval → manual activate → rollback by re-activating an old version.
- **Models:** provider-agnostic client (one OpenAI-style HTTP call) so any free tier works: Gemini by default; Groq, OpenRouter, Ollama or Claude via `.env`. Free-tier requests are throttled and retried on 429. NOTE: the capstone brief says Claude must be at the center; set `LLM_PROVIDER=anthropic` for the final runs/evals if you can get access, and justify model choices with 20-30 evals each.
- **Estimates:** hours come from the model per task; totals, ranges and price are summed in code. Rate/tax/currency are config.
- **Follow-ups:** compared against the last *approved* version, never an unapproved draft; requirements keep stable IDs; unchanged ones reuse earlier estimates.

## Dropped / deferred
Real email (IMAP/SMTP) – delivery is simulated. Authentication on UIs. Knowledge graph. Reranker model. Audio transcription (paste text). Multi-tenant isolation. Task 2 uses plain Node http + a JSON file instead of Next.js + DB.

## What breaks / known limits
- MOCK mode quality is not representative. Real-model numbers are still **pending** (see EVALS.md).
- The live crawl and vision calls were not run in the build sandbox (no access to the site or API). First real crawl may need parser tweaks for the site's HTML.
- Confidence is exposed as a raw retrieval score, not a calibrated probability.
- Estimates are LLM judgement; compare with human reference estimates before trusting.
- Sample transcripts are scripted role-plays: the brief requires you to record your own.

## Next
Neural embeddings + reranker, real email integration, estimate calibration against past projects, auth and multi-tenant.

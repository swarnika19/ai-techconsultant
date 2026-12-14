# EVALS

**Read this first.** The numbers below come from the *MOCK* run done while building (no LLM key, no internet to the real help center). They prove the plumbing works; they say nothing about a real model's quality. Rows marked PENDING must be filled by running the commands with your key. Do not submit PENDING as results.

## How to run
`python -m kb.evaluate` (23 cases) · `npm run eval` (50 emails) · `python evaluation/run_eval.py` (20 transcripts). Each writes a CSV with per-case pass/fail, latency and cost. Free providers report cost $0; record request counts and latency instead, and add a paid-equivalent estimate if the brief's cost-per-task metric needs it.

## Results so far (MOCK, offline)
| Task | Cases | What is measured | Mock result | Real-model result |
|---|---|---|---|---|
| 1 Knowledge Brain | 23 (19 answerable on bundled demo articles, 4 must-abstain) | right article in top 3 / correct abstention | 23/23 | PENDING |
| 2 Inbox Agent | 50 emails (25 dev / 25 holdout) | category accuracy; unsafe promises | 49/50; 0 unsafe | PENDING |
| 3 Meeting→Scope | 20 mini transcripts | requirement keywords found; deadline | 20/20 | PENDING |
| Unit/integration tests | T1 5, T2 6, T3 2 | main paths, gates, failure paths | all pass | n/a |

Caveats: the mock classifier and keyword extractor were written while looking at these same cases, and the abstain threshold was tuned on the bundled demo articles, so the mock scores are optimistic by construction. Hidden test data will be different.

## Model comparison (to fill)
| Decision | Option A | Option B | Quality | Median latency | Cost / task | Cases |
|---|---|---|---|---|---|---|
| Email classification | fast model | smart model | PENDING | PENDING | PENDING | 20-30 |
| KB answer generation | fast | smart | PENDING | PENDING | PENDING | 20-30 |
| Transcript analysis | fast | smart | PENDING | PENDING | PENDING | 20-30 |
Method: switch `FAST_MODEL`/`SMART_MODEL` in `.env`, re-run the same frozen cases, keep failures, review wrong outputs by hand.

## Failures observed during build (real)
- Abstention failed at first threshold (0.18): off-topic questions about Kubernetes and a CEO phone number matched stray words. Raised to 0.30 using the score gap (relevant ≥0.44, off-topic ≤0.22).
- Mock deadline parser missed "Deadline is October 30" (capital D). Fixed with a case-insensitive group.
- Test isolation bug: demo articles were not loaded after another test wrote a row. Fixed by loading explicitly.
- Mock classifier misses E-048 ("next steps" email read as a quote request).

## Still to measure with a real model
Citation correctness, screenshot-only questions (need real images), estimate error vs a human reference, change-detection accuracy on your own transcripts, retry rate, and the before/after of one prompt revision.

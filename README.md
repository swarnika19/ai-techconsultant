# AI Tech Consultant

One system, three connected apps for a software/service business. **Task 1** (Python) is a shared Knowledge Brain; **Task 2** (TypeScript) drafts customer email replies; **Task 3** (Python) turns client meetings into scope, estimate and proposal. Tasks 2 and 3 only talk to Task 1 over HTTP.

## Run it (one command)
Prerequisites: Python 3.10+, Node.js 18+ (with npm).
```
python run_all.py        # Windows: double-click run.bat   |   Mac/Linux: ./run.sh
```
First run creates `.venv`, installs packages, creates `.env`, starts everything and opens three browser tabs:
Knowledge Brain http://127.0.0.1:8001 · Inbox Agent :8002 · Meeting-to-Scope :8003

## Free AI key (no credit card, no paid plan)
1. Go to https://aistudio.google.com/apikey, sign in with Google, click **Create API key**.
2. Open `.env` (created on first run), set `LLM_API_KEY=` to that key, save, restart.
Free-tier limits are small (about 10-15 requests/minute and a daily cap), so the app spaces calls out and slow steps (Task 3 analysis, bulk evals) take minutes. Free tiers may use your prompts for training: don't send private data.
Alternatives in `.env.example`: Groq, OpenRouter (free models), or Ollama (fully local, no key). Without any key it runs in **MOCK mode** (crude keyword logic, labelled in each UI).

## Load the real help center
Knowledge Brain tab → Ingestion → "Crawl help center (first 20 pages)", check results, then "Full crawl". It is polite (robots.txt, 2 concurrent, 1 s delay, backoff), resumable, and re-checks the sitemap daily while running. Bundled demo articles load automatically when the database is empty (they are NOT real Brilliant Directors content).

## Tests and evals
```
cd task1-knowledge-brain && python -m pytest tests && python -m kb.evaluate
cd task2-inbox-agent && npm run typecheck && npm test && npm run eval
cd task3-meeting-to-scope && python -m pytest tests && python evaluation/run_eval.py
```
See `DESIGN.md`, `EVALS.md`, `AI_LOG.md`. Config knobs are in `.env.example`.

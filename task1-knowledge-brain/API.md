# Knowledge Brain API (interactive docs at http://127.0.0.1:8001/docs)
Header `X-API-Key` required only if `KB_API_KEY` is set.
- `POST /query` `{question, context?, escalate?}` → `{status: answered|insufficient_evidence|error, answer, sources[{title,url,relevance,image_url,snippet}], retrieval_score, needs_human, escalation_id, query_id, prompt_version, latency_ms}`
- `POST /ingestion/run` `{limit?, samples?}` · `GET /ingestion/status`
- `GET /escalations` · `POST /escalations` · `POST /escalations/{id}/resolve` `{answer, publish}` · `POST /escalations/{id}/approve`
- `GET /health`
`retrieval_score` is a 0-1 relevance of the best chunk, not a calibrated probability.

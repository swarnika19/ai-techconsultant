import asyncio
import json
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import config, db, ingest, llm
from .answer import answer_question, PROMPT_VERSION
from .retrieve import index

app = FastAPI(title="Knowledge Brain API", version="1.0",
              description="Shared knowledge service. Tasks 2 and 3 call this over HTTP only.")
STATIC = Path(__file__).parent / "static"
SAMPLES = config.TASK / "data" / "samples.json"


def auth(x_api_key: str | None = Header(default=None)) -> None:
    if config.SERVICE_API_KEY and x_api_key != config.SERVICE_API_KEY:
        raise HTTPException(401, "invalid or missing X-API-Key")


class QueryIn(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    context: str = Field(default="", max_length=4000, description="optional extra customer context")
    escalate: bool = Field(default=True, description="create a human-expert task when evidence is insufficient")


class SourceOut(BaseModel):
    title: str
    url: str
    relevance: float
    image_url: str | None = None
    snippet: str = ""


class QueryOut(BaseModel):
    query_id: str
    status: str = Field(description="answered | insufficient_evidence | error")
    answer: str
    sources: list[SourceOut]
    retrieval_score: float = Field(description="0-1 retrieval relevance of the best chunk (not a calibrated probability)")
    needs_human: bool
    escalation_id: int | None = None
    error: str | None = None
    prompt_version: str
    latency_ms: int


class ResolveIn(BaseModel):
    answer: str = Field(min_length=3)
    publish: bool = Field(default=False, description="false = saved but waits for /approve before retrieval can use it")


class IngestIn(BaseModel):
    limit: int | None = Field(default=None, description="only process the first N pages (use 10-20 for a first test)")
    samples: bool = Field(default=False, description="load bundled offline demo articles instead of crawling")


@app.on_event("startup")
async def startup() -> None:
    if not db.q("SELECT 1 FROM chunks LIMIT 1") and SAMPLES.exists():
        ingest.load_samples(SAMPLES)  # demo content so the UI works immediately; real crawl replaces/extends it
    if config.DAILY_INGEST:
        asyncio.create_task(daily_loop())


async def daily_loop() -> None:
    while True:
        await asyncio.sleep(24 * 3600)
        await ingest.run_ingestion()


@app.get("/health")
def health():
    n = db.q("SELECT COUNT(*) c FROM chunks WHERE active=1")[0]["c"]
    return {"status": "ok", "mock_llm": config.MOCK, "provider": config.PROVIDER, "model": config.SMART_MODEL, "active_chunks": n, "prompt_version": PROMPT_VERSION}


@app.post("/query", response_model=QueryOut, dependencies=[Depends(auth)])
async def query(body: QueryIn):
    return await answer_question(body.question, body.context, body.escalate)


@app.post("/ingestion/run", dependencies=[Depends(auth)])
async def ingestion_run(body: IngestIn = IngestIn()):
    if body.samples:
        return {"loaded_chunks": ingest.load_samples(SAMPLES)}
    if ingest.JOB["running"]:
        raise HTTPException(409, "ingestion already running")
    asyncio.create_task(ingest.run_ingestion(body.limit))
    return {"started": True}


@app.get("/ingestion/status", dependencies=[Depends(auth)])
def ingestion_status():
    pages = {r["status"]: r["c"] for r in db.q("SELECT status, COUNT(*) c FROM pages WHERE active=1 GROUP BY status")}
    return {"job": ingest.JOB, "pages_by_status": pages,
            "removed_pages": db.q("SELECT COUNT(*) c FROM pages WHERE active=0")[0]["c"],
            "usage": llm.USAGE}


@app.get("/escalations", dependencies=[Depends(auth)])
def list_escalations(status: str | None = None):
    rows = db.q("SELECT * FROM escalations" + (" WHERE status=?" if status else "") + " ORDER BY id DESC", (status,) if status else ())
    return [dict(r) for r in rows]


@app.post("/escalations", dependencies=[Depends(auth)])
def create_escalation(body: QueryIn):
    from .answer import create_escalation as ce
    return {"id": ce(body.question, "manually created", [])}


@app.post("/escalations/{eid}/resolve", dependencies=[Depends(auth)])
def resolve(eid: int, body: ResolveIn):
    r = db.q("SELECT * FROM escalations WHERE id=?", (eid,))
    if not r:
        raise HTTPException(404, "not found")
    from .embed import embed
    q_ = r[0]["question"]
    text = f"Question: {q_}\nApproved expert answer: {body.answer}"
    with db.tx() as c:
        c.execute("DELETE FROM chunks WHERE url=?", (f"expert://escalation/{eid}",))
        c.execute("INSERT INTO chunks(url,title,heading,text,kind,vec,active,version) VALUES(?,?,?,?,?,?,?,1)",
                  (f"expert://escalation/{eid}", f"Expert answer #{eid}", q_[:80], text, "expert",
                   embed(text).tobytes(), 1 if body.publish else 0))
        c.execute("UPDATE escalations SET status=?, expert_answer=?, resolved_at=? WHERE id=?",
                  ("published" if body.publish else "resolved_pending_review", body.answer, db.now(), eid))
    index.invalidate()
    with open(config.TASK / "data" / "eval_additions.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"question": q_, "expected_answer": body.answer}) + "\n")
    return {"status": "published" if body.publish else "resolved_pending_review"}


@app.post("/escalations/{eid}/approve", dependencies=[Depends(auth)])
def approve(eid: int):
    db.run("UPDATE chunks SET active=1 WHERE url=?", (f"expert://escalation/{eid}",))
    db.run("UPDATE escalations SET status='published' WHERE id=?", (eid,))
    index.invalidate()
    return {"status": "published"}


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")

from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from . import config, kbclient, llm, pipeline, store

app = FastAPI(title="Meeting to Scope of Work", version="1.0")
STATIC = Path(__file__).parent / "static"
TRANSCRIPTS = config.TASK / "transcripts"


class NewProject(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class MeetingIn(BaseModel):
    text: str = Field(min_length=20, max_length=400_000)
    label: str = "Meeting"
    date: str = ""


class ApproveIn(BaseModel):
    reviewer: str = Field(min_length=2)


class ProposalEdit(BaseModel):
    proposal: str = Field(min_length=10)


def get(pid: str) -> dict:
    p = store.load(pid)
    if not p:
        raise HTTPException(404, "project not found")
    return p


def ver(p: dict, n: int) -> dict:
    for v in p["versions"]:
        if v["n"] == n:
            return v
    raise HTTPException(404, "version not found")


@app.get("/health")
async def health():
    kb = await kbclient.ask("health check ping question")
    return {"status": "ok", "mock_llm": config.MOCK, "knowledge_brain": "up" if kb["ok"] else "DOWN", "usage": llm.USAGE}


@app.get("/projects")
def projects():
    return store.list_all()


@app.post("/projects")
def new_project(b: NewProject):
    return store.create(b.name)


@app.get("/projects/{pid}")
def project(pid: str):
    return get(pid)


@app.post("/projects/{pid}/meetings")
async def add_meeting(pid: str, b: MeetingIn):
    p = get(pid)
    try:
        v = await pipeline.process_meeting(p, b.text, b.label, b.date)
    except ValueError as e:
        raise HTTPException(409, str(e))
    except Exception as e:
        raise HTTPException(502, f"processing failed: {e}")
    store.save(p)
    return v


@app.patch("/projects/{pid}/versions/{n}/proposal")
def edit_proposal(pid: str, n: int, b: ProposalEdit):
    p = get(pid); v = ver(p, n)
    if v["status"] != "draft":
        raise HTTPException(409, "only drafts can be edited")
    v["proposal"] = b.proposal
    p["audit"].append({"at": store.now(), "event": f"version {n} proposal edited by human"})
    store.save(p)
    return {"ok": True}


@app.post("/projects/{pid}/versions/{n}/approve")
def approve(pid: str, n: int, b: ApproveIn):
    p = get(pid); v = ver(p, n)
    if v["status"] != "draft":
        raise HTTPException(409, f"version is {v['status']}")
    v.update(status="approved", approved_by=b.reviewer, approved_at=store.now(), content_hash=pipeline.content_hash(v))
    for o in p["versions"]:
        if o["n"] < n and o["status"] == "approved":
            o["status"] = "superseded"
    p["audit"].append({"at": store.now(), "event": f"version {n} approved by {b.reviewer}"})
    store.save(p)
    return {"status": "approved", "hash": v["content_hash"]}


@app.post("/projects/{pid}/versions/{n}/send")
def send(pid: str, n: int):
    """Simulated delivery. Hard gate: only an approved, unmodified version can be sent."""
    p = get(pid); v = ver(p, n)
    if v["status"] != "approved":
        raise HTTPException(403, "BLOCKED: this version has not been approved by a human")
    if pipeline.content_hash(v) != v.get("content_hash"):
        raise HTTPException(403, "BLOCKED: content changed after approval")
    if v["sent_at"]:
        return {"status": "already_sent", "sent_at": v["sent_at"]}
    v["sent_at"] = store.now()
    p["audit"].append({"at": store.now(), "event": f"version {n} SENT (simulated email)"})
    store.save(p)
    return {"status": "sent (simulated)", "sent_at": v["sent_at"]}


@app.get("/samples")
def samples():
    return [{"file": f.name, "text": f.read_text(encoding="utf-8")} for f in sorted(TRANSCRIPTS.glob("*.txt"))]


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")

import asyncio
import copy
import hashlib
import json
import re
from . import agents, config, llm, store
from .embed_util import jaccard


def chunk_transcript(text: str, max_chars: int = 6000, overlap: int = 4) -> list[str]:
    """Numbered lines, split on line boundaries with a few lines of overlap so no statement is cut in half."""
    lines = [f"[L{i + 1}] {l}" for i, l in enumerate(text.splitlines()) if l.strip()]
    chunks, cur, size = [], [], 0
    for l in lines:
        if cur and size + len(l) > max_chars:
            chunks.append("\n".join(cur))
            cur = cur[-overlap:]
            size = sum(len(x) for x in cur)
        cur.append(l)
        size += len(l)
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def merge_extractions(outs: list, baseline_ids: set[str]) -> tuple[dict, list[str], dict]:
    merged: dict[str, dict] = {}
    oq: list[str] = []
    cons = {"deadline": None, "budget": None}
    for o in outs:
        for q in o.open_questions:
            if not any(jaccard(q, x) > 0.7 for x in oq):
                oq.append(q)
        cons["deadline"] = o.deadline or cons["deadline"]
        cons["budget"] = o.budget or cons["budget"]
        for r in o.requirements:
            key = r.match_id if r.match_id in baseline_ids else None
            if key is None:
                key = next((k for k, v in merged.items() if k.startswith("new:") and jaccard(v["title"] + v["description"], r.title + r.description) > 0.5), None)
            key = key or f"new:{len(merged)}"
            cur = merged.get(key)
            if cur:
                cur["quotes"].append({"line": r.line, "quote": r.quote})
                if len(r.description) > len(cur["description"]):
                    cur["description"] = r.description
                if r.action in ("removed", "modified"):
                    cur["action"] = r.action
                cur["status"] = r.status if r.status == "confirmed" else cur["status"]
            else:
                merged[key] = {**r.model_dump(), "quotes": [{"line": r.line, "quote": r.quote}]}
    return merged, oq, cons


async def process_meeting(project: dict, text: str, label: str, date: str) -> dict:
    approved = [v for v in project["versions"] if v["status"] == "approved"]
    baseline = approved[-1] if approved else None
    if project["versions"] and not baseline:
        raise ValueError("Approve the current draft first - follow-up meetings are compared against the APPROVED baseline.")
    mid = f"M{len(project['meetings']) + 1}"
    project["meetings"].append({"id": mid, "label": label, "date": date, "text": text})  # original kept verbatim
    base_reqs = [r for r in (baseline["requirements"] if baseline else []) if r["status"] != "removed"]
    existing = [{"id": r["id"], "title": r["title"], "description": r["description"]} for r in base_reqs]

    outs = [await agents.analyst(c, existing) for c in chunk_transcript(text)]
    merged, oq, cons = merge_extractions(outs, {r["id"] for r in base_reqs})

    reqs = copy.deepcopy(baseline["requirements"]) if baseline else []
    for r in reqs:
        r["change"] = "unchanged"
    by_id = {r["id"]: r for r in reqs}
    n = max([int(r["id"].split("-")[1]) for r in reqs] + [0])
    for key, m in merged.items():
        src = [{"meeting": mid, **q} for q in m["quotes"]]
        if key in by_id:
            r = by_id[key]
            r["sources"] += src
            if m["action"] == "removed":
                r["status_before"], r["status"], r["change"] = r["status"], "removed", "removed"
            elif m["action"] == "modified":
                r["description_before"] = r["description"]
                r.update(description=m["description"], priority=m["priority"], change="modified", feasibility=None, tasks=None)
                if m["status"] == "confirmed":
                    r["status"] = "confirmed"
            continue
        if m["action"] == "removed":
            continue
        n += 1
        reqs.append({"id": f"REQ-{n:03d}", "title": m["title"], "description": m["description"], "origin": m["origin"], "status": m["status"],
                     "priority": m["priority"], "sources": src, "change": "new", "out_of_scope": bool(baseline), "feasibility": None, "tasks": None})

    sem = asyncio.Semaphore(4)

    async def enrich(r):
        async with sem:
            if r["status"] == "removed":
                r["feasibility"], r["tasks"] = r["feasibility"] or {"category": "needs_clarification", "reasoning": "removed", "sources": []}, r["tasks"] or []
                return
            if not r.get("feasibility"):
                r["feasibility"] = await agents.feasibility(r)
            if not r.get("tasks"):
                r["tasks"] = await agents.estimator(r)

    await asyncio.gather(*(enrich(r) for r in reqs))
    constraints = {"deadline": cons["deadline"] or (baseline or {}).get("constraints", {}).get("deadline"),
                   "budget": cons["budget"] or (baseline or {}).get("constraints", {}).get("budget")}
    open_q = oq + [f'{r["id"]}: {r["title"]} - feasibility unverified' for r in reqs if r["status"] != "removed" and r["feasibility"]["category"] == "needs_clarification"]
    scope = (await agents.scope_agent(reqs, open_q, constraints)).model_dump()
    est = {**agents.totals(reqs)}
    est["per_requirement"] = {r["id"]: round(sum(t["likely"] for t in r["tasks"]), 1) for r in reqs if r["status"] != "removed"}
    report = change_report(baseline, reqs, constraints, est) if baseline else None
    proposal = await agents.proposal_agent(project["name"], reqs, scope, est, constraints, report)
    v = {"n": len(project["versions"]) + 1, "status": "draft", "meeting": mid, "created_at": store.now(), "requirements": reqs, "constraints": constraints,
         "open_questions": open_q, "scope": scope, "estimate": est, "proposal": proposal, "change_report": report,
         "issues": agents.review_proposal(proposal, reqs, est), "baseline_version": baseline["n"] if baseline else None,
         "prompt_versions": agents.PROMPTS, "llm_mode": "mock" if config.MOCK else config.SMART_MODEL, "approved_by": None, "sent_at": None}
    project["versions"].append(v)
    project["audit"].append({"at": store.now(), "event": f"version {v['n']} drafted from {mid}"})
    return v


def change_report(baseline: dict, reqs: list[dict], constraints: dict, est: dict) -> dict:
    ch = {"added": [], "modified": [], "removed": [], "unchanged": [], "out_of_scope": []}
    for r in reqs:
        c = r["change"]
        if c == "new":
            hrs = round(sum(t["likely"] for t in r["tasks"]), 1)
            item = {"id": r["id"], "title": r["title"], "extra_hours_likely": hrs, "extra_price": round(hrs * est["rate"], 2)}
            ch["added"].append(item)
            ch["out_of_scope"].append({**item, "note": "Not in the approved baseline - quote separately after client confirms."})
        elif c == "modified":
            ch["modified"].append({"id": r["id"], "title": r["title"], "before": r.get("description_before", ""), "after": r["description"]})
        elif c == "removed":
            ch["removed"].append({"id": r["id"], "title": r["title"], "hours_saved_likely": round(sum(t["likely"] for t in r["tasks"] or []), 1)})
        else:
            ch["unchanged"].append(r["id"])
    old = baseline["constraints"]
    return {"changes": ch, "constraint_changes": {k: {"before": old.get(k), "after": constraints.get(k)} for k in ("deadline", "budget") if old.get(k) != constraints.get(k)},
            "estimate_delta": {"before_likely": baseline["estimate"]["likely"], "after_likely": est["likely"], "delta": round(est["likely"] - baseline["estimate"]["likely"], 1)},
            "compared_against_version": baseline["n"]}


def content_hash(v: dict) -> str:
    return hashlib.sha256(json.dumps({k: v[k] for k in ("requirements", "scope", "estimate", "proposal", "constraints")}, sort_keys=True, default=str).encode()).hexdigest()

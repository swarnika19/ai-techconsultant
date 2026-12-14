"""Calls Task 1 over HTTP only. Never imports its code."""
import httpx
from . import config


async def ask(question: str, context: str = "") -> dict:
    """Returns {'ok': bool, 'status': answered|insufficient_evidence|unavailable, 'answer', 'sources'}."""
    headers = {"X-API-Key": config.KB_API_KEY} if config.KB_API_KEY else {}
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{config.KB_URL}/query", json={"question": question[:1900], "context": context[:3000]}, headers=headers)
            r.raise_for_status()
            d = r.json()
            return {"ok": True, "status": d["status"], "answer": d["answer"], "sources": d["sources"]}
    except Exception as e:
        return {"ok": False, "status": "unavailable", "answer": "", "sources": [], "error": repr(e)[:200]}

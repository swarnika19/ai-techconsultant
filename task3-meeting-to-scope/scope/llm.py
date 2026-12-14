import asyncio
import json
import re
import time
import httpx
from pydantic import BaseModel, ValidationError
from . import config

USAGE = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
_client = None

_last = 0.0
_lock = asyncio.Lock()


async def _throttle() -> None:
    """Free tiers allow only ~10-15 requests/minute: space calls out instead of failing."""
    global _last
    async with _lock:
        wait = 60.0 / max(config.LLM_RPM, 1) - (time.monotonic() - _last)
        if wait > 0:
            await asyncio.sleep(wait)
        _last = time.monotonic()


def _track(tier: str, tin: int, tout: int) -> None:
    pin, pout = config.PRICES[tier]
    USAGE["calls"] += 1
    USAGE["input_tokens"] += tin
    USAGE["output_tokens"] += tout
    USAGE["cost_usd"] += (tin * pin + tout * pout) / 1e6


async def complete(system: str, user: str, tier: str = "smart", max_tokens: int = 1200, images=None) -> str:
    """Provider-agnostic chat call. images = [(media_type, base64)]. Raises in MOCK mode (callers branch on config.MOCK)."""
    global _client
    if config.MOCK:
        raise RuntimeError("LLM called in MOCK mode")
    model = config.FAST_MODEL if tier == "fast" else config.SMART_MODEL
    if config.PROVIDER == "anthropic":
        import anthropic
        if _client is None:
            _client = anthropic.AsyncAnthropic(api_key=config.API_KEY)
        content = [{"type": "image", "source": {"type": "base64", "media_type": m, "data": d}} for m, d in (images or [])]
        content.append({"type": "text", "text": user})
        await _throttle()
        r = await _client.messages.create(model=model, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": content}])
        _track(tier, r.usage.input_tokens, r.usage.output_tokens)
        return "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
    parts = [{"type": "text", "text": user}] + [{"type": "image_url", "image_url": {"url": f"data:{m};base64,{d}"}} for m, d in (images or [])]
    body = {"model": model, "temperature": 0.2, "max_tokens": max_tokens * (3 if config.PROVIDER == "gemini" else 1),  # gemini counts hidden thinking tokens
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": parts if images else user}]}
    headers = {"Authorization": f"Bearer {config.API_KEY}"}
    last = "unknown"
    async with httpx.AsyncClient(timeout=120) as c:
        for attempt in range(6):
            await _throttle()
            try:
                r = await c.post(config.BASE_URL.rstrip("/") + "/chat/completions", json=body, headers=headers)
            except httpx.HTTPError as e:
                last = repr(e)
                await asyncio.sleep(min(2 ** attempt * 2, 30))
                continue
            if r.status_code == 200:
                d = r.json()
                u = d.get("usage") or {}
                _track(tier, u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
                return (d["choices"][0]["message"].get("content") or "")
            last = f"HTTP {r.status_code}: {r.text[:160]}"
            if r.status_code in (429, 500, 502, 503, 504):
                ra = float(r.headers.get("retry-after", 0) or 0)
                await asyncio.sleep(max(ra, min(2 ** attempt * 4, 60)))
                continue
            break
    raise RuntimeError(f"LLM call failed ({config.PROVIDER}): {last}")


async def jcall(system: str, user: str, model: type[BaseModel], tier: str = "smart", max_tokens: int = 3000):
    """Structured output: ask for JSON, validate with pydantic, retry once feeding the error back."""
    err = ""
    for _ in range(2):
        text = await complete(system + "\nReturn ONLY one JSON object, no markdown.", user + (f"\n\nYour previous output was invalid: {err}" if err else ""), tier, max_tokens)
        try:
            m = re.search(r"\{.*\}", text, re.S)
            return model.model_validate(json.loads(m.group(0)))
        except (ValueError, ValidationError, AttributeError) as e:
            err = str(e)[:400]
    raise RuntimeError(f"model returned invalid JSON twice: {err}")

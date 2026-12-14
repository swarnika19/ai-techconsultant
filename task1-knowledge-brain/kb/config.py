import os
from pathlib import Path

TASK = Path(__file__).resolve().parents[1]
ROOT = TASK.parent


def _load_env() -> None:
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()
DB_PATH = os.getenv("KB_DB", str(TASK / "data" / "kb.sqlite"))
SITEMAP_URL = os.getenv("SITEMAP_URL", "https://support.brilliantdirectories.com/support/sitemap.xml")
USER_AGENT = "AITechConsultantBot/1.0 (+student capstone; polite crawler)"
CONCURRENCY = int(os.getenv("CRAWL_CONCURRENCY", "2"))
DELAY = float(os.getenv("CRAWL_DELAY_SECONDS", "1.0"))
MAX_ATTEMPTS = int(os.getenv("CRAWL_MAX_ATTEMPTS", "4"))
MAX_IMAGES_PER_ARTICLE = int(os.getenv("MAX_IMAGES_PER_ARTICLE", "3"))
MIN_RELEVANCE = float(os.getenv("MIN_RELEVANCE", "0.30"))
SERVICE_API_KEY = os.getenv("KB_API_KEY", "")
DAILY_INGEST = os.getenv("DAILY_INGEST", "1") == "1"

PROVIDER = os.getenv("LLM_PROVIDER", "gemini").lower()
# provider -> (base url, fast model, smart model, requests/minute). Model names/limits change: edit via .env.
_DEFAULTS = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash-lite", "gemini-2.5-flash-lite", 12),
    "groq": ("https://api.groq.com/openai/v1", "llama-3.1-8b-instant", "llama-3.3-70b-versatile", 25),
    "openrouter": ("https://openrouter.ai/api/v1", "meta-llama/llama-3.3-70b-instruct:free", "meta-llama/llama-3.3-70b-instruct:free", 15),
    "ollama": ("http://localhost:11434/v1", "llama3.2", "llama3.2", 600),
    "anthropic": ("", "claude-haiku-5-5", "claude-sonnet-5-5", 50),
}
_d = _DEFAULTS.get(PROVIDER, _DEFAULTS["gemini"])
BASE_URL = os.getenv("LLM_BASE_URL", _d[0])
FAST_MODEL = os.getenv("FAST_MODEL", _d[1])
SMART_MODEL = os.getenv("SMART_MODEL", _d[2])
LLM_RPM = int(os.getenv("LLM_RPM", str(_d[3])))
API_KEY = os.getenv("LLM_API_KEY") or (os.getenv("ANTHROPIC_API_KEY", "") if PROVIDER == "anthropic" else "") or ("ollama" if PROVIDER == "ollama" else "")
MOCK = os.getenv("MOCK_LLM", "").lower() in ("1", "true") or not API_KEY
# USD per million tokens (input, output). Free providers cost 0. Anthropic values are PLACEHOLDERS.
PRICES = {"fast": (1.0, 5.0), "smart": (3.0, 15.0)} if PROVIDER == "anthropic" else {"fast": (0.0, 0.0), "smart": (0.0, 0.0)}

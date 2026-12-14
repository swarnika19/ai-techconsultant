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
KB_URL = os.getenv("KB_URL", "http://127.0.0.1:8001")
KB_API_KEY = os.getenv("KB_API_KEY", "")
DATA_DIR = Path(os.getenv("SCOPE_DATA", str(TASK / "data")))
HOURLY_RATE = float(os.getenv("HOURLY_RATE", "50"))  # placeholder - set your real rate
CURRENCY = os.getenv("CURRENCY", "USD")
TAX_PERCENT = float(os.getenv("TAX_PERCENT", "0"))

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

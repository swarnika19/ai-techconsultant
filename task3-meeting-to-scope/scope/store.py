import json
import os
import threading
import uuid
from datetime import datetime, timezone
from . import config

_lock = threading.RLock()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _path(pid: str):
    d = config.DATA_DIR / "projects"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{pid}.json"


def create(name: str) -> dict:
    p = {"id": uuid.uuid4().hex[:8], "name": name, "created_at": now(), "meetings": [], "versions": [], "audit": []}
    save(p)
    return p


def load(pid: str) -> dict | None:
    f = _path(pid)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def save(p: dict) -> None:
    with _lock:
        tmp = _path(p["id"]).with_suffix(".tmp")
        tmp.write_text(json.dumps(p, indent=1, default=str), encoding="utf-8")
        os.replace(tmp, _path(p["id"]))


def list_all() -> list[dict]:
    d = config.DATA_DIR / "projects"
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for f in sorted(d.glob("*.json")):
        p = json.loads(f.read_text(encoding="utf-8"))
        out.append({"id": p["id"], "name": p["name"], "meetings": len(p["meetings"]), "versions": [(v["n"], v["status"]) for v in p["versions"]]})
    return out

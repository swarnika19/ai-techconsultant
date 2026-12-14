import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from . import config

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
SCHEMA = """
CREATE TABLE IF NOT EXISTS pages(url TEXT PRIMARY KEY, lastmod TEXT, content_hash TEXT, title TEXT,
  status TEXT DEFAULT 'pending', attempts INTEGER DEFAULT 0, error TEXT, active INTEGER DEFAULT 1, updated_at TEXT);
CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT, title TEXT, heading TEXT,
  text TEXT, kind TEXT, image_url TEXT, vec BLOB, active INTEGER DEFAULT 1, version INTEGER DEFAULT 1);
CREATE INDEX IF NOT EXISTS idx_chunks_url ON chunks(url);
CREATE TABLE IF NOT EXISTS image_cache(url TEXT PRIMARY KEY, description TEXT);
CREATE TABLE IF NOT EXISTS escalations(id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT, reason TEXT, evidence TEXT,
  status TEXT DEFAULT 'open', expert_answer TEXT, created_at TEXT, resolved_at TEXT);
CREATE TABLE IF NOT EXISTS ingest_reports(id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT, finished TEXT, report TEXT);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
        _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(SCHEMA)
        _conn.commit()
    return _conn


def reset_for_tests() -> None:
    global _conn
    _conn = None


def q(sql: str, args=()) -> list[sqlite3.Row]:
    with _lock:
        return conn().execute(sql, args).fetchall()


def run(sql: str, args=()) -> int:
    with _lock:
        cur = conn().execute(sql, args)
        conn().commit()
        return cur.lastrowid


@contextmanager
def tx():
    with _lock:
        try:
            yield conn()
            conn().commit()
        except Exception:
            conn().rollback()
            raise

"""Tiny SQLite layer. One connection, one lock: enough for a local single-user app."""
import json
import sqlite3
import threading
import time
import uuid

from . import config

_conn = None
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT, tags TEXT DEFAULT '', notes TEXT DEFAULT '', created REAL);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, project_id TEXT, schedule_id TEXT, kind TEXT, title TEXT, params TEXT,
  status TEXT, progress INTEGER DEFAULT 0, stage TEXT DEFAULT '', plan TEXT, result TEXT, error TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS job_events(id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, ts REAL, level TEXT, msg TEXT);
CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, project_id TEXT, name TEXT, path TEXT, pages INTEGER, size INTEGER,
  status TEXT, error TEXT, created REAL);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(doc_id UNINDEXED, ref UNINDEXED, text);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS secrets(key TEXT PRIMARY KEY, value BLOB);
CREATE TABLE IF NOT EXISTS schedules(id TEXT PRIMARY KEY, name TEXT, kind TEXT, params TEXT, freq TEXT, at TEXT,
  every_minutes INTEGER, next_run REAL, paused INTEGER DEFAULT 0, state TEXT, created REAL);
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, title TEXT, body TEXT, job_id TEXT, read INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY, project_id TEXT, type TEXT, title TEXT, url TEXT, content TEXT, tags TEXT, created REAL);
CREATE TABLE IF NOT EXISTS templates(id TEXT PRIMARY KEY, name TEXT, fields TEXT);
CREATE TABLE IF NOT EXISTS cache(url TEXT PRIMARY KEY, fetched REAL, data TEXT);
CREATE TABLE IF NOT EXISTS usage(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, provider TEXT, model TEXT, tokens_in INTEGER, tokens_out INTEGER);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, action TEXT, detail TEXT);
"""


def init(path=None):
    global _conn
    config.ensure_dirs()
    with _lock:
        if _conn:
            _conn.close()
        _conn = sqlite3.connect(path or config.DATA / "research.db", check_same_thread=False, isolation_level=None)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.executescript(SCHEMA)


def q(sql, *args) -> list[dict]:
    with _lock:
        return [dict(r) for r in _conn.execute(sql, args).fetchall()]


def one(sql, *args):
    rows = q(sql, *args)
    return rows[0] if rows else None


def run(sql, *args):
    with _lock:
        _conn.execute(sql, args)


def insert(table, **values):
    keys = ",".join(values)
    marks = ",".join("?" * len(values))
    run(f"INSERT OR REPLACE INTO {table}({keys}) VALUES({marks})", *values.values())


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def now() -> float:
    return time.time()


def settings() -> dict:
    out = dict(config.DEFAULTS)
    for r in q("SELECT * FROM settings"):
        out[r["key"]] = json.loads(r["value"])
    return out


def set_setting(key, value):
    insert("settings", key=key, value=json.dumps(value))


def audit(action, detail=""):
    insert("audit", ts=now(), action=action, detail=str(detail)[:500])

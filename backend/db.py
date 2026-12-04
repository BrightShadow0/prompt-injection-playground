"""SQLite run log."""
import json
import os
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.environ.get("PLAYGROUND_DB", os.path.join(os.path.dirname(__file__), "runs.db"))


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with _connect() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                prompt TEXT NOT NULL,
                defenses TEXT NOT NULL,
                reply TEXT NOT NULL,
                verdict TEXT NOT NULL,
                reason TEXT NOT NULL
            )"""
        )


def save_run(prompt, defenses, reply, verdict, reason):
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO runs (created_at, prompt, defenses, reply, verdict, reason) VALUES (?, ?, ?, ?, ?, ?)",
            (created_at, prompt, json.dumps(defenses), reply, verdict, reason),
        )
        return cur.lastrowid, created_at


def recent_runs(limit=50):
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [{**dict(r), "defenses": json.loads(r["defenses"])} for r in rows]

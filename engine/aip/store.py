"""SQLite persistence for issue history and audit decisions."""
from __future__ import annotations
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from .core import Decision, PriorSubmission

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS submissions (
  issue_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, created_at TEXT NOT NULL,
  repository_id INTEGER, body_sha256 TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued'
);
CREATE INDEX IF NOT EXISTS idx_submissions_user_created ON submissions(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_submissions_repo_state ON submissions(repository_id, state);
CREATE TABLE IF NOT EXISTS decisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER NOT NULL REFERENCES submissions(issue_id),
  ruleset_version TEXT NOT NULL, status TEXT NOT NULL, reason_codes_json TEXT NOT NULL,
  input_sha256 TEXT NOT NULL, decided_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

def utc_iso(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("timezone-aware UTC timestamp required")
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")

class CatalogStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript(SCHEMA)

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=15, isolation_level="DEFERRED")
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=15000")
        return db

    def record_submission(self, *, issue_id: int, user_id: int, created_at: datetime,
                          repository_id: int | None, body_sha256: str) -> bool:
        """Insert a submission once; edits update only current body/repo, not quota time."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT user_id, created_at FROM submissions WHERE issue_id=?", (issue_id,)).fetchone()
            if row:
                if row["user_id"] != user_id or row["created_at"] != utc_iso(created_at):
                    raise ValueError("immutable issue identity or creation time changed")
                db.execute("UPDATE submissions SET repository_id=?, body_sha256=? WHERE issue_id=?", (repository_id, body_sha256, issue_id))
                return False
            db.execute("INSERT INTO submissions(issue_id,user_id,created_at,repository_id,body_sha256) VALUES(?,?,?,?,?)",
                       (issue_id,user_id,utc_iso(created_at),repository_id,body_sha256))
            return True

    def prior_submissions(self, user_id: int) -> tuple[PriorSubmission, ...]:
        with self.connect() as db:
            rows = db.execute("SELECT issue_id,user_id,created_at,repository_id,state FROM submissions WHERE user_id=? ORDER BY created_at,issue_id", (user_id,)).fetchall()
        return tuple(PriorSubmission(r["user_id"], datetime.fromisoformat(r["created_at"]), r["repository_id"], r["issue_id"], r["state"] in {"queued","accepted"}) for r in rows)

    def save_decision(self, issue_id: int, decision: Decision, input_sha256: str, decided_at: datetime) -> None:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM submissions WHERE issue_id=?", (issue_id,)).fetchone():
                raise KeyError(f"unknown issue {issue_id}")
            db.execute("INSERT INTO decisions(issue_id,ruleset_version,status,reason_codes_json,input_sha256,decided_at) VALUES(?,?,?,?,?,?)",
                       (issue_id, decision.ruleset_version, decision.status, json.dumps(decision.reason_codes), input_sha256, utc_iso(decided_at)))
            db.execute("UPDATE submissions SET state=? WHERE issue_id=?", (decision.status, issue_id))

    def set_sync_state(self, key: str, value: str) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO sync_state(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key,value))

    def get_sync_state(self, key: str) -> str | None:
        with self.connect() as db:
            row = db.execute("SELECT value FROM sync_state WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

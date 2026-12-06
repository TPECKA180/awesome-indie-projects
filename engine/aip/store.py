"""SQLite persistence for issue history and audit decisions."""
from __future__ import annotations
import json
import hashlib
import os
import re
import sqlite3
import shutil
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Iterator
from uuid import uuid4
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
  details_json TEXT NOT NULL DEFAULT '[]', input_sha256 TEXT NOT NULL, decided_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
  repository_id INTEGER PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL,
  description TEXT NOT NULL, category TEXT NOT NULL, topics_json TEXT NOT NULL,
  status TEXT NOT NULL, added_at TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'submission',
  author_user_id INTEGER, author_login TEXT, owner_id INTEGER, owner_type TEXT,
  verification_status TEXT NOT NULL DEFAULT 'Owner Verified', provenance_json TEXT NOT NULL DEFAULT '{}',
  github_description TEXT NOT NULL DEFAULT '', github_topics_json TEXT NOT NULL DEFAULT '[]',
  aip_tags_json TEXT NOT NULL DEFAULT '[]', languages_json TEXT NOT NULL DEFAULT '[]',
  license_json TEXT NOT NULL DEFAULT '{}', full_name TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS authors (
  user_id INTEGER PRIMARY KEY, login TEXT NOT NULL, profile_url TEXT NOT NULL,
  first_submission_at TEXT, last_submission_at TEXT, next_eligible_at TEXT,
  total_submissions INTEGER NOT NULL DEFAULT 0, accepted_count INTEGER NOT NULL DEFAULT 0,
  rejected_count INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS author_usernames (
  user_id INTEGER NOT NULL, login TEXT NOT NULL, first_seen_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL, PRIMARY KEY(user_id,login)
);
CREATE TABLE IF NOT EXISTS author_violations (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, issue_id INTEGER NOT NULL,
  reason_code TEXT NOT NULL, observed_at TEXT NOT NULL, UNIQUE(issue_id,reason_code)
);
CREATE TABLE IF NOT EXISTS ownership_checks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER NOT NULL, repository_id INTEGER NOT NULL,
  applicant_user_id INTEGER NOT NULL, repository_owner_id INTEGER, owner_type TEXT NOT NULL,
  result TEXT NOT NULL, checked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS organization_authorization_requests (
  repository_id INTEGER NOT NULL, organization_id INTEGER NOT NULL, applicant_user_id INTEGER NOT NULL,
  issue_id INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL, evidence_url TEXT,
  PRIMARY KEY(repository_id,applicant_user_id)
);
CREATE TABLE IF NOT EXISTS sync_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vacuum_source_state (
  source_id TEXT PRIMARY KEY, repository_id INTEGER, last_processed_sha TEXT, last_etag TEXT,
  position INTEGER NOT NULL DEFAULT 0, discovered_count INTEGER NOT NULL DEFAULT 0,
  imported_count INTEGER NOT NULL DEFAULT 0, duplicate_count INTEGER NOT NULL DEFAULT 0,
  processing_state TEXT NOT NULL DEFAULT 'DISABLED', last_error TEXT, updated_at TEXT NOT NULL,
  operator_approved_at TEXT, activated INTEGER NOT NULL DEFAULT 0 CHECK(activated IN (0,1))
);
CREATE TABLE IF NOT EXISTS vacuum_imports (
  repository_id INTEGER PRIMARY KEY, source_id TEXT NOT NULL, source_repository TEXT NOT NULL,
  source_file TEXT NOT NULL, source_commit_sha TEXT NOT NULL, imported_at TEXT NOT NULL,
  project_sha256 TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vacuum_imports_source ON vacuum_imports(source_id, imported_at);
CREATE TABLE IF NOT EXISTS vacuum_candidate_checkpoints (
  source_id TEXT NOT NULL, source_sha TEXT NOT NULL, candidate_index INTEGER NOT NULL,
  candidate_url TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('candidate','duplicate','rejected','owner_held','published')),
  project_json TEXT, updated_at TEXT NOT NULL,
  PRIMARY KEY(source_id,source_sha,candidate_index)
);
CREATE INDEX IF NOT EXISTS idx_vacuum_candidate_pending ON vacuum_candidate_checkpoints(source_id,source_sha,state,candidate_index);
CREATE TABLE IF NOT EXISTS vacuum_exclusions (
  repository_id INTEGER PRIMARY KEY, reason_code TEXT NOT NULL, excluded_at TEXT NOT NULL,
  verified_request_sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vacuum_runs (
  run_id TEXT PRIMARY KEY, state TEXT NOT NULL, started_at TEXT NOT NULL,
  updated_at TEXT NOT NULL, completed_at TEXT, current_source_id TEXT,
  candidate_count INTEGER NOT NULL DEFAULT 0, imported_count INTEGER NOT NULL DEFAULT 0,
  duplicate_count INTEGER NOT NULL DEFAULT 0, rejected_count INTEGER NOT NULL DEFAULT 0,
  last_error TEXT
);
CREATE TABLE IF NOT EXISTS vacuum_batches (
  run_id TEXT PRIMARY KEY REFERENCES vacuum_runs(run_id), source_id TEXT NOT NULL,
  payload_json TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
  source_sha TEXT NOT NULL DEFAULT '', end_position INTEGER NOT NULL DEFAULT 0,
  candidate_count INTEGER NOT NULL DEFAULT 0, source_total_count INTEGER NOT NULL DEFAULT 0,
  duplicate_count INTEGER NOT NULL DEFAULT 0,
  rejected_count INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL CHECK(state IN ('staged','committing','committed','published','retry')),
  commit_sha TEXT, error_code TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vacuum_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, source_id TEXT,
  from_state TEXT, to_state TEXT NOT NULL, reason_code TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vacuum_events_run ON vacuum_events(run_id,id);
CREATE TABLE IF NOT EXISTS remote_actions (
  action_key TEXT PRIMARY KEY, issue_id INTEGER NOT NULL REFERENCES submissions(issue_id),
  action_type TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('running','retry','complete')),
  remote_id TEXT, error_code TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_remote_actions_issue ON remote_actions(issue_id, action_type);
CREATE TABLE IF NOT EXISTS publication_jobs (
  issue_id INTEGER PRIMARY KEY REFERENCES submissions(issue_id), repository_id INTEGER NOT NULL,
  project_json TEXT NOT NULL, payload_sha256 TEXT NOT NULL, issue_body_sha256 TEXT NOT NULL,
  expected_owner_id INTEGER NOT NULL, owner_type TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('queued','retry','published')),
  commit_sha TEXT, error_code TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(repository_id)
);
CREATE INDEX IF NOT EXISTS idx_publication_jobs_state ON publication_jobs(state, updated_at);
"""

REQUIRED_TABLES = {
    "submissions", "decisions", "projects", "authors", "author_usernames",
    "author_violations", "ownership_checks", "organization_authorization_requests", "sync_state",
}

def utc_iso(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("timezone-aware UTC timestamp required")
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def re_safe_code(value: str) -> bool:
    return bool(value) and len(value) <= 80 and all(
        char.isascii() and (char.isalnum() or char in "_.-") for char in value
    )

class CatalogStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize_database()

    def _initialize_database(self) -> None:
        with self.connect() as db:
            db.executescript(SCHEMA)
            db.execute("UPDATE authors SET next_eligible_at=NULL WHERE next_eligible_at IS NOT NULL")
            existing = {row["name"] for row in db.execute("PRAGMA table_info(projects)")}
            for name, sql_type in (
                ("author_user_id", "INTEGER"), ("author_login", "TEXT"),
                ("owner_id", "INTEGER"), ("owner_type", "TEXT"),
                ("verification_status", "TEXT NOT NULL DEFAULT 'Owner Verified'"),
                ("provenance_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("github_description", "TEXT NOT NULL DEFAULT ''"),
                ("github_topics_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("aip_tags_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("languages_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("license_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("full_name", "TEXT NOT NULL DEFAULT ''"),
            ):
                if name not in existing:
                    db.execute(f"ALTER TABLE projects ADD COLUMN {name} {sql_type}")
            decision_columns = {row["name"] for row in db.execute("PRAGMA table_info(decisions)")}
            if "details_json" not in decision_columns:
                db.execute("ALTER TABLE decisions ADD COLUMN details_json TEXT NOT NULL DEFAULT '[]'")
            publication_columns = {row["name"] for row in db.execute("PRAGMA table_info(publication_jobs)")}
            if publication_columns and "issue_body_sha256" not in publication_columns:
                db.execute("ALTER TABLE publication_jobs ADD COLUMN issue_body_sha256 TEXT NOT NULL DEFAULT ''")
            if publication_columns and "expected_owner_id" not in publication_columns:
                db.execute("ALTER TABLE publication_jobs ADD COLUMN expected_owner_id INTEGER NOT NULL DEFAULT 0")
            if publication_columns and "owner_type" not in publication_columns:
                db.execute("ALTER TABLE publication_jobs ADD COLUMN owner_type TEXT NOT NULL DEFAULT 'Unknown'")

    @staticmethod
    def inspect_database(path: str | Path) -> dict[str, int | str]:
        """Validate a SQLite catalog without modifying the inspected file."""
        database_path = Path(path).resolve(strict=True)
        if not database_path.is_file():
            raise ValueError("Backup path is not a file")
        db = sqlite3.connect(database_path.as_uri() + "?mode=ro", uri=True, timeout=15)
        try:
            integrity = [str(row[0]) for row in db.execute("PRAGMA integrity_check").fetchall()]
            if integrity != ["ok"]:
                raise ValueError("SQLite integrity check failed: " + "; ".join(integrity[:5]))
            tables = {
                str(row[0]) for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            missing = sorted(REQUIRED_TABLES - tables)
            if missing:
                raise ValueError("Backup is missing required tables: " + ", ".join(missing))
            foreign_key_errors = db.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_key_errors:
                raise ValueError(f"SQLite foreign key check failed ({len(foreign_key_errors)} error(s))")
            submissions = int(db.execute("SELECT COUNT(*) FROM submissions").fetchone()[0])
            projects = int(db.execute("SELECT COUNT(*) FROM projects").fetchone()[0])
            return {
                "integrity": "ok", "table_count": len(tables),
                "submission_count": submissions, "project_count": projects,
            }
        except sqlite3.DatabaseError as exc:
            raise ValueError(f"File is not a valid AIP SQLite database: {exc}") from exc
        finally:
            db.close()

    def create_backup(self, target: str | Path) -> Path:
        """Create and validate a consistent SQLite backup without overwriting files."""
        destination = Path(target).resolve(strict=False)
        source = Path(self.path).resolve(strict=False)
        if destination == source:
            raise ValueError("Backup destination must differ from the live database")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise FileExistsError(f"Backup already exists: {destination}")
        temporary = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
        source_db = destination_db = None
        try:
            source_db = sqlite3.connect(self.path, timeout=15)
            destination_db = sqlite3.connect(temporary, timeout=15)
            source_db.backup(destination_db)
            destination_db.close()
            destination_db = None
            source_db.close()
            source_db = None
            self.inspect_database(temporary)
            os.replace(temporary, destination)
            return destination
        finally:
            if destination_db is not None:
                destination_db.close()
            if source_db is not None:
                source_db.close()
            temporary.unlink(missing_ok=True)

    def restore_backup(self, backup: str | Path, *, safety_backup_path: str | Path) -> dict[str, int | str]:
        """Validate and stage a backup, preserve the current DB, then atomically replace it."""
        source = Path(backup).resolve(strict=True)
        live = Path(self.path).resolve(strict=False)
        safety = Path(safety_backup_path).resolve(strict=False)
        if source == live:
            raise ValueError("Cannot restore the live database as its own backup")
        if safety in {source, live}:
            raise ValueError("Safety backup must use a separate path")
        if source == safety:
            raise ValueError("Restore source and safety backup must differ")

        self.inspect_database(source)
        live.parent.mkdir(parents=True, exist_ok=True)
        if Path(str(live) + "-wal").exists() or Path(str(live) + "-shm").exists():
            raise RuntimeError("Close other AIP database users before restoring a backup")

        staged = live.with_name(f".{live.name}.{uuid4().hex}.restore")
        try:
            shutil.copy2(source, staged)
            self.inspect_database(staged)
            # Run the normal schema migrations against the staged copy before it can
            # replace the live database, so migration failures leave live data intact.
            CatalogStore(staged)
            report = self.inspect_database(staged)
            if live.exists():
                self.create_backup(safety)
            os.replace(staged, live)
            return report
        finally:
            staged.unlink(missing_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=15, isolation_level="DEFERRED")
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA busy_timeout=15000")
            with db:
                yield db
        finally:
            db.close()

    def record_submission(self, *, issue_id: int, user_id: int, created_at: datetime,
                          repository_id: int | None, body_sha256: str) -> bool:
        """Insert a submission once; edits update only current body/repo, not quota time."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT user_id, created_at FROM submissions WHERE issue_id=?", (issue_id,)).fetchone()
            if row:
                if row["user_id"] != user_id or row["created_at"] != utc_iso(created_at):
                    raise ValueError("immutable issue identity or creation time changed")
                db.execute(
                    "UPDATE submissions SET repository_id=COALESCE(?,repository_id), body_sha256=? WHERE issue_id=?",
                    (repository_id, body_sha256, issue_id),
                )
                return False
            db.execute("INSERT INTO submissions(issue_id,user_id,created_at,repository_id,body_sha256) VALUES(?,?,?,?,?)",
                       (issue_id,user_id,utc_iso(created_at),repository_id,body_sha256))
            return True

    def get_submission(self, issue_id: int) -> dict[str, object] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT issue_id,user_id,created_at,repository_id,body_sha256,state FROM submissions WHERE issue_id=?",
                (issue_id,),
            ).fetchone()
        return dict(row) if row else None

    def record_author_snapshot(
        self, *, user_id: int, login: str, profile_url: str,
        submitted_at: datetime, is_new_submission: bool,
    ) -> None:
        stamp = utc_iso(submitted_at)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """INSERT INTO author_usernames(user_id,login,first_seen_at,last_seen_at) VALUES(?,?,?,?)
                   ON CONFLICT(user_id,login) DO UPDATE SET last_seen_at=excluded.last_seen_at""",
                (user_id, login, stamp, stamp),
            )
            old = db.execute(
                "SELECT login,profile_url,first_submission_at,last_submission_at,next_eligible_at,total_submissions "
                "FROM authors WHERE user_id=?", (user_id,)
            ).fetchone()
            if old:
                latest = max(filter(None, (old["last_submission_at"], stamp))) if is_new_submission else old["last_submission_at"]
                first = min(filter(None, (old["first_submission_at"], stamp))) if is_new_submission else old["first_submission_at"]
                next_at = None
                db.execute(
                    """UPDATE authors SET login=?,profile_url=?,first_submission_at=?,last_submission_at=?,
                       next_eligible_at=?,total_submissions=total_submissions+? WHERE user_id=?""",
                    (login, profile_url, first, latest, next_at, int(is_new_submission), user_id),
                )
            else:
                next_at = None
                db.execute(
                    """INSERT INTO authors(user_id,login,profile_url,first_submission_at,last_submission_at,
                       next_eligible_at,total_submissions) VALUES(?,?,?,?,?,?,?)""",
                    (user_id, login, profile_url, stamp if is_new_submission else None,
                     stamp if is_new_submission else None, next_at, int(is_new_submission)),
                )

    def save_ownership_check(
        self, *, issue_id: int, repository_id: int, applicant_user_id: int,
        repository_owner_id: int | None, owner_type: str, result: str, checked_at: datetime,
    ) -> None:
        with self.connect() as db:
            db.execute(
                """INSERT INTO ownership_checks(issue_id,repository_id,applicant_user_id,
                   repository_owner_id,owner_type,result,checked_at) VALUES(?,?,?,?,?,?,?)""",
                (issue_id, repository_id, applicant_user_id, repository_owner_id,
                 owner_type, result, utc_iso(checked_at)),
            )

    def latest_ownership_check(self, issue_id: int) -> dict[str, object] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT issue_id,repository_id,applicant_user_id,repository_owner_id,owner_type,result,checked_at "
                "FROM ownership_checks WHERE issue_id=? ORDER BY id DESC LIMIT 1", (issue_id,),
            ).fetchone()
        return dict(row) if row else None

    def first_decision_at(self, issue_id: int, status: str) -> datetime | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT decided_at FROM decisions WHERE issue_id=? AND status=? ORDER BY id LIMIT 1",
                (issue_id, status),
            ).fetchone()
        return datetime.fromisoformat(row[0]) if row else None

    def request_organization_authorization(
        self, *, repository_id: int, organization_id: int, applicant_user_id: int,
        issue_id: int, created_at: datetime, evidence_url: str | None = None,
    ) -> None:
        with self.connect() as db:
            db.execute(
                """INSERT INTO organization_authorization_requests(repository_id,organization_id,
                   applicant_user_id,issue_id,status,created_at,evidence_url) VALUES(?,?,?,?,?,?,?)
                   ON CONFLICT(repository_id,applicant_user_id) DO UPDATE SET
                   issue_id=excluded.issue_id,evidence_url=excluded.evidence_url""",
                (repository_id, organization_id, applicant_user_id, issue_id, "pending",
                 utc_iso(created_at), evidence_url),
            )

    def prior_submissions(self, user_id: int) -> tuple[PriorSubmission, ...]:
        with self.connect() as db:
            rows = db.execute("SELECT issue_id,user_id,created_at,repository_id,state FROM submissions WHERE user_id=? ORDER BY created_at,issue_id", (user_id,)).fetchall()
        return tuple(PriorSubmission(r["user_id"], datetime.fromisoformat(r["created_at"]), r["repository_id"], r["issue_id"], r["state"] in {"queued","retry","pending","accepted"}) for r in rows)

    def save_decision(self, issue_id: int, decision: Decision, input_sha256: str, decided_at: datetime) -> None:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT user_id,state FROM submissions WHERE issue_id=?", (issue_id,)).fetchone()
            if not row:
                raise KeyError(f"unknown issue {issue_id}")
            db.execute("INSERT INTO decisions(issue_id,ruleset_version,status,reason_codes_json,details_json,input_sha256,decided_at) VALUES(?,?,?,?,?,?,?)",
                       (issue_id, decision.ruleset_version, decision.status,
                        json.dumps(decision.reason_codes), json.dumps(decision.details),
                        input_sha256, utc_iso(decided_at)))
            db.execute("UPDATE submissions SET state=? WHERE issue_id=?", (decision.status, issue_id))
            user_id, old_state = row["user_id"], row["state"]
            if old_state != decision.status:
                if old_state == "accepted":
                    db.execute("UPDATE authors SET accepted_count=MAX(0,accepted_count-1) WHERE user_id=?", (user_id,))
                elif old_state == "rejected":
                    db.execute("UPDATE authors SET rejected_count=MAX(0,rejected_count-1) WHERE user_id=?", (user_id,))
                if decision.status == "accepted":
                    db.execute("UPDATE authors SET accepted_count=accepted_count+1 WHERE user_id=?", (user_id,))
                elif decision.status == "rejected":
                    db.execute("UPDATE authors SET rejected_count=rejected_count+1 WHERE user_id=?", (user_id,))
            if decision.status == "rejected":
                for code in decision.reason_codes:
                    db.execute(
                        "INSERT OR IGNORE INTO author_violations(user_id,issue_id,reason_code,observed_at) VALUES(?,?,?,?)",
                        (user_id, issue_id, code, utc_iso(decided_at)),
                    )

    def set_sync_state(self, key: str, value: str) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO sync_state(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key,value))

    def get_sync_state(self, key: str) -> str | None:
        with self.connect() as db:
            row = db.execute("SELECT value FROM sync_state WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def recover_orphaned_vacuum_runs(self, *, now: datetime) -> int:
        """Close failed pre-staging runs that have no batch to recover."""
        stamp = utc_iso(now)
        with self.connect() as db:
            cursor = db.execute(
                """UPDATE vacuum_runs SET state='ERROR',updated_at=?,completed_at=?,
                   last_error='orphaned_run_recovered'
                   WHERE state='RECOVERY' AND run_id NOT IN (SELECT run_id FROM vacuum_batches)""",
                (stamp, stamp),
            )
            return cursor.rowcount

    def vacuum_source_state(self, source_id: str) -> dict[str, object] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM vacuum_source_state WHERE source_id=?", (source_id,)).fetchone()
        return dict(row) if row else None

    def vacuum_source_states(self) -> list[dict[str, object]]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM vacuum_source_state ORDER BY source_id").fetchall()
        return [dict(row) for row in rows]

    def update_vacuum_source_state(
        self, source_id: str, *, updated_at: datetime, repository_id: int | None = None,
        last_processed_sha: str | None = None, last_etag: str | None = None,
        position: int | None = None, discovered_count: int | None = None,
        imported_count: int | None = None, duplicate_count: int | None = None,
        processing_state: str | None = None, last_error: str | None = None,
    ) -> None:
        """Upsert local scan progress; immutable legal policy stays in the source registry."""
        safe_error = last_error if last_error and re_safe_code(last_error) else None
        stamp = utc_iso(updated_at)
        with self.connect() as db:
            db.execute(
                """INSERT INTO vacuum_source_state(source_id,repository_id,last_processed_sha,last_etag,position,
                   discovered_count,imported_count,duplicate_count,processing_state,last_error,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET
                   repository_id=COALESCE(excluded.repository_id,vacuum_source_state.repository_id),
                   last_processed_sha=COALESCE(excluded.last_processed_sha,vacuum_source_state.last_processed_sha),
                   last_etag=COALESCE(excluded.last_etag,vacuum_source_state.last_etag),
                   position=COALESCE(?,vacuum_source_state.position),
                   discovered_count=COALESCE(?,vacuum_source_state.discovered_count),
                   imported_count=COALESCE(?,vacuum_source_state.imported_count),
                   duplicate_count=COALESCE(?,vacuum_source_state.duplicate_count),
                   processing_state=COALESCE(?,vacuum_source_state.processing_state),
                   last_error=?,updated_at=excluded.updated_at""",
                (source_id, repository_id, last_processed_sha, last_etag, position or 0,
                 discovered_count or 0, imported_count or 0, duplicate_count or 0,
                 processing_state or "DISABLED", safe_error, stamp,
                 position, discovered_count, imported_count, duplicate_count, processing_state, safe_error),
            )

    def checkpoint_vacuum_candidate(
        self, *, source_id: str, source_sha: str, candidate_index: int, candidate_url: str,
        state: str, now: datetime, project: dict[str, object] | None = None,
    ) -> None:
        """Persist one resolved source link and advance its cursor atomically."""
        if candidate_index < 0 or state not in {"candidate", "duplicate", "rejected", "owner_held"}:
            raise ValueError("Invalid candidate checkpoint")
        payload = json.dumps(project, ensure_ascii=False, sort_keys=True, separators=(",", ":")) if project else None
        stamp = utc_iso(now)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """INSERT INTO vacuum_candidate_checkpoints(source_id,source_sha,candidate_index,candidate_url,state,project_json,updated_at)
                   VALUES(?,?,?,?,?,?,?) ON CONFLICT(source_id,source_sha,candidate_index) DO UPDATE SET
                   candidate_url=excluded.candidate_url,state=excluded.state,project_json=excluded.project_json,
                   updated_at=excluded.updated_at""",
                (source_id, source_sha, candidate_index, candidate_url, state, payload, stamp),
            )
            db.execute(
                """UPDATE vacuum_source_state SET position=MAX(position,?),last_processed_sha=?,processing_state='SCANNING',
                   last_error=NULL,updated_at=? WHERE source_id=?""",
                (candidate_index + 1, source_sha, stamp, source_id),
            )

    def pending_vacuum_candidate_items(self, source_id: str, source_sha: str) -> list[dict[str, object]]:
        with self.connect() as db:
            rows = db.execute(
                """SELECT candidate_index,candidate_url,project_json FROM vacuum_candidate_checkpoints
                   WHERE source_id=? AND source_sha=? AND state='candidate' AND project_json IS NOT NULL
                   ORDER BY candidate_index""", (source_id, source_sha),
            ).fetchall()
        return [{"candidate_index": int(row["candidate_index"]), "candidate_url": str(row["candidate_url"]),
                 "project": json.loads(row["project_json"])} for row in rows]

    def requeue_legacy_vacuum_batch(self, run_id: str, *, now: datetime) -> int:
        """Convert an uncommitted pre-checkpoint batch into individually recoverable projects."""
        stamp = utc_iso(now)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            batch = db.execute("SELECT * FROM vacuum_batches WHERE run_id=?", (run_id,)).fetchone()
            if batch is None or batch["state"] == "published":
                raise ValueError("Legacy vacuum batch is not eligible for requeue")
            projects = json.loads(batch["payload_json"])
            if len(projects) <= 10:
                raise ValueError("Only oversized legacy batches need checkpoint requeue")
            start_position = max(0, int(batch["end_position"]) - int(batch["candidate_count"]))
            for offset, project in enumerate(projects):
                candidate_index = start_position + offset
                db.execute(
                    """INSERT INTO vacuum_candidate_checkpoints(source_id,source_sha,candidate_index,candidate_url,state,project_json,updated_at)
                       VALUES(?,?,?,?,?,?,?) ON CONFLICT(source_id,source_sha,candidate_index) DO UPDATE SET
                       candidate_url=excluded.candidate_url,state=excluded.state,project_json=excluded.project_json,
                       updated_at=excluded.updated_at""",
                    (str(batch["source_id"]), str(batch["source_sha"]), candidate_index,
                     str(project.get("url", "")), "candidate",
                     json.dumps(project, ensure_ascii=False, sort_keys=True, separators=(",", ":")), stamp),
                )
            db.execute(
                "UPDATE vacuum_batches SET state='retry',error_code='legacy_batch_split_into_checkpoints',updated_at=? WHERE run_id=?",
                (stamp, run_id),
            )
            db.execute(
                "UPDATE vacuum_runs SET state='ERROR',updated_at=?,completed_at=?,last_error='legacy_batch_split_into_checkpoints' WHERE run_id=?",
                (stamp, stamp, run_id),
            )
            db.execute(
                """UPDATE vacuum_source_state SET position=?,last_processed_sha=?,processing_state='READY',
                   last_error=NULL,updated_at=? WHERE source_id=?""",
                (start_position, str(batch["source_sha"]), stamp, str(batch["source_id"])),
            )
            return len(projects)

    def pending_vacuum_projects(self, source_id: str, source_sha: str) -> list[dict[str, object]]:
        with self.connect() as db:
            rows = db.execute(
                """SELECT project_json FROM vacuum_candidate_checkpoints
                   WHERE source_id=? AND source_sha=? AND state='candidate' AND project_json IS NOT NULL
                   ORDER BY candidate_index""", (source_id, source_sha),
            ).fetchall()
        return [json.loads(row["project_json"]) for row in rows]

    def set_vacuum_source_activation(
        self, source_id: str, *, activated: bool, now: datetime,
        operator_approved_at: datetime | None = None,
    ) -> None:
        """Persist operator activation separately from the versioned legal evidence."""
        stamp = utc_iso(now)
        approved = utc_iso(operator_approved_at) if operator_approved_at else None
        with self.connect() as db:
            db.execute(
                """INSERT INTO vacuum_source_state(source_id,activated,operator_approved_at,updated_at)
                   VALUES(?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET activated=excluded.activated,
                   operator_approved_at=CASE WHEN excluded.activated=1 THEN excluded.operator_approved_at ELSE NULL END,
                   updated_at=excluded.updated_at""",
                (source_id, int(activated), approved, stamp),
            )

    def vacuum_imported_repository_ids(self) -> set[int]:
        with self.connect() as db:
            rows = db.execute("SELECT repository_id FROM vacuum_imports").fetchall()
        return {int(row[0]) for row in rows}

    def vacuum_is_excluded(self, repository_id: int) -> bool:
        with self.connect() as db:
            row = db.execute("SELECT 1 FROM vacuum_exclusions WHERE repository_id=?", (repository_id,)).fetchone()
        return row is not None

    def exclude_vacuum_repository(
        self, repository_id: int, *, reason_code: str, verified_request_sha256: str, now: datetime,
    ) -> None:
        """Record an owner-verified removal so future scans cannot resurrect a listing."""
        if repository_id <= 0 or not re_safe_code(reason_code):
            raise ValueError("A stable repository ID and safe reason code are required")
        if len(verified_request_sha256) != 64 or any(c not in "0123456789abcdef" for c in verified_request_sha256):
            raise ValueError("Owner removal request must be identified by SHA-256")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """INSERT INTO vacuum_exclusions(repository_id,reason_code,excluded_at,verified_request_sha256)
                   VALUES(?,?,?,?) ON CONFLICT(repository_id) DO UPDATE SET reason_code=excluded.reason_code,
                   excluded_at=excluded.excluded_at,verified_request_sha256=excluded.verified_request_sha256""",
                (repository_id, reason_code, utc_iso(now), verified_request_sha256),
            )
            db.execute("UPDATE projects SET status='removed' WHERE repository_id=? AND source='discovered'", (repository_id,))

    def create_vacuum_run(self, run_id: str, *, now: datetime) -> None:
        stamp = utc_iso(now)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            active = db.execute(
                "SELECT run_id FROM vacuum_runs WHERE state NOT IN ('COMPLETED','STOPPED','ERROR') LIMIT 1"
            ).fetchone()
            if active:
                raise RuntimeError("Another vacuum run is active")
            db.execute(
                "INSERT INTO vacuum_runs(run_id,state,started_at,updated_at) VALUES(?,?,?,?)",
                (run_id, "STARTING", stamp, stamp),
            )

    def vacuum_event(
        self, *, run_id: str, source_id: str | None, from_state: str | None,
        to_state: str, reason_code: str, now: datetime,
    ) -> None:
        if not re_safe_code(reason_code):
            reason_code = "state_transition"
        with self.connect() as db:
            db.execute(
                "INSERT INTO vacuum_events(run_id,source_id,from_state,to_state,reason_code,created_at) VALUES(?,?,?,?,?,?)",
                (run_id, source_id, from_state, to_state, reason_code, utc_iso(now)),
            )
            db.execute(
                "UPDATE vacuum_runs SET state=?,current_source_id=?,updated_at=? WHERE run_id=?",
                (to_state, source_id, utc_iso(now), run_id),
            )

    def stage_vacuum_batch(
        self, *, run_id: str, source_id: str, projects: list[dict[str, object]],
        source_sha: str, end_position: int, candidate_count: int, source_total_count: int,
        duplicate_count: int, rejected_count: int, now: datetime,
    ) -> str:
        payload = json.dumps(projects, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        stamp = utc_iso(now)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload_sha256,state FROM vacuum_batches WHERE run_id=?", (run_id,)).fetchone()
            if row:
                if row["payload_sha256"] != digest:
                    raise ValueError("A staged vacuum batch cannot be changed during recovery")
                return str(row["payload_sha256"])
            db.execute(
                """INSERT INTO vacuum_batches(run_id,source_id,payload_json,payload_sha256,source_sha,end_position,
                   candidate_count,source_total_count,duplicate_count,rejected_count,state,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (run_id, source_id, payload, digest, source_sha, end_position, candidate_count, source_total_count,
                 duplicate_count, rejected_count, "staged", stamp, stamp),
            )
            db.execute("UPDATE vacuum_runs SET state='COMMITTING_BATCH',updated_at=? WHERE run_id=?", (stamp, run_id))
        return digest

    def vacuum_batch(self, run_id: str) -> dict[str, object] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM vacuum_batches WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            return None
        result = dict(row)
        result["projects"] = json.loads(result.pop("payload_json"))
        return result

    def finalize_vacuum_batch(
        self, *, run_id: str, commit_sha: str, now: datetime,
    ) -> None:
        """Reconcile a remote commit into local projects and import IDs exactly once."""
        if not re.fullmatch(r"[0-9a-f]{40,64}", commit_sha):
            raise ValueError("Published commit SHA is invalid")
        stamp = utc_iso(now)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            batch = db.execute("SELECT * FROM vacuum_batches WHERE run_id=?", (run_id,)).fetchone()
            if batch is None:
                raise KeyError("Vacuum batch is missing")
            if batch["state"] in {"committed", "published"}:
                return
            projects = json.loads(batch["payload_json"])
            inserted = 0
            for project in projects:
                repository_id = int(project["repository_id"])
                if db.execute("SELECT 1 FROM vacuum_exclusions WHERE repository_id=?", (repository_id,)).fetchone():
                    continue
                if db.execute("SELECT 1 FROM vacuum_imports WHERE repository_id=?", (repository_id,)).fetchone():
                    continue
                db.execute(
                    """INSERT INTO projects(repository_id,name,url,description,category,topics_json,status,added_at,
                       source,author_user_id,author_login,owner_id,owner_type,verification_status,provenance_json)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (repository_id, str(project["name"]), str(project["url"]), str(project["description"]),
                     str(project["category"]), json.dumps(project.get("topics", [])), "active",
                     str(project["added_at"]), "discovered", None, None, project.get("owner_id"),
                     str(project.get("owner_type", "User")), "Discovered",
                     json.dumps(project.get("provenance", {}), ensure_ascii=False, sort_keys=True)),
                )
                inserted += 1
                provenance = project.get("provenance", {})
                db.execute(
                    """INSERT INTO vacuum_imports(repository_id,source_id,source_repository,source_file,
                       source_commit_sha,imported_at,project_sha256) VALUES(?,?,?,?,?,?,?)""",
                    (repository_id, str(batch["source_id"]), str(provenance.get("source_repository", "")),
                     str(provenance.get("source_file", "")), str(provenance.get("source_commit_sha", "")),
                     stamp, hashlib.sha256(json.dumps(project, sort_keys=True, ensure_ascii=False).encode()).hexdigest()),
                )
            db.execute(
                "UPDATE vacuum_batches SET state='committed',commit_sha=?,error_code=NULL,updated_at=? WHERE run_id=?",
                (commit_sha, stamp, run_id),
            )
            db.execute(
                """UPDATE vacuum_candidate_checkpoints SET state='published',updated_at=?
                   WHERE source_id=? AND source_sha=? AND candidate_index<? AND state='candidate'""",
                (stamp, str(batch["source_id"]), str(batch["source_sha"]), int(batch["end_position"])),
            )
            db.execute("UPDATE vacuum_runs SET state='WAITING_FOR_DEPLOYMENT',updated_at=? WHERE run_id=?", (stamp, run_id))
            db.execute(
                """UPDATE vacuum_source_state SET position=?,last_processed_sha=?,
                   discovered_count=discovered_count+?,imported_count=imported_count+?,
                   duplicate_count=duplicate_count+?,processing_state='PUBLISHED_AWAITING_DEPLOYMENT',
                   updated_at=?,last_error=NULL WHERE source_id=?""",
                (int(batch["end_position"]), str(batch["source_sha"]), int(batch["candidate_count"]), inserted,
                 int(batch["duplicate_count"]), stamp, str(batch["source_id"])),
            )

    def complete_vacuum_deployment(self, run_id: str, *, now: datetime) -> None:
        stamp = utc_iso(now)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            batch = db.execute("SELECT source_id,end_position,source_total_count FROM vacuum_batches WHERE run_id=?", (run_id,)).fetchone()
            if batch is None:
                raise KeyError("Vacuum batch is missing")
            db.execute("UPDATE vacuum_batches SET state='published',updated_at=? WHERE run_id=?", (stamp, run_id))
            db.execute(
                """UPDATE vacuum_source_state SET position=CASE WHEN position>=? THEN 0 ELSE position END,
                   processing_state=CASE WHEN position>=? THEN 'COMPLETE' ELSE 'READY' END,
                   updated_at=?,last_error=NULL WHERE source_id=?""",
                (int(batch["source_total_count"]), int(batch["source_total_count"]), stamp, str(batch["source_id"])),
            )
            db.execute(
                "UPDATE vacuum_runs SET state='COMPLETED',updated_at=?,completed_at=? WHERE run_id=?",
                (stamp, stamp, run_id),
            )

    def fail_vacuum_batch(self, run_id: str, *, error_code: str, now: datetime) -> None:
        safe_error = error_code if re_safe_code(error_code) else "vacuum_error"
        with self.connect() as db:
            db.execute(
                "UPDATE vacuum_batches SET state='retry',error_code=?,updated_at=? WHERE run_id=? AND state='staged'",
                (safe_error, utc_iso(now), run_id),
            )

    def complete_vacuum_run(self, run_id: str, *, state: str, now: datetime, error_code: str | None = None) -> None:
        if state not in {"COMPLETED", "STOPPED", "ERROR", "RECOVERY"}:
            raise ValueError("Invalid terminal vacuum run state")
        safe_error = error_code if error_code and re_safe_code(error_code) else None
        with self.connect() as db:
            db.execute(
                "UPDATE vacuum_runs SET state=?,updated_at=?,completed_at=?,last_error=? WHERE run_id=?",
                (state, utc_iso(now), utc_iso(now), safe_error, run_id),
            )

    def vacuum_runs(self, limit: int = 100) -> list[dict[str, object]]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM vacuum_runs ORDER BY started_at DESC LIMIT ?", (max(1, min(int(limit), 500)),)
            ).fetchall()
        return [dict(row) for row in rows]

    def begin_remote_action(
        self, *, action_key: str, issue_id: int, action_type: str, payload_sha256: str,
        now: datetime, lease: timedelta = timedelta(minutes=2),
    ) -> bool:
        """Claim or recover a journal action; completed actions are immutable no-ops."""
        if len(action_key) != 64 or any(c not in "0123456789abcdef" for c in action_key):
            raise ValueError("Remote action key must be a lowercase SHA-256 digest")
        if len(payload_sha256) != 64 or any(c not in "0123456789abcdef" for c in payload_sha256):
            raise ValueError("Remote action payload must be identified by a SHA-256 digest")
        stamp = utc_iso(now)
        expired_before = utc_iso(now - lease)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM remote_actions WHERE action_key=?", (action_key,)).fetchone()
            if row:
                if int(row["issue_id"]) != int(issue_id) or row["action_type"] != action_type:
                    raise ValueError("Remote action key is already bound to another action")
                if row["payload_sha256"] != payload_sha256:
                    raise ValueError("Remote action payload changed after it was journaled")
                if row["state"] == "complete":
                    return False
                if row["state"] == "running" and row["updated_at"] > expired_before:
                    return False
                db.execute(
                    "UPDATE remote_actions SET state='running',error_code=NULL,updated_at=? WHERE action_key=?",
                    (stamp, action_key),
                )
                return True
            db.execute(
                """INSERT INTO remote_actions(action_key,issue_id,action_type,payload_sha256,state,
                   created_at,updated_at) VALUES(?,?,?,?,?,?,?)""",
                (action_key, issue_id, action_type, payload_sha256, "running", stamp, stamp),
            )
            return True

    def complete_remote_action(
        self, action_key: str, *, remote_id: str | None, now: datetime,
    ) -> None:
        with self.connect() as db:
            cursor = db.execute(
                "UPDATE remote_actions SET state='complete',remote_id=?,error_code=NULL,updated_at=? "
                "WHERE action_key=? AND state='running'",
                (remote_id, utc_iso(now), action_key),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"remote action is not currently running: {action_key}")

    def retry_remote_action(self, action_key: str, *, error_code: str, now: datetime) -> None:
        """Store a non-sensitive error class/status only; never persist response text or credentials."""
        safe_code = (
            error_code if 0 < len(error_code) <= 80 and all(
                c.isascii() and (c.isalnum() or c in "_.-") for c in error_code
            ) else "remote_error"
        )
        with self.connect() as db:
            cursor = db.execute(
                "UPDATE remote_actions SET state='retry',error_code=?,updated_at=? "
                "WHERE action_key=? AND state='running'",
                (safe_code, utc_iso(now), action_key),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"remote action is not currently running: {action_key}")

    def remote_action(self, action_key: str) -> dict[str, object] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT action_key,issue_id,action_type,payload_sha256,state,remote_id,error_code,created_at,updated_at "
                "FROM remote_actions WHERE action_key=?", (action_key,),
            ).fetchone()
        return dict(row) if row else None

    def pending_remote_actions(self) -> list[dict[str, object]]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT action_key,issue_id,action_type,state,error_code,updated_at FROM remote_actions "
                "WHERE state<>'complete' ORDER BY updated_at,action_key"
            ).fetchall()
        return [dict(row) for row in rows]

    def prepare_publication_job(
        self, *, issue_id: int, repository_id: int, project: dict[str, object],
        issue_body_sha256: str, expected_owner_id: int, owner_type: str, now: datetime,
    ) -> dict[str, object]:
        """Persist an immutable public project snapshot before the remote commit starts."""
        if int(project.get("repository_id", -1)) != int(repository_id):
            raise ValueError("Publication job repository ID does not match the project snapshot")
        if len(issue_body_sha256) != 64 or any(c not in "0123456789abcdef" for c in issue_body_sha256):
            raise ValueError("Publication job issue snapshot must be identified by a SHA-256 digest")
        project_json = json.dumps(project, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        payload_sha256 = hashlib.sha256(project_json.encode("utf-8")).hexdigest()
        stamp = utc_iso(now)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM publication_jobs WHERE issue_id=?", (issue_id,)).fetchone()
            if row:
                if (
                    int(row["repository_id"]) != int(repository_id)
                ):
                    raise ValueError("Publication repository identity changed after it was queued")
                if (
                    row["payload_sha256"] != payload_sha256
                    or row["issue_body_sha256"] != issue_body_sha256
                    or int(row["expected_owner_id"]) != int(expected_owner_id)
                    or row["owner_type"] != owner_type
                ):
                    if row["state"] == "published":
                        raise ValueError("A published project snapshot cannot be replaced")
                    db.execute(
                        """UPDATE remote_actions SET state='complete',remote_id='superseded',
                           error_code=NULL,updated_at=? WHERE issue_id=? AND action_type='publish' AND state='retry'""",
                        (stamp, issue_id),
                    )
                    db.execute(
                        """UPDATE publication_jobs SET project_json=?,payload_sha256=?,issue_body_sha256=?,
                           expected_owner_id=?,owner_type=?,state='queued',commit_sha=NULL,error_code=NULL,updated_at=?
                           WHERE issue_id=?""",
                        (project_json, payload_sha256, issue_body_sha256, expected_owner_id, owner_type, stamp, issue_id),
                    )
                    result = db.execute("SELECT * FROM publication_jobs WHERE issue_id=?", (issue_id,)).fetchone()
                    result = dict(result)
                    result["project"] = json.loads(result.pop("project_json"))
                    return result
                result = dict(row)
                result["project"] = json.loads(result.pop("project_json"))
                return result
            try:
                db.execute(
                    """INSERT INTO publication_jobs(issue_id,repository_id,project_json,payload_sha256,
                       issue_body_sha256,expected_owner_id,owner_type,state,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (issue_id, repository_id, project_json, payload_sha256, issue_body_sha256,
                     expected_owner_id, owner_type, "queued", stamp, stamp),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("A publication job already exists for this repository") from exc
            row = db.execute("SELECT * FROM publication_jobs WHERE issue_id=?", (issue_id,)).fetchone()
            result = dict(row)
            result["project"] = json.loads(result.pop("project_json"))
        return result

    def publication_job(self, issue_id: int) -> dict[str, object] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM publication_jobs WHERE issue_id=?", (issue_id,)).fetchone()
        if not row:
            return None
        result = dict(row)
        result["project"] = json.loads(result.pop("project_json"))
        return result

    def update_publication_job(
        self, issue_id: int, *, state: str, now: datetime,
        commit_sha: str | None = None, error_code: str | None = None,
    ) -> None:
        if state not in {"queued", "retry", "published"}:
            raise ValueError("Invalid publication job state")
        safe_error = error_code if error_code and error_code.isascii() and all(
            char.isalnum() or char in "_.-" for char in error_code
        ) and len(error_code) <= 80 else None
        with self.connect() as db:
            cursor = db.execute(
                "UPDATE publication_jobs SET state=?,commit_sha=COALESCE(?,commit_sha),error_code=?,updated_at=? "
                "WHERE issue_id=?",
                (state, commit_sha, safe_error, utc_iso(now), issue_id),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"publication job not found for issue {issue_id}")

    def pending_publication_jobs(self) -> list[dict[str, object]]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT issue_id,repository_id,payload_sha256,state,commit_sha,error_code,updated_at "
                "FROM publication_jobs WHERE state<>'published' ORDER BY updated_at,issue_id"
            ).fetchall()
        return [dict(row) for row in rows]

    def publication_history(self, limit: int = 500) -> list[dict[str, object]]:
        """Return a bounded, secret-free publication journal for the Control Center."""
        with self.connect() as db:
            rows = db.execute(
                "SELECT issue_id,repository_id,state,commit_sha,error_code,created_at,updated_at "
                "FROM publication_jobs ORDER BY updated_at DESC,issue_id DESC LIMIT ?",
                (max(1, min(int(limit), 5000)),),
            ).fetchall()
        return [dict(row) for row in rows]

    def active_repository_ids(self, *, exclude_issue_id: int | None = None) -> set[int]:
        with self.connect() as db:
            if exclude_issue_id is None:
                rows = db.execute(
                    "SELECT DISTINCT repository_id FROM submissions "
                    "WHERE repository_id IS NOT NULL AND state IN ('queued','retry','pending','accepted')"
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT DISTINCT repository_id FROM submissions "
                    "WHERE repository_id IS NOT NULL AND state IN ('queued','retry','pending','accepted') AND issue_id<>?",
                    (exclude_issue_id,),
                ).fetchall()
        return {int(row[0]) for row in rows}

    def catalog_repository_ids(self) -> set[int]:
        with self.connect() as db:
            rows = db.execute("SELECT repository_id FROM projects WHERE status <> 'removed'").fetchall()
        return {int(row[0]) for row in rows}

    def put_project(
        self, *, repository_id: int, name: str, url: str, description: str,
        category: str, topics: Iterable[str], added_at: datetime, status: str = "active",
        source: str = "submission", author_user_id: int | None = None,
        author_login: str | None = None, owner_id: int | None = None, owner_type: str = "User",
        verification_status: str | None = None, provenance: dict[str, object] | None = None,
        github_description: str = "", github_topics: Iterable[str] = (),
        aip_tags: Iterable[str] = (), languages: Iterable[str] = (),
        license_metadata: dict[str, object] | None = None, full_name: str = "",
    ) -> None:
        verified_status = verification_status or ("Discovered" if source == "discovered" else "Owner Verified")
        if verified_status not in {"Discovered", "Owner Verified"}:
            raise ValueError("Invalid project verification status")
        with self.connect() as db:
            db.execute(
                """INSERT INTO projects(repository_id,name,url,description,category,topics_json,status,added_at,source,
                   author_user_id,author_login,owner_id,owner_type,verification_status,provenance_json,
                   github_description,github_topics_json,aip_tags_json,languages_json,license_json,full_name)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(repository_id) DO UPDATE SET
                   name=excluded.name,url=excluded.url,description=excluded.description,
                   category=excluded.category,topics_json=excluded.topics_json,
                   status=excluded.status,source=excluded.source,author_user_id=excluded.author_user_id,
                   author_login=excluded.author_login,owner_id=excluded.owner_id,owner_type=excluded.owner_type,
                   verification_status=excluded.verification_status,provenance_json=excluded.provenance_json,
                   github_description=excluded.github_description,github_topics_json=excluded.github_topics_json,
                   aip_tags_json=excluded.aip_tags_json,languages_json=excluded.languages_json,
                   license_json=excluded.license_json,full_name=excluded.full_name""",
                (repository_id, name, url, description, category,
                 json.dumps(sorted(set(topics))), status, utc_iso(added_at), source,
                 author_user_id, author_login, owner_id, owner_type, verified_status,
                 json.dumps(provenance or {}, ensure_ascii=False, sort_keys=True),
                 github_description[:500], json.dumps(sorted(set(github_topics), key=str.casefold)),
                 json.dumps(sorted(set(aip_tags), key=str.casefold)),
                 json.dumps(sorted(set(languages), key=str.casefold)),
                 json.dumps(license_metadata or {}, ensure_ascii=False, sort_keys=True), full_name),
            )

    def list_projects(self) -> list[dict[str, object]]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT p.repository_id,p.name,p.url,p.description,p.category,p.topics_json,p.status,p.added_at,p.source,"
                "p.author_user_id,COALESCE(a.login,p.author_login) AS author_login,a.profile_url AS author_profile_url,"
                "p.verification_status,p.provenance_json,p.github_description,p.github_topics_json,"
                "p.aip_tags_json,p.languages_json,p.license_json,p.full_name "
                "FROM projects p LEFT JOIN authors a ON a.user_id=p.author_user_id "
                "WHERE p.status <> 'removed' ORDER BY p.name COLLATE NOCASE,p.repository_id"
            ).fetchall()
        return [
            {
                "repository_id": row["repository_id"], "name": row["name"], "url": row["url"],
                "description": row["description"], "category": row["category"],
                "topics": json.loads(row["topics_json"]), "status": row["status"],
                "added_at": row["added_at"], "source": row["source"],
                "author_user_id": row["author_user_id"], "author_login": row["author_login"],
                "author_profile_url": row["author_profile_url"],
                "verification_status": row["verification_status"],
                "provenance": json.loads(row["provenance_json"] or "{}"),
                "github_description": row["github_description"],
                "github_topics": json.loads(row["github_topics_json"] or "[]"),
                "aip_tags": json.loads(row["aip_tags_json"] or "[]"),
                "languages": json.loads(row["languages_json"] or "[]"),
                "license": json.loads(row["license_json"] or "{}"),
                "full_name": row["full_name"],
            }
            for row in rows
        ]

    def rescan_in_progress(self) -> bool:
        """Prevent a discovery batch from publishing over a durable metadata rescan."""
        with self.connect() as db:
            table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='rescan_runs'"
            ).fetchone()
            if not table:
                return False
            row = db.execute(
                "SELECT 1 FROM rescan_runs WHERE state IN ('PREPARING','RUNNING','WAITING_RATE_LIMIT','WAITING_NETWORK','PAUSED','STOP_REQUESTED') LIMIT 1"
            ).fetchone()
        return row is not None

    def dashboard_counts(self) -> dict[str, int]:
        with self.connect() as db:
            submissions = db.execute("SELECT COUNT(*) FROM submissions").fetchone()[0]
            accepted = db.execute("SELECT COUNT(*) FROM submissions WHERE state='accepted'").fetchone()[0]
            rejected = db.execute("SELECT COUNT(*) FROM submissions WHERE state='rejected'").fetchone()[0]
            projects = db.execute("SELECT COUNT(*) FROM projects WHERE status <> 'removed'").fetchone()[0]
            authors = db.execute("SELECT COUNT(*) FROM authors").fetchone()[0]
            queued = db.execute("SELECT COUNT(*) FROM submissions WHERE state IN ('queued','retry','pending')").fetchone()[0]
            errors = db.execute("SELECT COUNT(*) FROM submissions WHERE state='retry'").fetchone()[0]
            duplicates = db.execute(
                "SELECT COUNT(*) FROM (SELECT repository_id FROM submissions WHERE repository_id IS NOT NULL "
                "GROUP BY repository_id HAVING COUNT(*) > 1)"
            ).fetchone()[0]
        return {
            "projects": int(projects), "submissions": int(submissions),
            "accepted": int(accepted), "rejected": int(rejected), "authors": int(authors),
            "queued": int(queued), "errors": int(errors), "duplicates": int(duplicates),
        }

    def list_authors(self) -> list[dict[str, object]]:
        with self.connect() as db:
            rows = db.execute(
                """SELECT a.user_id,a.login,a.profile_url,a.first_submission_at,a.last_submission_at,
                   a.next_eligible_at,a.total_submissions,a.accepted_count,a.rejected_count,
                   COUNT(DISTINCT p.repository_id) AS project_count
                   FROM authors a LEFT JOIN projects p ON p.author_user_id=a.user_id AND p.status<>'removed'
                   GROUP BY a.user_id ORDER BY a.login COLLATE NOCASE"""
            ).fetchall()
        return [dict(row) for row in rows]

    def author_violations(self, user_id: int) -> list[dict[str, object]]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT issue_id,reason_code,observed_at FROM author_violations WHERE user_id=? ORDER BY observed_at",
                (user_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_submissions(self, states: set[str] | None = None) -> list[dict[str, object]]:
        query = """
            SELECT s.issue_id,s.user_id,a.login,s.created_at,s.repository_id,s.state,
                   d.reason_codes_json,d.details_json,d.decided_at
            FROM submissions s
            LEFT JOIN authors a ON a.user_id=s.user_id
            LEFT JOIN decisions d ON d.id=(
              SELECT MAX(d2.id) FROM decisions d2 WHERE d2.issue_id=s.issue_id
            )
        """
        params: tuple[object, ...] = ()
        if states:
            ordered = sorted(states)
            query += " WHERE s.state IN (" + ",".join("?" for _ in ordered) + ")"
            params = tuple(ordered)
        query += " ORDER BY s.created_at DESC,s.issue_id DESC"
        with self.connect() as db:
            rows = db.execute(query, params).fetchall()
        return [
            {
                "issue_id": row["issue_id"], "user_id": row["user_id"], "login": row["login"],
                "created_at": row["created_at"], "repository_id": row["repository_id"],
                "state": row["state"],
                "reason_codes": json.loads(row["reason_codes_json"] or "[]"),
                "details": json.loads(row["details_json"] or "[]"), "decided_at": row["decided_at"],
            }
            for row in rows
        ]

    def audit_entries(self, limit: int = 500) -> list[dict[str, object]]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT id,issue_id,ruleset_version,status,reason_codes_json,details_json,input_sha256,decided_at "
                "FROM decisions ORDER BY id DESC LIMIT ?", (max(1, min(int(limit), 5000)),)
            ).fetchall()
        return [
            {
                "decision_id": row["id"], "issue_id": row["issue_id"],
                "ruleset_version": row["ruleset_version"], "status": row["status"],
                "reason_codes": json.loads(row["reason_codes_json"]),
                "details": json.loads(row["details_json"] or "[]"),
                "input_sha256": row["input_sha256"], "decided_at": row["decided_at"],
            }
            for row in rows
        ]

    def duplicate_repository_groups(self) -> list[dict[str, object]]:
        with self.connect() as db:
            rows = db.execute(
                """SELECT repository_id,COUNT(*) AS issue_count,
                   GROUP_CONCAT(issue_id, ',') AS issue_ids
                   FROM submissions WHERE repository_id IS NOT NULL
                   GROUP BY repository_id HAVING COUNT(*) > 1 ORDER BY issue_count DESC,repository_id"""
            ).fetchall()
        return [{"repository_id": r["repository_id"], "issue_count": r["issue_count"],
                 "issue_ids": r["issue_ids"]} for r in rows]

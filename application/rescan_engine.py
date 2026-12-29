"""Persistent, identity-safe manual refresh of every public catalog project."""
from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
import httpx
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from engine.aip.vacuum import classify_repository
from .github_app import GitHubAPIError, GitHubAppClient
from .public_api import PublicGitHubClient
from .publication import build_catalog_publication


class CatalogRescanEngine:
    TERMINAL = {"updated", "unchanged", "needs_review"}

    def __init__(self, store, public_client: PublicGitHubClient, app_client: GitHubAppClient):
        self.store = store
        self.public = public_client
        self.app = app_client
        self._initialize()

    def _initialize(self) -> None:
        with self.store.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS rescan_runs (
              run_id TEXT PRIMARY KEY, state TEXT NOT NULL, source_sha TEXT NOT NULL,
              snapshot_sha256 TEXT NOT NULL, snapshot_json TEXT NOT NULL,
              started_at TEXT NOT NULL, updated_at TEXT NOT NULL, completed_at TEXT,
              commit_sha TEXT, last_error TEXT, retry_at TEXT
            );
            CREATE TABLE IF NOT EXISTS rescan_queue (
              run_id TEXT NOT NULL REFERENCES rescan_runs(run_id), repository_id INTEGER NOT NULL,
              input_json TEXT NOT NULL, result_json TEXT, state TEXT NOT NULL,
              attempts INTEGER NOT NULL DEFAULT 0, error_code TEXT, updated_at TEXT NOT NULL,
              PRIMARY KEY(run_id, repository_id)
            );
            CREATE INDEX IF NOT EXISTS idx_rescan_queue_state ON rescan_queue(run_id,state,repository_id);
            """)
            run_columns = {row["name"] for row in db.execute("PRAGMA table_info(rescan_runs)")}
            if "retry_at" not in run_columns:
                db.execute("ALTER TABLE rescan_runs ADD COLUMN retry_at TEXT")
            db.execute("UPDATE rescan_queue SET state='queued' WHERE state='running'")

    @staticmethod
    def _stamp(now: datetime | None = None) -> str:
        stamp = now or datetime.now(timezone.utc)
        if stamp.tzinfo is None:
            raise ValueError("Rescan timestamps must include a timezone")
        return stamp.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    def _active_run(self) -> dict[str, Any] | None:
        with self.store.connect() as db:
            row = db.execute(
                "SELECT * FROM rescan_runs WHERE state IN ('PREPARING','RUNNING','WAITING_RATE_LIMIT','WAITING_NETWORK','PAUSED','STOP_REQUESTED') ORDER BY started_at LIMIT 1"
            ).fetchone()
        return dict(row) if row else None

    def _prepare(self, catalog: dict[str, Any], source_sha: str) -> str:
        active = self._active_run()
        if active:
            return str(active["run_id"])
        projects = catalog.get("projects")
        if not isinstance(projects, list):
            raise ValueError("The published catalog has no projects array")
        ids = [int(project["repository_id"]) for project in projects]
        if any(value <= 0 for value in ids) or len(ids) != len(set(ids)):
            raise ValueError("The catalog contains invalid or duplicate repository IDs")
        snapshot = json.dumps(catalog, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        snapshot_sha = hashlib.sha256(snapshot.encode("utf-8")).hexdigest()
        run_id = uuid4().hex
        now = self._stamp()
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO rescan_runs(run_id,state,source_sha,snapshot_sha256,snapshot_json,started_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                (run_id, "PREPARING", source_sha, snapshot_sha, snapshot, now, now),
            )
            db.executemany(
                "INSERT INTO rescan_queue(run_id,repository_id,input_json,state,updated_at) VALUES(?,?,?,?,?)",
                [(run_id, int(project["repository_id"]), json.dumps(project, ensure_ascii=False, sort_keys=True), "queued", now)
                 for project in projects],
            )
            db.execute("UPDATE rescan_runs SET state='RUNNING',updated_at=? WHERE run_id=?", (now, run_id))
        return run_id

    def snapshot(self, run_id: str) -> dict[str, Any]:
        with self.store.connect() as db:
            row = db.execute("SELECT snapshot_json FROM rescan_runs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        return json.loads(row["snapshot_json"])

    def status(self, run_id: str) -> dict[str, Any]:
        with self.store.connect() as db:
            run = db.execute("SELECT * FROM rescan_runs WHERE run_id=?", (run_id,)).fetchone()
            counts = {str(row["state"]): int(row["count"]) for row in db.execute(
                "SELECT state,COUNT(*) AS count FROM rescan_queue WHERE run_id=? GROUP BY state", (run_id,)
            )}
            remaining = int(db.execute(
                "SELECT COUNT(*) FROM rescan_queue WHERE run_id=? AND state IN ('queued','retry','running')", (run_id,)
            ).fetchone()[0])
        return {"run_id": run_id, "state": run["state"], "total": sum(counts.values()),
                "counts": counts, "remaining": remaining, "last_error": run["last_error"], "retry_at": run["retry_at"]}

    def _save_result(self, run_id: str, repository_id: int, state: str, project: dict[str, Any] | None,
                     error: str | None = None, attempts: int | None = None) -> None:
        with self.store.connect() as db:
            if attempts is None:
                row = db.execute("SELECT attempts FROM rescan_queue WHERE run_id=? AND repository_id=?", (run_id, repository_id)).fetchone()
                attempts = int(row["attempts"]) + 1
            db.execute(
                "UPDATE rescan_queue SET state=?,result_json=?,attempts=?,error_code=?,updated_at=? WHERE run_id=? AND repository_id=?",
                (state, json.dumps(project, ensure_ascii=False, sort_keys=True) if project is not None else None,
                 attempts, error, self._stamp(), run_id, repository_id),
            )

    def _refresh_project(self, previous: dict[str, Any], facts) -> tuple[str, dict[str, Any] | None, str | None]:
        expected_id = int(previous["repository_id"])
        if int(facts.repository_id) != expected_id:
            return "needs_review", None, "repository_id_mismatch"
        expected_owner = previous.get("owner_id")
        if expected_owner is not None and facts.owner_id is not None and int(expected_owner) != int(facts.owner_id):
            return "needs_review", None, "repository_owner_changed"
        current_url = str(previous.get("url") or "")
        updated = dict(previous)
        updated["full_name"] = f"{facts.owner}/{facts.name}"
        updated["name"] = str(facts.name)
        updated["url"] = facts.canonical_url or f"https://github.com/{facts.owner}/{facts.name}"
        updated["owner_id"] = facts.owner_id if facts.owner_id is not None else expected_owner
        updated["owner_type"] = facts.owner_type or previous.get("owner_type", "Unknown")
        updated["github_description"] = (facts.description or "")[:500]
        if facts.description:
            updated["description"] = facts.description[:500]
        updated["github_topics"] = sorted(set(facts.topics), key=str.casefold)
        updated["languages"] = sorted(set(facts.languages), key=str.casefold)
        if facts.stargazers_count is not None:
            updated["stargazers_count"] = int(facts.stargazers_count)
        if facts.language_bytes is not None:
            updated["language_bytes"] = dict(facts.language_bytes)
        if facts.archived is not None:
            updated["archived"] = bool(facts.archived)
        if facts.pushed_at is not None:
            updated["pushed_at"] = facts.pushed_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        updated["created_at"] = facts.created_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        updated["license"] = {
            "spdx_id": facts.license_spdx or "Unknown", "name": facts.license_name or "Unknown",
        }
        categories = json.loads((Path(__file__).resolve().parents[1] / "data/taxonomy/categories.json").read_text(encoding="utf-8"))["categories"]
        allowed = json.loads((Path(__file__).resolve().parents[1] / "data/taxonomy/topics.json").read_text(encoding="utf-8"))["topics"]
        classification = classify_repository(
            name=updated["name"], description=updated.get("github_description") or updated.get("description"),
            topics=updated["github_topics"], language=(updated["languages"][0] if updated["languages"] else facts.language),
            categories=categories, allowed_topics=allowed,
        )
        if classification.eligible:
            updated["category"] = classification.category
            updated["aip_tags"] = list(classification.tags)
        else:
            updated["aip_tags"] = list(previous.get("aip_tags") or previous.get("topics") or [])
        updated["topics"] = list(previous.get("topics") or updated["aip_tags"])
        changed = any(updated.get(key) != previous.get(key) for key in (
            "name", "url", "full_name", "github_description", "description", "github_topics",
            "aip_tags", "languages", "license", "category",
            "stargazers_count", "language_bytes", "archived", "created_at", "pushed_at",
        ))
        if updated["url"] != current_url:
            updated["previous_urls"] = list(dict.fromkeys([*(previous.get("previous_urls") or []), current_url]))
        return ("updated" if changed else "unchanged"), updated, None

    async def run(self, catalog: dict[str, Any] | None = None, *, source_sha: str = "", should_pause: Callable[[], bool] | None = None,
                  should_stop: Callable[[], bool] | None = None,
                  on_progress: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
        source_sha = source_sha or await self.app.current_main_sha()
        catalog = catalog or await self.app.read_public_catalog(branch=source_sha)
        run_id = self._prepare(catalog, source_sha)
        pause = should_pause or (lambda: False)
        stop = should_stop or (lambda: False)
        with self.store.connect() as db:
            rows = db.execute("SELECT repository_id,input_json,attempts FROM rescan_queue WHERE run_id=? AND state IN ('queued','retry') ORDER BY repository_id", (run_id,)).fetchall()
            db.execute("UPDATE rescan_runs SET state='RUNNING',updated_at=?,last_error=NULL,retry_at=NULL WHERE run_id=?", (self._stamp(), run_id))

        async def refresh_row(row) -> None:
            repository_id = int(row["repository_id"])
            previous = json.loads(row["input_json"])
            with self.store.connect() as db:
                db.execute("UPDATE rescan_queue SET state='running',updated_at=? WHERE run_id=? AND repository_id=?", (self._stamp(), run_id, repository_id))
                db.execute("UPDATE rescan_runs SET updated_at=?,last_error=NULL,retry_at=NULL WHERE run_id=?", (self._stamp(), run_id))
            try:
                facts = await self.public.repository_facts(str(previous.get("url") or ""), check_contents=False)
                state, updated, error = self._refresh_project(previous, facts)
                self._save_result(run_id, repository_id, state, updated, error, int(row["attempts"]) + 1)
            except GitHubAPIError as exc:
                if exc.status_code == 404:
                    self._save_result(run_id, repository_id, "needs_review", None, "repository_unavailable_404", int(row["attempts"]) + 1)
                else:
                    code = f"github_{exc.status_code}"
                    self._save_result(run_id, repository_id, "retry", None, code, int(row["attempts"]) + 1)
                    wait_state = "WAITING_RATE_LIMIT" if exc.status_code in {403, 429} else "WAITING_NETWORK"
                    with self.store.connect() as db:
                        db.execute("UPDATE rescan_runs SET state=?,last_error=?,retry_at=?,updated_at=? WHERE run_id=?",
                                   (wait_state, code, exc.retry_at.isoformat() if exc.retry_at else None, self._stamp(), run_id))
                    return
            except (httpx.HTTPError, OSError, asyncio.TimeoutError, ValueError) as exc:
                code = type(exc).__name__
                self._save_result(run_id, repository_id, "retry", None, code, int(row["attempts"]) + 1)
                with self.store.connect() as db:
                    db.execute("UPDATE rescan_runs SET state='WAITING_NETWORK',last_error=?,retry_at=NULL,updated_at=? WHERE run_id=?", (code, self._stamp(), run_id))
                return
            if on_progress is not None:
                try:
                    on_progress(self.status(run_id))
                except Exception:
                    pass

        # A small fixed batch improves throughput while limiting API bursts.
        batch_size = 3
        for offset in range(0, len(rows), batch_size):
            if stop():
                with self.store.connect() as db:
                    db.execute("UPDATE rescan_runs SET state='STOP_REQUESTED',updated_at=? WHERE run_id=?", (self._stamp(), run_id))
                return self.status(run_id)
            if pause():
                with self.store.connect() as db:
                    db.execute("UPDATE rescan_runs SET state='PAUSED',updated_at=? WHERE run_id=?", (self._stamp(), run_id))
                return self.status(run_id)
            await asyncio.gather(*(refresh_row(row) for row in rows[offset:offset + batch_size]))
            current = self.status(run_id)
            if current["state"] in {"WAITING_RATE_LIMIT", "WAITING_NETWORK"}:
                return current

        state = self.status(run_id)
        if state["remaining"]:
            return state
        with self.store.connect() as db:
            run = db.execute("SELECT snapshot_json FROM rescan_runs WHERE run_id=?", (run_id,)).fetchone()
            results = db.execute("SELECT repository_id,state,result_json FROM rescan_queue WHERE run_id=?", (run_id,)).fetchall()
        snapshot = json.loads(run["snapshot_json"])
        # Re-read main before publication so a submission or removal made while a
        # paused run was offline cannot be lost when the refreshed snapshot lands.
        staged = await self.app.read_public_catalog()
        projects = {int(project["repository_id"]): dict(project) for project in staged["projects"]}
        for result in results:
            if result["state"] in {"updated", "unchanged"} and result["result_json"]:
                repository_id = int(result["repository_id"])
                if repository_id not in projects:
                    continue
                refreshed = json.loads(result["result_json"])
                canonical = projects[repository_id]
                for field in ("name", "url", "full_name", "description", "github_description", "github_topics",
                              "aip_tags", "languages", "license", "category", "stargazers_count",
                              "language_bytes", "archived", "created_at", "pushed_at"):
                    if field in refreshed:
                        canonical[field] = refreshed[field]
        staged["schema_version"] = snapshot.get("schema_version", staged.get("schema_version", 1))
        staged["projects"] = sorted(projects.values(), key=lambda p: (str(p.get("name", "")).casefold(), int(p["repository_id"])))
        staged["generated_at"] = self._stamp()
        readme_reader = getattr(self.app, "read_public_readme", None)
        readme_template = await readme_reader() if callable(readme_reader) else None
        files = build_catalog_publication(staged, readme_template=readme_template, cache_universe_layout=True)
        if on_progress is not None:
            try:
                on_progress({**state, "state": "PUBLISHING"})
            except Exception:
                pass
        published = await self.app.publish_catalog_files(
            files, commit_message="Refresh AIP project metadata", progress_callback=on_progress,
        )
        final_state = "COMPLETED_WITH_WARNINGS" if state["counts"].get("needs_review", 0) else "COMPLETED"
        with self.store.connect() as db:
            db.execute("UPDATE rescan_runs SET state=?,commit_sha=?,completed_at=?,updated_at=?,last_error=NULL WHERE run_id=?",
                       (final_state, published.get("commit_sha"), self._stamp(), self._stamp(), run_id))
        metrics = {"new_descriptions": 0, "additional_topics": 0, "additional_languages": 0,
                   "licenses_updated": 0, "links_updated": 0}
        source_projects = {int(p["repository_id"]): p for p in snapshot["projects"]}
        with self.store.connect() as db:
            final_rows = db.execute("SELECT repository_id,state,result_json FROM rescan_queue WHERE run_id=?", (run_id,)).fetchall()
        for row in final_rows:
            if row["state"] not in {"updated", "unchanged"} or not row["result_json"]:
                continue
            old = source_projects[int(row["repository_id"])]
            new = json.loads(row["result_json"])
            metrics["new_descriptions"] += int(not old.get("github_description") and bool(new.get("github_description")))
            metrics["additional_topics"] += max(0, len(new.get("github_topics", [])) - len(old.get("github_topics", old.get("topics", []))))
            metrics["additional_languages"] += max(0, len(new.get("languages", [])) - len(old.get("languages", [])))
            metrics["licenses_updated"] += int(new.get("license") != old.get("license"))
            metrics["links_updated"] += int(new.get("url") != old.get("url"))
        return {**self.status(run_id), "commit_sha": published.get("commit_sha"),
                "pointer_commit_sha": published.get("pointer_commit_sha"), "metrics": metrics}

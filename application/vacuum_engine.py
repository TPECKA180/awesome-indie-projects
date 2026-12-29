"""GitHub transport orchestration for the fail-closed AIP discovery pipeline."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from engine.aip.store import CatalogStore
from engine.aip.vacuum import (
    AdmissionError, LegalAdmissionGate, TrustTier, TrustedSource, VacuumState,
    VacuumStateMachine, build_discovered_project, classify_repository,
    extract_repository_links, load_trusted_sources, repository_is_eligible,
    source_file_sha256,
)

from .github_app import GitHubAPIError, GitHubAppClient
from .public_api import PublicGitHubClient
from .publication import build_catalog_publication

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / "data/sources/trusted_sources.json"
TAXONOMY_PATH = ROOT / "data/taxonomy"
T2_BATCH_SIZE = 10
AUTHOR_USER_ID = 350457386


def _select_next_source(active: list[tuple[TrustedSource, dict[str, object]]]) -> tuple[TrustedSource, dict[str, object]]:
    if not active:
        raise ValueError("No active source is available")
    return min(active, key=lambda pair: (str(pair[1].get("updated_at", "")), pair[0].source_id))


def _safe_error_code(exc: Exception) -> str:
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return f"github_{status}"
    name = type(exc).__name__
    return name if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", name) else "vacuum_error"


def _license_document_signal(content: bytes, api_signal: str) -> str:
    """Read an explicit SPDX/Creative Commons label from the pinned license file."""
    text = content.decode("utf-8", errors="replace")
    if api_signal and api_signal != "NOASSERTION":
        return api_signal
    patterns = (
        (r"CC[- ]BY[- ]SA[- ]3\.0", "CC-BY-SA-3.0"),
        (r"Creative Commons Attribution[- ]ShareAlike 3\.0", "CC-BY-SA-3.0"),
        (r"CC[- ]BY[- ]4\.0", "CC-BY-4.0"),
        (r"Creative Commons Attribution 4\.0", "CC-BY-4.0"),
    )
    for pattern, result in patterns:
        if re.search(pattern, text, re.IGNORECASE):
            return result
    return api_signal or "NOASSERTION"


class AutonomousVacuumEngine:
    """One idempotent, bounded source cycle; caller checks submissions every 60 seconds."""

    def __init__(
        self, store: CatalogStore, app_client: GitHubAppClient,
        public_client: PublicGitHubClient, *, registry_path: str | Path = REGISTRY_PATH,
        now=None, should_emergency_stop=None,
    ):
        self.store = store
        self.app_client = app_client
        self.public_client = public_client
        self.registry_path = Path(registry_path)
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.should_emergency_stop = should_emergency_stop or (lambda: False)
        self.sources = load_trusted_sources(str(self.registry_path))
        taxonomy = json.loads((TAXONOMY_PATH / "categories.json").read_text(encoding="utf-8"))
        topics = json.loads((TAXONOMY_PATH / "topics.json").read_text(encoding="utf-8"))
        self.categories = tuple(taxonomy["categories"])
        self.allowed_topics = tuple(topics["topics"])

    async def _current_source_evidence(self, source: TrustedSource, etag: str | None = None):
        snapshot, new_etag, not_modified = await self.public_client.source_repository_snapshot(
            source.repository,
        )
        if not_modified:
            # A 304 is useful only when the pinned baseline identity is already known.
            if source.repository_id is None:
                raise AdmissionError("Not-modified source has no recorded repository identity")
            raise AdmissionError("Source metadata not modified; use the pinned admission evidence")
        assert snapshot is not None
        commit_sha = await self.public_client.source_head_sha(source.repository, str(snapshot["default_branch"]))
        license_path, license_bytes, license_blob_sha = await self.public_client.source_license_file(
            source.repository, ref=commit_sha,
        )
        readme_path, readme_bytes, readme_blob_sha = await self.public_client.source_readme(
            source.repository, ref=commit_sha,
        )
        return {
            "snapshot": snapshot, "etag": new_etag, "commit_sha": commit_sha,
            "license_path": license_path, "license_blob_sha": license_blob_sha,
            "license_sha256": source_file_sha256(license_bytes),
            "license_bytes": license_bytes,
            "readme_path": readme_path, "readme_blob_sha": readme_blob_sha,
            "readme_sha256": source_file_sha256(readme_bytes),
            "readme_bytes": readme_bytes,
        }

    async def audit_source(self, source: TrustedSource) -> dict[str, Any]:
        """Read source facts and primary documents without importing or publishing projects."""
        evidence = await self._current_source_evidence(source)
        snapshot = evidence["snapshot"]
        links = extract_repository_links(
            evidence["readme_bytes"], source_file=evidence["readme_path"],
            allowed_files=(evidence["readme_path"],),
        )
        return {
            "source_id": source.source_id, "repository": source.repository,
            "repository_id": int(snapshot["repository_id"]),
            "current_name": str(snapshot["full_name"]),
            "default_branch": str(snapshot["default_branch"]),
            "repository_url": str(snapshot["html_url"]),
            "reported_license": source.reported_license,
            "github_license_api_spdx": str(snapshot["license_key"]),
            "current_license_spdx": _license_document_signal(
                evidence["license_bytes"], str(snapshot["license_key"]),
            ),
            "license_path": evidence["license_path"],
            "license_permalink": f"https://github.com/{source.repository}/blob/{evidence['commit_sha']}/{evidence['license_path']}",
            "license_blob_sha": evidence["license_blob_sha"],
            "license_sha256": evidence["license_sha256"],
            "readme_path": evidence["readme_path"],
            "readme_permalink": f"https://github.com/{source.repository}/blob/{evidence['commit_sha']}/{evidence['readme_path']}",
            "readme_blob_sha": evidence["readme_blob_sha"],
            "readme_sha256": evidence["readme_sha256"],
            "source_commit_sha": evidence["commit_sha"],
            "candidate_links_in_readme": len(links),
            "sample_candidates": links[:10],
            "parser_supported": True,
            "legal_conclusion": "NOT MADE; supplied report and exact license scope require human review",
            "import_enabled": False,
        }

    async def dry_run(self, source_ids: set[str] | None = None) -> list[dict[str, Any]]:
        """Perform serial, read-only source audit and link extraction for selected candidates."""
        reports: list[dict[str, Any]] = []
        for source in self.sources:
            if source_ids is not None and source.source_id not in source_ids:
                continue
            if source.proposed_tier not in {TrustTier.T2, TrustTier.T3}:
                continue
            try:
                reports.append(await self.audit_source(source))
            except Exception as exc:
                reports.append({
                    "source_id": source.source_id, "repository": source.repository,
                    "audit_status": "RETRY_REQUIRED", "error_code": _safe_error_code(exc),
                    "legal_conclusion": "NOT MADE", "import_enabled": False,
                })
        return reports

    def _active_sources(self) -> list[tuple[TrustedSource, dict[str, object]]]:
        states = {str(row["source_id"]): row for row in self.store.vacuum_source_states()}
        return [
            (source, states[source.source_id])
            for source in self.sources
            if source.source_id in states and bool(states[source.source_id].get("activated"))
        ]

    def _record_transition(
        self, machine: VacuumStateMachine, run_id: str, target: VacuumState,
        *, source_id: str | None, reason: str,
    ) -> None:
        previous = machine.state
        machine.transition(target, reason=reason)
        self.store.vacuum_event(
            run_id=run_id, source_id=source_id, from_state=previous.value,
            to_state=target.value, reason_code=reason, now=self.now(),
        )

    async def run_cycle(self) -> dict[str, Any]:
        """Process at most 10 candidate links and publish at one safe batch boundary."""
        if self.store.rescan_in_progress():
            return {"state": "WAITING_FOR_RESCAN", "reason": "catalog_rescan_owns_publication_lock", "published": False}
        self.store.recover_orphaned_vacuum_runs(now=self.now())
        await self.recover_pending()
        unresolved = [
            run for run in self.store.vacuum_runs()
            if run["state"] == "RECOVERY"
            and (batch := self.store.vacuum_batch(str(run["run_id"]))) is not None
            and batch["state"] != "published"
        ]
        if unresolved:
            return {"state": "RECOVERY", "reason": "previous_batch_not_reconciled", "published": False}
        active = self._active_sources()
        if not active:
            return {"state": "STOPPED", "reason": "no_activated_operator_sources", "published": False}
        # Round-robin by least recently updated source-state row, then stable ID.
        source, state = _select_next_source(active)
        run_id = uuid4().hex
        now = self.now()
        self.store.create_vacuum_run(run_id, now=now)
        machine = VacuumStateMachine()
        source_id = source.source_id
        try:
            if self.should_emergency_stop():
                self.store.complete_vacuum_run(run_id, state="STOPPED", now=self.now())
                return {"state": "STOPPED", "reason": "emergency_stop", "published": False}
            self._record_transition(machine, run_id, VacuumState.STARTING, source_id=source_id, reason="run_started")
            self._record_transition(machine, run_id, VacuumState.SELECTING_SOURCE, source_id=source_id, reason="round_robin_source")
            self._record_transition(machine, run_id, VacuumState.CHECKING_SOURCE_LEGAL_STATUS, source_id=source_id, reason="verify_source_admission")
            evidence = await self._current_source_evidence(source)
            approved_at = str(state.get("operator_approved_at")) if state.get("operator_approved_at") else None
            allowed, reason = LegalAdmissionGate.check(
                source, current_repository_id=int(evidence["snapshot"]["repository_id"]),
                current_license_sha256=str(evidence["license_sha256"]),
                current_readme_sha256=str(evidence["readme_sha256"]),
                operator_approved_at=approved_at,
            )
            if not allowed:
                self.store.update_vacuum_source_state(
                    source_id, updated_at=self.now(), repository_id=int(evidence["snapshot"]["repository_id"]),
                    last_etag=evidence["etag"], processing_state="SUSPENDED_REVIEW",
                    last_error=reason,
                )
                self._record_transition(machine, run_id, VacuumState.IDLE_COUNTDOWN, source_id=source_id, reason=reason)
                self.store.complete_vacuum_run(run_id, state="COMPLETED", now=self.now())
                return {"state": "SUSPENDED_REVIEW", "source_id": source_id, "reason": reason, "published": False}

            self._record_transition(machine, run_id, VacuumState.CHECKING_SOURCE_REVISION, source_id=source_id, reason="source_revision_checked")
            prior_sha = str(state.get("last_processed_sha") or "")
            position = int(state.get("position") or 0) if prior_sha == evidence["commit_sha"] else 0
            pending_items = self.store.pending_vacuum_candidate_items(source_id, str(evidence["commit_sha"]))
            pending_projects = [item["project"] for item in pending_items]
            if prior_sha == evidence["commit_sha"] and str(state.get("processing_state")) == "COMPLETE" and not pending_items:
                # Refresh this source's timestamp so round-robin advances to the next source.
                self.store.update_vacuum_source_state(
                    source_id, updated_at=self.now(), repository_id=int(evidence["snapshot"]["repository_id"]),
                    last_etag=evidence["etag"], processing_state="COMPLETE", last_error=None,
                )
                self.store.complete_vacuum_run(run_id, state="COMPLETED", now=self.now())
                return {"state": "IDLE", "source_id": source_id, "reason": "source_revision_unchanged", "published": False}

            self._record_transition(machine, run_id, VacuumState.SCANNING_SOURCE, source_id=source_id, reason="read_allowlisted_source_files")
            candidate_links: list[tuple[str, str]] = []
            for source_file in source.allowed_files:
                content, _, _, not_modified = await self.public_client.source_file(
                    source.repository, source_file, ref=str(evidence["commit_sha"]),
                )
                if not_modified or content is None:
                    continue
                links = extract_repository_links(
                    content, source_file=source_file, allowed_files=source.allowed_files,
                    allowed_sections=source.allowed_sections,
                )
                candidate_links.extend((url, source_file) for url in links)
            deduped: list[tuple[str, str]] = []
            seen_links: set[str] = set()
            for url, path in candidate_links:
                if url.casefold() not in seen_links:
                    seen_links.add(url.casefold())
                    deduped.append((url, path))
            candidate_links = deduped
            previous_candidate_count = int(state.get("discovered_count") or 0)
            if position >= len(candidate_links) and not pending_projects:
                position = 0
            tier_limit = max(0, T2_BATCH_SIZE - min(T2_BATCH_SIZE, len(pending_items)))
            batch_links = candidate_links[position:position + tier_limit]
            self.store.update_vacuum_source_state(
                source_id, updated_at=self.now(), repository_id=int(evidence["snapshot"]["repository_id"]),
                last_processed_sha=str(evidence["commit_sha"]), last_etag=evidence["etag"],
                position=position, processing_state="SCANNING",
            )
            if not batch_links and not pending_projects:
                self.store.update_vacuum_source_state(
                    source_id, updated_at=self.now(), position=0, processing_state="COMPLETE", last_error=None,
                )
                self.store.complete_vacuum_run(run_id, state="COMPLETED", now=self.now())
                return {"state": "COMPLETED", "source_id": source_id, "candidate_count": 0, "published": False}

            self._record_transition(machine, run_id, VacuumState.RESOLVING_REPOSITORIES, source_id=source_id, reason="resolve_links_with_github_api")
            self._record_transition(machine, run_id, VacuumState.VALIDATING_PROJECTS, source_id=source_id, reason="validate_public_nonempty_suppression")
            catalog = await self.app_client.read_public_catalog()
            catalog_ids = {int(row["repository_id"]) for row in catalog["projects"]}
            imported_ids = self.store.vacuum_imported_repository_ids()
            project_candidates: list[dict[str, Any]] = []
            duplicates = rejected = new_position = 0
            tick = self.now()
            for offset, (url, source_file) in enumerate(batch_links):
                candidate_index = position + offset
                try:
                    facts = await self.public_client.repository_facts(url)
                except GitHubAPIError as exc:
                    if exc.status_code == 404:
                        rejected += 1
                        self.store.checkpoint_vacuum_candidate(
                            source_id=source_id, source_sha=str(evidence["commit_sha"]),
                            candidate_index=candidate_index, candidate_url=url, state="rejected", now=self.now(),
                        )
                        new_position = candidate_index + 1
                        continue
                    raise
                except (ValueError, UnicodeError):
                    rejected += 1
                    self.store.checkpoint_vacuum_candidate(
                        source_id=source_id, source_sha=str(evidence["commit_sha"]),
                        candidate_index=candidate_index, candidate_url=url, state="rejected", now=self.now(),
                    )
                    new_position = candidate_index + 1
                    continue
                new_position = candidate_index + 1
                if facts.owner_id == AUTHOR_USER_ID:
                    rejected += 1
                    held = {
                        "repository_id": facts.repository_id,
                        "url": facts.canonical_url or f"https://github.com/{facts.owner}/{facts.name}",
                        "name": facts.name, "owner_id": facts.owner_id, "owner": facts.owner,
                        "source_repository": source.repository, "source_file": source_file,
                        "source_commit_sha": str(evidence["commit_sha"]),
                    }
                    self.store.checkpoint_vacuum_candidate(
                        source_id=source_id, source_sha=str(evidence["commit_sha"]),
                        candidate_index=candidate_index, candidate_url=url, state="owner_held",
                        project=held, now=self.now(),
                    )
                    continue
                if facts.repository_id in catalog_ids or facts.repository_id in imported_ids:
                    duplicates += 1
                    self.store.checkpoint_vacuum_candidate(
                        source_id=source_id, source_sha=str(evidence["commit_sha"]),
                        candidate_index=candidate_index, candidate_url=url, state="duplicate", now=self.now(),
                    )
                    continue
                classification = classify_repository(
                    name=facts.name, description=facts.description, topics=facts.topics,
                    language=facts.language, categories=self.categories, allowed_topics=self.allowed_topics,
                )
                eligible, _reason = repository_is_eligible(
                    is_public=facts.is_public, is_empty=facts.is_empty, created_at=facts.created_at,
                    now=tick, classification=classification, already_imported=facts.repository_id in imported_ids,
                    excluded=self.store.vacuum_is_excluded(facts.repository_id),
                )
                if not eligible or not classification.category:
                    rejected += 1
                    self.store.checkpoint_vacuum_candidate(
                        source_id=source_id, source_sha=str(evidence["commit_sha"]),
                        candidate_index=candidate_index, candidate_url=url, state="rejected", now=self.now(),
                    )
                    continue
                project = build_discovered_project(
                    repository_id=facts.repository_id, owner=facts.owner, name=facts.name,
                    category=classification.category, tags=classification.tags,
                    source=source, source_file=source_file, source_commit_sha=str(evidence["commit_sha"]),
                    source_license=str(evidence["snapshot"]["license_key"]), discovered_at=tick,
                    owner_id=facts.owner_id, owner_type=facts.owner_type,
                )
                self.store.checkpoint_vacuum_candidate(
                    source_id=source_id, source_sha=str(evidence["commit_sha"]),
                    candidate_index=candidate_index, candidate_url=url, state="candidate", project=project,
                    now=self.now(),
                )
                imported_ids.add(facts.repository_id)
            new_position = max(new_position, position + len(batch_links))
            pending_items = self.store.pending_vacuum_candidate_items(source_id, str(evidence["commit_sha"]))
            project_candidates = [item["project"] for item in pending_items[:T2_BATCH_SIZE]]
            if pending_items:
                new_position = max(new_position, int(pending_items[min(T2_BATCH_SIZE, len(pending_items)) - 1]["candidate_index"]) + 1)
            if len(project_candidates) > T2_BATCH_SIZE:
                raise RuntimeError("A source cycle exceeded the 10-project batch safety limit")
            if not project_candidates:
                finished = new_position >= len(candidate_links)
                self.store.update_vacuum_source_state(
                    source_id, updated_at=self.now(), position=0 if finished else new_position,
                    discovered_count=previous_candidate_count + len(batch_links),
                    duplicate_count=int(state.get("duplicate_count") or 0) + duplicates,
                    processing_state="COMPLETE" if finished else "READY", last_error=None,
                )
                self.store.complete_vacuum_run(run_id, state="COMPLETED", now=self.now())
                return {
                    "state": "COMPLETED" if finished else "READY", "source_id": source_id,
                    "candidate_count": len(batch_links), "new_count": 0,
                    "duplicate_count": duplicates, "rejected_count": rejected, "published": False,
                }

            self._record_transition(machine, run_id, VacuumState.CLASSIFYING_PROJECTS, source_id=source_id, reason="deterministic_category_and_tags")
            self._record_transition(machine, run_id, VacuumState.BUILDING_BATCH, source_id=source_id, reason="build_minimal_aip_metadata")
            if self.should_emergency_stop():
                self.store.complete_vacuum_run(run_id, state="STOPPED", now=self.now())
                return {"state": "STOPPED", "reason": "emergency_stop_before_staging", "published": False}
            self.store.stage_vacuum_batch(
                run_id=run_id, source_id=source_id, projects=project_candidates,
                source_sha=str(evidence["commit_sha"]), end_position=new_position,
                candidate_count=len(batch_links), source_total_count=len(candidate_links),
                duplicate_count=duplicates, rejected_count=rejected, now=self.now(),
            )
            merged = list(catalog["projects"])
            merged.extend(project_candidates)
            catalog_data = dict(catalog)
            catalog_data["projects"] = merged
            catalog_data["generated_at"] = self.now().replace(microsecond=0).isoformat().replace("+00:00", "Z")
            files = build_catalog_publication(catalog_data, cache_universe_layout=True)
            self._record_transition(machine, run_id, VacuumState.COMMITTING_BATCH, source_id=source_id, reason="batch_staged_locally")
            if self.should_emergency_stop():
                self.store.fail_vacuum_batch(run_id, error_code="emergency_stop", now=self.now())
                self.store.complete_vacuum_run(run_id, state="STOPPED", now=self.now())
                return {"state": "STOPPED", "reason": "emergency_stop_before_publish", "published": False}
            self._record_transition(machine, run_id, VacuumState.PUBLISHING_CATALOG, source_id=source_id, reason="commit_catalog_and_site_files")
            published = await self.app_client.publish_catalog_files(
                files, commit_message=f"Publish AIP discovered batch from {source.repository} ({run_id[:8]})",
            )
            commit_sha = str(published.get("commit_sha", ""))
            self.store.finalize_vacuum_batch(run_id=run_id, commit_sha=commit_sha, now=self.now())
            self._record_transition(machine, run_id, VacuumState.WAITING_FOR_DEPLOYMENT, source_id=source_id, reason="verify_github_pages_deployment")
            deployed = await self.public_client.verify_site_project(
                int(project_candidates[0]["repository_id"]),
                repository_url=str(project_candidates[0]["url"]),
            )
            if not deployed:
                self.store.update_vacuum_source_state(
                    source_id, updated_at=self.now(), position=new_position,
                    processing_state="PUBLISHED_AWAITING_DEPLOYMENT", last_error="site_deployment_unverified",
                )
                self.store.complete_vacuum_run(run_id, state="RECOVERY", now=self.now(), error_code="site_deployment_unverified")
                return {"state": "RECOVERY", "source_id": source_id, "commit_sha": commit_sha, "published": False}
            self.store.complete_vacuum_deployment(run_id, now=self.now())
            finished = new_position >= len(candidate_links)
            return {
                "state": "COMPLETED" if finished else "READY", "source_id": source_id,
                "commit_sha": commit_sha, "candidate_count": len(batch_links),
                "new_count": len(project_candidates), "duplicate_count": duplicates,
                "rejected_count": rejected, "published": True,
            }
        except Exception as exc:
            try:
                if machine.state not in {VacuumState.ERROR, VacuumState.STOPPED}:
                    if VacuumState.ERROR in machine._ALLOWED.get(machine.state, set()):
                        self._record_transition(machine, run_id, VacuumState.ERROR, source_id=source_id,
                                                reason=_safe_error_code(exc))
                self.store.update_vacuum_source_state(
                    source_id, updated_at=self.now(), processing_state="RETRY", last_error=_safe_error_code(exc),
                )
                has_batch = self.store.vacuum_batch(run_id) is not None
                if has_batch:
                    self.store.fail_vacuum_batch(run_id, error_code=_safe_error_code(exc), now=self.now())
                self.store.complete_vacuum_run(
                    run_id, state="RECOVERY" if has_batch else "ERROR",
                    now=self.now(), error_code=_safe_error_code(exc),
                )
            except Exception:
                pass
            raise

    async def recover_pending(self) -> list[dict[str, Any]]:
        """Recover a remote commit whose local confirmation was interrupted."""
        recovered: list[dict[str, Any]] = []
        runs = self.store.vacuum_runs()
        pending = [
            run for run in runs
            if (batch := self.store.vacuum_batch(str(run["run_id"]))) is not None
            and batch["state"] != "published" and run["state"] != "ERROR"
        ]
        if not pending:
            return recovered
        catalog = await self.app_client.read_public_catalog()
        catalog_ids = {int(row["repository_id"]) for row in catalog["projects"]}
        for run in pending:
            batch = self.store.vacuum_batch(str(run["run_id"]))
            if not batch or batch["state"] == "published":
                continue
            project_ids = {int(project["repository_id"]) for project in batch["projects"]}
            if batch["state"] in {"staged", "committing", "retry"} and project_ids and project_ids <= catalog_ids:
                ref = await self.app_client.request("GET", "/repos/TPECKA180/awesome-indie-projects/git/ref/heads/main")
                commit_sha = str(ref.json()["object"]["sha"])
                self.store.finalize_vacuum_batch(run_id=str(run["run_id"]), commit_sha=commit_sha, now=self.now())
                batch = self.store.vacuum_batch(str(run["run_id"]))
            if batch and batch["state"] == "committed":
                deployed = True
                for project in batch["projects"]:
                    deployed = deployed and await self.public_client.verify_site_project(
                        int(project["repository_id"]), repository_url=str(project["url"]), timeout_seconds=1.0,
                    )
                if deployed:
                    self.store.complete_vacuum_deployment(str(run["run_id"]), now=self.now())
                    recovered.append({"run_id": run["run_id"], "state": "COMPLETED", "commit_sha": batch["commit_sha"]})
            elif batch and batch["state"] in {"staged", "committing", "retry"} and not (project_ids & catalog_ids):
                if len(batch["projects"]) > T2_BATCH_SIZE:
                    count = self.store.requeue_legacy_vacuum_batch(str(run["run_id"]), now=self.now())
                    recovered.append({"run_id": run["run_id"], "state": "SPLIT_INTO_CHECKPOINTS", "candidate_count": count})
                else:
                    # The atomic catalog commit is absent, so the unchanged source
                    # cursor can safely replay this batch without losing candidates.
                    self.store.complete_vacuum_run(
                        str(run["run_id"]), state="ERROR", now=self.now(), error_code="batch_not_committed_retry_safe",
                    )
                    self.store.update_vacuum_source_state(
                        str(batch["source_id"]), updated_at=self.now(), processing_state="READY", last_error=None,
                    )
                    recovered.append({"run_id": run["run_id"], "state": "RETRY_SAFE"})
        return recovered

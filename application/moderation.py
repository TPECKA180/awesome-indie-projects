"""Recoverable orchestration for deterministic AIP submission decisions."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from engine.aip.codes import describe
from engine.aip.core import Decision, SubmissionFormatError, has_submission_marker, parse_issue_form
from engine.aip.store import CatalogStore

from .github_app import GitHubAPIError, GitHubAppClient
from .processor import SubmissionProcessor
from .publication import build_catalog_publication
from .project_records import submission_project, acceptance_message

SITE_BASE = "https://tpecka180.github.io/awesome-indie-projects/"
PENDING_MESSAGE = (
    "This submission is waiting for organization authorization verification. "
    "AIP will not publish it until an authorized representative can be verified. "
    "Please provide public evidence of your authority in this issue.\n\n"
    "Rules: https://github.com/TPECKA180/awesome-indie-projects/blob/main/MODERATION.md\n\n"
    "— AIP Algorithmic Brain"
)


class RemoteActionBusy(RuntimeError):
    """Another local run owns the action lease, or a crashed run has not expired yet."""


class PublicationBlocked(RuntimeError):
    def __init__(self, decision: Decision):
        super().__init__("Publication precondition did not pass")
        self.decision = decision


class ModerationRunner:
    """Apply one evaluated decision with a durable action journal and retry reconciliation."""

    def __init__(
        self, store: CatalogStore, processor: SubmissionProcessor, app_client: GitHubAppClient,
        *, site_base: str = SITE_BASE, should_stop: Callable[[], bool] | None = None,
    ):
        self.store = store
        self.processor = processor
        self.app_client = app_client
        self.site_base = site_base.rstrip("/") + "/"
        self.should_stop = should_stop or (lambda: False)

    def _check_stop(self) -> None:
        if self.should_stop():
            raise RuntimeError("Moderation stopped by the operator")

    async def process_queue(self, *, max_pages: int = 100) -> list[tuple[int, Decision]]:
        """Process the bounded open submission queue sequentially so catalog state stays current."""
        issues = await self.processor.list_open_issues(max_pages=max_pages)
        results: list[tuple[int, Decision]] = []
        for issue in issues:
            self._check_stop()
            issue_id = int(issue["number"])
            result = await self.process_issue(issue)
            results.append((issue_id, result))
            self._check_stop()
        return results

    @staticmethod
    def _body_sha(issue: dict[str, Any]) -> str:
        return hashlib.sha256(str(issue.get("body") or "").encode("utf-8")).hexdigest()

    @staticmethod
    def _retry_code(exc: Exception) -> str:
        status = getattr(exc, "status_code", None)
        if isinstance(status, int):
            return f"github_{status}"
        if isinstance(exc, ModuleNotFoundError):
            missing = getattr(exc, "name", None)
            safe_name = str(missing) if missing and all(char.isalnum() or char in "._-" for char in str(missing)) else "unknown"
            return f"module_not_found_{safe_name}"
        return type(exc).__name__

    @staticmethod
    def _action_key(issue_id: int, kind: str, payload: object) -> tuple[str, str]:
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        payload_hash = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        action_key = hashlib.sha256(f"{issue_id}:{kind}:{payload_hash}".encode("utf-8")).hexdigest()
        return action_key, payload_hash

    async def _action(
        self, *, issue_id: int, kind: str, payload: object,
        perform: Callable[[str], Awaitable[dict[str, Any]]], now: datetime,
    ) -> dict[str, Any]:
        self._check_stop()
        action_key, payload_hash = self._action_key(issue_id, kind, payload)
        if not self.store.begin_remote_action(
            action_key=action_key, issue_id=issue_id, action_type=kind,
            payload_sha256=payload_hash, now=now,
        ):
            previous = self.store.remote_action(action_key)
            if previous and previous["state"] == "complete":
                return {"created": False, "remote_id": previous["remote_id"]}
            raise RemoteActionBusy(f"Remote action {kind} for issue {issue_id} is already in progress")
        try:
            result = await perform(action_key)
        except PublicationBlocked as exc:
            if exc.decision.status == "rejected":
                reason = ",".join(exc.decision.reason_codes) or "ownership_changed"
                self.store.complete_remote_action(
                    action_key, remote_id=f"blocked:{reason}", now=datetime.now(timezone.utc),
                )
            else:
                self.store.retry_remote_action(
                    action_key, error_code="publication_precondition_retry", now=datetime.now(timezone.utc),
                )
            raise
        except Exception as exc:
            self.store.retry_remote_action(
                action_key, error_code=self._retry_code(exc), now=datetime.now(timezone.utc),
            )
            raise
        remote_id = result.get("id") or result.get("commit_sha") or result.get("label")
        self.store.complete_remote_action(
            action_key, remote_id=str(remote_id) if remote_id is not None else kind,
            now=datetime.now(timezone.utc),
        )
        return result

    async def process_issue(self, issue: dict[str, Any], *, now: datetime | None = None) -> Decision:
        current_time = now or datetime.now(timezone.utc)
        guard = getattr(self.app_client, "cloud_moderation_enabled", None)
        if callable(guard):
            try:
                if await guard():
                    return Decision("retry", ("cloud_moderation_owns_queue",))
            except Exception as exc:
                return Decision("retry", ("cloud_moderation_state_unavailable",), details=(self._retry_code(exc),))
        try:
            issue_id = int(issue["number"])
            current_issue = await self.app_client.get_issue(issue_id)
        except Exception as exc:
            return Decision("retry", ("issue_snapshot_unavailable",), details=(self._retry_code(exc),))
        if "pull_request" in current_issue or str(current_issue.get("state", "")).casefold() != "open":
            return Decision("retry", ("issue_no_longer_open",))
        labels = {
            str(label.get("name", "")).casefold()
            for label in current_issue.get("labels", []) if isinstance(label, dict)
        }
        if "submission" not in labels:
            if not has_submission_marker(current_issue):
                return Decision("retry", ("submission_label_removed",))
            # A matching prefix makes the issue discoverable even if the form
            # failed to apply its label. Only live moderation writes the label.
            try:
                await self.app_client.ensure_issue_label(issue_id, "submission")
                current_issue = await self.app_client.get_issue(issue_id)
                labels = {str(label.get("name", "")).casefold()
                          for label in current_issue.get("labels", []) if isinstance(label, dict)}
                if ("submission" not in labels or "pull_request" in current_issue
                        or str(current_issue.get("state", "")).casefold() != "open"):
                    return Decision("retry", ("submission_label_not_confirmed",))
            except Exception as exc:
                return Decision("retry", ("submission_label_retry",), details=(self._retry_code(exc),))

        body_hash = self._body_sha(current_issue)
        try:
            catalog = await self.app_client.read_public_catalog()
        except Exception as exc:
            return Decision("retry", ("published_catalog_unavailable",), details=(self._retry_code(exc),))
        published_ids = {
            int(project["repository_id"]) for project in catalog["projects"]
            if project.get("verification_status") != "Discovered"
        }
        job = self.store.publication_job(issue_id)
        if job and job["issue_body_sha256"] != body_hash:
            if (
                job["state"] == "published"
                or int(job["repository_id"]) in published_ids
            ):
                return Decision("retry", ("issue_changed_after_publication_was_queued",))
            # The queued snapshot never reached the branch. Re-evaluate the edited
            # form, then replace the pending job only if the current rules still pass.
            job = None

        if job:
            published_project = next(
                (p for p in catalog["projects"] if int(p.get("repository_id", -1)) == int(job["repository_id"])),
                None,
            )
            if published_project is not None:
                if not self._same_project(published_project, job["project"]):
                    decision = Decision("rejected", ("duplicate_catalog_repository",))
                    self.store.save_decision(issue_id, decision, body_hash, current_time)
                    return await self._apply_rejection(current_issue, decision, body_hash, current_time)
                try:
                    self.store.update_publication_job(
                        issue_id, state="published", commit_sha=str(job.get("commit_sha") or "reconciled"),
                        now=current_time,
                    )
                    self._persist_published_project(job)
                    return await self._finish_acceptance(current_issue, job, body_hash, current_time)
                except Exception as exc:
                    return Decision("retry", ("remote_action_retry",), details=(self._retry_code(exc),))

        decision = await self.processor.evaluate_issue(
            current_issue, now=current_time, published_repository_ids=published_ids,
        )
        try:
            if decision.status == "accepted":
                return await self._apply_acceptance(current_issue, decision, catalog, body_hash, current_time, job)
            if decision.status == "rejected":
                return await self._apply_rejection(current_issue, decision, body_hash, current_time)
            if decision.status == "pending":
                return await self._apply_pending(current_issue, decision, body_hash, current_time)
            return decision
        except PublicationBlocked as exc:
            blocked = exc.decision
            if blocked.status == "rejected":
                self.store.save_decision(issue_id, blocked, body_hash, current_time)
                return await self._apply_rejection(current_issue, blocked, body_hash, current_time)
            return blocked
        except Exception as exc:
            return Decision("retry", ("remote_action_retry",), details=(self._retry_code(exc),))

    @staticmethod
    def _same_project(actual: dict[str, Any], expected: dict[str, Any]) -> bool:
        fields = (
            "repository_id", "name", "url", "description", "category", "topics", "status",
            "added_at", "author_user_id", "author_login", "author_profile_url",
        )
        return all(actual.get(key) == expected.get(key) for key in fields)

    def _persist_published_project(self, job: dict[str, Any]) -> None:
        project = job["project"]
        added_at = datetime.fromisoformat(str(project["added_at"]).replace("Z", "+00:00"))
        self.store.put_project(
            repository_id=int(project["repository_id"]), name=str(project["name"]),
            url=str(project["url"]), description=str(project["description"]),
            category=str(project["category"]), topics=project["topics"], added_at=added_at,
            status="active", source="submission", author_user_id=int(project["author_user_id"]),
            author_login=str(project["author_login"]), owner_id=int(job["expected_owner_id"]),
            owner_type=str(job["owner_type"]),
            verification_status=str(project.get("verification_status", "Owner Verified")),
            provenance=project.get("provenance", {}),
        )

    async def _apply_acceptance(
        self, issue: dict[str, Any], decision: Decision, catalog: dict[str, Any],
        body_hash: str, now: datetime, existing_job: dict[str, Any] | None,
    ) -> Decision:
        issue_id = int(issue["number"])
        submission = parse_issue_form(str(issue.get("body") or ""))
        job = existing_job
        if job is None:
            ownership = self.store.latest_ownership_check(issue_id)
            if not ownership or ownership["result"] != "owner_match" or ownership["owner_type"].casefold() != "user":
                retry = Decision("retry", ("E015",), details=("verified_owner_snapshot_missing",))
                self.store.save_decision(issue_id, retry, body_hash, now)
                return retry
            facts = await self.processor.public_client.repository_facts(submission.repository_url)
            if (
                facts.repository_id != int(ownership["repository_id"])
                or facts.owner_id != int(ownership["repository_owner_id"])
            ):
                changed = Decision("rejected", ("E017",), details=("repository_identity_changed_before_publication",))
                self.store.save_ownership_check(
                    issue_id=issue_id, repository_id=facts.repository_id,
                    applicant_user_id=int(issue["user"]["id"]), repository_owner_id=facts.owner_id,
                    owner_type=facts.owner_type, result="owner_changed_before_publication", checked_at=now,
                )
                self.store.save_decision(issue_id, changed, body_hash, now)
                return await self._apply_rejection(issue, changed, body_hash, now)
            if facts.owner_type.casefold() != "user" or facts.owner_id is None:
                pending = Decision("pending", ("E016",), details=("organization_authorization_required",))
                self.store.save_decision(issue_id, pending, body_hash, now)
                return await self._apply_pending(issue, pending, body_hash, now)

            author_user_id = int(issue["user"]["id"])
            author = next((a for a in self.store.list_authors() if int(a["user_id"]) == author_user_id), None)
            if author is None:
                retry = Decision("retry", ("author_snapshot_missing",))
                self.store.save_decision(issue_id, retry, body_hash, now)
                return retry
            added_at = self.store.first_decision_at(issue_id, "accepted") or now
            existing_discovered = next(
                (item for item in catalog["projects"] if int(item["repository_id"]) == facts.repository_id
                 and item.get("verification_status") == "Discovered"), None)
            project = submission_project(submission, facts, author, added_at, existing_discovered)
            job = self.store.prepare_publication_job(
                issue_id=issue_id, repository_id=facts.repository_id, project=project,
                issue_body_sha256=body_hash, expected_owner_id=int(facts.owner_id),
                owner_type=facts.owner_type, now=now,
            )

        project = job["project"]
        existing_index = next(
            (index for index, item in enumerate(catalog["projects"])
             if int(item["repository_id"]) == int(project["repository_id"])),
            None,
        )
        if existing_index is not None:
            existing = catalog["projects"][existing_index]
            if not (
                existing.get("verification_status") == "Discovered"
                and project.get("verification_status") == "Owner Verified"
            ):
                duplicate = Decision("rejected", ("duplicate_catalog_repository",))
                self.store.save_decision(issue_id, duplicate, body_hash, now)
                return await self._apply_rejection(issue, duplicate, body_hash, now)
            projects = list(catalog["projects"])
            projects[existing_index] = project
        else:
            projects = list(catalog["projects"]) + [project]
        catalog_data = dict(catalog)
        catalog_data["projects"] = projects
        added_at = datetime.fromisoformat(str(project["added_at"]).replace("Z", "+00:00"))
        old_generated = catalog.get("generated_at")
        old_date = datetime.fromisoformat(str(old_generated).replace("Z", "+00:00")) if old_generated else added_at
        generated = max(old_date.astimezone(timezone.utc), added_at.astimezone(timezone.utc))
        catalog_data["generated_at"] = generated.replace(microsecond=0).isoformat().replace("+00:00", "Z")
        readme_reader = getattr(self.app_client, "read_public_readme", None)
        readme_template = await readme_reader() if callable(readme_reader) else None
        files = build_catalog_publication(
            catalog_data, base_url=self.site_base, readme_template=readme_template,
            cache_universe_layout=True,
        )
        file_payload_sha = hashlib.sha256(
            json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        self.store.update_publication_job(issue_id, state="queued", now=now)

        async def verify_ownership() -> None:
            self._check_stop()
            fresh_issue = await self.app_client.get_issue(issue_id)
            if (
                str(fresh_issue.get("state", "")).casefold() != "open"
                or self._body_sha(fresh_issue) != body_hash
                or int(fresh_issue.get("user", {}).get("id", -1)) != int(issue["user"]["id"])
            ):
                raise PublicationBlocked(Decision("retry", ("issue_changed_before_publication",)))
            verification = await self.processor.verify_ownership_before_publish(
                issue_id=issue_id, applicant_user_id=int(issue["user"]["id"]),
                repository_url=submission.repository_url,
                expected_repository_id=int(job["repository_id"]),
                expected_owner_id=int(job["expected_owner_id"]),
            )
            if verification.status != "accepted":
                raise PublicationBlocked(verification)

        result = await self._action(
            issue_id=issue_id, kind="publish", payload={"files_sha256": file_payload_sha}, now=now,
            perform=lambda _key: self.app_client.publish_catalog_files(
                files, issue_number=issue_id, before_ref_update=verify_ownership,
            ),
        )
        self.store.update_publication_job(
            issue_id, state="published", commit_sha=str(result.get("commit_sha") or "reconciled"), now=now,
        )
        self._persist_published_project(job)
        return await self._finish_acceptance(issue, job, body_hash, now)

    async def _finish_acceptance(
        self, issue: dict[str, Any], job: dict[str, Any], body_hash: str, now: datetime,
    ) -> Decision:
        issue_id = int(issue["number"])
        project = job["project"]
        message = acceptance_message(project, self.site_base)
        await self._action(
            issue_id=issue_id, kind="comment:accepted", payload={"body": message, "body_sha256": body_hash}, now=now,
            perform=lambda key: self.app_client.ensure_issue_comment(issue_id, idempotency_key=key, body=message),
        )
        await self._action(
            issue_id=issue_id, kind="label:accepted", payload={"label": "aip:accepted"}, now=now,
            perform=lambda _key: self.app_client.ensure_issue_label(issue_id, "aip:accepted"),
        )
        await self._action(
            issue_id=issue_id, kind="close:accepted", payload={"state_reason": "completed"}, now=now,
            perform=lambda _key: self.app_client.ensure_issue_closed(issue_id, reason="completed"),
        )
        return Decision("accepted", (), details=(f"catalog_commit={job.get('commit_sha') or 'reconciled'}",))

    async def _apply_rejection(
        self, issue: dict[str, Any], decision: Decision, body_hash: str, now: datetime,
    ) -> Decision:
        issue_id = int(issue["number"])
        lines = ["This submission could not be accepted because:"]
        lines.extend(f"- {describe(code)}" for code in decision.reason_codes)
        lines.extend((
            "\nTo try again, correct the submission to meet the rule(s) and use the project submission form.",
            "If you believe this decision is incorrect, open an appeal: "
            "https://github.com/TPECKA180/awesome-indie-projects/issues/new?template=appeal.yml",
            "Rules: https://github.com/TPECKA180/awesome-indie-projects/blob/main/MODERATION.md",
            "\n— AIP Algorithmic Brain",
        ))
        message = "\n".join(lines) + "\n\nDecision codes: " + ", ".join(decision.reason_codes)
        await self._action(
            issue_id=issue_id, kind="comment:rejected",
            payload={"body": message, "body_sha256": body_hash}, now=now,
            perform=lambda key: self.app_client.ensure_issue_comment(issue_id, idempotency_key=key, body=message),
        )
        await self._action(
            issue_id=issue_id, kind="label:rejected", payload={"label": "aip:rejected"}, now=now,
            perform=lambda _key: self.app_client.ensure_issue_label(issue_id, "aip:rejected"),
        )
        await self._action(
            issue_id=issue_id, kind="close:rejected", payload={"state_reason": "not_planned"}, now=now,
            perform=lambda _key: self.app_client.ensure_issue_closed(issue_id, reason="not_planned"),
        )
        return decision

    async def _apply_pending(
        self, issue: dict[str, Any], decision: Decision, body_hash: str, now: datetime,
        *, repository_id: int | None = None,
    ) -> Decision:
        issue_id = int(issue["number"])
        message = PENDING_MESSAGE
        if repository_id is not None:
            message += f"\n\n<!-- aip-pending-repository:{int(repository_id)} -->"
        await self._action(
            issue_id=issue_id, kind="comment:authorization-pending",
            payload={"body": message, "body_sha256": body_hash}, now=now,
            perform=lambda key: self.app_client.ensure_issue_comment(issue_id, idempotency_key=key, body=message),
        )
        await self._action(
            issue_id=issue_id, kind="label:authorization-pending",
            payload={"label": "aip:authorization-pending"}, now=now,
            perform=lambda _key: self.app_client.ensure_issue_label(issue_id, "aip:authorization-pending"),
        )
        return decision

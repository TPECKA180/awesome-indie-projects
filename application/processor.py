"""Dry-run submission processor. Network errors never become approval decisions."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from engine.aip.core import (
    Decision,
    RepositoryFacts,
    SubmissionFormatError,
    evaluate,
    has_submission_marker,
    parse_issue_form,
)
from engine.aip.store import CatalogStore

from .github_app import GitHubAPIError, GitHubAppClient
from .public_api import PublicGitHubClient, RepositoryNotPublicError

ROOT = Path(__file__).resolve().parents[1]


def _read_taxonomy() -> tuple[set[str], set[str]]:
    categories = json.loads((ROOT / "data/taxonomy/categories.json").read_text(encoding="utf-8"))
    topics = json.loads((ROOT / "data/taxonomy/topics.json").read_text(encoding="utf-8"))
    return set(categories["categories"]), set(topics["topics"])


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("GitHub timestamp has no timezone")
    return parsed.astimezone(timezone.utc)


class SubmissionProcessor:
    """Fetch and evaluate the open submission queue without remote writes."""

    def __init__(
        self,
        store: CatalogStore,
        app_client: GitHubAppClient,
        public_client: PublicGitHubClient | None = None,
    ):
        self.store = store
        self.app_client = app_client
        self.public_client = public_client or PublicGitHubClient()
        self._owns_public = public_client is None

    async def close(self) -> None:
        if self._owns_public:
            await self.public_client.close()

    async def list_open_issues(self, *, max_pages: int = 100) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            # A 304 contains no issues. The store does not retain complete page
            # snapshots, so reusing an ETag would silently skip still-open work
            # after a dry run or restart.
            items, _, not_modified = await self.app_client.list_submission_issue_page(page=page, etag=None)
            if not_modified:
                raise RuntimeError("GitHub returned an empty cached submission page")
            found.extend(item for item in items if "pull_request" not in item and has_submission_marker(item))
            if len(items) < 100:
                break
        else:
            raise RuntimeError(f"Submission queue exceeded the {max_pages * 100} issue safety limit")
        self.store.set_sync_state("last_issue_sync_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return found

    async def evaluate_issue(
        self, issue: dict[str, Any], *, now: datetime | None = None, persist_accepted: bool = False,
        published_repository_ids: set[int] | None = None,
    ) -> Decision:
        current = now or datetime.now(timezone.utc)
        try:
            issue_id = int(issue["number"])
            user_id = int(issue["user"]["id"])
            issue_login = str(issue["user"]["login"])
            profile_url = str(issue["user"].get("html_url", f"https://github.com/{issue_login}"))
            issue_created = _parse_utc(issue["created_at"])
            body = issue.get("body") or ""
            body_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
        except (KeyError, TypeError, ValueError):
            return Decision("retry", ("issue_snapshot_incomplete",))

        # Record every issue once, including rejected applications; issue edits retain
        # the original creation timestamp and stable author ID for quota enforcement.
        previous = self.store.get_submission(issue_id)
        is_new_submission = self.store.record_submission(
            issue_id=issue_id,
            user_id=user_id,
            created_at=issue_created,
            repository_id=None,
            body_sha256=body_hash,
        )
        self.store.record_author_snapshot(
            user_id=user_id,
            login=issue_login,
            profile_url=profile_url,
            submitted_at=issue_created,
            is_new_submission=is_new_submission,
        )
        try:
            identity = await self.public_client.user_snapshot(issue_login)
        except GitHubAPIError as exc:
            result = Decision("retry", ("E015",), details=(f"author_identity_api_{exc.status_code}",))
            self.store.save_decision(issue_id, result, body_hash, current)
            return result
        except (httpx.HTTPError, TimeoutError, OSError):
            result = Decision("retry", ("E015",), details=("author_identity_api_temporarily_unavailable",))
            self.store.save_decision(issue_id, result, body_hash, current)
            return result
        if int(identity["user_id"]) != user_id:
            result = Decision("retry", ("E015",), details=("author_user_id_mismatch",))
            self.store.save_decision(issue_id, result, body_hash, current)
            return result
        issue_login = str(identity["login"])
        profile_url = str(identity["profile_url"])
        self.store.record_author_snapshot(
            user_id=user_id, login=issue_login, profile_url=profile_url,
            submitted_at=issue_created, is_new_submission=False,
        )
        try:
            submission = parse_issue_form(body)
        except SubmissionFormatError as exc:
            result = Decision("rejected", (str(exc),))
            self.store.save_decision(issue_id, result, body_hash, current)
            return result

        try:
            facts: RepositoryFacts = await self.public_client.repository_facts(
                submission.repository_url
            )
        except RepositoryNotPublicError:
            result = Decision("rejected", ("repository_not_found_or_private",))
            self.store.save_decision(issue_id, result, body_hash, current)
            return result
        except GitHubAPIError as exc:
            if exc.status_code == 404:
                result = Decision("rejected", ("repository_not_found_or_private",))
            else:
                result = Decision("retry", (f"github_api_{exc.status_code}",))
            self.store.save_decision(issue_id, result, body_hash, current)
            return result
        except (httpx.HTTPError, TimeoutError, OSError):
            result = Decision("retry", ("repository_lookup_network_error",))
            self.store.save_decision(issue_id, result, body_hash, current)
            return result

        old_repository_id = previous.get("repository_id") if previous else None
        if old_repository_id is not None and int(old_repository_id) != facts.repository_id:
            result = Decision("rejected", ("E020",), details=("repository_identity_changed_during_correction",))
            self.store.save_decision(issue_id, result, body_hash, current)
            self.store.save_ownership_check(
                issue_id=issue_id, repository_id=facts.repository_id, applicant_user_id=user_id,
                repository_owner_id=facts.owner_id, owner_type=facts.owner_type,
                result="repository_identity_changed", checked_at=current,
            )
            return result

        self.store.save_ownership_check(
            issue_id=issue_id, repository_id=facts.repository_id, applicant_user_id=user_id,
            repository_owner_id=facts.owner_id, owner_type=facts.owner_type,
            result="organization_pending" if facts.owner_type.casefold() == "organization"
            else "owner_match" if facts.owner_id == user_id else "owner_mismatch",
            checked_at=current,
        )
        if facts.owner_type.casefold() == "organization" and facts.owner_id is not None:
            self.store.request_organization_authorization(
                repository_id=facts.repository_id,
                organization_id=facts.owner_id,
                applicant_user_id=user_id,
                issue_id=issue_id,
                created_at=issue_created,
                evidence_url=(
                    submission.ownership_authorization.strip()
                    if submission.ownership_authorization.strip().casefold() not in {"n/a", "na", "not applicable"}
                    else None
                ),
            )

        # Update the repository ID after the public API confirms its stable identity.
        self.store.record_submission(
            issue_id=issue_id,
            user_id=user_id,
            created_at=issue_created,
            repository_id=facts.repository_id,
            body_sha256=body_hash,
        )
        categories, topics = _read_taxonomy()
        active = self.store.active_repository_ids(exclude_issue_id=issue_id)
        # A discovered listing is not a duplicate of its owner's submission: after
        # the same deterministic ownership checks, moderation may upgrade that card.
        catalog = {
            int(project["repository_id"])
            for project in self.store.list_projects()
            if project.get("verification_status") != "Discovered"
        } | (published_repository_ids or set())
        result = evaluate(
            submission,
            user_id=user_id,
            issue_id=issue_id,
            issue_created_at=issue_created,
            now=current,
            repository=facts,
            allowed_categories=categories,
            allowed_topics=topics,
            catalog_repository_ids=catalog,
            active_repository_ids=active,
            prior_submissions=self.store.prior_submissions(user_id),
        )
        self.store.save_decision(issue_id, result, body_hash, current)
        if result.status == "accepted" and persist_accepted:
            canonical_url = facts.canonical_url or f"https://github.com/{facts.owner}/{facts.name}"
            self.store.put_project(
                repository_id=facts.repository_id,
                name=submission.project_name,
                url=canonical_url,
                description=submission.description,
                category=submission.category,
                topics=submission.topics,
                added_at=current,
                author_user_id=user_id,
                author_login=issue_login,
                owner_id=facts.owner_id,
                owner_type=facts.owner_type,
                github_description="",
                github_topics=facts.topics,
                languages=facts.languages,
                license_metadata={"spdx_id": facts.license_spdx, "name": facts.license_name},
                full_name=f"{facts.owner}/{facts.name}",
            )
        return result

    async def verify_ownership_before_publish(
        self, *, issue_id: int, applicant_user_id: int, repository_url: str,
        expected_repository_id: int, expected_owner_id: int,
    ) -> Decision:
        """Re-fetch owner and repository identity immediately before publication."""
        try:
            current = await self.public_client.repository_facts(repository_url)
        except GitHubAPIError as exc:
            return Decision("retry", ("E015",), details=(f"github_api_{exc.status_code}",))
        except (httpx.HTTPError, TimeoutError, OSError):
            return Decision("retry", ("E015",), details=("ownership_api_temporarily_unavailable",))
        if current.repository_id != expected_repository_id or current.owner_id != expected_owner_id:
            self.store.save_ownership_check(
                issue_id=issue_id, repository_id=current.repository_id,
                applicant_user_id=applicant_user_id, repository_owner_id=current.owner_id,
                owner_type=current.owner_type, result="owner_changed_during_verification",
                checked_at=datetime.now(timezone.utc),
            )
            return Decision("rejected", ("E017",), details=("repository_owner_changed_during_verification",))
        if current.owner_type.casefold() == "organization":
            return Decision("pending", ("E016",), details=("organization_authorization_required",))
        if current.owner_id != applicant_user_id:
            return Decision("rejected", ("E018", "E019"))
        self.store.save_ownership_check(
            issue_id=issue_id, repository_id=current.repository_id,
            applicant_user_id=applicant_user_id, repository_owner_id=current.owner_id,
            owner_type=current.owner_type, result="owner_match_pre_publish",
            checked_at=datetime.now(timezone.utc),
        )
        return Decision("accepted", ())

    async def dry_run(self, *, max_pages: int = 100) -> list[tuple[int, Decision]]:
        published_ids: set[int] = set()
        catalog_reader = getattr(self.app_client, "read_public_catalog", None)
        if catalog_reader is not None:
            catalog = await catalog_reader()
            published_ids = {int(project["repository_id"]) for project in catalog["projects"]}
        results = []
        for issue in await self.list_open_issues(max_pages=max_pages):
            result = await self.evaluate_issue(issue, published_repository_ids=published_ids)
            results.append((int(issue["number"]), result))
        return results

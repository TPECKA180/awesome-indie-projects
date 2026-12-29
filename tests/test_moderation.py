import asyncio
import copy
from datetime import datetime, timedelta, timezone
import json

import pytest

from engine.aip.core import RepositoryFacts
from engine.aip.store import CatalogStore
from application.moderation import ModerationRunner
from application.processor import SubmissionProcessor


NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)
BODY = """### Project Name
Living Planet

### GitHub Repository URL
https://github.com/example/living-planet

### Ownership Authorization
N/A

### Short Description
A civilization simulator for building and exploring virtual worlds.

### Main Category
Games

### Topics
games, python

### Agreement
- [x] I accept the submission rules.
"""


def make_issue(body=BODY, *, labels=None):
    return {
        "number": 51, "state": "open", "created_at": (NOW - timedelta(days=1)).isoformat(),
        "body": body, "labels": [{"name": label} for label in (labels or ["submission"])],
        "user": {"id": 7, "login": "alice", "html_url": "https://github.com/alice"},
    }


class FakePublicClient:
    def __init__(self, *, owner_id=7, owner_type="User", change_owner_on_call=None):
        self.owner_id = owner_id
        self.owner_type = owner_type
        self.calls = 0
        self.change_owner_on_call = change_owner_on_call

    async def user_snapshot(self, login):
        return {"user_id": 7, "login": "alice", "profile_url": "https://github.com/alice"}

    async def repository_facts(self, url):
        self.calls += 1
        owner_id = 8 if self.change_owner_on_call == self.calls else self.owner_id
        return RepositoryFacts(
            42, "alice", "living-planet", True, False, NOW - timedelta(days=20),
            owner_id=owner_id, owner_type=self.owner_type, topics=("games", "python"),
            canonical_url="https://github.com/alice/living-planet", verified_submitted_url=url,
        )

    async def close(self):
        pass


class FakeAppClient:
    def __init__(self, issue, *, catalog=None, fail_comment_after_create=False, mutate_issue_on_guard=False):
        self.issue = copy.deepcopy(issue)
        self.catalog = catalog or {"schema_version": 1, "generated_at": None, "projects": []}
        self.events = []
        self.comments = {}
        self.comment_bodies = []
        self.labels = set()
        self.fail_comment_after_create = fail_comment_after_create
        self.comment_failed = False
        self.mutate_issue_on_guard = mutate_issue_on_guard
        self.get_issue_calls = 0
        self.commit_count = 0

    async def get_issue(self, issue_number):
        self.get_issue_calls += 1
        result = copy.deepcopy(self.issue)
        if self.mutate_issue_on_guard and self.get_issue_calls > 1:
            result["body"] += "\nEdited after review."
        return result

    async def read_public_catalog(self):
        return copy.deepcopy(self.catalog)

    async def list_submission_issue_page(self, *, page, etag=None):
        if page == 1:
            return ([copy.deepcopy(self.issue)], None, False)
        return ([], None, False)

    async def publish_catalog_files(self, files, *, issue_number, before_ref_update=None):
        if before_ref_update:
            await before_ref_update()
        self.events.append("publish")
        self.commit_count += 1
        self.catalog = json.loads(files["data/catalog/projects.json"])
        return {"created": True, "commit_sha": f"commit-{self.commit_count}", "changed_paths": list(files)}

    async def ensure_issue_comment(self, issue_number, *, idempotency_key, body):
        if idempotency_key in self.comments:
            self.events.append("comment-reconciled")
            return {"created": False, "id": self.comments[idempotency_key]}
        self.comments[idempotency_key] = f"comment-{len(self.comments) + 1}"
        self.comment_bodies.append(body)
        self.events.append("comment")
        if self.fail_comment_after_create and not self.comment_failed:
            self.comment_failed = True
            raise OSError("simulated lost comment response")
        return {"created": True, "id": self.comments[idempotency_key]}

    async def ensure_issue_label(self, issue_number, label):
        self.labels.add(label)
        self.events.append("label:" + label)
        return {"added": True, "label": label}

    async def ensure_issue_closed(self, issue_number, *, reason):
        self.issue["state"] = "closed"
        self.events.append("close:" + reason)
        return {"closed": True, "state_reason": reason}


def runner_for(tmp_path, *, issue=None, public=None, app=None):
    issue = issue or make_issue()
    public = public or FakePublicClient()
    app = app or FakeAppClient(issue)
    store = CatalogStore(tmp_path / "moderation.sqlite3")
    processor = SubmissionProcessor(store, app, public)
    return ModerationRunner(store, processor, app), store, app, public


def test_accepted_issue_publishes_then_replies_labels_and_closes(tmp_path):
    runner, store, app, _ = runner_for(tmp_path)
    result = asyncio.run(runner.process_issue(make_issue(), now=NOW))

    assert result.status == "accepted", (result, app.events, store.publication_job(51), store.pending_remote_actions())
    assert app.catalog["projects"][0]["repository_id"] == 42
    assert app.commit_count == 1, (result, app.events)
    assert app.events.index("publish") < app.events.index("comment")
    assert app.events.index("comment") < app.events.index("label:aip:accepted")
    assert "please consider starring" in app.comment_bodies[0]
    assert "https://github.com/TPECKA180/awesome-indie-projects" in app.comment_bodies[0]
    assert app.events.index("label:aip:accepted") < app.events.index("close:completed")
    assert app.issue["state"] == "closed"
    assert store.list_projects()[0]["repository_id"] == 42
    assert store.publication_job(51)["state"] == "published"
    assert store.pending_remote_actions() == []


def test_discovered_project_owner_submission_upgrades_same_card_and_keeps_provenance(tmp_path):
    issue = make_issue()
    source_provenance = {
        "source_repository": "example/awesome-list", "source_file": "README.md",
        "source_commit_sha": "a" * 40, "source_license": "CC0-1.0",
        "discovered_at": "2026-12-01T00:00:00Z",
    }
    discovered = {
        "repository_id": 42, "name": "Living Planet", "url": "https://github.com/alice/living-planet",
        "description": "A deterministic description.", "category": "Games", "topics": ["games"],
        "status": "active", "added_at": "2026-12-01T00:00:00Z",
        "verification_status": "Discovered", "provenance": source_provenance,
    }
    app = FakeAppClient(issue, catalog={"schema_version": 1, "generated_at": None, "projects": [discovered]})
    runner, store, _, _ = runner_for(tmp_path, issue=issue, app=app)
    store.put_project(
        repository_id=42, name=discovered["name"], url=discovered["url"],
        description=discovered["description"], category="Games", topics=["games"],
        added_at=datetime(2026, 12, 1, tzinfo=timezone.utc), source="discovered",
        verification_status="Discovered", provenance=source_provenance,
    )

    result = asyncio.run(runner.process_issue(issue, now=NOW))

    assert result.status == "accepted", result
    assert app.commit_count == 1
    assert len(app.catalog["projects"]) == 1
    assert app.catalog["projects"][0]["verification_status"] == "Owner Verified"
    assert app.catalog["projects"][0]["provenance"] == source_provenance
    assert store.list_projects()[0]["verification_status"] == "Owner Verified"
    assert store.list_projects()[0]["provenance"] == source_provenance


def test_rejected_issue_gets_explanation_and_is_closed_without_catalog_write(tmp_path):
    issue = make_issue()
    public = FakePublicClient(owner_id=8)
    app = FakeAppClient(issue)
    runner, store, _, _ = runner_for(tmp_path, issue=issue, public=public, app=app)
    result = asyncio.run(runner.process_issue(issue, now=NOW))

    assert result.status == "rejected"
    assert app.commit_count == 0
    assert len(app.comments) == 1
    assert "E018" in app.comment_bodies[0]
    assert "submitting GitHub user ID" in app.comment_bodies[0]
    assert "aip:rejected" in app.labels
    assert app.issue["state"] == "closed"
    assert store.list_projects() == []


def test_organization_submission_stays_open_pending_authorization(tmp_path):
    issue = make_issue()
    public = FakePublicClient(owner_id=900, owner_type="Organization")
    app = FakeAppClient(issue)
    runner, store, _, _ = runner_for(tmp_path, issue=issue, public=public, app=app)
    result = asyncio.run(runner.process_issue(issue, now=NOW))

    assert result.status == "pending"
    assert app.commit_count == 0
    assert app.issue["state"] == "open"
    assert "aip:authorization-pending" in app.labels
    assert store.list_projects() == []


def test_lost_comment_response_is_reconciled_without_duplicate_after_restart(tmp_path):
    issue = make_issue()
    app = FakeAppClient(issue, fail_comment_after_create=True)
    runner, store, _, _ = runner_for(tmp_path, issue=issue, app=app)

    first = asyncio.run(runner.process_issue(issue, now=NOW))
    assert first.status == "retry"
    assert app.commit_count == 1, (first, app.events)
    assert len(app.comments) == 1
    assert app.issue["state"] == "open"

    second = asyncio.run(runner.process_issue(issue, now=NOW + timedelta(minutes=3)))
    assert second.status == "accepted", second
    assert app.commit_count == 1
    assert len(app.comments) == 1
    assert app.issue["state"] == "closed"
    assert "comment-reconciled" in app.events
    assert store.pending_remote_actions() == []


def test_owner_change_immediately_before_publication_fails_closed(tmp_path):
    issue = make_issue()
    public = FakePublicClient(change_owner_on_call=3)
    app = FakeAppClient(issue)
    runner, store, _, _ = runner_for(tmp_path, issue=issue, public=public, app=app)
    result = asyncio.run(runner.process_issue(issue, now=NOW))

    assert result.status == "rejected", result
    assert "E017" in result.reason_codes
    assert app.commit_count == 0
    assert "aip:rejected" in app.labels
    assert app.issue["state"] == "closed"
    assert store.list_projects() == []


def test_edited_issue_replaces_unpublished_job_and_can_be_rechecked(tmp_path):
    issue = make_issue()
    app = FakeAppClient(issue, mutate_issue_on_guard=True)
    runner, store, _, _ = runner_for(tmp_path, issue=issue, app=app)

    first = asyncio.run(runner.process_issue(issue, now=NOW))
    assert first.status == "retry"
    assert store.publication_job(51)["state"] == "queued"
    assert app.commit_count == 0

    edited = make_issue(body=BODY.replace("Living Planet", "Living Planet v2"))
    app.issue = copy.deepcopy(edited)
    app.mutate_issue_on_guard = False
    second = asyncio.run(runner.process_issue(edited, now=NOW + timedelta(minutes=3)))

    assert second.status == "accepted", second
    assert app.commit_count == 1
    assert app.catalog["projects"][0]["name"] == "Living Planet v2"
    assert app.issue["state"] == "closed"
    assert store.pending_remote_actions() == []


def test_process_queue_reads_submissions_and_processes_each_once(tmp_path):
    runner, _, app, _ = runner_for(tmp_path)

    results = asyncio.run(runner.process_queue())

    assert len(results) == 1
    assert results[0][0] == 51 and results[0][1].status == "accepted"
    assert app.commit_count == 1
    assert app.issue["state"] == "closed"


def test_process_queue_honors_emergency_stop_before_any_github_write(tmp_path):
    runner, _, app, _ = runner_for(tmp_path)
    runner.should_stop = lambda: True

    with pytest.raises(RuntimeError, match="stopped by the operator"):
        asyncio.run(runner.process_queue())

    assert app.commit_count == 0
    assert app.events == []


def test_module_not_found_retry_code_exposes_only_safe_module_name():
    error = ModuleNotFoundError("missing module details")
    error.name = "example.missing_module"
    assert ModerationRunner._retry_code(error) == "module_not_found_example.missing_module"

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib

from engine.aip.core import RepositoryFacts
from engine.aip.store import CatalogStore
from application.github_app import GitHubAPIError
from application.processor import SubmissionProcessor


UTC = timezone.utc
NOW = datetime(2026, 12, 4, tzinfo=UTC)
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


class FakeAppClient:
    async def close(self):
        pass


def test_open_queue_is_read_again_after_dry_run_or_restart(tmp_path):
    class CachedPageClient:
        async def list_submission_issue_page(self, *, page, etag=None):
            assert page == 1
            return ([], '"same"', True) if etag else ([issue()], '"same"', False)

    store = CatalogStore(tmp_path / "queue.sqlite3")
    store.set_sync_state("issues-etag:1", '"same"')
    processor = SubmissionProcessor(store, CachedPageClient(), FakePublicClient())
    async def read_twice():
        return await processor.list_open_issues(), await processor.list_open_issues()
    first, second = asyncio.run(read_twice())
    assert [item["number"] for item in first] == [10]
    assert second == first


class FakePublicClient:
    def __init__(self, facts=None, *, user_id=7, current_login=None, error=None):
        self.facts = facts
        self.user_id = user_id
        self.current_login = current_login
        self.error = error

    async def user_snapshot(self, login):
        if self.error:
            raise self.error
        current_login = self.current_login or login
        return {"user_id": self.user_id, "login": current_login, "profile_url": f"https://github.com/{current_login}"}

    async def repository_facts(self, url):
        if self.error:
            raise self.error
        return self.facts

    async def close(self):
        pass


def issue(number=10, body=BODY, login="alice"):
    return {
        "number": number,
        "labels": [{"name": "submission"}],
        "created_at": (NOW-timedelta(days=1)).isoformat(),
        "body": body,
        "user": {"id": 7, "login": login, "html_url": f"https://github.com/{login}"},
    }


def facts(*, repo_id=42, owner_id=7, owner_type="User"):
    return RepositoryFacts(
        repo_id, "alice", "living-planet", True, False, NOW-timedelta(days=15),
        owner_id=owner_id, owner_type=owner_type, topics=("games", "python"),
        canonical_url="https://github.com/alice/living-planet",
        verified_submitted_url="https://github.com/example/living-planet",
    )


def test_processor_rejects_third_party_personal_repo(tmp_path):
    store = CatalogStore(tmp_path / "db.sqlite3")
    processor = SubmissionProcessor(store, FakeAppClient(), FakePublicClient(facts(owner_id=8)))
    result = asyncio.run(processor.evaluate_issue(issue(), now=NOW))
    assert result.status == "rejected"
    assert {"E018", "E019"}.issubset(result.reason_codes)
    assert store.list_projects() == []


def test_processor_keeps_organization_repo_pending_and_records_request(tmp_path):
    store = CatalogStore(tmp_path / "db.sqlite3")
    processor = SubmissionProcessor(store, FakeAppClient(), FakePublicClient(facts(owner_type="Organization", owner_id=900)))
    result = asyncio.run(processor.evaluate_issue(issue(), now=NOW))
    assert result.status == "pending"
    with store.connect() as db:
        row = db.execute("SELECT status,organization_id FROM organization_authorization_requests").fetchone()
    assert tuple(row) == ("pending", 900)
    assert store.list_projects() == []


def test_processor_rejects_repository_identity_change_on_edit(tmp_path):
    store = CatalogStore(tmp_path / "db.sqlite3")
    body_hash = hashlib.sha256(BODY.encode()).hexdigest()
    store.record_submission(issue_id=10, user_id=7, created_at=NOW-timedelta(days=1),
                            repository_id=42, body_sha256=body_hash)
    processor = SubmissionProcessor(store, FakeAppClient(), FakePublicClient(facts(repo_id=43)))
    result = asyncio.run(processor.evaluate_issue(issue(), now=NOW))
    assert result.status == "rejected"
    assert result.reason_codes == ("E020",)


def test_pre_publish_owner_change_fails_closed(tmp_path):
    store = CatalogStore(tmp_path / "db.sqlite3")
    processor = SubmissionProcessor(store, FakeAppClient(), FakePublicClient(facts(repo_id=42, owner_id=8)))
    result = asyncio.run(processor.verify_ownership_before_publish(
        issue_id=10, applicant_user_id=7,
        repository_url="https://github.com/example/living-planet",
        expected_repository_id=42, expected_owner_id=7,
    ))
    assert result.status == "rejected"
    assert result.reason_codes == ("E017",)


def test_user_id_mismatch_does_not_trust_login_name(tmp_path):
    store = CatalogStore(tmp_path / "db.sqlite3")
    processor = SubmissionProcessor(store, FakeAppClient(), FakePublicClient(facts(), user_id=999))
    result = asyncio.run(processor.evaluate_issue(issue(), now=NOW))
    assert result.status == "retry"
    assert result.reason_codes == ("E015",)
    assert store.list_projects() == []


def test_author_rename_keeps_stable_identity_and_registry_history(tmp_path):
    store = CatalogStore(tmp_path / "db.sqlite3")
    processor = SubmissionProcessor(
        store, FakeAppClient(), FakePublicClient(facts(owner_id=7), current_login="alice-new")
    )
    result = asyncio.run(processor.evaluate_issue(issue(login="alice-old"), now=NOW))
    assert result.status == "accepted"
    author = store.list_authors()[0]
    assert author["user_id"] == 7 and author["login"] == "alice-new"
    with store.connect() as db:
        names = db.execute("SELECT login FROM author_usernames WHERE user_id=? ORDER BY login", (7,)).fetchall()
    assert [row["login"] for row in names] == ["alice-new", "alice-old"]


def test_temporary_identity_api_failure_is_retryable(tmp_path):
    store = CatalogStore(tmp_path / "db.sqlite3")
    error = GitHubAPIError(503, "unavailable")
    processor = SubmissionProcessor(store, FakeAppClient(), FakePublicClient(error=error))
    result = asyncio.run(processor.evaluate_issue(issue(), now=NOW))
    assert result.status == "retry"
    assert "E015" in result.reason_codes


def test_dry_run_checks_published_catalog_from_github_before_accepting(tmp_path):
    class QueueAppClient(FakeAppClient):
        async def read_public_catalog(self):
            return {"schema_version": 1, "projects": [{"repository_id": 42}]}

        async def list_submission_issue_page(self, *, page, etag=None):
            return ([issue()], None, False)

    store = CatalogStore(tmp_path / "db.sqlite3")
    processor = SubmissionProcessor(store, QueueAppClient(), FakePublicClient(facts()))
    result = asyncio.run(processor.dry_run())

    assert len(result) == 1
    assert result[0][1].status == "rejected"
    assert "duplicate_catalog_repository" in result[0][1].reason_codes
    last_sync = store.get_sync_state("last_issue_sync_at")
    assert last_sync is not None
    datetime.fromisoformat(last_sync)

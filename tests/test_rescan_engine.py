import asyncio
import base64
import gzip
import json
from datetime import datetime, timezone

from application.github_app import GitHubAPIError
from application.rescan_engine import CatalogRescanEngine
from engine.aip.core import RepositoryFacts
from engine.aip.store import CatalogStore


class FakeApp:
    def __init__(self, catalog):
        self.catalog = catalog
        self.published = []

    async def read_public_catalog(self, *, branch="main"):
        return self.catalog

    async def publish_catalog_files(self, files, *, commit_message, progress_callback=None):
        self.published.append(files)
        return {"commit_sha": "f" * 40}


class FakePublic:
    def __init__(self, facts=None, error=None):
        self.facts = facts
        self.error = error
        self.calls = 0
        self.content_check_values = []

    async def repository_facts(self, url, *, check_contents=True):
        self.calls += 1
        self.content_check_values.append(check_contents)
        if self.error:
            raise self.error
        return self.facts


def project():
    return {
        "repository_id": 87, "name": "Old Name", "url": "https://github.com/old/name",
        "description": "Old description", "category": "Developer Tools", "topics": ["cli"],
        "status": "active", "added_at": "2026-01-01T00:00:00Z", "owner_id": 5,
        "verification_status": "Discovered", "provenance": {"source_repository": "source/list"},
    }


def facts(*, repository_id=87, owner_id=5):
    return RepositoryFacts(
        repository_id, "new", "renamed", True, False, datetime(2020, 1, 1, tzinfo=timezone.utc),
        owner_id=owner_id, owner_type="User", topics=("cli", "python"),
        canonical_url="https://github.com/new/renamed", description="Updated from GitHub",
        language="Python", languages=("Python", "Rust"), license_spdx="MIT", license_name="MIT License",
        stargazers_count=321, language_bytes={"Python": 800, "Rust": 200}, archived=False,
    )


def test_rescan_refreshes_metadata_preserving_identity_provenance_and_verification(tmp_path):
    store = CatalogStore(tmp_path / "state.sqlite3")
    app = FakeApp({"schema_version": 1, "projects": [project()]})
    public = FakePublic(facts())
    engine = CatalogRescanEngine(store, public, app)

    result = asyncio.run(engine.run(source_sha="a" * 40))

    assert result["state"] == "COMPLETED"
    assert result["counts"] == {"updated": 1}
    assert result["commit_sha"] == "f" * 40
    assert public.content_check_values == [False]
    public = app.published[0]["data/catalog/projects.json"]
    assert "Updated from GitHub" in public
    updated = json.loads(public)["projects"][0]
    assert updated["stargazers_count"] == 321
    assert updated["language_bytes"] == {"Python": 800, "Rust": 200}
    assert updated["archived"] is False
    assert "new/renamed" in public
    assert len(app.published[0]["data/catalog/direct/blocks/b000000.json"]) > 0
    assert "\"verification_status\": \"Discovered\"" in public
    assert "source/list" in public
    manifest = json.loads(app.published[0]["data/universe/manifest.json"])
    stars_descriptor = manifest["files"]["stars"]
    stars_path = "data/universe/" + stars_descriptor["path"]
    star_records = json.loads(gzip.decompress(base64.b64decode(app.published[0][stars_path])))
    star_records = star_records["stars"]
    assert star_records[0]["starCount"] == 321
    assert star_records[0]["topStar"] is True
    assert star_records[0]["name"] == "renamed"


def test_rescan_checkpoints_rate_limit_and_resumes_without_losing_snapshot(tmp_path):
    store = CatalogStore(tmp_path / "state.sqlite3")
    app = FakeApp({"schema_version": 1, "projects": [project()]})
    public = FakePublic(error=GitHubAPIError(429, "rate limited", retry_at=datetime.now(timezone.utc)))
    engine = CatalogRescanEngine(store, public, app)

    first = asyncio.run(engine.run(source_sha="a" * 40))
    assert first["state"] == "WAITING_RATE_LIMIT" and first["remaining"] == 1
    assert app.published == []

    public.error = None
    public.facts = facts()
    second = asyncio.run(engine.run(source_sha="b" * 40))
    assert second["state"] == "COMPLETED"
    assert public.calls == 2
    assert len(app.published) == 1

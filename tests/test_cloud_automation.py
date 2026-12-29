import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from automation import runner
from application.project_records import acceptance_message, submission_project
from engine.aip.core import Decision


def test_daily_quota_counts_unique_completed_and_reserved():
    day = "2026-12-29"
    entries = [{"issue": 1, "day": day}, {"issue": 2, "day": "2026-12-28"}]
    issues = [
        {"number": 1, "state": "closed", "closed_at": day + "T12:00:00Z",
         "labels": [{"name": "aip:accepted"}, {"name": "submission"}]},
        {"number": 3, "state": "closed", "closed_at": day + "T11:00:00Z",
         "labels": [{"name": "aip:rejected"}, {"name": "submission"}]},
        {"number": 4, "state": "open", "updated_at": day + "T11:00:00Z",
         "labels": [{"name": "aip:authorization-pending"}, {"name": "submission"}]},
    ]
    assert runner.quota_used(entries, issues, day) == {1, 3}
    for invalid in (0, 11, True, "10"):
        with pytest.raises(ValueError):
            runner.daily_limit({"daily_limit": invalid})


@pytest.mark.parametrize("size,expected", [(0, 0), (1, 1), (10, 10), (13, 10)])
def test_batch_and_daily_limit(monkeypatch, tmp_path, size, expected):
    day = datetime(2026, 12, 29, 17, tzinfo=timezone.utc)
    monkeypatch.setattr(runner, "utc_now", lambda: day)
    paths = {"CONFIG": {"enabled": True, "daily_limit": 10},
             "STATE": {"schema_version": 1, "entries": []},
             "CATALOG": {"projects": [], "generated_at": "2026-12-28T00:00:00Z"},
             "SITE_VERSION": {"version": "old"}, "STATUS": {}}
    for key, value in paths.items():
        path = tmp_path / (key + ".json")
        path.write_text(json.dumps(value), encoding="utf-8")
        monkeypatch.setattr(runner, key, path)
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    (tmp_path / "README.md").write_text("readme", encoding="utf-8")
    issues = {i: {"number": i, "state": "open", "created_at": f"2026-12-01T00:00:{i:02}Z",
                  "body": "body", "user": {"id": i}, "labels": [{"name": "submission"}]}
              for i in range(1, size + 1)}
    facts = lambda i: SimpleNamespace(repository_id=i + 100, owner_id=i, owner_type="User",
        canonical_url=f"https://github.com/user/repo{i}", owner="user", name=f"repo{i}",
        topics=(), languages=(), license_spdx=None, license_name=None)

    class Client:
        async def get_issue(self, number):
            return issues[number]

    class Public:
        async def repository_facts(self, url):
            return facts(int(url))

    class Store:
        def __init__(self, path): pass
        def latest_ownership_check(self, number):
            return {"result": "owner_match", "repository_id": number + 100, "repository_owner_id": number}
        def list_authors(self):
            return [{"user_id": i, "login": f"user{i}", "profile_url": f"https://github.com/user{i}"}
                    for i in issues]

    class Processor:
        def __init__(self, *args): pass
        async def list_open_issues(self): return list(issues.values())
        async def evaluate_issue(self, issue, **kwargs): return Decision("accepted", ())
        async def verify_ownership_before_publish(self, **kwargs): return Decision("accepted", ())
        async def close(self): pass

    async def recent(*args): return []
    async def repository(url): return facts(int(url))
    # Each synthetic form identifies its test repository by the issue number.
    for i, issue in issues.items():
        issue["body"] = str(i)
    monkeypatch.setattr(runner, "recent_decisions", recent)
    monkeypatch.setattr(runner, "CatalogStore", Store)
    monkeypatch.setattr(runner, "SubmissionProcessor", Processor)
    monkeypatch.setattr(runner, "parse_issue_form", lambda body: SimpleNamespace(
        repository_url=body, project_name="Probe", description="Test project", category="Games", topics=[]))
    monkeypatch.setattr(runner, "build_catalog_publication", lambda *a, **k: {
        "site-version.json": '{"version":"new"}'})
    monkeypatch.setattr(runner, "verify_generated", lambda *a: None)
    monkeypatch.setattr(runner, "write_publication", lambda *a: None)
    result = asyncio.run(runner.prepare(Client(), Public()))
    assert len(runner.read_json(runner.STATE)["entries"]) == expected
    assert result["deploy"] == bool(expected)
    assert runner.read_json(runner.STATUS)["decisions_today"] == expected


def test_verified_record_and_optional_star_request():
    facts = SimpleNamespace(repository_id=42, owner_id=7, owner_type="User", canonical_url="https://github.com/a/b",
        owner="a", name="b", topics=("python",), languages=("Python",), license_spdx="MIT", license_name="MIT")
    form = SimpleNamespace(project_name="Example", description="An example project", category="Games", topics=["python"])
    author = {"user_id": 7, "login": "a", "profile_url": "https://github.com/a"}
    project = submission_project(form, facts, author, datetime.now(timezone.utc))
    assert project["verification_status"] == "Owner Verified"
    message = acceptance_message(project, runner.SITE_BASE)
    assert "/projects/42/" in message and "https://github.com/a/b" in message
    assert "please consider" in message and "automated response" in message
    with pytest.raises(ValueError):
        submission_project(form, facts, {**author, "user_id": 8}, datetime.now(timezone.utc))


def test_real_generated_search_pages_and_incremental_map(tmp_path):
    from application.publication import build_catalog_publication, read_published_universe_state
    from engine.aip.universe import build_universe

    facts = SimpleNamespace(repository_id=987654321, owner_id=7, owner_type="User",
        canonical_url="https://github.com/alice/cloud-probe", owner="alice", name="cloud-probe",
        topics=("python", "visualization"), languages=("Python",), license_spdx="MIT", license_name="MIT",
        stargazers_count=123, language_bytes={"Python": 1000})
    form = SimpleNamespace(project_name="Cloud Probe", description="A visualization tool for independent developers.",
        category="Developer Tools", topics=["python"])
    project = submission_project(form, facts, {"user_id": 7, "login": "alice",
        "profile_url": "https://github.com/alice"}, datetime.now(timezone.utc))
    catalog = {"generated_at": "2026-12-29T00:00:00Z", "projects": [project]}
    files = build_catalog_publication(catalog, source_root=runner.ROOT)
    runner.verify_generated(files, [project])
    for path, content in files.items():
        if path.startswith("data/universe/"):
            target = tmp_path / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content.encode("utf-8"))
    layout, history = read_published_universe_state(tmp_path)
    assert history["snapshotCount"] == 1
    second = {**project, "repository_id": 987654322, "name": "Second Probe"}
    universe = build_universe({**catalog, "projects": [project, second]}, ["Developer Tools"], previous_layout=layout)
    assert universe["layout"][str(project["repository_id"])]["xyz"] == layout[str(project["repository_id"])]["xyz"]
    assert len(universe["stars"]) == 2


def test_finalize_requires_live_search_map_and_pages(monkeypatch, tmp_path):
    import hashlib
    import httpx

    def put(path, value):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(value, separators=(",", ":")).encode()
        target.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    monkeypatch.setattr(runner, "ROOT", tmp_path)
    for key, path in (("STATE", "state.json"), ("STATUS", "status.json"), ("CATALOG", "catalog.json"),
                      ("SITE_VERSION", "site-version.json")):
        monkeypatch.setattr(runner, key, tmp_path / path)
    issue = {"number": 1, "state": "open", "body": "form", "user": {"id": 7},
             "labels": [{"name": "submission"}]}
    project = {"repository_id": 42, "name": "Cloud Probe", "url": "https://github.com/alice/probe",
               "author_user_id": 7, "verification_status": "Owner Verified"}
    put("state.json", {"entries": [{"issue": 1, "repository_id": 42, "owner_id": 7,
                                   "body_sha256": runner.body_hash(issue)}]})
    put("status.json", {"status": "prepared"})
    put("site-version.json", {"version": "new"})
    put("catalog.json", {"projects": [project]})
    block_hash = put("data/catalog/direct/blocks/b000000.json", {"projects": [project]})
    rank_hash = put("data/catalog/direct/indexes/ranking/cl.json", {"cloud": [[0, 0, 1]]})
    put("data/catalog/direct/manifest.json", {"block_size": 100,
        "blocks": [{"path": "blocks/b000000.json", "sha256": block_hash}],
        "ranking_segments": {"cl": {"path": "indexes/ranking/cl.json", "sha256": rank_hash}}})
    star_hash = put("data/universe/stars.json", {"stars": [{"id": 42}]})
    put("data/universe/manifest.json", {"files": {"stars": {"path": "stars.json", "sha256": star_hash}}})
    events = []

    class Client:
        async def get_issue(self, number): return issue
        async def ensure_issue_comment(self, number, **kwargs): events.append(("comment", kwargs["body"]))
        async def ensure_issue_label(self, number, label): events.append(("label", label))
        async def ensure_issue_closed(self, number, **kwargs): events.append(("close", number))
        async def list_submission_issue_page(self, **kwargs): return [], None, False

    class Web:
        broken = False
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, url, **kwargs):
            relative = url.removeprefix(runner.SITE_BASE)
            if relative == "site-version.json":
                return httpx.Response(200, json={"version": "new"}, request=httpx.Request("GET", url))
            if relative == "projects/42/":
                return httpx.Response(200, text=project["url"], request=httpx.Request("GET", url))
            if relative == "developers/7/":
                return httpx.Response(200, text="projects/42/", request=httpx.Request("GET", url))
            raw = (tmp_path / relative).read_bytes()
            return httpx.Response(200, content=b"bad" if self.broken else raw, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "AsyncClient", Web)
    Web.broken = True
    with pytest.raises(RuntimeError, match="differs"):
        asyncio.run(runner.finalize(Client(), None, "new"))
    assert not events
    Web.broken = False
    asyncio.run(runner.finalize(Client(), None, "new"))
    assert [event[0] for event in events] == ["comment", "label", "close"]
    assert "please consider starring" in events[0][1]
    assert runner.read_json(runner.STATUS)["status"] == "published"


def test_pending_snapshot_is_recovered_only_from_our_bot():
    issue = {"number": 12, "body": "original"}
    message = runner.PENDING_MESSAGE + "\n\n<!-- aip-pending-repository:42 -->"
    key, _ = runner.ModerationRunner._action_key(12, "comment:authorization-pending",
        {"body": message, "body_sha256": runner.body_hash(issue)})
    comment = {"user": {"login": "github-actions[bot]"},
               "body": message + f"\n<!-- aip-moderation:12:{key} -->"}

    class Client:
        async def request(self, *args, **kwargs):
            return SimpleNamespace(json=lambda: [comment])

    assert asyncio.run(runner.pending_comment_state(Client(), issue)) == (42, True)
    assert asyncio.run(runner.pending_comment_state(Client(), {**issue, "body": "edited"})) == (42, False)
    comment["user"]["login"] = "someone-else"
    assert asyncio.run(runner.pending_comment_state(Client(), issue)) == (None, False)


def test_pack_preserves_public_verification_and_skips_catalog_documentation(monkeypatch, tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    monkeypatch.setattr(runner, "ROOT", root)
    for name in ("index.html", "googlef60a21260a2901bd.html", "data/catalog/shards/README.md",
                 "data/catalog/shards/example.json"):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("test", encoding="utf-8")
    destination = tmp_path / "site"
    runner.pack(destination)
    assert (destination / "googlef60a21260a2901bd.html").is_file()
    assert (destination / "data/catalog/shards/example.json").is_file()
    assert not (destination / "data/catalog/shards/README.md").exists()

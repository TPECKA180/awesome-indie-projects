import asyncio

import pytest

from engine.aip.core import has_submission_marker
from engine.aip import universe
from engine.aip.store import CatalogStore
from application.processor import SubmissionProcessor
from test_moderation import make_issue, runner_for, NOW
from test_universe import project


@pytest.mark.parametrize("title", [
    "# [Submission]: Example", r"# [Submission]\: Example", "[submission]: Example",
])
def test_submission_prefix_is_anchored(title):
    assert has_submission_marker({"title": title})
    assert has_submission_marker({"body": title + "\n### Project Name"})
    assert not has_submission_marker({"title": "Discussion " + title})
    assert not has_submission_marker({"body": "Discussion\n" + title})


def test_queue_filters_non_submissions_and_paginates_raw_results(tmp_path):
    class Client:
        async def list_submission_issue_page(self, *, page, etag=None):
            if page == 1:
                return ([{"number": n, "title": "Discussion"} for n in range(100)], None, False)
            return ([{"number": 101, "title": "# [Submission]: Test"},
                     {"number": 102, "title": "# [Submission]: PR", "pull_request": {}}], None, False)
    processor = SubmissionProcessor(CatalogStore(tmp_path / "test.sqlite3"), Client(), object())
    assert [item["number"] for item in asyncio.run(processor.list_open_issues())] == [101]


def test_live_moderation_adds_missing_label_before_processing(tmp_path):
    issue = make_issue()
    issue["title"] = "# [Submission]: Living Planet"
    issue["labels"] = []
    runner, _, app, _ = runner_for(tmp_path, issue=issue)
    original = app.ensure_issue_label
    async def ensure(number, label):
        if label == "submission":
            app.issue["labels"].append({"name": label})
        return await original(number, label)
    app.ensure_issue_label = ensure
    decision = asyncio.run(runner.process_issue(issue, now=NOW))
    assert decision.status == "accepted"
    assert app.events.index("label:submission") < app.events.index("publish")


def test_incremental_reuses_cached_stars_and_graph(monkeypatch):
    projects = [project(i) for i in range(1, 41)]
    initial = universe.build_universe({"projects": projects}, ["Tools"])
    calls = []
    original = universe.blended_star_color
    def color(category, languages):
        calls.append(category)
        return original(category, languages)
    monkeypatch.setattr(universe, "blended_star_color", color)
    def no_full_graph(*args):
        raise AssertionError("Full graph must not be rebuilt for additions")
    monkeypatch.setattr(universe, "_build_connections", no_full_graph)
    updated = universe.build_universe({"projects": [*projects, project(41)]}, ["Tools"],
                                      previous_layout=initial["layout"])
    assert len(calls) == 1
    assert updated["summary"]["isolatedCount"] == 0
    assert updated["summary"]["maximumDegree"] <= universe.MAX_CONNECTIONS
    assert {s["id"]: s["xyz"] for s in updated["stars"][:-1]} == {
        s["id"]: s["xyz"] for s in initial["stars"]
    }

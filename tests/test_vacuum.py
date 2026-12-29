import asyncio
import base64
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
import yaml

from engine.aip.store import CatalogStore
from engine.aip.vacuum import (
    AdmissionError, LegalAdmissionGate, TrustTier, VacuumState, VacuumStateMachine,
    build_discovered_project, classify_repository, extract_repository_links,
    load_trusted_sources, normalize_github_repository_url, repository_is_eligible,
)

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)
REGISTRY = "data/sources/trusted_sources.json"


def test_closed_registry_has_only_owner_enabled_audited_sources():
    sources = load_trusted_sources(REGISTRY)
    assert len(sources) == 900
    assert sum(source.proposed_tier == TrustTier.T3 for source in sources) == 261
    assert sum(source.proposed_tier == TrustTier.T2 for source in sources) == 425
    enabled = [source for source in sources if source.import_enabled]
    assert len(enabled) == 28
    assert all(source.legal_status == "OPERATOR_APPROVED_DISCOVERY" for source in enabled)
    assert all(len(source.allowed_files) == 1 and source.allowed_files[0].casefold() == "readme.md" for source in enabled)
    assert all(not source.import_enabled for source in sources if source.tier in {TrustTier.T1, TrustTier.TX})


def test_round_robin_selects_the_least_recently_checked_source():
    from application.vacuum_engine import _select_next_source
    older = (load_trusted_sources(REGISTRY)[0], {"source_id": "old", "updated_at": "2026-01-01T00:00:00Z"})
    newer = (load_trusted_sources(REGISTRY)[1], {"source_id": "new", "updated_at": "2026-01-02T00:00:00Z"})
    assert _select_next_source([newer, older]) == older

def test_candidate_checkpoints_advance_cursor_and_recover_pending_project(tmp_path):
    store = CatalogStore(tmp_path / "catalog.sqlite3")
    store.update_vacuum_source_state("source-a", updated_at=NOW, position=0, processing_state="READY")
    project = {"repository_id": 44, "name": "A discovered project"}
    store.checkpoint_vacuum_candidate(
        source_id="source-a", source_sha="a" * 40, candidate_index=0,
        candidate_url="https://github.com/example/project", state="candidate", project=project, now=NOW,
    )
    state = store.vacuum_source_state("source-a")
    assert state["position"] == 1 and state["last_processed_sha"] == "a" * 40
    assert store.pending_vacuum_projects("source-a", "a" * 40) == [project]


def test_admission_gate_accepts_owner_enabled_link_discovery_source():
    source = next(s for s in load_trusted_sources(REGISTRY) if s.repository == "avelino/awesome-go")
    allowed, reason = LegalAdmissionGate.check(
        source, current_repository_id=source.repository_id or 123,
        current_license_sha256=source.license_sha256,
        current_readme_sha256=source.readme_sha256,
        operator_approved_at="2026-12-05T00:00:00Z",
    )
    assert allowed and reason == "admitted"


def test_admission_gate_keeps_blocked_source_disabled():
    source = next(s for s in load_trusted_sources(REGISTRY) if s.tier == TrustTier.TX)
    allowed, reason = LegalAdmissionGate.check(
        source, current_repository_id=source.repository_id or 123,
        current_license_sha256=source.license_sha256,
        current_readme_sha256=source.readme_sha256,
        operator_approved_at="2026-12-05T00:00:00Z",
    )
    assert not allowed and reason == "source_tier_not_admitted"


def test_admission_requires_explicit_complete_exact_evidence():
    source = next(s for s in load_trusted_sources(REGISTRY) if s.repository == "avelino/awesome-go")
    source = replace(
        source, repository_id=123, tier=TrustTier.T2, legal_status="APPROVED",
        license_spdx="MIT", license_url="https://github.com/x/y/blob/" + "a" * 40 + "/LICENSE",
        verified_commit_sha="a" * 40, license_sha256="b" * 64, readme_sha256="c" * 64,
        allowed_files=("README.md",), attribution="Required license attribution", import_enabled=True,
    )
    common = dict(current_repository_id=123, current_license_sha256="b" * 64,
                  current_readme_sha256="c" * 64, operator_approved_at="2026-12-05T00:00:00Z")
    assert LegalAdmissionGate.check(source, **common) == (True, "admitted")
    assert LegalAdmissionGate.check(source, **{**common, "current_license_sha256": "d" * 64}) == (
        False, "license_changed_or_unavailable",
    )
    assert LegalAdmissionGate.check(source, **{**common, "current_readme_sha256": "d" * 64}) == (
        False, "source_terms_changed_or_unavailable",
    )
    assert LegalAdmissionGate.check(source, **{**common, "current_repository_id": 999}) == (
        False, "repository_identity_not_verified",
    )
    assert LegalAdmissionGate.check(source, **{**common, "operator_approved_at": None}) == (
        False, "operator_activation_not_confirmed",
    )


@pytest.mark.parametrize("value,expected", [
    ("https://github.com/Owner/Project.git?tab=readme", "https://github.com/Owner/Project"),
    ("https://github.com/Owner/Project/blob/main/README.md", "https://github.com/Owner/Project"),
    ("https://github.com/Owner/Project/releases/tag/v1", "https://github.com/Owner/Project"),
    ("https://www.github.com/Owner/Project/tree/main/src", "https://github.com/Owner/Project"),
    ("http://github.com/Owner/Project", None),
    ("https://github.com.evil.example/Owner/Project", None),
    ("https://github.com/Owner", None),
    ("https://github.com/topics/python", None),
    ("https://user:pass@github.com/Owner/Project", None),
])
def test_normalizes_only_safe_github_repository_urls(value, expected):
    assert normalize_github_repository_url(value) == expected


def test_markdown_parser_supports_links_tables_nested_lists_and_sections():
    content = """# Intro
- [Project](https://github.com/acme/one)
- Nested: https://github.com/acme/two/tree/main/docs
| Name | Repository |
|---|---|
| Three | [repo](https://github.com/acme/three.git?tab=readme) |
# Other
- https://github.com/skip/not-allowed
"""
    links = extract_repository_links(
        content, source_file="README.md", allowed_files=("README.md",), allowed_sections=("intro",),
    )
    assert links == [
        "https://github.com/acme/one", "https://github.com/acme/two", "https://github.com/acme/three",
    ]


def test_json_yaml_and_csv_parsers_are_safe_and_normalized():
    assert extract_repository_links(
        json.dumps({"items": ["https://github.com/acme/json"]}),
        source_file="items.json", allowed_files=("items.json",),
    ) == ["https://github.com/acme/json"]
    yml = yaml.safe_dump({"items": ["https://github.com/acme/yaml"]})
    assert extract_repository_links(yml, source_file="items.yml", allowed_files=("items.yml",)) == [
        "https://github.com/acme/yaml",
    ]
    assert extract_repository_links(
        "name,url\nproject,https://github.com/acme/csv\n", source_file="items.csv",
        allowed_files=("items.csv",),
    ) == ["https://github.com/acme/csv"]


def test_parser_enforces_source_file_allowlist_and_size():
    with pytest.raises(AdmissionError):
        extract_repository_links("https://github.com/acme/repo", source_file="README.md", allowed_files=("data.json",))
    with pytest.raises(ValueError, match="Unsafe"):
        extract_repository_links("x", source_file="../README.md", allowed_files=("../README.md",))
    with pytest.raises(ValueError, match="one megabyte"):
        extract_repository_links("x" * 1_000_001, source_file="README.md", allowed_files=("README.md",))
    with pytest.raises(ValueError, match="Unsupported"):
        extract_repository_links("x", source_file="file.bin", allowed_files=("file.bin",))


def test_classifier_is_deterministic_and_does_not_copy_description():
    categories = ["Developer Tools", "Artificial Intelligence", "Other Software"]
    topics = ["python", "developer-tools", "open-source", "cli"]
    facts = dict(name="python-cli-tool", description="A private assistant secret phrase", topics=("cli", "python"),
                 language="Python", categories=categories, allowed_topics=topics)
    first = classify_repository(**facts)
    second = classify_repository(**facts)
    assert first == second
    assert first.eligible and first.category == "Developer Tools"
    assert first.tags == tuple(sorted(set(first.tags)))


def test_classifier_rejects_nonsoftware_curations():
    result = classify_repository(
        name="awesome-python-courses", description="A list of online books and courses", topics=(), language=None,
        categories=["Education", "Other Software"], allowed_topics=["education", "open-source"],
    )
    assert not result.eligible


def test_classifier_keeps_any_valid_github_topics_without_static_allowlist():
    result = classify_repository(
        name="planet-ai-simulator", description="An AI simulation tool",
        topics=("artificial-intelligence", "multi-agent-systems"), language="Python",
        categories=["Artificial Intelligence"], allowed_topics=["python"],
    )
    assert result.eligible
    assert {"artificial-intelligence", "multi-agent-systems"}.issubset(result.tags)


def test_classifier_uses_allowed_category_fallback_when_topics_are_empty():
    result = classify_repository(
        name="python-cli-tool", description="Command line developer tool", topics=(), language="Python",
        categories=["Developer Tools"], allowed_topics=["developer-tools"],
    )
    assert result.eligible
    assert result.tags == ("developer-tools",)

def test_repository_eligibility_has_no_age_gate_and_keeps_owner_removal_suppression():
    classification = classify_repository(
        name="cli-tool", description="Command line software", topics=("cli",), language="Python",
        categories=["Developer Tools"], allowed_topics=["cli", "developer-tools"],
    )
    assert repository_is_eligible(
        is_public=True, is_empty=False, created_at=NOW - timedelta(days=14), now=NOW,
        classification=classification, already_imported=False, excluded=False,
    ) == (True, "eligible")
    assert repository_is_eligible(
        is_public=True, is_empty=False, created_at=NOW - timedelta(days=15), now=NOW,
        classification=classification, already_imported=False, excluded=True,
    ) == (False, "owner_removal_exclusion")
    assert repository_is_eligible(
        is_public=True, is_empty=False, created_at=NOW - timedelta(days=15), now=NOW,
        classification=classification, already_imported=False, excluded=False,
    ) == (True, "eligible")


def test_discovered_card_contains_only_independent_minimal_metadata():
    source = next(s for s in load_trusted_sources(REGISTRY) if s.repository == "avelino/awesome-go")
    project = build_discovered_project(
        repository_id=11, owner="indie", name="Notes", category="Productivity", tags=("productivity",),
        source=source, source_file="README.md", source_commit_sha="a" * 40,
        source_license="MIT", discovered_at=NOW, owner_id=12,
    )
    assert project["verification_status"] == "Discovered"
    assert project["description"] == "Public GitHub software project in Productivity."
    assert "private assistant secret phrase" not in str(project)
    assert project["provenance"]["source_repository"] == "avelino/awesome-go"
    assert "stars" not in project and "forks" not in project


def test_vacuum_state_machine_rejects_uncontrolled_transitions():
    machine = VacuumStateMachine()
    with pytest.raises(ValueError, match="Invalid vacuum state transition"):
        machine.transition(VacuumState.PUBLISHING_CATALOG)
    machine.transition(VacuumState.STARTING, reason="start")
    machine.transition(VacuumState.SELECTING_SOURCE, reason="source")
    assert machine.state == VacuumState.SELECTING_SOURCE


def test_sqlite_vacuum_state_batch_finalize_is_idempotent_and_records_provenance(tmp_path):
    store = CatalogStore(tmp_path / "vacuum.sqlite3")
    source = next(s for s in load_trusted_sources(REGISTRY) if s.repository == "avelino/awesome-go")
    project = build_discovered_project(
        repository_id=12345, owner="indie", name="Notes", category="Productivity", tags=("productivity",),
        source=source, source_file="README.md", source_commit_sha="a" * 40,
        source_license="MIT", discovered_at=NOW, owner_id=77,
    )
    store.update_vacuum_source_state(source.source_id, updated_at=NOW, position=0, processing_state="READY")
    store.create_vacuum_run("a" * 32, now=NOW)
    store.stage_vacuum_batch(
        run_id="a" * 32, source_id=source.source_id, projects=[project], source_sha="b" * 40,
        end_position=1, candidate_count=1, source_total_count=3, duplicate_count=2, rejected_count=0, now=NOW,
    )
    store.finalize_vacuum_batch(run_id="a" * 32, commit_sha="c" * 40, now=NOW)
    store.finalize_vacuum_batch(run_id="a" * 32, commit_sha="c" * 40, now=NOW)
    assert store.vacuum_imported_repository_ids() == {12345}
    assert store.list_projects()[0]["verification_status"] == "Discovered"
    assert store.list_projects()[0]["provenance"]["source_file"] == "README.md"
    state = store.vacuum_source_state(source.source_id)
    assert state["position"] == 1 and state["imported_count"] == 1 and state["duplicate_count"] == 2
    store.complete_vacuum_deployment("a" * 32, now=NOW)
    assert store.vacuum_batch("a" * 32)["state"] == "published"
    assert store.vacuum_runs()[0]["state"] == "COMPLETED"


def test_orphaned_vacuum_run_without_batch_is_released_from_recovery_lock(tmp_path):
    store = CatalogStore(tmp_path / "catalog.sqlite3")
    store.create_vacuum_run("orphaned", now=NOW)
    store.complete_vacuum_run("orphaned", state="RECOVERY", now=NOW)
    assert store.vacuum_batch("orphaned") is None
    assert store.recover_orphaned_vacuum_runs(now=NOW + timedelta(minutes=1)) == 1
    assert store.vacuum_runs()[0]["state"] == "ERROR"
    assert store.recover_orphaned_vacuum_runs(now=NOW + timedelta(minutes=2)) == 0


def test_owner_verified_exclusion_prevents_discovered_reimport(tmp_path):
    store = CatalogStore(tmp_path / "vacuum.sqlite3")
    store.exclude_vacuum_repository(
        123, reason_code="owner_removal_confirmed", verified_request_sha256="a" * 64, now=NOW,
    )
    assert store.vacuum_is_excluded(123)
    with pytest.raises(ValueError):
        store.exclude_vacuum_repository(124, reason_code="bad reason", verified_request_sha256="b" * 64, now=NOW)

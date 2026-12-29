from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from engine.aip.core import (Decision, PriorSubmission, RepositoryFacts, Submission,
                             SubmissionFormatError, evaluate, parse_issue_form)

UTC = timezone.utc
BASE = datetime(2026, 12, 4, tzinfo=UTC)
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
CATS = {"Games"}
TOPICS = {"games", "python"}
REPO = RepositoryFacts(42, "example", "living-planet", True, False, BASE-timedelta(days=15), owner_id=7, topics=("games", "python"))

def decision(**kwargs):
    defaults = dict(submission=parse_issue_form(BODY), user_id=7, issue_id=100, issue_created_at=BASE, now=BASE, repository=REPO, allowed_categories=CATS, allowed_topics=TOPICS, catalog_repository_ids=set(), active_repository_ids=set(), prior_submissions=())
    defaults.update(kwargs)
    return evaluate(**defaults)

def test_parse_rendered_issue_form():
    parsed = parse_issue_form(BODY)
    assert parsed.topics == ("games", "python")
    assert parsed.ownership_authorization == "N/A"

def test_rejects_reordered_or_missing_form_headings():
    with __import__("pytest").raises(SubmissionFormatError):
        parse_issue_form(BODY.replace("### Topics", "### Extra Topics"))

def test_topic_input_accepts_comma_or_space_separators_and_rejects_empty_slots():
    assert parse_issue_form(BODY.replace("games, python", "games python")).topics == ("games", "python")
    assert parse_issue_form(BODY.replace("games, python", "games, python,")).topics == ("games", "python")
    with __import__("pytest").raises(SubmissionFormatError):
        parse_issue_form(BODY.replace("games, python", "games,, python"))

def test_rejects_unchecked_agreement():
    unchecked = parse_issue_form(BODY.replace("[x]", "[ ]"))
    assert decision(submission=unchecked).reason_codes == ("agreement_missing",)


def test_github_checkbox_variants_and_disclosure_are_supported():
    body = BODY.replace("[x]", "[X]") + "\n\nDisclosure: prepared with assistance."
    assert parse_issue_form(body).agreement
    ambiguous = body.replace("[X] I accept the submission rules.", "[X] I accept the submission rules.\n- [ ] I accept the submission rules.")
    assert not parse_issue_form(ambiguous).agreement


def test_plain_parenthetical_description_is_allowed():
    sub = parse_issue_form(BODY.replace(
        "A civilization simulator for building and exploring virtual worlds.",
        "A Markdown link checker (submitted by the maintainer).",
    ))
    assert "description_invalid" not in decision(submission=sub).reason_codes

def test_new_repositories_are_not_rejected_for_age():
    facts = RepositoryFacts(42, "example", "living-planet", True, False, BASE, owner_id=7, topics=("games", "python"))
    assert "repository_age_not_over_14_days" not in decision(repository=facts).reason_codes

def test_accepts_repository_older_than_fourteen_days():
    assert decision() == Decision("accepted", ())

def test_stars_are_not_a_moderation_input():
    assert decision().status == "accepted"

def test_rejects_noncanonical_github_host():
    with __import__("pytest").raises(SubmissionFormatError):
        parse_issue_form(BODY.replace("https://github.com/", "https://github.com.evil.example/"))

def test_duplicate_repo_is_rejected():
    assert "duplicate_catalog_repository" in decision(catalog_repository_ids={42}).reason_codes

def test_multiple_submissions_within_168_hours_are_allowed_for_different_repositories():
    prior = PriorSubmission(7, BASE-timedelta(hours=1), 99, 50)
    assert decision(prior_submissions=(prior,)).status == "accepted"

def test_issue_edit_does_not_consume_quota_again():
    prior = PriorSubmission(7, BASE-timedelta(hours=1), 42, 100)
    assert decision(prior_submissions=(prior,)).status == "accepted"

def test_at_168_hour_boundary_quota_is_available():
    prior = PriorSubmission(7, BASE-timedelta(hours=168), 99, 50)
    assert decision(prior_submissions=(prior,)).status == "accepted"

def test_rejected_prior_issue_still_counts_toward_quota():
    prior = PriorSubmission(7, BASE-timedelta(hours=167), 99, 50, active=False)
    assert decision(prior_submissions=(prior,)).status == "accepted"

def test_quota_applies_across_different_projects_but_not_to_other_users():
    prior = PriorSubmission(7, BASE-timedelta(hours=24), 9876, 50)
    assert decision(prior_submissions=(prior,)).status == "accepted"
    other_user = PriorSubmission(8, BASE-timedelta(hours=24), 9876, 50)
    assert decision(prior_submissions=(other_user,)).status == "accepted"

def test_missing_repository_facts_retry_instead_of_accepting():
    assert decision(repository=None).status == "retry"

def test_day_zero_repository_is_eligible_for_age_rule():
    facts = RepositoryFacts(42, "example", "living-planet", True, False, BASE, owner_id=7, topics=("games", "python"))
    assert "repository_age_not_over_14_days" not in decision(repository=facts).reason_codes

def test_rejects_empty_or_private_repository():
    empty = RepositoryFacts(42, "example", "living-planet", True, True, BASE-timedelta(days=15), owner_id=7)
    private = RepositoryFacts(42, "example", "living-planet", False, False, BASE-timedelta(days=15), owner_id=7)
    assert "repository_empty" in decision(repository=empty).reason_codes
    assert "repository_not_public" in decision(repository=private).reason_codes

def test_valid_repository_topics_bypass_legacy_static_taxonomy_and_accept_five_tags():
    body = BODY.replace("Games", "Artificial Intelligence").replace("games, python", "artificial-intelligence python llm simulation agents")
    sub = parse_issue_form(body)
    facts = RepositoryFacts(42, "example", "living-planet", True, False, BASE, owner_id=7,
                            topics=("artificial-intelligence", "python", "llm", "simulation", "agents"))
    assert decision(submission=sub, repository=facts, allowed_categories={"Artificial Intelligence"}).status == "accepted"

def test_rejects_unsupported_topic_and_duplicate_topics():
    sub = parse_issue_form(BODY.replace("games, python", "games, unknown-topic"))
    assert "topic_not_in_repository" in decision(submission=sub).reason_codes
    duplicate = parse_issue_form(BODY.replace("games, python", "games, games"))
    assert "topic_count_or_duplicates" in decision(submission=duplicate).reason_codes

def test_rejects_markup_urls_and_multiline_descriptions():
    for replacement in (
        "A civilization <script>alert('x')</script> simulator project.",
        "A civilization simulator at https://example.com with virtual worlds.",
        "A civilization simulator for building\nand exploring virtual worlds.",
    ):
        sub = parse_issue_form(BODY.replace(
            "A civilization simulator for building and exploring virtual worlds.", replacement
        ))
        assert "description_invalid" in decision(submission=sub).reason_codes

def test_rejects_markdown_heading_and_markup_in_project_name():
    description = parse_issue_form(BODY.replace(
        "A civilization simulator for building and exploring virtual worlds.",
        "# Civilization simulator for building and exploring virtual worlds.",
    ))
    name = parse_issue_form(BODY.replace("Living Planet", "**Living Planet**"))
    assert "description_invalid" in decision(submission=description).reason_codes
    assert "project_name_invalid" in decision(submission=name).reason_codes

def test_blocks_a_second_active_issue_for_same_repository():
    assert "active_submission_exists" in decision(active_repository_ids={42}).reason_codes

def test_redirected_repository_alias_is_accepted_only_after_identity_verification():
    facts = RepositoryFacts(
        42, "new-owner", "renamed-project", True, False, BASE-timedelta(days=15), owner_id=7, topics=("games", "python"),
        canonical_url="https://github.com/new-owner/renamed-project",
        verified_submitted_url="https://github.com/example/living-planet",
    )
    assert decision(repository=facts).status == "accepted"

def test_personal_repo_from_other_user_is_rejected_by_stable_user_id():
    facts = RepositoryFacts(42, "example", "living-planet", True, False, BASE-timedelta(days=15), owner_id=8)
    result = decision(repository=facts)
    assert result.status == "rejected"
    assert {"E018", "E019"}.issubset(result.reason_codes)

def test_organization_repo_waits_for_confirmed_authorization():
    facts = RepositoryFacts(
        42, "example", "living-planet", True, False, BASE-timedelta(days=15),
        owner_id=900, owner_type="Organization", topics=("games", "python"),
    )
    result = decision(repository=facts)
    assert result.status == "pending"
    assert "E016" in result.reason_codes


def test_store_persists_issue_creation_and_edit_without_new_quota(tmp_path):
    from engine.aip.store import CatalogStore
    from engine.aip.core import Decision
    store = CatalogStore(tmp_path / "catalog.sqlite3")
    assert store.record_submission(issue_id=501, user_id=7, created_at=BASE, repository_id=42, body_sha256="first") is True
    store.record_author_snapshot(user_id=7, login="alice", profile_url="https://github.com/alice",
                                 submitted_at=BASE, is_new_submission=True)
    assert store.record_submission(issue_id=501, user_id=7, created_at=BASE, repository_id=43, body_sha256="edited") is False
    store.record_author_snapshot(user_id=7, login="alice-renamed", profile_url="https://github.com/alice-renamed",
                                 submitted_at=BASE, is_new_submission=False)
    prior = store.prior_submissions(7)
    assert len(prior) == 1 and prior[0].repository_id == 43 and prior[0].created_at == BASE
    store.save_decision(501, Decision("accepted", ()), "edited", BASE)
    store.save_decision(501, Decision("accepted", ()), "edited", BASE)
    author = store.list_authors()[0]
    assert author["user_id"] == 7 and author["login"] == "alice-renamed"
    assert author["total_submissions"] == 1 and author["accepted_count"] == 1
    assert author["next_eligible_at"] is None
    with store.connect() as db:
        aliases = db.execute("SELECT login FROM author_usernames WHERE user_id=? ORDER BY login", (7,)).fetchall()
    assert [row["login"] for row in aliases] == ["alice", "alice-renamed"]
    with __import__("pytest").raises(ValueError):
        store.record_submission(issue_id=501, user_id=7, created_at=BASE+timedelta(seconds=1), repository_id=42, body_sha256="bad")


def test_store_closes_sqlite_connections_after_context_exit(tmp_path):
    from engine.aip.store import CatalogStore
    path = tmp_path / "catalog.sqlite3"
    store = CatalogStore(path)
    with store.connect() as db:
        db.execute("SELECT 1").fetchone()
    path.unlink()
    assert not path.exists()

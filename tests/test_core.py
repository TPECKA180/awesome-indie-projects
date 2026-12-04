from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "engine"))
from aip.core import (Decision, PriorSubmission, RepositoryFacts, Submission,
                      SubmissionFormatError, evaluate, parse_issue_form)

UTC = timezone.utc
BASE = datetime(2026, 12, 4, tzinfo=UTC)
BODY = """### Project Name
Living Planet

### GitHub Repository URL
https://github.com/example/living-planet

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
REPO = RepositoryFacts(42, "example", "living-planet", True, False, BASE-timedelta(days=15))

def decision(**kwargs):
    defaults = dict(submission=parse_issue_form(BODY), user_id=7, issue_id=100, issue_created_at=BASE, now=BASE, repository=REPO, allowed_categories=CATS, allowed_topics=TOPICS, catalog_repository_ids=set(), active_repository_ids=set(), prior_submissions=())
    defaults.update(kwargs)
    return evaluate(**defaults)

def test_parse_rendered_issue_form():
    assert parse_issue_form(BODY).topics == ("games", "python")

def test_rejects_reordered_or_missing_form_headings():
    with __import__("pytest").raises(SubmissionFormatError):
        parse_issue_form(BODY.replace("### Topics", "### Extra Topics"))

def test_age_must_be_strictly_more_than_fourteen_days():
    facts = RepositoryFacts(42, "example", "living-planet", True, False, BASE-timedelta(days=14))
    assert "repository_age_not_over_14_days" in decision(repository=facts).reason_codes

def test_accepts_repository_older_than_fourteen_days():
    assert decision() == Decision("accepted", ())

def test_stars_are_not_a_moderation_input():
    assert decision().status == "accepted"

def test_rejects_noncanonical_github_host():
    with __import__("pytest").raises(SubmissionFormatError):
        parse_issue_form(BODY.replace("https://github.com/", "https://github.com.evil.example/"))

def test_duplicate_repo_is_rejected():
    assert "duplicate_catalog_repository" in decision(catalog_repository_ids={42}).reason_codes

def test_new_issue_from_user_within_168_hours_is_rejected():
    prior = PriorSubmission(7, BASE-timedelta(hours=167), 99, 50)
    assert "user_submission_cooldown_168h" in decision(prior_submissions=(prior,)).reason_codes

def test_issue_edit_does_not_consume_quota_again():
    prior = PriorSubmission(7, BASE-timedelta(hours=1), 42, 100)
    assert "user_submission_cooldown_168h" not in decision(prior_submissions=(prior,)).reason_codes

def test_at_168_hour_boundary_quota_is_available():
    prior = PriorSubmission(7, BASE-timedelta(hours=168), 99, 50)
    assert "user_submission_cooldown_168h" not in decision(prior_submissions=(prior,)).reason_codes

def test_missing_repository_facts_retry_instead_of_accepting():
    assert decision(repository=None).status == "retry"


def test_store_persists_issue_creation_and_edit_without_new_quota(tmp_path):
    from aip.store import CatalogStore
    store = CatalogStore(tmp_path / "catalog.sqlite3")
    assert store.record_submission(issue_id=501, user_id=7, created_at=BASE, repository_id=42, body_sha256="first") is True
    assert store.record_submission(issue_id=501, user_id=7, created_at=BASE, repository_id=43, body_sha256="edited") is False
    prior = store.prior_submissions(7)
    assert len(prior) == 1 and prior[0].repository_id == 43 and prior[0].created_at == BASE
    with __import__("pytest").raises(ValueError):
        store.record_submission(issue_id=501, user_id=7, created_at=BASE+timedelta(seconds=1), repository_id=42, body_sha256="bad")

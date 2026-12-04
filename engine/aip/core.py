"""Deterministic parsing and submission checks; no network or GUI dependencies."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from typing import Iterable
from urllib.parse import urlparse

RULESET_VERSION = "1.0.0"
MAX_AGE = timedelta(days=14)
SUBMISSION_WINDOW = timedelta(hours=168)
HEADINGS = ("Project Name", "GitHub Repository URL", "Short Description", "Main Category", "Topics", "Agreement")

@dataclass(frozen=True)
class Submission:
    project_name: str
    repository_url: str
    description: str
    category: str
    topics: tuple[str, ...]
    agreement: bool

@dataclass(frozen=True)
class RepositoryFacts:
    repository_id: int
    owner: str
    name: str
    is_public: bool
    is_empty: bool
    created_at: datetime
    topics: tuple[str, ...] = ()

@dataclass(frozen=True)
class PriorSubmission:
    user_id: int
    created_at: datetime
    repository_id: int | None
    issue_id: int
    active: bool = True

@dataclass(frozen=True)
class Decision:
    status: str  # accepted, rejected, retry
    reason_codes: tuple[str, ...]
    ruleset_version: str = RULESET_VERSION

class SubmissionFormatError(ValueError):
    pass

_HEADING_RE = re.compile(r"^### (.+?)\s*$", re.MULTILINE)
_URL_RE = re.compile(r"^https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+?)/?$", re.IGNORECASE)

def parse_issue_form(body: str) -> Submission:
    """Parse the rendered GitHub Issue Form body, requiring each exact field once."""
    if not isinstance(body, str) or len(body) > 20_000:
        raise SubmissionFormatError("issue_body_invalid_or_too_large")
    matches = list(_HEADING_RE.finditer(body))
    found = [m.group(1).strip() for m in matches]
    if tuple(found) != HEADINGS:
        raise SubmissionFormatError("issue_form_headings_missing_extra_or_reordered")
    values: dict[str, str] = {}
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        values[match.group(1).strip()] = body[match.end():end].strip()
    if any(not values[h] for h in HEADINGS):
        raise SubmissionFormatError("required_field_empty")
    urlmatch = _URL_RE.fullmatch(values["GitHub Repository URL"].strip())
    if not urlmatch:
        raise SubmissionFormatError("repository_url_must_be_canonical_github_url")
    topics = tuple(x.strip().lower() for x in values["Topics"].split(",") if x.strip())
    agreement = bool(re.search(r"(?m)^- \[x\] I accept the submission rules\.$", values["Agreement"], re.IGNORECASE))
    return Submission(values["Project Name"], values["GitHub Repository URL"].strip(), values["Short Description"], values["Main Category"], topics, agreement)

def _valid_description(value: str) -> bool:
    if not 20 <= len(value) <= 200 or "\n" in value or "\r" in value:
        return False
    if re.search(r"<[^>]*>|https?://|www\.", value, re.IGNORECASE):
        return False
    if re.search(r"[`*_~\[\]()]", value):
        return False
    letters = [c for c in value if c.isalpha()]
    return bool(letters) and sum(c.isascii() for c in letters) / len(letters) >= 0.9

def evaluate(submission: Submission, *, user_id: int, issue_id: int, issue_created_at: datetime, now: datetime,
             repository: RepositoryFacts | None, allowed_categories: Iterable[str],
             allowed_topics: Iterable[str], catalog_repository_ids: set[int],
             active_repository_ids: set[int], prior_submissions: Iterable[PriorSubmission]) -> Decision:
    """Return a stable decision. `retry` is reserved for missing/unverified API facts."""
    reasons: list[str] = []
    if repository is None:
        return Decision("retry", ("repository_facts_unavailable",))
    if not 2 <= len(submission.project_name.strip()) <= 80:
        reasons.append("project_name_length")
    if not _valid_description(submission.description):
        reasons.append("description_invalid")
    categories = set(allowed_categories)
    topics_set = set(allowed_topics)
    if submission.category not in categories:
        reasons.append("category_not_allowed")
    if not 1 <= len(submission.topics) <= 5 or len(set(submission.topics)) != len(submission.topics):
        reasons.append("topic_count_or_duplicates")
    elif any(topic not in topics_set for topic in submission.topics):
        reasons.append("topic_not_allowed")
    if not submission.agreement:
        reasons.append("agreement_missing")
    parsed = _URL_RE.fullmatch(submission.repository_url.strip())
    if not parsed or (parsed.group(1).casefold(), parsed.group(2).removesuffix(".git").casefold()) != (repository.owner.casefold(), repository.name.removesuffix(".git").casefold()):
        reasons.append("repository_url_mismatch")
    if not repository.is_public:
        reasons.append("repository_not_public")
    if repository.is_empty:
        reasons.append("repository_empty")
    if issue_created_at.tzinfo is None or now.tzinfo is None or repository.created_at.tzinfo is None:
        reasons.append("timestamp_missing_timezone")
    else:
        created = repository.created_at.astimezone(timezone.utc)
        current = now.astimezone(timezone.utc)
        if current - created <= MAX_AGE:
            reasons.append("repository_age_not_over_14_days")
        if created > current:
            reasons.append("repository_created_in_future")
    if repository.repository_id in catalog_repository_ids:
        reasons.append("duplicate_catalog_repository")
    if repository.repository_id in active_repository_ids:
        reasons.append("active_submission_exists")
    cutoff = issue_created_at - SUBMISSION_WINDOW
    if any(p.user_id == user_id and p.issue_id != issue_id and cutoff < p.created_at <= issue_created_at for p in prior_submissions):
        reasons.append("user_submission_cooldown_168h")
    return Decision("rejected" if reasons else "accepted", tuple(sorted(set(reasons))))

"""Deterministic parsing and submission checks; no network or GUI dependencies."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Iterable
from urllib.parse import urlparse

RULESET_VERSION = "1.1.9"
HEADINGS = (
    "Project Name", "GitHub Repository URL", "Ownership Authorization",
    "Short Description", "Main Category", "Topics", "Agreement",
)

@dataclass(frozen=True)
class Submission:
    project_name: str
    repository_url: str
    ownership_authorization: str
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
    owner_id: int | None = None
    owner_type: str = "User"
    topics: tuple[str, ...] = ()
    canonical_url: str | None = None
    verified_submitted_url: str | None = None
    description: str | None = None
    language: str | None = None
    languages: tuple[str, ...] = ()
    license_spdx: str | None = None
    license_name: str | None = None
    stargazers_count: int | None = None
    language_bytes: dict[str, int] | None = None
    archived: bool | None = None
    pushed_at: datetime | None = None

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
    details: tuple[str, ...] = ()

class SubmissionFormatError(ValueError):
    pass

_HEADING_RE = re.compile(r"^### (.+?)\s*$", re.MULTILINE)
_URL_RE = re.compile(r"^https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+?)/?$", re.IGNORECASE)
_TOPIC_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,48}[a-z0-9])?$", re.IGNORECASE)

_SUBMISSION_PREFIX = re.compile(r"^\s*(?:#{1,6}\s+)?\[submission\]\\?:", re.IGNORECASE)


def has_submission_marker(issue: dict) -> bool:
    """Recognize the submission label or an explicit marker at the start of an issue."""
    labels = issue.get("labels") or []
    if any(isinstance(label, dict) and str(label.get("name", "")).casefold() == "submission"
           for label in labels):
        return True
    for field in ("title", "body"):
        value = issue.get(field)
        if isinstance(value, str) and _SUBMISSION_PREFIX.match(value.lstrip("\ufeff")):
            return True
    return False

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
    raw_topics = values["Topics"].strip()
    if re.search(r",\s*,", raw_topics):
        raise SubmissionFormatError("topic_list_contains_empty_value")
    topic_values = re.split(r"[,\s]+", raw_topics.strip(" ,\t\r\n"))
    topics = tuple(x.strip().lower() for x in topic_values if x.strip())
    if not topics:
        raise SubmissionFormatError("topic_list_contains_empty_value")
    # GitHub accepts both [x] and [X]. Authors may append a disclosure after
    # the checkbox. Require exactly one matching checkbox to avoid ambiguity.
    checks = re.findall(r"(?m)^[ \t]*- \[([xX ])\] I accept the submission rules\.[ \t]*\r?$", values["Agreement"])
    agreement = len(checks) == 1 and checks[0].lower() == "x"
    return Submission(
        values["Project Name"], values["GitHub Repository URL"].strip(),
        values["Ownership Authorization"], values["Short Description"],
        values["Main Category"], topics, agreement,
    )

def _valid_description(value: str) -> bool:
    if not 20 <= len(value) <= 200 or "\n" in value or "\r" in value:
        return False
    if re.search(r"<[^>]*>|https?://|www\.", value, re.IGNORECASE):
        return False
    if chr(96) in value or re.search(r"[*_~\[\]]", value) or re.search(r"(?m)^\s{0,3}#{1,6}\s|^\s{0,3}>", value):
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
    owner_type = repository.owner_type.casefold()
    if owner_type != "user" or repository.owner_id is None:
        if owner_type != "organization" or repository.owner_id is None:
            return Decision("retry", ("E015",), details=("repository_owner_identity_unavailable",))
    organization_pending = owner_type == "organization"
    if not organization_pending and repository.owner_id != user_id:
        reasons.extend(("E018", "E019"))
    name = submission.project_name.strip()
    if (
        not 2 <= len(name) <= 80
        or "\n" in name or "\r" in name
        or chr(96) in name
        or re.search(r"<[^>]*>|https?://|www\.|[*_~\[\]()]", name, re.IGNORECASE)
    ):
        reasons.append("project_name_invalid")
    if not _valid_description(submission.description):
        reasons.append("description_invalid")
    categories = set(allowed_categories)
    # GitHub's verified repository topics are the authority. The old static
    # AIP taxonomy remains in the signature for compatibility with callers,
    # but must not block a valid GitHub topic such as "artificial-intelligence".
    repository_topics = {str(topic).casefold() for topic in repository.topics}
    if submission.category not in categories:
        reasons.append("category_not_allowed")
    if not 1 <= len(submission.topics) <= 5 or len(set(submission.topics)) != len(submission.topics):
        reasons.append("topic_count_or_duplicates")
    elif any(not _TOPIC_RE.fullmatch(topic) or topic not in repository_topics for topic in submission.topics):
        reasons.append("topic_not_in_repository")
    if not submission.agreement:
        reasons.append("agreement_missing")
    parsed = _URL_RE.fullmatch(submission.repository_url.strip())
    verified_alias = (
        repository.verified_submitted_url is not None
        and submission.repository_url.rstrip("/").casefold()
        == repository.verified_submitted_url.rstrip("/").casefold()
    )
    canonical = repository.canonical_url or f"https://github.com/{repository.owner}/{repository.name}"
    canonical_match = (
        parsed is not None
        and submission.repository_url.rstrip("/").casefold() == canonical.rstrip("/").casefold()
    )
    if not parsed or not (verified_alias or canonical_match):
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
        if created > current:
            reasons.append("repository_created_in_future")
    if repository.repository_id in catalog_repository_ids:
        reasons.append("duplicate_catalog_repository")
    if repository.repository_id in active_repository_ids:
        reasons.append("active_submission_exists")
    details: list[str] = []
    if reasons:
        status = "rejected"
    elif organization_pending:
        status = "pending"
        reasons.append("E016")
        details.append("organization_authorization_required")
    else:
        status = "accepted"
    return Decision(status, tuple(sorted(set(reasons))), details=tuple(details))

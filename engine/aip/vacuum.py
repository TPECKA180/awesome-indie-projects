"""Fail-closed discovery pipeline for the AIP Autonomous Vacuum Engine.

This module contains deterministic, network-free rules. Transport, persistence,
and publication are injected by the application layer so the rules are testable
without contacting GitHub or writing to the public catalog.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit

VACUUM_VERSION = "1.1.7"
MAX_SOURCE_FILE_BYTES = 1_000_000
MAX_T2_CANDIDATES = 10


class TrustTier(StrEnum):
    T0 = "T0"
    T1 = "T1"
    T2 = "T2"
    T3 = "T3"
    TX = "TX"


class VacuumState(StrEnum):
    STOPPED = "STOPPED"
    STARTING = "STARTING"
    CHECKING_SUBMISSIONS = "CHECKING_SUBMISSIONS"
    PROCESSING_SUBMISSIONS = "PROCESSING_SUBMISSIONS"
    IDLE_COUNTDOWN = "IDLE_COUNTDOWN"
    SELECTING_SOURCE = "SELECTING_SOURCE"
    CHECKING_SOURCE_LEGAL_STATUS = "CHECKING_SOURCE_LEGAL_STATUS"
    CHECKING_SOURCE_REVISION = "CHECKING_SOURCE_REVISION"
    SCANNING_SOURCE = "SCANNING_SOURCE"
    RESOLVING_REPOSITORIES = "RESOLVING_REPOSITORIES"
    VALIDATING_PROJECTS = "VALIDATING_PROJECTS"
    CLASSIFYING_PROJECTS = "CLASSIFYING_PROJECTS"
    BUILDING_BATCH = "BUILDING_BATCH"
    COMMITTING_BATCH = "COMMITTING_BATCH"
    PUBLISHING_CATALOG = "PUBLISHING_CATALOG"
    WAITING_FOR_DEPLOYMENT = "WAITING_FOR_DEPLOYMENT"
    RATE_LIMIT_WAIT = "RATE_LIMIT_WAIT"
    PAUSED = "PAUSED"
    RECOVERY = "RECOVERY"
    ERROR = "ERROR"


class AdmissionError(ValueError):
    """The source is not safe to activate or continue processing."""


@dataclass(frozen=True)
class TrustedSource:
    source_id: str
    repository: str
    url: str
    repository_id: int | None
    proposed_tier: TrustTier
    tier: TrustTier
    legal_status: str
    reported_license: str | None
    license_spdx: str | None
    license_url: str | None
    verified_commit_sha: str | None
    license_sha256: str | None
    readme_sha256: str | None
    allowed_files: tuple[str, ...]
    allowed_sections: tuple[str, ...]
    allowed_fields: tuple[str, ...]
    restrictions: tuple[str, ...]
    attribution: str | None
    import_enabled: bool
    risk_notes: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> "TrustedSource":
        repository = str(raw.get("repository", ""))
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("Invalid source repository identifier")
        url = f"https://github.com/{repository}"
        if str(raw.get("url", url)).rstrip("/").casefold() != url.casefold():
            raise ValueError("Source URL must be the canonical GitHub repository URL")
        return cls(
            source_id=str(raw.get("source_id", repository.casefold().replace("/", "_"))),
            repository=repository,
            url=url,
            repository_id=int(raw["repository_id"]) if raw.get("repository_id") is not None else None,
            proposed_tier=TrustTier(str(raw["proposed_tier"])),
            tier=TrustTier(str(raw.get("tier", "T1"))),
            legal_status=str(raw.get("legal_status", "REVIEW_REQUIRED")),
            reported_license=str(raw["reported_license_from_prompt"])
            if raw.get("reported_license_from_prompt") else None,
            license_spdx=str(raw["license_spdx"]) if raw.get("license_spdx") else None,
            license_url=str(raw["license_url"]) if raw.get("license_url") else None,
            verified_commit_sha=str(raw["verified_commit_sha"]) if raw.get("verified_commit_sha") else None,
            license_sha256=str(raw["license_sha256"]) if raw.get("license_sha256") else None,
            readme_sha256=str(raw["readme_sha256"]) if raw.get("readme_sha256") else None,
            allowed_files=tuple(_safe_source_path(str(x)) for x in raw.get("allowed_files", [])),
            allowed_sections=tuple(str(x) for x in raw.get("allowed_sections", [])),
            allowed_fields=tuple(str(x) for x in raw.get("allowed_fields", [])),
            restrictions=tuple(str(x) for x in raw.get("restrictions", [])),
            attribution=str(raw["attribution"]) if raw.get("attribution") else None,
            import_enabled=raw.get("import_enabled") is True,
            risk_notes=tuple(str(x) for x in raw.get("risk_notes", [])),
        )


def load_trusted_sources(path: str) -> list[TrustedSource]:
    """Load a versioned registry and reject duplicate or malformed entries."""
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("Unsupported trusted-source registry schema")
    raw_sources = payload.get("sources")
    if not isinstance(raw_sources, list):
        raise ValueError("Trusted-source registry must contain a sources list")
    sources = [TrustedSource.from_mapping(row) for row in raw_sources]
    ids = [row.source_id.casefold() for row in sources]
    repos = [row.repository.casefold() for row in sources]
    if len(set(ids)) != len(ids) or len(set(repos)) != len(repos):
        raise ValueError("Trusted-source identifiers and repositories must be unique")
    return sources


def _safe_source_path(value: str) -> str:
    path = PurePosixPath(value)
    if (
        not value or path.is_absolute() or "\\" in value
        or any(part in {"", ".", ".."} for part in value.split("/"))
    ):
        raise ValueError("Unsafe source file path")
    return path.as_posix()


class LegalAdmissionGate:
    """Require a configured discovery source, exact current evidence, and operator approval."""

    REQUIRED_FIELDS = {"repository_id", "verified_commit_sha", "license_sha256", "allowed_files"}

    @classmethod
    def check(
        cls, source: TrustedSource, *, current_repository_id: int,
        current_license_sha256: str | None, current_readme_sha256: str | None,
        operator_approved_at: str | None = None,
    ) -> tuple[bool, str]:
        if source.tier not in {TrustTier.T2, TrustTier.T3}:
            return False, "source_tier_not_admitted"
        if source.tier != source.proposed_tier:
            return False, "trust_tier_requires_explicit_review"
        if source.legal_status not in {"APPROVED", "OPERATOR_APPROVED_DISCOVERY"}:
            return False, "source_not_operator_approved_for_discovery"
        if not source.import_enabled:
            return False, "source_import_disabled"
        if not operator_approved_at:
            return False, "operator_activation_not_confirmed"
        if not source.license_spdx or not source.license_url or not source.attribution:
            return False, "license_evidence_incomplete"
        if not source.verified_commit_sha or not source.license_sha256 or not source.allowed_files:
            return False, "verified_scope_incomplete"
        if int(current_repository_id) <= 0:
            return False, "repository_identity_unavailable"
        # A non-null Repository ID and exact primary-document hashes must have been
        # recorded in a completed source-admission report before activation.
        evidence = getattr(source, "repository_id", None)
        if evidence is None or int(evidence) != int(current_repository_id):
            return False, "repository_identity_not_verified"
        if current_license_sha256 != source.license_sha256:
            return False, "license_changed_or_unavailable"
        if source.readme_sha256 and current_readme_sha256 != source.readme_sha256:
            return False, "source_terms_changed_or_unavailable"
        return True, "admitted"


_GITHUB_LINK_RE = re.compile(r"https?://(?:www\.)?github\.com/[^\s<>\])\"']+", re.IGNORECASE)
_MARKDOWN_LINK_RE = re.compile(r"\[[^\]]{0,500}\]\(\s*<?([^\s)>]+)", re.IGNORECASE)


def normalize_github_repository_url(value: str) -> str | None:
    """Normalize repository, README, blob, tree, and release links safely."""
    try:
        parsed = urlsplit(value.strip().strip("<>").rstrip(".,;:!?\"'`"))
        if parsed.scheme.casefold() != "https" or parsed.hostname is None:
            return None
        host = parsed.hostname.casefold()
        if host not in {"github.com", "www.github.com"} or parsed.username or parsed.password:
            return None
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) < 2:
            return None
        owner, repository = parts[0], parts[1]
        repository = repository.removesuffix(".git")
        if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", owner):
            return None
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", repository) or repository in {".", ".."}:
            return None
        if owner.casefold() in {"features", "topics", "collections", "sponsors", "marketplace"}:
            return None
        return f"https://github.com/{owner}/{repository}"
    except (ValueError, UnicodeError):
        return None


def _urls_from_text(text: str) -> Iterable[str]:
    for match in _MARKDOWN_LINK_RE.finditer(text):
        yield match.group(1).strip().rstrip(")")
    yield from _GITHUB_LINK_RE.findall(text)


def extract_repository_links(
    content: str | bytes, *, source_file: str, allowed_files: Iterable[str],
    allowed_sections: Iterable[str] = (),
) -> list[str]:
    """Extract unique GitHub repository URLs only from an explicitly allowed file."""
    filename = _safe_source_path(source_file)
    if filename not in {_safe_source_path(path) for path in allowed_files}:
        raise AdmissionError("Source file is outside the configured allowlist")
    raw = content.encode("utf-8") if isinstance(content, str) else bytes(content)
    if len(raw) > MAX_SOURCE_FILE_BYTES:
        raise ValueError("Source file exceeds the one megabyte safety limit")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Source file is not valid UTF-8") from exc
    suffix = PurePosixPath(filename).suffix.casefold()
    values: list[str] = []
    if suffix in {".md", ".markdown", ".txt"}:
        allowed = {section.casefold() for section in allowed_sections}
        current_heading: str | None = None
        collecting = not allowed
        for line in text.splitlines():
            heading = re.match(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
            if heading:
                current_heading = heading.group(1).strip().casefold()
                collecting = not allowed or current_heading in allowed
            elif line.startswith("    ") or line.lstrip().startswith("```"):
                continue
            if collecting:
                values.extend(_urls_from_text(line))
    elif suffix == ".json":
        parsed = json.loads(text)
        def walk(item: Any):
            if isinstance(item, str):
                yield from _urls_from_text(item)
            elif isinstance(item, dict):
                for key, value in item.items():
                    yield from _urls_from_text(str(key))
                    yield from walk(value)
            elif isinstance(item, list):
                for value in item:
                    yield from walk(value)
        values.extend(walk(parsed))
    elif suffix == ".csv":
        for row in csv.reader(io.StringIO(text)):
            for value in row:
                values.extend(_urls_from_text(value))
    elif suffix in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as exc:
            raise RuntimeError("YAML parsing requires the pinned PyYAML dependency") from exc
        parsed = yaml.safe_load(text)
        def walk_yaml(item: Any):
            if isinstance(item, str):
                yield from _urls_from_text(item)
            elif isinstance(item, dict):
                for key, value in item.items():
                    yield from _urls_from_text(str(key))
                    yield from walk_yaml(value)
            elif isinstance(item, list):
                for value in item:
                    yield from walk_yaml(value)
        values.extend(walk_yaml(parsed))
    else:
        raise ValueError("Unsupported source file format")

    results: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = normalize_github_repository_url(value)
        key = normalized.casefold() if normalized else ""
        if normalized and key not in seen:
            seen.add(key)
            results.append(normalized)
    return results


_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Artificial Intelligence", ("machine-learning", "deep-learning", "llm", "ai", "tensorflow", "pytorch", "generative-ai")),
    ("Games", ("game", "gaming", "godot", "unity", "unreal", "gamedev")),
    ("Security and Privacy", ("security", "privacy", "cryptography", "encryption", "ctf", "vulnerability")),
    ("Data and Databases", ("database", "postgres", "mysql", "sqlite", "data", "sql", "analytics")),
    ("Hardware and Embedded", ("embedded", "hardware", "arduino", "raspberry-pi", "firmware", "iot")),
    ("Mobile Applications", ("android", "ios", "mobile", "flutter", "react-native")),
    ("Desktop Applications", ("desktop", "electron", "macos", "windows-app", "linux-desktop")),
    ("Web Applications", ("web", "website", "webapp", "frontend", "backend", "web-application")),
    ("Developer Tools", ("developer-tools", "devtools", "cli", "shell", "editor", "vscode", "neovim", "git")),
    ("Libraries and Frameworks", ("library", "libraries", "framework", "sdk", "api", "package")),
    ("Productivity", ("productivity", "notes", "task-management", "workflow", "calendar")),
    ("Education", ("education", "learning", "teaching", "tutorial")),
    ("Science", ("science", "scientific", "research", "simulation")),
    ("Design", ("design", "ui", "ux", "graphics", "vector")),
    ("Multimedia", ("audio", "video", "image", "media", "music")),
    ("Communication", ("chat", "messaging", "communication", "email", "social")),
    ("Operating Systems", ("operating-system", "kernel", "distribution", "os")),
    ("Business and Finance", ("business", "finance", "accounting", "invoice")),
    ("Lifestyle", ("lifestyle", "health", "fitness", "food", "travel")),
)

_STOP_TOKENS = {"software", "project", "projects", "open", "source", "the", "and", "for", "with"}
_SOFTWARE_SIGNALS = {
    "app", "application", "software", "tool", "tools", "library", "framework", "cli", "api",
    "game", "server", "client", "database", "editor", "plugin", "extension", "compiler", "runtime",
    "desktop", "mobile", "web", "automation", "developer", "security", "programming", "sdk",
}
_NON_SOFTWARE_SIGNALS = {"awesome", "article", "articles", "book", "books", "course", "courses", "jobs", "tutorials", "resources"}


@dataclass(frozen=True)
class Classification:
    eligible: bool
    category: str | None
    tags: tuple[str, ...]
    confidence: int
    reason: str


def classify_repository(
    *, name: str, description: str | None, topics: Iterable[str], language: str | None,
    categories: Iterable[str], allowed_topics: Iterable[str],
) -> Classification:
    """Classify using fixed lexicons; input descriptions are never copied to output."""
    category_values = set(categories)
    topic_values = set(allowed_topics)
    normalized_topics = {re.sub(r"[^a-z0-9]+", "-", str(x).casefold()).strip("-") for x in topics}
    normalized_topics = {topic for topic in normalized_topics if re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,48}[a-z0-9])?", topic)}
    name_tokens = set(re.findall(r"[a-z0-9]+", name.casefold()))
    description_tokens = set(re.findall(r"[a-z0-9]+", (description or "").casefold()))
    features = normalized_topics | name_tokens | description_tokens
    software = features & _SOFTWARE_SIGNALS
    nonsoftware = features & _NON_SOFTWARE_SIGNALS
    if nonsoftware and not software and not language:
        return Classification(False, None, (), 0, "non_software_resource")
    if not language and not software:
        return Classification(False, None, (), 0, "software_purpose_unverified")

    scored: list[tuple[int, int, str]] = []
    for order, (category, signals) in enumerate(_CATEGORY_RULES):
        score = sum(3 if signal in normalized_topics else 2 if signal in name_tokens else 1 for signal in signals if signal in features)
        if score:
            scored.append((score, -order, category))
    if scored:
        score, _, category = max(scored)
        confidence = min(95, 55 + score * 10)
    else:
        category, confidence = "Other Software", 55
    if category not in category_values or confidence < 55:
        return Classification(False, None, (), confidence, "classification_unresolved")

    tag_mapping = {
        "api": {"api", "backend"}, "cli": {"cli", "developer-tools"},
        "library": {"library", "open-source"}, "framework": {"library", "open-source"},
        "game": {"games", "game-development"}, "security": {"security", "privacy"},
        "database": {"database"}, "desktop": {"desktop", "cross-platform"},
        "mobile": {"mobile", "android", "ios"}, "web": {"web", "frontend"},
        "python": {"python"}, "rust": {"rust"}, "javascript": {"javascript"},
        "typescript": {"typescript"}, "android": {"android", "mobile"}, "ios": {"ios", "mobile"},
    }
    tags = set(sorted(normalized_topics)[:5])
    if not tags:
        fallback = {
            "Developer Tools": "developer-tools", "Artificial Intelligence": "open-source",
            "Games": "games", "Productivity": "productivity", "Education": "education",
            "Science": "open-source", "Design": "open-source", "Multimedia": "open-source",
            "Communication": "open-source", "Security and Privacy": "security",
            "Web Applications": "web", "Mobile Applications": "mobile",
            "Desktop Applications": "desktop", "Libraries and Frameworks": "library",
            "Operating Systems": "linux", "Data and Databases": "database",
            "Hardware and Embedded": "embedded", "Business and Finance": "open-source",
            "Lifestyle": "open-source", "Other Software": "open-source",
        }
        candidate = fallback.get(category)
        if candidate in topic_values:
            tags.add(candidate)
    return Classification(True, category, tuple(sorted(tags)), confidence, "classified")


def repository_is_eligible(*, is_public: bool, is_empty: bool, created_at: datetime, now: datetime,
                           classification: Classification, already_imported: bool, excluded: bool) -> tuple[bool, str]:
    if excluded:
        return False, "owner_removal_exclusion"
    if already_imported:
        return False, "already_imported"
    if not is_public:
        return False, "repository_not_public"
    if is_empty:
        return False, "repository_empty"
    if created_at.tzinfo is None or now.tzinfo is None:
        return False, "repository_timestamp_unverified"
    if not classification.eligible:
        return False, classification.reason
    return True, "eligible"


def build_discovered_project(
    *, repository_id: int, owner: str, name: str, category: str, tags: Iterable[str],
    source: TrustedSource, source_file: str, source_commit_sha: str, source_license: str,
    discovered_at: datetime, owner_id: int | None = None, owner_type: str = "User",
) -> dict[str, Any]:
    """Build AIP-owned, minimal metadata without carrying source prose or statistics."""
    if repository_id <= 0 or not re.fullmatch(r"[A-Za-z0-9-]{1,39}", owner) or not name:
        raise ValueError("Verified repository identity is required")
    canonical = f"https://github.com/{owner}/{name}"
    stamp = discovered_at.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return {
        "repository_id": int(repository_id), "name": name[:100], "url": canonical,
        "description": f"Public GitHub software project in {category}.",
        "category": category, "topics": sorted(set(tags)), "status": "active",
        "added_at": stamp, "source": "discovered", "author_user_id": None,
        "author_login": None, "author_profile_url": None,
        "owner_id": owner_id, "owner_type": owner_type,
        "verification_status": "Discovered",
        "provenance": {
            "source_repository": source.repository, "source_url": source.url,
            "source_file": _safe_source_path(source_file),
            "source_commit_sha": source_commit_sha,
            "source_license": source_license,
            "discovered_at": stamp,
            "classification_version": VACUUM_VERSION,
        },
    }


def source_file_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class VacuumStateMachine:
    """Small explicit state machine. Invalid transitions fail before side effects."""

    _ALLOWED = {
        VacuumState.STOPPED: {VacuumState.STARTING},
        VacuumState.STARTING: {VacuumState.CHECKING_SUBMISSIONS, VacuumState.SELECTING_SOURCE,
                               VacuumState.IDLE_COUNTDOWN, VacuumState.ERROR, VacuumState.STOPPED},
        VacuumState.CHECKING_SUBMISSIONS: {VacuumState.PROCESSING_SUBMISSIONS, VacuumState.IDLE_COUNTDOWN,
                                           VacuumState.PAUSED, VacuumState.STOPPED, VacuumState.ERROR},
        VacuumState.PROCESSING_SUBMISSIONS: {VacuumState.CHECKING_SUBMISSIONS, VacuumState.IDLE_COUNTDOWN,
                                             VacuumState.PAUSED, VacuumState.STOPPED, VacuumState.ERROR},
        VacuumState.IDLE_COUNTDOWN: {VacuumState.CHECKING_SUBMISSIONS, VacuumState.SELECTING_SOURCE,
                                     VacuumState.PAUSED, VacuumState.STOPPED, VacuumState.ERROR},
        VacuumState.SELECTING_SOURCE: {VacuumState.CHECKING_SOURCE_LEGAL_STATUS, VacuumState.IDLE_COUNTDOWN,
                                       VacuumState.PAUSED, VacuumState.ERROR},
        VacuumState.CHECKING_SOURCE_LEGAL_STATUS: {VacuumState.CHECKING_SOURCE_REVISION, VacuumState.IDLE_COUNTDOWN,
                                                   VacuumState.PAUSED, VacuumState.ERROR},
        VacuumState.CHECKING_SOURCE_REVISION: {VacuumState.SCANNING_SOURCE, VacuumState.IDLE_COUNTDOWN,
                                               VacuumState.RATE_LIMIT_WAIT, VacuumState.PAUSED, VacuumState.ERROR},
        VacuumState.SCANNING_SOURCE: {VacuumState.RESOLVING_REPOSITORIES, VacuumState.BUILDING_BATCH,
                                      VacuumState.RATE_LIMIT_WAIT, VacuumState.PAUSED, VacuumState.ERROR},
        VacuumState.RESOLVING_REPOSITORIES: {VacuumState.VALIDATING_PROJECTS, VacuumState.RATE_LIMIT_WAIT,
                                             VacuumState.PAUSED, VacuumState.ERROR},
        VacuumState.VALIDATING_PROJECTS: {VacuumState.CLASSIFYING_PROJECTS, VacuumState.BUILDING_BATCH,
                                          VacuumState.RATE_LIMIT_WAIT, VacuumState.PAUSED, VacuumState.ERROR},
        VacuumState.CLASSIFYING_PROJECTS: {VacuumState.BUILDING_BATCH, VacuumState.RATE_LIMIT_WAIT,
                                           VacuumState.PAUSED, VacuumState.ERROR},
        VacuumState.BUILDING_BATCH: {VacuumState.COMMITTING_BATCH, VacuumState.IDLE_COUNTDOWN,
                                     VacuumState.PAUSED, VacuumState.ERROR},
        VacuumState.COMMITTING_BATCH: {VacuumState.PUBLISHING_CATALOG, VacuumState.RECOVERY,
                                       VacuumState.RATE_LIMIT_WAIT, VacuumState.ERROR},
        VacuumState.PUBLISHING_CATALOG: {VacuumState.WAITING_FOR_DEPLOYMENT, VacuumState.RECOVERY, VacuumState.ERROR},
        VacuumState.WAITING_FOR_DEPLOYMENT: {VacuumState.IDLE_COUNTDOWN, VacuumState.RECOVERY,
                                             VacuumState.RATE_LIMIT_WAIT, VacuumState.ERROR},
        VacuumState.RATE_LIMIT_WAIT: {VacuumState.CHECKING_SUBMISSIONS, VacuumState.CHECKING_SOURCE_REVISION,
                                      VacuumState.PAUSED, VacuumState.STOPPED, VacuumState.ERROR},
        VacuumState.PAUSED: {VacuumState.STARTING, VacuumState.STOPPED},
        VacuumState.RECOVERY: {VacuumState.COMMITTING_BATCH, VacuumState.PUBLISHING_CATALOG,
                               VacuumState.WAITING_FOR_DEPLOYMENT, VacuumState.ERROR, VacuumState.STOPPED},
        VacuumState.ERROR: {VacuumState.STARTING, VacuumState.STOPPED},
    }

    def __init__(self):
        self.state = VacuumState.STOPPED
        self.history: list[tuple[VacuumState, VacuumState, str]] = []

    def transition(self, target: VacuumState, *, reason: str = "") -> None:
        if target not in self._ALLOWED.get(self.state, set()):
            raise ValueError(f"Invalid vacuum state transition: {self.state} -> {target}")
        old = self.state
        self.state = target
        self.history.append((old, target, reason[:160]))

"""Narrowly scoped GitHub App transport for the AIP repository."""
from __future__ import annotations

import asyncio
import base64
import binascii
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha1
from pathlib import PurePosixPath
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import httpx
import jwt

APP_REPOSITORY = "TPECKA180/awesome-indie-projects"
API_BASE = "https://api.github.com"
API_VERSION = "2026-03-10"
KEYRING_SERVICE = "AIP Control Center / GitHub App"
KEYRING_USERNAME = "private-key-pem"
KEYRING_CHUNK_SIZE = 1000
REQUIRED_PERMISSIONS = {"metadata": "read", "issues": "write", "contents": "write"}


class GitHubAuthError(RuntimeError):
    """Authorization failed; repository writes must remain stopped."""


class GitHubAPIError(RuntimeError):
    def __init__(self, status_code: int, message: str, retry_after: str | None = None,
                 retry_at: datetime | None = None):
        super().__init__(f"GitHub API {status_code}: {message}")
        self.status_code = status_code
        self.retry_after = retry_after
        self.retry_at = retry_at


@dataclass(frozen=True)
class AppConfig:
    app_id: int
    installation_id: int


@dataclass(frozen=True)
class InstallationToken:
    value: str
    expires_at: datetime
    permissions: dict[str, str]
    repositories: tuple[str, ...]


def store_private_key_in_keyring(pem: str) -> None:
    """Store a PEM private key using the installed Windows keyring backend."""
    if "-----BEGIN RSA PRIVATE KEY-----" not in pem and "-----BEGIN PRIVATE KEY-----" not in pem:
        raise ValueError("Expected an RSA PEM private key")
    import keyring
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
    from keyring.backends.null import Keyring as NullKeyring

    try:
        key = serialization.load_pem_private_key(pem.encode("utf-8"), password=None)
    except (TypeError, ValueError) as exc:
        raise ValueError("The selected file is not a valid unencrypted RSA PEM private key") from exc
    if not isinstance(key, RSAPrivateKey):
        raise ValueError("GitHub App keys must use RSA")
    backend = keyring.get_keyring()
    if sys.platform == "win32" and (
        isinstance(backend, NullKeyring) or "Windows" not in type(backend).__module__
    ):
        raise GitHubAuthError("A protected Windows Credential Manager keyring is unavailable")
    # Windows Credential Manager caps each generic credential blob at 2,560
    # bytes. python-keyring passes strings through the Windows Unicode API, so
    # keep each chunk below 1,000 characters (about 2,000 UTF-16 bytes).
    chunks = [pem[pos:pos + KEYRING_CHUNK_SIZE] for pos in range(0, len(pem), KEYRING_CHUNK_SIZE)]
    for index, chunk in enumerate(chunks):
        keyring.set_password(KEYRING_SERVICE, f"{KEYRING_USERNAME}:{index}", chunk)
    # Write the count last so a partial import is never treated as complete.
    keyring.set_password(KEYRING_SERVICE, f"{KEYRING_USERNAME}:count", str(len(chunks)))


def _read_private_key() -> str:
    import keyring

    count_text = keyring.get_password(KEYRING_SERVICE, f"{KEYRING_USERNAME}:count")
    if count_text:
        try:
            count = int(count_text)
        except ValueError as exc:
            raise GitHubAuthError("GitHub App private key record is incomplete") from exc
        if not 1 <= count <= 8:
            raise GitHubAuthError("GitHub App private key record is incomplete")
        chunks = [keyring.get_password(KEYRING_SERVICE, f"{KEYRING_USERNAME}:{index}") for index in range(count)]
        if any(chunk is None for chunk in chunks):
            raise GitHubAuthError("GitHub App private key record is incomplete")
        return "".join(chunks)
    # Read older single-item records for compatibility.
    pem = keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME)
    if not pem:
        raise GitHubAuthError("GitHub App private key is not configured in Windows Credential Manager")
    return pem


def private_key_is_configured() -> bool:
    """Report credential presence without returning or logging private key material."""
    try:
        return bool(_read_private_key())
    except Exception:
        return False


class GitHubAppClient:
    comment_author_login: str | None = None
    MAX_PUBLIC_CATALOG_BYTES = 50 * 1024 * 1024
    MAX_PUBLICATION_FILE_BYTES = 50 * 1024 * 1024
    TREE_INLINE_SINGLE_FILE_BYTES = 3 * 1024 * 1024
    TREE_INLINE_BATCH_BYTES = 4 * 1024 * 1024
    PUBLIC_SITE_WARN_BYTES = 800 * 1024 * 1024
    PUBLIC_SITE_CRITICAL_BYTES = 900 * 1024 * 1024
    PUBLIC_SITE_PUBLISH_CEILING_BYTES = 950 * 1024 * 1024
    """App installation client hard-limited to the AIP repository."""

    def __init__(
        self,
        config: AppConfig,
        *,
        private_key: str | None = None,
        client: httpx.AsyncClient | None = None,
    ):
        self.config = config
        self._private_key = private_key
        self._client = client or httpx.AsyncClient(
            base_url=API_BASE,
            timeout=httpx.Timeout(20.0, connect=10.0),
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": API_VERSION,
                "User-Agent": "AIP-Control-Center",
            },
        )
        self._owns_client = client is None
        self._token: InstallationToken | None = None
        self._token_lock = asyncio.Lock()
        self._writes_enabled = False
        self._rate_limit_until: datetime | None = None
        self.rate_limit_remaining: int | None = None
        self.rate_limit_reset: datetime | None = None

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def _jwt(self) -> str:
        pem = self._private_key or _read_private_key()
        now = datetime.now(timezone.utc)
        claims = {
            "iat": int((now - timedelta(seconds=30)).timestamp()),
            "exp": int((now + timedelta(minutes=8)).timestamp()),
            "iss": str(self.config.app_id),
        }
        try:
            return jwt.encode(claims, pem, algorithm="RS256")
        except Exception as exc:
            raise GitHubAuthError("Could not sign GitHub App JWT with the configured key") from exc

    async def _new_installation_token(self) -> InstallationToken:
        response = await self._client.post(
            f"/app/installations/{self.config.installation_id}/access_tokens",
            headers={"Authorization": f"Bearer {self._jwt()}"},
            json={
                "repositories": [APP_REPOSITORY.rsplit("/", 1)[1]],
                "permissions": REQUIRED_PERMISSIONS,
            },
        )
        if response.status_code >= 400:
            self._writes_enabled = False
            raise GitHubAPIError(response.status_code, "installation token request failed", response.headers.get("Retry-After"))
        raw: dict[str, Any] = response.json()
        try:
            expires_at = datetime.fromisoformat(raw["expires_at"].replace("Z", "+00:00"))
            token = InstallationToken(
                value=raw["token"],
                expires_at=expires_at.astimezone(timezone.utc),
                permissions={k: str(v) for k, v in raw["permissions"].items()},
                repositories=tuple(r["full_name"] for r in raw.get("repositories", [])),
            )
        except (KeyError, TypeError, ValueError) as exc:
            self._writes_enabled = False
            raise GitHubAuthError("GitHub returned an incomplete installation token response") from exc
        self._verify_token(token)
        self._token = token
        self._writes_enabled = True
        return token

    def _record_rate_limit(self, response: httpx.Response) -> datetime | None:
        remaining = response.headers.get("X-RateLimit-Remaining")
        try:
            self.rate_limit_remaining = int(remaining) if remaining is not None else None
        except ValueError:
            self.rate_limit_remaining = None
        reset = response.headers.get("X-RateLimit-Reset")
        reset_at = None
        if reset:
            try:
                reset_at = datetime.fromtimestamp(int(reset), timezone.utc)
                self.rate_limit_reset = reset_at
            except (ValueError, OSError):
                pass
        retry_after = response.headers.get("Retry-After")
        retry_at = None
        if retry_after:
            try:
                retry_at = datetime.now(timezone.utc) + timedelta(seconds=max(0, int(retry_after)))
            except ValueError:
                pass
        if self.rate_limit_remaining == 0:
            retry_at = max(x for x in (retry_at, reset_at, datetime.now(timezone.utc) + timedelta(seconds=1)) if x)
            self._rate_limit_until = retry_at
        elif response.status_code in (403, 429) and retry_at is not None:
            retry_at = max(x for x in (retry_at, reset_at, datetime.now(timezone.utc) + timedelta(seconds=1)) if x)
            self._rate_limit_until = retry_at
        return retry_at

    @staticmethod
    def _verify_token(token: InstallationToken) -> None:
        missing = [
            f"{name}:{required}"
            for name, required in REQUIRED_PERMISSIONS.items()
            if token.permissions.get(name) != required
            and not (required == "read" and token.permissions.get(name) == "write")
        ]
        if missing:
            raise GitHubAuthError("GitHub App token lacks required permissions: " + ", ".join(missing))
        if token.repositories and APP_REPOSITORY.casefold() not in {r.casefold() for r in token.repositories}:
            raise GitHubAuthError("Installation token is not scoped to the AIP repository")

    async def installation_token(self, *, force_refresh: bool = False) -> InstallationToken:
        async with self._token_lock:
            now = datetime.now(timezone.utc)
            if (
                not force_refresh
                and self._token is not None
                and now + timedelta(minutes=5) < self._token.expires_at
            ):
                return self._token
            return await self._new_installation_token()

    async def request(
        self,
        method: str,
        path: str,
        *,
        write: bool = False,
        headers: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        if path.startswith("http") or not path.startswith("/repos/TPECKA180/awesome-indie-projects/"):
            raise ValueError("GitHub App client is restricted to the AIP repository")
        method = method.upper()
        if method not in {"GET", "HEAD", "OPTIONS"} and not write:
            raise GitHubAuthError("Every mutating request must explicitly pass write=True")
        if write and not self._writes_enabled and self._token is not None:
            raise GitHubAuthError("Writes are disabled until GitHub App permissions are verified")
        now = datetime.now(timezone.utc)
        if self._rate_limit_until and now < self._rate_limit_until:
            raise GitHubAPIError(429, "rate limit pause is active", retry_at=self._rate_limit_until)
        token = await self.installation_token()
        request_headers = dict(headers or {})
        request_headers["Authorization"] = f"Bearer {token.value}"
        response = None
        # A server-side failure can occur after GitHub applied a mutation. Retrying
        # POST/PATCH here could duplicate a reply or publication, so only safe
        # read-only calls receive automatic transient retries.
        attempts = 1 if write else 3
        for attempt in range(attempts):
            try:
                response = await self._client.request(method, path, headers=request_headers, **kwargs)
            except httpx.TransportError:
                if attempt + 1 == attempts:
                    raise
                await asyncio.sleep(2 ** attempt)
                continue
            if response.status_code not in (500, 502, 503, 504) or attempt + 1 == attempts:
                break
            await asyncio.sleep(2 ** attempt)
        if response.status_code == 401:
            token = await self.installation_token(force_refresh=True)
            request_headers["Authorization"] = f"Bearer {token.value}"
            response = await self._client.request(
                method,
                path,
                headers=request_headers,
                **kwargs,
            )
        if response.status_code >= 400:
            self._writes_enabled = False if write and response.status_code == 403 else self._writes_enabled
            message = "request failed"
            try:
                message = str(response.json().get("message", message))
            except (ValueError, AttributeError):
                pass
            retry_at = self._record_rate_limit(response)
            raise GitHubAPIError(response.status_code, message, response.headers.get("Retry-After"), retry_at)
        self._record_rate_limit(response)
        return response

    async def list_submission_issue_page(
        self, *, page: int, etag: str | None = None
    ) -> tuple[list[dict[str, Any]], str | None, bool]:
        headers = {"If-None-Match": etag} if etag else None
        response = await self.request(
            "GET",
            f"/repos/{APP_REPOSITORY}/issues",
            headers=headers,
            params={"state": "open", "per_page": 100, "page": page},
        )
        if response.status_code == 304:
            return [], etag, True
        entries = response.json()
        # Preserve the raw page length for pagination, including pull requests.
        return entries, response.headers.get("ETag"), False

    async def read_public_catalog(self, *, branch: str = "main") -> dict[str, Any]:
        """Read and validate the public catalog from the narrowly scoped AIP repository."""
        if branch != "main" and not re.fullmatch(r"[0-9a-f]{40,64}", branch):
            raise ValueError("Catalog reads require main or a full immutable commit SHA")
        response = await self.request(
            "GET", f"/repos/{APP_REPOSITORY}/contents/data/catalog/projects.json",
            params={"ref": branch},
        )
        payload = response.json()
        encoding = payload.get("encoding")
        expected_size = payload.get("size")
        try:
            expected_size = int(expected_size) if expected_size is not None else None
        except (TypeError, ValueError):
            raise ValueError("GitHub returned an invalid catalog file size")
        if expected_size is not None and not 0 <= expected_size <= self.MAX_PUBLIC_CATALOG_BYTES:
            raise ValueError("The public catalog exceeds the 50 MB read limit")
        if encoding == "base64" and isinstance(payload.get("content"), str):
            encoded = "".join(payload["content"].split())
        elif encoding == "none":
            blob_sha = str(payload.get("sha", ""))
            if not re.fullmatch(r"[0-9a-f]{40}", blob_sha):
                raise ValueError("GitHub omitted the large catalog's valid blob ID")
            blob_response = await self.request("GET", f"/repos/{APP_REPOSITORY}/git/blobs/{blob_sha}")
            blob = blob_response.json()
            if blob.get("sha") != blob_sha or blob.get("encoding") != "base64" or not isinstance(blob.get("content"), str):
                raise ValueError("GitHub returned an invalid large-catalog blob")
            encoded = "".join(blob["content"].split())
        else:
            raise ValueError("GitHub returned an unsupported catalog file encoding")
        try:
            catalog_bytes = base64.b64decode(encoded, validate=True)
            if expected_size is not None and len(catalog_bytes) != expected_size:
                raise ValueError("GitHub returned a catalog blob with the wrong size")
            raw = catalog_bytes.decode("utf-8")
            catalog = json.loads(raw)
        except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("The public catalog is not valid UTF-8 JSON") from exc
        if not isinstance(catalog, dict) or catalog.get("schema_version") != 1:
            raise ValueError("The public catalog has an unsupported schema version")
        projects = catalog.get("projects")
        if not isinstance(projects, list):
            raise ValueError("The public catalog does not contain a projects list")
        repository_ids: set[int] = set()
        for project in projects:
            if not isinstance(project, dict):
                raise ValueError("The public catalog contains an invalid project entry")
            try:
                repository_id = int(project["repository_id"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("The public catalog contains a project without a numeric repository ID") from exc
            if repository_id <= 0 or repository_id in repository_ids:
                raise ValueError("The public catalog contains a duplicate or invalid repository ID")
            repository_ids.add(repository_id)
        return catalog

    async def current_main_sha(self) -> str:
        response = await self.request("GET", f"/repos/{APP_REPOSITORY}/git/ref/heads/main")
        sha = str(response.json().get("object", {}).get("sha", ""))
        if not re.fullmatch(r"[0-9a-f]{40,64}", sha):
            raise ValueError("GitHub returned an invalid main commit SHA")
        return sha

    async def read_public_readme(self, *, ref: str = "main") -> str:
        if ref != "main" and not re.fullmatch(r"[0-9a-f]{40,64}", ref):
            raise ValueError("README reads require main or a full immutable commit SHA")
        response = await self.request(
            "GET", f"/repos/{APP_REPOSITORY}/contents/README.md", params={"ref": ref},
        )
        payload = response.json()
        if payload.get("encoding") != "base64" or not isinstance(payload.get("content"), str):
            raise ValueError("GitHub returned an unsupported README encoding")
        try:
            return base64.b64decode(payload["content"], validate=False).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError) as exc:
            raise ValueError("The public README is not valid UTF-8") from exc

    @staticmethod
    def _validate_issue_number(issue_number: int) -> int:
        number = int(issue_number)
        if number <= 0:
            raise ValueError("Issue number must be a positive integer")
        return number

    async def ensure_issue_comment(
        self, issue_number: int, *, idempotency_key: str, body: str,
    ) -> dict[str, Any]:
        """Create a marked comment once; reconcile a previous uncertain response."""
        number = self._validate_issue_number(issue_number)
        if not re.fullmatch(r"[a-f0-9]{64}", idempotency_key):
            raise ValueError("Comment idempotency key must be a lowercase SHA-256 digest")
        marker = f"<!-- aip-moderation:{number}:{idempotency_key} -->"
        for page in range(1, 11):
            response = await self.request(
                "GET", f"/repos/{APP_REPOSITORY}/issues/{number}/comments",
                params={"per_page": 100, "page": page},
            )
            comments = response.json()
            for comment in comments:
                author = comment.get("user") or {}
                trusted = (author.get("login") == self.comment_author_login if self.comment_author_login
                           else author.get("type") == "Bot")
                if trusted and marker in str(comment.get("body", "")):
                    return {"created": False, "id": comment.get("id"), "html_url": comment.get("html_url")}
            if len(comments) < 100:
                break
        else:
            raise RuntimeError("Comment history exceeded the idempotency scan limit")
        content = f"{body.rstrip()}\n\n{marker}"
        response = await self.request(
            "POST", f"/repos/{APP_REPOSITORY}/issues/{number}/comments",
            write=True, json={"body": content},
        )
        result = response.json()
        return {"created": True, "id": result.get("id"), "html_url": result.get("html_url")}

    async def get_issue(self, issue_number: int) -> dict[str, Any]:
        number = self._validate_issue_number(issue_number)
        response = await self.request("GET", f"/repos/{APP_REPOSITORY}/issues/{number}")
        return response.json()

    async def cloud_moderation_enabled(self) -> bool:
        """Prevent a local moderator from writing while the hosted queue owns moderation."""
        try:
            response = await self.request(
                "GET", f"/repos/{APP_REPOSITORY}/contents/automation/config.json",
                params={"ref": "main"},
            )
        except GitHubAPIError as exc:
            if exc.status_code == 404:
                return False
            raise
        content = response.json()
        config = json.loads(base64.b64decode(content["content"]))
        if not isinstance(config.get("enabled"), bool):
            raise ValueError("Invalid cloud moderation configuration")
        return config["enabled"]

    async def ensure_repository_label(
        self, name: str, *, color: str, description: str,
    ) -> dict[str, Any]:
        """Create a missing AIP workflow label, reconciling an uncertain create response."""
        normalized = name.strip()
        if not normalized or len(normalized) > 50 or any(ord(char) < 32 for char in normalized):
            raise ValueError("Repository label must contain 1–50 printable characters")
        if not re.fullmatch(r"[0-9A-Fa-f]{6}", color):
            raise ValueError("Repository label color must be a six-digit RGB value")
        label_path = f"/repos/{APP_REPOSITORY}/labels/{quote(normalized, safe='')}"
        try:
            existing = await self.request("GET", label_path)
            return existing.json()
        except GitHubAPIError as exc:
            if exc.status_code != 404:
                raise
        try:
            created = await self.request(
                "POST", f"/repos/{APP_REPOSITORY}/labels", write=True,
                json={"name": normalized, "color": color.casefold(), "description": description[:100]},
            )
            return created.json()
        except GitHubAPIError as exc:
            if exc.status_code not in {422, 503}:
                raise
            # A previous attempt may have created the label before its response was
            # lost, or another local process may have created it concurrently.
            existing = await self.request("GET", label_path)
            return existing.json()

    async def ensure_issue_label(self, issue_number: int, label: str) -> dict[str, Any]:
        """Add one existing repository label without replacing the issue labels."""
        number = self._validate_issue_number(issue_number)
        normalized = label.strip()
        if not normalized or len(normalized) > 50 or any(ord(char) < 32 for char in normalized):
            raise ValueError("Issue label must contain 1–50 printable characters")
        workflow_labels = {
            "submission": ("1d76db", "Project submission for AIP moderation."),
            "aip:accepted": ("0e8a16", "Accepted by AIP deterministic moderation."),
            "aip:rejected": ("d73a4a", "Rejected by AIP deterministic moderation."),
            "aip:authorization-pending": ("fbca04", "Waiting for verifiable organization authorization."),
        }
        if normalized.casefold() in workflow_labels:
            color, description = workflow_labels[normalized.casefold()]
            await self.ensure_repository_label(normalized, color=color, description=description)
        response = await self.request("GET", f"/repos/{APP_REPOSITORY}/issues/{number}")
        labels = response.json().get("labels", [])
        if any(str(item.get("name", "")).casefold() == normalized.casefold() for item in labels):
            return {"added": False, "label": normalized}
        response = await self.request(
            "POST", f"/repos/{APP_REPOSITORY}/issues/{number}/labels",
            write=True, json={"labels": [normalized]},
        )
        return {"added": True, "labels": response.json()}

    async def ensure_issue_closed(
        self, issue_number: int, *, reason: str,
    ) -> dict[str, Any]:
        """Close an open issue once, reconciling its current state before mutation."""
        number = self._validate_issue_number(issue_number)
        if reason not in {"completed", "not_planned"}:
            raise ValueError("Issue close reason must be completed or not_planned")
        response = await self.request("GET", f"/repos/{APP_REPOSITORY}/issues/{number}")
        issue = response.json()
        if str(issue.get("state", "")).casefold() == "closed":
            return {"closed": False, "state_reason": issue.get("state_reason")}
        response = await self.request(
            "PATCH", f"/repos/{APP_REPOSITORY}/issues/{number}", write=True,
            json={"state": "closed", "state_reason": reason},
        )
        result = response.json()
        if str(result.get("state", "")).casefold() != "closed":
            raise RuntimeError("GitHub did not confirm that the issue was closed")
        return {"closed": True, "state_reason": result.get("state_reason")}

    @staticmethod
    def _validate_catalog_files(files: dict[str, str]) -> dict[str, str]:
        allowed_roots = ("data/catalog/", "data/universe/", "universe/", "projects/", "developers/", "categories/", "topics/", "badges/", "README-PROJECTS/")
        allowed_root_files = {
            "index.html", "catalog.html", "developers.html", "rules.html", "universe.html", "projects.json",
            "developers.json", "robots.txt", "sitemap.xml", "feed.xml", "llms.txt", ".nojekyll",
            "catalog_engine.js", "catalog-pointer.json", "style.css", "site-ui.js",
            "site-update.js", "site-version.json",
            "README.md",
            "docs/DIRECT_CATALOG.md",
            "docs/AIP_SEARCH_ENGINE_1.5.0.md",
            "docs/PROJECT_UNIVERSE.md",
        }
        if not files:
            raise ValueError("Catalog publication must contain at least one file")
        checked: dict[str, str] = {}
        for raw_path, content in files.items():
            if not isinstance(raw_path, str) or not isinstance(content, str):
                raise TypeError("Catalog paths and contents must be strings")
            path = PurePosixPath(raw_path)
            if (
                path.is_absolute() or "\\" in raw_path
                or any(part in {"", ".", ".."} for part in raw_path.split("/"))
                or not (raw_path in allowed_root_files or re.fullmatch(r"sitemap-\d{4,}\.xml", raw_path) or raw_path.startswith(allowed_roots))
            ):
                raise ValueError(f"Catalog path is outside the publication allowlist: {raw_path}")
            if len(content.encode("utf-8")) > GitHubAppClient.MAX_PUBLICATION_FILE_BYTES:
                raise ValueError(f"Publication file exceeds the 50 MB safety limit: {raw_path}")
            checked[raw_path] = content
        return dict(sorted(checked.items()))

    async def publish_catalog_files(
        self, files: dict[str, str], *, issue_number: int | None = None,
        commit_message: str | None = None,
        before_ref_update: Callable[[], Awaitable[None]] | None = None,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Publish the prepared files and keep the local Universe monitor current."""
        from .config import update_universe_status

        try:
            update_universe_status(state="Publishing", publishStartedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"), lastError="")
        except Exception:
            pass
        try:
            result = await self._publish_catalog_files_impl(
                files, issue_number=issue_number, commit_message=commit_message,
                before_ref_update=before_ref_update, progress_callback=progress_callback,
            )
        except Exception as exc:
            try:
                update_universe_status(state="Error", lastError=(type(exc).__name__ + ": " + str(exc))[:500])
            except Exception:
                pass
            raise
        try:
            history_payload = files.get("data/universe/history.json")
            if history_payload:
                try:
                    from .config import save_universe_history
                    save_universe_history(json.loads(history_payload))
                except (OSError, ValueError, TypeError):
                    pass
            update_universe_status(
                state="Ready", lastPublishedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                lastCommitSha=str(result.get("commit_sha") or ""),
                publicRepositoryBytes=result.get("repository_bytes"), lastError="",
            )
        except Exception:
            pass
        return result

    async def _publish_catalog_files_impl(
        self, files: dict[str, str], *, issue_number: int | None = None,
        commit_message: str | None = None,
        before_ref_update: Callable[[], Awaitable[None]] | None = None,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Publish an allowlisted catalog/site change in one fast-forward commit."""
        if issue_number is not None:
            number = self._validate_issue_number(issue_number)
            default_message = f"Publish AIP catalog updates for issue #{number}"
        else:
            default_message = "Publish AIP catalog updates"
        message = commit_message or default_message
        if not message or len(message) > 180 or any(ord(char) < 32 for char in message):
            raise ValueError("Catalog commit message must contain 1–180 printable characters")
        checked = self._validate_catalog_files(files)
        branch = "main"
        ref = await self.request("GET", f"/repos/{APP_REPOSITORY}/git/ref/heads/{branch}")
        head_sha = str(ref.json()["object"]["sha"])
        head = await self.request("GET", f"/repos/{APP_REPOSITORY}/git/commits/{head_sha}")
        base_tree_sha = str(head.json()["tree"]["sha"])
        tree_response = await self.request(
            "GET", f"/repos/{APP_REPOSITORY}/git/trees/{base_tree_sha}",
            params={"recursive": "1"},
        )
        tree_raw = tree_response.json()
        if tree_raw.get("truncated"):
            raise RuntimeError("GitHub truncated the repository tree; publication stopped safely")
        current = {
            str(entry["path"]): str(entry.get("sha", ""))
            for entry in tree_raw.get("tree", [])
            if entry.get("type") == "blob" and entry.get("path")
        }
        blob_entries = [entry for entry in tree_raw.get("tree", []) if entry.get("type") == "blob" and entry.get("path")]
        if any(entry.get("size") is None for entry in blob_entries):
            raise RuntimeError("GitHub omitted repository blob sizes; publication stopped because the site-size limit cannot be checked safely")
        current_sizes = {str(entry["path"]): int(entry["size"]) for entry in blob_entries}
        current_site_bytes = sum(current_sizes.values())
        projected_site_bytes = current_site_bytes
        for path, content in checked.items():
            projected_site_bytes += len(content.encode("utf-8")) - current_sizes.get(path, 0)
        if projected_site_bytes >= self.PUBLIC_SITE_PUBLISH_CEILING_BYTES:
            largest_current = sorted(((size, path) for path, size in current_sizes.items()), reverse=True)[:8]
            raise RuntimeError(
                "Publication stopped: repository site would exceed the 950 MB internal ceiling "
                f"({projected_site_bytes} bytes). Largest current files: "
                + ", ".join(f"{path} ({size} bytes)" for size, path in largest_current)
            )
        if progress_callback is not None and projected_site_bytes >= self.PUBLIC_SITE_WARN_BYTES:
            progress_callback({
                "state": "SITE_SIZE_CRITICAL" if projected_site_bytes >= self.PUBLIC_SITE_CRITICAL_BYTES else "SITE_SIZE_WARNING",
                "repository_bytes_before": current_site_bytes,
                "repository_bytes_after": projected_site_bytes,
                "warning_bytes": self.PUBLIC_SITE_WARN_BYTES,
                "critical_bytes": self.PUBLIC_SITE_CRITICAL_BYTES,
                "publish_ceiling_bytes": self.PUBLIC_SITE_PUBLISH_CEILING_BYTES,
            })
        changed = {
            path: content for path, content in checked.items()
            if current.get(path) != sha1(
                b"blob " + str(len(content.encode("utf-8"))).encode("ascii") + b"\0" + content.encode("utf-8")
            ).hexdigest()
        }
        if not changed:
            return {"created": False, "commit_sha": head_sha, "changed_paths": [],
                    "repository_bytes": current_site_bytes}

        async def create_immutable_object(
            path: str, payload: dict[str, Any] | bytes, *, raw_json: bool = False,
        ) -> httpx.Response:
            """Retry Git object creation; blobs, trees, and commits do not move refs."""
            for attempt in range(3):
                try:
                    if raw_json:
                        return await self.request(
                            "POST", path, write=True, content=payload,
                            headers={"Content-Type": "application/json"},
                        )
                    return await self.request("POST", path, write=True, json=payload)
                except GitHubAPIError as exc:
                    if exc.status_code < 500 or attempt == 2:
                        raise
                except httpx.TransportError:
                    if attempt == 2:
                        raise
                await asyncio.sleep(2 ** attempt)
            raise RuntimeError("Git object retry loop ended unexpectedly")

        # Inline ordinary text files in bounded Git tree requests. Creating one
        # Git blob per file is needlessly slow for a generated static site with
        # thousands of pages and can exhaust the installation's API budget.
        # The Git Trees API accepts either `content` or `sha` for each entry.
        tree_sha = base_tree_sha
        batch: list[dict[str, str]] = []
        batch_bytes = 0
        files_written = 0

        async def flush_tree_batch() -> None:
            nonlocal tree_sha, batch, batch_bytes, files_written
            if not batch:
                return
            payload = json.dumps(
                {"base_tree": tree_sha, "tree": batch},
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            response = await create_immutable_object(
                f"/repos/{APP_REPOSITORY}/git/trees", payload, raw_json=True,
            )
            tree_sha = str(response.json()["sha"])
            files_written += len(batch)
            if progress_callback is not None:
                progress_callback({"state": "PUBLISHING", "files_written": files_written,
                                   "files_total": len(changed)})
            batch = []
            batch_bytes = 0

        for path, content in changed.items():
            entry: dict[str, str] = {"path": path, "mode": "100644", "type": "blob"}
            encoded_size = len(content.encode("utf-8"))
            if encoded_size <= self.TREE_INLINE_SINGLE_FILE_BYTES:
                entry["content"] = content
                entry_size = len(json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 1
                if batch and batch_bytes + entry_size > self.TREE_INLINE_BATCH_BYTES:
                    await flush_tree_batch()
                batch.append(entry)
                batch_bytes += entry_size
            else:
                await flush_tree_batch()
                blob = await create_immutable_object(
                    f"/repos/{APP_REPOSITORY}/git/blobs",
                    {"content": content, "encoding": "utf-8"},
                )
                entry["sha"] = str(blob.json()["sha"])
                batch.append(entry)
                batch_bytes = len(json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 1
                await flush_tree_batch()
        await flush_tree_batch()
        commit = await create_immutable_object(
            f"/repos/{APP_REPOSITORY}/git/commits",
            {"message": message, "tree": tree_sha, "parents": [head_sha]},
        )
        commit_raw = commit.json()
        commit_sha = str(commit_raw["sha"])
        published_tree_sha = str(commit_raw["tree"]["sha"])
        if before_ref_update is not None:
            await before_ref_update()
        await self.request(
            "PATCH", f"/repos/{APP_REPOSITORY}/git/refs/heads/{branch}", write=True,
            json={"sha": commit_sha, "force": False},
        )
        verification = await self.request(
            "GET", f"/repos/{APP_REPOSITORY}/git/trees/{published_tree_sha}",
            params={"recursive": "1"},
        )
        verified_tree = verification.json()
        if verified_tree.get("truncated"):
            raise RuntimeError("Published commit exists, but its tree verification was truncated")
        verified = {
            str(entry["path"]): str(entry.get("sha", ""))
            for entry in verified_tree.get("tree", []) if entry.get("path")
        }
        expected = {
            path: sha1(
                b"blob " + str(len(content.encode("utf-8"))).encode("ascii") + b"\0" + content.encode("utf-8")
            ).hexdigest()
            for path, content in changed.items()
        }
        if any(verified.get(path) != blob_sha for path, blob_sha in expected.items()):
            raise RuntimeError("Published commit does not contain every expected catalog file")
        result = {
            "created": True, "commit_sha": commit_sha, "changed_paths": list(changed),
            "repository_bytes": projected_site_bytes,
        }
        # Publish the pointer as a child commit: the pointer never names the
        # commit that contains itself, while the catalog files remain immutable.
        if "data/catalog/direct/manifest.json" in changed and "catalog-pointer.json" not in checked:
            try:
                catalog = json.loads(checked["data/catalog/projects.json"])
                count = len(catalog.get("projects", []))
            except (KeyError, TypeError, json.JSONDecodeError) as exc:
                raise ValueError("Direct catalog publication requires a valid canonical projects file") from exc
            pointer = json.dumps({
                "schema_version": 1,
                "revision": commit_sha,
                "manifest": f"https://raw.githubusercontent.com/{APP_REPOSITORY}/{commit_sha}/data/catalog/direct/manifest.json",
                "count": count,
            }, separators=(",", ":")) + "\n"
            pointer_commit = await self.publish_catalog_files(
                {"catalog-pointer.json": pointer},
                commit_message="Pin the published AIP catalog snapshot",
                before_ref_update=before_ref_update,
                progress_callback=progress_callback,
            )
            result["pointer_commit_sha"] = pointer_commit.get("commit_sha")
            result["changed_paths"] = [*result["changed_paths"], *pointer_commit.get("changed_paths", [])]
            result["repository_bytes"] = pointer_commit.get("repository_bytes", result["repository_bytes"])
        return result

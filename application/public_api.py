"""Public repository metadata client; optional installation token raises API quota."""
from __future__ import annotations

import asyncio
import base64
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
import httpx

from engine.aip.core import RepositoryFacts
from .github_app import API_BASE, API_VERSION, GitHubAPIError

REPOSITORY_URL = re.compile(r"^https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+)/?$", re.I)


class RepositoryNotPublicError(ValueError):
    """The API returned a repository that cannot be published."""


class PublicGitHubClient:
    """Fetch public metadata without assuming an installation can read outside AIP."""

    def __init__(self, *, client: httpx.AsyncClient | None = None, token: str | None = None):
        if token is not None and (not isinstance(token, str) or not token.strip()):
            raise ValueError("GitHub API token must be a non-empty string")
        self._token = token
        self._client = client or httpx.AsyncClient(
            base_url=API_BASE,
            timeout=httpx.Timeout(20.0, connect=10.0),
            follow_redirects=True,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": API_VERSION,
                "User-Agent": "AIP-Control-Center",
            },
        )
        self._owns_client = client is None
        self._rate_limit_until: datetime | None = None
        self.rate_limit_remaining: int | None = None
        self.rate_limit_reset: datetime | None = None

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _get(self, path: str, *, headers: dict[str, str] | None = None) -> httpx.Response:
        now = datetime.now(timezone.utc)
        if self._rate_limit_until and now < self._rate_limit_until:
            raise GitHubAPIError(429, "public API rate limit pause is active", retry_at=self._rate_limit_until)
        request_headers = dict(headers or {})
        if self._token:
            request_headers["Authorization"] = f"Bearer {self._token}"
        response = None
        for attempt in range(3):
            try:
                response = await self._client.get(path, headers=request_headers or None)
            except httpx.TransportError:
                if attempt == 2:
                    raise
                await asyncio.sleep(2 ** attempt)
                continue
            if response.status_code not in (500, 502, 503, 504) or attempt == 2:
                break
            await asyncio.sleep(2 ** attempt)
        if response.url.host.casefold() != "api.github.com":
            raise GitHubAPIError(502, "GitHub API redirected outside api.github.com")
        try:
            remaining = response.headers.get("X-RateLimit-Remaining")
            self.rate_limit_remaining = int(remaining) if remaining is not None else None
        except ValueError:
            self.rate_limit_remaining = None
        retry_at = None
        retry_after = response.headers.get("Retry-After")
        reset = response.headers.get("X-RateLimit-Reset")
        try:
            if retry_after:
                retry_at = now + timedelta(seconds=max(0, int(retry_after)))
            if reset:
                self.rate_limit_reset = datetime.fromtimestamp(int(reset), timezone.utc)
                retry_at = max(retry_at, self.rate_limit_reset) if retry_at else self.rate_limit_reset
        except (ValueError, OSError):
            pass
        if self.rate_limit_remaining == 0 or (response.status_code in (403, 429) and retry_at):
            self._rate_limit_until = max(retry_at or now, now + timedelta(seconds=1))
            retry_at = self._rate_limit_until
        if response.status_code >= 400:
            message = "public repository lookup failed"
            try:
                message = response.json().get("message", message)
            except ValueError:
                pass
            raise GitHubAPIError(response.status_code, str(message), response.headers.get("Retry-After"), retry_at)
        return response

    @staticmethod
    def _decode_content(raw: dict[str, object], *, maximum_bytes: int = 1_000_000) -> bytes:
        if raw.get("type") != "file" or raw.get("encoding") != "base64":
            raise ValueError("GitHub content is not a regular base64 file")
        payload = raw.get("content")
        if not isinstance(payload, str):
            raise ValueError("GitHub content response is incomplete")
        compact = "".join(payload.split())
        try:
            decoded = base64.b64decode(compact, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise ValueError("GitHub returned invalid base64 file content") from exc
        if len(decoded) > maximum_bytes:
            raise ValueError("Source file exceeds the one megabyte safety limit")
        return decoded

    async def source_repository_snapshot(
        self, repository: str, *, etag: str | None = None,
    ) -> tuple[dict[str, object] | None, str | None, bool]:
        """Fetch only public source identity, branch, and license signal; never fetch stats."""
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("Invalid source repository identifier")
        headers = {"If-None-Match": etag} if etag else None
        response = await self._get(f"/repos/{repository}", headers=headers)
        if response.status_code == 304:
            return None, etag, True
        raw = response.json()
        if raw.get("private") or raw.get("visibility") != "public":
            raise ValueError("Trusted discovery source is not public")
        snapshot = {
            "repository_id": int(raw["id"]),
            "full_name": str(raw["full_name"]),
            "html_url": str(raw["html_url"]),
            "default_branch": str(raw["default_branch"]),
            "license_key": str((raw.get("license") or {}).get("spdx_id") or "NOASSERTION"),
            "license_name": str((raw.get("license") or {}).get("name") or "Unknown"),
            "license_path": str((raw.get("license") or {}).get("key") or ""),
        }
        return snapshot, response.headers.get("ETag"), False

    async def source_head_sha(self, repository: str, branch: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("Invalid source repository identifier")
        response = await self._get(f"/repos/{repository}/commits/{quote(branch, safe='')}")
        sha = response.json().get("sha")
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError("GitHub returned an invalid source commit SHA")
        return sha

    async def source_file(
        self, repository: str, path: str, *, ref: str, etag: str | None = None,
    ) -> tuple[bytes | None, str | None, str | None, bool]:
        """Read one explicitly requested file through GitHub's contents API."""
        from pathlib import PurePosixPath
        if (not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository)
                or not path or "\\" in path or path.startswith("/")
                or any(part in {"", ".", ".."} for part in path.split("/"))
                or not re.fullmatch(r"[0-9a-f]{40}", ref)):
            raise ValueError("Invalid source file request")
        PurePosixPath(path)
        headers = {"If-None-Match": etag} if etag else None
        encoded_path = "/".join(quote(part, safe="") for part in path.split("/"))
        response = await self._get(f"/repos/{repository}/contents/{encoded_path}?ref={ref}", headers=headers)
        if response.status_code == 304:
            return None, etag, None, True
        raw = response.json()
        content = self._decode_content(raw)
        sha = raw.get("sha")
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError("GitHub returned an invalid file SHA")
        return content, response.headers.get("ETag"), sha, False

    async def source_license_file(
        self, repository: str, *, ref: str,
    ) -> tuple[str, bytes, str]:
        """Resolve the repository license using the official license endpoint."""
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("Invalid source repository identifier")
        response = await self._get(f"/repos/{repository}/license?ref={ref}")
        raw = response.json()
        file_path = raw.get("path")
        if not isinstance(file_path, str) or not file_path:
            raise ValueError("GitHub did not identify a source license file")
        content = self._decode_content(raw)
        sha = raw.get("sha")
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError("GitHub returned an invalid license file SHA")
        return file_path, content, sha

    async def source_readme(self, repository: str, *, ref: str) -> tuple[str, bytes, str]:
        """Fetch the README selected by GitHub at a pinned source revision."""
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("Invalid source repository identifier")
        response = await self._get(f"/repos/{repository}/readme?ref={quote(ref, safe='')}")
        raw = response.json()
        file_path = raw.get("path")
        if not isinstance(file_path, str) or not file_path:
            raise ValueError("GitHub did not identify a README file")
        return file_path, self._decode_content(raw), str(raw.get("sha", ""))

    async def verify_site_project(
        self, repository_id: int, *, repository_url: str, timeout_seconds: float = 180.0,
    ) -> bool:
        """Wait for the unique project page to show the committed repository URL."""
        if repository_id <= 0 or not re.fullmatch(r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repository_url):
            raise ValueError("Invalid project deployment verification target")
        page_url = f"https://tpecka180.github.io/awesome-indie-projects/projects/{repository_id}/"
        deadline = time.monotonic() + max(0.0, min(timeout_seconds, 300.0))
        delay = 2.0
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0), follow_redirects=True) as client:
            while True:
                try:
                    response = await client.get(page_url)
                    if response.status_code == 200 and repository_url.casefold() in response.text.casefold():
                        return True
                except httpx.HTTPError:
                    pass
                if time.monotonic() >= deadline:
                    return False
                await asyncio.sleep(min(delay, max(0.0, deadline - time.monotonic())))
                delay = min(delay * 2, 20.0)

    async def verify_universe_deployment(
        self, expected_manifest: dict[str, object], *, timeout_seconds: float = 240.0,
    ) -> bool:
        """Poll the fixed public Pages origin until it serves the built map version."""
        expected_count = int(expected_manifest.get("projectCount", -1))
        expected_version = str(expected_manifest.get("catalogVersion", ""))
        if expected_count < 0 or not expected_version:
            raise ValueError("Universe deployment verification needs a complete manifest")
        base = "https://tpecka180.github.io/awesome-indie-projects/"
        deadline = time.monotonic() + max(0.0, min(float(timeout_seconds), 300.0))
        delay = 2.0
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=True) as owned_client:
            client = self._client if not self._owns_client else owned_client
            while True:
                cache_buster = str(int(time.time()))
                try:
                    page, manifest = await asyncio.gather(
                        client.get(base + "universe.html", params={"aip_verify": cache_buster}),
                        client.get(base + "data/universe/manifest.json", params={"aip_verify": cache_buster}),
                    )
                    if page.status_code == 200 and manifest.status_code == 200:
                        parsed = manifest.json()
                        correct_version = str(parsed.get("catalogVersion", "")) == expected_version
                        correct_count = int(parsed.get("projectCount", -1)) == expected_count
                        map_script = "universe/universe.js" in page.text
                        if correct_version and correct_count and map_script:
                            return True
                except (httpx.HTTPError, ValueError, TypeError):
                    pass
                if time.monotonic() >= deadline:
                    return False
                await asyncio.sleep(min(delay, max(0.0, deadline - time.monotonic())))
                delay = min(delay * 1.7, 20.0)

    async def repository_facts(self, url: str, *, check_contents: bool = True) -> RepositoryFacts:
        match = REPOSITORY_URL.fullmatch(url.strip())
        if not match:
            raise ValueError("Repository URL is not canonical")
        owner, name = match.groups()
        path = f"/repos/{owner}/{name.removesuffix('.git')}"
        response = await self._get(path)
        raw = response.json()
        if raw.get("private") or raw.get("visibility") != "public":
            raise RepositoryNotPublicError("Repository is not public")
        created_at = datetime.fromisoformat(raw["created_at"].replace("Z", "+00:00"))
        if check_contents:
            try:
                contents = await self._get(path + "/contents")
                body = contents.json()
                is_empty = not isinstance(body, list) or len(body) == 0
            except GitHubAPIError as exc:
                if exc.status_code != 404:
                    raise
                is_empty = True
        else:
            # Existing catalog entries were already checked for contents at intake.
            # Metadata refresh can trust repository size and avoid a redundant request.
            try:
                is_empty = int(raw.get("size") or 0) <= 0
            except (TypeError, ValueError):
                is_empty = False
        topics = tuple(raw.get("topics") or ())
        if not topics:
            try:
                topic_response = await self._get(path + "/topics")
                topics = tuple(topic_response.json().get("names", ()))
            except GitHubAPIError as exc:
                if exc.status_code not in (403, 404):
                    raise
        language = str(raw.get("language") or "") or None
        languages: tuple[str, ...] = (language,) if language else ()
        language_bytes: dict[str, int] | None = None
        try:
            language_response = await self._get(path + "/languages")
            language_payload = language_response.json()
            if isinstance(language_payload, dict):
                language_bytes = {
                    str(item): int(count) for item, count in language_payload.items()
                    if isinstance(item, str) and item and isinstance(count, int) and count > 0
                }
                languages = tuple(sorted(
                    language_bytes,
                    key=str.casefold,
                ))
        except GitHubAPIError as exc:
            if exc.status_code not in (403, 404):
                raise
        license_data = raw.get("license") if isinstance(raw.get("license"), dict) else {}
        description = str(raw.get("description") or "")[:500]
        return RepositoryFacts(
            repository_id=int(raw["id"]),
            owner=str(raw["owner"]["login"]),
            name=str(raw["name"]),
            is_public=True,
            is_empty=is_empty,
            created_at=created_at,
            owner_id=int(raw["owner"]["id"]) if raw.get("owner", {}).get("id") is not None else None,
            owner_type=str(raw.get("owner", {}).get("type", "Unknown")),
            topics=topics,
            canonical_url=str(raw.get("html_url", f"https://github.com/{owner}/{name}")),
            verified_submitted_url=url.strip(),
            description=description,
            language=language,
            languages=languages,
            license_spdx=str(license_data.get("spdx_id") or "") or None,
            license_name=str(license_data.get("name") or "") or None,
            stargazers_count=(int(raw["stargazers_count"]) if isinstance(raw.get("stargazers_count"), int) and raw["stargazers_count"] >= 0 else None),
            language_bytes=language_bytes,
            archived=(raw.get("archived") if isinstance(raw.get("archived"), bool) else None),
            pushed_at=(datetime.fromisoformat(raw["pushed_at"].replace("Z", "+00:00")) if isinstance(raw.get("pushed_at"), str) else None),
        )

    async def user_snapshot(self, login: str) -> dict[str, int | str]:
        if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", login):
            raise ValueError("Invalid GitHub login")
        response = await self._get(f"/users/{login}")
        raw = response.json()
        return {
            "user_id": int(raw["id"]),
            "login": str(raw["login"]),
            "profile_url": str(raw["html_url"]),
        }

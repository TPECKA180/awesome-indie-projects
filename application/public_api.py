"""Unauthenticated public repository metadata client (separate from app auth)."""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone
import httpx

from engine.aip.core import RepositoryFacts
from .github_app import API_BASE, API_VERSION, GitHubAPIError

REPOSITORY_URL = re.compile(r"^https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+)/?$", re.I)


class PublicGitHubClient:
    """Fetch public metadata without assuming an installation can read outside AIP."""

    def __init__(self, *, client: httpx.AsyncClient | None = None):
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

    async def _get(self, path: str) -> httpx.Response:
        now = datetime.now(timezone.utc)
        if self._rate_limit_until and now < self._rate_limit_until:
            raise GitHubAPIError(429, "public API rate limit pause is active", retry_at=self._rate_limit_until)
        response = None
        for attempt in range(3):
            try:
                response = await self._client.get(path)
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

    async def repository_facts(self, url: str) -> RepositoryFacts:
        match = REPOSITORY_URL.fullmatch(url.strip())
        if not match:
            raise ValueError("Repository URL is not canonical")
        owner, name = match.groups()
        path = f"/repos/{owner}/{name.removesuffix('.git')}"
        response = await self._get(path)
        raw = response.json()
        if raw.get("private") or raw.get("visibility") != "public":
            raise ValueError("Repository is not public")
        created_at = datetime.fromisoformat(raw["created_at"].replace("Z", "+00:00"))
        try:
            contents = await self._get(path + "/contents")
            body = contents.json()
            is_empty = not isinstance(body, list) or len(body) == 0
        except GitHubAPIError as exc:
            if exc.status_code != 404:
                raise
            is_empty = True
        topics = tuple(raw.get("topics") or ())
        if not topics:
            try:
                topic_response = await self._get(path + "/topics")
                topics = tuple(topic_response.json().get("names", ()))
            except GitHubAPIError as exc:
                if exc.status_code not in (403, 404):
                    raise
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

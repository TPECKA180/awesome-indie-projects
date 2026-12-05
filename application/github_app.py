"""Narrowly scoped GitHub App transport for the AIP repository."""
from __future__ import annotations

import asyncio
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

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


class GitHubAppClient:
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
        for attempt in range(3):
            try:
                response = await self._client.request(method, path, headers=request_headers, **kwargs)
            except httpx.TransportError:
                if attempt == 2:
                    raise
                await asyncio.sleep(2 ** attempt)
                continue
            if response.status_code not in (500, 502, 503, 504) or attempt == 2:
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
            params={"state": "open", "labels": "submission", "per_page": 100, "page": page},
        )
        if response.status_code == 304:
            return [], etag, True
        entries = response.json()
        return [item for item in entries if "pull_request" not in item], response.headers.get("ETag"), False

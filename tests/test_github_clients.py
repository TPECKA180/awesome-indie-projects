import asyncio
from datetime import datetime, timedelta, timezone
import json

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from application.github_app import (
    API_BASE,
    APP_REPOSITORY,
    AppConfig,
    GitHubAPIError,
    GitHubAppClient,
)
from application.public_api import PublicGitHubClient


def _private_key():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return private, pem.decode()


def test_installation_token_is_scoped_and_cached():
    private, pem = _private_key()
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path == "/app/installations/12/access_tokens":
            claims = jwt.decode(
                request.headers["Authorization"].removeprefix("Bearer "),
                private.public_key(),
                algorithms=["RS256"],
                options={"verify_aud": False},
            )
            assert claims["iss"] == "34"
            body = json.loads(request.content)
            assert body["repositories"] == ["awesome-indie-projects"]
            return httpx.Response(201, json={
                "token": "sample-token",
                "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                "permissions": {"metadata": "read", "issues": "write", "contents": "write"},
                "repositories": [{"full_name": APP_REPOSITORY}],
            })
        if request.url.path == f"/repos/{APP_REPOSITORY}/issues":
            assert request.headers["Authorization"] == "Bearer sample-token"
            return httpx.Response(200, headers={"ETag": '"abc"'}, json=[])
        raise AssertionError(request.url)

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = GitHubAppClient(AppConfig(34, 12), private_key=pem, client=http)
        try:
            await client.installation_token()
            await client.list_submission_issue_page(page=1)
            assert len([r for r in seen if r.url.path.endswith("access_tokens")]) == 1
            assert client._writes_enabled is True
        finally:
            await client.close()
            await http.aclose()
    asyncio.run(run())


def test_app_client_rejects_writes_outside_target_repository():
    private, pem = _private_key()

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(
            lambda request: httpx.Response(500)
        ))
        client = GitHubAppClient(AppConfig(34, 12), private_key=pem, client=http)
        try:
            with pytest.raises(ValueError):
                await client.request("GET", "/repos/another-owner/private-repo")
        finally:
            await client.close()
            await http.aclose()
    asyncio.run(run())


def test_public_client_uses_anonymous_public_metadata_and_reports_empty_repo():
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path == "/repos/old-owner/old-name":
            return httpx.Response(200, json={
                "id": 991, "private": False, "visibility": "public",
                "created_at": "2026-01-01T00:00:00Z",
                "owner": {"login": "new-owner", "id": 7, "type": "User"}, "name": "new-name",
                "html_url": "https://github.com/new-owner/new-name", "topics": ["python"],
                "stargazers_count": 1234, "archived": True, "pushed_at": "2026-03-01T00:00:00Z",
                "description": "é" * 510, "license": {"spdx_id": "MIT", "name": "MIT License"},
            })
        if request.url.path.endswith("/contents"):
            return httpx.Response(404, json={"message": "This repository is empty."})
        if request.url.path.endswith("/languages"):
            return httpx.Response(200, json={"Python": 1200, "TypeScript": 300})
        raise AssertionError(request.url)

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = PublicGitHubClient(client=http)
        try:
            facts = await client.repository_facts("https://github.com/old-owner/old-name")
            assert facts.repository_id == 991
            assert facts.is_empty is True
            assert facts.owner == "new-owner"
            assert facts.owner_id == 7
            assert facts.canonical_url == "https://github.com/new-owner/new-name"
            assert facts.verified_submitted_url == "https://github.com/old-owner/old-name"
            assert facts.languages == ("Python", "TypeScript")
            assert facts.language_bytes == {"Python": 1200, "TypeScript": 300}
            assert facts.stargazers_count == 1234 and facts.archived is True
            assert facts.pushed_at.isoformat() == "2026-03-01T00:00:00+00:00"
            assert facts.description == "é" * 500
            assert facts.license_spdx == "MIT" and facts.license_name == "MIT License"
            assert all("Authorization" not in request.headers for request in requests)
        finally:
            await client.close()
            await http.aclose()
    asyncio.run(run())


def test_public_client_authenticates_public_reads_with_installation_token():
    requests = []
    secret = "ghs-test-installation-token"

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={
            "id": 991, "private": False, "visibility": "public",
            "created_at": "2026-01-01T00:00:00Z",
            "owner": {"login": "example", "id": 7, "type": "User"}, "name": "project",
            "html_url": "https://github.com/example/project", "topics": ["python"],
        })

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = PublicGitHubClient(client=http, token=secret)
        try:
            facts = await client.repository_facts("https://github.com/example/project")
            assert facts.repository_id == 991
            assert len(requests) == 3
            assert all(request.headers["Authorization"] == f"Bearer {secret}" for request in requests)
        finally:
            await http.aclose()
    asyncio.run(run())


def test_public_client_can_skip_contents_lookup_for_existing_catalog_metadata():
    requests = []

    def handler(request):
        requests.append(request.url.path)
        if request.url.path.endswith("/languages"):
            return httpx.Response(200, json={"Python": 100})
        return httpx.Response(200, json={
            "id": 991, "private": False, "visibility": "public", "size": 1,
            "created_at": "2026-01-01T00:00:00Z", "pushed_at": "2026-01-02T00:00:00Z",
            "owner": {"login": "example", "id": 7, "type": "User"}, "name": "project",
            "html_url": "https://github.com/example/project", "topics": ["python"],
            "stargazers_count": 4,
        })

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = PublicGitHubClient(client=http)
        try:
            facts = await client.repository_facts("https://github.com/example/project", check_contents=False)
            assert facts.repository_id == 991 and facts.is_empty is False
            assert facts.stargazers_count == 4 and facts.language_bytes == {"Python": 100}
            assert all(not path.endswith("/contents") for path in requests)
            assert len(requests) == 2
        finally:
            await http.aclose()
    asyncio.run(run())


def test_public_client_pauses_after_retry_after_rate_limit():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "120"}, json={"message": "secondary rate limit"})

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = PublicGitHubClient(client=http)
        try:
            with pytest.raises(GitHubAPIError) as first:
                await client.repository_facts("https://github.com/example/project")
            assert first.value.retry_at is not None
            with pytest.raises(GitHubAPIError) as second:
                await client.repository_facts("https://github.com/example/project")
            assert second.value.status_code == 429
            assert len(calls) == 1
        finally:
            await http.aclose()
    asyncio.run(run())


def test_universe_deployment_verification_matches_public_page_and_manifest():
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("universe.html"):
            return httpx.Response(200, text='<script src="universe/universe.js"></script>')
        if request.url.path.endswith("manifest.json"):
            return httpx.Response(200, json={"projectCount": 3, "catalogVersion": "2026-12-12T00:00:00Z"})
        raise AssertionError(request.url)

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = PublicGitHubClient(client=http)
        try:
            verified = await client.verify_universe_deployment({
                "projectCount": 3, "catalogVersion": "2026-12-12T00:00:00Z",
            }, timeout_seconds=0)
            assert verified is True
            assert len(requests) == 2
        finally:
            await client.close()
            await http.aclose()
    asyncio.run(run())

import asyncio
import base64
import json
from hashlib import sha1
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from application.github_app import API_BASE, APP_REPOSITORY, AppConfig, GitHubAPIError, GitHubAppClient


def test_moderation_comment_is_reconciled_by_marker_before_retry():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()
    digest = "a" * 64
    comments = []
    writes = []

    def handler(request):
        if request.url.path.endswith("/access_tokens"):
            return httpx.Response(201, json={
                "token": "test-token",
                "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                "permissions": {"metadata": "read", "issues": "write", "contents": "write"},
                "repositories": [{"full_name": APP_REPOSITORY}],
            })
        if request.method == "GET" and request.url.path.endswith("/comments"):
            return httpx.Response(200, json=comments)
        if request.method == "POST" and request.url.path.endswith("/comments"):
            writes.append(request)
            body = json.loads(request.content)["body"]
            comment = {"id": 88, "html_url": "https://github.com/example/comment", "body": body,
                       "user": {"type": "Bot", "login": "aip[bot]"}}
            comments.append(comment)
            return httpx.Response(201, json=comment)
        raise AssertionError((request.method, request.url))

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = GitHubAppClient(AppConfig(34, 12), private_key=pem, client=http)
        try:
            first = await client.ensure_issue_comment(123, idempotency_key=digest, body="Decision posted")
            second = await client.ensure_issue_comment(123, idempotency_key=digest, body="Decision posted")
            assert first == {"created": True, "id": 88, "html_url": "https://github.com/example/comment"}
            assert second["created"] is False and second["id"] == 88
            assert len(writes) == 1
            assert f"<!-- aip-moderation:123:{digest} -->" in comments[0]["body"]
        finally:
            await client.close()
            await http.aclose()

    asyncio.run(run())


@pytest.mark.parametrize("already_present", [True, False])
def test_label_is_added_without_removing_existing_issue_labels(already_present):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()
    writes = []
    labels = [{"name": "submission"}]
    if already_present:
        labels.append({"name": "accepted"})

    def handler(request):
        if request.url.path.endswith("/access_tokens"):
            return httpx.Response(201, json={
                "token": "test-token",
                "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                "permissions": {"metadata": "read", "issues": "write", "contents": "write"},
                "repositories": [{"full_name": APP_REPOSITORY}],
            })
        if request.method == "GET" and request.url.path.endswith("/issues/10"):
            return httpx.Response(200, json={"labels": labels})
        if request.method == "POST" and request.url.path.endswith("/labels"):
            writes.append(json.loads(request.content))
            return httpx.Response(200, json=labels + [{"name": "accepted"}])
        raise AssertionError((request.method, request.url))

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = GitHubAppClient(AppConfig(34, 12), private_key=pem, client=http)
        try:
            result = await client.ensure_issue_label(10, "accepted")
            assert result["added"] is (not already_present)
            assert writes == ([] if already_present else [{"labels": ["accepted"]}])
        finally:
            await client.close()
            await http.aclose()

    asyncio.run(run())


def test_workflow_label_is_created_before_it_is_applied_to_an_issue():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()
    events = []

    def handler(request):
        path = request.url.path
        if path.endswith("/access_tokens"):
            return httpx.Response(201, json={
                "token": "test-token",
                "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                "permissions": {"metadata": "read", "issues": "write", "contents": "write"},
                "repositories": [{"full_name": APP_REPOSITORY}],
            })
        if request.method == "GET" and path.endswith("/labels/aip:accepted"):
            events.append("label-missing")
            return httpx.Response(404, json={"message": "Not Found"})
        if request.method == "POST" and path.endswith("/labels"):
            payload = json.loads(request.content)
            if "labels" not in payload:
                events.append("create-repository-label")
                assert payload["name"] == "aip:accepted"
                return httpx.Response(201, json={"id": 88, **payload})
            events.append("apply-issue-label")
            return httpx.Response(200, json=[{"name": "submission"}, {"name": "aip:accepted"}])
        if request.method == "GET" and path.endswith("/issues/10"):
            return httpx.Response(200, json={"labels": [{"name": "submission"}]})
        raise AssertionError((request.method, request.url))

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = GitHubAppClient(AppConfig(34, 12), private_key=pem, client=http)
        try:
            result = await client.ensure_issue_label(10, "aip:accepted")
            assert result["added"] is True
            assert events == ["label-missing", "create-repository-label", "apply-issue-label"]
        finally:
            await client.close()
            await http.aclose()

    asyncio.run(run())


def test_issue_close_reconciles_already_closed_issue_without_patch():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()
    writes = []

    def handler(request):
        if request.url.path.endswith("/access_tokens"):
            return httpx.Response(201, json={
                "token": "test-token",
                "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                "permissions": {"metadata": "read", "issues": "write", "contents": "write"},
                "repositories": [{"full_name": APP_REPOSITORY}],
            })
        if request.method == "GET":
            return httpx.Response(200, json={"state": "closed", "state_reason": "completed"})
        writes.append(request)
        return httpx.Response(200, json={"state": "closed", "state_reason": "completed"})

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = GitHubAppClient(AppConfig(34, 12), private_key=pem, client=http)
        try:
            result = await client.ensure_issue_closed(10, reason="completed")
            assert result == {"closed": False, "state_reason": "completed"}
            assert writes == []
        finally:
            await client.close()
            await http.aclose()

    asyncio.run(run())


def test_failed_mutation_is_not_blindly_retried():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()
    writes = []

    def handler(request):
        if request.url.path.endswith("/access_tokens"):
            return httpx.Response(201, json={
                "token": "test-token",
                "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                "permissions": {"metadata": "read", "issues": "write", "contents": "write"},
                "repositories": [{"full_name": APP_REPOSITORY}],
            })
        writes.append(request)
        return httpx.Response(503, json={"message": "uncertain server result"})

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = GitHubAppClient(AppConfig(34, 12), private_key=pem, client=http)
        try:
            with pytest.raises(GitHubAPIError) as error:
                await client.request(
                    "POST", f"/repos/{APP_REPOSITORY}/issues/10/comments",
                    write=True, json={"body": "one attempt"},
                )
            assert error.value.status_code == 503
            assert len(writes) == 1
        finally:
            await client.close()
            await http.aclose()

    asyncio.run(run())


def test_catalog_files_publish_in_one_fast_forward_commit_and_reconcile_retry():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()
    content = '{"projects": []}\n'
    blob_sha = sha1(b"blob " + str(len(content.encode())).encode() + b"\0" + content.encode()).hexdigest()
    head_sha = "a" * 40
    commit_sha = "b" * 40
    tree_sha = "c" * 40
    ref_sha = head_sha
    write_methods = []
    pre_ref_checks = []

    def handler(request):
        nonlocal ref_sha
        path = request.url.path
        if path.endswith("/access_tokens"):
            return httpx.Response(201, json={
                "token": "test-token",
                "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                "permissions": {"metadata": "read", "issues": "write", "contents": "write"},
                "repositories": [{"full_name": APP_REPOSITORY}],
            })
        if path.endswith("/git/ref/heads/main") and request.method == "GET":
            return httpx.Response(200, json={"object": {"sha": ref_sha}})
        if path.endswith("/git/commits/" + head_sha) and request.method == "GET":
            return httpx.Response(200, json={"tree": {"sha": "d" * 40}})
        if path.endswith("/git/commits/" + commit_sha) and request.method == "GET":
            return httpx.Response(200, json={"tree": {"sha": tree_sha}})
        if path.endswith("/git/trees/" + "d" * 40) and request.method == "GET":
            return httpx.Response(200, json={"truncated": False, "tree": []})
        if path.endswith("/git/trees/" + tree_sha) and request.method == "GET":
            return httpx.Response(200, json={
                "truncated": False, "tree": [{"path": "data/catalog/projects.json", "type": "blob", "sha": blob_sha, "size": len(content.encode())}],
            })
        if path.endswith("/git/trees") and request.method == "POST":
            write_methods.append((request.method, request.url.path))
            payload = json.loads(request.content)
            assert payload["base_tree"] == "d" * 40
            assert payload["tree"] == [{
                "path": "data/catalog/projects.json", "mode": "100644", "type": "blob", "content": content,
            }]
            return httpx.Response(201, json={"sha": tree_sha})
        if path.endswith("/git/commits") and request.method == "POST":
            write_methods.append((request.method, request.url.path))
            assert json.loads(request.content)["parents"] == [head_sha]
            return httpx.Response(201, json={"sha": commit_sha, "tree": {"sha": tree_sha}})
        if path.endswith("/git/refs/heads/main") and request.method == "PATCH":
            assert pre_ref_checks == ["checked"]
            write_methods.append((request.method, request.url.path))
            payload = json.loads(request.content)
            assert payload == {"sha": commit_sha, "force": False}
            ref_sha = commit_sha
            return httpx.Response(200, json={"object": {"sha": commit_sha}})
        raise AssertionError((request.method, request.url))

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = GitHubAppClient(AppConfig(34, 12), private_key=pem, client=http)
        try:
            async def ownership_guard():
                pre_ref_checks.append("checked")

            first = await client.publish_catalog_files(
                {"data/catalog/projects.json": content}, issue_number=12,
                before_ref_update=ownership_guard,
            )
            second = await client.publish_catalog_files(
                {"data/catalog/projects.json": content}, issue_number=12,
            )
            assert first == {
                "created": True, "commit_sha": commit_sha, "changed_paths": ["data/catalog/projects.json"],
                "repository_bytes": len(content.encode()),
            }
            assert second == {"created": False, "commit_sha": commit_sha, "changed_paths": [],
                              "repository_bytes": len(content.encode())}
            assert [method for method, _ in write_methods].count("PATCH") == 1
            assert [method for method, _ in write_methods].count("POST") == 2
        finally:
            await client.close()
            await http.aclose()

    asyncio.run(run())


def test_catalog_publisher_rejects_paths_outside_the_publication_allowlist():
    with pytest.raises(ValueError, match="allowlist"):
        GitHubAppClient._validate_catalog_files({"../../README.md": "do not overwrite"})
    with pytest.raises(ValueError, match="allowlist"):
        GitHubAppClient._validate_catalog_files({"docs/private-notes.md": "not publishable"})
    assert GitHubAppClient._validate_catalog_files({
        "docs/PROJECT_UNIVERSE.md": "public implementation notes",
        "docs/AIP_SEARCH_ENGINE_1.5.0.md": "public search status",
    }) == {
        "docs/AIP_SEARCH_ENGINE_1.5.0.md": "public search status",
        "docs/PROJECT_UNIVERSE.md": "public implementation notes",
    }


def test_read_public_catalog_decodes_and_validates_repository_identity():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()
    catalog = {"schema_version": 1, "projects": [{"repository_id": 99, "name": "AIP fixture"}]}
    encoded = base64.b64encode(json.dumps(catalog).encode()).decode()

    def handler(request):
        if request.url.path.endswith("/access_tokens"):
            return httpx.Response(201, json={
                "token": "test-token",
                "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                "permissions": {"metadata": "read", "issues": "write", "contents": "write"},
                "repositories": [{"full_name": APP_REPOSITORY}],
            })
        assert request.url.params["ref"] == "main"
        return httpx.Response(200, json={"encoding": "base64", "content": encoded})

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = GitHubAppClient(AppConfig(34, 12), private_key=pem, client=http)
        try:
            assert await client.read_public_catalog() == catalog
        finally:
            await client.close()
            await http.aclose()

    asyncio.run(run())


def test_read_public_catalog_fetches_git_blob_when_contents_api_omits_large_content():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()
    catalog = {"schema_version": 1, "projects": [{"repository_id": 99, "name": "AIP fixture"}]}
    payload = json.dumps(catalog, separators=(",", ":")).encode()
    blob_sha = sha1(b"blob " + str(len(payload)).encode("ascii") + b"\0" + payload).hexdigest()
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/access_tokens"):
            return httpx.Response(201, json={
                "token": "test-token",
                "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                "permissions": {"metadata": "read", "issues": "write", "contents": "write"},
                "repositories": [{"full_name": APP_REPOSITORY}],
            })
        if request.url.path.endswith("/contents/data/catalog/projects.json"):
            return httpx.Response(200, json={"encoding": "none", "content": "", "size": len(payload), "sha": blob_sha})
        if request.url.path.endswith(f"/git/blobs/{blob_sha}"):
            return httpx.Response(200, json={
                "encoding": "base64", "content": base64.encodebytes(payload).decode(),
                "size": len(payload), "sha": blob_sha,
            })
        raise AssertionError(request.url)

    async def run():
        http = httpx.AsyncClient(base_url=API_BASE, transport=httpx.MockTransport(handler))
        client = GitHubAppClient(AppConfig(34, 12), private_key=pem, client=http)
        try:
            assert await client.read_public_catalog() == catalog
            assert calls[-2:] == [
                "/repos/TPECKA180/awesome-indie-projects/contents/data/catalog/projects.json",
                f"/repos/TPECKA180/awesome-indie-projects/git/blobs/{blob_sha}",
            ]
        finally:
            await client.close()
            await http.aclose()

    asyncio.run(run())

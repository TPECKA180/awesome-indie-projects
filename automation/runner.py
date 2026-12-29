"""Run the shared AIP moderator on GitHub Actions. Never execute submitted code."""
from __future__ import annotations

import argparse
import asyncio
import base64
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import uuid
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
# Desktop status files must stay in the runner's temporary directory.
os.environ.setdefault("AIP_DATA_DIRECTORY", str(Path(tempfile.gettempdir()) / "aip-cloud-runtime"))

from application.github_app import AppConfig, GitHubAppClient, InstallationToken, APP_REPOSITORY
from application.moderation import ModerationRunner, PENDING_MESSAGE, SITE_BASE
from application.processor import SubmissionProcessor
from application.public_api import PublicGitHubClient
from application.project_records import submission_project
from application.publication import build_catalog_publication
from engine.aip.core import has_submission_marker, parse_issue_form
from engine.aip.store import CatalogStore

STATE = ROOT / "automation/accepted.json"
STATUS = ROOT / "automation/status.json"
CONFIG = ROOT / "automation/config.json"
CATALOG = ROOT / "data/catalog/projects.json"
SITE_VERSION = ROOT / "site-version.json"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def body_hash(issue):
    return hashlib.sha256(str(issue.get("body") or "").encode("utf-8")).hexdigest()


def utc_now():
    return datetime.now(timezone.utc)


class ActionsClient(GitHubAppClient):
    """Use only the repository-scoped Actions token with the existing transport."""
    comment_author_login = "github-actions[bot]"
    def __init__(self, token):
        if not token:
            raise RuntimeError("GITHUB_TOKEN is required")
        super().__init__(AppConfig(0, 0))
        self._actions_token = InstallationToken(
            token, datetime.max.replace(tzinfo=timezone.utc),
            {"contents": "write", "issues": "write", "metadata": "read"}, (APP_REPOSITORY,),
        )
        self._writes_enabled = True

    async def installation_token(self, *, force_refresh=False):
        return self._actions_token


def daily_limit(config):
    value = config.get("daily_limit", 10)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 10:
        raise ValueError("daily_limit must be an integer from 1 to 10")
    return value


def quota_used(entries, recent_issues, day):
    """Count unique completed or reserved decisions, including interrupted closes."""
    numbers = {int(e["issue"]) for e in entries if e["day"] == day}
    for issue in recent_issues:
        if "pull_request" in issue or not has_submission_marker(issue):
            continue
        labels = {str(x.get("name", "")).casefold() for x in issue.get("labels", [])}
        stamp = issue.get("closed_at") if issue.get("state") == "closed" else issue.get("updated_at")
        if labels & {"aip:accepted", "aip:rejected"} and str(stamp or "")[:10] == day:
            numbers.add(int(issue["number"]))
    return numbers


async def recent_decisions(client, day):
    result = []
    for page in range(1, 101):
        response = await client.request(
            "GET", f"/repos/{APP_REPOSITORY}/issues",
            params={"state": "all", "since": day + "T00:00:00Z", "per_page": 100, "page": page},
        )
        batch = response.json()
        result.extend(batch)
        if len(batch) < 100:
            return result
    raise RuntimeError("Daily issue history exceeds the safe pagination limit")


async def pending_comment_state(client, issue):
    number = int(issue["number"])
    for page in range(1, 11):
        response = await client.request("GET", f"/repos/{APP_REPOSITORY}/issues/{number}/comments",
                                        params={"per_page": 100, "page": page})
        comments = response.json()
        for comment in reversed(comments):
            user = comment.get("user") or {}
            if user.get("login") != "github-actions[bot]":
                continue
            text = str(comment.get("body", ""))
            match = re.search(r"<!-- aip-pending-repository:([1-9][0-9]*) -->", text)
            if not match:
                continue
            rid = int(match.group(1))
            message = PENDING_MESSAGE + f"\n\n<!-- aip-pending-repository:{rid} -->"
            key, _ = ModerationRunner._action_key(number, "comment:authorization-pending", {
                "body": message, "body_sha256": body_hash(issue),
            })
            return rid, f"<!-- aip-moderation:{number}:{key} -->" in text
        if len(comments) < 100:
            return None, False
    raise RuntimeError("Pending comment history exceeds the safe pagination limit")


def write_publication(files):
    # The existing publication validator enforces the public output allowlist.
    # Resolve each path again to prevent writes outside the checkout.
    for relative, content in files.items():
        path = (ROOT / relative).resolve()
        if not path.is_relative_to(ROOT) or path == ROOT:
            raise ValueError("Unsafe generated path")
        data = content.encode("utf-8")
        if path.is_file() and path.read_bytes() == data:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def verify_generated(files, projects):
    """Check actual search postings, map, and pages for each new listing."""
    def load(path):
        return json.loads(files[path])
    direct = load("data/catalog/direct/manifest.json")
    universe = load("data/universe/manifest.json")
    descriptor = universe["files"]["stars"]
    raw = files["data/universe/" + descriptor["path"]].encode()
    if descriptor.get("encoding") == "base64+gzip":
        raw = gzip.decompress(base64.b64decode(raw))
    star_ids = {int(s["id"]) for s in json.loads(raw)["stars"]}
    locations = {}
    for block, item in enumerate(direct["blocks"]):
        for offset, project in enumerate(load("data/catalog/direct/" + item["path"])["projects"]):
            locations[int(project["repository_id"])] = (block, offset)
    for project in projects:
        rid = int(project["repository_id"])
        if rid not in star_ids or rid not in locations or f"projects/{rid}/index.html" not in files:
            raise ValueError("Generated map, catalog or project page missing")
        developer_page = f"developers/{int(project['author_user_id'])}/index.html"
        if developer_page not in files or f"projects/{rid}/" not in files[developer_page]:
            raise ValueError("Generated developer page missing")
        location = locations[rid]
        def segment(value):
            prefix = value.casefold()[:2]
            return prefix if re.fullmatch(r"[a-z0-9]{1,2}", prefix) else "u" + "-".join(f"{ord(c):x}" for c in prefix)
        fields = [project["name"], project["description"], project["category"],
                  " ".join(project.get("github_topics", []) + project.get("topics", [])),
                  " ".join(project.get("languages", [])), (project.get("license") or {}).get("spdx_id") or ""]
        for field, value in enumerate(fields):
            tokens = [t for t in re.findall(r"[\w+#.]{2,}", str(value).casefold()) if len(t) <= 64]
            if not tokens:
                continue
            found = False
            for token in tokens:
                desc = direct.get("ranking_segments", {}).get(segment(token))
                if desc and any(tuple(row[:2]) == location and row[2 + field] > 0
                                for row in load("data/catalog/direct/" + desc["path"]).get(token, [])):
                    found = True
                    break
            if not found:
                raise ValueError("New project is missing from ranked search field " + str(field))
        facets = {"categories": [project["category"]],
                  "tags": project.get("github_topics", []) + project.get("topics", []) + project.get("languages", []),
                  "languages": project.get("languages", []),
                  "licenses": [(project.get("license") or {}).get("spdx_id") or "Unknown"]}
        for kind, values in facets.items():
            for value in values:
                key = str(value).casefold()
                desc = direct["segments"][kind].get(segment(key))
                if not desc or not any(tuple(row) == location for row in
                                       load("data/catalog/direct/" + desc["path"]).get(key, [])):
                    raise ValueError("New project is missing from " + kind + " index")


async def prepare(client, public, *, bootstrap=False):
    started = time.perf_counter()
    now = utc_now()
    config = read_json(CONFIG)
    limit = daily_limit(config)
    state = read_json(STATE)
    entries = state["entries"]
    if not config.get("enabled", False):
        return {"deploy": False, "version": read_json(SITE_VERSION)["version"]}
    catalog = read_json(CATALOG)
    projects = catalog["projects"]
    original_ids = {int(p["repository_id"]) for p in projects}
    if len(original_ids) != len(projects):
        raise ValueError("Canonical catalog contains duplicate repository IDs")
    used = quota_used(entries, await recent_decisions(client, now.date().isoformat()), now.date().isoformat())
    store = CatalogStore(Path(os.environ["AIP_DATA_DIRECTORY"]) / ("queue-" + uuid.uuid4().hex + ".sqlite3"))
    processor = SubmissionProcessor(store, client, public)
    moderator = ModerationRunner(store, processor, client)
    staged = []
    counts = {"accepted": 0, "rejected": 0, "pending": 0, "retry": 0}
    evaluation_seconds = []
    try:
        queue = sorted(await processor.list_open_issues(), key=lambda i: (i["created_at"], int(i["number"])))
        reserved = {int(e["issue"]) for e in entries}
        checked = 0
        for issue in queue:
            number = int(issue["number"])
            if number in reserved or number in used:
                continue
            previous_repository = None
            if any(str(x.get("name", "")).casefold() == "aip:authorization-pending" for x in issue.get("labels", [])):
                previous_repository, unchanged = await pending_comment_state(client, issue)
                if unchanged:
                    continue
            if len(used) >= limit or checked >= 10:
                break
            current = await client.get_issue(number)
            if current.get("state") != "open" or not has_submission_marker(current):
                continue
            if body_hash(current) != body_hash(issue):
                counts["retry"] += 1
                continue
            if not any(str(x.get("name", "")).casefold() == "submission" for x in current.get("labels", [])):
                await client.ensure_issue_label(number, "submission")
            if previous_repository is not None:
                store.record_submission(issue_id=number, user_id=int(current["user"]["id"]),
                    created_at=datetime.fromisoformat(current["created_at"].replace("Z", "+00:00")),
                    repository_id=previous_repository, body_sha256=body_hash(current))
            checked += 1
            ids = {int(p["repository_id"]) for p in projects if p.get("verification_status") != "Discovered"}
            evaluation_start = time.perf_counter()
            decision = await processor.evaluate_issue(current, now=now, published_repository_ids=ids)
            evaluation_seconds.append(time.perf_counter() - evaluation_start)
            digest = body_hash(current)
            if decision.status == "accepted":
                submission = parse_issue_form(str(current.get("body") or ""))
                ownership = store.latest_ownership_check(number)
                if not ownership or ownership["result"] != "owner_match":
                    counts["retry"] += 1
                    continue
                facts = await public.repository_facts(submission.repository_url)
                if facts.repository_id != int(ownership["repository_id"]) or facts.owner_id != int(ownership["repository_owner_id"]):
                    counts["retry"] += 1
                    continue
                author = next(a for a in store.list_authors() if int(a["user_id"]) == int(current["user"]["id"]))
                existing = next((p for p in projects if int(p["repository_id"]) == facts.repository_id), None)
                project = submission_project(submission, facts, author, now, existing)
                if existing:
                    if existing.get("verification_status") != "Discovered":
                        raise ValueError("Unexpected duplicate during staging")
                    projects[projects.index(existing)] = project
                else:
                    projects.append(project)
                entry = {"issue": number, "repository_id": facts.repository_id, "owner_id": facts.owner_id,
                         "body_sha256": digest, "day": now.date().isoformat(), "version": ""}
                staged.append((entry, project, submission.repository_url))
                entries.append(entry)
                used.add(number)
                counts["accepted"] += 1
            elif decision.status in {"rejected", "pending"}:
                fresh = await client.get_issue(number)
                if fresh.get("state") != "open" or body_hash(fresh) != digest:
                    counts["retry"] += 1
                    continue
                if decision.status == "rejected":
                    await moderator._apply_rejection(fresh, decision, digest, now)
                    used.add(number)
                else:
                    ownership = store.latest_ownership_check(number)
                    await moderator._apply_pending(fresh, decision, digest, now,
                        repository_id=int(ownership["repository_id"]) if ownership else None)
                counts[decision.status] += 1
            else:
                counts["retry"] += 1
        if staged:
            catalog["generated_at"] = now.isoformat(timespec="seconds").replace("+00:00", "Z")
            build_start = time.perf_counter()
            files = build_catalog_publication(catalog, source_root=ROOT, readme_template=(ROOT / "README.md").read_text(encoding="utf-8"),
                                              published_layout=True)
            verify_generated(files, [p for _, p, _ in staged])
            # Recheck immutable identity and the issue immediately before committing.
            for entry, project, url in staged:
                current = await client.get_issue(entry["issue"])
                if (current.get("state") != "open" or body_hash(current) != entry["body_sha256"]
                        or int(current["user"]["id"]) != entry["owner_id"]):
                    raise RuntimeError("Submission changed before publication")
                verified = await processor.verify_ownership_before_publish(
                    issue_id=entry["issue"], applicant_user_id=entry["owner_id"], repository_url=url,
                    expected_repository_id=entry["repository_id"], expected_owner_id=entry["owner_id"])
                if verified.status != "accepted":
                    raise RuntimeError("Ownership changed or could not be verified")
            version = json.loads(files["site-version.json"])["version"]
            for entry, _, _ in staged:
                entry["version"] = version
            write_publication(files)
            write_json(STATE, state)
            build_seconds = round(time.perf_counter() - build_start, 3)
            site_bytes = sum(len(v.encode("utf-8")) for k, v in files.items() if not k.startswith(("docs/", "README")))
        else:
            version = read_json(SITE_VERSION)["version"]
            build_seconds = 0
            site_bytes = None
        pending_deploy = False
        review_required = 0
        for entry in entries:
            if entry.get("completed"):
                continue
            issue = await client.get_issue(int(entry["issue"]))
            if issue.get("state") == "open":
                if body_hash(issue) == entry["body_sha256"] and int(issue["user"]["id"]) == int(entry["owner_id"]):
                    pending_deploy = True
                else:
                    review_required += 1
        status = {"schema_version": 1, "checked_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
                  "status": "prepared" if pending_deploy else "review_required" if review_required else "checked",
                  "daily_limit": limit, "decisions_today": len(used), "this_run": counts,
                  "open_submissions": max(0, len(queue) - counts["rejected"]), "review_required": review_required,
                  "site_version": version, "build_seconds": build_seconds, "generated_site_bytes": site_bytes,
                  "evaluations": len(evaluation_seconds),
                  "evaluation_seconds_total": round(sum(evaluation_seconds), 3),
                  "evaluation_seconds_max": round(max(evaluation_seconds, default=0), 3),
                  "prepare_seconds": round(time.perf_counter() - started, 3),
                  "prepared_at": utc_now().isoformat(timespec="seconds").replace("+00:00", "Z"),
                  "run_url": os.environ.get("GITHUB_SERVER_URL", "https://github.com") + "/" +
                             os.environ.get("GITHUB_REPOSITORY", APP_REPOSITORY) + "/actions/runs/" +
                             os.environ.get("GITHUB_RUN_ID", "local")}
        write_json(STATUS, status)
        return {"deploy": bool(staged or pending_deploy or bootstrap), "version": version}
    finally:
        await processor.close()


async def finalize(client, public, expected_version):
    import httpx
    from application.project_records import acceptance_message
    if read_json(SITE_VERSION)["version"] != expected_version:
        raise RuntimeError("The main branch changed after deployment was prepared")
    state = read_json(STATE)
    projects = {int(p["repository_id"]): p for p in read_json(CATALOG)["projects"]}
    open_entries = []
    for entry in state["entries"]:
        if entry.get("completed"):
            continue
        issue = await client.get_issue(int(entry["issue"]))
        if issue.get("state") == "open":
            open_entries.append((entry, issue))
        else:
            entry["completed"] = True
    # A Pages deployment may lag the branch. Verify the actual public version and pages.
    deadline = time.monotonic() + 300
    delay = 2
    async with httpx.AsyncClient(timeout=15, follow_redirects=True, headers={"Cache-Control": "no-cache"}) as web:
        async def live_file(relative, digest):
            response = await web.get(SITE_BASE + relative, params={"probe": uuid.uuid4().hex})
            response.raise_for_status()
            if hashlib.sha256(response.content).hexdigest() != digest:
                raise RuntimeError("Public Pages file differs from the verified build: " + relative)
            return response.content

        while True:
            try:
                response = await web.get(SITE_BASE + "site-version.json", params={"probe": uuid.uuid4().hex})
                response.raise_for_status()
                if response.json().get("version") == expected_version:
                    break
            except (httpx.HTTPError, ValueError):
                pass
            if time.monotonic() + delay >= deadline:
                raise RuntimeError("Pages has not deployed the expected version; retry next run")
            await asyncio.sleep(delay)
            delay = min(delay * 2, 20)
        direct_path = "data/catalog/direct/manifest.json"
        map_path = "data/universe/manifest.json"
        direct = json.loads(await live_file(direct_path, hashlib.sha256((ROOT / direct_path).read_bytes()).hexdigest()))
        universe = json.loads(await live_file(map_path, hashlib.sha256((ROOT / map_path).read_bytes()).hexdigest()))
        star_ids = set()
        if open_entries:
            descriptor = universe["files"]["stars"]
            payload = await live_file("data/universe/" + descriptor["path"], descriptor["sha256"])
            if descriptor.get("encoding") == "base64+gzip":
                payload = gzip.decompress(base64.b64decode(payload, validate=True))
            star_ids = {int(star["id"]) for star in json.loads(payload)["stars"]}
        locations = {rid: divmod(index, direct["block_size"])
                     for index, rid in enumerate(sorted(projects))}
        for entry, issue in open_entries:
            rid = int(entry["repository_id"])
            project = projects.get(rid)
            if not project or project.get("verification_status") != "Owner Verified":
                raise RuntimeError("Published ownership record is missing")
            if body_hash(issue) != entry["body_sha256"] or int(issue["user"]["id"]) != int(entry["owner_id"]):
                entry["review_required"] = True
                continue
            entry.pop("review_required", None)
            if rid not in star_ids or rid not in locations:
                raise RuntimeError("Published project is missing from the public map")
            block, offset = locations[rid]
            descriptor = direct["blocks"][block]
            block_data = json.loads(await live_file("data/catalog/direct/" + descriptor["path"], descriptor["sha256"]))
            if int(block_data["projects"][offset]["repository_id"]) != rid:
                raise RuntimeError("Published search record does not match the project")
            tokens = [t for t in re.findall(r"[\w+#.]{2,}", project["name"].casefold()) if len(t) <= 64]
            searchable = False
            for token in tokens:
                prefix = token[:2]
                segment = prefix if re.fullmatch(r"[a-z0-9]{1,2}", prefix) else "u" + "-".join(f"{ord(c):x}" for c in prefix)
                descriptor = direct.get("ranking_segments", {}).get(segment)
                if descriptor:
                    postings = json.loads(await live_file("data/catalog/direct/" + descriptor["path"], descriptor["sha256"]))
                    if any(row[:2] == [block, offset] and row[2] > 0 for row in postings.get(token, [])):
                        searchable = True
                        break
            if not searchable:
                raise RuntimeError("Published project is missing from public ranked search")
            developer = await web.get(SITE_BASE + f"developers/{int(project['author_user_id'])}/",
                                      params={"probe": uuid.uuid4().hex})
            developer.raise_for_status()
            if f"projects/{rid}/" not in developer.text:
                raise RuntimeError("Published developer page is missing the project")
            page = await web.get(SITE_BASE + f"projects/{rid}/", params={"probe": uuid.uuid4().hex})
            page.raise_for_status()
            if project["url"].casefold() not in page.text.casefold():
                raise RuntimeError("Published project page does not match the repository")
            message = acceptance_message(project, SITE_BASE)
            key, _ = ModerationRunner._action_key(int(entry["issue"]), "comment:accepted",
                                                   {"body": message, "body_sha256": entry["body_sha256"]})
            await client.ensure_issue_comment(int(entry["issue"]), idempotency_key=key, body=message)
            await client.ensure_issue_label(int(entry["issue"]), "aip:accepted")
            await client.ensure_issue_closed(int(entry["issue"]), reason="completed")
            entry["completed"] = True
    write_json(STATE, state)
    status = read_json(STATUS)
    remaining = 0
    for page in range(1, 101):
        issues, _, _ = await client.list_submission_issue_page(page=page)
        remaining += sum("pull_request" not in issue and has_submission_marker(issue) for issue in issues)
        if len(issues) < 100:
            break
    else:
        raise RuntimeError("Open submission count exceeded the safe pagination limit")
    status["open_submissions"] = remaining
    status.update(status="review_required" if any(e.get("review_required") and not e.get("completed")
                  for e in state["entries"]) else "published", deployed_version=expected_version,
                  publication_verified_at=utc_now().isoformat(timespec="seconds").replace("+00:00", "Z"))
    if status.get("prepared_at"):
        prepared = datetime.fromisoformat(status["prepared_at"].replace("Z", "+00:00"))
        status["deployment_and_verification_seconds"] = round((utc_now() - prepared).total_seconds(), 3)
    write_json(STATUS, status)


SITE_ROOTS = ("projects/", "developers/", "categories/", "topics/", "badges/", "universe/",
              "data/catalog/", "data/universe/")
SITE_FILES = {"index.html", "catalog.html", "developers.html", "rules.html", "universe.html",
              "projects.json", "developers.json", "site-version.json", "site-update.js", "site-ui.js",
              "catalog_engine.js", "style.css", "robots.txt", "llms.txt", "feed.xml", "social-card.svg",
              ".nojekyll", "catalog-pointer.json", "googlef60a21260a2901bd.html"}


def pack(destination):
    destination = Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(ROOT):
        raise ValueError("Artifact destination must be a new directory outside the checkout")
    destination.mkdir(parents=True)
    candidates = [ROOT / name for name in SITE_FILES]
    candidates.extend(ROOT.glob("sitemap*.xml"))
    for prefix in SITE_ROOTS:
        directory = ROOT / prefix
        if directory.is_dir():
            candidates.extend(directory.rglob("*"))
    for path in candidates:
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            continue
        relative = path.relative_to(ROOT).as_posix()
        if relative == "data/catalog/shards/README.md":
            continue
        if path.suffix.lower() not in {".html", ".json", ".b64", ".css", ".js", ".svg", ".xml", ".txt"} and relative != ".nojekyll":
            raise ValueError("Unexpected file in site artifact: " + relative)
        if relative in SITE_FILES or re.fullmatch(r"sitemap(?:-[0-9]+)?\.xml", relative) or relative.startswith(SITE_ROOTS):
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)


async def run(args):
    if args.command == "pack":
        pack(args.destination)
        return
    token = os.environ.get("GITHUB_TOKEN", "")
    client = ActionsClient(token)
    public = PublicGitHubClient(token=token)
    try:
        if args.command == "prepare":
            result = await prepare(client, public, bootstrap=args.bootstrap)
            if os.environ.get("GITHUB_OUTPUT"):
                with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                    output.write(f"deploy={str(result['deploy']).lower()}\nversion={result['version']}\n")
            print(json.dumps(result))
        elif args.command == "finalize":
            await finalize(client, public, args.version)
    finally:
        await public.close()
        await client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare").add_argument("--bootstrap", action="store_true")
    commands.add_parser("finalize").add_argument("--version", required=True)
    commands.add_parser("pack").add_argument("destination")
    asyncio.run(run(parser.parse_args()))

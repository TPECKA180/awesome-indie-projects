"""Shared, verified submission records for desktop and hosted publication."""
from datetime import datetime, timezone


def submission_project(submission, facts, author, added_at: datetime, existing=None):
    if facts.owner_type.casefold() != "user" or int(facts.owner_id or 0) != int(author["user_id"]):
        raise ValueError("A verified personal owner is required")
    project = {
        "repository_id": facts.repository_id,
        "name": submission.project_name,
        "url": facts.canonical_url or f"https://github.com/{facts.owner}/{facts.name}",
        "description": submission.description,
        "github_description": "",
        "category": submission.category,
        "topics": sorted(set(submission.topics)),
        "github_topics": sorted(set(facts.topics), key=str.casefold),
        "languages": list(facts.languages),
        "license": {"spdx_id": facts.license_spdx, "name": facts.license_name},
        "status": "active",
        "added_at": added_at.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "author_user_id": int(author["user_id"]),
        "author_login": str(author["login"]),
        "author_profile_url": str(author["profile_url"]),
        "verification_status": "Owner Verified",
    }
    if getattr(facts, "stargazers_count", None) is not None:
        project["stargazers_count"] = facts.stargazers_count
    if getattr(facts, "language_bytes", None) is not None:
        project["language_bytes"] = facts.language_bytes
    if getattr(facts, "archived", None) is not None:
        project["archived"] = facts.archived
    if getattr(facts, "pushed_at", None) is not None:
        project["pushed_at"] = facts.pushed_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if existing and existing.get("verification_status") == "Discovered":
        project["provenance"] = existing.get("provenance", {})
    return project


def acceptance_message(project, site_base):
    return (
        "Thank you for submitting your project to Awesome Indie Projects!\n\n"
        "Your project passed AIP's deterministic checks and is available in the catalog.\n\n"
        f"Project: {project['name']}\n\nRepository: {project['url']}\n\n"
        f"Catalog page: {site_base.rstrip('/')}/projects/{int(project['repository_id'])}/\n\n"
        + ("Ownership: Owner Verified.\n\n" if project.get("verification_status") == "Owner Verified" else "")
        + "If you find AIP useful, please consider starring "
        "[the catalog repository](https://github.com/TPECKA180/awesome-indie-projects). "
        "It helps independent developers discover the catalog.\n\n— AIP Algorithmic Brain (automated response)"
    )

"""Build the AIP static website from the canonical catalog JSON."""
from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://tpecka180.github.io/awesome-indie-projects/"
CATALOG = ROOT / "data/catalog/projects.json"
CATEGORIES = ROOT / "data/taxonomy/categories.json"


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def slug(value: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", value.casefold())).strip("-") or "other"


def main(
    *, output_root: Path | None = None, source_root: Path | None = None,
    catalog_data: dict[str, object] | None = None, base_url: str | None = None,
) -> dict[str, object]:
    output_root = Path(output_root) if output_root is not None else ROOT
    output_root.mkdir(parents=True, exist_ok=True)
    source_root = Path(source_root) if source_root is not None else None
    root = output_root
    base = base_url or BASE
    catalog_path = source_root / "data/catalog/projects.json" if source_root is not None else CATALOG
    categories_path = source_root / "data/taxonomy/categories.json" if source_root is not None else CATEGORIES
    catalog = catalog_data if catalog_data is not None else json.loads(catalog_path.read_text(encoding="utf-8"))
    categories = json.loads(categories_path.read_text(encoding="utf-8"))["categories"]
    projects = sorted(catalog.get("projects", []), key=lambda p: (p.get("name", "").casefold(), p.get("repository_id", 0)))
    count = len(projects)
    catalog_generated = catalog.get("generated_at")
    if catalog_generated:
        parsed_generated = datetime.fromisoformat(str(catalog_generated).replace("Z", "+00:00"))
        if parsed_generated.tzinfo is None:
            raise ValueError("Catalog generated_at must include a timezone")
        generated = parsed_generated.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    else:
        generated = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    category_list = "\n".join(
        f'<li><a href="categories/{slug(category)}/index.html">{esc(category)}</a></li>'
        for category in categories
    )
    project_paths: list[str] = []
    project_page_by_id: dict[int, str] = {}
    developers: dict[int, dict[str, object]] = {}
    for project in projects:
        author_id = project.get("author_user_id")
        if author_id is None:
            continue
        key = int(author_id)
        entry = developers.setdefault(key, {
            "user_id": key,
            "login": project.get("author_login") or "unknown",
            "profile_url": project.get("author_profile_url") or "",
            "projects": [],
        })
        if project.get("author_login"):
            entry["login"] = project["author_login"]
        if project.get("author_profile_url"):
            entry["profile_url"] = project["author_profile_url"]
        entry["projects"].append(project)

    for project in projects:
        repository_id = int(project["repository_id"])
        project_path = f"projects/{repository_id}/index.html"
        project_page_by_id[repository_id] = f"projects/{repository_id}/"
        project_paths.append(base + project_page_by_id[repository_id])
        author_id = project.get("author_user_id")
        author_link = (
            f'<p>Developer: <a href="../../developers/{int(author_id)}/">{esc(project.get("author_login") or "GitHub developer")}</a></p>'
            if author_id is not None else ""
        )
        badge_markdown = (
            f'[![Listed in AIP]({base}badges/{repository_id}.svg)]({base}{project_page_by_id[repository_id]})'
        )
        project_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(project.get("name", "Project"))} — Awesome Indie Projects</title><meta name="description" content="{esc(project.get("description", ""))}">
<link rel="canonical" href="{base}{project_page_by_id[repository_id]}"><link rel="stylesheet" href="../../style.css"></head>
<body><header><nav><a class="brand" href="../../">AIP</a><a href="../../catalog.html">Catalog</a><a href="../../rules.html">Rules</a></nav></header>
<main><p class="eyebrow">{esc(project.get("category", "Unclassified"))}</p><h1>{esc(project.get("name", "Unnamed project"))}</h1>
<p class="lead">{esc(project.get("description", ""))}</p><p><a class="button primary" href="{esc(project.get("url", ""))}">Visit GitHub repository</a></p>
<h2>Topics</h2><ul>{''.join(f'<li>{esc(topic)}</li>' for topic in project.get("topics", []))}</ul>
{author_link}
<p class="small">Optional README badge: <code>{esc(badge_markdown)}</code></p>
<p class="small">Listed {esc(project.get("added_at", ""))}. Metadata is provided for discovery; source code and assets belong to their authors.</p></main>
<footer><a href="../../catalog.html">All projects</a><a href="https://github.com/TPECKA180/awesome-indie-projects">AIP source</a></footer></body></html>"""
        target = root / project_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(project_html, encoding="utf-8", newline="\n")
        badge = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="184" height="28" role="img" '
            'aria-label="Listed in Awesome Indie Projects"><rect width="184" height="28" rx="5" fill="#171c18"/>'
            '<path d="M12 19V9h5c3 0 5 2 5 5s-2 5-5 5h-5" fill="none" stroke="#a4f07a" stroke-width="2"/>'
            '<text x="30" y="18" fill="#eef2ec" font-family="Arial,sans-serif" font-size="11">'
            'LISTED IN AIP</text></svg>\n'
        )
        badge_path = root / f"badges/{repository_id}.svg"
        badge_path.parent.mkdir(parents=True, exist_ok=True)
        badge_path.write_text(badge, encoding="utf-8", newline="\n")

    developer_paths: list[str] = []
    public_developers = []
    for author_id, developer in sorted(developers.items(), key=lambda pair: str(pair[1]["login"]).casefold()):
        author_projects = sorted(developer["projects"], key=lambda p: (str(p.get("name", "")).casefold(), int(p["repository_id"])))
        categories_for_author = sorted({str(p.get("category", "Unclassified")) for p in author_projects})
        topics_for_author = sorted({str(topic) for p in author_projects for topic in p.get("topics", [])})
        first_listed = min(str(p.get("added_at", "")) for p in author_projects)
        login = str(developer.get("login", "unknown"))
        profile_url = str(developer.get("profile_url", ""))
        developer_paths.append(base + f"developers/{author_id}/")
        public_developers.append({
            "user_id": author_id, "login": login, "profile_url": profile_url,
            "project_count": len(author_projects), "categories": categories_for_author,
            "topics": topics_for_author, "first_listed_at": first_listed,
            "projects": [{
                "repository_id": int(p["repository_id"]), "name": p.get("name", ""),
                "url": p.get("url", ""), "category": p.get("category", ""),
                "topics": p.get("topics", []), "added_at": p.get("added_at", ""),
            "badge_markdown": f'[![Listed in AIP]({base}badges/{int(p["repository_id"])}.svg)]({base}projects/{int(p["repository_id"])}/)',
            } for p in author_projects],
        })
        author_rows = "\n".join(
            f'<li><a href="../../projects/{int(p["repository_id"])}/">{esc(p.get("name", ""))}</a>'
            f' <span>— {esc(p.get("category", "Unclassified"))}</span>'
            f'<p>{esc(p.get("description", ""))}</p></li>' for p in author_projects
        )
        developer_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(login)} — AIP Developers</title><meta name="description" content="{len(author_projects)} published independent software project(s) by {esc(login)}.">
<link rel="canonical" href="{base}developers/{author_id}/"><link rel="stylesheet" href="../../style.css"></head>
<body><header><nav><a class="brand" href="../../">AIP</a><a href="../../catalog.html">Catalog</a><a href="../../developers.html">Developers</a></nav></header>
<main><p class="eyebrow">INDEPENDENT DEVELOPER</p><h1>{esc(login)}</h1>
<p><a class="button" href="{esc(profile_url)}">GitHub profile</a></p>
<section class="stats"><div><strong>{len(author_projects)}</strong><span>published projects</span></div>
<div><strong>{esc(first_listed[:10])}</strong><span>first listed in AIP</span></div></section>
<h2>Categories</h2><ul>{''.join(f'<li>{esc(c)}</li>' for c in categories_for_author)}</ul>
<h2>Topics</h2><ul>{''.join(f'<li>{esc(t)}</li>' for t in topics_for_author)}</ul>
<h2>Projects</h2><ul class="project-list">{author_rows}</ul></main>
<footer><a href="../../developers.html">All developers</a><a href="../../catalog.html">All projects</a></footer></body></html>"""
        target = root / f"developers/{author_id}/index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(developer_html, encoding="utf-8", newline="\n")

    developers_rows = "\n".join(
        f'<li><a href="developers/{int(d["user_id"])}/">{esc(d["login"])}</a>'
        f' <span>— {d["project_count"]} project(s)</span></li>' for d in public_developers
    ) or '<li class="empty">No developers have published projects yet.</li>'
    developers_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Developers — Awesome Indie Projects</title><meta name="description" content="Independent developers with projects in the AIP catalog.">
<link rel="canonical" href="{base}developers.html"><link rel="stylesheet" href="style.css"></head>
<body><header><nav><a class="brand" href="./">AIP</a><a href="catalog.html">Catalog</a><a href="developers.html">Developers</a></nav></header>
<main><p class="eyebrow">THE PEOPLE BEHIND THE PROJECTS</p><h1>Developers</h1><ul class="project-list">{developers_rows}</ul></main>
<footer><a href="./">Home</a><a href="developers.json">Public developer data</a></footer></body></html>"""
    (root / "developers.html").write_text(developers_html, encoding="utf-8", newline="\n")
    (root / "developers.json").write_text(json.dumps(public_developers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    category_paths: list[str] = []
    for category in categories:
        category_slug = slug(category)
        matching = [p for p in projects if p.get("category") == category]
        entries = "\n".join(
            f'<li><a href="../../{project_page_by_id[int(p["repository_id"])]}">{esc(p.get("name", ""))}</a>'
            f'<p>{esc(p.get("description", ""))}</p></li>' for p in matching
        ) or '<li class="empty">No projects in this category yet.</li>'
        category_path = f"categories/{category_slug}/index.html"
        category_paths.append(base + f"categories/{category_slug}/")
        html_page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(category)} — Awesome Indie Projects</title><meta name="description" content="Independent software projects in {esc(category)}.">
<link rel="canonical" href="{base}categories/{category_slug}/"><link rel="stylesheet" href="../../style.css"></head>
<body><header><nav><a class="brand" href="../../">AIP</a><a href="../../catalog.html">Catalog</a><a href="../../rules.html">Rules</a></nav></header>
<main><p class="eyebrow">CATEGORY</p><h1>{esc(category)}</h1><p>{len(matching)} project(s)</p><ul class="project-list">{entries}</ul></main>
<footer><a href="../../catalog.html">All projects</a></footer></body></html>"""
        target = root / category_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html_page, encoding="utf-8", newline="\n")

    topic_values = sorted({str(topic) for p in projects for topic in p.get("topics", [])})
    topic_paths: list[str] = []
    for topic in topic_values:
        topic_slug = slug(topic)
        matching = [p for p in projects if topic in p.get("topics", [])]
        entries = "\n".join(
            f'<li><a href="../../{project_page_by_id[int(p["repository_id"])]}">{esc(p.get("name", ""))}</a>'
            f'<p>{esc(p.get("description", ""))}</p></li>' for p in matching
        )
        topic_path = f"topics/{topic_slug}/index.html"
        topic_paths.append(base + f"topics/{topic_slug}/")
        html_page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(topic)} — Awesome Indie Projects</title><meta name="description" content="Independent software projects tagged {esc(topic)}.">
<link rel="canonical" href="{base}topics/{topic_slug}/"><link rel="stylesheet" href="../../style.css"></head>
<body><header><nav><a class="brand" href="../../">AIP</a><a href="../../catalog.html">Catalog</a><a href="../../rules.html">Rules</a></nav></header>
<main><p class="eyebrow">TOPIC</p><h1>{esc(topic)}</h1><ul class="project-list">{entries}</ul></main>
<footer><a href="../../catalog.html">All projects</a></footer></body></html>"""
        target = root / topic_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html_page, encoding="utf-8", newline="\n")

    project_rows = "\n".join(
        f'<li data-search="{esc((p.get("name", "") + " " + p.get("description", "")).casefold())}" '
        f'data-category="{esc(p.get("category", ""))}" data-topics="{esc(",".join(p.get("topics", [])))}">'
        f'<a href="{project_page_by_id.get(int(p.get("repository_id", 0)), p.get("url", ""))}">{esc(p.get("name", "Unnamed project"))}</a>'
        f' <span>— {esc(p.get("category", "Unclassified"))}</span>'
        f'<p>{esc(p.get("description", ""))}</p><p class="small">{", ".join(esc(t) for t in p.get("topics", []))}</p></li>'
        for p in projects
    ) or '<li class="empty">No projects have been published yet. The catalog will list projects after local moderation is online.</li>'
    topic_values = sorted({str(topic) for p in projects for topic in p.get("topics", [])})

    schema = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": "Awesome Indie Projects",
        "url": base,
        "description": "A global catalog of independent software projects hosted on GitHub.",
        "inLanguage": "en",
        "mainEntity": {
            "@type": "ItemList",
            "numberOfItems": count,
        "itemListElement": [
                {"@type": "ListItem", "position": i, "url": p.get("url"), "name": p.get("name")}
                for i, p in enumerate(projects, 1)
            ],
        },
        "author": {"@type": "Person", "name": "TPECKA180", "url": "https://tpecka180.github.io/TPECKA180/"},
    }

    jsonld_text = json.dumps(schema, ensure_ascii=False, separators=(",", ":")).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Awesome Indie Projects — Independent software, discovered fairly</title>
<meta name="description" content="A free global directory of independent GitHub software projects, reviewed with transparent deterministic rules and no minimum star count.">
<link rel="canonical" href="{base}"><link rel="alternate" hreflang="en" href="{base}">
<link rel="stylesheet" href="style.css"><link rel="alternate" type="application/rss+xml" title="New AIP projects" href="feed.xml">
<meta property="og:title" content="Awesome Indie Projects"><meta property="og:description" content="Small projects. Big ideas. Equal opportunities.">
<meta property="og:type" content="website"><meta property="og:url" content="{base}"><meta property="og:image" content="{base}social-card.svg">
<script type="application/ld+json">{jsonld_text}</script></head>
<body><header><nav><a class="brand" href="./">AIP</a><a href="catalog.html">Catalog</a><a href="developers.html">Developers</a><a href="rules.html">Rules</a><a href="https://github.com/TPECKA180/awesome-indie-projects">GitHub</a></nav></header>
<main><p class="eyebrow">INDEPENDENT SOFTWARE DIRECTORY</p><h1>Small projects.<br><em>Big ideas.</em></h1>
<p class="lead">A free, global catalog for independent software creators. Discover projects across tools, games, science, productivity, and more.</p>
<div class="actions"><a class="button primary" href="https://github.com/TPECKA180/awesome-indie-projects/issues/new/choose">Submit a project</a><a class="button" href="catalog.html">Browse the catalog</a></div>
<section class="stats"><div><strong>{count}</strong><span>projects listed</span></div><div><strong>0</strong><span>minimum stars</span></div><div><strong>Free</strong><span>submissions</span></div></section>
<section><h2>Transparent by design</h2><p>Submissions are checked using published, deterministic rules on the maintainer’s local computer. Popularity does not influence admission. The desktop app can poll the issue queue and evaluate submissions in Dry Run. It does not yet post moderation replies, close issues, or publish catalog entries.</p><p><a href="rules.html">Read the submission rules →</a></p></section>
<section><h2>Explore by category</h2><ul class="categories">{category_list}</ul></section>
<section><h2>For developers</h2><p>When the catalog is live, each listing will have a permanent page and an optional badge. A backlink, star, or subscription will never be required.</p><p>Created by <a href="https://tpecka180.github.io/TPECKA180/">TPECKA180</a>.</p></section></main>
<footer><span>Awesome Indie Projects · {generated[:4]}</span><a href="https://github.com/TPECKA180/awesome-indie-projects">Source and updates</a><a href="feed.xml">RSS</a><a href="projects.json">JSON</a></footer></body></html>"""
    (root / "index.html").write_text(page, encoding="utf-8", newline="\n")

    catalog_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Catalog — Awesome Indie Projects</title><meta name="description" content="Browse independent software projects in the Awesome Indie Projects catalog.">
<link rel="canonical" href="{base}catalog.html"><link rel="stylesheet" href="style.css"></head>
<body><header><nav><a class="brand" href="./">AIP</a><a href="catalog.html">Catalog</a><a href="rules.html">Rules</a></nav></header>
<main><p class="eyebrow">THE DIRECTORY</p><h1>Project catalog</h1><p>{count} projects currently listed.</p>
<form class="filters" id="catalogFilters"><label>Search <input id="search" type="search" placeholder="Project name or description"></label>
<label>Category <select id="category"><option value="">All categories</option>{''.join(f'<option>{esc(c)}</option>' for c in categories)}</select></label>
<label>Topic <select id="topic"><option value="">All topics</option>{''.join(f'<option>{esc(t)}</option>' for t in topic_values)}</select></label>
<button type="submit">Filter</button></form>
<ul class="project-list" id="projects">{project_rows}</ul><p class="small">Generated from public catalog data on {generated}. Project descriptions and links belong to their respective authors.</p></main>
<script>document.getElementById('catalogFilters').addEventListener('submit',e=>{{e.preventDefault();const q=document.getElementById('search').value.toLowerCase();const c=document.getElementById('category').value;const t=document.getElementById('topic').value;for(const row of document.querySelectorAll('#projects li[data-search]')){{const tags=row.dataset.topics.split(',');row.hidden=!(row.dataset.search.includes(q)&&(!c||row.dataset.category===c)&&(!t||tags.includes(t)));}}}});</script>
<footer><a href="./">Home</a><a href="projects.json">Machine-readable JSON</a></footer></body></html>"""
    (root / "catalog.html").write_text(catalog_html, encoding="utf-8", newline="\n")

    rules_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rules — Awesome Indie Projects</title><meta name="description" content="Published AIP project submission and moderation rules.">
<link rel="canonical" href="{base}rules.html"><link rel="stylesheet" href="style.css"></head>
<body><header><nav><a class="brand" href="./">AIP</a><a href="catalog.html">Catalog</a><a href="rules.html">Rules</a></nav></header>
<main><p class="eyebrow">FAIR AND PREDICTABLE</p><h1>Submission rules</h1>
<p>The desktop app can read and evaluate submissions locally in Dry Run. It does not yet post decisions or catalog entries to GitHub. These are the version 1.0 admission rules.</p>
<ol><li>Submit one existing, public, non-empty GitHub repository.</li><li>The repository must be strictly more than 14 days old at review time.</li>
<li>Use one English description between 20 and 200 characters.</li><li>Choose one supported category and 1–5 approved topics.</li>
<li>Accept the submission rules.</li><li>One new submission per GitHub user ID in any rolling 168-hour period.</li>
<li>For personal repositories, the submitting account's immutable GitHub user ID must match the repository owner's ID. Commits and contributor status are not proof of ownership.</li>
<li>Organization submissions remain pending until representative authority can be independently verified.</li>
<li>No minimum stars. Project stars, developer followers, AIP stars, popularity, and maintainer identity do not affect decisions.</li>
<li>No fee, required backlink, star, or subscription. Any badge is voluntary.</li></ol>
<p>Repository and owner IDs are checked again immediately before publication. A changed identity fails closed.</p>
<p>Automated decisions are designed to be deterministic and performed locally. Temporary GitHub API failures are retried and do not count as approvals.</p>
<p><a href="https://github.com/TPECKA180/awesome-indie-projects/blob/main/MODERATION.md">Full moderation policy on GitHub</a></p></main>
<footer><a href="./">Home</a><a href="https://github.com/TPECKA180/awesome-indie-projects">GitHub</a></footer></body></html>"""
    (root / "rules.html").write_text(rules_html, encoding="utf-8", newline="\n")
    public_projects = [{
        key: p.get(key) for key in (
            "repository_id", "name", "url", "description", "category", "topics",
            "status", "added_at", "author_user_id", "author_login", "author_profile_url",
        )
    } for p in projects]
    public = {"schema_version": 1, "generated_at": generated, "count": count, "projects": public_projects}
    (root / "projects.json").write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (root / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n", encoding="utf-8")

    sitemap = Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for url in [base, base + "catalog.html", base + "rules.html", base + "developers.html",
                *category_paths, *topic_paths, *project_paths, *developer_paths]:
        node = SubElement(sitemap, "url")
        SubElement(node, "loc").text = url
    (root / "sitemap.xml").write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n' + tostring(sitemap, encoding="utf-8"))

    rss = Element("rss", version="2.0")
    channel = SubElement(rss, "channel")
    SubElement(channel, "title").text = "Awesome Indie Projects — New listings"
    SubElement(channel, "link").text = base
    SubElement(channel, "description").text = "New independent software projects listed in AIP."
    for project in projects[:50]:
        item = SubElement(channel, "item")
        SubElement(item, "title").text = project.get("name", "")
        SubElement(item, "link").text = project.get("url", "")
        SubElement(item, "description").text = project.get("description", "")
    (root / "feed.xml").write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n' + tostring(rss, encoding="utf-8"))
    (root / "llms.txt").write_text(
        "# Awesome Indie Projects\n\n> A free catalog of independent software projects. Created by TPECKA180.\n\n"
        f"- [Catalog]({base}catalog.html): browse current listings.\n"
        f"- [Rules]({base}rules.html): published admission rules.\n"
        f"- [Machine-readable catalog]({base}projects.json): JSON data.\n"
        "- [Source repository](https://github.com/TPECKA180/awesome-indie-projects).\n",
        encoding="utf-8",
    )
    (root / ".nojekyll").write_text("", encoding="utf-8")
    return {"project_count": count, "developer_count": len(public_developers), "generated_at": generated}


if __name__ == "__main__":
    main()

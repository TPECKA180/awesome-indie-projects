"""Build the AIP static website from the canonical catalog JSON."""
from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://tpecka180.github.io/awesome-indie-projects/"


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def main() -> None:
    catalog = json.loads((ROOT / "data/catalog/projects.json").read_text(encoding="utf-8"))
    categories = json.loads((ROOT / "data/taxonomy/categories.json").read_text(encoding="utf-8"))["categories"]
    projects = sorted(catalog.get("projects", []), key=lambda p: (p.get("name", "").casefold(), p.get("repository_id", 0)))
    count = len(projects)
    generated = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    category_list = "\n".join(f"<li>{esc(category)}</li>" for category in categories)
    project_rows = "\n".join(
        f'<li><a href="{esc(p.get("url", ""))}">{esc(p.get("name", "Unnamed project"))}</a>'
        f' <span>— {esc(p.get("category", "Unclassified"))}</span>'
        f'<p>{esc(p.get("description", ""))}</p></li>'
        for p in projects
    ) or '<li class="empty">No projects have been published yet. The catalog will list projects after local moderation is online.</li>'

    schema = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": "Awesome Indie Projects",
        "url": BASE,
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

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Awesome Indie Projects — Independent software, discovered fairly</title>
<meta name="description" content="A free global directory of independent GitHub software projects, reviewed with transparent deterministic rules and no minimum star count.">
<link rel="canonical" href="{BASE}"><link rel="alternate" hreflang="en" href="{BASE}">
<link rel="stylesheet" href="style.css"><link rel="alternate" type="application/rss+xml" title="New AIP projects" href="feed.xml">
<meta property="og:title" content="Awesome Indie Projects"><meta property="og:description" content="Small projects. Big ideas. Equal opportunities.">
<meta property="og:type" content="website"><meta property="og:url" content="{BASE}"><meta property="og:image" content="{BASE}social-card.svg">
<script type="application/ld+json">{json.dumps(schema, ensure_ascii=False, separators=(",", ":"))}</script></head>
<body><header><nav><a class="brand" href="./">AIP</a><a href="catalog.html">Catalog</a><a href="rules.html">Rules</a><a href="https://github.com/TPECKA180/awesome-indie-projects">GitHub</a></nav></header>
<main><p class="eyebrow">INDEPENDENT SOFTWARE DIRECTORY</p><h1>Small projects.<br><em>Big ideas.</em></h1>
<p class="lead">A free, global catalog for independent software creators. Discover projects across tools, games, science, productivity, and more.</p>
<div class="actions"><a class="button primary" href="https://github.com/TPECKA180/awesome-indie-projects/issues/new/choose">Submit a project</a><a class="button" href="catalog.html">Browse the catalog</a></div>
<section class="stats"><div><strong>{count}</strong><span>projects listed</span></div><div><strong>0</strong><span>minimum stars</span></div><div><strong>Free</strong><span>submissions</span></div></section>
<section><h2>Transparent by design</h2><p>Submissions are intended to be checked using published, deterministic rules on the maintainer’s local computer. Popularity does not influence admission. The automated review system is still under development; submitted issues are not yet automatically processed.</p><p><a href="rules.html">Read the submission rules →</a></p></section>
<section><h2>Explore by category</h2><ul class="categories">{category_list}</ul></section>
<section><h2>For developers</h2><p>When the catalog is live, each listing will have a permanent page and an optional badge. A backlink, star, or subscription will never be required.</p><p>Created by <a href="https://tpecka180.github.io/TPECKA180/">TPECKA180</a>.</p></section></main>
<footer><span>Awesome Indie Projects · {generated[:4]}</span><a href="https://github.com/TPECKA180/awesome-indie-projects">Source and updates</a><a href="feed.xml">RSS</a><a href="projects.json">JSON</a></footer></body></html>"""
    (ROOT / "index.html").write_text(page, encoding="utf-8", newline="\n")

    catalog_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Catalog — Awesome Indie Projects</title><meta name="description" content="Browse independent software projects in the Awesome Indie Projects catalog.">
<link rel="canonical" href="{BASE}catalog.html"><link rel="stylesheet" href="style.css"></head>
<body><header><nav><a class="brand" href="./">AIP</a><a href="catalog.html">Catalog</a><a href="rules.html">Rules</a></nav></header>
<main><p class="eyebrow">THE DIRECTORY</p><h1>Project catalog</h1><p>{count} projects currently listed.</p>
<ul class="project-list">{project_rows}</ul><p class="small">Generated from public catalog data on {generated}. Project descriptions and links belong to their respective authors.</p></main>
<footer><a href="./">Home</a><a href="projects.json">Machine-readable JSON</a></footer></body></html>"""
    (ROOT / "catalog.html").write_text(catalog_html, encoding="utf-8", newline="\n")

    rules_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rules — Awesome Indie Projects</title><meta name="description" content="Published AIP project submission and moderation rules.">
<link rel="canonical" href="{BASE}rules.html"><link rel="stylesheet" href="style.css"></head>
<body><header><nav><a class="brand" href="./">AIP</a><a href="catalog.html">Catalog</a><a href="rules.html">Rules</a></nav></header>
<main><p class="eyebrow">FAIR AND PREDICTABLE</p><h1>Submission rules</h1>
<p>Submissions are not yet being processed automatically. These are the intended version 1.0 rules.</p>
<ol><li>Submit one existing, public, non-empty GitHub repository.</li><li>The repository must be strictly more than 14 days old at review time.</li>
<li>Use one English description between 20 and 200 characters.</li><li>Choose one supported category and 1–5 approved topics.</li>
<li>Accept the submission rules.</li><li>One new submission per GitHub user ID in any rolling 168-hour period.</li>
<li>No minimum stars. Popularity and maintainer identity do not affect decisions.</li><li>No fee, required backlink, star, or subscription.</li></ol>
<p>Automated decisions are designed to be deterministic and performed locally. Temporary GitHub API failures are retried and do not count as approvals.</p>
<p><a href="https://github.com/TPECKA180/awesome-indie-projects/blob/main/MODERATION.md">Full moderation policy on GitHub</a></p></main>
<footer><a href="./">Home</a><a href="https://github.com/TPECKA180/awesome-indie-projects">GitHub</a></footer></body></html>"""
    (ROOT / "rules.html").write_text(rules_html, encoding="utf-8", newline="\n")
    public = {"schema_version": 1, "generated_at": generated, "count": count, "projects": projects}
    (ROOT / "projects.json").write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {BASE}sitemap.xml\n", encoding="utf-8")

    sitemap = Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for url in (BASE, BASE + "catalog.html", BASE + "rules.html"):
        node = SubElement(sitemap, "url")
        SubElement(node, "loc").text = url
    (ROOT / "sitemap.xml").write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n' + tostring(sitemap, encoding="utf-8"))

    rss = Element("rss", version="2.0")
    channel = SubElement(rss, "channel")
    SubElement(channel, "title").text = "Awesome Indie Projects — New listings"
    SubElement(channel, "link").text = BASE
    SubElement(channel, "description").text = "New independent software projects listed in AIP."
    for project in projects[:50]:
        item = SubElement(channel, "item")
        SubElement(item, "title").text = project.get("name", "")
        SubElement(item, "link").text = project.get("url", "")
        SubElement(item, "description").text = project.get("description", "")
    (ROOT / "feed.xml").write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n' + tostring(rss, encoding="utf-8"))
    (ROOT / "llms.txt").write_text(
        "# Awesome Indie Projects\n\n> A free catalog of independent software projects. Created by TPECKA180.\n\n"
        f"- [Catalog]({BASE}catalog.html): browse current listings.\n"
        f"- [Rules]({BASE}rules.html): published admission rules.\n"
        f"- [Machine-readable catalog]({BASE}projects.json): JSON data.\n"
        "- [Source repository](https://github.com/TPECKA180/awesome-indie-projects).\n",
        encoding="utf-8",
    )
    (ROOT / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Built static site: {count} project(s), generated at {generated}")


if __name__ == "__main__":
    main()

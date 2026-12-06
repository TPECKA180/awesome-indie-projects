"""Build the AIP static website from the canonical catalog JSON."""
from __future__ import annotations

import html
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from xml.sax.saxutils import escape as xml_escape
from xml.etree.ElementTree import Element, SubElement, tostring
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog_data import build_catalog_data

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://tpecka180.github.io/awesome-indie-projects/"
CATALOG = ROOT / "data/catalog/projects.json"
CATEGORIES = ROOT / "data/taxonomy/categories.json"
_VERSION_MATCH = re.search(r"(?m)^version\s*=\s*['\"]([^'\"]+)['\"]", (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
if _VERSION_MATCH is None:
    raise ValueError("Could not read the AIP application version from pyproject.toml")
AIP_VERSION = _VERSION_MATCH.group(1)


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _schema_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def _page_schema(
    canonical: str, *, base: str,
    projects: list[dict[str, object]] | None = None,
    developers: list[tuple[int, dict[str, object]]] | None = None,
    software_version: str = AIP_VERSION,
) -> dict[str, object]:
    person_id = "https://tpecka180.github.io/TPECKA180/#person"
    catalog_id = base.rstrip("/") + "/#catalog"
    page_id = canonical + "#webpage"
    home_page = canonical.rstrip("/") == base.rstrip("/")
    catalog_page = urlsplit(canonical).path.rstrip("/").endswith("/catalog.html")
    developers_page = urlsplit(canonical).path.rstrip("/").endswith("/developers.html")
    page: dict[str, object] = {
        "@type": "CollectionPage" if home_page or catalog_page or developers_page else "WebPage",
        "@id": page_id,
        "url": canonical,
        "isPartOf": {"@id": catalog_id},
        "name": "Awesome Indie Projects" if home_page else canonical,
    }
    if home_page:
        page["description"] = "A global catalog giving independent GitHub projects equal discovery opportunities without a star threshold, using deterministic moderation."
        page["mainEntity"] = {"@id": catalog_id}
    if catalog_page:
        page["name"] = "Awesome Indie Projects catalog"
        page["mainEntity"] = {"@id": catalog_id}
    if developers_page:
        people = [
            {
                "@type": "ListItem",
                "position": position,
                "item": {
                    "@type": "Person",
                    "name": str(developer.get("login") or "GitHub developer"),
                    "url": str(developer.get("profile_url") or f"https://github.com/{developer.get('login', '')}"),
                },
            }
            for position, (_, developer) in enumerate(developers or [], start=1)
        ]
        page["name"] = "Developers — Awesome Indie Projects"
        page["mainEntity"] = {"@type": "ItemList", "numberOfItems": len(people), "itemListElement": people}

    catalog_node = {
        "@type": ["WebSite", "DataCatalog", "WebApplication"],
        "@id": catalog_id,
        "name": "Awesome Indie Projects",
        "alternateName": "AIP",
        "url": base,
        "applicationCategory": "DeveloperApplication",
        "operatingSystem": "Web, Cross-platform",
        "softwareVersion": software_version,
        "description": "A global, algorithmically moderated catalog of independent GitHub projects with no minimum star requirement, free submissions, and transparent deterministic rules. Powered by AIP Algorithmic Brain.",
        "abstract": "Help independent open-source software creators on GitHub get discovered regardless of star count or popularity through a catalog moderated by the deterministic AIP Algorithmic Brain.",
        "inLanguage": "en",
        "license": "https://opensource.org/licenses/MIT",
        "author": {"@id": person_id},
        "creator": {"@id": person_id},
        "publisher": {"@id": person_id},
        "sameAs": ["https://github.com/TPECKA180/awesome-indie-projects"],
        "potentialAction": {
            "@type": "SearchAction",
            "target": {
                "@type": "EntryPoint",
                "urlTemplate": f"{base}catalog.html?q={{search_term_string}}",
            },
            "query-input": "required name=search_term_string",
        },
    }
    project_by_id = {
        int(project["repository_id"]): project
        for project in (projects or [])
        if project.get("repository_id") is not None
    }
    project_match = re.search(r"/projects/(\d+)/?$", urlsplit(canonical).path)
    project = project_by_id.get(int(project_match.group(1))) if project_match else None
    graph: list[dict[str, object]] = [
        {
            "@type": "Person",
            "@id": person_id,
            "name": "TPECKA180",
            "alternateName": ["ТРЕСКА180", "TPECKA180 (ТРЕСКА180)"],
            "url": "https://tpecka180.github.io/TPECKA180/",
            "mainEntityOfPage": "https://tpecka180.github.io/TPECKA180/",
            "image": "https://tpecka180.github.io/TPECKA180/assets/avatar.png",
            "sameAs": ["https://tpecka180.github.io/TPECKA180/", "https://github.com/TPECKA180"],
        },
        catalog_node,
        page,
    ]
    if project is not None:
        source_code: dict[str, object] = {
            "@type": "SoftwareSourceCode",
            "@id": page_id.replace("#webpage", "#software-source-code"),
            "name": str(project.get("name") or "GitHub project"),
            "description": str(
                project.get("description") or project.get("github_description")
                or "Project listed in the Awesome Indie Projects catalog."
            ),
            "url": str(project["url"]),
            "codeRepository": str(project["url"]),
            "keywords": [str(topic) for topic in project.get("topics", []) if str(topic).strip()],
            "isPartOf": {"@id": catalog_id},
            "mainEntityOfPage": {"@id": page_id},
        }
        languages = project.get("languages") or ([project["language"]] if project.get("language") else [])
        languages = [str(language) for language in languages if str(language).strip()]
        if languages:
            source_code["programmingLanguage"] = languages
        if project.get("author_login") and project.get("author_profile_url"):
            if str(project["author_profile_url"]).rstrip("/").casefold() == "https://github.com/tpecka180":
                source_code["author"] = {"@id": person_id}
            else:
                source_code["author"] = {
                    "@type": "Person",
                    "name": str(project["author_login"]),
                    "url": str(project["author_profile_url"]),
                }
        graph.append(source_code)
    return {
        "@context": "https://schema.org",
        "@graph": graph,
    }


def inject_sitewide_jsonld(
    root: Path, *, base: str,
    projects: list[dict[str, object]] | None = None,
    developers: list[tuple[int, dict[str, object]]] | None = None,
) -> int:
    """Attach the canonical author, catalog, and page entities to each HTML page."""
    script = re.compile(
        r"<script\b(?=[^>]*\btype\s*=\s*['\"]application/ld\+json['\"])[^>]*>.*?</script\s*>",
        re.IGNORECASE | re.DOTALL,
    )
    canonical_link = re.compile(
        r"<link\b(?=[^>]*\brel\s*=\s*['\"]canonical['\"])[^>]*\bhref\s*=\s*['\"]([^'\"]+)['\"][^>]*>",
        re.IGNORECASE,
    )
    updated = 0
    for path in root.rglob("*.html"):
        content = path.read_text(encoding="utf-8")
        if not re.search(r"</head\s*>", content, re.IGNORECASE):
            continue  # e.g. a search-engine verification payload, not a site page
        match = canonical_link.search(content)
        if match:
            canonical = html.unescape(match.group(1))
        else:
            relative = path.relative_to(root).as_posix()
            canonical = base if relative == "index.html" else base + relative.removesuffix("index.html")
        graph = _schema_json(_page_schema(canonical, base=base, projects=projects, developers=developers))
        content = script.sub("", content)
        tag = f'<script type="application/ld+json">{graph}</script>'
        content, replacements = re.subn(r"</head\s*>", lambda _: tag + "</head>", content, count=1, flags=re.IGNORECASE)
        if replacements != 1:
            raise ValueError(f"HTML page has no closing head element: {path}")
        path.write_text(content, encoding="utf-8", newline="\n")
        updated += 1
    return updated


def slug(value: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", value.casefold())).strip("-") or "other"


def public_catalog_entry(project: dict[str, object]) -> dict[str, object]:
    result = {
        key: project.get(key) for key in (
            "repository_id", "name", "url", "description", "github_description",
            "category", "topics", "github_topics", "aip_tags", "languages", "license",
            "status", "added_at", "author_user_id", "author_login", "author_profile_url",
        )
    }
    result["description"] = str(result.get("description") or "")[:500]
    result["github_description"] = str(result.get("github_description") or "")[:500]
    result["github_topics"] = sorted(set(project.get("github_topics") or project.get("topics") or ()), key=str.casefold)
    result["aip_tags"] = sorted(set(project.get("aip_tags") or project.get("topics") or ()), key=str.casefold)
    result["languages"] = sorted(set(project.get("languages") or ([project["language"]] if project.get("language") else [])), key=str.casefold)
    license_value = project.get("license")
    if not isinstance(license_value, dict):
        license_value = {"spdx_id": project.get("license_spdx"), "name": project.get("license_name")}
    result["license"] = {
        "spdx_id": str(license_value.get("spdx_id") or "Unknown"),
        "name": str(license_value.get("name") or "Unknown"),
    }
    result["verification_status"] = project.get("verification_status", "Owner Verified")
    provenance = project.get("provenance")
    if result["verification_status"] == "Discovered" and isinstance(provenance, dict):
        result["provenance"] = provenance
    return result


def write_sitemaps(urls: Iterable[str], root: Path, base: str) -> list[str]:
    """Write standards-bounded URL sets and an index when multiple files are needed."""
    groups: list[list[str]] = [[]]
    byte_counts = [0]
    for url in urls:
        line = f"<url><loc>{xml_escape(url)}</loc></url>\n"
        size = len(line.encode("utf-8"))
        if groups[-1] and (len(groups[-1]) >= 50_000 or byte_counts[-1] + size > 45 * 1024 * 1024):
            groups.append([])
            byte_counts.append(0)
        groups[-1].append(url)
        byte_counts[-1] += size
    if not groups[-1] and len(groups) > 1:
        groups.pop()
        byte_counts.pop()
    root.mkdir(parents=True, exist_ok=True)
    if len(groups) == 1:
        names = ["sitemap.xml"]
    else:
        names = [f"sitemap-{index:04d}.xml" for index in range(1, len(groups) + 1)]
    for name, group in zip(names, groups):
        body = ['<?xml version="1.0" encoding="UTF-8"?>\n', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n']
        body.extend(f"<url><loc>{xml_escape(url)}</loc></url>\n" for url in group)
        body.append("</urlset>\n")
        (root / name).write_text("".join(body), encoding="utf-8", newline="")
    if len(groups) > 1:
        items = "".join(f"<sitemap><loc>{xml_escape(base + name)}</loc></sitemap>\n" for name in names)
        (root / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + items + "</sitemapindex>\n", encoding="utf-8", newline="",
        )
        return ["sitemap.xml", *names]
    return names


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
        project_page = f"projects/{repository_id}/"
        author_id = project.get("author_user_id")
        author_link = (
            f'<p>Developer: <a href="../../developers/{int(author_id)}/">{esc(project.get("author_login") or "GitHub developer")}</a></p>'
            if author_id is not None else ""
        )
        verification_status = str(project.get("verification_status", "Owner Verified"))
        if verification_status == "Discovered":
            provenance = project.get("provenance") if isinstance(project.get("provenance"), dict) else {}
            source_repo = str(provenance.get("source_repository", ""))
            source_sha = str(provenance.get("source_commit_sha", ""))
            source_file = str(provenance.get("source_file", ""))
            source_url = str(provenance.get("source_url", ""))
            if (re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", source_repo)
                    and re.fullmatch(r"[0-9a-f]{40,64}", source_sha)
                    and source_file and ".." not in source_file.split("/")
                    and source_url == f"https://github.com/{source_repo}"):
                source_permalink = f"https://github.com/{source_repo}/blob/{source_sha}/{source_file}"
                attribution = (
                    f'<p class="small">Discovered through <a rel="noreferrer" href="{esc(source_url)}">'
                    f'{esc(source_repo)}</a> at <a rel="noreferrer" href="{esc(source_permalink)}">'
                    f'the recorded source revision</a>. Source license: {esc(provenance.get("source_license", "reviewed source"))}.</p>'
                )
            else:
                attribution = "<p class=\"small\">Discovered by AIP. Source attribution is being reviewed.</p>"
            verification_badge = '<p class="badge discovered">Discovered · owner not verified</p>'
        else:
            attribution = '<p class="badge verified">Owner Verified</p>'
            verification_badge = ""
        badge_markdown = (
            f'[![Listed in AIP]({base}badges/{repository_id}.svg)]({base}{project_page})'
        )
        project_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(project.get("name", "Project"))} — Awesome Indie Projects</title><meta name="description" content="{esc(project.get("description", ""))}">
<link rel="canonical" href="{base}{project_page}"><link rel="stylesheet" href="../../style.css"></head>
<body><header><nav><a class="brand" href="../../">AIP</a><a href="../../catalog.html">Catalog</a><a href="../../rules.html">Rules</a></nav></header>
<main><p class="eyebrow">{esc(project.get("category", "Unclassified"))}</p><h1>{esc(project.get("name", "Unnamed project"))}</h1>
{verification_badge}
<p class="lead">{esc(project.get("description", ""))}</p><p><a class="button primary" href="{esc(project.get("url", ""))}">Visit GitHub repository</a></p>
<h2>Topics</h2><ul>{''.join(f'<li>{esc(topic)}</li>' for topic in project.get("topics", []))}</ul>
{author_link}
{attribution}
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

    developers_json_path = root / "developers.json"
    developers_index_path = root / "developers.html"
    sorted_developers = sorted(developers.items(), key=lambda pair: str(pair[1]["login"]).casefold())
    with developers_json_path.open("w", encoding="utf-8", newline="\n") as developers_json, \
            developers_index_path.open("w", encoding="utf-8", newline="\n") as developers_index:
        developers_json.write("[\n")
        developers_index.write(f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Developers — Awesome Indie Projects</title><meta name="description" content="Independent developers with projects in the AIP catalog.">
<link rel="canonical" href="{base}developers.html"><link rel="stylesheet" href="style.css"></head>
<body><header><nav><a class="brand" href="./">AIP</a><a href="catalog.html">Catalog</a><a href="developers.html">Developers</a></nav></header>
<main><p class="eyebrow">THE PEOPLE BEHIND THE PROJECTS</p><h1>Developers</h1><ul class="project-list">''')
        if not sorted_developers:
            developers_index.write('<li class="empty">No developers have published projects yet.</li>')
        for developer_index, (author_id, developer) in enumerate(sorted_developers):
            author_projects = sorted(developer["projects"], key=lambda p: (str(p.get("name", "")).casefold(), int(p["repository_id"])))
            categories_for_author = sorted({str(p.get("category", "Unclassified")) for p in author_projects})
            topics_for_author = sorted({str(topic) for p in author_projects for topic in p.get("topics", [])})
            first_listed = min(str(p.get("added_at", "")) for p in author_projects)
            login = str(developer.get("login", "unknown"))
            profile_url = str(developer.get("profile_url", ""))
            if developer_index:
                developers_json.write(",\n")
            public_developer = {
                "user_id": author_id, "login": login, "profile_url": profile_url,
                "project_count": len(author_projects), "categories": categories_for_author,
                "topics": topics_for_author, "first_listed_at": first_listed,
            }
            developers_json.write(json.dumps(public_developer, ensure_ascii=False)[:-1] + ',"projects":[')
            developers_index.write(
                f'<li><a href="developers/{int(author_id)}/">{esc(login)}</a>'
                f' <span>— {len(author_projects)} project(s)</span></li>'
            )
            author_page = root / f"developers/{author_id}/index.html"
            author_page.parent.mkdir(parents=True, exist_ok=True)
            with author_page.open("w", encoding="utf-8", newline="\n") as page:
                page.write(f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(login)} — AIP Developers</title><meta name="description" content="{len(author_projects)} published independent software project(s) by {esc(login)}.">
<link rel="canonical" href="{base}developers/{author_id}/"><link rel="stylesheet" href="../../style.css"></head>
<body><header><nav><a class="brand" href="../../">AIP</a><a href="../../catalog.html">Catalog</a><a href="../../developers.html">Developers</a></nav></header>
<main><p class="eyebrow">INDEPENDENT DEVELOPER</p><h1>{esc(login)}</h1>
<p><a class="button" href="{esc(profile_url)}">GitHub profile</a></p>
<section class="stats"><div><strong>{len(author_projects)}</strong><span>published projects</span></div>
<div><strong>{esc(first_listed[:10])}</strong><span>first listed in AIP</span></div></section>
<h2>Categories</h2><ul>{''.join(f'<li>{esc(c)}</li>' for c in categories_for_author)}</ul>
<h2>Topics</h2><ul>{''.join(f'<li>{esc(t)}</li>' for t in topics_for_author)}</ul>
                <h2>Projects</h2><ul class="project-list">''')
                for project_index, p in enumerate(author_projects):
                    if project_index:
                        developers_json.write(",")
                    public_project = {
                        "repository_id": int(p["repository_id"]), "name": p.get("name", ""),
                        "url": p.get("url", ""), "category": p.get("category", ""),
                        "topics": p.get("topics", []), "added_at": p.get("added_at", ""),
                        "badge_markdown": f'[![Listed in AIP]({base}badges/{int(p["repository_id"])}.svg)]({base}projects/{int(p["repository_id"])}/)',
                    }
                    developers_json.write(json.dumps(public_project, ensure_ascii=False))
                    page.write(
                        f'<li><a href="../../projects/{int(p["repository_id"])}/">{esc(p.get("name", ""))}</a>'
                        f' <span>— {esc(p.get("category", "Unclassified"))}</span>'
                        f'<p>{esc(p.get("description", ""))}</p></li>'
                    )
                page.write('''</ul></main>
<footer><a href="../../developers.html">All developers</a><a href="../../catalog.html">All projects</a></footer></body></html>''')
            developers_json.write("]}")
        developers_json.write("\n]")
        developers_index.write('''</ul></main>
<footer><a href="./">Home</a><a href="developers.json">Public developer data</a></footer></body></html>''')
        if not sorted_developers:
            pass

    category_paths: list[str] = []
    for category in categories:
        category_slug = slug(category)
        matching = [p for p in projects if p.get("category") == category]
        entries = "\n".join(
            f'<li><a href="../../projects/{int(p["repository_id"])}/">{esc(p.get("name", ""))}</a>'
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
            f'<li><a href="../../projects/{int(p["repository_id"])}/">{esc(p.get("name", ""))}</a>'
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

    topic_values = sorted({str(topic) for p in projects for topic in p.get("topics", [])})

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Awesome Indie Projects — Independent software, discovered fairly</title>
<meta name="description" content="A free global directory of independent GitHub software projects, reviewed with transparent deterministic rules and no minimum star count.">
<link rel="canonical" href="{base}"><link rel="alternate" hreflang="en" href="{base}">
<link rel="stylesheet" href="style.css"><link rel="alternate" type="application/rss+xml" title="New AIP projects" href="feed.xml">
<meta property="og:title" content="Awesome Indie Projects"><meta property="og:description" content="Small projects. Big ideas. Equal opportunities.">
<meta property="og:type" content="website"><meta property="og:url" content="{base}"><meta property="og:image" content="{base}social-card.svg">
</head>
<body><header><nav><a class="brand" href="./">AIP</a><a href="catalog.html">Catalog</a><a href="developers.html">Developers</a><a href="rules.html">Rules</a><a href="https://github.com/TPECKA180/awesome-indie-projects">GitHub</a></nav></header>
<main><p class="eyebrow">INDEPENDENT SOFTWARE DIRECTORY</p><h1>Small projects.<br><em>Big ideas.</em></h1>
<p class="lead">A free, global catalog for independent software creators. Discover projects across tools, games, science, productivity, and more.</p>
<div class="actions"><a class="button primary" href="https://github.com/TPECKA180/awesome-indie-projects/issues/new/choose">Submit a project</a><a class="button" href="catalog.html">Browse the catalog</a></div>
<section class="stats"><div><strong>{count}</strong><span>projects listed</span></div><div><strong>0</strong><span>minimum stars</span></div><div><strong>Free</strong><span>submissions</span></div></section>
<section><h2>Transparent by design</h2><p>Submissions are checked using published, deterministic rules on the maintainer’s local computer. Popularity does not influence admission. The desktop app can inspect submissions in Dry Run or apply decisions after explicit operator confirmation. Accepted projects are published with generated catalog pages; rejected issues receive an explanation and are closed. Organization requests remain pending until authority can be verified.</p><p><a href="rules.html">Read the submission rules →</a></p></section>
<section><h2>Explore by category</h2><ul class="categories">{category_list}</ul></section>
<section><h2>For developers</h2><p>Each listing has a permanent project page and an optional badge. A backlink, star, or subscription is never required.</p><p>Created by <a href="https://tpecka180.github.io/TPECKA180/">TPECKA180</a>.</p></section></main>
<footer><span>Awesome Indie Projects · {generated[:4]}</span><a href="https://github.com/TPECKA180/awesome-indie-projects">Source and updates</a><a href="feed.xml">RSS</a><a href="projects.json">JSON</a></footer></body></html>"""
    (root / "index.html").write_text(page, encoding="utf-8", newline="\n")

    with (root / "catalog.html").open("w", encoding="utf-8", newline="\n") as catalog_file:
        catalog_file.write(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Catalog — Awesome Indie Projects</title><meta name="description" content="Browse independent software projects in the Awesome Indie Projects catalog.">
<link rel="canonical" href="{base}catalog.html"><link rel="stylesheet" href="style.css"><script defer src="catalog_engine.js"></script></head>
<body><header><nav><a class="brand" href="./">AIP</a><a href="catalog.html">Catalog</a><a href="rules.html">Rules</a></nav></header>
<main><p class="eyebrow">THE DIRECTORY</p><h1>Project catalog</h1><p>{count} projects currently listed.</p>
<form class="filters" id="catalogFilters"><label>Search <input id="search" type="search" autocomplete="off" placeholder="Project, description, topic or language"></label>
<label>Category <input id="category" list="category-options"><datalist id="category-options">{''.join(f'<option value="{esc(c)}">' for c in categories)}</datalist></label>
<label>Tags <span class="tag-entry"><input id="topic" list="tag-options" autocomplete="off"><button id="add-tag" type="button" aria-label="Add tag">Add</button></span></label><datalist id="tag-options"></datalist>
<div class="selected-tags" id="selected-tags" aria-label="Selected tags" aria-live="polite"></div>
<label>Language <input id="language" list="language-options"><datalist id="language-options"></datalist></label>
<label>License <input id="license" list="license-options"><datalist id="license-options"></datalist></label>
<label><input id="match-mode" type="checkbox"> Match any tag (OR)</label>
<button type="submit">Search</button></form>
<p id="search-status" role="status" aria-live="polite">Catalog search loads on demand.</p>
<ul class="project-list" id="projects"><li class="empty">Search the catalog or choose a category.</li></ul>
<nav class="pagination" aria-label="Catalog pages"><button id="previous-page" type="button" disabled>Previous</button><span id="page-status">—</span><button id="next-page" type="button" disabled>Next</button></nav>
<p class="small">Search loads matching index segments and only the project blocks needed for this page. Data is pinned to one published repository revision.</p></main>
<footer><a href="./">Home</a><a href="projects.json">Machine-readable JSON</a></footer></body></html>""")

    rules_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rules — Awesome Indie Projects</title><meta name="description" content="Published AIP project submission and moderation rules.">
<link rel="canonical" href="{base}rules.html"><link rel="stylesheet" href="style.css"></head>
<body><header><nav><a class="brand" href="./">AIP</a><a href="catalog.html">Catalog</a><a href="rules.html">Rules</a></nav></header>
<main><p class="eyebrow">FAIR AND PREDICTABLE</p><h1>Submission rules</h1>
<p>The desktop app evaluates submissions locally. Dry Run is read-only; applying decisions and publishing accepted projects requires explicit operator confirmation. These are the version 1.1.7 admission rules.</p>
<ol><li>Submit one existing, public, non-empty GitHub repository. There is no minimum repository age.</li>
<li>Use one English description between 20 and 200 characters.</li><li>Choose one supported category and 1–5 valid topics already assigned to the GitHub repository. Topics may be separated with commas or spaces; there is no static topic allowlist.</li>
<li>Accept the submission rules. Different repositories may be submitted without a time-based waiting period.</li>
<li>For personal repositories, the submitting account's immutable GitHub user ID must match the repository owner's ID. Commits and contributor status are not proof of ownership.</li>
<li>Organization submissions remain pending until representative authority can be independently verified.</li>
<li>No minimum stars. Project stars, developer followers, AIP stars, popularity, and maintainer identity do not affect decisions.</li>
<li>No fee, required backlink, star, or subscription. Any badge is voluntary.</li></ol>
<p>Repository and owner IDs are checked again immediately before publication. A changed identity fails closed.</p>
<p>Automated decisions are designed to be deterministic and performed locally. Temporary GitHub API failures are retried and do not count as approvals.</p>
<p><a href="https://github.com/TPECKA180/awesome-indie-projects/blob/main/MODERATION.md">Full moderation policy on GitHub</a></p></main>
<footer><a href="./">Home</a><a href="https://github.com/TPECKA180/awesome-indie-projects">GitHub</a></footer></body></html>"""
    (root / "rules.html").write_text(rules_html, encoding="utf-8", newline="\n")
    category_names = sorted(set(str(c) for c in categories) | {
        str(project.get("category") or "Unclassified") for project in projects
    }, key=str.casefold)
    category_index: list[dict[str, object]] = []
    used_slugs: set[str] = set()
    shards_dir = root / "data/catalog/shards"
    shards_dir.mkdir(parents=True, exist_ok=True)
    (shards_dir / "README.md").write_text(
        "# Catalog shards\n\n"
        "This directory contains category-partitioned JSON files with at most 500 projects each. "
        "Use the parent `index.json` to enumerate shards and their record counts.\n",
        encoding="utf-8", newline="\n",
    )
    for category in category_names:
        category_slug = slug(category)
        if category_slug in used_slugs:
            category_slug += "-" + hashlib.sha256(category.encode("utf-8")).hexdigest()[:8]
        used_slugs.add(category_slug)
        category_projects = [p for p in projects if str(p.get("category") or "Unclassified") == category]
        shard_refs = []
        for offset in range(0, len(category_projects), 500):
            shard_projects = category_projects[offset:offset + 500]
            shard_name = f"{category_slug}-{offset // 500 + 1:04d}.json"
            relative_path = f"data/catalog/shards/{shard_name}"
            shard_path = root / relative_path
            shard_path.parent.mkdir(parents=True, exist_ok=True)
            shard_path.write_text(json.dumps({
                "schema_version": 1, "generated_at": generated, "category": category,
                "offset": offset, "count": len(shard_projects),
                    "projects": [public_catalog_entry(project) for project in shard_projects],
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            shard_refs.append({"path": relative_path, "count": len(shard_projects)})
        category_index.append({"category": category, "slug": category_slug,
                               "count": len(category_projects), "shards": shard_refs})
    catalog_index_path = root / "data/catalog/index.json"
    catalog_index_path.parent.mkdir(parents=True, exist_ok=True)
    catalog_index_path.write_text(json.dumps({
        "schema_version": 1, "generated_at": generated, "count": count,
        "shard_size": 500, "categories": category_index,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    build_catalog_data(
        [public_catalog_entry(project) for project in projects], root,
        generated_at=generated,
    )

    (root / "projects.json").write_text(json.dumps({
        "schema_version": 1, "generated_at": generated, "count": count,
        "deprecated": True,
        "message": "The complete catalog moved to data/catalog/projects.json in the canonical repository.",
        "catalog_url": "https://raw.githubusercontent.com/TPECKA180/awesome-indie-projects/main/data/catalog/projects.json",
        "manifest_url": "https://raw.githubusercontent.com/TPECKA180/awesome-indie-projects/main/data/catalog/direct/manifest.json",
        "migration_url": "https://github.com/TPECKA180/awesome-indie-projects/blob/main/docs/DIRECT_CATALOG.md",
    }, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    (root / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n", encoding="utf-8")

    sitemap_urls = (
        url for group in (
            [base, base + "catalog.html", base + "rules.html", base + "developers.html"],
            category_paths, topic_paths,
            (base + f"projects/{int(p['repository_id'])}/" for p in projects),
            (base + f"developers/{author_id}/" for author_id, _ in sorted_developers),
        ) for url in group
    )
    write_sitemaps(sitemap_urls, root, base)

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
        f"- [Canonical machine-readable catalog](https://github.com/TPECKA180/awesome-indie-projects/tree/main/data/catalog): full JSON, immutable blocks, and direct search indexes.\n"
        "- [Source repository](https://github.com/TPECKA180/awesome-indie-projects).\n",
        encoding="utf-8",
    )
    (root / ".nojekyll").write_text("", encoding="utf-8")
    client_script = ROOT / "site/catalog_engine.js"
    if client_script.is_file():
        (root / "catalog_engine.js").write_bytes(client_script.read_bytes())
    inject_sitewide_jsonld(root, base=base, projects=projects, developers=sorted_developers)
    return {"project_count": count, "developer_count": len(developers), "generated_at": generated}


if __name__ == "__main__":
    main()

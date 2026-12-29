"""Build the AIP static website from the canonical catalog JSON."""
from __future__ import annotations

import html
import hashlib
import base64
import gzip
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
from cache_updates import install_site_updates

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from engine.aip.universe import build_universe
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
    project_by_id: dict[int, dict[str, object]] | None = None,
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
    if project_by_id is None:
        project_by_id = {int(project["repository_id"]): project for project in (projects or [])
                         if project.get("repository_id") is not None}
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
    project_by_id = {int(project["repository_id"]): project for project in (projects or [])
                     if project.get("repository_id") is not None}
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
        graph = _schema_json(_page_schema(canonical, base=base, developers=developers, project_by_id=project_by_id))
        content = script.sub("", content)
        tag = f'<script type="application/ld+json">{graph}</script>'
        content, replacements = re.subn(r"</head\s*>", lambda _: tag + "</head>", content, count=1, flags=re.IGNORECASE)
        if replacements != 1:
            raise ValueError(f"HTML page has no closing head element: {path}")
        path.write_text(content, encoding="utf-8", newline="\n")
        updated += 1
    return updated


def inject_sitewide_ui(root: Path) -> int:
    """Install the locally stored theme and language controls on every generated HTML page."""
    updated = 0
    theme_script = (
        '<script>try{const t=localStorage.getItem("aip-theme");'
        'if(t==="dark"||t==="light")document.documentElement.dataset.theme=t;}catch(_){}</script>'
    )
    controls = (
        '<button class="language-toggle" id="language-toggle" type="button" aria-label="Switch language to Russian">EN</button>'
        '<button class="theme-toggle" id="theme-toggle" type="button" aria-label="Switch to dark theme">◐</button>'
    )
    for path in root.rglob("*.html"):
        content = path.read_text(encoding="utf-8")
        if not re.search(r"</head\s*>", content, re.IGNORECASE):
            continue
        relative = path.relative_to(root)
        prefix = "../" * (len(relative.parts) - 1)
        if 'id="theme-toggle"' not in content:
            content, replaced = re.subn(r"</nav\s*>", lambda _: controls + "</nav>", content, count=1, flags=re.IGNORECASE)
            if replaced != 1:
                continue
        if "aip-theme" not in content:
            content, _ = re.subn(r"</head\s*>", lambda _: theme_script + "</head>", content, count=1, flags=re.IGNORECASE)
        if "site-ui.js" not in content:
            script_tag = f'<script defer src="{prefix}site-ui.js"></script>'
            content, replaced = re.subn(r"</body\s*>", lambda _: script_tag + "</body>", content, count=1, flags=re.IGNORECASE)
            if replaced != 1:
                continue
        path.write_text(content, encoding="utf-8", newline="\n")
        updated += 1
    return updated


def slug(value: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", value.casefold())).strip("-") or "other"


def build_compact_universe_history(
    projects: list[dict[str, object]], generated: str,
    previous: dict[str, object] | None = None,
) -> dict[str, object]:
    """Keep one small aggregate catalog snapshot per build date, never a map copy."""
    previous = previous if isinstance(previous, dict) else {}
    snapshots = previous.get("snapshots")
    snapshots = [dict(item) for item in snapshots if isinstance(item, dict)] if isinstance(snapshots, list) else []
    old_ids = previous.get("currentRepositoryIds")
    old_ids = {int(value) for value in old_ids if isinstance(value, int) and value > 0} if isinstance(old_ids, list) else set()
    project_ids = {int(project["repository_id"]) for project in projects}
    category_counts: dict[str, int] = {}
    language_counts: dict[str, int] = {}
    star_total = star_coverage = 0
    for project in projects:
        category = str(project.get("category") or "Unclassified")
        category_counts[category] = category_counts.get(category, 0) + 1
        values = project.get("languages") or ([project["language"]] if project.get("language") else [])
        if isinstance(values, dict):
            values = list(values)
        if isinstance(values, (list, tuple, set)):
            for language in set(str(item).strip() for item in values if str(item).strip()):
                language_counts[language] = language_counts.get(language, 0) + 1
        count = project.get("stargazers_count", project.get("stars", project.get("star_count")))
        if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
            star_total += count
            star_coverage += 1
    date = generated[:10]
    snapshot = {
        "date": date, "catalogVersion": generated, "projectCount": len(projects),
        "categoryCounts": dict(sorted(category_counts.items(), key=lambda item: item[0].casefold())),
        "languageProjectCounts": dict(sorted(language_counts.items(), key=lambda item: (-item[1], item[0].casefold()))[:50]),
        "starCountCoverage": star_coverage, "totalStars": star_total,
        "addedCount": len(project_ids - old_ids), "removedCount": len(old_ids - project_ids),
    }
    if snapshots and snapshots[-1].get("date") == date:
        snapshots[-1] = snapshot
    else:
        snapshots.append(snapshot)
    snapshots = snapshots[-365:]
    return {
        "schemaVersion": 1, "historyAvailableFrom": snapshots[0]["date"] if snapshots else date,
        "snapshotCount": len(snapshots), "currentRepositoryIds": sorted(project_ids),
        "snapshots": snapshots,
    }


def public_catalog_entry(project: dict[str, object]) -> dict[str, object]:
    result = {
        key: project.get(key) for key in (
            "repository_id", "name", "url", "description", "github_description",
            "category", "topics", "github_topics", "aip_tags", "languages", "license",
            "status", "added_at", "author_user_id", "author_login", "author_profile_url",
            "stargazers_count", "stars", "star_count", "language_bytes",
            "languages_bytes", "archived", "created_at", "pushed_at",
        )
    }
    result["description"] = str(result.get("description") or "")[:500]
    result["github_description"] = str(result.get("github_description") or "")[:500]
    result["github_topics"] = sorted(set(project.get("github_topics") or project.get("topics") or ()), key=str.casefold)
    result["aip_tags"] = sorted(set(project.get("aip_tags") or project.get("topics") or ()), key=str.casefold)
    raw_languages = project.get("languages") or ([project["language"]] if project.get("language") else [])
    if isinstance(raw_languages, dict):
        raw_languages = list(raw_languages)
    if not isinstance(raw_languages, (list, tuple, set)):
        raw_languages = []
    result["languages"] = sorted({str(value) for value in raw_languages if str(value).strip()}, key=str.casefold)
    language_bytes = project.get("language_bytes", project.get("languages_bytes"))
    if isinstance(language_bytes, dict):
        clean_bytes = {}
        for language, count in language_bytes.items():
            try:
                number = int(count)
            except (TypeError, ValueError, OverflowError):
                continue
            if isinstance(language, str) and language.strip() and number > 0:
                clean_bytes[language.strip()] = number
        result["language_bytes"] = clean_bytes or None
    else:
        result["language_bytes"] = None
    for key in ("stargazers_count", "stars", "star_count"):
        try:
            count = int(project[key])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if count >= 0:
            result["stargazers_count"] = count
            break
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
    universe_previous_layout: dict[str, object] | None = None,
    universe_history: dict[str, object] | None = None,
) -> dict[str, object]:
    output_root = Path(output_root) if output_root is not None else ROOT
    output_root.mkdir(parents=True, exist_ok=True)
    source_root = Path(source_root) if source_root is not None else None
    project_root = source_root or ROOT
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
<body><header><nav><a class="brand" href="../../">Awesome Indie Projects</a><a href="../../catalog.html" data-i18n="nav.catalog">Catalog</a><a href="../../rules.html" data-i18n="nav.rules">Rules</a></nav></header>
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
<body><header><nav><a class="brand" href="./">Awesome Indie Projects</a><a href="catalog.html" data-i18n="nav.catalog">Catalog</a><a href="developers.html" data-i18n="nav.developers">Developers</a></nav></header>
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
<body><header><nav><a class="brand" href="../../">Awesome Indie Projects</a><a href="../../catalog.html" data-i18n="nav.catalog">Catalog</a><a href="../../developers.html" data-i18n="nav.developers">Developers</a></nav></header>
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

    projects_by_category: dict[str, list[dict[str, object]]] = {}
    projects_by_topic: dict[str, list[dict[str, object]]] = {}
    for project in projects:
        projects_by_category.setdefault(str(project.get("category", "")), []).append(project)
        for topic in set(project.get("topics", [])):
            projects_by_topic.setdefault(str(topic), []).append(project)
    category_paths: list[str] = []
    for category in categories:
        category_slug = slug(category)
        matching = projects_by_category.get(category, [])
        entries = "\n".join(
            f'<li><a href="../../projects/{int(p["repository_id"])}/">{esc(p.get("name", ""))}</a>'
            f'<p>{esc(p.get("description", ""))}</p></li>' for p in matching
        ) or '<li class="empty">No projects in this category yet.</li>'
        category_path = f"categories/{category_slug}/index.html"
        category_paths.append(base + f"categories/{category_slug}/")
        html_page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(category)} — Awesome Indie Projects</title><meta name="description" content="Independent software projects in {esc(category)}.">
<link rel="canonical" href="{base}categories/{category_slug}/"><link rel="stylesheet" href="../../style.css"></head>
<body><header><nav><a class="brand" href="../../">Awesome Indie Projects</a><a href="../../catalog.html" data-i18n="nav.catalog">Catalog</a><a href="../../rules.html" data-i18n="nav.rules">Rules</a></nav></header>
<main><p class="eyebrow">CATEGORY</p><h1>{esc(category)}</h1><p>{len(matching)} project(s)</p><ul class="project-list">{entries}</ul></main>
<footer><a href="../../catalog.html">All projects</a></footer></body></html>"""
        target = root / category_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html_page, encoding="utf-8", newline="\n")

    topic_values = sorted(projects_by_topic)
    topic_paths: list[str] = []
    for topic in topic_values:
        topic_slug = slug(topic)
        matching = projects_by_topic[topic]
        entries = "\n".join(
            f'<li><a href="../../projects/{int(p["repository_id"])}/">{esc(p.get("name", ""))}</a>'
            f'<p>{esc(p.get("description", ""))}</p></li>' for p in matching
        )
        topic_path = f"topics/{topic_slug}/index.html"
        topic_paths.append(base + f"topics/{topic_slug}/")
        html_page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(topic)} — Awesome Indie Projects</title><meta name="description" content="Independent software projects tagged {esc(topic)}.">
<link rel="canonical" href="{base}topics/{topic_slug}/"><link rel="stylesheet" href="../../style.css"></head>
<body><header><nav><a class="brand" href="../../">Awesome Indie Projects</a><a href="../../catalog.html" data-i18n="nav.catalog">Catalog</a><a href="../../rules.html" data-i18n="nav.rules">Rules</a></nav></header>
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
<body><header><nav><a class="brand" href="./">Awesome Indie Projects</a><a href="catalog.html" data-i18n="nav.catalog">Catalog</a><a href="universe.html" data-i18n="nav.universe">Project Universe</a><a href="developers.html" data-i18n="nav.developers">Developers</a><a href="rules.html" data-i18n="nav.rules">Rules</a><a href="https://github.com/TPECKA180/awesome-indie-projects" data-i18n="nav.github">GitHub</a></nav></header>
<main class="home-main"><section class="hero-grid">
<div class="hero-copy"><p class="eyebrow" data-i18n="home.eyebrow">INDEPENDENT SOFTWARE · SEARCHED FAIRLY</p><h1 data-i18n="home.title">Find the right tool.<br><em>Describe what you need.</em></h1>
<p class="lead" data-i18n="home.lead">Search independent GitHub software in everyday language. AIP matches your request against project details in your browser. Popularity does not boost a result.</p>
<form class="search-box" id="home-search" action="catalog.html" method="get" role="search"><div class="search-controls"><label class="search-line"><svg class="search-symbol" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="10.8" cy="10.8" r="6.8" stroke="currentColor" stroke-width="1.7"/><path d="m16 16 5 5" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg><textarea id="home-query" name="q" rows="1" maxlength="512" required data-i18n-placeholder="home.searchPlaceholder" placeholder="Try ‘compress a video without losing much quality’" aria-label="Describe what software you need" aria-controls="home-suggestions" aria-expanded="false" autocomplete="off"></textarea></label><button class="search-submit" type="submit"><svg viewBox="0 0 24 24" width="17" height="17" fill="none" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg><span data-i18n="home.searchButton">Search</span></button></div><div class="search-suggestions" id="home-suggestions" role="listbox" aria-label="Suggested searches" hidden></div><div class="search-footnote"><span data-i18n="home.searchHint">Use a sentence, a feature, or a problem.</span><span>⌘ / Ctrl + Enter</span></div></form>
<div class="examples"><span class="examples-label" data-i18n="home.examples">Try a search</span><button class="query-chip" type="button" data-query-en="Free screen recorder for Linux" data-query-ru="Бесплатная запись экрана для Linux">Free screen recorder for Linux</button><button class="query-chip" type="button" data-query-en="Compress video without noticeable quality loss" data-query-ru="Сжать видео без заметной потери качества" data-i18n="home.exampleCompress">Compress video without noticeable quality loss</button><button class="query-chip" type="button" data-query-en="Alternative to Photoshop, not GIMP" data-query-ru="Альтернатива Photoshop, не GIMP">Alternative to Photoshop, not GIMP</button></div>
<div class="actions"><a class="button primary" href="https://github.com/TPECKA180/awesome-indie-projects/issues/new/choose" data-i18n="home.submit">Submit a project</a><a class="button" href="catalog.html" data-i18n="home.browse">Browse the catalog</a></div>
<a class="universe-callout" href="universe.html"><span class="universe-callout-icon" aria-hidden="true">✦</span><span><strong data-i18n="home.universe">EXPLORE THE UNIVERSE</strong><small data-i18n="home.universeTeaser">Discover independent software in a living 3D universe.</small></span><span aria-hidden="true">↗</span></a></div>
<aside class="hero-aside"><span class="aside-overline">AIP · OPEN SOFTWARE INDEX</span><div class="fairness-card"><div class="fairness-mark" aria-hidden="true">✳</div><h2 data-i18n="home.fairTitle">Discovery by fit, not fame</h2><p data-i18n="home.fairBody">Every project can be found through its features and description. Stars and follower counts do not influence ranking.</p></div><div class="fairness-stat"><span data-i18n="home.index">Index</span><strong data-i18n="home.indexValue">Independent GitHub projects</strong></div><div class="fairness-stat"><span data-i18n="home.searchKind">Search</span><strong data-i18n="home.searchKindValue">Private · in your browser</strong></div></aside></section>
<section class="stats" aria-label="Catalog statistics"><div><strong>{count}</strong><span data-i18n="home.projects">projects in the catalog</span></div><div><strong>0</strong><span data-i18n="home.stars">minimum stars required</span></div><div><strong>Free</strong><span data-i18n="home.price">free to submit</span></div></section>
<section><div class="section-heading"><h2 data-i18n="home.categories">Explore categories</h2><a href="catalog.html" data-i18n="home.allCategories">View all projects →</a></div><ul class="category-grid">{category_list}</ul></section>
<section class="about-strip"><div><p class="eyebrow" data-i18n="home.aboutTitle">A catalog built for independent software</p><p data-i18n="home.aboutText">AIP is a community catalog of software hosted on GitHub. Search is performed on this page using the published catalog; no query is sent to a search service.</p></div><div><h2>Small projects.<br><em>Big ideas.</em></h2><p>Created by <a href="https://tpecka180.github.io/TPECKA180/">TPECKA180</a>. <a href="rules.html">Read our fair submission rules →</a></p></div></section></main>
<footer><span>Awesome Indie Projects · {generated[:4]}</span><a href="https://github.com/TPECKA180/awesome-indie-projects">Source and updates</a><a href="feed.xml">RSS</a><a href="projects.json">JSON</a></footer></body></html>"""
    (root / "index.html").write_text(page, encoding="utf-8", newline="\n")

    with (root / "catalog.html").open("w", encoding="utf-8", newline="\n") as catalog_file:
        catalog_file.write(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Catalog — Awesome Indie Projects</title><meta name="description" content="Browse independent software projects in the Awesome Indie Projects catalog.">
<link rel="canonical" href="{base}catalog.html"><link rel="stylesheet" href="style.css"><script defer src="catalog_engine.js"></script></head>
<body><header><nav><a class="brand" href="./">Awesome Indie Projects</a><a href="catalog.html" data-i18n="nav.catalog">Catalog</a><a href="universe.html" data-i18n="nav.universe">Project Universe</a><a href="developers.html" data-i18n="nav.developers">Developers</a><a href="rules.html" data-i18n="nav.rules">Rules</a><a href="https://github.com/TPECKA180/awesome-indie-projects" data-i18n="nav.github">GitHub</a></nav></header>
<main class="catalog-main"><div class="catalog-heading"><div><p class="eyebrow">AIP · SEARCH RESULTS</p><h1 data-i18n="catalog.title">Find a project</h1><p>{count} <span data-i18n="catalog.count">projects listed</span></p></div><div class="actions"><a class="button" href="universe.html" data-i18n="nav.universe">Explore the Universe</a><a class="button primary" href="https://github.com/TPECKA180/awesome-indie-projects/issues/new/choose" data-i18n="home.submit">Submit a project</a></div></div>
<div class="catalog-layout"><aside class="filter-panel"><h2 data-i18n="catalog.filters">Refine your search</h2><form class="filters" id="catalogFilters"><label><span data-i18n="catalog.query">Search by need or feature</span><input id="search" type="search" autocomplete="off" data-i18n-placeholder="catalog.placeholder" placeholder="Project, task, feature…"></label>
<label><span data-i18n="catalog.category">Category</span> <input id="category" list="category-options"><datalist id="category-options">{''.join(f'<option value="{esc(c)}">' for c in categories)}</datalist></label>
<label><span data-i18n="catalog.tags">Topics</span> <span class="tag-entry"><input id="topic" list="tag-options" autocomplete="off" aria-label="Add a topic"><button id="add-tag" type="button" aria-label="Add tag" data-i18n="catalog.add">Add</button></span></label><datalist id="tag-options"></datalist>
<div class="selected-tags" id="selected-tags" aria-label="Selected tags" aria-live="polite"></div>
<label><span data-i18n="catalog.language">Programming language</span><input id="language" list="language-options"><datalist id="language-options"></datalist></label>
<label><span data-i18n="catalog.license">License</span><input id="license" list="license-options"><datalist id="license-options"></datalist></label>
<label><input id="match-mode" type="checkbox"><span data-i18n="catalog.any">Match any topic</span></label>
<button type="submit" data-i18n="catalog.submit">Search projects</button></form></aside>
<section class="results-column" aria-label="Search results"><div class="results-toolbar"><p data-i18n="catalog.resultNote">Ranked against the published catalog · no popularity boost</p><p id="search-status" role="status" aria-live="polite">Loading the index…</p></div>
<ul class="project-list" id="projects"><li class="empty" data-i18n="catalog.empty">Describe what you need or choose a filter to get started.</li></ul>
<nav class="pagination" aria-label="Catalog pages"><button id="previous-page" type="button" disabled data-i18n="catalog.previous">Previous</button><span id="page-status">—</span><button id="next-page" type="button" disabled data-i18n="catalog.next">Next</button></nav>
<p class="small" data-i18n="catalog.clientNote">Search indexes run in your browser. Queries are not sent to GitHub or another search service.</p></section></div></main>
<footer><a href="./">Home</a><a href="projects.json">Machine-readable JSON</a></footer></body></html>""")

    rules_html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rules — Awesome Indie Projects</title><meta name="description" content="Published AIP project submission and moderation rules.">
<link rel="canonical" href="{base}rules.html"><link rel="stylesheet" href="style.css"></head>
<body><header><nav><a class="brand" href="./">Awesome Indie Projects</a><a href="catalog.html" data-i18n="nav.catalog">Catalog</a><a href="rules.html" data-i18n="nav.rules">Rules</a></nav></header>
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
    project_locations: dict[int, tuple[str, int]] = {}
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
            shard_bytes = (json.dumps({
                "schema_version": 1, "generated_at": generated, "category": category,
                "offset": offset, "count": len(shard_projects),
                    "projects": [public_catalog_entry(project) for project in shard_projects],
            }, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            shard_path.write_bytes(shard_bytes)
            for record_offset, project in enumerate(shard_projects):
                project_locations[int(project["repository_id"])] = (relative_path, record_offset)
            shard_refs.append({"path": relative_path, "count": len(shard_projects),
                               "bytes": len(shard_bytes), "sha256": hashlib.sha256(shard_bytes).hexdigest()})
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

    # Generate the map from the same catalog snapshot as the search pages. The
    # browser receives only precomputed positions, colors, and bounded edges.
    universe = build_universe(
        {"generated_at": generated, "projects": projects}, category_names,
        previous_layout=universe_previous_layout,
    )
    projects_by_id = {int(project["repository_id"]): project for project in projects}
    for star in universe["stars"]:
        project_id = int(star["id"])
        project = projects_by_id[project_id]
        shard_path, shard_offset = project_locations[project_id]
        star["catalogShard"] = shard_path
        star["shardOffset"] = shard_offset
        public_entry = public_catalog_entry(project)
        star["languages"] = public_entry["languages"]
        star["starCount"] = next((public_entry.get(key) for key in ("stargazers_count", "stars", "star_count") if public_entry.get(key) is not None), None)
        star["addedAt"] = project.get("added_at")
        star["pushedAt"] = project.get("pushed_at")
        star["archived"] = bool(project.get("archived", False))
        star["developer"] = str(project.get("author_login") or str(project.get("full_name") or "").partition("/")[0] or "")
        star["developerId"] = project.get("author_user_id")
    universe_dir = root / "data/universe"
    universe_dir.mkdir(parents=True, exist_ok=True)
    stars_json = json.dumps({"formatVersion": 1, "stars": universe["stars"]}, ensure_ascii=False,
                            separators=(",", ":")).encode("utf-8")
    edges_json = json.dumps({"formatVersion": 1, "edges": universe["connections"]}, ensure_ascii=False,
                            separators=(",", ":")).encode("utf-8")
    # Keep map transfers compact while preserving the existing text-only
    # GitHub publication pipeline. Browsers verify the encoded bytes and then
    # decode gzip locally with the built-in DecompressionStream API.
    stars_bytes = base64.b64encode(gzip.compress(stars_json, compresslevel=9, mtime=0))
    edges_bytes = base64.b64encode(gzip.compress(edges_json, compresslevel=9, mtime=0))
    history = build_compact_universe_history(projects, generated, universe_history)
    history_bytes = (json.dumps(history, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    catalog_index_path = root / "data/catalog/index.json"
    catalog_index_bytes = catalog_index_path.read_bytes()
    manifest = {
        "formatVersion": universe["formatVersion"],
        "catalogVersion": generated,
        "generatedAt": generated,
        "projectCount": universe["summary"]["projectCount"],
        "constellationCount": universe["summary"]["constellationCount"],
        "connectionCount": universe["summary"]["connectionCount"],
        "summary": universe["summary"],
        "constellations": universe["constellations"],
        "files": {
            "stars": {"path": "stars.json.gz.b64", "bytes": len(stars_bytes),
                      "sha256": hashlib.sha256(stars_bytes).hexdigest(),
                      "encoding": "base64+gzip", "uncompressedBytes": len(stars_json)},
            "connections": {"path": "connections.json.gz.b64", "bytes": len(edges_bytes),
                            "sha256": hashlib.sha256(edges_bytes).hexdigest(),
                            "encoding": "base64+gzip", "uncompressedBytes": len(edges_json)},
            "history": {"path": "history.json", "bytes": len(history_bytes),
                        "sha256": hashlib.sha256(history_bytes).hexdigest()},
            "catalogIndex": {"path": "../catalog/index.json", "bytes": len(catalog_index_bytes),
                             "sha256": hashlib.sha256(catalog_index_bytes).hexdigest()},
        },
        "initialDataBytes": len(stars_bytes) + len(edges_bytes) + len(catalog_index_bytes),
        "historySnapshotCount": history["snapshotCount"],
        "historyAvailableFrom": history["historyAvailableFrom"],
        "catalogShardCount": sum(len(item["shards"]) for item in category_index),
        "catalogDetailBytes": sum(int(shard["bytes"]) for item in category_index for shard in item["shards"]),
        "coordinateRule": "Stable ID/topic/category hash; stars and language weights never affect position.",
        "colorRule": "40% category + 60% byte-weighted GitHub Linguist languages in OKLab; missing byte data is reported and uses category color.",
        "luminosityRule": "Logarithmic GitHub star count; missing counts use minimum visible luminosity and are reported.",
    }
    (universe_dir / "stars.json.gz.b64").write_bytes(stars_bytes)
    (universe_dir / "connections.json.gz.b64").write_bytes(edges_bytes)
    (universe_dir / "history.json").write_bytes(history_bytes)
    (universe_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8", newline="\n")
    page_template = project_root / "site/universe/index.html"
    if page_template.is_file():
        universe_assets = (
            project_root / "style.css",
            project_root / "site/site-ui.js",
            project_root / "site/universe/universe.css",
            project_root / "site/universe/universe.js",
        )
        asset_digest = hashlib.sha256(b"\0".join(
            asset.read_bytes() for asset in universe_assets if asset.is_file()
        )).hexdigest()[:16]
        page = page_template.read_text(encoding="utf-8").replace("{{PROJECT_COUNT}}", str(count))
        page = page.replace("{{GENERATED_AT}}", esc(generated))
        page = page.replace("{{UNIVERSE_ASSET_VERSION}}", asset_digest)
        (root / "universe.html").write_text(page, encoding="utf-8", newline="\n")
    for asset in ("universe.js", "universe.css"):
        source = project_root / "site/universe" / asset
        if source.is_file():
            target = root / "universe" / asset
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())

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
            [base, base + "catalog.html", base + "rules.html", base + "developers.html", base + "universe.html"],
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
    stylesheet = project_root / "style.css"
    if stylesheet.is_file():
        (root / "style.css").write_bytes(stylesheet.read_bytes())
    client_script = project_root / "site/catalog_engine.js"
    if client_script.is_file():
        (root / "catalog_engine.js").write_bytes(client_script.read_bytes())
    ui_script = project_root / "site/site-ui.js"
    if ui_script.is_file():
        (root / "site-ui.js").write_bytes(ui_script.read_bytes())
    update_script = project_root / "site/site-update.js"
    if not update_script.is_file():
        update_script = Path(__file__).resolve().with_name("site-update.js")
    (root / "site-update.js").write_bytes(update_script.read_bytes())
    inject_sitewide_ui(root)
    inject_sitewide_jsonld(root, base=base, projects=projects, developers=sorted_developers)
    manifest_path = root / "data/universe/manifest.json"
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    install_site_updates(root)
    for _ in range(4):
        measured_site_bytes = sum(path.stat().st_size for path in root.rglob("*") if path.is_file())
        measured_budget = (
            "critical" if measured_site_bytes >= 900 * 1024 * 1024
            else "warning" if measured_site_bytes >= 800 * 1024 * 1024 else "ok"
        )
        if manifest_data.get("siteBytes") == measured_site_bytes and manifest_data.get("siteBudgetState") == measured_budget:
            break
        manifest_data["siteBytes"] = measured_site_bytes
        manifest_data["siteBudgetState"] = measured_budget
        serialized_manifest = json.dumps(manifest_data, ensure_ascii=False, indent=2) + "\n"
        manifest_path.write_text(serialized_manifest, encoding="utf-8", newline="\n")
    install_site_updates(root)
    return {
        "project_count": count, "developer_count": len(developers), "generated_at": generated,
        "universe": universe["summary"], "universe_layout": universe["layout"],
        "universe_bytes": len(stars_bytes) + len(edges_bytes),
    }


if __name__ == "__main__":
    main()

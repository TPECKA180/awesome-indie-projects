"""Regenerate only AIP-owned README marker regions and compact project parts."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

STATS_START = "<!-- AIP:STATS:START -->"
STATS_END = "<!-- AIP:STATS:END -->"
LIST_START = "<!-- AIP:PROJECTS:START -->"
LIST_END = "<!-- AIP:PROJECTS:END -->"
PART_SIZE = 100


def _replace_region(document: str, start: str, end: str, content: str) -> str:
    if document.count(start) != 1 or document.count(end) != 1:
        raise ValueError(f"README must contain exactly one {start} and one {end} marker")
    left = document.index(start) + len(start)
    right = document.index(end)
    if right < left:
        raise ValueError("README generated markers are out of order")
    return document[:left] + "\n" + content.rstrip() + "\n" + document[right:]


def _md(value: object, limit: int = 500) -> str:
    text = " ".join(str(value or "").split())[:limit]
    return re.sub(r"([\\`*_{}\[\]<>|])", r"\\\1", text)


def generate_readme(catalog: dict[str, Any], template: str) -> dict[str, str]:
    if STATS_START not in template or LIST_START not in template:
        match = re.search(r"(?m)^## Live catalog statistics\s*$", template)
        if not match:
            raise ValueError("README has no dedicated live catalog statistics section")
        next_heading = re.search(r"(?m)^## ", template[match.end():])
        end = match.end() + next_heading.start() if next_heading else len(template)
        section = (
            "\n\n" + STATS_START + "\nGenerated catalog statistics.\n" + STATS_END
            + "\n\n## Compact project directory\n\n" + LIST_START
            + "\nGenerated links to all project parts.\n" + LIST_END + "\n\n"
        )
        template = template[:match.start()] + "## Live catalog statistics" + section + template[end:]
    projects = sorted(catalog.get("projects", []), key=lambda p: (str(p.get("name", "")).casefold(), int(p["repository_id"])))
    categories = sorted({str(p.get("category") or "Other Software") for p in projects}, key=str.casefold)
    generated = str(catalog.get("generated_at") or "not recorded")
    stats = (
        f"- Projects in the canonical catalog: **{len(projects)}**.\n"
        f"- Categories represented: **{len(categories)}**.\n"
        f"- Catalog snapshot timestamp: `{generated}`.\n"
        "- Machine-readable data: [`data/catalog/projects.json`](data/catalog/projects.json), "
        "[direct manifest](data/catalog/direct/manifest.json), "
        "[search and facet indexes](data/catalog/direct/indexes/)."
    )
    chunks: dict[str, str] = {}
    part_names = []
    for offset in range(0, len(projects), PART_SIZE):
        number = offset // PART_SIZE + 1
        name = f"README-PROJECTS/part-{number:03d}.md"
        lines = ["# Awesome Indie Projects — compact directory", "", "Generated from `data/catalog/projects.json`.", ""]
        for project in projects[offset:offset + PART_SIZE]:
            name_text = _md(project.get("name") or "Unnamed project", 160)
            url = str(project.get("url") or "")
            parsed = urlparse(url)
            if parsed.scheme != "https" or parsed.netloc.casefold() != "github.com":
                raise ValueError("README project links must be canonical HTTPS GitHub URLs")
            description = _md(project.get("github_description") or project.get("description") or "", 240)
            category = _md(project.get("category") or "Other Software", 80)
            line = f"- [{name_text}]({url}) — {category}"
            if description:
                line += f" — {description}"
            lines.append(line)
        chunks[name] = "\n".join(lines) + "\n"
        part_names.append(name)
    references = "\n".join(f"- [{name.rsplit('/',1)[1]}]({name})" for name in part_names) or "No projects are listed yet."
    document = _replace_region(template, STATS_START, STATS_END, stats)
    document = _replace_region(document, LIST_START, LIST_END, references)
    chunks["README.md"] = document
    return chunks

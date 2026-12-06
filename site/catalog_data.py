"""Build immutable, block-addressed search data for the public catalog client."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

BLOCK_SIZE = 100


def _tokens(value: object) -> set[str]:
    text = str(value or "").casefold()
    return {token for token in re.findall(r"[\w+#.]{2,}", text, flags=re.UNICODE) if len(token) <= 64}


def _segment(value: str) -> str:
    normalized = value.casefold()
    if not normalized:
        return "_"
    prefix = normalized[:2]
    return prefix if prefix.isascii() and prefix.isalnum() else "_"


def _write_json(root: Path, relative: str, data: Any) -> dict[str, Any]:
    payload = (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return {"path": relative, "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}


def build_catalog_data(projects: list[dict[str, Any]], output_root: Path, *, generated_at: str) -> dict[str, Any]:
    """Write stable record blocks and segmented inverted/facet indexes."""
    base = output_root / "data/catalog/direct"
    base.mkdir(parents=True, exist_ok=True)
    ordered = sorted(projects, key=lambda p: (int(p.get("repository_id", 0))))
    postings: dict[str, dict[str, set[tuple[int, int]]]] = {"search": {}, "tags": {}, "categories": {}, "languages": {}, "licenses": {}}

    for block_number, start in enumerate(range(0, len(ordered), BLOCK_SIZE)):
        entries = ordered[start:start + BLOCK_SIZE]
        block_id = f"b{block_number:06d}"
        compact_entries = []
        for offset, raw in enumerate(entries):
            project = dict(raw)
            repo_id = int(project["repository_id"])
            compact = {
                "repository_id": repo_id,
                "name": str(project.get("name") or "")[:160],
                "url": str(project.get("url") or ""),
                "description": str(project.get("description") or "")[:500],
                "category": str(project.get("category") or "Other Software"),
                "github_topics": sorted(set(project.get("github_topics") or project.get("topics") or ()), key=str.casefold),
                "aip_tags": sorted(set(project.get("aip_tags") or project.get("topics") or ()), key=str.casefold),
                "languages": sorted(set(project.get("languages") or ([project["language"]] if project.get("language") else [])), key=str.casefold),
                "license": project.get("license") or {"spdx_id": project.get("license_spdx") or "Unknown", "name": project.get("license_name") or "Unknown"},
                "verification_status": project.get("verification_status", "Owner Verified"),
            }
            compact_entries.append(compact)
            location = (block_number, offset)
            searchable = [compact["name"], compact["description"], compact["category"], *compact["github_topics"], *compact["aip_tags"], *compact["languages"], compact["license"].get("spdx_id", "")]
            for token in set().union(*(_tokens(part) for part in searchable)):
                postings["search"].setdefault(token, set()).add(location)
            for facet in ("github_topics", "aip_tags", "languages"):
                for value in compact[facet]:
                    key = str(value).casefold()
                    postings["tags"].setdefault(key, set()).add(location)
                    if facet == "languages":
                        postings["languages"].setdefault(key, set()).add(location)
            postings["categories"].setdefault(compact["category"].casefold(), set()).add(location)
            license_key = str(compact["license"].get("spdx_id") or "Unknown")
            postings["licenses"].setdefault(license_key.casefold(), set()).add(location)
        _write_json(base, f"blocks/{block_id}.json", {"schema_version": 1, "projects": compact_entries})

    indexes: dict[str, dict[str, dict[str, list[list[int]]]]] = {name: {} for name in postings}
    for kind, values in postings.items():
        for value, locations in values.items():
            segment = _segment(value)
            indexes[kind].setdefault(segment, {})[value] = [list(pair) for pair in sorted(locations)]
    segments: dict[str, dict[str, Any]] = {}
    for kind, values in indexes.items():
        segments[kind] = {}
        for segment, entries in sorted(values.items()):
            descriptor = _write_json(base, f"indexes/{kind}/{segment}.json", entries)
            segments[kind][segment] = descriptor
    manifest = {
        "schema_version": 1,
        "catalog_version": generated_at,
        "generated_at": generated_at,
        "count": len(ordered),
        "block_size": BLOCK_SIZE,
        "block_count": (len(ordered) + BLOCK_SIZE - 1) // BLOCK_SIZE,
        "segments": segments,
        "search": {"default_mode": "and", "supports_or": True, "tokenization": "unicode-word-v1"},
    }
    _write_json(base, "manifest.json", manifest)
    return manifest

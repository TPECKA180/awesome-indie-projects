"""Build immutable, block-addressed search data for the public catalog client."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

BLOCK_SIZE = 100


def _tokens(value: object) -> set[str]:
    return set(_token_stream(value))


def _token_stream(value: object) -> list[str]:
    text = str(value or "").casefold()
    words = [token for token in re.findall(r"[\w+#.]{2,}", text, flags=re.UNICODE) if len(token) <= 64]
    cjk = re.compile(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]+")
    for run in cjk.findall(text):
        if len(run) <= 16:
            words.extend(run[index:index + 2] for index in range(len(run) - 1))
            if len(run) >= 3:
                words.extend(run[index:index + 3] for index in range(len(run) - 2))
    return words


def _segment(value: str) -> str:
    normalized = value.casefold()
    if not normalized:
        return "_"
    prefix = normalized[:2]
    if prefix.isascii() and prefix.isalnum():
        return prefix
    return "u" + "-".join(format(ord(char), "x") for char in prefix)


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
    # Fielded postings keep search explainable and make BM25F ranking possible
    # without fetching every project block for a broad query.
    field_postings: dict[str, dict[str, dict[tuple[int, int], tuple[int, ...]]]] = {}
    field_length_totals = {name: 0 for name in ("name", "description", "category", "topics", "languages", "license")}
    block_descriptors: list[dict[str, Any]] = []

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
            fields = {
                "name": compact["name"],
                "description": compact["description"],
                "category": compact["category"],
                "topics": " ".join([*compact["github_topics"], *compact["aip_tags"]]),
                "languages": " ".join(compact["languages"]),
                "license": compact["license"].get("spdx_id", ""),
            }
            token_fields: dict[str, list[int]] = {}
            field_lengths: list[int] = []
            for field_index, (field, value) in enumerate(fields.items()):
                field_tokens = _token_stream(value)
                field_lengths.append(len(field_tokens))
                field_length_totals[field] += len(field_tokens)
                for token, count in Counter(field_tokens).items():
                    token_fields.setdefault(token, [0] * len(fields))[field_index] += count
            for token, frequencies in token_fields.items():
                postings["search"].setdefault(token, set()).add(location)
                field_postings.setdefault(token, {})[location] = tuple([*frequencies, *field_lengths])
            for facet in ("github_topics", "aip_tags", "languages"):
                for value in compact[facet]:
                    key = str(value).casefold()
                    postings["tags"].setdefault(key, set()).add(location)
                    if facet == "languages":
                        postings["languages"].setdefault(key, set()).add(location)
            postings["categories"].setdefault(compact["category"].casefold(), set()).add(location)
            license_key = str(compact["license"].get("spdx_id") or "Unknown")
            postings["licenses"].setdefault(license_key.casefold(), set()).add(location)
        block_descriptors.append(_write_json(base, f"blocks/{block_id}.json", {"schema_version": 1, "projects": compact_entries}))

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
    ranked_segments: dict[str, dict[str, Any]] = {}
    ranked_indexes: dict[str, dict[str, list[list[int]]]] = {}
    for token, rows in field_postings.items():
        token_segment = _segment(token)
        ranked_indexes.setdefault(token_segment, {})[token] = [
            [block, offset, *frequencies] for (block, offset), frequencies in sorted(rows.items())
        ]
    for token_segment, entries in sorted(ranked_indexes.items()):
        ranked_segments[token_segment] = _write_json(base, f"indexes/ranking/{token_segment}.json", entries)
    concept_source = Path(__file__).resolve().parents[1] / "data/search/concepts.json"
    concepts_descriptor = None
    dictionary_version = None
    if concept_source.is_file():
        concepts = json.loads(concept_source.read_text(encoding="utf-8"))
        concepts_descriptor = _write_json(base, "dictionary/concepts.json", concepts)
        dictionary_version = concepts.get("schema_version")
    file_descriptors = [
        *block_descriptors,
        *(descriptor for segment_map in segments.values() for descriptor in segment_map.values()),
        *ranked_segments.values(),
    ]
    if concepts_descriptor:
        file_descriptors.append(concepts_descriptor)
    build_id = hashlib.sha256(
        json.dumps(
            {"catalog_version": generated_at, "repository_ids": [int(p["repository_id"]) for p in ordered]},
            separators=(",", ":"), sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    manifest = {
        "schema_version": 1,
        "search_engine_version": "aip-search-candidate-0.1",
        "dictionary_version": dictionary_version,
        "ontology_version": None,
        "build_id": build_id,
        "catalog_version": generated_at,
        "generated_at": generated_at,
        "count": len(ordered),
        "block_size": BLOCK_SIZE,
        "block_count": (len(ordered) + BLOCK_SIZE - 1) // BLOCK_SIZE,
        "blocks": block_descriptors,
        "files": file_descriptors,
        "segments": segments,
        "ranking_segments": ranked_segments,
        "dictionary": concepts_descriptor,
        "ranking": {
            "algorithm": "BM25F-v1",
            "fields": {"name": 3.0, "description": 1.0, "category": 2.0, "topics": 2.0, "languages": 2.0, "license": 0.5},
            "average_lengths": {name: (field_length_totals[name] / len(ordered) if ordered else 0) for name in field_length_totals},
            "b": 0.75,
            "k1": 1.2,
            "popularity_weight": 0,
        },
        "search": {"default_mode": "ranked", "supports_or": True, "supports_negation": True, "tokenization": "unicode-word-v1"},
    }
    _write_json(base, "manifest.json", manifest)
    return manifest

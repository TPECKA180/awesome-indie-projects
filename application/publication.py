"""Prepare a complete, isolated static-site change for a GitHub catalog commit."""
from __future__ import annotations

import importlib.util
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
import os
import time
from datetime import datetime, timezone
import hashlib
import base64
import binascii
import gzip
import zlib

from .github_app import GitHubAppClient
from .readme_engine import generate_readme
from .config import load_universe_history, update_universe_status

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
SITE_BUILDER = ROOT / "site" / "build_site.py"
DEFAULT_SITE_BASE = "https://tpecka180.github.io/awesome-indie-projects/"
SITE_WARN_BYTES = 800 * 1024 * 1024
SITE_CRITICAL_BYTES = 900 * 1024 * 1024
SITE_PUBLISH_CEILING_BYTES = 950 * 1024 * 1024


def read_published_universe_state(root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Restore stable positions and edges from the deployed map for incremental builds."""
    directory = root / "data/universe"
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))

    def read_role(role):
        descriptor = manifest["files"][role]
        name = descriptor["path"]
        if Path(name).name != name:
            raise ValueError("Invalid universe file name")
        raw = (directory / name).read_bytes()
        if len(raw) != descriptor["bytes"] or hashlib.sha256(raw).hexdigest() != descriptor["sha256"]:
            raise ValueError("Universe checksum mismatch: " + role)
        if descriptor.get("encoding") == "base64+gzip":
            raw = gzip.decompress(base64.b64decode(raw, validate=True))
        return json.loads(raw)

    stars = read_role("stars")["stars"]
    edges = read_role("connections")["edges"]
    layout = {str(s["id"]): {"xyz": s["xyz"], "star": s, "neighbors": []} for s in stars}
    for left, right, score in edges:
        layout[str(stars[left]["id"])]["neighbors"].append([stars[right]["id"], score])
    history = read_role("history")
    if len(layout) != manifest["projectCount"]:
        raise ValueError("Universe layout count mismatch")
    return layout, history


def validate_universe_publication(files: dict[str, str]) -> dict[str, int | str]:
    """Validate emitted map data, bounded graph invariants, and every shard hash."""
    required = ("data/universe/manifest.json", "data/catalog/index.json",
                "data/universe/history.json")
    missing = [path for path in required if path not in files]
    if missing:
        raise ValueError("Universe publication is missing: " + ", ".join(missing))
    manifest = json.loads(files[required[0]])
    catalog_index = json.loads(files[required[1]])
    history = json.loads(files[required[2]])
    def decode_map_payload(role: str, member: str) -> list[Any]:
        descriptor = manifest.get("files", {}).get(role)
        if not isinstance(descriptor, dict):
            raise ValueError("Universe manifest is missing the " + role + " descriptor")
        path = "data/universe/" + str(descriptor.get("path", ""))
        content = files.get(path)
        if content is None:
            raise ValueError("Universe descriptor points to a missing file: " + path)
        payload = content.encode("utf-8")
        if len(payload) != int(descriptor.get("bytes", -1)) or hashlib.sha256(payload).hexdigest() != descriptor.get("sha256"):
            raise ValueError("Universe descriptor checksum failed: " + path)
        encoding = descriptor.get("encoding")
        if encoding == "base64+gzip":
            try:
                payload = gzip.decompress(base64.b64decode(payload, validate=True))
            except (binascii.Error, ValueError, OSError, EOFError, zlib.error) as exc:
                raise ValueError("Universe compressed payload is invalid: " + path) from exc
            if len(payload) != int(descriptor.get("uncompressedBytes", -1)):
                raise ValueError("Universe decompressed size failed: " + path)
        elif encoding is not None:
            raise ValueError("Universe uses an unsupported payload encoding: " + str(encoding))
        value = json.loads(payload)
        result = value.get(member) if isinstance(value, dict) else None
        if not isinstance(result, list):
            raise ValueError("Universe payload is missing " + member + ": " + path)
        return result
    stars = decode_map_payload("stars", "stars")
    edges = decode_map_payload("connections", "edges")
    if not isinstance(history.get("snapshots"), list) or not 1 <= len(history["snapshots"]) <= 365:
        raise ValueError("Universe history must contain 1–365 compact snapshots")
    if int(manifest.get("historySnapshotCount", -1)) != len(history["snapshots"]):
        raise ValueError("Universe history snapshot count does not match the manifest")
    if not isinstance(stars, list) or not isinstance(edges, list):
        raise ValueError("Universe stars or connections are malformed")
    project_count = int(manifest.get("projectCount", -1))
    if project_count != len(stars) or int(manifest.get("connectionCount", -1)) != len(edges):
        raise ValueError("Universe manifest counts do not match emitted data")
    if int(catalog_index.get("count", -1)) != project_count:
        raise ValueError("Universe and catalog project counts differ")
    ids = [int(star["id"]) for star in stars]
    if ids != sorted(set(ids)) or any(identifier <= 0 for identifier in ids):
        raise ValueError("Universe project IDs must be positive, unique, and sorted")
    degrees = [0] * len(stars)
    seen: set[tuple[int, int]] = set()
    for edge in edges:
        if not isinstance(edge, list) or len(edge) < 2:
            raise ValueError("Universe contains a malformed connection")
        left, right = int(edge[0]), int(edge[1])
        if left < 0 or right >= len(stars) or left >= right or (left, right) in seen:
            raise ValueError("Universe contains a duplicate or invalid connection")
        seen.add((left, right))
        degrees[left] += 1
        degrees[right] += 1
        if degrees[left] > 5 or degrees[right] > 5:
            raise ValueError("Universe connection degree exceeds five")
    if len(stars) > 1 and any(degree == 0 for degree in degrees):
        raise ValueError("Universe contains an isolated project")
    for role in ("history", "catalogIndex"):
        descriptor = manifest.get("files", {}).get(role)
        if not isinstance(descriptor, dict):
            raise ValueError("Universe manifest is missing the " + role + " descriptor")
        path = "data/universe/" + descriptor.get("path", "") if role != "catalogIndex" else "data/catalog/index.json"
        content = files.get(path)
        if content is None:
            raise ValueError("Universe descriptor points to a missing file: " + path)
        payload = content.encode("utf-8")
        if len(payload) != int(descriptor.get("bytes", -1)) or hashlib.sha256(payload).hexdigest() != descriptor.get("sha256"):
            raise ValueError("Universe descriptor checksum failed: " + path)
    shard_count = 0
    for category in catalog_index.get("categories", []):
        for shard in category.get("shards", []):
            path = str(shard.get("path", ""))
            content = files.get(path)
            if content is None:
                raise ValueError("Catalog detail shard is missing: " + path)
            payload = content.encode("utf-8")
            if len(payload) != int(shard.get("bytes", -1)) or hashlib.sha256(payload).hexdigest() != shard.get("sha256"):
                raise ValueError("Catalog detail shard checksum failed: " + path)
            shard_data = json.loads(content)
            if not isinstance(shard_data.get("projects"), list) or len(shard_data["projects"]) != int(shard.get("count", -1)):
                raise ValueError("Catalog detail shard count failed: " + path)
            shard_count += 1
    return {"projectCount": project_count, "connectionCount": len(edges),
            "isolatedCount": sum(degree == 0 for degree in degrees),
            "minimumDegree": min(degrees, default=0), "maximumDegree": max(degrees, default=0),
            "catalogShardCount": shard_count}


def build_catalog_publication(
    catalog: dict[str, Any], *, source_root: str | Path = ROOT,
    base_url: str = DEFAULT_SITE_BASE, readme_template: str | None = None,
    cache_universe_layout: bool = False, published_layout: bool = False,
) -> dict[str, str]:
    """Build the static site and record measured map metrics for the UI."""
    started = time.perf_counter()
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        update_universe_status(state="Building", buildStartedAt=stamp, lastError="")
    except OSError:
        pass
    try:
        files = _build_catalog_publication_impl(
            catalog, source_root=source_root, base_url=base_url,
            readme_template=readme_template, cache_universe_layout=cache_universe_layout,
            published_layout=published_layout,
        )
        validate_universe_publication(files)
        manifest = json.loads(files["data/universe/manifest.json"])
        summary = manifest.get("summary", {})
        universe_bytes = sum(len(content.encode("utf-8")) for path, content in files.items() if path.startswith("data/universe/"))
        try:
            update_universe_status(
                state="Ready", lastBuildAt=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                catalogVersion=manifest.get("catalogVersion"), projectCount=manifest.get("projectCount"),
                constellationCount=manifest.get("constellationCount"), connectionCount=manifest.get("connectionCount"),
                isolatedCount=summary.get("isolatedCount"), minimumDegree=summary.get("minimumDegree"),
                maximumDegree=summary.get("maximumDegree"), averageDegree=summary.get("averageDegree"),
                languageBytesCoverage=summary.get("languageBytesCoverage"), starCountCoverage=summary.get("starCountCoverage"),
                missingLanguageBytes=summary.get("missingLanguageBytes"), missingStarCounts=summary.get("missingStarCounts"),
                universeDataBytes=universe_bytes, generatedSiteBytes=manifest.get("siteBytes"),
                buildSeconds=round(time.perf_counter() - started, 3), lastError="",
            )
        except OSError:
            pass
        return files
    except Exception as exc:
        try:
            update_universe_status(
                state="Error", lastError=(type(exc).__name__ + ": " + str(exc))[:500],
                buildSeconds=round(time.perf_counter() - started, 3),
            )
        except OSError:
            pass
        raise


def _build_catalog_publication_impl(
    catalog: dict[str, Any], *, source_root: str | Path = ROOT,
    base_url: str = DEFAULT_SITE_BASE, readme_template: str | None = None,
    cache_universe_layout: bool = False, published_layout: bool = False,
) -> dict[str, str]:
    """Render all public pages in a temporary directory without editing the checkout."""
    if not isinstance(catalog, dict) or not isinstance(catalog.get("projects"), list):
        raise ValueError("Catalog must contain a projects list")
    seen: set[int] = set()
    for project in catalog["projects"]:
        try:
            repository_id = int(project["repository_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Every catalog project needs a numeric repository ID") from exc
        if repository_id <= 0 or repository_id in seen:
            raise ValueError("Catalog repository IDs must be positive and unique")
        seen.add(repository_id)

    spec = importlib.util.spec_from_file_location("aip_site_builder", SITE_BUILDER)
    if spec is None or spec.loader is None:
        raise RuntimeError("The bundled AIP site generator could not be loaded")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)

    files = {
        "data/catalog/projects.json": json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
    }
    direct_catalog_doc = Path(source_root) / "docs/DIRECT_CATALOG.md"
    if direct_catalog_doc.is_file():
        files["docs/DIRECT_CATALOG.md"] = direct_catalog_doc.read_text(encoding="utf-8")
    readme_path = Path(source_root) / "README.md"
    if readme_template is not None:
        files.update(generate_readme(catalog, readme_template))
    elif readme_path.is_file():
        files.update(generate_readme(catalog, readme_path.read_text(encoding="utf-8")))
    previous_layout: dict[str, Any] | None = None
    universe_history = load_universe_history()
    if published_layout:
        previous_layout, universe_history = read_published_universe_state(Path(source_root))
    layout_path = None
    if cache_universe_layout and Path(source_root).resolve() == ROOT.resolve():
        from .config import universe_layout_path

        layout_path = universe_layout_path()
        if layout_path.is_file():
            try:
                previous_layout = json.loads(layout_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                previous_layout = None
    with TemporaryDirectory(prefix="aip-publish-") as temporary:
        root = Path(temporary)
        build_result = builder.main(
            output_root=root, source_root=Path(source_root),
            catalog_data=catalog, base_url=base_url,
            universe_previous_layout=previous_layout, universe_history=universe_history,
        )
        generated_paths = sorted(path for path in root.rglob("*") if path.is_file())

        def read_generated(path: Path) -> tuple[str, str]:
            relative = path.relative_to(root).as_posix()
            try:
                return relative, path.read_text(encoding="utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError(f"Generated publication file is not UTF-8: {relative}") from exc
        with ThreadPoolExecutor(max_workers=min(16, max(1, len(generated_paths)))) as pool:
            for relative, content in pool.map(read_generated, generated_paths):
                files[relative] = content
    if layout_path is not None and isinstance(build_result.get("universe_layout"), dict):
        temporary_layout = layout_path.with_suffix(".tmp")
        temporary_layout.write_text(
            json.dumps(build_result["universe_layout"], ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary_layout, layout_path)

    universe_manifest_path = "data/universe/manifest.json"
    if universe_manifest_path in files:
        site_bytes = sum(len(content.encode("utf-8")) for content in files.values())
        if site_bytes >= SITE_PUBLISH_CEILING_BYTES:
            largest = sorted(
                ((len(content.encode("utf-8")), path) for path, content in files.items()), reverse=True
            )[:5]
            raise ValueError(
                "Generated site exceeds the 950 MB publication ceiling: "
                + str(site_bytes) + " bytes; largest files: "
                + ", ".join(f"{path} ({size} bytes)" for size, path in largest)
            )
        # The builder has already fingerprinted this manifest into every page.
        # Keep its bytes intact after versioning; enforce the publication limit separately.
    return GitHubAppClient._validate_catalog_files(files)

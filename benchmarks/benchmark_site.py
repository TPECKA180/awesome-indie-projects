"""Synthetic static-site build benchmark; no GitHub requests or repository writes."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import time
import tracemalloc
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("aip_site_builder", ROOT / "site" / "build_site.py")
assert SPEC and SPEC.loader
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


def synthetic_catalog(count: int) -> dict[str, object]:
    # One shared author and topic keep taxonomy cardinality constant while every
    # project still exercises its HTML page, badge, JSON row, sitemap, and feed.
    return {
        "generated_at": "2026-12-05T00:00:00Z",
        "projects": [
            {
                "repository_id": n,
                "name": f"Synthetic Project {n:06d}",
                "url": f"https://github.com/aip-benchmark/project-{n:06d}",
                "description": "Synthetic benchmark data only; no real project.",
                "category": "Developer Tools",
                "topics": ["python"],
                "status": "active",
                "added_at": "2026-12-05T00:00:00Z",
                "author_user_id": 987654321,
                "author_login": "synthetic-author",
                "author_profile_url": "https://github.com/synthetic-author",
            }
            for n in range(1, count + 1)
        ],
    }


def benchmark_size(count: int, parent: Path) -> dict[str, object]:
    out = parent / str(count)
    catalog = synthetic_catalog(count)
    tracemalloc.start()
    started = time.perf_counter()
    result = BUILDER.main(
        output_root=out,
        source_root=ROOT,
        catalog_data=catalog,
        base_url="https://example.invalid/aip/",
    )
    elapsed = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    files = [path for path in out.rglob("*") if path.is_file()]
    byte_count = sum(path.stat().st_size for path in files)
    expected_project_files = count * 2  # one HTML page and one SVG badge per project
    index = json.loads((out / "data/catalog/index.json").read_text(encoding="utf-8"))
    shard_count = 0
    for category in index["categories"]:
        for shard in category["shards"]:
            shard_path = out / shard["path"]
            if shard_path.stat().st_size > 1_000_000:
                raise RuntimeError(f"publication shard exceeds 1 MB: {shard_path}")
            shard_data = json.loads(shard_path.read_text(encoding="utf-8"))
            shard_count += len(shard_data["projects"])
    if (result["project_count"] != count or index["count"] != count
            or shard_count != count or len(files) < expected_project_files):
        raise RuntimeError(f"incomplete render for {count}: {result}, {len(files)} files")
    return {
        "projects": count,
        "seconds": round(elapsed, 3),
        "projects_per_second": round(count / elapsed, 1) if elapsed else None,
        "python_peak_mib": round(peak / (1024 * 1024), 2),
        "files_written": len(files),
        "output_mib": round(byte_count / (1024 * 1024), 2),
        "verified_projects": result["project_count"],
        "verified_developers": result["developer_count"],
        "verified_sharded_projects": shard_count,
        "taxonomy_categories": len(index["categories"]),
        "shard_files": sum(len(category["shards"]) for category in index["categories"]),
    }


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="aip-site-benchmark-") as temporary:
        results = [benchmark_size(n, Path(temporary)) for n in (1_000, 10_000, 100_000)]
    print(json.dumps({"synthetic": True, "github_requests": 0, "results": results}, indent=2))


if __name__ == "__main__":
    main()

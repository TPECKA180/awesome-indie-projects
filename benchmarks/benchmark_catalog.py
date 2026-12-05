"""Synthetic SQLite catalog read benchmark; it makes no GitHub requests."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import time
import tracemalloc
from pathlib import Path

from engine.aip.store import CatalogStore


def seed_projects(path: Path, count: int) -> float:
    store = CatalogStore(path)
    now = "2026-12-05T00:00:00+00:00"
    started = time.perf_counter()
    with store.connect() as db:
        db.executemany(
            """INSERT INTO projects(repository_id,name,url,description,category,topics_json,
               status,added_at,source,author_user_id,author_login,owner_id,owner_type)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                (n, f"Synthetic project {n}", f"https://github.com/example/project-{n}",
                 "Synthetic benchmark data only.", "Developer Tools", '["python"]',
                 "active", now, "benchmark", n, f"author-{n}", n, "User")
                for n in range(1, count + 1)
            ),
        )
    return time.perf_counter() - started


def benchmark_size(count: int, root: Path) -> dict[str, object]:
    db_path = root / f"catalog-{count}.sqlite3"
    seed_seconds = seed_projects(db_path, count)
    store = CatalogStore(db_path)

    started = time.perf_counter()
    counts = store.dashboard_counts()
    count_seconds = time.perf_counter() - started

    tracemalloc.start()
    started = time.perf_counter()
    projects = store.list_projects()
    list_seconds = time.perf_counter() - started
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return {
        "records": count,
        "seed_seconds": round(seed_seconds, 4),
        "dashboard_counts_seconds": round(count_seconds, 4),
        "list_projects_seconds": round(list_seconds, 4),
        "list_projects_records_per_second": round(count / list_seconds, 1) if list_seconds else None,
        "list_projects_peak_python_bytes": peak_bytes,
        "sqlite_file_bytes": db_path.stat().st_size,
        "verified_project_count": counts["projects"],
        "verified_loaded_rows": len(projects),
    }


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="aip-benchmark-") as temporary:
        root = Path(temporary)
        results = [benchmark_size(count, root) for count in (1_000, 10_000, 100_000)]
        print(json.dumps({"synthetic": True, "github_requests": 0, "results": results}, indent=2))


if __name__ == "__main__":
    main()

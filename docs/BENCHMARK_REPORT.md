# Benchmark report

Measured on the Windows development machine on 2026-12-05 with Python 3.12.7. Benchmarks make no GitHub requests and write only temporary data. Values are machine-specific, not service-level guarantees.

## SQLite catalog reads

Reproduce with `.venv\\Scripts\\python.exe benchmarks\\benchmark_catalog.py`. The synthetic test measures seed time, dashboard counts, full `list_projects()` time, Python-tracked peak allocation during that read, and SQLite file size.

| Projects | Seed (s) | Dashboard counts (s) | Full list (s) | Rows/s | Python peak (MiB) | SQLite file (MiB) |
|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 0.0080 | 0.0008 | 0.0174 | 57,439.9 | 1.32 | 0.25 |
| 10,000 | 0.0368 | 0.0032 | 0.1795 | 55,720.3 | 13.20 | 2.01 |
| 100,000 | 0.3234 | 0.0216 | 1.9676 | 50,823.2 | 133.36 | 19.64 |

## Static-site generation

Reproduce with `.venv\\Scripts\\python.exe benchmarks\\benchmark_site.py`. Every synthetic project has a unique repository ID; all records share one synthetic author, category, and topic to keep taxonomy cardinality constant. The benchmark includes project pages, SVG badges, catalog/developer pages, JSON, sitemap, and feed output. It verifies the returned project and developer counts and checks that expected project files were written. Python peak is `tracemalloc` allocation, not total process RSS.

| Projects | Build (s) | Projects/s | Python peak (MiB) | Files | Output (MiB) |
|---:|---:|---:|---:|---:|---:|
| 1,000 | 1.537 | 650.8 | 2.28 | 2,037 | 3.66 |
| 10,000 | 15.785 | 633.5 | 7.83 | 20,055 | 36.39 |
| 100,000 | 169.889 | 588.6 | 74.48 | 200,235 | 364.74 |

An initial run before streaming temporary data structures measured 150.594 seconds and 612.57 MiB Python-tracked peak at 100,000 projects. Streaming developer/catalog JSON, catalog HTML, and sitemap output, removing an unnecessary per-project schema array, and avoiding the project URL map cut the peak by about 88%. Category shards (500 projects per file) add machine-readable copies of the metadata and increase 100,000-record output to 364.74 MiB. All shards were parsed back and verified; every shard was below the publisher's 1 MB per-file cap, and the sum of shard rows equaled the catalog count. The current 100,000-record workload takes 169.889 seconds. A many-author catalog was not measured; unique developer pages increase file count, so these results must not be extrapolated to that shape. Treat large-catalog GitHub publication as a capacity risk until separately tested against GitHub Pages and the repository's size constraints.

## Limits

- The SQLite peak excludes native SQLite allocations and total process memory.
- Site output uses one shared author/category/topic, and a warm local filesystem; it is not a cold-cache or full GitHub Pages deployment test.
- Concurrent reads/writes, slow disks, disk-full behavior, interruption recovery, and soak duration were not benchmarked.
- Synthetic rows contain no actual user submissions or third-party project data.

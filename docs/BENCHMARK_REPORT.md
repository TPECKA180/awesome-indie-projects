# Benchmark report

## SQLite catalog reads

Measured on the Windows development machine on 2026-12-05 with Python 3.12.7 and the local `.venv`. The reproducible synthetic benchmark is `benchmarks/benchmark_catalog.py`; it makes no GitHub requests and writes only temporary databases. Each dataset contains catalog-shaped project rows. The benchmark measures batched seed time, dashboard counts, full `list_projects()` time, Python-tracked peak allocation during that read, and SQLite file size.

| Projects | Seed (s) | Dashboard counts (s) | Full list (s) | Rows/s | Python peak (MiB) | SQLite file (MiB) |
|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 0.0080 | 0.0008 | 0.0174 | 57,439.9 | 1.32 | 0.25 |
| 10,000 | 0.0368 | 0.0032 | 0.1795 | 55,720.3 | 13.20 | 2.01 |
| 100,000 | 0.3234 | 0.0216 | 1.9676 | 50,823.2 | 133.36 | 19.64 |

The queries returned the expected project and row counts at all sizes. Python-tracked peak allocation excludes native SQLite and total process memory. Seed timing uses one `executemany` transaction and is not the time for importing a live submission queue. Static-site generation at 100,000 records, concurrent access, disk-full behavior, and longer soak tests have not been benchmarked.

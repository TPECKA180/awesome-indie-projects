# Changelog

## 1.0.0 — 2026-12-05
- Published the catalog site, GitHub Issue submission form, taxonomy, moderation rules, and machine-readable catalog index and category shards.
- Verified a controlled live submission through ownership checks, a fast-forward catalog publication, generated site deployment, bot response, labels, and issue closure; reverted the temporary listing afterward.
- Added deterministic local moderation with a rolling 168-hour user limit, stable-ID ownership checks, duplicate detection, recoverable remote action journaling, and explicit operator confirmation.
- Added author registry, audit records, backup/restore, security controls, API telemetry, and operational panels to the maintainer's local tool. No Windows application binary is attached to this catalog release.
- Added isolated site generation, bounded category shards, and synthetic benchmarks through 100,000 records.
- Passed 73 automated tests; see [docs/TEST_REPORT.md](docs/TEST_REPORT.md) for live checks and known operating limits.

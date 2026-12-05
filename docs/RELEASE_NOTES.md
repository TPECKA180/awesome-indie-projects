# Release notes

## 1.0.0 — release candidate, not yet certified

### AIP Control Center

- Russian is the default interface language; English remains available.
- Read-only Dry Run inspects GitHub submissions and the published catalog.
- **Process Now** applies a one-time moderation run after confirmation. **Start** enables automatic moderation every 60 seconds after one confirmation; Pause and Stop disable future scheduled runs.
- Moderation decisions use the local deterministic engine and are journaled before GitHub actions.
- Accepted projects and generated catalog, project, category, topic, developer, sitemap, and feed files are prepared in isolation and published in one fast-forward Git commit.
- Rejected submissions receive rule-specific explanations and are closed. Organization projects remain open pending verifiable authorization.
- A recoverable action journal reconciles uncertain responses and avoids duplicate comments, publications, and closures.
- SQLite backup and validated restore preserve a pre-restore safety copy.
- Emergency Stop prevents later actions in the queue; an already in-flight request may still complete.
- Dashboard metrics include local project/submission totals, accepted/rejected outcomes, queued/retry counts, duplicate count, and last successful issue sync. Publication History displays the bounded local publication journal.
- The README links to the machine-readable catalog index and category shards. Category shards contain no more than 500 projects and publish in the same commit as the canonical catalog and site.
- The static-site builder streams large JSON/HTML/XML outputs to reduce peak memory; the full generated-site and shard path was tested through 100,000 synthetic projects.

### Verification still required

- Automated tests currently pass locally; see [TEST_REPORT.md](TEST_REPORT.md) for the exact run.
- RC4 was rebuilt and launched. The earlier packaged candidate's GitHub App connection check and read-only Dry Run passed. RC4's live connection check remains unverified; its EXE and portable ZIP checksums are listed in [TEST_REPORT.md](TEST_REPORT.md).
- One controlled live acceptance Issue verified ownership recheck, the catalog publication commit, deployed project page, bot comment, `aip:accepted` label, and issue closure. A normal revert removed the temporary listing afterward; the closed test Issue remains as an audit record.
- The packaged-app backup/restore drill verified SQLite integrity, restored 0/0 project/submission counts, preserved a 1/1 pre-restore safety copy, and retained GitHub connection settings.
- Synthetic site generation was measured through 100,000 records: the largest run took 169.889 seconds, generated 364.74 MiB of output, and used 74.48 MiB Python-tracked peak memory. See [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md).
- This build is still not a certified 1.0.0 release. Long-running/failure-injection and clean-profile Windows checks, complete operational screens and modes, final build/source parity, portable package, checksum manifest, and release review remain open.

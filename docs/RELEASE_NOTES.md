# Release notes

## 1.0.0 — public catalog release

This release publishes the Awesome Indie Projects catalog, submission form, rules, site, and machine-readable data. It does not include a Windows application binary. The local maintainer tool is used to moderate submissions and publish accepted entries.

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

### Verification

- Automated tests currently pass locally; see [TEST_REPORT.md](TEST_REPORT.md) for the exact run.
- The latest internal maintainer build starts successfully with `PATH` restricted to `C:\Windows\System32`; no Windows binary is attached to this release.
- The current source's GitHub App token and read-only Dry Run passed with access limited to `TPECKA180/awesome-indie-projects`; the queue contained zero submissions and the run made no writes.
- One controlled live acceptance Issue verified ownership recheck, the catalog publication commit, deployed project page, bot comment, `aip:accepted` label, and issue closure. A normal revert removed the temporary listing afterward; the closed test Issue remains as an audit record.
- The packaged-app backup/restore drill verified SQLite integrity, restored 0/0 project/submission counts, preserved a 1/1 pre-restore safety copy, and retained GitHub connection settings.
- Synthetic site generation was measured through 100,000 records: the largest run took 169.889 seconds, generated 364.74 MiB of output, and used 74.48 MiB Python-tracked peak memory. See [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md).
- The catalog currently has zero project listings. Organization submissions remain pending until authority can be verified. Long-running polling and clean-profile Windows tests for the maintainer tool remain future operational checks; see [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

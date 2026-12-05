# Test report

Verification performed on 2026-12-05 using the pinned Windows Python 3.12.7 environment. Live GitHub and website checks were made against the AIP repository only.

## Automated checks

- `.venv\Scripts\python.exe -m pytest -q`: **73 passed**.
- `.venv\Scripts\python.exe -m compileall -q application engine site tests benchmarks`: passed.
- `git diff --check`: passed after the final documentation and metadata updates.
- Coverage includes strict Issue Forms, 14-day age boundaries, rolling 168-hour quotas, ownership/transfer checks, organization-pending behavior, duplicates, taxonomy, audit history, backup/restore, idempotent comments/labels, retry reconciliation, fast-forward publication, emergency stop, Russian UI text, scheduled moderation start/pause, operational panel data, and isolated site generation.

## Live GitHub moderation checks

- Current App token issuance succeeded. The installation was scoped only to `TPECKA180/awesome-indie-projects`.
- Current read-only Dry Run completed successfully with zero open submissions and zero GitHub writes.
- A controlled live acceptance run through the packaged maintainer app verified applicant and owner identity, publication commit, deployed project page, GitHub App response, acceptance label, and issue closure.
- The temporary test catalog entry was removed using a normal revert commit. The public catalog and local database returned to zero projects; the test Issue remains closed as an audit record.
- SQLite backup/restore preserved the pre-restore safety copy. Both restored and safety-copy databases returned `integrity_check=ok`.

## Public site and form

HTTP 200 was observed for the GitHub submission form, site root, catalog, rules, `projects.json`, `developers.json`, `data/catalog/index.json`, `data/catalog/shards/README.md`, `robots.txt`, `sitemap.xml`, and `feed.xml`. The index contains 20 taxonomy categories and zero projects; the public projects and developers JSON files both contain zero records.

## Maintainer application

- The latest one-file internal build was launched successfully with `PATH` restricted to `C:\Windows\System32`; its startup does not depend on a Python command in `PATH`.
- UI tests cover Russian/English translations, live-moderation confirmation, automatic scheduler start and repeated timer ticks, pause behavior, rule summary values, security status, and backup listing.
- A live token/Dry Run was run against current credentials from the pinned Python environment. The latest internal EXE's GUI connection flow was not separately exercised after the panel changes.
- No Windows application binary or portable app archive is attached to the catalog release.

## Synthetic site benchmark

The site renderer and category sharding passed at 1,000, 10,000, and 100,000 synthetic projects. Build times were 1.537 s, 15.785 s, and 169.889 s. The largest run verified 200,235 output files, every category shard below 1 MB, and 74.48 MiB Python-tracked peak memory. Synthetic rows shared one author/category/topic. See [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md) for output-size and workload limitations.

## Known operating limits

- The live catalog currently contains zero listings.
- A clean Windows account, long-running polling soak, and real disk-full/network-loss recovery drills have not been completed. Mocked retry and recovery cases are covered by automated tests.
- Organization authority remains pending unless it can be verified; the current App permissions do not authorize automatic organization publication.
- At 100,000 projects, generation takes about 170 seconds and outputs about 365 MiB; full GitHub publication at that size needs additional capacity validation.

# Catalog 1.0.0 implementation status

Last checked: 2026-12-05.

## Confirmed working

- Public repository `TPECKA180/awesome-indie-projects`; Issues, Discussions, Pages, default `main`, and the repository-scoped GitHub App are configured. GitHub Actions are not used for moderation.
- The submit Issue Form is live. It requires the project name, canonical GitHub URL, ownership authorization statement, one English description, category, topics, and rule agreement.
- The local deterministic rules enforce public/non-empty repositories, strict age greater than 14 days, the rolling 168-hour limit keyed by immutable user ID, ownership and repository identity checks, duplicates, taxonomy, and retryable behavior for unavailable facts.
- A controlled live acceptance run verified ownership recheck, fast-forward publication, generated site deployment, bot response, label, and issue closure. A normal revert removed the temporary project afterward; the closed test Issue remains as an audit record.
- A live GitHub App token check from the current source succeeded and was scoped only to `TPECKA180/awesome-indie-projects`. The latest read-only Dry Run found zero submissions and made no GitHub writes.
- The public site, issue form, catalog JSON, developers JSON, category index, shards README, rules, robots file, sitemap, and feed returned HTTP 200. Catalog and developer counts are both zero; the index lists all 20 taxonomy categories.
- AIP Control Center is a local maintainer tool. Its dashboard, settings, authors, queue, accepted/rejected, duplicate, taxonomy, rule, security, API, publication, audit, and backup panels are implemented. Automatic moderation starts only after operator confirmation and runs every 60 seconds while the app remains open.
- SQLite backup/restore was exercised through the packaged app. The restored database and its safety copy both passed `PRAGMA integrity_check`.
- The latest internal one-file Windows build started with `PATH` restricted to `C:\Windows\System32`. No Windows application binary is attached to the catalog release.
- Automated suite: 73 passed. Static-site sharding was verified at 1,000, 10,000, and 100,000 synthetic projects.

## Known operating limits

- The catalog launches with zero project listings. New submissions enter through the public Issue Form.
- Organization repositories remain pending when representative authority cannot be verified with the installed App permissions.
- The maintainer tool is not a Windows service, tray app, or startup app; it must stay open for scheduled checks.
- A clean Windows account, long-running polling soak, and real disk-full/network-loss recovery drills have not been completed. Mocked retry/recovery cases are covered by automated tests.
- At 100,000 synthetic projects, site generation takes about 170 seconds and produces about 365 MiB. Full GitHub publication at that scale needs additional capacity validation.

## GitHub App identity

An App installation is integration access, not membership as a human account. Its absence from **People/Collaborators** or **Contributors** is expected. The App must remain restricted to `TPECKA180/awesome-indie-projects`.

## Release scope

**Version 1.0.0 covers the public catalog, site, submission form, moderation rules, and machine-readable data. It does not distribute a Windows application binary.** Detailed evidence is in [TEST_REPORT.md](TEST_REPORT.md); published files are linked from the repository [README](../README.md).

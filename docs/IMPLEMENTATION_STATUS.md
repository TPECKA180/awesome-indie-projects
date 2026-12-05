# Implementation status against the AIP prompts

Last checked: 2026-12-05. This is a progress report, not a 1.0.0 certification.

## Confirmed working

- Public repository `TPECKA180/awesome-indie-projects`; Issues, Discussions, Pages, default `main`, and repository-scoped GitHub App are configured. GitHub Actions are not used for moderation.
- The GitHub App connection works from the packaged Windows app. The private key remains in Windows Credential Manager; the key itself was never displayed or copied into the repository.
- The local deterministic engine validates Issue Forms, public/non-empty repositories, strict age greater than 14 days, the rolling 168-hour limit by immutable user ID, repository/owner identity, organization-pending behavior, taxonomy, duplicates, and retryable API failures.
- The app is Russian-first with an English switch. Dry Run is read-only. Live moderation requires explicit confirmation.
- A controlled live acceptance run through the packaged app verified the issue queue, ownership recheck, catalog publication commit, deployed project page, GitHub App comment, label, and issue closure. The temporary catalog change was removed with a normal revert commit; the public catalog currently has zero projects. The test issue remains closed with a test title and audit trail.
- The packaged app's SQLite backup and restore were exercised after that live run. The app preserved a safety copy, restored the pre-test database, and the restored database reported `integrity_check=ok`, zero projects, and zero submissions. The safety copy retained the pre-restore 1/1 counts and also passed integrity check.
- Automated suite: 73 passing tests. SQLite read and static-site build benchmarks cover 1,000, 10,000, and 100,000 records. RC4 was rebuilt and launched with the dynamically imported ElementTree dependency and Russian dashboard. The current source client issued a live installation token restricted to the AIP repository and completed a zero-submission read-only Dry Run; the RC4 GUI connection check remains unverified.
- Live site checks observed the root returning HTTP 200 after cleanup and the temporary project route returning HTTP 404.

## Still incomplete or unverified

- This is not a certified 1.0.0 release. Several navigation panels are informational; there is no complete configurable operating-mode/maintenance console, Windows tray/background service, or startup option. The publication-history screen reads the bounded local publication journal.
- **Start** now enables automatic queue moderation every 60 seconds after one explicit confirmation. **Pause** stops later scheduled runs; **Stop** and Emergency Stop also request cancellation of later actions in the active queue. One-shot **Moderate** and scheduled moderation share the same journaled runner. The updated source still needs a fresh package build and packaged scheduler check.
- Organization authority cannot be confirmed with the narrow App permissions, so organization submissions remain pending and are never automatically published.
- At 100,000 projects, static-site generation takes 170 seconds, writes 365 MiB (including machine-readable shards), and uses 74.5 MiB Python-tracked peak. All shard rows and per-file size limits were verified. Large-catalog full GitHub publication should not be used without a capacity design and a GitHub-hosted large-site test.
- The README points to the machine-readable catalog index and category shards. Each category shard is capped at 500 projects; the full canonical JSON remains for compatibility and moderation reads.
- Additional operational tests are still needed: long-running polling/soak, disk-full and network-loss recovery, broad live rejection/pending cases, and a fresh Windows-profile install. RC4 launched with `PATH` restricted to `C:\\Windows\\System32`, but that did not test a clean profile.
- The live success proves one acceptance workflow, not every error/retry interleaving. The test issue is intentionally retained as a transparent closed audit record.
- The RC4 one-file EXE and portable ZIP are in `F:\\AIP\\BUILD\\AIP-1.0.0-RC4`; their SHA-256 values are recorded in [TEST_REPORT.md](TEST_REPORT.md). The archive was inspected, but a clean-profile launch without Python, long-running polling soak, and live RC4 connection check remain open. No GitHub Release or tag should be created before all blockers are closed.

## GitHub App and project membership

GitHub App installation is integration access, not membership as a human account. Its absence from **People/Collaborators** or **Contributors** is expected. GitHub attributes comments and commits to an App bot identity when the App performs those actions. The App must remain restricted to `TPECKA180/awesome-indie-projects`.

## Readiness

**Release candidate only. Do not tag or describe the current build as a certified 1.0.0 release until the remaining implementation, fresh-install, performance, documentation, and release checks pass.**

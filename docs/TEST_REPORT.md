# Test report

Local verification on Python 3.12.7 and pytest 8.4.2 (2026-12-05):

- python -m pytest -q: **59 passed**, including Control Center Russian/English switching, localized table values, visible-label coverage, safe backup/restore, older-schema migration, remote-action recovery and sanitization, idempotent issue-write reconciliation, no blind mutation retries, allowlisted catalog files, fast-forward commit creation, published-catalog duplicate detection, and isolated site generation.
- python -m compileall -q engine application site tests benchmarks: completed successfully.
- python site/build_site.py: generated the static site successfully with 0 catalog projects.
- PySide6 window construction: succeeded in offscreen mode with 15 navigation screens and an empty database; UI tests check Russian text on all screens and switching back to English.
- PyInstaller one-file windowed executable: rebuilt with the backup/restore flow, launched, and observed with the Russian dashboard and visible **Восстановить базу** action. The restore file picker opened and was cancelled without changing the live database. SHA-256: `5aaf470c899e1a8fb26a354706cc31e71a7d88b34efd4c4353a9c954d91745dc`.
- On 2026-12-05, Windows Credential Manager import and readback were verified using chunked storage for a GitHub App PEM key; the key contents were not logged.
- Mocked GitHub App checks verify RS256 JWT signing, one-repository token scoping, required permission validation, public anonymous requests, and empty-repository detection.
- Ownership tests cover personal owner match/mismatch by stable ID, pending organization submissions, a changed repository identity on issue edit, pre-publish owner changes, and retry on temporary API failure.
- Rule and registry tests cover 13/14/15-day age cases, 167/168-hour boundary, rejected-issue quota persistence, per-user rolling limits across different repositories, username changes with stable ID, exact next eligible timestamp, rendered form checks, injection checks, duplicates, and edit idempotency.
- Site tests verify stable project/category/topic pages and HTML escaping.
- Live GitHub App verification: installation token issued successfully with Issues/Contents write and Metadata read permissions; the actual queue read returned 0 submission Issues and performed no remote writes.
- Public website homepage returned HTTP 200.
- Synthetic SQLite benchmarks completed for 1,000, 10,000, and 100,000 catalog rows; results and limits are recorded in `BENCHMARK_REPORT.md`.
- A Windows file-lock found during benchmark cleanup led to explicit SQLite connection closing; the regression test passes.

This remains an initial unit suite. Restore validation and migration are covered by local synthetic tests; a full system recovery drill covering the EXE, Windows Credential Manager, site regeneration, and GitHub App reconnection remains outstanding. The live integration check covered authentication and an empty read-only queue only. No controlled real issue, full issue-to-publication test, static-site generation scale benchmark, or public release certification has been completed. The static site currently has 0 catalog projects and 0 developer pages.

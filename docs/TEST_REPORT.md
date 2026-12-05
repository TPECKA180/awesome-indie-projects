# Test report

Local verification on Python 3.12.7 and pytest 8.4.2 (2026-12-05):

- python -m pytest -q: **39 passed**, including Control Center Russian/English switching, localized table values, and visible-label coverage.
- python -m compileall -q engine application site tests benchmarks: completed successfully.
- python site/build_site.py: generated the static site successfully with 0 catalog projects.
- PySide6 window construction: succeeded in offscreen mode with 15 navigation screens and an empty database; UI tests check Russian text on all screens and switching back to English.
- PyInstaller one-file windowed executable: rebuilt after the SQLite connection fix and full Control Center localization, then launched and observed with a Russian dashboard, menu, buttons, cards, and status text. SHA-256: `e94ff271c298f6ef5c3b6eca6774992fe2a90ba7d950c600fde57e2a20c0990e`.
- On 2026-12-05, Windows Credential Manager import and readback were verified using chunked storage for a GitHub App PEM key; the key contents were not logged.
- Mocked GitHub App checks verify RS256 JWT signing, one-repository token scoping, required permission validation, public anonymous requests, and empty-repository detection.
- Ownership tests cover personal owner match/mismatch by stable ID, pending organization submissions, a changed repository identity on issue edit, pre-publish owner changes, and retry on temporary API failure.
- Rule and registry tests cover 13/14/15-day age cases, 167/168-hour boundary, rejected-issue quota persistence, per-user rolling limits across different repositories, username changes with stable ID, exact next eligible timestamp, rendered form checks, injection checks, duplicates, and edit idempotency.
- Site tests verify stable project/category/topic pages and HTML escaping.
- Live GitHub App verification: installation token issued successfully with Issues/Contents write and Metadata read permissions; the actual queue read returned 0 submission Issues and performed no remote writes.
- Public website homepage returned HTTP 200.
- Synthetic SQLite benchmarks completed for 1,000, 10,000, and 100,000 catalog rows; results and limits are recorded in `BENCHMARK_REPORT.md`.
- A Windows file-lock found during benchmark cleanup led to explicit SQLite connection closing; the regression test passes.

This remains an initial unit suite. The live integration check covered authentication and an empty read-only queue only. No controlled real issue, full issue-to-publication test, static-site generation scale benchmark, restore verification, or public release certification has been completed. The static site currently has 0 catalog projects and 0 developer pages.

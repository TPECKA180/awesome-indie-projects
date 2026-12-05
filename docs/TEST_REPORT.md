# Test report

Local verification on Python 3.12.7 and pytest 8.4.2 (2026-12-05):

- python -m pytest -q: **37 passed**.
- python -m compileall -q engine application site tests: completed successfully.
- python site/build_site.py: generated the static site successfully with 0 catalog projects.
- PySide6 window construction: succeeded in offscreen mode with 15 navigation screens and an empty database (previous verification).
- PyInstaller one-file windowed executable: built successfully from `run_aip.py`; the internal executable was launched and displayed the connected Dry Run state. SHA-256: `ad312b8401409b88dcc082799c41030872ed50cbb11d3272f9ff6ac014ddf015`.
- On 2026-12-05, Windows Credential Manager import and readback were verified using chunked storage for a GitHub App PEM key; the key contents were not logged.
- Mocked GitHub App checks verify RS256 JWT signing, one-repository token scoping, required permission validation, public anonymous requests, and empty-repository detection.
- Ownership tests cover personal owner match/mismatch by stable ID, pending organization submissions, a changed repository identity on issue edit, pre-publish owner changes, and retry on temporary API failure.
- Rule and registry tests cover 13/14/15-day age cases, 167/168-hour boundary, rejected-issue quota persistence, per-user rolling limits across different repositories, username changes with stable ID, exact next eligible timestamp, rendered form checks, injection checks, duplicates, and edit idempotency.
- Site tests verify stable project/category/topic pages and HTML escaping.
- Live GitHub App verification: installation token issued successfully with Issues/Contents write and Metadata read permissions; the actual queue read returned 0 submission Issues and performed no remote writes.
- Public website homepage returned HTTP 200.

This remains an initial unit suite. The live integration check covered authentication and an empty read-only queue only. No controlled real issue, full issue-to-publication test, scale benchmark, 1,000/10,000/100,000 record benchmark, restore verification, or public release certification has been completed. The static site currently has 0 catalog projects and 0 developer pages.

# Test report

Local verification on Python 3.12.7 and pytest 8.4.2 (2026-12-04):

- python -m pytest -q: **34 passed**.
- python -m compileall -q engine application site tests: completed successfully.
- python site/build_site.py: generated the static site successfully with 0 catalog projects.
- PySide6 window construction: succeeded in offscreen mode with 15 navigation screens and an empty database (previous verification).
- PyInstaller one-file windowed executable: built successfully from the stable `run_aip.py` entry point; SHA-256 recorded beside the internal artifact. Standalone GUI launch of this release build remains unverified.
- On 2026-12-05, Windows Credential Manager import and readback were verified using chunked storage for a GitHub App PEM key; the key contents were not logged.
- Mocked GitHub App checks verify RS256 JWT signing, one-repository token scoping, required permission validation, public anonymous requests, and empty-repository detection.
- Ownership tests cover personal owner match/mismatch by stable ID, pending organization submissions, a changed repository identity on issue edit, pre-publish owner changes, and retry on temporary API failure.
- Rule tests cover 13/14/15-day age cases, 167/168-hour boundary, exact next eligible timestamp, rendered form checks, injection checks, duplicates, and edit idempotency.
- Site tests verify stable project/category/topic pages and HTML escaping.

This is an initial unit suite. No live GitHub App integration, successful standalone EXE launch, full issue-to-publication test, scale benchmark, 1,000/10,000/100,000 record benchmark, or release certification has been completed. The static site was rebuilt with 0 catalog projects and 0 developers.

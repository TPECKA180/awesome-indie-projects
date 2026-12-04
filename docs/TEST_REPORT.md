# Test report

Local verification on Python 3.12.7 and pytest 8.4.2 (2026-12-04):

- python -m pytest -q: **12 passed**.
- python -m compileall -q engine application site tests: completed successfully.
- python site/build_site.py: generated the static site successfully with **0 catalog projects**.
- Coverage includes rendered Issue Form parsing, age exactly 14 days vs. 15 days, stable identity, 167/168-hour quota boundary, idempotent issue edits, duplicate blocking, retry on missing GitHub facts, and persisted submission history.

This is an initial unit suite only. No live GitHub App integration, UI launch, Windows package build, stress test, or site publication check has been completed.

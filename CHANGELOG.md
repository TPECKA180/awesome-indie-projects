# Changelog

## 1.1.7 — 2026-12-06
- Removed repository-age and rolling submission cooldown rejections while preserving ownership, duplicate, visibility, content, and organization checks.
- Accepts up to five topics verified against the submitted repository; topic entry accepts commas and/or spaces. Catalog search autocompletes every indexed repository topic and language, without a static topic allowlist.
- Limits discovery publication to 10 candidates per cycle, saves a durable checkpoint after each candidate, rotates past unchanged sources, and isolates projects owned by TPECKA180 during ordinary discovery.
- Imported 865 new source candidates from the two supplied datasets into the registry with provenance: 658 T2/T3 candidates and 207 legal-review entries. New records remain inactive until source-specific admission evidence exists.
- Reprocessed the existing Living Planet Issue #2 through normal moderation: accepted under ruleset 1.1.7, owner ID verified, project added to the public catalog, and issue closed with the accepted label.
- The maintainer Control Center is not distributed as a Windows download; no executable is attached to this release.

## 1.1.5 — local candidate (not released)
- Added GitHub repository metadata fields, dynamic segmented catalog indexes, a manual catalog re-scan queue, generated README statistics, and sitemap splitting.

## 1.1.0 — local candidate (not released)
- Added the fail-closed Autonomous Vacuum Engine, bounded source parsing, independent project fact lookups, deterministic classification, deduplication, provenance, source journal, and publication recovery.

## 1.0.0 — 2026-12-05
- Published the initial catalog site, issue submission form, moderation rules, and machine-readable catalog.

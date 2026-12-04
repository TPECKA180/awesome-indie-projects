# AIP Algorithmic Brain

Rule set `1.0.0` currently implements deterministic Issue Form parsing and checks for field lengths, allowed category/topics, agreement, canonical GitHub URL, supplied visibility/emptiness/age facts, duplicates, and the rolling 168-hour user limit. Stable GitHub numeric IDs and UTC-aware timestamps are required by the caller. Missing repository facts return `retry`. The caller must supply verified facts from GitHub; no network request is performed by this module.

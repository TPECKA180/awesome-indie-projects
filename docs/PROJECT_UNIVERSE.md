# Project Universe

Project Universe is an optional, separately loaded 3D view of the public AIP catalog. The normal home and catalog pages do not load its map data, shaders, or renderer. The map page loads the small manifest first and requests catalog shards only as needed.

## Architecture

- `engine/aip/universe.py` builds deterministic star coordinates, topic-based neighborhoods, category constellations, weighted colors, and bounded connections locally.
- `site/build_site.py` creates the standalone `universe.html` page, WebGL2 assets, manifest, and sharded project data. The browser renders prepared coordinates and edges; it does not calculate the global graph.
- `site/universe/` contains the separate WebGL2 client, its styles, and generated map data.
- `application/publication.py` builds and validates the map alongside catalog publication. The existing moderation and vacuum publication paths call this shared builder. The Control Center also exposes build, update/rescan, full rebuild, validation, publication, and status actions.
- `data/universe/layout.json` caches project positions locally. Compact history keeps daily aggregate snapshots and project identity sets, with a limit of 365 records; the browser fetches history only when requested.

## Data behavior and current coverage

The map uses repository topics and catalog categories for neighborhoods and constellations. GitHub stars are intended to affect brightness only. GitHub language byte totals and star counts are read from repository facts and carried into catalog records when a re-scan refreshes them. If a record lacks these facts, the renderer uses neutral fallback values; it does not invent a star count or language mix.

The verified local build on 2026-12-12 took 46.916 seconds and used 1,004 projects. It produced 18 populated constellations, 2,071 unique connections, no isolated projects, graph degrees from 1 through 5, and an average degree of 4.125. The complete generated site contained 13,216,887 bytes. The preview manifest measured the same total as the actual output tree. Initial map transfer was 67,786 bytes (46,808 bytes of compressed stars, 14,300 bytes of compressed connections, and the catalog index). Before a metadata refresh, the source catalog had 0/1,004 star counts and 0/1,004 language-byte records; therefore star-luminosity and language-mixture colors use their documented fallback for this snapshot. These facts must be refreshed before interpreting the corresponding visual encoding as live GitHub metadata.

Map stars and connections are transferred as deterministic gzip data wrapped in base64 text so the existing text-only GitHub publisher can publish them without maintaining a second file-transfer path. The browser verifies the encoded size and SHA-256, decompresses locally, then validates the graph. The actual uncompressed and compressed sizes are recorded separately in the manifest. Generator benchmarks on synthetic catalogs are recorded during release validation; they measure CPU generation and serialization, not GPU rendering.

## Scaling measurements

The following measurements are generator-only on this Windows workstation; they do not measure browser FPS, VRAM, interaction latency, or rendered draw calls. The 100,000-project case is synthetic and was not included in the public catalog.

| Projects | Generation time | Connections | Notes |
|---:|---:|---:|---|
| 1,004 real | 46.916 s | 2,071 | Full local site build; 67,786-byte initial map transfer |
| 1,000 synthetic | 0.362 s | 2,071 | Universe generator only |
| 5,000 synthetic | 1.892 s | 10,908 | Universe generator only |
| 10,000 synthetic | 3.922 s | 22,681 | Universe generator only |
| 25,000 synthetic | 10.238 s | 57,638 | Universe generator only |
| 50,000 synthetic | 21.287 s | 115,536 | Universe generator only |
| 100,000 synthetic | 51.794 s | 217,766 | 6,629,268-byte estimated first map transfer |

At 100,000 entries the compressed first transfer is about 1.32 MiB above the preferred 5 MiB target. The current 1,004-project production snapshot is well below it; larger catalogs still need chunked loading or a more compact binary representation. Browser memory, GPU memory, frame rate, mobile controls, and the full 10-scene visual review have not been measured across target devices and must not be presented as verified.

History currently contains one snapshot. Temporal comparisons and growth-dependent Supernova discovery remain unavailable until additional dated snapshots exist. This is shown as missing history rather than simulated growth.

## Build and operate

Open the Windows Control Center and choose **Project Universe**:

1. **Build Universe** generates and validates a map using the current public catalog.
2. **Update Universe** refreshes repository facts and rebuilds the map through the existing catalog rescan path.
3. **Full Rebuild** recalculates the persistent layout.
4. **Validate Universe** checks manifests, shards, checksums, project identities, and graph degree limits.
5. **Publish Universe** sends the validated site files through the existing GitHub App publication pipeline and waits for Pages to serve the matching manifest.
6. **View Universe Status** reports the most recent build, validation, and deployment results.

For update/rescan, GitHub API limits apply. A rescan can require multiple read requests for each repository; leave the Control Center open and watch its progress and API-limit status. A failed or interrupted run must not be reported as a complete refresh.

## Verification snapshot

- Python compilation and the full automated suite are checked during release preparation.
- The JavaScript syntax is checked independently.
- Deferred loading must be verified in browser Network tools: before opening `universe.html`, requests for `data/universe/*` and `site/universe/*` must be zero.
- Browser interaction checks cover loading the map, searching/selecting projects, filters, navigation modes, and narrow layouts.
- Synthetic scaling measurements are not a substitute for browser GPU frame-rate or video-memory benchmarks. Those values must be reported only after measurement on target devices.

## Release status

This document describes the local implementation and the measured local preview. It does not by itself establish that the current map is live on GitHub Pages or that all GitHub metadata has been refreshed. Check the Control Center's deployment status and the live manifest before claiming publication.

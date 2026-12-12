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

The public snapshot was refreshed and verified on 2026-12-12. Its 1,004 projects have star counts for 1,004/1,004 projects and language-byte data for 985/1,004 projects (19 have no language-byte data). It produces 18 populated constellations and 2,113 unique connections, with no isolated projects, graph degrees from 1 through 5, and an average degree of 4.209. The complete generated site measured 16,502,850 bytes; the public repository measured 18,379,557 bytes after the documentation update. The build and validation took 240.675 seconds. Initial data requests total 118,011 bytes: 5,508-byte map manifest, 89,280-byte compressed stars, 16,544-byte compressed connections, and the 6,679-byte catalog index. The map uses the documented neutral fallback only for missing language data; no missing star counts remain in this snapshot.

Map stars and connections are transferred as deterministic gzip data wrapped in base64 text so the existing text-only GitHub publisher can publish them without maintaining a second file-transfer path. The browser verifies the encoded size and SHA-256, decompresses locally, then validates the graph. The actual uncompressed and compressed sizes are recorded separately in the manifest. Generator benchmarks on synthetic catalogs are recorded during release validation; they measure CPU generation and serialization, not GPU rendering.

## Scaling measurements

The following measurements are generator-only on this Windows workstation; they do not measure browser FPS, VRAM, interaction latency, or rendered draw calls. The 100,000-project case is synthetic and was not included in the public catalog.

| Projects | Generation time | Connections | Notes |
|---:|---:|---:|---|
| 1,004 real | 240.675 s | 2,113 | Refreshed public catalog; full build and validation; 118,011-byte initial data requests |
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

- The public home page, catalog page, search JavaScript, stylesheet, pointer, search indexes, Universe page, and map manifest all returned HTTP 200 after publication. The pointer resolves to the same 1,004-project manifest.
- Public project pages for `client-query-cache` (issue #7) and `Mallette` (issue #9) returned HTTP 200.
- The full local automated suite passed 134 tests on 2026-12-12; JavaScript syntax and Python compilation were also checked.
- Deferred loading was verified in the prior browser preview. A full live-browser interaction pass, the 10-scene review, browser GPU frame rate, VRAM, mobile controls, and device compatibility were not measured in this release pass.
- Synthetic scaling measurements are not a substitute for browser GPU frame-rate or video-memory benchmarks. Those values must be reported only after measurement on target devices.

## Release status

The refreshed map and catalog search are published on GitHub Pages. The 1,004-project catalog refresh has 100% star-count coverage and 98.1% language-byte coverage. Full visual/device performance acceptance remains incomplete as listed above.

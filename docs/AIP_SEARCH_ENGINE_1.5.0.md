# AIP Intelligent Search — implementation status

This document records the current browser-side search implementation. The website search can be published independently of the Windows Control Center; the full AIP 1.5.0 application acceptance requirements are not yet met.

## Current implementation

- The static catalog generator builds immutable project blocks and segmented indexes. It indexes the catalog's existing name, description, category, GitHub topics, AIP tags, programming languages, and SPDX license fields.
- The fielded posting format records term frequency and field length for those six fields. The browser applies BM25F with fixed, documented field weights: name 3, description 1, category 2, topics 2, languages 2, license 0.5. Popularity fields are not indexed and the manifest fixes their weight to zero.
- Search results are ranked by text relevance. Exact term hits score above prefixes and one-edit fuzzy matches. Fuzzy matching is bounded to terms with at least five characters and the query is capped at 512 characters.
- A small, project-authored vocabulary maps ten software concepts across ten languages. It is a starter vocabulary, not a general-purpose dictionary. It has no imported third-party lexical data. The file license and its build checksum are recorded with the index manifest.
- Japanese, Chinese, and Korean text receives bounded character n-grams in addition to whole-token indexing.
- A small set of multilingual negation markers removes documents that contain the excluded terms. It does not infer a feature from missing metadata.
- Result cards explain which indexed fields matched. Conditions such as price, subscription, and offline operation are explicitly marked unverified when the catalog does not contain evidence.
- The home page and catalog page use the same search client. Search data is fetched from the site's own static origin; ordinary queries do not call the GitHub API or a remote search service. Query state is represented by the q URL parameter and restored on browser navigation.
- Index generation remains connected to the canonical catalog build. Published projects enter the same blocks and indexes when the generator runs.

## Data snapshot

The current working snapshot was reconciled against the fetched public main catalog. It contains 1,004 unique repository IDs. The 288 local records were all present in the public snapshot; their non-empty local metadata was retained, including the local Owner Verified status for Living Planet. The pre-merge JSON snapshot is kept in the user's temporary directory, not in Git.

## Known gaps against the 1.5.0 prompt

- Ten concepts are not a million-entry dictionary, and ten language labels do not imply broad language coverage. Translations and phrase variants need independent review and a substantially larger sourced vocabulary.
- There is no complete morphological analyzer, typo-layout correction, transliteration engine, query-intent classifier, context resolver, or evidence-backed software knowledge graph.
- The negative query implementation is lexical. It cannot verify pricing, online requirements, or other unsupported attributes and does not provide complete linguistic scope handling.
- There is no separately evaluated BM25 baseline, 1,000-query relevance set, independent holdout, ablation study, or ten-language quality scorecard.
- Alternatives, feature-level project profiles, evidence provenance per property, and confidence-aware hard requirement filtering are not fully implemented.
- The browser client has not yet been validated across the requested physical devices, browsers, and constrained-network cases. GitHub Pages limits, mobile memory use, large-catalog limits, and percentile performance targets have not yet been measured.
- Control Center search administration, incremental update/rollback operations, package recovery, and a production-scale compatibility manifest have not been completed.

## Local static preview measurement (2026-12-12)

- The clean preview of the current 1,004-project snapshot was measured at 13,216,887 bytes, including the shared stylesheet, search index, and compressed Project Universe files. This is a local build measurement, not evidence of deployment by itself.
- The preview includes fielded search indexes and 10 authored concepts across 10 language labels. These numbers describe the shipped feature set only; they do not establish relevance quality or broad multilingual coverage.
- GitHub Pages documents a 1 GB maximum published-site size, so this preview is below that size limit. Other Pages constraints and runtime quality targets still need separate verification: [GitHub Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits).
- The browser client contains no GitHub API search call. This is expected for a static Pages deployment, but does not by itself prove correct deployment, cache behavior, navigation, or compatibility across browsers and devices.

## Release status

Do not tag or describe the full Windows application as v1.5.0 until the remaining acceptance gates above have been implemented and verified. Publishing the current website interface does not complete those application release gates. Existing catalog and moderation state must be preserved during that work.

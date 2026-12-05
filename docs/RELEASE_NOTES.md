# Release notes

## 1.0.0 — release candidate, not yet certified

### AIP Control Center

- Russian is the default interface language; English remains available.
- Read-only Dry Run inspects GitHub submissions and the published catalog.
- Explicitly confirmed moderation applies local deterministic decisions to Issues.
- Accepted projects and generated catalog, project, category, topic, developer, sitemap, and feed files are prepared in isolation and published in one fast-forward Git commit.
- Rejected submissions receive rule-specific explanations and are closed. Organization projects remain open pending verifiable authorization.
- A recoverable action journal reconciles uncertain responses and avoids duplicate comments, publications, and closures.
- SQLite backup and validated restore preserve a pre-restore safety copy.
- Emergency Stop prevents later actions in the queue; an already in-flight request may still complete.

### Verification still required

- All automated tests currently pass locally.
- The packaged Windows application launches and its live GitHub App token check succeeds.
- A controlled real Issue has not yet been processed. Therefore live comment/label/close, catalog publication, generated site visibility, and cleanup have not been verified. This is a release blocker; do not describe this build as a certified 1.0.0 release yet.

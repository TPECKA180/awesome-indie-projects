# API integration

## Implemented read path

`application/github_app.py` creates RS256 App JWTs, exchanges them for short-lived installation tokens, verifies that the token is limited to `TPECKA180/awesome-indie-projects` and has the expected permissions, caches/refreshes tokens, and tracks rate-limit headers. The installed app was verified live on 2026-12-05.

The client paginates open Issues labelled `submission`, filters pull requests, supports ETags, and records the last ETag per page in SQLite. `application/public_api.py` performs public metadata requests for submitted repositories and users. During an authenticated run it reuses the in-memory GitHub App installation token for public reads, increasing the normal API quota without printing or persisting the token; outside that run the client can use anonymous reads. The processor retries temporary API failures instead of treating them as approvals.

## Live moderation and publication

The installed client exposes narrowly scoped, idempotent operations for issue comments, labels, closure, and catalog-file commits. `ModerationRunner` journals actions in SQLite, reconciles uncertain responses, re-fetches the Issue, rechecks repository and owner IDs immediately before publication, and publishes the generated site with the catalog in one fast-forward commit. A controlled test on Issue #1 exercised the complete path: the project appeared in the catalog and public site, the App bot replied, the workflow label was applied, and the Issue was closed. A normal revert removed the temporary project afterward; the remote catalog is empty again. The test Issue remains closed with an explicit integration-test title and audit trail.

Each publication also writes `data/catalog/index.json` and category shards under `data/catalog/shards/`, with at most 500 projects per shard. The index is the machine-readable directory of shard paths and counts; `data/catalog/projects.json` remains the canonical full snapshot for the moderation client, and the website keeps a compatible `projects.json` endpoint. The repository README links to the index and shard directory instead of duplicating project lists.

The packaged executable initially exposed a missing `xml.etree.ElementTree` dependency during this live test. The dependency is now explicitly bundled, and the same scenario succeeded after rebuilding. Automated tests cover the API and recovery components; one successful live run is evidence of integration, not proof of long-term reliability. Keep live moderation behind its explicit confirmation and inspect GitHub's audit history after each run.

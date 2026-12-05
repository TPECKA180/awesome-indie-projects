# API integration

## Implemented read path

`application/github_app.py` creates RS256 App JWTs, exchanges them for short-lived installation tokens, verifies that the token is limited to `TPECKA180/awesome-indie-projects` and has the expected permissions, caches/refreshes tokens, and tracks rate-limit headers. The installed app was verified live on 2026-12-05.

The client paginates open Issues labelled `submission`, filters pull requests, supports ETags, and records the last ETag per page in SQLite. `application/public_api.py` performs anonymous public metadata requests for submitted repositories and users; it does not assume the AIP installation token can read other repositories. The processor retries temporary API failures instead of treating them as approvals.

## Not implemented

The client has no remote mutation methods. It does not post comments, apply/close Issues, create commits, or publish catalog updates. API pagination and the Dry Run path have mocked automated coverage plus a live empty-queue read; a representative end-to-end issue test has not been run. The current token has unused write permissions because those are the App permissions approved during setup; application code remains read-only. Keep Dry Run until mutation code, permission checks, rollback/recovery, and a controlled integration test are complete.

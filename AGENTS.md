# AIP contributor instructions

## Product and constraints
Awesome Indie Projects (AIP) is an independently operated catalog of public GitHub software projects created by TPECKA180. The local Windows application is AIP Control Center; its deterministic rule engine is AIP Algorithmic Brain; its security subsystem is AIP Guardian.

Moderation must remain deterministic. GitHub Actions may host the same AIP rule engine for the autonomous queue. Do not use AI, LLMs, machine learning, paid APIs, or external automation servers as runtime moderators. Codex may help develop and verify the software. Never claim a feature, test, integration, or publication succeeded unless it was performed.

## Architecture
- engine/aip: pure domain rules and parsing. Keep network and GUI code out of the rule engine.
- application: desktop control center and GitHub integration; no business rules in widgets.
- data: catalog and taxonomy source data.
- site: generated static public website; primary content must work without JavaScript.
- tests: deterministic tests and mocked API cases.
- SQLite is the local state store; use UTC timestamps and stable GitHub numeric IDs.
- GitHub App access must be limited to this repository. Store private keys only in Windows protected storage; never log tokens or secrets.
- Hosted moderation uses the repository-scoped GITHUB_TOKEN. The desktop moderator must yield to the hosted queue while automation/config.json enables it. Older installed desktop builds must be updated before they can enforce this guard.

## Moderation invariants
- A submitted repository must be public, exist, and be non-empty.
- Repository age does not reject a valid submission.
- A developer may submit different repositories without a time-based cooldown. Duplicate submissions for the same repository remain blocked and every decision remains in the audit history.
- An edit that changes repository identity is E020 and must be submitted as a new issue.
- A personal repository is accepted only when the issue author's immutable GitHub user ID matches the repository owner's immutable ID.
- Login names, commit history, and contributor activity are not ownership proof.
- Organization repositories remain pending until an authorized representative can be verified. The AIP App has no permission to inspect collaborators in external repositories; never auto-publish without verifiable authority.
- Recheck repository ID and owner ID immediately before publication. Fail closed if either identity changed.
- Author Registry keys are immutable GitHub user IDs. Preserve username history and moderation violations privately.
- Public developer pages may expose only current profile information and published project data. Never publish rejected submissions, violations, quota history, or internal moderation notes.
- Stars, followers, repository popularity, AIP stars, and backlink placement must not enter any decision input.
- Zero stars are allowed; owner submissions use the same rules.
- Invalid or unverifiable data never silently passes. Network uncertainty is retryable, not approval.
- Every decision records rule-set version, input snapshot, reason codes, and timestamp.

## Development
- Target Python 3.12+ on Windows. Pin runtime and build dependencies before publishing.
- Use UTC, stable ordering, explicit timeouts, pagination, ETags, bounded concurrency, and rate-limit backoff for GitHub clients.
- Keep Dry Run as the default until GitHub App integration is verified.
- Tests are required for changes to parser, rules, persistence, API, or publishing. Use mocked GitHub responses; never create large batches of live issues.
- Never commit app keys, access tokens, private user data, local databases, logs, or backups.
- Update documentation when behavior changes; docs must describe implemented behavior, not aspirations.

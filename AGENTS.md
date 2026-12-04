# AIP contributor instructions

## Product and constraints
Awesome Indie Projects (AIP) is an independently operated catalog of public GitHub software projects created by TPECKA180. The local Windows application is AIP Control Center; its deterministic rule engine is AIP Algorithmic Brain; its security subsystem is AIP Guardian.

Moderation must remain deterministic and local. Do not use AI, LLMs, machine learning, paid APIs, GitHub Actions, external automation servers, or Codex as a runtime moderator. Codex may help develop and verify the software. Never claim a feature, test, integration, or publication succeeded unless it was actually performed.

## Architecture
- `engine/aip`: pure domain rules and parsing. Keep network and GUI code out of the rule engine.
- `application/`: future desktop control center and GitHub integration; no business rules in widgets.
- `data/`: catalog and taxonomy source data.
- `site/`: generated static public website; source pages must work without JavaScript.
- `tests/`: deterministic tests and mocked API cases.
- SQLite is the local state store; use UTC timestamps and stable GitHub numeric IDs.
- GitHub App access must be limited to this repository. Store private keys only in Windows protected storage; never log tokens or secrets.

## Moderation invariants
- Public GitHub repository, exists, and is non-empty.
- Age is strictly greater than 14 days (`age > 14 days`), using UTC `created_at`.
- One new submission per stable GitHub user ID in each rolling 168-hour window. Edits to the same issue do not reset quota; changing its repository is a new submission.
- At most one active submission per project and no duplicate catalog identity.
- Zero stars is allowed; popularity never affects decisions. Owner submissions use the same rules.
- Invalid or unverifiable data never silently passes. Network uncertainty is a retryable state, not an acceptance or rejection.
- Every decision records rule-set version, input snapshot, reason codes, and timestamp.

## Development
- Target Python 3.12+ on Windows. Pin runtime and build dependencies before publishing.
- Use UTC, stable ordering, explicit timeouts, pagination, ETags, bounded concurrency, and rate-limit backoff for GitHub clients.
- Keep dry-run as the default until GitHub App integration is verified.
- Tests are required for changes to parser, rules, persistence, API, or publishing. Use mocked GitHub responses; never create large batches of live issues.
- Never commit app keys, access tokens, private user data, local databases, logs, or backups.
- Update documentation when behavior changes; docs must describe implemented behavior, not aspirations.

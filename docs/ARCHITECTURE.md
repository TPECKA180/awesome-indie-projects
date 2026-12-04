# Architecture

The implementation separates pure moderation logic in engine/aip from GitHub transport, SQLite persistence, the PySide6 desktop interface, and static site generation. The rule engine parses the GitHub Issue Form and evaluates submitted metadata against verified facts supplied by callers.

## AIP Ownership Validator

For a personal repository, the immutable numeric GitHub user ID on the issue must match the repository owner's immutable ID returned by GitHub. Login names, commits, and contributor status do not prove ownership. Account renames are resolved to the current profile but retain the same stable ID.

Organization repositories require a separate authorization check. The AIP GitHub App is deliberately installed only on this repository and therefore cannot inspect collaborators or permissions on external repositories. Organization requests remain pending and cannot be auto-published until a verifiable authority mechanism is available. The submitted public evidence URL is recorded as evidence, not considered a verification result.

Before any future publish operation, the application must re-fetch repository metadata and compare both repository ID and owner ID with the initial verification. A change fails closed.

## AIP Author Registry

SQLite stores authors by stable user ID, current profile, first and last submission times, the next eligible time, total and decision counts, username history, violations, and linked published projects. Private author history is not exported. The public Developers directory is generated only from published catalog rows.

## Current state

The local rule engine, initial SQLite store, GitHub App token client, anonymous public metadata client, issue dry-run processor, PySide6 dashboard, and static website generator exist. Live remote writes and catalog publication are not enabled. The GitHub App has not yet been registered or installed.

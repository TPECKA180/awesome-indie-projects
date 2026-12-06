# Database schema

The local SQLite database currently includes:

- submissions: issue ID, immutable author ID and creation timestamp, repository ID, current body hash, and processing state.
- decisions: rule-set version, status, reason codes, input hash, and decision timestamp.
- projects: stable repository ID, owner ID and type, author ID and current login, public metadata, status, source, and first listing time.
- authors: stable GitHub user ID, current username/profile, first and last submission time, and total/accepted/rejected counts. The legacy `next_eligible_at` column remains for migration compatibility only; the application clears and ignores it.
- author_usernames: historical usernames and first/last observed times.
- author_violations: private issue ID, reason code, and time.
- ownership_checks: applicant ID, repository ID, owner ID/type, result, and check time.
- organization_authorization_requests: repository and organization IDs, applicant ID, issue ID, pending state, and optional evidence URL.
- sync_state: ETags and other local synchronization cursors.

Stable user and repository IDs are primary identifiers. Schema creation and added-column migrations are idempotent. Back up the database before future schema upgrades. Private author history and violations are never exported to public site data.

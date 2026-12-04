# Privacy

The local application stores information needed to process submissions, enforce quotas, maintain the catalog, and audit decisions. It stores stable GitHub user and repository IDs, current and prior usernames, submission timestamps, decision counts, reason codes, organization-authorization request state, and issue content hashes in the local database. GitHub issue content may be cached locally.

Author login history and violation records are private maintainer data. Public developer pages may show the current profile, published projects, categories, topics, and first AIP listing date. They must never expose rejected submissions, violations, quota history, or internal moderation notes. Credentials are stored using Windows protected storage and must never be written to logs, backups, or source control.

Retention periods, data export, and deletion procedures must be finalized before live moderation begins. The public catalog contains project metadata, not applicant secrets.

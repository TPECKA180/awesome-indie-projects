# Database schema

SQLite schema is not implemented yet. Planned entities: submissions (issue ID, author ID, immutable creation time, submitted repository ID, current body hash, state), projects (stable repository ID and current metadata), decisions (ruleset, reason codes, input snapshot hash, UTC time), and sync state (ETags and cursor). Apply schema migrations transactionally and back up the database before upgrades.

# Recovery guide

# Recovery guide

## Current backup behavior

In AIP Control Center, choose **Backup / Резервная копия** to create a consistent SQLite copy under the configured local backup directory. Backup creation uses SQLite's online backup API and verifies database integrity before saving the file. Keep backups private because the local database contains non-public moderation history.

## Restore a backup

1. Select **Restore / Восстановить базу** and choose a `.sqlite3` or `.db` backup file.
2. The app checks SQLite integrity, required AIP tables, foreign-key consistency, and shows project/submission counts.
3. Review the confirmation. The current database is copied to a timestamped `aip-pre-restore-...sqlite3` file in the configured local backup directory before replacement.
4. The selected file is copied to a temporary file, schema migrations and checks run on that copy, and only then is it atomically replaced over the live database.

An invalid backup is rejected before the current database is touched. If another process has the database open in WAL mode, restore stops and asks that the other database user be closed first. Do not remove the safety copy until the restored catalog has been reviewed.

## Recovery limits

The GitHub App private key is not included in database backups and cannot be reconstructed from the repository. If it is lost, revoke the old key in GitHub App settings, create a replacement there, and import the replacement into Windows Credential Manager. Never send or commit the key.

The restore path is covered by local tests, but a full system recovery drill covering the EXE, Windows Credential Manager, site regeneration, and GitHub App reconnection remains outstanding.

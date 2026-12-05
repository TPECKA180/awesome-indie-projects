# Recovery guide

# Recovery guide

## Current backup behavior

In AIP Control Center, choose **Backup** to create a consistent SQLite copy under `F:\AIP\BACKUPS`. The app does not yet provide an automated restore workflow. Do not replace the live database while AIP Control Center is running. Keep backups private because the local database contains non-public moderation history.

## Recovery limits

The GitHub App private key is not included in database backups and cannot be reconstructed from the repository. If it is lost, revoke the old key in GitHub App settings, create a replacement there, and import the replacement into Windows Credential Manager. Never send or commit the key.

The current UI does not validate or restore a backup. Until a restore workflow is implemented and tested, keep the current database untouched and seek maintainer assistance before replacing it. The complete application-data recovery process remains unfinished.

# User guide

# AIP Control Center user guide

## Current operating boundary

The internal Windows app connects to the AIP GitHub App and can poll submission Issues. It evaluates submissions locally in **Dry Run**. It does not post comments, close Issues, commit catalog files, or publish site updates. The app must remain open for automatic 60-second polling; it is not a Windows service. At the 2026-12-05 live check, the repository had no open submission Issues.

## First launch and connection

1. Launch `F:\AIP\BUILD\AIP_Control_Center.exe`.
2. The interface starts in Russian. Use the language selector in the sidebar to switch the interface to English.
3. Open **Настройки → Подключение к GitHub** (English: **Settings → GitHub Connection**). App ID and Installation ID are saved locally.
4. Use **Проверить подключение** (English: **Test connection**) to verify the installation token. A successful result does not enable writes.
5. The private key is held in Windows Credential Manager. Do not copy it into the repository or send it in chat.

## Dry Run

- **Dry Run** or **Synchronize** reads the labeled issue queue and evaluates its current submissions locally.
- **Start** enables repeated Dry Runs every 60 seconds while the app remains open.
- **Pause** pauses automatic polling; **Stop** stops it. **Emergency Stop** stops polling immediately.
- Decisions and author history are stored in the local SQLite database. They are not sent back to GitHub.

## Local data and backups

The database is stored at `F:\AIP\DATA\aip-catalog.sqlite3`. **Backup** creates and validates a consistent SQLite copy in `F:\AIP\BACKUPS`. **Restore** checks a selected backup, shows its project and submission counts, asks for confirmation, preserves the current database as a safety copy, and then replaces it. See [RECOVERY_GUIDE.md](RECOVERY_GUIDE.md) for the recovery steps and limits.

## The GitHub App is not a project member

The App is an installed integration rather than a human GitHub account or collaborator. Its absence from the repository's People/Collaborators or Contributors list is expected. Verify installation under GitHub's Installed GitHub Apps/integrations settings. An App bot identity is attributed to actions the App actually performs; this build does not make remote changes.

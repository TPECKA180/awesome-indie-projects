# User guide

# AIP Control Center user guide

## Current operating boundary

The Windows app connects to the AIP GitHub App and reads submission Issues. **Dry Run** is read-only. **Moderate** requires an explicit confirmation, then applies deterministic decisions: it publishes accepted projects and the generated public site in one fast-forward commit, comments and closes rejected Issues, and leaves organization authorization requests open. **Start** enables automatic moderation after one confirmation and processes new submissions every 60 seconds until paused or stopped. The app must remain open. On 2026-12-05, a controlled live submission exercised the acceptance-to-publication path. The temporary listing was removed by a normal revert; the test Issue remains closed as an audit record. Current live catalog and queue counts are zero.

## First launch and connection

1. Launch the maintainer-only internal build at `F:\AIP\BUILD\AIP-1.0.0-INTERNAL\AIP_Control_Center.exe`. The public catalog release does not include this binary.
2. The interface starts in Russian. Use the language selector in the sidebar to switch the interface to English.
3. Open **Настройки → Подключение к GitHub** (English: **Settings → GitHub Connection**). App ID and Installation ID are saved locally.
4. Use **Проверить подключение** (English: **Test connection**) to verify the installation token and its permissions. A successful check alone does not write to GitHub.
5. The private key is held in Windows Credential Manager. Do not copy it into the repository or send it in chat.

## Dry Run

- **Dry Run** reads the labeled issue queue and evaluates its current submissions locally. It never writes to GitHub.
- **Moderate** requires an explicit confirmation, then applies decisions to GitHub. Review every issue result and GitHub's audit history afterward.
- **Start** asks once for confirmation, then enables automatic moderation every 60 seconds while the app remains open.
- **Pause** prevents future scheduled runs; an in-progress request may finish. **Stop** disables the schedule and asks the current moderation queue to stop before its next action. **Emergency Stop** does the same immediately; a request already in flight may still finish.
- Decisions and author history are stored in the local SQLite database. Live moderation also posts decision comments, workflow labels, issue closure, and accepted public catalog data to GitHub.

## Local data and backups

The database is stored at `F:\AIP\DATA\aip-catalog.sqlite3`. **Backup** creates and validates a consistent SQLite copy in `F:\AIP\BACKUPS`. **Restore** checks a selected backup, shows its project and submission counts, asks for confirmation, preserves the current database as a safety copy, and then replaces it. See [RECOVERY_GUIDE.md](RECOVERY_GUIDE.md) for the recovery steps and limits.

The repository README links to the machine-readable catalog index. That index lists bounded category JSON shards under `data/catalog/shards/`; each shard holds at most 500 projects. `data/catalog/projects.json` remains the full snapshot used by the local moderation client.

## The GitHub App is not a project member

The App is an installed integration rather than a human GitHub account or collaborator. Its absence from the repository's People/Collaborators or Contributors list is expected. Verify installation under GitHub's Installed GitHub Apps/integrations settings. GitHub attributes comments and commits to an App bot identity when the App performs those actions.

# Installation

## Windows development build

- Requires Python 3.12 or newer.
- Create an environment and install the pinned app/test dependencies from requirements-lock.txt.
- Run the desktop interface with python -m application.main.
- The local database is stored at F:\AIP\DATA\aip-catalog.sqlite3.
- App ID and Installation ID are stored under the Windows local application data directory. The private key belongs in Windows Credential Manager, imported from Settings in AIP Control Center.

The internal build artifact is F:\AIP\BUILD\AIP_Control_Center.exe. It was launched on 2026-12-05, and the backup/restore entry point was verified in the Russian interface. Its SHA-256 digest is recorded in F:\AIP\BUILD\AIP_Control_Center.sha256. The GitHub connection remains unverified in this rebuilt executable; this is an internal build, not a public release.

## GitHub setup

The AIP Algorithmic Brain GitHub App is registered, privately installed with access to only `TPECKA180/awesome-indie-projects`, and connected in the local app. The App ID and Installation ID are stored in the user's local application data; the PEM key is stored in Windows Credential Manager. See [GITHUB_APP_SETUP.md](GITHUB_APP_SETUP.md) for the verified scope and key-handling notes. The processing path is Dry Run and never writes to GitHub.

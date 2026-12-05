# Installation

## Windows development build

- Requires Python 3.12 or newer.
- Create an environment and install the pinned app/test dependencies from requirements-lock.txt.
- Run the desktop interface with python -m application.main.
- The local database is stored at F:\AIP\DATA\aip-catalog.sqlite3.
- App ID and Installation ID are stored under the Windows local application data directory. The private key belongs in Windows Credential Manager, imported from Settings in AIP Control Center.

Build the one-file Windows app from the repository root with the pinned environment:

```powershell
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --distpath F:\AIP\BUILD --workpath build packaging\AIP_Control_Center.spec
```

The build specification includes the taxonomy data and the site generator required by the accepted-project publication path. It does not contain App IDs, private keys, installation tokens, or the local catalog database.

The maintainer-only internal build artifact is F:\AIP\BUILD\AIP-1.0.0-INTERNAL\AIP_Control_Center.exe. The catalog release does not distribute a Windows application binary or checksum asset.

## GitHub setup

The AIP Algorithmic Brain GitHub App is registered, privately installed with access to only `TPECKA180/awesome-indie-projects`, and connected in the local app. The App ID and Installation ID are stored in the user's local application data; the PEM key is stored in Windows Credential Manager. See [GITHUB_APP_SETUP.md](GITHUB_APP_SETUP.md) for the verified scope and key-handling notes. Dry Run is read-only. **Moderate** requires an explicit confirmation before posting decisions, labels, closures, or a catalog publication commit.

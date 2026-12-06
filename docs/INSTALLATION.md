# Installation

## Windows development build

- Requires Python 3.12 or newer.
- Create an environment and install the pinned app/test dependencies from requirements-lock.txt.
- Run the desktop interface with python -m application.main.
- The local database is stored in the maintainer-selected AIP data directory; set `AIP_DATA_DIRECTORY` to choose another location.
- App ID and Installation ID are stored under the Windows local application data directory. The private key belongs in Windows Credential Manager, imported from Settings in AIP Control Center.

Build the one-file Windows app from the repository root with the pinned environment:

```powershell
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\AIP_Control_Center.spec
```

The build specification includes the taxonomy data and site generator required by the accepted-project publication path. It does not package App IDs, private keys, installation tokens, or the local catalog database.

A final local Windows build (58 131 772 bytes) was verified. It is a local application build and has not been uploaded to a public release. The public catalog and desktop application have separate versions and release paths. The executable contains no App ID, private key, installation token, or local database.

Run the local executable from its build directory or use the **AIP Control Center 1.1.7** shortcut on the Windows desktop. The app uses the existing local database and GitHub App configuration for this Windows profile.

## GitHub setup

The AIP Algorithmic Brain GitHub App is registered, privately installed with access to only `TPECKA180/awesome-indie-projects`, and connected in the local app. The App ID and Installation ID are stored in the user's local application data; the PEM key is stored in Windows Credential Manager. See [GITHUB_APP_SETUP.md](GITHUB_APP_SETUP.md) for the verified scope and key-handling notes. Dry Run is read-only. **Moderate** requires an explicit confirmation before posting decisions, labels, closures, or a catalog publication commit.

# Installation

## Windows development build

- Requires Python 3.12 or newer.
- Create an environment and install the pinned app/test dependencies from requirements-lock.txt.
- Run the desktop interface with python -m application.main.
- The local database is stored at F:\AIP\DATA\aip-catalog.sqlite3.
- App ID and Installation ID are stored under the Windows local application data directory. The private key belongs in Windows Credential Manager, imported from Settings in AIP Control Center.

The current internal build artifact is F:\AIP\BUILD\AIP_Control_Center.exe, built from `run_aip.py` with PyInstaller on 2026-12-04. Its SHA-256 digest is recorded in F:\AIP\BUILD\AIP_Control_Center.sha256. It is not a public release; standalone launch validation is still pending.

## GitHub setup

Follow GITHUB_APP_SETUP.md to register an App with access to only TPECKA180/awesome-indie-projects. Until it is registered and installed, the app cannot connect. The default processing path is Dry Run and never writes to GitHub.

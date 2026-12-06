"""Local non-secret configuration; app private key belongs in Windows Credential Manager."""
from __future__ import annotations

import json
import os
from pathlib import Path


def app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if not base:
        raise RuntimeError("Windows local application data directory is unavailable")
    path = Path(base) / "AIP Control Center"
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_path() -> Path:
    return app_data_dir() / "settings.json"


def load_config() -> dict[str, int]:
    path = config_path()
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {key: int(raw[key]) for key in ("app_id", "installation_id") if raw.get(key)}


def save_config(app_id: int, installation_id: int) -> None:
    config_path().write_text(
        json.dumps({"app_id": int(app_id), "installation_id": int(installation_id)}, indent=2) + "\n",
        encoding="utf-8",
    )


def database_path() -> Path:
    base = os.environ.get("AIP_DATA_DIRECTORY")
    path = (Path(base) / "aip-catalog.sqlite3") if base else Path(r"F:\AIP\DATA\aip-catalog.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def backup_dir() -> Path:
    base = os.environ.get("AIP_DATA_DIRECTORY")
    path = (Path(base) / "backups") if base else Path(r"F:\AIP\BACKUPS")
    path.mkdir(parents=True, exist_ok=True)
    return path

"""Local non-secret configuration; app private key belongs in Windows Credential Manager."""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading

_STATUS_LOCK = threading.Lock()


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
    path = (Path(base) / "aip-catalog.sqlite3") if base else Path(r"G:\AIP\Project-Universe\data\aip-catalog.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def backup_dir() -> Path:
    base = os.environ.get("AIP_DATA_DIRECTORY")
    path = (Path(base) / "backups") if base else Path(r"G:\AIP\Project-Universe\backup")
    path.mkdir(parents=True, exist_ok=True)
    return path


def universe_layout_path() -> Path:
    base = os.environ.get("AIP_DATA_DIRECTORY")
    directory = Path(base) if base else Path(r"G:\AIP\Project-Universe\data")
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "universe-layout.json"


def universe_status_path() -> Path:
    base = os.environ.get("AIP_DATA_DIRECTORY")
    directory = Path(base) if base else Path(r"G:\AIP\Project-Universe\data")
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "universe-status.json"


def universe_history_path() -> Path:
    base = os.environ.get("AIP_DATA_DIRECTORY")
    directory = Path(base) if base else Path(r"G:\AIP\Project-Universe\data")
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "universe-history.json"


def load_universe_history() -> dict[str, object]:
    try:
        value = json.loads(universe_history_path().read_text(encoding="utf-8"))
        return value if isinstance(value, dict) and isinstance(value.get("snapshots"), list) else {}
    except (OSError, ValueError):
        return {}


def save_universe_history(value: dict[str, object]) -> None:
    snapshots = value.get("snapshots")
    repository_ids = value.get("currentRepositoryIds")
    if not isinstance(snapshots, list) or len(snapshots) > 365:
        raise ValueError("Universe history must contain at most 365 compact snapshots")
    if not isinstance(repository_ids, list) or len(repository_ids) > 1_000_000:
        raise ValueError("Universe history has an invalid repository ID checkpoint")
    path = universe_history_path()
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def update_universe_status(**changes: object) -> dict[str, object]:
    """Atomically persist secret-free Project Universe monitoring values."""
    path = universe_status_path()
    with _STATUS_LOCK:
        try:
            current = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            if not isinstance(current, dict):
                current = {}
        except (OSError, ValueError):
            current = {}
        current.update(changes)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, path)
        return current


def load_universe_status() -> dict[str, object]:
    try:
        value = json.loads(universe_status_path().read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}

from application import config


def test_data_directory_override_is_isolated_and_optional(tmp_path, monkeypatch):
    monkeypatch.setenv("AIP_DATA_DIRECTORY", str(tmp_path / "isolated"))
    assert config.database_path() == tmp_path / "isolated" / "aip-catalog.sqlite3"
    assert config.backup_dir() == tmp_path / "isolated" / "backups"
    assert config.database_path().parent.is_dir()
    assert config.backup_dir().is_dir()


def test_default_data_paths_use_the_migrated_g_drive(monkeypatch):
    monkeypatch.delenv("AIP_DATA_DIRECTORY", raising=False)
    assert str(config.database_path()).casefold() == r"g:\aip\project-universe\data\aip-catalog.sqlite3"
    assert str(config.backup_dir()).casefold() == r"g:\aip\project-universe\backup"


def test_universe_status_updates_merge_and_store_without_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("AIP_DATA_DIRECTORY", str(tmp_path / "isolated"))
    config.update_universe_status(state="Ready", projectCount=12)
    config.update_universe_status(lastError="")
    state = config.load_universe_status()
    assert state["state"] == "Ready" and state["projectCount"] == 12
    assert state["lastError"] == "" and "privateKey" not in state and "token" not in state
    assert config.universe_status_path().is_file()

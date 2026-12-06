from application import config


def test_data_directory_override_is_isolated_and_optional(tmp_path, monkeypatch):
    monkeypatch.setenv("AIP_DATA_DIRECTORY", str(tmp_path / "isolated"))
    assert config.database_path() == tmp_path / "isolated" / "aip-catalog.sqlite3"
    assert config.backup_dir() == tmp_path / "isolated" / "backups"
    assert config.database_path().parent.is_dir()
    assert config.backup_dir().is_dir()


def test_default_data_paths_remain_unchanged(monkeypatch):
    monkeypatch.delenv("AIP_DATA_DIRECTORY", raising=False)
    assert str(config.database_path()).casefold() == r"f:\aip\data\aip-catalog.sqlite3"
    assert str(config.backup_dir()).casefold() == r"f:\aip\backups"

import sqlite3
from datetime import datetime, timezone

import pytest

from engine.aip.store import CatalogStore


def add_project(store: CatalogStore, repository_id: int, name: str) -> None:
    store.put_project(
        repository_id=repository_id, name=name, url=f"https://github.com/alice/{name.casefold()}",
        description="A deterministic recovery fixture project.", category="Games", topics=("games",),
        added_at=datetime(2026, 12, 5, tzinfo=timezone.utc), author_user_id=7,
        author_login="alice", owner_id=7, owner_type="User",
    )


def test_restore_validates_backup_preserves_live_database_and_restores_contents(tmp_path):
    live = CatalogStore(tmp_path / "live.sqlite3")
    add_project(live, 1, "Live Project")
    source = CatalogStore(tmp_path / "source.sqlite3")
    add_project(source, 2, "Restored Project")
    backup = source.create_backup(tmp_path / "backups" / "valid.sqlite3")

    result = live.restore_backup(
        backup, safety_backup_path=tmp_path / "backups" / "before-restore.sqlite3",
    )

    assert result["integrity"] == "ok"
    assert result["project_count"] == 1
    assert [row["name"] for row in live.list_projects()] == ["Restored Project"]
    safety = CatalogStore(tmp_path / "backups" / "before-restore.sqlite3")
    assert [row["name"] for row in safety.list_projects()] == ["Live Project"]


def test_invalid_sqlite_file_does_not_change_live_database_or_create_safety_backup(tmp_path):
    live = CatalogStore(tmp_path / "live.sqlite3")
    add_project(live, 1, "Keep This Project")
    invalid = tmp_path / "not-a-database.sqlite3"
    invalid.write_text("this is not SQLite", encoding="utf-8")
    safety = tmp_path / "backups" / "before-restore.sqlite3"

    with pytest.raises(ValueError, match="valid AIP SQLite database"):
        live.restore_backup(invalid, safety_backup_path=safety)

    assert [row["name"] for row in live.list_projects()] == ["Keep This Project"]
    assert not safety.exists()


def test_database_with_missing_aip_tables_is_rejected_without_overwriting_live_data(tmp_path):
    live = CatalogStore(tmp_path / "live.sqlite3")
    add_project(live, 1, "Keep This Project")
    incomplete = tmp_path / "incomplete.sqlite3"
    with sqlite3.connect(incomplete) as db:
        db.execute("CREATE TABLE unrelated (value TEXT)")

    with pytest.raises(ValueError, match="missing required tables"):
        live.restore_backup(incomplete, safety_backup_path=tmp_path / "before.sqlite3")

    assert [row["name"] for row in live.list_projects()] == ["Keep This Project"]


def test_live_database_cannot_be_used_as_its_own_restore_source(tmp_path):
    live = CatalogStore(tmp_path / "live.sqlite3")
    add_project(live, 1, "Keep This Project")

    with pytest.raises(ValueError, match="own backup"):
        live.restore_backup(live.path, safety_backup_path=tmp_path / "before.sqlite3")

    assert [row["name"] for row in live.list_projects()] == ["Keep This Project"]


def test_restore_migrates_an_older_valid_backup_before_replacing_live_database(tmp_path):
    source_path = tmp_path / "older.sqlite3"
    older = CatalogStore(source_path)
    add_project(older, 2, "Older Project")
    with sqlite3.connect(source_path) as db:
        for column in ("author_user_id", "author_login", "owner_id", "owner_type"):
            db.execute(f"ALTER TABLE projects DROP COLUMN {column}")
        db.execute("ALTER TABLE decisions DROP COLUMN details_json")

    live = CatalogStore(tmp_path / "live.sqlite3")
    add_project(live, 1, "Current Project")
    result = live.restore_backup(
        source_path, safety_backup_path=tmp_path / "before-restore.sqlite3",
    )

    assert result["integrity"] == "ok"
    assert [row["name"] for row in live.list_projects()] == ["Older Project"]


def test_backup_creation_never_overwrites_an_existing_file(tmp_path):
    store = CatalogStore(tmp_path / "live.sqlite3")
    target = tmp_path / "backup.sqlite3"
    target.write_text("keep this file", encoding="utf-8")

    with pytest.raises(FileExistsError):
        store.create_backup(target)

    assert target.read_text(encoding="utf-8") == "keep this file"

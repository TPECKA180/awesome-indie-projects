import asyncio
import re
from datetime import datetime, timedelta, timezone

from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem
from PySide6.QtTest import QTest

from application import main as app_main
from application.github_app import GitHubAPIError
from engine.aip.core import Decision


def test_control_center_translates_all_static_views_and_switches_back(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("AIP_DATA_DIRECTORY", str(tmp_path / "aip-data"))
    monkeypatch.setattr(app_main, "database_path", lambda: tmp_path / "catalog.sqlite3")
    monkeypatch.setattr(app_main, "load_config", lambda: {})
    monkeypatch.setattr(app_main, "backup_dir", lambda: tmp_path / "backups")
    monkeypatch.setattr(app_main, "private_key_is_configured", lambda: False)

    window = app_main.MainWindow()
    try:
        assert window.language_choice.currentText() == "Русский"
        assert window.pages["Settings"].findChildren(QLabel)[0].text() == "Подключение к GitHub"
        assert window.pages["API Statistics"].findChildren(QLabel)[0].text() == "Статистика GitHub API"
        publication_history = window.pages["Publication History"].table
        assert publication_history.rowCount() == 0
        assert publication_history.horizontalHeaderItem(0).text() == "Номер заявки"
        brain = window.pages["Algorithmic Brain"].table
        assert brain.rowCount() == 5
        security = window.pages["Security Center"]
        assert security.private_key.text() == "Приватный ключ отсутствует или недоступен."
        backups = window.pages["Backup and Recovery"]
        assert backups.table.rowCount() == 0
        assert backups.status.text() == "Файлов резервных копий"
        vacuum = window.pages["Autonomous Vacuum"]
        assert "Источников, включённых владельцем: 28" in vacuum.status.text()
        assert vacuum.table.item(0, 3).text() == "Включён владельцем: поиск ссылок"
        assert vacuum.table.item(0, 4).text() == "Да"
        assert vacuum.table.item(0, 5).text() == "Отключён"
        vacuum.show_cycle_result({"state": "STOPPED", "reason": "no_activated_operator_sources", "published": False})
        assert "состояние: Остановлен" in vacuum.status.text()
        assert "кандидатов: 0" in vacuum.status.text()
        assert window.dashboard.queue_count.text() == "0"
        assert window.dashboard.error_count.text() == "0"
        assert window.dashboard.duplicate_count.text() == "0"
        assert window.dashboard.last_sync.text() == "Последняя синхронизация: Ещё не выполнялась"
        assert all(app_main.translate_text(label.text(), "Русский") == label.text()
                   for label in window.findChildren(QLabel))
        assert "status" not in [
            table.horizontalHeaderItem(column).text()
            for table in window.findChildren(QTableWidget)
            for column in range(table.columnCount())
        ]
        visible_text = [label.text() for label in window.findChildren(QLabel)]
        visible_text += [button.text() for button in window.findChildren(QPushButton)]
        visible_text += [field.placeholderText() for field in window.findChildren(QLineEdit)]
        visible_text += [
            table.horizontalHeaderItem(column).text()
            for table in window.findChildren(QTableWidget)
            for column in range(table.columnCount())
        ]
        technical_terms = {
            "AIP", "Control", "Center", "GitHub", "App", "API", "ID", "SQLite",
            "SHA", "JWT", "Windows", "RSA", "PEM", "TPECKA", "json", "settings",
            "F", "write", "True", "awesome", "indie", "projects", "BACKUPS",
            "AppData", "Local", "Temp", "UTC", "Users", "pytest", "test",
            "translates", "center", "control", "of", "backups",
        }
        untranslated = sorted({
            word for text in visible_text
            for word in re.findall(r"[A-Za-z]{2,}", text)
            if word not in technical_terms
        })
        assert not untranslated, f"Untranslated interface words: {untranslated}"

        queue = window.pages["Incoming Submissions"].table
        window._task_finished([(12, Decision("rejected", ("E019",)))], "Dry Run completed. No GitHub writes were made.")
        assert "Заявка #12: отклонена" in window.dashboard.detail.text()
        queue.setRowCount(1)
        queue.setItem(0, 5, QTableWidgetItem("accepted"))
        window.apply_translations()
        assert queue.item(0, 5).text() == "принята"

        window.change_language("English")
        assert "owner-enabled source(s); 0 activated" in vacuum.status.text()
        assert "Source:" in vacuum.status.text()
        assert window.pages["Settings"].findChildren(QLabel)[0].text() == "GitHub Connection"
        assert next(button for key, button in window.nav_buttons if key == "Dashboard").text() == "Dashboard"
        assert queue.item(0, 5).text() == "accepted"
        assert "Issue #12: rejected" in window.dashboard.detail.text()

        window._task_finished(
            {"decisions": [(13, Decision("retry", ("remote_action_retry",), details=("module_not_found_qt_plugin",)))]},
            "Moderation completed. Review the issue results and GitHub audit log.", mode="moderation",
        )
        assert window.dashboard.status.text() == "Moderation finished with retryable items. Review the issue results before retrying."
        assert "module_not_found_qt_plugin" in window.dashboard.detail.text()

        window.change_language("Русский")
        assert window.dashboard.status.text() == "Модерация завершилась с заявками для повтора. Перед повторным запуском проверьте результаты."
        assert "Не найден модуль Python: qt_plugin" in window.dashboard.detail.text()
        assert window.pages["Settings"].findChildren(QLabel)[0].text() == "Подключение к GitHub"
        assert next(button for key, button in window.nav_buttons if key == "Dashboard").text() == "Обзор"
        assert "Заявка #13: повторная проверка" in window.dashboard.detail.text()
    finally:
        window.close()
        app.processEvents()


def test_live_moderation_requires_confirmation_and_cancel_does_not_start(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(app_main, "database_path", lambda: tmp_path / "catalog.sqlite3")
    monkeypatch.setattr(app_main, "load_config", lambda: {"app_id": "34", "installation_id": "12"})
    prompts = []
    monkeypatch.setattr(
        app_main.QMessageBox, "warning",
        lambda *args: prompts.append(args) or app_main.QMessageBox.StandardButton.Cancel,
    )
    window = app_main.MainWindow()
    try:
        window.moderate_now()
        assert len(prompts) == 1
        assert "репозиторий AIP на GitHub" in prompts[0][2]
        assert window.current_task is None
        assert window.moderation_stop is None
        assert window.dashboard.status.text() == "Модерация отменена."
        assert any(button.text() == "Модерировать" for button in window.findChildren(QPushButton))
    finally:
        window.close()
        app.processEvents()


def test_automatic_moderation_start_requires_confirmation_and_runs_scheduled_mode(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(app_main, "database_path", lambda: tmp_path / "catalog.sqlite3")
    monkeypatch.setattr(app_main, "load_config", lambda: {"app_id": "34", "installation_id": "12"})
    prompts = []
    result = {"answer": app_main.QMessageBox.StandardButton.Cancel}
    monkeypatch.setattr(
        app_main.QMessageBox, "warning",
        lambda *args: prompts.append(args) or result["answer"],
    )
    window = app_main.MainWindow()
    scheduled = []
    monkeypatch.setattr(window, "_run_moderation", lambda cfg: scheduled.append(cfg))
    try:
        window.timer.setInterval(10)
        window.start()
        assert not window.timer.isActive()
        assert scheduled == []
        assert "каждые 60 секунд" in prompts[0][2]
        assert "10 кандидатов" in prompts[0][2]
        assert "очередь проверяется снова" in prompts[0][2]
        assert "600 секунд" not in prompts[0][2]

        result["answer"] = app_main.QMessageBox.StandardButton.Yes
        window.start()
        assert window.timer.isActive()
        assert len(scheduled) == 1
        assert window.footer_status.text() == "Автомодерация · 60 секунд"
        QTest.qWait(45)
        assert len(scheduled) > 1
        window._task_finished(
            {"decisions": []}, "Moderation completed. Review the issue results and GitHub audit log.",
            mode="moderation",
        )
        assert window.footer_status.text() == "Автомодерация · 60 секунд"
        window.pause()
        assert not window.timer.isActive()
        assert window.footer_status.text() == "Приостановлено · автомодерация"
    finally:
        window.timer.stop()
        window.close()
        app.processEvents()


def test_scheduled_empty_queue_runs_one_vacuum_batch_and_retry_blocks_it(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])

    class FakeClient:
        rate_limit_remaining = 100
        rate_limit_reset = None

        def __init__(self, _cfg):
            pass

        async def installation_token(self):
            return type("Token", (), {"value": "test-token"})()

        async def close(self):
            pass

    class FakeProcessor:
        def __init__(self, _store, _client, public_client=None):
            self.public_client = public_client or type("Public", (), {
                "rate_limit_remaining": 100, "rate_limit_reset": None,
            })()

        async def close(self):
            pass

    class FakeRunner:
        result = []
        failure = None
        calls = 0

        def __init__(self, *_args, **_kwargs):
            pass

        async def process_queue(self):
            self.calls += 1
            if self.failure is not None:
                raise self.failure
            return self.result

    calls = []

    class FakeVacuum:
        failure = None

        def __init__(self, *_args, **_kwargs):
            pass

        async def run_cycle(self):
            calls.append("batch")
            if self.failure is not None:
                raise self.failure
            return {"state": "COMPLETED", "published": False}

    monkeypatch.setattr(app_main, "database_path", lambda: tmp_path / "catalog.sqlite3")
    monkeypatch.setattr(app_main, "load_config", lambda: {})
    monkeypatch.setattr(app_main, "GitHubAppClient", FakeClient)
    monkeypatch.setattr(app_main, "SubmissionProcessor", FakeProcessor)
    monkeypatch.setattr(app_main, "ModerationRunner", FakeRunner)
    monkeypatch.setattr(app_main, "AutonomousVacuumEngine", FakeVacuum)
    window = app_main.MainWindow()
    captured = {}
    monkeypatch.setattr(window, "_launch", lambda factory, *_a, **_kw: captured.update(factory=factory))
    try:
        window.scheduled_mode_state = "running"
        window.vacuum_schedule_enabled = True

        FakeRunner.result = []
        window._run_moderation({})
        result = asyncio.run(captured["factory"]())
        assert len(calls) == 1
        assert result["vacuum_result"]["state"] == "COMPLETED"

        FakeRunner.result = [(object(), Decision("retry", ("api_unavailable",)))]
        window._run_moderation({})
        result = asyncio.run(captured["factory"]())
        assert len(calls) == 1
        assert "vacuum_result" not in result

        FakeRunner.result = []
        FakeVacuum.failure = GitHubAPIError(
            429, "public API rate limit", retry_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        window._run_moderation({})
        result = asyncio.run(captured["factory"]())
        assert result["vacuum_result"]["state"] == "RATE_LIMIT_WAIT"
        assert window.store.get_sync_state("aip_vacuum_public_api_retry_at")
        window._run_moderation({})
        result = asyncio.run(captured["factory"]())
        assert result["vacuum_result"]["state"] == "RATE_LIMIT_WAIT"
        assert len(calls) == 2

        FakeVacuum.failure = None
        FakeRunner.failure = GitHubAPIError(
            429, "app API rate limit", retry_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        window._run_moderation({})
        result = asyncio.run(captured["factory"]())
        assert result["vacuum_result"]["reason"] == "github_app_rate_limit"
        runner_calls = FakeRunner.calls
        window._run_moderation({})
        result = asyncio.run(captured["factory"]())
        assert result["vacuum_result"]["state"] == "RATE_LIMIT_WAIT"
        assert FakeRunner.calls == runner_calls
    finally:
        window.close()
        app.processEvents()

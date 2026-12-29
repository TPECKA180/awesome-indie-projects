from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication

from application import main as app_main


def test_submission_mode_disables_discovery_and_hides_to_tray(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(app_main, "database_path", lambda: tmp_path / "catalog.sqlite3")
    monkeypatch.setattr(app_main, "load_config", lambda: {"app_id": 34, "installation_id": 12})
    monkeypatch.setattr(app_main.QMessageBox, "warning", lambda *args: app_main.QMessageBox.StandardButton.Yes)
    window = app_main.MainWindow()
    calls = []
    monkeypatch.setattr(window, "run_scheduled_moderation", lambda: calls.append("poll"))
    class Tray:
        def showMessage(self, *args):
            calls.append("tray")
        def hide(self):
            pass
    try:
        window.start_submissions()
        assert window.timer.isActive()
        assert window.scheduled_mode_state == "running"
        assert not window.vacuum_schedule_enabled
        assert calls == ["poll"]
        window.tray = Tray()
        event = QCloseEvent()
        window.closeEvent(event)
        assert not event.isAccepted() and calls[-1] == "tray"
        window.tray = None
        window.stop()
        assert not window.timer.isActive()
    finally:
        window._exit_requested = True
        window.close()
        app.processEvents()

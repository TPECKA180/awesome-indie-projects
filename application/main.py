"""AIP Control Center: local moderation dashboard and connection setup."""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QStandardPaths, QThreadPool, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPushButton, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from engine.aip.store import CatalogStore
from .config import backup_dir, database_path, load_config, save_config
from .github_app import AppConfig, GitHubAppClient, store_private_key_in_keyring
from .processor import SubmissionProcessor


NAV_ITEMS = [
    ("Dashboard", "Dashboard"), ("Incoming Submissions", "Incoming Submissions"),
    ("Author Registry", "Author Registry"),
    ("Processing Queue", "Processing Queue"), ("Accepted Projects", "Accepted Projects"),
    ("Rejected Submissions", "Rejected Submissions"), ("Duplicate Detection", "Duplicate Detection"),
    ("Categories and Topics", "Categories and Topics"), ("Algorithmic Brain", "Algorithmic Brain"),
    ("Security Center", "Security Center"), ("API Statistics", "API Statistics"),
    ("Publication History", "Publication History"), ("Audit Log", "Audit Log"),
    ("Settings", "Settings"), ("Backup and Recovery", "Backup and Recovery"),
]

RU = {
    "Dashboard": "Обзор", "Incoming Submissions": "Новые заявки", "Processing Queue": "Очередь",
    "Author Registry": "Реестр авторов",
    "Accepted Projects": "Принятые проекты", "Rejected Submissions": "Отклонённые заявки",
    "Duplicate Detection": "Поиск дубликатов", "Categories and Topics": "Категории и темы",
    "Algorithmic Brain": "Алгоритмическое ядро", "Security Center": "Безопасность",
    "API Statistics": "Статистика API", "Publication History": "История публикаций",
    "Audit Log": "Журнал аудита", "Settings": "Настройки", "Backup and Recovery": "Резервные копии",
    "Start": "Запуск", "Pause": "Пауза", "Stop": "Стоп", "Process Now": "Проверить сейчас",
    "Dry Run": "Пробный запуск", "Synchronize": "Синхронизация", "Backup": "Резервная копия",
    "Emergency Stop": "Аварийная остановка",
}


class WorkerSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class AsyncWorker(QRunnable):
    def __init__(self, coroutine_factory):
        super().__init__()
        self.coroutine_factory = coroutine_factory
        self.signals = WorkerSignals()

    @Slot()
    def run(self):
        try:
            result = asyncio.run(self.coroutine_factory())
            self.signals.finished.emit(result)
        except Exception as exc:
            self.signals.failed.emit(str(exc))


class SettingsPanel(QWidget):
    connection_test_requested = Signal()

    def __init__(self, main_window: "MainWindow"):
        super().__init__()
        self.main = main_window
        layout = QVBoxLayout(self)
        title = QLabel("GitHub Connection")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        hint = QLabel(
            "The GitHub App must be installed only on TPECKA180/awesome-indie-projects. "
            "The private key is stored in Windows Credential Manager and is never written to settings.json."
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        layout.addWidget(hint)
        form = QFormLayout()
        self.app_id = QLineEdit()
        self.installation_id = QLineEdit()
        self.app_id.setPlaceholderText("GitHub App ID")
        self.installation_id.setPlaceholderText("Installation ID")
        form.addRow("App ID", self.app_id)
        form.addRow("Installation ID", self.installation_id)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        save = QPushButton("Save IDs")
        save.clicked.connect(self.save_ids)
        import_key = QPushButton("Import private key")
        import_key.clicked.connect(self.import_key)
        test = QPushButton("Test connection")
        test.clicked.connect(self.connection_test_requested.emit)
        buttons.addWidget(save)
        buttons.addWidget(import_key)
        buttons.addWidget(test)
        layout.addLayout(buttons)
        self.message = QLabel("Connection is not configured.")
        self.message.setWordWrap(True)
        self.message.setObjectName("muted")
        layout.addWidget(self.message)
        layout.addStretch(1)
        self.refresh()

    def refresh(self):
        cfg = load_config()
        self.app_id.setText(str(cfg.get("app_id", "")))
        self.installation_id.setText(str(cfg.get("installation_id", "")))

    @Slot()
    def save_ids(self):
        try:
            app_id = int(self.app_id.text().strip())
            installation_id = int(self.installation_id.text().strip())
            if app_id <= 0 or installation_id <= 0:
                raise ValueError("IDs must be positive integers.")
            save_config(app_id, installation_id)
            self.message.setText("App and installation IDs saved locally.")
        except Exception as exc:
            QMessageBox.warning(self, "Invalid configuration", str(exc))

    @Slot()
    def import_key(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Select GitHub App PEM private key", "", "PEM key (*.pem);;All files (*)")
        if not filename:
            return
        try:
            pem = Path(filename).read_text(encoding="utf-8")
            store_private_key_in_keyring(pem)
            self.message.setText("Private key imported into Windows Credential Manager. Remove the downloaded key file from Downloads.")
        except Exception as exc:
            QMessageBox.warning(self, "Key import failed", str(exc))


class DashboardPanel(QWidget):
    def __init__(self, main_window: "MainWindow"):
        super().__init__()
        self.main = main_window
        layout = QVBoxLayout(self)
        self.title = QLabel("AIP Control Center")
        self.title.setObjectName("pageTitle")
        layout.addWidget(self.title)
        self.status = QLabel("Dry Run is the only processing mode available.")
        self.status.setObjectName("status")
        layout.addWidget(self.status)
        self.cards = QHBoxLayout()
        self.project_count = self.card("Projects", "0")
        self.submission_count = self.card("Submissions", "0")
        self.accepted_count = self.card("Accepted", "0")
        self.rejected_count = self.card("Rejected", "0")
        layout.addLayout(self.cards)
        self.detail = QLabel("Connect the GitHub App to inspect submission issues. No write operation is enabled in this build.")
        self.detail.setWordWrap(True)
        self.detail.setObjectName("muted")
        layout.addWidget(self.detail)
        layout.addStretch(1)
        self.refresh()

    def card(self, label: str, initial: str) -> QLabel:
        frame = QFrame()
        frame.setObjectName("card")
        card_layout = QVBoxLayout(frame)
        value = QLabel(initial)
        value.setObjectName("metric")
        name = QLabel(label)
        name.setObjectName("muted")
        card_layout.addWidget(value)
        card_layout.addWidget(name)
        self.cards.addWidget(frame)
        return value

    def refresh(self):
        counts = self.main.store.dashboard_counts()
        self.project_count.setText(str(counts["projects"]))
        self.submission_count.setText(str(counts["submissions"]))
        self.accepted_count.setText(str(counts["accepted"]))
        self.rejected_count.setText(str(counts["rejected"]))


class InfoPanel(QWidget):
    def __init__(self, title: str, description: str):
        super().__init__()
        layout = QVBoxLayout(self)
        label = QLabel(title)
        label.setObjectName("pageTitle")
        layout.addWidget(label)
        body = QLabel(description)
        body.setWordWrap(True)
        body.setObjectName("muted")
        layout.addWidget(body)
        layout.addStretch(1)


class AuthorsPanel(QWidget):
    HEADERS = ["GitHub ID", "Username", "Profile", "First submission", "Last submission",
               "Next eligible", "Submissions", "Accepted", "Rejected", "Projects"]

    def __init__(self, store: CatalogStore):
        super().__init__()
        self.store = store
        layout = QVBoxLayout(self)
        title = QLabel("Author Registry")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        hint = QLabel("Accounts are keyed by immutable GitHub user ID. Renamed usernames remain in the private local history.")
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        layout.addWidget(hint)
        self.table = QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        self.refresh()

    def refresh(self):
        rows = self.store.list_authors()
        self.table.setRowCount(len(rows))
        for r, author in enumerate(rows):
            profile = str(author["profile_url"])
            values = [
                author["user_id"], author["login"], profile, author["first_submission_at"],
                author["last_submission_at"], author["next_eligible_at"],
                author["total_submissions"], author["accepted_count"],
                author["rejected_count"], author["project_count"],
            ]
            for c, value in enumerate(values):
                self.table.setItem(r, c, QTableWidgetItem("" if value is None else str(value)))


class APIStatsPanel(QWidget):
    def __init__(self, main_window: "MainWindow"):
        super().__init__()
        self.main = main_window
        layout = QVBoxLayout(self)
        title = QLabel("GitHub API Statistics")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        self.value = QLabel("No GitHub API requests have been made in this session.")
        self.value.setWordWrap(True)
        self.value.setObjectName("muted")
        layout.addWidget(self.value)
        layout.addStretch(1)
        self.refresh()

    def refresh(self):
        stats = self.main.api_stats
        if not stats:
            return
        self.value.setText(
            "\n".join(f"{key}: {value if value is not None else 'not reported by GitHub'}"
                      for key, value in stats.items())
        )


class StoreTablePanel(QWidget):
    def __init__(self, title: str, hint: str, headers: list[str], rows_callback, parent=None):
        super().__init__(parent)
        self.rows_callback = rows_callback
        self.headers = headers
        layout = QVBoxLayout(self)
        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        layout.addWidget(heading)
        description = QLabel(hint)
        description.setWordWrap(True)
        description.setObjectName("muted")
        layout.addWidget(description)
        self.table = QTableWidget(0, len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        self.refresh()

    def refresh(self):
        rows = self.rows_callback()
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, key in enumerate(self.headers):
                value = row.get(key, "")
                if isinstance(value, (list, tuple, set)):
                    value = ", ".join(str(item) for item in value)
                self.table.setItem(r, c, QTableWidgetItem("" if value is None else str(value)))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AIP Control Center")
        self.resize(1180, 780)
        self.store = CatalogStore(database_path())
        self.thread_pool = QThreadPool.globalInstance()
        self.timer = QTimer(self)
        self.timer.setInterval(60_000)
        self.timer.timeout.connect(self.run_dry_run)
        self.language = "English"
        self.current_task = None
        self.api_stats: dict[str, object] = {}

        shell = QWidget()
        root = QHBoxLayout(shell)
        root.setContentsMargins(0, 0, 0, 0)
        side = QFrame()
        side.setObjectName("sidebar")
        side_layout = QVBoxLayout(side)
        brand = QLabel("AIP")
        brand.setObjectName("brand")
        side_layout.addWidget(brand)
        self.language_choice = QComboBox()
        self.language_choice.addItems(["English", "Русский"])
        self.language_choice.currentTextChanged.connect(self.change_language)
        side_layout.addWidget(self.language_choice)
        self.nav_buttons = []
        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        self.dashboard = DashboardPanel(self)
        self.settings = SettingsPanel(self)
        self.settings.connection_test_requested.connect(self.test_connection)
        descriptions = {
            "Author Registry": "Private local author history keyed by immutable GitHub user ID. Public developer pages contain only published project information.",
            "Incoming Submissions": "New and retryable submission records fetched from the GitHub App issue queue.",
            "Processing Queue": "Queued, retryable, and organization-pending submissions. Processing is currently Dry Run only.",
            "Accepted Projects": "Locally recorded catalog projects. Live publication is not enabled in this build.",
            "Rejected Submissions": "Rejected decisions and deterministic reason codes from the local audit database.",
            "Duplicate Detection": "Repository IDs appearing in more than one submission record.",
            "Categories and Topics": "Versioned taxonomy values and local project counts.",
            "Algorithmic Brain": "Rule set 1.0.0. Deterministic parsing and checks run locally without AI or machine learning.",
            "Security Center": "App private key storage uses the Windows keyring backend. Tokens are held in memory and redacted.",
            "API Statistics": "API usage and rate-limit telemetry will be displayed after a GitHub App connection.",
            "Publication History": "No automated publication has been performed.",
            "Audit Log": "Decision snapshots and reason codes are recorded in the local SQLite database.",
            "Backup and Recovery": "Create a consistent SQLite backup in F:\\AIP\\BACKUPS.",
        }
        for key, label in NAV_ITEMS:
            if key == "Dashboard":
                page = self.dashboard
            elif key == "Settings":
                page = self.settings
            elif key == "Author Registry":
                page = AuthorsPanel(self.store)
            elif key == "Incoming Submissions":
                page = StoreTablePanel(
                    label, descriptions[key],
                    ["issue_id", "login", "user_id", "created_at", "repository_id", "state"],
                    lambda: self.store.list_submissions({"queued", "retry"}),
                )
            elif key == "Processing Queue":
                page = StoreTablePanel(
                    label, descriptions[key],
                    ["issue_id", "login", "user_id", "created_at", "repository_id", "state", "reason_codes", "details"],
                    lambda: self.store.list_submissions({"queued", "retry", "pending"}),
                )
            elif key == "Accepted Projects":
                page = StoreTablePanel(
                    label, descriptions[key],
                    ["repository_id", "name", "url", "category", "topics", "author_login", "added_at"],
                    self.store.list_projects,
                )
            elif key == "Rejected Submissions":
                page = StoreTablePanel(
                    label, descriptions[key],
                    ["issue_id", "login", "user_id", "created_at", "repository_id", "reason_codes", "details"],
                    lambda: self.store.list_submissions({"rejected"}),
                )
            elif key == "Duplicate Detection":
                page = StoreTablePanel(
                    label, descriptions[key], ["repository_id", "issue_count", "issue_ids"],
                    self.store.duplicate_repository_groups,
                )
            elif key == "Categories and Topics":
                taxonomy = json.loads((Path(__file__).resolve().parents[1] / "data/taxonomy/categories.json").read_text(encoding="utf-8"))
                page = StoreTablePanel(
                    label, descriptions[key], ["category"],
                    lambda: [{"category": item} for item in taxonomy["categories"]],
                )
            elif key == "Audit Log":
                page = StoreTablePanel(
                    label, descriptions[key],
                    ["decision_id", "issue_id", "ruleset_version", "status", "reason_codes", "details", "input_sha256", "decided_at"],
                    self.store.audit_entries,
                )
            elif key == "API Statistics":
                page = APIStatsPanel(self)
            else:
                page = InfoPanel(label, descriptions.get(key, "This view is not implemented yet."))
            self.pages[key] = page
            self.stack.addWidget(page)
            button = QPushButton(label)
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, name=key: self.select_page(name))
            side_layout.addWidget(button)
            self.nav_buttons.append((key, button))
        side_layout.addStretch(1)
        self.footer_status = QLabel("Offline · Dry Run")
        self.footer_status.setObjectName("muted")
        side_layout.addWidget(self.footer_status)
        root.addWidget(side, 0)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(22, 18, 22, 20)
        self.stack.setObjectName("content")
        content_layout.addWidget(self.stack, 1)
        action_row = QHBoxLayout()
        for label, callback in (
            ("Start", self.start), ("Pause", self.pause), ("Stop", self.stop),
            ("Process Now", self.run_dry_run), ("Dry Run", self.run_dry_run),
            ("Synchronize", self.run_dry_run), ("Backup", self.backup),
            ("Emergency Stop", self.emergency_stop),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            action_row.addWidget(button)
        content_layout.addLayout(action_row)
        root.addWidget(content, 1)
        self.setCentralWidget(shell)
        self.select_page("Dashboard")
        self.setStyleSheet("""
            QWidget { background:#101311; color:#eef2ec; font:14px 'Segoe UI'; }
            #sidebar { background:#171c18; border-right:1px solid #2b332d; min-width:225px; }
            #sidebar QPushButton { text-align:left; padding:9px 10px; border:0; color:#a3afa5; }
            #sidebar QPushButton:checked { color:#a4f07a; background:#263126; border-radius:6px; }
            #brand { color:#a4f07a; font-size:26px; font-weight:800; padding:8px; }
            #pageTitle { font-size:28px; font-weight:700; padding-bottom:12px; }
            #muted { color:#a3afa5; }
            #status { color:#f2a66f; padding:8px 0 20px; }
            #card { background:#171c18; border:1px solid #2b332d; border-radius:10px; min-width:120px; }
            #metric { color:#a4f07a; font-size:28px; font-weight:700; }
            QPushButton { background:#202820; border:1px solid #344035; border-radius:6px; padding:8px 12px; }
            QPushButton:hover { border-color:#a4f07a; }
            QLineEdit,QComboBox { background:#171c18; border:1px solid #39433b; border-radius:5px; padding:7px; }
        """)

    def select_page(self, name: str):
        self.stack.setCurrentWidget(self.pages[name])
        for key, button in self.nav_buttons:
            button.setChecked(key == name)

    @Slot(str)
    def change_language(self, language: str):
        self.language = language
        russian = language == "Русский"
        for key, button in self.nav_buttons:
            button.setText(RU.get(key, key) if russian else key)

    def _config(self) -> AppConfig | None:
        try:
            raw = load_config()
            return AppConfig(raw["app_id"], raw["installation_id"])
        except (KeyError, ValueError, OSError):
            return None

    def _launch(self, coroutine_factory, success_message: str):
        if self.current_task is not None:
            QMessageBox.information(self, "AIP", "A task is already running.")
            return
        worker = AsyncWorker(coroutine_factory)
        self.current_task = worker
        worker.signals.finished.connect(lambda result: self._task_finished(result, success_message))
        worker.signals.failed.connect(self._task_failed)
        self.thread_pool.start(worker)

    @Slot(object)
    def _task_finished(self, result, message: str):
        self.current_task = None
        self.dashboard.refresh()
        for page in self.pages.values():
            if isinstance(page, (AuthorsPanel, StoreTablePanel)):
                page.refresh()
        self.footer_status.setText("Connected · Dry Run")
        self.dashboard.status.setText(message)
        if isinstance(result, dict):
            self.api_stats = result.get("api_stats", {})
            stats_page = self.pages.get("API Statistics")
            if isinstance(stats_page, APIStatsPanel):
                stats_page.refresh()
            result = result.get("decisions", result)
        if isinstance(result, list):
            self.dashboard.detail.setText(
                "\n".join(f"Issue #{number}: {decision.status} — {', '.join(decision.reason_codes) or 'all rules passed'}"
                          f"{'; ' + ', '.join(decision.details) if decision.details else ''}"
                          for number, decision in result) or "No open submissions found."
            )

    @Slot(str)
    def _task_failed(self, error: str):
        self.current_task = None
        self.footer_status.setText("Connection unavailable")
        self.dashboard.status.setText("Dry Run stopped. No GitHub writes were made.")
        QMessageBox.warning(self, "AIP task failed", error)

    @Slot()
    def test_connection(self):
        cfg = self._config()
        if cfg is None:
            QMessageBox.information(self, "GitHub connection", "Save valid App ID and Installation ID first.")
            return

        async def task():
            client = GitHubAppClient(cfg)
            try:
                token = await client.installation_token()
                stats = {
                    "installation token expires": token.expires_at.isoformat(),
                    "app permissions": token.permissions,
                    "app rate limit remaining": client.rate_limit_remaining,
                    "app rate limit reset": client.rate_limit_reset,
                }
                return {"api_stats": stats}
            finally:
                await client.close()

        self._launch(task, "GitHub App connection verified. Processing remains Dry Run only.")

    @Slot()
    def run_dry_run(self):
        cfg = self._config()
        if cfg is None:
            self.dashboard.status.setText("Configure the GitHub App to run a Dry Run.")
            self.select_page("Settings")
            return

        async def task():
            client = GitHubAppClient(cfg)
            processor = SubmissionProcessor(self.store, client)
            try:
                # This path never posts comments, closes issues, or publishes files.
                decisions = await processor.dry_run()
                stats = {
                    "app rate limit remaining": client.rate_limit_remaining,
                    "app rate limit reset": client.rate_limit_reset,
                    "public rate limit remaining": processor.public_client.rate_limit_remaining,
                    "public rate limit reset": processor.public_client.rate_limit_reset,
                }
                return {"decisions": decisions, "api_stats": stats}
            finally:
                await processor.close()
                await client.close()

        self._launch(task, "Dry Run completed. No GitHub writes were made.")

    @Slot()
    def start(self):
        cfg = self._config()
        if cfg is None:
            self.select_page("Settings")
            return
        self.timer.start()
        self.footer_status.setText("Automatic Dry Run · 60 seconds")
        self.run_dry_run()

    @Slot()
    def pause(self):
        self.timer.stop()
        self.footer_status.setText("Paused · Dry Run")

    @Slot()
    def stop(self):
        self.timer.stop()
        self.footer_status.setText("Stopped · Dry Run")

    @Slot()
    def emergency_stop(self):
        self.timer.stop()
        self.current_task = None
        self.footer_status.setText("Emergency stop · remote writes disabled")
        QMessageBox.information(self, "Emergency stop", "Automatic polling is stopped. This build performs no remote writes.")

    @Slot()
    def backup(self):
        target = backup_dir() / f"aip-backup-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.sqlite3"
        try:
            with self.store.connect() as source:
                import sqlite3
                dest = sqlite3.connect(target)
                try:
                    source.backup(dest)
                finally:
                    dest.close()
            QMessageBox.information(self, "Backup complete", f"Database backup saved to:\n{target}")
        except Exception as exc:
            QMessageBox.warning(self, "Backup failed", str(exc))


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("AIP Control Center")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

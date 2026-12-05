"""AIP Control Center: local moderation dashboard and connection setup."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QStandardPaths, QThreadPool, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPushButton, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from engine.aip.core import MAX_AGE, RULESET_VERSION, SUBMISSION_WINDOW
from engine.aip.store import CatalogStore
from .config import backup_dir, database_path, load_config, save_config
from .github_app import AppConfig, GitHubAppClient, private_key_is_configured, store_private_key_in_keyring
from .moderation import ModerationRunner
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
    "Start": "Запуск", "Pause": "Пауза", "Stop": "Стоп", "Process Now": "Обработать сейчас",
    "Dry Run": "Пробный запуск", "Synchronize": "Синхронизация", "Moderate": "Модерировать",
    "Backup": "Резервная копия",
    "Emergency Stop": "Аварийная остановка",
    "GitHub Connection": "Подключение к GitHub",
    "The GitHub App must be installed only on TPECKA180/awesome-indie-projects. The private key is stored in Windows Credential Manager and is never written to settings.json.":
        "GitHub App должна быть установлена только для TPECKA180/awesome-indie-projects. Приватный ключ хранится в Диспетчере учётных данных Windows и не записывается в settings.json.",
    "GitHub App ID": "Идентификатор GitHub App", "Installation ID": "Идентификатор установки",
    "App ID": "Идентификатор App", "Save IDs": "Сохранить идентификаторы",
    "Import private key": "Импортировать приватный ключ", "Test connection": "Проверить подключение",
    "Connection is not configured.": "Подключение не настроено.",
    "IDs must be positive integers.": "Идентификаторы должны быть положительными целыми числами.",
    "App and installation IDs saved locally.": "Идентификаторы App и установки сохранены локально.",
    "Invalid configuration": "Некорректные настройки",
    "Select GitHub App PEM private key": "Выберите PEM-файл приватного ключа GitHub App",
    "PEM key (*.pem);;All files (*)": "PEM-ключ (*.pem);;Все файлы (*)",
    "Private key imported into Windows Credential Manager. Remove the downloaded key file from Downloads.":
        "Приватный ключ импортирован в Диспетчер учётных данных Windows. Удалите загруженный файл ключа из папки «Загрузки».",
    "Key import failed": "Не удалось импортировать ключ",
    "Dry Run is read-only. Moderate applies one confirmed run; Start enables scheduled moderation.": "Пробный запуск работает без изменений. «Модерировать» запускает одну подтверждённую обработку, а «Запуск» включает автоматическую модерацию по расписанию.",
    "Projects": "Проекты", "Submissions": "Заявки", "Accepted": "Принятые", "Rejected": "Отклонённые",
    "Duplicates": "Дубликаты", "Errors": "Ошибки", "Queue": "В очереди",
    "Last sync": "Последняя синхронизация",
    "Never": "Ещё не выполнялась",
    "issue_id": "Номер заявки", "repository_id": "ID репозитория",
    "Rule": "Правило", "Current value": "Текущее значение",
    "Ruleset version": "Версия набора правил", "Strict age threshold": "Возраст репозитория",
    "Strictly more than 14 days": "Строго больше 14 дней",
    "Personal repository owner": "Владелец личного репозитория",
    "Immutable GitHub numeric ID match": "Совпадение неизменяемых числовых ID GitHub",
    "Organization repository": "Репозиторий организации",
    "Pending until authority is verified": "Ожидает подтверждения полномочий",
    "Submission cooldown": "Ограничение частоты подачи",
    "One new issue per rolling 168 hours": "Одна новая заявка за любые 168 часов",
    "Popularity signals": "Показатели популярности",
    "Stars and followers never affect decisions": "Звёзды и подписчики не влияют на решения",
    "Taxonomy": "Таксономия", "One category and 1–5 allowed topics": "Одна категория и 1–5 разрешённых тем",
    "App IDs are configured.": "Идентификаторы App настроены.",
    "App IDs are missing.": "Идентификаторы App не заданы.",
    "Private key is available in Windows Credential Manager.": "Приватный ключ найден в Диспетчере учётных данных Windows.",
    "Private key is missing or unavailable.": "Приватный ключ отсутствует или недоступен.",
    "Live GitHub connection verified during this session.": "Подключение GitHub проверено в этом сеансе.",
    "Live GitHub connection has not been checked in this session.": "Подключение GitHub в этом сеансе ещё не проверялось.",
    "Token values and key material are never shown here.": "Токены и содержимое ключа здесь не отображаются.",
    "Refresh security status": "Обновить статус безопасности",
    "Create Backup": "Создать резервную копию", "Restore from Backup": "Восстановить из копии",
    "Refresh": "Обновить", "Backup file": "Файл копии", "Size (bytes)": "Размер (байт)",
    "Modified (UTC)": "Изменено (UTC)", "No backups found.": "Резервных копий пока нет.",
    "Backups are stored at": "Резервные копии хранятся в",
    "Backup files": "Файлов резервных копий",
    "state": "Состояние", "commit_sha": "SHA коммита", "error_code": "Код ошибки",
    "created_at": "Создано", "updated_at": "Обновлено",
    "queued": "в очереди", "retry": "повтор", "published": "опубликовано",
    "Connect the GitHub App to inspect and moderate submission issues.":
        "Подключите GitHub App, чтобы просматривать и модерировать заявки.",
    "Author Registry": "Реестр авторов",
    "Accounts are keyed by immutable GitHub user ID. Renamed usernames remain in the private local history.":
        "Учётные записи связываются с неизменяемым ID пользователя GitHub. История прежних имён хранится локально и не публикуется.",
    "GitHub ID": "ID GitHub", "Username": "Имя пользователя", "Profile": "Профиль",
    "First submission": "Первая заявка", "Last submission": "Последняя заявка",
    "Next eligible": "Следующая заявка с", "Accepted": "Принятые", "Rejected": "Отклонённые",
    "GitHub API Statistics": "Статистика GitHub API",
    "No GitHub API requests have been made in this session.": "В этом сеансе запросов к GitHub API ещё не было.",
    "not reported by GitHub": "GitHub не сообщил значение",
    "installation token expires": "Срок действия токена установки",
    "app permissions": "Разрешения GitHub App",
    "app rate limit remaining": "Остаток лимита запросов App",
    "app rate limit reset": "Сброс лимита запросов App",
    "public rate limit remaining": "Остаток лимита публичного API",
    "public rate limit reset": "Сброс лимита публичного API",
    "Private local author history keyed by immutable GitHub user ID. Public developer pages contain only published project information.":
        "Закрытая локальная история авторов по неизменяемому ID GitHub. На публичных страницах разработчиков показываются только опубликованные проекты.",
    "New and retryable submission records fetched from the GitHub App issue queue.": "Новые заявки и заявки, ожидающие повторной проверки из очереди GitHub App.",
    "Queued, retryable, and organization-pending submissions. Use Moderate to apply decisions in GitHub.": "Заявки в очереди, ожидающие повтора или подтверждения организации. Нажмите «Модерировать», чтобы применить решения в GitHub.",
    "Projects published to the public AIP catalog.": "Проекты, опубликованные в открытом каталоге AIP.",
    "Rejected decisions and deterministic reason codes from the local audit database.": "Отклонённые заявки и коды причин из локального журнала решений.",
    "Repository IDs appearing in more than one submission record.": "ID репозиториев, встречающиеся более чем в одной заявке.",
    "Versioned taxonomy values and local project counts.": "Версионированный список категорий и локальные числа проектов.",
    "Rule set 1.0.0. Deterministic parsing and checks run locally without AI or machine learning.": "Набор правил 1.0.0. Разбор и проверки выполняются локально по детерминированным правилам, без ИИ и машинного обучения.",
    "App private key storage uses the Windows keyring backend. Tokens are held in memory and redacted.": "Приватный ключ App хранится в защищённом хранилище Windows. Токены находятся только в памяти и скрываются в журналах.",
    "API usage and rate-limit telemetry will be displayed after a GitHub App connection.": "Статистика API и лимитов запросов появится после подключения GitHub App.",
    "No automated publication has been performed.": "Автоматических публикаций пока не было.",
    "Local, secret-free catalog publication job history.": "Локальная история задач публикации каталога без секретных данных.",
    "Decision snapshots and reason codes are recorded in the local SQLite database.": "Решения и коды причин записываются в локальную базу SQLite.",
    "Create a consistent SQLite backup in F:\\AIP\\BACKUPS.": "Создание согласованной резервной копии SQLite в F:\\AIP\\BACKUPS.",
    "This view is not implemented yet.": "Этот экран ещё не реализован.",
    "Offline · Dry Run": "Нет подключения · пробный запуск",
    "A task is already running.": "Задача уже выполняется.",
    "Connected · Dry Run": "Подключено · пробный запуск",
    "all rules passed": "все правила пройдены", "No open submissions found.": "Открытых заявок нет.",
    "remote_action_retry": "повтор действия после сбоя",
    "Connection unavailable": "Нет подключения",
    "Dry Run stopped. No GitHub writes were made.": "Пробный запуск остановлен. Изменений в GitHub не было.",
    "AIP task failed": "Ошибка задачи AIP", "GitHub connection": "Подключение к GitHub",
    "Save valid App ID and Installation ID first.": "Сначала сохраните корректные ID App и установки.",
    "GitHub App connection verified. Live moderation is available after explicit confirmation.": "Подключение GitHub App проверено. Живая модерация доступна после явного подтверждения.",
    "Configure the GitHub App to run a Dry Run.": "Настройте GitHub App, чтобы запустить пробную проверку.",
    "Dry Run completed. No GitHub writes were made.": "Пробная проверка завершена. Изменений в GitHub не было.",
    "Moderation completed. Review the issue results and GitHub audit log.": "Модерация завершена. Проверьте результаты заявок и журнал GitHub.",
    "Moderation finished with retryable items. Review the issue results before retrying.": "Модерация завершилась с заявками для повтора. Перед повторным запуском проверьте результаты.",
    "Moderation writes to the AIP GitHub repository. Accepted projects are published; rejected issues receive a reason and are closed; organization authorization requests remain open. Continue?": "Модерация изменит репозиторий AIP на GitHub. Принятые проекты будут опубликованы, отклонённые заявки получат причину и будут закрыты, заявки на подтверждение организации останутся открытыми. Продолжить?",
    "Confirm GitHub moderation": "Подтвердите модерацию GitHub",
    "Moderation stopped. Check the GitHub issue and catalog before retrying; some actions may already have completed.": "Модерация остановлена. Перед повтором проверьте заявку и каталог в GitHub: часть действий уже могла завершиться.",
    "Moderation cancelled.": "Модерация отменена.",
    "Connected · GitHub moderation": "Подключено · модерация GitHub",
    "Polling stopped. Further moderation steps are cancelled; an in-flight GitHub request may still finish.": "Проверка остановлена. Следующие действия отменены, но уже отправленный запрос GitHub ещё может завершиться.",
    "Automatic moderation · 60 seconds": "Автомодерация · 60 секунд",
    "Paused · automatic moderation": "Приостановлено · автомодерация",
    "Stopped · automatic moderation": "Остановлено · автомодерация",
    "Starting automatic moderation will apply deterministic decisions to new issues, publish accepted projects, and close rejected issues every 60 seconds while this app is running. Continue?": "Запуск автомодерации будет каждые 60 секунд применять детерминированные решения к новым заявкам, публиковать принятые проекты и закрывать отклонённые, пока приложение работает. Продолжить?",
    "Emergency stop · stopping": "Аварийная остановка · остановка",
    "Emergency stop": "Аварийная остановка", "Backup complete": "Резервная копия создана",
    "Database backup saved to:\n": "Резервная копия базы сохранена:\n",
    "Backup failed": "Не удалось создать резервную копию",
    "Restore": "Восстановить базу",
    "Select an AIP database backup": "Выберите резервную копию базы AIP",
    "SQLite backup (*.sqlite3 *.db);;All files (*)": "Резервная копия SQLite (*.sqlite3 *.db);;Все файлы (*)",
    "Backup check failed": "Не удалось проверить резервную копию",
    "Restore backup": "Восстановление базы",
    "Backup validated": "Резервная копия проверена.",
    "Projects in backup": "Проектов в копии",
    "Submissions in backup": "Заявок в копии",
    "The current database will first be saved to:": "Текущая база сначала будет сохранена сюда:",
    "Replace the current database with this backup?": "Заменить текущую базу этой копией?",
    "Restore now": "Восстановить",
    "Cancel": "Отмена",
    "Restore complete": "Восстановление завершено",
    "The backup has been restored. The previous database was saved to:\n": "Копия восстановлена. Предыдущая база сохранена сюда:\n",
    "Restore failed": "Не удалось восстановить базу",
    "Wait for the current AIP task to finish before restoring a backup.": "Перед восстановлением дождитесь завершения текущей задачи AIP.",
    "Close other AIP database users before restoring a backup": "Перед восстановлением закройте другие программы, использующие базу AIP.",
    "Backup destination must differ from the live database": "Резервная копия должна сохраняться отдельно от рабочей базы.",
    "Backup path is not a file": "Указанный путь резервной копии не является файлом.",
    "Backup is missing required tables": "В резервной копии отсутствуют обязательные таблицы",
    "Cannot restore the live database as its own backup": "Нельзя восстановить рабочую базу из неё самой.",
    "Safety backup must use a separate path": "Страховочная копия должна иметь отдельный путь.",
    "installation token expires": "Срок действия токена установки",
    "app permissions": "Разрешения приложения", "app rate limit remaining": "Остаток лимита запросов приложения",
    "app rate limit reset": "Сброс лимита запросов приложения",
    "public rate limit remaining": "Остаток лимита публичного API",
    "public rate limit reset": "Сброс лимита публичного API",
    "queued": "в очереди", "retry": "повторная проверка", "pending": "ожидание",
    "accepted": "принята", "rejected": "отклонена",
    "issue_id": "Номер заявки", "login": "Имя пользователя", "user_id": "ID пользователя",
    "created_at": "Дата создания", "repository_id": "ID репозитория", "state": "Статус", "status": "Статус",
    "reason_codes": "Коды причин", "details": "Подробности", "name": "Название",
    "url": "Ссылка", "category": "Категория", "topics": "Темы", "author_login": "Автор",
    "added_at": "Дата добавления", "decision_id": "ID решения", "ruleset_version": "Версия правил",
    "input_sha256": "SHA-256 входных данных", "decided_at": "Дата решения",
    "issue_count": "Количество заявок", "issue_ids": "ID заявок",
    "The selected file is not a valid unencrypted RSA PEM private key": "Выбранный файл не является незашифрованным PEM-ключом RSA.",
    "Expected an RSA PEM private key": "Требуется PEM-файл приватного ключа RSA.",
    "GitHub App keys must use RSA": "Ключи GitHub App должны использовать алгоритм RSA.",
    "A protected Windows Credential Manager keyring is unavailable": "Защищённое хранилище учётных данных Windows недоступно.",
    "GitHub App private key record is incomplete": "Запись приватного ключа GitHub App неполная.",
    "GitHub App private key is not configured in Windows Credential Manager": "Приватный ключ GitHub App не настроен в Диспетчере учётных данных Windows.",
    "Could not sign GitHub App JWT with the configured key": "Не удалось подписать JWT GitHub App настроенным ключом.",
    "installation token request failed": "не удалось получить токен установки",
    "GitHub returned an incomplete installation token response": "GitHub вернул неполные данные токена установки.",
    "GitHub App client is restricted to the AIP repository": "Клиент GitHub App ограничен репозиторием AIP.",
    "Every mutating request must explicitly pass write=True": "Для каждого запроса, изменяющего данные, требуется явное разрешение write=True.",
    "Writes are disabled until GitHub App permissions are verified": "Запись отключена, пока разрешения GitHub App не проверены.",
    "rate limit pause is active": "действует пауза из-за лимита запросов",
    "public API rate limit pause is active": "действует пауза из-за лимита публичного API",
    "GitHub API redirected outside api.github.com": "GitHub API перенаправил запрос за пределы api.github.com.",
    "Repository URL is not canonical": "Ссылка на репозиторий не соответствует допустимому формату.",
    "Repository is not public": "Репозиторий не является публичным.",
    "Invalid GitHub login": "Некорректное имя пользователя GitHub.",
    "GitHub timestamp has no timezone": "Временная метка GitHub не содержит часовой пояс.",
    "Windows local application data directory is unavailable": "Локальная папка данных приложения Windows недоступна.",
    "immutable issue identity or creation time changed": "Изменились неизменяемые данные заявки или время её создания.",
}


def translate_text(value: str, language: str) -> str:
    """Translate known application text while leaving user data and identifiers intact."""
    if language == "Русский":
        value = re.sub(
            r"module_not_found_([A-Za-z0-9._-]+)",
            lambda match: "Не найден модуль Python: " + match.group(1), value,
        ).replace("remote_action_retry", "повтор действия после сбоя")
    if language == "Русский":
        prefixes = {
            "Backup is missing required tables: ": "В резервной копии отсутствуют обязательные таблицы: ",
            "Backup already exists: ": "Файл резервной копии уже существует: ",
            "File is not a valid AIP SQLite database: ": "Файл не является корректной базой SQLite AIP: ",
            "SQLite integrity check failed: ": "Проверка целостности SQLite завершилась ошибкой: ",
            "SQLite foreign key check failed": "Проверка связей SQLite завершилась ошибкой",
        }
        for source, translated in prefixes.items():
            if value.startswith(source):
                return translated + value.removeprefix(source)
    if "\n" in value:
        return "\n".join(translate_text(line, language) for line in value.split("\n"))
    if value.startswith(("Issue #", "Заявка #")) and ": " in value:
        prefix, _, remainder = value.partition(": ")
        number_text = prefix.removeprefix("Issue #").removeprefix("Заявка #")
        localized_prefix = "Заявка #" if language == "Русский" else "Issue #"
        status, marker, detail = remainder.partition(" — ")
        localized_status = translate_text(status, language)
        return f"{localized_prefix}{number_text}: {localized_status}{marker}{detail}"
    if ": " in value:
        heading, remainder = value.split(": ", 1)
        translated_heading = translate_text(heading, language)
        if translated_heading != heading:
            return f"{translated_heading}: {translate_text(remainder, language)}"
    if value.startswith("GitHub API ") and language == "Русский":
        prefix, separator, message = value.partition(": ")
        if separator:
            code = prefix.removeprefix("GitHub API ")
            return f"Ошибка GitHub API ({code}): {translate_text(message, language)}"
    if language != "Русский":
        reverse: dict[str, str] = {}
        for source, translated in RU.items():
            reverse.setdefault(translated, source)
        return reverse.get(value, value)
    return RU.get(value, value)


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
        try:
            cfg = load_config()
        except (OSError, ValueError, TypeError):
            cfg = {}
        self.app_id.setText(str(cfg.get("app_id", "")))
        self.installation_id.setText(str(cfg.get("installation_id", "")))

    @Slot()
    def save_ids(self):
        try:
            app_id_text = self.app_id.text().strip()
            installation_id_text = self.installation_id.text().strip()
            if not app_id_text.isdecimal() or not installation_id_text.isdecimal():
                raise ValueError("IDs must be positive integers.")
            app_id = int(app_id_text)
            installation_id = int(installation_id_text)
            if app_id <= 0 or installation_id <= 0:
                raise ValueError("IDs must be positive integers.")
            save_config(app_id, installation_id)
            self.message.setText("App and installation IDs saved locally.")
            self.main.apply_translations()
        except Exception as exc:
            QMessageBox.warning(
                self, translate_text("Invalid configuration", self.main.language),
                translate_text(str(exc), self.main.language),
            )

    @Slot()
    def import_key(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, translate_text("Select GitHub App PEM private key", self.main.language), "",
            translate_text("PEM key (*.pem);;All files (*)", self.main.language),
        )
        if not filename:
            return
        try:
            pem = Path(filename).read_text(encoding="utf-8")
            store_private_key_in_keyring(pem)
            self.message.setText("Private key imported into Windows Credential Manager. Remove the downloaded key file from Downloads.")
            self.main.apply_translations()
        except Exception as exc:
            QMessageBox.warning(
                self, translate_text("Key import failed", self.main.language),
                translate_text(str(exc), self.main.language),
            )


class DashboardPanel(QWidget):
    def __init__(self, main_window: "MainWindow"):
        super().__init__()
        self.main = main_window
        layout = QVBoxLayout(self)
        self.title = QLabel("AIP Control Center")
        self.title.setObjectName("pageTitle")
        layout.addWidget(self.title)
        self.status = QLabel("Dry Run is read-only. Moderate applies one confirmed run; Start enables scheduled moderation.")
        self.status.setObjectName("status")
        layout.addWidget(self.status)
        self.cards = QVBoxLayout()
        top_row = QHBoxLayout()
        bottom_row = QHBoxLayout()
        self.cards.addLayout(top_row)
        self.cards.addLayout(bottom_row)
        layout.addLayout(self.cards)
        self.project_count = self.card("Projects", "0", top_row)
        self.submission_count = self.card("Submissions", "0", top_row)
        self.accepted_count = self.card("Accepted", "0", top_row)
        self.rejected_count = self.card("Rejected", "0", top_row)
        self.queue_count = self.card("Queue", "0", bottom_row)
        self.error_count = self.card("Errors", "0", bottom_row)
        self.duplicate_count = self.card("Duplicates", "0", bottom_row)
        self.detail = QLabel("Connect the GitHub App to inspect and moderate submission issues.")
        self.detail.setWordWrap(True)
        self.detail.setObjectName("muted")
        layout.addWidget(self.detail)
        self.last_sync = QLabel("Last sync: Never")
        self.last_sync.setObjectName("muted")
        layout.addWidget(self.last_sync)
        layout.addStretch(1)
        self.refresh()

    def card(self, label: str, initial: str, row: QHBoxLayout) -> QLabel:
        frame = QFrame()
        frame.setObjectName("card")
        card_layout = QVBoxLayout(frame)
        value = QLabel(initial)
        value.setObjectName("metric")
        name = QLabel(label)
        name.setObjectName("muted")
        card_layout.addWidget(value)
        card_layout.addWidget(name)
        row.addWidget(frame)
        return value

    def refresh(self):
        counts = self.main.store.dashboard_counts()
        self.project_count.setText(str(counts["projects"]))
        self.submission_count.setText(str(counts["submissions"]))
        self.accepted_count.setText(str(counts["accepted"]))
        self.rejected_count.setText(str(counts["rejected"]))
        self.queue_count.setText(str(counts["queued"]))
        self.error_count.setText(str(counts["errors"]))
        self.duplicate_count.setText(str(counts["duplicates"]))
        last_sync = self.main.store.get_sync_state("last_issue_sync_at") or "Never"
        self.last_sync.setText(f"Last sync: {last_sync}")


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


class AlgorithmicBrainPanel(QWidget):
    HEADERS = ["Rule", "Current value"]

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        title = QLabel("Algorithmic Brain")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        self.table = QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        self.refresh()

    def refresh(self):
        rows = [
            ("Ruleset version", RULESET_VERSION),
            ("Strict age threshold", f"Strictly more than {MAX_AGE.days} days"),
            ("Personal repository owner", "Immutable GitHub numeric ID match"),
            ("Organization repository", "Pending until authority is verified"),
            ("Submission cooldown", f"One new issue per rolling {int(SUBMISSION_WINDOW.total_seconds() // 3600)} hours"),
            ("Popularity signals", "Stars and followers never affect decisions"),
            ("Taxonomy", "One category and 1–5 allowed topics"),
        ]
        self.table.setRowCount(len(rows))
        for r, values in enumerate(rows):
            for c, value in enumerate(values):
                self.table.setItem(r, c, QTableWidgetItem(str(value)))


class SecurityPanel(QWidget):
    def __init__(self, main_window: "MainWindow"):
        super().__init__()
        self.main = main_window
        layout = QVBoxLayout(self)
        title = QLabel("Security Center")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        self.app_ids = QLabel()
        self.private_key = QLabel()
        self.connection = QLabel()
        self.note = QLabel("Token values and key material are never shown here.")
        self.note.setWordWrap(True)
        self.note.setObjectName("muted")
        for item in (self.app_ids, self.private_key, self.connection, self.note):
            item.setWordWrap(True)
            layout.addWidget(item)
        refresh = QPushButton("Refresh security status")
        refresh.clicked.connect(self.refresh)
        layout.addWidget(refresh)
        layout.addStretch(1)
        self.refresh()

    def refresh(self):
        cfg = load_config()
        self.app_ids.setText("App IDs are configured." if cfg.get("app_id") and cfg.get("installation_id")
                             else "App IDs are missing.")
        self.private_key.setText("Private key is available in Windows Credential Manager."
                                 if private_key_is_configured() else "Private key is missing or unavailable.")
        self.connection.setText("Live GitHub connection verified during this session."
                                 if self.main.connection_verified
                                 else "Live GitHub connection has not been checked in this session.")


class BackupPanel(QWidget):
    HEADERS = ["Backup file", "Size (bytes)", "Modified (UTC)"]

    def __init__(self, main_window: "MainWindow"):
        super().__init__()
        self.main = main_window
        layout = QVBoxLayout(self)
        title = QLabel("Backup and Recovery")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        location_label = QLabel("Backups are stored at")
        location_label.setObjectName("muted")
        layout.addWidget(location_label)
        self.location = QLabel(str(backup_dir()))
        self.location.setWordWrap(True)
        self.location.setObjectName("muted")
        layout.addWidget(self.location)
        actions = QHBoxLayout()
        create = QPushButton("Create Backup")
        create.clicked.connect(self.create_backup)
        restore = QPushButton("Restore from Backup")
        restore.clicked.connect(self.restore_backup)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        for button in (create, restore, refresh):
            actions.addWidget(button)
        layout.addLayout(actions)
        self.table = QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        self.status = QLabel("Backup files")
        self.status.setObjectName("muted")
        layout.addWidget(self.status)
        self.count = QLabel("0")
        self.count.setObjectName("metric")
        layout.addWidget(self.count)
        self.refresh()

    def refresh(self):
        files = sorted(backup_dir().glob("aip-*.sqlite3"), key=lambda path: path.stat().st_mtime, reverse=True)
        self.table.setRowCount(len(files))
        for row, path in enumerate(files):
            values = (path.name, path.stat().st_size,
                      datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat())
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(str(value)))
        self.count.setText(str(len(files)))

    def create_backup(self):
        self.main.backup()
        self.refresh()

    def restore_backup(self):
        self.main.restore_backup()
        self.refresh()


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
        self.timer.timeout.connect(self.run_scheduled_moderation)
        self.language = "English"
        self.current_task = None
        self.moderation_stop = None
        self.scheduled_mode_state: str | None = None
        self.connection_verified = False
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
            "Processing Queue": "Queued, retryable, and organization-pending submissions. Use Moderate to apply decisions in GitHub.",
            "Accepted Projects": "Projects published to the public AIP catalog.",
            "Rejected Submissions": "Rejected decisions and deterministic reason codes from the local audit database.",
            "Duplicate Detection": "Repository IDs appearing in more than one submission record.",
            "Categories and Topics": "Versioned taxonomy values and local project counts.",
            "Algorithmic Brain": "Rule set 1.0.0. Deterministic parsing and checks run locally without AI or machine learning.",
            "Security Center": "App private key storage uses the Windows keyring backend. Tokens are held in memory and redacted.",
            "API Statistics": "API usage and rate-limit telemetry will be displayed after a GitHub App connection.",
            "Publication History": "Local publication job records include project, state, commit, and retryable error code. The controlled live test remains in the GitHub audit history.",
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
            elif key == "Publication History":
                page = StoreTablePanel(
                    label, "Local, secret-free catalog publication job history.",
                    ["issue_id", "repository_id", "state", "commit_sha", "error_code", "created_at", "updated_at"],
                    self.store.publication_history,
                )
            elif key == "API Statistics":
                page = APIStatsPanel(self)
            elif key == "Algorithmic Brain":
                page = AlgorithmicBrainPanel()
            elif key == "Security Center":
                page = SecurityPanel(self)
            elif key == "Backup and Recovery":
                page = BackupPanel(self)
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
            ("Process Now", self.moderate_now), ("Dry Run", self.run_dry_run),
            ("Synchronize", self.run_dry_run), ("Moderate", self.moderate_now), ("Backup", self.backup),
            ("Restore", self.restore_backup),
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
        self.language_choice.setCurrentText("Русский")

    def select_page(self, name: str):
        self.stack.setCurrentWidget(self.pages[name])
        for key, button in self.nav_buttons:
            button.setChecked(key == name)

    @Slot(str)
    def change_language(self, language: str):
        self.language = language
        self.apply_translations()

    def apply_translations(self):
        """Refresh visible labels, buttons, form hints, and table text."""
        self.setWindowTitle(translate_text("AIP Control Center", self.language))
        for label in self.findChildren(QLabel):
            label.setText(translate_text(label.text(), self.language))
        for button in self.findChildren(QPushButton):
            button.setText(translate_text(button.text(), self.language))
        for field in self.findChildren(QLineEdit):
            field.setPlaceholderText(translate_text(field.placeholderText(), self.language))
        for table in self.findChildren(QTableWidget):
            for column in range(table.columnCount()):
                header = table.horizontalHeaderItem(column)
                if header:
                    header.setText(translate_text(header.text(), self.language))
            for row in range(table.rowCount()):
                for column in range(table.columnCount()):
                    item = table.item(row, column)
                    if item:
                        item.setText(translate_text(item.text(), self.language))

    def _config(self) -> AppConfig | None:
        try:
            raw = load_config()
            return AppConfig(raw["app_id"], raw["installation_id"])
        except (KeyError, ValueError, OSError):
            return None

    def _launch(self, coroutine_factory, success_message: str, *, mode: str = "dry_run"):
        if self.current_task is not None:
            QMessageBox.information(
                self, "AIP", translate_text("A task is already running.", self.language),
            )
            return
        worker = AsyncWorker(coroutine_factory)
        self.current_task = worker
        self.task_mode = mode
        worker.signals.finished.connect(lambda result: self._task_finished(result, success_message, mode))
        worker.signals.failed.connect(lambda error: self._task_failed(error, mode))
        self.thread_pool.start(worker)

    @Slot(object)
    def _task_finished(self, result, message: str, mode: str = "dry_run"):
        self.current_task = None
        self.moderation_stop = None
        self.dashboard.refresh()
        for page in self.pages.values():
            if isinstance(page, (AuthorsPanel, StoreTablePanel, BackupPanel, SecurityPanel)):
                page.refresh()
        if mode == "moderation" and self.scheduled_mode_state == "running" and self.timer.isActive():
            footer = "Automatic moderation · 60 seconds"
        elif mode == "moderation" and self.scheduled_mode_state == "paused":
            footer = "Paused · automatic moderation"
        elif mode == "moderation" and self.scheduled_mode_state == "stopped":
            footer = "Stopped · automatic moderation"
        else:
            footer = "Connected · GitHub moderation" if mode == "moderation" else "Connected · Dry Run"
        self.footer_status.setText(footer)
        if mode == "moderation" and isinstance(result, dict):
            decisions = result.get("decisions", [])
            if any(decision.status == "retry" for _, decision in decisions):
                message = "Moderation finished with retryable items. Review the issue results before retrying."
        self.dashboard.status.setText(message)
        if mode == "connection":
            self.connection_verified = True
            self.settings.message.setText(message)
            security = self.pages.get("Security Center")
            if isinstance(security, SecurityPanel):
                security.refresh()
        elif mode == "moderation":
            self.settings.message.setText(message)
        if isinstance(result, dict):
            self.api_stats = result.get("api_stats", {})
            stats_page = self.pages.get("API Statistics")
            if isinstance(stats_page, APIStatsPanel):
                stats_page.refresh()
            result = result.get("decisions", result)
        if isinstance(result, list):
            self.dashboard.detail.setText(
                "\n".join(f"{translate_text('Issue #', self.language)}{number}: "
                          f"{translate_text(decision.status, self.language)} — "
                          f"{', '.join(translate_text(code, self.language) for code in decision.reason_codes) or translate_text('all rules passed', self.language)}"
                          f"{'; ' + ', '.join(translate_text(detail, self.language) for detail in decision.details) if decision.details else ''}"
                          for number, decision in result) or "No open submissions found."
            )
        self.apply_translations()

    @Slot(str)
    def _task_failed(self, error: str, mode: str = "dry_run"):
        self.current_task = None
        self.moderation_stop = None
        self.footer_status.setText("Connection unavailable")
        if mode == "connection":
            self.connection_verified = False
            security = self.pages.get("Security Center")
            if isinstance(security, SecurityPanel):
                security.refresh()
        self.dashboard.status.setText(
            "Moderation stopped. Check the GitHub issue and catalog before retrying; some actions may already have completed."
            if mode == "moderation" else "Dry Run stopped. No GitHub writes were made."
        )
        self.settings.message.setText(error)
        self.apply_translations()
        QMessageBox.warning(self, translate_text("AIP task failed", self.language), translate_text(error, self.language))

    @Slot()
    def test_connection(self):
        cfg = self._config()
        if cfg is None:
            QMessageBox.information(
                self, translate_text("GitHub connection", self.language),
                translate_text("Save valid App ID and Installation ID first.", self.language),
            )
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

        self._launch(
            task,
            "GitHub App connection verified. Live moderation is available after explicit confirmation.",
            mode="connection",
        )

    @Slot()
    def run_dry_run(self):
        cfg = self._config()
        if cfg is None:
            self.dashboard.status.setText("Configure the GitHub App to run a Dry Run.")
            self.apply_translations()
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
    def moderate_now(self):
        if self.current_task is not None:
            QMessageBox.information(
                self, "AIP", translate_text("A task is already running.", self.language),
            )
            return
        cfg = self._config()
        if cfg is None:
            self.dashboard.status.setText("Configure the GitHub App to run a Dry Run.")
            self.apply_translations()
            self.select_page("Settings")
            return
        choice = QMessageBox.warning(
            self, translate_text("Confirm GitHub moderation", self.language),
            translate_text("Moderation writes to the AIP GitHub repository. Accepted projects are published; rejected issues receive a reason and are closed; organization authorization requests remain open. Continue?", self.language),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if choice != QMessageBox.StandardButton.Yes:
            self.dashboard.status.setText("Moderation cancelled.")
            self.apply_translations()
            return

        self._run_moderation(cfg)

    def _run_moderation(self, cfg: AppConfig):

        stop_event = threading.Event()
        self.moderation_stop = stop_event

        async def task():
            client = GitHubAppClient(cfg)
            processor = SubmissionProcessor(self.store, client)
            try:
                runner = ModerationRunner(self.store, processor, client, should_stop=stop_event.is_set)
                decisions = await runner.process_queue()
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

        self._launch(task, "Moderation completed. Review the issue results and GitHub audit log.", mode="moderation")

    @Slot()
    def run_scheduled_moderation(self):
        if self.current_task is not None:
            return
        cfg = self._config()
        if cfg is None:
            self.timer.stop()
            self.footer_status.setText("Offline · Dry Run")
            self.select_page("Settings")
            self.apply_translations()
            return
        self._run_moderation(cfg)

    @Slot()
    def start(self):
        cfg = self._config()
        if cfg is None:
            self.select_page("Settings")
            return
        choice = QMessageBox.warning(
            self, translate_text("Confirm GitHub moderation", self.language),
            translate_text("Starting automatic moderation will apply deterministic decisions to new issues, publish accepted projects, and close rejected issues every 60 seconds while this app is running. Continue?", self.language),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if choice != QMessageBox.StandardButton.Yes:
            self.dashboard.status.setText("Moderation cancelled.")
            self.apply_translations()
            return
        self.timer.start()
        self.scheduled_mode_state = "running"
        self.footer_status.setText("Automatic moderation · 60 seconds")
        self.apply_translations()
        self.run_scheduled_moderation()

    @Slot()
    def pause(self):
        self.timer.stop()
        if self.scheduled_mode_state is not None:
            self.scheduled_mode_state = "paused"
        self.footer_status.setText("Paused · automatic moderation")
        self.apply_translations()

    @Slot()
    def stop(self):
        self.timer.stop()
        if self.scheduled_mode_state is not None:
            self.scheduled_mode_state = "stopped"
        if self.moderation_stop is not None:
            self.moderation_stop.set()
        self.footer_status.setText("Stopped · automatic moderation")
        self.apply_translations()

    @Slot()
    def emergency_stop(self):
        self.timer.stop()
        if self.scheduled_mode_state is not None:
            self.scheduled_mode_state = "stopped"
        if self.moderation_stop is not None:
            self.moderation_stop.set()
        self.footer_status.setText("Emergency stop · stopping")
        QMessageBox.information(
            self, translate_text("Emergency stop", self.language),
            translate_text("Polling stopped. Further moderation steps are cancelled; an in-flight GitHub request may still finish.", self.language),
        )

    @Slot()
    def backup(self):
        target = backup_dir() / f"aip-backup-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')}.sqlite3"
        try:
            self.store.create_backup(target)
            backup_panel = self.pages.get("Backup and Recovery")
            if isinstance(backup_panel, BackupPanel):
                backup_panel.refresh()
            QMessageBox.information(
                self, translate_text("Backup complete", self.language),
                translate_text("Database backup saved to:\n", self.language) + str(target),
            )
        except Exception as exc:
            QMessageBox.warning(
                self, translate_text("Backup failed", self.language), translate_text(str(exc), self.language),
            )

    @Slot()
    def restore_backup(self):
        if self.current_task is not None:
            QMessageBox.information(
                self, translate_text("Restore backup", self.language),
                translate_text("Wait for the current AIP task to finish before restoring a backup.", self.language),
            )
            return
        filename, _ = QFileDialog.getOpenFileName(
            self, translate_text("Select an AIP database backup", self.language), str(backup_dir()),
            translate_text("SQLite backup (*.sqlite3 *.db);;All files (*)", self.language),
        )
        if not filename:
            return
        try:
            report = self.store.inspect_database(filename)
        except Exception as exc:
            QMessageBox.warning(
                self, translate_text("Backup check failed", self.language),
                translate_text(str(exc), self.language),
            )
            return

        safety = backup_dir() / (
            f"aip-pre-restore-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')}.sqlite3"
        )
        prompt = "\n".join((
            translate_text("Backup validated", self.language),
            f"{translate_text('Projects in backup', self.language)}: {report['project_count']}",
            f"{translate_text('Submissions in backup', self.language)}: {report['submission_count']}",
            f"{translate_text('The current database will first be saved to:', self.language)}\n{safety}",
            translate_text("Replace the current database with this backup?", self.language),
        ))
        confirmation = QMessageBox(
            QMessageBox.Icon.Warning, translate_text("Restore backup", self.language), prompt, parent=self,
        )
        restore_button = confirmation.addButton(
            translate_text("Restore now", self.language), QMessageBox.ButtonRole.AcceptRole,
        )
        cancel_button = confirmation.addButton(
            translate_text("Cancel", self.language), QMessageBox.ButtonRole.RejectRole,
        )
        confirmation.setDefaultButton(cancel_button)
        confirmation.exec()
        if confirmation.clickedButton() is not restore_button:
            return

        resume_timer = self.timer.isActive()
        self.timer.stop()
        try:
            self.store.restore_backup(filename, safety_backup_path=safety)
            self.dashboard.refresh()
            for page in self.pages.values():
                if isinstance(page, (AuthorsPanel, StoreTablePanel, BackupPanel, SecurityPanel)):
                    page.refresh()
            self.apply_translations()
            QMessageBox.information(
                self, translate_text("Restore complete", self.language),
                translate_text("The backup has been restored. The previous database was saved to:\n", self.language)
                + str(safety),
            )
        except Exception as exc:
            QMessageBox.warning(
                self, translate_text("Restore failed", self.language),
                translate_text(str(exc), self.language),
            )
        finally:
            if resume_timer:
                self.timer.start()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("AIP Control Center")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

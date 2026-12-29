"""AIP Control Center: local moderation dashboard and connection setup."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QStandardPaths, QThreadPool, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPushButton, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget, QMenu, QStyle, QSystemTrayIcon,
)

from engine.aip.core import RULESET_VERSION
from engine.aip.store import CatalogStore
from .config import backup_dir, database_path, load_config, load_universe_status, save_config, update_universe_status
from .github_app import AppConfig, GitHubAPIError, GitHubAppClient, private_key_is_configured, store_private_key_in_keyring
from .moderation import ModerationRunner
from .processor import SubmissionProcessor
from .public_api import PublicGitHubClient
from .vacuum_engine import AutonomousVacuumEngine
from .rescan_engine import CatalogRescanEngine
from engine.aip.vacuum import LegalAdmissionGate, TrustTier, load_trusted_sources


NAV_ITEMS = [
    ("Dashboard", "Dashboard"), ("Incoming Submissions", "Incoming Submissions"),
    ("Author Registry", "Author Registry"),
    ("Processing Queue", "Processing Queue"), ("Accepted Projects", "Accepted Projects"),
    ("Rejected Submissions", "Rejected Submissions"), ("Duplicate Detection", "Duplicate Detection"),
    ("Categories and Topics", "Categories and Topics"), ("Algorithmic Brain", "Algorithmic Brain"),
    ("Security Center", "Security Center"), ("API Statistics", "API Statistics"),
    ("Publication History", "Publication History"), ("Audit Log", "Audit Log"),
    ("Autonomous Vacuum", "Autonomous Vacuum"),
    ("Catalog ReScan", "Catalog ReScan"),
    ("Project Universe", "Project Universe"),
    ("Settings", "Settings"), ("Backup and Recovery", "Backup and Recovery"),
]

RU = {
    "Cloud automation: checking GitHub…": "Облако · проверка GitHub…",
    "Open cloud runs": "Открыть облачные запуски",
    "Dashboard": "Обзор", "Incoming Submissions": "Новые заявки", "Processing Queue": "Очередь",
    "Author Registry": "Реестр авторов",
    "Accepted Projects": "Принятые проекты", "Rejected Submissions": "Отклонённые заявки",
    "Duplicate Detection": "Поиск дубликатов", "Categories and Topics": "Категории и темы",
    "Algorithmic Brain": "Алгоритмическое ядро", "Security Center": "Безопасность",
    "API Statistics": "Статистика API", "Publication History": "История публикаций",
    "Audit Log": "Журнал аудита", "Autonomous Vacuum": "Автономный пылесос",
    "Catalog ReScan": "Переобход каталога", "Project Universe": "Вселенная проектов",
    "AIP ReScan Engine": "Движок переобхода AIP",
    "Start or resume full re-scan": "Запустить или продолжить полный переобход",
    "Pause re-scan": "Приостановить переобход", "Stop re-scan": "Остановить переобход",
    "Refresh re-scan status": "Обновить состояние переобхода",
    "Retry after": "Повторить после",
    "PREPARING": "Подготовка", "RUNNING": "Выполняется", "WAITING_RATE_LIMIT": "Ожидает сброса лимита",
    "WAITING_NETWORK": "Ожидает восстановления сети", "PAUSED": "Приостановлен",
    "STOP_REQUESTED": "Остановлен на контрольной точке", "COMPLETED": "Завершён",
    "COMPLETED_WITH_WARNINGS": "Завершён с замечаниями", "FAILED": "Ошибка",
    "Run a full GitHub metadata scan and publish one consistent catalog snapshot?":
        "Проверить все проекты через GitHub и опубликовать один согласованный снимок каталога?",
    "Rescan run": "Запуск переобхода", "State": "Состояние", "Total": "Всего",
    "Processed": "Обработано", "Updated": "Обновлено", "Unchanged": "Без изменений",
    "Needs review": "Требует проверки", "Retryable": "Повторить позже", "Last error": "Последняя ошибка",
    "Full catalog re-scan finished.": "Полный переобход каталога завершён.",
    "Build Universe": "Собрать вселенную проектов",
    "Update Universe": "Обновить вселенную проектов",
    "Full Rebuild": "Полная перестройка",
    "Validate Universe": "Проверить вселенную проектов",
    "Publish Universe": "Опубликовать вселенную проектов",
    "View Universe Status": "Показать состояние карты",
    "Project Universe build finished.": "Сборка Project Universe завершена.",
    "Project Universe validation passed.": "Проверка Project Universe пройдена.",
    "Project Universe publication verified.": "Публикация Project Universe проверена.",
    "The public map deployment could not be verified; the GitHub commit may already exist.":
        "Не удалось подтвердить публикацию карты; коммит GitHub уже мог быть создан.",
    "Manual refresh of every project in the public catalog. Progress is saved in the local database.":
        "Обновление всех проектов открытого каталога вручную. Прогресс сохраняется в локальной базе данных.",
    "The re-scan is paused with progress saved.": "Переобход приостановлен, прогресс сохранён.",
    "The re-scan stopped at a safe checkpoint; progress is saved.": "Переобход остановлен на безопасной контрольной точке, прогресс сохранён.",
    "Autonomous Vacuum Engine": "Автономный движок сбора проектов",
    "Settings": "Настройки", "Backup and Recovery": "Резервные копии",
    "Start": "Запуск", "Pause": "Пауза", "Stop": "Стоп", "Process Now": "Обработать сейчас",
    "Start submissions": "Запуск заявок", "Submission mode · 60 seconds": "Режим заявок · 60 секунд",
    "Checking submissions…": "Проверка заявок…",
    "Submission check failed. The next scheduled check will retry.": "Проверка заявок не удалась. Повторим при следующей проверке.",
    "Show window": "Открыть окно", "Exit": "Выход",
    "Check and process submissions every 60 seconds, publishing accepted projects to GitHub. Discovery stays off. Continue?":
        "Проверять заявки каждые 60 секунд и публиковать принятые проекты в GitHub. Поиск новых источников выключен. Продолжить?",
    "AIP continues in the system tray.": "AIP продолжает работу в системном трее.",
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
        "Personal repository owner": "Владелец личного репозитория",
    "Immutable GitHub numeric ID match": "Совпадение неизменяемых числовых ID GitHub",
    "Organization repository": "Репозиторий организации",
    "Pending until authority is verified": "Ожидает подтверждения полномочий",
    "Popularity signals": "Показатели популярности",
    "Stars and followers never affect decisions": "Звёзды и подписчики не влияют на решения",
    "Taxonomy": "Таксономия", "One category and 1–5 verified repository topics": "Одна категория и 1–5 тем репозитория",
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
    "Trusted sources": "Доверенные источники", "Repository": "Репозиторий", "Proposed tier": "Предлагаемый уровень",
    "Tier": "Уровень", "Legal status": "Правовой статус", "Import enabled": "Импорт включён",
    "Processing state": "Состояние обработки", "Position": "Позиция", "Discovered": "Найдено",
    "Imported": "Импортировано", "Duplicates": "Дубликаты", "Last error": "Последняя ошибка",
    "Vacuum run history": "История циклов пылесоса", "Run ID": "ID цикла", "Current source": "Текущий источник",
    "Started": "Начат", "Completed": "Завершён", "Current state": "Текущее состояние",
    "Dry Run selected source": "Пробный запуск выбранного источника",
    "Activate selected source": "Активировать выбранный источник",
    "Deactivate selected source": "Отключить выбранный источник",
    "Open legal evidence": "Открыть правовые материалы", "Refresh sources": "Обновить источники",
    "Open the admission report": "Открыть отчёт о допуске",
    "No source selected.": "Источник не выбран.",
    "Source is not legally admitted.": "Источник не включён владельцем.",
    "Source activation requires owner authorization, an exact file scope, and matching current evidence.":
        "Для активации нужны разрешение владельца, точный перечень файлов и совпадающие актуальные данные источника.",
    "Source activation confirmed and saved locally.": "Активация источника подтверждена и сохранена локально.",
    "Source deactivated.": "Источник отключён.",
    "Sources are disabled until individually approved; this is a read-only audit.":
        "Проверка источника только читает его данные.",
    "Import remains disabled.": "Импорт включён владельцем только для поиска ссылок.",
    "This is a read-only source audit.": "Проверка источника только читает его данные.",
    "No activated operator-approved sources. The vacuum will not import anything.":
        "Нет активных источников, включённых владельцем. Пылесос ничего не импортирует.",
    "Start checks submissions every 60 seconds and immediately runs one batch of up to 10 candidates from the next enabled discovery source after an empty queue check; the queue is checked again after each batch. API/network errors prevent vacuum runs. Only project links and independently retrieved facts are published. Continue?":
        "Запуск проверяет заявки каждые 60 секунд и сразу запускает один пакет до 10 кандидатов из следующего включённого источника после пустой очереди; после каждого пакета очередь проверяется снова. При ошибке API или сети пылесос не запускается. Публикуются только ссылки на проекты и отдельно полученные факты. Продолжить?",
    "No projects were published.": "Проекты не публиковались.",
    "Projects discovered": "Обнаруженные проекты", "Owner Verified": "Владелец подтверждён",
    "Conditional": "Условный статус", "Review required": "Требуется проверка", "Blocked": "Заблокирован",
    "Disabled": "Отключён", "READY": "Готов", "COMPLETE": "Завершено", "RETRY": "Повтор",
    "STOPPED": "Остановлен", "IDLE": "Ожидание", "RECOVERY": "Восстановление",
    "COMPLETED": "Завершено", "RATE_LIMIT_WAIT": "Ожидает сброса лимита",
    "SUSPENDED_REVIEW": "Приостановлен для проверки",
    "CONDITIONAL": "Условный статус", "OPERATOR_APPROVED_DISCOVERY": "Включён владельцем: поиск ссылок",
    "REVIEW_REQUIRED": "Требуется проверка",
    "APPROVED": "Одобрен", "BLOCKED": "Заблокирован", "DISABLED": "Отключён",
    "SCANNING": "Сканирование", "PUBLISHED_AWAITING_DEPLOYMENT": "Ожидает публикации сайта",
    "Yes": "Да", "No": "Нет",
    "SUSPENDED_REVIEW": "Приостановлен для проверки", "PUBLISHED_AWAITING_DEPLOYMENT": "Ожидает публикации сайта",
    "no_activated_operator_sources": "нет активных источников, включённых владельцем",
    "source_not_operator_approved_for_discovery": "источник не включён владельцем для поиска ссылок",
    "public_api_rate_limit": "пауза пылесоса до сброса лимита публичного API",
    "github_app_rate_limit": "ожидание сброса лимита GitHub App",
    "source_import_disabled": "импорт из источника отключён",
    "source_tier_not_admitted": "фактический уровень источника не допущен",
    "verified_scope_incomplete": "точная разрешённая область использования не задана",
    "license_evidence_incomplete": "неполный пакет сведений о лицензии",
    "operator_activation_not_confirmed": "нет подтверждения оператора",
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
    "Accepted": "Принятые", "Rejected": "Отклонённые",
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
    "Create a consistent SQLite backup on the G: AIP data drive.": "Создание согласованной резервной копии SQLite на диске G:.",
    "Project Universe": "Вселенная проектов", "Refresh": "Обновить показатели", "Open public map": "Открыть публичную карту",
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
        self.cloud_status = QLabel("Cloud automation: checking GitHub…")
        self.cloud_status.setTextFormat(Qt.TextFormat.PlainText)
        self.cloud_status.setWordWrap(True)
        self.cloud_status.setObjectName("muted")
        layout.addWidget(self.cloud_status)
        self.cloud_run_url = "https://github.com/TPECKA180/awesome-indie-projects/actions/workflows/aip-daily.yml"
        cloud_link = QPushButton("Open cloud runs")
        cloud_link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.cloud_run_url)))
        layout.addWidget(cloud_link)
        self.cloud_network = QNetworkAccessManager(self)
        self.cloud_network.finished.connect(self.cloud_status_received)
        self.cloud_timer = QTimer(self)
        self.cloud_timer.setInterval(300_000)
        self.cloud_timer.timeout.connect(self.refresh_cloud_status)
        self.cloud_timer.start()
        QTimer.singleShot(2000, self.refresh_cloud_status)
        layout.addStretch(1)
        self.refresh()

    @Slot()
    def refresh_cloud_status(self):
        url = QUrl("https://raw.githubusercontent.com/TPECKA180/awesome-indie-projects/main/automation/status.json"
                   + "?t=" + str(int(datetime.now(timezone.utc).timestamp())))
        request = QNetworkRequest(url)
        request.setTransferTimeout(15000)
        request.setAttribute(QNetworkRequest.Attribute.CacheLoadControlAttribute,
                             QNetworkRequest.CacheLoadControl.AlwaysNetwork)
        self.cloud_network.get(request)

    @Slot(object)
    def cloud_status_received(self, reply):
        try:
            if reply.error():
                raise ValueError("Cloud status unavailable")
            raw = bytes(reply.readAll())
            if len(raw) > 65536:
                raise ValueError("Cloud status too large")
            data = json.loads(raw)
            stamp = str(data.get("checked_at", "—"))
            today = int(data.get("decisions_today", 0))
            remaining = int(data.get("open_submissions", 0))
            status = str(data.get("status", "—"))
            run_url = str(data.get("run_url", ""))
            if re.fullmatch(r"https://github\.com/TPECKA180/awesome-indie-projects/actions/runs/[0-9]+", run_url):
                self.cloud_run_url = run_url
            if self.main.language == "Русский":
                status = {"checked": "проверено", "prepared": "ожидает публикации", "published": "опубликовано",
                          "review_required": "нужна проверка", "not_run": "не запускалось"}.get(status, status)
                message = f"Облако · {status} · проверка {stamp} · решений сегодня {today} · открыто {remaining}"
            else:
                message = f"Cloud · {status} · checked {stamp} · decisions today {today} · open {remaining}"
            self.cloud_status.setText(message)
        except (ValueError, TypeError, json.JSONDecodeError):
            self.cloud_status.setText("Состояние облака недоступно" if self.main.language == "Русский"
                                      else "Cloud status unavailable")
        finally:
            reply.deleteLater()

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
            ("Personal repository owner", "Immutable GitHub numeric ID match"),
            ("Organization repository", "Pending until authority is verified"),
            ("Popularity signals", "Stars and followers never affect decisions"),
            ("Taxonomy", "One category and 1–5 verified repository topics"),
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


class VacuumPanel(QWidget):
    HEADERS = [
        "Repository", "Proposed tier", "Tier", "Legal status", "Import enabled",
        "Processing state", "Position", "Discovered", "Imported", "Duplicates", "Last error",
    ]

    def __init__(self, main_window: "MainWindow"):
        super().__init__()
        self.main = main_window
        self.last_cycle_result: dict[str, object] | None = None
        layout = QVBoxLayout(self)
        title = QLabel("Autonomous Vacuum Engine")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        self.status = QLabel("This is a read-only source audit.")
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")
        layout.addWidget(self.status)
        controls = QGridLayout()
        controls.setHorizontalSpacing(8)
        controls.setVerticalSpacing(6)
        for index, (label, callback) in enumerate((
            ("Start", main_window.start), ("Pause", main_window.pause),
            ("Stop", main_window.stop), ("Emergency Stop", main_window.emergency_stop),
            ("Dry Run selected source", self.run_dry_run),
            ("Activate selected source", self.activate_selected),
            ("Deactivate selected source", self.deactivate_selected),
            ("Open legal evidence", self.open_evidence), ("Refresh sources", self.refresh),
        )):
            button = QPushButton(label)
            button.clicked.connect(callback)
            controls.addWidget(button, index // 3, index % 3)
        for column in range(3):
            controls.setColumnStretch(column, 1)
        layout.addLayout(controls)
        self.table = QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 3)
        history_title = QLabel("Vacuum run history")
        history_title.setObjectName("pageTitle")
        layout.addWidget(history_title)
        self.history = QTableWidget(0, 6)
        self.history.setHorizontalHeaderLabels(["Run ID", "Current source", "Current state", "Started", "Completed", "Last error"])
        self.history.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.history.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.history, 1)
        self.refresh()


    def selected_source(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        source_id = self.table.item(row, 0).data(256)
        return next((source for source in self.main.vacuum_sources if source.source_id == source_id), None)

    def refresh(self):
        self.main.vacuum_sources = load_trusted_sources(str(self.main.vacuum_registry_path))
        states = {str(item["source_id"]): item for item in self.main.store.vacuum_source_states()}
        self.table.setRowCount(len(self.main.vacuum_sources))
        active = 0
        for row, source in enumerate(self.main.vacuum_sources):
            state = states.get(source.source_id, {})
            activated = bool(state.get("activated"))
            active += int(activated)
            values = (
                source.repository, source.proposed_tier.value, source.tier.value, source.legal_status,
                "Yes" if source.import_enabled else "No",
                str(state.get("processing_state", "DISABLED")), int(state.get("position", 0)),
                int(state.get("discovered_count", 0)), int(state.get("imported_count", 0)),
                int(state.get("duplicate_count", 0)), str(state.get("last_error") or ""),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 0:
                    item.setData(256, source.source_id)
                self.table.setItem(row, column, item)
        runs = self.main.store.vacuum_runs()
        self.history.setRowCount(len(runs))
        for row, run in enumerate(runs):
            values = (run["run_id"], run["current_source_id"], run["state"], run["started_at"], run["completed_at"], run["last_error"])
            for column, value in enumerate(values):
                self.history.setItem(row, column, QTableWidgetItem("" if value is None else str(value)))
        eligible = sum(source.import_enabled and source.legal_status in {"APPROVED", "OPERATOR_APPROVED_DISCOVERY"} for source in self.main.vacuum_sources)
        self.refresh_status(eligible, active)

    def refresh_status(self, eligible: int | None = None, active: int | None = None):
        if eligible is None:
            eligible = sum(source.import_enabled and source.legal_status in {"APPROVED", "OPERATOR_APPROVED_DISCOVERY"} for source in self.main.vacuum_sources)
        if active is None:
            active = sum(bool(item.get("activated")) for item in self.main.store.vacuum_source_states())
        if self.main.language == "Русский":
            message = (
                f"Источников, включённых владельцем: {eligible}; активировано: {active}. "
                "Уровень источника не повышается автоматически. После успешной проверки без доступных заявок запускается один пакет до 10 кандидатов; затем очередь проверяется снова."
            )
        else:
            message = (
                f"{eligible} owner-enabled source(s); {active} activated. "
                "Sources are never promoted automatically. After a successful check with no actionable submissions, one batch of up to 10 candidates may run; then the queue is checked again."
            )
        cycle_text = self._format_cycle_result() if self.last_cycle_result else None
        self.status.setText(f"{message}\n{cycle_text}" if cycle_text else message)

    def _format_cycle_result(self) -> str:
        result = self.last_cycle_result or {}
        state = translate_text(str(result.get("state", "")), self.main.language)
        reason = translate_text(str(result.get("reason", "")), self.main.language)
        retry_at = result.get("retry_at")
        if self.main.language == "Русский":
            retry_text = f" · повтор после: {retry_at}" if retry_at else ""
            return (
                f"Источник: {result.get('source_id', '—')} · состояние: {state} · "
                f"кандидатов: {result.get('candidate_count', 0)} · новых: {result.get('new_count', 0)} · "
                f"дубликатов: {result.get('duplicate_count', 0)} · {reason}{retry_text}"
            )
        retry_text = f" · retry after: {retry_at}" if retry_at else ""
        return (
            f"Source: {result.get('source_id', '—')} · state: {state} · "
            f"candidates: {result.get('candidate_count', 0)} · new: {result.get('new_count', 0)} · "
            f"duplicates: {result.get('duplicate_count', 0)} · {reason}{retry_text}"
        )

    def run_dry_run(self):
        source = self.selected_source()
        if source is None:
            QMessageBox.information(self, "AIP", translate_text("No source selected.", self.main.language))
            return
        self.main.run_vacuum_dry_run(source.source_id)

    def activate_selected(self):
        source = self.selected_source()
        if source is None:
            QMessageBox.information(self, "AIP", translate_text("No source selected.", self.main.language))
            return
        allowed, reason = LegalAdmissionGate.check(
            source, current_repository_id=source.repository_id or 0,
            current_license_sha256=source.license_sha256,
            current_readme_sha256=source.readme_sha256,
            operator_approved_at="activation-preview",
        )
        if not allowed:
            QMessageBox.information(
                self, translate_text("Source is not legally admitted.", self.main.language),
                translate_text(reason, self.main.language) + "\n" +
                translate_text("Source activation requires owner authorization, an exact file scope, and matching current evidence.", self.main.language),
            )
            return
        answer = QMessageBox.warning(
            self, "AIP", translate_text("Activate selected source", self.main.language) +
            f"\n{source.repository}\n{source.legal_status} · {source.tier.value}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.main.activate_vacuum_source(source.source_id)

    def deactivate_selected(self):
        source = self.selected_source()
        if source is None:
            QMessageBox.information(self, "AIP", translate_text("No source selected.", self.main.language))
            return
        self.main.store.set_vacuum_source_activation(
            source.source_id, activated=False, now=datetime.now(timezone.utc),
        )
        self.refresh()

    def open_evidence(self):
        source = self.selected_source()
        if source is None:
            QMessageBox.information(self, "AIP", translate_text("No source selected.", self.main.language))
            return
        if source.license_url:
            QDesktopServices.openUrl(QUrl(source.license_url))
        else:
            report = self.main.vacuum_registry_path.parent.parent.parent / "docs" / "SOURCE_ADMISSION_REPORT.md"
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(report)))

    def show_dry_run(self, reports: list[dict[str, object]]):
        report = reports[0] if reports else {}
        summary = (
            f"{report.get('repository', '—')}: {report.get('audit_status', 'read-only audit complete')}; "
            f"links parsed={report.get('candidate_links_in_readme', '—')}; "
            f"license={report.get('current_license_spdx', '—')}. {translate_text('Import remains disabled.', self.main.language)}"
        )
        self.status.setText(summary)
        self.refresh()

    def show_cycle_result(self, result: dict[str, object]):
        self.last_cycle_result = dict(result)
        self.refresh()


class ReScanPanel(QWidget):
    def __init__(self, main_window: "MainWindow"):
        super().__init__()
        self.main = main_window
        layout = QVBoxLayout(self)
        title = QLabel("AIP ReScan Engine")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        self.status = QLabel("Manual refresh of every project in the public catalog. Progress is saved in the local database.")
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")
        layout.addWidget(self.status)
        controls = QHBoxLayout()
        for label, callback in (
            ("Start or resume full re-scan", main_window.start_rescan),
            ("Pause re-scan", main_window.pause_rescan),
            ("Stop re-scan", main_window.stop_rescan),
            ("Refresh re-scan status", self.refresh),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            controls.addWidget(button)
        layout.addLayout(controls)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Rescan run", "State", "Processed", "Total", "Retry after", "Last error"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        self.timer = QTimer(self)
        self.timer.setInterval(2500)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def refresh(self):
        with self.main.store.connect() as db:
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rescan_runs'").fetchone()
            if not exists:
                self.table.setRowCount(0)
                return
            runs = db.execute("SELECT * FROM rescan_runs ORDER BY started_at DESC LIMIT 10").fetchall()
            self.table.setRowCount(len(runs))
            for row, run in enumerate(runs):
                counts = {str(item["state"]): int(item["count"]) for item in db.execute(
                    "SELECT state,COUNT(*) AS count FROM rescan_queue WHERE run_id=? GROUP BY state", (run["run_id"],)
                )}
                total = sum(counts.values())
                processed = total - counts.get("queued", 0) - counts.get("retry", 0) - counts.get("running", 0)
                values = (run["run_id"], translate_text(str(run["state"]), self.main.language), processed, total,
                          run["retry_at"] or "", run["last_error"] or "")
                for column, value in enumerate(values):
                    self.table.setItem(row, column, QTableWidgetItem(str(value)))
                if row == 0:
                    if self.main.language == "Русский":
                        self.status.setText(
                            f"Обновлено: {counts.get('updated', 0)} · без изменений: {counts.get('unchanged', 0)} · "
                            f"требуют проверки: {counts.get('needs_review', 0)} · повторить позже: {counts.get('retry', 0)}. "
                            f"Очередь: {processed}/{total}."
                        )
                    else:
                        self.status.setText(
                            f"{counts.get('updated', 0)} updated · {counts.get('unchanged', 0)} unchanged · "
                            f"{counts.get('needs_review', 0)} need review · {counts.get('retry', 0)} retryable. "
                            f"Queue position: {processed}/{total}."
                        )

class AuthorsPanel(QWidget):
    HEADERS = ["GitHub ID", "Username", "Profile", "First submission", "Last submission",
               "Submissions", "Accepted", "Rejected", "Projects"]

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
                author["last_submission_at"], author["total_submissions"], author["accepted_count"],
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


class UniversePanel(QWidget):
    """Live, factual monitor for the map generated by the existing publish pipeline."""

    SITE_URL = "https://tpecka180.github.io/awesome-indie-projects/universe.html"
    FIELD_LABELS = {
        "state": ("State", "Состояние"),
        "lastBuildAt": ("Last build", "Последняя сборка"),
        "lastPublishedAt": ("Last publication", "Последняя публикация"),
        "catalogVersion": ("Catalog version", "Версия каталога"),
        "projectCount": ("Projects / stars", "Проекты / звёзды"),
        "constellationCount": ("Constellations", "Созвездия"),
        "connectionCount": ("Connections", "Связи"),
        "isolatedCount": ("Isolated stars", "Изолированные звёзды"),
        "linkLimits": ("Connection limit violations", "Нарушения лимита связей"),
        "universeDataBytes": ("Map data size", "Размер данных карты"),
        "generatedSiteBytes": ("Generated site files", "Размер собранного сайта"),
        "publicRepositoryBytes": ("Repository size upper bound", "Верхняя оценка размера репозитория"),
        "buildSeconds": ("Build time", "Время сборки"),
        "languageBytesCoverage": ("Language byte cache", "Покрытие байтами языков"),
        "starCountCoverage": ("GitHub star count coverage", "Покрытие счётчиком звёзд GitHub"),
        "lastCommitSha": ("Published commit", "Опубликованный коммит"),
        "lastError": ("Last error", "Последняя ошибка"),
    }

    def __init__(self, main_window: "MainWindow"):
        super().__init__()
        self.main = main_window
        layout = QVBoxLayout(self)
        heading = QLabel("Project Universe")
        heading.setObjectName("pageTitle")
        layout.addWidget(heading)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setObjectName("muted")
        layout.addWidget(self.hint)
        self.values: dict[str, QLabel] = {}
        self.row_labels: dict[str, QLabel] = {}
        form = QFormLayout()
        for key, names in self.FIELD_LABELS.items():
            label = QLabel(names[0] if self.main.language == "English" else names[1])
            value = QLabel("—")
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            if key in {"state", "lastError"}:
                value.setObjectName("status" if key == "state" else "muted")
            form.addRow(label, value)
            self.values[key] = value
            self.row_labels[key] = label
        layout.addLayout(form)
        actions = QHBoxLayout()
        self.refresh_button = QPushButton()
        self.refresh_button.clicked.connect(self.refresh)
        self.open_site_button = QPushButton()
        self.open_site_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.SITE_URL)))
        self.action_buttons: list[QPushButton] = []
        actions.addWidget(self.refresh_button)
        actions.addWidget(self.open_site_button)
        layout.addLayout(actions)
        commands = QGridLayout()
        definitions = (
            ("Build Universe", lambda: self.main.run_universe_task("build")),
            ("Update Universe", self.main.start_rescan),
            ("Full Rebuild", lambda: self.main.run_universe_task("rebuild")),
            ("Validate Universe", lambda: self.main.run_universe_task("validate")),
            ("Publish Universe", lambda: self.main.run_universe_task("publish")),
            ("View Universe Status", self.show_status),
        )
        for index, (label, callback) in enumerate(definitions):
            button = QPushButton(label)
            button.clicked.connect(callback)
            commands.addWidget(button, index // 3, index % 3)
            self.action_buttons.append(button)
        layout.addLayout(commands)
        layout.addStretch(1)
        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    @staticmethod
    def _size(value: object, language: str) -> str:
        try:
            size = int(value)
        except (TypeError, ValueError, OverflowError):
            return "—"
        units = ("Б", "КиБ", "МиБ", "ГиБ") if language == "Русский" else ("B", "KiB", "MiB", "GiB")
        amount = float(size)
        unit = 0
        while amount >= 1024 and unit < len(units) - 1:
            amount /= 1024
            unit += 1
        return f"{amount:.2f} {units[unit]}"

    @staticmethod
    def _coverage(value: object, total: object) -> str:
        try:
            count, denominator = int(value), int(total)
        except (TypeError, ValueError, OverflowError):
            return "—"
        percentage = (100.0 * count / denominator) if denominator else 0.0
        return f"{count:,} / {denominator:,} ({percentage:.1f}%)"

    def refresh(self):
        status = load_universe_status()
        language = self.main.language
        self.hint.setText(
            "Метрики обновляет тот же локальный сборщик и процесс публикации GitHub, который обновляет каталог."
            if language == "Русский" else
            "Live metrics are written by the same local build and GitHub publication pipeline that updates the catalog."
        )
        self.refresh_button.setText("Обновить показатели" if language == "Русский" else "Refresh")
        self.open_site_button.setText("Открыть публичную карту" if language == "Русский" else "Open public map")
        for button in self.action_buttons:
            button.setText(translate_text(button.text(), language))
        for key, label in self.row_labels.items():
            label.setText(self.FIELD_LABELS[key][1 if language == "Русский" else 0])
        missing = "Not built yet" if language == "English" else "Карта ещё не собиралась"
        no_errors = "None recorded" if language == "English" else "Нет"
        value = str(status.get("state", missing))
        state_names = {"Ready": "Готово", "Building": "Сборка", "Publishing": "Публикация", "Error": "Ошибка"}
        self.values["state"].setText(state_names.get(value, value) if language == "Русский" else value)
        self.values["lastBuildAt"].setText(str(status.get("lastBuildAt") or "—"))
        self.values["lastPublishedAt"].setText(str(status.get("lastPublishedAt") or "—"))
        self.values["catalogVersion"].setText(str(status.get("catalogVersion") or "—"))
        self.values["projectCount"].setText(str(status.get("projectCount", "—")))
        self.values["constellationCount"].setText(str(status.get("constellationCount", "—")))
        self.values["connectionCount"].setText(str(status.get("connectionCount", "—")))
        self.values["isolatedCount"].setText(str(status.get("isolatedCount", "—")))
        try:
            project_count = int(status.get("projectCount", 0) or 0)
            isolated = int(status.get("isolatedCount", 0) or 0) if project_count >= 2 else 0
            violations = isolated + max(0, int(status.get("maximumDegree", 0) or 0) - 5)
            limit_value = str(violations)
        except (TypeError, ValueError):
            limit_value = "—"
        self.values["linkLimits"].setText(limit_value)
        self.values["universeDataBytes"].setText(self._size(status.get("universeDataBytes"), language))
        self.values["generatedSiteBytes"].setText(self._size(status.get("generatedSiteBytes"), language))
        self.values["publicRepositoryBytes"].setText(self._size(status.get("publicRepositoryBytes"), language))
        seconds = status.get("buildSeconds")
        self.values["buildSeconds"].setText((f"{seconds} сек." if language == "Русский" else f"{seconds} s") if seconds is not None else "—")
        total = status.get("projectCount")
        self.values["languageBytesCoverage"].setText(self._coverage(status.get("languageBytesCoverage"), total))
        self.values["starCountCoverage"].setText(self._coverage(status.get("starCountCoverage"), total))
        commit = str(status.get("lastCommitSha") or "—")
        self.values["lastCommitSha"].setText(commit[:12] if commit != "—" else commit)
        self.values["lastError"].setText(str(status.get("lastError") or no_errors))

    def show_status(self):
        self.refresh()
        status = load_universe_status()
        language = self.main.language
        summary = "\n".join((
            ("Состояние: " if language == "Русский" else "State: ") + str(status.get("state", "—")),
            ("Последняя сборка: " if language == "Русский" else "Last build: ") + str(status.get("lastBuildAt", "—")),
            ("Последняя публикация: " if language == "Русский" else "Last publication: ") + str(status.get("lastPublishedAt", "—")),
            ("Проектов / связей: " if language == "Русский" else "Projects / links: ") +
            f"{status.get('projectCount', '—')} / {status.get('connectionCount', '—')}",
            ("Коммит: " if language == "Русский" else "Commit: ") + str(status.get("lastCommitSha", "—")),
            ("Ошибка: " if language == "Русский" else "Error: ") + str(status.get("lastError") or "—"),
        ))
        QMessageBox.information(self, "Project Universe", summary)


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
        self.vacuum_registry_path = Path(__file__).resolve().parents[1] / "data/sources/trusted_sources.json"
        self.vacuum_sources = load_trusted_sources(str(self.vacuum_registry_path))
        self.vacuum_emergency_stop = threading.Event()
        self.vacuum_schedule_enabled = False
        self._exit_requested = False
        self.tray = None
        self.rescan_pause_event = threading.Event()
        self.rescan_stop_event = threading.Event()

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
            "Autonomous Vacuum": "Owner-enabled link discovery from technically audited README sources; entries use independently retrieved project facts.",
            "Catalog ReScan": "Manually refreshes every published project, saves each checkpoint locally, and publishes one validated metadata snapshot.",
            "Project Universe": "Shows only measured build and publication metrics from the locally generated 3D catalog map.",
            "Backup and Recovery": "Create a consistent SQLite backup on the G: AIP data drive.",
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
            elif key == "Autonomous Vacuum":
                page = VacuumPanel(self)
            elif key == "Catalog ReScan":
                page = ReScanPanel(self)
            elif key == "Project Universe":
                page = UniversePanel(self)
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
            ("Start submissions", self.start_submissions), ("Start", self.start), ("Pause", self.pause), ("Stop", self.stop),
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
            QTableWidget { gridline-color:#344035; selection-background-color:#263126; selection-color:#eef2ec; }
            QHeaderView::section { background:#202820; color:#eef2ec; border:1px solid #344035; padding:6px; }
            QTableCornerButton::section { background:#202820; border:1px solid #344035; }
        """)
        self.language_choice.setCurrentText("Русский")
        self._setup_tray()

    def _setup_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon), self)
        menu = QMenu(self)
        self.tray_show = menu.addAction(translate_text("Show window", self.language), self.show_from_tray)
        self.tray_pause = menu.addAction(translate_text("Pause", self.language), self.pause)
        self.tray_stop = menu.addAction(translate_text("Stop", self.language), self.stop)
        self.tray_exit = menu.addAction(translate_text("Exit", self.language), self.request_exit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.setToolTip("AIP Control Center")
        self.tray.show()

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_from_tray()

    def show_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def request_exit(self):
        self._exit_requested = True
        self.timer.stop()
        self.vacuum_schedule_enabled = False
        self.scheduled_mode_state = "stopped"
        if self.current_task is None:
            self.close()
        else:
            self.hide()

    def closeEvent(self, event):
        if not self._exit_requested and self.tray is not None and self.scheduled_mode_state == "running":
            event.ignore()
            self.hide()
            self.tray.showMessage("AIP Control Center", translate_text("AIP continues in the system tray.", self.language))
            return
        if self.current_task is not None:
            event.ignore()
            self.request_exit()
            return
        if self.tray is not None:
            self.tray.hide()
        event.accept()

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
        if self.tray is not None:
            for action in (self.tray_show, self.tray_pause, self.tray_stop, self.tray_exit):
                action.setText(translate_text(action.text(), self.language))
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
        vacuum_panel = self.pages.get("Autonomous Vacuum")
        if vacuum_panel is not None:
            vacuum_panel.refresh_status()
        rescan_panel = self.pages.get("Catalog ReScan")
        if isinstance(rescan_panel, ReScanPanel):
            rescan_panel.refresh()
        universe_panel = self.pages.get("Project Universe")
        if isinstance(universe_panel, UniversePanel):
            universe_panel.refresh()

    def _config(self) -> AppConfig | None:
        try:
            raw = load_config()
            return AppConfig(raw["app_id"], raw["installation_id"])
        except (KeyError, ValueError, OSError):
            return None

    def run_vacuum_dry_run(self, source_id: str):
        async def task():
            public = PublicGitHubClient()
            try:
                engine = AutonomousVacuumEngine(self.store, None, public, registry_path=self.vacuum_registry_path)
                return await engine.dry_run({source_id})
            finally:
                await public.close()
        self._launch(task, "This is a read-only source audit.", mode="vacuum_dry")

    def start_rescan(self):
        if self.current_task is not None:
            QMessageBox.information(self, "AIP", translate_text("A task is already running.", self.language))
            return
        cfg = self._config()
        if cfg is None:
            self.settings.message.setText(translate_text("Save valid App ID and Installation ID first.", self.language))
            self.select_page("Settings")
            return
        choice = QMessageBox.warning(
            self, translate_text("Catalog ReScan", self.language),
            translate_text("Run a full GitHub metadata scan and publish one consistent catalog snapshot?", self.language),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if choice != QMessageBox.StandardButton.Yes:
            return
        self.rescan_pause_event.clear()
        self.rescan_stop_event.clear()
        pause_event, stop_event = self.rescan_pause_event, self.rescan_stop_event

        async def task():
            app = GitHubAppClient(cfg)
            public = None
            try:
                token = await app.installation_token()
                public = PublicGitHubClient(token=token.value)
                engine = CatalogRescanEngine(self.store, public, app)
                source_sha = await app.current_main_sha()
                catalog = await app.read_public_catalog(branch=source_sha)
                return await engine.run(
                    catalog, source_sha=source_sha,
                    should_pause=pause_event.is_set, should_stop=stop_event.is_set,
                )
            finally:
                if public is not None:
                    await public.close()
                await app.close()

        self._launch(task, "Full catalog re-scan finished.", mode="rescan")

    def run_universe_task(self, action: str):
        if action not in {"build", "rebuild", "validate", "publish"}:
            raise ValueError("Unknown Project Universe action")
        if self.current_task is not None:
            QMessageBox.information(self, "AIP", translate_text("A task is already running.", self.language))
            return
        cfg = self._config()
        if cfg is None:
            self.settings.message.setText(translate_text("Save valid App ID and Installation ID first.", self.language))
            self.select_page("Settings")
            return

        async def task():
            app = GitHubAppClient(cfg)
            try:
                from .publication import build_catalog_publication, validate_universe_publication
                source_sha = await app.current_main_sha()
                catalog = await app.read_public_catalog(branch=source_sha)
                readme = await app.read_public_readme(ref=source_sha)
                files = build_catalog_publication(
                    catalog, readme_template=readme,
                    cache_universe_layout=action != "rebuild",
                )
                metrics = validate_universe_publication(files)
                manifest = json.loads(files["data/universe/manifest.json"])
                update_universe_status(
                    state="Ready", lastValidatedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    lastAction=action, sourceCommitSha=source_sha,
                )
                if action == "publish":
                    publication = await app.publish_catalog_files(
                        files, commit_message="Publish AIP Project Universe",
                    )
                    update_universe_status(lastCommitSha=publication.get("commit_sha", ""))
                    from .public_api import PublicGitHubClient
                    public = PublicGitHubClient()
                    try:
                        verified = await public.verify_universe_deployment(manifest)
                    finally:
                        await public.close()
                    if not verified:
                        update_universe_status(
                            state="Error",
                            lastError="The GitHub commit may exist, but GitHub Pages did not serve the expected Universe manifest before timeout.",
                        )
                        return {**metrics, "commit_sha": publication.get("commit_sha"), "deployed": False}
                    update_universe_status(
                        state="Ready", universePageVerifiedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        lastError="",
                    )
                    return {**metrics, "commit_sha": publication.get("commit_sha"), "deployed": True}
                return {**metrics, "catalogVersion": manifest.get("catalogVersion"), "action": action}
            finally:
                await app.close()

        messages = {
            "build": "Project Universe build finished.",
            "rebuild": "Project Universe build finished.",
            "validate": "Project Universe validation passed.",
            "publish": "Project Universe publication verified.",
        }
        self._launch(task, messages[action], mode="universe_" + action)

    def pause_rescan(self):
        if self.current_task is not None and getattr(self, "task_mode", None) == "rescan":
            self.rescan_pause_event.set()

    def stop_rescan(self):
        if self.current_task is not None and getattr(self, "task_mode", None) == "rescan":
            self.rescan_stop_event.set()

    def activate_vacuum_source(self, source_id: str):
        source = next((item for item in self.vacuum_sources if item.source_id == source_id), None)
        if source is None:
            return

        async def task():
            public = PublicGitHubClient()
            try:
                engine = AutonomousVacuumEngine(self.store, None, public, registry_path=self.vacuum_registry_path)
                evidence = await engine.audit_source(source)
                allowed, reason = LegalAdmissionGate.check(
                    source, current_repository_id=int(evidence["repository_id"]),
                    current_license_sha256=str(evidence["license_sha256"]),
                    current_readme_sha256=str(evidence["readme_sha256"]),
                    operator_approved_at="operator-confirmation-pending",
                )
                if not allowed:
                    raise RuntimeError(reason)
                now = datetime.now(timezone.utc)
                self.store.set_vacuum_source_activation(
                    source_id, activated=True, now=now, operator_approved_at=now,
                )
                return {"source_id": source_id, "activated": True}
            finally:
                await public.close()

        self._launch(task, "Source activation confirmed and saved locally.", mode="vacuum_activation")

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
            if isinstance(page, (AuthorsPanel, StoreTablePanel, BackupPanel, SecurityPanel, VacuumPanel, ReScanPanel)):
                page.refresh()
        if mode == "moderation" and self.scheduled_mode_state == "running" and self.timer.isActive():
            footer = "Automatic moderation · 60 seconds" if self.vacuum_schedule_enabled else "Submission mode · 60 seconds"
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
        if mode == "universe_publish" and isinstance(result, dict) and not result.get("deployed"):
            self.dashboard.status.setText(translate_text(
                "The public map deployment could not be verified; the GitHub commit may already exist.", self.language,
            ))
        elif mode.startswith("universe_") and isinstance(result, dict):
            action = mode.removeprefix("universe_")
            details = f" · {result.get('projectCount', 0)} projects · {result.get('connectionCount', 0)} connections"
            if result.get("commit_sha"):
                details += " · " + str(result["commit_sha"])[:12]
            self.dashboard.status.setText(message + details)
        if mode == "vacuum_dry":
            panel = self.pages.get("Autonomous Vacuum")
            if isinstance(panel, VacuumPanel) and isinstance(result, list):
                panel.show_dry_run(result)
            result = None
        if mode == "rescan" and isinstance(result, dict):
            state = result.get("state")
            if state == "PAUSED":
                message = translate_text("The re-scan is paused with progress saved.", self.language)
            elif state == "STOP_REQUESTED":
                message = translate_text("The re-scan stopped at a safe checkpoint; progress is saved.", self.language)
            elif state == "COMPLETED_WITH_WARNINGS":
                message = translate_text("Full catalog re-scan finished.", self.language) + " Needs review: " + str(result.get("counts", {}).get("needs_review", 0))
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
            vacuum_result = result.get("vacuum_result")
            vacuum_panel = self.pages.get("Autonomous Vacuum")
            if isinstance(vacuum_result, dict) and isinstance(vacuum_panel, VacuumPanel):
                vacuum_panel.show_cycle_result(vacuum_result)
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
        if self._exit_requested:
            self.close()

    @Slot(str)
    def _task_failed(self, error: str, mode: str = "dry_run"):
        self.current_task = None
        self.moderation_stop = None
        if self._exit_requested:
            self.close()
            return
        if mode == "moderation" and self.scheduled_mode_state == "running" and self.timer.isActive():
            self.footer_status.setText("Submission mode · 60 seconds" if not self.vacuum_schedule_enabled
                                       else "Automatic moderation · 60 seconds")
            self.dashboard.status.setText("Submission check failed. The next scheduled check will retry.")
            self.settings.message.setText(error)
            self.apply_translations()
            return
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
        if mode == "universe_publish":
            self.dashboard.status.setText(translate_text(
                "The public map deployment could not be verified; the GitHub commit may already exist.", self.language,
            ))
        vacuum_panel = self.pages.get("Autonomous Vacuum")
        if mode == "vacuum_dry" and isinstance(vacuum_panel, VacuumPanel):
            vacuum_panel.status.setText(translate_text(error, self.language))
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
            public_client = None
            try:
                token = await client.installation_token()
                public_client = PublicGitHubClient(token=token.value)
                processor = SubmissionProcessor(self.store, client, public_client=public_client)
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
                if public_client is not None:
                    await public_client.close()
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
            app_rate_key = "aip_github_app_retry_at"
            app_retry_text = self.store.get_sync_state(app_rate_key)
            app_retry_at = None
            if app_retry_text:
                try:
                    app_retry_at = datetime.fromisoformat(app_retry_text)
                except ValueError:
                    self.store.set_sync_state(app_rate_key, "")
            now = datetime.now(timezone.utc)
            if app_retry_at is not None and app_retry_at > now:
                return {
                    "decisions": [], "api_stats": {},
                    "vacuum_result": {
                        "state": "RATE_LIMIT_WAIT", "reason": "github_app_rate_limit",
                        "retry_at": app_retry_at.isoformat(), "published": False,
                    },
                }
            if app_retry_text:
                self.store.set_sync_state(app_rate_key, "")
            client = GitHubAppClient(cfg)
            processor = None
            try:
                token = await client.installation_token()
                public_client = PublicGitHubClient(token=token.value)
                processor = SubmissionProcessor(self.store, client, public_client=public_client)
                runner = ModerationRunner(self.store, processor, client, should_stop=stop_event.is_set)
                try:
                    decisions = await runner.process_queue()
                except GitHubAPIError as exc:
                    if exc.status_code != 429 and not (exc.status_code == 403 and exc.retry_at):
                        raise
                    retry_at = exc.retry_at or getattr(client, "_rate_limit_until", None)
                    retry_at = retry_at or (datetime.now(timezone.utc) + timedelta(hours=1))
                    self.store.set_sync_state(app_rate_key, retry_at.isoformat())
                    return {
                        "decisions": [], "api_stats": {},
                        "vacuum_result": {
                            "state": "RATE_LIMIT_WAIT", "reason": "github_app_rate_limit",
                            "retry_at": retry_at.isoformat(), "published": False,
                        },
                    }
                vacuum_result = None
                if self.scheduled_mode_state == "running" and self.vacuum_schedule_enabled:
                    retryable_queue = any(decision.status == "retry" for _, decision in decisions)
                    if not retryable_queue:
                        rate_key = "aip_vacuum_public_api_retry_at"
                        now = datetime.now(timezone.utc)
                        retry_text = self.store.get_sync_state(rate_key)
                        retry_at = None
                        if retry_text:
                            try:
                                retry_at = datetime.fromisoformat(retry_text)
                            except ValueError:
                                self.store.set_sync_state(rate_key, "")
                        if retry_at is not None and retry_at > now:
                            vacuum_result = {
                                "state": "RATE_LIMIT_WAIT", "reason": "public_api_rate_limit",
                                "retry_at": retry_at.isoformat(), "published": False,
                            }
                        else:
                            if retry_text:
                                self.store.set_sync_state(rate_key, "")
                            vacuum = AutonomousVacuumEngine(
                                self.store, client, processor.public_client,
                                registry_path=self.vacuum_registry_path,
                                should_emergency_stop=self.vacuum_emergency_stop.is_set,
                            )
                            try:
                                vacuum_result = await vacuum.run_cycle()
                            except GitHubAPIError as exc:
                                if exc.status_code != 429 and not (exc.status_code == 403 and exc.retry_at):
                                    raise
                                retry_at = exc.retry_at or getattr(processor.public_client, "_rate_limit_until", None)
                                retry_at = retry_at or (now + timedelta(hours=1))
                                self.store.set_sync_state(rate_key, retry_at.isoformat())
                                vacuum_result = {
                                    "state": "RATE_LIMIT_WAIT", "reason": "public_api_rate_limit",
                                    "retry_at": retry_at.isoformat(), "published": False,
                                }
                stats = {
                    "app rate limit remaining": client.rate_limit_remaining,
                    "app rate limit reset": client.rate_limit_reset,
                    "public rate limit remaining": processor.public_client.rate_limit_remaining,
                    "public rate limit reset": processor.public_client.rate_limit_reset,
                }
                result = {"decisions": decisions, "api_stats": stats}
                if vacuum_result is not None:
                    result["vacuum_result"] = vacuum_result
                return result
            finally:
                if processor is not None:
                    await processor.close()
                    await processor.public_client.close()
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
        self.dashboard.status.setText("Checking submissions…")
        self.apply_translations()
        self._run_moderation(cfg)

    @Slot()
    def start(self):
        self._start_scheduled(include_vacuum=True)

    @Slot()
    def start_submissions(self):
        self._start_scheduled(include_vacuum=False)

    def _start_scheduled(self, *, include_vacuum: bool):
        if self.current_task is not None:
            QMessageBox.information(self, "AIP", translate_text("A task is already running.", self.language))
            return
        cfg = self._config()
        if cfg is None:
            self.select_page("Settings")
            return
        choice = QMessageBox.warning(
            self, translate_text("Confirm GitHub moderation", self.language),
            translate_text(
                "Start checks submissions every 60 seconds and immediately runs one batch of up to 10 candidates from the next enabled discovery source after an empty queue check; the queue is checked again after each batch. API/network errors prevent vacuum runs. Only project links and independently retrieved facts are published. Continue?"
                if include_vacuum else
                "Check and process submissions every 60 seconds, publishing accepted projects to GitHub. Discovery stays off. Continue?",
                self.language),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if choice != QMessageBox.StandardButton.Yes:
            self.dashboard.status.setText("Moderation cancelled.")
            self.apply_translations()
            return
        self.vacuum_schedule_enabled = include_vacuum
        now = datetime.now(timezone.utc)
        for source in self.vacuum_sources:
            if include_vacuum and source.import_enabled and source.legal_status == "OPERATOR_APPROVED_DISCOVERY":
                self.store.set_vacuum_source_activation(
                    source.source_id, activated=True, now=now,
                    operator_approved_at=now,
                )
        self.vacuum_emergency_stop.clear()
        self.timer.start()
        self.scheduled_mode_state = "running"
        self.footer_status.setText("Automatic moderation · 60 seconds" if include_vacuum else "Submission mode · 60 seconds")
        self.apply_translations()
        self.run_scheduled_moderation()

    @Slot()
    def pause(self):
        self.timer.stop()
        self.vacuum_schedule_enabled = False
        if self.scheduled_mode_state is not None:
            self.scheduled_mode_state = "paused"
        self.footer_status.setText("Paused · automatic moderation")
        self.apply_translations()

    @Slot()
    def stop(self):
        self.timer.stop()
        self.vacuum_schedule_enabled = False
        if self.scheduled_mode_state is not None:
            self.scheduled_mode_state = "stopped"
        if self.moderation_stop is not None:
            self.moderation_stop.set()
        self.footer_status.setText("Stopped · automatic moderation")
        self.apply_translations()

    @Slot()
    def emergency_stop(self):
        self.timer.stop()
        self.vacuum_schedule_enabled = False
        self.vacuum_emergency_stop.set()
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

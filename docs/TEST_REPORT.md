# Test report

Verification performed on 2026-12-05 from the repository's pinned Windows Python 3.12.7 environment.

## Automated checks

- `.venv\Scripts\python.exe -m pytest -q`: **70 passed**.
- `.venv\Scripts\python.exe -m compileall -q application engine site tests`: passed.
- `git diff --check`: passed.
- The tests cover deterministic rule boundaries, strict Issue Forms, 168-hour quotas, ownership and transfer checks, organization-pending behavior, duplicate catalog IDs, author history, backup/restore and schema migration, idempotent GitHub comments and labels, non-blind retries, fast-forward publication, recoverable remote action journals, edit/retry behavior, emergency stop, Russian UI text and confirmation cancellation, and isolated generated-site output.
- GitHub write behavior is exercised with mocked API responses only; these tests do not mutate the real repository.

## Packaged Windows app

- Built one-file windowed executable from `packaging/AIP_Control_Center.spec` using PyInstaller 6.22.3.
- Launched `F:\AIP\BUILD\AIP_Control_Center.exe`; verified the Russian dashboard and the **Модерировать** and **Восстановить базу** controls.
- Used the packaged app's **Проверить подключение** action. The installation-token request succeeded. The token value was not displayed or logged.
- Used the packaged app's read-only **Пробный запуск** action. It connected to GitHub, read the queue, returned 0 open submissions, and reported that no GitHub writes were made.
- Opened the live-moderation warning and cancelled it. No moderation task or remote write started.
- SHA-256: `c8e289b01018af97428595630e84274e72757853be6b268ee63d1b16260869d2`.

## Live GitHub and site checks

- The GitHub App is scoped to `TPECKA180/awesome-indie-projects`; its live token includes `issues: write`, `contents: write`, and `metadata: read`.
- A live read of the labeled open submission queue returned **0 Issues**. No live comments, labels, closures, commits, or catalog changes were made.
- The public site was previously observed returning HTTP 200. Its catalog currently has 0 projects and 0 developer pages.

## Remaining release blockers

- No controlled real submission Issue has been processed end to end. Live accept/reject comments, workflow labels, closure, publication commit, deployed generated pages, and removal of a temporary test listing are not yet verified.
- No full-system recovery drill has exercised the packaged EXE, Windows Credential Manager, database restore, and GitHub reconnection together.
- The site generator has unit coverage, but a full 1,000/10,000/100,000 project site-render benchmark has not been run.
- Several Control Center screens are informational panels rather than complete operational views. Do not claim that every planned product feature is implemented.

The software is a release candidate, not a certified 1.0.0 release, until the live controlled integration test and remaining release checks are complete.

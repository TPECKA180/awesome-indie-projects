# Implementation status against the AIP prompts

Last checked: 2026-12-05. This is a progress report, not a 1.0.0 readiness claim.

## Confirmed working

- Public repository `TPECKA180/awesome-indie-projects`; Issues and Discussions enabled, Wiki disabled, Pages enabled, `main` default branch, GitHub Actions absent from the repository workflow directory.
- GitHub App `AIP Algorithmic Brain` installed with selected-repository access limited to this repository. App/Installation IDs are saved locally; the private key is in Windows Credential Manager.
- Live App token request succeeded with `issues: write`, `contents: write`, and `metadata: read`. A read-only queue check succeeded and found zero labeled open submission Issues. Mocked tests now cover narrowly scoped write primitives, but no moderation writes or catalog commits have been made live.
- Issue Forms, deterministic local rules, rolling 168-hour quota, personal-repository owner-ID checks, organization-pending behavior, duplicate checks, SQLite author/ownership history, and public Developers page generation are present.
- AIP Control Center launches from the internal Windows EXE, has 15 navigation screens, starts in Russian with an English switch, can poll every 60 seconds while open, and supports database backup/restore. The current source Dry Run reads the published catalog as well as the queue so previously published repository IDs are part of duplicate checks.
- The static site is online and the homepage returned HTTP 200. The public catalog currently has zero projects and zero developer records.
- The current automated suite has 59 passing tests, including Russian/English Control Center switching, rejected-issue quota persistence, per-user limits across different repositories, author rename history, SQLite connection closure, safe restore/migration, remote-action recovery, GitHub write reconciliation, and isolated site generation. Synthetic SQLite read benchmarks completed through 100,000 projects; see `docs/BENCHMARK_REPORT.md`. The current internal EXE predates the latest GitHub client work and must be rebuilt before release.

## Still incomplete

- GitHub write primitives for comments, label addition, issue closure, and one-commit catalog publication are tested in isolation. The SQLite remote-action journal and isolated site renderer are ready for controller integration. They are not yet orchestrated by the moderation controller, so no complete live decision-to-publication workflow is available.
- No real submission Issue was available for an end-to-end test. The complete issue-to-decision-to-publication flow has not been verified.
- Organization authority is fail-closed and remains pending; no affirmative verification mechanism exists.
- AIP Guardian controls are partial. Rate limits and input checks exist, but abuse controls, operational monitoring, recovery drills, and mutation safeguards are not complete.
- Static-site SEO and generated pages exist, but there is no populated public directory, no live publication pipeline, and no search-index submission evidence.
- Backup creation and a validated restore flow with a pre-restore safety copy are implemented. A full-system recovery drill remains outstanding.
- The desktop polling loop runs only while the UI is open; no Windows startup/service or unattended operation is configured.
- The supplement's personal ownership, author rename, 167/168-hour boundary, organization-pending, and no-popularity checks are partly covered; organization representative verification, broad transfer/edit race cases, several-project sequences, and full load tests remain outstanding.
- No static-site generation benchmark, signed/public release, portable package, release certification, or promotion campaign have been completed.
- Several interface panels are informational placeholders rather than fully interactive features. User-facing setup and status documentation now distinguishes the tested Dry Run from the missing write/publish workflow.

## GitHub App and project membership

GitHub App installation is integration access, not membership as a human account. The repository's **Settings → Collaborators** page was checked: GitHub reports 0 collaborators and says only the owner can contribute. The separate **Settings → GitHub Apps** page lists **AIP Algorithmic Brain** as installed. Installing it does not add a person to **People/Collaborators** or create a contributor entry. An App bot identity is attributed to actions the app performs; the current build has not posted or committed anything. Do not grant it access to more repositories or invent a maintainer account just to change that display.

## Readiness

**Not ready for public automated moderation or a 1.0.0 release.** Keep the app in Dry Run until mutation handling, a controlled test issue with a cleanup plan, complete regression coverage, restore verification, and release review are done.

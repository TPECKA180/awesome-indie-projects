# Implementation status against the AIP prompts

Last checked: 2026-12-05. This is a progress report, not a 1.0.0 certification.

## Confirmed working

- Public repository `TPECKA180/awesome-indie-projects`; Issues and Discussions enabled, Wiki disabled, Pages enabled, `main` default branch, GitHub Actions absent from the moderation architecture.
- GitHub App `AIP Algorithmic Brain` installed with access restricted to this repository. Local App and Installation IDs are configured; the private key is in Windows Credential Manager.
- Live App token checks succeed with `issues: write`, `contents: write`, and `metadata: read`. The real labeled submission queue read returned zero open Issues.
- Rule engine, strict forms, UTC age checks, rolling 168-hour per-user cooldown, stable-ID ownership verification, organization-pending behavior, duplicate checks, private author history, and public Developers page generation are implemented.
- AIP Control Center defaults to Russian with an English switch. Dry Run is read-only. The **Moderate** action requires an explicit confirmation before applying GitHub actions.
- The moderation runner journals remote actions, reconciles uncertain responses, verifies Issue and repository ownership before advancing the ref, and builds the full public site in isolation before one fast-forward catalog commit.
- SQLite backup/validated restore and the one-file Windows EXE build are available. The newly built EXE launched and its GitHub token check succeeded.
- Automated suite: 70 passing tests. Synthetic SQLite benchmarks through 100,000 rows are documented in `docs/BENCHMARK_REPORT.md`.
- The public website is online; its current catalog has zero projects and zero developer records.

## Still incomplete or unverified

- No live issue-to-decision-to-publication integration test has been completed. The real queue was empty, so live comments, labels, closures, commit creation, deployed pages, and cleanup remain unverified.
- AIP cannot verify an organization's representative using the narrow App permissions. Organization submissions therefore stay pending and are never automatically published.
- The AIP Guardian design has input, permission, retry, and rate-limit safeguards, but no autonomous service, broad operational monitoring, or complete recovery drills. Polling only runs while the Windows app is open.
- Several dashboard panels are informational/local-data views, not complete management workflows; do not claim every idea in the master prompt is fully implemented.
- Public release certification, the controlled real Issue test, a full recovery drill, and a static-site render benchmark at 1,000/10,000/100,000 projects remain open.

## GitHub App and project membership

GitHub App installation is integration access, not membership as a human account. Its absence from **People/Collaborators** or **Contributors** is expected. GitHub attributes comments and commits to an App bot identity when the App performs those actions. The App must remain restricted to `TPECKA180/awesome-indie-projects`.

## Readiness

**Release candidate only. Do not publish or describe this as a certified 1.0.0 release until the controlled live integration test, recovery drill, and release review pass.**

# Test report

Verification performed on 2026-12-05 from the repository's pinned Windows Python 3.12.7 environment and the packaged Windows app. Live GitHub and website checks were made against the AIP repository only.

## Automated checks

- `.venv\Scripts\python.exe -m pytest -q`: **72 passed**.
- `.venv\Scripts\python.exe -m compileall -q application engine site tests benchmarks`: passed.
- `git diff --check`: passed.
- Coverage includes deterministic rule boundaries, strict Issue Forms, 168-hour quotas, ownership/transfer checks, organization-pending behavior, duplicate catalog IDs, author history, backup/restore and schema migration, idempotent GitHub comments and labels, non-blind retries, fast-forward publication, recoverable remote action journals, edit/retry behavior, emergency stop, Russian UI text and confirmation cancellation, isolated site output, and packaged-dependency retry diagnostics.
- Mocked tests do not mutate GitHub. The single real integration test below did.

## Packaged Windows app

- Built one-file windowed executable from `packaging/AIP_Control_Center.spec` using PyInstaller 6.22.3 and launched the current candidate from `F:\\AIP\\BUILD\\AIP-1.0.0-RC\\AIP_Control_Center.exe`.
- Verified the Russian dashboard, GitHub connection test, live moderation confirmation, successful moderation completion, backup, restore confirmation, and post-restore dashboard counts.
- First packaged integration attempt failed safely before publication because the dynamically loaded site builder could not import `xml.etree.ElementTree`. Added the hidden import, rebuilt, confirmed the archive contains ElementTree and its runtime modules, and reran the controlled workflow successfully.
- A separate Dry Run returned an empty open queue and made no GitHub writes. The current candidate displayed the Russian UI, verified its GitHub App connection, and completed a read-only Dry Run with an empty queue, zero projects/submissions, and a recorded sync time.
- Current candidate SHA-256: `58E5B92FA3A7E7E8766D73919A1DA23460D03E7186B006C3B4C2E09D9E6AAC52` (57,492,321 bytes). This is a release candidate, not a certified 1.0.0 package.
- Cancelling the live-moderation confirmation started no moderation task.

## Controlled live GitHub/site integration

- Confirmed the GitHub App connection from the packaged UI. Installation access remained restricted to `TPECKA180/awesome-indie-projects`; key material was not revealed.
- Processed the explicitly titled temporary Issue #1 through the app's confirmed live moderation path. The app verified the applicant/owner identity, created catalog and generated-site changes in a fast-forward commit, posted a GitHub App bot comment, applied `aip:accepted`, and closed the issue. The dashboard showed 1 project, 1 submission, and 1 accepted result.
- Public root and generated project page both returned HTTP 200 while the test entry was published.
- Removed the temporary listing with a normal revert commit (no force push). After deployment, public root returned HTTP 200 and the temporary project URL returned HTTP 404. Remote catalog JSON and local restored database both contain zero projects.
- The closed test Issue remains as an audit record with its temporary-test title, acceptance label, and bot comment. It is not in the live catalog.

## Synthetic static-site benchmark

- Site generation and category sharding passed at 1,000, 10,000, and 100,000 synthetic projects. Build times were 1.537 s, 15.785 s, and 169.889 s.
- The 100,000-record run verified all project counts in the full catalog and category shards, 200,235 output files, every shard below 1 MB, and 74.48 MiB Python-tracked peak. Synthetic rows shared one author/category/topic. See [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md) for output-size and workload limitations.

## Backup and recovery drill

- Created a pre-test SQLite backup; its `PRAGMA integrity_check` returned `ok` and its initial counts were 0 projects / 0 submissions.
- After live moderation, the database contained 1 project / 1 submission. Restored the pre-test backup using the packaged UI. Before replacing the database, the app created a safety backup containing the 1/1 state.
- The restored database and the safety backup both returned `integrity_check=ok`; restored counts were 0/0 and safety-copy counts were 1/1. The dashboard refreshed to zero projects and submissions. GitHub connection configuration remained available after restore.

## Remaining release blockers

- No fresh Windows profile test without development Python, long-running polling soak, disk-full drill, or full network-loss/recovery matrix has been completed.
- One accepted live case is not enough to validate every live rejection, retry, quota, changed-owner, and organization-pending scenario; these remain covered only in unit/mocked tests where noted.
- Several app panels remain informational; configurable operating modes, tray/background operation, and clean-profile Windows checks remain incomplete. Do not tag or announce a certified 1.0.0 until these remaining checks and release artifact review are complete.

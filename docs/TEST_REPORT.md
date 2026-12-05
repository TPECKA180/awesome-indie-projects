# Test report

Verification performed on 2026-12-05 from the repository's pinned Windows Python 3.12.7 environment and the packaged Windows app. Live GitHub and website checks were made against the AIP repository only.

## Automated checks

- `.venv\Scripts\python.exe -m pytest -q`: **73 passed**.
- `.venv\Scripts\python.exe -m compileall -q application engine site tests benchmarks`: passed.
- `git diff --check`: passed.
- Coverage includes deterministic rule boundaries, strict Issue Forms, 168-hour quotas, ownership/transfer checks, organization-pending behavior, duplicate catalog IDs, author history, backup/restore and schema migration, idempotent GitHub comments and labels, non-blind retries, fast-forward publication, recoverable remote action journals, edit/retry behavior, emergency stop, Russian UI text and confirmation cancellation, isolated site output, and packaged-dependency retry diagnostics.
- Mocked tests do not mutate GitHub. The single real integration test below did.

## Packaged Windows app

- Built one-file windowed executable from `packaging/AIP_Control_Center.spec` using PyInstaller 6.22.3 and launched the current candidate from `F:\\AIP\\BUILD\\AIP-1.0.0-RC4\\AIP_Control_Center.exe`.
- Verified the Russian dashboard, GitHub connection test, live moderation confirmation, successful moderation completion, backup, restore confirmation, and post-restore dashboard counts.
- First packaged integration attempt failed safely before publication because the dynamically loaded site builder could not import `xml.etree.ElementTree`. Added the hidden import, rebuilt, confirmed the archive contains ElementTree and its runtime modules, and reran the controlled workflow successfully.
- A separate Dry Run returned an empty open queue and made no GitHub writes. RC4 launched and displayed the Russian dashboard, updated status explanation, and zero metrics. RC4 also launched with `PATH` restricted to `C:\\Windows\\System32`; its window remained accessible without Python on `PATH`. This is not a fresh Windows-profile test. The new scheduled-moderation confirmation/cancel/start behavior is covered by the UI test. A new live connection check could not be completed through RC4's UI in this session; the previous candidate's packaged token check and Dry Run had succeeded.
- The current source's GitHub client was also tested against the live App credentials from the pinned Python environment: token issuance succeeded, the installation scope contained only `TPECKA180/awesome-indie-projects`, and a live read-only Dry Run evaluated zero submissions with no GitHub writes. This does not replace a connection check through RC4's GUI.
- Current RC4 EXE SHA-256: `E01C049F54AEC5BC6E5251EBCD0FAFBA623E875881CDF8ED1733B48B009A8D56` (57,492,543 bytes). Portable ZIP SHA-256: `4251A983BC5A155F188C4F51D65BBF8F55E9456C7B8F8AB79C00F509D25623EF` (57,120,578 bytes). Package contents were inspected. Both artifacts are release candidates, not a certified 1.0.0 release.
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

- No fresh Windows-profile test, long-running polling soak, disk-full drill, or full network-loss/recovery matrix has been completed. The RC4 launch with a restricted `PATH` passed, but it used the existing Windows profile.
- One accepted live case is not enough to validate every live rejection, retry, quota, changed-owner, and organization-pending scenario; these remain covered only in unit/mocked tests where noted.
- Several app panels remain informational; configurable operating modes, tray/background operation, and clean-profile Windows checks remain incomplete. Do not tag or announce a certified 1.0.0 until these remaining checks and release artifact review are complete.

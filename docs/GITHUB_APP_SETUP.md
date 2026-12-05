# GitHub App setup

The App registration and installation steps below are complete. The owner created the App and key in GitHub settings. The private key is stored locally in Windows Credential Manager; do not send it in chat or commit it to Git.

## Register the app

1. Sign in as TPECKA180 and open [Developer settings → GitHub Apps → New GitHub App](https://github.com/settings/apps/new).
2. Set **GitHub App name** to **AIP Algorithmic Brain**. GitHub will report if that name is unavailable.
3. Set **Homepage URL** to https://github.com/TPECKA180/awesome-indie-projects.
4. Leave **Callback URL** empty. Do not request user authorization.
5. Disable **Active** under Webhook. AIP polls the GitHub API and does not receive webhooks.
6. Under **Repository permissions**, set:
   - **Metadata:** Read-only (GitHub requires this).
   - **Issues:** Read and write.
   - **Contents:** Read and write.
7. Leave all organization, account, Actions, administration, secrets, and other permissions unset. Subscribe to no webhook events.
8. Keep the app private. Create it, then use **Generate a private key** on its settings page.

## Install on one repository

1. Open the App's **Install App** page.
2. Select the TPECKA180 account.
3. Choose **Only select repositories**, then select only awesome-indie-projects.
4. Complete installation. Do not grant the App access to any other repository.
5. Record the numeric **App ID** from the App settings. The installation ID can be read from the installation page URL or fetched from GET /repos/TPECKA180/awesome-indie-projects/installation.

Verified on 2026-12-05: App ID and Installation ID are configured locally; the installation is restricted to this repository; a live installation-token request succeeded with `issues: write`, `contents: write`, and `metadata: read`. The packaged Windows app also completed a live token check without exposing the token. The local client checks token scope and permissions and refreshes tokens before expiry. Public project metadata is fetched separately without assuming this installation can read other repositories. A live issue-queue read returned zero open submissions. The app now includes explicit-confirmation moderation, idempotent comments/labels/closures, and a recoverable one-commit catalog/site publication path. No live moderation write has been performed; the issue-to-publication workflow still needs a controlled real Issue before 1.0.0 certification.

The GitHub App installation is not a collaborator or a human project member, so it will not appear in the repository's ordinary **People/Collaborators** or **Contributors** lists just because it is installed. Check the App under the account's **Settings → Applications → Installed GitHub Apps** or the repository's integrations settings. GitHub attributes actions to an App bot identity only when the App performs supported actions. Do not add a separate user or widen repository access to try to make the installation look like a person.

## Import the private key

The App ID and Installation ID are already saved in **AIP Control Center → Settings → GitHub Connection**. The private key was imported into Windows Credential Manager and read back successfully; its file was moved to the Recycle Bin after import. The app does not copy the key into the repository, configuration JSON, logs, or backups.

Do not send the key to the maintainer or paste it into a terminal command. The import action validates the PEM key and refuses to store it unless the Windows Credential Manager backend is available.

## Verify before enabling writes

1. Start with Dry Run.
2. Confirm the App installation has exactly the three listed repository permissions and access to only the target repository.
3. Confirm the connection panel reports a valid installation token and its expiry without displaying the token.
4. Run the controlled integration scenario in docs/TEST_REPORT.md only after a dedicated test issue and cleanup plan are prepared.

Do not treat the release as certified until the controlled issue-to-publication integration test in `docs/TEST_REPORT.md` passes and its temporary public catalog entry is removed.

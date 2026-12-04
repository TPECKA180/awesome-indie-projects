# GitHub App setup

The local client is ready to use an installation token once an App has been registered. An owner action is still required: GitHub requires a human to create the App and its private key in the account settings. Do not send the private key in chat or commit it to Git.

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

The application requests an installation token restricted to awesome-indie-projects, checks the returned permissions, and disables writes if authorization fails. GitHub App installation tokens expire after one hour; the client refreshes them before expiry. Public project metadata is fetched separately without assuming this installation can read other repositories.

## Import the private key

Open **AIP Control Center → Settings → GitHub Connection**, enter the App ID and Installation ID, and select the downloaded PEM private key. The app reads the file into Windows Credential Manager through the Windows keyring backend; it does not copy the key into the repository, configuration JSON, logs, or backups. After import is verified, remove the downloaded file from the Downloads folder.

Do not send the key to the maintainer or paste it into a terminal command. The import action validates the PEM key and refuses to store it unless the Windows Credential Manager backend is available.

## Verify before enabling writes

1. Start with Dry Run.
2. Confirm the App installation has exactly the three listed repository permissions and access to only the target repository.
3. Confirm the connection panel reports a valid installation token and its expiry without displaying the token.
4. Run the controlled integration scenario in docs/TEST_REPORT.md only after a dedicated test issue and cleanup plan are prepared.

No live moderation should be enabled until that integration test passes.

# Verification

The local application verifies repository existence, public visibility, creation date, non-empty status, stable repository identity, topics, owner ID and owner type using GitHub metadata. The submitting author's permanent numeric GitHub user ID must match the owner ID for personal repositories. Account and repository renames are resolved through GitHub metadata and compared by stable IDs.

Contributor access, commits, and self-reported usernames are not ownership proof. An organization repository requires separate, verifiable representative authority. Because the AIP App is installed only on the AIP repository and cannot read collaborator permissions on external repositories, organization submissions are currently held pending; they cannot be auto-published. Public evidence URLs supplied in the form are recorded for that pending request but are not treated as verified by themselves.

The moderation runner includes a pre-publication check that re-fetches the current Issue and repository metadata immediately before advancing the GitHub branch reference. It confirms the Issue body, submitter ID, repository ID, and owner ID are unchanged. Any transfer or identity change fails closed. Temporary API failures produce a retry decision, not approval. Accepted projects and generated static pages are prepared in an isolated temporary directory and published in a single non-force commit.

The GitHub App is registered and installed only on this repository. A live token and empty-queue read were verified on 2026-12-05. The Windows EXE's token check also succeeded. No end-to-end issue-to-publication verification is claimed: no real submission Issue was available, so no live moderation write has been exercised.

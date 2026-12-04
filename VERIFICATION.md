# Verification

The local application verifies repository existence, public visibility, creation date, non-empty status, stable repository identity, topics, owner ID and owner type using GitHub metadata. The submitting author's permanent numeric GitHub user ID must match the owner ID for personal repositories. Account and repository renames are resolved through GitHub metadata and compared by stable IDs.

Contributor access, commits, and self-reported usernames are not ownership proof. An organization repository requires separate, verifiable representative authority. Because the AIP App is installed only on the AIP repository and cannot read collaborator permissions on external repositories, organization submissions are currently held pending; they cannot be auto-published. Public evidence URLs supplied in the form are recorded for that pending request but are not treated as verified by themselves.

Immediately before a future publish operation, the application must re-fetch repository metadata and confirm that both repository ID and owner ID are unchanged. Any transfer or identity change fails closed. Temporary API failures produce retry status E015, not rejection or approval.

No end-to-end verification is claimed until a GitHub App is registered, installed only on this repository, and tested with a controlled issue.

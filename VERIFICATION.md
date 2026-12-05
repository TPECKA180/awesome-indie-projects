# Verification

The local application verifies repository existence, public visibility, creation date, non-empty status, stable repository identity, topics, owner ID and owner type using GitHub metadata. The submitting author's permanent numeric GitHub user ID must match the owner ID for personal repositories. Account and repository renames are resolved through GitHub metadata and compared by stable IDs.

Contributor access, commits, and self-reported usernames are not ownership proof. An organization repository requires separate, verifiable representative authority. Because the AIP App is installed only on the AIP repository and cannot read collaborator permissions on external repositories, organization submissions are currently held pending; they cannot be auto-published. Public evidence URLs supplied in the form are recorded for that pending request but are not treated as verified by themselves.

The processor includes a pre-publication check that re-fetches repository metadata and confirms that repository ID and owner ID are unchanged. Any transfer or identity change fails closed. This guard is not yet connected to a publication workflow. Temporary API failures produce retry status E015, not rejection or approval.

The GitHub App is registered and installed only on this repository. A live token and empty-queue read were verified on 2026-12-05. No end-to-end issue-to-publication verification is claimed: no real submission Issue was available, and live write operations are not implemented.

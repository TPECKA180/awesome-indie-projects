# Security model

The current core engine has no credentials or network access. The future GitHub App client must use narrowly scoped installation access and Windows protected credential storage. Logs must redact tokens and private key material. Write operations must stop when authorization or permission checks fail.

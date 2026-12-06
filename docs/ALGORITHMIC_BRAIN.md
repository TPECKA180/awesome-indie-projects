# AIP Algorithmic Brain

Rule set 1.1.7 parses the rendered GitHub Issue Form and checks names, description constraints, allowed category, one to five verified GitHub repository topics, agreement, canonical repository URL, public/non-empty status, duplicate IDs, and immutable owner identity. Repository age and submission frequency do not reject applications.

## Ownership

For personal repositories, the author ID on the GitHub issue must match the repository owner's immutable numeric GitHub ID. The current profile is looked up from GitHub and matched back to that stable user ID; a login string is never accepted as ownership proof. Commits and contributor status are ignored.

Organization repositories return pending with E016. The current App is deliberately limited to the AIP repository and cannot inspect collaborators in an unrelated repository. A supplied public evidence URL is recorded but not treated as verified. No organization project is auto-published until a separate authority check can be proved.

The processor records repository owner IDs and rechecks them through verify_ownership_before_publish immediately before a future publish. Missing API data yields retry/E015. Owner changes yield E017; personal owner mismatch yields E018/E019; changing repository identity while editing an existing issue yields E020.

## Author registry

Authors are keyed by GitHub user ID. SQLite tracks current username, observed prior usernames, profile URL, first/last issue creation times, total submissions, accepted/rejected counts, violations, and published project IDs. Historical `next_eligible_at` values are retained only for database migration compatibility; they are cleared and never block new submissions. E015–E020 messages are declared in engine/aip/codes.py.

Stars, followers, and AIP stars are not fields in the evaluator and cannot affect a decision.

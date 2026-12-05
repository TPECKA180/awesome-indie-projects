# Changelog

## Unreleased
- Added a confirmed GitHub moderation workflow with recoverable comment, label, close, and catalog publication actions.
- Added ownership and Issue snapshot checks immediately before the catalog branch ref advances, plus an operator emergency stop between actions.
- Added isolated generation of the full public site for one fast-forward catalog commit.
- Added a portable PyInstaller specification that includes taxonomy and the publication site generator.
- Expanded the regression suite to 70 passing tests and documented the remaining live integration release blocker.
- Created initial repository scaffold and documented the intended local, deterministic moderation architecture.
- Added the first pure-Python domain rules and taxonomy.
- Added SQLite issue history and audit persistence.
- Added the initial static site generator, catalog, RSS, sitemap, robots, and machine-readable index.

# Awesome Indie Projects

## Autonomous moderation on GitHub

GitHub Actions runs the deterministic AIP moderator without a running desktop computer. The daily and issue-event workflows share a UTC limit of ten decisions, publish validated batches through GitHub Pages, and reply after the public site is verified.

- [Cloud moderation instructions in Russian](docs/CLOUD_MODERATION_RU.md)
- [Daily workflow](https://github.com/TPECKA180/awesome-indie-projects/actions/workflows/aip-daily.yml)
- [Cloud health status](automation/status.json)

Awesome Indie Projects was created by TPECKA180.

![Awesome Indie Projects — Small projects. Big ideas.](assets/aip-mark.svg)

**Small projects. Big ideas. Equal opportunities.**

AIP is a free, international directory for independent software projects hosted on GitHub. It is designed to give new and experienced developers the same chance to be discovered.

**The Windows Control Center is a local application. It is not published as a download.**

**Application candidate: 1.1.7 (local only; no Windows binary uploaded).** The working catalog snapshot includes Living Planet AI Simulation. The Control Center source and executable remain local. The public website includes the current browser-side search and Project Universe pages; full AIP 1.5.0 acceptance is still in progress, and no Windows binary is published.

| Resource | Link |
|---|---|
| Public catalog | [awesome-indie-projects site](https://tpecka180.github.io/awesome-indie-projects/) |
| Submission form | [Submit a project](https://github.com/TPECKA180/awesome-indie-projects/issues/new?template=submit-project.yml) |
| Moderation rules | [MODERATION.md](MODERATION.md) |
| Machine-readable catalog files | [`data/catalog/`](data/catalog/) |
| Direct catalog format and migration | [docs/DIRECT_CATALOG.md](docs/DIRECT_CATALOG.md) |
| Catalog status | [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) |
| Project Universe | [Open the 3D catalog](https://tpecka180.github.io/awesome-indie-projects/universe.html) · [implementation and measurements](docs/PROJECT_UNIVERSE.md) |
| Search engine | [implementation and remaining release gates](docs/AIP_SEARCH_ENGINE_1.5.0.md) |
| Developer | [TPECKA180 official website](https://tpecka180.github.io/TPECKA180/) |

## What belongs in the catalog?

Independent software across categories including developer tools, artificial intelligence, games, productivity, education, science, design, multimedia, communication, security, web, mobile, desktop, libraries, operating systems, data, hardware, business, and lifestyle.

There is **no minimum star count**. Popularity and maintainer identity do not affect decisions. Adding a project is free. A reciprocal link, star, or subscription is never required. Any project badge is optional.

## AIP Algorithmic Brain

The moderation engine is a local, deterministic Python component. The same rule version, catalog state, submission, and verified repository facts produce the same decision. It does not use AI, machine learning, paid APIs, GitHub Actions, or an external moderation server. Temporary API failures are retried instead of being treated as approvals.

The initial rule set validates the Issue Form, repository visibility and contents, stable repository and owner IDs, category and topic values, and duplicate submissions. A personal repository must be submitted by the account whose immutable GitHub user ID owns it. Organization repositories remain pending until representative authority can be verified. No decision uses project stars, author followers, or stars given to AIP.

The local Author Registry tracks stable user IDs, renamed usernames, submission counts, and private violation history. The public Developers directory shows only profile details and published projects. Current behavior and unfinished requirements are tracked in [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).

## Optional project badge

Developers may choose to display an AIP badge after a listing is live. It is never required; see [docs/BADGE.md](docs/BADGE.md).

## Live catalog statistics

<!-- AIP:STATS:START -->
- Projects in the canonical catalog: **1064**.
- Categories represented: **19**.
- Catalog snapshot timestamp: `2026-12-30T14:19:15Z`.
- Machine-readable data: [`data/catalog/projects.json`](data/catalog/projects.json), [direct manifest](data/catalog/direct/manifest.json), [search and facet indexes](data/catalog/direct/indexes/).
<!-- AIP:STATS:END -->

Browser-side search is live on the [public catalog](https://tpecka180.github.io/awesome-indie-projects/). See [search implementation and remaining application release gates](docs/AIP_SEARCH_ENGINE_1.5.0.md); the full Windows Control Center 1.5.0 is not released.

Machine-readable catalog files: [canonical catalog](data/catalog/projects.json), [catalog index](data/catalog/index.json), [direct-search manifest](data/catalog/direct/manifest.json), [bounded project blocks](data/catalog/direct/blocks/), and [search/facet index segments](data/catalog/direct/indexes/). The [public JSON endpoint](https://tpecka180.github.io/awesome-indie-projects/projects.json) remains available.

## Compact project directory

<!-- AIP:PROJECTS:START -->
- [part-001.md](README-PROJECTS/part-001.md)
- [part-002.md](README-PROJECTS/part-002.md)
- [part-003.md](README-PROJECTS/part-003.md)
- [part-004.md](README-PROJECTS/part-004.md)
- [part-005.md](README-PROJECTS/part-005.md)
- [part-006.md](README-PROJECTS/part-006.md)
- [part-007.md](README-PROJECTS/part-007.md)
- [part-008.md](README-PROJECTS/part-008.md)
- [part-009.md](README-PROJECTS/part-009.md)
- [part-010.md](README-PROJECTS/part-010.md)
- [part-011.md](README-PROJECTS/part-011.md)
<!-- AIP:PROJECTS:END -->

Machine-readable source registry and audit evidence: [`data/sources/trusted_sources.json`](data/sources/trusted_sources.json) and [`docs/source-audits/conditional_sources.json`](docs/source-audits/conditional_sources.json). These are local development artifacts. The owner enabled link discovery from the 28 technically audited README sources; the separate audit report records the limits of that evidence.

## Categories and topics

Categories are maintained in [data/taxonomy/categories.json](data/taxonomy/categories.json). Topics use an open vocabulary: up to five valid topics already assigned to the submitted GitHub repository are accepted, and the website suggests all indexed topics found across the live catalog. There is no 31-topic whitelist or fixed 10,000-topic ceiling. The catalog is not limited to one programming language, operating system, or software field.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The form accepts Issues. One controlled live moderation and publication test passed; operators confirm before starting live moderation. See [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) for operating limits.

## Project relationship and licenses

AIP is an independent project. It is not affiliated with or endorsed by the Awesome Lists community or its maintainers.

Application source code is MIT licensed in [LICENSE](LICENSE). Original catalog metadata may be dedicated under CC0 in [LICENSE-DATA](LICENSE-DATA), but that dedication does not cover third-party code, artwork, or descriptions. Each listed project retains its own rights and license.

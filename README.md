# Awesome Indie Projects

Awesome Indie Projects was created by TPECKA180.

![Awesome Indie Projects — Small projects. Big ideas.](assets/aip-mark.svg)

**Small projects. Big ideas. Equal opportunities.**

AIP is a free, international directory for independent software projects hosted on GitHub. It is designed to give new and experienced developers the same chance to be discovered.

**Catalog release: 1.0.0.** The public site, submission form, deterministic moderation pipeline, and machine-readable catalog are available. The catalog currently contains 189 project records from automated discovery batches using [akullpp/awesome-java](https://github.com/akullpp/awesome-java) and [apsdehal/awesome-ctf](https://github.com/apsdehal/awesome-ctf). Entries are marked **Discovered** and use independently retrieved project facts; they are not owner-submitted or owner-verified listings. Both batches were published to GitHub and deployed to the site. A controlled live acceptance test also verified ownership recheck, publication, site deployment, bot response, labeling, and issue closure; its temporary listing was then removed with a normal revert. The separate 1.1.0 Control Center remains a local development candidate and has not been released. No Windows application binary is included.

| Resource | Link |
|---|---|
| Public catalog | [awesome-indie-projects site](https://tpecka180.github.io/awesome-indie-projects/) |
| Submission form | [Submit a project](https://github.com/TPECKA180/awesome-indie-projects/issues/new?template=submit-project.yml) |
| Moderation rules | [MODERATION.md](MODERATION.md) |
| Developer | [TPECKA180 official website](https://tpecka180.github.io/TPECKA180/) |

## What belongs in the catalog?

Independent software across categories including developer tools, artificial intelligence, games, productivity, education, science, design, multimedia, communication, security, web, mobile, desktop, libraries, operating systems, data, hardware, business, and lifestyle.

There is **no minimum star count**. Popularity and maintainer identity do not affect decisions. Adding a project is free. A reciprocal link, star, or subscription is never required. Any project badge is optional.

## AIP Algorithmic Brain

The moderation engine is a local, deterministic Python component. The same rule version, catalog state, submission, and verified repository facts produce the same decision. It does not use AI, machine learning, paid APIs, GitHub Actions, or an external moderation server. Temporary API failures are retried instead of being treated as approvals.

The initial rule set validates the Issue Form, repository visibility and contents, strict age greater than 14 days, the rolling 168-hour user limit, stable repository and owner IDs, category and topic values, and duplicate submissions. A personal repository must be submitted by the account whose immutable GitHub user ID owns it. Organization repositories remain pending until representative authority can be verified. No decision uses project stars, author followers, or stars given to AIP.

The local Author Registry tracks stable user IDs, renamed usernames, submission counts, next eligible times, and private violation history. The public Developers directory shows only profile details and published projects. Current behavior and unfinished requirements are tracked in [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).

## Optional project badge

Developers may choose to display an AIP badge after a listing is live. It is never required; see [docs/BADGE.md](docs/BADGE.md).

## Live catalog statistics

<!-- AIP:STATS:START -->
- Projects in the canonical catalog: **287**.
- Categories represented: **15**.
- Catalog snapshot timestamp: `2026-12-05T18:33:27Z`.
- Machine-readable data: [`data/catalog/projects.json`](data/catalog/projects.json), [direct manifest](data/catalog/direct/manifest.json), [search and facet indexes](data/catalog/direct/indexes/).
<!-- AIP:STATS:END -->

## Compact project directory

<!-- AIP:PROJECTS:START -->
- [part-001.md](README-PROJECTS/part-001.md)
- [part-002.md](README-PROJECTS/part-002.md)
- [part-003.md](README-PROJECTS/part-003.md)
<!-- AIP:PROJECTS:END -->

## Categories and topics

The versioned taxonomy is maintained in [data/taxonomy](data/taxonomy/). Each submission selects one category and one to five approved topics. The catalog is not limited to one programming language, operating system, or software field.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The form accepts Issues. One controlled live moderation and publication test passed; operators confirm before starting live moderation. See [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) for operating limits.

## Project relationship and licenses

AIP is an independent project. It is not affiliated with or endorsed by the Awesome Lists community or its maintainers.

Application source code is MIT licensed in [LICENSE](LICENSE). Original catalog metadata may be dedicated under CC0 in [LICENSE-DATA](LICENSE-DATA), but that dedication does not cover third-party code, artwork, or descriptions. Each listed project retains its own rights and license.

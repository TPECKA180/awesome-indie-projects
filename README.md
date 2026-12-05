# Awesome Indie Projects

Awesome Indie Projects was created by TPECKA180.

![Awesome Indie Projects — Small projects. Big ideas.](assets/aip-mark.svg)

**Small projects. Big ideas. Equal opportunities.**

AIP is a free, international directory for independent software projects hosted on GitHub. It is designed to give new and experienced developers the same chance to be discovered.

**Current status: pre-release.** The GitHub App is installed only on this repository and its connection has been verified. AIP Control Center can poll Issues and evaluate submissions locally in Dry Run. It does not yet post moderation replies, close Issues, or publish catalog changes to GitHub. Its 60-second polling runs only while the desktop app is open; it is not a Windows service.

| Resource | Link |
|---|---|
| Public catalog | [awesome-indie-projects site](https://tpecka180.github.io/awesome-indie-projects/) |
| Submission form | [Submit a project](https://github.com/TPECKA180/awesome-indie-projects/issues/new?template=submit-project.yml) |
| Moderation rules | [MODERATION.md](MODERATION.md) |
| Application source | [AIP Control Center and engine](application/) |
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

The current public data file lists **0 projects**. The count shown on the site and in the machine-readable JSON is generated from the catalog itself; no popularity estimates are displayed.

## Categories and topics

The versioned taxonomy is maintained in [data/taxonomy](data/taxonomy/). Each submission selects one category and one to five approved topics. The catalog is not limited to one programming language, operating system, or software field.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The form accepts Issues, but until the controlled end-to-end test and publication workflow are complete, AIP only reads and evaluates submissions locally; it does not send moderation replies or publish catalog entries.

## Project relationship and licenses

AIP is an independent project. It is not affiliated with or endorsed by the Awesome Lists community or its maintainers.

Application source code is MIT licensed in [LICENSE](LICENSE). Original catalog metadata may be dedicated under CC0 in [LICENSE-DATA](LICENSE-DATA), but that dedication does not cover third-party code, artwork, or descriptions. Each listed project retains its own rights and license.

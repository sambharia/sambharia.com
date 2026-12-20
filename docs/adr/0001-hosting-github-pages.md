# ADR 0001: Host the site on GitHub Pages

- **Status:** Accepted
- **Date:** 2026-12-19
- **Updated:** 2026-12-20 for hybrid publication

## Context

`sambharia.com` is already served by GitHub Pages: the domain's DNS points at
GitHub Pages, `.github/workflows/jekyll.yml` builds and deploys on every push
to `main`, and the site is a small static Jekyll blog.

The new `/life` dashboard could have moved to Cloudflare for serverless
functions, cron triggers, and webhook receivers. We considered that because
the repository is public and the dashboard needs data from private sources.

## Decision

Stay on **GitHub Pages** with the existing Jekyll build workflow. There are no
server-side endpoints for the dashboard.

- Publication is **hybrid** (ADR 0002): a local Mac sync auto-publishes only
  its allowlisted generated snapshots and Reading cover to `main`; all code,
  design, documentation, and manual content changes still use pull requests.
- The iPhone Health ping uses **iOS Shortcut → GitHub `repository_dispatch`**.
  The existing workflow validates the three metrics and writes only
  `_data/life/fitness.json` before building (ADR 0004).
- No credentials live in the repository. Local tokens/config live in
  `~/.config/life-sync/` on the Mac with restricted permissions; the
  Shortcut's fine-grained PAT lives only in the Shortcut. Weather's private
  city-centre values never enter Jekyll data, logs, or commits.
- The final `/life` contract has 14 tiles (ADR 0003). Data is a snapshot, not
  real-time: hourly/local and daily source delays, plus YouTube's public
  cache lag, are acceptable for this personal page.

## Consequences

- No hosting migration, nameserver change, or monthly bill.
- No secrets are exposed by the public repo. Actions uses its workflow-scoped
  `GITHUB_TOKEN`; no separate Health Actions secret is needed because the
  phone holds the dispatch PAT.
- True real-time now-playing and sub-hour music updates are out of scope.
  Listening remains the public **Songs on repeat** shelf, not play history
  (ADR 0006).

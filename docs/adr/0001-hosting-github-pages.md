# ADR 0001: Host the site on GitHub Pages

- **Status:** Accepted
- **Date:** 2026-12-19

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

- Personal data is pulled by a **local Mac sync job** (see ADR 0002) and
  written into static `_data/life/*` files.
- The iPhone health ping writes via an **iOS Shortcut → GitHub
  `repository_dispatch`**, handled by the existing workflow (ADR 0004).
- No credentials live in the repository. Local tokens live in
  `~/.config/life-sync/` on the Mac with mode `600`; the Shortcut's
  fine-grained PAT lives only in the Shortcut.
- The data is a snapshot, not real-time. Delays of up to an hour (or one
  daily ping for steps) are acceptable for this personal page.

## Consequences

- No hosting migration, nameserver change, or monthly bill.
- No secrets are exposed by the public repo; Actions secrets are not needed
  for v1.
- True real-time now-playing and sub-hour music updates are out of scope. If
  we ever need them, a small Cloudflare Worker endpoint can be added later
  without changing the page structure.

# ADR 0004: Health ingestion through GitHub repository_dispatch

- **Status:** Accepted
- **Date:** 2026-12-19

## Context

Apple Health lives only on the iPhone, so GitHub Actions cannot fetch it.
The daily Steps card needs a free way to push today's step total from the
phone to the static Jekyll site without introducing a server.

## Decision

Use an **iOS Shortcut** with the GitHub **`repository_dispatch`** API:

1. The Shortcut reads today's step samples from Apple Health, sums them, and
   POSTs `{"event_type": "life-health", "client_payload": {"steps": N,
   "date": "YYYY-MM-DD"}}` to `POST /repos/sambharia/sambharia.com/dispatches`
   using a fine-grained PAT limited to this repository (Contents: read/write).
2. The existing `.github/workflows/jekyll.yml` workflow also triggers on
   `repository_dispatch` with types `[life-health]`.
3. A small script (`scripts/life-sync/update_health.py`) validates the payload,
   rounds steps to the nearest 100, merges them into the date history in
   `_data/life/steps.json`, recomputes the 7-day view and streak, and writes
   the file.
4. The build job commits `_data/life/steps.json` with `GITHUB_TOKEN`
   (`contents: write`) and continues to build and deploy. Pushes made with
   `GITHUB_TOKEN` do not trigger another workflow run, so there is no loop;
   the next normal push builds the persisted data.
5. If validation fails or no valid steps are present, the workflow exits
   without modifying data.

The PAT never enters the repository or chat; it is pasted directly into the
Shortcut's request header on the iPhone.

## Consequences

- Steps update once per day when the Shortcut runs (e.g. 23:50 local time),
  with an optional manual run.
- A history of the last 60 days is kept in the public data file; only the
  rounded step total and date are published, not raw Health samples.
- If the Shortcut fails or the token expires, the last valid snapshot stays
  on the site until the next successful ping.

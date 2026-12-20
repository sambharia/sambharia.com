# ADR 0002: Local-first sync on the personal Mac

- **Status:** Accepted
- **Date:** 2026-12-19

## Context

The dashboard combines data from personal sources:

- Apple Books reading progress (local macOS SQLite database).
- YouTube Music listening (superseded by ADR 0006: the public **Songs on
  repeat** profile shelf is now used without cookies; private-history
  `ytmusicapi` support remains an optional fallback).
- Hevy workouts (free tier; no official API without Hevy Pro).

Running cookie-based or reverse-engineered requests from GitHub Actions would
mean sending credentials to shared cloud IPs, risking session revocation and
account flags. Any remaining authenticated source runs locally, low-volume,
read-only, and from the home IP. YouTube Music no longer needs credentials
after the public-profile change in ADR 0006.

## Decision

Run a lightweight **local sync** (`scripts/life-sync/sync.py`) on the personal
Mac, scheduled hourly by a `launchd` agent (`StartInterval: 3600`,
`RunAtLoad`, low CPU priority).

- **Credentials** stay outside the repo in `~/.config/life-sync/`
  (`chmod 600`): `hevy_token.txt` for Hevy and optional analytics credentials.
  Nothing secret is committed; only aggregated card data is.
- **Reading** is read from the Apple Books SQLite DB read-only every run.
- **Listening** reads the public profile's Songs on repeat once per run (one
  read-only request/hour; see ADR 0006). Existing data is kept on failure.
- **Hevy** is fetched at most once per day (`--force` to override) via the
  web API using a copied bearer token. On 401/403 the sync stops immediately,
  keeps the last good snapshot, and logs that re-authentication is needed.
  A CSV importer is kept as a fallback.
- **Weather** reads current Open-Meteo conditions for a privately configured
  city centre at most once per hour (`--force-weather` to override). It needs
  no key or device position. Missing configuration and failures keep the last
  good snapshot; logs never include configured labels, coordinates, or URLs.
- **Push** happens only for changed data files. Pushing is opt-in via
  `--push` or `"auto_push": true` in the local config so the work-in-progress
  branch is never pushed accidentally.
- Reinstalling on a new Mac means cloning the repo and running
  `scripts/life-sync/install.sh` plus the optional source-specific auth helpers.

## Consequences

- Secrets never touch GitHub; the repo contains only public aggregate values.
- The Mac must be awake for hourly updates; after sleep, `launchd` coalesces
  and runs the missed job on wake. Listening reflects the latest public repeat
  shelf on the next successful poll.
- Browser sessions/tokens can expire; the sync fails soft and the operator
  re-copies a token (documented in `docs/LIFE_SETUP.md`).
- The Work Mac is not used for this sync.

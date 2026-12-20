# ADR 0002: Hybrid local-first sync and narrowly owned auto-publication

- **Status:** Accepted
- **Date:** 2026-12-19
- **Updated:** 2026-12-20 for the final hybrid auto-publish contract

## Context

The dashboard combines local and personal sources (Apple Books and Hevy),
public sources (YouTube Music, GitHub, and Open-Meteo), and authenticated
analytics (X and GA4). Running cookie-based or reverse-engineered requests
from GitHub Actions would send credentials to shared cloud IPs, risking
session revocation and account flags. Those sources therefore run locally,
at low volume, read-only, and from the personal Mac's home IP.

The original revision made pushing optional and described commits as generic
changed `_data/life/*.json` files. That is too broad for the final operating
model: hourly automatic publication is required, but it must never sweep in
manual content, code, docs, unrelated dirty work, Health data, or private
Weather configuration. This revision supersedes both of those earlier
statements with an explicit hybrid model and path allowlist.

## Decision

Run `scripts/life-sync/sync.py` hourly on the personal Mac through `launchd`
(`StartInterval: 3600`, `RunAtLoad`, low CPU priority, no wake). Enable
`"auto_push": true` in private config for normal operation; `--no-push`
remains available for inspection and `--push` for an explicit manual publish.

### Source lanes

- **Reading** reads Apple Books SQLite read-only and extracts only the
  declared cover from the current local EPUB. It publishes progress metadata
  and that image, never book text or a local path.
- **Listening** polls the public YouTube Music **Songs on repeat** shelf once
  per run without cookies. ADR 0006 supersedes private-history semantics;
  failure keeps the last good snapshot.
- **Lifting** uses the Hevy web API at most once per day with a locally saved
  token (`--force-hevy` overrides). A 401/403 stops the fetch and retains the
  last snapshot; CSV import is a fallback.
- **X and Site** use the private local analytics setup in ADR 0005 at most
  once per local day unless explicitly forced.
- **Shipping** caches only the public contribution graph once per day; public
  events also have a browser/static fallback.
- **Weather** requests current Open-Meteo conditions for a privately
  configured published city centre at most once per hour
  (`--force-weather` overrides). It needs no key or device position. Missing
  configuration and failures keep the last good snapshot; logs never include
  configured labels, coordinates, or request URLs containing them.
- **Fitness** is deliberately not part of local sync. The iPhone Shortcut's
  GitHub `repository_dispatch` runs Actions, which commits only
  `_data/life/fitness.json` (ADR 0004).
- **Location, What I use, Photos, Socials, Blog, and Theme toggle** have no
  automated publishing lane. Location, hardware, socials, and photos are
  manual PR content; Blog derives from notes at build time; theme choice
  stays in the visitor's browser.

### Automated commit ownership

`SYNC_OWNED_DATA_FILES` is the exhaustive data allowlist:

- `_data/life/reading.json`
- `_data/life/music.json`
- `_data/life/lifting.json`
- `_data/life/site.json`
- `_data/life/x.json`
- `_data/life/contributions.json`
- `_data/life/weather.json`

The only generated asset matched by `SYNC_OWNED_ASSET_PATTERN` is
`assets/images/life/book-cover` with a supported image extension. The
implementation validates every reported output before staging, rejects
absolute/traversing/symlinked or otherwise unowned paths, stages only that
batch, and verifies the resulting commit contains no unowned file before
pushing. Unchanged snapshots do not produce timestamp-only commits.

`_data/life/fitness.json` belongs exclusively to the Health Actions lane.
Manual shipping fallback data, Location, What I use, Socials, Photos, source
code, design, configuration, and documentation are outside both automated
allowlists. **Pull requests** are required for those changes.

Run the LaunchAgent only from a **dedicated clean checkout of `main`** that
tracks the publishing remote and has working normal Git credentials. Never
point it at a feature worktree or a dirty development checkout. `--no-push`
writes the same generated files locally but does not commit or push.

Local sync credentials stay outside the repo in `~/.config/life-sync/`
(directory mode `700`, files mode `600`), including optional analytics
tokens/session data and the numeric GA4 property id. The Health dispatch PAT
stays only in the iPhone Shortcut, not that directory. Nothing secret is
committed or printed.

## Consequences

- Publication is hybrid: hourly Mac-owned data pushes plus event-driven
  Fitness pushes from GitHub Actions. Both then use the existing Jekyll
  Pages build; `GITHUB_TOKEN` pushes do not retrigger a workflow loop.
- The Mac must be awake for local updates. `launchd` coalesces missed runs
  and catches up after sleep; it never wakes the Mac.
- Browser sessions/tokens can expire. Sync fails soft and the operator
  re-copies credentials using `docs/LIFE_SETUP.md`.
- A failed Git push can leave an owned data commit in the dedicated local
  checkout; resolve it there rather than broadening the allowlist or
  committing unrelated work.
- Reinstalling on a new Mac means preparing a clean checkout, running
  `scripts/life-sync/install.sh`, restoring private config securely, and
  uninstalling the old agent before enabling the new one.
- The Work Mac is not used for this sync.

# ADR 0004: Health ingestion through GitHub repository_dispatch

- **Status:** Accepted
- **Date:** 2026-12-19
- **Updated:** 2026-12-20 for three-metric Fitness ingestion

## Context

Apple Health lives only on the iPhone, so GitHub Actions cannot fetch it.
The Fitness tile needs a free way to publish today's activity from the phone
to the static Jekyll site without introducing a server. The available iPhone
metrics are Steps, Active Energy, and Walking/Running Distance; Apple Watch
Move, Exercise, and Stand rings are not available.

Only coarse daily aggregates belong in the public repository. Raw Health
samples, source/device metadata, credentials, and export contents must stay
private.

## Decision

Use an **iOS Shortcut** with the GitHub **`repository_dispatch`** API. Update
it manually on the iPhone because `shortcuts sign` is broken on the operator's
Mac; the repository does not distribute a signed Shortcut:

1. The Shortcut reads today's samples for the three metrics, sums each metric,
   and POSTs to `POST /repos/sambharia/sambharia.com/dispatches` using a
   fine-grained PAT limited to this repository (Contents: read/write). The
   request has `event_type: life-health` and a `client_payload` dictionary
   containing the formatted local date plus numeric `steps`,
   `active_energy_kcal`, and `distance_km` fields populated from the Shortcut's
   three daily sums. No example uses a person's Health values.

   Missing optional metrics are omitted, not replaced with zero. Existing
   steps-only Shortcuts remain valid. A later partial ping preserves other
   metrics already recorded for that date.
2. The existing `.github/workflows/jekyll.yml` workflow triggers on
   `repository_dispatch` with types `[life-health]`.
3. `scripts/life-sync/update_health.py` validates the whole payload before
   writing. Live dates must be valid `YYYY-MM-DD` calendar dates, no more than
   14 days old, and no more than one day in the future relative to the local
   date. An invalid supplied metric rejects the entire payload.
4. Supplied values are rounded to the nearest 100 steps, 10 kcal, and 0.1 km,
   then merged into `_data/life/fitness.json`. Default goals are 10,000 steps,
   500 kcal, and 8 km. The importer/CLI accepts positive goal overrides; a
   later ping preserves configured goals. The script rebuilds today's totals,
   the current Mon–Sun week, and the Steps streak, retains up to the latest 60
   recorded dates across the metrics, and atomically replaces the snapshot.
   The week includes supplied metric values only; unavailable values are not
   fabricated.
5. The build job commits only `_data/life/fitness.json` with `GITHUB_TOKEN`
   (`contents: write`) and continues to build and deploy. Pushes made with
   `GITHUB_TOKEN` do not trigger another workflow run.
6. A local Apple Health export ZIP may backfill all three histories. The
   importer streams the XML without extracting it, accepts only kcal for
   Active Energy and km or miles for Walking/Running Distance, and sums by
   start-date day before rounding. It ignores all other Health records and
   retains only rounded daily aggregates. If any metric has no valid records,
   or the archive/XML is invalid, it fails closed without touching the last
   snapshot. Historical dates are accepted only by this local importer.
7. If validation fails or no valid metric is present, ingestion exits without
   modifying data.

The PAT never enters the repository or chat; it is pasted directly into the
Shortcut's request header on the iPhone. The private export ZIP is never
copied into the repository.

## Consequences

- Fitness updates once per day when the Shortcut runs (e.g. 23:50 local time),
  with an optional manual run.
- The public snapshot contains only rounded daily values and dates for up to
  60 recorded days, not raw samples or source/device metadata.
- Partial pings do not erase existing metric values or invent missing ones.
  The UI labels unavailable metrics rather than treating them as zero.
- The streak describes consecutive days with rounded Steps above zero; it does
  not imply a goal-completion streak for the other rings.
- If the Shortcut fails, a metric is unavailable, or the token expires, the
  last valid values stay on the site until the next successful ping/import.

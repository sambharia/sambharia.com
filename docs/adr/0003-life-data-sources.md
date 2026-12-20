# ADR 0003: Data sources per card

- **Status:** Accepted
- **Date:** 2026-12-19

## Context

We chose the final six cards and each needs a source that is free and low
risk. The user does not want to pay for subscriptions and uses an iPhone
(Apple Health, YouTube Music app) plus a Mac.

## Decision

| Card | Source | Freshness | Risk / notes |
|---|---|---|---|
| **Fitness** | Apple Health Steps, Active Energy, and Walking/Running Distance → daily iOS Shortcut → GitHub `repository_dispatch` | daily | No account risk; PAT stored only in the Shortcut; see ADR 0004 |
| **Listening** | Public YouTube Music profile's Songs on repeat (ADR 0006) | hourly | No cookies; public repeat shelf, not chronological history |
| **Lifting** | Hevy local web API fetch using copied Bearer token, once/day; free CSV import fallback | daily | Unofficial; stop on 401/403; re-copy token when expired |
| **Reading** | Apple Books local SQLite DB (read-only) + local EPUB cover | hourly | Local Mac only; reflects books synced to the Mac; no book text published |
| **Shipping** | Public GitHub events API + daily-cached public contribution graph | live / daily | Public only; no token; events rate-limited per IP |
| **Location** | Manual city-level `_data/life/location.yml` + committed static SVG map | manual | Bengaluru, India only; no live map, device position, or exact location |
| **Photos** | Manual `_data/photos.yml` + local optimized JPEGs from user-approved public posts | manual | One-time local processing strips EXIF/location and other metadata; no live scraping or remote image hotlinks |
| **Weather** | Open-Meteo current conditions from private city-centre config | hourly | No key or GPS; public conditions only; no configured label or coordinates; last good snapshot survives failure |

Rejected alternatives:

- **Last.fm + Web Scrobbler** only captures the YouTube Music web player, not
  the iPhone app, so it cannot capture all listening.
- **Hosted YouTube Music scrobbler** stores the Google cookie on a third-party
  server; we keep the poll local instead.
- **Official Hevy API** requires a paid Pro subscription; CSV import is the
  fallback if token-based fetching ever breaks.
- **Sleep, Recovery, Writing, YouTube Music Takeout-only**: dropped from v1.
  Takeout can still be used manually for historical backfill later.
- **macOS MediaRemote scrobblers** would only catch Mac playback (and Apple
  restricted that API on macOS 15.4+), so they cannot replace account-history
  polling.

## Consequences

- The Listening card can lag by up to an hour and reflects the public repeat
  shelf, not exact play chronology. The Hevy bearer token can still expire.
- Hevy's refresh/access request volume is one small sync per day from the home
  IP, well below normal app usage.
- No paid services are required.
- Weather is a static snapshot rather than a live browser request. The browser
  reuses Location's public city-level label; private Weather configuration is
  never part of the Jekyll data or auto-publish payload.

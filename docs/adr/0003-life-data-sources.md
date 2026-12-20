# ADR 0003: Data sources and contracts for the 14 Life tiles

- **Status:** Accepted
- **Date:** 2026-12-19
- **Updated:** 2026-12-20

## Context

The original decision chose six cards; subsequent analytics, media, and
redesign decisions expanded that set. Earlier revisions of this ADR still
said “final six cards” and listed only eight sources, which contradicts the
shipped dashboard and ADR 0005's interim “six to eight” consequence.

This revision explicitly supersedes those earlier card-count decisions and
records the final 14-tile set. X and Site keep the detailed contracts in ADR
0005; Health ingestion stays in ADR 0004; public Listening and media behavior
stays in ADR 0006; publishing ownership stays in ADR 0002.

## Decision

| Tile | Source and public contract | Freshness | Ownership / privacy |
|---|---|---|---|
| **Fitness** | Three rings for Apple Health Steps, Active Energy, and Walking/Running Distance; daily sums rounded to 100 steps, 10 kcal, and 0.1 km; configurable goals, up to 60 recorded dates, current week, and Steps streak | Daily iPhone Shortcut | GitHub `repository_dispatch` → Actions → only `fitness.json`; no Watch-only rings, raw samples, or device metadata; see ADR 0004 |
| **Listening** | Public YouTube Music **Songs on repeat** tracks, public artist/album links and artwork, optional public iTunes previews | Hourly local poll | Public-only, without cookies or private headers; not chronological history or live now-playing; see ADR 0006 |
| **Lifting** | Hevy weekly normal-set volume, sessions/target, weekly bars, last workout, and best estimated-1RM PR | At most daily | Local web API with private token, CSV fallback; 401/403 keeps last good snapshot |
| **Reading** | Current Apple Books title, progress/page information, books finished this year, and declared EPUB cover | Hourly local read | Read-only local SQLite and EPUB-cover extraction; no book text or local path |
| **Shipping** | Public GitHub events with static fallback plus public 371-day contribution heatmap | Live browser events / daily graph cache | Public-only, no token or private contribution data |
| **X** | 28-day impressions, engagements/rate/post count, daily bars, and one public top post | At most daily | Local `contentPageQuery` replay or CSV; session stays private; see ADR 0005 |
| **Site** | GA4 28-day pageviews/active users versus previous period, complete-day bars, and top path | At most daily | Local service account plus numeric property id; see ADR 0005 |
| **Location** | Fixed Bengaluru, India label, local static city-level SVG, and visited India/Japan/Thailand/UAE list | Manual, PR-only | No device/GPS position, neighbourhood, exact coordinates, or runtime map request |
| **What I use** | Hardware-only MacBook Air M1, AirPods Pro 3, and iPhone 13 from `_data/life/uses.yml` | Manual, PR-only | No software list, telemetry, or sync source |
| **Weather** | Rounded/current Open-Meteo temperature, feels-like, humidity, precipitation, wind, condition, day/night state, and timestamps | Hourly local poll | Private published city-centre config; visible label comes from Location; no configured label/coordinates in snapshot or logs; failures keep last good |
| **Photos** | User-approved public-post images with local optimized JPEGs, useful alt text/captions, one featured image in the tile, and `/photos` gallery | Manual, PR-only | Download/process once, strip EXIF/location metadata; no live scraping, remote hotlinks, or automatic publishing |
| **Socials** | Existing public X, GitHub, LinkedIn, and Email links from `_data/life/socials.yml` | Manual, PR-only | No sync source or tracking |
| **Blog** | Latest existing `site.notes` note by `last_modified_at_timestamp`, with title/date/link and all-writing link | Jekyll build | No CMS, external feed, or separate Blog data source |
| **Theme toggle** | Accessible switch between dark default and light theme, persisted locally under `life-theme`; early bootstrap prevents theme flash | On device | No server-side preference or sync source |

Source-backed unconnected cards use `"sample": true`, zero/null/empty
metrics, and a visible **Not connected** state rather than fixture activity.
Static and manually curated tiles do not need a sample flag. Sync failures
retain the last good snapshot instead of erasing it.

## Rejected or retired alternatives

- **Last.fm + Web Scrobbler** captures only the YouTube Music web player, not
  the iPhone app, so it cannot represent all listening.
- **Hosted YouTube Music scrobbling or private-history cookies** would add
  credential risk and the wrong chronological semantics; Listening is
  public-only per ADR 0006.
- **Official Hevy API** requires a paid Pro subscription; CSV import remains
  the fallback if token-based fetching breaks.
- **Sleep, Recovery, and the former standalone Writing source** are retired.
  The new Blog tile is a build-time view of existing notes, not that source.
- **macOS MediaRemote scrobblers** cover only Mac playback and cannot replace
  the public-profile shelf.
- **Exact/device location, live maps, and live social-photo scraping** are
  excluded by the privacy and curation contracts above.

## Consequences

- The dashboard has 14 distinct contracts, but only the source-backed tiles
  need scheduled ingestion. What I use, Socials, Blog, and Theme toggle add
  no credential or refresh burden.
- Listening can lag because of both the hourly poll and YouTube's public
  cache. It must never be described as exact recent-play chronology.
- Location, Weather, and Photos share a city-level/public-only privacy
  boundary without sharing private configuration or original media.
- Hourly local auto-publication applies only to generated source snapshots
  and the Reading cover allowed by ADR 0002. Fitness has its own Actions
  lane; all manual tile/content changes remain reviewable through PRs.

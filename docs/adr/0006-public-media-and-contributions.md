# ADR 0006: Public music, real artwork, chart labels, and contribution graph

- **Status:** Accepted
- **Date:** 2026-12-19
- **Updated:** 2026-12-20 for public-only Listening

## Context

Siddharth made his YouTube Music profile public and supplied its channel URL.
He also requested real album/book covers, links for each song, a disc with
play/pause, hover values on every chart, and the GitHub contribution graph.
The public profile exposes **Songs on repeat** rather than chronological
private listening history. The earlier option to fall back to the private
history importer is superseded here: it has different semantics and requires
credentials that the final tile contract intentionally avoids.

## Decision

- Use only the public channel's read-only embedded browse response. Parse it
  locally without executing JavaScript; label the card **On repeat** and
  preserve real track, artist, album, artwork, and link metadata. No YouTube
  Music cookies, private browser headers, or API key are needed or approved.
- Private history is **not an approved fallback**, even though dormant legacy
  helper code remains in `sync.py`. The supported setup has no legacy YouTube
  Music headers: removing public-channel configuration then disables updates.
  Do not configure the legacy helper to switch the tile to private
  chronological history. Failed public polls retain the last good public
  snapshot.
- Extract the current book's declared cover from the local EPUB (zip or
  expanded folder), store only the image in `assets/images/life/`, and never
  publish EPUB contents or local paths.
- Show the real album art over a vinyl disc. Clicking toggles a public
  30-second iTunes preview when one is available; no autoplay, hidden media
  embed, or media stream is stored. Full-track and per-song links open YT Music.
- Cache the public GitHub contributions graph (371 daily counts) in
  `_data/life/contributions.json` once per day, with a browser-side public
  fallback. It is rendered as an accessible scrollable heatmap, newest weeks
  first in view. No token is needed.
- Use explicit hover and keyboard-focus labels for every bar and contribution
  day; native `title` labels remain as fallback.

## Consequences

- Reading, Listening, and Shipping now have real local/public data without
  additional account credentials.
- “On repeat” must not be presented as exact recent play history. If the
  public shelf disappears, the sync keeps the last good snapshot.
- The music preview depends on iTunes search availability and may not have a
  match for every track; the full-track link always remains available.
- Contribution data is public profile information only. The graph can scroll
  horizontally on narrow cards instead of shrinking its cells excessively.

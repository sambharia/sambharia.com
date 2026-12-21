# ADR 0007: Flat, compact Life mosaic with ana.sh-style tile motion

- **Status:** Accepted
- **Date:** 2026-12-21

## Context

The first `/life` dashboard shipped as a large glassy bento: a `Life, lately.`
hero and Snapshot pill, twelve-column tiles spanning most of the viewport, a
twinkling/drifting starfield with nebula gradients, backdrop blur, and every
metric, legend and footer rendered inside each card. Siddharth found it visually
heavy compared with ana.sh, whose compact mosaic and small interaction quirks
he prefers, and asked for that design language instead. This ADR supersedes the
visual treatment only; every data-source decision in ADRs 0003–0006 is unchanged.

Ana.sh's own assets are not reusable: PP Mori is a commercial typeface, and its
portrait, logo, writing and product imagery are personal. What is copied is the
layout grammar, flat token palette, density and motion, re-implemented in plain
SCSS and vanilla JS (no React, Motion or ruido dependency on this Jekyll site).

## Decision

- `/life` drops the hero heading and Snapshot pill. Nav and footer stay the
  shared site includes, restyled compact and flat on `/life` only. No intro
  sidebar is invented, because the dashboard has no About/bio tile.
- The tile set is unchanged (14 tiles). Density comes from smaller tiles, not
  from deleting data: the mosaic is a 4-column grid on desktop, 3 on tablet and
  2 on phones, with small gutters and mixed spans. Location is the large map
  tile at the left of the top row, with Photos immediately to its right;
  Listening is also a tall tile. On desktop the placement is
  **explicit, not dense-packed**: every row of the composition is fully
  occupied, so the grid forms true rectangles with no empty holes and no
  zig-zag. A test asserts full coverage of all twelve rows. Smaller breakpoints
  fall back to span-based flow.
- Each tile shows only its signature element(s). Fitness keeps rings plus Steps,
  energy/distance and streak, dropping the weekly metric bars from the card;
  Listening keeps artwork, track and an on-repeat shelf capped to whole rows;
  Shipping keeps the weekly public-event count and heatmap without the
  latest-commit message; Socials becomes a 2×2 grid of app-icon buttons with
  the handle in the accessible name and tooltip instead of visible text rows.
  All snapshots keep their full data.
- The starfield, nebula, backdrop blur and glass gradients are removed. Tiles
  are flat surfaces with a hairline border and inner frame, small uppercase
  muted labels, and the existing purple accent. The system font stack is kept;
  no commercial font is bundled. Light and dark token sets both remain.
- Tile motion follows ana.sh: spring entrance, hover scale 1.02 with a
  mouse-only 3D tilt toward the cursor (±7.5°, perspective 800px, spring reset),
  icon hover scale, and a press-down response on touch. There is deliberately
  no falling snow, no animated background, and no tap/link sound.
- Motion is progressively enhanced in `assets/js/life.js` and disabled under
  `prefers-reduced-motion`; tilt never runs for touch pointers.

## Consequences

- `/life` renders roughly a dozen visible tiles in a desktop viewport instead
  of two or three oversized cards.
- Detailed metrics that no longer fit (for example the Fitness weekly bars)
  are not on the card anymore; the underlying JSON is untouched, so they can be
  reintroduced later or on a detail view without sync changes.
- Listening artwork is now a cached public asset, like the Reading cover:
  `scripts/life-sync/media_sync.py` downloads the current public track art to
  `assets/images/life/listening-art.jpg` on each sync and the tile serves that
  local file first, falling back to the public URL if it is missing. This stops
  the tile showing a blank or alt-text box while the CDN is slow. The cache is
  refreshed by comparing downloaded bytes rather than trusting a local marker,
  so a JPEG replaced by a checkout or merge cannot stay stale. The asset is
  inside the existing sync-owned asset allowlist.
- Motion is hand-rolled rather than a spring library: tilt writes a transform on
  `.tile-inner` on mouse `pointermove` and clears it on leave. Reduced-motion
  users get static tiles.
- The Location SVG had an unescaped `&copy;` entity that Chromium rejects as
  invalid XML, leaving the map blank. It is now a numeric character reference in
  both `assets/images/life/location-map.svg` and `scripts/build_location_map.py`.
- The Location map is no longer a purple outline: it is a dark street-map style
  (blue water, green parks, arterial roads, muted land) generated once from the
  public OpenStreetMap city boundary and Overpass city-level features by
  `scripts/build_location_map.py`, then minified with svgo. Still one committed
  static SVG with no runtime map requests, no street/neighbourhood labels and
  no coordinates, so the Location privacy contract is unchanged.

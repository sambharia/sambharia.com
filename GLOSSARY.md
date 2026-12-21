# Glossary

Terms used across the life dashboard (`/life`) and its sync tooling.

- **Life dashboard** — the public `/life/` page: a flat, compact bento mosaic
  of Siddharth's days, rendered by Jekyll from `_data/life/`, other local
  data, and the site's existing writing collection. There is no page hero or
  "Life, lately" heading, no intro sidebar, and no animated background.
- **Card / tile** — one unit on the dashboard. Current set (14): Fitness,
  Listening, Lifting, Reading, Shipping, X, Site, Location, What I use,
  Weather, Photos, Socials, Blog, and Theme toggle. Sleep, Recovery, and the
  old standalone Writing source are not tiles; Blog uses existing notes. Each
  tile shows only its signature element(s) (for example Fitness rings and
  Steps, Listening artwork and on-repeat, Socials app icons); the underlying
  snapshots keep their full data.
- **Tile mosaic** — the dashboard layout: a 4-column grid on desktop, 3 on
  tablet and 2 on phones, with small gutters and mixed tile spans (Location is
  the large map anchor; Photos sits immediately to its right, and Photos and
  Listening are tall). On desktop the
  placement is explicit and fully covers every row, so the composition forms
  true rectangles with no empty holes; smaller breakpoints flow by span.
- **Tile motion** — the tile interactions: a spring entrance on load, a small
  hover scale plus a mouse-only 3D tilt that follows the cursor and springs
  back on leave, and a press-down response on touch. No tilt on touch, no
  falling snow, no drifting or twinkling background, and no tile sounds.
  Motion is disabled when the user prefers reduced motion.
- **Snapshot** — the most recent successfully synced values for a card. The
  page is static HTML rebuilt when data changes; it is not a live stream. A
  retained last-good snapshot can be older than its source.
- **Sample data** — the explicit unconnected state marked with `"sample":
  true` in a source-backed card's data file. Its metrics are zero, null, or
  empty and the page displays **Not connected**, never plausible-looking
  fixture numbers. A successful source sync flips that card's flag to
  `false`; static/manual tiles do not need this flag.
- **life-sync** — the local macOS sync tool in `scripts/life-sync/`. Runs
  hourly from a `launchd` agent on the personal Mac, updates public-safe
  snapshots and the Reading cover, and auto-publishes only its owned outputs.
- **Hybrid publishing** — the two-lane publication model. The hourly local
  Mac sync auto-publishes only changed sync-owned Reading, Listening,
  Lifting, X, Site, Shipping-contribution, and Weather JSON, plus the
  generated Reading cover. The iPhone Health ping separately publishes only
  `_data/life/fitness.json` through GitHub Actions. Code, design, docs,
  manually curated data/assets, and all other content changes go through pull
  requests. The local agent belongs in a dedicated clean checkout tracking
  `main`, never a feature worktree or dirty working tree.
- **Reading progress** — the percentage read of the most recently opened
  in-progress Apple Books title, read-only from the local SQLite database.
  The snapshot also has page/progress information where available, books
  finished this year, and the declared cover extracted from the local EPUB;
  no book text or local path is published.
- **Listening / on repeat** — the public-only YouTube Music profile **Songs on
  repeat** shelf, polled hourly without cookies, private browser headers, or
  an API key. It is not chronological private history, “last played”, or a
  live now-playing signal, and the public cache can lag. Public track,
  artist/album links, and real artwork are retained; optional click-to-play
  30-second previews come from public iTunes search and never autoplay.
  Private history is not an approved Listening fallback.
- **Health ping** — a daily iPhone Shortcut that reads today's Steps, Active
  Energy, and Walking/Running Distance from Apple Health and POSTs a
  `repository_dispatch` event to GitHub. It sends daily sums, not raw Health
  samples. Partial payloads retain previously recorded metrics for that date
  without fabricating missing ones.
- **Fitness rings** — three iPhone-backed daily goal rings: Steps (nearest
  100), Active Energy (nearest 10 kcal), and Walking/Running Distance
  (nearest 0.1 km). Default goals are 10,000 steps, 500 kcal, and 8 km; goals
  are configurable and preserved by later pings. The Fitness snapshot keeps
  up to 60 rounded recorded dates across the three histories, the latest
  recorded day's available totals, the current Mon–Sun week, and a
  consecutive nonzero Steps streak. Apple Watch-only Move/Exercise/Stand
  metrics are not used. Lifting remains a separate tile.
- **Health backfill** — a one-time local import from a private Apple Health
  export ZIP. It streams only the three supported record types, builds the
  same rounded daily histories, and retains no raw samples or source/device
  metadata. All three metrics must be present or the import fails closed.
- **Lifting metrics** — from Hevy: weekly volume (kg, sum of `weight_kg *
  reps` on valid normal sets), sessions this week against a configurable
  target, weekly bars, last workout, and a PR chosen by best estimated 1RM
  (Epley). Built from the local Hevy web API fetch, with CSV import as
  fallback. The token stays local; authentication failure keeps the last
  good snapshot.
- **Shipping** — public GitHub activity, fetched live in the browser from the
  public events API, with static fallback values in `_data/life/shipping.yml`.
  Includes a daily-cached 371-cell public contribution heatmap in
  `_data/life/contributions.json`, normalized into Sunday-first weeks. Explicit
  null-count boundary placeholders complete partial weeks without inventing
  contributions; no token or private contribution data is used.
- **Location** — fixed city-level tile showing Bengaluru, India with a
  locally committed static dark SVG map: the public city boundary, water,
  parks and arterial roads in a dark blue/green palette, with an overlay city
  chip and pin. Manual data in `_data/life/location.yml`; no live map
  requests, street names, device position, neighbourhood detail, or exact
  coordinates. The visited list retains India, Japan, Thailand, and the UAE.
- **Weather** — current city-level conditions from Open-Meteo, synced hourly
  from the personal Mac. Private local config supplies a published city
  centre for the same city shown by Location. The public snapshot contains
  only rounded/current conditions, a weather code, day/night state, and
  observation/sync timestamps—never the configured label or coordinates.
  Failed or missing syncs retain the last good snapshot; the unconnected
  sample contains no weather values.
- **Photos** — a manually curated selection of user-approved images from
  public posts in `_data/photos.yml`, displayed in the Photos tile and
  `/photos` gallery. Optimized, metadata-stripped local JPEGs live in
  `assets/images/photos/`; one entry is featured. There is no live social
  scraping, remote media hotlinking, EXIF/location metadata, or automatic
  photo publishing. Curated changes are PR-only.
- **What I use** — a static, hardware-only tile maintained in
  `_data/life/uses.yml`: MacBook Air M1, AirPods Pro 3, and iPhone 13. No
  software list or telemetry.
- **Socials** — static public X, GitHub, LinkedIn, and Email links maintained
  in `_data/life/socials.yml`, mirroring the links already used on the site.
  Rendered as a 2×2 grid of app-icon buttons with spring hover; the handle and
  label are exposed through the accessible name and hover tooltip, not as
  visible rows of text.
- **Blog** — a build-time tile derived from the existing `site.notes`
  collection, sorted by `last_modified_at_timestamp`. It links the latest
  note's title and modification date plus all writing; no CMS, external feed,
  or separate Blog data source exists.
- **Theme toggle** — a dedicated tile with an accessible switch for the dark
  default and polished light theme. The choice is stored on that device in
  `localStorage` under `life-theme`; an early bootstrap applies it before
  styles to avoid a theme flash. No preference is sent to a server.
- **Site analytics** — sambharia.com GA4 Data API snapshot
  (`_data/life/site.json`): 28-day pageviews/active users versus the previous
  28 days, daily bars ending yesterday, and top page path. Credentials are a
  local service-account key plus numeric `ga4_property_id` in private config.
- **X analytics** — @sambharia X Premium analytics snapshot
  (`_data/life/x.json`): 28-day impressions/engagements/rate/post count,
  daily bars, and one public top post. Collected by replaying the current
  `contentPageQuery` dashboard request once per day locally (the older
  `ContentPostListQuery` remains supported), or by CSV import.
- **Bike odometer** — phase-2 card/feature (not built): track a bike's
  odometer via a weekly prompt and manual entry, showing distance over time
  without publishing locations or per-trip detail.

# Glossary

Terms used across the life dashboard (`/life`) and its sync tooling.

- **Life dashboard** — the public `/life/` page: a bento-style snapshot of
  Siddharth's days, rendered by Jekyll from `_data/life/`.
- **Card / tile** — one unit on the dashboard. Current set (12): Fitness,
  Listening, Lifting, Reading, Shipping, X, Site, Location, What I use,
  Photos, Socials, and Blog. Sleep, Recovery, and Writing were dropped.
- **Snapshot** — the most recent successfully synced values for a card. The
  page is static HTML rebuilt when data changes; it is not a live stream.
- **Sample data** — the unconnected state marked with `"sample": true` in a
  card's data file. Metrics are zero or empty and the page displays **Not
  connected**, never plausible-looking fixture numbers. Configured sources
  flip their own flag to `false`.
- **life-sync** — the local macOS sync tool in `scripts/life-sync/`. Runs
  hourly from a `launchd` agent on the personal Mac, updates the data files,
  and (when push is enabled) commits and pushes them to GitHub.
- **Reading progress** — the percentage read of the most recently opened
  in-progress book, read-only from Apple Books' local SQLite database.
- **Listening / on repeat** — the public YouTube Music profile's **Songs on
  repeat** shelf, polled hourly without cookies. It is not chronological
  private history. Tracks, artist/album links, and real artwork are public
  metadata; click-to-play previews come from public iTunes search results.
- **Health ping** — a daily iOS Shortcut that reads today's Steps, Active
  Energy, and Walking/Running Distance from Apple Health and POSTs a
  `repository_dispatch` event to GitHub. Partial payloads retain previously
  recorded metrics without fabricating missing ones.
- **Fitness rings** — three iPhone-backed daily goal rings: Steps (nearest
  100), Active Energy (nearest 10 kcal), and Walking/Running Distance (nearest
  0.1 km). Default goals are 10,000 steps, 500 kcal, and 8 km; goals are
  configurable. The Fitness snapshot keeps up to 60 rounded daily totals, the
  current week, and a Steps streak. Watch-only Move/Exercise/Stand metrics are
  not used.
- **Lifting metrics** — from Hevy: weekly volume (kg, sum of `weight_kg * reps`
  on normal sets), sessions this week, last workout, and a PR chosen by best
  estimated 1RM (Epley). Built from the local Hevy web API fetch, with CSV
  import as fallback.
- **Shipping** — public GitHub activity, fetched live in the browser from the
  public events API, with static fallback values in `_data/life/shipping.yml`.
  Includes a daily-cached 371-day public contribution heatmap in
  `_data/life/contributions.json`; no token is used.
- **Location** — fixed city-level tile showing Bengaluru, India with a
  locally committed static SVG map. Manual data in `_data/life/location.yml`;
  no live map requests, device position, or exact location. The visited list
  retains India, Japan, Thailand, and the UAE.
- **Photos** — a manually curated selection of user-approved public-post images
  in `_data/photos.yml`, displayed in the Photos tile and `/photos` gallery.
  Optimized, metadata-stripped JPEGs live in `assets/images/photos/`; no live
  social scraping, remote media hotlinks, or location metadata.
- **Weather** — current city-level conditions from Open-Meteo, synced hourly
  from the personal Mac. The private local config supplies the city centre;
  the public snapshot has only rounded/current conditions and timestamps, never
  the configured label or coordinates. Failed or missing syncs retain the last
  good snapshot; the unconnected sample contains no weather values.
- **Site analytics** — sambharia.com GA4 Data API snapshot (`_data/life/site.json`):
  28-day pageviews/active users vs. the previous 28 days, daily bars ending
  yesterday, and top page path. Credentials: local service-account key plus
  numeric `ga4_property_id` in config.
- **X analytics** — @sambharia X Premium analytics snapshot (`_data/life/x.json`):
  28-day impressions/engagements/rate/post count, daily bars, and one public
  top post. Collected by replaying the `ContentPostListQuery` dashboard request
  once per day locally, or by CSV import.
- **Bike odometer** — phase-2 card/feature (not built): track a bike's
  odometer via a weekly email prompt and manual entry, showing distance over
  time without publishing locations.

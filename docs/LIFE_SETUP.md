# Life dashboard setup (`/life`)

The dashboard is a static Jekyll page with 14 tiles: **Fitness, Listening,
Lifting, Reading, Shipping, X, Site, Location, What I use, Weather, Photos,
Socials, Blog, and Theme toggle**. No dashboard server or paid data API is
involved. Publication is hybrid:

- A `launchd` agent on the personal Mac runs `scripts/life-sync/sync.py`
  hourly and auto-publishes only its allowlisted generated snapshots/assets.
- The daily iPhone Health Shortcut uses GitHub Actions to publish only the
  Fitness snapshot.
- Code, design, documentation, manually curated data/assets, and writing ship
  through pull requests. See ADR 0002 for the ownership contract and ADR 0003
  for every tile contract.

The page itself is a flat, compact mosaic (ADR 0007): no hero heading, no
animated background, a 4/3/2-column grid whose desktop rows are fully covered
(true rectangles, no holes), and ana.sh-style tile motion (mouse 3D tilt,
hover scale, touch press). Tiles show only their signature element(s); the
snapshots keep the full data. Socials is a 2×2 app-icon grid whose handles
live in the accessible name and tooltip. Motion is disabled under
`prefers-reduced-motion`, and there is no tile sound.

Everything secret lives outside the repo in `~/.config/life-sync/` (directory
mode `700`, files mode `600`). Never paste cookies, tokens, service-account
keys, raw Health exports/samples, private config, or exact coordinates into
chat, an issue, a log, or a commit.

---

## 1. First push

1. Push the repo to `https://github.com/sambharia/sambharia.com` (branch `main`).
2. On GitHub: **Settings → Pages → Build and deployment → Source: GitHub
   Actions**. The existing `.github/workflows/jekyll.yml` builds and deploys.
3. Open `https://sambharia.com/life/` once the workflow finishes.

The workflow also listens for `repository_dispatch` events of type
`life-health` for the daily Fitness ping (see section 3).

---

## 2. Install the local sync agent (one-time, on your personal Mac)

Prepare a **dedicated clean checkout of `main`** for automation, with its
normal publishing remote and Git credentials configured. Do not install the
agent from a feature worktree, a dirty development checkout, or any other
working tree. Keep development in a separate checkout/worktree. From the root
of the dedicated checkout:

```bash
bash scripts/life-sync/install.sh            # asks whether to auto-push
# or: bash scripts/life-sync/install.sh --auto-push
# or: bash scripts/life-sync/install.sh --no-push
```

It creates:

| What | Where |
|---|---|
| Config + credentials | `~/.config/life-sync/` (`700`, files `600`) |
| Python venv (`google-auth`) | `~/.local/share/life-sync/venv` |
| Config file | `~/.config/life-sync/config.json` (`auto_push`, `timezone`, optional `ga4_property_id`) |
| LaunchAgent (hourly, no wake) | `~/Library/LaunchAgents/com.sambharia.life-sync.plist` |
| Log | `~/Library/Logs/life-sync.log` |

Useful commands:

```bash
tail -f ~/Library/Logs/life-sync.log
launchctl print gui/$UID/com.sambharia.life-sync
python3 scripts/life-sync/sync.py --repo . --no-push --skip-listening --skip-hevy --skip-x --skip-site
bash scripts/life-sync/uninstall.sh            # remove agent, keep creds
bash scripts/life-sync/uninstall.sh --purge    # also delete creds + venv
```

The agent runs once at install/boot and then hourly, catching up after sleep.
It never wakes the Mac. Normal operation uses `auto_push: true`; `--no-push`
is for a local dry run. Unchanged snapshots are not rewritten, so there are
no hourly empty commits.

### Auto-publish ownership (do not broaden casually)

`SYNC_OWNED_DATA_FILES` allows only these generated files:

```text
_data/life/reading.json
_data/life/music.json
_data/life/lifting.json
_data/life/site.json
_data/life/x.json
_data/life/contributions.json
_data/life/weather.json
```

The only generated asset allowlist covers `assets/images/life/book-cover`
with its supported image extension. The sync validates every path before
staging, stages only its own changed outputs, checks the commit for unowned
files before pushing, and leaves unrelated dirty work untouched. Do not run
it with `--push` in a development tree even with this protection.

The Health workflow owns only `_data/life/fitness.json`. Manually maintained
`shipping.yml`, `location.yml`, `uses.yml`, `socials.yml`, `_data/photos.yml`,
photo images, source code, docs, design, and configuration are never
auto-committed; ship them through pull requests. A failed push can leave an
owned local data commit in the dedicated checkout—resolve it there, without
staging other work.

### What is collected, and how often

| Card | Source | Refresh | Credential (local only) |
|---|---|---|---|
| Reading | Apple Books SQLite (read-only) | hourly | none |
| Listening | Public YouTube Music Songs on repeat | hourly | none |
| Lifting | Hevy web API / CSV import | once/day | `hevy_token.txt` |
| X | x.com Premium analytics GraphQL replay / CSV import | once/day | `x_analytics.json` |
| Site | sambharia.com GA4 Data API | once/day | `ga4_service_account.json` + `ga4_property_id` |
| Fitness | Steps, Active Energy, and Walking/Running Distance from iPhone Shortcut → GitHub `repository_dispatch` | daily (phone) | PAT stored on iPhone only |
| Shipping | Public GitHub events + contribution graph | live / once/day | none |
| Location | Manual city label/visited countries + static city-level SVG | manual / PR | none |
| Weather | Open-Meteo current conditions for the private configured city centre | hourly | none |
| Photos | User-approved public-post images, processed once into local metadata-stripped JPEGs | manual / PR | none |
| What I use | Static MacBook Air M1, AirPods Pro 3, and iPhone 13 hardware list | manual / PR | none |
| Socials | Existing public X, GitHub, LinkedIn, and Email links | manual / PR | none |
| Blog | Latest existing `site.notes` note by `last_modified_at_timestamp` | Jekyll build | none |
| Theme toggle | Dark/light choice in browser `localStorage` under `life-theme` | on device | none |

Every external source is optional. Unconfigured source-backed cards retain
`"sample": true`, zero/null/empty metrics, and a visible **Not connected**
state; placeholder values must never be presented as real activity.
Configured cards flip to `"sample": false`. Static/manual tiles do not need a
sample flag. Errors never erase the last good snapshot.

---

## 3. Connect the sources

Each helper reads a **cURL command copied from Chrome DevTools** (or piped on
stdin), extracts only the needed fields, and saves them privately. Do not
paste the cURL into chat.

How to copy a request in Chrome: open DevTools → **Network**, reproduce the
action (refresh the page if needed), click the request, right-click →
**Copy → Copy as cURL**, then paste it at the helper's prompt and press
Ctrl-D. In bash, `pbpaste | python3 ...` also works on macOS.

### Apple Books (automatic, nothing to do)

`sync.py` reads `~/Library/Containers/com.apple.iBooksX/Data/Documents/BKLibrary/BKLibrary-*.sqlite`
read-only and publishes the current book, percent progress (1 decimal), and
books finished this year. It extracts the declared cover image from the
local EPUB (including expanded `.epub` folders) into
`assets/images/life/book-cover.jpg`; no book text is published. Only books
synced to the Mac appear.

### YouTube Music (Listening — now credential-free)

Your public profile is configured automatically:

```text
https://music.youtube.com/channel/UCy1Dwqendutc78LYWIhDKJA
```

The hourly sync reads its public **Songs on repeat** shelf without cookies,
browser headers, or an API key. The card is intentionally labelled **On
repeat**, not “last played”: this public view is not chronological history.
It publishes the visible tracks, artists, albums, artwork, and links. Keep
that profile shelf public for updates; making it private leaves the last
snapshot in place. The album cover is also a click-to-play/pause button for
a 30-second public iTunes preview when available (never autoplay). Each sync
also caches the current public track artwork to
`assets/images/life/listening-art.jpg`; the tile serves that local JPEG first
and only falls back to the public URL if the asset is missing, so the tile
never renders a blank cover while the CDN is slow. The cached artwork is a
sync-owned asset in the same allowlist as the Reading cover. The cache is
refreshed by comparing the downloaded bytes, so a stale JPEG is replaced even
if a checkout or merge leaves the local bookkeeping marker behind.

Listening is **public-only**. Do not save YouTube Music cookies or configure
private-history fallback for this tile; private history is not an approved
fallback and would have different, misleading semantics. The sync and setup
helpers do not read or save YouTube Music browser credentials. With the
supported header-free setup, removing the public channel settings disables
updates rather than switching to private history.

### Hevy (Lifting)

1. Sign in at `hevy.com`, open DevTools → Network, refresh, pick any
   `api.hevyapp.com` request, **Copy as cURL**.
2. Run:

   ```bash
   python3 scripts/life-sync/save_headers.py hevy
   ```

   This saves `~/.config/life-sync/hevy_token.txt`. The sync calls
   `workouts_sync_batch` at most once per day. A 401/403 stops the fetch and
   keeps the last snapshot; recopy when it expires.
3. Free fallback without a token: export the CSV from Hevy and import it:

   ```bash
   python3 scripts/life-sync/sync.py --import-hevy-csv ~/Downloads/hevy.csv
   ```

Volumes count only `normal` sets (warmup/drop/failure ignored), reject
reps > 30 or weight > 500 kg, and cap workout duration at 180 minutes.

### X / x.com analytics

The card uses your own Premium analytics dashboard data, replayed read-only
once per day from your home IP. The current X Analytics → Content view uses
`contentPageQuery`; the older `ContentPostListQuery` remains supported. The
smallest Premium tier works if its Content table loads. If it doesn't, use
the CSV fallback.

1. In Chrome, open `https://x.com/i/account_analytics/content` while signed in.
2. DevTools → Network → filter `contentPageQuery` → reload/select **Content** →
   click the `contentPageQuery` request → **Copy as cURL**.
3. Run:

   ```bash
   python3 scripts/life-sync/save_headers.py x
   ```

   This writes `~/.config/life-sync/x_analytics.json` (mode `600`) containing
   the request URL/method, variables, and only the needed headers
   (`authorization`, `cookie`, `x-csrf-token`, etc.). The helper validates
   that `auth_token`/`ct0` are present and that the CSRF header matches `ct0`.
4. The sync rewrites `from_time`/`to_time` to a rolling 56-day window so it
   can show the last 28 days and compare with the previous 28 days.

If the log says `401`/`403` (session expired) or `404` (query id rotated),
recopy the request and re-run the helper; the last snapshot stays published.

CSV fallback (manual export from `analytics.x.com`):

```bash
python3 scripts/life-sync/sync.py --import-x-csv ~/Downloads/x_analytics.csv
```

The importer recognises common column names (`Post id`/`id`, `Date` + `Time`,
`Post text`, `Impressions`, `Likes`, `Retweets`, `Replies`, `Bookmarks`,
`Engagements`, `Post link`). Numeric values are summed into `_data/life/x.json`.

### sambharia.com analytics (GA4 Data API, free)

The site already loads GA4 (`google_analytics: G-NY98ZNQCHH` in
`_config.yml`, production only). The **Data API** is free and needs a Google
Cloud service account with Viewer access to the GA4 property. One-time setup:

1. Find the **numeric** GA4 property id: GA4 → **Admin → Property settings**
   (it is a number like `123456789`, not the `G-...` measurement id).
2. In Google Cloud Console (same Google account is fine):
   - Enable **Google Analytics Data API** (APIs & Services → Library).
   - Create a **Service Account** (IAM & Admin → Service Accounts → Create).
   - Create and download a **JSON key** for it.
   - Copy the service account's `client_email`.
3. In GA4 → **Admin → Property access management → +** add that email as
   **Viewer**.
4. Save everything locally:

   ```bash
   python3 scripts/life-sync/save_headers.py ga4 \
     --file ~/Downloads/service-account-xxxx.json \
     --property-id 123456789
   ```

   This stores the key at `~/.config/life-sync/ga4_service_account.json`
   (mode `600`) and sets `ga4_property_id` in `config.json`, preserving other
   keys. You can also update only the property id with
   `--property-id <number>` (no `--file`).

The sync makes four small `runReport` calls once per local day: last 28 days
totals (pageviews + active users), previous 28 days totals for the delta,
daily pageviews by date, and the top page path. The GA4 reports end
**yesterday** (complete days), so the Site sparkline also ends yesterday.
Requires `google-auth`, which `install.sh` installs into the venv. On
401/403 the log shows `STOP` and keeps the last snapshot — check the service
account is still Viewer on the property.

### Fitness (iPhone Shortcut + GitHub `repository_dispatch`)

The Fitness tile uses three iPhone metrics: **Steps**, **Active Energy**, and
**Walking/Running Distance**. It does not use Apple Watch-only Move, Exercise,
or Stand metrics. Default goals are 10,000 steps, 500 kcal, and 8 km.

For a one-time historical backfill, use Apple's **Health → profile → Export All
Health Data** and share `export.zip` to this Mac. Keep that ZIP private, then run:

```bash
python3 scripts/life-sync/update_health.py \
  --import-health-export ~/Downloads/export.zip
```

The importer streams the XML inside the ZIP, sums only those three metrics by
day, and rounds daily totals to the nearest 100 steps, 10 kcal, and 0.1 km. It
retains at most 60 recorded dates and never extracts raw Health samples or
source/device metadata into the repository. If any metric is unavailable or the
export is invalid, it fails closed and leaves the existing snapshot untouched.
Historical dates are permitted only through this local importer; live Shortcut
pings still use the 14-day validation limit. Commit the resulting snapshot
through a PR.

Goals are configurable. For example, this sets a one-time import's goals to
12,000 steps, 600 kcal, and 10 km (subsequent pings preserve them):

```bash
python3 scripts/life-sync/update_health.py \
  --import-health-export ~/Downloads/export.zip \
  --goal-steps 12000 \
  --goal-active-energy-kcal 600 \
  --goal-distance-km 10
```

For ongoing updates, update the existing **Life Steps Ping** Shortcut using the
three-metric checklist below (rename it **Life Fitness Ping** if desired).
**This is a one-time manual phone step: `shortcuts sign` is broken on this Mac,
so do not try to generate/sign/install the Shortcut from the repo or macOS.
Make the edits manually on the iPhone in the Shortcuts app.** Replace the old
placeholder Authorization value directly on the phone with the
repository-scoped token below; never print or save that token in the repo.
Run the Shortcut once on the phone and allow access to all three Health types.
Raw Health samples never leave the iPhone. The Shortcut sends only today's
sums; the workflow validates and rounds them before publication.

**Create a fine-grained PAT** (GitHub → Settings → Developer settings →
Fine-grained tokens):

- Repository access: **Only select repositories → `sambharia/sambharia.com`**
- Permissions: **Contents → Read and write** (required to call
  `repository_dispatch`).
- Short expiry is fine; regenerate and paste into the Shortcut when it expires.

**Build/update the Shortcut** (iOS Shortcuts app):

1. **Find Health Samples — Steps**: Type `Step Count`, Start Date `is today`.
   Add **Calculate Statistics → Sum** of those samples. Name the result
   `Steps total`.
2. **Find Health Samples — Active Energy**: Type `Active Energy`, Start Date
   `is today`. Add **Calculate Statistics → Sum** and name it `Energy total`.
   Use kilocalories when sending it below.
3. **Find Health Samples — Distance**: Type `Walking + Running Distance`,
   Start Date `is today`. Add **Calculate Statistics → Sum** and name it
   `Distance total`. Use kilometres when sending it below.
4. **Format Date**: Current Date, Date Format Custom `yyyy-MM-dd`, include time
   off → gives `YYYY-MM-DD`. Use the phone's current local date.
5. **Get Contents of URL**:
   - URL:
     `https://api.github.com/repos/sambharia/sambharia.com/dispatches`
   - Method: **POST**
   - Headers:
     - `Authorization: Bearer <your fine-grained PAT>`
     - `Accept: application/vnd.github+json`
     - `Content-Type: application/json`
   - Request Body: **JSON**. Use the three sum variables and formatted date,
     not typed example numbers.

     In the Shortcuts JSON editor, use these exact field names and select the
     variables created above (the angle-bracket names below mean **insert the
     variable**, not literal text):

     ```text
     event_type                  Text: life-health
     client_payload              Dictionary
       date                      Text variable: Formatted Date
       steps                     Number variable: Steps total
       active_energy_kcal        Number variable: Energy total
       distance_km               Number variable: Distance total
     ```

     Keep `steps`, `active_energy_kcal`, and `distance_km` numeric, not quoted
     strings. Energy must be kcal and Distance must be km. For each metric,
     handle **no samples** honestly: omit that JSON field rather than
     substituting a plausible value. A real zero total may be sent as zero.
     Steps-only payloads remain supported during the transition.

6. Test it once manually on the phone: the GitHub Actions tab should show a
   `repository_dispatch` run, commit `Update Fitness snapshot`, then
   build/deploy. `_data/life/fitness.json` contains the rounded values with
   `"sample": false`.
7. **Automation**: Shortcuts → Automation → **New Automation** → Time of Day
   → e.g. **23:50 daily**, Run Immediately, run the shortcut.

Details:

- `update_health.py` validates steps (`0..200000`, nearest 100), active energy
  (`0..20000` kcal, nearest 10), distance (`0..500` km, nearest 0.1), and
  `date` (`YYYY-MM-DD`, within the last 14 days; omitted means today in
  `Asia/Kolkata`). Any invalid supplied metric rejects the whole payload with
  no data change.
- At least one metric is required. Partial pings preserve previously recorded
  values for that day; omitted metrics are never fabricated. A new day with no
  Steps value does not inherit yesterday's Steps.
- The snapshot keeps up to 60 recorded dates, today's available totals,
  configurable goals, the current week (Mon–Sun), day-over-day Steps change,
  and consecutive nonzero Steps streak. The first real ping replaces sample
  history.
- The workflow commits only `_data/life/fitness.json` with `GITHUB_TOKEN`
  (`contents: write`) and pushes before building. `GITHUB_TOKEN` pushes do
  not retrigger workflows, so there is no loop.
- A daily PAT expiry, missing metric, or missing Shortcut run leaves the last
  valid snapshot in place.

### Shipping (nothing to set up)

The card renders a static fallback from `_data/life/shipping.yml` and then
`assets/js/life.js` replaces it with live public GitHub events for
`github_username` (unauthenticated public API). Edit the username/fallback in
that YAML file if needed.

The contribution heatmap uses the same public graph as the GitHub profile.
The local sync normalizes its dates into Sunday-first weeks in
`_data/life/contributions.json` once/day; the browser can fetch the public graph
if that snapshot is absent. GitHub's boundary weeks can be partial, so the cache
has 371 cells including explicit empty boundary placeholders with null counts.
Those placeholders never count as contributions and are not interactive. Every
real day has a hover/focus label and clicking it opens the GitHub profile.
Tooltip-less real cells retain unknown counts rather than fabricated zeros.
No token or private contribution data is needed.

### Location (manual)

Edit `_data/life/location.yml` to maintain the city label and visited-country
list. The tile shows Bengaluru, India only, plus India, Japan, Thailand, and
UAE in the visited list. Do not add an exact position, street/neighbourhood
detail, or device-derived location.

The committed `assets/images/life/location-map.svg` is a dark street-map style
asset generated from public OpenStreetMap data (ODbL): the city boundary
(relation 7902476) plus city-level water, parks and arterial roads from
Overpass. It contains no street or neighbourhood labels and no coordinates.
To regenerate this one-off local asset, run:

```bash
python3 scripts/build_location_map.py
```

For fully offline regeneration, save the Nominatim boundary GeoJSON and the
Overpass element JSON outside the repository and pass
`--boundary <geojson> --elements <overpass.json>`. The generator writes only
the self-contained SVG; neither the Jekyll build nor the browser requests map
data. The committed SVG is minified with svgo (multipass, precision 1, keeping
`viewBox`, `<title>` and `<desc>`), and the file must keep `role="img"` after
minification. Keep the visible OpenStreetMap copyright link when using this
asset.

### Weather (Open-Meteo, no API key)

Add a `weather` object to the private `~/.config/life-sync/config.json` with
`city_label`, `latitude`, and `longitude`. Use a published **city centre**, not
a home, device, street, or neighbourhood position. Restrict the file to mode
`600`; do not copy these values into the repository, tickets, chat, or logs.
The local installer preserves this block when it updates the config.

The hourly sync requests current temperature, apparent temperature, humidity,
precipitation, wind, and weather code from Open-Meteo. No key, cookies, GPS, or
browser request is used. The public `_data/life/weather.json` contains only
rounded/current conditions, a weather code, `sample`, source, observation time,
and sync time. The visible label reuses the city-level Location data; the
private config label and coordinates are never copied to the snapshot.

A fresh snapshot suppresses repeat requests for one hour. Use
`--force-weather` to bypass that cache, or `--skip-weather` to leave the tile
untouched during a manual sync. With a real snapshot, missing/invalid config,
transport errors, and unexpected responses keep it byte-for-byte. With no real
snapshot, missing/invalid config writes null weather values and displays **Not
connected**, never fabricated conditions.

### Photos (manual, user-approved public posts)

Photos are curated, not synchronized. Use only images from public posts that
Siddharth supplied or explicitly approved. Keep original downloads outside
the repository. For each approved image, download it once, inspect it for
private/sensitive content, resize and compress it, and save an optimized JPEG
to `assets/images/photos/`. Strip EXIF, GPS/location, XMP, comments, and other
metadata during processing; do not publish original files or metadata dumps.
Do not scrape X at runtime or hotlink remote social-media images.

Maintain `_data/photos.yml` with a local `/assets/images/photos/...` `src`,
useful concise `alt` text, a public-safe `caption`, and exactly one
`featured: true` entry. The featured local image appears in the Photos tile;
the same collection populates `/photos/`. Keep captions/alt text city-level
or coarser and free of exact coordinates, private paths, embedded URLs, and
unintended people/private detail. Photo data and assets are PR-only, never
owned by hourly auto-push.

### What I use, Socials, Blog, and Theme toggle (no sync setup)

- **What I use** reads `_data/life/uses.yml`: MacBook Air M1, AirPods Pro 3,
  and iPhone 13 only. Keep it hardware-only; changes go through a PR.
- **Socials** reads `_data/life/socials.yml` and mirrors the site's existing
  public X, GitHub, LinkedIn, and Email links. Update all corresponding site
  links together through a PR.
- **Blog** selects the latest existing `site.notes` entry by
  `last_modified_at_timestamp` at Jekyll build time. It needs no CMS, feed,
  credentials, or separate data file; publish notes normally through a PR.
- **Theme toggle** switches between dark (default) and light, storing only
  `life-theme` in that browser's `localStorage`. The early head bootstrap
  applies the choice before styles. There is no server-side setting.

---

## 4. Running a sync manually

```bash
# Everything configured, no push:
python3 scripts/life-sync/sync.py --repo . --no-push

# Force an hourly weather refresh:
python3 scripts/life-sync/sync.py --repo . --no-push --force-weather

# Force a daily source to refetch today:
python3 scripts/life-sync/sync.py --repo . --no-push --force-hevy
python3 scripts/life-sync/sync.py --repo . --no-push --force-x
python3 scripts/life-sync/sync.py --repo . --no-push --force-site
python3 scripts/life-sync/sync.py --repo . --no-push --force-shipping

# Skip selected sources:
python3 scripts/life-sync/sync.py --repo . --no-push --skip-listening --skip-hevy --skip-x --skip-site --skip-weather
```

With `auto_push` in config (or `--push`), only the allowlisted generated files
listed in section 2 are committed and pushed after all sources run.
`--import-hevy-csv` and `--import-x-csv` write their snapshot and exit without
pushing. In a development branch, ship those changes through a PR; in the
dedicated clean `main` checkout, an explicit later `--push` can publish the
generated snapshot. The Health importer also only writes locally—review its
aggregated output and ship it through a PR.

---

## 5. Verify the dashboard and automation

Run these checks from the development worktree without reading private config
or copying personal values into terminal output:

```bash
python3 -m unittest discover -s scripts/life-sync -p 'test_*.py'
bundle exec jekyll build --destination <outside-the-repo-site-directory>
git status --short
```

The unittest suite is stdlib-only and uses synthetic/no-network source tests;
it also checks all 14 tile contracts, auto-publish ownership, rounded Health
handling, local metadata-stripped Photos, and public-only Listening. The
Jekyll build must finish successfully. `git status --short` should show only
the intended documentation/content changes before a manual commit, and be
empty afterward.

Then verify the generated site, using local browser tooling if available:

1. `/life/` contains all 14 tiles, including Photos linking to a populated
   `/photos/`, What I use/Socials/Blog content, and an accessible Theme
   switch. Refresh after switching to confirm persistence. Check desktop and
   mobile widths, keyboard focus, chart labels, and the reachable Life nav.
2. Every unconnected source-backed tile says **Not connected** with no
   plausible fixture activity. Connected tiles show their last good snapshot;
   Listening says **Songs on repeat**, not chronological history.
3. Run one no-push local sync in the dedicated automation checkout. Confirm
   `launchctl print gui/$UID/com.sambharia.life-sync` reports the agent and
   that its log contains no private config values or coordinates. Do not
   paste that log publicly without reviewing it.
4. With auto-push enabled, verify the next published commit contains only
   generated files from the allowlist. Confirm no unrelated development
   files changed and that GitHub Pages rebuilds `/life/`.
5. Run the updated Health Shortcut manually on the iPhone. In Actions,
   confirm ingestion, the Fitness-only commit, and deployment. Verify only
   that all three rounded totals/rings appear—not their raw samples.
6. For a Health backfill, inspect the generated snapshot locally to confirm
   all three rounded histories and goals exist, at most 60 dates are kept,
   and no source/device/raw-record fields appear before opening a PR.
7. For Weather, verify the public snapshot has conditions/timestamps but no
   city-label/coordinate keys, and the visible city is Location's public
   city-level label. Never print the private config to perform this check.
8. For Photos, verify every data entry points to an existing local JPEG, one
   image is featured, gallery images load, and metadata/originals/remote
   hotlinks are absent.

---

## 6. Moving to a new Mac

1. On the old Mac, run `bash scripts/life-sync/uninstall.sh` so only one
   LaunchAgent owns hourly publication. Keep its private config temporarily
   for the secure transfer.
2. Prepare a dedicated clean checkout of `main` on the new personal Mac and
   run `bash scripts/life-sync/install.sh --auto-push`.
3. Copy `~/.config/life-sync/` securely from the old Mac, or re-run only the
   needed helpers for Hevy, X, and GA4. Listening needs no YouTube Music
   headers. Preserve directory/file permissions; do not put config in git,
   chat, tickets, or cloud notes. Re-add Weather's city-centre block privately
   without copying it into shell history or output.
4. Run a no-push sync and the verification steps above before relying on the
   new agent. Apple Books works once the library syncs to the new Mac.
5. After verification, purge the old Mac with
   `bash scripts/life-sync/uninstall.sh --purge`. The iPhone Health Shortcut
   stays independent of this migration.

---

## 7. Troubleshooting

- **Nothing updates**: `tail -f ~/Library/Logs/life-sync.log`; run
  `python3 scripts/life-sync/sync.py --repo . --no-push --verbose`.
- **A source-backed tile still shows Not connected**: its source isn't
  configured yet (missing local config or public shelf) or the first sync
  hasn't run. The metrics must remain zero/null/empty, never sample fixtures.
- **`401`/`403`**: Hevy/X session or token expired — recopy with
  `save_headers.py hevy|x`; for GA4 check service-account Viewer access and
  that the property id is numeric. YT Music is public and needs no recopy.
- **`404` from X**: the current `contentPageQuery` id (or the older supported
  `ContentPostListQuery` id, if used) rotated — recopy the request with
  `save_headers.py x`.
- **`git push` failed**: the Mac's git credentials don't allow pushing;
  check `git -C <repo> push` manually (installer's agent uses your normal git
  credential helper).
- **Fitness workflow ignored my ping**: check the payload JSON matches
  `event_type: life-health`, every supplied metric is numeric and in range,
  and the PAT has Contents: read/write on the repo; look at the workflow run's
  "Ingest health ping" log.
- **Tests**: `python3 -m unittest discover -s scripts/life-sync -p 'test_*.py'`
  (stdlib only; no network or secrets needed).

---

## 8. Privacy notes

- The repo publishes only aggregated/rounded values: Steps (nearest 100),
  Active Energy (nearest 10 kcal), Walking/Running Distance (nearest 0.1 km),
  and up to 60 daily dates, workout volume/PRs/last workout, book title
  and progress, public on-repeat tracks, X post-level aggregate metrics and one
  public top-post snippet, site pageview totals/top path, manual city-level
  Location label and visited countries, and rounded/current city-level Weather
  conditions. Location never includes an exact position, neighbourhood detail,
  device-derived data, or a live map request. Weather never includes the
  configured city label or coordinates; those remain only in private config.
- Credentials, cookies, raw Health samples, GA4 service-account keys, and
  browser cURLs are never committed or logged. Helpers never echo secret
  values.
- Sync traffic is a handful of small requests per hour/day from the home IP.
  Each employer/API sees only its own normal app-like request volume.

---

## 9. Phase 2 (recorded, not built yet): Bike odometer

Siddharth also owns a bike and wants to track its odometer. Planned idea, to
be built after the current cards:

- A weekly **email prompt** (or Shortcut reminder) to enter the current
  odometer reading.
- A small **manual entry** flow (form/shortcut → GitHub data update) that
  updates a custom **Bike** card or dashboard with weekly/period distance
  ridden (difference between readings), average per week, and last updated
  date.
- Store only the odometer history/aggregates in `_data/life/` (public-safe,
  no location/trip details). Keep raw receipts/photos private.

Nothing for the bike is implemented in this phase; the existing cards and
sources above are unaffected.

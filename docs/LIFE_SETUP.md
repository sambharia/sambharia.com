# Life dashboard setup (`/life`)

The dashboard is a static Jekyll page. No server or paid service is involved.
A small `launchd` agent on your Mac (`scripts/life-sync/sync.py`) runs hourly,
writes **aggregated** JSON snapshots into `_data/life/`, and optionally commits
and pushes them so GitHub Pages rebuilds `/life/`.

Everything secret lives outside the repo in `~/.config/life-sync/` (directory
mode `700`, files mode `600`). Never paste cookies, tokens, or service-account
keys into chat, an issue, or a commit.

---

## 1. First push

1. Push the repo to `https://github.com/sambharia/sambharia.com` (branch `main`).
2. On GitHub: **Settings → Pages → Build and deployment → Source: GitHub
   Actions**. The existing `.github/workflows/jekyll.yml` builds and deploys.
3. Open `https://sambharia.com/life/` once the workflow finishes.

The workflow also listens for `repository_dispatch` events of type
`life-health` for the daily Fitness ping (see section 3).

---

## 2. Install the local sync agent (one-time, on your Mac)

From the repo root:

```bash
bash scripts/life-sync/install.sh            # asks whether to auto-push
# or: bash scripts/life-sync/install.sh --auto-push
# or: bash scripts/life-sync/install.sh --no-push
```

It creates:

| What | Where |
|---|---|
| Config + credentials | `~/.config/life-sync/` (`700`, files `600`) |
| Python venv (`ytmusicapi`, `google-auth`) | `~/.local/share/life-sync/venv` |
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
It never wakes the Mac. If `auto_push` is on (or the agent runs with `--push`),
it commits only changed `_data/life/*.json` files with a generic message and
pushes to `main`. Unchanged snapshots are not rewritten, so there are no
hourly empty commits.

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
| Location | Manual city label/visited countries + static city-level SVG | manual | none |
| Weather | Open-Meteo current conditions for the private configured city centre | hourly | none |

Every source is optional. Unconfigured cards retain `"sample": true`, empty
metrics, and a visible **Not connected** state; placeholder values must never
be presented as real activity. Configured cards flip to `"sample": false`.
Errors never erase the last good snapshot.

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
a 30-second public iTunes preview when available (never autoplay).

The optional private-history importer remains in `sync.py` for local use if
you ever remove the public-channel settings, but it is not needed for this
setup and no YouTube Music credentials need to be saved.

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
Replace `REPLACE_WITH_GITHUB_TOKEN` in its Authorization header with the
repository-scoped token below, then run it once and allow access to all three
Health types. Raw Health samples never leave the iPhone. The Shortcut sends
only today's sums; the workflow rounds them before publication.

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
4. For each metric, handle **no samples** honestly: omit that JSON field rather
   than substituting a plausible value. A real zero total may be sent as zero.
   Steps-only payloads remain supported during the transition.
5. **Format Date**: Current Date, Date Format Custom `yyyy-MM-dd`, include time
   off → gives `YYYY-MM-DD`.
6. **Get Contents of URL**:
   - URL:
     `https://api.github.com/repos/sambharia/sambharia.com/dispatches`
   - Method: **POST**
   - Headers:
     - `Authorization: Bearer <your fine-grained PAT>`
     - `Accept: application/vnd.github+json`
     - `Content-Type: application/json`
   - Request Body: **JSON**. Use the three sum variables and formatted date,
     not the literal example values below:

     ```json
     {
       "event_type": "life-health",
       "client_payload": {
         "date": "YYYY-MM-DD",
         "steps": 10482,
         "active_energy_kcal": 496,
         "distance_km": 7.84
       }
     }
     ```

7. Test it once manually: the GitHub Actions tab should show a
   `repository_dispatch` run, commit `Update Fitness snapshot`, then
   build/deploy. `_data/life/fitness.json` contains the rounded values with
   `"sample": false`.
8. **Automation**: Shortcuts → Automation → **New Automation** → Time of Day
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
The local sync caches 371 public day counts in `_data/life/contributions.json`
once/day; the browser can fetch the public graph if that snapshot is absent.
Every day has a hover/focus label and clicking it opens the GitHub profile.
No token or private contribution data is needed.

### Location (manual)

Edit `_data/life/location.yml` to maintain the city label and visited-country
list. The tile shows Bengaluru, India only, plus India, Japan, Thailand, and
UAE in the visited list. Do not add an exact position, street/neighbourhood
detail, or device-derived location.

The committed `assets/images/life/location-map.svg` is a simplified city
boundary generated from public OpenStreetMap data (ODbL; relation 7902476).
To regenerate this one-off local asset, run:

```bash
python3 scripts/build_location_map.py
```

For fully offline regeneration, save a Nominatim GeoJSON response outside the
repository and pass `--input <geojson>`. The generator writes only the
self-contained SVG; neither the Jekyll build nor the browser requests map
data. Keep the visible OpenStreetMap copyright link when using this asset.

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
untouched during a manual sync. Missing/invalid config, transport errors, and
unexpected responses keep the last good snapshot byte-for-byte. Until the
first real sync, the committed sample has null weather values and displays
**Not connected**, never fabricated conditions.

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

With `auto_push` in config (or `--push`), changes are committed and pushed
after all sources run. `--import-hevy-csv` and `--import-x-csv` write their
snapshot and exit without pushing; commit/push those yourself or re-run the
sync with `--push`.

---

## 5. Moving to a new Mac

1. Clone the repo and run `bash scripts/life-sync/install.sh` (this replaces
   the old LaunchAgent on the same label).
2. Copy `~/.config/life-sync/` securely from the old Mac (or re-run the
   helpers: YT Music headers, Hevy token, X request, GA4 key). Do not put it
   in git/cloud notes.
3. On the old Mac run `bash scripts/life-sync/uninstall.sh --purge`.
4. Apple Books reading works on the new Mac once your library syncs there.

---

## 6. Troubleshooting

- **Nothing updates**: `tail -f ~/Library/Logs/life-sync.log`; run
  `python3 scripts/life-sync/sync.py --repo . --no-push --verbose`.
- **A card still shows sample values**: its source isn't configured yet
  (missing file in `~/.config/life-sync/`) or the first sync hasn't run.
- **`401`/`403`**: Hevy/X session or token expired — recopy with
  `save_headers.py hevy|x`; for GA4 check service-account Viewer access and
  that the property id is numeric. YT Music is public and needs no recopy.
- **`404` from X**: the `ContentPostListQuery` id rotated — recopy the request
  with `save_headers.py x`.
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

## 7. Privacy notes

- The repo publishes only aggregated/rounded values: Steps (nearest 100),
  Active Energy (nearest 10 kcal), Walking/Running Distance (nearest 0.1 km),
  and up to 60 daily dates, workout volume/PRs/last workout, book title
  and progress, current/recent tracks, X post-level aggregate metrics and one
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

## 8. Phase 2 (recorded, not built yet): Bike odometer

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

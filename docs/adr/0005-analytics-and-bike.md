# ADR 0005: X and site analytics cards; bike odometer deferred

- **Status:** Accepted (bike odometer deferred to phase 2)
- **Date:** 2026-12-19
- **Updated:** 2026-12-20; interim card-count/layout consequences are
  superseded by ADR 0003's final 14-tile contract

## Context

Siddharth asked for two more cards on `/life`: **X (`@sambharia`) analytics**
and **sambharia.com analytics**. Constraints stay the same: $0 services, no
recurring manual work after one-time setup, public repo without credentials,
GitHub Pages hosting, aggregated values only.

- sambharia.com already runs GA4 in production (`G-NY98ZNQCHH` in
  `_config.yml`), so the site's analytics live in Google Analytics. The GA4
  Data API is free, with quotas far above one small daily pull.
- X ended free API access; paid pay-per-use API is out of scope. The smallest
  X Premium tier exposes the account analytics dashboard
  (`x.com/i/account_analytics`) and CSV export. The current dashboard fetches
  its Content table via the internal `contentPageQuery` GraphQL request
  (`api.x.com/graphql/.../contentPageQuery`), replayed locally with copied
  session headers. Its query id rotates occasionally and the session cookies
  expire. The older `ContentPostListQuery` connector remains supported.
- Separately, Siddharth mentioned owning a bike and wanting to track its
  odometer via a weekly email prompt and a custom entry flow.

## Decision

### Site analytics — GA4 Data API (official, free)

- Add a **Google Cloud service account** with **Viewer** on the GA4 property,
  key stored at `~/.config/life-sync/ga4_service_account.json` (mode 600);
  numeric GA4 property id in `config.json` (`ga4_property_id`).
- `scripts/life-sync/analytics_sync.py::sync_analytics` makes four free
  `runReport` calls once per local day:
  last 28 days totals (`screenPageViews`, `activeUsers`), previous 28 days
  totals, daily pageviews by `date`, and top `pagePath`.
- Reports end on **yesterday** so the snapshot and sparkline contain only
  complete days.
- `google-auth` is installed by `install.sh` into the local venv. On
  401/403/network errors the last `_data/life/site.json` stays in place.

### X analytics — local read-only dashboard request replay (free)

- Copy the current `contentPageQuery` request once from X Analytics → Content
  as cURL; `save_headers.py x` validates it (`auth_token` + `ct0` cookie,
  matching `x-csrf-token`, approved GraphQL URL, and `from_time`/`to_time`
  variables) and stores only the needed request shape and headers at
  `~/.config/life-sync/x_analytics.json` (mode 600). The initial automated
  setup may read those cookies from the user's own browser via the OS cookie
  store, without printing them; the ongoing sync only reads the private JSON.
- The sync rewrites `from_time`/`to_time` to a rolling 56-day window and makes
  at most **one request per local day** from the home IP.
- `summarize_x_posts` splits posts into the last 28 days vs. the previous 28
  days and publishes only aggregates: impressions, engagements, engagement
  rate, post count, per-day impression bars, and the top post's public text,
  URL, impressions, and engagements.
- On 401/403 (expired session) or 404 (rotated query id), keep the last
  snapshot and log how to recopy the request.
- Fallback: `sync.py --import-x-csv <export.csv>` parses an
  `analytics.x.com` CSV export into the same `x.json` shape.

### Dashboard

- **X** and **Site** are source-backed tiles in the final 14-tile grid
  defined by ADR 0003; their earlier interim half-width layout is not a
  current contract. Each retains its 28-day bars.
- Data files: `_data/life/x.json` and `_data/life/site.json`. Unconnected
  sources show **Not connected** with empty metrics, not fixture values. The
  footer note remains removed per UI feedback.

### Bike odometer — phase 2 only

Record the requirement now; do not implement in this phase. Planned shape:
weekly email reminder to submit the odometer reading, a small entry flow
(e.g. Shortcut/form dispatching to GitHub), manual/derived `_data/life/bike`
data, and a dedicated card with period distance and average. No location or
per-trip detail is to be stored publicly.

## Consequences

- The original “six to eight” card-count consequence is superseded by ADR
  0003's final 14-tile set. X and Site need a one-time credential/cloud setup;
  the GA4 Data API itself remains free within its normal quota.
- Hourly local sync does not increase API traffic: X and GA4 are fetched at
  most once per local day unless `--force-x`/`--force-site` is passed. Only
  their generated JSON is eligible for auto-publication under ADR 0002.
- X access remains the most fragile source (session expiry, query-id churn,
  and the cheapest X Premium tier may or may not expose the dashboard table);
  CSV import keeps the card usable without it.
- GA4 setup requires knowing the numeric property id and granting the service
  account Viewer access. No GA4 cookies or OAuth user tokens are used.
- No paid data APIs and no credentials in the public repo. The existing X
  Premium subscription is an account prerequisite, not a paid API integration.

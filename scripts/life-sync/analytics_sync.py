#!/usr/bin/env python3
"""Optional analytics syncs for the /life dashboard.

Two independent, opt-in sources:

* sambharia.com -> GA4 Data API (free) using a Google Cloud service account
  stored in ~/.config/life-sync/ga4_service_account.json, plus the numeric
  GA4 property id in config.json (`ga4_property_id`).

* X (@sambharia) -> replays the request the x.com Premium analytics Content
  page makes (`contentPageQuery`, or legacy `ContentPostListQuery`), using
  headers copied once with
  scripts/life-sync/save_headers.py x and stored in
  ~/.config/life-sync/x_analytics.json. Read-only, one request per day,
  home IP only. Stops on 401/403/404 and keeps the last snapshot.

Both sources are cached for the local day so the hourly sync only refetches
when the day rolls over (or when --force-x / --force-site is passed).
"""

from __future__ import annotations

import csv
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("life-sync")

SITE_PERIOD_DAYS = 28
X_PERIOD_DAYS = 28
GA4_ENDPOINT = "https://analyticsdata.googleapis.com/v1beta/properties/{property_id}:runReport"
GA4_SCOPES = ["https://www.googleapis.com/auth/analytics.readonly"]

X_HEADER_ALLOWLIST = {
    "authorization",
    "cookie",
    "x-csrf-token",
    "x-twitter-auth-type",
    "x-twitter-active-user",
    "x-twitter-client-language",
    "content-type",
    "accept",
    "accept-language",
    "user-agent",
    "referer",
    "origin",
}


class AnalyticsError(RuntimeError):
    """HTTP/transport failure talking to an analytics API."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class XAuthError(RuntimeError):
    """The copied x.com session was rejected (expired/logged out)."""


class XQueryError(RuntimeError):
    """The copied x.com GraphQL query id/operation is no longer valid."""


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _pct_delta(current: float, previous: float) -> int:
    if not previous:
        return 0
    return round((current - previous) / previous * 100)


def _load_json(path: Path) -> dict | None:
    try:
        with path.open(encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _already_fetched_today(path: Path, now: datetime, tz) -> bool:
    existing = _load_json(path)
    if not existing or existing.get("sample") is not False:
        return False
    return str(existing.get("updated_at") or "")[:10] == now.astimezone(tz).date().isoformat()


def _post_json(url: str, headers: dict, body: dict, opener=None, timeout: int = 30):
    if opener is not None:
        return opener(url, headers, body)
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            detail = ""
        raise AnalyticsError(
            f"HTTP {exc.code} from {urllib.parse.urlsplit(url).netloc}: {detail}".strip(),
            status=exc.code,
        ) from exc
    except urllib.error.URLError as exc:
        raise AnalyticsError(f"network error: {exc.reason}") from exc


# ---------------------------------------------------------------------------
# sambharia.com - GA4 Data API
# ---------------------------------------------------------------------------


def _ga4_report(start: str, end: str, metrics: list[str], dimensions=None, order_by=None, limit=None) -> dict:
    body: dict = {
        "dateRanges": [{"startDate": start, "endDate": end}],
        "metrics": [{"name": m} for m in metrics],
    }
    if dimensions:
        body["dimensions"] = [{"name": d} for d in dimensions]
    if order_by:
        body["orderBys"] = [{"metric": {"metricName": order_by}, "desc": True}]
    if limit:
        body["limit"] = limit
    return body


def _ga4_metric_value(report: dict, metric_index: int) -> int:
    rows = report.get("rows") or []
    if not rows:
        return 0
    values = rows[0].get("metricValues") or []
    if metric_index >= len(values):
        return 0
    try:
        return int(round(float(values[metric_index].get("value", 0))))
    except (TypeError, ValueError):
        return 0


def summarize_ga4(
    current: dict,
    previous: dict,
    daily_report: dict,
    top_report: dict,
    now: datetime,
    tz,
) -> dict:
    pageviews = _ga4_metric_value(current, 0)
    visitors = _ga4_metric_value(current, 1)
    prev_pageviews = _ga4_metric_value(previous, 0)
    prev_visitors = _ga4_metric_value(previous, 1)

    daily_map: dict[str, int] = {}
    for row in daily_report.get("rows") or []:
        dims = row.get("dimensionValues") or []
        metrics = row.get("metricValues") or []
        if not dims or not metrics:
            continue
        raw_date = str(dims[0].get("value", ""))
        if not re.fullmatch(r"\d{8}", raw_date):
            continue
        try:
            views = int(round(float(metrics[0].get("value", 0))))
        except (TypeError, ValueError):
            views = 0
        iso = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:]}"
        daily_map[iso] = daily_map.get(iso, 0) + views

    # GA4 reports end on "yesterday" so the last day is complete; align the
    # 28-day sparkline to the same window (no trailing partial-day zero).
    last_day = now.astimezone(tz).date() - timedelta(days=1)
    daily = []
    for offset in range(SITE_PERIOD_DAYS - 1, -1, -1):
        day = (last_day - timedelta(days=offset)).isoformat()
        daily.append({"date": day, "views": daily_map.get(day, 0)})

    top_page = None
    top_rows = top_report.get("rows") or []
    if top_rows:
        dims = top_rows[0].get("dimensionValues") or []
        metrics = top_rows[0].get("metricValues") or []
        if dims and metrics:
            try:
                top_views = int(round(float(metrics[0].get("value", 0))))
            except (TypeError, ValueError):
                top_views = 0
            top_page = {"path": str(dims[0].get("value", "/")), "views": top_views}

    return {
        "sample": False,
        "site": "sambharia.com",
        "period_days": SITE_PERIOD_DAYS,
        "pageviews": pageviews,
        "visitors": visitors,
        "pageviews_delta_pct": _pct_delta(pageviews, prev_pageviews),
        "visitors_delta_pct": _pct_delta(visitors, prev_visitors),
        "top_page": top_page,
        "daily": daily,
    }


def _service_account_token(key_path: Path) -> str:
    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise RuntimeError(
            "google-auth is not installed; re-run scripts/life-sync/install.sh"
        ) from exc
    creds = service_account.Credentials.from_service_account_file(
        str(key_path), scopes=GA4_SCOPES
    )
    creds.refresh(Request())
    if not creds.token:
        raise RuntimeError("service account did not return an access token")
    return str(creds.token)


def _ga4_call(token: str, property_id: str, body: dict, opener=None) -> dict:
    url = GA4_ENDPOINT.format(property_id=urllib.parse.quote(str(property_id), safe=""))
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    return _post_json(url, headers, body, opener=opener)


def sync_analytics(
    config: dict,
    config_dir: Path,
    data_dir: Path,
    now: datetime,
    tz,
    force: bool = False,
    token_provider=None,
    api_opener=None,
) -> bool:
    """Fetch the GA4 28-day snapshot for sambharia.com."""
    from sync import (
        atomic_write_json,
        iso_now,
        keep_last_good_or_unconnected,
        load_json,
        unconnected_snapshot,
    )

    property_id = str(config.get("ga4_property_id") or "").strip()
    key_path = config_dir / "ga4_service_account.json"
    if not property_id or not key_path.is_file():

        log.info(
            "Site analytics: not configured (need ga4_property_id in config.json and %s)",
            key_path,
        )
        return unconnected_snapshot(
            data_dir,
            "site.json",
            now,
            site="sambharia.com",
            period_days=SITE_PERIOD_DAYS,
            pageviews=0,
            visitors=0,
            pageviews_delta_pct=0,
            visitors_delta_pct=0,
            top_page=None,
            daily=[],
        )
    if not re.fullmatch(r"\d+", property_id):
        log.warning("Site analytics: ga4_property_id must be the numeric GA4 property id")
        return keep_last_good_or_unconnected(data_dir, "site.json", now)

    out_path = data_dir / "site.json"
    if not force and _already_fetched_today(out_path, now, tz):
        log.info("Site analytics: already synced today; skipping (use --force-site to refetch)")
        return False

    try:
        token = (token_provider or (lambda: _service_account_token(key_path)))()
    except Exception as exc:
        log.warning("Site analytics: could not authenticate service account (%s); keeping last snapshot", exc)
        return False

    try:
        current = _ga4_call(
            token,
            property_id,
            _ga4_report(f"{SITE_PERIOD_DAYS}daysAgo", "yesterday", ["screenPageViews", "activeUsers"]),
            opener=api_opener,
        )
        previous = _ga4_call(
            token,
            property_id,
            _ga4_report(
                f"{SITE_PERIOD_DAYS * 2}daysAgo",
                f"{SITE_PERIOD_DAYS + 1}daysAgo",
                ["screenPageViews", "activeUsers"],
            ),
            opener=api_opener,
        )
        daily = _ga4_call(
            token,
            property_id,
            _ga4_report(
                f"{SITE_PERIOD_DAYS}daysAgo",
                "yesterday",
                ["screenPageViews"],
                dimensions=["date"],
            ),
            opener=api_opener,
        )
        top = _ga4_call(
            token,
            property_id,
            _ga4_report(
                f"{SITE_PERIOD_DAYS}daysAgo",
                "yesterday",
                ["screenPageViews"],
                dimensions=["pagePath"],
                order_by="screenPageViews",
                limit=1,
            ),
            opener=api_opener,
        )
    except AnalyticsError as exc:
        if exc.status in (401, 403):
            log.error(
                "Site analytics: STOP - GA4 rejected the service account (%s). "
                "Check the service account has Viewer access on the GA4 property; keeping last snapshot.",
                exc,
            )
        else:
            log.warning("Site analytics: fetch failed (%s); keeping last snapshot", exc)
        return keep_last_good_or_unconnected(data_dir, "site.json", now)
    except Exception as exc:
        log.warning("Site analytics: fetch failed (%s); keeping last snapshot", exc)
        return keep_last_good_or_unconnected(data_dir, "site.json", now)

    payload = summarize_ga4(current, previous, daily, top, now, tz)
    payload["updated_at"] = iso_now(now)
    existing = load_json(out_path)
    if existing and {k: v for k, v in existing.items() if k != "updated_at"} == {
        k: v for k, v in payload.items() if k != "updated_at"
    }:
        log.info(
            "Site analytics: unchanged (%s pageviews, %s visitors / %sd)",
            f"{payload['pageviews']:,}",
            f"{payload['visitors']:,}",
            SITE_PERIOD_DAYS,
        )
        return False

    atomic_write_json(out_path, payload)
    log.info(
        "Site analytics: updated -> %s pageviews, %s visitors / %sd",
        f"{payload['pageviews']:,}",
        f"{payload['visitors']:,}",
        SITE_PERIOD_DAYS,
    )
    return True


# ---------------------------------------------------------------------------
# X (@sambharia) - analytics.x.com Premium dashboard GraphQL replay
# ---------------------------------------------------------------------------


def validate_x_config(config: dict) -> dict:
    if not isinstance(config, dict):
        raise ValueError("X config must be a JSON object")
    url = str(config.get("url") or "").strip()
    if not re.match(
        r"^https://(?:(?:x|twitter)\.com/i/api/graphql/|api\.x\.com/graphql/)", url
    ):
        raise ValueError("X config url must be an approved X analytics GraphQL URL")
    headers = config.get("headers")
    if not isinstance(headers, dict):
        raise ValueError("X config headers missing")
    headers = {str(k).lower(): str(v) for k, v in headers.items() if isinstance(v, str)}
    missing = {"authorization", "cookie", "x-csrf-token"} - headers.keys()
    if missing:
        raise ValueError("X config is missing header(s): " + ", ".join(sorted(missing)))
    cookie = headers.get("cookie", "")
    if "auth_token=" not in cookie or "ct0=" not in cookie:
        raise ValueError("X cookies must include auth_token and ct0 (sign in to x.com first)")
    variables = config.get("variables") or {}
    if not isinstance(variables, dict):
        raise ValueError("X config variables must be an object")
    return {
        "method": str(config.get("method") or "GET").upper(),
        "url": url,
        "params": {str(k): str(v) for k, v in (config.get("params") or {}).items()},
        "body": config.get("body") if isinstance(config.get("body"), dict) else None,
        "variables": variables,
        "headers": headers,
    }


def _x_iso(stamp: datetime) -> str:
    return stamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def prepare_x_request(config: dict, now: datetime) -> tuple[str, str, dict, bytes | None]:
    method = config["method"]
    variables = dict(config["variables"])
    # Always query a rolling 56-day window so the summary can compute a
    # 28-day current period plus the preceding 28-day comparison period.
    start = _x_iso(now - timedelta(days=X_PERIOD_DAYS * 2))
    end = _x_iso(now)
    variables["from_time"] = start
    variables["to_time"] = end
    if "start_time" in variables:
        variables["start_time"] = start
    if "end_time" in variables:
        variables["end_time"] = end
    variables.pop("cursor", None)

    headers = dict(config["headers"])
    headers.setdefault("accept", "application/json")

    if method == "POST":
        body_obj = dict(config.get("body") or {})
        body_obj["variables"] = variables
        return config["url"], "POST", headers, json.dumps(body_obj, separators=(",", ":")).encode("utf-8")

    params = dict(config.get("params") or {})
    params["variables"] = json.dumps(variables, separators=(",", ":"))
    return config["url"] + "?" + urllib.parse.urlencode(params), "GET", headers, None


def _locate_tweets_results(node):
    if isinstance(node, dict):
        if isinstance(node.get("tweets_results"), list):
            return node["tweets_results"]
        for value in node.values():
            found = _locate_tweets_results(value)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _locate_tweets_results(value)
            if found is not None:
                return found
    return None


def _parse_tweet_date(value) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    try:
        dt = datetime.strptime(text, "%a %b %d %H:%M:%S %z %Y")
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    except ValueError:
        pass
    # The 2026 contentPageQuery schema exposes epoch milliseconds in details.
    try:
        return datetime.fromtimestamp(float(value) / 1000, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def parse_x_posts(payload: dict) -> list[dict]:
    """Extract rows from current contentPageQuery or legacy analytics responses."""
    entries = _locate_tweets_results(payload) or []
    rows: dict[str, dict] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        result = entry.get("result") if isinstance(entry.get("result"), dict) else entry
        if result.get("__typename") == "TweetWithVisibilityResults" and isinstance(result.get("tweet"), dict):
            result = result["tweet"]
        legacy = result.get("legacy") if isinstance(result.get("legacy"), dict) else {}
        details = result.get("details") if isinstance(result.get("details"), dict) else {}
        if not legacy and not details:
            continue
        created = _parse_tweet_date(legacy.get("created_at") or details.get("created_at_ms"))
        rest_id = str(result.get("rest_id") or legacy.get("id_str") or "")
        if created is None or not rest_id:
            continue

        metrics: dict[str, int] = {}
        for item in result.get("organic_metrics_total") or []:
            if not isinstance(item, dict):
                continue
            key = str(item.get("metric_type") or "").strip().lower()
            try:
                metrics[key] = int(round(float(item.get("metric_value") or 0)))
            except (TypeError, ValueError):
                metrics[key] = 0

        def metric(*names, fallback=0) -> int:
            for name in names:
                if name.lower() in metrics:
                    return metrics[name.lower()]
            return int(fallback or 0)

        like_fallback = int(legacy.get("favorite_count") or 0)
        reply_fallback = int(legacy.get("reply_count") or 0)
        rt_fallback = int(legacy.get("retweet_count") or 0)
        bookmark_fallback = int(legacy.get("bookmark_count") or 0)
        impressions = metric("Impressions")
        engagements = metric(
            "Engagements",
            fallback=like_fallback + reply_fallback + rt_fallback + bookmark_fallback,
        )
        text = str(legacy.get("full_text") or details.get("full_text") or "")
        rows[rest_id] = {
            "id": rest_id,
            "created_at": created,
            "text": text,
            "url": f"https://x.com/i/status/{rest_id}",
            "permalink": f"https://x.com/i/status/{rest_id}",
            "impressions": impressions,
            "engagements": engagements,
            "likes": metric("Likes", fallback=like_fallback),
            "retweets": metric("Retweets", fallback=rt_fallback),
            "replies": metric("Replies", fallback=reply_fallback),
            "bookmarks": metric("Bookmark", "Bookmarks", fallback=bookmark_fallback),
            "shares": metric("Share", "Shares"),
            "follows": metric("Follows"),
            "profile_visits": metric("ProfileVisits"),
            "url_clicks": metric("UrlClicks"),
        }
    return sorted(rows.values(), key=lambda row: row["created_at"], reverse=True)


def _clean_post_text(text: str, limit: int = 160) -> str:
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    cleaned = " ".join(lines) if lines else ""
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) > limit:
        return cleaned[: limit - 1].rstrip() + "…"
    return cleaned


def summarize_x_posts(posts: list[dict], now: datetime, tz) -> dict | None:
    if not posts:
        return None
    now_utc = now.astimezone(timezone.utc)
    current_start = now_utc - timedelta(days=X_PERIOD_DAYS)
    previous_start = now_utc - timedelta(days=X_PERIOD_DAYS * 2)
    current = [
        p for p in posts
        if p.get("created_at") and current_start <= p["created_at"] <= now_utc
    ]
    previous = [
        p for p in posts
        if p.get("created_at") and previous_start <= p["created_at"] < current_start
    ]

    def total(items, metric):
        return sum(int(item.get(metric) or 0) for item in items)

    impressions = total(current, "impressions")
    prev_impressions = total(previous, "impressions")
    engagements = total(current, "engagements")
    prev_engagements = total(previous, "engagements")

    top_post = None
    if current:
        top = max(current, key=lambda p: (int(p.get("impressions") or 0), p.get("created_at") or now_utc))
        top_post = {
            "text": _clean_post_text(top.get("text", "")),
            "url": top.get("url") or "",
            "impressions": int(top.get("impressions") or 0),
            "engagements": int(top.get("engagements") or 0),
        }

    local_today = now.astimezone(tz).date()
    daily_map: dict[str, int] = {}
    for post in current:
        day = post["created_at"].astimezone(tz).date().isoformat()
        daily_map[day] = daily_map.get(day, 0) + int(post.get("impressions") or 0)
    daily = []
    for offset in range(X_PERIOD_DAYS - 1, -1, -1):
        day = (local_today - timedelta(days=offset)).isoformat()
        daily.append({"date": day, "views": daily_map.get(day, 0)})

    return {
        "sample": False,
        "handle": "sambharia",
        "platform": "X",
        "period_days": X_PERIOD_DAYS,
        "posts": len(current),
        "impressions": impressions,
        "engagements": engagements,
        "impressions_delta_pct": _pct_delta(impressions, prev_impressions),
        "engagements_delta_pct": _pct_delta(engagements, prev_engagements),
        "engagement_rate_pct": round(engagements / impressions * 100, 1) if impressions else 0.0,
        "likes": total(current, "likes"),
        "retweets": total(current, "retweets"),
        "replies": total(current, "replies"),
        "bookmarks": total(current, "bookmarks"),
        "top_post": top_post,
        "daily": daily,
    }


def fetch_x_posts(config: dict, now: datetime, opener=None) -> list[dict]:
    url, method, headers, body = prepare_x_request(config, now)
    request = urllib.request.Request(
        url,
        data=body if method == "POST" else None,
        headers=headers,
        method=method,
    )
    try:
        with (opener or urllib.request.urlopen)(request, timeout=30) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise XAuthError(f"x.com rejected the saved session (HTTP {exc.code})") from exc
        if exc.code == 404:
            raise XQueryError(
                "x.com returned HTTP 404 for the copied analytics request "
                "(query id rotated?)"
            ) from exc
        raise AnalyticsError(f"x.com returned HTTP {exc.code}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"network error: {exc.reason}") from exc

    if isinstance(payload, dict) and payload.get("errors"):
        first = payload["errors"][0] if isinstance(payload["errors"], list) and payload["errors"] else {}
        message = first.get("message") if isinstance(first, dict) else str(first)
        if "401" in str(message) or "authorization" in str(message).lower():
            raise XAuthError(f"x.com GraphQL error: {message}")
        raise XQueryError(f"x.com GraphQL error: {message}")
    return parse_x_posts(payload)


def sync_x(
    config_path: Path,
    data_dir: Path,
    now: datetime,
    tz,
    force: bool = False,
    fetcher=None,
) -> bool:
    from sync import (
        atomic_write_json,
        iso_now,
        keep_last_good_or_unconnected,
        load_json,
        unconnected_snapshot,
    )

    if not config_path.is_file():

        log.info("X analytics: not configured (missing %s)", config_path)
        return unconnected_snapshot(
            data_dir,
            "x.json",
            now,
            handle="sambharia",
            platform="X",
            period_days=X_PERIOD_DAYS,
            posts=0,
            impressions=0,
            engagements=0,
            impressions_delta_pct=0,
            engagements_delta_pct=0,
            engagement_rate_pct=0.0,
            likes=0,
            retweets=0,
            replies=0,
            bookmarks=0,
            top_post=None,
            daily=[],
        )
    raw = _load_json(config_path)
    if raw is None:
        log.warning("X analytics: could not read %s; keeping last snapshot", config_path)
        return False
    try:
        config = validate_x_config(raw)
    except ValueError as exc:
        log.warning("X analytics: %s; keeping last snapshot", exc)
        return False

    out_path = data_dir / "x.json"
    if not force and _already_fetched_today(out_path, now, tz):
        log.info("X analytics: already synced today; skipping (use --force-x to refetch)")
        return False

    try:
        fetch = fetcher or (lambda cfg: fetch_x_posts(cfg, now))
        posts = fetch(config)
    except XAuthError as exc:
        log.error(
            "X analytics: STOP - %s. Recopy your x.com analytics request with "
            "scripts/life-sync/save_headers.py x; keeping the last snapshot.",
            exc,
        )
        return False
    except XQueryError as exc:
        log.error(
            "X analytics: STOP - %s. In X Analytics > Content copy the "
            "contentPageQuery request again and rerun save_headers.py x; "
            "keeping the last snapshot.",
            exc,
        )
        return keep_last_good_or_unconnected(data_dir, "x.json", now)
    except Exception as exc:
        log.warning("X analytics: fetch failed (%s); keeping the last snapshot", exc)
        return keep_last_good_or_unconnected(data_dir, "x.json", now)

    payload = summarize_x_posts(posts, now, tz)
    if payload is None:
        log.warning("X analytics: response had no posts; keeping the last snapshot")
        return False
    payload["updated_at"] = iso_now(now)
    existing = load_json(out_path)
    if existing and {k: v for k, v in existing.items() if k != "updated_at"} == {
        k: v for k, v in payload.items() if k != "updated_at"
    }:
        log.info(
            "X analytics: unchanged (%s impressions, %s posts / %sd)",
            f"{payload['impressions']:,}",
            payload["posts"],
            X_PERIOD_DAYS,
        )
        return False

    atomic_write_json(out_path, payload)
    log.info(
        "X analytics: updated -> %s impressions, %s engagements, %s posts / %sd",
        f"{payload['impressions']:,}",
        f"{payload['engagements']:,}",
        payload["posts"],
        X_PERIOD_DAYS,
    )
    return True


# ---------------------------------------------------------------------------
# X CSV fallback (manual export from analytics.x.com)
# ---------------------------------------------------------------------------


def _first_key(row: dict, *names):
    for name in names:
        if name in row and str(row[name]).strip() != "":
            return row[name]
    return ""


def _parse_csv_date(date_text: str, time_text: str, tz) -> datetime | None:
    text = " ".join(part for part in (date_text.strip(), time_text.strip()) if part)
    if not text:
        return None
    formats = (
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%m/%d/%Y %H:%M",
        "%m/%d/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%b %d, %Y %H:%M",
        "%a, %b %d, %Y",
        "%a %b %d %H:%M:%S %z %Y",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%d",
        "%m/%d/%Y",
    )
    for fmt in formats:
        try:
            parsed = datetime.strptime(text, fmt).replace(tzinfo=tz)
            # X's date-only exports are calendar dates, not midnight instants.
            # Preserve the displayed day across the dashboard's 28-day buckets.
            if not time_text.strip():
                return parsed.replace(hour=12).astimezone(timezone.utc)
            return parsed.astimezone(timezone.utc)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=tz)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _csv_int(row: dict, *names) -> int:
    value = _first_key(row, *names)
    try:
        return int(round(float(str(value).replace(",", "").replace("%", "").strip() or 0)))
    except ValueError:
        return 0


def parse_x_csv(path: Path, tz) -> list[dict]:
    posts: dict[str, dict] = {}
    with path.open(newline="", encoding="utf-8-sig") as fh:
        for raw in csv.DictReader(fh):
            row = {str(k).strip().lower(): v for k, v in raw.items() if k}
            created = _parse_csv_date(
                str(_first_key(row, "date", "post date", "time", "post time") or ""),
                str(_first_key(row, "time") if "date" in row or "post date" in row else ""),
                tz,
            )
            if created is None:
                continue
            post_id = str(_first_key(row, "post id", "tweet id", "id", "post link", "permalink") or "").strip()
            if not post_id:
                post_id = f"csv-{created.isoformat()}-{len(posts)}"
            text = str(_first_key(row, "post text", "tweet text", "text", "post") or "")
            link = str(_first_key(row, "post link", "permalink", "link", "url") or "")
            if not link and post_id.isdigit():
                link = f"https://x.com/i/status/{post_id}"
            impressions = _csv_int(row, "impressions")
            likes = _csv_int(row, "likes")
            retweets = _csv_int(row, "retweets", "reposts")
            replies = _csv_int(row, "replies")
            bookmarks = _csv_int(row, "bookmarks", "bookmark")
            engagements = _csv_int(row, "engagements", "engagement") or (
                likes + retweets + replies + bookmarks
            )
            posts[post_id] = {
                "id": post_id,
                "created_at": created,
                "text": text,
                "url": link,
                "impressions": impressions,
                "engagements": engagements,
                "likes": likes,
                "retweets": retweets,
                "replies": replies,
                "bookmarks": bookmarks,
                "shares": _csv_int(row, "shares", "share"),
                "follows": _csv_int(row, "new follows", "follows"),
                "profile_visits": _csv_int(row, "profile visits", "profile clicks"),
                "url_clicks": _csv_int(row, "link clicks", "url clicks"),
            }
    return sorted(posts.values(), key=lambda row: row["created_at"], reverse=True)


def import_x_csv(csv_path: Path, data_dir: Path, now: datetime, tz) -> bool:
    from sync import atomic_write_json, iso_now  # local script import

    try:
        posts = parse_x_csv(csv_path, tz)
    except OSError as exc:
        log.error("X analytics: cannot read CSV %s (%s)", csv_path, exc)
        return False
    payload = summarize_x_posts(posts, now, tz)
    if payload is None:
        log.error("X analytics: no usable rows in %s", csv_path)
        return False
    payload["updated_at"] = iso_now(now)
    atomic_write_json(data_dir / "x.json", payload)
    log.info(
        "X analytics: imported CSV -> %s impressions, %s posts / %sd",
        f"{payload['impressions']:,}",
        payload["posts"],
        X_PERIOD_DAYS,
    )
    return True

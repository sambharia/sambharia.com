#!/usr/bin/env python3
"""Local hourly sync for the public /life dashboard.

Pulls personal sources on the user's own Mac and writes *aggregated* JSON
snapshots into `_data/life/`. Credentials never enter the repository: they
live in `~/.config/life-sync/` (mode 600).

Sources handled here:
  * Reading   - Apple Books local SQLite database (read-only).
  * Listening - YouTube Music account history via ytmusicapi (optional).
  * Lifting   - Hevy web API (optional), or a manual CSV import fallback.
  * X         - x.com Premium analytics GraphQL replay (optional).
  * Site      - sambharia.com GA4 Data API via a service account (optional).
  * Weather   - Open-Meteo current conditions (no key; private city centre).

Fitness comes from an iPhone Shortcut via GitHub repository_dispatch
(scripts/life-sync/update_health.py); Location is manual and city-level only.
Shipping uses public GitHub events plus a public contribution graph cached once
per day.

Usage:
    python3 scripts/life-sync/sync.py --repo . [--push]
    python3 scripts/life-sync/sync.py --import-hevy-csv ~/Downloads/hevy.csv
    python3 scripts/life-sync/sync.py --import-x-csv ~/Downloads/x_analytics.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import analytics_sync
import media_sync

DEFAULT_TZ = "Asia/Kolkata"
APPLE_EPOCH_OFFSET = 978307200  # 2001-01-01 UTC in Unix seconds
DAY_LABELS = ["M", "T", "W", "T", "F", "S", "S"]
HEVY_API = "https://api.hevyapp.com/workouts_sync_batch"
HEVY_HEADERS = {
    "x-api-key": "shelobs_hevy_web",
    "hevy-platform": "web",
    "accept": "application/json",
    "content-type": "application/json",
}
MAX_HEVY_PAGES = 50
MAX_HEVY_DURATION_MIN = 180
MAX_REPS = 30
MAX_WEIGHT_KG = 500.0

log = logging.getLogger("life-sync")


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------


def resolve_tz(name: str | None):
    try:
        return ZoneInfo(name or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return datetime.now().astimezone().tzinfo


def iso_now(now: datetime) -> str:
    return now.isoformat(timespec="seconds")


def atomic_write_json(path: Path, payload: dict) -> None:
    """Write JSON atomically so a crash can never leave a half-written page."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_json(path: Path) -> dict | None:
    try:
        with path.open(encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def without_timestamp(payload: dict) -> dict:
    return {k: v for k, v in payload.items() if k != "updated_at"}


def write_if_changed(path: Path, payload: dict, now: datetime) -> bool:
    """Write when everything except `updated_at` differs from the current file."""
    existing = load_json(path)
    if existing is not None and without_timestamp(existing) == without_timestamp(payload):
        return False
    out = dict(payload)
    out["updated_at"] = iso_now(now)
    atomic_write_json(path, out)
    return True


def chmod_private(path: Path) -> None:
    try:
        if path.exists():
            os.chmod(path, 0o600)
    except OSError:
        pass


def parse_number(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def nice_weight(weight_kg: float):
    rounded = round(float(weight_kg), 1)
    return int(rounded) if rounded == int(rounded) else rounded


# ---------------------------------------------------------------------------
# Reading - Apple Books local database (read-only)
# ---------------------------------------------------------------------------


def find_books_db(home: Path | None = None) -> Path | None:
    base = (
        (home or Path.home())
        / "Library/Containers/com.apple.iBooksX/Data/Documents/BKLibrary"
    )
    candidates = []
    for path in base.glob("BKLibrary-*.sqlite"):
        if path.is_file():
            try:
                candidates.append((path.stat().st_mtime, path))
            except OSError:
                continue
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _apple_dt(value, tz) -> datetime | None:
    seconds = parse_number(value)
    if seconds is None or seconds <= 0:
        return None
    try:
        return datetime.fromtimestamp(seconds + APPLE_EPOCH_OFFSET, tz=tz)
    except (OverflowError, OSError, ValueError):
        return None


def read_books_rows(db_path: Path, tz) -> list[dict]:
    """Read book progress rows without ever writing to the Books database."""
    uri = db_path.resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=5)
    try:
        con.row_factory = sqlite3.Row
        cols = {
            row["name"]
            for row in con.execute("PRAGMA table_info(ZBKLIBRARYASSET)").fetchall()
        }
        if "ZTITLE" not in cols:
            return []

        def col(name: str) -> str:
            return name if name in cols else "NULL"

        query = f"""
            SELECT ZTITLE AS title, {col('ZAUTHOR')} AS author,
                   {col('ZREADINGPROGRESS')} AS progress,
                   {col('ZLASTOPENDATE')} AS last_opened,
                   {col('ZDATEFINISHED')} AS finished_at,
                   {col('ZISFINISHED')} AS is_finished,
                   {col('ZPAGECOUNT')} AS pages,
                   {col('ZPATH')} AS path,
                   {col('ZISHIDDEN')} AS hidden,
                   {col('ZISSAMPLE')} AS sample
            FROM ZBKLIBRARYASSET
            WHERE ZTITLE IS NOT NULL AND TRIM(ZTITLE) != ''
        """
        rows = []
        for raw in con.execute(query).fetchall():
            if (raw["hidden"] or 0) == 1 or (raw["sample"] or 0) == 1:
                continue
            progress = parse_number(raw["progress"]) or 0.0
            progress = min(max(progress, 0.0), 1.0)
            finished = raw["is_finished"] == 1 or progress >= 0.99
            pages = int(parse_number(raw["pages"]) or 0)
            rows.append(
                {
                    "title": " ".join(str(raw["title"]).split()),
                    "author": " ".join(str(raw["author"] or "").split()),
                    "progress": progress,
                    "last_opened": _apple_dt(raw["last_opened"], tz),
                    "finished_at": _apple_dt(raw["finished_at"], tz)
                    or _apple_dt(raw["last_opened"], tz),
                    "finished": finished,
                    "pages": pages if pages > 0 else 0,
                    "path": str(raw["path"] or ""),
                }
            )
        return rows
    finally:
        con.close()


def summarize_reading(rows: list[dict], now: datetime, tz) -> dict | None:
    dated = [row for row in rows if row.get("last_opened") is not None]
    if not dated:
        return None
    dated.sort(key=lambda row: row["last_opened"], reverse=True)

    current = next(
        (row for row in dated if 0 < row["progress"] < 0.99),
        dated[0],
    )
    pages = current.get("pages") or 0
    progress = current["progress"]
    total_pages = pages if pages > 0 else None
    if total_pages:
        if progress >= 0.99:
            current_page = total_pages
        elif progress > 0:
            current_page = min(total_pages, max(1, round(progress * total_pages)))
        else:
            current_page = None
    else:
        current_page = None

    local_now = now.astimezone(tz)
    finished_this_year = 0
    for row in dated:
        if not row.get("finished"):
            continue
        stamp = row.get("finished_at") or row["last_opened"]
        if stamp.astimezone(tz).year == local_now.year:
            finished_this_year += 1

    return {
        "sample": False,
        "title": current["title"],
        "author": current["author"] or "Unknown author",
        "progress_pct": round(progress * 100, 1),
        "current_page": current_page,
        "total_pages": total_pages,
        "books_finished_year": finished_this_year,
        "last_opened": current["last_opened"].astimezone(tz).date().isoformat(),
    }


def sync_reading(
    data_dir: Path,
    now: datetime,
    tz,
    db_path: Path | None = None,
    repo: Path | None = None,
) -> list[Path]:
    db = db_path or find_books_db()
    if db is None:
        log.warning("Reading: Apple Books database not found; keeping last snapshot")
        return []
    try:
        rows = read_books_rows(db, tz)
    except sqlite3.Error as exc:
        log.warning("Reading: could not read Apple Books database (%s); keeping last snapshot", exc)
        return []
    payload = summarize_reading(rows, now, tz)
    if payload is None:
        log.warning("Reading: no Apple Books entries with an open date; keeping last snapshot")
        return []
    changed_paths: list[Path] = []
    if repo is not None:
        if media_sync.sync_reading_cover(rows, payload, repo):
            cover_url = payload.get("cover_url")
            if isinstance(cover_url, str) and cover_url.startswith("/assets/images/life/"):
                changed_paths.append(repo / cover_url.lstrip("/"))
    changed = write_if_changed(data_dir / "reading.json", payload, now)
    if changed:
        changed_paths.insert(0, data_dir / "reading.json")
        log.info("Reading: updated -> %s (%.1f%%)", payload["title"], payload["progress_pct"])
    else:
        log.info("Reading: unchanged (%s, %.1f%%)", payload["title"], payload["progress_pct"])
    return changed_paths


# ---------------------------------------------------------------------------
# Listening - YouTube Music account history (ytmusicapi, optional)
# ---------------------------------------------------------------------------


class ListeningAuthError(RuntimeError):
    """Raised when the copied YouTube Music browser headers are rejected."""


def load_ytmusic_headers(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("YouTube Music headers must be a JSON object")
    headers = {str(k).lower(): str(v) for k, v in data.items() if isinstance(v, str)}
    if not headers.get("authorization") or not headers.get("cookie"):
        raise ValueError(
            "YouTube Music headers need both `authorization` and `cookie` "
            "(see docs/LIFE_SETUP.md)"
        )
    if "x-goog-authuser" not in headers:
        headers["x-goog-authuser"] = "0"
    chmod_private(path)
    return headers


def format_duration(seconds) -> str | None:
    value = parse_number(seconds)
    if value is None or value <= 0:
        return None
    total = int(round(value))
    return f"{total // 60}:{total % 60:02d}"


def _art_url(item: dict) -> str:
    thumbnails = item.get("thumbnails")
    if isinstance(thumbnails, list):
        urls = [t.get("url") for t in thumbnails if isinstance(t, dict) and t.get("url")]
        if urls:
            return str(urls[-1])
    return ""


def _normalize_track(item: dict) -> dict | None:
    if not isinstance(item, dict):
        return None
    title = str(item.get("title") or "").strip()
    video_id = item.get("videoId") or item.get("video_id")
    if not title or not video_id:
        return None
    artists = item.get("artists")
    if isinstance(artists, list):
        artist = ", ".join(
            str(a.get("name")).strip()
            for a in artists
            if isinstance(a, dict) and a.get("name")
        )
    else:
        artist = str(item.get("artist") or "").strip()
    album = item.get("album")
    album_name = album.get("name") if isinstance(album, dict) else album
    duration_seconds = parse_number(item.get("duration_seconds"))
    if duration_seconds is None and item.get("duration"):
        duration_seconds = parse_number(item.get("duration"))
    return {
        "video_id": str(video_id),
        "title": title,
        "artist": artist or "Unknown artist",
        "album": str(album_name or "").strip(),
        "duration": str(item.get("duration") or "") if item.get("duration") else format_duration(duration_seconds) or "",
        "duration_seconds": int(duration_seconds) if duration_seconds else None,
        "url": f"https://music.youtube.com/watch?v={video_id}",
        "art_url": _art_url(item),
    }


def summarize_listening(history) -> dict | None:
    if not isinstance(history, list):
        return None
    tracks = []
    seen = set()
    for item in history:
        track = _normalize_track(item)
        if track is None:
            continue
        key = track["video_id"]
        if key in seen:
            continue
        seen.add(key)
        tracks.append(track)
        if len(tracks) >= 5:
            break
    if not tracks:
        return None

    current = tracks[0]
    recent = [
        {
            "title": t["title"],
            "artist": t["artist"],
            "duration": t["duration"] or "",
            "url": t["url"],
            "art_url": t["art_url"],
        }
        for t in tracks[1:]
    ]
    return {
        "sample": False,
        "source": "private_history",
        "history_kind": "recent",
        "is_playing": False,
        "title": current["title"],
        "artist": current["artist"],
        "album": current["album"],
        "duration": current["duration"],
        "duration_seconds": current["duration_seconds"],
        "url": current["url"],
        "art_url": current["art_url"],
        "recent": recent,
    }


def _default_ytmusic_client(headers: dict):
    from ytmusicapi import YTMusic  # imported lazily; optional dependency

    return YTMusic(headers)


def sync_listening(
    headers_path: Path,
    data_dir: Path,
    now: datetime,
    client_factory=None,
) -> bool:
    if not headers_path.is_file():
        log.info("Listening: not configured (missing %s)", headers_path)
        return False
    try:
        headers = load_ytmusic_headers(headers_path)
    except ValueError as exc:
        log.warning("Listening: %s; keeping last snapshot", exc)
        return False

    try:
        factory = client_factory or _default_ytmusic_client
        client = factory(headers)
        history = client.get_history()
    except Exception as exc:  # ytmusicapi raises several custom error types
        text = str(exc)
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status in (401, 403) or "HTTP 401" in text or "HTTP 403" in text or "Unauthorized" in text:
            log.error(
                "Listening: STOP - YouTube Music rejected the saved headers (%s). "
                "Recopy them per docs/LIFE_SETUP.md; keeping the last snapshot.",
                text.splitlines()[0][:160] if text else type(exc).__name__,
            )
        else:
            log.warning(
                "Listening: request failed (%s); keeping the last snapshot",
                text.splitlines()[0][:160] if text else type(exc).__name__,
            )
        return False

    payload = summarize_listening(history)
    if payload is None:
        log.warning("Listening: history was empty or unreadable; keeping the last snapshot")
        return False
    changed = write_if_changed(data_dir / "music.json", payload, now)
    if changed:
        log.info("Listening: updated -> %s - %s", payload["title"], payload["artist"])
    else:
        log.info("Listening: unchanged (%s - %s)", payload["title"], payload["artist"])
    return changed


# ---------------------------------------------------------------------------
# Lifting - Hevy (web API or CSV import)
# ---------------------------------------------------------------------------


class HevyAuthError(RuntimeError):
    """Raised when the saved Hevy bearer token is rejected."""


def load_hevy_token(path: Path) -> str:
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        raise ValueError("Hevy token file is empty")
    if raw.startswith("{"):
        data = json.loads(raw)
        raw = str(
            data.get("authorization")
            or data.get("access_token")
            or data.get("token")
            or ""
        ).strip()
    elif raw.lower().startswith("authorization:"):
        raw = raw.split(":", 1)[1].strip()
    if not raw:
        raise ValueError("Hevy token file has no token")
    if not raw.lower().startswith("bearer "):
        raw = "Bearer " + raw
    chmod_private(path)
    return raw


def fetch_hevy_workouts(token: str, opener=None) -> list[dict]:
    """Fetch the full workout history with the delta-sync batch endpoint."""
    open_url = opener or urllib.request.urlopen
    headers = dict(HEVY_HEADERS)
    headers["authorization"] = token
    known: dict[str, str] = {}
    workouts: dict[str, dict] = {}

    for _ in range(MAX_HEVY_PAGES):
        request = urllib.request.Request(
            HEVY_API,
            data=json.dumps(known).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with open_url(request, timeout=30) as response:
                data = json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise HevyAuthError(
                    f"Hevy rejected the saved token (HTTP {exc.code})"
                ) from exc
            raise
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Hevy request failed: {exc.reason}") from exc

        updated = data.get("updated") or []
        if not isinstance(updated, list):
            raise RuntimeError("Hevy returned an unexpected payload")
        new_items = 0
        for workout in updated:
            if isinstance(workout, dict) and workout.get("id"):
                if workout["id"] not in workouts:
                    new_items += 1
                workouts[workout["id"]] = workout

        has_more = bool(data.get("isMore", data.get("is_more", False)))
        if not has_more or new_items == 0:
            break
        known = {
            wid: str(w.get("updated_at") or "")
            for wid, w in workouts.items()
        }

    return list(workouts.values())


def _workout_epoch(value) -> float | None:
    number = parse_number(value)
    if number is not None:
        return number
    if isinstance(value, str):
        text = value.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=ZoneInfo("UTC"))
            return dt.timestamp()
        except ValueError:
            return None
    return None


def _valid_set(weight, reps) -> tuple[float, int] | None:
    w = parse_number(weight)
    r = parse_number(reps)
    if w is None or r is None:
        return None
    if not (0 < w <= MAX_WEIGHT_KG) or not (0 < r <= MAX_REPS):
        return None
    return w, int(round(r))


def _epley_1rm(weight: float, reps: int) -> float:
    return weight if reps <= 1 else weight * (1 + reps / 30.0)


def summarize_workouts(
    workouts: list[dict],
    now: datetime,
    tz,
    sessions_target: int = 5,
) -> dict | None:
    """Reduce Hevy workouts (API or CSV-shaped) to the public card snapshot."""
    parsed = []
    best = None  # (e1rm, weight, reps, exercise)

    for workout in workouts:
        if not isinstance(workout, dict):
            continue
        start_epoch = _workout_epoch(workout.get("start_time"))
        if start_epoch is None:
            continue
        end_epoch = _workout_epoch(workout.get("end_time"))
        start_dt = datetime.fromtimestamp(start_epoch, tz=tz)
        volume = 0.0
        exercises = workout.get("exercises") or []
        exercise_count = 0

        for exercise in exercises:
            if not isinstance(exercise, dict):
                continue
            title = str(exercise.get("title") or exercise.get("exercise_title") or "Exercise").strip()
            sets = exercise.get("sets") or []
            usable = 0
            for item in sets:
                if not isinstance(item, dict):
                    continue
                indicator = item.get("indicator", item.get("type", item.get("set_type", "normal")))
                if str(indicator or "normal").strip().lower() != "normal":
                    continue
                weight_value = item.get("weight_kg")
                if weight_value in (None, "") and item.get("weight_lbs") not in (None, ""):
                    lbs = parse_number(item.get("weight_lbs"))
                    weight_value = lbs / 2.2046226218 if lbs is not None else None
                valid = _valid_set(weight_value, item.get("reps"))
                if valid is None:
                    continue
                weight, reps = valid
                if not title or title == "Rest Timer":
                    continue
                usable += 1
                volume += weight * reps
                score = _epley_1rm(weight, reps)
                if best is None or score > best[0] + 0.001 or (
                    abs(score - best[0]) <= 0.001 and weight > best[1]
                ):
                    best = (score, weight, reps, title)
            if usable:
                exercise_count += 1

        parsed.append(
            {
                "start": start_dt,
                "end_epoch": end_epoch,
                "start_epoch": start_epoch,
                "name": str(workout.get("name") or workout.get("title") or "Workout").strip()
                or "Workout",
                "volume": volume,
                "exercises": exercise_count,
            }
        )

    if not parsed:
        return None

    local_now = now.astimezone(tz)
    today = local_now.date()
    week_start = today - timedelta(days=today.weekday())
    week_dates = [week_start + timedelta(days=i) for i in range(7)]
    prev_start = week_start - timedelta(days=7)
    next_start = week_start + timedelta(days=7)

    daily = {d: 0.0 for d in week_dates}
    sessions_week = 0
    volume_week = 0.0
    volume_prev = 0.0
    before_prev = False
    for item in parsed:
        d = item["start"].astimezone(tz).date()
        if week_start <= d < next_start:
            daily[d] += item["volume"]
            volume_week += item["volume"]
            sessions_week += 1
        elif prev_start <= d < week_start:
            volume_prev += item["volume"]
        elif d < prev_start:
            before_prev = True
        else:
            # Future-dated workouts: ignore rather than distort the snapshot.
            continue

    delta = 0
    if volume_prev > 0:
        delta = round((volume_week - volume_prev) / volume_prev * 100)

    if best is None:
        personal_best = {"exercise": None, "weight_kg": 0, "reps": 0}
    else:
        _, weight, reps, title = best
        personal_best = {
            "exercise": title,
            "weight_kg": nice_weight(weight),
            "reps": reps,
        }

    last = max(parsed, key=lambda item: item["start"])
    duration = 0
    if last["end_epoch"] is not None:
        duration = round(max(0.0, last["end_epoch"] - last["start_epoch"]) / 60)
        duration = min(duration, MAX_HEVY_DURATION_MIN)

    return {
        "sample": False,
        "volume_week_kg": int(round(volume_week)),
        "sessions_week": sessions_week,
        "sessions_target": int(sessions_target),
        "volume_delta_pct": delta,
        "personal_best": personal_best,
        "last_workout": {
            "name": last["name"],
            "date": last["start"].astimezone(tz).strftime("%b %-d"),
            "duration_min": duration,
            "exercises": last["exercises"],
            "volume_kg": int(round(last["volume"])),
        },
        "today_index": today.weekday(),
        "week": [
            {
                "day": DAY_LABELS[i],
                "value": int(round(daily[d])),
            }
            for i, d in enumerate(week_dates)
        ],
    }


def _parse_csv_datetime(text: str, tz) -> datetime | None:
    text = " ".join(str(text or "").strip().split())
    if not text:
        return None
    formats = (
        "%d %b %Y, %H:%M",
        "%d %b %Y, %H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M",
    )
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=tz)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=tz)
    except ValueError:
        return None


def parse_hevy_csv(path: Path, tz) -> list[dict]:
    """Convert a Hevy CSV export into workout-shaped dicts for summarize_workouts."""
    workouts: dict[tuple, dict] = {}
    with path.open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            title = str(row.get("title") or row.get("name") or "Workout").strip()
            start_raw = row.get("start_time") or ""
            start = _parse_csv_datetime(start_raw, tz)
            if start is None:
                continue
            end_raw = row.get("end_time") or ""
            end = _parse_csv_datetime(end_raw, tz)
            duration = parse_number(row.get("duration_seconds"))
            if end is None and duration is not None:
                end = start + timedelta(seconds=duration)
            key = (title, start_raw, end_raw)
            workout = workouts.setdefault(
                key,
                {
                    "name": title,
                    "start_time": start.timestamp(),
                    "end_time": end.timestamp() if end else start.timestamp(),
                    "exercises": {},
                },
            )
            exercise_title = str(
                row.get("exercise_title") or row.get("exercise") or ""
            ).strip()
            if not exercise_title:
                continue
            exercise = workout["exercises"].setdefault(
                exercise_title, {"title": exercise_title, "sets": []}
            )
            weight = row.get("weight_kg")
            if weight in (None, "") and row.get("weight_lbs") not in (None, ""):
                lbs = parse_number(row.get("weight_lbs"))
                weight = lbs / 2.2046226218 if lbs is not None else None
            exercise["sets"].append(
                {
                    "indicator": row.get("set_type") or "normal",
                    "weight_kg": weight,
                    "reps": row.get("reps"),
                }
            )
    return [
        {
            "name": w["name"],
            "start_time": w["start_time"],
            "end_time": w["end_time"],
            "exercises": list(w["exercises"].values()),
        }
        for w in workouts.values()
    ]


def import_hevy_csv(csv_path: Path, data_dir: Path, now: datetime, tz, sessions_target: int = 5) -> bool:
    try:
        workouts = parse_hevy_csv(csv_path, tz)
    except OSError as exc:
        log.error("Lifting: cannot read CSV %s (%s)", csv_path, exc)
        return False
    payload = summarize_workouts(workouts, now, tz, sessions_target)
    if payload is None:
        log.error("Lifting: no usable rows found in %s", csv_path)
        return False
    atomic_write_json(data_dir / "lifting.json", {**payload, "updated_at": iso_now(now)})
    log.info(
        "Lifting: imported CSV -> %s kg this week, %s sessions",
        f"{payload['volume_week_kg']:,}",
        payload["sessions_week"],
    )
    return True


def sync_hevy(
    token_path: Path,
    data_dir: Path,
    now: datetime,
    tz,
    sessions_target: int = 5,
    force: bool = False,
    fetcher=None,
) -> bool:
    if not token_path.is_file():
        log.info("Lifting: not configured (missing %s)", token_path)
        return False
    try:
        token = load_hevy_token(token_path)
    except (OSError, ValueError) as exc:
        log.warning("Lifting: %s; keeping last snapshot", exc)
        return False

    existing = load_json(data_dir / "lifting.json")
    today = now.astimezone(tz).date().isoformat()
    if (
        not force
        and existing
        and existing.get("sample") is False
        and str(existing.get("updated_at") or "")[:10] == today
    ):
        log.info("Lifting: already synced today; skipping (use --force-hevy to refetch)")
        return False

    try:
        fetch = fetcher or (lambda tok: fetch_hevy_workouts(tok))
        workouts = fetch(token)
    except HevyAuthError as exc:
        log.error(
            "Lifting: STOP - %s. Recopy the token per docs/LIFE_SETUP.md; keeping the last snapshot.",
            exc,
        )
        return False
    except Exception as exc:
        log.warning("Lifting: fetch failed (%s); keeping the last snapshot", exc)
        return False

    payload = summarize_workouts(workouts, now, tz, sessions_target)
    if payload is None:
        log.warning("Lifting: no workouts returned; keeping the last snapshot")
        return False
    atomic_write_json(data_dir / "lifting.json", {**payload, "updated_at": iso_now(now)})
    log.info(
        "Lifting: updated -> %s kg this week, %s sessions",
        f"{payload['volume_week_kg']:,}",
        payload["sessions_week"],
    )
    return True


# ---------------------------------------------------------------------------
# Weather - Open-Meteo (private city-centre configuration)
# ---------------------------------------------------------------------------


OPEN_METEO_ENDPOINT = "https://api.open-meteo.com/v1/forecast"
WEATHER_CURRENT_FIELDS = (
    "temperature_2m",
    "apparent_temperature",
    "relative_humidity_2m",
    "precipitation",
    "weather_code",
    "is_day",
    "wind_speed_10m",
)
WEATHER_CONDITIONS = {
    0: "Clear sky",
    1: "Mostly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Rime fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Heavy drizzle",
    56: "Freezing drizzle",
    57: "Freezing drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    66: "Freezing rain",
    67: "Freezing rain",
    71: "Light snow",
    73: "Snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Light showers",
    81: "Rain showers",
    82: "Heavy showers",
    85: "Snow showers",
    86: "Snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Thunderstorm with hail",
}


def summarize_weather(data: dict, observed_tz) -> dict | None:
    if not isinstance(data, dict) or not isinstance(data.get("current"), dict):
        return None
    current = data["current"]
    temperature = parse_number(current.get("temperature_2m"))
    feels_like = parse_number(current.get("apparent_temperature"))
    humidity = parse_number(current.get("relative_humidity_2m"))
    precipitation = parse_number(current.get("precipitation"))
    wind = parse_number(current.get("wind_speed_10m"))
    if any(value is None for value in (temperature, feels_like, humidity, precipitation, wind)):
        return None
    code = parse_number(current.get("weather_code"))
    code = int(code) if code is not None else -1
    if code not in WEATHER_CONDITIONS:
        return None
    observed_at = str(current.get("time") or "")
    try:
        observed_dt = datetime.fromisoformat(observed_at)
    except ValueError:
        return None
    if observed_dt.tzinfo is None:
        observed_dt = observed_dt.replace(tzinfo=observed_tz)
    is_day = current.get("is_day")
    if is_day not in (0, 1):
        return None
    return {
        "sample": False,
        "source": "open_meteo",
        "temperature_c": int(round(temperature)),
        "feels_like_c": int(round(feels_like)),
        "humidity_pct": int(round(humidity)),
        "precipitation_mm": round(max(0.0, precipitation), 1),
        "wind_kph": int(round(wind)),
        "weather_code": code,
        "condition": WEATHER_CONDITIONS[code],
        "is_day": bool(is_day),
        "observed_at": observed_dt.isoformat(timespec="minutes"),
    }


def sync_weather(
    config: dict, data_dir: Path, now: datetime, opener=None, force: bool = False
) -> bool:
    weather_config = config.get("weather")
    if not isinstance(weather_config, dict):
        log.info("Weather: not configured; keeping last snapshot")
        return False
    existing = load_json(data_dir / "weather.json")
    if not force and existing and existing.get("sample") is False:
        try:
            updated_at = datetime.fromisoformat(str(existing.get("updated_at") or ""))
            age = now - updated_at
            fresh = timedelta(0) <= age < timedelta(hours=1)
        except (TypeError, ValueError):
            fresh = False
        if fresh:
            log.info("Weather: hourly cache is fresh; skipping")
            return False
    latitude = parse_number(weather_config.get("latitude"))
    longitude = parse_number(weather_config.get("longitude"))
    city_label = str(weather_config.get("city_label") or "").strip()
    if not city_label or latitude is None or longitude is None or not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        log.info("Weather: not configured with a valid city centre; keeping last snapshot")
        return False
    query = urllib.parse.urlencode({
        "latitude": latitude,
        "longitude": longitude,
        "current": ",".join(WEATHER_CURRENT_FIELDS),
        "timezone": "auto",
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
    })
    request = urllib.request.Request(
        OPEN_METEO_ENDPOINT + "?" + query,
        headers={"Accept": "application/json", "User-Agent": "sambharia-life-sync/1.0"},
    )
    try:
        open_url = opener or urllib.request.urlopen
        with open_url(request, timeout=30) as response:
            data = json.load(response)
        observed_tz = resolve_tz(data.get("timezone") if isinstance(data, dict) else None)
        payload = summarize_weather(data, observed_tz)
        if payload is None:
            raise ValueError("unexpected current conditions response")
    except Exception as exc:
        log.warning(
            "Weather: fetch failed (%s); keeping last snapshot",
            type(exc).__name__,
        )
        return False
    changed = write_if_changed(data_dir / "weather.json", payload, now)
    if changed:
        log.info("Weather: current conditions updated")
    else:
        log.info("Weather: unchanged")
    return changed


# ---------------------------------------------------------------------------
# Main / git integration
# ---------------------------------------------------------------------------


# Paths that life-sync is allowed to stage, commit, and push automatically.
# Code, docs, configuration, and manually curated data/assets stay PR-only.
SYNC_OWNED_DATA_FILES = frozenset(
    {
        "reading.json",
        "music.json",
        "lifting.json",
        "site.json",
        "x.json",
        "contributions.json",
        "weather.json",
    }
)
SYNC_OWNED_ASSET_PATTERN = re.compile(
    r"assets/images/life/book-cover\.(?:jpg|jpeg|png|webp)"
)


class UnsafePathError(ValueError):
    """Raised when a path is not allowed in an automated sync commit."""


def is_sync_owned_path(rel_path: str) -> bool:
    """True only for sync-generated dashboard data/assets (repo-relative)."""
    if not rel_path or rel_path.startswith("/") or "\\" in rel_path:
        return False
    parts = rel_path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return False
    if (
        len(parts) == 3
        and parts[0] == "_data"
        and parts[1] == "life"
        and parts[2] in SYNC_OWNED_DATA_FILES
    ):
        return True
    return bool(SYNC_OWNED_ASSET_PATTERN.fullmatch(rel_path))


def _validate_sync_owned_path(repo_root: Path, path: Path) -> str:
    raw = Path(path)
    if ".." in raw.parts:
        raise UnsafePathError(f"refusing path with parent traversal: {raw}")
    candidate = raw if raw.is_absolute() else repo_root / raw
    # Resolve the directory portion so symlinked temp roots still compare cleanly,
    # but keep the final component unresolved so symlink files are detected below.
    current = candidate.parent.resolve() / candidate.name
    try:
        rel = current.relative_to(repo_root)
    except ValueError as exc:
        raise UnsafePathError(f"refusing path outside repo: {raw}") from exc
    if not rel.parts or any(part in ("", ".", "..") for part in rel.parts):
        raise UnsafePathError(f"refusing unsafe path: {raw}")
    probe = repo_root
    for part in rel.parts:
        probe = probe / part
        if probe.is_symlink():
            raise UnsafePathError(f"refusing symlinked path: {rel.as_posix()}")
    rel_text = rel.as_posix()
    if not is_sync_owned_path(rel_text):
        raise UnsafePathError(f"refusing non-sync path: {rel_text}")
    if not current.is_file():
        raise UnsafePathError(f"refusing missing or non-file path: {rel_text}")
    return rel_text


def sync_owned_paths(repo: Path, paths: list[Path]) -> list[str]:
    """Validate every path before any git command runs; raise on unsafe input."""
    repo_root = Path(repo).resolve()
    rel: list[str] = []
    for path in paths:
        rel_path = _validate_sync_owned_path(repo_root, Path(path))
        if rel_path not in rel:
            rel.append(rel_path)
    return rel


def git_commit_and_push(repo: Path, paths: list[Path], runner=None) -> bool:
    repo_root = Path(repo).resolve()
    rel = sync_owned_paths(repo_root, paths)
    if not rel:
        return False
    run = runner or subprocess.run
    git = ["git", "-C", str(repo_root), "--literal-pathspecs"]
    run([*git, "add", "--", *rel], check=True)
    diff = run([*git, "diff", "--cached", "--quiet", "--", *rel])
    if diff.returncode == 0:
        return False
    run(
        [
            *git,
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-m",
            "Sync life dashboard data",
            "--",
            *rel,
        ],
        check=True,
    )
    committed = run(
        [
            *git,
            "diff-tree",
            "--root",
            "--no-commit-id",
            "--name-only",
            "-r",
            "HEAD",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    committed_files = [
        line.strip() for line in (committed.stdout or "").splitlines() if line.strip()
    ]
    unsafe = sorted(p for p in committed_files if not is_sync_owned_path(p))
    if unsafe:
        raise UnsafePathError(
            "refusing to push commit with non-sync paths: " + ", ".join(unsafe)
        )
    push = run(["git", "-C", str(repo_root), "push"], check=False)
    if push.returncode != 0:
        log.error("git push failed (exit %s); changes remain committed locally", push.returncode)
        return False
    log.info("Pushed dashboard data update to origin")
    return True


def load_config(config_dir: Path) -> dict:
    data = load_json(config_dir / "config.json") or {}
    return data if isinstance(data, dict) else {}


def main(argv=None) -> int:
    repo_default = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Sync personal life dashboard sources")
    parser.add_argument("--repo", default=os.environ.get("LIFE_REPO_DIR") or str(repo_default))
    parser.add_argument(
        "--config-dir",
        default=os.environ.get("LIFE_SYNC_CONFIG_DIR") or str(Path.home() / ".config/life-sync"),
    )
    parser.add_argument("--push", dest="push", action="store_true", default=None)
    parser.add_argument("--no-push", dest="push", action="store_false")
    parser.add_argument("--force-hevy", action="store_true")
    parser.add_argument("--force-x", action="store_true")
    parser.add_argument("--force-site", action="store_true")
    parser.add_argument("--force-weather", action="store_true")
    parser.add_argument("--skip-reading", action="store_true")
    parser.add_argument("--skip-listening", action="store_true")
    parser.add_argument("--skip-shipping", action="store_true")
    parser.add_argument("--force-shipping", action="store_true")
    parser.add_argument("--skip-hevy", action="store_true")
    parser.add_argument("--skip-x", action="store_true")
    parser.add_argument("--skip-site", action="store_true")
    parser.add_argument("--skip-weather", action="store_true")
    parser.add_argument(
        "--import-hevy-csv",
        help="Import a Hevy CSV export instead of calling the Hevy API, then exit",
    )
    parser.add_argument(
        "--import-x-csv",
        help="Import an X analytics CSV export instead of calling the replay API, then exit",
    )
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    repo = Path(args.repo).expanduser().resolve()
    config_dir = Path(args.config_dir).expanduser().resolve()
    data_dir = repo / "_data/life"
    if not data_dir.is_dir():
        log.error("Data directory not found: %s (is --repo pointing at the site repo?)", data_dir)
        return 2

    config = load_config(config_dir)
    tz = resolve_tz(config.get("timezone"))
    now = datetime.now(tz)

    existing_lifting = load_json(data_dir / "lifting.json") or {}
    try:
        sessions_target = int(
            config.get("sessions_target", existing_lifting.get("sessions_target", 5))
        )
    except (TypeError, ValueError):
        sessions_target = 5
    sessions_target = max(1, min(7, sessions_target))

    if args.import_hevy_csv:
        csv_path = Path(args.import_hevy_csv).expanduser().resolve()
        import_hevy_csv(csv_path, data_dir, now, tz, sessions_target)
        return 0

    if args.import_x_csv:
        csv_path = Path(args.import_x_csv).expanduser().resolve()
        analytics_sync.import_x_csv(csv_path, data_dir, now, tz)
        return 0

    changed: list[Path] = []
    if not args.skip_reading:
        changed.extend(sync_reading(data_dir, now, tz, repo=repo))

    if not args.skip_listening:
        # Prefer the credential-free public profile. Private history remains
        # available only when explicitly saved; it must not replace on-repeat
        # semantics with a different chronology.
        if media_sync.sync_public_listening(config, data_dir, now):
            changed.append(data_dir / "music.json")
        elif not config.get("youtube_music_channel_url") and not config.get("youtube_music_channel_id"):
            if sync_listening(config_dir / "ytmusic_headers.json", data_dir, now):
                changed.append(data_dir / "music.json")

    if not args.skip_shipping:
        graph_path = data_dir / "contributions.json"
        if not args.force_shipping and analytics_sync._already_fetched_today(graph_path, now, tz):
            log.info("Shipping: contribution graph already synced today")
        elif media_sync.sync_shipping_graph(config, data_dir, now):
            changed.append(graph_path)

    if not args.skip_hevy:
        if sync_hevy(
            config_dir / "hevy_token.txt",
            data_dir,
            now,
            tz,
            sessions_target=sessions_target,
            force=args.force_hevy,
        ):
            changed.append(data_dir / "lifting.json")

    if not args.skip_site:
        if analytics_sync.sync_analytics(
            config,
            config_dir,
            data_dir,
            now,
            tz,
            force=args.force_site,
        ):
            changed.append(data_dir / "site.json")

    if not args.skip_x:
        if analytics_sync.sync_x(
            config_dir / "x_analytics.json",
            data_dir,
            now,
            tz,
            force=args.force_x,
        ):
            changed.append(data_dir / "x.json")

    if not args.skip_weather:
        if sync_weather(config, data_dir, now, force=args.force_weather):
            changed.append(data_dir / "weather.json")

    push = args.push if args.push is not None else bool(config.get("auto_push", False))
    if changed:
        if push:
            try:
                git_commit_and_push(repo, changed)
            except UnsafePathError as exc:
                log.error("Refusing auto-commit/push: %s", exc)
                return 1
            except subprocess.CalledProcessError as exc:
                log.error("git commit/push failed: %s", exc)
                return 1
        else:
            log.info(
                "Updated %s (not pushed; run with --push or set auto_push in config.json)",
                ", ".join(str(p.relative_to(repo)) for p in changed),
            )
    else:
        log.info("No dashboard data changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Merge an iPhone Health steps ping into _data/life/steps.json.

Invoked by .github/workflows/jekyll.yml on a `life-health` repository_dispatch
from the user's iOS Shortcut. Only two fields are accepted in the payload:

    {"date": "2026-12-19", "steps": 10482}

Privacy: raw Health samples never leave the phone. Steps are rounded to the
nearest 100 and only a small daily history is published.

Usage:
    update_health.py --payload '{"steps": 10482}'
    update_health.py --payload-file payload.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ = "Asia/Kolkata"
DAY_LABELS = ["M", "T", "W", "T", "F", "S", "S"]
MAX_STEPS = 200_000
MAX_AGE_DAYS = 14
KEEP_DAYS = 60


def resolve_tz(name: str | None):
    try:
        return ZoneInfo(name or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return datetime.now().astimezone().tzinfo


def _clean_number(value) -> float:
    if isinstance(value, bool) or value is None:
        raise ValueError("steps must be a number")
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        text = value.strip().replace(",", "")
        if not text:
            raise ValueError("steps must be a number")
        try:
            number = float(text)
        except ValueError as exc:
            raise ValueError("steps must be a number") from exc
    else:
        raise ValueError("steps must be a number")
    if not math.isfinite(number):
        raise ValueError("steps must be finite")
    if number < 0 or number > MAX_STEPS:
        raise ValueError(f"steps must be between 0 and {MAX_STEPS}")
    return number


def round_steps(value: float) -> int:
    """Round to the nearest 100 (half-up)."""
    whole = int(round(value))
    return ((whole + 50) // 100) * 100


def validate_payload(payload, now: datetime, tz) -> tuple[date, int]:
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    steps = round_steps(_clean_number(payload.get("steps")))

    raw_date = payload.get("date")
    local_today = now.astimezone(tz).date()
    if raw_date in (None, ""):
        day = local_today
    else:
        text = str(raw_date).strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            raise ValueError("date must be YYYY-MM-DD")
        try:
            day = date.fromisoformat(text)
        except ValueError as exc:
            raise ValueError("date is not a valid calendar date") from exc
        delta = (local_today - day).days
        if delta > MAX_AGE_DAYS:
            raise ValueError(f"date is more than {MAX_AGE_DAYS} days old")
        if delta < -1:
            raise ValueError("date is in the future")
    return day, steps


def _atomic_write_json(path: Path, payload: dict) -> None:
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


def _valid_history(raw) -> dict[str, int]:
    history: dict[str, int] = {}
    if not isinstance(raw, dict):
        return history
    for key, value in raw.items():
        if not isinstance(key, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", key):
            continue
        try:
            date.fromisoformat(key)
        except ValueError:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if math.isfinite(value) and 0 <= value <= MAX_STEPS:
            history[key] = int(value)
    return history


def apply_health_payload(
    payload,
    data_dir: Path,
    now: datetime,
    tz,
) -> tuple[bool, str]:
    """Validate, merge and write steps.json. Returns (changed, message)."""
    try:
        day, steps = validate_payload(payload, now, tz)
    except ValueError as exc:
        return False, f"ignored health ping: {exc}"

    path = Path(data_dir) / "steps.json"
    existing = {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            existing = loaded
    except (OSError, ValueError):
        existing = {}

    # Never blend real pings with the shipped sample history.
    history = {} if existing.get("sample") is True else _valid_history(existing.get("history"))
    history[day.isoformat()] = steps

    ordered = sorted(history.items())
    if len(ordered) > KEEP_DAYS:
        ordered = ordered[-KEEP_DAYS:]
    history = dict(ordered)

    latest_text, today_value = ordered[-1]
    latest = date.fromisoformat(latest_text)
    yesterday = history.get((latest - timedelta(days=1)).isoformat())
    if yesterday and yesterday > 0:
        vs_yesterday = round((today_value - yesterday) / yesterday * 100)
    else:
        vs_yesterday = 0

    week_start = latest - timedelta(days=latest.weekday())
    week = [
        {
            "day": DAY_LABELS[i],
            "date": (week_start + timedelta(days=i)).isoformat(),
            "value": history.get((week_start + timedelta(days=i)).isoformat(), 0),
        }
        for i in range(7)
    ]

    streak = 0
    cursor = latest
    while history.get(cursor.isoformat(), 0) > 0:
        streak += 1
        cursor -= timedelta(days=1)

    snapshot = {
        "sample": False,
        "today": today_value,
        "streak_days": streak,
        "vs_yesterday_pct": vs_yesterday,
        "today_index": latest.weekday(),
        "week": week,
        "history": history,
    }

    previous = {k: v for k, v in existing.items() if k != "updated_at"}
    if previous == snapshot:
        return False, f"steps snapshot unchanged ({latest_text}: {steps:,})"

    snapshot["updated_at"] = now.astimezone(tz).isoformat(timespec="seconds")
    _atomic_write_json(path, snapshot)
    return True, f"steps updated for {latest_text}: {steps:,}"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Apply a Health steps ping to steps.json")
    parser.add_argument("--payload", help="JSON payload string")
    parser.add_argument("--payload-file", help="Read JSON payload from a file")
    parser.add_argument(
        "--data-dir",
        default=str(Path(__file__).resolve().parents[2] / "_data/life"),
        help="Directory containing steps.json",
    )
    parser.add_argument("--timezone", default=DEFAULT_TZ)
    parser.add_argument("--now", help="Override current time (ISO 8601); for tests")
    args = parser.parse_args(argv)

    raw = args.payload
    if args.payload_file:
        try:
            raw = Path(args.payload_file).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"ignored health ping: cannot read payload file ({exc})", file=sys.stderr)
            return 0
    if raw is None or not raw.strip():
        print("ignored health ping: empty payload", file=sys.stderr)
        return 0
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        print(f"ignored health ping: invalid JSON ({exc})", file=sys.stderr)
        return 0

    tz = resolve_tz(args.timezone)
    if args.now:
        try:
            now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
            if now.tzinfo is None:
                now = now.replace(tzinfo=tz)
        except ValueError:
            print("ignored health ping: invalid --now value", file=sys.stderr)
            return 0
    else:
        now = datetime.now(tz)

    changed, message = apply_health_payload(payload, Path(args.data_dir), now, tz)
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())

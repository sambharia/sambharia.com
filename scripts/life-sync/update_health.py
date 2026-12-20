#!/usr/bin/env python3
"""Merge an iPhone Health ping into _data/life/fitness.json.

Invoked by .github/workflows/jekyll.yml on a `life-health` repository_dispatch
from the user's iOS Shortcut. Accepted fields are:

    {
      "date": "2026-12-19",
      "steps": 10482,
      "active_energy_kcal": 496,
      "distance_km": 7.84
    }

At least one metric is required. Older steps-only Shortcuts remain valid;
active energy and distance may be omitted (they are never fabricated). Legacy
aliases `active_energy` and `distance` are also accepted.

Privacy: raw Health samples never leave the phone. Values are rounded before
publication (steps to 100, active energy to 10 kcal, distance to 0.1 km) and
only the latest 60 daily totals are stored.

Usage:
    update_health.py --payload '{"steps": 10482, "active_energy_kcal": 496, "distance_km": 7.84}'
    update_health.py --payload-file payload.json
    update_health.py --import-health-export ~/Downloads/export.zip
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ = "Asia/Kolkata"
DAY_LABELS = ["M", "T", "W", "T", "F", "S", "S"]
MAX_STEPS = 200_000
MAX_ACTIVE_ENERGY_KCAL = 20_000
MAX_DISTANCE_KM = 500.0
MAX_AGE_DAYS = 14
KEEP_DAYS = 60

METRIC_STEPS = "steps"
METRIC_ACTIVE_ENERGY = "active_energy_kcal"
METRIC_DISTANCE = "distance_km"
METRIC_DEFINITIONS = {
    METRIC_STEPS: {
        "label": "steps",
        "max": MAX_STEPS,
        "round": lambda value: round_steps(value),
        "aliases": ("steps",),
        "history_key": "history",
        "today_key": "today",
        "default_goal": 10000,
        "summary": lambda value: f"{value:,} steps",
    },
    METRIC_ACTIVE_ENERGY: {
        "label": "active energy",
        "max": MAX_ACTIVE_ENERGY_KCAL,
        "round": lambda value: round_active_energy(value),
        "aliases": ("active_energy_kcal", "active_energy"),
        "history_key": "active_energy_history",
        "today_key": "today_active_energy_kcal",
        "default_goal": 500,
        "summary": lambda value: f"{value:,} kcal",
    },
    METRIC_DISTANCE: {
        "label": "distance",
        "max": MAX_DISTANCE_KM,
        "round": lambda value: round_distance(value),
        "aliases": ("distance_km", "distance"),
        "history_key": "distance_history",
        "today_key": "today_distance_km",
        "default_goal": 8.0,
        "summary": lambda value: f"{value:.1f} km",
    },
}
METRICS = tuple(METRIC_DEFINITIONS)
METRIC_DISPLAY = {metric: spec["label"] for metric, spec in METRIC_DEFINITIONS.items()}
PAYLOAD_ALIASES = {metric: spec["aliases"] for metric, spec in METRIC_DEFINITIONS.items()}
DEFAULT_GOALS = {metric: spec["default_goal"] for metric, spec in METRIC_DEFINITIONS.items()}
FITNESS_FILENAME = "fitness.json"
LEGACY_FILENAME = "steps.json"


def resolve_tz(name: str | None):
    try:
        return ZoneInfo(name or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return datetime.now().astimezone().tzinfo


def _clean_number(value, label: str, max_value: float) -> float:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{label} must be a number")
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        text = value.strip().replace(",", "")
        if not text:
            raise ValueError(f"{label} must be a number")
        try:
            number = float(text)
        except ValueError as exc:
            raise ValueError(f"{label} must be a number") from exc
    else:
        raise ValueError(f"{label} must be a number")
    if not math.isfinite(number):
        raise ValueError(f"{label} must be finite")
    if number < 0 or number > max_value:
        raise ValueError(f"{label} must be between 0 and {max_value}")
    return number


def round_steps(value: float) -> int:
    """Round to the nearest 100 (half-up)."""
    return int(math.floor(float(value) / 100.0 + 0.5 + 1e-9) * 100)


def round_active_energy(value: float) -> int:
    """Round kcal to the nearest 10 (half-up)."""
    return int(math.floor(float(value) / 10.0 + 0.5 + 1e-9) * 10)


def round_distance(value: float) -> float:
    """Round km to the nearest 0.1 (half-up)."""
    return math.floor(float(value) * 10.0 + 0.5 + 1e-9) / 10.0


def _round_metric(metric: str, value: float):
    return METRIC_DEFINITIONS[metric]["round"](value)


def _max_metric(metric: str) -> float:
    return METRIC_DEFINITIONS[metric]["max"]


def _payload_metric(payload: dict, metric: str):
    for key in PAYLOAD_ALIASES[metric]:
        if key in payload:
            return key, payload[key]
    return None, None


def validate_payload(
    payload, now: datetime, tz, allow_historical: bool = False
) -> tuple[date, dict]:
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")

    metrics: dict = {}
    for metric in METRICS:
        key, raw_value = _payload_metric(payload, metric)
        if key is None or raw_value is None:
            continue
        number = _clean_number(raw_value, METRIC_DISPLAY[metric], _max_metric(metric))
        metrics[metric] = _round_metric(metric, number)
    if not metrics:
        raise ValueError("payload must include at least one health metric")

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
        if not allow_historical and delta > MAX_AGE_DAYS:
            raise ValueError(f"date is more than {MAX_AGE_DAYS} days old")
        if delta < -1:
            raise ValueError("date is in the future")
    return day, metrics


def _goal_number(value, metric: str):
    number = _clean_number(value, f"{METRIC_DISPLAY[metric]} goal", 10_000_000)
    if number <= 0:
        raise ValueError(f"{METRIC_DISPLAY[metric]} goal must be positive")
    if metric in (METRIC_STEPS, METRIC_ACTIVE_ENERGY):
        return int(round(number))
    return float(number)


def _parse_goals(raw, *, strict: bool) -> dict:
    """Parse canonical/legacy goal keys, rejecting or skipping bad values."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        if strict:
            raise ValueError("goals must be a JSON object")
        return {}
    goals = {}
    for metric in METRICS:
        _, value = _payload_metric(raw, metric)
        if value is None:
            continue
        try:
            goals[metric] = _goal_number(value, metric)
        except ValueError:
            if strict:
                raise
    return goals


def _parse_valid_goals(raw) -> dict:
    return _parse_goals(raw, strict=False)


def normalize_goals(overrides=None, base=None) -> dict:
    goals = dict(DEFAULT_GOALS)
    goals.update(_parse_valid_goals(base))
    goals.update(_parse_goals(overrides, strict=True))
    return goals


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


def _valid_history(raw, metric: str) -> dict:
    history: dict = {}
    if not isinstance(raw, dict):
        return history
    max_value = _max_metric(metric)
    for key, value in raw.items():
        if not isinstance(key, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", key):
            continue
        try:
            date.fromisoformat(key)
        except ValueError:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if math.isfinite(value) and 0 <= value <= max_value:
            history[key] = _round_metric(metric, float(value))
    return history


def _load_existing(data_dir: Path) -> dict:
    for name in (FITNESS_FILENAME, LEGACY_FILENAME):
        path = Path(data_dir) / name
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                return loaded
        except (OSError, ValueError):
            continue
    return {}


def _histories_from_existing(existing: dict) -> dict:
    histories = {metric: {} for metric in METRICS}
    if existing.get("sample") is True:
        return histories

    raw_steps = existing.get("history")
    if isinstance(raw_steps, dict):
        for key, value in raw_steps.items():
            if isinstance(value, dict):
                # Tolerate a nested history shape from an external tool.
                for metric in METRICS:
                    for alias in PAYLOAD_ALIASES[metric]:
                        if alias in value:
                            single = _valid_history({key: value[alias]}, metric)
                            histories[metric].update(single)
                            break
            else:
                single = _valid_history({key: value}, METRIC_STEPS)
                histories[METRIC_STEPS].update(single)
    for metric in (METRIC_ACTIVE_ENERGY, METRIC_DISTANCE):
        spec = METRIC_DEFINITIONS[metric]
        histories[metric].update(
            _valid_history(existing.get(spec["history_key"]), metric)
        )
    return histories


def _prune_histories(histories: dict) -> dict:
    dates = sorted(
        set().union(*(set(history.keys()) for history in histories.values()))
    )
    keep = set(dates[-KEEP_DAYS:])
    return {
        metric: {
            day: value
            for day, value in sorted(histories.get(metric, {}).items())
            if day in keep
        }
        for metric in METRICS
    }


def _build_snapshot(
    histories: dict, goals: dict, now: datetime, tz, include_updated_at: bool = True
) -> dict:
    all_dates = sorted(
        set().union(*(set(history.keys()) for history in histories.values()))
    )
    if not all_dates:
        raise ValueError("no health history available")
    latest_text = all_dates[-1]
    latest = date.fromisoformat(latest_text)
    steps_history = histories.get(METRIC_STEPS, {})
    energy_history = histories.get(METRIC_ACTIVE_ENERGY, {})
    distance_history = histories.get(METRIC_DISTANCE, {})

    snapshot: dict = {"sample": False}
    if latest_text in steps_history:
        snapshot["today"] = steps_history[latest_text]
    if latest_text in energy_history:
        snapshot["today_active_energy_kcal"] = energy_history[latest_text]
    if latest_text in distance_history:
        snapshot["today_distance_km"] = distance_history[latest_text]
    snapshot["today_date"] = latest_text
    snapshot["goals"] = dict(goals)
    snapshot["goal_progress_pct"] = {}
    for metric, spec in METRIC_DEFINITIONS.items():
        today_key = spec["today_key"]
        if today_key in snapshot:
            percent = min(
                100, math.floor(snapshot[today_key] / goals[metric] * 100 + 0.5)
            )
            snapshot["goal_progress_pct"][metric] = percent

    today_steps = steps_history.get(latest_text)
    yesterday_value = steps_history.get((latest - timedelta(days=1)).isoformat())
    if today_steps is not None and yesterday_value and yesterday_value > 0:
        vs_yesterday = round((today_steps - yesterday_value) / yesterday_value * 100)
    else:
        vs_yesterday = 0
    snapshot["vs_yesterday_pct"] = vs_yesterday

    week_start = latest - timedelta(days=latest.weekday())
    week = []
    for i in range(7):
        day_iso = (week_start + timedelta(days=i)).isoformat()
        entry = {
            "day": DAY_LABELS[i],
            "date": day_iso,
        }
        if day_iso in steps_history:
            entry["value"] = steps_history[day_iso]
        if day_iso in energy_history:
            entry[METRIC_ACTIVE_ENERGY] = energy_history[day_iso]
        if day_iso in distance_history:
            entry[METRIC_DISTANCE] = distance_history[day_iso]
        week.append(entry)
    snapshot["today_index"] = latest.weekday()
    snapshot["week"] = week
    week_start_text = week_start.isoformat()
    snapshot["week_peaks"] = {}
    for metric in METRICS:
        history = histories.get(metric, {})
        peak = max(
            (
                value
                for day, value in history.items()
                if week_start_text <= day <= latest_text
            ),
            default=0,
        )
        # Avoid division by zero in Liquid for empty/all-zero weekly histories.
        snapshot["week_peaks"][metric] = max(peak, 1)

    streak = 0
    # A different metric's newer ping must not invent a zero Steps day. The
    # streak is anchored to the latest actual Steps recording.
    step_dates = sorted(steps_history)
    cursor = date.fromisoformat(step_dates[-1]) if step_dates else latest
    while steps_history.get(cursor.isoformat(), 0) > 0:
        streak += 1
        cursor -= timedelta(days=1)
    snapshot["streak_days"] = streak

    for metric, spec in METRIC_DEFINITIONS.items():
        snapshot[spec["history_key"]] = dict(histories.get(metric, {}))
    if include_updated_at:
        snapshot["updated_at"] = now.astimezone(tz).isoformat(timespec="seconds")
    return snapshot


def _metric_summary(metrics: dict) -> str:
    return ", ".join(
        METRIC_DEFINITIONS[metric]["summary"](value)
        for metric, value in metrics.items()
    )


def apply_health_payload(
    payload,
    data_dir: Path,
    now: datetime,
    tz,
    allow_historical: bool = False,
    goals=None,
) -> tuple[bool, str]:
    """Validate, merge and write fitness.json. Returns (changed, message)."""
    try:
        day, metrics = validate_payload(payload, now, tz, allow_historical=allow_historical)
        existing = _load_existing(Path(data_dir))
        existing_goals = _parse_valid_goals(existing.get("goals"))
        final_goals = normalize_goals(
            goals, base=existing_goals if existing_goals else None
        )
    except ValueError as exc:
        return False, f"ignored health ping: {exc}"

    path = Path(data_dir) / FITNESS_FILENAME
    histories = _histories_from_existing(existing)
    for metric, value in metrics.items():
        histories[metric][day.isoformat()] = value
    histories = _prune_histories(histories)
    snapshot = _build_snapshot(
        histories, final_goals, now, tz, include_updated_at=False
    )

    previous = {k: v for k, v in existing.items() if k != "updated_at"}
    if previous == snapshot:
        latest_text = snapshot["today_date"]
        summary = _metric_summary(metrics)
        return False, f"fitness snapshot unchanged ({latest_text}: {summary})"

    snapshot["updated_at"] = now.astimezone(tz).isoformat(timespec="seconds")
    _atomic_write_json(path, snapshot)
    latest_text = snapshot["today_date"]
    summary = _metric_summary(metrics)
    return True, f"fitness updated for {latest_text}: {summary}"


def import_health_export(
    archive_path: Path,
    data_dir: Path,
    now: datetime,
    tz,
    goals=None,
) -> tuple[bool, str]:
    """Backfill rounded daily totals for all three metrics from an Apple Health export ZIP.

    Unlike a live Shortcut ping, a historical import may contain older dates.
    Only daily sums are retained in memory; the raw XML is streamed and never
    extracted. All three metrics must be present; otherwise the import fails
    closed and leaves the existing snapshot untouched. The writer keeps only
    the latest 60 daily totals.
    """
    daily_totals = {metric: Counter() for metric in METRICS}
    with zipfile.ZipFile(archive_path) as archive:
        try:
            source = archive.open("apple_health_export/export.xml")
        except KeyError as exc:
            raise ValueError("ZIP does not contain apple_health_export/export.xml") from exc
        with source:
            for _, element in ET.iterparse(source, events=("end",)):
                if element.tag != "Record":
                    continue
                record_type = element.get("type")
                metric = None
                factor = 1.0
                if record_type == "HKQuantityTypeIdentifierStepCount":
                    metric = METRIC_STEPS
                elif record_type == "HKQuantityTypeIdentifierActiveEnergyBurned":
                    metric = METRIC_ACTIVE_ENERGY
                    unit = element.get("unit")
                    if unit not in (None, "", "kcal"):
                        element.clear()
                        continue
                elif record_type == "HKQuantityTypeIdentifierDistanceWalkingRunning":
                    metric = METRIC_DISTANCE
                    unit = element.get("unit")
                    if unit in (None, "", "km"):
                        factor = 1.0
                    elif unit in ("mi", "mile", "miles"):
                        factor = 1.609344
                    else:
                        element.clear()
                        continue
                if metric is None:
                    element.clear()
                    continue

                day_text = element.get("startDate", "")[:10]
                try:
                    parsed_day = date.fromisoformat(day_text)
                    value = float(element.get("value", ""))
                except ValueError:
                    element.clear()
                    continue
                if (
                    math.isfinite(value)
                    and 0 <= value <= _max_metric(metric)
                ):
                    daily_totals[metric][parsed_day.isoformat()] += value * factor
                # Discard raw samples immediately, including source/device metadata.
                element.clear()

    missing = [metric for metric in METRICS if not daily_totals[metric]]
    if missing:
        names = ", ".join(METRIC_DISPLAY[metric] for metric in missing)
        raise ValueError(
            f"Health export is missing valid records for {names}; refusing to fabricate"
        )

    histories = {
        metric: {
            day: _round_metric(metric, total)
            for day, total in daily_totals[metric].items()
        }
        for metric in METRICS
    }
    histories = _prune_histories(histories)

    existing = _load_existing(Path(data_dir))
    existing_goals = _parse_valid_goals(existing.get("goals"))
    final_goals = normalize_goals(goals, base=existing_goals if existing_goals else None)
    snapshot = _build_snapshot(
        histories, final_goals, now, tz, include_updated_at=True
    )
    path = Path(data_dir) / FITNESS_FILENAME
    _atomic_write_json(path, snapshot)
    total_days = len(
        set().union(*(set(history.keys()) for history in histories.values()))
    )
    return (
        True,
        f"Imported {total_days} rounded daily totals for steps, active energy, "
        f"and distance from Apple Health",
    )


def _parse_now(value: str, tz):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("invalid --now value")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed


def _cli_goals(args) -> dict:
    goals = {}
    if args.goal_steps is not None:
        goals[METRIC_STEPS] = args.goal_steps
    if args.goal_active_energy_kcal is not None:
        goals[METRIC_ACTIVE_ENERGY] = args.goal_active_energy_kcal
    if args.goal_distance_km is not None:
        goals[METRIC_DISTANCE] = args.goal_distance_km
    return goals or None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Apply a Health ping to fitness.json")
    parser.add_argument("--payload", help="JSON payload string")
    parser.add_argument("--payload-file", help="Read JSON payload from a file")
    parser.add_argument(
        "--import-health-export",
        help="Backfill rounded daily totals for all three metrics from a private Apple Health export ZIP",
    )
    parser.add_argument(
        "--data-dir",
        default=str(Path(__file__).resolve().parents[2] / "_data/life"),
        help="Directory containing fitness.json",
    )
    parser.add_argument("--timezone", default=DEFAULT_TZ)
    parser.add_argument("--now", help="Override current time (ISO 8601); for tests")
    parser.add_argument("--goal-steps", type=int, help="Steps goal (default 10000)")
    parser.add_argument(
        "--goal-active-energy-kcal",
        type=int,
        help="Active energy goal in kcal (default 500)",
    )
    parser.add_argument(
        "--goal-distance-km",
        type=float,
        help="Walking/running distance goal in km (default 8)",
    )
    args = parser.parse_args(argv)

    tz = resolve_tz(args.timezone)
    try:
        goals = _cli_goals(args)
        if goals is not None:
            normalize_goals(goals)
    except ValueError as exc:
        print(f"ignored health request: {exc}", file=sys.stderr)
        return 1 if args.import_health_export else 0

    if args.import_health_export:
        if args.now:
            try:
                now = _parse_now(args.now, tz)
            except ValueError:
                print("ignored Health import: invalid --now value", file=sys.stderr)
                return 1
        else:
            now = datetime.now(tz)
        try:
            changed, message = import_health_export(
                Path(args.import_health_export).expanduser(),
                Path(args.data_dir),
                now,
                tz,
                goals=goals,
            )
        except (OSError, ValueError, zipfile.BadZipFile, ET.ParseError) as exc:
            print(f"ignored Health import: {exc}", file=sys.stderr)
            return 1
        print(message)
        return 0
    if args.payload_file and args.payload is not None:
        parser.error("--payload cannot be combined with --payload-file")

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

    if args.now:
        try:
            now = _parse_now(args.now, tz)
        except ValueError:
            print("ignored health ping: invalid --now value", file=sys.stderr)
            return 0
    else:
        now = datetime.now(tz)

    changed, message = apply_health_payload(
        payload, Path(args.data_dir), now, tz, goals=goals
    )
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())

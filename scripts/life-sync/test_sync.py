#!/usr/bin/env python3
"""Unit tests for the life dashboard sync helpers (no network, no secrets)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import analytics_sync  # noqa: E402
import media_sync  # noqa: E402
import save_headers  # noqa: E402
import sync  # noqa: E402
import update_health  # noqa: E402

TZ = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 19, 18, 30, tzinfo=TZ)  # Saturday


def make_workout(wid, start, minutes, name, exercises):
    return {
        "id": wid,
        "name": name,
        "start_time": start.timestamp(),
        "end_time": (start + timedelta(minutes=minutes)).timestamp(),
        "updated_at": "2026-12-19T10:00:00Z",
        "exercises": exercises,
    }


def make_exercise(title, sets):
    return {"title": title, "sets": sets}


def make_set(weight, reps, indicator="normal"):
    return {"indicator": indicator, "weight_kg": weight, "reps": reps}


class ReadingTests(unittest.TestCase):
    def test_summarize_prefers_latest_in_progress_book(self):
        rows = [
            {
                "title": "Finished Book",
                "author": "F. Author",
                "progress": 1.0,
                "last_opened": datetime(2026, 12, 18, 9, tzinfo=TZ),
                "finished_at": datetime(2026, 12, 18, 9, tzinfo=TZ),
                "finished": True,
                "pages": 300,
            },
            {
                "title": "Current Book",
                "author": "C. Author",
                "progress": 0.5,
                "last_opened": datetime(2026, 12, 10, 9, tzinfo=TZ),
                "finished_at": None,
                "finished": False,
                "pages": 200,
            },
            {
                "title": "Old Finished",
                "author": "O. Author",
                "progress": 1.0,
                "last_opened": datetime(2025, 12, 1, 9, tzinfo=TZ),
                "finished_at": datetime(2025, 12, 1, 9, tzinfo=TZ),
                "finished": True,
                "pages": 120,
            },
        ]
        result = sync.summarize_reading(rows, NOW, TZ)
        self.assertEqual(result["title"], "Current Book")
        self.assertEqual(result["progress_pct"], 50.0)
        self.assertEqual(result["current_page"], 100)
        self.assertEqual(result["total_pages"], 200)
        self.assertEqual(result["books_finished_year"], 1)
        self.assertEqual(result["last_opened"], "2026-12-10")
        self.assertFalse(result["sample"])

    def test_summarize_handles_missing_pages_and_empty(self):
        rows = [
            {
                "title": "No Pages",
                "author": "",
                "progress": 0.25,
                "last_opened": datetime(2026, 12, 19, 9, tzinfo=TZ),
                "finished_at": None,
                "finished": False,
                "pages": 0,
            }
        ]
        result = sync.summarize_reading(rows, NOW, TZ)
        self.assertIsNone(result["current_page"])
        self.assertIsNone(result["total_pages"])
        self.assertEqual(result["author"], "Unknown author")
        self.assertIsNone(sync.summarize_reading([], NOW, TZ))
        self.assertIsNone(sync.summarize_reading(rows[:0], NOW, TZ))

    def test_summarize_suppresses_inconsistent_page_metadata(self):
        rows = [{
            "title": "Current Book",
            "author": "C. Author",
            "progress": 0.019,
            "last_opened": datetime(2026, 12, 19, 9, tzinfo=TZ),
            "finished_at": None,
            "finished": False,
            "pages": 1,
        }]
        result = sync.summarize_reading(rows, NOW, TZ)
        self.assertEqual(result["progress_pct"], 1.9)
        self.assertIsNone(result["current_page"])
        self.assertIsNone(result["total_pages"])

    def test_read_books_rows_filters_hidden_and_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "BKLibrary-test.sqlite"
            con = sqlite3.connect(db)
            con.execute(
                """CREATE TABLE ZBKLIBRARYASSET (
                    ZTITLE VARCHAR, ZAUTHOR VARCHAR, ZREADINGPROGRESS FLOAT,
                    ZLASTOPENDATE TIMESTAMP, ZDATEFINISHED TIMESTAMP,
                    ZISFINISHED INTEGER, ZPAGECOUNT INTEGER, ZPATH VARCHAR,
                    ZISHIDDEN INTEGER, ZISSAMPLE INTEGER)"""
            )
            opened = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
            apple_ts = opened.timestamp() - sync.APPLE_EPOCH_OFFSET
            con.execute(
                "INSERT INTO ZBKLIBRARYASSET VALUES (?,?,?,?,?,?,?,?,?,?)",
                (" Visible  Book ", "Author", 0.42, apple_ts, 0, 0, 210, "/books/a.epub", 0, 0),
            )
            con.execute(
                "INSERT INTO ZBKLIBRARYASSET VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("Hidden", "Author", 0.1, apple_ts, 0, 0, 100, "", 1, 0),
            )
            con.execute(
                "INSERT INTO ZBKLIBRARYASSET VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("Sample", "Author", 0.1, apple_ts, 0, 0, 100, "", 0, 1),
            )
            con.commit()
            con.close()

            rows = sync.read_books_rows(db, TZ)
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row["title"], "Visible Book")
            self.assertEqual(row["pages"], 210)
            self.assertEqual(row["path"], "/books/a.epub")
            self.assertEqual(row["last_opened"].astimezone(TZ).strftime("%Y-%m-%d"), "2026-12-19")
            self.assertFalse(row["finished"])

    def test_find_books_db_retries_interrupted_library_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            library = (
                home
                / "Library/Containers/com.apple.iBooksX/Data/Documents/BKLibrary"
            )
            library.mkdir(parents=True)
            db = library / "BKLibrary-test.sqlite"
            db.write_bytes(b"sqlite")
            original_glob = Path.glob
            calls = {"count": 0}

            def flaky_glob(path, pattern):
                if path == library and calls["count"] == 0:
                    calls["count"] += 1
                    raise InterruptedError(4, "Interrupted system call")
                return original_glob(path, pattern)

            with mock.patch.object(Path, "glob", flaky_glob):
                self.assertEqual(sync.find_books_db(home), db)
            self.assertEqual(calls["count"], 1)

    def test_find_books_db_fails_soft_when_library_scan_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with mock.patch.object(
                Path, "glob", side_effect=PermissionError("Operation not permitted")
            ):
                self.assertIsNone(sync.find_books_db(home))
            with mock.patch.object(
                Path, "glob", side_effect=InterruptedError("Interrupted system call")
            ):
                self.assertIsNone(sync.find_books_db(home))


class PublicOnlyListeningTests(unittest.TestCase):
    def test_main_never_dispatches_private_history_without_public_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "_data/life").mkdir(parents=True)
            (root / "config").mkdir()
            args = [
                "--repo", str(root),
                "--config-dir", str(root / "config"),
                "--no-push",
                "--skip-reading",
                "--skip-shipping",
                "--skip-hevy",
                "--skip-site",
                "--skip-x",
                "--skip-weather",
            ]
            with mock.patch.object(sync, "sync_listening", create=True) as private_history:
                self.assertEqual(sync.main(args), 0)
            private_history.assert_not_called()

    def test_public_only_sync_and_setup_have_no_private_history_importer(self):
        for path in (
            sync.__file__,
            Path(save_headers.__file__),
            SCRIPT_DIR / "install.sh",
            SCRIPT_DIR / "requirements.txt",
        ):
            text = Path(path).read_text()
            self.assertNotIn("ytmusicapi", text)
            self.assertNotIn("get_history", text)
            self.assertNotIn("private_history", text)
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                save_headers.main(["ytmusic"])


class LiftingTests(unittest.TestCase):
    def _workouts(self):
        return [
            make_workout(
                "w1",
                datetime(2026, 12, 9, 10, 0, tzinfo=TZ),  # previous week
                50,
                "Leg day",
                [make_exercise("Squat", [make_set(50, 10)])],  # 500 kg prev week
            ),
            make_workout(
                "w2",
                datetime(2026, 12, 15, 10, 0, tzinfo=TZ),
                60,
                "Push day",
                [
                    make_exercise(
                        "Bench press",
                        [
                            make_set(40, 10, "warmup"),  # ignored
                            make_set(80, 5),  # 400 kg
                            make_set(1000, 5),  # outlier weight, ignored
                        ],
                    ),
                    make_exercise("Squat", [make_set(100, 3)]),  # 300 kg, best e1RM 110
                    make_exercise("Plank", [make_set(0, 5)]),  # bodyweight: no volume
                ],
            ),
            make_workout(
                "w3",
                datetime(2026, 12, 17, 18, 0, tzinfo=TZ),
                45,
                "Pull day",
                [
                    make_exercise("Row", [make_set(60, 10)]),  # 600 kg
                    make_exercise("Curl", [{"indicator": "normal", "weight_kg": 15, "reps": 50}]),
                ],
            ),
        ]

    def test_summarize_workouts_metrics(self):
        result = sync.summarize_workouts(self._workouts(), NOW, TZ, sessions_target=5)
        self.assertEqual(result["volume_week_kg"], 1300)
        self.assertEqual(result["sessions_week"], 2)
        self.assertEqual(result["sessions_target"], 5)
        self.assertEqual(result["volume_delta_pct"], 160)  # 1300 vs 500
        self.assertEqual(result["today_index"], 5)
        self.assertEqual([d["day"] for d in result["week"]], list("MTWTFSS"))
        self.assertEqual(
            [d["value"] for d in result["week"]],
            [0, 700, 0, 600, 0, 0, 0],
        )
        self.assertEqual(
            result["personal_best"], {"exercise": "Squat", "weight_kg": 100, "reps": 3}
        )
        self.assertEqual(result["last_workout"]["name"], "Pull day")
        self.assertEqual(result["last_workout"]["date"], "Dec 17")
        self.assertEqual(result["last_workout"]["duration_min"], 45)
        self.assertEqual(result["last_workout"]["exercises"], 1)  # curl set invalid
        self.assertEqual(result["last_workout"]["volume_kg"], 600)
        self.assertFalse(result["sample"])
        self.assertIsNone(sync.summarize_workouts([], NOW, TZ))

    def test_stale_week_has_zero_sessions_and_no_division_error(self):
        old = make_workout(
            "w1",
            datetime(2026, 11, 1, 10, 0, tzinfo=TZ),
            40,
            "Old",
            [make_exercise("Row", [make_set(50, 10)])],
        )
        result = sync.summarize_workouts([old], NOW, TZ)
        self.assertEqual(result["volume_week_kg"], 0)
        self.assertEqual(result["sessions_week"], 0)
        self.assertEqual(result["volume_delta_pct"], 0)
        self.assertEqual([d["value"] for d in result["week"]], [0] * 7)
        self.assertEqual(result["last_workout"]["name"], "Old")

    def test_parse_hevy_csv_and_summarize(self):
        csv_text = (
            '"title","start_time","end_time","description","exercise_title","superset_id",'
            '"exercise_notes","set_index","set_type","weight_kg","reps","distance_km",'
            '"duration_seconds","rpe"\n'
            '"Push day","15 Dec 2026, 08:00","15 Dec 2026, 08:45","","Bench press",,"",0,'
            '"warmup",40,10,,0,7\n'
            '"Push day","15 Dec 2026, 08:00","15 Dec 2026, 08:45","","Bench press",,"",1,'
            '"normal",80,5,,0,8.5\n'
            '"Push day","15 Dec 2026, 08:00","15 Dec 2026, 08:45","","Overhead press",,"",2,'
            '"normal",50,8,,0,8\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hevy.csv"
            path.write_text(csv_text, encoding="utf-8")
            workouts = sync.parse_hevy_csv(path, TZ)
            self.assertEqual(len(workouts), 1)
            self.assertEqual(workouts[0]["name"], "Push day")
            result = sync.summarize_workouts(workouts, NOW, TZ)
            self.assertEqual(result["volume_week_kg"], 80 * 5 + 50 * 8)
            self.assertEqual(result["sessions_week"], 1)
            self.assertEqual(result["last_workout"]["duration_min"], 45)
            self.assertEqual(result["last_workout"]["exercises"], 2)
            self.assertEqual(result["personal_best"]["exercise"], "Bench press")

        lbs_csv = (
            '"title","start_time","end_time","exercise_title","set_type","weight_lbs","reps"\n'
            '"Upper","16 Dec 2026, 09:00","16 Dec 2026, 09:30","Row","normal",220,10\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hevy_lbs.csv"
            path.write_text(lbs_csv, encoding="utf-8")
            result = sync.summarize_workouts(sync.parse_hevy_csv(path, TZ), NOW, TZ)
            self.assertAlmostEqual(result["volume_week_kg"], round(220 / 2.2046226218 * 10), delta=1)

    def test_load_hevy_token_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hevy_token.txt"
            for raw, expected in [
                ("abc.def.ghi", "Bearer abc.def.ghi"),
                ("Bearer abc.def", "Bearer abc.def"),
                ("authorization: Bearer abc.def", "Bearer abc.def"),
                ('{"access_token": "abc.def"}', "Bearer abc.def"),
            ]:
                path.write_text(raw, encoding="utf-8")
                self.assertEqual(sync.load_hevy_token(path), expected)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            path.write_text("   ", encoding="utf-8")
            with self.assertRaises(ValueError):
                sync.load_hevy_token(path)

    def test_sync_hevy_daily_skip_and_auth_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            token_path = tmp_path / "hevy_token.txt"
            token_path.write_text("Bearer abc", encoding="utf-8")
            data_dir = tmp_path / "data"
            data_dir.mkdir()
            existing = {
                "sample": False,
                "volume_week_kg": 999,
                "sessions_target": 5,
                "updated_at": NOW.isoformat(timespec="seconds"),
            }
            lifting_path = data_dir / "lifting.json"
            lifting_path.write_text(json.dumps(existing), encoding="utf-8")

            def unexpected(_token):
                raise AssertionError("should be skipped today")

            self.assertFalse(sync.sync_hevy(token_path, data_dir, NOW + timedelta(hours=2), TZ, fetcher=unexpected))

            def failing(_token):
                raise sync.HevyAuthError("Hevy rejected the saved token (HTTP 401)")

            before = lifting_path.read_bytes()
            with self.assertLogs("life-sync", level="INFO"):
                self.assertFalse(sync.sync_hevy(token_path, data_dir, NOW, TZ, force=True, fetcher=failing))
            self.assertEqual(lifting_path.read_bytes(), before)

            changed = sync.sync_hevy(
                token_path, data_dir, NOW, TZ, force=True, fetcher=lambda _t: self._workouts()
            )
            self.assertTrue(changed)
            saved = json.loads(lifting_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["volume_week_kg"], 1300)
            self.assertFalse(saved["sample"])

    def test_fetch_hevy_workouts_paginates(self):
        bodies = []

        class FakeResponse:
            def __init__(self, payload):
                self._data = json.dumps(payload).encode("utf-8")

            def read(self):
                return self._data

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        pages = [
            {"updated": [{"id": "w1", "updated_at": "t1"}], "isMore": True},
            {"updated": [{"id": "w2", "updated_at": "t2"}], "isMore": False},
        ]

        def fake_opener(request, timeout=30):
            bodies.append(json.loads(request.data.decode("utf-8")))
            self.assertEqual(request.get_header("Content-type"), "application/json")
            self.assertEqual(
                request.get_header("X-api-key"), "shelobs_hevy_web"
            )
            self.assertEqual(request.get_header("Authorization"), "Bearer token123")
            return FakeResponse(pages[len(bodies) - 1])

        result = sync.fetch_hevy_workouts("Bearer token123", opener=fake_opener)
        self.assertEqual({w["id"] for w in result}, {"w1", "w2"})
        self.assertEqual(bodies[0], {})
        self.assertEqual(bodies[1], {"w1": "t1"})

        def unauthorized(request, timeout=30):
            raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, None)

        with self.assertRaises(sync.HevyAuthError):
            sync.fetch_hevy_workouts("Bearer expired", opener=unauthorized)

    def test_write_if_changed_ignores_timestamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reading.json"
            self.assertTrue(sync.write_if_changed(path, {"sample": False, "title": "A"}, NOW))
            self.assertFalse(
                sync.write_if_changed(path, {"sample": False, "title": "A"}, NOW + timedelta(hours=1))
            )
            self.assertTrue(
                sync.write_if_changed(path, {"sample": False, "title": "B"}, NOW + timedelta(hours=2))
            )

    def test_atomic_write_leaves_no_partial_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.json"
            sync.atomic_write_json(path, {"ok": True})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"ok": True})
            self.assertEqual(list(Path(tmp).iterdir()), [path])


class WeatherTests(unittest.TestCase):
    def test_missing_config_fails_soft_without_fetching_or_rewriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            path = data_dir / "weather.json"
            path.write_text('{"sample": true, "temperature_c": null}\n', encoding="utf-8")
            before = path.read_bytes()

            def unexpected(*args, **kwargs):
                self.fail("Weather must not fetch without private configuration")

            with self.assertLogs("life-sync", level="INFO") as logs:
                changed = sync.sync_weather({}, data_dir, NOW, opener=unexpected)

            self.assertTrue(changed)
            saved = json.loads(path.read_text())
            self.assertTrue(saved["sample"])
            self.assertIsNone(saved["temperature_c"])
            self.assertIsNone(saved["condition"])
            before = path.read_bytes()
            self.assertTrue(any("not configured" in message for message in logs.output))
            incomplete = {"weather": {"latitude": 1, "longitude": 2}}
            with self.assertLogs("life-sync", level="INFO"):
                self.assertFalse(sync.sync_weather(
                    incomplete, data_dir, NOW, opener=unexpected
                ))
            self.assertEqual(path.read_bytes(), before)

    def test_injected_response_writes_rounded_public_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            requests = []

            def opener(request, timeout=30):
                requests.append(request)
                return io.BytesIO(json.dumps({
                    "latitude": 12.345678,
                    "longitude": 77.123456,
                    "timezone": "Asia/Kolkata",
                    "current": {
                        "time": "2026-12-19T18:00",
                        "temperature_2m": 26.66,
                        "apparent_temperature": 28.42,
                        "relative_humidity_2m": 66.6,
                        "precipitation": 0.04,
                        "weather_code": 3,
                        "is_day": 1,
                        "wind_speed_10m": 11.76,
                    },
                }).encode("utf-8"))

            config = {"weather": {
                "city_label": "Private city label",
                "latitude": 12.345678,
                "longitude": 77.123456,
            }}
            changed = sync.sync_weather(config, data_dir, NOW, opener=opener)

            self.assertTrue(changed)
            saved = json.loads((data_dir / "weather.json").read_text(encoding="utf-8"))
            self.assertEqual(saved, {
                "sample": False,
                "source": "open_meteo",
                "temperature_c": 27,
                "feels_like_c": 28,
                "humidity_pct": 67,
                "precipitation_mm": 0.0,
                "wind_kph": 12,
                "weather_code": 3,
                "condition": "Overcast",
                "is_day": True,
                "observed_at": "2026-12-19T18:00+05:30",
                "updated_at": "2026-12-19T18:30:00+05:30",
            })
            serialized = json.dumps(saved)
            for private_value in ["12.345678", "77.123456", "Private city label"]:
                self.assertNotIn(private_value, serialized)

            self.assertEqual(len(requests), 1)
            parts = urllib.parse.urlsplit(requests[0].full_url)
            self.assertEqual(parts.scheme, "https")
            self.assertEqual(parts.netloc, "api.open-meteo.com")
            self.assertEqual(parts.path, "/v1/forecast")
            query = urllib.parse.parse_qs(parts.query)
            self.assertEqual(query["latitude"], ["12.345678"])
            self.assertEqual(query["longitude"], ["77.123456"])
            self.assertEqual(query["temperature_unit"], ["celsius"])
            self.assertEqual(query["wind_speed_unit"], ["kmh"])

    def test_error_keeps_last_good_snapshot_and_does_not_log_private_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            path = data_dir / "weather.json"
            last_good = {
                "sample": False,
                "temperature_c": 24,
                "condition": "Light rain",
                "updated_at": "2026-12-19T17:30:00+05:30",
            }
            path.write_text(json.dumps(last_good) + "\n", encoding="utf-8")
            before = path.read_bytes()
            config = {"weather": {
                "city_label": "Private city label",
                "latitude": 12.345678,
                "longitude": 77.123456,
            }}

            def failing_opener(request, timeout=30):
                raise urllib.error.URLError("private details must not be logged")

            with self.assertLogs("life-sync", level="WARNING") as logs:
                changed = sync.sync_weather(config, data_dir, NOW, opener=failing_opener)

            self.assertFalse(changed)
            self.assertEqual(path.read_bytes(), before)
            log_text = "\n".join(logs.output)
            self.assertIn("keeping last snapshot", log_text)
            for private_value in [
                "12.345678",
                "77.123456",
                "Private city label",
                "private details must not be logged",
            ]:
                self.assertNotIn(private_value, log_text)

            with self.assertLogs("life-sync", level="WARNING"):
                self.assertFalse(sync.sync_weather(
                    config,
                    data_dir,
                    NOW,
                    opener=lambda request, timeout=30: io.BytesIO(b"{}"),
                ))
            self.assertEqual(path.read_bytes(), before)

    def test_fresh_snapshot_is_cached_for_one_hour_and_force_can_refetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            path = data_dir / "weather.json"
            path.write_text(json.dumps({
                "sample": False,
                "temperature_c": 25,
                "updated_at": NOW.isoformat(timespec="seconds"),
            }), encoding="utf-8")
            config = {"weather": {
                "city_label": "Private city label",
                "latitude": 12.345678,
                "longitude": 77.123456,
            }}
            calls = []

            def opener(request, timeout=30):
                calls.append(request)
                return io.BytesIO(json.dumps({
                    "timezone": "Asia/Kolkata",
                    "current": {
                        "time": "2026-12-19T19:00",
                        "temperature_2m": 24.2,
                        "apparent_temperature": 25.1,
                        "relative_humidity_2m": 70,
                        "precipitation": 0,
                        "weather_code": 2,
                        "is_day": 1,
                        "wind_speed_10m": 8,
                    },
                }).encode("utf-8"))

            with self.assertLogs("life-sync", level="INFO") as logs:
                self.assertFalse(sync.sync_weather(
                    config, data_dir, NOW + timedelta(minutes=30), opener=opener
                ))
            self.assertEqual(calls, [])
            self.assertTrue(any("hourly cache is fresh" in message for message in logs.output))

            stale = NOW + timedelta(hours=1, seconds=1)
            self.assertTrue(sync.sync_weather(config, data_dir, stale, opener=opener))
            self.assertEqual(len(calls), 1)

            # --force-weather bypasses freshness; identical values do not churn a commit.
            before = path.read_bytes()
            with self.assertLogs("life-sync", level="INFO") as logs:
                self.assertFalse(sync.sync_weather(
                    config, data_dir, stale + timedelta(minutes=5), opener=opener, force=True
                ))
            self.assertEqual(len(calls), 2)
            self.assertEqual(path.read_bytes(), before)
            self.assertTrue(any("unchanged" in message for message in logs.output))


class HealthTests(unittest.TestCase):
    def test_rounding(self):
        self.assertEqual(update_health.round_steps(10482), 10500)
        self.assertEqual(update_health.round_steps(10450), 10500)
        self.assertEqual(update_health.round_steps(10449), 10400)
        self.assertEqual(update_health.round_steps(8), 0)
        self.assertEqual(update_health.round_active_energy(496), 500)
        self.assertEqual(update_health.round_active_energy(494), 490)
        self.assertEqual(update_health.round_active_energy(4), 0)
        self.assertEqual(update_health.round_distance(7.84), 7.8)
        self.assertEqual(update_health.round_distance(7.85), 7.9)
        self.assertEqual(update_health.round_distance(7.85 + 0.001), 7.9)

    def test_three_metric_ping_rounds_merges_and_sets_default_goals(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            changed, _ = update_health.apply_health_payload(
                {
                    "date": "2026-12-19",
                    "steps": 10482,
                    "active_energy_kcal": 496,
                    "distance_km": 7.84,
                },
                data_dir,
                NOW,
                TZ,
            )
            self.assertTrue(changed)
            saved = json.loads((data_dir / "fitness.json").read_text(encoding="utf-8"))
            self.assertFalse(saved["sample"])
            self.assertEqual(saved["today"], 10500)
            self.assertEqual(saved["today_active_energy_kcal"], 500)
            self.assertEqual(saved["today_distance_km"], 7.8)
            self.assertEqual(saved["goals"], {
                "steps": 10000,
                "active_energy_kcal": 500,
                "distance_km": 8.0,
            })
            self.assertEqual(saved["history"], {"2026-12-19": 10500})
            self.assertEqual(saved["active_energy_history"], {"2026-12-19": 500})
            self.assertEqual(saved["distance_history"], {"2026-12-19": 7.8})
            self.assertEqual(saved["week"][5]["value"], 10500)
            self.assertEqual(saved["week"][5]["active_energy_kcal"], 500)
            self.assertEqual(saved["week"][5]["distance_km"], 7.8)
            self.assertEqual(saved["week_peaks"], {
                "steps": 10500,
                "active_energy_kcal": 500,
                "distance_km": 7.8,
            })
            self.assertEqual(saved["goal_progress_pct"], {
                "steps": 100,
                "active_energy_kcal": 100,
                "distance_km": 98,
            })

    def test_goal_progress_caps_at_ring_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            update_health.apply_health_payload(
                {"steps": 20000, "active_energy_kcal": 1000, "distance_km": 16},
                data_dir,
                NOW,
                TZ,
            )
            saved = json.loads((data_dir / "fitness.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["goal_progress_pct"], {
                "steps": 100,
                "active_energy_kcal": 100,
                "distance_km": 100,
            })

    def test_steps_only_ping_does_not_fabricate_other_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            update_health.apply_health_payload(
                {"date": "2026-12-19", "steps": 5200}, data_dir, NOW, TZ
            )
            saved = json.loads((data_dir / "fitness.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["today"], 5200)
            self.assertNotIn("today_active_energy_kcal", saved)
            self.assertNotIn("today_distance_km", saved)
            self.assertEqual(saved["active_energy_history"], {})
            self.assertEqual(saved["distance_history"], {})
            self.assertNotIn("active_energy_kcal", saved["week"][5])
            self.assertNotIn("distance_km", saved["week"][5])
            self.assertEqual(saved["week_peaks"], {
                "steps": 5200,
                "active_energy_kcal": 1,
                "distance_km": 1,
            })
            self.assertNotIn("active_energy_kcal", saved["goal_progress_pct"])
            self.assertNotIn("distance_km", saved["goal_progress_pct"])

    def test_partial_ping_preserves_previously_recorded_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            update_health.apply_health_payload(
                {
                    "date": "2026-12-19",
                    "steps": 8000,
                    "active_energy_kcal": 320,
                    "distance_km": 5.6,
                },
                data_dir,
                NOW,
                TZ,
            )
            changed, _ = update_health.apply_health_payload(
                {"date": "2026-12-19", "steps": 8600}, data_dir, NOW, TZ
            )
            self.assertTrue(changed)
            saved = json.loads((data_dir / "fitness.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["today"], 8600)
            self.assertEqual(saved["today_active_energy_kcal"], 320)
            self.assertEqual(saved["today_distance_km"], 5.6)
            self.assertEqual(saved["active_energy_history"], {"2026-12-19": 320})

    def test_goals_are_configurable_and_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            update_health.apply_health_payload(
                {"steps": 5000},
                data_dir,
                NOW,
                TZ,
                goals={"steps": 12000, "active_energy_kcal": 600, "distance_km": 10},
            )
            update_health.apply_health_payload(
                {"steps": 6000}, data_dir, NOW, TZ
            )
            saved = json.loads((data_dir / "fitness.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["goals"], {
                "steps": 12000,
                "active_energy_kcal": 600,
                "distance_km": 10.0,
            })

    def test_first_real_ping_replaces_sample_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            fitness_path = data_dir / "fitness.json"
            fitness_path.write_text(
                json.dumps(
                    {
                        "sample": True,
                        "today": 10482,
                        "goal": 12000,
                        "distance_km": 7.8,
                        "week": [{"day": "M", "value": 1}],
                        "updated_at": "2026-12-19T18:30:00+05:30",
                    }
                ),
                encoding="utf-8",
            )
            changed, _ = update_health.apply_health_payload(
                {"steps": 10482, "date": "2026-12-19"}, data_dir, NOW, TZ
            )
            self.assertTrue(changed)
            saved = json.loads(fitness_path.read_text(encoding="utf-8"))
            self.assertFalse(saved["sample"])
            self.assertEqual(saved["today"], 10500)
            self.assertEqual(saved["history"], {"2026-12-19": 10500})
            self.assertEqual(saved["streak_days"], 1)
            self.assertEqual(saved["vs_yesterday_pct"], 0)
            self.assertEqual(saved["today_index"], 5)
            self.assertEqual([d.get("value") for d in saved["week"]], [None, None, None, None, None, 10500, None])
            self.assertEqual(saved["goals"], {
                "steps": 10000,
                "active_energy_kcal": 500,
                "distance_km": 8.0,
            })
            self.assertNotIn("today_active_energy_kcal", saved)
            self.assertNotIn("today_distance_km", saved)
            self.assertEqual(saved["updated_at"], "2026-12-19T18:30:00+05:30")

            # Same ping again is a no-op.
            changed, message = update_health.apply_health_payload(
                {"steps": "10,482", "date": "2026-12-19"}, data_dir, NOW, TZ
            )
            self.assertFalse(changed)
            self.assertIn("unchanged", message)

    def test_energy_only_new_day_preserves_steps_streak_and_unknown_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            for day, steps in (("2026-12-17", 3000), ("2026-12-18", 4000), ("2026-12-19", 5000)):
                update_health.apply_health_payload(
                    {"date": day, "steps": steps}, data_dir, NOW, TZ
                )
            changed, _ = update_health.apply_health_payload(
                {"date": "2026-12-20", "active_energy_kcal": 320},
                data_dir,
                NOW + timedelta(days=1),
                TZ,
            )
            self.assertTrue(changed)
            saved = json.loads((data_dir / "fitness.json").read_text(encoding="utf-8"))
            self.assertNotIn("today", saved)
            self.assertEqual(saved["today_active_energy_kcal"], 320)
            self.assertEqual(saved["streak_days"], 3)
            sunday = saved["week"][6]
            self.assertEqual(sunday["date"], "2026-12-20")
            self.assertNotIn("value", sunday)
            self.assertNotIn("steps", sunday)
            self.assertEqual(sunday["active_energy_kcal"], 320)
            self.assertEqual(saved["history"]["2026-12-19"], 5000)
            self.assertNotIn("2026-12-20", saved["history"])

    def test_next_day_delta_and_streak(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            now = NOW
            update_health.apply_health_payload({"steps": 10482}, data_dir, now, TZ)
            nxt = now + timedelta(days=1)
            changed, _ = update_health.apply_health_payload(
                {"steps": 9000, "date": "2026-12-20"}, data_dir, nxt, TZ
            )
            self.assertTrue(changed)
            saved = json.loads((data_dir / "fitness.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["today"], 9000)
            self.assertEqual(saved["vs_yesterday_pct"], -14)
            self.assertEqual(saved["streak_days"], 2)
            self.assertEqual(saved["today_index"], 6)
            self.assertEqual([d.get("value") for d in saved["week"]], [None, None, None, None, None, 10500, 9000])
            self.assertEqual(saved["updated_at"], nxt.isoformat(timespec="seconds"))

    def test_missing_date_uses_local_today(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            # 20:00 UTC is already the next day in IST.
            now = datetime(2026, 12, 19, 20, 0, tzinfo=timezone.utc)
            changed, _ = update_health.apply_health_payload({"steps": 500}, data_dir, now, TZ)
            self.assertTrue(changed)
            saved = json.loads((data_dir / "fitness.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["history"], {"2026-12-20": 500})

    def test_invalid_payloads_do_not_touch_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            path = data_dir / "fitness.json"
            path.write_text('{"sample": true, "today": 1}\n', encoding="utf-8")
            before = path.read_bytes()
            bad_payloads = [
                None,
                [],
                {},
                {"steps": -1},
                {"steps": 200001},
                {"steps": True},
                {"steps": "abc"},
                {"steps": float("nan")},
                {"active_energy_kcal": -1},
                {"active_energy_kcal": 20001},
                {"distance_km": -0.1},
                {"distance_km": 501},
                {"distance_km": "walked"},
                {"steps": 100, "active_energy_kcal": -5},
                {"steps": 100, "distance_km": 999},
                {"steps": 100, "date": "2026/12/19"},
                {"steps": 100, "date": "2026-02-30"},
                {"steps": 100, "date": "2027-01-01"},
                {"steps": 100, "date": "2026-11-01"},
            ]
            for payload in bad_payloads:
                changed, message = update_health.apply_health_payload(payload, data_dir, NOW, TZ)
                self.assertFalse(changed, payload)
                self.assertIn("ignored", message)
            self.assertEqual(path.read_bytes(), before)

    def test_history_pruned_to_60_days(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            start = datetime(2026, 10, 1, 12, 0, tzinfo=TZ)
            for i in range(61):
                update_health.apply_health_payload(
                    {
                        "steps": 1000 + i * 100,
                        "active_energy_kcal": 200 + i * 10,
                        "distance_km": 1.0 + i / 10,
                        "date": (start + timedelta(days=i)).date().isoformat(),
                    },
                    data_dir,
                    start + timedelta(days=i),
                    TZ,
                )
            saved = json.loads((data_dir / "fitness.json").read_text(encoding="utf-8"))
            self.assertEqual(len(saved["history"]), 60)
            self.assertEqual(len(saved["active_energy_history"]), 60)
            self.assertEqual(len(saved["distance_history"]), 60)
            self.assertEqual(min(saved["history"]), "2026-10-02")
            self.assertEqual(max(saved["history"]), "2026-11-30")

    def test_health_export_backfills_three_rounded_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            archive = Path(tmp) / "export.zip"
            xml = """<?xml version="1.0" encoding="UTF-8"?>
<HealthData><Record type="HKQuantityTypeIdentifierStepCount"
 sourceName="Test Phone" startDate="2023-08-03 10:00:00 +0530" value="100" />
<Record type="HKQuantityTypeIdentifierStepCount"
 sourceName="Test Phone" startDate="2026-12-19 10:00:00 +0530" value="249" />
<Record type="HKQuantityTypeIdentifierStepCount"
 sourceName="Test Phone" startDate="2026-12-19 11:00:00 +0530" value="300" />
<Record type="HKQuantityTypeIdentifierActiveEnergyBurned" unit="kcal"
 sourceName="Test Phone" startDate="2023-08-03 10:00:00 +0530" value="50.2" />
<Record type="HKQuantityTypeIdentifierActiveEnergyBurned" unit="kcal"
 sourceName="Test Phone" startDate="2026-12-19 10:00:00 +0530" value="211.4" />
<Record type="HKQuantityTypeIdentifierActiveEnergyBurned" unit="kcal"
 sourceName="Test Phone" startDate="2026-12-19 11:00:00 +0530" value="250.3" />
<Record type="HKQuantityTypeIdentifierDistanceWalkingRunning" unit="km"
 sourceName="Test Phone" startDate="2023-08-03 10:00:00 +0530" value="0.4" />
<Record type="HKQuantityTypeIdentifierDistanceWalkingRunning" unit="km"
 sourceName="Test Phone" startDate="2026-12-19 10:00:00 +0530" value="0.7" />
<Record type="HKQuantityTypeIdentifierDistanceWalkingRunning" unit="km"
 sourceName="Test Phone" startDate="2026-12-19 11:00:00 +0530" value="0.75" />
<Record type="HKQuantityTypeIdentifierHeartRate"
 startDate="2026-12-19 11:00:00 +0530" value="999" />
</HealthData>"""
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("apple_health_export/export.xml", xml)
            changed, message = update_health.import_health_export(archive, data_dir, NOW, TZ)
            self.assertTrue(changed)
            self.assertIn("2 rounded daily", message)
            saved_text = (data_dir / "fitness.json").read_text()
            saved = json.loads(saved_text)
            self.assertEqual(saved["history"], {"2023-08-03": 100, "2026-12-19": 500})
            self.assertEqual(saved["active_energy_history"], {
                "2023-08-03": 50,
                "2026-12-19": 460,
            })
            self.assertEqual(saved["distance_history"], {
                "2023-08-03": 0.4,
                "2026-12-19": 1.5,
            })
            self.assertEqual(saved["today"], 500)
            self.assertEqual(saved["today_active_energy_kcal"], 460)
            self.assertEqual(saved["today_distance_km"], 1.5)
            for raw in ["sourceName", "Test Phone", "HeartRate", "HKQuantityType"]:
                self.assertNotIn(raw, saved_text)

    def test_health_export_missing_metric_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            data_dir.mkdir()
            path = data_dir / "fitness.json"
            path.write_text('{"sample": false, "today": 1000}')
            archive = Path(tmp) / "export.zip"
            xml = """<HealthData>
<Record type="HKQuantityTypeIdentifierStepCount"
 startDate="2026-12-19 10:00:00 +0530" value="1000" />
<Record type="HKQuantityTypeIdentifierActiveEnergyBurned" unit="kcal"
 startDate="2026-12-19 10:00:00 +0530" value="300" />
</HealthData>"""
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("apple_health_export/export.xml", xml)
            with self.assertRaisesRegex(ValueError, "missing valid records for distance"):
                update_health.import_health_export(archive, data_dir, NOW, TZ)
            self.assertEqual(path.read_text(), '{"sample": false, "today": 1000}')

    def test_health_export_retains_latest_60_recorded_days(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            archive = Path(tmp) / "export.zip"
            rows = []
            for day in range(1, 32):
                rows.append(
                    f'<Record type="HKQuantityTypeIdentifierStepCount" '
                    f'startDate="2026-10-{day:02d} 10:00:00 +0530" value="{1000 + day * 100}" />'
                )
                rows.append(
                    f'<Record type="HKQuantityTypeIdentifierActiveEnergyBurned" unit="kcal" '
                    f'startDate="2026-10-{day:02d} 10:00:00 +0530" value="{200 + day}" />'
                )
                rows.append(
                    f'<Record type="HKQuantityTypeIdentifierDistanceWalkingRunning" unit="km" '
                    f'startDate="2026-10-{day:02d} 10:00:00 +0530" value="{1 + day / 10}" />'
                )
            rows.extend(
                [
                    '<Record type="HKQuantityTypeIdentifierStepCount" '
                    'startDate="2026-12-01 10:00:00 +0530" value="3000" />',
                    '<Record type="HKQuantityTypeIdentifierActiveEnergyBurned" unit="kcal" '
                    'startDate="2026-12-01 10:00:00 +0530" value="320" />',
                    '<Record type="HKQuantityTypeIdentifierDistanceWalkingRunning" unit="km" '
                    'startDate="2026-12-01 10:00:00 +0530" value="2.4" />',
                ]
            )
            xml = "<HealthData>" + "".join(rows) + "</HealthData>"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("apple_health_export/export.xml", xml)
            changed, _ = update_health.import_health_export(archive, data_dir, NOW, TZ)
            self.assertTrue(changed)
            saved = json.loads((data_dir / "fitness.json").read_text())
            self.assertEqual(len(saved["history"]), 32)
            self.assertEqual(len(saved["active_energy_history"]), 32)
            self.assertEqual(len(saved["distance_history"]), 32)
            self.assertEqual(min(saved["history"]), "2026-10-01")
            self.assertEqual(max(saved["history"]), "2026-12-01")
            self.assertTrue(all(value % 100 == 0 for value in saved["history"].values()))
            self.assertTrue(all(value % 10 == 0 for value in saved["active_energy_history"].values()))
            self.assertTrue(all(
                round(value * 10, 6) == int(round(value * 10))
                for value in saved["distance_history"].values()
            ))

    def test_history_prunes_across_all_metric_dates(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            start = datetime(2026, 10, 1, 12, 0, tzinfo=TZ)
            # 60 days of steps, then an energy-only day pushes the oldest out.
            for i in range(60):
                update_health.apply_health_payload(
                    {
                        "steps": 1000 + i * 100,
                        "date": (start + timedelta(days=i)).date().isoformat(),
                    },
                    data_dir,
                    start + timedelta(days=i),
                    TZ,
                )
            update_health.apply_health_payload(
                {
                    "active_energy_kcal": 300,
                    "date": (start + timedelta(days=60)).date().isoformat(),
                },
                data_dir,
                start + timedelta(days=60),
                TZ,
            )
            saved = json.loads((data_dir / "fitness.json").read_text(encoding="utf-8"))
            self.assertEqual(len(saved["history"]), 59)
            self.assertEqual(min(saved["history"]), "2026-10-02")
            self.assertEqual(saved["active_energy_history"], {"2026-11-30": 300})
            self.assertEqual(saved["week"][0]["active_energy_kcal"], 300)
            self.assertNotIn("today", saved)

    def test_invalid_health_export_does_not_touch_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            data_dir.mkdir()
            path = data_dir / "fitness.json"
            path.write_text('{"sample": true, "today": 0}')
            archive = Path(tmp) / "empty.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("apple_health_export/export.xml", "<HealthData />")
            with self.assertRaisesRegex(ValueError, "missing valid records"):
                update_health.import_health_export(archive, data_dir, NOW, TZ)
            self.assertEqual(path.read_text(), '{"sample": true, "today": 0}')

    def test_cli_ignores_bad_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                update_health.main(["--payload", "{not json", "--data-dir", tmp]), 0
            )
            self.assertEqual(
                update_health.main(["--payload", '{"steps": 1234}', "--data-dir", tmp, "--now", "2026-12-19T18:30:00+05:30"]),
                0,
            )
            saved = json.loads((Path(tmp) / "fitness.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["today"], 1200)

    def test_cli_goal_flags_configure_fitness_goals(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                update_health.main(
                    [
                        "--payload",
                        '{"steps": 1234, "active_energy_kcal": 321, "distance_km": 4.2}',
                        "--data-dir",
                        tmp,
                        "--now",
                        "2026-12-19T18:30:00+05:30",
                        "--goal-steps",
                        "12000",
                        "--goal-active-energy-kcal",
                        "600",
                        "--goal-distance-km",
                        "10",
                    ]
                ),
                0,
            )
            saved = json.loads((Path(tmp) / "fitness.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["goals"], {
                "steps": 12000,
                "active_energy_kcal": 600,
                "distance_km": 10.0,
            })
            self.assertEqual(saved["today"], 1200)
            self.assertEqual(saved["today_active_energy_kcal"], 320)
            self.assertEqual(saved["today_distance_km"], 4.2)


class SaveHeadersTests(unittest.TestCase):
    def test_hevy_token_extraction(self):
        curl = (
            "curl 'https://api.hevyapp.com/user_workouts_paged' \\\n"
            "  -H 'authorization: Bearer abc.def.ghi' \\\n"
            "  -H 'x-api-key: shelobs_hevy_web'"
        )
        self.assertEqual(save_headers.extract_hevy_token(curl), "Bearer abc.def.ghi")
        self.assertEqual(save_headers.extract_hevy_token("abc.def.ghi"), "Bearer abc.def.ghi")
        self.assertEqual(
            save_headers.extract_hevy_token("authorization: Bearer abc.def"),
            "Bearer abc.def",
        )
        with self.assertRaises(ValueError):
            save_headers.extract_hevy_token("curl 'https://example.com' -H 'cookie: x'")
        with self.assertRaises(ValueError):
            save_headers.extract_hevy_token("Bearer two words")
        with self.assertRaises(ValueError):
            save_headers.extract_hevy_token("Bearer null")

    def test_write_private_permissions_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "cfg"
            target = cfg / "hevy_token.txt"
            save_headers.write_private(target, "Bearer x\n")
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(cfg.stat().st_mode), 0o700)

            input_file = Path(tmp) / "token.txt"
            input_file.write_text("Bearer token\n", encoding="utf-8")
            code = save_headers.main(
                ["hevy", "--file", str(input_file), "--config-dir", str(cfg)]
            )
            self.assertEqual(code, 0)
            self.assertEqual((cfg / "hevy_token.txt").read_text(), "Bearer token\n")


X_CURL_TEMPLATE = (
    "curl 'https://x.com/i/api/graphql/AbC123/ContentPostListQuery?{query}' \\\n"
    "  -H 'authorization: Bearer AAAA_SECRET' \\\n"
    "  -H 'cookie: auth_token=TOKEN_SECRET; ct0=csrf123; lang=en' \\\n"
    "  -H 'x-csrf-token: csrf123' \\\n"
    "  -H 'x-twitter-auth-type: OAuth2Session' \\\n"
    "  -H 'x-twitter-active-user: yes' \\\n"
    "  -H 'x-twitter-client-language: en' \\\n"
    "  -H 'user-agent: Mozilla/5.0' \\\n"
    "  -H 'content-type: application/json' \\\n"
    "  -H 'accept-encoding: gzip, deflate, br' \\\n"
    "  --compressed"
)


def make_x_curl(variables=None, query=None):
    if variables is not None:
        query = urllib.parse.urlencode(
            {"variables": json.dumps(variables), "features": json.dumps({"premium": True})}
        )
    return X_CURL_TEMPLATE.format(query=query or "")


GOOD_X_CONFIG = {
    "method": "GET",
    "url": "https://x.com/i/api/graphql/AbC123/ContentPostListQuery",
    "params": {"features": "{\"premium\":true}"},
    "body": None,
    "variables": {
        "from_time": "2026-11-21T00:00:00.000Z",
        "to_time": "2026-12-19T23:59:59.999Z",
        "max_results": 1000,
        "query_page_size": 100,
    },
    "headers": {
        "authorization": "Bearer AAAA_SECRET",
        "cookie": "auth_token=TOKEN_SECRET; ct0=csrf123",
        "x-csrf-token": "csrf123",
        "accept": "*/*",
    },
}


class SiteAnalyticsTests(unittest.TestCase):
    def _reports(self):
        current = {"rows": [{"metricValues": [{"value": "2100"}, {"value": "900"}]}]}
        previous = {"rows": [{"metricValues": [{"value": "1500"}, {"value": "600"}]}]}
        daily = {
            "rows": [
                {"dimensionValues": [{"value": "20261218"}], "metricValues": [{"value": "120"}]},
                {"dimensionValues": [{"value": "20261217"}], "metricValues": [{"value": "80"}]},
                {"dimensionValues": [{"value": "20261217"}], "metricValues": [{"value": "20"}]},
                {"dimensionValues": [{"value": "bad"}], "metricValues": [{"value": "99"}]},
            ]
        }
        top = {
            "rows": [
                {
                    "dimensionValues": [{"value": "/life/"}],
                    "metricValues": [{"value": "420"}],
                }
            ]
        }
        return current, previous, daily, top

    def test_summarize_ga4(self):
        current, previous, daily, top = self._reports()
        result = analytics_sync.summarize_ga4(current, previous, daily, top, NOW, TZ)
        self.assertFalse(result["sample"])
        self.assertEqual(result["site"], "sambharia.com")
        self.assertEqual(result["period_days"], 28)
        self.assertEqual(result["pageviews"], 2100)
        self.assertEqual(result["visitors"], 900)
        self.assertEqual(result["pageviews_delta_pct"], 40)
        self.assertEqual(result["visitors_delta_pct"], 50)
        self.assertEqual(result["top_page"], {"path": "/life/", "views": 420})
        self.assertEqual(len(result["daily"]), 28)
        # The 28-day chart ends yesterday and aligns with the GA4 report.
        self.assertEqual(result["daily"][-1], {"date": "2026-12-18", "views": 120})
        self.assertEqual(result["daily"][-2], {"date": "2026-12-17", "views": 100})
        self.assertEqual(result["daily"][0]["date"], "2026-11-21")

    def test_summarize_ga4_empty_and_zero_previous(self):
        result = analytics_sync.summarize_ga4({}, {}, {}, {}, NOW, TZ)
        self.assertEqual(result["pageviews"], 0)
        self.assertEqual(result["visitors"], 0)
        self.assertEqual(result["pageviews_delta_pct"], 0)
        self.assertEqual(result["visitors_delta_pct"], 0)
        self.assertIsNone(result["top_page"])
        self.assertEqual(len(result["daily"]), 28)
        self.assertTrue(all(day["views"] == 0 for day in result["daily"]))

    def test_pct_delta(self):
        self.assertEqual(analytics_sync._pct_delta(2100, 1500), 40)
        self.assertEqual(analytics_sync._pct_delta(900, 1000), -10)
        self.assertEqual(analytics_sync._pct_delta(100, 0), 0)
        self.assertEqual(analytics_sync._pct_delta(0, 0), 0)

    def _fake_opener(self, calls=None):
        def opener(url, headers, body):
            if calls is not None:
                calls.append((url, headers, body))
            self.assertEqual(headers["Authorization"], "Bearer tok")
            dims = [d["name"] for d in body.get("dimensions", [])]
            ranges = body["dateRanges"][0]
            if dims == ["date"]:
                return {
                    "rows": [
                        {
                            "dimensionValues": [{"value": "20261218"}],
                            "metricValues": [{"value": "120"}],
                        }
                    ]
                }
            if dims == ["pagePath"]:
                return {
                    "rows": [
                        {
                            "dimensionValues": [{"value": "/life/"}],
                            "metricValues": [{"value": "420"}],
                        }
                    ]
                }
            if ranges["startDate"] == "56daysAgo":
                return {"rows": [{"metricValues": [{"value": "1500"}, {"value": "600"}]}]}
            return {"rows": [{"metricValues": [{"value": "2100"}, {"value": "900"}]}]}

        return opener

    def test_sync_analytics_writes_snapshot_and_caches_daily(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_dir = tmp_path / "cfg"
            data_dir = tmp_path / "data"
            data_dir.mkdir()
            (cfg_dir).mkdir()
            key_path = cfg_dir / "ga4_service_account.json"
            key_path.write_text("{}", encoding="utf-8")
            config = {"ga4_property_id": "123456789"}
            calls = []

            changed = analytics_sync.sync_analytics(
                config,
                cfg_dir,
                data_dir,
                NOW,
                TZ,
                token_provider=lambda: "tok",
                api_opener=self._fake_opener(calls),
            )
            self.assertTrue(changed)
            saved = json.loads((data_dir / "site.json").read_text(encoding="utf-8"))
            self.assertFalse(saved["sample"])
            self.assertEqual(saved["pageviews"], 2100)
            self.assertEqual(saved["visitors"], 900)
            self.assertEqual(saved["top_page"]["path"], "/life/")
            self.assertEqual(saved["updated_at"], "2026-12-19T18:30:00+05:30")
            self.assertEqual(len(calls), 4)
            self.assertIn("123456789", calls[0][0])
            self.assertFalse((data_dir / "analytics.json").exists())
            with self.assertLogs("life-sync", level="INFO") as logs:
                skipped = analytics_sync.sync_analytics(
                    config,
                    cfg_dir,
                    data_dir,
                    NOW,
                    TZ,
                    token_provider=lambda: self.fail("should skip before auth"),
                    api_opener=lambda *a: self.fail("should skip before fetch"),
                )
            self.assertFalse(skipped)
            self.assertTrue(any("already synced today" in m for m in logs.output))

            # Force refetch with identical numbers: no rewrite, no churn.
            before = (data_dir / "site.json").read_bytes()
            unchanged = analytics_sync.sync_analytics(
                config,
                cfg_dir,
                data_dir,
                NOW,
                TZ,
                force=True,
                token_provider=lambda: "tok",
                api_opener=self._fake_opener(),
            )
            self.assertFalse(unchanged)
            self.assertEqual((data_dir / "site.json").read_bytes(), before)

    def test_sync_analytics_keeps_snapshot_on_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_dir = tmp_path / "cfg"
            data_dir = tmp_path / "data"
            data_dir.mkdir()
            cfg_dir.mkdir()
            (cfg_dir / "ga4_service_account.json").write_text("{}", encoding="utf-8")
            path = data_dir / "site.json"
            path.write_text('{"sample": false, "pageviews": 7}\n', encoding="utf-8")
            before = path.read_bytes()
            config = {"ga4_property_id": "123456789"}

            def denied(url, headers, body):
                raise analytics_sync.AnalyticsError("HTTP 403 forbidden", status=403)

            with self.assertLogs("life-sync", level="ERROR") as logs:
                changed = analytics_sync.sync_analytics(
                    config,
                    cfg_dir,
                    data_dir,
                    NOW,
                    TZ,
                    force=True,
                    token_provider=lambda: "tok",
                    api_opener=denied,
                )
            self.assertFalse(changed)
            self.assertEqual(path.read_bytes(), before)
            self.assertTrue(any("STOP" in m for m in logs.output))

            with self.assertLogs("life-sync", level="WARNING") as logs:
                changed = analytics_sync.sync_analytics(
                    config,
                    cfg_dir,
                    data_dir,
                    NOW,
                    TZ,
                    force=True,
                    token_provider=lambda: "tok",
                    api_opener=lambda *a: (_ for _ in ()).throw(RuntimeError("boom")),
                )
            self.assertFalse(changed)
            self.assertEqual(path.read_bytes(), before)

            with self.assertLogs("life-sync", level="WARNING") as logs:
                changed = analytics_sync.sync_analytics(
                    config,
                    cfg_dir,
                    data_dir,
                    NOW,
                    TZ,
                    force=True,
                    token_provider=lambda: (_ for _ in ()).throw(RuntimeError("bad key")),
                    api_opener=self._fake_opener(),
                )
            self.assertFalse(changed)
            self.assertEqual(path.read_bytes(), before)
            self.assertTrue(any("could not authenticate" in m for m in logs.output))

    def test_sync_analytics_requires_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_dir = tmp_path / "cfg"
            data_dir = tmp_path / "data"
            data_dir.mkdir()
            cfg_dir.mkdir()
            self.assertTrue(
                analytics_sync.sync_analytics({}, cfg_dir, data_dir, NOW, TZ)
            )
            sample = json.loads((data_dir / "site.json").read_text())
            self.assertTrue(sample["sample"])
            self.assertEqual(sample["daily"], [])
            self.assertEqual(sample["pageviews"], 0)
            (cfg_dir / "ga4_service_account.json").write_text("{}", encoding="utf-8")
            with self.assertLogs("life-sync", level="WARNING") as logs:
                self.assertTrue(
                    analytics_sync.sync_analytics(
                        {"ga4_property_id": "G-NY98ZNQCHH"},
                        cfg_dir,
                        data_dir,
                        NOW,
                        TZ,
                    )
                )
            self.assertTrue(any("numeric GA4 property id" in m for m in logs.output))
            (cfg_dir / "ga4_service_account.json").unlink()
            self.assertTrue(
                analytics_sync.sync_analytics(
                    {"ga4_property_id": "123456789"}, cfg_dir, data_dir, NOW, TZ
                )
            )
            self.assertTrue(json.loads((data_dir / "site.json").read_text())["sample"])



class XAnalyticsTests(unittest.TestCase):
    def _payload(self):
        return {
            "data": {
                "viewer_v2": {
                    "user_results": {
                        "result": {
                            "tweets_results": [
                                {
                                    "result": {
                                        "__typename": "Tweet",
                                        "rest_id": "100",
                                        "legacy": {
                                            "created_at": "Fri Dec 18 12:00:00 +0000 2026",
                                            "full_text": "Hello world\nsecond line",
                                            "favorite_count": 5,
                                            "reply_count": 1,
                                            "retweet_count": 2,
                                            "bookmark_count": 3,
                                        },
                                        "organic_metrics_total": [
                                            {"metric_type": "Impressions", "metric_value": 1200},
                                            {"metric_type": "Engagements", "metric_value": 80},
                                            {"metric_type": "Likes", "metric_value": 40},
                                            {"metric_type": "Bookmark", "metric_value": 7},
                                        ],
                                    }
                                },
                                {
                                    "result": {
                                        "__typename": "TweetWithVisibilityResults",
                                        "tweet": {
                                            "__typename": "Tweet",
                                            "rest_id": "101",
                                            "legacy": {
                                                "created_at": "Tue Nov 10 12:00:00 +0000 2026",
                                                "full_text": "Previous window",
                                            },
                                            "organic_metrics_total": [
                                                {"metric_type": "Impressions", "metric_value": "600"},
                                                {"metric_type": "Engagements", "metric_value": "30"},
                                            ],
                                        },
                                    }
                                },
                                {
                                    "result": {
                                        "__typename": "Tweet",
                                        "rest_id": "102",
                                        "legacy": {
                                            "created_at": "Sun Nov 01 12:00:00 +0000 2026",
                                            "full_text": "Too old",
                                        },
                                    }
                                },
                                {
                                    "result": {
                                        "__typename": "Tweet",
                                        "rest_id": "103",
                                        "legacy": {"full_text": "No date"},
                                    }
                                },
                                {"result": {"__typename": "TweetTombstone"}},
                            ]
                        }
                    }
                }
            }
        }

    def test_parse_current_content_page_schema(self):
        payload = self._payload()
        entries = payload["data"]["viewer_v2"]["user_results"]["result"]["tweets_results"]
        tweet = entries[0]["result"]
        tweet["details"] = {
            "created_at_ms": int(datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc).timestamp() * 1000),
            "full_text": tweet["legacy"]["full_text"],
        }
        del tweet["legacy"]
        posts = analytics_sync.parse_x_posts(payload)
        self.assertEqual(posts[0]["created_at"], datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc))
        self.assertEqual(posts[0]["text"], "Hello world\nsecond line")
        self.assertEqual(posts[0]["impressions"], 1200)

    def test_parse_x_posts(self):
        posts = analytics_sync.parse_x_posts(self._payload())
        self.assertEqual([p["id"] for p in posts], ["100", "101", "102"])
        first = posts[0]
        self.assertEqual(first["impressions"], 1200)
        self.assertEqual(first["engagements"], 80)
        self.assertEqual(first["likes"], 40)
        self.assertEqual(first["bookmarks"], 7)
        self.assertEqual(first["retweets"], 2)  # legacy fallback
        self.assertEqual(first["replies"], 1)
        self.assertEqual(first["url"], "https://x.com/i/status/100")
        self.assertEqual(first["created_at"], datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc))

    def test_summarize_x_posts(self):
        posts = analytics_sync.parse_x_posts(self._payload())
        result = analytics_sync.summarize_x_posts(posts, NOW, TZ)
        self.assertFalse(result["sample"])
        self.assertEqual(result["handle"], "sambharia")
        self.assertEqual(result["platform"], "X")
        self.assertEqual(result["period_days"], 28)
        self.assertEqual(result["posts"], 1)
        self.assertEqual(result["impressions"], 1200)
        self.assertEqual(result["impressions_delta_pct"], 100)
        self.assertEqual(result["engagements"], 80)
        self.assertEqual(result["engagements_delta_pct"], 167)
        self.assertEqual(result["engagement_rate_pct"], 6.7)
        self.assertEqual(
            result["top_post"],
            {
                "text": "Hello world second line",
                "url": "https://x.com/i/status/100",
                "impressions": 1200,
                "engagements": 80,
            },
        )
        self.assertEqual(len(result["daily"]), 28)
        self.assertEqual(result["daily"][-1]["date"], "2026-12-19")
        self.assertEqual(result["daily"][-2], {"date": "2026-12-18", "views": 1200})

    def test_summarize_x_posts_empty_and_clean_text(self):
        self.assertIsNone(analytics_sync.summarize_x_posts([], NOW, TZ))
        long_text = "a" * 200
        self.assertEqual(len(analytics_sync._clean_post_text(long_text)), 160)
        self.assertTrue(analytics_sync._clean_post_text(long_text).endswith("…"))

    def test_validate_x_config(self):
        current = dict(
            GOOD_X_CONFIG,
            url="https://api.x.com/graphql/Current123/contentPageQuery",
        )
        self.assertEqual(analytics_sync.validate_x_config(current)["url"], current["url"])
        with self.assertRaises(ValueError):
            analytics_sync.validate_x_config(dict(current, url="https://example.com/graphql/a/contentPageQuery"))
        cfg = analytics_sync.validate_x_config(GOOD_X_CONFIG)
        self.assertEqual(cfg["method"], "GET")
        self.assertEqual(cfg["params"]["features"], "{\"premium\":true}")
        self.assertIn("authorization", cfg["headers"])

        for broken in [
            None,
            {},
            dict(GOOD_X_CONFIG, url="http://x.com/i/api/graphql/a/ContentPostListQuery"),
            dict(GOOD_X_CONFIG, headers={"authorization": "Bearer x", "cookie": "ct0=1"}),
            dict(
                GOOD_X_CONFIG,
                headers={
                    "authorization": "Bearer x",
                    "cookie": "auth_token=a; lang=en",
                    "x-csrf-token": "1",
                },
            ),
            dict(GOOD_X_CONFIG, variables=["bad"]),
        ]:
            with self.assertRaises(ValueError):
                analytics_sync.validate_x_config(broken)

    def test_prepare_x_request_get_and_post(self):
        url, method, headers, body = analytics_sync.prepare_x_request(GOOD_X_CONFIG, NOW)
        self.assertEqual(method, "GET")
        self.assertIsNone(body)
        self.assertEqual(headers["x-csrf-token"], "csrf123")
        self.assertEqual(headers["accept"], "*/*")
        parts = urllib.parse.urlsplit(url)
        self.assertEqual(parts.path, "/i/api/graphql/AbC123/ContentPostListQuery")
        query = dict(urllib.parse.parse_qsl(parts.query))
        self.assertIn("features", query)
        variables = json.loads(query["variables"])
        self.assertEqual(variables["from_time"], "2026-10-24T13:00:00.000Z")
        self.assertEqual(variables["to_time"], "2026-12-19T13:00:00.000Z")
        self.assertEqual(variables["max_results"], 1000)

        cfg = dict(GOOD_X_CONFIG, method="POST", body={"features": "{}", "queryId": "q"})
        cfg["variables"] = dict(GOOD_X_CONFIG["variables"], cursor="drop-me")
        url, method, headers, body = analytics_sync.prepare_x_request(cfg, NOW)
        self.assertEqual(method, "POST")
        self.assertEqual(url, GOOD_X_CONFIG["url"])
        sent = json.loads(body.decode("utf-8"))
        self.assertEqual(sent["features"], "{}")
        self.assertEqual(sent["queryId"], "q")
        self.assertNotIn("cursor", sent["variables"])
        self.assertEqual(sent["variables"]["from_time"], "2026-10-24T13:00:00.000Z")

    def test_fetch_x_posts_and_errors(self):
        seen = {}

        def opener(request, timeout=30):
            seen["url"] = request.full_url
            seen["headers"] = {k.lower(): v for k, v in request.header_items()}
            return io.BytesIO(json.dumps(self._payload()).encode("utf-8"))

        posts = analytics_sync.fetch_x_posts(GOOD_X_CONFIG, NOW, opener=opener)
        self.assertEqual(len(posts), 3)
        self.assertIn("ContentPostListQuery", seen["url"])
        self.assertEqual(seen["headers"]["x-csrf-token"], "csrf123")
        self.assertEqual(seen["headers"]["authorization"], "Bearer AAAA_SECRET")

        def status_error(code):
            def opener(request, timeout=30):
                raise urllib.error.HTTPError(request.full_url, code, "err", {}, None)

            return opener

        with self.assertRaises(analytics_sync.XAuthError):
            analytics_sync.fetch_x_posts(GOOD_X_CONFIG, NOW, opener=status_error(401))
        with self.assertRaises(analytics_sync.XAuthError):
            analytics_sync.fetch_x_posts(GOOD_X_CONFIG, NOW, opener=status_error(403))
        with self.assertRaises(analytics_sync.XQueryError):
            analytics_sync.fetch_x_posts(GOOD_X_CONFIG, NOW, opener=status_error(404))
        with self.assertRaises(analytics_sync.AnalyticsError):
            analytics_sync.fetch_x_posts(GOOD_X_CONFIG, NOW, opener=status_error(429))

        def graphql_error(errors):
            def opener(request, timeout=30):
                return io.BytesIO(json.dumps({"errors": errors}).encode("utf-8"))

            return opener

        with self.assertRaises(analytics_sync.XAuthError):
            analytics_sync.fetch_x_posts(
                GOOD_X_CONFIG, NOW, opener=graphql_error([{"message": "Authorization: denied"}])
            )
        with self.assertRaises(analytics_sync.XQueryError):
            analytics_sync.fetch_x_posts(
                GOOD_X_CONFIG, NOW, opener=graphql_error([{"message": "bad query"}])
            )

    def _post(self, post_id, created, impressions, engagements):
        return {
            "id": post_id,
            "created_at": created,
            "text": "Post " + post_id,
            "url": f"https://x.com/i/status/{post_id}",
            "impressions": impressions,
            "engagements": engagements,
            "likes": engagements // 2,
            "retweets": 0,
            "replies": 0,
            "bookmarks": 0,
        }

    def test_sync_x_writes_snapshot_and_caches_daily(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = tmp_path / "data"
            data_dir.mkdir()
            config_path = tmp_path / "x_analytics.json"
            config_path.write_text(json.dumps(GOOD_X_CONFIG), encoding="utf-8")
            posts = [
                self._post("1", NOW - timedelta(days=1), 1000, 30),
                self._post("2", NOW - timedelta(days=30), 500, 10),
            ]
            changed = analytics_sync.sync_x(
                config_path, data_dir, NOW, TZ, fetcher=lambda cfg: posts
            )
            self.assertTrue(changed)
            saved = json.loads((data_dir / "x.json").read_text(encoding="utf-8"))
            self.assertFalse(saved["sample"])
            self.assertEqual(saved["impressions"], 1000)
            self.assertEqual(saved["engagements"], 30)
            self.assertEqual(saved["posts"], 1)
            self.assertEqual(saved["impressions_delta_pct"], 100)
            self.assertEqual(saved["updated_at"], "2026-12-19T18:30:00+05:30")

            with self.assertLogs("life-sync", level="INFO") as logs:
                skipped = analytics_sync.sync_x(
                    config_path,
                    data_dir,
                    NOW,
                    TZ,
                    fetcher=lambda cfg: self.fail("should skip today"),
                )
            self.assertFalse(skipped)
            self.assertTrue(any("already synced today" in m for m in logs.output))

    def test_sync_x_keeps_snapshot_on_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_dir = tmp_path / "data"
            data_dir.mkdir()
            path = data_dir / "x.json"
            path.write_text('{"sample": false, "impressions": 5}\n', encoding="utf-8")
            before = path.read_bytes()
            config_path = tmp_path / "x_analytics.json"
            config_path.write_text(json.dumps(GOOD_X_CONFIG), encoding="utf-8")

            for exc, expected in [
                (analytics_sync.XAuthError("HTTP 401"), "STOP"),
                (analytics_sync.XQueryError("HTTP 404"), "STOP"),
                (RuntimeError("network down"), "fetch failed"),
            ]:
                with self.assertLogs("life-sync", level="INFO") as logs:
                    changed = analytics_sync.sync_x(
                        config_path,
                        data_dir,
                        NOW,
                        TZ,
                        force=True,
                        fetcher=lambda cfg, exc=exc: (_ for _ in ()).throw(exc),
                    )
                self.assertFalse(changed)
                self.assertEqual(path.read_bytes(), before)
                self.assertTrue(any(expected in m for m in logs.output))

            with self.assertLogs("life-sync", level="WARNING") as logs:
                self.assertFalse(
                    analytics_sync.sync_x(
                        config_path, data_dir, NOW, TZ, force=True, fetcher=lambda cfg: []
                    )
                )
            self.assertTrue(any("no posts" in m for m in logs.output))
            self.assertEqual(path.read_bytes(), before)

            self.assertFalse(
                analytics_sync.sync_x(
                    tmp_path / "missing.json", data_dir, NOW, TZ, force=True
                )
            )

            bad_path = tmp_path / "bad.json"
            bad_path.write_text(json.dumps({"headers": []}), encoding="utf-8")
            with self.assertLogs("life-sync", level="WARNING") as logs:
                self.assertFalse(
                    analytics_sync.sync_x(
                        bad_path, data_dir, NOW, TZ, force=True, fetcher=lambda cfg: []
                    )
                )
            self.assertTrue(any("keeping last snapshot" in m for m in logs.output))

    def test_current_x_csv_date_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.csv"
            path.write_text(
                '"Post id","Date","Post text","Impressions"\n'
                '"500","Fri, Dec 18, 2026","Hello","148"\n',
                encoding="utf-8",
            )
            posts = analytics_sync.parse_x_csv(path, TZ)
            self.assertEqual(len(posts), 1)
            self.assertEqual(posts[0]["created_at"].astimezone(TZ).date().isoformat(), "2026-12-18")
            self.assertEqual(posts[0]["impressions"], 148)

    def test_parse_x_csv_and_import(self):
        csv_text = (
            '"Post id","Date","Time","Post text","Impressions","Likes","Engagements","Post link"\n'
            '"500","2026-12-18","14:30","Hello, world","1,200","22","55","https://x.com/sambharia/status/500"\n'
            '"501","Fri Nov 13 10:00:00 +0000 2026","","Previous","300","5","10",""\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            csv_path = tmp_path / "x.csv"
            csv_path.write_text(csv_text, encoding="utf-8")
            posts = analytics_sync.parse_x_csv(csv_path, TZ)
            self.assertEqual({p["id"] for p in posts}, {"500", "501"})
            row = [p for p in posts if p["id"] == "500"][0]
            self.assertEqual(row["impressions"], 1200)
            self.assertEqual(row["engagements"], 55)
            self.assertEqual(row["url"], "https://x.com/sambharia/status/500")
            self.assertEqual(
                row["created_at"], datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)
            )

            data_dir = tmp_path / "data"
            data_dir.mkdir()
            self.assertTrue(analytics_sync.import_x_csv(csv_path, data_dir, NOW, TZ))
            saved = json.loads((data_dir / "x.json").read_text(encoding="utf-8"))
            self.assertFalse(saved["sample"])
            # 501 is in the previous 28-day window, so only 500 is current.
            self.assertEqual(saved["posts"], 1)
            self.assertEqual(saved["impressions"], 1200)
            self.assertEqual(saved["engagements"], 55)
            self.assertEqual(saved["impressions_delta_pct"], 300)
            self.assertEqual(saved["top_post"]["text"], "Hello, world")

            empty = tmp_path / "empty.csv"
            empty.write_text('"Post id","Date","Post text"\n"1","not a date","x"\n', encoding="utf-8")
            with self.assertLogs("life-sync", level="ERROR") as logs:
                self.assertFalse(analytics_sync.import_x_csv(empty, data_dir, NOW, TZ))
            self.assertTrue(any("no usable rows" in m for m in logs.output))


class XAndGA4HeaderTests(unittest.TestCase):
    def test_extract_x_config_from_get_curl(self):
        variables = {
            "from_time": "2026-11-21T00:00:00.000Z",
            "to_time": "2026-12-19T23:59:59.999Z",
            "max_results": 1000,
            "query_page_size": 100,
        }
        curl = make_x_curl(variables=variables)
        config = save_headers.extract_x_config(curl)
        self.assertEqual(config["method"], "GET")
        self.assertEqual(
            config["url"], "https://x.com/i/api/graphql/AbC123/ContentPostListQuery"
        )
        self.assertEqual(config["variables"]["from_time"], "2026-11-21T00:00:00.000Z")
        self.assertIn("features", config["params"])
        self.assertNotIn("variables", config["params"])
        self.assertIsNone(config["body"])
        self.assertEqual(
            config["headers"]["cookie"], "auth_token=TOKEN_SECRET; ct0=csrf123; lang=en"
        )
        self.assertEqual(config["headers"]["authorization"], "Bearer AAAA_SECRET")
        self.assertEqual(config["headers"]["x-csrf-token"], "csrf123")
        self.assertIn("user-agent", config["headers"])
        self.assertNotIn("accept-encoding", config["headers"])
        validated = analytics_sync.validate_x_config(config)
        self.assertEqual(validated["method"], "GET")

    def test_extract_x_config_from_post_curl(self):
        body = {
            "variables": {
                "from_time": "2026-11-21T00:00:00.000Z",
                "to_time": "2026-12-19T23:59:59.999Z",
                "max_results": 1000,
            },
            "features": {"premium": True},
            "queryId": "AbC123",
        }
        curl = (
            "curl 'https://x.com/i/api/graphql/AbC123/ContentPostListQuery' \\\n"
            "  -X POST \\\n"
            "  -H 'authorization: Bearer AAAA_SECRET' \\\n"
            "  -H 'cookie: auth_token=TOKEN_SECRET; ct0=csrf123' \\\n"
            "  -H 'x-csrf-token: csrf123' \\\n"
            "  -H 'content-type: application/json' \\\n"
            "  --data-raw '" + json.dumps(body) + "'"
        )
        config = save_headers.extract_x_config(curl)
        self.assertEqual(config["method"], "POST")
        self.assertEqual(config["body"]["features"], {"premium": True})
        self.assertEqual(config["variables"]["max_results"], 1000)
        self.assertEqual(analytics_sync.validate_x_config(config)["method"], "POST")

    def test_extract_x_config_rejections(self):
        variables = {"from_time": "2026-11-21T00:00:00.000Z", "to_time": "2026-12-19T23:59:59.999Z"}
        good = make_x_curl(variables=variables)
        with self.assertRaises(ValueError):
            save_headers.extract_x_config("not a curl")
        with self.assertRaises(ValueError):
            save_headers.extract_x_config(good.replace("x-csrf-token: csrf123", "x-csrf-token: other"))
        with self.assertRaises(ValueError):
            save_headers.extract_x_config(
                good.replace("auth_token=TOKEN_SECRET; ct0=csrf123", "ct0=csrf123")
            )
        with self.assertRaises(ValueError):
            save_headers.extract_x_config(
                good.replace("https://x.com/i/api/graphql/AbC123/ContentPostListQuery", "https://x.com/i/api/graphql/AbC123/OtherQuery")
            )
        with self.assertRaises(ValueError):
            save_headers.extract_x_config(
                make_x_curl(variables={"max_results": 1000})
            )
        with self.assertRaises(ValueError):
            save_headers.extract_x_config(good.replace("Bearer AAAA_SECRET", "Basic abc"))

    def test_ansi_c_quotes_and_parse_request(self):
        curl = (
            "curl $'https://x.com/i/api/graphql/AbC123/ContentPostListQuery?variables=%7B%7D' \\\n"
            "  -H $'authorization: Bearer AAAA_SECRET' \\\n"
            "  -H $'cookie: auth_token=T; ct0=c' \\\n"
            "  -H $'x-csrf-token: c'\\\n"
            "  --compressed"
        )
        parsed = save_headers.parse_curl_request(curl)
        self.assertEqual(parsed["method"], "GET")
        self.assertEqual(parsed["headers"]["x-csrf-token"], "c")
        self.assertTrue(parsed["url"].startswith("https://x.com/"))

    def test_x_cli_saves_private_config_without_echoing_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = tmp_path / "cfg"
            input_file = tmp_path / "x_curl.txt"
            input_file.write_text(
                make_x_curl(
                    variables={
                        "from_time": "2026-11-21T00:00:00.000Z",
                        "to_time": "2026-12-19T23:59:59.999Z",
                    }
                ),
                encoding="utf-8",
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = save_headers.main(
                    ["x", "--file", str(input_file), "--config-dir", str(cfg)]
                )
            self.assertEqual(code, 0)
            target = cfg / "x_analytics.json"
            self.assertTrue(target.is_file())
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(cfg.stat().st_mode), 0o700)
            saved = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(saved["url"], GOOD_X_CONFIG["url"])
            self.assertNotIn("AAAA_SECRET", out.getvalue())
            self.assertNotIn("TOKEN_SECRET", out.getvalue())

            bad = tmp_path / "bad.txt"
            bad.write_text("curl 'https://example.com'", encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(
                    save_headers.main(
                        ["x", "--file", str(bad), "--config-dir", str(cfg)]
                    ),
                    1,
                )
            self.assertIn("error:", err.getvalue())

    def test_ga4_cli_saves_key_and_property_id(self):
        account = {
            "type": "service_account",
            "client_email": "life-sync@example.iam.gserviceaccount.com",
            "private_key": "-----BEGIN PRIVATE KEY-----\nSECRET_KEY\n-----END PRIVATE KEY-----\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = tmp_path / "cfg"
            cfg.mkdir()
            existing = cfg / "config.json"
            existing.write_text(
                json.dumps({"auto_push": True, "timezone": "Asia/Kolkata"}),
                encoding="utf-8",
            )
            key_file = tmp_path / "key.json"
            key_file.write_text(json.dumps(account), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = save_headers.main(
                    [
                        "ga4",
                        "--file",
                        str(key_file),
                        "--property-id",
                        "123456789",
                        "--config-dir",
                        str(cfg),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertEqual(stat.S_IMODE(cfg.stat().st_mode), 0o700)
            saved_key = cfg / "ga4_service_account.json"
            self.assertEqual(stat.S_IMODE(saved_key.stat().st_mode), 0o600)
            saved_account = json.loads(saved_key.read_text(encoding="utf-8"))
            self.assertEqual(saved_account["client_email"], account["client_email"])
            config = json.loads(existing.read_text(encoding="utf-8"))
            self.assertEqual(config["ga4_property_id"], "123456789")
            self.assertTrue(config["auto_push"])
            self.assertEqual(config["timezone"], "Asia/Kolkata")
            self.assertEqual(stat.S_IMODE(existing.stat().st_mode), 0o600)
            self.assertNotIn("SECRET_KEY", out.getvalue())

            # Property id only (non-interactive stdin empty).
            old_stdin = sys.stdin
            sys.stdin = io.StringIO("")
            try:
                code = save_headers.main(
                    ["ga4", "--property-id", "987654321", "--config-dir", str(cfg)]
                )
            finally:
                sys.stdin = old_stdin
            self.assertEqual(code, 0)
            config = json.loads(existing.read_text(encoding="utf-8"))
            self.assertEqual(config["ga4_property_id"], "987654321")
            self.assertTrue(config["auto_push"])

    def test_ga4_cli_rejects_bad_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = tmp_path / "cfg"
            unknown = tmp_path / "unknown.json"
            unknown.write_text(json.dumps({"type": "authorized_user"}), encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(
                    save_headers.main(["ga4", "--file", str(unknown), "--config-dir", str(cfg)]),
                    1,
                )
            self.assertIn("service account", err.getvalue())
            self.assertFalse((cfg / "ga4_service_account.json").exists())

            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(
                    save_headers.main(
                        ["ga4", "--property-id", "G-NY98ZNQCHH", "--config-dir", str(cfg)]
                    ),
                    1,
                )
            self.assertIn("numeric GA4 property id", err.getvalue())

            err = io.StringIO()
            old_stdin = sys.stdin
            sys.stdin = io.StringIO("")
            try:
                with contextlib.redirect_stderr(err):
                    self.assertEqual(
                        save_headers.main(["ga4", "--config-dir", str(cfg)]),
                        1,
                    )
            finally:
                sys.stdin = old_stdin
            self.assertIn("error:", err.getvalue())


class PublicMediaAndGraphTests(unittest.TestCase):
    def _track(self, video_id, title, artist, album):
        def endpoint(watch=None, browse=None):
            if watch:
                return {"watchEndpoint": {"videoId": watch}}
            return {"browseEndpoint": {"browseId": browse}}

        return {
            "musicResponsiveListItemRenderer": {
                "flexColumns": [
                    {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": title, "navigationEndpoint": endpoint(watch=video_id)}]}}},
                    {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": artist, "navigationEndpoint": endpoint(browse="UCartist")}]}}},
                    {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": album, "navigationEndpoint": endpoint(browse="MPREalbum")}]}}},
                ],
                "thumbnail": {"musicThumbnailRenderer": {"thumbnail": {"thumbnails": [{"url": "https://img/small"}, {"url": "https://img/large"}]}}},
            }
        }

    def _public_profile(self):
        browse = {
            "contents": {
                "x": [
                    {"musicShelfRenderer": {"title": {"runs": [{"text": "Songs on repeat"}]}, "contents": [self._track("vid1", "Song One", "Artist One", "Album One"), self._track("vid2", "Song Two", "Artist Two", "Album Two")]}},
                    {"musicCarouselShelfRenderer": {
                        "header": {"musicCarouselShelfBasicHeaderRenderer": {"title": {"runs": [{"text": "Artists on repeat"}]}}},
                        "contents": [{"musicTwoRowItemRenderer": {"title": {"runs": [{"text": "Artist One", "navigationEndpoint": {"browseEndpoint": {"browseId": "UCartist"}}}]}, "subtitle": {"runs": [{"text": "45 minutes"}]}}}],
                    }},
                ]
            }
        }
        # YouTube's response is hex-escaped JavaScript, not executable JSON.
        escaped = "".join(f"\\x{ord(c):02x}" if c in '{}[]":/' else c for c in json.dumps(browse))
        return "initialData.push({path: '\\/browse', params: JSON.parse('\\x7b\\x7d'), data: '" + escaped + "'});"

    def test_public_profile_parser_and_sync(self):
        payload = media_sync.summarize_public_profile(
            media_sync.extract_ytmusic_browse(self._public_profile()), "UCchannel", "https://music.youtube.com/channel/UCchannel"
        )
        self.assertFalse(payload["sample"])
        self.assertEqual(payload["source"], "public_profile")
        self.assertEqual(payload["history_kind"], "on_repeat")
        self.assertEqual(payload["title"], "Song One")
        self.assertEqual(payload["url"], "https://music.youtube.com/watch?v=vid1")
        self.assertEqual(payload["artist_url"], "https://music.youtube.com/browse/UCartist")
        self.assertEqual(payload["album_url"], "https://music.youtube.com/browse/MPREalbum")
        self.assertEqual(payload["art_url"], "https://img/large")
        self.assertEqual(payload["recent"][0]["url"], "https://music.youtube.com/watch?v=vid2")
        self.assertEqual(payload["artists_on_repeat"][0]["name"], "Artist One")
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            self.assertTrue(media_sync.sync_public_listening(
                {"youtube_music_channel_url": "https://music.youtube.com/channel/UCchannel"},
                data_dir,
                NOW,
                opener=lambda request, timeout=30: io.BytesIO(self._public_profile().encode()),
            ))
            self.assertEqual(json.loads((data_dir / "music.json").read_text())["title"], "Song One")

    def test_listening_art_cache_refreshes_stale_bytes_even_with_current_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            target = repo / "assets/images/life/listening-art.jpg"
            marker = repo / "assets/images/life/.listening-art-source"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"stale-art" * 200)
            # The marker claims the cached file is current, as can happen when
            # a merge replaces the JPEG but leaves local sync bookkeeping alone.
            marker.write_text("https://img/large\n")
            changed = media_sync.sync_listening_art(
                {"art_url": "https://img/large"},
                repo,
                opener=lambda request, timeout=30: io.BytesIO(b"fresh-art" * 200),
            )
            self.assertTrue(changed)
            self.assertEqual(target.read_bytes(), b"fresh-art" * 200)
            self.assertEqual(marker.read_text().strip(), "https://img/large")

    def test_listening_art_cache_skips_identical_bytes_and_heals_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            target = repo / "assets/images/life/listening-art.jpg"
            marker = repo / "assets/images/life/.listening-art-source"
            target.parent.mkdir(parents=True)
            data = b"current-art" * 200
            target.write_bytes(data)
            changed = media_sync.sync_listening_art(
                {"art_url": "https://img/large"},
                repo,
                opener=lambda request, timeout=30: io.BytesIO(data),
            )
            self.assertFalse(changed)
            self.assertEqual(target.read_bytes(), data)
            self.assertEqual(marker.read_text().strip(), "https://img/large")

    def test_listening_art_cache_keeps_last_good_file_on_fetch_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            target = repo / "assets/images/life/listening-art.jpg"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"last-good" * 200)

            def fail(request, timeout=30):
                raise urllib.error.URLError("offline")

            changed = media_sync.sync_listening_art(
                {"art_url": "https://img/large"}, repo, opener=fail
            )
            self.assertFalse(changed)
            self.assertEqual(target.read_bytes(), b"last-good" * 200)

    def test_public_profile_empty_fails_closed(self):
        with self.assertRaises(ValueError):
            media_sync.extract_ytmusic_browse("<html>no response</html>")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "music.json"
            path.write_text('{"sample":false,"title":"keep"}\n')
            self.assertFalse(media_sync.sync_public_listening(
                {"youtube_music_channel_url": "https://music.youtube.com/channel/UC"},
                Path(tmp), NOW,
                opener=lambda request, timeout=30: io.BytesIO(b"bad"),
            ))
            self.assertEqual(json.loads(path.read_text())["title"], "keep")

    def _epub(self, root, expanded=False):
        book = root / "book.epub"
        if book.exists():
            if book.is_dir():
                import shutil
                shutil.rmtree(book)
            else:
                book.unlink()
        container = b'<?xml version="1.0"?><container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>'
        opf = '<package><metadata><meta name="cover" content="cover-image" /></metadata><manifest><item id="cover-image" href="Images/cover.jpg" media-type="image/jpeg"/></manifest></package>'
        cover = b"real-cover-bytes"
        if expanded:
            (book / "META-INF").mkdir(parents=True)
            (book / "OEBPS/Images").mkdir(parents=True)
            (book / "META-INF/container.xml").write_bytes(container)
            (book / "OEBPS/content.opf").write_text(opf)
            (book / "OEBPS/Images/cover.jpg").write_bytes(cover)
        else:
            with zipfile.ZipFile(book, "w") as archive:
                archive.writestr("META-INF/container.xml", container)
                archive.writestr("OEBPS/content.opf", opf)
                archive.writestr("OEBPS/Images/cover.jpg", cover)
        return book

    def test_real_epub_cover_zip_and_expanded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for expanded in (False, True):
                cover = media_sync.extract_epub_cover(self._epub(root, expanded))
                self.assertEqual(cover, (b"real-cover-bytes", "image/jpeg"))
            payload = {"title": "Book"}
            rows = [{"title": "Book", "path": str(root / "book.epub")}]
            self.assertTrue(media_sync.sync_reading_cover(rows, payload, root))
            self.assertEqual(payload["cover_url"], "/assets/images/life/book-cover.jpg")
            self.assertEqual((root / "assets/images/life/book-cover.jpg").read_bytes(), b"real-cover-bytes")
            self.assertFalse(media_sync.sync_reading_cover(rows, payload, root))

    def _contributions_html(self, weeks=53, final_days=7):
        # GitHub emits complete Sunday-first weeks as columns. Some cells have
        # no tooltip yet (for example the newest day); they must not be dropped.
        cells = []
        tips = []
        start = date(2025, 12, 21)  # Sunday
        for index in range((weeks - 1) * 7 + final_days):
            current = start + timedelta(days=index)
            count = index % 7
            cells.append(
                f'<td id="day-{index}" class="ContributionCalendar-day" '
                f'data-level="{index % 5}" data-date="{current.isoformat()}">'
            )
            if index % 9:
                label = (
                    f"No contributions on {current.isoformat()}."
                    if count == 0
                    else f"{count} contributions on {current.isoformat()}."
                )
                tips.append(f'<tool-tip data-direction="n" for="day-{index}">{label}</tool-tip>')
        return "".join(cells + tips)

    def test_contribution_graph_parser_preserves_complete_real_weeks(self):
        def opener(request, timeout=30):
            return io.BytesIO(self._contributions_html().encode())

        graph = media_sync.fetch_contribution_graph("sambharia", opener=opener)
        days = graph["days"]
        self.assertEqual(len(days), 371)
        self.assertEqual(days[0]["date"], "2025-12-21")
        self.assertEqual(days[-1]["date"], "2026-12-26")
        self.assertEqual(
            [day["date"] for day in days],
            [(date(2025, 12, 21) + timedelta(days=i)).isoformat() for i in range(371)],
        )
        self.assertTrue(all(date.fromisoformat(day["date"]).weekday() == 6 for day in days[::7]))
        self.assertEqual(graph["total"], sum(i % 7 for i in range(371) if i % 9))
        self.assertNotIn("count", days[0])
        self.assertNotIn("label", days[0])
        self.assertNotIn("id", days[0])
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(media_sync.sync_shipping_graph({}, Path(tmp), NOW, opener=opener))
            saved = json.loads((Path(tmp) / "contributions.json").read_text())
            self.assertEqual(saved["days"], days)

    def test_contribution_graph_normalizes_partial_boundary_week_without_fake_counts(self):
        html = self._contributions_html(weeks=53, final_days=1)
        graph = media_sync.fetch_contribution_graph(
            "sambharia", opener=lambda request, timeout=30: io.BytesIO(html.encode())
        )
        days = graph["days"]
        self.assertEqual(len(days), 371)
        self.assertEqual(days[0]["date"], "2025-12-21")
        self.assertEqual(days[-7]["date"], "2026-12-20")
        self.assertEqual(days[-7]["count"], 0)
        self.assertTrue(all(day["placeholder"] for day in days[-6:]))
        self.assertTrue(all(day["count"] is None for day in days[-6:]))
        self.assertEqual(graph["total"], sum(day["count"] for day in days[:-6] if day.get("count") is not None))

    def test_contribution_graph_rejects_incomplete_weeks_and_duplicate_dates(self):
        for html in (
            self._contributions_html() + '<td class="ContributionCalendar-day" data-date="2026-12-28" id="extra" data-level="0">',
            self._contributions_html().replace('data-date="2025-12-22"', 'data-date="2025-12-21"'),
        ):
            with self.subTest(html=html[-100:]):
                with self.assertRaisesRegex(ValueError, "consecutive|unique"):
                    media_sync.fetch_contribution_graph(
                        "sambharia", opener=lambda request, timeout=30: io.BytesIO(html.encode())
                    )


GIT_TEST_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Life Sync Test",
    "GIT_AUTHOR_EMAIL": "life-sync-test@example.invalid",
    "GIT_COMMITTER_NAME": "Life Sync Test",
    "GIT_COMMITTER_EMAIL": "life-sync-test@example.invalid",
}


def run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def make_git_repo(root: Path) -> tuple[Path, Path]:
    """Create a work repo with a local bare origin (no network)."""
    work = root / "work"
    origin = root / "origin.git"
    subprocess.run(
        ["git", "init", "--bare", "--initial-branch=main", str(origin)],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "init", "--initial-branch=main", str(work)],
        check=True,
        capture_output=True,
        text=True,
    )
    run_git(work, "config", "user.name", "Life Sync Test")
    run_git(work, "config", "user.email", "life-sync-test@example.invalid")
    files = {
        "_data/life/reading.json": '{"title": "Old"}\n',
        "assets/images/life/book-cover.jpg": "old-cover",
        "README.md": "readme\n",
        "docs/note.md": "note\n",
        "scripts/life-sync/sync.py": "# code\n",
    }
    for rel, content in files.items():
        path = work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    run_git(work, "add", "-A")
    run_git(work, "commit", "-m", "initial")
    run_git(work, "remote", "add", "origin", str(origin))
    run_git(work, "push", "-u", "origin", "main")
    return work, origin


class AutoPublishSafetyTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, GIT_TEST_ENV)
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_auto_publish_commits_only_sync_owned_paths_and_leaves_dirty_work(self):
        work, origin = make_git_repo(self.root)
        # Unrelated local work in every state: modified, staged, untracked, non-sync data.
        (work / "README.md").write_text("local readme edit\n", encoding="utf-8")
        (work / "docs/note.md").write_text("local docs edit\n", encoding="utf-8")
        (work / "scripts/life-sync/sync.py").write_text("# local code edit\n", encoding="utf-8")
        (work / "notes.txt").write_text("private notes\n", encoding="utf-8")
        (work / "_data/life/location.yml").write_text("visited: []\n", encoding="utf-8")
        run_git(work, "add", "docs/note.md")
        # Sync-owned outputs.
        (work / "_data/life/reading.json").write_text('{"title": "New"}\n', encoding="utf-8")
        (work / "assets/images/life/book-cover.jpg").write_bytes(b"new-cover")

        changed = [
            work / "_data/life/reading.json",
            work / "assets/images/life/book-cover.jpg",
        ]
        self.assertTrue(sync.git_commit_and_push(work, changed))

        committed = sorted(
            run_git(work, "show", "--name-only", "--format=", "HEAD").stdout.split()
        )
        self.assertEqual(
            committed,
            ["_data/life/reading.json", "assets/images/life/book-cover.jpg"],
        )
        remote_committed = sorted(
            run_git(origin, "show", "--name-only", "--format=", "main").stdout.split()
        )
        self.assertEqual(remote_committed, committed)
        self.assertEqual(
            run_git(origin, "show", "main:_data/life/reading.json").stdout.strip(),
            '{"title": "New"}',
        )

        # Unrelated local work is untouched and still dirty in its original state.
        self.assertEqual((work / "README.md").read_text(encoding="utf-8"), "local readme edit\n")
        self.assertEqual(
            (work / "scripts/life-sync/sync.py").read_text(encoding="utf-8"),
            "# local code edit\n",
        )
        self.assertEqual((work / "notes.txt").read_text(encoding="utf-8"), "private notes\n")
        self.assertEqual(
            (work / "_data/life/location.yml").read_text(encoding="utf-8"),
            "visited: []\n",
        )
        staged = run_git(work, "diff", "--cached", "--name-only").stdout.split()
        self.assertEqual(staged, ["docs/note.md"])
        self.assertEqual(
            (work / "docs/note.md").read_text(encoding="utf-8"), "local docs edit\n"
        )
        status = run_git(work, "status", "--porcelain").stdout
        self.assertIn(" M README.md", status)
        self.assertIn("M  docs/note.md", status)
        self.assertIn("?? notes.txt", status)
        self.assertIn("?? _data/life/location.yml", status)

    def test_auto_publish_is_noop_when_owned_files_are_unchanged(self):
        work, origin = make_git_repo(self.root)
        before = run_git(work, "rev-parse", "HEAD").stdout.strip()
        self.assertFalse(
            sync.git_commit_and_push(work, [work / "_data/life/reading.json"])
        )
        self.assertEqual(run_git(work, "rev-parse", "HEAD").stdout.strip(), before)
        self.assertEqual(
            run_git(origin, "rev-parse", "main").stdout.strip(), before
        )

    def test_auto_publish_refuses_unsafe_paths_before_touching_git(self):
        work, origin = make_git_repo(self.root)
        (work / "README.md").write_text("local readme edit\n", encoding="utf-8")
        before = run_git(work, "rev-parse", "HEAD").stdout.strip()
        outside = self.root / "outside.txt"
        outside.write_text("outside the repo\n", encoding="utf-8")
        (work / "_data/life/site.json").symlink_to(outside)
        unsafe_paths = [
            work / "README.md",
            work / "scripts/life-sync/sync.py",
            work / "docs/note.md",
            work / "_data/life/location.yml",
            work / "_data/life/nested/reading.json",
            work / "assets/images/life/other.jpg",
            work / "_data/life/../../../outside.txt",
            work / "_data/life/site.json",
            work / "_data/life/weather.json",
            outside,
        ]
        for path in unsafe_paths:
            with self.subTest(path=str(path)):
                calls = []

                def runner(*args, **kwargs):
                    calls.append(args)
                    raise AssertionError("git must not run for unsafe paths")

                with self.assertRaises(sync.UnsafePathError):
                    sync.git_commit_and_push(work, [path], runner=runner)
                self.assertEqual(calls, [])
                self.assertEqual(run_git(work, "rev-parse", "HEAD").stdout.strip(), before)
                self.assertEqual(
                    run_git(work, "diff", "--cached", "--name-only").stdout.strip(), ""
                )
                self.assertEqual(
                    (work / "README.md").read_text(encoding="utf-8"),
                    "local readme edit\n",
                )

    def test_refresh_dedicated_checkout_fast_forwards_from_origin_main(self):
        work, origin = make_git_repo(self.root)
        old_head = run_git(work, "rev-parse", "HEAD").stdout.strip()
        other = self.root / "other"
        subprocess.run(
            ["git", "clone", str(origin), str(other)],
            check=True,
            capture_output=True,
            text=True,
        )
        (other / "README.md").write_text("newer main\n", encoding="utf-8")
        run_git(other, "add", "README.md")
        run_git(other, "commit", "-m", "newer main")
        run_git(other, "push", "origin", "main")
        new_head = run_git(origin, "rev-parse", "main").stdout.strip()
        self.assertNotEqual(old_head, new_head)

        self.assertTrue(sync.refresh_dedicated_checkout(work))
        self.assertEqual(run_git(work, "rev-parse", "HEAD").stdout.strip(), new_head)
        self.assertEqual((work / "README.md").read_text(encoding="utf-8"), "newer main\n")

    def test_refresh_dedicated_checkout_refuses_diverged_checkout(self):
        work, origin = make_git_repo(self.root)
        run_git(work, "config", "user.name", "Life Sync Test")
        run_git(work, "config", "user.email", "life-sync-test@example.invalid")
        (work / "_data/life/reading.json").write_text('{"title": "Local"}\n', encoding="utf-8")
        run_git(work, "add", "_data/life/reading.json")
        run_git(work, "commit", "-m", "local commit")
        local_head = run_git(work, "rev-parse", "HEAD").stdout.strip()
        other = self.root / "other"
        subprocess.run(
            ["git", "clone", str(origin), str(other)],
            check=True,
            capture_output=True,
            text=True,
        )
        (other / "README.md").write_text("remote main\n", encoding="utf-8")
        run_git(other, "add", "README.md")
        run_git(other, "commit", "-m", "remote commit")
        run_git(other, "push", "origin", "main")

        self.assertFalse(sync.refresh_dedicated_checkout(work))
        self.assertEqual(run_git(work, "rev-parse", "HEAD").stdout.strip(), local_head)

    def test_sync_reading_reports_cover_asset_changes(self):
        repo = self.root / "site"
        data_dir = repo / "_data/life"
        data_dir.mkdir(parents=True)
        epub = self.root / "book.epub"
        container = b'<?xml version="1.0"?><container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>'
        opf = '<package><metadata><meta name="cover" content="cover-image" /></metadata><manifest><item id="cover-image" href="Images/cover.jpg" media-type="image/jpeg"/></manifest></package>'

        def write_epub(cover: bytes) -> None:
            with zipfile.ZipFile(epub, "w") as archive:
                archive.writestr("META-INF/container.xml", container)
                archive.writestr("OEBPS/content.opf", opf)
                archive.writestr("OEBPS/Images/cover.jpg", cover)

        write_epub(b"cover-one")
        db = self.root / "BKLibrary-test.sqlite"
        con = sqlite3.connect(db)
        con.execute(
            """CREATE TABLE ZBKLIBRARYASSET (
                ZTITLE VARCHAR, ZAUTHOR VARCHAR, ZREADINGPROGRESS FLOAT,
                ZLASTOPENDATE TIMESTAMP, ZDATEFINISHED TIMESTAMP,
                ZISFINISHED INTEGER, ZPAGECOUNT INTEGER, ZPATH VARCHAR,
                ZISHIDDEN INTEGER, ZISSAMPLE INTEGER)"""
        )
        opened = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
        apple_ts = opened.timestamp() - sync.APPLE_EPOCH_OFFSET
        con.execute(
            "INSERT INTO ZBKLIBRARYASSET VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("Book", "Author", 0.42, apple_ts, 0, 0, 210, str(epub), 0, 0),
        )
        con.commit()
        con.close()

        cover_path = repo / "assets/images/life/book-cover.jpg"
        self.assertEqual(
            sync.sync_reading(data_dir, NOW, TZ, db_path=db, repo=repo),
            [data_dir / "reading.json", cover_path],
        )
        self.assertEqual(cover_path.read_bytes(), b"cover-one")
        self.assertEqual(
            sync.sync_reading(data_dir, NOW, TZ, db_path=db, repo=repo), []
        )

        # Reading progress is unchanged, but a new cover must still be published.
        write_epub(b"cover-two")
        self.assertEqual(
            sync.sync_reading(data_dir, NOW, TZ, db_path=db, repo=repo),
            [cover_path],
        )
        self.assertEqual(cover_path.read_bytes(), b"cover-two")

    def test_auto_publish_refuses_mixed_batch_without_staging_safe_paths(self):
        work, origin = make_git_repo(self.root)
        before = run_git(work, "rev-parse", "HEAD").stdout.strip()
        (work / "_data/life/reading.json").write_text('{"title": "New"}\n', encoding="utf-8")
        (work / "README.md").write_text("local readme edit\n", encoding="utf-8")
        with self.assertRaises(sync.UnsafePathError):
            sync.git_commit_and_push(
                work, [work / "_data/life/reading.json", work / "README.md"]
            )
        self.assertEqual(run_git(work, "rev-parse", "HEAD").stdout.strip(), before)
        self.assertEqual(
            run_git(work, "diff", "--cached", "--name-only").stdout.strip(), ""
        )
        self.assertEqual(
            run_git(origin, "rev-parse", "main").stdout.strip(), before
        )
        self.assertEqual(
            (work / "README.md").read_text(encoding="utf-8"), "local readme edit\n"
        )

    def test_main_auto_push_commits_reading_and_cover_only(self):
        work, origin = make_git_repo(self.root)
        (work / "README.md").write_text("local readme edit\n", encoding="utf-8")
        (work / "notes.txt").write_text("private notes\n", encoding="utf-8")
        config_dir = self.root / "cfg"
        config_dir.mkdir()
        (config_dir / "config.json").write_text(
            json.dumps({"auto_push": True, "timezone": "Asia/Kolkata"}),
            encoding="utf-8",
        )

        def fake_reading(data_dir, now, tz, repo=None):
            (data_dir / "reading.json").write_text(
                '{"title": "New"}\n', encoding="utf-8"
            )
            cover = repo / "assets/images/life/book-cover.jpg"
            cover.write_bytes(b"new-cover")
            return [data_dir / "reading.json", cover]

        argv = [
            "--repo",
            str(work),
            "--config-dir",
            str(config_dir),
            "--skip-listening",
            "--skip-shipping",
            "--skip-hevy",
            "--skip-site",
            "--skip-x",
            "--skip-weather",
        ]
        with mock.patch.object(sync, "sync_reading", side_effect=fake_reading):
            rc = sync.main(argv)
        self.assertEqual(rc, 0)
        committed = sorted(
            run_git(work, "show", "--name-only", "--format=", "HEAD").stdout.split()
        )
        self.assertEqual(
            committed,
            ["_data/life/reading.json", "assets/images/life/book-cover.jpg"],
        )
        remote_committed = sorted(
            run_git(origin, "show", "--name-only", "--format=", "main").stdout.split()
        )
        self.assertEqual(remote_committed, committed)
        self.assertEqual((work / "README.md").read_text(encoding="utf-8"), "local readme edit\n")
        self.assertEqual((work / "notes.txt").read_text(encoding="utf-8"), "private notes\n")
        status = run_git(work, "status", "--porcelain").stdout
        self.assertIn(" M README.md", status)
        self.assertIn("?? notes.txt", status)

    def test_main_auto_push_includes_generated_weather_data(self):
        work, origin = make_git_repo(self.root)
        config_dir = self.root / "cfg"
        config_dir.mkdir()
        (config_dir / "config.json").write_text(json.dumps({
            "auto_push": True,
            "timezone": "Asia/Kolkata",
            "weather": {"city_label": "Private label", "latitude": 12.0, "longitude": 77.0},
        }), encoding="utf-8")
        weather_path = work / "_data/life/weather.json"

        def fake_weather(config, data_dir, now, force=False):
            (data_dir / "weather.json").write_text(
                '{"sample": false, "temperature_c": 26, "condition": "Clear sky"}\n',
                encoding="utf-8",
            )
            return True

        argv = [
            "--repo", str(work), "--config-dir", str(config_dir),
            "--skip-reading", "--skip-listening", "--skip-shipping",
            "--skip-hevy", "--skip-site", "--skip-x",
        ]
        with mock.patch.object(sync, "sync_weather", side_effect=fake_weather):
            self.assertEqual(sync.main(argv), 0)

        committed = run_git(work, "show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertEqual(committed, ["_data/life/weather.json"])
        self.assertTrue(weather_path.is_file())

    def test_main_refuses_auto_push_when_sync_returns_unrelated_path(self):
        work, origin = make_git_repo(self.root)
        (work / "README.md").write_text("local readme edit\n", encoding="utf-8")
        before = run_git(work, "rev-parse", "HEAD").stdout.strip()
        config_dir = self.root / "cfg"
        config_dir.mkdir()
        (config_dir / "config.json").write_text(
            json.dumps({"auto_push": True, "timezone": "Asia/Kolkata"}),
            encoding="utf-8",
        )
        argv = [
            "--repo",
            str(work),
            "--config-dir",
            str(config_dir),
            "--skip-listening",
            "--skip-shipping",
            "--skip-hevy",
            "--skip-site",
            "--skip-x",
            "--skip-weather",
        ]
        with mock.patch.object(
            sync, "sync_reading", return_value=[work / "README.md"]
        ):
            rc = sync.main(argv)
        self.assertEqual(rc, 1)
        self.assertEqual(run_git(work, "rev-parse", "HEAD").stdout.strip(), before)
        self.assertEqual(run_git(origin, "rev-parse", "main").stdout.strip(), before)
        self.assertEqual((work / "README.md").read_text(encoding="utf-8"), "local readme edit\n")
        self.assertFalse((work / "_data/life/music.json").exists())


class RepoIntegrationTests(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[2]

    def test_installer_refuses_feature_branch_or_dirty_automation_checkout(self):
        script = (self.ROOT / "scripts/life-sync/install.sh").read_text()
        self.assertIn('branch --show-current)" != "main"', script)
        self.assertIn("status --porcelain --untracked-files=normal", script)
        result = subprocess.run(
            ["bash", str(self.ROOT / "scripts/life-sync/install.sh"), "--no-push"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dedicated clean checkout on the main branch", result.stderr)

    def test_workflow_handles_life_health_dispatch(self):
        text = (self.ROOT / ".github/workflows/jekyll.yml").read_text(encoding="utf-8")
        for needle in [
            "repository_dispatch:",
            "types: [life-health]",
            "update_health.py",
            "_data/life/fitness.json",
            "contents: write",
            "git push",
            "active_energy_kcal",
            "distance_km",
        ]:
            self.assertIn(needle, text)
        self.assertNotIn("_data/life/steps.json", text)

    def test_life_page_has_cards_and_requested_removals(self):
        text = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        for cls in [
            "tile--fitness",
            "tile--music",
            "tile--lifting",
            "tile--reading",
            "tile--shipping",
            "tile--x",
            "tile--site",
            "tile--location",
        ]:
            self.assertIn(cls, text)
        self.assertNotIn("tile--places", text)
        self.assertNotIn("life.places", text)
        self.assertNotIn("tile--steps", text)
        for removed in [
            "life-kicker",
            "life-lede",
            "12,000 daily goal",
            "life-note",
            "Back to the garden",
            "LIFE DASHBOARD SAMPLE DATA",
        ]:
            self.assertNotIn(removed, text)

    def test_weather_tile_and_sample_contract_are_private_and_accessible(self):
        path = self.ROOT / "_data/life/weather.json"
        self.assertTrue(path.is_file(), "Weather sample snapshot is missing")
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload["sample"]:
            self.assertIsNone(payload["temperature_c"])
            self.assertIsNone(payload["condition"])
            self.assertIsNone(payload["observed_at"])
        else:
            self.assertIsInstance(payload["temperature_c"], int)
            self.assertTrue(payload["condition"])
            self.assertTrue(payload["observed_at"])
        self.assertIn("updated_at", payload)
        self.assertNotIn("city", payload)
        for key in payload:
            self.assertNotRegex(key.lower(), r"lat|lon|coord|location|secret|token|key")

        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        match = re.search(
            r'<article class="tile tile--weather[^"]*".*?</article>', page, re.DOTALL
        )
        self.assertIsNotNone(match, "Weather tile is missing")
        tile = match.group(0)
        for needle in [
            "Weather",
            "life.location.display",
            "life.weather.sample",
            "Not connected",
            "life.weather.temperature_c",
            "life.weather.condition",
            "life.weather.updated_at",
            'role="img"',
            "aria-label=",
            "Open-Meteo",
        ]:
            self.assertIn(needle, tile)
        self.assertLess(tile.index("{% if life.weather.sample %}"), tile.index("{% else %}"))
        scss = (self.ROOT / "_sass/_life.scss").read_text(encoding="utf-8")
        desktop = re.search(r"\.tile--weather\s*\{([^}]*)\}", scss)
        self.assertIsNotNone(desktop)
        self.assertRegex(desktop.group(1), r"grid-column:\s*4")
        self.assertRegex(desktop.group(1), r"grid-row:\s*1 / span 2")
        for banned in ["life.weather.city", "latitude", "longitude", "geolocation"]:
            self.assertNotIn(banned, tile.lower())

    def test_location_data_contract_is_city_level(self):
        path = self.ROOT / "_data/life/location.yml"
        self.assertTrue(path.is_file(), "_data/life/location.yml")
        text = path.read_text(encoding="utf-8")
        for needle in [
            'city: "Bengaluru"',
            'country: "India"',
            'display: "Bengaluru, India"',
            'map: "/assets/images/life/location-map.svg"',
            "attribution:",
            "visited:",
        ]:
            self.assertIn(needle, text)
        for country in ("India", "Japan", "Thailand", "UAE"):
            self.assertIn(country, text)
        lowered = text.lower()
        for banned in (
            "hsr",
            "layout",
            "latitude",
            "longitude",
            "lat:",
            "lon:",
            "gps",
            "coordinates",
        ):
            self.assertNotIn(banned, lowered)

    def test_location_tile_shows_city_map_and_visited_countries(self):
        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        match = re.search(
            r'<article class="tile tile--location".*?</article>', page, re.DOTALL
        )
        self.assertIsNotNone(match, "Location tile missing from /life")
        tile = match.group(0)
        for needle in [
            "{{ life.location.display",
            "{{ life.location.map",
            "{{ life.location.map_alt",
            "{{ life.location.attribution",
            "{{ life.location.attribution_url",
            "life.location.visited",
            'alt="',
            "Visited",
        ]:
            self.assertIn(needle, tile)
        for banned in ["life.places", "life-map.svg", "Places", "geo"]:
            self.assertNotIn(banned, tile)
        # The map anchors the left side of the mosaic.
        scss = (self.ROOT / "_sass/_life.scss").read_text(encoding="utf-8")
        desktop = re.search(r"\.tile--location\s*\{([^}]*)\}", scss)
        self.assertIsNotNone(desktop)
        self.assertRegex(desktop.group(1), r"grid-column:\s*1 / span 2")
        self.assertRegex(desktop.group(1), r"grid-row:\s*1 / span 4")

    def test_location_map_svg_is_valid_xml_for_browsers(self):
        import xml.etree.ElementTree as ET

        for path in [
            self.ROOT / "assets/images/life/location-map.svg",
        ]:
            # Unescaped HTML entities such as &copy; make Chromium reject the SVG.
            ET.parse(path)
        generator = (self.ROOT / "scripts/build_location_map.py").read_text(encoding="utf-8")
        self.assertNotIn("&copy;", generator)

    def test_location_map_asset_is_local_static_and_privacy_safe(self):
        asset = self.ROOT / "assets/images/life/location-map.svg"
        self.assertTrue(asset.is_file(), "local city-level map SVG missing")
        svg = asset.read_text(encoding="utf-8")
        self.assertIn("<svg", svg)
        self.assertIn('role="img"', svg)
        self.assertIn("<title", svg)
        self.assertIn("viewBox=", svg)
        without_ns = svg.replace('xmlns="http://www.w3.org/2000/svg"', "")
        self.assertNotIn("http", without_ns.lower())
        lowered = svg.lower()
        for banned in [
            "<script",
            "<image",
            "<foreignobject",
            "data:image",
            "hsr",
            "latitude",
            "longitude",
            "geolocation",
            "google.com/maps",
            "maps.googleapis",
            "mapbox",
            "staticmap",
            "tile.openstreetmap",
        ]:
            self.assertNotIn(banned, lowered)

    def test_places_tile_world_map_and_neighbourhood_detail_are_gone(self):
        root = self.ROOT
        self.assertFalse((root / "_data/life/places.yml").exists())
        self.assertFalse((root / "_includes/life-map.svg").exists())
        self.assertFalse((root / "scripts/build_places_map.py").exists())
        self.assertFalse((root / "assets/images/life/life-map.svg").exists())
        scss = (root / "_sass/_life.scss").read_text(encoding="utf-8")
        self.assertNotIn("tile--places", scss)
        self.assertNotIn(".life-map", scss)
        self.assertIn(".tile--location", scss)

        public_texts = [
            root / "_pages/life.md",
            root / "_data/life/location.yml",
            root / "assets/images/life/location-map.svg",
        ]
        for path in public_texts:
            lowered = path.read_text(encoding="utf-8").lower()
            for banned in [
                "hsr",
                "hsr layout",
                "navigator.geolocation",
                "getcurrentposition",
                "google.com/maps",
                "maps.googleapis",
                "staticmap",
                "mapbox",
                "tile.openstreetmap",
                "openstreetmap.org/export",
            ]:
                self.assertNotIn(banned, lowered, f"{banned} found in {path}")

    def test_fitness_tile_has_three_accessible_rings_goals_and_week(self):
        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        article = re.search(
            r'<article class="tile tile--fitness.*?</article>', page, re.DOTALL
        ).group(0)
        for needle in [
            'role="img"',
            "aria-label=",
            "fitness-ring--steps",
            "fitness-ring--active-energy",
            "fitness-ring--distance",
            "life.fitness.goals.steps",
            "life.fitness.goals.active_energy_kcal",
            "life.fitness.goals.distance_km",
            "life.fitness.today",
            "life.fitness.today_active_energy_kcal",
            "life.fitness.today_distance_km",
            "life.fitness.active_energy_history",
            "life.fitness.distance_history",
            'data-format="number"',
            "steps",
            "streak_days",
            "Not connected",
        ]:
            self.assertIn(needle, article)
        self.assertIn("Walking/Running Distance", article)
        # Compact tile: goals and histories stay in the accessible label, the
        # weekly bar chart is no longer rendered inside the card (ADR 0007).
        self.assertIn("life.fitness.history", article)
        self.assertNotIn("fitness-bar--steps", article)
        scss = (self.ROOT / "_sass/_life.scss").read_text(encoding="utf-8")
        self.assertIn("tile--fitness", scss)
        self.assertIn("fitness-ring", scss)

    def test_public_data_files_are_aggregated_and_not_samples_only(self):
        data_dir = self.ROOT / "_data/life"
        for name in [
            "fitness.json",
            "music.json",
            "lifting.json",
            "reading.json",
            "x.json",
            "site.json",
        ]:
            payload = json.loads((data_dir / name).read_text(encoding="utf-8"))
            self.assertIsInstance(payload, dict)
            self.assertIn("sample", payload)
            serialized = json.dumps(payload).lower()
            for secret in ["authorization", "cookie", "password", "token", "private_key"]:
                self.assertNotIn(secret, serialized)
        x = json.loads((data_dir / "x.json").read_text(encoding="utf-8"))
        site = json.loads((data_dir / "site.json").read_text(encoding="utf-8"))
        self.assertEqual(len(x["daily"]), 28)
        self.assertEqual(sum(d["views"] for d in x["daily"]), x["impressions"])
        self.assertEqual(len(site["daily"]), 0 if site["sample"] else 28)
        self.assertEqual(sum(d["views"] for d in site["daily"]), site["pageviews"])
        for name in ("fitness", "site"):
            payload = json.loads((data_dir / (name + ".json")).read_text())
            if payload["sample"]:
                self.assertFalse(payload["daily"] if name == "site" else payload["week"])
                self.assertEqual(payload["pageviews"] if name == "site" else payload.get("today", 0), 0)

    def test_fitness_snapshot_is_real_rounded_three_metric_history(self):
        data_dir = self.ROOT / "_data/life"
        self.assertFalse((data_dir / "steps.json").exists())
        path = data_dir / "fitness.json"
        text = path.read_text(encoding="utf-8")
        payload = json.loads(text)
        self.assertFalse(payload["sample"])
        self.assertEqual(payload["goals"], {
            "steps": 10000,
            "active_energy_kcal": 500,
            "distance_km": 8.0,
        })
        for key in ["history", "active_energy_history", "distance_history"]:
            history = payload[key]
            self.assertGreater(len(history), 0, key)
            self.assertLessEqual(len(history), 60, key)
            for day, value in history.items():
                self.assertRegex(day, r"^\d{4}-\d{2}-\d{2}$")
                self.assertIsInstance(value, (int, float))
        self.assertTrue(all(v % 100 == 0 for v in payload["history"].values()))
        self.assertTrue(all(v % 10 == 0 for v in payload["active_energy_history"].values()))
        self.assertTrue(all(
            round(v * 10, 6) == int(round(v * 10))
            for v in payload["distance_history"].values()
        ))
        self.assertEqual(len(payload["week"]), 7)
        latest = max(payload["history"])
        self.assertEqual(payload["today"], payload["history"][latest])
        self.assertEqual(payload["today_date"], latest)
        if latest in payload["active_energy_history"]:
            self.assertEqual(
                payload["today_active_energy_kcal"],
                payload["active_energy_history"][latest],
            )
        for leaked in ["sourceName", "sourceVersion", "device", "HKQuantity", "export.zip", "Downloads"]:
            self.assertNotIn(leaked, text)

    def test_sample_metrics_cannot_render_as_real_data(self):
        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        for card in ("fitness", "music", "lifting", "reading", "shipping", "x", "site", "weather"):
            data_key = "contributions" if card == "shipping" else card
            article = re.search(
                r'<article class="tile tile--' + card + r'.*?</article>',
                page,
                re.DOTALL,
            ).group(0)
            self.assertIn("life." + data_key + ".sample", article)
            self.assertIn("Not connected", article)
            self.assertIn("{% if life." + data_key + ".sample %}", article)
            self.assertIn("{% else %}", article)
            body_guard = article.rfind("    {% if life." + data_key + ".sample %}")
            self.assertGreaterEqual(body_guard, 0)
            real_branch = article[body_guard:].split("{% else %}", 1)[1].split("{% endif %}", 1)[0]
            self.assertNotIn("Not connected", real_branch)
            if card == "shipping":
                self.assertIn("contribution-graph", real_branch)
            else:
                self.assertIn("life." + data_key, real_branch)

    def test_missing_sources_write_unconnected_snapshots_not_last_good_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            data_dir.mkdir()
            for filename, source in (
                ("music.json", "public_profile"),
                ("lifting.json", "hevy"),
                ("x.json", "x_analytics"),
                ("contributions.json", "github_public"),
            ):
                with self.subTest(source=source):
                    if source == "public_profile":
                        changed = media_sync.sync_public_listening({}, data_dir, NOW)
                    elif source == "hevy":
                        changed = sync.sync_hevy(root / "missing-token", data_dir, NOW, TZ)
                    elif source == "x_analytics":
                        changed = analytics_sync.sync_x(root / "missing-x", data_dir, NOW, TZ)
                    else:
                        changed = media_sync.sync_shipping_graph(
                            {}, data_dir, NOW, opener=lambda request, timeout=30: (_ for _ in ()).throw(urllib.error.URLError("offline"))
                        )
                    self.assertTrue(changed)
                    payload = json.loads((data_dir / filename).read_text())
                    self.assertTrue(payload["sample"])
                    if filename == "music.json":
                        self.assertEqual(payload["recent"], [])
                        self.assertEqual(payload["title"], "")
                    elif filename == "lifting.json":
                        self.assertEqual(payload["volume_week_kg"], 0)
                        self.assertEqual(payload["week"], [])
                    elif filename == "x.json":
                        self.assertEqual(payload["impressions"], 0)
                        self.assertEqual(payload["daily"], [])
                    else:
                        self.assertEqual(payload["total"], 0)
                        self.assertEqual(payload["days"], [])

            (data_dir / "music.json").write_text('{"sample":false,"title":"Last good"}\n')
            self.assertFalse(media_sync.sync_public_listening({}, data_dir, NOW))
            self.assertEqual(json.loads((data_dir / "music.json").read_text())["title"], "Last good")

            for filename, missing in (
                ("lifting.json", root / "missing-hevy"),
                ("x.json", root / "missing-x"),
                ("site.json", root / "empty-config"),
                ("reading.json", root / "missing-books.sqlite"),
            ):
                path = data_dir / filename
                path.write_text('{"sample":false,"last_good":true}\n')
                if filename == "lifting.json":
                    changed = sync.sync_hevy(missing, data_dir, NOW, TZ)
                elif filename == "x.json":
                    changed = analytics_sync.sync_x(missing, data_dir, NOW, TZ)
                elif filename == "site.json":
                    changed = analytics_sync.sync_analytics({}, missing, data_dir, NOW, TZ)
                else:
                    changed = sync.sync_reading(data_dir, NOW, TZ, db_path=missing)
                self.assertFalse(changed, filename)
                self.assertEqual(json.loads(path.read_text()), {"sample": False, "last_good": True})

            (data_dir / "weather.json").write_text('{"sample":false,"temperature_c":24}\n')
            self.assertFalse(sync.sync_weather({}, data_dir, NOW))
            self.assertEqual(json.loads((data_dir / "weather.json").read_text())["temperature_c"], 24)

    def test_lifting_bars_include_real_dates_and_keyboard_accessibility(self):
        page = (self.ROOT / "_pages/life.md").read_text()
        article = re.search(r'<article class="tile tile--lifting.*?</article>', page, re.DOTALL).group(0)
        self.assertIn("day.date", article)
        self.assertIn('tabindex="0"', article)
        self.assertIn('role="img" aria-label="{{ day.date }}: {{ day.value }} kg lifted"', article)
        for source in ("x", "site"):
            chart = re.search(r'<article class="tile tile--' + source + r'.*?</article>', page, re.DOTALL).group(0)
            self.assertIn('class="spark-bar', chart)
            self.assertIn('tabindex="0"', chart)
            self.assertIn('role="img" aria-label="{{ day.date }}:', chart)
        js = (self.ROOT / "assets/js/life.js").read_text()
        self.assertIn('addEventListener("focusin"', js)
        self.assertIn('matches("[data-tooltip]")', js)
        self.assertIn('document.createElement(day.placeholder ? "span" : "button")', js)
        scss = (self.ROOT / "_sass/_life.scss").read_text()
        self.assertIn('[tabindex="0"]:focus-visible', scss)
        self.assertIn(".bar-track:focus-within", scss)

        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        for needle in [
            "contribution-graph",
            "data-tooltip=",
            "music-play",
            "recent-track-link",
            "life.music.artist_url",
            "life.music.album_url",
            "life.reading.cover_url",
        ]:
            self.assertIn(needle, page)
        js = (self.ROOT / "assets/js/life.js").read_text(encoding="utf-8")
        for needle in [
            "renderContributions",
            "itunes.apple.com/search",
            "stopPreview",
            "life-tooltip",
            'document.createElement(day.placeholder ? "span" : "button")',
            "Contribution count unavailable for ",
        ]:
            self.assertIn(needle, js)
        music = json.loads((self.ROOT / "_data/life/music.json").read_text())
        reading = json.loads((self.ROOT / "_data/life/reading.json").read_text())
        graph = json.loads((self.ROOT / "_data/life/contributions.json").read_text())
        self.assertEqual(music["history_kind"], "on_repeat")
        self.assertFalse(music["sample"])
        self.assertTrue(music["art_url"])
        self.assertTrue(all(track["url"] for track in music["recent"]))
        self.assertFalse(reading["sample"])
        self.assertTrue(reading["cover_url"].startswith("/assets/images/life/"))
        self.assertFalse(graph["sample"])
        self.assertEqual(len(graph["days"]), 371)
        self.assertEqual(len(graph["days"]) % 7, 0)
        dates = [date.fromisoformat(day["date"]) for day in graph["days"]]
        self.assertEqual(dates, [dates[0] + timedelta(days=i) for i in range(371)])
        self.assertEqual(dates[0].weekday(), 6)
        self.assertTrue(all(current.weekday() == 6 for current in dates[::7]))
        self.assertEqual(graph["total"], sum(day["count"] for day in graph["days"] if day["count"] is not None))
        self.assertTrue(all(not day.get("placeholder") for day in graph["days"][:-6]))
        self.assertTrue((self.ROOT / reading["cover_url"].lstrip("/")).is_file())

    def test_theme_bootstrap_defaults_to_dark_before_styles(self):
        head = (self.ROOT / "_includes/head.html").read_text(encoding="utf-8")
        bootstrap_start = head.find('localStorage.getItem("life-theme")')
        self.assertGreater(bootstrap_start, -1)
        self.assertLess(bootstrap_start, head.find("styles.css"))
        script = head[bootstrap_start : head.find("</script>", bootstrap_start)]
        self.assertIn('setAttribute("data-theme"', script)
        self.assertIn('"dark"', script)
        self.assertNotIn("prefers-color-scheme", script)

    def test_favicon_uses_home_profile_photo(self):
        head = (self.ROOT / "_includes/head.html").read_text(encoding="utf-8")
        self.assertIn('rel="icon" type="image/png"', head)
        self.assertIn("/images/favicon.png", head)
        self.assertNotIn("favicon.svg", head)
        self.assertTrue((self.ROOT / "images/favicon.png").is_file())
        self.assertTrue((self.ROOT / "images/me.jpg").is_file())

    def test_theme_toggle_lives_in_accessible_tile(self):
        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        head_block = page[
            page.find('<div class="life-head"') : page.find('<div class="bento"')
        ]
        self.assertNotIn("theme-toggle", head_block)

        match = re.search(
            r'<article class="tile tile--theme[^"]*".*?</article>', page, re.DOTALL
        )
        self.assertIsNotNone(match)
        tile = match.group(0)
        for needle in [
            'role="switch"',
            "aria-checked=",
            'id="theme-toggle"',
            "theme-state",
            "Theme",
        ]:
            self.assertIn(needle, tile)

        js = (self.ROOT / "assets/js/life.js").read_text(encoding="utf-8")
        for needle in [
            'localStorage.getItem("life-theme")',
            'localStorage.setItem("life-theme"',
            'setAttribute("data-theme"',
        ]:
            self.assertIn(needle, js)

    def test_life_uses_flat_compact_design_with_light_theme(self):
        layout = (self.ROOT / "_layouts/life.html").read_text(encoding="utf-8")
        # No starfield, nebula, or any other animated background layer.
        self.assertNotIn("life-starfield", layout)
        self.assertNotIn("star-layer", layout)
        self.assertNotIn("nebula", layout)

        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        # No hero heading or Snapshot pill above the mosaic (ADR 0007).
        self.assertNotIn("life-head", page)
        self.assertNotIn("life-title", page)
        self.assertNotIn("Life, lately.</h1>", page)
        self.assertNotIn("life-updated", page)

        scss = (self.ROOT / "_sass/_life.scss").read_text(encoding="utf-8")
        for banned in ["star-layer", "star-nebula", "life-twinkle", "life-drift"]:
            self.assertNotIn(banned, scss)
        # Flat tiles: no backdrop blur or glass gradients on the tile surface.
        tile_inner = re.search(r"\.tile-inner \{(.*?)\n\}", scss, re.DOTALL).group(1)
        self.assertNotIn("backdrop-filter", tile_inner)
        self.assertNotIn("linear-gradient", tile_inner)
        self.assertIn("background: var(--surface)", tile_inner)
        self.assertIn(':root[data-theme="light"]', scss)
        self.assertIn(':root[data-theme="dark"]', scss)

        root = re.search(r"(?m)^:root \{(.*?)^\}", scss, re.DOTALL).group(1)
        self.assertIn("color-scheme: dark", root)
        light = re.search(
            r'(?m)^:root\[data-theme="light"\] \{(.*?)^\}', scss, re.DOTALL
        ).group(1)
        self.assertIn("color-scheme: light", light)

    def test_tile_motion_is_mouse_only_tilt_with_touch_press_and_reduced_motion(self):
        js = (self.ROOT / "assets/js/life.js").read_text(encoding="utf-8")
        for needle in [
            "prefers-reduced-motion: reduce",
            'event.pointerType !== "mouse"',
            "rotateX(",
            "rotateY(",
            "is-tilting",
            "is-pressed",
            'addEventListener("pointerleave"',
            'addEventListener("pointerdown"',
            "resetTilt",
        ]:
            self.assertIn(needle, js)
        # No snow effect, no UI tap sounds (music preview playback is fine).
        lowered = js.lower()
        for banned in ["snowcap", "snowflake", "audiocontext", "ruido"]:
            self.assertNotIn(banned, lowered)

        scss = (self.ROOT / "_sass/_life.scss").read_text(encoding="utf-8")
        self.assertIn("perspective: 800px", scss)
        self.assertIn(".tile.is-pressed .tile-inner", scss)
        self.assertIn("@media (prefers-reduced-motion: reduce)", scss)

    def test_listening_copy_is_songs_on_repeat_only(self):
        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8").lower()
        for banned in ["last played", "recently played", "now playing"]:
            self.assertNotIn(banned, page)
        self.assertIn("songs on repeat", page)
        self.assertIn("30-sec preview", page)
        for retained in [
            "music-play",
            "album-cover",
            "life.music.artist_url",
            "life.music.album_url",
        ]:
            self.assertIn(retained, page)
        # The local artwork URL is build-versioned so browsers do not keep an
        # old JPEG after a sync replaces the same filename.
        self.assertIn("listening-art.jpg' | relative_url }}?v={{ site.time", page)

        js = (self.ROOT / "assets/js/life.js").read_text(encoding="utf-8").lower()
        for banned in ["last played", "recently played", "now playing"]:
            self.assertNotIn(banned, js)

    def test_life_grid_is_responsive_and_ready_for_more_tiles(self):
        scss = (self.ROOT / "_sass/_life.scss").read_text(encoding="utf-8")
        bento = re.search(r"\.bento \{(.*?)\}", scss, re.DOTALL).group(1)
        # Composed mosaic: 4 columns desktop, 3 tablet, 2 on phones (ADR 0007).
        self.assertIn("repeat(4", bento)
        self.assertIn("grid-auto-rows: 80px", bento)
        self.assertIn("overflow-x", scss)

        tablet = scss.split("@media (max-width: 1100px)", 1)[1]
        self.assertIn("repeat(3", tablet)
        mobile = scss.split("@media (max-width: 760px)", 1)[1]
        self.assertIn("grid-template-columns: repeat(2", mobile)
        self.assertNotIn("grid-template-columns: 1fr", mobile)

        # Desktop uses explicit placement, not zig-zag dense packing.
        desktop = scss.split("@media (max-width: 1100px)", 1)[0]
        self.assertNotIn("grid-auto-flow: row dense", bento)
        for cls in [
            "location", "fitness", "weather", "music", "photos", "shipping",
            "lifting", "reading", "socials", "uses", "blog", "x", "site", "theme",
        ]:
            block = re.search(r"\.tile--" + cls + r"\s*\{([^}]*)\}", desktop)
            self.assertIsNotNone(block, f"tile--{cls} has no desktop placement")
            self.assertIn("grid-column:", block.group(1))
            self.assertIn("grid-row:", block.group(1))

    def test_desktop_mosaic_has_no_tile_overlaps_or_zigzag(self):
        # Tile bands must form clean rows, never the ragged dense-pack layout.
        scss = (self.ROOT / "_sass/_life.scss").read_text(encoding="utf-8")
        desktop = scss.split("@media (min-width: 1600px)", 1)[0]
        occupied = {}
        for match in re.finditer(
            r"\.tile--(\w+)\s*\{\s*grid-column:\s*([^;]+);\s*grid-row:\s*([^;]+);\s*\}",
            desktop,
        ):
            name, col, row = match.groups()
            col_start, col_span = self._grid_track(col)
            row_start, row_span = self._grid_track(row)
            for r in range(row_start, row_start + row_span):
                for c in range(col_start, col_start + col_span):
                    self.assertNotIn((r, c), occupied, f"tile--{name} overlaps {occupied.get((r, c))}")
                    occupied[(r, c)] = name
        self.assertEqual(max((r for r, _ in occupied), default=0), 12)
        # All 14 tiles are placed, and the last row is full (no trailing gap).
        self.assertEqual(len(set(occupied.values())), 14)
        # Every row of the composition is fully covered: a true rectangle,
        # with no empty holes anywhere, not just at the bottom edge.
        for row in range(1, 13):
            self.assertEqual(
                {c for (r, c) in occupied if r == row},
                {1, 2, 3, 4},
                f"row {row} has an empty cell",
            )

    @staticmethod
    def _grid_track(value):
        parts = [p.strip() for p in value.split("/")]
        start = int(parts[0])
        span = int(parts[1].replace("span", "").strip()) if len(parts) > 1 else 1
        return start, span

    def test_setup_assets_exist(self):
        root = self.ROOT
        for rel in [
            "scripts/life-sync/sync.py",
            "scripts/life-sync/update_health.py",
            "scripts/life-sync/save_headers.py",
            "scripts/life-sync/install.sh",
            "scripts/life-sync/uninstall.sh",
            "scripts/life-sync/com.sambharia.life-sync.plist.template",
            "scripts/life-sync/requirements.txt",
            "scripts/life-sync/test_sync.py",
            "docs/LIFE_SETUP.md",
        ]:
            self.assertTrue((root / rel).is_file(), rel)
        reqs = (root / "scripts/life-sync/requirements.txt").read_text(encoding="utf-8")
        self.assertNotIn("ytmusicapi", reqs)
        self.assertIn("google-auth", reqs)
        gitignore = (root / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("__pycache__/", gitignore)
        self.assertIn(".obsidian/", gitignore)
        setup = (root / "docs/LIFE_SETUP.md").read_text(encoding="utf-8")
        for needle in ["save_headers.py x", "save_headers.py ga4", "repository_dispatch", "life-health", "Bike"]:
            self.assertIn(needle, setup)

    def test_quotes_page_data_and_nav_link_are_removed(self):
        root = self.ROOT
        self.assertFalse((root / "_pages/quotes.md").exists())
        self.assertFalse((root / "_data/quotes.yml").exists())
        nav = (root / "_includes/nav.html").read_text(encoding="utf-8")
        self.assertRegex(nav, r'href="\{\{\s*site\.baseurl\s*\}\}/life"')
        self.assertNotIn("/quotes", nav)
        self.assertNotIn("quotes", nav.lower())
        for folder in ("_pages", "_includes", "_layouts", "_data"):
            for path in (root / folder).rglob("*"):
                if not path.is_file():
                    continue
                content = path.read_text(encoding="utf-8", errors="ignore").lower()
                self.assertNotIn("/quotes", content, str(path))
                self.assertNotIn("site.data.quotes", content, str(path))

    def test_mobile_navigation_wraps_and_keeps_life_reachable(self):
        nav = (self.ROOT / "_includes/nav.html").read_text(encoding="utf-8")
        self.assertRegex(nav, r">life</a>")
        style = (self.ROOT / "_sass/_style.scss").read_text(encoding="utf-8")
        nav_block = style[style.index("nav {"):style.index("#notes-entry-container")]
        self.assertRegex(nav_block, r"\.nav-links\s*\{[^}]*flex-wrap:\s*wrap")
        mobile = nav_block[nav_block.index("@media (max-width: 640px)"):]
        self.assertIn("flex-direction: column", mobile)
        mobile_links = re.search(r"\.nav-links\s*\{([^}]*)\}", mobile)
        self.assertIsNotNone(mobile_links)
        self.assertNotIn("nowrap", mobile_links.group(1))
        self.assertRegex(mobile_links.group(1), r"gap:\s*0\.[0-9]+em")
        life = (self.ROOT / "_sass/_life.scss").read_text(encoding="utf-8")
        life_mobile = life[life.index("@media (max-width: 760px)"):]
        self.assertRegex(life_mobile, r"\.nav-links\s*\{[^}]*gap:\s*0\.[0-9]+em")

    def test_what_i_use_tile_lists_hardware_only(self):
        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        match = re.search(
            r'<article class="tile tile--uses[^"]*".*?</article>', page, re.DOTALL
        )
        self.assertIsNotNone(match, "life page is missing the What I use tile")
        tile = match.group(0)
        self.assertIn("What I use", tile)
        self.assertIn("life.uses", tile)
        self.assertNotIn("software", tile.lower())

        data = (self.ROOT / "_data/life/uses.yml").read_text(encoding="utf-8")
        devices = re.findall(r"^\s*- name:\s*\"?([^\n\"]+)\"?\s*$", data, re.MULTILINE)
        self.assertEqual(devices, ["MacBook Air M1", "AirPods Pro 3", "iPhone 13"])
        self.assertNotIn("software", data.lower())

    def test_socials_tile_reuses_existing_site_links(self):
        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        match = re.search(
            r'<article class="tile tile--socials[^"]*".*?</article>', page, re.DOTALL
        )
        self.assertIsNotNone(match, "life page is missing the Socials tile")
        tile = match.group(0)
        self.assertIn("Socials", tile)
        self.assertIn("life.socials", tile)
        self.assertIn('rel="noopener"', tile)
        self.assertIn("aria-label", tile)

        data = (self.ROOT / "_data/life/socials.yml").read_text(encoding="utf-8")
        existing_links = (self.ROOT / "_includes/footer.html").read_text(
            encoding="utf-8"
        ) + (self.ROOT / "_pages/index.md").read_text(encoding="utf-8")
        for url in [
            "https://x.com/sambharia",
            "https://github.com/sambharia",
            "https://www.linkedin.com/in/sambharia",
            "mailto:sam.siddharth10@gmail.com",
        ]:
            self.assertIn(url, data)
            self.assertIn(url, existing_links, f"{url} is not an existing site link")
        for handle in ["@sambharia", "in/sambharia", "Email"]:
            self.assertIn(handle, data)

    def test_blog_tile_derives_latest_writing_at_build_time(self):
        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        match = re.search(
            r'<article class="tile tile--blog[^"]*".*?</article>', page, re.DOTALL
        )
        self.assertIsNotNone(match, "life page is missing the Blog tile")
        tile = match.group(0)
        for needle in [
            "site.notes",
            'sort: "last_modified_at_timestamp"',
            "note.title",
            "note.url",
            "last_modified_at",
            'href="{{ site.baseurl }}/writing"',
            "Read more",
        ]:
            self.assertIn(needle, tile)
        # Sensible empty state when no writing exists yet.
        self.assertIn("{% else %}", tile)
        self.assertIn("No writing", tile)
        # Derived from the local collection only: no feed, CMS, or remote fetch.
        lowered = tile.lower()
        for banned in ["rss", "feed.xml", "http://", "https://", "site.data.blog"]:
            self.assertNotIn(banned, lowered)
        self.assertTrue(list((self.ROOT / "_notes").glob("*.md")))

    def test_content_tiles_fit_the_bento_grid(self):
        scss = (self.ROOT / "_sass/_life.scss").read_text(encoding="utf-8")
        # Small content tiles occupy one column on desktop.
        desktop = scss.split("@media (min-width: 1600px)", 1)[0]
        for cls in ("uses", "socials", "blog", "reading", "weather", "x", "theme"):
            block = re.search(r"\.tile--" + cls + r"\s*\{([^}]*)\}", desktop)
            self.assertIsNotNone(block, f"tile--{cls} has no desktop placement")
            col_start, col_span = self._grid_track(
                block.group(1).split("grid-column:")[1].split(";")[0].strip()
            )
            self.assertEqual(col_span, 1, f"tile--{cls} spans more than one column")

        for cls in (".uses-list", ".social-list", ".blog-title"):
            self.assertIn(cls, scss)

    def test_socials_tile_is_app_icon_grid_with_accessible_handles(self):
        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        tile = re.search(
            r'<article class="tile tile--socials[^"]*".*?</article>', page, re.DOTALL
        ).group(0)
        self.assertIn("social-link--", tile)
        self.assertIn("aria-label=", tile)
        self.assertIn("data-tooltip=", tile)
        self.assertIn("<svg", tile)
        # Handles live in the accessible name/tooltip, not as visible text rows.
        self.assertNotIn("social-handle", tile)
        scss = (self.ROOT / "_sass/_life.scss").read_text(encoding="utf-8")
        social_list = re.search(r"\.social-list \{(.*?)\n\}", scss, re.DOTALL).group(1)
        self.assertIn("grid-template-columns: repeat(2", social_list)
        self.assertIn("scale(1.1)", scss)

    @staticmethod
    def parse_photos_data(text):
        items = []
        current = None
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("- "):
                current = {}
                items.append(current)
                stripped = stripped[2:]
            if current is not None and ":" in stripped:
                key, value = stripped.split(":", 1)
                value = value.strip()
                if value.startswith('"') and value.endswith('"'):
                    value = json.loads(value)
                current[key.strip()] = value
        return items

    @staticmethod
    def jpeg_markers(data):
        assert data[:2] == b"\xff\xd8", "not a JPEG"
        markers = []
        i = 2
        while i + 3 < len(data) and data[i] == 0xFF:
            while i < len(data) and data[i] == 0xFF:
                i += 1
            marker = data[i]
            i += 1
            if marker in (0xD9, 0xDA):
                break
            length = int.from_bytes(data[i : i + 2], "big")
            markers.append(marker)
            i += length
        return markers

    def test_photos_data_and_assets_are_local_compressed_and_metadata_stripped(self):
        photos_path = self.ROOT / "_data/photos.yml"
        photos = self.parse_photos_data(photos_path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(photos), 4)
        self.assertLessEqual(len(photos), 6)

        raw = photos_path.read_text(encoding="utf-8").lower()
        for banned in ["http://", "https://", "twimg", "pbs.twimg", "x.com", "t.co"]:
            self.assertNotIn(banned, raw)

        seen = set()
        featured = []
        for photo in photos:
            for field in ("src", "alt", "caption"):
                self.assertTrue(photo.get(field), f"missing {field}: {photo}")
            src = photo["src"]
            self.assertTrue(src.startswith("/assets/images/photos/"), src)
            self.assertTrue(src.lower().endswith(".jpg"), src)
            self.assertNotIn(src, seen)
            seen.add(src)
            if photo.get("featured") == "true":
                featured.append(photo)

            asset = self.ROOT / src.lstrip("/")
            self.assertTrue(asset.is_file(), src)
            data = asset.read_bytes()
            self.assertLess(len(data), 500_000, f"{src} is not compressed")
            self.assertTrue(data.endswith(b"\xff\xd9"), f"incomplete JPEG: {src}")
            markers = self.jpeg_markers(data)
            for marker in markers:
                self.assertNotEqual(marker, 0xFE, f"comment segment in {src}")
                if 0xE1 <= marker <= 0xEF:
                    self.fail(f"metadata segment APP{marker - 0xE0} in {src}")
            lowered = data.lower()
            for banned in [b"exif", b"http://ns.adobe.com/xap", b"gps", b"icc_profile", b"photoshop"]:
                self.assertNotIn(banned, lowered, f"metadata in {src}")
            self.assertEqual(photo["alt"].strip(), photo["alt"])
            self.assertLessEqual(len(photo["alt"]), 160)
        self.assertEqual(len(featured), 1)
        asset_dir = self.ROOT / "assets/images/photos"
        self.assertEqual(
            {path.name for path in asset_dir.iterdir() if path.is_file()},
            {Path(src).name for src in seen},
            "Photo asset directory must contain only curated, optimized gallery images",
        )

        gallery = (self.ROOT / "_pages/photos.md").read_text(encoding="utf-8")
        self.assertRegex(gallery, r"(?m)^permalink: /photos/$")
        self.assertIn("site.data.photos", gallery)
        self.assertIn("photo.src", gallery)
        self.assertIn("photo.alt", gallery)
        self.assertIn("photo.caption", gallery)
        self.assertNotIn("http://", gallery.lower())
        self.assertNotIn("https://", gallery.lower())

    def test_life_photos_tile_shows_featured_local_photo_and_links_to_gallery(self):
        page = (self.ROOT / "_pages/life.md").read_text(encoding="utf-8")
        match = re.search(
            r'<article class="tile tile--photos[^"]*".*?</article>', page, re.DOTALL
        )
        self.assertIsNotNone(match)
        tile = match.group(0)
        for needle in [
            "site.data.photos",
            "featured_photo.src",
            "featured_photo.alt",
            'href="{{ \'/photos/\' | relative_url }}"',
            "<img",
        ]:
            self.assertIn(needle, tile)
        for banned in ["http://", "https://", "twimg"]:
            self.assertNotIn(banned, tile.lower())

        scss = (self.ROOT / "_sass/_life.scss").read_text(encoding="utf-8")
        self.assertIn(".tile--photos", scss)
        desktop = re.search(r"\.tile--photos\s*\{([^}]*)\}", scss)
        self.assertIsNotNone(desktop)
        # Photos sits immediately after the map in the top row.
        self.assertRegex(desktop.group(1), r"grid-column:\s*3")
        self.assertRegex(desktop.group(1), r"grid-row:\s*1 / span 4")
        self.assertLess(page.index('tile--location'), page.index('tile--photos'))
        self.assertLess(page.index('tile--photos'), page.index('tile--fitness'))

class DomainDocumentationTests(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[2]

    def read_doc(self, relative_path):
        return (self.ROOT / relative_path).read_text(encoding="utf-8")

    def test_glossary_covers_the_final_fourteen_tile_contracts(self):
        glossary = self.read_doc("GLOSSARY.md")
        self.assertIn("Current set (14)", glossary)
        for tile in (
            "Fitness",
            "Listening",
            "Lifting",
            "Reading",
            "Shipping",
            "X",
            "Site",
            "Location",
            "What I use",
            "Weather",
            "Photos",
            "Socials",
            "Blog",
            "Theme toggle",
        ):
            self.assertIn(tile, glossary)
        normalized = " ".join(glossary.split())
        for contract in (
            "**Hybrid publishing**",
            "**Fitness rings**",
            "nearest 100",
            "nearest 10 kcal",
            "nearest 0.1 km",
            "public-only",
            "Songs on repeat",
            "life-theme",
            "MacBook Air M1",
            "AirPods Pro 3",
            "iPhone 13",
            "last_modified_at_timestamp",
        ):
            self.assertIn(contract, normalized)

    def test_adrs_explicitly_resolve_superseded_operating_contracts(self):
        sources = self.read_doc("docs/adr/0003-life-data-sources.md")
        self.assertIn("final 14-tile", sources)
        self.assertIn("supersedes", sources)
        for tile in (
            "What I use",
            "Socials",
            "Blog",
            "Theme toggle",
        ):
            self.assertIn(tile, sources)

        sync_adr = self.read_doc("docs/adr/0002-local-first-data-sync.md")
        for contract in (
            "**Updated:** 2026-12-20",
            "hybrid",
            "SYNC_OWNED_DATA_FILES",
            "_data/life/fitness.json",
            "dedicated clean checkout of `main`",
            "Pull requests",
        ):
            self.assertIn(contract, sync_adr)

        media_adr = self.read_doc("docs/adr/0006-public-media-and-contributions.md")
        self.assertRegex(media_adr, r"supersed(?:es|ed)")
        self.assertIn("not an approved fallback", media_adr)
        self.assertNotIn("Keep the old private-history importer as optional fallback code", media_adr)

        analytics_adr = " ".join(
            self.read_doc("docs/adr/0005-analytics-and-bike.md").split()
        )
        self.assertIn("superseded by ADR 0003", analytics_adr)
        self.assertNotIn("Card count grows from six to eight;", analytics_adr)

    def test_setup_runbook_preserves_phone_privacy_and_publish_ownership(self):
        setup = self.read_doc("docs/LIFE_SETUP.md")
        for instruction in (
            "`shortcuts sign` is broken on this Mac",
            "manually on the iPhone",
            "Steps total",
            "Energy total",
            "Distance total",
            "active_energy_kcal",
            "distance_km",
            "--import-health-export",
            "--goal-active-energy-kcal",
            "--goal-distance-km",
            "Open-Meteo",
            "city centre",
            "Photos (manual, user-approved public posts)",
            "metadata-stripped",
            "SYNC_OWNED_DATA_FILES",
            "assets/images/life/book-cover",
            "dedicated clean checkout of `main`",
            "bundle exec jekyll build",
            "git status --short",
        ):
            self.assertIn(instruction, setup)
        self.assertNotIn("commits only changed `_data/life/*.json`", setup)
        self.assertNotIn("private-history importer remains", setup)




if __name__ == "__main__":
    unittest.main(verbosity=2)

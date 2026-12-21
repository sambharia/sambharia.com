#!/usr/bin/env python3
"""Public YouTube Music, Apple Books artwork, and GitHub graph helpers.

Only public, read-only responses and local files are used. No cookies, media
streams, raw book text, or private account responses enter the repository.
"""
from __future__ import annotations

import ast
import json
import logging
import mimetypes
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import date, timedelta
from pathlib import Path

log = logging.getLogger("life-sync")
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


# ---------------------------------------------------------------------------
# YouTube Music public profile ("Songs on repeat", not private history)
# ---------------------------------------------------------------------------

PUSH_RE = re.compile(
    r"initialData\.push\(\{path: '((?:\\.|[^'\\])*)', "
    r"params: JSON\.parse\('((?:\\.|[^'\\])*)'\), data: '((?:\\.|[^'\\])*)'\}\)",
    re.S,
)


def _js_string(raw: str) -> str:
    """Decode a JS single-quoted string without executing page JavaScript."""
    return ast.literal_eval("'" + raw + "'")


def extract_ytmusic_browse(html: str) -> dict:
    for path, _params, encoded in PUSH_RE.findall(html):
        if path.replace("\\/", "/") == "/browse":
            return json.loads(_js_string(encoded))
    raise ValueError("public profile has no embedded browse response")


def runs_text(value) -> str:
    if not isinstance(value, dict):
        return ""
    if "simpleText" in value:
        return str(value["simpleText"])
    return "".join(
        str(run.get("text", "")) for run in value.get("runs", []) if isinstance(run, dict)
    )


def first_run(value) -> dict:
    if not isinstance(value, dict):
        return {}
    runs = value.get("runs") or []
    return runs[0] if runs and isinstance(runs[0], dict) else {}


def find_renderers(value, name: str):
    if isinstance(value, dict):
        if name in value and isinstance(value[name], dict):
            yield value[name]
        for child in value.values():
            yield from find_renderers(child, name)
    elif isinstance(value, list):
        for child in value:
            yield from find_renderers(child, name)


def _endpoint_url(endpoint: dict, watch: bool = False) -> str:
    if not isinstance(endpoint, dict):
        return ""
    watch_endpoint = endpoint.get("watchEndpoint") or {}
    video_id = watch_endpoint.get("videoId")
    if watch and video_id:
        return f"https://music.youtube.com/watch?v={video_id}"
    browse = endpoint.get("browseEndpoint") or {}
    browse_id = browse.get("browseId")
    if browse_id:
        return "https://music.youtube.com/browse/" + urllib.parse.quote(str(browse_id), safe="")
    return ""


def parse_public_track(item: dict) -> dict | None:
    columns = item.get("flexColumns") or []
    cells = [
        col.get("musicResponsiveListItemFlexColumnRenderer", {})
        for col in columns
        if isinstance(col, dict)
    ]
    if not cells:
        return None
    title_run = first_run(cells[0].get("text"))
    title = str(title_run.get("text") or "").strip()
    watch = (title_run.get("navigationEndpoint") or {}).get("watchEndpoint") or {}
    video_id = str(watch.get("videoId") or "").strip()
    if not video_id:
        overlay = next(find_renderers(item.get("overlay"), "musicPlayButtonRenderer"), {})
        video_id = str(
            ((overlay.get("playNavigationEndpoint") or {}).get("watchEndpoint") or {}).get(
                "videoId"
            )
            or ""
        )
    if not title or not video_id:
        return None

    artist_run = first_run(cells[1].get("text")) if len(cells) > 1 else {}
    artist = str(artist_run.get("text") or "Unknown artist").strip()
    album_run = first_run(cells[2].get("text")) if len(cells) > 2 else {}
    album = str(album_run.get("text") or "").strip()
    thumbs = (
        (item.get("thumbnail") or {})
        .get("musicThumbnailRenderer", {})
        .get("thumbnail", {})
        .get("thumbnails", [])
    )
    art_url = str(thumbs[-1].get("url") or "") if thumbs else ""
    return {
        "video_id": video_id,
        "title": title,
        "artist": artist,
        "artist_url": _endpoint_url(artist_run.get("navigationEndpoint") or {}),
        "album": album,
        "album_url": _endpoint_url(album_run.get("navigationEndpoint") or {}),
        "url": f"https://music.youtube.com/watch?v={video_id}",
        "art_url": art_url,
        "duration": "",
        "duration_seconds": None,
    }


def parse_public_artists(data: dict) -> list[dict]:
    for shelf in find_renderers(data, "musicCarouselShelfRenderer"):
        header = (shelf.get("header") or {}).get("musicCarouselShelfBasicHeaderRenderer", {})
        if runs_text(header.get("title")).lower() != "artists on repeat":
            continue
        artists = []
        for item in shelf.get("contents") or []:
            renderer = item.get("musicTwoRowItemRenderer") or {}
            title = first_run(renderer.get("title"))
            name = str(title.get("text") or "").strip()
            if not name:
                continue
            artists.append(
                {
                    "name": name,
                    "url": _endpoint_url(title.get("navigationEndpoint") or {}),
                    "detail": runs_text(renderer.get("subtitle")).strip(),
                }
            )
        return artists
    return []


def summarize_public_profile(data: dict, channel_id: str, channel_url: str) -> dict:
    tracks = []
    for shelf in find_renderers(data, "musicShelfRenderer"):
        if runs_text(shelf.get("title")).lower() != "songs on repeat":
            continue
        for item in shelf.get("contents") or []:
            track = parse_public_track(item.get("musicResponsiveListItemRenderer") or {})
            if track and track["video_id"] not in {t["video_id"] for t in tracks}:
                tracks.append(track)
        break
    if not tracks:
        raise ValueError("public profile has no readable Songs on repeat tracks")
    current = tracks[0]
    recent = [
        {
            "title": t["title"],
            "artist": t["artist"],
            "artist_url": t["artist_url"],
            "duration": "",
            "url": t["url"],
            "art_url": t["art_url"],
        }
        for t in tracks[1:]
    ]
    return {
        "sample": False,
        "source": "public_profile",
        "history_kind": "on_repeat",
        "channel_id": channel_id,
        "channel_url": channel_url,
        "is_playing": False,
        **current,
        "recent": recent,
        "artists_on_repeat": parse_public_artists(data),
    }


def fetch_public_listening(channel_url: str, channel_id: str = "", opener=None) -> dict:
    request = urllib.request.Request(
        channel_url,
        headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
    )
    try:
        with (opener or urllib.request.urlopen)(request, timeout=30) as response:
            html = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"public YouTube Music profile returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"public YouTube Music profile request failed: {exc.reason}") from exc
    return summarize_public_profile(extract_ytmusic_browse(html), channel_id, channel_url)


def sync_public_listening(config: dict, data_dir: Path, now, opener=None) -> bool:
    from sync import write_if_changed

    channel_id = str(config.get("youtube_music_channel_id") or "").strip()
    channel_url = str(config.get("youtube_music_channel_url") or "").strip()
    if not channel_url and re.fullmatch(r"UC[\w-]+", channel_id):
        channel_url = f"https://music.youtube.com/channel/{channel_id}"
    from sync import keep_last_good_or_unconnected, unconnected_snapshot

    if not channel_url:
        log.info("Listening: public profile not configured; showing Not connected")
        return unconnected_snapshot(data_dir, "music.json", now)
    try:
        payload = fetch_public_listening(channel_url, channel_id, opener=opener)
    except (ValueError, RuntimeError) as exc:
        log.warning("Listening: %s; keeping last snapshot", exc)
        return keep_last_good_or_unconnected(data_dir, "music.json", now)
    repo = data_dir.parent.parent
    art_changed = sync_listening_art(payload, repo, opener=opener)
    changed = write_if_changed(data_dir / "music.json", payload, now)
    log.info(
        "Listening: public Songs on repeat %s -> %s",
        "updated" if changed else "unchanged",
        payload["title"],
    )
    return changed or art_changed


def listening_art_url(art_url: str) -> str:
    """A larger public artwork variant for the small Listening tile."""
    if not art_url.startswith("https://"):
        return ""
    return re.sub(r"w\d+-h\d+", "w400-h400", art_url)


def sync_listening_art(payload: dict, repo: Path, opener=None) -> bool:
    """Cache the current public track artwork locally.

    The tile serves the committed JPEG first (never a blank tile when the CDN
    is slow), falling back to the public URL only if the asset is missing.
    The downloaded bytes are compared directly instead of trusting a marker:
    a merge or checkout can replace the JPEG while leaving the marker in
    place, and marker-only checks would then keep serving stale artwork.
    """
    url = listening_art_url(str(payload.get("art_url") or ""))
    if not url:
        return False
    target = repo / "assets/images/life/listening-art.jpg"
    marker = repo / "assets/images/life/.listening-art-source"
    try:
        if opener is not None:
            response = opener(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}))
            data = response.read()
        else:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=30) as response:
                data = response.read()
    except (urllib.error.URLError, OSError, ValueError) as exc:
        log.info("Listening: artwork fetch failed (%s); keeping last cached art", exc)
        return False
    if len(data) < 1000:
        return False
    current = target.read_bytes() if target.exists() else None
    if current == data:
        # Keep the bookkeeping marker truthful if it was lost, but avoid
        # rewriting an identical asset on every sync.
        if not marker.exists() or marker.read_text().strip() != url:
            target.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(url + "\n")
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    marker.write_text(url + "\n")
    return True


# ---------------------------------------------------------------------------
# Apple Books cover extraction (epub can be a zip file or an expanded folder)
# ---------------------------------------------------------------------------

def _local_xml(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _resolve_epub_path(book_path: Path) -> Path | None:
    path = Path(str(book_path).replace("file://", "", 1)).expanduser()
    if path.is_file() or path.is_dir():
        return path
    return None


def extract_epub_cover(epub_path: Path) -> tuple[bytes, str] | None:
    """Return only the declared cover image and its media type."""
    path = _resolve_epub_path(epub_path)
    if path is None:
        return None
    archive = None
    if path.is_file():
        try:
            archive = zipfile.ZipFile(path)
        except (OSError, zipfile.BadZipFile):
            return None

    def read_bytes(name: str) -> bytes | None:
        if archive:
            try:
                return archive.read(name)
            except (KeyError, OSError):
                return None
        target = (path / name).resolve()
        try:
            target.relative_to(path.resolve())
            return target.read_bytes() if target.is_file() else None
        except (OSError, ValueError):
            return None

    container_raw = read_bytes("META-INF/container.xml")
    if not container_raw:
        if archive:
            archive.close()
        return None
    match = re.search(
        rb"<rootfile[^>]+full-path=[\"']([^\"']+)[\"']", container_raw, re.IGNORECASE
    )
    if not match:
        if archive:
            archive.close()
        return None
    opf_name = match.group(1).decode("utf-8", errors="replace")
    opf_raw = read_bytes(opf_name)
    if not opf_raw:
        if archive:
            archive.close()
        return None
    opf = opf_raw.decode("utf-8", errors="replace")
    cover_id = ""
    meta = re.search(
        r"<meta\b[^>]*name=[\"']cover[\"'][^>]*content=[\"']([^\"']+)[\"']",
        opf,
        re.IGNORECASE,
    ) or re.search(
        r"<meta\b[^>]*content=[\"']([^\"']+)[\"'][^>]*name=[\"']cover[\"']",
        opf,
        re.IGNORECASE,
    )
    if meta:
        cover_id = meta.group(1)
    items = re.findall(r"<item\b[^>]*>", opf, re.IGNORECASE)
    cover_item = ""
    if cover_id:
        cover_item = next(
            (
                tag
                for tag in items
                if re.search(r"\bid=[\"']" + re.escape(cover_id) + r"[\"']", tag, re.I)
            ),
            "",
        )
    if not cover_item:
        cover_item = next(
            (tag for tag in items if re.search(r"properties=[\"'][^\"']*cover-image", tag, re.I)),
            "",
        )
    if not cover_item:
        cover_item = next(
            (
                tag
                for tag in items
                if re.search(r"\bhref=[\"'][^\"']*cover[^\"']*\.(?:jpe?g|png|webp)[\"']", tag, re.I)
            ),
            "",
        )
    href = re.search(r"\bhref=[\"']([^\"']+)[\"']", cover_item, re.IGNORECASE)
    if not href:
        if archive:
            archive.close()
        return None
    name = str(Path(opf_name).parent / urllib.parse.unquote(href.group(1))).replace("\\", "/")
    name = str(Path(name))
    raw = read_bytes(name)
    if archive:
        archive.close()
    if not raw or len(raw) > 8_000_000:
        return None
    media = mimetypes.guess_type(name)[0] or "image/jpeg"
    return raw, media


def sync_reading_cover(rows: list[dict], payload: dict, repo: Path) -> bool:
    """Copy the current book's cover locally and attach its public URL.

    The cover comes from the user's own EPUB, not a guessed ISBN or network
    lookup. The EPUB itself is never copied or opened for text extraction.
    """
    current = next((row for row in rows if row.get("title") == payload.get("title")), {})
    cover = extract_epub_cover(Path(str(current.get("path") or "")))
    if not cover:
        return False
    raw, media = cover
    suffix = mimetypes.guess_extension(media) or ".jpg"
    asset = (repo / "assets/images/life/book-cover").with_suffix(suffix)
    asset.parent.mkdir(parents=True, exist_ok=True)
    payload["cover_url"] = "/assets/images/life/book-cover" + suffix
    if asset.exists() and asset.read_bytes() == raw:
        return False
    asset.write_bytes(raw)
    return True


# ---------------------------------------------------------------------------
# GitHub contribution graph (public profile data, no token)
# ---------------------------------------------------------------------------

def fetch_contribution_graph(username: str, opener=None) -> dict:
    url = f"https://github.com/users/{urllib.parse.quote(username)}/contributions"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=30) as response:
            html = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise ValueError(f"GitHub contribution graph returned HTTP {exc.code}") from exc
    days = []
    for tag in re.findall(r"<td\b[^>]*class=[\"'][^\"']*ContributionCalendar-day[^\"']*[\"'][^>]*>", html):
        date = re.search(r"\bdata-date=[\"'](\d{4}-\d{2}-\d{2})[\"']", tag)
        ident = re.search(r"\bid=[\"']([^\"']+)[\"']", tag)
        level = re.search(r"\bdata-level=[\"']([0-4])[\"']", tag)
        if date and ident and level:
            days.append({"date": date.group(1), "id": ident.group(1), "level": int(level.group(1))})
    by_id = {day["id"]: day for day in days}
    # Attribute order is stable on GitHub, but parse the opening tag so this
    # remains correct if `for` follows other attributes.
    for opening, text in re.findall(r"(<tool-tip\b[^>]*>)(.*?)</tool-tip>", html, re.S):
        ident_match = re.search(r"\bfor=[\"']([^\"']+)[\"']", opening)
        if not ident_match or ident_match.group(1) not in by_id:
            continue
        ident = ident_match.group(1)
        clean = re.sub(r"<[^>]+>", "", text).strip()
        match = re.match(r"([\d,]+|No) contributions? on (.+?)\.?$", clean)
        if match:
            by_id[ident]["count"] = 0 if match.group(1) == "No" else int(match.group(1).replace(",", ""))
            by_id[ident]["label"] = clean
    return normalize_contribution_days(days, username)


def normalize_contribution_days(raw_days: list[dict], username: str) -> dict:
    """Return real cells in Sunday-first weeks, including tooltip-less cells.

    A missing tooltip means the count is unknown, never a contribution count of
    zero. Keeping the cell without a count preserves the public graph's shape
    without fabricating activity.
    """
    by_date: dict[date, dict] = {}
    for raw in raw_days:
        raw_date = str(raw.get("date") or "")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
            raise ValueError("GitHub contribution graph has an invalid date")
        try:
            current = date.fromisoformat(raw_date)
        except ValueError as exc:
            raise ValueError("GitHub contribution graph has an invalid date") from exc
        if current in by_date:
            raise ValueError("GitHub contribution graph dates must be unique")
        level = raw.get("level")
        if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 4:
            raise ValueError("GitHub contribution graph has an invalid level")
        day = {"date": current.isoformat(), "level": level}
        count = raw.get("count")
        if count is not None:
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ValueError("GitHub contribution graph has an invalid count")
            day["count"] = count
            if raw.get("label"):
                day["label"] = str(raw["label"])
        by_date[current] = day

    ordered_dates = sorted(by_date)
    if (
        len(ordered_dates) < 300
        or len(ordered_dates) > 371
        or ordered_dates[0].weekday() != 6
        or any(
            current - previous != timedelta(days=1)
            for previous, current in zip(ordered_dates, ordered_dates[1:])
        )
    ):
        raise ValueError("GitHub contribution graph must contain consecutive Sunday-first weeks")
    # GitHub's first/last columns may be partial. Pad only those outside cells;
    # a placeholder has no count and is never presented as activity.
    first_week_start = ordered_dates[0]
    final_week_end = ordered_dates[-1] + timedelta(days=6 - (ordered_dates[-1].weekday() + 1) % 7)
    days = []
    current = first_week_start
    while current <= final_week_end:
        days.append(by_date.get(current, {
            "date": current.isoformat(),
            "level": 0,
            "count": None,
            "placeholder": True,
        }))
        current += timedelta(days=1)
    return {
        "sample": False,
        "username": username,
        "profile_url": f"https://github.com/{username}",
        "total": sum(day["count"] for day in days if isinstance(day.get("count"), int)),
        "days": days,
    }


def sync_shipping_graph(config: dict, data_dir: Path, now, opener=None) -> bool:
    from sync import write_if_changed

    username = str(config.get("github_username") or "sambharia").strip()
    try:
        payload = fetch_contribution_graph(username, opener=opener)
    except (OSError, ValueError, urllib.error.URLError) as exc:
        log.warning("Shipping: contribution graph fetch failed (%s); using client/static fallback", exc)
        from sync import unconnected_snapshot

        return unconnected_snapshot(
            data_dir,
            "contributions.json",
            now,
            username=username,
            profile_url=f"https://github.com/{username}",
            total=0,
            days=[],
        )
    changed = write_if_changed(data_dir / "contributions.json", payload, now)
    log.info("Shipping: contribution graph %s (%s days)", "updated" if changed else "unchanged", len(payload["days"]))
    return changed


def cache_local_asset(source: Path, target: Path) -> bool:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.read_bytes() == source.read_bytes():
        return False
    shutil.copyfile(source, target)
    return True

#!/usr/bin/env python3
"""Save copied browser credentials into ~/.config/life-sync/ (mode 600).

Never paste these values into chat, an issue, or a commit. Run this locally:

    # YouTube Music: in Chrome on music.youtube.com, DevTools -> Network ->
    # filter "browse" -> click a request -> right-click -> Copy -> Copy as cURL.
    # Then paste it at the prompt:
    python3 scripts/life-sync/save_headers.py ytmusic

    # Hevy: on hevy.com, DevTools -> Network -> any api.hevyapp.com request ->
    # right-click -> Copy -> Copy as cURL, then:
    python3 scripts/life-sync/save_headers.py hevy

    # X analytics (Premium): on x.com/i/account_analytics/content, open
    # DevTools -> Network -> refresh -> click the "contentPageQuery" request
    # (or legacy "ContentPostListQuery") -> right-click -> Copy as cURL, then:
    python3 scripts/life-sync/save_headers.py x

    # sambharia.com site analytics (GA4 Data API, free): download a Google
    # Cloud service account key JSON (Viewer on the GA4 property) and run:
    python3 scripts/life-sync/save_headers.py ga4 \
        --file ~/Downloads/service-account.json --property-id 123456789

The helper extracts only what it needs, writes files atomically with
owner-only permissions, and never prints the secret values back.
"""

from __future__ import annotations

import argparse
import codecs
import json
import os
import re
import shlex
import sys
import tempfile
import urllib.parse
from pathlib import Path

YT_HEADER_ALLOWLIST = {
    "authorization",
    "cookie",
    "x-goog-authuser",
    "x-goog-visitor-id",
    "user-agent",
    "accept-language",
    "origin",
    "referer",
    "x-origin",
}
YT_REQUIRED = {"authorization", "cookie"}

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
X_REQUIRED = {"authorization", "cookie", "x-csrf-token"}

_ANSI_C_RE = re.compile(r"\$'((?:[^'\\]|\\.)*)'")


def _expand_ansi_c_quotes(text: str) -> str:
    """Turn Chrome's bash `$'...'` tokens into plain shlex-safe tokens."""

    def repl(match: re.Match) -> str:
        segment = match.group(1)
        try:
            decoded = codecs.decode(segment.encode("utf-8"), "unicode_escape")
        except Exception:
            decoded = segment
        return shlex.quote(decoded)

    return _ANSI_C_RE.sub(repl, text)


def parse_curl_request(text: str) -> dict:
    """Parse a 'Copy as cURL (bash)' command into method/url/headers/body."""
    cleaned = text.replace("\\\r\n", " ").replace("\\\n", " ")
    cleaned = _expand_ansi_c_quotes(cleaned)
    stripped = cleaned.strip()
    if not stripped.lower().startswith("curl"):
        raise ValueError("expected a cURL command copied from your browser")

    try:
        tokens = shlex.split(stripped, posix=True)
    except ValueError as exc:
        raise ValueError(f"could not parse cURL command: {exc}") from exc

    method = None
    url = None
    headers: dict[str, str] = {}
    data_parts: list[str] = []
    i = 1  # tokens[0] is "curl"
    while i < len(tokens):
        token = tokens[i]
        value = tokens[i + 1] if i + 1 < len(tokens) else ""
        if token in ("-X", "--request"):
            method = value.strip().upper()
            i += 2
        elif token in ("-H", "--header"):
            if ":" in value:
                name, raw = value.split(":", 1)
                name = name.strip().lower()
                if name and not name.startswith(":"):
                    headers[name] = raw.strip()
            i += 2
        elif token in ("-b", "--cookie"):
            headers["cookie"] = value.strip()
            i += 2
        elif token in ("-A", "--user-agent"):
            headers["user-agent"] = value.strip()
            i += 2
        elif token in ("-d", "--data", "--data-raw", "--data-binary", "--data-urlencode"):
            data_parts.append(value)
            i += 2
        elif token == "--url":
            url = value.strip()
            i += 2
        elif token in (
            "--compressed",
            "--location",
            "-L",
            "-s",
            "--silent",
            "-k",
            "--insecure",
            "-i",
            "--include",
            "-g",
            "--globoff",
        ):
            i += 1
        elif token.startswith("-"):
            i += 1
        elif url is None:
            url = token.strip()
            i += 1
        else:
            i += 1

    if not url:
        raise ValueError("no URL found in the copied cURL command")
    if not method:
        method = "POST" if data_parts else "GET"
    return {
        "method": method,
        "url": url,
        "headers": headers,
        "body": "&".join(data_parts) if data_parts else "",
    }


def parse_curl_headers(text: str) -> dict[str, str]:
    """Extract request headers from a 'Copy as cURL' command or raw header list."""
    cleaned = text.replace("\\\r\n", " ").replace("\\\n", " ")
    stripped = cleaned.strip()

    if not stripped.lower().startswith("curl"):
        headers: dict[str, str] = {}
        for line in cleaned.splitlines():
            if ":" not in line:
                continue
            name, value = line.split(":", 1)
            name = name.strip().lower()
            if name and not name.startswith(":") and value.strip():
                headers[name] = value.strip()
        return headers

    return parse_curl_request(stripped)["headers"]


def write_private(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        os.chmod(path, 0o600)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def extract_ytmusic_headers(text: str) -> dict[str, str]:
    raw = parse_curl_headers(text)
    headers = {
        name: value
        for name, value in raw.items()
        if name in YT_HEADER_ALLOWLIST and value
    }
    missing = YT_REQUIRED - headers.keys()
    if missing:
        raise ValueError(
            "missing header(s) "
            + ", ".join(sorted(missing))
            + " - copy the request from music.youtube.com while signed in "
            "('Copy as cURL') and make sure it is a /browse request"
        )
    if "SAPISIDHASH" not in headers["authorization"]:
        raise ValueError(
            "authorization header does not look like a browser session "
            "(expected SAPISIDHASH); make sure you copied a request from "
            "music.youtube.com while signed in"
        )
    headers.setdefault("x-goog-authuser", "0")
    return {k: headers[k] for k in sorted(headers)}


def extract_hevy_token(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        raise ValueError("empty input")
    if stripped.lower().startswith("curl"):
        headers = parse_curl_headers(stripped)
        token = headers.get("authorization", "").strip()
        if not token:
            raise ValueError(
                "no authorization header found - copy a request to "
                "api.hevyapp.com from hevy.com ('Copy as cURL')"
            )
    else:
        for line in stripped.splitlines():
            if ":" in line and line.split(":", 1)[0].strip().lower() == "authorization":
                stripped = line.split(":", 1)[1].strip()
                break
        token = stripped.splitlines()[0].strip() if stripped else ""
    token = token.strip().strip("'\"")
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token or any(ch.isspace() for ch in token):
        raise ValueError("that does not look like a Hevy bearer token")
    if token.lower() in ("null", "undefined"):
        raise ValueError("token is empty - sign in at hevy.com and recopy the request")
    return "Bearer " + token


def _parse_json_object(raw, what: str) -> dict:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"{what} is missing")
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        raise ValueError(f"{what} is not valid JSON ({exc})") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"{what} is not a JSON object")
    return parsed


def extract_x_config(text: str) -> dict:
    """Build the replayable X analytics request config from a copied cURL."""
    request = parse_curl_request(text)
    headers = {
        name: value
        for name, value in request["headers"].items()
        if name in X_HEADER_ALLOWLIST and value
    }
    missing = X_REQUIRED - headers.keys()
    if missing:
        raise ValueError(
            "missing header(s) "
            + ", ".join(sorted(missing))
            + " - sign in at x.com/i/account_analytics, copy the "
            "ContentPostListQuery request as cURL and try again"
        )
    if "Bearer " not in headers["authorization"]:
        raise ValueError(
            "authorization header should start with 'Bearer' - copy the "
            "ContentPostListQuery request from x.com/i/account_analytics"
        )
    cookies: dict[str, str] = {}
    for part in headers["cookie"].split(";"):
        if "=" in part:
            name, value = part.split("=", 1)
            cookies[name.strip()] = value.strip()
    if not cookies.get("auth_token") or not cookies.get("ct0"):
        raise ValueError(
            "X cookies must include auth_token and ct0 - sign in to x.com "
            "in the same browser profile and recopy the request"
        )
    if cookies["ct0"] != headers["x-csrf-token"].strip():
        raise ValueError(
            "x-csrf-token header does not match the ct0 cookie - recopy the "
            "request from x.com/i/account_analytics"
        )

    parts = urllib.parse.urlsplit(request["url"])
    host = parts.netloc.lower()
    legacy_host = host in ("x.com", "twitter.com", "www.x.com", "www.twitter.com")
    current_host = host == "api.x.com"
    if not (
        (legacy_host and parts.path.startswith("/i/api/graphql/"))
        or (current_host and parts.path.startswith("/graphql/"))
    ):
        raise ValueError("that URL is not an approved X analytics GraphQL request")
    if not any(name in parts.path for name in ("ContentPostListQuery", "contentPageQuery")):
        raise ValueError(
            "copy the ContentPostListQuery or contentPageQuery request from "
            "X Analytics > Content in DevTools > Network"
        )

    base_url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    method = request["method"]
    params: dict[str, str] = {}
    body_obj: dict | None = None

    if method == "POST":
        body_obj = _parse_json_object(request["body"], "request body")
        variables = _parse_json_object(body_obj.get("variables"), "variables")
    else:
        if method != "GET":
            raise ValueError(f"unexpected HTTP method {method}; expected GET or POST")
        query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
        raw_variables = query.pop("variables", None)
        variables = _parse_json_object(raw_variables, "variables query parameter")
        params = query

    if "from_time" not in variables and "to_time" not in variables:
        raise ValueError(
            "this request has no from_time/to_time variables; open the "
            "Posts tab on x.com/i/account_analytics, pick a date range and recopy"
        )

    config = {
        "method": method,
        "url": base_url,
        "params": params,
        "body": body_obj,
        "variables": variables,
        "headers": headers,
    }
    return config


def extract_ga4_service_account(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"service account file is not valid JSON ({exc})") from exc
    if not isinstance(data, dict) or data.get("type") != "service_account":
        raise ValueError(
            "expected a Google Cloud service account key JSON (type=service_account); "
            "download the key from IAM > Service Accounts > Keys"
        )
    if not data.get("client_email") or not data.get("private_key"):
        raise ValueError("service account JSON is missing client_email or private_key")
    return data


def _update_config(config_dir: Path, updates: dict) -> Path:
    path = config_dir / "config.json"
    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(existing, dict):
            existing = {}
    except (OSError, ValueError):
        existing = {}
    existing.update(updates)
    write_private(path, json.dumps(existing, indent=2) + "\n")
    return path


def read_input(path: str | None) -> str:
    if path:
        return Path(path).expanduser().read_text(encoding="utf-8")
    if sys.stdin.isatty():
        print("Paste the cURL command (or headers), then press Ctrl-D:", file=sys.stderr)
    return sys.stdin.read()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Save life-sync credentials locally")
    parser.add_argument("service", choices=("ytmusic", "hevy", "x", "ga4"))
    parser.add_argument("--file", help="Read from a file instead of stdin")
    parser.add_argument(
        "--property-id",
        help="GA4 numeric property id (for `ga4`; stored in config.json)",
    )
    parser.add_argument(
        "--config-dir",
        default=os.environ.get("LIFE_SYNC_CONFIG_DIR")
        or str(Path.home() / ".config/life-sync"),
    )
    args = parser.parse_args(argv)

    config_dir = Path(args.config_dir).expanduser().resolve()

    if args.service == "ga4":
        property_id = (args.property_id or "").strip()
        read_key = bool(args.file) or not sys.stdin.isatty()
        if not read_key and not property_id:
            print(
                "error: pass --file <service-account.json> and/or --property-id <numeric GA4 id>",
                file=sys.stderr,
            )
            return 1
        if property_id and not property_id.isdigit():
            print(
                "error: --property-id must be the numeric GA4 property id "
                "(GA4 Admin > Property settings), not the G- measurement id",
                file=sys.stderr,
            )
            return 1
        try:
            if read_key:
                text = read_input(args.file)
                if text.strip() or args.file:
                    account = extract_ga4_service_account(text)
                    target = config_dir / "ga4_service_account.json"
                    write_private(
                        target, json.dumps(account, indent=2, sort_keys=True) + "\n"
                    )
                    print(
                        f"Saved GA4 service account for {account.get('client_email')} "
                        f"to {target} (mode 600)."
                    )
                elif not property_id:
                    raise ValueError("no service account JSON on stdin")
            if property_id:
                config_path = _update_config(config_dir, {"ga4_property_id": property_id})
                print(f"Saved ga4_property_id={property_id} to {config_path}.")
        except (OSError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        return 0

    try:
        text = read_input(args.file)
    except OSError as exc:
        print(f"error: cannot read input ({exc})", file=sys.stderr)
        return 1

    try:
        if args.service == "ytmusic":
            headers = extract_ytmusic_headers(text)
            target = config_dir / "ytmusic_headers.json"
            write_private(target, json.dumps(headers, indent=2, sort_keys=True) + "\n")
            detail = "authorization + cookie (kept locally only)"
        elif args.service == "hevy":
            token = extract_hevy_token(text)
            target = config_dir / "hevy_token.txt"
            write_private(target, token + "\n")
            detail = "bearer token (kept locally only)"
        else:
            config = extract_x_config(text)
            target = config_dir / "x_analytics.json"
            write_private(target, json.dumps(config, indent=2, sort_keys=True) + "\n")
            detail = "session headers + request shape (kept locally only)"
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"Saved {args.service} credentials ({detail}) to {target} (mode 600).")
    if args.service == "ytmusic":
        print("Note: this browser session can expire; if sync logs a 401/403, run this helper again.")
    elif args.service == "hevy":
        print("Note: the Hevy web token can expire; if sync logs a 401/403, run this helper again.")
    else:
        print("Note: if X logs a 401/403 or 404, recopy the analytics request and run this helper again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

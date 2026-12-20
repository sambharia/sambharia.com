#!/usr/bin/env bash
# One-time installer for the local life dashboard sync (macOS launchd agent).
#
#   bash scripts/life-sync/install.sh [--auto-push | --no-push]
#
# - creates a private venv in ~/.local/share/life-sync/venv (google-auth)
# - writes ~/.config/life-sync/config.json (mode 600)
# - writes and bootstraps ~/Library/LaunchAgents/com.sambharia.life-sync.plist
#   (hourly, low priority, RunAtLoad catch-up after sleep; never wakes the Mac)
#
# It must run in a dedicated clean main checkout; it refuses feature branches
# and any staged or unstaged changes, including untracked files.
#
# It does not ask for any passwords. Credentials are copied separately with
# scripts/life-sync/save_headers.py (see docs/LIFE_SETUP.md).
set -euo pipefail

LABEL="com.sambharia.life-sync"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$SCRIPT_DIR/../.." && pwd)"
CONFIG_DIR="${LIFE_SYNC_CONFIG_DIR:-$HOME/.config/life-sync}"
DATA_HOME="${LIFE_SYNC_DATA_HOME:-$HOME/.local/share/life-sync}"
VENV="$DATA_HOME/venv"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG_DIR="$HOME/Library/Logs"
LOG="$LOG_DIR/life-sync.log"
AUTO_PUSH="${LIFE_SYNC_AUTO_PUSH:-}"

usage() {
  cat <<'EOF'
Usage: bash scripts/life-sync/install.sh [--auto-push | --no-push]

  --auto-push   Commit and push data updates to GitHub automatically each run.
  --no-push     Leave updates in the working tree for you to review/commit.
                (Default: ask if interactive, otherwise no-push.)
  -h, --help    Show this help.

Environment overrides:
  LIFE_SYNC_PYTHON      Python 3.9+ interpreter to build the venv with
  LIFE_SYNC_CONFIG_DIR  Credentials/config directory (default ~/.config/life-sync)
  LIFE_SYNC_AUTO_PUSH   "1" or "0" instead of passing a flag
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --auto-push) AUTO_PUSH=1 ;;
    --no-push) AUTO_PUSH=0 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "error: unknown option: $1" >&2; usage; exit 2 ;;
  esac
  shift
done

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "error: life-sync's scheduler uses macOS launchd; run this on the personal Mac." >&2
  exit 1
fi

if [[ ! -f "$REPO/_data/life/meta.yml" ]]; then
  echo "error: $REPO does not look like the sambharia.com repo." >&2
  exit 1
fi

run_git="$(command -v git || true)"
if [[ -z "$run_git" ]]; then
  echo "error: git not found; life-sync needs git to push data updates." >&2
  exit 1
fi
if [[ "$($run_git -C "$REPO" branch --show-current)" != "main" ]]; then
  echo "error: install life-sync only in a dedicated clean checkout on the main branch." >&2
  exit 1
fi
if [[ -n "$($run_git -C "$REPO" status --porcelain --untracked-files=normal)" ]]; then
  echo "error: the dedicated automation checkout must be clean; install elsewhere or clean it first." >&2
  exit 1
fi

PY="${LIFE_SYNC_PYTHON:-}"
if [[ -z "$PY" ]]; then
  PY="$(command -v python3 || true)"
fi
if [[ -z "$PY" || ! -x "$PY" ]]; then
  echo "error: python3 not found. Install Python 3.9+ (or set LIFE_SYNC_PYTHON)." >&2
  exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
  echo "error: Python 3.9+ is required for zoneinfo ($PY is too old)." >&2
  exit 1
fi

if [[ -z "$AUTO_PUSH" ]]; then
  if [[ -t 0 ]]; then
    read -r -p "Auto-commit and push data updates to GitHub hourly? [y/N] " REPLY || REPLY=""
    case "$REPLY" in
      y|Y|yes|YES) AUTO_PUSH=1 ;;
      *) AUTO_PUSH=0 ;;
    esac
  else
    AUTO_PUSH=0
  fi
fi
case "$AUTO_PUSH" in
  1|true|TRUE|yes|YES) PUSH_BOOL=1 ;;
  *) PUSH_BOOL=0 ;;
esac

run_git="$(command -v git || true)"
if [[ -z "$run_git" ]]; then
  echo "error: git not found; life-sync needs git to push data updates." >&2
  exit 1
fi
GIT_DIR_PATH="$(dirname "$run_git")"

echo "==> Creating private config directory ($CONFIG_DIR)"
mkdir -p "$CONFIG_DIR"
chmod 700 "$CONFIG_DIR"
for f in "$CONFIG_DIR/hevy_token.txt" "$CONFIG_DIR/config.json"; do
  if [[ -f "$f" ]]; then
    chmod 600 "$f"
  fi
done

echo "==> Writing config (auto_push=$PUSH_BOOL)"
"$PY" - "$CONFIG_DIR" "$REPO" "$PUSH_BOOL" <<'PY'
import json
import os
import sys
import tempfile
from pathlib import Path

config_dir = Path(sys.argv[1])
repo = sys.argv[2]
auto_push = sys.argv[3] == "1"
path = config_dir / "config.json"
try:
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        config = {}
except (OSError, ValueError):
    config = {}
config["repo_dir"] = repo
config["auto_push"] = auto_push
config.setdefault("timezone", "Asia/Kolkata")
config.setdefault("github_username", "sambharia")
config.setdefault("youtube_music_channel_id", "UCy1Dwqendutc78LYWIhDKJA")
config.setdefault(
    "youtube_music_channel_url",
    "https://music.youtube.com/channel/UCy1Dwqendutc78LYWIhDKJA",
)
fd, tmp = tempfile.mkstemp(prefix="config.", dir=str(config_dir))
try:
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(config, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)
    os.chmod(path, 0o600)
finally:
    if os.path.exists(tmp):
        os.unlink(tmp)
PY

echo "==> Setting up Python environment"
mkdir -p "$DATA_HOME"
chmod 700 "$DATA_HOME"
RUN_PYTHON="$PY"
if "$PY" -m venv "$VENV" >/dev/null 2>&1; then
  RUN_PYTHON="$VENV/bin/python3"
  if ! "$RUN_PYTHON" -m pip install --quiet --disable-pip-version-check -r "$SCRIPT_DIR/requirements.txt"; then
    echo "warning: could not install optional dependencies (offline?). Public Listening and Shipping still work; GA4 needs google-auth." >&2
  fi
else
  echo "warning: could not create a venv; using $PY directly (GA4 needs google-auth installed)." >&2
fi

echo "==> Writing LaunchAgent ($PLIST)"
mkdir -p "$HOME/Library/LaunchAgents" "$LOG_DIR"
"$RUN_PYTHON" - "$SCRIPT_DIR/com.sambharia.life-sync.plist.template" "$PLIST" "$RUN_PYTHON" "$SCRIPT_DIR/sync.py" "$REPO" "$LOG" "$GIT_DIR_PATH" "$PUSH_BOOL" <<'PY'
import sys
from pathlib import Path
from xml.sax.saxutils import escape

template_path, out_path, python, sync_py, repo, log_path, git_dir, push = sys.argv[1:9]
text = Path(template_path).read_text(encoding="utf-8")
path_value = f"{git_dir}:/usr/bin:/bin:/usr/sbin:/sbin"
replacements = {
    "__PYTHON__": python,
    "__SYNC__": sync_py,
    "__REPO__": repo,
    "__LOG__": log_path,
    "__PATH__": path_value,
    "__PUSH_ARGS__": "<string>--push</string>" if push == "1" else "",
}
for key, value in replacements.items():
    if key == "__PUSH_ARGS__":
        text = text.replace(key, value)
    else:
        text = text.replace(key, escape(value, {'"': "&quot;"}))
Path(out_path).write_text(text, encoding="utf-8")
PY
plutil -lint "$PLIST" >/dev/null

echo "==> Loading LaunchAgent"
launchctl bootout "gui/$UID/$LABEL" >/dev/null 2>&1 || true
if ! launchctl bootstrap "gui/$UID" "$PLIST" >/dev/null 2>&1; then
  launchctl unload "$PLIST" >/dev/null 2>&1 || true
  launchctl load -w "$PLIST"
fi
launchctl enable "gui/$UID/$LABEL" >/dev/null 2>&1 || true

cat <<EOF

Installed $LABEL (hourly, no wake).
  Log:        $LOG
  Config:     $CONFIG_DIR/config.json
  LaunchAgent: $PLIST

It runs once right away. Watch it with:
  tail -f "$LOG"

Next, connect the sources you want (each is optional):
  1. YouTube Music: public Songs on repeat is configured automatically; no credentials needed.
  2. Hevy token:    python3 "$SCRIPT_DIR/save_headers.py" hevy
     (or import a free CSV export: python3 "$SCRIPT_DIR/sync.py" --import-hevy-csv ~/Downloads/hevy.csv)
  3. Apple Books:   works automatically on this Mac.
  4. X analytics:   python3 "$SCRIPT_DIR/save_headers.py" x
     (or import an analytics.x.com CSV: python3 "$SCRIPT_DIR/sync.py" --import-x-csv ~/Downloads/x.csv)
  5. Site analytics (GA4): python3 "$SCRIPT_DIR/save_headers.py" ga4 --file ~/Downloads/key.json --property-id <numeric id>
  6. Fitness on iPhone: follow "Fitness" in docs/LIFE_SETUP.md (iOS Shortcut + PAT).

Full guide: docs/LIFE_SETUP.md
EOF

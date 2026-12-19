#!/usr/bin/env bash
# Remove the life-sync LaunchAgent from this Mac.
#   bash scripts/life-sync/uninstall.sh [--purge]
# Keeps your copied credentials unless --purge is passed.
set -euo pipefail

LABEL="com.sambharia.life-sync"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
CONFIG_DIR="${LIFE_SYNC_CONFIG_DIR:-$HOME/.config/life-sync}"
DATA_HOME="${LIFE_SYNC_DATA_HOME:-$HOME/.local/share/life-sync}"
PURGE=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --purge) PURGE=1 ;;
    -h|--help)
      echo "Usage: bash scripts/life-sync/uninstall.sh [--purge]"
      exit 0
      ;;
    *) echo "error: unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

if [[ "$(uname -s)" == "Darwin" ]]; then
  launchctl bootout "gui/$UID/$LABEL" >/dev/null 2>&1 || true
  launchctl unload "$PLIST" >/dev/null 2>&1 || true
fi
rm -f "$PLIST"
echo "Removed LaunchAgent ($PLIST)."

if [[ "$PURGE" == "1" ]]; then
  rm -rf "$CONFIG_DIR" "$DATA_HOME"
  echo "Purged local credentials and virtualenv:"
  echo "  $CONFIG_DIR"
  echo "  $DATA_HOME"
else
  echo "Kept credentials ($CONFIG_DIR) and virtualenv ($DATA_HOME)."
  echo "Re-run with --purge to delete them."
fi

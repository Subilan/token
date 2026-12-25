#!/bin/bash

# Unload and remove the per-user macOS LaunchAgent installed by
# install-daily-update.sh. Repository files are left untouched.

set -Eeuo pipefail

LABEL="local.token-use-view.daily-update"
AGENT_DIR="$HOME/Library/LaunchAgents"
PLIST="$AGENT_DIR/$LABEL.plist"
LOG_FILE="$HOME/Library/Logs/token-use-view-daily-update.log"
USER_ID="$(id -u)"
KEEP_LOGS=0

usage() {
  printf 'Usage: %s [--keep-logs]\n' "$(basename "$0")"
}

while (( $# > 0 )); do
  case "$1" in
    --keep-logs)
      KEEP_LOGS=1
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      usage >&2
      exit 2
      ;;
  esac
  shift
done

if launchctl print "gui/$USER_ID/$LABEL" >/dev/null 2>&1; then
  launchctl bootout "gui/$USER_ID/$LABEL"
  if launchctl print "gui/$USER_ID/$LABEL" >/dev/null 2>&1; then
    printf 'error: %s is still loaded after bootout\n' "$LABEL" >&2
    exit 1
  fi
fi

rm -f "$PLIST"
if (( KEEP_LOGS == 0 )); then
  rm -f "$LOG_FILE"
fi

printf 'Uninstalled %s\n' "$LABEL"
if (( KEEP_LOGS == 1 )); then
  printf 'Kept log: %s\n' "$LOG_FILE"
fi

#!/bin/bash

# Install the repository's update script as a per-user macOS LaunchAgent.

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd -P)"
RUNNER="$SCRIPT_DIR/daily-update.sh"
LABEL="local.token-use-view.daily-update"
AGENT_DIR="$HOME/Library/LaunchAgents"
PLIST="$AGENT_DIR/$LABEL.plist"
LOG_FILE="$HOME/Library/Logs/token-use-view-daily-update.log"
USER_ID="$(id -u)"

[[ -f "$RUNNER" ]] || {
  printf 'error: %s does not exist\n' "$RUNNER" >&2
  exit 1
}
chmod +x "$RUNNER"
mkdir -p "$AGENT_DIR" "$(dirname "$LOG_FILE")"

TEMP_PLIST="$(mktemp "$AGENT_DIR/.$LABEL.XXXXXX")"
trap 'rm -f "$TEMP_PLIST"' EXIT

/usr/bin/python3 - "$TEMP_PLIST" "$LABEL" "$REPO_DIR" "$RUNNER" "$LOG_FILE" <<'PY'
import os
import plistlib
import sys

output, label, repo_dir, runner, log_file = sys.argv[1:]
home = os.path.expanduser("~")
path = ":".join(
    [
        f"{home}/.pyenv/bin",
        f"{home}/.pyenv/shims",
        "/opt/homebrew/bin",
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
        "/usr/sbin",
        "/sbin",
    ]
)
payload = {
    "Label": label,
    "ProgramArguments": ["/bin/bash", runner],
    "WorkingDirectory": repo_dir,
    "EnvironmentVariables": {"HOME": home, "PATH": path},
    # Check immediately at login/load, periodically after wake, and at 05:00.
    # daily-update.sh prevents duplicate runs and before-05:00 work.
    "RunAtLoad": True,
    "StartInterval": 900,
    "StartCalendarInterval": {"Hour": 5, "Minute": 0},
    "StandardOutPath": log_file,
    "StandardErrorPath": log_file,
}
with open(output, "wb") as handle:
    plistlib.dump(payload, handle, fmt=plistlib.FMT_XML, sort_keys=False)
PY

chmod 644 "$TEMP_PLIST"
plutil -lint "$TEMP_PLIST" >/dev/null
mv "$TEMP_PLIST" "$PLIST"
trap - EXIT

# Replacing the file does not reload an already registered job.
launchctl bootout "gui/$USER_ID/$LABEL" >/dev/null 2>&1 || true
launchctl bootstrap "gui/$USER_ID" "$PLIST"
launchctl enable "gui/$USER_ID/$LABEL"

printf 'Installed %s\n' "$LABEL"
printf 'Schedule: every day at 05:00 local time\n'
printf 'Runner:   %s\n' "$RUNNER"
printf 'Log:      %s\n' "$LOG_FILE"
printf 'Uninstall: %s\n' "$SCRIPT_DIR/uninstall-daily-update.sh"

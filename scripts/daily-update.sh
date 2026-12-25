#!/bin/bash

# Refresh usage-client.sqlite3 from local harness sessions, then publish the
# resulting database change to the configured branch so Vercel can redeploy.

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd -P)"
REMOTE="${DAILY_UPDATE_REMOTE:-origin}"
BRANCH="${DAILY_UPDATE_BRANCH:-main}"
DATA_FILE="usage-client.sqlite3"
COMMIT_MESSAGE="${DAILY_UPDATE_COMMIT_MESSAGE:-chore: update usage data}"
FORCE=0

usage() {
  printf 'Usage: %s [--force]\n' "$(basename "$0")"
}

while (( $# > 0 )); do
  case "$1" in
    --force)
      FORCE=1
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

# launchd starts jobs with a minimal PATH. Include the interpreter managers
# already used by this account while keeping the standard system locations.
export PATH="$HOME/.pyenv/bin:$HOME/.pyenv/shims:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin${PATH:+:$PATH}"

# Encrypted SSH keys are held by the login session's agent. A LaunchAgent does
# not inherit the shell variable that points to it, so recover the address from
# launchd when necessary.
if [[ -z "${SSH_AUTH_SOCK:-}" ]] && command -v launchctl >/dev/null 2>&1; then
  SSH_AUTH_SOCK="$(launchctl getenv SSH_AUTH_SOCK 2>/dev/null || true)"
  if [[ -n "$SSH_AUTH_SOCK" ]]; then
    export SSH_AUTH_SOCK
  fi
fi

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" "$*"
}

fail() {
  log "ERROR: $*"
  exit 1
}

cd "$REPO_DIR"
[[ -f "$DATA_FILE" ]] || fail "$REPO_DIR/$DATA_FILE does not exist"
[[ -d "$REPO_DIR/unified-token-usage" ]] || fail "unified-token-usage directory is missing"
command -v git >/dev/null 2>&1 || fail "git is not available"
command -v python3 >/dev/null 2>&1 || fail "python3 is not available"

GIT_DIR="$(git rev-parse --absolute-git-dir)"
LOCK_FILE="$GIT_DIR/token-use-view-daily-update.lockfile"
STATE_FILE="$GIT_DIR/token-use-view-daily-update.state"

state_value() {
  local wanted="$1" key value
  [[ -r "$STATE_FILE" ]] || return 1
  while IFS='=' read -r key value; do
    if [[ "$key" == "$wanted" ]]; then
      printf '%s\n' "$value"
      return 0
    fi
  done < "$STATE_FILE"
  return 1
}

today_was_published() {
  local recorded_date recorded_remote recorded_branch recorded_commit
  recorded_date="$(state_value date || true)"
  recorded_remote="$(state_value remote || true)"
  recorded_branch="$(state_value branch || true)"
  recorded_commit="$(state_value commit || true)"

  if [[ "$recorded_date" == "$RUN_DATE" ]] &&
    [[ "$recorded_remote" == "$REMOTE" ]] &&
    [[ "$recorded_branch" == "$BRANCH" ]] &&
    [[ -n "$recorded_commit" ]] &&
    git cat-file -e "$recorded_commit^{commit}" 2>/dev/null &&
    git merge-base --is-ancestor "$recorded_commit" "$REMOTE/$BRANCH" 2>/dev/null; then
    return 0
  fi

  # The commit trailer is a durable fallback if the local state file was lost
  # after a successful push, or the process stopped before updating it.
  git log -1 --format=%H --fixed-strings \
    --grep="Daily-Update-Date: $RUN_DATE" \
    "$REMOTE/$BRANCH" 2>/dev/null | grep -q .
}

write_publish_record() {
  local commit="$1" pushed_at temporary_file
  pushed_at="$(date '+%Y-%m-%dT%H:%M:%S%z')"
  temporary_file="$STATE_FILE.tmp.$$"
  {
    printf 'date=%s\n' "$RUN_DATE"
    printf 'remote=%s\n' "$REMOTE"
    printf 'branch=%s\n' "$BRANCH"
    printf 'commit=%s\n' "$commit"
    printf 'pushed_at=%s\n' "$pushed_at"
  } > "$temporary_file"
  mv "$temporary_file" "$STATE_FILE"
}

# Hold an OS-level advisory lock for the lifetime of the update. lockf releases
# it automatically even if the process crashes, so a stale lock cannot block
# future runs. Re-exec this same script while the lock is held.
if [[ "${DAILY_UPDATE_LOCK_HELD:-0}" != "1" ]]; then
  if DAILY_UPDATE_LOCK_HELD=1 /usr/bin/lockf -k -s -t 0 \
    "$LOCK_FILE" /bin/bash "$0" "$@"; then
    exit 0
  else
    lock_status=$?
  fi
  if (( lock_status == 75 )); then
    log "Another update is already running; skipping this run"
    exit 0
  fi
  exit "$lock_status"
fi

RUN_DATE="$(date '+%Y-%m-%d')"
RUN_HOUR="$(date '+%H')"

if (( FORCE == 0 )); then
  # Before 05:00 local time the current day's scheduled run is not due yet.
  if (( 10#$RUN_HOUR < 5 )); then
    exit 0
  fi
  if today_was_published; then
    exit 0
  fi
fi

CURRENT_BRANCH="$(git symbolic-ref --quiet --short HEAD 2>/dev/null || true)"
[[ "$CURRENT_BRANCH" == "$BRANCH" ]] || \
  fail "expected branch '$BRANCH', but the repository is on '${CURRENT_BRANCH:-detached HEAD}'"

if ! git diff --quiet || ! git diff --cached --quiet; then
  fail "tracked files have uncommitted changes; commit or stash them before the next update"
fi

log "Starting usage update on $BRANCH (PID $$)"
log "Fetching latest $REMOTE/$BRANCH"
git pull --ff-only "$REMOTE" "$BRANCH"

log "Syncing local harness usage"
(
  cd "$REPO_DIR/unified-token-usage"
  python3 -m src sync
)

git add -- "$DATA_FILE"
if git diff --cached --quiet -- "$DATA_FILE"; then
  log "No database changes to publish"
  exit 0
fi

log "Committing updated database"
git commit --only \
  -m "$COMMIT_MESSAGE" \
  -m "Daily-Update-Date: $RUN_DATE" \
  -- "$DATA_FILE"

log "Pushing commit to $REMOTE/$BRANCH"
if ! git push "$REMOTE" "HEAD:refs/heads/$BRANCH"; then
  log "Push failed; checking whether the remote received a concurrent commit"
  git fetch "$REMOTE" "$BRANCH" || fail "could not fetch $REMOTE/$BRANCH while recovering from the failed push"

  if git merge-base --is-ancestor FETCH_HEAD HEAD; then
    fail "push failed without a newer remote commit; check network access and repository permissions"
  fi

  log "Rebasing the update onto the newer remote commit"
  if ! git rebase FETCH_HEAD; then
    git rebase --abort >/dev/null 2>&1 || true
    fail "rebase conflicted; the local update commit was kept on $BRANCH for manual resolution"
  fi
  git push "$REMOTE" "HEAD:refs/heads/$BRANCH" || \
    fail "push still failed after rebasing onto the latest $REMOTE/$BRANCH"
fi

PUBLISHED_COMMIT="$(git rev-parse HEAD)"
write_publish_record "$PUBLISHED_COMMIT"
log "Published $(git rev-parse --short "$PUBLISHED_COMMIT") to $REMOTE/$BRANCH; recorded $RUN_DATE"

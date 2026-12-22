#!/usr/bin/env bash
# Monthly yt-dlp refresh for Chickadee.
#
# Bumps yt-dlp in uv.lock, syncs the venv, runs the test suite, and notifies.
# It never rebuilds or restarts the bot container: deploying stays a deliberate
# step. On test failure uv.lock and the venv are restored to their prior state.
#
# Notification: appends to a log and, when possible, sends a Telegram message
# using CHICKADEE_TELEGRAM_BOT_TOKEN plus CHICKADEE_NOTIFY_CHAT_ID (or the first
# numeric id in CHICKADEE_ALLOWED_CHAT_IDS) from the repo's .env.

set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"

export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"

STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/chickadee"
LOG="$STATE_DIR/ytdlp-refresh.log"
mkdir -p "$STATE_DIR"

exec 9>"$STATE_DIR/ytdlp-refresh.lock"
flock -n 9 || exit 0

log() {
    printf '%s %s\n' "$(date -Is)" "$*" | tee -a "$LOG"
}

env_value() {
    [[ -f "$REPO/.env" ]] || return 0
    sed -n "s/^$1=//p" "$REPO/.env" | tail -1 | sed 's/^["'\'']//; s/["'\'']$//'
}

notify() {
    local msg="$1"
    log "$msg"

    local token chat
    token="$(env_value CHICKADEE_TELEGRAM_BOT_TOKEN)"
    chat="$(env_value CHICKADEE_NOTIFY_CHAT_ID)"
    if [[ -z "$chat" ]]; then
        chat="$(env_value CHICKADEE_ALLOWED_CHAT_IDS)"
        chat="${chat%%,*}"
    fi

    if [[ -n "$token" && "$chat" =~ ^-?[0-9]+$ ]]; then
        curl -fsS --max-time 20 \
            "https://api.telegram.org/bot${token}/sendMessage" \
            --data-urlencode "chat_id=$chat" \
            --data-urlencode "text=Chickadee maintenance: $msg" >/dev/null || true
    fi
}

old_version="$(.venv/bin/python -c 'import yt_dlp; print(yt_dlp.version.__version__)' 2>/dev/null || echo unknown)"
backup="$(mktemp)"
cp uv.lock "$backup"

if ! uv lock --upgrade-package yt-dlp -q; then
    cp "$backup" uv.lock
    rm -f "$backup"
    notify "yt-dlp refresh: uv lock failed"
    exit 1
fi

if cmp -s uv.lock "$backup"; then
    rm -f "$backup"
    log "yt-dlp already current ($old_version); nothing to do"
    exit 0
fi

uv sync -q
new_version="$(.venv/bin/python -c 'import yt_dlp; print(yt_dlp.version.__version__)')"

if .venv/bin/python -m pytest -q >>"$LOG" 2>&1; then
    rm -f "$backup"
    notify "yt-dlp $old_version -> $new_version: tests pass. Rebuild and redeploy when ready (docker compose build && docker compose up -d)."
else
    cp "$backup" uv.lock
    rm -f "$backup"
    uv sync -q
    notify "yt-dlp $old_version -> $new_version FAILED tests; uv.lock and venv restored. See $LOG."
    exit 1
fi

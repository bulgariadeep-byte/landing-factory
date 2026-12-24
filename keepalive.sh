#!/usr/bin/env bash
ROOT="/workspaces/landing-factory"
LOG_DIR="$ROOT/backend"
LOCK="/tmp/lf_keepalive.lock"
exec 9>"$LOCK"
flock -n 9 || exit 0

ensure_api() {
  if ! curl -sf --max-time 3 http://127.0.0.1:8090/health >/dev/null 2>&1; then
    cd "$ROOT" || return
    nohup python3 -m uvicorn backend.app:app --host 0.0.0.0 --port 8090 >> "$LOG_DIR/server.log" 2>&1 < /dev/null 9>&- &
    echo "[$(date -u '+%F %T')] keepalive restarted API" >> "$LOG_DIR/keepalive.log"
  fi
}

ensure_bot() {
  if ! pgrep -f "[b]ackend/bot.py" >/dev/null 2>&1; then
    cd "$ROOT" || return
    nohup python3 "$ROOT/backend/bot.py" >> "$LOG_DIR/bot.log" 2>&1 < /dev/null 9>&- &
    echo "[$(date -u '+%F %T')] keepalive restarted BOT" >> "$LOG_DIR/keepalive.log"
  fi
}

while true;
do
  [ -x "$ROOT/backup_db.sh" ] && "$ROOT/backup_db.sh"
  ensure_api
  ensure_bot
  sleep 20
done

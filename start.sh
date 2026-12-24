#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_DIR="$ROOT/backend/pids"
LOG_DIR="$ROOT/backend"
mkdir -p "$PID_DIR" "$LOG_DIR"
API_PID="$PID_DIR/api.pid"
BOT_PID="$PID_DIR/bot.pid"
PORT="${LF_PORT:-8090}"
FUNNEL_PORT="${LF_FUNNEL_PORT:-8443}"
is_alive() { [ -f "$1" ] && kill -0 "$(cat "$1" 2>/dev/null)" 2>/dev/null; }
case "${1:-status}" in
  start)
    cd "$ROOT"
    is_alive "$API_PID" || (nohup python3 -m uvicorn backend.app:app --host 0.0.0.0 --port "$PORT" >> "$LOG_DIR/server.log" 2>&1 < /dev/null & echo $! > "$API_PID")
    is_alive "$BOT_PID" || (nohup python3 "$ROOT/backend/bot.py" >> "$LOG_DIR/bot.log" 2>&1 < /dev/null & echo $! > "$BOT_PID")
    sudo -n tailscale funnel --bg --https="$FUNNEL_PORT" "$PORT" >/dev/null 2>&1 || true
    sleep 2
    echo "Started. Preview: https://codespaces-bca150.tailcaf9d8.ts.net:${FUNNEL_PORT}/"
    ;;
  stop)
    for pf in "$API_PID" "$BOT_PID"; do
      if is_alive "$pf"; then kill "$(cat "$pf")" 2>/dev/null || true; rm -f "$pf"; fi
    done
    echo "Stopped."
    ;;
  restart) "$0" stop; sleep 1; "$0" start ;;
  build) cd "$ROOT" && python3 factory.py ;;
  status)
    pgrep -af "uvicorn backend.app:app" | grep python3 || echo "API: stopped"
    pgrep -af "backend/bot.py" | grep python3 || echo "Bot: stopped"
    curl -sS "http://127.0.0.1:${PORT}/health" && echo "" || echo "API health failed"
    curl -sS --max-time 6 -o /dev/null -w "PUBLIC_HTTP=%{http_code}\n" "https://codespaces-bca150.tailcaf9d8.ts.net:${FUNNEL_PORT}/" || true
    ;;
  logs)
    tail -n 10 "$LOG_DIR/server.log" 2>/dev/null || true
    echo "---"
    tail -n 10 "$LOG_DIR/bot.log" 2>/dev/null || true
    ;;
  *) echo "Usage: ./start.sh {start|stop|restart|status|build|logs}"; exit 1 ;;
esac

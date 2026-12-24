#!/usr/bin/env bash
ROOT="/workspaces/landing-factory"
DB="$ROOT/backend/leads.db"
OUT_DIR="$ROOT/backups"
mkdir -p "$OUT_DIR"
STAMP=$(date -u '+%Y%m%d')
OUT="$OUT_DIR/leads_${STAMP}.db"
if [ -f "$DB" ] && [ ! -f "$OUT" ]; then
  python3 - "$DB" "$OUT" <<'PY'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1])
dst = sqlite3.connect(sys.argv[2])
src.backup(dst)
dst.close()
src.close()
PY
  ls -1t "$OUT_DIR"/leads_*.db 2>/dev/null | tail -n +15 | xargs -r rm -f
  echo "[$(date -u '+%F %T')] backup created: $OUT" >> "$ROOT/backend/keepalive.log"
fi

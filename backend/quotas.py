#!/usr/bin/env python3
"""Daily per-user usage quotas stored in SQLite (admins exempt)."""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("LEADS_DB_PATH", str(BASE_DIR / "leads.db")))
OWNER_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

LIMITS = {
    "ai_create": int(os.getenv("QUOTA_AI_CREATE_DAILY", "10")),
    "ai_edit": int(os.getenv("QUOTA_AI_EDIT_DAILY", "25")),
    "tpl_create": int(os.getenv("QUOTA_TPL_CREATE_DAILY", "20")),
}


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def init_quota_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS usage_quotas (
                chat_id TEXT NOT NULL,
                action TEXT NOT NULL,
                day TEXT NOT NULL,
                count INTEGER DEFAULT 0,
                PRIMARY KEY (chat_id, action, day)
            )
            """
        )
        conn.commit()


def check_and_consume(chat_id: str | int, action: str) -> tuple[bool, int, int]:
    """Returns (allowed, used_after, limit). Admins are always allowed."""
    cid = str(chat_id)
    limit = LIMITS.get(action, 50)
    if OWNER_CHAT_ID and cid == OWNER_CHAT_ID:
        return True, 0, 9999
    init_quota_db()
    day = _today()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT count FROM usage_quotas WHERE chat_id = ? AND action = ? AND day = ?",
            (cid, action, day),
        ).fetchone()
        used = row[0] if row else 0
        if used >= limit:
            return False, used, limit
        conn.execute(
            """
            INSERT INTO usage_quotas (chat_id, action, day, count) VALUES (?, ?, ?, 1)
            ON CONFLICT(chat_id, action, day) DO UPDATE SET count = count + 1
            """,
            (cid, action, day),
        )
        conn.commit()
        return True, used + 1, limit

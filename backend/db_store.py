#!/usr/bin/env python3
"""SQLite multi-user ownership & isolation store for Landing Page Factory."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
FACTORY_DIR = BASE_DIR.parent
DB_PATH = Path(os.getenv("LEADS_DB_PATH", str(BASE_DIR / "leads.db")))
ENV_PATH = BASE_DIR / ".env"

if ENV_PATH.exists():
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

OWNER_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.row_factory = sqlite3.Row
    return conn


def init_multiuser_db() -> None:
    with _conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                chat_id TEXT PRIMARY KEY,
                first_name TEXT DEFAULT '',
                username TEXT DEFAULT '',
                role TEXT DEFAULT 'user',
                created_at TEXT NOT NULL,
                last_seen TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_projects (
                slug TEXT PRIMARY KEY,
                owner_chat_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_up_owner ON user_projects (owner_chat_id)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_templates (
                tpl_id TEXT PRIMARY KEY,
                owner_chat_id TEXT NOT NULL,
                name TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_ut_owner ON user_templates (owner_chat_id)")

        # Seed owner user if configured
        if OWNER_CHAT_ID:
            now = _now()
            conn.execute(
                """
                INSERT INTO users (chat_id, first_name, username, role, created_at, last_seen)
                VALUES (?, 'Owner', '', 'admin', ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET role='admin'
                """,
                (OWNER_CHAT_ID, now, now),
            )

        # Auto-assign legacy projects in configs/ to OWNER_CHAT_ID
        configs_dir = FACTORY_DIR / "configs"
        if configs_dir.exists() and OWNER_CHAT_ID:
            existing = {r["slug"] for r in conn.execute("SELECT slug FROM user_projects").fetchall()}
            for p in configs_dir.glob("*.json"):
                slug = p.stem
                if slug not in existing:
                    conn.execute(
                        "INSERT OR IGNORE INTO user_projects (slug, owner_chat_id, created_at) VALUES (?, ?, ?)",
                        (slug, OWNER_CHAT_ID, _now()),
                    )

        # Auto-assign legacy non-builtin templates to OWNER_CHAT_ID
        tpls_dir = FACTORY_DIR / "templates"
        if tpls_dir.exists() and OWNER_CHAT_ID:
            existing_t = {r["tpl_id"] for r in conn.execute("SELECT tpl_id FROM user_templates").fetchall()}
            for p in tpls_dir.glob("*.json"):
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    meta = data.get("meta", {})
                    if meta.get("builtin"):
                        continue
                    tid = meta.get("id") or p.stem
                    if tid not in existing_t:
                        conn.execute(
                            "INSERT OR IGNORE INTO user_templates (tpl_id, owner_chat_id, name, created_at) VALUES (?, ?, ?, ?)",
                            (tid, OWNER_CHAT_ID, meta.get("name", tid), _now()),
                        )
                except Exception:
                    continue
        conn.commit()


def upsert_user(chat_id: str | int, first_name: str = "", username: str = "") -> None:
    cid = str(chat_id)
    role = "admin" if OWNER_CHAT_ID and cid == OWNER_CHAT_ID else "user"
    now = _now()
    with _conn() as conn:
        conn.execute(
            """
            INSERT INTO users (chat_id, first_name, username, role, created_at, last_seen)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                first_name = COALESCE(NULLIF(excluded.first_name, ''), users.first_name),
                username = COALESCE(NULLIF(excluded.username, ''), users.username),
                last_seen = excluded.last_seen
            """,
            (cid, first_name or "", username or "", role, now, now),
        )
        conn.commit()


def register_project(slug: str, owner_chat_id: str | int) -> None:
    cid = str(owner_chat_id)
    with _conn() as conn:
        conn.execute(
            """
            INSERT INTO user_projects (slug, owner_chat_id, created_at)
            VALUES (?, ?, ?)
            ON CONFLICT(slug) DO UPDATE SET owner_chat_id = excluded.owner_chat_id
            """,
            (slug, cid, _now()),
        )
        conn.commit()


def unregister_project(slug: str) -> None:
    with _conn() as conn:
        conn.execute("DELETE FROM user_projects WHERE slug = ?", (slug,))
        conn.commit()


def get_project_owner(slug: str) -> str | None:
    with _conn() as conn:
        row = conn.execute("SELECT owner_chat_id FROM user_projects WHERE slug = ?", (slug,)).fetchone()
        return row["owner_chat_id"] if row else None


def list_user_project_slugs(chat_id: str | int) -> set[str]:
    cid = str(chat_id)
    with _conn() as conn:
        rows = conn.execute("SELECT slug FROM user_projects WHERE owner_chat_id = ?", (cid,)).fetchall()
        return {r["slug"] for r in rows}


def can_access_project(chat_id: str | int, slug: str) -> bool:
    cid = str(chat_id)
    owner = get_project_owner(slug)
    if owner is None:
        return False
    return owner == cid


def register_template(tpl_id: str, owner_chat_id: str | int, name: str = "") -> None:
    cid = str(owner_chat_id)
    with _conn() as conn:
        conn.execute(
            """
            INSERT INTO user_templates (tpl_id, owner_chat_id, name, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(tpl_id) DO UPDATE SET owner_chat_id = excluded.owner_chat_id, name = excluded.name
            """,
            (tpl_id, cid, name, _now()),
        )
        conn.commit()


def unregister_template(tpl_id: str) -> None:
    with _conn() as conn:
        conn.execute("DELETE FROM user_templates WHERE tpl_id = ?", (tpl_id,))
        conn.commit()


def get_template_owner(tpl_id: str) -> str | None:
    with _conn() as conn:
        row = conn.execute("SELECT owner_chat_id FROM user_templates WHERE tpl_id = ?", (tpl_id,)).fetchone()
        return row["owner_chat_id"] if row else None


def list_user_template_ids(chat_id: str | int) -> set[str]:
    cid = str(chat_id)
    with _conn() as conn:
        rows = conn.execute("SELECT tpl_id FROM user_templates WHERE owner_chat_id = ?", (cid,)).fetchall()
        return {r["tpl_id"] for r in rows}


def can_access_template(chat_id: str | int, tpl_id: str, is_builtin: bool = False) -> bool:
    if is_builtin:
        return True
    cid = str(chat_id)
    return get_template_owner(tpl_id) == cid


def admin_summary() -> dict:
    with _conn() as conn:
        users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        projects = conn.execute("SELECT COUNT(*) FROM user_projects").fetchone()[0]
        templates = conn.execute("SELECT COUNT(*) FROM user_templates").fetchone()[0]
        leads = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
        views = conn.execute("SELECT COUNT(*) FROM events WHERE event_type = 'view'").fetchone()[0]
        clicks = conn.execute("SELECT COUNT(*) FROM events WHERE event_type = 'click'").fetchone()[0]
        top_users = conn.execute(
            """
            SELECT u.chat_id, u.first_name, u.username, COUNT(p.slug) AS cnt
            FROM users u
            LEFT JOIN user_projects p ON u.chat_id = p.owner_chat_id
            GROUP BY u.chat_id
            ORDER BY cnt DESC, u.last_seen DESC
            LIMIT 8
            """
        ).fetchall()
    return {
        "users": users,
        "projects": projects,
        "templates": templates,
        "leads": leads,
        "views": views,
        "clicks": clicks,
        "top_users": [dict(r) for r in top_users],
    }


if __name__ == "__main__":
    init_multiuser_db()
    print("MULTIUSER_DB_OK:", admin_summary())

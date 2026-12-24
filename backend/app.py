#!/usr/bin/env python3
"""Lightweight FastAPI backend for Landing Page Factory: SQLite + instant Telegram alerts."""
import html
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
if ENV_PATH.exists():
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())
FACTORY_DIR = BASE_DIR.parent
DIST_DIR = FACTORY_DIR / "dist"
DB_PATH = Path(os.getenv("LEADS_DB_PATH", str(BASE_DIR / "leads.db")))
import sys as _sys
_sys.path.insert(0, str(BASE_DIR))
import db_store  # noqa: E402

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "").strip()


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT NOT NULL,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                note TEXT DEFAULT '',
                page_url TEXT DEFAULT '',
                ip TEXT DEFAULT '',
                telegram_sent INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT NOT NULL,
                event_type TEXT NOT NULL,
                meta TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_slug_type ON events (slug, event_type)")
        conn.commit()


async def send_telegram_alert(lead: dict) -> bool:
    target_chat = db_store.get_project_owner(lead["slug"]) or TELEGRAM_CHAT_ID
    if not TELEGRAM_BOT_TOKEN or not target_chat:
        return False
    text = (
        f"<b>طلب جديد — مصنع صفحات الهبوط</b>\n"
        f"• <b>الصفحة:</b> {html.escape(lead['slug'])}\n"
        f"• <b>الاسم:</b> {html.escape(lead['name'])}\n"
        f"• <b>الهاتف:</b> <code>{html.escape(lead['phone'])}</code>\n"
        f"• <b>ملاحظة:</b> {html.escape(lead['note'] or '—')}\n"
        f"• <b>الوقت (UTC):</b> {html.escape(lead['created_at'])}\n"
        f"• <b>رقم الطلب:</b> #{lead['id']}"
    )
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                url,
                json={
                    "chat_id": target_chat,
                    "text": text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
            )
            return resp.status_code == 200
    except Exception:
        return False


app = FastAPI(title="Landing Factory Leads API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.get("/health")
def health() -> dict:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        total = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
    return {
        "ok": True,
        "leads_total": total,
        "telegram_configured": bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID),
    }




@app.get("/health/full")
def health_full() -> dict:
    import shutil
    init_db()
    db_store.init_multiuser_db()
    with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
        wal = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        leads_total = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
        views_total = conn.execute("SELECT COUNT(*) FROM events WHERE event_type = 'view'").fetchone()[0]
        clicks_total = conn.execute("SELECT COUNT(*) FROM events WHERE event_type = 'click'").fetchone()[0]
    summary = db_store.admin_summary()
    du = shutil.disk_usage(FACTORY_DIR)
    return {
        "ok": True,
        "db_journal_mode": wal,
        "users": summary["users"],
        "projects": summary["projects"],
        "custom_templates": summary["templates"],
        "leads_total": leads_total,
        "views_total": views_total,
        "clicks_total": clicks_total,
        "disk_free_mb": round(du.free / (1024 * 1024), 1),
        "telegram_configured": bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID),
    }


@app.post("/api/leads")
async def create_lead(request: Request) -> dict:
    init_db()
    ctype = request.headers.get("content-type", "")
    if "application/json" in ctype:
        data = await request.json()
    else:
        form = await request.form()
        data = dict(form)

    slug = str(data.get("slug", "default")).strip()[:80] or "default"
    name = str(data.get("name", "")).strip()[:120]
    phone = str(data.get("phone", "")).strip()[:60]
    note = str(data.get("note", "")).strip()[:800]
    page_url = str(data.get("page_url", "")).strip()[:300]

    if not name or not phone:
        raise HTTPException(status_code=400, detail="الاسم ورقم الهاتف مطلوبان.")

    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    ip = request.client.host if request.client else ""

    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            """
            INSERT INTO leads (slug, name, phone, note, page_url, ip, telegram_sent, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (slug, name, phone, note, page_url, ip, created_at),
        )
        lead_id = cur.lastrowid
        conn.commit()

    lead = {
        "id": lead_id,
        "slug": slug,
        "name": name,
        "phone": phone,
        "note": note,
        "page_url": page_url,
        "created_at": created_at,
    }
    sent = await send_telegram_alert(lead)
    if sent:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("UPDATE leads SET telegram_sent = 1 WHERE id = ?", (lead_id,))
            conn.commit()

    return {
        "ok": True,
        "id": lead_id,
        "telegram_sent": sent,
        "message": "تم استلام طلبك بنجاح! سنتواصل معك قريباً.",
    }


@app.get("/api/leads")
def list_leads(limit: int = 50, x_admin_key: str = Header(default="")) -> dict:
    if ADMIN_API_KEY and x_admin_key != ADMIN_API_KEY:
        raise HTTPException(status_code=401, detail="Unauthorized")
    init_db()
    limit = max(1, min(limit, 200))
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, slug, name, phone, note, page_url, telegram_sent, created_at "
            "FROM leads ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return {"ok": True, "leads": [dict(r) for r in rows]}




ALLOWED_EVENTS = {"view", "cta_click", "whatsapp_click"}


def _compute_stats(conn: sqlite3.Connection, slug: str) -> dict:
    rows = conn.execute(
        "SELECT event_type, COUNT(*) FROM events WHERE slug = ? GROUP BY event_type",
        (slug,),
    ).fetchall()
    counts = {r[0]: r[1] for r in rows}
    views = counts.get("view", 0)
    cta_clicks = counts.get("cta_click", 0)
    wa_clicks = counts.get("whatsapp_click", 0)
    leads = conn.execute("SELECT COUNT(*) FROM leads WHERE slug = ?", (slug,)).fetchone()[0]
    conv_rate = round((leads / views) * 100.0, 1) if views > 0 else 0.0
    return {
        "slug": slug,
        "views": views,
        "cta_clicks": cta_clicks,
        "whatsapp_clicks": wa_clicks,
        "leads": leads,
        "conversion_rate": conv_rate,
    }


@app.post("/api/event")
async def track_event(request: Request) -> dict:
    init_db()
    raw = await request.body()
    data = {}
    if raw:
        try:
            import json as _json
            data = _json.loads(raw.decode("utf-8"))
        except Exception:
            try:
                form = await request.form()
                data = dict(form)
            except Exception:
                data = {}
    slug = str(data.get("slug", "default")).strip()[:80] or "default"
    ev_type = str(data.get("event_type", "")).strip().lower()
    meta = str(data.get("meta", "")).strip()[:200]
    if ev_type not in ALLOWED_EVENTS:
        raise HTTPException(status_code=400, detail="Invalid event_type")
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO events (slug, event_type, meta, created_at) VALUES (?, ?, ?, ?)",
            (slug, ev_type, meta, created_at),
        )
        conn.commit()
    return {"ok": True}


@app.get("/api/stats/{slug}")
def stats_for_slug(slug: str) -> dict:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        return {"ok": True, **_compute_stats(conn, slug)}


@app.get("/api/stats")
def stats_all() -> dict:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        slugs = set(r[0] for r in conn.execute("SELECT DISTINCT slug FROM events").fetchall())
        slugs.update(r[0] for r in conn.execute("SELECT DISTINCT slug FROM leads").fetchall())
        items = [_compute_stats(conn, s) for s in sorted(slugs)]
    return {"ok": True, "items": items}

if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(DIST_DIR), html=True), name="dist")

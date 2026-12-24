#!/usr/bin/env python3
"""Smart Telegram Control Plane V6 — Multi-User Isolation (SQLite), Guided Wizard, Template Studio & Section Editor."""
import html
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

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

sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(FACTORY_DIR))
import ai_builder  # noqa: E402
import db_store  # noqa: E402
import engine  # noqa: E402
import quotas  # noqa: E402
import templates_lib  # noqa: E402

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
OWNER_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
API_BASE = f"https://api.telegram.org/bot{TOKEN}"

# Isolated per-user UX sessions keyed by chat_id
SESSIONS: dict[str, dict[str, str | None]] = {}

SECTION_LABELS = {
    "hero": "العنوان الرئيسي (الهيرو) والوصف الفرعي والشارة العلوية",
    "features": "قسم المزايا والنقاط التنافسية (3 إلى 4 مزايا مقنعة)",
    "pricing": "قسم الباقات والأسعار (3 باقات واضحة مع تمييز الأكثر طلباً)",
    "testimonials": "قسم آراء العملاء (3 تقييمات واقعية ومختصرة)",
    "faq": "قسم الأسئلة الشائعة (4 أسئلة وإجابات واضحة)",
}


def get_session(chat_id: str | int) -> dict[str, str | None]:
    cid = str(chat_id)
    if cid not in SESSIONS:
        SESSIONS[cid] = {
            "mode": None,
            "active_slug": None,
            "section_hint": None,
            "wiz_tpl": None,
            "wiz_brand": None,
            "wiz_subtitle": None,
            "wiz_theme": None,
        }
    return SESSIONS[cid]


def reset_session(chat_id: str | int) -> None:
    s = get_session(chat_id)
    for k in s:
        s[k] = None


def is_admin(chat_id: str | int) -> bool:
    return bool(OWNER_CHAT_ID) and str(chat_id) == OWNER_CHAT_ID


def log(msg: str) -> None:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def esc(v: object) -> str:
    return html.escape(str(v or ""), quote=True)


def tg_call(method: str, payload: dict, timeout: float = 15.0) -> dict:
    try:
        r = httpx.post(f"{API_BASE}/{method}", json=payload, timeout=timeout)
        data = r.json()
        if not data.get("ok") and "message is not modified" not in str(data.get("description", "")):
            log(f"Telegram {method} error: {data.get('error_code')} {data.get('description')}")
        return data
    except Exception as exc:
        log(f"Telegram {method} exception: {exc}")
        return {"ok": False, "error": str(exc)}


def tg_typing(chat_id: str | int) -> None:
    tg_call("sendChatAction", {"chat_id": chat_id, "action": "typing"}, timeout=5.0)


def tg_answer_cb(cb_id: str, text: str = "", show_alert: bool = False) -> None:
    payload: dict = {"callback_query_id": cb_id}
    if text:
        payload["text"] = text
        payload["show_alert"] = show_alert
    tg_call("answerCallbackQuery", payload, timeout=8.0)


def tg_send(chat_id: str | int, text: str, reply_markup: dict | None = None) -> int | None:
    payload: dict = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    res = tg_call("sendMessage", payload)
    return res["result"]["message_id"] if res.get("ok") else None


def tg_edit(chat_id: str | int, message_id: int, text: str, reply_markup: dict | None = None) -> None:
    payload: dict = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    tg_call("editMessageText", payload)


def tg_send_doc(chat_id: str | int, file_path: Path, filename: str, caption: str = "") -> None:
    try:
        with file_path.open("rb") as f:
            r = httpx.post(
                f"{API_BASE}/sendDocument",
                data={"chat_id": str(chat_id), "caption": caption, "parse_mode": "HTML"},
                files={"document": (filename, f, "application/zip")},
                timeout=30.0,
            )
            data = r.json()
            if not data.get("ok"):
                log(f"sendDocument error: {data}")
    except Exception as exc:
        log(f"sendDocument exception: {exc}")


def download_tg_photo(file_id: str, slug: str, slot: str) -> str:
    """Download Telegram photo to dist/assets/<slug>/<slot>.<ext> and return public relative URL."""
    info = tg_call("getFile", {"file_id": file_id}, timeout=15.0)
    if not info.get("ok"):
        raise RuntimeError(info.get("description") or "تعذّر جلب ملف الصورة من تيليجرام")
    file_path = info["result"]["file_path"]
    ext = Path(file_path).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"
    assets_dir = FACTORY_DIR / "dist" / "assets" / slug
    assets_dir.mkdir(parents=True, exist_ok=True)
    out_file = assets_dir / f"{slot}{ext}"
    dl_url = f"https://api.telegram.org/file/bot{TOKEN}/{file_path}"
    r = httpx.get(dl_url, timeout=30.0)
    r.raise_for_status()
    out_file.write_bytes(r.content)
    return f"/assets/{slug}/{slot}{ext}?v={int(time.time())}"


def save_media_or_pixel(slug: str, key: str, value: str | None) -> None:
    import json as _json
    engine.save_snapshot(slug, reason=f"set:{key}")
    cfg = engine._load_cfg(slug)
    if value:
        cfg[key] = value
    else:
        cfg.pop(key, None)
    engine._cfg_path(slug).write_text(_json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    engine.build_and_verify(slug)


def register_commands() -> None:
    tg_call(
        "setMyCommands",
        {
            "commands": [
                {"command": "menu", "description": "لوحة التحكم الرئيسية"},
                {"command": "new", "description": "إنشاء صفحة جديدة (معالج / AI)"},
                {"command": "templates", "description": "مكتبة القوالب الجاهزة"},
                {"command": "projects", "description": "مشاريعي الخاصة"},
                {"command": "stats", "description": "الأداء ومعدل التحويل"},
                {"command": "leads", "description": "آخر الطلبات الواردة"},
                {"command": "cancel", "description": "إلغاء الخطوة الحالية"},
            ]
        },
    )


def persistent_reply_keyboard() -> dict:
    return {
        "keyboard": [
            [{"text": "✨ إنشاء صفحة"}, {"text": "🧩 مكتبة القوالب"}],
            [{"text": "📁 مشاريعي"}, {"text": "📊 الأداء والعملاء"}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def main_inline_keyboard(chat_id: str | int) -> dict:
    rows = [
        [
            {"text": "✨ إنشاء صفحة جديدة", "callback_data": "create:menu"},
            {"text": "🧩 مكتبة القوالب", "callback_data": "tpl:list"},
        ],
        [
            {"text": "📁 مشاريعي", "callback_data": "list"},
            {"text": "📊 الأداء والعملاء", "callback_data": "analytics:menu"},
        ],
    ]
    if is_admin(chat_id):
        rows.append([{"text": "👑 لوحة المشرف", "callback_data": "admin:panel"}])
    return {"inline_keyboard": rows}


def create_mode_keyboard() -> dict:
    return {
        "inline_keyboard": [
            [{"text": "🧭 معالج الخطوات (من قالب جاهز)", "callback_data": "wiz:start"}],
            [{"text": "🤖 إنشاء سريع بالذكاء (سطر واحد)", "callback_data": "mode:new_ai"}],
            [{"text": "🏠 الرئيسية", "callback_data": "home"}],
        ]
    }


def templates_list_keyboard(chat_id: str | int) -> dict:
    tpls = templates_lib.list_templates(chat_id=chat_id)
    rows = []
    for t in tpls:
        badge = "⭐" if t.get("builtin") else "🧩"
        rows.append([{"text": f"{t.get('icon', badge)} {t.get('name', t['id'])}", "callback_data": f"tpl:open:{t['id']}"}])
    rows.append([{"text": "🏠 الرئيسية", "callback_data": "home"}])
    return {"inline_keyboard": rows}


def wizard_templates_keyboard(chat_id: str | int) -> dict:
    tpls = templates_lib.list_templates(chat_id=chat_id)
    rows = []
    buf = []
    for t in tpls:
        buf.append({"text": f"{t.get('icon', '🧩')} {t.get('name', t['id'])[:18]}", "callback_data": f"wiz:tpl:{t['id']}"})
        if len(buf) == 2:
            rows.append(buf)
            buf = []
    if buf:
        rows.append(buf)
    rows.append([{"text": "🔙 رجوع", "callback_data": "create:menu"}])
    return {"inline_keyboard": rows}


def theme_picker_keyboard(prefix: str, back_cb: str) -> dict:
    rows = []
    buf = []
    for key, val in templates_lib.THEME_PRESETS.items():
        buf.append({"text": val["label"], "callback_data": f"{prefix}:{key}"})
        if len(buf) == 2:
            rows.append(buf)
            buf = []
    if buf:
        rows.append(buf)
    rows.append([{"text": "🔙 رجوع", "callback_data": back_cb}])
    return {"inline_keyboard": rows}


def template_detail_keyboard(tpl: dict) -> dict:
    tid = tpl["id"]
    rows = []
    if tpl.get("builtin"):
        base_prev = engine.PREVIEW_BASE_URL.rstrip("/")
        rows.append([{"text": "👁 معاينة القالب حيّاً", "url": f"{base_prev}/preview/{tid}/"}])
    rows.extend([
        [{"text": "🚀 استخدم هذا القالب (معالج)", "callback_data": f"wiz:tpl:{tid}"}],
        [{"text": "🤖 تخصيص القالب بالذكاء فوراً", "callback_data": f"tpl:ai:{tid}"}],
        [{"text": "⚡ إنشاء تجريبي بضغطة واحدة", "callback_data": f"tpl:instant:{tid}"}],
    ])
    if not tpl.get("builtin"):
        rows.append([{"text": "🗑 حذف القالب المخصص", "callback_data": f"tpl:del:{tid}"}])
    rows.append([{"text": "🔙 كل القوالب", "callback_data": "tpl:list"}])
    return {"inline_keyboard": rows}


def project_keyboard(slug: str) -> dict:
    url = engine.preview_url(slug)
    return {
        "inline_keyboard": [
            [
                {"text": "🌐 فتح الصفحة", "url": url},
                {"text": "🛠 تعديل قسم", "callback_data": f"secmenu:{slug}"},
            ],
            [
                {"text": "✨ تحسين بالذكاء", "callback_data": f"polish:{slug}"},
                {"text": "💎 باقات + آراء", "callback_data": f"enrich:{slug}"},
            ],
            [
                {"text": "🎨 تغيير الألوان", "callback_data": f"thememenu:{slug}"},
                {"text": "💾 حفظ كقالب", "callback_data": f"savetpl:{slug}"},
            ],
            [
                {"text": "📊 إحصائيات", "callback_data": f"stats:{slug}"},
                {"text": "📦 ZIP", "callback_data": f"zip:{slug}"},
                {"text": "↩️ تراجع", "callback_data": f"undo:{slug}"},
            ],
            [
                {"text": "🔁 تكرار المشروع", "callback_data": f"dup:{slug}"},
                {"text": "🗑 حذف", "callback_data": f"delask:{slug}"},
            ],
            [{"text": "🔙 مشاريعي", "callback_data": "list"}],
        ]
    }


def section_editor_keyboard(slug: str) -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "🏷 الهيرو والعنوان", "callback_data": f"secedit:hero:{slug}"},
                {"text": "✨ المزايا", "callback_data": f"secedit:features:{slug}"},
            ],
            [
                {"text": "💎 الباقات والأسعار", "callback_data": f"secedit:pricing:{slug}"},
                {"text": "💬 آراء العملاء", "callback_data": f"secedit:testimonials:{slug}"},
            ],
            [
                {"text": "❓ الأسئلة الشائعة", "callback_data": f"secedit:faq:{slug}"},
                {"text": "📲 رقم واتساب", "callback_data": f"secedit:wa:{slug}"},
            ],
            [
                {"text": "🏷 رفع شعار (Logo)", "callback_data": f"secedit:logo:{slug}"},
                {"text": "📸 صورة المنتج/الهيرو", "callback_data": f"secedit:hero_img:{slug}"},
            ],
            [{"text": "📡 إضافة / تعديل Meta Pixel", "callback_data": f"secedit:pixel:{slug}"}],
            [
                {"text": "🎵 TikTok Pixel", "callback_data": f"secedit:tiktok:{slug}"},
                {"text": "📈 Google GA4", "callback_data": f"secedit:ga4:{slug}"},
            ],
            [{"text": "🤖 تعديل حر بالذكاء الاصطناعي", "callback_data": f"aiedit:{slug}"}],
            [{"text": "🔙 رجوع للمشروع", "callback_data": f"open:{slug}"}],
        ]
    }


def cancel_keyboard(back_cb: str = "home") -> dict:
    return {"inline_keyboard": [[{"text": "🚫 إلغاء", "callback_data": back_cb}]]}


def delete_confirm_keyboard(slug: str) -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "✅ نعم، احذف نهائياً", "callback_data": f"delyes:{slug}"},
                {"text": "↩️ إلغاء", "callback_data": f"open:{slug}"},
            ]
        ]
    }


def _query_stats(slug: str) -> dict:
    if not DB_PATH.exists():
        return {"views": 0, "clicks": 0, "leads": 0, "rate": 0.0}
    try:
        with sqlite3.connect(DB_PATH) as conn:
            views = conn.execute(
                "SELECT COUNT(*) FROM events WHERE slug = ? AND event_type = 'view'", (slug,)
            ).fetchone()[0]
            clicks = conn.execute(
                "SELECT COUNT(*) FROM events WHERE slug = ? AND event_type = 'click'", (slug,)
            ).fetchone()[0]
            leads = conn.execute(
                "SELECT COUNT(*) FROM leads WHERE slug = ?", (slug,)
            ).fetchone()[0]
    except Exception:
        return {"views": 0, "clicks": 0, "leads": 0, "rate": 0.0}
    rate = round((leads / views) * 100, 1) if views > 0 else 0.0
    return {"views": views, "clicks": clicks, "leads": leads, "rate": rate}


def user_projects(chat_id: str | int) -> list[dict]:
    owned = db_store.list_user_project_slugs(chat_id)
    return [p for p in engine.list_projects() if p["slug"] in owned]


def get_project_info(slug: str) -> dict:
    for p in engine.list_projects():
        if p["slug"] == slug:
            return p
    return {"slug": slug, "brand": slug, "url": engine.preview_url(slug), "mode": "dark", "snapshots": 0}


def format_project_card(p: dict, notice: str = "") -> str:
    st = _query_stats(p["slug"])
    mode_lbl = "🌙 داكن" if p.get("mode") == "dark" else "☀️ فاتح"
    head = f"{notice}\n\n" if notice else ""
    return (
        f"{head}"
        f"<b>{esc(p.get('brand', p['slug']))}</b>\n"
        f"<code>{esc(p['slug'])}</code> • {mode_lbl} • ↩️ {p.get('snapshots', 0)} نسخ\n"
        f"🔗 {esc(p['url'])}\n\n"
        f"👁 المشاهدات: <b>{st['views']}</b>  |  🖱 النقرات: <b>{st['clicks']}</b>\n"
        f"📩 الطلبات: <b>{st['leads']}</b>  |  📈 التحويل: <b>{st['rate']}%</b>"
    )


def show_home(chat_id: str | int, msg_id: int | None = None, send_reply_kb: bool = False) -> None:
    reset_session(chat_id)
    projects = user_projects(chat_id)
    tpls = templates_lib.list_templates(chat_id=chat_id)
    text = (
        "🏭 <b>مصنع صفحات الهبوط — لوحة التحكم</b>\n\n"
        f"📁 مشاريعك الخاصة: <b>{len(projects)}</b>\n"
        f"🧩 القوالب المتاحة لك: <b>{len(tpls)}</b>\n\n"
        "مساحتك معزولة بالكامل — لا يرى أي مستخدم مشاريعك أو قوالبك المخصصة أو طلبات عملائك."
    )
    if msg_id:
        tg_edit(chat_id, msg_id, text, main_inline_keyboard(chat_id))
    else:
        tg_send(chat_id, text, main_inline_keyboard(chat_id))
    if send_reply_kb:
        tg_send(chat_id, "تم تفعيل القائمة السفلية السريعة 👇", persistent_reply_keyboard())


def show_admin_panel(chat_id: str | int, msg_id: int | None = None) -> None:
    if not is_admin(chat_id):
        tg_send(chat_id, "⛔ هذه اللوحة مخصصة لمشرف النظام فقط.")
        return
    s = db_store.admin_summary()
    lines = [
        "👑 <b>لوحة المشرف — إحصائيات النظام</b>\n",
        f"👥 المستخدمون: <b>{s['users']}</b>",
        f"📁 إجمالي المشاريع: <b>{s['projects']}</b>",
        f"🧩 القوالب المخصصة: <b>{s['templates']}</b>",
        f"👁 المشاهدات: <b>{s['views']}</b>  |  🖱 النقرات: <b>{s['clicks']}</b>  |  📩 الطلبات: <b>{s['leads']}</b>\n",
        "<b>أبرز المستخدمين:</b>",
    ]
    for u in s["top_users"]:
        uname = f"@{u['username']}" if u["username"] else (u["first_name"] or u["chat_id"])
        lines.append(f"• {esc(uname)} (<code>{esc(u['chat_id'])}</code>) — {u['cnt']} مشروع")
    kb = {"inline_keyboard": [[{"text": "🏠 الرئيسية", "callback_data": "home"}]]}
    txt = "\n".join(lines)
    if msg_id:
        tg_edit(chat_id, msg_id, txt, kb)
    else:
        tg_send(chat_id, txt, kb)


def show_create_menu(chat_id: str | int, msg_id: int | None = None) -> None:
    reset_session(chat_id)
    text = (
        "✨ <b>إنشاء صفحة هبوط جديدة</b>\n\n"
        "اختر الطريقة الأنسب لك:\n"
        "• <b>معالج الخطوات:</b> اختر قالباً جاهزاً ثم الاسم واللون في 30 ثانية.\n"
        "• <b>إنشاء سريع بالذكاء:</b> اكتب فكرة مشروعك في سطر واحد وسيكتب المحتوى كاملاً."
    )
    if msg_id:
        tg_edit(chat_id, msg_id, text, create_mode_keyboard())
    else:
        tg_send(chat_id, text, create_mode_keyboard())


def show_templates_list(chat_id: str | int, msg_id: int | None = None) -> None:
    tpls = templates_lib.list_templates(chat_id=chat_id)
    builtin_cnt = sum(1 for t in tpls if t.get("builtin"))
    custom_cnt = len(tpls) - builtin_cnt
    text = (
        "🧩 <b>مكتبة القوالب الجاهزة</b>\n\n"
        f"⭐ قوالب رسمية: <b>{builtin_cnt}</b>  |  🧩 قوالبك الخاصة: <b>{custom_cnt}</b>\n\n"
        "اضغط على أي قالب لعرض تفاصيله أو استخدامه فوراً:"
    )
    if msg_id:
        tg_edit(chat_id, msg_id, text, templates_list_keyboard(chat_id))
    else:
        tg_send(chat_id, text, templates_list_keyboard(chat_id))


def send_projects_list(chat_id: str | int, msg_id: int | None = None) -> None:
    projects = user_projects(chat_id)
    if not projects:
        txt = "📭 لا توجد لديك مشاريع بعد. اضغط <b>إنشاء صفحة جديدة</b> للبدء!"
        kb = {"inline_keyboard": [[{"text": "✨ إنشاء صفحة جديدة", "callback_data": "create:menu"}]]}
        if msg_id:
            tg_edit(chat_id, msg_id, txt, kb)
        else:
            tg_send(chat_id, txt, kb)
        return
    rows = []
    for p in projects:
        st = _query_stats(p["slug"])
        rows.append([{
            "text": f"📄 {p['brand'][:22]}  •  👁{st['views']}  📩{st['leads']}",
            "callback_data": f"open:{p['slug']}",
        }])
    rows.append([
        {"text": "✨ إنشاء صفحة", "callback_data": "create:menu"},
        {"text": "🏠 الرئيسية", "callback_data": "home"},
    ])
    txt = f"📁 <b>مشاريعك الخاصة ({len(projects)})</b>\nاضغط على أي مشروع لإدارته أو تعديله:"
    if msg_id:
        tg_edit(chat_id, msg_id, txt, {"inline_keyboard": rows})
    else:
        tg_send(chat_id, txt, {"inline_keyboard": rows})


def send_stats(chat_id: str | int, slug: str = "all", msg_id: int | None = None) -> None:
    if slug == "all":
        projects = user_projects(chat_id)
        tv = tc = tl = 0
        lines = ["📊 <b>ملخص أداء مشاريعك ومعدل التحويل</b>\n"]
        if not projects:
            lines.append("لا توجد مشاريع بعد لعرض إحصائياتها.")
        for p in projects:
            st = _query_stats(p["slug"])
            tv += st["views"]
            tc += st["clicks"]
            tl += st["leads"]
            lines.append(f"• <b>{esc(p['brand'])}</b>: 👁 {st['views']} | 🖱 {st['clicks']} | 📩 {st['leads']} ({st['rate']}%)")
        rate = round((tl / tv) * 100, 1) if tv > 0 else 0.0
        lines.append(f"\n<b>الإجمالي:</b> 👁 {tv} مشاهدة • 🖱 {tc} نقرة • 📩 {tl} طلب ({rate}%)")
        kb = {"inline_keyboard": [
            [{"text": "📩 عرض آخر الطلبات", "callback_data": "leads"}],
            [{"text": "🏠 الرئيسية", "callback_data": "home"}],
        ]}
        txt = "\n".join(lines)
        if msg_id:
            tg_edit(chat_id, msg_id, txt, kb)
        else:
            tg_send(chat_id, txt, kb)
    else:
        if not db_store.can_access_project(chat_id, slug):
            tg_send(chat_id, "⛔ لا تملك صلاحية عرض هذا المشروع.")
            return
        p = get_project_info(slug)
        txt = format_project_card(p, notice="📊 <b>إحصائيات الصفحة المباشرة</b>")
        if msg_id:
            tg_edit(chat_id, msg_id, txt, project_keyboard(slug))
        else:
            tg_send(chat_id, txt, project_keyboard(slug))


def send_leads_summary(chat_id: str | int, msg_id: int | None = None) -> None:
    owned_slugs = list(db_store.list_user_project_slugs(chat_id))
    if not DB_PATH.exists() or not owned_slugs:
        txt = "📭 لا توجد طلبات مسجلة لمشاريعك حتى الآن."
    else:
        placeholders = ",".join("?" for _ in owned_slugs)
        with sqlite3.connect(DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                f"SELECT slug, name, phone, note, created_at FROM leads WHERE slug IN ({placeholders}) ORDER BY id DESC LIMIT 10",
                owned_slugs,
            ).fetchall()
        if not rows:
            txt = "📭 لا توجد طلبات مسجلة لمشاريعك حتى الآن."
        else:
            lines = [f"📩 <b>آخر {len(rows)} طلبات واردة لمشاريعك</b>\n"]
            for r in rows:
                lines.append(
                    f"• <b>{esc(r['name'])}</b> (<code>{esc(r['phone'])}</code>)\n"
                    f"  الصفحة: <code>{esc(r['slug'])}</code>\n"
                    f"  {esc((r['note'] or '')[:80])}"
                )
            txt = "\n\n".join(lines)
    kb = {"inline_keyboard": [
        [{"text": "📤 تصدير الطلبات (CSV)", "callback_data": "leads:csv"}],
        [{"text": "📊 الإحصائيات", "callback_data": "stats:all"}],
        [{"text": "🏠 الرئيسية", "callback_data": "home"}],
    ]}
    if msg_id:
        tg_edit(chat_id, msg_id, txt, kb)
    else:
        tg_send(chat_id, txt, kb)


def run_ai_create(prompt: str, chat_id: str | int) -> None:
    ok_q, used_q, lim_q = quotas.check_and_consume(chat_id, "ai_create")
    if not ok_q:
        tg_send(chat_id, f"⏳ وصلت إلى الحد اليومي لإنشاء الصفحات بالذكاء ({used_q}/{lim_q}). حاول غداً أو استخدم القوالب الجاهزة.", main_inline_keyboard(chat_id))
        return
    tg_typing(chat_id)
    mid = tg_send(chat_id, "⏳ <b>الخطوة 1/3:</b> تحليل الفكرة وكتابة المحتوى بالذكاء الاصطناعي...")
    try:
        res = ai_builder.generate_page(prompt)
        slug = res["slug"]
        db_store.register_project(slug, chat_id)
        if mid:
            tg_edit(chat_id, mid, "⚙️ <b>الخطوة 2/3:</b> تصميم وبناء الصفحة...")
        p = get_project_info(slug)
        txt = format_project_card(p, notice="✅ <b>تم إنشاء ونشر صفحتك بنجاح!</b>")
        if mid:
            tg_edit(chat_id, mid, txt, project_keyboard(slug))
        else:
            tg_send(chat_id, txt, project_keyboard(slug))
        log(f"User {chat_id} AI-created project {slug}")
    except Exception as exc:
        err = f"❌ تعذّر الإنشاء: <code>{esc(str(exc)[:220])}</code>"
        if mid:
            tg_edit(chat_id, mid, err, main_inline_keyboard(chat_id))
        else:
            tg_send(chat_id, err, main_inline_keyboard(chat_id))


def run_ai_edit(
    slug: str,
    instruction: str,
    chat_id: str | int,
    msg_id: int | None = None,
    notice: str = "✅ <b>تم تطبيق التعديل وحفظ نسخة تراجع (Undo)</b>",
) -> None:
    if not db_store.can_access_project(chat_id, slug):
        tg_send(chat_id, "⛔ لا تملك صلاحية تعديل هذا المشروع.")
        return
    ok_q, used_q, lim_q = quotas.check_and_consume(chat_id, "ai_edit")
    if not ok_q:
        tg_send(chat_id, f"⏳ وصلت إلى الحد اليومي للتعديلات بالذكاء ({used_q}/{lim_q}). يمكنك تعديل الألوان والشعار وواتساب بدون حد.", project_keyboard(slug))
        return
    tg_typing(chat_id)
    if msg_id:
        tg_edit(chat_id, msg_id, f"⏳ جارٍ تعديل <code>{esc(slug)}</code> بالذكاء الاصطناعي...")
    else:
        msg_id = tg_send(chat_id, f"⏳ جارٍ تعديل <code>{esc(slug)}</code> بالذكاء الاصطناعي...")
    try:
        ai_builder.edit_page(slug, instruction)
        p = get_project_info(slug)
        txt = format_project_card(p, notice=notice)
        if msg_id:
            tg_edit(chat_id, msg_id, txt, project_keyboard(slug))
        else:
            tg_send(chat_id, txt, project_keyboard(slug))
        log(f"User {chat_id} AI-edited {slug}")
    except Exception as exc:
        err = f"❌ تعذّر التعديل: <code>{esc(str(exc)[:220])}</code>"
        if msg_id:
            tg_edit(chat_id, msg_id, err, project_keyboard(slug))
        else:
            tg_send(chat_id, err, project_keyboard(slug))


def handle_message(msg: dict) -> None:
    chat = msg.get("chat", {})
    user = msg.get("from", {})
    chat_id = str(chat.get("id", ""))
    if not chat_id:
        return
    db_store.upsert_user(chat_id, first_name=user.get("first_name", ""), username=user.get("username", ""))
    sess = get_session(chat_id)
    photos = msg.get("photo")
    if photos:
        mode = sess.get("mode")
        slug = sess.get("active_slug")
        if mode in ("edit_logo", "edit_hero_img") and slug:
            reset_session(chat_id)
            if not db_store.can_access_project(chat_id, slug):
                tg_send(chat_id, "⛔ لا تملك صلاحية تعديل هذا المشروع.")
                return
            slot = "logo" if mode == "edit_logo" else "hero"
            cfg_key = "logo_url" if mode == "edit_logo" else "hero_image_url"
            label_ar = "الشعار (Logo)" if mode == "edit_logo" else "صورة المنتج/الهيرو"
            tg_typing(chat_id)
            mid = tg_send(chat_id, f"⏳ جارٍ رفع {label_ar} وتحديث الصفحة...")
            try:
                rel_url = download_tg_photo(photos[-1]["file_id"], slug, slot)
                save_media_or_pixel(slug, cfg_key, rel_url)
                p = get_project_info(slug)
                txt = format_project_card(p, notice=f"🖼✅ <b>تم حفظ {label_ar} ونشر التحديث</b>")
                if mid:
                    tg_edit(chat_id, mid, txt, project_keyboard(slug))
                else:
                    tg_send(chat_id, txt, project_keyboard(slug))
            except Exception as exc:
                err = f"❌ تعذّر حفظ الصورة: <code>{esc(str(exc)[:180])}</code>"
                if mid:
                    tg_edit(chat_id, mid, err, project_keyboard(slug))
                else:
                    tg_send(chat_id, err, project_keyboard(slug))
            return
        tg_send(chat_id, "📸 استلمت الصورة! لوضعها في صفحة هبوط، افتح المشروع من <b>📁 مشاريعي</b> ثم اضغط <b>🛠 تعديل قسم</b> ← <b>رفع شعار</b> أو <b>صورة المنتج</b>.", main_inline_keyboard(chat_id))
        return

    text = (msg.get("text") or "").strip()
    if not text:
        return

    if text in ("✨ إنشاء صفحة", "/new"):
        show_create_menu(chat_id)
        return
    if text in ("🧩 مكتبة القوالب", "/templates"):
        reset_session(chat_id)
        show_templates_list(chat_id)
        return
    if text in ("📁 مشاريعي", "/projects"):
        reset_session(chat_id)
        send_projects_list(chat_id)
        return
    if text in ("📊 الأداء والعملاء", "/stats"):
        reset_session(chat_id)
        send_stats(chat_id, "all")
        return
    if text == "/leads":
        reset_session(chat_id)
        send_leads_summary(chat_id)
        return
    if text == "/admin":
        show_admin_panel(chat_id)
        return
    if text in ("/start", "/menu"):
        show_home(chat_id, send_reply_kb=(text == "/start"))
        return
    if text == "/cancel":
        show_home(chat_id)
        return

    sess = get_session(chat_id)
    mode = sess.get("mode")

    if mode == "new_ai":
        reset_session(chat_id)
        run_ai_create(text, chat_id)
        return

    if mode == "edit_ai" and sess.get("active_slug"):
        slug = sess["active_slug"]
        hint = sess.get("section_hint")
        reset_session(chat_id)
        full_instruction = f"عدّل فقط {SECTION_LABELS[hint]} بناءً على التالي: {text}" if hint and hint in SECTION_LABELS else text
        run_ai_edit(slug, full_instruction, chat_id)
        return

    if mode in ("edit_logo", "edit_hero_img") and sess.get("active_slug"):
        slug = sess["active_slug"]
        reset_session(chat_id)
        if not db_store.can_access_project(chat_id, slug):
            tg_send(chat_id, "⛔ لا تملك صلاحية تعديل هذا المشروع.")
            return
        if text.lower() in ("حذف", "ازالة", "إزالة", "remove", "delete", "clear"):
            cfg_key = "logo_url" if mode == "edit_logo" else "hero_image_url"
            save_media_or_pixel(slug, cfg_key, None)
            p = get_project_info(slug)
            tg_send(chat_id, format_project_card(p, notice="🧹✅ <b>تمت إزالة الصورة وتحديث الصفحة</b>"), project_keyboard(slug))
            return
        tg_send(chat_id, "📸 أرسل <b>صورة</b> مباشرة من المعرض، أو أرسل <code>حذف</code> لإزالة الصورة الحالية.", cancel_keyboard(f"secmenu:{slug}"))
        sess["mode"] = mode
        sess["active_slug"] = slug
        return

    if mode == "edit_pixel" and sess.get("active_slug"):
        import re as _re
        slug = sess["active_slug"]
        reset_session(chat_id)
        if not db_store.can_access_project(chat_id, slug):
            tg_send(chat_id, "⛔ لا تملك صلاحية تعديل هذا المشروع.")
            return
        if text.lower() in ("حذف", "ازالة", "إزالة", "remove", "delete", "clear"):
            save_media_or_pixel(slug, "meta_pixel_id", None)
            p = get_project_info(slug)
            tg_send(chat_id, format_project_card(p, notice="🧹✅ <b>تمت إزالة Meta Pixel من الصفحة</b>"), project_keyboard(slug))
            return
        digits = _re.sub(r"\D+", "", text)
        if len(digits) < 6:
            tg_send(chat_id, "⚠️ معرّف Meta Pixel يجب أن يكون أرقاماً فقط (مثال: <code>123456789012345</code>). أعد الإرسال أو اضغط إلغاء.", cancel_keyboard(f"secmenu:{slug}"))
            sess["mode"] = "edit_pixel"
            sess["active_slug"] = slug
            return
        save_media_or_pixel(slug, "meta_pixel_id", digits)
        p = get_project_info(slug)
        tg_send(chat_id, format_project_card(p, notice=f"📡✅ <b>تم ربط Meta Pixel (<code>{digits}</code>) مع تتبع PageView وLead وContact</b>"), project_keyboard(slug))
        return

    if mode == "edit_tiktok" and sess.get("active_slug"):
        import re as _re
        slug = sess["active_slug"]
        reset_session(chat_id)
        if not db_store.can_access_project(chat_id, slug):
            tg_send(chat_id, "⛔ لا تملك صلاحية تعديل هذا المشروع.")
            return
        if text.lower() in ("حذف", "ازالة", "إزالة", "remove", "delete", "clear"):
            save_media_or_pixel(slug, "tiktok_pixel_id", None)
            p = get_project_info(slug)
            tg_send(chat_id, format_project_card(p, notice="🧹✅ <b>تمت إزالة TikTok Pixel</b>"), project_keyboard(slug))
            return
        clean = _re.sub(r"[^A-Za-z0-9]", "", text)
        if len(clean) < 6:
            tg_send(chat_id, "⚠️ معرّف TikTok Pixel غير صالح. أعد الإرسال أو اضغط إلغاء.", cancel_keyboard(f"secmenu:{slug}"))
            sess["mode"] = "edit_tiktok"; sess["active_slug"] = slug
            return
        save_media_or_pixel(slug, "tiktok_pixel_id", clean)
        p = get_project_info(slug)
        tg_send(chat_id, format_project_card(p, notice=f"🎵✅ <b>تم ربط TikTok Pixel (<code>{clean}</code>)</b>"), project_keyboard(slug))
        return

    if mode == "edit_ga4" and sess.get("active_slug"):
        import re as _re
        slug = sess["active_slug"]
        reset_session(chat_id)
        if not db_store.can_access_project(chat_id, slug):
            tg_send(chat_id, "⛔ لا تملك صلاحية تعديل هذا المشروع.")
            return
        if text.lower() in ("حذف", "ازالة", "إزالة", "remove", "delete", "clear"):
            save_media_or_pixel(slug, "ga4_id", None)
            p = get_project_info(slug)
            tg_send(chat_id, format_project_card(p, notice="🧹✅ <b>تمت إزالة Google GA4</b>"), project_keyboard(slug))
            return
        clean = _re.sub(r"[^A-Za-z0-9-]", "", text).upper()
        if not clean.startswith("G-") or len(clean) < 6:
            tg_send(chat_id, "⚠️ معرّف GA4 يجب أن يبدأ بـ <code>G-</code> (مثال: <code>G-XXXXXXXXXX</code>).", cancel_keyboard(f"secmenu:{slug}"))
            sess["mode"] = "edit_ga4"; sess["active_slug"] = slug
            return
        save_media_or_pixel(slug, "ga4_id", clean)
        p = get_project_info(slug)
        tg_send(chat_id, format_project_card(p, notice=f"📈✅ <b>تم ربط Google Analytics ({clean})</b>"), project_keyboard(slug))
        return

    if mode == "edit_wa" and sess.get("active_slug"):
        slug = sess["active_slug"]
        reset_session(chat_id)
        if not db_store.can_access_project(chat_id, slug):
            tg_send(chat_id, "⛔ لا تملك صلاحية تعديل هذا المشروع.")
            return
        try:
            engine.update_field(slug, "whatsapp", text)
            p = get_project_info(slug)
            tg_send(chat_id, format_project_card(p, notice="📲✅ <b>تم تحديث رقم واتساب بنجاح</b>"), project_keyboard(slug))
        except Exception as exc:
            tg_send(chat_id, f"❌ خطأ: <code>{esc(exc)}</code>", project_keyboard(slug))
        return

    if mode == "wiz_brand" and sess.get("wiz_tpl"):
        if "|" in text:
            brand, sub = [x.strip() for x in text.split("|", 1)]
        else:
            brand, sub = text.strip(), ""
        sess["wiz_brand"] = brand[:60]
        sess["wiz_subtitle"] = sub[:220]
        sess["mode"] = None
        tpl = templates_lib.get_template(sess["wiz_tpl"]) or {}
        tname = tpl.get("meta", {}).get("name", sess["wiz_tpl"])
        tg_send(
            chat_id,
            f"🧭 <b>الخطوة 3/3 — اختر الألوان والهوية</b>\n\n"
            f"القالب: <b>{esc(tname)}</b>\n"
            f"الاسم: <b>{esc(brand)}</b>\n"
            + (f"الوصف: {esc(sub)}\n\n" if sub else "\n")
            + "اختر لوحة الألوان المفضلة ليتم بناء صفحتك فوراً:",
            theme_picker_keyboard("wiz:theme", "wiz:start"),
        )
        return

    if mode == "wiz_wa" and sess.get("wiz_tpl"):
        wa = "" if text.lower() in ("تخطي", "skip", "-") else text
        tpl_id = sess["wiz_tpl"]
        brand = sess.get("wiz_brand") or "مشروعي الجديد"
        sub = sess.get("wiz_subtitle") or ""
        theme_key = sess.get("wiz_theme")
        reset_session(chat_id)
        tg_typing(chat_id)
        mid = tg_send(chat_id, "⚙️ جارٍ بناء ونشر صفحتك من القالب...")
        try:
            res = templates_lib.create_from_template(tpl_id, brand=brand, subtitle=sub, theme_key=theme_key, whatsapp=wa)
            db_store.register_project(res["slug"], chat_id)
            p = get_project_info(res["slug"])
            txt = format_project_card(p, notice=f"🚀✅ <b>تم إنشاء صفحتك من قالب «{esc(res['template_name'])}»!</b>")
            if mid:
                tg_edit(chat_id, mid, txt, project_keyboard(res["slug"]))
            else:
                tg_send(chat_id, txt, project_keyboard(res["slug"]))
        except Exception as exc:
            if mid:
                tg_edit(chat_id, mid, f"❌ تعذّر الإنشاء: <code>{esc(exc)}</code>", main_inline_keyboard(chat_id))
        return

    if text.startswith("/ai "):
        prompt = text[4:].strip()
        if prompt:
            run_ai_create(prompt, chat_id)
            return

    if len(text) >= 10 and not text.startswith("/"):
        run_ai_create(text, chat_id)
        return

    show_home(chat_id)


def _deny_cb(cb_id: str, msg: str = "⛔ غير مصرح بهذا العنصر") -> None:
    tg_answer_cb(cb_id, msg, show_alert=True)


def handle_callback(cb: dict) -> None:
    cb_id = cb.get("id", "")
    msg = cb.get("message") or {}
    user = cb.get("from") or {}
    chat_id = str(msg.get("chat", {}).get("id", ""))
    msg_id = msg.get("message_id")
    if not chat_id:
        return
    db_store.upsert_user(chat_id, first_name=user.get("first_name", ""), username=user.get("username", ""))
    data = cb.get("data") or ""
    sess = get_session(chat_id)

    if data == "home":
        tg_answer_cb(cb_id)
        show_home(chat_id, msg_id)
        return

    if data == "admin:panel":
        if not is_admin(chat_id):
            _deny_cb(cb_id, "⛔ للمشرف فقط")
            return
        tg_answer_cb(cb_id)
        show_admin_panel(chat_id, msg_id)
        return

    if data == "create:menu":
        tg_answer_cb(cb_id)
        show_create_menu(chat_id, msg_id)
        return

    if data == "mode:new_ai":
        tg_answer_cb(cb_id)
        sess["mode"] = "new_ai"
        tg_edit(
            chat_id,
            msg_id,
            "🤖 <b>الإنشاء السريع بالذكاء الاصطناعي</b>\n\n"
            "أرسل الآن وصفاً مختصراً لمشروعك (مثال: <i>عيادة أسنان في أم درمان مع حجز واتساب وعرض تبييض</i>):",
            cancel_keyboard("create:menu"),
        )
        return

    if data == "wiz:start":
        tg_answer_cb(cb_id)
        reset_session(chat_id)
        tg_edit(
            chat_id,
            msg_id,
            "🧭 <b>الخطوة 1/3 — اختر قالباً جاهزاً</b>\n\nاختر نوع النشاط الذي يناسب صفحتك:",
            wizard_templates_keyboard(chat_id),
        )
        return

    if data.startswith("wiz:tpl:"):
        tpl_id = data.split(":", 2)[2]
        tpl = templates_lib.get_template(tpl_id)
        if not tpl:
            _deny_cb(cb_id, "القالب غير موجود")
            return
        meta = tpl["meta"]
        if not db_store.can_access_template(chat_id, tpl_id, is_builtin=bool(meta.get("builtin"))):
            _deny_cb(cb_id, "⛔ لا تملك صلاحية استخدام هذا القالب")
            return
        tg_answer_cb(cb_id)
        reset_session(chat_id)
        sess = get_session(chat_id)
        sess["mode"] = "wiz_brand"
        sess["wiz_tpl"] = tpl_id
        tg_edit(
            chat_id,
            msg_id,
            f"🧭 <b>الخطوة 2/3 — اسم النشاط والوصف</b>\n\n"
            f"القالب المختار: <b>{meta.get('icon', '🧩')} {esc(meta.get('name', tpl_id))}</b>\n\n"
            "أرسل <b>اسم المشروع</b> فقط، أو مع وصف مختصر بهذا الشكل:\n"
            "<code>اسم المشروع | وصف قصير من سطر واحد</code>",
            cancel_keyboard("wiz:start"),
        )
        return

    if data.startswith("wiz:theme:"):
        theme_key = data.split(":", 2)[2]
        if not sess.get("wiz_tpl"):
            _deny_cb(cb_id, "انتهت الجلسة، ابدأ من جديد")
            show_create_menu(chat_id, msg_id)
            return
        tg_answer_cb(cb_id)
        sess["wiz_theme"] = theme_key
        sess["mode"] = "wiz_wa"
        tlabel = templates_lib.THEME_PRESETS.get(theme_key, {}).get("label", theme_key)
        tg_edit(
            chat_id,
            msg_id,
            f"📲 <b>اللمسة الأخيرة — رقم واتساب</b>\n\n"
            f"الاسم: <b>{esc(sess.get('wiz_brand'))}</b> • الألوان: <b>{esc(tlabel)}</b>\n\n"
            "أرسل رقم واتساب مع رمز الدولة (مثال: <code>249912345678</code>) أو اضغط <b>تخطي والبناء الآن</b>:",
            {"inline_keyboard": [
                [{"text": "⏭ تخطي والبناء الآن", "callback_data": "wiz:build_now"}],
                [{"text": "🚫 إلغاء", "callback_data": "create:menu"}],
            ]},
        )
        return

    if data == "wiz:build_now":
        tpl_id = sess.get("wiz_tpl")
        if not tpl_id:
            _deny_cb(cb_id, "ابدأ من جديد")
            show_create_menu(chat_id, msg_id)
            return
        tg_answer_cb(cb_id, "جارٍ البناء...")
        brand = sess.get("wiz_brand") or "مشروعي الجديد"
        sub = sess.get("wiz_subtitle") or ""
        theme_key = sess.get("wiz_theme")
        reset_session(chat_id)
        try:
            res = templates_lib.create_from_template(tpl_id, brand=brand, subtitle=sub, theme_key=theme_key)
            db_store.register_project(res["slug"], chat_id)
            p = get_project_info(res["slug"])
            tg_edit(
                chat_id,
                msg_id,
                format_project_card(p, notice=f"🚀✅ <b>تم إنشاء صفحتك من قالب «{esc(res['template_name'])}»!</b>"),
                project_keyboard(res["slug"]),
            )
        except Exception as exc:
            tg_edit(chat_id, msg_id, f"❌ خطأ: <code>{esc(exc)}</code>", main_inline_keyboard(chat_id))
        return

    if data == "tpl:list":
        tg_answer_cb(cb_id)
        show_templates_list(chat_id, msg_id)
        return

    if data.startswith("tpl:open:"):
        tid = data.split(":", 2)[2]
        tpl = templates_lib.get_template(tid)
        if not tpl:
            _deny_cb(cb_id, "القالب غير موجود")
            return
        meta = tpl["meta"]
        if not db_store.can_access_template(chat_id, tid, is_builtin=bool(meta.get("builtin"))):
            _deny_cb(cb_id)
            return
        tg_answer_cb(cb_id)
        tag = "⭐ قالب رسمي جاهز" if meta.get("builtin") else "🧩 قالب مخصص محفوظ لك"
        ai_p = meta.get("ai_prompt", "")
        prompt_block = f"\n\n🤖 <b>برومت جاهز للتعديل (اضغط للنسخ):</b>\n<code>{esc(ai_p)}</code>" if ai_p else ""
        tg_edit(
            chat_id,
            msg_id,
            f"{meta.get('icon', '🧩')} <b>{esc(meta.get('name', tid))}</b>\n"
            f"{tag} • {esc(meta.get('category', 'عام'))}\n\n"
            f"{esc(meta.get('description', ''))}{prompt_block}",
            template_detail_keyboard(meta),
        )
        return

    if data.startswith("tpl:ai:"):
        tid = data.split(":", 2)[2]
        tpl = templates_lib.get_template(tid)
        if not tpl:
            _deny_cb(cb_id, "القالب غير موجود")
            return
        meta = tpl["meta"]
        if not db_store.can_access_template(chat_id, tid, is_builtin=bool(meta.get("builtin"))):
            _deny_cb(cb_id)
            return
        tg_answer_cb(cb_id, "جارٍ تجهيز نسخة خاصة لك...")
        try:
            res = templates_lib.create_from_template(tid, brand=meta.get("name", tid))
            slug = res["slug"]
            db_store.register_project(slug, chat_id)
            reset_session(chat_id)
            s = get_session(chat_id)
            s["mode"] = "edit_ai"
            s["active_slug"] = slug
            ai_p = meta.get("ai_prompt", "")
            tg_edit(
                chat_id,
                msg_id,
                f"🤖 <b>نسختك جاهزة للتخصيص بالذكاء!</b>\n"
                f"المشروع: <code>{esc(slug)}</code>\n"
                f"🔗 {esc(engine.preview_url(slug))}\n\n"
                f"أرسل الآن تعديلك أو عدّل البرومت التالي وأرسله كما هو:\n"
                f"<code>{esc(ai_p)}</code>",
                cancel_keyboard(f"open:{slug}"),
            )
        except Exception as exc:
            tg_edit(chat_id, msg_id, f"❌ خطأ: <code>{esc(exc)}</code>", templates_list_keyboard(chat_id))
        return

    if data.startswith("tpl:instant:"):
        tid = data.split(":", 2)[2]
        tpl = templates_lib.get_template(tid)
        if not tpl:
            _deny_cb(cb_id, "القالب غير موجود")
            return
        meta = tpl["meta"]
        if not db_store.can_access_template(chat_id, tid, is_builtin=bool(meta.get("builtin"))):
            _deny_cb(cb_id)
            return
        tg_answer_cb(cb_id, "جارٍ إنشاء الصفحة...")
        try:
            res = templates_lib.create_from_template(tid, brand=meta.get("name", tid))
            db_store.register_project(res["slug"], chat_id)
            p = get_project_info(res["slug"])
            tg_edit(
                chat_id,
                msg_id,
                format_project_card(p, notice=f"⚡✅ <b>تم إنشاء نسخة جاهزة من قالب «{esc(meta.get('name', tid))}»!</b>"),
                project_keyboard(res["slug"]),
            )
        except Exception as exc:
            tg_edit(chat_id, msg_id, f"❌ خطأ: <code>{esc(exc)}</code>", templates_list_keyboard(chat_id))
        return

    if data.startswith("tpl:del:"):
        tid = data.split(":", 2)[2]
        ok, message = templates_lib.delete_template(tid, chat_id=chat_id)
        tg_answer_cb(cb_id, message, show_alert=not ok)
        if ok:
            show_templates_list(chat_id, msg_id)
        return

    if data == "list":
        tg_answer_cb(cb_id)
        send_projects_list(chat_id, msg_id)
        return

    if data == "analytics:menu":
        tg_answer_cb(cb_id)
        send_stats(chat_id, "all", msg_id)
        return

    if data == "leads":
        tg_answer_cb(cb_id)
        send_leads_summary(chat_id, msg_id)
        return

    if data == "leads:csv":
        import csv as _csv
        owned_slugs = list(db_store.list_user_project_slugs(chat_id))
        if not DB_PATH.exists() or not owned_slugs:
            _deny_cb(cb_id, "لا توجد طلبات لتصديرها")
            return
        placeholders = ",".join("?" for _ in owned_slugs)
        with sqlite3.connect(DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                f"SELECT id, slug, name, phone, note, page_url, created_at FROM leads WHERE slug IN ({placeholders}) ORDER BY id DESC",
                owned_slugs,
            ).fetchall()
        if not rows:
            _deny_cb(cb_id, "لا توجد طلبات مسجلة بعد")
            return
        tg_answer_cb(cb_id, "جارٍ تجهيز ملف CSV...")
        export_dir = FACTORY_DIR / "exports"
        export_dir.mkdir(parents=True, exist_ok=True)
        out_csv = export_dir / f"leads_{chat_id}.csv"
        with out_csv.open("w", encoding="utf-8-sig", newline="") as f:
            w = _csv.writer(f)
            w.writerow(["رقم الطلب", "الصفحة", "الاسم", "الهاتف", "ملاحظة", "الرابط", "التاريخ"])
            for r in rows:
                w.writerow([r["id"], r["slug"], r["name"], r["phone"], r["note"], r["page_url"], r["created_at"]])
        try:
            with out_csv.open("rb") as f:
                httpx.post(
                    f"{API_BASE}/sendDocument",
                    data={"chat_id": str(chat_id), "caption": f"📤 تصدير طلباتك ({len(rows)} طلب) — متوافق مع Excel", "parse_mode": "HTML"},
                    files={"document": (f"leads_{chat_id}.csv", f, "text/csv")},
                    timeout=30.0,
                )
        except Exception as exc:
            tg_send(chat_id, f"❌ خطأ في إرسال الملف: <code>{esc(exc)}</code>")
        return

    if data.startswith("stats:"):
        slug = data.split(":", 1)[1]
        tg_answer_cb(cb_id)
        send_stats(chat_id, slug, msg_id)
        return

    # Project-scoped actions — enforce ownership strictly
    def _extract_slug(val: str) -> str | None:
        if not db_store.can_access_project(chat_id, val):
            _deny_cb(cb_id, "⛔ لا تملك صلاحية الوصول لهذا المشروع")
            return None
        return val

    if data.startswith("open:"):
        slug = _extract_slug(data.split(":", 1)[1])
        if not slug:
            return
        tg_answer_cb(cb_id)
        reset_session(chat_id)
        p = get_project_info(slug)
        tg_edit(chat_id, msg_id, format_project_card(p), project_keyboard(slug))
        return

    if data.startswith("secmenu:"):
        slug = _extract_slug(data.split(":", 1)[1])
        if not slug:
            return
        tg_answer_cb(cb_id)
        tg_edit(
            chat_id,
            msg_id,
            f"🛠 <b>تعديل أقسام <code>{esc(slug)}</code></b>\n\nاختر القسم الذي تريد تعديله فقط دون إعادة بناء بقية الصفحة:",
            section_editor_keyboard(slug),
        )
        return

    if data.startswith("secedit:"):
        _, sec, slug = data.split(":", 2)
        if not _extract_slug(slug):
            return
        tg_answer_cb(cb_id)
        reset_session(chat_id)
        sess = get_session(chat_id)
        sess["active_slug"] = slug
        if sec == "wa":
            sess["mode"] = "edit_wa"
            tg_edit(chat_id, msg_id, f"📲 أرسل رقم واتساب الجديد لمشروع <code>{esc(slug)}</code> (مع رمز الدولة):", cancel_keyboard(f"open:{slug}"))
            return
        if sec == "logo":
            sess["mode"] = "edit_logo"
            tg_edit(chat_id, msg_id, f"🏷 <b>رفع شعار (Logo) لمشروع <code>{esc(slug)}</code></b>\n\nأرسل الآن صورة الشعار (يُفضّل مربعة)، أو أرسل <code>حذف</code> لإزالة الشعار الحالي:", cancel_keyboard(f"secmenu:{slug}"))
            return
        if sec == "hero_img":
            sess["mode"] = "edit_hero_img"
            tg_edit(chat_id, msg_id, f"📸 <b>رفع صورة المنتج / الهيرو لمشروع <code>{esc(slug)}</code></b>\n\nأرسل الآن الصورة، أو أرسل <code>حذف</code> لإزالة الصورة الحالية:", cancel_keyboard(f"secmenu:{slug}"))
            return
        if sec == "pixel":
            sess["mode"] = "edit_pixel"
            tg_edit(chat_id, msg_id, f"📡 <b>ربط Meta Pixel لمشروع <code>{esc(slug)}</code></b>\n\nأرسل معرّف البيكسل (أرقام فقط مثل <code>123456789012345</code>)، أو أرسل <code>حذف</code> لإزالته.\n\nسيتم تلقائياً تتبع: <b>PageView</b>، <b>Lead</b> (عند إرسال النموذج)، و<b>Contact</b> (عند الضغط على واتساب).", cancel_keyboard(f"secmenu:{slug}"))
            return
        if sec == "tiktok":
            sess["mode"] = "edit_tiktok"
            tg_edit(chat_id, msg_id, f"🎵 <b>ربط TikTok Pixel لمشروع <code>{esc(slug)}</code></b>\n\nأرسل معرّف البيكسل أو <code>حذف</code> لإزالته:", cancel_keyboard(f"secmenu:{slug}"))
            return
        if sec == "ga4":
            sess["mode"] = "edit_ga4"
            tg_edit(chat_id, msg_id, f"📈 <b>ربط Google Analytics 4 لمشروع <code>{esc(slug)}</code></b>\n\nأرسل المعرّف (مثل <code>G-XXXXXXXXXX</code>) أو <code>حذف</code> لإزالته:", cancel_keyboard(f"secmenu:{slug}"))
            return
        sess["mode"] = "edit_ai"
        sess["section_hint"] = sec
        tg_edit(
            chat_id,
            msg_id,
            f"✏️ <b>تعديل قسم: {esc(SECTION_LABELS.get(sec, sec))}</b>\n\nاكتب التعديل المطلوب لمشروع <code>{esc(slug)}</code>:",
            cancel_keyboard(f"secmenu:{slug}"),
        )
        return

    if data.startswith("aiedit:"):
        slug = _extract_slug(data.split(":", 1)[1])
        if not slug:
            return
        tg_answer_cb(cb_id)
        reset_session(chat_id)
        sess = get_session(chat_id)
        sess["mode"] = "edit_ai"
        sess["active_slug"] = slug
        tg_edit(
            chat_id,
            msg_id,
            f"🤖 <b>تعديل حر بالذكاء لمشروع <code>{esc(slug)}</code></b>\n\nاكتب أي تعديل تريده:",
            cancel_keyboard(f"open:{slug}"),
        )
        return

    if data.startswith("thememenu:"):
        slug = _extract_slug(data.split(":", 1)[1])
        if not slug:
            return
        tg_answer_cb(cb_id)
        tg_edit(
            chat_id,
            msg_id,
            f"🎨 <b>اختر لوحة ألوان جديدة لمشروع <code>{esc(slug)}</code></b>\nسيُحفظ نسخة تراجع (Undo) تلقائياً:",
            theme_picker_keyboard(f"settheme:{slug}", f"open:{slug}"),
        )
        return

    if data.startswith("settheme:"):
        _, slug, theme_key = data.split(":", 2)
        if not _extract_slug(slug):
            return
        tg_answer_cb(cb_id, "تم تغيير الألوان")
        try:
            templates_lib.apply_theme_to_project(slug, theme_key)
            p = get_project_info(slug)
            lbl = templates_lib.THEME_PRESETS.get(theme_key, {}).get("label", theme_key)
            tg_edit(chat_id, msg_id, format_project_card(p, notice=f"🎨✅ <b>تم تطبيق ألوان {esc(lbl)}</b>"), project_keyboard(slug))
        except Exception as exc:
            tg_edit(chat_id, msg_id, f"❌ خطأ: <code>{esc(exc)}</code>", project_keyboard(slug))
        return

    if data.startswith("savetpl:"):
        slug = _extract_slug(data.split(":", 1)[1])
        if not slug:
            return
        try:
            meta = templates_lib.save_project_as_template(slug, owner_chat_id=chat_id)
            tg_answer_cb(cb_id, f"تم الحفظ كقالب خاص: {meta['name']}", show_alert=True)
            p = get_project_info(slug)
            tg_edit(
                chat_id,
                msg_id,
                format_project_card(p, notice=f"💾✅ <b>تم حفظ المشروع كقالب خاص بك باسم «{esc(meta['name'])}»</b>"),
                project_keyboard(slug),
            )
        except Exception as exc:
            tg_answer_cb(cb_id, f"خطأ: {exc}", show_alert=True)
        return

    if data.startswith("polish:"):
        slug = _extract_slug(data.split(":", 1)[1])
        if not slug:
            return
        tg_answer_cb(cb_id, "جارٍ التحسين...")
        run_ai_edit(
            slug,
            "حسّن صياغة العنوان الرئيسي والوصف الفرعي والمزايا لتكون أقوى تسويقياً وأكثر إقناعاً مع الحفاظ على نفس النشاط والألوان.",
            chat_id,
            msg_id,
            notice="✨✅ <b>تم تحسين التسويق وحفظ نسخة Undo</b>",
        )
        return

    if data.startswith("enrich:"):
        slug = _extract_slug(data.split(":", 1)[1])
        if not slug:
            return
        tg_answer_cb(cb_id, "جارٍ الإضافة...")
        run_ai_edit(
            slug,
            "أضف 3 باقات أسعار احترافية (واحدة منها مميزة كالأكثر طلباً) وقسم آراء عملاء واقعي من تقييمين أو ثلاثة وشريط أرقام ثقة مختصر يناسب نشاط الصفحة.",
            chat_id,
            msg_id,
            notice="💎✅ <b>تمت إضافة الباقات وآراء العملاء وحفظ نسخة Undo</b>",
        )
        return

    if data.startswith("undo:"):
        slug = _extract_slug(data.split(":", 1)[1])
        if not slug:
            return
        try:
            engine.rollback_project(slug)
            tg_answer_cb(cb_id, "تم التراجع")
            p = get_project_info(slug)
            tg_edit(chat_id, msg_id, format_project_card(p, notice="↩️✅ <b>تم استرجاع النسخة السابقة</b>"), project_keyboard(slug))
        except Exception as exc:
            tg_answer_cb(cb_id, str(exc)[:100], show_alert=True)
        return

    if data.startswith("zip:"):
        slug = _extract_slug(data.split(":", 1)[1])
        if not slug:
            return
        tg_answer_cb(cb_id, "جارٍ تجهيز الملف...")
        try:
            zpath = engine.export_zip(slug)
            tg_send_doc(chat_id, zpath, zpath.name, f"📦 حزمة مشروع <code>{esc(slug)}</code>")
        except Exception as exc:
            tg_send(chat_id, f"❌ خطأ التصدير: <code>{esc(exc)}</code>")
        return

    if data.startswith("dup:"):
        import copy as _copy, json as _json
        slug = _extract_slug(data.split(":", 1)[1])
        if not slug:
            return
        tg_answer_cb(cb_id, "جارٍ نسخ المشروع...")
        try:
            cfg = _copy.deepcopy(engine._load_cfg(slug))
            i = 2
            new_slug = f"{slug}-v{i}"
            while engine._cfg_path(new_slug).exists():
                i += 1
                new_slug = f"{slug}-v{i}"
            cfg["slug"] = new_slug
            cfg["brand"] = f"{cfg.get('brand', slug)} (نسخة {i})"
            engine._cfg_path(new_slug).write_text(_json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
            engine.build_and_verify(new_slug)
            db_store.register_project(new_slug, chat_id)
            p = get_project_info(new_slug)
            tg_edit(chat_id, msg_id, format_project_card(p, notice=f"🔁✅ <b>تم إنشاء نسخة مستقلة من <code>{esc(slug)}</code>!</b>"), project_keyboard(new_slug))
        except Exception as exc:
            tg_edit(chat_id, msg_id, f"❌ تعذّر النسخ: <code>{esc(exc)}</code>", project_keyboard(slug))
        return

    if data.startswith("delask:"):
        slug = _extract_slug(data.split(":", 1)[1])
        if not slug:
            return
        tg_answer_cb(cb_id)
        tg_edit(chat_id, msg_id, f"⚠️ هل أنت متأكد من حذف مشروع <code>{esc(slug)}</code> نهائياً؟", delete_confirm_keyboard(slug))
        return

    if data.startswith("delyes:"):
        slug = _extract_slug(data.split(":", 1)[1])
        if not slug:
            return
        ok = engine.delete_project(slug)
        if ok:
            db_store.unregister_project(slug)
        tg_answer_cb(cb_id, "تم الحذف" if ok else "غير موجود")
        send_projects_list(chat_id, msg_id)
        return


def main() -> None:
    if not TOKEN:
        log("ERROR: TELEGRAM_BOT_TOKEN missing")
        sys.exit(1)
    db_store.init_multiuser_db()
    templates_lib.ensure_default_templates()
    register_commands()
    log("Smart Telegram Control Plane V6 (Multi-User Isolated) started...")
    offset = 0
    backoff = 2
    while True:
        try:
            r = httpx.get(
                f"{API_BASE}/getUpdates",
                params={"timeout": 25, "offset": offset, "allowed_updates": '["message","callback_query"]'},
                timeout=35.0,
            )
            data = r.json()
            if not data.get("ok"):
                time.sleep(backoff)
                backoff = min(backoff * 2, 30)
                continue
            backoff = 2
            for upd in data.get("result", []):
                offset = upd["update_id"] + 1
                try:
                    if "message" in upd:
                        handle_message(upd["message"])
                    elif "callback_query" in upd:
                        handle_callback(upd["callback_query"])
                except Exception as inner_exc:
                    log(f"Update handler error: {inner_exc}")
        except Exception as exc:
            log(f"Polling exception: {exc}")
            time.sleep(backoff)
            backoff = min(backoff * 2, 30)


if __name__ == "__main__":
    main()

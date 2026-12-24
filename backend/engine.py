#!/usr/bin/env python3
"""Part 1 — Landing Factory V2 Project Engine: snapshots, atomic edits, verify, rollback, ZIP export."""
import json
import os
import re
import shutil
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
FACTORY_DIR = BASE_DIR.parent
CONFIGS_DIR = FACTORY_DIR / "configs"
DIST_DIR = FACTORY_DIR / "dist"
SNAPSHOTS_DIR = FACTORY_DIR / "snapshots"
EXPORTS_DIR = FACTORY_DIR / "exports"

PREVIEW_BASE_URL = os.getenv(
    "PREVIEW_BASE_URL", "https://codespaces-bca150.tailcaf9d8.ts.net:8443"
).rstrip("/")

sys.path.insert(0, str(FACTORY_DIR))
import factory  # noqa: E402

THEME_PRESETS = {
    "dark": {
        "mode": "dark",
        "primary": "#2563eb",
        "accent": "#10b981",
        "bg": "#0b1120",
        "surface": "#111827",
        "text": "#f8fafc",
        "muted": "#94a3b8",
        "border": "#1e293b",
    },
    "light": {
        "mode": "light",
        "primary": "#0f172a",
        "accent": "#059669",
        "bg": "#f8fafc",
        "surface": "#ffffff",
        "text": "#0f172a",
        "muted": "#475569",
        "border": "#e2e8f0",
    },
}

BLUEPRINTS = {
    "product": {"badge": "عرض خاص لفترة محدودة", "cta_label": "اطلب الآن", "theme_mode": "dark", "primary": "#2563eb", "accent": "#10b981"},
    "saas": {"badge": "جرّبه الآن مجاناً", "cta_label": "ابدأ التجربة", "theme_mode": "dark", "primary": "#7c3aed", "accent": "#06b6d4"},
    "service": {"badge": "احجز استشارتك الآن", "cta_label": "احجز موعداً", "theme_mode": "light", "primary": "#0f172a", "accent": "#059669"},
    "compare": {"badge": "محدّث لعام 2026", "cta_label": "شاهد المقارنة", "theme_mode": "light", "primary": "#0f172a", "accent": "#059669"},
}

EDITABLE_FIELDS = {
    "brand",
    "title",
    "badge",
    "hero_title",
    "hero_subtitle",
    "meta_description",
    "whatsapp",
    "footer",
    "features_title",
    "steps_title",
    "faq_title",
    "cta_label",
    "primary",
    "accent",
    "mode",
}


def sanitize_slug(raw: str) -> str:
    s = (raw or "").strip().lower()
    s = re.sub(r"[^a-z0-9-]+", "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    return s[:48] or f"page-{int(time.time())}"


def _cfg_path(slug: str) -> Path:
    return CONFIGS_DIR / f"{slug}.json"


def _snap_dir(slug: str) -> Path:
    return SNAPSHOTS_DIR / slug


def preview_url(slug: str) -> str:
    return f"{PREVIEW_BASE_URL}/{slug}/"


def _load_cfg(slug: str) -> dict:
    p = _cfg_path(slug)
    if not p.exists():
        raise FileNotFoundError(f"Project '{slug}' not found.")
    return json.loads(p.read_text(encoding="utf-8"))


def save_snapshot(slug: str, reason: str = "edit") -> Path | None:
    src = _cfg_path(slug)
    if not src.exists():
        return None
    sdir = _snap_dir(slug)
    sdir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    safe_reason = re.sub(r"[^a-z0-9_-]+", "", reason.lower()) or "edit"
    dst = sdir / f"{ts}_{safe_reason}.json"
    shutil.copy2(src, dst)
    # Keep last 20 snapshots per project
    snaps = sorted(sdir.glob("*.json"))
    for old in snaps[:-20]:
        old.unlink(missing_ok=True)
    return dst


def count_snapshots(slug: str) -> int:
    sdir = _snap_dir(slug)
    return len(list(sdir.glob("*.json"))) if sdir.exists() else 0


def verify_build(out_file: Path) -> dict:
    if not out_file.exists():
        raise RuntimeError(f"Build output missing: {out_file}")
    content = out_file.read_text(encoding="utf-8")
    size_bytes = out_file.stat().st_size
    if "<!DOCTYPE html>" not in content or "</html>" not in content:
        raise RuntimeError("Generated HTML is incomplete or malformed.")
    if size_bytes < 1000:
        raise RuntimeError(f"Generated HTML unexpectedly small ({size_bytes} bytes).")
    return {
        "ok": True,
        "path": str(out_file),
        "size_kb": round(size_bytes / 1024, 1),
    }


def build_and_verify(slug: str) -> dict:
    built = factory.build_all(f"{slug}.json")
    return verify_build(built[0])


def create_project(
    raw_slug: str,
    brand: str,
    hero_title: str,
    hero_subtitle: str,
    whatsapp: str = "",
    theme_mode: str = "dark",
    template: str = "product",
) -> dict:
    CONFIGS_DIR.mkdir(parents=True, exist_ok=True)
    slug = sanitize_slug(raw_slug)
    _bp = BLUEPRINTS.get(str(template).lower(), BLUEPRINTS["product"])
    mode = "light" if str(theme_mode or _bp["theme_mode"]).lower() == "light" else "dark"
    _tcfg = dict(THEME_PRESETS[mode])
    if mode == _bp["theme_mode"]:
        _tcfg["primary"] = _bp["primary"]
        _tcfg["accent"] = _bp["accent"]
    clean_wa = re.sub(r"\D+", "", whatsapp or "")

    if _cfg_path(slug).exists():
        save_snapshot(slug, "overwrite")

    cfg = {
        "slug": slug,
        "lang": "ar",
        "dir": "rtl",
        "brand": brand,
        "title": f"{brand} — {hero_title[:55]}",
        "meta_description": hero_subtitle[:150],
        "badge": _bp["badge"],
        "hero_title": hero_title,
        "hero_subtitle": hero_subtitle,
        "theme": _tcfg,
        "cta": {"label": _bp["cta_label"], "url": "#lead-form"},
        "whatsapp": clean_wa,
        "whatsapp_text": f"مرحباً، أود الاستفسار عن {brand}",
        "features_title": f"لماذا {brand}؟",
        "features": [
            {"icon": "⚡", "title": "سرعة في التنفيذ", "desc": "استجابة سريعة وتجربة مريحة من الهاتف."},
            {"icon": "🛡️", "title": "جودة وموثوقية", "desc": "اهتمام بالتفاصيل ووضوح كامل في العرض."},
            {"icon": "📱", "title": "تواصل مباشر", "desc": "اطلب عبر النموذج أو واتساب خلال ثوانٍ."},
        ],
        "steps_title": "كيف تطلب في 3 خطوات",
        "steps": [
            {"title": "أرسل طلبك", "desc": "املأ النموذج بالأسفل أو اضغط زر واتساب."},
            {"title": "تأكيد التفاصيل", "desc": "نتواصل معك فوراً لتأكيد طلبك."},
            {"title": "الاستلام", "desc": "يتم التسليم بسرعة وسهولة."},
        ],
        "form": {
            "enabled": True,
            "action": "/api/leads",
            "title": "أكمل طلبك الآن",
            "subtitle": "اترك اسمك ورقمك وسيصلك رد سريع.",
            "submit_label": "تأكيد الطلب",
        },
        "faq": [
            {"q": "كيف يتم التواصل بعد إرسال الطلب؟", "a": "يصل طلبك فوراً لفريقنا ونتواصل معك عبر الهاتف أو واتساب."}
        ],
        "footer": f"© 2026 {brand}",
    }

    _cfg_path(slug).write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    ver = build_and_verify(slug)
    return {
        "slug": slug,
        "brand": brand,
        "mode": mode,
        "size_kb": ver["size_kb"],
        "path": ver["path"],
        "url": preview_url(slug),
        "snapshots": count_snapshots(slug),
    }


def toggle_theme(slug: str) -> dict:
    slug = sanitize_slug(slug)
    cfg = _load_cfg(slug)
    save_snapshot(slug, "theme")
    cur_mode = cfg.get("theme", {}).get("mode", "dark")
    new_mode = "light" if cur_mode == "dark" else "dark"
    cfg["theme"] = dict(THEME_PRESETS[new_mode])
    _cfg_path(slug).write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    ver = build_and_verify(slug)
    return {
        "slug": slug,
        "brand": cfg.get("brand", slug),
        "mode": new_mode,
        "size_kb": ver["size_kb"],
        "url": preview_url(slug),
        "snapshots": count_snapshots(slug),
    }


def update_field(slug: str, field: str, value: str) -> dict:
    slug = sanitize_slug(slug)
    field = field.strip().lower()
    if field not in EDITABLE_FIELDS:
        raise ValueError(f"Unsupported field '{field}'. Allowed: {', '.join(sorted(EDITABLE_FIELDS))}")
    cfg = _load_cfg(slug)
    save_snapshot(slug, f"edit_{field}")

    if field == "cta_label":
        cfg.setdefault("cta", {})["label"] = value.strip()
    elif field in ("primary", "accent"):
        if not re.match(r"^#[0-9a-fA-F]{3,8}$", value.strip()):
            raise ValueError("Color must be a valid hex code like #10b981")
        cfg.setdefault("theme", {})[field] = value.strip()
    elif field == "mode":
        new_mode = "light" if value.strip().lower() == "light" else "dark"
        cfg["theme"] = dict(THEME_PRESETS[new_mode])
    elif field == "whatsapp":
        cfg["whatsapp"] = re.sub(r"\D+", "", value)
    else:
        cfg[field] = value.strip()

    _cfg_path(slug).write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    ver = build_and_verify(slug)
    return {
        "slug": slug,
        "brand": cfg.get("brand", slug),
        "field": field,
        "value": value.strip(),
        "mode": cfg.get("theme", {}).get("mode", "dark"),
        "size_kb": ver["size_kb"],
        "url": preview_url(slug),
        "snapshots": count_snapshots(slug),
    }


def rollback_project(slug: str) -> dict:
    slug = sanitize_slug(slug)
    sdir = _snap_dir(slug)
    snaps = sorted(sdir.glob("*.json")) if sdir.exists() else []
    if not snaps:
        raise FileNotFoundError(f"No snapshots available for '{slug}'.")
    latest = snaps[-1]
    shutil.copy2(latest, _cfg_path(slug))
    latest.unlink(missing_ok=True)
    cfg = _load_cfg(slug)
    ver = build_and_verify(slug)
    return {
        "slug": slug,
        "brand": cfg.get("brand", slug),
        "mode": cfg.get("theme", {}).get("mode", "dark"),
        "restored_from": latest.name,
        "size_kb": ver["size_kb"],
        "url": preview_url(slug),
        "snapshots_left": count_snapshots(slug),
    }


def export_zip(slug: str) -> Path:
    slug = sanitize_slug(slug)
    out_file = DIST_DIR / slug / "index.html"
    cfg_file = _cfg_path(slug)
    if not out_file.exists():
        build_and_verify(slug)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = EXPORTS_DIR / f"{slug}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(out_file, arcname=f"{slug}/index.html")
        if cfg_file.exists():
            zf.write(cfg_file, arcname=f"{slug}/config.json")
    return zip_path


def list_projects() -> list[dict]:
    items = []
    for cfg_path in sorted(CONFIGS_DIR.glob("*.json")):
        slug = cfg_path.stem
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        out_file = DIST_DIR / slug / "index.html"
        size_kb = round(out_file.stat().st_size / 1024, 1) if out_file.exists() else 0.0
        items.append({
            "slug": slug,
            "brand": cfg.get("brand", slug),
            "mode": cfg.get("theme", {}).get("mode", "dark"),
            "size_kb": size_kb,
            "snapshots": count_snapshots(slug),
            "url": preview_url(slug),
        })
    return items


def delete_project(slug: str) -> bool:
    slug = sanitize_slug(slug)
    removed = False
    for p in (_cfg_path(slug), EXPORTS_DIR / f"{slug}.zip"):
        if p.exists():
            p.unlink()
            removed = True
    d = DIST_DIR / slug
    if d.exists():
        shutil.rmtree(d)
        removed = True
    sd = _snap_dir(slug)
    if sd.exists():
        shutil.rmtree(sd)
    return removed


if __name__ == "__main__":
    print(json.dumps(list_projects(), ensure_ascii=False, indent=2))

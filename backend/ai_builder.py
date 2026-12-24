#!/usr/bin/env python3
"""V3 Part 1 — AI Landing Page Builder using Gemini API (free-text prompt -> verified live landing page)."""
import json
import os
import re
import sys
from pathlib import Path

import httpx

BASE_DIR = Path(__file__).resolve().parent
FACTORY_DIR = BASE_DIR.parent
CONFIGS_DIR = FACTORY_DIR / "configs"
ENV_PATH = BASE_DIR / ".env"

if ENV_PATH.exists():
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

sys.path.insert(0, str(BASE_DIR))
import engine  # noqa: E402

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
MODELS = ("gemini-3.1-flash-lite-preview", "gemini-3-flash-preview", "gemini-flash-latest")

SYSTEM_PROMPT = """You are an expert conversion-rate copywriter and landing page architect.
Convert the user's description into ONE complete JSON object matching this exact schema (no markdown fences, no extra prose):
{
  "slug": "short-lowercase-english-slug",
  "lang": "ar",
  "dir": "rtl",
  "brand": "Brand name",
  "title": "SEO page title",
  "meta_description": "Concise meta description <= 150 chars",
  "badge": "Short eye-catching badge",
  "hero_title": "Compelling headline",
  "hero_subtitle": "Clear value proposition sentence",
  "theme": {
    "mode": "dark or light",
    "primary": "#hexcolor",
    "accent": "#hexcolor"
  },
  "cta": { "label": "Primary action text", "url": "#lead-form" },
  "whatsapp": "digits only if mentioned, else empty string",
  "whatsapp_text": "Pre-filled greeting message",
  "features_title": "Section title",
  "features": [
    { "icon": "emoji", "title": "Feature 1", "desc": "Benefit" },
    { "icon": "emoji", "title": "Feature 2", "desc": "Benefit" },
    { "icon": "emoji", "title": "Feature 3", "desc": "Benefit" }
  ],
  "steps_title": "How it works title",
  "steps": [
    { "title": "Step 1", "desc": "Short detail" },
    { "title": "Step 2", "desc": "Short detail" },
    { "title": "Step 3", "desc": "Short detail" }
  ],
  "comparison_title": "Optional comparison title if requested",
  "comparison": [],
  "form": {
    "enabled": true,
    "action": "/api/leads",
    "title": "Form title",
    "subtitle": "Form subtitle",
    "submit_label": "Submit button text"
  },
  "faq_title": "FAQ section title",
  "faq": [
    { "q": "Question 1", "a": "Clear answer" },
    { "q": "Question 2", "a": "Clear answer" },
    { "q": "Question 3", "a": "Clear answer" }
  ],
  "footer": "© 2026 Brand"
}
Rules:
- Match the language of the user's request (Arabic -> lang="ar", dir="rtl"; English -> lang="en", dir="ltr").
- Pick cohesive, high-contrast colors that fit the industry and requested vibe.
- slug must be ASCII lowercase letters, digits, and hyphens only.
- Return valid JSON only.
"""


def _strip_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    return t.strip()


def _call_gemini(prompt: str) -> dict:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not configured in backend/.env")
    last_err = ""
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.7,
            "responseMimeType": "application/json",
        },
    }
    for model in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
        try:
            r = httpx.post(url, json=payload, timeout=20.0)
            if r.status_code != 200:
                print(f"[AI] {model} failed: {r.status_code} {r.text[:160]}", flush=True)
                last_err = f"{model}: HTTP {r.status_code} {r.text[:220]}"
                continue
            data = r.json()
            raw = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(_strip_fences(raw))
        except Exception as exc:
            last_err = f"{model}: {exc}"
    raise RuntimeError(f"Gemini generation failed: {last_err}")


def generate_page(prompt: str, custom_slug: str = "") -> dict:
    cfg = _call_gemini(prompt)
    slug = engine.sanitize_slug(custom_slug or cfg.get("slug", "ai-page"))
    cfg["slug"] = slug

    # Enforce safe theme defaults
    mode = "light" if str(cfg.get("theme", {}).get("mode", "dark")).lower() == "light" else "dark"
    theme = dict(engine.THEME_PRESETS[mode])
    for ck in ("primary", "accent"):
        val = str(cfg.get("theme", {}).get(ck, "")).strip()
        if re.match(r"^#[0-9a-fA-F]{3,8}$", val):
            theme[ck] = val
    cfg["theme"] = theme

    # Ensure form points to live backend
    form = cfg.get("form") if isinstance(cfg.get("form"), dict) else {}
    form["enabled"] = True
    form["action"] = "/api/leads"
    cfg["form"] = form

    # Clean whatsapp digits
    cfg["whatsapp"] = re.sub(r"\D+", "", str(cfg.get("whatsapp", "")))

    CONFIGS_DIR.mkdir(parents=True, exist_ok=True)
    if (CONFIGS_DIR / f"{slug}.json").exists():
        engine.save_snapshot(slug, "ai_overwrite")
    (CONFIGS_DIR / f"{slug}.json").write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    ver = engine.build_and_verify(slug)
    return {
        "slug": slug,
        "brand": cfg.get("brand", slug),
        "mode": mode,
        "size_kb": ver["size_kb"],
        "path": ver["path"],
        "url": engine.preview_url(slug),
        "snapshots": engine.count_snapshots(slug),
    }




EDIT_SYSTEM_PROMPT = """You are an expert conversion-rate copywriter and landing page architect.
You will receive an existing landing page JSON config and a user instruction to modify it.
Return the FULL updated JSON object (no markdown fences, no extra prose).
Rules:
- Apply ONLY the requested changes accurately; keep everything else intact unless improvement is requested.
- Keep "slug" unchanged.
- Keep "form.action" as "/api/leads" and "form.enabled" as true.
- Keep valid hex colors (#RRGGBB) in theme.primary and theme.accent.
- Return valid JSON only.
"""


def _call_gemini_with_system(system_text: str, user_text: str) -> dict:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not configured in backend/.env")
    last_err = ""
    payload = {
        "systemInstruction": {"parts": [{"text": system_text}]},
        "contents": [{"parts": [{"text": user_text}]}],
        "generationConfig": {
            "temperature": 0.65,
            "responseMimeType": "application/json",
        },
    }
    for model in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
        try:
            r = httpx.post(url, json=payload, timeout=25.0)
            if r.status_code != 200:
                last_err = f"{model}: HTTP {r.status_code} {r.text[:160]}"
                continue
            data = r.json()
            raw = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(_strip_fences(raw))
        except Exception as exc:
            last_err = f"{model}: {exc}"
    raise RuntimeError(f"Gemini edit failed: {last_err}")


def edit_page(raw_slug: str, instruction: str) -> dict:
    slug = engine.sanitize_slug(raw_slug)
    cfg_path = CONFIGS_DIR / f"{slug}.json"
    if not cfg_path.exists():
        raise FileNotFoundError(f"Project '{slug}' not found.")
    current_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    prompt = (
        f"Current JSON config:\n{json.dumps(current_cfg, ensure_ascii=False)}\n\n"
        f"User instruction:\n{instruction}"
    )
    updated = _call_gemini_with_system(EDIT_SYSTEM_PROMPT, prompt)
    updated["slug"] = slug

    mode = "light" if str(updated.get("theme", {}).get("mode", current_cfg.get("theme", {}).get("mode", "dark"))).lower() == "light" else "dark"
    theme = dict(engine.THEME_PRESETS[mode])
    for ck in ("primary", "accent"):
        val = str(updated.get("theme", {}).get(ck, current_cfg.get("theme", {}).get(ck, ""))).strip()
        if re.match(r"^#[0-9a-fA-F]{3,8}$", val):
            theme[ck] = val
    updated["theme"] = theme

    form = updated.get("form") if isinstance(updated.get("form"), dict) else {}
    form["enabled"] = True
    form["action"] = "/api/leads"
    updated["form"] = form
    updated["whatsapp"] = re.sub(r"\D+", "", str(updated.get("whatsapp", current_cfg.get("whatsapp", ""))))

    engine.save_snapshot(slug, "ai_edit")
    cfg_path.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
    ver = engine.build_and_verify(slug)
    return {
        "slug": slug,
        "brand": updated.get("brand", slug),
        "mode": mode,
        "size_kb": ver["size_kb"],
        "path": ver["path"],
        "url": engine.preview_url(slug),
        "snapshots": engine.count_snapshots(slug),
    }


if __name__ == "__main__":
    p = " ".join(sys.argv[1:]) or "صفحة لعيادة أسنان حديثة في أم درمان بألوان سماوي وأبيض"
    print(json.dumps(generate_page(p), ensure_ascii=False, indent=2))

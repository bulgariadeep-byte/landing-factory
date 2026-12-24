#!/usr/bin/env python3
"""Landing Page Factory V3: Agency-grade RTL/LTR HTML5 generator with floating WA, trust bar, pricing, testimonials & analytics."""
import html
import json
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIGS_DIR = BASE_DIR / "configs"
DIST_DIR = BASE_DIR / "dist"


def esc(val: object) -> str:
    return html.escape(str(val or ""), quote=True)


def render_page(cfg: dict) -> str:
    lang = cfg.get("lang", "ar")
    direction = cfg.get("dir", "rtl" if lang == "ar" else "ltr")
    is_ar = lang == "ar"
    theme = cfg.get("theme", {})
    mode = theme.get("mode", "dark")
    primary = theme.get("primary", "#2563eb")
    accent = theme.get("accent", "#10b981")
    bg = theme.get("bg", "#060b16" if mode == "dark" else "#f8fafc")
    surface = theme.get("surface", "#0f172a" if mode == "dark" else "#ffffff")
    text = theme.get("text", "#f8fafc" if mode == "dark" else "#0f172a")
    muted = theme.get("muted", "#94a3b8" if mode == "dark" else "#475569")
    border = theme.get("border", "rgba(148,163,184,.18)" if mode == "dark" else "rgba(15,23,42,.10)")

    slug_val = esc(cfg.get("slug", "default"))
    brand = esc(cfg.get("brand", "Landing Factory"))
    logo_url = str(cfg.get("logo_url", "") or "").strip()
    brand_mark = (
        f'<img class="brand-logo" src="{esc(logo_url)}" alt="{brand}" />'
        if logo_url else '<span class="brand-dot"></span>'
    )
    hero_image_url = str(cfg.get("hero_image_url", "") or "").strip()
    hero_media_html = (
        f'<div class="hero-media"><img src="{esc(hero_image_url)}" alt="{brand}" loading="eager" /></div>'
        if hero_image_url else ""
    )
    og_title = esc(cfg.get("title") or cfg.get("hero_title") or brand)
    og_desc = esc(cfg.get("meta_description") or cfg.get("hero_subtitle") or "")
    og_img = esc(hero_image_url or logo_url)
    og_html = (
        f'<meta property="og:type" content="website" />\n'
        f'  <meta property="og:title" content="{og_title}" />\n'
        f'  <meta property="og:description" content="{og_desc}" />\n'
        + (f'  <meta property="og:image" content="{og_img}" />\n' if og_img else '')
        + f'  <meta name="twitter:card" content="{"summary_large_image" if hero_image_url else "summary"}" />\n'
        f'  <meta name="twitter:title" content="{og_title}" />\n'
        f'  <meta name="twitter:description" content="{og_desc}" />'
    )
    raw_tiktok = re.sub(r"[^A-Za-z0-9]", "", str(cfg.get("tiktok_pixel_id", "") or ""))
    tiktok_html = (
        f"""<script>!function(w,d,t){{w.TiktokAnalyticsObject=t;var ttq=w[t]=w[t]||[];ttq.methods=["page","track","identify","instances","debug","on","off","once","ready","alias","group","enableCookie","disableCookie"];ttq.setAndDefer=function(t,e){{t[e]=function(){{t.push([e].concat(Array.prototype.slice.call(arguments,0)))}}}};for(var i=0;i<ttq.methods.length;i++)ttq.setAndDefer(ttq,ttq.methods[i]);ttq.load=function(e,n){{var i="https://analytics.tiktok.com/i18n/pixel/events.js";ttq._i=ttq._i||{{}};ttq._i[e]=[];ttq._i[e]._u=i;ttq._t=ttq._t||{{}};ttq._t[e]=+new Date;ttq._o=ttq._o||{{}};ttq._o[e]=n||{{}};var o=document.createElement("script");o.type="text/javascript";o.async=!0;o.src=i+"?sdkid="+e+"&lib="+t;var a=document.getElementsByTagName("script")[0];a.parentNode.insertBefore(o,a)}};ttq.load('{raw_tiktok}');ttq.page()}}(window,document,'ttq');</script>"""
        if len(raw_tiktok) >= 6 else ""
    )
    raw_ga4 = re.sub(r"[^A-Za-z0-9-]", "", str(cfg.get("ga4_id", "") or "")).upper()
    ga4_html = (
        f"""<script async src="https://www.googletagmanager.com/gtag/js?id={raw_ga4}"></script><script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','{raw_ga4}');</script>"""
        if raw_ga4.startswith("G-") and len(raw_ga4) >= 6 else ""
    )
    raw_pixel = re.sub(r"\D+", "", str(cfg.get("meta_pixel_id", "") or ""))
    meta_pixel_html = (
        f"""<script>
!function(f,b,e,v,n,t,s){{if(f.fbq)return;n=f.fbq=function(){{n.callMethod?
n.callMethod.apply(n,arguments):n.queue.push(arguments)}};if(!f._fbq)f._fbq=n;
n.push=n;n.loaded=!0;n.version='2.0';n.queue=[];t=b.createElement(e);t.async=!0;
t.src=v;s=b.getElementsByTagName(e)[0];s.parentNode.insertBefore(t,s)}}(window,
document,'script','https://connect.facebook.net/en_US/fbevents.js');
fbq('init', '{raw_pixel}');
fbq('track', 'PageView');
</script>
<noscript><img height="1" width="1" style="display:none" src="https://www.facebook.com/tr?id={raw_pixel}&ev=PageView&noscript=1"/></noscript>"""
        if raw_pixel else ""
    )
    cta = cfg.get("cta", {})
    cta_label = esc(cta.get("label", "ابدأ الآن" if is_ar else "Get Started"))
    cta_url = esc(cta.get("url", "#lead-form"))

    wa_num = str(cfg.get("whatsapp", "") or "").strip()
    wa_text = esc(cfg.get("whatsapp_text", "مرحباً، أود الاستفسار" if is_ar else "Hi, I'd like to learn more"))
    wa_href = f"https://wa.me/{esc(wa_num)}?text={wa_text}" if wa_num else ""
    wa_btn = (
        f'<a class="btn-secondary" href="{wa_href}" target="_blank" rel="noopener">💬 {"تواصل عبر واتساب" if is_ar else "Chat on WhatsApp"}</a>'
        if wa_href else ""
    )
    wa_fab = (
        f'<a class="wa-fab" href="{wa_href}" target="_blank" rel="noopener" aria-label="WhatsApp">💬</a>'
        if wa_href else ""
    )

    stats = cfg.get("stats") or (
        [
            {"value": "⚡ سريع", "label": "استجابة وتوصيل فوري"},
            {"value": "98%", "label": "رضا العملاء"},
            {"value": "24/7", "label": "دعم عبر واتساب"},
        ] if is_ar else [
            {"value": "Fast", "label": "Instant response"},
            {"value": "98%", "label": "Client satisfaction"},
            {"value": "24/7", "label": "Support available"},
        ]
    )
    stats_html = "".join(
        f'<div class="stat"><div class="stat-val">{esc(s.get("value",""))}</div><div class="stat-lbl">{esc(s.get("label",""))}</div></div>'
        for s in stats
    )

    features_html = "".join(
        f"""
        <article class="card">
          <div class="icon-box">{esc(item.get("icon", "✦"))}</div>
          <h3>{esc(item.get("title", ""))}</h3>
          <p>{esc(item.get("desc", ""))}</p>
        </article>"""
        for item in cfg.get("features", [])
    )

    steps_html = "".join(
        f"""
        <div class="step">
          <span class="step-num">{idx}</span>
          <div>
            <h3>{esc(step.get("title", ""))}</h3>
            <p>{esc(step.get("desc", ""))}</p>
          </div>
        </div>"""
        for idx, step in enumerate(cfg.get("steps", []), start=1)
    )

    pricing = cfg.get("pricing") or []
    pricing_html = ""
    if pricing:
        pcards = ""
        for p in pricing:
            feat = " featured" if p.get("featured") else ""
            badge = f'<span class="pop-pill">{esc(p.get("badge", "الأكثر طلباً"))}</span>' if p.get("featured") else ""
            bullets = "".join(f"<li>✓ {esc(b)}</li>" for b in p.get("items", []))
            pcards += f"""
            <article class="card price-card{feat}">
              {badge}
              <h3>{esc(p.get("name", ""))}</h3>
              <div class="price-val">{esc(p.get("price", ""))}</div>
              <p class="muted">{esc(p.get("desc", ""))}</p>
              <ul class="price-list">{bullets}</ul>
              <a class="btn-primary full" href="{esc(p.get("url", cta_url))}">{esc(p.get("btn", cta_label))}</a>
            </article>"""
        pricing_html = f'<section id="pricing" class="section"><div class="sec-head"><h2>{esc(cfg.get("pricing_title", "الباقات والأسعار" if is_ar else "Pricing"))}</h2></div><div class="grid">{pcards}</div></section>'

    testimonials = cfg.get("testimonials") or []
    test_html = ""
    if testimonials:
        tcards = "".join(
            f"""
            <article class="card">
              <div class="stars">★★★★★</div>
              <p class="quote">«{esc(t.get("text", ""))}»</p>
              <div class="author">{esc(t.get("name", ""))}</div>
            </article>"""
            for t in testimonials
        )
        test_html = f'<section class="section"><div class="sec-head"><h2>{esc(cfg.get("testimonials_title", "آراء عملائنا" if is_ar else "What Clients Say"))}</h2></div><div class="grid">{tcards}</div></section>'

    compare_html = ""
    rows = cfg.get("comparison", [])
    if rows:
        trs = "".join(
            f"""
            <tr>
              <td><strong>{esc(r.get("name", ""))}</strong></td>
              <td>{esc(r.get("highlight", ""))}</td>
              <td>{esc(r.get("fees", ""))}</td>
              <td>{esc(r.get("best_for", ""))}</td>
              <td><a class="btn-sm" href="{esc(r.get("url", "#"))}" rel="sponsored nofollow noopener" target="_blank">{esc(r.get("btn", "عرض" if is_ar else "View"))}</a></td>
            </tr>"""
            for r in rows
        )
        compare_html = f"""
        <section id="compare" class="section">
          <div class="sec-head"><h2>{esc(cfg.get("comparison_title", "مقارنة سريعة" if is_ar else "Quick Comparison"))}</h2></div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr><th>{"الخيار" if is_ar else "Option"}</th><th>{"أبرز ميزة" if is_ar else "Highlight"}</th><th>{"التكلفة/الرسوم" if is_ar else "Cost"}</th><th>{"الأنسب لـ" if is_ar else "Best For"}</th><th>{"الرابط" if is_ar else "Link"}</th></tr>
              </thead>
              <tbody>{trs}</tbody>
            </table>
          </div>
        </section>"""

    faq_html = "".join(
        f"""
        <details class="faq-item">
          <summary>{esc(f.get("q", ""))}</summary>
          <p>{esc(f.get("a", ""))}</p>
        </details>"""
        for f in cfg.get("faq", [])
    )

    lead_form_html = ""
    form = cfg.get("form")
    if form and form.get("enabled", True):
        action = esc(form.get("action", "/api/leads"))
        lead_form_html = f"""
        <section id="lead-form" class="section">
          <div class="form-card">
            <span class="badge small">{esc(cfg.get("badge", "ابدأ الآن" if is_ar else "Start now"))}</span>
            <h2>{esc(form.get("title", "أكمل طلبك الآن" if is_ar else "Request Now"))}</h2>
            <p class="muted">{esc(form.get("subtitle", "اترك بياناتك وسنتواصل معك خلال وقت قصير." if is_ar else "Leave your details and we'll reply fast."))}</p>
            <form action="{action}" method="POST" onsubmit="return handleLead(event)">
              <input type="hidden" name="slug" value="{slug_val}" />
              <input type="text" name="name" placeholder="{esc(form.get('name_ph', 'الاسم الكامل' if is_ar else 'Full name'))}" required />
              <input type="tel" name="phone" placeholder="{esc(form.get('phone_ph', 'رقم الهاتف أو واتساب' if is_ar else 'Phone / WhatsApp'))}" required />
              <textarea name="note" rows="3" placeholder="{esc(form.get('note_ph', 'ملاحظة أو طلب خاص (اختياري)' if is_ar else 'Notes (optional)'))}"></textarea>
              <button type="submit" class="btn-primary full">{esc(form.get("submit_label", "تأكيد الطلب" if is_ar else "Submit"))}</button>
            </form>
            <div id="form-msg" class="form-msg" aria-live="polite"></div>
          </div>
        </section>"""

    font_url = (
        "https://fonts.googleapis.com/css2?family=Tajawal:wght@400;500;700;800;900&display=swap"
        if is_ar else
        "https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&display=swap"
    )
    font_family = "'Tajawal', system-ui, sans-serif" if is_ar else "'Inter', system-ui, sans-serif"

    return f"""<!DOCTYPE html>
<html lang="{esc(lang)}" dir="{esc(direction)}">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(cfg.get("title", brand))}</title>
  <meta name="description" content="{esc(cfg.get("meta_description", ""))}" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="{font_url}" rel="stylesheet" />
  <style>
    :root {{
      --primary: {primary};
      --accent: {accent};
      --bg: {bg};
      --surface: {surface};
      --text: {text};
      --muted: {muted};
      --border: {border};
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      font-family: {font_family};
      background:
        radial-gradient(900px 420px at 85% -5%, color-mix(in srgb, var(--primary) 24%, transparent), transparent 60%),
        radial-gradient(700px 380px at 10% 10%, color-mix(in srgb, var(--accent) 16%, transparent), transparent 55%),
        var(--bg);
      color: var(--text);
      line-height: 1.7;
      -webkit-font-smoothing: antialiased;
    }}
    .container {{ width: min(1120px, 92%); margin: 0 auto; }}
    header {{
      position: sticky; top: 0; z-index: 20;
      backdrop-filter: blur(14px);
      background: color-mix(in srgb, var(--bg) 78%, transparent);
      border-bottom: 1px solid var(--border);
    }}
    .nav {{ display: flex; align-items: center; justify-content: space-between; padding: 14px 0; gap: 16px; }}
    .brand {{ font-weight: 900; font-size: 1.2rem; letter-spacing: -.01em; display: flex; align-items: center; gap: 8px; }}
    .brand-dot {{ width: 10px; height: 10px; border-radius: 50%; background: linear-gradient(135deg, var(--primary), var(--accent)); box-shadow: 0 0 12px var(--primary); }}
    .nav-links {{ display: flex; align-items: center; gap: 18px; }}
    .nav-links a.link {{ color: var(--muted); text-decoration: none; font-weight: 600; font-size: .95rem; transition: color .15s; }}
    .nav-links a.link:hover {{ color: var(--text); }}
    .hero {{ padding: 76px 0 46px; text-align: center; }}
    .badge {{
      display: inline-flex; align-items: center; gap: 6px;
      padding: 7px 16px; border-radius: 999px;
      font-size: .86rem; font-weight: 700;
      color: var(--accent);
      border: 1px solid color-mix(in srgb, var(--accent) 42%, transparent);
      background: color-mix(in srgb, var(--accent) 12%, transparent);
      margin-bottom: 20px;
    }}
    .badge.small {{ font-size: .78rem; padding: 5px 12px; margin-bottom: 12px; }}
    h1 {{
      font-size: clamp(2.1rem, 5.4vw, 3.6rem);
      font-weight: 900; line-height: 1.2;
      max-width: 860px; margin: 0 auto 18px;
      background: linear-gradient(135deg, var(--text) 35%, color-mix(in srgb, var(--primary) 65%, var(--accent)));
      -webkit-background-clip: text; background-clip: text; color: transparent;
    }}
    .subtitle {{ color: var(--muted); font-size: 1.12rem; max-width: 680px; margin: 0 auto 30px; }}
    .hero-actions {{ display: flex; flex-wrap: wrap; gap: 12px; justify-content: center; margin-bottom: 42px; }}
    .btn-primary, .btn-secondary, .btn-sm {{
      display: inline-flex; align-items: center; justify-content: center; gap: 8px;
      text-decoration: none; font-weight: 700; cursor: pointer;
      border: none; border-radius: 14px; transition: transform .18s ease, box-shadow .18s ease, opacity .18s ease;
    }}
    .btn-primary {{
      background: linear-gradient(135deg, var(--primary), color-mix(in srgb, var(--primary) 72%, var(--accent)));
      color: #fff; padding: 14px 30px; font-size: 1.02rem;
      box-shadow: 0 10px 28px color-mix(in srgb, var(--primary) 34%, transparent);
    }}
    .btn-primary.full {{ width: 100%; }}
    .btn-secondary {{
      background: var(--surface); color: var(--text);
      border: 1px solid var(--border); padding: 14px 24px; font-size: 1rem;
    }}
    .btn-sm {{ background: var(--primary); color: #fff; padding: 9px 16px; font-size: .9rem; border-radius: 10px; }}
    .btn-primary:hover, .btn-secondary:hover, .btn-sm:hover {{ transform: translateY(-2px); opacity: .96; }}
    .stats-bar {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      gap: 12px; max-width: 780px; margin: 0 auto;
      padding: 18px; border-radius: 20px;
      background: color-mix(in srgb, var(--surface) 88%, transparent);
      border: 1px solid var(--border);
      box-shadow: 0 16px 40px rgba(0,0,0,.12);
    }}
    .stat-val {{ font-size: 1.5rem; font-weight: 900; color: var(--text); }}
    .stat-lbl {{ font-size: .88rem; color: var(--muted); }}
    .section {{ padding: 56px 0; }}
    .sec-head {{ text-align: center; margin-bottom: 30px; }}
    .sec-head h2 {{ font-size: clamp(1.5rem, 3.2vw, 2.1rem); font-weight: 800; }}
    .grid {{ display: grid; gap: 20px; grid-template-columns: repeat(auto-fit, minmax(255px, 1fr)); }}
    .card, .form-card {{
      background: color-mix(in srgb, var(--surface) 94%, transparent);
      border: 1px solid var(--border);
      border-radius: 20px; padding: 26px;
      transition: transform .2s ease, border-color .2s ease, box-shadow .2s ease;
    }}
    .card:hover {{ transform: translateY(-4px); border-color: color-mix(in srgb, var(--primary) 50%, var(--border)); box-shadow: 0 18px 36px rgba(0,0,0,.14); }}
    .icon-box {{
      width: 50px; height: 50px; border-radius: 14px;
      display: grid; place-items: center; font-size: 1.5rem; margin-bottom: 14px;
      background: color-mix(in srgb, var(--primary) 16%, transparent);
      border: 1px solid color-mix(in srgb, var(--primary) 30%, transparent);
    }}
    .card h3 {{ margin-bottom: 8px; font-size: 1.15rem; font-weight: 800; }}
    .card p, .muted {{ color: var(--muted); }}
    .price-card {{ position: relative; display: flex; flex-direction: column; gap: 10px; }}
    .price-card.featured {{ border-color: var(--primary); box-shadow: 0 20px 44px color-mix(in srgb, var(--primary) 22%, transparent); }}
    .pop-pill {{ position: absolute; top: 16px; inset-inline-end: 16px; font-size: .75rem; font-weight: 800; padding: 4px 10px; border-radius: 999px; background: var(--primary); color: #fff; }}
    .price-val {{ font-size: 2rem; font-weight: 900; }}
    .price-list {{ list-style: none; display: grid; gap: 6px; margin: 8px 0 14px; color: var(--muted); }}
    .stars {{ color: #fbbf24; letter-spacing: 2px; margin-bottom: 10px; }}
    .quote {{ font-size: 1rem; color: var(--text); margin-bottom: 12px; }}
    .author {{ font-weight: 700; color: var(--accent); font-size: .92rem; }}
    .steps {{ display: grid; gap: 16px; max-width: 760px; margin: 0 auto; }}
    .step {{
      display: flex; gap: 16px; align-items: flex-start;
      background: var(--surface); border: 1px solid var(--border);
      border-radius: 18px; padding: 20px;
    }}
    .step-num {{
      flex: 0 0 40px; height: 40px; border-radius: 12px;
      background: linear-gradient(135deg, var(--primary), var(--accent));
      color: #fff; display: grid; place-items: center; font-weight: 900; font-size: 1.05rem;
    }}
    .table-wrap {{ overflow-x: auto; border: 1px solid var(--border); border-radius: 18px; background: var(--surface); }}
    table {{ width: 100%; border-collapse: collapse; min-width: 640px; }}
    th, td {{ padding: 15px 18px; text-align: start; border-bottom: 1px solid var(--border); }}
    th {{ color: var(--muted); font-size: .9rem; background: color-mix(in srgb, var(--primary) 6%, transparent); }}
    .faq {{ max-width: 780px; margin: 0 auto; display: grid; gap: 12px; }}
    .faq-item {{ background: var(--surface); border: 1px solid var(--border); border-radius: 16px; padding: 16px 20px; }}
    .faq-item summary {{ font-weight: 700; cursor: pointer; list-style: none; }}
    .faq-item p {{ color: var(--muted); margin-top: 10px; }}
    .form-card {{ max-width: 580px; margin: 0 auto; text-align: center; box-shadow: 0 24px 60px rgba(0,0,0,.18); }}
    .form-card form {{ display: grid; gap: 13px; margin-top: 18px; text-align: start; }}
    input, textarea {{
      width: 100%; padding: 13px 16px; border-radius: 12px;
      border: 1px solid var(--border); background: var(--bg); color: var(--text);
      font-family: inherit; font-size: 1rem; outline: none; transition: border-color .15s;
    }}
    input:focus, textarea:focus {{ border-color: var(--primary); }}
    .form-msg {{ margin-top: 12px; color: var(--accent); font-weight: 700; text-align: center; }}
    .wa-fab {{
      position: fixed; bottom: 20px; inset-inline-end: 20px; z-index: 30;
      width: 58px; height: 58px; border-radius: 50%;
      background: #25d366; color: #fff; font-size: 1.65rem;
      display: grid; place-items: center; text-decoration: none;
      box-shadow: 0 12px 28px rgba(37,211,102,.42);
      transition: transform .18s ease;
    }}
    .wa-fab:hover {{ transform: scale(1.08); }}
    footer {{ border-top: 1px solid var(--border); padding: 30px 0 42px; text-align: center; color: var(--muted); font-size: .92rem; }}
    @media (max-width: 640px) {{
      .nav-links a.link {{ display: none; }}
      .hero {{ padding: 48px 0 32px; }}
    }}
    .brand-logo {{ width: 32px; height: 32px; border-radius: 9px; object-fit: cover; border: 1px solid {border}; }}
    .hero-media {{ max-width: 760px; margin: 0 auto 36px; border-radius: 22px; overflow: hidden; border: 1px solid {border}; background: {surface}; box-shadow: 0 24px 64px -20px rgba(0,0,0,.5); }}
    .hero-media img {{ display: block; width: 100%; max-height: 440px; object-fit: cover; }}
  </style>
  {og_html}
  {meta_pixel_html}
  {tiktok_html}
  {ga4_html}
</head>
<body>
  <header>
    <div class="container nav">
      <div class="brand">{brand_mark}{brand}</div>
      <div class="nav-links">
        <a class="link" href="#features">{"المزايا" if is_ar else "Features"}</a>
        {f'<a class="link" href="#steps">{"الخطوات" if is_ar else "Steps"}</a>' if steps_html else ''}
        {f'<a class="link" href="#faq">{"الأسئلة" if is_ar else "FAQ"}</a>' if faq_html else ''}
        <a class="btn-sm" href="{cta_url}">{cta_label}</a>
      </div>
    </div>
  </header>

  <main class="container">
    <section class="hero">
      <span class="badge">{esc(cfg.get("badge", ""))}</span>
      <h1>{esc(cfg.get("hero_title", ""))}</h1>
      <p class="subtitle">{esc(cfg.get("hero_subtitle", ""))}</p>
      <div class="hero-actions">
        <a class="btn-primary" href="{cta_url}">{cta_label}</a>
        {wa_btn}
      </div>
      {hero_media_html}
      <div class="stats-bar">{stats_html}</div>
    </section>

    <section id="features" class="section">
      <div class="sec-head"><h2>{esc(cfg.get("features_title", "لماذا هذا العرض؟" if is_ar else "Why Choose Us"))}</h2></div>
      <div class="grid">{features_html}</div>
    </section>

    {f'<section id="steps" class="section"><div class="sec-head"><h2>{esc(cfg.get("steps_title", "كيف تبدأ في 3 خطوات" if is_ar else "How It Works"))}</h2></div><div class="steps">{steps_html}</div></section>' if steps_html else ''}

    {pricing_html}
    {compare_html}
    {test_html}
    {lead_form_html}

    {f'<section id="faq" class="section"><div class="sec-head"><h2>{esc(cfg.get("faq_title", "الأسئلة الشائعة" if is_ar else "FAQ"))}</h2></div><div class="faq">{faq_html}</div></section>' if faq_html else ''}
  </main>

  <footer>
    <div class="container">{esc(cfg.get("footer", f"© 2026 {brand}"))}</div>
  </footer>
  {wa_fab}

  <script>
    const __LF_SLUG__ = "{slug_val}";
    function trackFactoryEvent(eventType, meta) {{
      const payload = JSON.stringify({{ slug: __LF_SLUG__, event_type: eventType, meta: meta || '' }});
      try {{
        if (navigator.sendBeacon) {{
          navigator.sendBeacon('/api/event', new Blob([payload], {{ type: 'application/json' }}));
        }} else {{
          fetch('/api/event', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: payload, keepalive: true }});
        }}
      }} catch (e) {{}}
    }}
    window.addEventListener('DOMContentLoaded', function() {{
      trackFactoryEvent('view', location.pathname);
      document.querySelectorAll('a[href*="wa.me"]').forEach(function(el) {{
        el.addEventListener('click', function() {{ trackFactoryEvent('whatsapp_click', el.href); }});
      }});
      document.querySelectorAll('.btn-primary, .btn-sm').forEach(function(el) {{
        el.addEventListener('click', function() {{ trackFactoryEvent('cta_click', (el.textContent || '').trim().slice(0, 60)); }});
      }});
    }});

    async function handleLead(e) {{
      e.preventDefault();
      const form = e.target;
      const msg = document.getElementById('form-msg');
      const btn = form.querySelector('button[type="submit"]');
      const endpoint = form.getAttribute('action') || '/api/leads';
      const payload = {{
        slug: form.slug ? form.slug.value : __LF_SLUG__,
        name: form.name.value.trim(),
        phone: form.phone.value.trim(),
        note: form.note ? form.note.value.trim() : '',
        page_url: location.href
      }};
      if (btn) btn.disabled = true;
      msg.textContent = '{("جاري إرسال طلبك..." if is_ar else "Sending your request...")}';
      try {{
        const res = await fetch(endpoint, {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify(payload)
        }});
        const data = await res.json();
        if (res.ok && data.ok) {{
          msg.textContent = data.message || '{("تم استلام طلبك بنجاح!" if is_ar else "Request received!")}';
          form.reset();
          if (typeof fbq === 'function') {{ try {{ fbq('track', 'Lead'); }} catch(e) {{}} }}
        }} else {{
          msg.textContent = data.detail || '{("تعذر إرسال الطلب، حاول مرة أخرى." if is_ar else "Could not submit.")}';
        }}
      }} catch (err) {{
        msg.textContent = '{("تعذر الاتصال بالخادم الآن. استخدم زر واتساب." if is_ar else "Connection error.")}';
      }} finally {{
        if (btn) btn.disabled = false;
      }}
      return false;
    }}
    document.querySelectorAll('a[href*="wa.me/"]').forEach(el => el.addEventListener('click', () => {{ if (typeof fbq === 'function') {{ try {{ fbq('track', 'Contact'); }} catch(e) {{}} }} }}));
  </script>
</body>
</html>
"""


def build_all(target: str | None = None) -> list[Path]:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    files = [CONFIGS_DIR / target] if target else sorted(CONFIGS_DIR.glob("*.json"))
    built: list[Path] = []
    for path in files:
        cfg = json.loads(path.read_text(encoding="utf-8"))
        slug = cfg.get("slug", path.stem)
        out_dir = DIST_DIR / slug
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "index.html"
        out_file.write_text(render_page(cfg), encoding="utf-8")
        built.append(out_file)
        print(f"BUILT: {out_file} ({out_file.stat().st_size} bytes)")
    # Rebuild modern V3 hub index
    cards = []
    for path in sorted(CONFIGS_DIR.glob("*.json")):
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        slug = cfg.get("slug", path.stem)
        brand = esc(cfg.get("brand", slug))
        title = esc(cfg.get("hero_title", ""))
        mode = cfg.get("theme", {}).get("mode", "dark")
        cards.append(
            f'<a class="hub-card" href="./{esc(slug)}/"><span class="pill">{esc(mode)}</span><h3>{brand}</h3><p>{title}</p></a>'
        )
    hub = f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Landing Factory V3</title><link href="https://fonts.googleapis.com/css2?family=Tajawal:wght@400;700;900&display=swap" rel="stylesheet"><style>*{{box-sizing:border-box;margin:0;padding:0}}body{{font-family:'Tajawal',system-ui,sans-serif;background:radial-gradient(800px 400px at 80% 0%,#1d4ed833,transparent 60%),#060b16;color:#f8fafc;padding:48px 20px;min-height:100vh}}.wrap{{max-width:960px;margin:auto}}h1{{font-size:2.2rem;margin-bottom:8px}}p.sub{{color:#94a3b8;margin-bottom:28px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:18px}}.hub-card{{display:block;text-decoration:none;color:inherit;background:#0f172a;border:1px solid rgba(148,163,184,.2);border-radius:18px;padding:22px;transition:.2s}}.hub-card:hover{{transform:translateY(-3px);border-color:#3b82f6}}.pill{{display:inline-block;font-size:.75rem;padding:3px 10px;border-radius:999px;background:#10b98122;color:#10b981;margin-bottom:10px}}.hub-card h3{{margin-bottom:6px}}.hub-card p{{color:#94a3b8;font-size:.92rem}}</style></head><body><div class="wrap"><h1>🏭 مصنع صفحات الهبوط V3</h1><p class="sub">كل الصفحات المبنية بالذكاء الاصطناعي — اضغط على أي صفحة للمعاينة الحية:</p><div class="grid">{''.join(cards)}</div></div></body></html>"""
    (DIST_DIR / "index.html").write_text(hub, encoding="utf-8")
    return built


if __name__ == "__main__":
    build_all(sys.argv[1] if len(sys.argv) > 1 else None)

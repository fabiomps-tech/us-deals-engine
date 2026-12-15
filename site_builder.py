"""Gera site/deals.json e site/index.html (estático, Tailwind CDN)."""
import json
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

import curation
import database as db
from config import (AFFILIATE_DISCLOSURE, AMAZON_TAG, BASE_DIR, BRAND_NAME, GOATCOUNTER_CODE, SITE_DIR, SITE_URL,
                    US_TZ)

PUBLIC_FIELDS = ("n", "asin", "en_title", "category", "bullets", "created_at", "badge", "is_new", "featured", "gift")

import re
from datetime import timedelta, timezone

_DROP_RE = re.compile(r"down\s+([\d.]+)%", re.I)
_STALE_YEAR_RE = re.compile(r"\b(201\d|202[0-5])\b")
_STALE_ITEM_RE = re.compile(r"\b(calendar|planner|diary|almanac)\b", re.I)


def _is_stale_deal(d):
    title = f"{d.get('en_title') or ''} {d.get('raw_title') or ''}"
    return bool(_STALE_YEAR_RE.search(title) and _STALE_ITEM_RE.search(title))
_TOP_CONSUMER_CATEGORIES = {
    "Tech",
    "Home",
    "Kitchen",
    "Health & Beauty",
    "Toys & Games",
    "Pets",
    "Office",
    "Outdoors",
    "Fashion",
}


def _rank(d, now_utc):
    """Pontua a oferta (sem expor preço): destaque de Slickdeals, queda, novidade e categoria de consumo."""
    m = _DROP_RE.search(d.get("raw_title") or "")
    drop = float(m.group(1)) if m else 0.0
    hot = (d.get("source") or "").startswith("slickdeals")
    try:
        age_h = (now_utc - datetime.fromisoformat(d["created_at"])).total_seconds() / 3600
    except (KeyError, TypeError, ValueError):
        age_h = 999
    d["is_new"] = age_h <= 24
    if hot:
        d["badge"] = "Hot deal"
    elif drop >= 20:
        d["badge"] = "Big price drop"
    elif drop >= 10:
        d["badge"] = "Price drop"
    else:
        d["badge"] = None
    cat = d.get("category") or "Other"
    cat_boost = 10 if cat in _TOP_CONSUMER_CATEGORIES else (-12 if cat == "Other" else 0)
    d["_score"] = (120 if hot else 0) + drop + (8 if d["is_new"] else 0) + cat_boost + curation.gift_score(d)
    d["gift"] = bool(curation.season()) and curation.is_gift(d)
    return d

from site_template import TEMPLATE  # noqa: E402  (modelo da página fica em site_template.py)


LEGAL_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title} – {brand}</title>
<script src="https://cdn.tailwindcss.com"></script></head>
<body class="bg-slate-950 text-slate-200"><main class="max-w-3xl mx-auto px-5 py-12 space-y-4 leading-relaxed">
<a href="./" class="text-amber-300">← {brand}</a><h1 class="text-3xl font-bold text-white">{title}</h1>
<p class="text-slate-400 text-sm">Last updated: {date}</p>{body}</main></body></html>"""

PRIVACY = """<p>{brand} is a deals website. We do not ask for, collect or store personal information from visitors.
{analytics}</p>
<p>When you click a product link you go to Amazon.com, which may set its own cookies to attribute purchases to our
Amazon Associates account. Amazon's own privacy notice applies on Amazon.</p>
<p>Our automation tools access our own YouTube channel and Pinterest account only to publish our own content
(videos and pins). They do not access data of any other user.</p>
<p>Contact: fabiomps@gmail.com</p>"""

TERMS = """<p>Content on {brand} is provided for information only. Prices and availability change frequently;
always check the current price and details on Amazon before buying.</p>
<p>As an Amazon Associate we earn from qualifying purchases. Links to Amazon are affiliate links (#ad).</p>
<p>Background images and videos used in our short videos are illustrative stock media and do not show the products.</p>
<p>Contact: fabiomps@gmail.com</p>"""


ANALYTICS_ON = ("We count visits with GoatCounter, a privacy-friendly analytics service that sets no cookies and does "
                "not track you across sites. It records only aggregate data such as pages viewed, clicks on our Amazon "
                "buttons, the referring site and the country.")
ANALYTICS_OFF = "We do not use our own cookies or analytics."


def build_legal(now):
    analytics = ANALYTICS_ON if GOATCOUNTER_CODE else ANALYTICS_OFF
    for name, title, body in (("privacy.html", "Privacy Policy", PRIVACY), ("terms.html", "Terms of Service", TERMS)):
        (SITE_DIR / name).write_text(LEGAL_PAGE.format(title=title, brand=escape(BRAND_NAME), date=now.strftime("%B %d, %Y"),
                                                       body=body.format(brand=escape(BRAND_NAME), analytics=analytics)),
                                     encoding="utf-8")


def analytics_tag():
    """Contador GoatCounter (sem cookies) quando GOATCOUNTER_CODE estiver definido; senão, nada."""
    if not GOATCOUNTER_CODE or not re.fullmatch(r"[a-z0-9-]+", GOATCOUNTER_CODE):
        return ""
    return (f'<script data-goatcounter="https://{GOATCOUNTER_CODE}.goatcounter.com/count" async '
            'src="https://gc.zgo.at/count.js"></script>')


def _social_log():
    try:
        return json.loads((BASE_DIR / "data" / "social_log.json").read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        return {}


def video_ns(by_asin):
    """#N de todas as ofertas que já foram para um Short ou Pin (precisam ser achadas pela busca e por ?asin=)."""
    return {by_asin[a]["id"] for a, v in _social_log().items()
            if (v.get("youtube_id") or v.get("pin_id")) and a in by_asin}


SEEN_ON_SHORTS = 3          # quantos dos Shorts públicos mais recentes levam o selo "As Seen on Shorts"


def todays_video_ns(now_utc, by_asin, hours=36, limit=6, min_items=0):
    """#N dos Shorts que já ficaram públicos nas últimas `hours` horas (mais recente primeiro).

    min_items completa com Shorts públicos mais antigos quando houver poucos na janela."""
    log = _social_log()
    rows = []
    for asin, v in log.items():
        pub = v.get("youtube_publish_at")
        if not (pub and v.get("youtube_id") and asin in by_asin):
            continue
        when = datetime.fromisoformat(pub).astimezone(timezone.utc)
        if when <= now_utc:
            rows.append((when, by_asin[asin]["id"]))
    rows.sort(reverse=True)
    recent = sum(1 for when, _ in rows if when >= now_utc - timedelta(hours=hours))
    return [n for _, n in rows[:min(limit, max(recent, min_items))]]


def build(now_utc=None):
    db.init_db()
    now_utc = now_utc or datetime.now(timezone.utc)
    now = now_utc.astimezone(ZoneInfo(US_TZ))
    ready = [d for d in db.ready_deals(limit=100000) if not _is_stale_deal(d) and not curation.excluded(d)]
    by_asin = {d["asin"]: d for d in ready}
    today = todays_video_ns(now_utc, by_asin, min_items=SEEN_ON_SHORTS)
    seen = today[:SEEN_ON_SHORTS]
    in_videos = video_ns(by_asin) | set(today)
    ranked = sorted((_rank(d, now_utc) for d in ready), key=lambda d: d["_score"], reverse=True)
    top = ranked[:200]
    in_top = {d["id"] for d in top}
    top += [d for d in ranked if d["id"] in in_videos and d["id"] not in in_top]   # tudo que já teve Short
    for i, d in enumerate(top):
        d["featured"] = i < 6 and bool(d["badge"])
        d["n"] = d["id"]                                   # número fixo da oferta (#N no vídeo, legenda e site)
    deals = [{k: d.get(k) for k in PUBLIC_FIELDS} for d in top]
    (SITE_DIR / "deals.json").write_text(
        json.dumps({"updated_et": now.isoformat(timespec="minutes"), "disclosure": AFFILIATE_DISCLOSURE,
                    "today": today, "seen": seen, "deals": deals}, ensure_ascii=False, indent=2), encoding="utf-8")
    data = json.dumps({"deals": deals, "today": today, "seen": seen}, ensure_ascii=False).replace("</", "<\\/")
    page = (TEMPLATE.replace("__BRAND__", escape(BRAND_NAME))
            .replace("__SITE_URL__", escape(SITE_URL))
            .replace("__ANALYTICS__", analytics_tag())
            .replace("__DISCLOSURE__", escape(AFFILIATE_DISCLOSURE))
            .replace("__UPDATED__", now.strftime("%b %d, %I:%M %p"))
            .replace("__YEAR__", str(now.year))
            .replace("__AMZ_TAG__", escape(AMAZON_TAG))
            .replace("__GIFT_TITLE__", curation.gift_title())
            .replace("__DATA__", data))
    (SITE_DIR / "index.html").write_text(page, encoding="utf-8")
    (SITE_DIR / "robots.txt").write_text(
        "User-agent: *\nDisallow: /us-deals-engine/deals.json\nDisallow: /deals.json\n",
        encoding="utf-8",
    )
    build_legal(now)
    print(f"[build] site gerado com {len(deals)} deals · vídeos de hoje: {today}")
    return len(deals)


if __name__ == "__main__":
    build()

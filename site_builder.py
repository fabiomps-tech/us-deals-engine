"""Gera site/deals.json e site/index.html (estático, Tailwind CDN)."""
import json
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

import database as db
from config import AFFILIATE_DISCLOSURE, AMAZON_TAG, BRAND_NAME, SITE_DIR, SITE_URL, US_TZ

PUBLIC_FIELDS = ("asin", "en_title", "category", "bullets", "created_at", "badge", "is_new", "featured")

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
    d["_score"] = (120 if hot else 0) + drop + (8 if d["is_new"] else 0) + cat_boost
    return d

TEMPLATE = """<!DOCTYPE html>
<html lang="en" class="bg-slate-950">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__BRAND__ — Today's Amazon Deals</title>
<meta name="description" content="Hand-picked Amazon US deals, updated daily. Check current prices on Amazon.">
<link rel="canonical" href="__SITE_URL__/">
<script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="min-h-screen bg-slate-950 text-slate-100 antialiased">
<div class="bg-amber-500/10 border-b border-amber-500/30 text-amber-200 text-xs sm:text-sm px-4 py-2 text-center">
  <strong>Disclosure:</strong> __DISCLOSURE__
</div>
<header class="max-w-6xl mx-auto px-4 pt-8 pb-4">
  <h1 class="text-3xl sm:text-4xl font-extrabold tracking-tight">__BRAND__</h1>
  <p class="text-slate-400 mt-1">Curated Amazon US finds · updated __UPDATED__ (ET)</p>
  <div class="mt-6 flex flex-col sm:flex-row gap-3">
    <input id="q" type="search" placeholder="Search deals…" autocomplete="off"
      class="flex-1 rounded-xl bg-slate-900 border border-slate-700 px-4 py-3 focus:outline-none focus:ring-2 focus:ring-amber-400">
    <select id="cat" class="rounded-xl bg-slate-900 border border-slate-700 px-4 py-3 focus:outline-none focus:ring-2 focus:ring-amber-400">
      <option value="">All categories</option>
    </select>
  </div>
  <p id="count" class="text-slate-500 text-sm mt-3"></p>
</header>
<main class="max-w-6xl mx-auto px-4 pb-16">
  <section id="direct-pick" class="hidden mb-10">
    <div class="flex items-end justify-between gap-3 mb-4">
      <h2 class="text-2xl sm:text-3xl font-extrabold text-amber-300">🎯 Featured from Video / Pin</h2>
      <a href="./" class="text-xs text-slate-400 underline">Show all deals</a>
    </div>
    <div id="direct-card" class="grid gap-5 sm:grid-cols-1 max-w-xl"></div>
  </section>
  <section id="top" class="mb-10">
    <div class="flex items-end justify-between gap-3 mb-4">
      <h2 class="text-2xl sm:text-3xl font-extrabold">🔥 Today's top deals</h2>
      <span class="text-xs text-slate-500">Ranked by recent price drops · check the live price on Amazon</span>
    </div>
    <div id="featured" class="grid gap-5 sm:grid-cols-2 lg:grid-cols-3"></div>
  </section>
  <h2 class="text-xl font-bold mb-4 text-slate-300">All deals</h2>
  <div id="grid" class="grid gap-5 sm:grid-cols-2 lg:grid-cols-3"></div>
  <p id="empty" class="hidden text-center text-slate-500 py-16">No deals match your search.</p>
</main>
<footer class="border-t border-slate-800 text-slate-400 text-xs sm:text-sm px-4 py-8">
  <div class="max-w-6xl mx-auto space-y-2">
    <p><strong>Affiliate disclosure (#ad):</strong> __DISCLOSURE__</p>
    <p>Amazon and the Amazon logo are trademarks of Amazon.com, Inc. or its affiliates.</p>
    <p><a class="underline" href="privacy.html">Privacy Policy</a> · <a class="underline" href="terms.html">Terms of Service</a></p>
    <p>© __YEAR__ __BRAND__</p>
  </div>
</footer>
<script id="deals-data" type="application/json">__DATA__</script>
<script>
const deals = JSON.parse(document.getElementById('deals-data').textContent);
const AMZ_TAG = "__AMZ_TAG__";
function openDeal(asin) {
  if (!asin) return;
  const u = "https://www.amazon.com/dp/" + encodeURIComponent(asin) + "?tag=" + encodeURIComponent(AMZ_TAG);
  window.open(u, "_blank", "noopener,noreferrer");
}
const grid = document.getElementById('grid'), q = document.getElementById('q'),
      cat = document.getElementById('cat'), count = document.getElementById('count'),
      empty = document.getElementById('empty');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
[...new Set(deals.map(d => d.category).filter(Boolean))].sort().forEach(c => {
  const o = document.createElement('option'); o.value = c; o.textContent = c; cat.appendChild(o);
});
const ICONS = {'Home':'🏠','Kitchen':'🍳','Tech':'💻','Electronics':'🔌','Toys & Games':'🧸','Office':'🖇️',
  'Health & Beauty':'💄','Pets':'🐾','Outdoors':'⛺','Fashion':'👟','Tools':'🛠️','Automotive':'🚗','Sports':'🏀','Baby':'🍼','Other':'🛍️'};
const featuredEl = document.getElementById('featured'), topSec = document.getElementById('top');
function badge(d) {
  const parts = [];
  if (d.badge) parts.push(`<span class="text-xs font-bold uppercase tracking-wide rounded-full px-3 py-1 ${d.badge==='Hot deal' ? 'bg-red-500 text-white' : 'bg-emerald-400 text-slate-950'}">${d.badge==='Hot deal'?'🔥 ':'⬇ '}${esc(d.badge)}</span>`);
  if (d.is_new) parts.push(`<span class="text-xs font-bold uppercase rounded-full px-3 py-1 bg-sky-400 text-slate-950">New</span>`);
  return parts.join(' ');
}
function card(d, big) {
  const icon = ICONS[d.category] || '🛍️';
  return `<article class="relative flex flex-col rounded-2xl p-5 transition ${big
      ? 'bg-gradient-to-br from-amber-400/20 via-slate-900 to-slate-900 border-2 border-amber-400 shadow-lg shadow-amber-500/20 hover:-translate-y-1'
      : 'bg-slate-900 border border-slate-800 hover:border-amber-400/60'}">
    <div class="flex items-start justify-between gap-2">
      <div class="flex flex-wrap gap-2 items-center">
        <span class="text-xs uppercase tracking-wide bg-slate-800 text-amber-300 rounded-full px-3 py-1">${esc(d.category)}</span>${badge(d)}
      </div>
      <span class="${big ? 'text-5xl' : 'text-3xl'} leading-none" aria-hidden="true">${icon}</span>
    </div>
    <h2 class="mt-3 ${big ? 'text-xl font-extrabold' : 'text-lg font-semibold'} leading-snug">${esc(d.en_title)}</h2>
    <ul class="mt-3 space-y-1 text-sm text-slate-300 list-disc list-inside flex-1">${(d.bullets||[]).map(b => `<li>${esc(b)}</li>`).join('')}</ul>
    <button type="button" data-asin="${esc(d.asin)}" onclick="openDeal(this.dataset.asin)"
       class="mt-5 w-full cursor-pointer text-center rounded-xl bg-amber-400 text-slate-950 font-bold px-4 py-3 hover:bg-amber-300 ${big ? 'text-lg py-4' : ''}">${big ? 'See the deal on Amazon →' : 'Check Current Price on Amazon →'}</button>
    <span class="mt-2 text-[11px] text-slate-500 text-center">#ad · paid link</span>
  </article>`;
}
function render() {
  const term = q.value.trim().toLowerCase(), c = cat.value;
  const list = deals.filter(d => (!c || d.category === c) &&
    (!term || (d.en_title + ' ' + (d.bullets||[]).join(' ') + ' ' + d.category).toLowerCase().includes(term)));
  const filtering = term || c;
  const feat = filtering ? [] : list.filter(d => d.featured);
  topSec.classList.toggle('hidden', feat.length === 0);
  featuredEl.innerHTML = feat.map(d => card(d, true)).join('');
  grid.innerHTML = list.filter(d => !feat.includes(d)).map(d => card(d, false)).join('');
  count.textContent = `${list.length} deal${list.length === 1 ? '' : 's'}`;
  empty.classList.toggle('hidden', list.length > 0);
}
const targetAsin = (new URLSearchParams(window.location.search).get('asin') || '').trim().toUpperCase();
if (targetAsin) {
  const match = deals.find(d => String(d.asin || '').toUpperCase() === targetAsin);
  if (match) {
    document.getElementById('direct-card').innerHTML = card(match, true);
    document.getElementById('direct-pick').classList.remove('hidden');
  }
}
q.addEventListener('input', render); cat.addEventListener('change', render); render();
</script>
</body>
</html>
"""


LEGAL_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title} – {brand}</title>
<script src="https://cdn.tailwindcss.com"></script></head>
<body class="bg-slate-950 text-slate-200"><main class="max-w-3xl mx-auto px-5 py-12 space-y-4 leading-relaxed">
<a href="./" class="text-amber-300">← {brand}</a><h1 class="text-3xl font-bold text-white">{title}</h1>
<p class="text-slate-400 text-sm">Last updated: {date}</p>{body}</main></body></html>"""

PRIVACY = """<p>{brand} is a deals website. We do not ask for, collect or store personal information from visitors.
We do not use our own cookies or analytics.</p>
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


def build_legal(now):
    for name, title, body in (("privacy.html", "Privacy Policy", PRIVACY), ("terms.html", "Terms of Service", TERMS)):
        (SITE_DIR / name).write_text(LEGAL_PAGE.format(title=title, brand=escape(BRAND_NAME), date=now.strftime("%B %d, %Y"),
                                                       body=body.format(brand=escape(BRAND_NAME))), encoding="utf-8")


def build():
    db.init_db()
    now = datetime.now(ZoneInfo(US_TZ))
    now_utc = datetime.now(timezone.utc)
    ranked = sorted(
        (_rank(d, now_utc) for d in db.ready_deals() if not _is_stale_deal(d)),
        key=lambda d: d["_score"],
        reverse=True,
    )
    for i, d in enumerate(ranked):
        d["featured"] = i < 6 and bool(d["badge"])
    deals = [{k: d.get(k) for k in PUBLIC_FIELDS} for d in ranked]
    (SITE_DIR / "deals.json").write_text(
        json.dumps({"updated_et": now.isoformat(timespec="minutes"), "disclosure": AFFILIATE_DISCLOSURE,
                    "deals": deals}, ensure_ascii=False, indent=2), encoding="utf-8")
    data = json.dumps(deals, ensure_ascii=False).replace("</", "<\\/")
    page = (TEMPLATE.replace("__BRAND__", escape(BRAND_NAME))
            .replace("__SITE_URL__", escape(SITE_URL))
            .replace("__DISCLOSURE__", escape(AFFILIATE_DISCLOSURE))
            .replace("__UPDATED__", now.strftime("%b %d, %Y %I:%M %p"))
            .replace("__YEAR__", str(now.year))
            .replace("__AMZ_TAG__", escape(AMAZON_TAG))
            .replace("__DATA__", data))
    (SITE_DIR / "index.html").write_text(page, encoding="utf-8")
    (SITE_DIR / "robots.txt").write_text(
        "User-agent: *\nDisallow: /us-deals-engine/deals.json\nDisallow: /deals.json\n",
        encoding="utf-8",
    )
    build_legal(now)
    print(f"[build] site gerado com {len(deals)} deals")
    return len(deals)


if __name__ == "__main__":
    build()

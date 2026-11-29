"""Gera site/deals.json e site/index.html (estático, Tailwind CDN)."""
import json
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

import database as db
from config import AFFILIATE_DISCLOSURE, BRAND_NAME, SITE_DIR, SITE_URL, US_TZ

PUBLIC_FIELDS = ("asin", "en_title", "category", "bullets", "affiliate_url", "created_at")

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
const grid = document.getElementById('grid'), q = document.getElementById('q'),
      cat = document.getElementById('cat'), count = document.getElementById('count'),
      empty = document.getElementById('empty');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
[...new Set(deals.map(d => d.category).filter(Boolean))].sort().forEach(c => {
  const o = document.createElement('option'); o.value = c; o.textContent = c; cat.appendChild(o);
});
function card(d) {
  return `<article class="flex flex-col rounded-2xl bg-slate-900 border border-slate-800 p-5 hover:border-amber-400/60 transition">
    <span class="self-start text-xs uppercase tracking-wide bg-slate-800 text-amber-300 rounded-full px-3 py-1">${esc(d.category)}</span>
    <h2 class="mt-3 text-lg font-semibold leading-snug">${esc(d.en_title)}</h2>
    <ul class="mt-3 space-y-1 text-sm text-slate-300 list-disc list-inside flex-1">${(d.bullets||[]).map(b => `<li>${esc(b)}</li>`).join('')}</ul>
    <a href="${esc(d.affiliate_url)}" target="_blank" rel="nofollow sponsored noopener"
       class="mt-5 inline-block text-center rounded-xl bg-amber-400 text-slate-950 font-bold px-4 py-3 hover:bg-amber-300">Check Current Price on Amazon →</a>
    <span class="mt-2 text-[11px] text-slate-500 text-center">#ad · paid link</span>
  </article>`;
}
function render() {
  const term = q.value.trim().toLowerCase(), c = cat.value;
  const list = deals.filter(d => (!c || d.category === c) &&
    (!term || (d.en_title + ' ' + (d.bullets||[]).join(' ') + ' ' + d.category).toLowerCase().includes(term)));
  grid.innerHTML = list.map(card).join('');
  count.textContent = `${list.length} deal${list.length === 1 ? '' : 's'}`;
  empty.classList.toggle('hidden', list.length > 0);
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
    deals = [{k: d.get(k) for k in PUBLIC_FIELDS} for d in db.ready_deals()]
    now = datetime.now(ZoneInfo(US_TZ))
    (SITE_DIR / "deals.json").write_text(
        json.dumps({"updated_et": now.isoformat(timespec="minutes"), "disclosure": AFFILIATE_DISCLOSURE,
                    "deals": deals}, ensure_ascii=False, indent=2), encoding="utf-8")
    data = json.dumps(deals, ensure_ascii=False).replace("</", "<\\/")
    page = (TEMPLATE.replace("__BRAND__", escape(BRAND_NAME))
            .replace("__SITE_URL__", escape(SITE_URL))
            .replace("__DISCLOSURE__", escape(AFFILIATE_DISCLOSURE))
            .replace("__UPDATED__", now.strftime("%b %d, %Y %I:%M %p"))
            .replace("__YEAR__", str(now.year))
            .replace("__DATA__", data))
    (SITE_DIR / "index.html").write_text(page, encoding="utf-8")
    build_legal(now)
    print(f"[build] site gerado com {len(deals)} deals")
    return len(deals)


if __name__ == "__main__":
    build()

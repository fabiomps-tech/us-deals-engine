"""Modelo da vitrine (celular primeiro): vídeos de hoje em 2 colunas, busca pelo # do vídeo, botão "View on Amazon".

Marcadores trocados por site_builder.build(): __BRAND__, __SITE_URL__, __ANALYTICS__, __DISCLOSURE__, __UPDATED__,
__YEAR__, __AMZ_TAG__, __DATA__ ({"deals": [...], "today": [#N, ...]}).
"""

TEMPLATE = r"""<!DOCTYPE html>
<html lang="en" class="bg-slate-950">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__BRAND__ — Today's Amazon Deals</title>
<meta name="description" content="Amazon US finds from our daily Shorts. Type the # from the video to find it. Check current prices on Amazon.">
<link rel="canonical" href="__SITE_URL__/">
<script src="https://cdn.tailwindcss.com"></script>
<style>
  .featured-deal { border: 2px solid #fbbf24; background: rgba(251,191,36,.10); box-shadow: 0 0 0 4px rgba(251,191,36,.18), 0 10px 30px rgba(251,191,36,.15); }
</style>
__ANALYTICS__
</head>
<body class="min-h-screen bg-slate-950 text-slate-100 antialiased">
<div class="bg-amber-400 text-slate-950 text-[12px] sm:text-sm px-3 py-1.5 text-center font-semibold">
  #ad · As an Amazon Associate I earn from qualifying purchases. <a href="#disclosure" class="underline">Details</a>
</div>
<header class="sticky top-0 z-10 bg-slate-950/95 backdrop-blur border-b border-slate-800">
  <div class="max-w-6xl mx-auto px-3 pt-3 pb-3">
    <div class="flex items-baseline justify-between gap-2">
      <h1 class="text-lg sm:text-2xl font-extrabold tracking-tight">__BRAND__</h1>
      <span class="text-[11px] sm:text-xs text-slate-400">Updated __UPDATED__ ET</span>
    </div>
    <input id="q" type="search" inputmode="search" placeholder="Type the # from the video (e.g. 231)" autocomplete="off"
      class="mt-2 w-full rounded-xl bg-slate-900 border-2 border-amber-400/70 px-4 py-3 text-base focus:outline-none focus:ring-2 focus:ring-amber-400">
  </div>
</header>
<main class="max-w-6xl mx-auto px-3 pb-16">
  <section id="pick" class="hidden mt-4">
    <h2 class="text-lg font-extrabold text-amber-300 mb-2">🎯 Deal <span id="pick-n"></span></h2>
    <div id="pick-card" class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4"></div>
  </section>
  <section id="today" class="mt-4">
    <h2 class="text-lg sm:text-xl font-extrabold mb-2">📺 From our latest videos</h2>
    <div id="today-grid" class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4"></div>
  </section>
  <section id="gifts" class="hidden mt-8">
    <h2 class="text-lg sm:text-xl font-extrabold mb-2 text-emerald-300">__GIFT_TITLE__</h2>
    <div id="gifts-grid" class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4"></div>
  </section>
  <section class="mt-8">
    <div class="flex items-center justify-between gap-2 mb-2">
      <h2 class="text-lg sm:text-xl font-extrabold">More deals</h2>
      <select id="cat" class="rounded-lg bg-slate-900 border border-slate-700 px-2 py-1.5 text-sm">
        <option value="">All categories</option>
      </select>
    </div>
    <p id="count" class="text-slate-500 text-xs mb-2"></p>
    <div id="grid" class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4"></div>
    <p id="empty" class="hidden text-center text-slate-500 py-12">No deals match your search.</p>
    <button id="more" type="button" class="hidden mt-5 w-full rounded-xl border border-slate-700 py-3 text-slate-300">Show more deals</button>
  </section>
</main>
<footer id="disclosure" class="border-t border-slate-800 text-slate-400 text-xs sm:text-sm px-4 py-8">
  <div class="max-w-6xl mx-auto space-y-2">
    <p><strong>Affiliate disclosure (#ad):</strong> __DISCLOSURE__</p>
    <p>Prices are not shown here because they change often; the current price is the one on Amazon at the time of purchase.</p>
    <p>Amazon and the Amazon logo are trademarks of Amazon.com, Inc. or its affiliates.</p>
    <p><a class="underline" href="privacy.html">Privacy Policy</a> · <a class="underline" href="terms.html">Terms of Service</a></p>
    <p>© __YEAR__ __BRAND__</p>
  </div>
</footer>
<script id="deals-data" type="application/json">__DATA__</script>
<script>
const {deals, today, seen = []} = JSON.parse(document.getElementById('deals-data').textContent);
const AMZ_TAG = "__AMZ_TAG__";
const PAGE = 24;
let shown = PAGE;
let featured = null;                               // oferta do link ?asin=<ASIN>
function track(name) { try { if (window.goatcounter && window.goatcounter.count) window.goatcounter.count({path: name, event: true}); } catch (e) {} }
// Robôs não geram clique na Amazon: a URL só é montada depois de um clique real (nunca fica no HTML).
const BOT_RE = /bot|crawl|spider|slurp|facebookexternalhit|bingpreview|headless|lighthouse/i;
const isBot = () => navigator.webdriver === true || BOT_RE.test(navigator.userAgent || '');
document.addEventListener('click', e => {
  const btn = e.target.closest && e.target.closest('button[data-asin]');
  if (!btn || !btn.dataset.asin || !e.isTrusted || isBot()) return;
  const asin = btn.dataset.asin;
  const amazonUrl = `https://www.amazon.com/dp/${encodeURIComponent(asin)}?tag=${encodeURIComponent(AMZ_TAG)}`;
  try {
    window.goatcounter?.count?.({ path: 'amazon-click/' + asin, title: 'Amazon Click - ' + asin, event: true });
  } catch (err) {}
  window.open(amazonUrl, '_blank', 'noopener,noreferrer');
});
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const byN = Object.fromEntries(deals.map(d => [String(d.n), d]));
const ICONS = {'Home':'🏠','Kitchen':'🍳','Tech':'💻','Electronics':'🔌','Toys & Games':'🧸','Office':'🖇️',
  'Health & Beauty':'💄','Pets':'🐾','Outdoors':'⛺','Fashion':'👟','Tools':'🛠️','Automotive':'🚗','Sports':'🏀','Baby':'🍼','Other':'🛍️'};
[...new Set(deals.map(d => d.category).filter(Boolean))].sort().forEach(c => {
  const o = document.createElement('option'); o.value = c; o.textContent = c; $('cat').appendChild(o);
});
function card(d, hi) {
  const b = (d.bullets || [])[0];
  return `<article class="flex flex-col rounded-2xl p-3 ${hi ? 'featured-deal' : 'bg-slate-900 border border-slate-800'}" data-card="${esc(d.asin)}">
    <div class="flex items-center justify-between gap-1">
      <span class="text-sm font-extrabold text-amber-300">#${esc(d.n)}</span>
      <span class="text-xl leading-none" aria-hidden="true">${ICONS[d.category] || '🛍️'}</span>
    </div>
    ${seen.includes(d.n) ? '<span class="mt-1 self-start rounded-full border border-amber-400/50 px-2 py-0.5 text-[10px] font-semibold text-amber-200">As Seen on Shorts</span>' : ''}
    <span class="mt-1 text-[10px] uppercase tracking-wide text-slate-400">${esc(d.category || '')}${d.is_new ? ' · <b class="text-sky-300">New</b>' : ''}</span>
    <h3 class="mt-1 text-sm font-semibold leading-snug line-clamp-3">${esc(d.en_title)}</h3>
    ${b ? `<p class="mt-1 text-xs text-slate-400 line-clamp-2">${esc(b)}</p>` : ''}
    <div class="flex-1"></div>
    <button type="button" data-asin="${esc(d.asin)}" data-n="${esc(d.n)}"
      class="mt-3 w-full rounded-xl bg-amber-400 text-slate-950 font-bold text-sm px-2 py-2.5 active:bg-amber-300">View on Amazon</button>
    <span class="mt-1 text-[10px] text-slate-500 text-center">#ad · paid link</span>
  </article>`;
}
function wanted() {
  const raw = $('q').value.trim().replace(/^#/, '');
  return {num: /^\d+$/.test(raw) ? raw : null, term: raw.toLowerCase(), c: $('cat').value};
}
function render() {
  const {num, term, c} = wanted();
  const pick = num ? byN[num] : null;
  $('pick').classList.toggle('hidden', !num);
  $('pick-n').textContent = num ? '#' + num : '';
  $('pick-card').innerHTML = pick ? card(pick, true)
    : (num ? '<p class="col-span-2 text-slate-400 text-sm">No deal with that number right now. It may have expired; browse the deals below.</p>' : '');
  const latest = today.map(n => byN[String(n)]).filter(Boolean);
  const todays = featured ? [featured, ...latest.filter(d => d !== featured)] : latest;   // ?asin= vai para a 1ª posição
  $('today').classList.toggle('hidden', !!term || todays.length === 0);
  $('today-grid').innerHTML = todays.map(d => card(d, d === featured)).join('');
  const gifts = '__GIFT_TITLE__' ? deals.filter(d => d.gift && d !== featured).slice(0, 8) : [];
  $('gifts').classList.toggle('hidden', !!term || gifts.length === 0);
  $('gifts-grid').innerHTML = gifts.map(d => card(d, false)).join('');
  const list = deals.filter(d => (d !== featured || term || c) && (!c || d.category === c) &&
    (num || !term || (d.en_title + ' ' + (d.bullets || []).join(' ') + ' ' + d.category).toLowerCase().includes(term)));
  $('grid').innerHTML = list.slice(0, shown).map(d => card(d, false)).join('');
  $('count').textContent = `${list.length} deal${list.length === 1 ? '' : 's'}`;
  $('empty').classList.toggle('hidden', list.length > 0);
  $('more').classList.toggle('hidden', list.length <= shown);
}
$('more').addEventListener('click', () => { shown += PAGE; render(); });
$('q').addEventListener('input', () => { shown = PAGE; render(); });
$('cat').addEventListener('change', () => { shown = PAGE; render(); });
const params = new URLSearchParams(window.location.search);
const start = (params.get('n') || '').replace(/\D/g, '');
const asin = (params.get('asin') || '').trim().toUpperCase();
if (asin) featured = deals.find(d => String(d.asin).toUpperCase() === asin) || null;
if (start) { $('q').value = start; track('arrived-n' + start); }
else if (featured) track('arrived-n' + featured.n);
render();
</script>
</body>
</html>
"""

"""Ingestão de RSS → deals da Amazon EUA com URL de afiliado limpa."""
import html
import re
import time
from urllib.parse import urlparse

import feedparser
import requests

import database as db
from config import AMAZON_TAG, HTTP_HEADERS, HTTP_TIMEOUT, MAX_ITEMS_PER_FEED, RSS_FEEDS

ASIN_RE = re.compile(r"(?:/dp/|/gp/product/|/gp/aw/d/|/product/|/ASIN/|/o/ASIN/)([A-Z0-9]{10})(?=[/?&#]|$)", re.I)
URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.I)
AMAZON_HOST_RE = re.compile(r"(^|\.)amazon\.com$|(^|\.)amzn\.(to|com)$|(^|\.)a\.co$", re.I)
TAG_RE = re.compile(r"<[^>]+>")
REDIRECT_HOSTS = ("slickdeals.net", "camelcamelcamel.com", "amzn.to", "a.co", "amzn.com")


def is_amazon(url):
    host = (urlparse(url).hostname or "").lower()
    return bool(AMAZON_HOST_RE.search(host))


def extract_asin(url):
    m = ASIN_RE.search(url or "")
    return m.group(1).upper() if m else None


def clean_affiliate_url(asin):
    return f"https://www.amazon.com/dp/{asin}?tag={AMAZON_TAG}"


RESOLVE_TIMEOUT = 6          # s por requisição
RESOLVE_BUDGET_S = 120       # orçamento total de resolução por execução
_resolve_spent = 0.0


def resolve(url):
    """Segue redirects (sem baixar corpo) e retorna a URL final, dentro de um orçamento de tempo."""
    global _resolve_spent
    if _resolve_spent >= RESOLVE_BUDGET_S:
        return url
    t0 = time.monotonic()
    try:
        r = requests.head(url, allow_redirects=True, timeout=RESOLVE_TIMEOUT, headers=HTTP_HEADERS)
        if r.status_code >= 400 or r.url == url:
            r = requests.get(url, allow_redirects=True, timeout=RESOLVE_TIMEOUT, headers=HTTP_HEADERS, stream=True)
            r.close()
        return r.url
    except requests.RequestException:
        return url
    finally:
        _resolve_spent += time.monotonic() - t0


def candidate_urls(entry):
    urls = [entry.get("link", "")]
    for l in entry.get("links", []):
        urls.append(l.get("href", ""))
    blob = " ".join([entry.get("summary", "")] + [c.get("value", "") for c in entry.get("content", [])])
    urls += [html.unescape(u) for u in URL_RE.findall(blob)]
    seen, out = set(), []
    for u in urls:
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def find_asin(entry):
    urls = candidate_urls(entry)
    for u in urls:  # 1) link Amazon direto ou página de produto do CamelCamelCamel
        host = (urlparse(u).hostname or "").lower()
        if is_amazon(u) or host.endswith("camelcamelcamel.com"):
            asin = extract_asin(u)
            if asin:
                return asin
    for u in urls[:2]:  # 2) resolve redirects de agregadores/encurtadores (limitado)
        host = (urlparse(u).hostname or "").lower()
        if any(host.endswith(h) for h in REDIRECT_HOSTS):
            final = resolve(u)
            if is_amazon(final):
                asin = extract_asin(final)
                if asin:
                    return asin
    return None


_STALE_YEAR_RE = re.compile(r"\b(201\d|202[0-5])\b")
_STALE_ITEM_RE = re.compile(r"\b(calendar|planner|diary|almanac)\b", re.I)


def is_low_quality_title(title):
    t = (title or "").strip()
    if len(t) < 6:
        return True
    if _STALE_YEAR_RE.search(t) and _STALE_ITEM_RE.search(t):
        return True
    return False


def plain(text, limit=1500):
    return re.sub(r"\s+", " ", TAG_RE.sub(" ", html.unescape(text or ""))).strip()[:limit]


def fetch():
    db.init_db()
    new = 0
    for source, feed_url in RSS_FEEDS.items():
        try:
            resp = requests.get(feed_url, headers=HTTP_HEADERS, timeout=HTTP_TIMEOUT)
            resp.raise_for_status()
            feed = feedparser.parse(resp.content)
        except requests.RequestException as e:
            print(f"[fetch] {source}: erro {e}")
            continue
        for entry in feed.entries[:MAX_ITEMS_PER_FEED]:
            title = plain(entry.get("title"), 300)
            if is_low_quality_title(title):
                continue
            asin = find_asin(entry)
            if not asin:
                continue
            if db.insert_raw(asin, source, title, plain(entry.get("summary")),
                             entry.get("link", ""), clean_affiliate_url(asin)):
                new += 1
    print(f"[fetch] {new} novos deals")
    return new


if __name__ == "__main__":
    fetch()

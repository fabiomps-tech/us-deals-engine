"""Curadoria sazonal: tira itens que não vendem (livros, filmes, música) e dá prioridade a presentes.

Usado pela vitrine (site_builder), pela fila de Shorts (publisher) e pelo roteiro/título dos vídeos (render_short).
Não expõe preço em lugar nenhum: o preço lido do feed serve só para ordenar ("presente até $50").
"""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

US_TZ = ZoneInfo("America/New_York")
EXCLUDED_CATS = {"Books", "Movies", "Music", "Movies & TV"}
EXCLUDE_RE = re.compile(
    r"\b(paperback|hardcover|novel|kindle edition|audiobook|audio cd|dvd|blu-?ray|4k uhd|vinyl|lp record|"
    r"manga|comic|textbook|board book|book|soundtrack|b-sides|rarities|chalice|paten)\b", re.I)
GIFT_CATS = {"Tech", "Electronics", "Kitchen", "Home", "Toys & Games", "Health & Beauty", "Fashion",
             "Outdoors", "Pets", "Tools", "Sports", "Office"}
_PRICE_RE = re.compile(r"\$\s?(\d{1,4}(?:,\d{3})*(?:\.\d{2})?)")


def excluded(d):
    text = " ".join(str(d.get(k) or "") for k in ("en_title", "title", "raw_title"))
    return (d.get("category") or "") in EXCLUDED_CATS or bool(EXCLUDE_RE.search(text))


_TO_PRICE_RE = re.compile(r"\bto \$\s?(\d{1,4}(?:,\d{3})*(?:\.\d{2})?)", re.I)   # CamelCamelCamel: "... to $9.32"


def price_usd(d):
    """Preço atual lido do título do feed (Slickdeals: último $; CamelCamelCamel: o valor depois de 'to')."""
    for k in ("raw_title", "raw_summary"):
        text = str(d.get(k) or "")
        m = _TO_PRICE_RE.search(text)
        found = [m.group(1)] if m else _PRICE_RE.findall(text)
        if found:
            try:
                return float((found[0] if m else found[-1]).replace(",", ""))
            except ValueError:
                pass
    return None


def season(now=None):
    """'gift' de 1 a 24/12, 'after' de 26/12 a 15/01, senão None (horário de Nova York)."""
    t = (now or datetime.now(US_TZ)).astimezone(US_TZ)
    if t.month == 12 and t.day <= 24:
        return "gift"
    if (t.month == 12 and t.day >= 26) or (t.month == 1 and t.day <= 15):
        return "after"
    return None


def is_gift(d):
    p = price_usd(d)
    return (d.get("category") or "") in GIFT_CATS and (p is None or p <= 50)


def gift_score(d, now=None):
    if not season(now):
        return 0
    score = 25 if (d.get("category") or "") in GIFT_CATS else -10
    p = price_usd(d)
    if p is not None:
        score += 20 if p <= 50 else (-20 if p > 150 else 0)
    return score


def hook(now=None):
    return {"gift": "Last-minute gift idea!", "after": "After-Christmas Amazon find!"}.get(season(now), "")


def title_prefix(now=None):
    return {"gift": "🎁 Gift idea: ", "after": "🔥 After-Christmas deal: "}.get(season(now), "")


def season_tags(now=None):
    return {"gift": "#giftideas #christmasgifts #stockingstuffers #giftsunder50",
            "after": "#afterchristmassale #amazondeals #newyear"}.get(season(now), "")


def gift_title(now=None):
    return {"gift": "🎁 Gift ideas under $50", "after": "🔥 After-Christmas deals"}.get(season(now), "")

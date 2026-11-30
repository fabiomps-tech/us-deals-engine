"""Geração de copy em inglês americano via Gemini (saída JSON estrita)."""
import json
import re
import time

from google import genai
from google.genai import types

import database as db
from config import GEMINI_API_KEY, GEMINI_MODEL, MAX_ENRICH_PER_RUN

CATEGORIES = ["Tech", "Home", "Kitchen", "Health & Beauty", "Outdoors", "Toys & Games",
              "Fashion", "Tools", "Automotive", "Pets", "Office", "Other"]
PRICE_RE = re.compile(r"(?:US)?\$\s?\d[\d,]*(?:\.\d{1,2})?|\b\d[\d,]*(?:\.\d{1,2})?\s?(?:dollars|bucks|USD)\b", re.I)

SCHEMA = {
    "type": "object",
    "properties": {
        "en_title": {"type": "string"},
        "category": {"type": "string", "enum": CATEGORIES},
        "bullets": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 3},
        "short_script": {"type": "string"},
        "pin_title": {"type": "string"},
        "pin_desc": {"type": "string"},
        "social_post": {"type": "string"},
        "stock_query": {"type": "string"},
    },
    "required": ["en_title", "category", "bullets", "short_script", "pin_title", "pin_desc", "social_post",
                 "stock_query"],
}

PROMPT = """You are a US deals copywriter. Write natural, conversational American English. Be accurate:
only use facts present in the input; never invent specs, ratings or discounts.

INPUT
Raw title: {title}
Raw summary: {summary}

OUTPUT (JSON only):
- en_title: clean product title, max 70 characters.
- category: one of {cats}.
- bullets: exactly 3 short benefit bullets.
- short_script: 18-second YouTube Shorts voiceover: a hook (first 2s), one key benefit, then a CTA like
  "Link in bio to check today's price #ad".
- pin_title: Pinterest title, max 100 characters.
- pin_desc: Pinterest description, 150-400 characters, ending with "#ad".
- social_post: max 240 characters, must include "#AmazonFinds #ad".
- stock_query: 2-4 generic English words to search free stock footage that shows this TYPE of product or the
  scene where it is used (e.g. "car fuel cap", "dog eating food", "kids building blocks"). No brand names,
  no model numbers, no people's names.

MANDATORY RULE: NEVER include a fixed dollar price or amount (e.g. "$19.99", "20 dollars") in short_script
or pin_desc. Prices change; say "check today's price" instead. Do not claim "lowest price ever".
"""

_client = None


def client():
    global _client
    if _client is None:
        if not GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY ausente no .env")
        _client = genai.Client(api_key=GEMINI_API_KEY, http_options=types.HttpOptions(timeout=90_000))
    return _client


def _strip_prices(text):
    return re.sub(r"\s{2,}", " ", PRICE_RE.sub("today's price", text)).strip()


def _ensure_tags(text, tags, limit=None):
    for t in tags:
        if t.lower() not in text.lower():
            text = f"{text} {t}"
    if limit and len(text) > limit:
        suffix = " " + " ".join(tags)
        body = text
        for t in tags:
            body = re.sub(re.escape(t), "", body, flags=re.I)
        text = body.strip()[: limit - len(suffix) - 1].rstrip() + "…" + suffix
    return text


def sanitize(d):
    d["en_title"] = d["en_title"].strip()[:70]
    d["category"] = d["category"] if d["category"] in CATEGORIES else "Other"
    d["bullets"] = [b.strip() for b in d["bullets"]][:3]
    while len(d["bullets"]) < 3:
        d["bullets"].append("Check current price and reviews on Amazon")
    d["short_script"] = _ensure_tags(_strip_prices(d["short_script"]), ["#ad"])
    d["pin_desc"] = _ensure_tags(_strip_prices(d["pin_desc"]), ["#ad"], 500)
    d["pin_title"] = d["pin_title"].strip()[:100]
    d["social_post"] = _ensure_tags(d["social_post"].strip(), ["#AmazonFinds", "#ad"], 240)
    return d


_models = None


def candidate_models():
    """Modelo configurado primeiro; depois outros modelos Flash disponíveis para a chave."""
    global _models
    if _models is None:
        _models = [GEMINI_MODEL]
        try:
            for m in client().models.list():
                name = (m.name or "").removeprefix("models/")
                actions = getattr(m, "supported_actions", None) or []
                if "flash" in name and "generateContent" in actions and not any(
                        k in name for k in ("image", "tts", "audio", "live", "embedding")) and name not in _models:
                    _models.append(name)
        except Exception as e:
            print(f"[enrich] não foi possível listar modelos: {str(e)[:120]}")
        print(f"[enrich] modelos candidatos: {_models[:6]}")
    return _models[:6]


def write(title, summary):
    last = None
    for model in candidate_models():
        try:
            resp = client().models.generate_content(
                model=model,
                contents=PROMPT.format(title=title, summary=summary or "(none)", cats=", ".join(CATEGORIES)),
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=SCHEMA,
                    temperature=0.7,
                ),
            )
            return sanitize(json.loads(resp.text))
        except (json.JSONDecodeError, KeyError, TypeError):
            raise
        except Exception as e:
            last = e
            msg = str(e)
            if any(k in msg for k in ("503", "504", "UNAVAILABLE", "DEADLINE", "404", "NOT_FOUND", "429", "RESOURCE_EXHAUSTED")):
                print(f"[enrich] {model} indisponível ({msg[:60]}), tentando próximo modelo")
                continue
            raise
    raise last


def _is_fatal(err):
    """Erros que não melhoram tentando o próximo item (chave, modelo, cota)."""
    msg = str(err)
    return any(k in msg for k in ("401", "403", "PERMISSION_DENIED", "API_KEY_INVALID"))


def enrich(limit=MAX_ENRICH_PER_RUN):
    db.init_db()
    done = 0
    for deal in db.pending_enrichment(limit):
        for attempt in range(2):
            try:
                db.save_enrichment(deal["asin"], write(deal["raw_title"], deal["raw_summary"]))
                done += 1
                break
            except (json.JSONDecodeError, KeyError, TypeError) as e:
                print(f"[enrich] {deal['asin']}: JSON inválido ({e})")
                db.mark_error(deal["asin"])
                break
            except Exception as e:
                print(f"[enrich] {deal['asin']} tentativa {attempt + 1}: {str(e)[:200]}")
                if _is_fatal(e):
                    print(f"[enrich] {done} deals enriquecidos (interrompido)")
                    return done
                time.sleep(5)
        time.sleep(1)
    print(f"[enrich] {done} deals enriquecidos")
    return done


if __name__ == "__main__":
    enrich()

"""Gera YouTube Shorts (1080x1920 MP4) e Pins (1000x1500 PNG) a partir de queue/shorts_queue.json.

- Narração: edge-tts, teste A/B fixo por oferta (#N par = GuyNeural, ímpar = JennyNeural), roteiro de ~15 s
  montado aqui: gancho (nome curto) → 1 benefício → "Prices can change anytime" → "Find #N … link in bio".
- Quadro 0 já mostra o nome curto do produto e o número #N; faixa fixa "#N • LINK IN BIO" + site o vídeo todo;
  chamada final grande e pulsante.
- Sem imagens raspadas da Amazon e sem preço em dólar (preço/foto só via API oficial da Amazon).
- Saída: output/shorts/{asin}.mp4, output/pins/{asin}.png e output/manifest.json (metadados para upload).
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import curation
from config import BASE_DIR, BRAND_NAME, QUEUE_FILE, SITE_URL

VOICES = ("en-US-GuyNeural", "en-US-JennyNeural")   # A/B fixo por oferta: n par = Guy, ímpar = Jenny
TTS_RATE = "+6%"
RENDER_VERSION = 3          # renders antigos (sem a chamada "Tap link below") são refeitos e não são publicados
HOOK_SECONDS = 1.4
OUT_DIR = BASE_DIR / "output"
SHORTS_DIR = OUT_DIR / "shorts"
PINS_DIR = OUT_DIR / "pins"
MANIFEST = OUT_DIR / "manifest.json"
PUBLISHED = BASE_DIR / "data" / "published.json"   # ASINs já postados (YouTube/Pinterest): nunca renderizar de novo

W, H = 1080, 1920
PIN_W, PIN_H = 1000, 1500
BG = (15, 23, 42)
PANEL = (30, 41, 59)
AMBER = (251, 191, 36)
WHITE = (248, 250, 252)
GREY = (148, 163, 184)
CTA_SECONDS = 3.0
SITE_SHORT = SITE_URL.replace("https://", "").replace("http://", "")
PRICE_RE = re.compile(r"(?:US)?\$\s?\d[\d,]*(?:\.\d{1,2})?|\b\d[\d,]*(?:\.\d{1,2})?\s?(?:dollars|bucks|USD)\b", re.I)


# ---------------------------------------------------------------- utilidades
def font(size, bold=True):
    names = (["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if bold
             else ["arial.ttf", "Arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"])
    dirs = [Path("C:/Windows/Fonts"), Path("/usr/share/fonts"), Path("/Library/Fonts"), Path("/System/Library/Fonts")]
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
        for d in dirs:
            hits = list(d.rglob(n)) if d.exists() else []
            if hits:
                return ImageFont.truetype(str(hits[0]), size)
    return ImageFont.load_default(size=size)


def ffmpeg_exe():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        sys.exit("ffmpeg não encontrado: instale ffmpeg ou `pip install imageio-ffmpeg`")


def media_duration(path):
    r = subprocess.run([ffmpeg_exe(), "-i", str(path)], capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", r.stderr)
    if not m:
        raise RuntimeError(f"não foi possível ler a duração de {path}")
    h, mnt, s = m.groups()
    return int(h) * 3600 + int(mnt) * 60 + float(s)


def wrap_lines(draw, text, fnt, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if draw.textlength(test, font=fnt) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_block(draw, text, fnt, y, max_w, fill, cx, line_gap=1.18, max_lines=None):
    lines = wrap_lines(draw, text, fnt, max_w)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".,;: ") + "…"
    lh = int(fnt.size * line_gap)
    for i, ln in enumerate(lines):
        draw.text((cx, y + i * lh), ln, font=fnt, fill=fill, anchor="ma")
    return y + len(lines) * lh


def logo_badge(draw, cx, cy, r):
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=AMBER)
    w, h = r * 1.1, r * 0.75
    x0, y0 = cx - w / 2, cy - h / 2
    draw.polygon([(x0 + h * 0.35, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0 + h * 0.35, y0 + h), (x0, cy)], fill=BG)
    draw.ellipse([x0 + h * 0.25, cy - r * 0.07, x0 + h * 0.25 + r * 0.14, cy + r * 0.07], fill=AMBER)
    draw.line([(cx - r * 0.08, cy + r * 0.02), (cx + r * 0.08, cy + r * 0.17), (cx + r * 0.38, cy - r * 0.18)],
              fill=AMBER, width=max(3, int(r * 0.1)), joint="curve")


def clean_narration(text):
    text = PRICE_RE.sub("today's price", text or "")
    text = re.sub(r"#\w+", "", text)                      # hashtags não são lidas
    text = re.sub(r"\blink (?:in (?:bio|description)|below)\b", "link in our channel profile", text, flags=re.I)
    return re.sub(r"\s{2,}", " ", text).strip()


# ---------------------------------------------------------------- dados da fila
def queue_items():
    if not QUEUE_FILE.exists():
        sys.exit(f"{QUEUE_FILE} não existe; rode --publish antes")
    data = json.loads(QUEUE_FILE.read_text(encoding="utf-8"))
    out = []
    for it in data:
        yt = it.get("youtube_short", {})
        pin = it.get("pinterest", {})
        out.append({
            "asin": it["asin"],
            "publish_at_us_iso": it.get("publish_at_us_iso") or it.get("scheduled_us_iso"),
            "title": (yt.get("title") or it.get("youtube_title") or "").replace(" #shorts #ad", "").strip(),
            "script": yt.get("script") or it.get("short_script") or "",
            "category": it.get("category") or "",
            "bullets": it.get("bullets") or [],
            "pinterest_title": pin.get("title") or it.get("pinterest_title") or "",
            "pinterest_desc": pin.get("description") or it.get("pinterest_desc") or "",
        })
    return out


def enrich_from_db(items):
    """Categoria e bullets vêm do banco (a fila não os guarda)."""
    try:
        import database as db
        by_asin = {d["asin"]: d for d in db.ready_deals(limit=5000)}
    except Exception:
        return items
    for it in items:
        d = by_asin.get(it["asin"])
        if d:
            it["category"] = it["category"] or d.get("category") or ""
            it["bullets"] = it["bullets"] or d.get("bullets") or []
            it["title"] = d.get("en_title") or it["title"]
            it["stock_query"] = d.get("stock_query") or ""
            it["n"] = d.get("id")
    return items


def prepare(it):
    """Campos derivados do formato atual: #N, nome curto, voz A/B e roteiro."""
    it["short"] = short_name(it["title"]) or it["title"][:40]
    it["voice"] = voice_for(it["n"])
    it["script"] = build_script(it)
    return it


# ---------------------------------------------------------------- TTS
def voice_for(n):
    return VOICES[int(n) % 2]


async def _tts(text, mp3_path, voice):
    import edge_tts
    try:
        comm = edge_tts.Communicate(text, voice, rate=TTS_RATE, boundary="WordBoundary")
    except TypeError:                                     # versões antigas não têm `boundary`
        comm = edge_tts.Communicate(text, voice, rate=TTS_RATE)
    words = []
    with open(mp3_path, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append((chunk["offset"] / 1e7, chunk["duration"] / 1e7, chunk["text"]))
    return words


def synthesize(text, mp3_path, voice):
    if os.getenv("TTS_OFFLINE") == "1":                    # só para teste local: áudio mudo com tempos estimados
        toks = text.split()
        step = 0.38
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "anullsrc=r=24000:cl=mono", "-t", f"{len(toks) * step + 0.3:.2f}", str(mp3_path)], check=True)
        return [(0.15 + i * step, step, w) for i, w in enumerate(toks)]
    return asyncio.run(_tts(text, mp3_path, voice))


# ---------------------------------------------------------------- roteiro
_CUT_RE = re.compile(r"\s+(?:[-–—|(:,/]|with\b|for\b|w/)\s*", re.I)


def short_name(title, max_words=6):
    """Nome curto do produto para gancho/capa: 1º trecho do título, no máximo 6 palavras."""
    t = re.sub(r"\s+", " ", (title or "").replace(",", " ,")).strip()
    head = _CUT_RE.split(t, maxsplit=1)[0].strip(" ,.-") or t
    words = head.split()
    return " ".join(words[:max_words]).strip(" ,.-")


def benefit_sentence(item, max_words=12):
    for b in item.get("bullets") or []:
        b = re.sub(r"\s+", " ", PRICE_RE.sub("", b)).strip(" .;:-")
        if len(b.split()) >= 3:
            words = b.split()[:max_words]
            return " ".join(words).rstrip(",;:") + "."
    return "A smart pick a lot of shoppers are grabbing right now."


def build_script(item):
    """Roteiro de ~15 s: gancho → benefício → aviso de preço → onde achar (#N)."""
    n = item["n"]
    h = curation.hook()                                    # gancho sazonal ("Last-minute gift idea!")
    return (f"{h + ' ' if h else ''}{item['short']}. {benefit_sentence(item)} "
            f"Prices can change anytime, so check today's price on Amazon. "
            f"Find number {n} on our deals page. Link in bio.")


def caption_chunks(words, text, total, per=3):
    """Agrupa palavras em legendas de ~3 palavras. Sem marcas de tempo, distribui pelo tempo total."""
    if words:
        chunks = []
        for i in range(0, len(words), per):
            grp = words[i:i + per]
            start = grp[0][0]
            end = words[i + per][0] if i + per < len(words) else total
            chunks.append((start, max(end, start + 0.2), " ".join(w[2] for w in grp)))
        return chunks
    toks = text.split()
    groups = [" ".join(toks[i:i + per]) for i in range(0, len(toks), per)] or [text]
    step = total / len(groups)
    return [(i * step, (i + 1) * step, g) for i, g in enumerate(groups)]


# ---------------------------------------------------------------- fundo (Pexels)
BG_DIR = OUT_DIR / "bg"
PEXELS_QUERIES = {
    "Tech": "minimal desk setup interior", "Home": "empty living room interior", "Kitchen": "empty modern kitchen interior",
    "Health & Beauty": "bathroom interior minimal", "Outdoors": "forest trail landscape", "Toys & Games": "colorful toys closeup",
    "Fashion": "clothing rack boutique interior", "Tools": "workbench tools closeup", "Automotive": "highway driving landscape",
    "Pets": "dog sleeping home", "Office": "home office interior empty", "Other": "abstract bokeh lights",
}


_STOP = {"with", "and", "for", "the", "of", "in", "on", "to", "a", "an", "set", "pack", "count", "inch", "oz",
         "large", "small", "medium", "black", "white", "new", "edition", "vol", "volume", "by", "from"}


def _ok_image(path):
    """Descarta foto baixada corrompida (ex.: página de erro salva como .jpg), que travava o ffmpeg."""
    try:
        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:
        path.unlink(missing_ok=True)
        print(f"[render] foto de fundo inválida descartada: {path.name}")
        return False


def product_query(item):
    """Busca de fundo específica do produto: a do Gemini (stock_query) ou, sem ela, as últimas palavras
    relevantes do título (onde costuma ficar o tipo de produto: '... Locking Gas Cap')."""
    q = (item.get("stock_query") or "").strip()
    if q:
        return q
    words = [w for w in re.findall(r"[A-Za-z]+", item.get("title") or "")
             if len(w) > 2 and w.lower() not in _STOP]
    return " ".join(words[-3:]).lower()


def _queries(category, product_q):
    cat_q = PEXELS_QUERIES.get(category or "Other", PEXELS_QUERIES["Other"])
    return [q for q in dict.fromkeys([product_q, cat_q]) if q]


def pexels_background(category, seed, product_q=""):
    """Baixa (com cache) um vídeo vertical do Pexels para a categoria; cai para foto se não houver vídeo.
    Retorna (caminho, 'video'|'photo', crédito) ou (None, None, None) sem PEXELS_API_KEY ou em erro."""
    key = os.getenv("PEXELS_API_KEY")
    if not key:
        return None, None, None
    import requests
    BG_DIR.mkdir(parents=True, exist_ok=True)
    h = {"Authorization": key}
    for query in _queries(category, product_q):
        res = _pexels_query(requests, h, query, seed)
        if res[0]:
            return res
    return None, None, None


def _pexels_query(requests, h, query, seed):
    try:
        r = requests.get("https://api.pexels.com/videos/search", headers=h, timeout=30,
                         params={"query": query, "orientation": "portrait", "size": "medium", "per_page": 15})
        r.raise_for_status()
        vids = [v for v in r.json().get("videos", []) if 8 <= v.get("duration", 0) <= 60]
        if vids:
            v = vids[seed % len(vids)]
            files = [f for f in v["video_files"] if f.get("height") and f.get("width")
                     and f["height"] > f["width"] and 1280 <= f["height"] <= 2160 and f.get("file_type") == "video/mp4"]
            if files:
                f = min(files, key=lambda x: abs(x["height"] - 1920))
                path = BG_DIR / f"v{v['id']}.mp4"
                if not path.exists():
                    path.write_bytes(requests.get(f["link"], timeout=120).content)
                return path, "video", f"Background video by {v.get('user', {}).get('name', 'a Pexels creator')} on Pexels ({v.get('url', 'https://www.pexels.com')})"
        r = requests.get("https://api.pexels.com/v1/search", headers=h, timeout=30,
                         params={"query": query, "orientation": "portrait", "per_page": 15})
        r.raise_for_status()
        photos = r.json().get("photos", [])
        if photos:
            ph = photos[seed % len(photos)]
            path = BG_DIR / f"p{ph['id']}.jpg"
            if not path.exists():
                path.write_bytes(requests.get(ph["src"]["portrait"], timeout=60).content)
            if not _ok_image(path):
                return None, None, None
            return path, "photo", f"Background photo by {ph.get('photographer', 'a Pexels creator')} on Pexels ({ph.get('url', 'https://www.pexels.com')})"
    except Exception as e:
        print(f"[render] Pexels indisponível ({str(e)[:80]}); usando fundo sólido")
    return None, None, None


def pixabay_background(category, seed, product_q=""):
    """Fundo via Pixabay (licença livre, sem atribuição obrigatória). Env: PIXABAY_API_KEY."""
    key = os.getenv("PIXABAY_API_KEY")
    if not key:
        return None, None, None
    import requests
    BG_DIR.mkdir(parents=True, exist_ok=True)
    for query in _queries(category, product_q):
        res = _pixabay_query(requests, key, query, seed)
        if res[0]:
            print(f"[render] fundo Pixabay para '{query}'")
            return res
    return None, None, None


def _pixabay_query(requests, key, query, seed):
    try:
        r = requests.get("https://pixabay.com/api/videos/", timeout=30,
                         params={"key": key, "q": query, "per_page": 20, "safesearch": "true"})
        r.raise_for_status()
        hits = [h for h in r.json().get("hits", []) if 8 <= h.get("duration", 0) <= 60]
        if hits:
            v = hits[seed % len(hits)]
            # menor variante que ainda cubra 1080p; arquivos grandes estouram o limite de 100 MB do GitHub
            variants = [v["videos"].get(k) or {} for k in ("medium", "small", "large")]
            vf = next((x for x in variants if x.get("url") and (x.get("size") or 0) <= 40_000_000), None)
            if vf:
                path = BG_DIR / f"x{v['id']}.mp4"
                if not path.exists():
                    path.write_bytes(requests.get(vf["url"], timeout=120).content)
                if path.stat().st_size <= 40_000_000:
                    return path, "video", f"Background video by {v.get('user', 'a Pixabay creator')} on Pixabay"
                path.unlink(missing_ok=True)
        r = requests.get("https://pixabay.com/api/", timeout=30,
                         params={"key": key, "q": query, "orientation": "vertical", "image_type": "photo",
                                 "per_page": 20, "safesearch": "true"})
        r.raise_for_status()
        hits = r.json().get("hits", [])
        if hits:
            ph = hits[seed % len(hits)]
            path = BG_DIR / f"y{ph['id']}.jpg"
            if not path.exists():
                path.write_bytes(requests.get(ph["largeImageURL"], timeout=60).content)
            if not _ok_image(path):
                return None, None, None
            return path, "photo", f"Background photo by {ph.get('user', 'a Pixabay creator')} on Pixabay"
    except Exception as e:
        print(f"[render] Pixabay indisponível ({str(e)[:80]}); usando fundo sólido")
    return None, None, None


BRAND_KIT_DIR = BASE_DIR / "brand_kit"
_BRAND_KIT_MAP = {
    "Tech": "bg_tech.jpg",
    "Electronics": "bg_tech.jpg",
    "Office": "bg_tech.jpg",
    "Home": "bg_home_kitchen.jpg",
    "Kitchen": "bg_home_kitchen.jpg",
    "Tools": "bg_home_kitchen.jpg",
    "Health & Beauty": "bg_beauty.jpg",
    "Fashion": "bg_beauty.jpg",
    "Baby": "bg_beauty.jpg",
}


def brand_kit_background(category):
    """Fundo ilustrativo 9:16 do brand_kit/ (gerado com Nano Banana, custo zero no Actions)."""
    fname = _BRAND_KIT_MAP.get(category or "", "bg_deals_gifts.jpg")
    path = BRAND_KIT_DIR / fname
    if path.exists() and path.stat().st_size > 10_000:
        return path, "photo", "Illustrative studio background"
    return None, None, None


def stock_background(category, seed, product_q=""):
    bk = brand_kit_background(category)
    if bk[0]:
        return bk
    for fn in (pexels_background, pixabay_background):
        res = fn(category, seed, product_q)
        if res[0]:
            return res
    return None, None, None


# ---------------------------------------------------------------- camadas do Short (RGBA sobre o fundo)
SHADE = (0, 0, 0, 165)


def fit_font(draw, text, max_w, start, minimum, max_lines=2):
    """Maior fonte (de start até minimum) em que o texto cabe em max_lines linhas."""
    size = start
    while size > minimum:
        f = font(size)
        if len(wrap_lines(draw, text, f, max_w)) <= max_lines:
            return f
        size -= 6
    return font(minimum)


def link_band(d, item):
    """Faixa fixa do vídeo inteiro: '#N • LINK IN BIO' + endereço do site + aviso #ad."""
    d.rounded_rectangle([50, 1585, W - 50, 1800], radius=44, fill=AMBER + (255,))
    d.text((W / 2, 1608), f"#{item['n']} • LINK IN BIO", font=font(78), fill=BG, anchor="ma")
    d.text((W / 2, 1712), SITE_SHORT, font=font(34), fill=BG, anchor="ma")
    d.text((W / 2, 1832), "#ad · Amazon affiliate · Illustrative background", font=font(28, False),
           fill=(235, 238, 245, 220), anchor="ma")


def short_base(item, with_bg):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0) if with_bg else BG + (255,))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 170], fill=(0, 0, 0, 140))
    logo_badge(d, 105, 85, 48)
    d.text((175, 58), BRAND_NAME, font=font(42), fill=WHITE)
    d.text((W - 40, 62), f"#{item['n']}", font=font(46), fill=AMBER, anchor="ra")
    top = 230
    if item["category"]:
        cat = item["category"].upper()
        f = font(34)
        tw = d.textlength(cat, font=f)
        d.rounded_rectangle([W / 2 - tw / 2 - 30, top, W / 2 + tw / 2 + 30, top + 70], radius=35, fill=(15, 23, 42, 220))
        d.text((W / 2, top + 14), cat, font=f, fill=AMBER, anchor="ma")
        top += 105
    f_title = fit_font(d, item["short"], W - 160, 80, 52)
    lines = wrap_lines(d, item["short"], f_title, W - 160)[:2]
    lh = int(f_title.size * 1.15)
    d.rounded_rectangle([50, top - 25, W - 50, top + len(lines) * lh + 20], radius=36, fill=SHADE)
    for i, ln in enumerate(lines):
        d.text((W / 2, top + i * lh), ln, font=f_title, fill=WHITE, anchor="ma")
    link_band(d, item)
    return img


def hook_frame(base, item):
    """Quadro 0 (capa): '#N' enorme + nome curto, legível já no primeiro segundo."""
    img = base.copy()
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([70, 640, W - 70, 1470], radius=56, fill=(0, 0, 0, 215))
    d.text((W / 2, 690), "TODAY'S AMAZON FIND", font=font(46), fill=GREY, anchor="ma")
    d.text((W / 2, 770), f"#{item['n']}", font=font(230), fill=AMBER, anchor="ma",
           stroke_width=6, stroke_fill=(0, 0, 0))
    f = fit_font(d, item["short"].upper(), W - 220, 92, 56, max_lines=3)
    y = 1070
    for ln in wrap_lines(d, item["short"].upper(), f, W - 220)[:3]:
        d.text((W / 2, y), ln, font=f, fill=WHITE, anchor="ma")
        y += int(f.size * 1.15)
    return img


def caption_frame(base, text):
    img = base.copy()
    d = ImageDraw.Draw(img)
    f = font(96)
    lines = wrap_lines(d, text.upper(), f, W - 160)
    lh = int(f.size * 1.15)
    y0 = 1080 - (len(lines) * lh) // 2
    pad = 36
    box_w = max(d.textlength(ln, font=f) for ln in lines) + pad * 2
    d.rounded_rectangle([W / 2 - box_w / 2, y0 - pad, W / 2 + box_w / 2, y0 + len(lines) * lh + pad - 18],
                        radius=30, fill=(0, 0, 0, 235))
    for i, ln in enumerate(lines):
        d.text((W / 2, y0 + i * lh), ln, font=f, fill=AMBER if i == 0 else WHITE, anchor="ma",
               stroke_width=4, stroke_fill=(0, 0, 0))
    return img


CTA_FRAMES = 24
TAP_TEXT = "Tap link below for deal ↓"


def pulse_scales(n=CTA_FRAMES, cycles=3, amp=0.10):
    import math
    return [1 + amp * math.sin(2 * math.pi * cycles * i / n) for i in range(n)]


def _cta_background():
    mascot = BRAND_KIT_DIR / "mascot_intro.jpg"
    if mascot.exists():
        img = Image.open(mascot).convert("RGBA").resize((W, H), Image.Resampling.LANCZOS)
        shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shade)
        sd.rectangle([0, 0, W, H], fill=(10, 15, 28, 95))
        sd.rectangle([0, 760, W, H], fill=(10, 15, 28, 190))
        return Image.alpha_composite(img, shade)
    img = Image.new("RGBA", (W, H), BG + (255,))
    logo_badge(ImageDraw.Draw(img), W // 2, 520, 170)
    return img


_CTA_BG = None


def tap_link_pill(d):
    """Chamada discreta no canto inferior esquerdo, ~20% acima da borda (fora da interface do player de Shorts),
    apontando para o link de Vídeo relacionado."""
    f = font(44)
    x0, y1 = 50, int(H * 0.80)
    y0 = y1 - 84
    d.rounded_rectangle([x0, y0, x0 + d.textlength(TAP_TEXT, font=f) + 64, y1], radius=42,
                        fill=(0, 0, 0, 255), outline=AMBER, width=3)
    d.text((x0 + 32, (y0 + y1) / 2), TAP_TEXT, font=f, fill=WHITE, anchor="lm")


def cta_frame(item, scale=1.0):
    """Chamada final: '#N ON OUR DEALS PAGE' + 'LINK IN BIO' num botão que pulsa (scale varia por quadro)."""
    global _CTA_BG
    if _CTA_BG is None:
        _CTA_BG = _cta_background()
    img = _CTA_BG.copy()
    d = ImageDraw.Draw(img)
    d.text((W / 2, 740), f"#{item['n']} ON OUR", font=font(96), fill=WHITE, anchor="ma",
           stroke_width=4, stroke_fill=(0, 0, 0))
    d.text((W / 2, 855), "DEALS PAGE", font=font(96), fill=AMBER, anchor="ma",
           stroke_width=4, stroke_fill=(0, 0, 0))
    bw, bh = 860 * scale, 230 * scale
    cy = 1130
    d.rounded_rectangle([W / 2 - bw / 2, cy - bh / 2, W / 2 + bw / 2, cy + bh / 2], radius=int(60 * scale), fill=AMBER)
    d.text((W / 2, cy - 78 * scale), "LINK IN BIO", font=font(int(96 * scale)), fill=BG, anchor="ma")
    d.text((W / 2, cy + 40 * scale), SITE_SHORT, font=font(int(34 * scale)), fill=BG, anchor="ma")
    d.text((W / 2, 1278), "Prices can change anytime · check Amazon", font=font(36, False), fill=WHITE, anchor="ma")
    d.text((W / 2, 1336), "#ad · As an Amazon Associate", font=font(32, False), fill=GREY, anchor="ma")
    d.text((W / 2, 1380), "I earn from qualifying purchases.", font=font(32, False), fill=GREY, anchor="ma")
    tap_link_pill(d)
    return img


def render_short(item, dest):
    narration = item["script"]
    if not narration:
        raise ValueError("roteiro vazio")
    ff = ffmpeg_exe()
    bg_path, bg_kind, item["bg_credit"] = stock_background(
        item.get("category"), sum(map(ord, item["asin"])), product_query(item))
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        mp3 = tmp / "voice.mp3"
        words = synthesize(narration, mp3, item["voice"])
        voice_len = media_duration(mp3)
        chunks = caption_chunks(words, narration, voice_len)
        base = short_base(item, bool(bg_path))
        listing = []
        hook = tmp / "hook.png"
        hook_frame(base, item).save(hook)
        listing.append((hook, HOOK_SECONDS))              # quadro 0: nome curto + #N (o gancho falado é o mesmo nome)
        t = HOOK_SECONDS
        for i, (start, end, text) in enumerate(chunks):
            if end <= t:
                continue
            start = max(start, t)
            if start > t + 0.05:                           # pausa antes da fala: frame sem legenda
                p = tmp / f"gap{i:03d}.png"
                base.save(p)
                listing.append((p, start - t))
                t = start
            p = tmp / f"cap{i:03d}.png"
            caption_frame(base, text).save(p)
            listing.append((p, end - t))
            t = end
        for j, scale in enumerate(pulse_scales()):
            p = tmp / f"cta{j:02d}.png"
            cta_frame(item, scale).save(p)
            listing.append((p, CTA_SECONDS / CTA_FRAMES))
        concat = tmp / "frames.txt"
        lines = []
        for p, dur in listing:
            lines += [f"file '{p.as_posix()}'", f"duration {max(dur, 0.04):.3f}"]
        lines.append(f"file '{listing[-1][0].as_posix()}'")
        concat.write_text("\n".join(lines), encoding="utf-8")
        total = t + CTA_SECONDS
        dest.parent.mkdir(parents=True, exist_ok=True)
        overlay = ["-f", "concat", "-safe", "0", "-i", str(concat)]
        common = ["-t", f"{total:.2f}", "-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                  "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(dest)]
        if bg_path:
            if bg_kind == "video":
                bg_in = ["-stream_loop", "-1", "-i", str(bg_path)]
                bg_f = f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30"
            else:
                bg_in = ["-loop", "1", "-framerate", "30", "-i", str(bg_path)]
                bg_f = (f"[0:v]scale={int(W * 1.15)}:{int(H * 1.15)}:force_original_aspect_ratio=increase,"
                        f"crop={W}:{H}:x='(in_w-{W})*t/{total:.2f}':y='(in_h-{H})/2',fps=30")
            graph = (f"{bg_f},eq=brightness=-0.12:saturation=0.9,setsar=1[bg];"
                     f"[1:v]format=rgba,fps=30,tpad=stop_mode=clone:stop_duration=4[ov];"
                     f"[bg][ov]overlay=0:0:format=auto,format=yuv420p[v];[2:a]apad[a]")
            cmd = [ff, "-y", "-loglevel", "error", *bg_in, *overlay, "-i", str(mp3),
                   "-filter_complex", graph, "-map", "[v]", "-map", "[a]", *common]
        else:
            cmd = [ff, "-y", "-loglevel", "error", *overlay, "-i", str(mp3), "-filter_complex",
                   "[0:v]fps=30,tpad=stop_mode=clone:stop_duration=4,format=yuv420p[v];[1:a]apad[a]",
                   "-map", "[v]", "-map", "[a]", *common]
        subprocess.run(cmd, check=True, timeout=300)  # nunca deixar um item travar o ciclo
    return total


# ---------------------------------------------------------------- Pin
def render_pin(item, dest):
    bk_path, _, _ = brand_kit_background(item.get("category"))
    if bk_path and bk_path.exists():
        from PIL import ImageOps
        base = ImageOps.fit(Image.open(bk_path).convert("RGBA"), (PIN_W, PIN_H), method=Image.Resampling.LANCZOS)
        overlay = Image.new("RGBA", (PIN_W, PIN_H), (10, 15, 28, 165))
        img = Image.alpha_composite(base, overlay).convert("RGB")
    else:
        img = Image.new("RGB", (PIN_W, PIN_H), BG)
    d = ImageDraw.Draw(img)
    cx = PIN_W / 2
    logo_badge(d, 110, 110, 50)
    d.text((180, 84), BRAND_NAME, font=font(40), fill=WHITE)
    if item["category"]:
        cat = item["category"].upper()
        f = font(30)
        tw = d.textlength(cat, font=f)
        d.rounded_rectangle([cx - tw / 2 - 26, 230, cx + tw / 2 + 26, 292], radius=31, fill=PANEL)
        d.text((cx, 243), cat, font=f, fill=AMBER, anchor="ma")
    y = draw_block(d, item["pinterest_title"] or item["title"], font(64), 340, PIN_W - 120, WHITE, cx,
                   max_lines=4)
    y += 50
    fb = font(36, False)
    for b in item["bullets"][:3]:
        lines = wrap_lines(d, b, fb, PIN_W - 200)[:3]
        d.ellipse([90, y + 12, 112, y + 34], fill=AMBER)
        for ln in lines:
            d.text((135, y), ln, font=fb, fill=WHITE)
            y += int(fb.size * 1.3)
        y += 26
    d.rectangle([0, PIN_H - 190, PIN_W, PIN_H], fill=AMBER)
    d.text((cx, PIN_H - 172), f"Find #{item['n']} at", font=font(40), fill=BG, anchor="ma")
    d.text((cx, PIN_H - 112), SITE_SHORT, font=font(36), fill=BG, anchor="ma")
    d.text((cx, PIN_H - 58), "#ad · Amazon affiliate link", font=font(28, False), fill=BG, anchor="ma")
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, optimize=True)


# ---------------------------------------------------------------- orquestração
def youtube_title(item):
    return f"{curation.title_prefix()}{item['short']} · Deal #{item['n']} #shorts #ad"[:100]


def youtube_description(item):
    return (f"Find #{item['n']} on our deals page (link in bio): {SITE_URL}/?n={item['n']}\n\n"
            f"{item['title']}\n{benefit_sentence(item)} Prices can change anytime; check today's price on Amazon.\n\n"
            f"#ad #AmazonFinds #shorts {curation.season_tags()}\n"
            "As an Amazon Associate I earn from qualifying purchases. Prices and availability change; "
            "check the current price on Amazon.")


def render(limit=3):
    items = enrich_from_db(queue_items())
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    published = set(json.loads(PUBLISHED.read_text(encoding="utf-8"))) if PUBLISHED.exists() else set()
    items = [prepare(it) for it in items
             if it["asin"] not in published and it.get("n") and not curation.excluded(it)]

    def current(it):
        return (manifest.get(it["asin"], {}).get("v", 1) >= RENDER_VERSION
                and (SHORTS_DIR / f"{it['asin']}.mp4").exists() and (PINS_DIR / f"{it['asin']}.png").exists())

    todo = [it for it in items if not current(it)][:limit]
    done = 0
    for it in todo:
        mp4 = SHORTS_DIR / f"{it['asin']}.mp4"
        png = PINS_DIR / f"{it['asin']}.png"
        mp4.unlink(missing_ok=True)                      # render antigo (sem #N) é refeito
        png.unlink(missing_ok=True)
        try:
            render_pin(it, png)
            secs = render_short(it, mp4)
        except Exception as e:
            print(f"[render] {it['asin']}: erro {str(e)[:200]}")
            continue
        manifest[it["asin"]] = {
            "v": RENDER_VERSION, "n": it["n"], "voice": it["voice"], "script": it["script"],
            "short": str(mp4.relative_to(BASE_DIR)), "pin": str(png.relative_to(BASE_DIR)),
            "seconds": round(secs, 1), "publish_at_us_iso": it["publish_at_us_iso"],
            "youtube_title": youtube_title(it),
            "youtube_description": youtube_description(it) + (f"\n{it['bg_credit']} (illustrative)." if it.get("bg_credit") else ""),
            "pinterest_title": f"#{it['n']} {it['pinterest_title'] or it['title']}"[:100],
            "pinterest_desc": it["pinterest_desc"],
            "link": f"{SITE_URL}/?asin={it['asin']}",
        }
        done += 1
        print(f"[render] {it['asin']} #{it['n']}: {mp4.name} ({secs:.1f}s, {it['voice']}) + {png.name}")
    OUT_DIR.mkdir(exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[render] {done} itens gerados em {OUT_DIR}")
    return done


if __name__ == "__main__":
    render(int(sys.argv[1]) if len(sys.argv) > 1 else 3)

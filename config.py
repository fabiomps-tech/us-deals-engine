"""Configuração central do us-deals-engine."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
QUEUE_DIR = BASE_DIR / "queue"
SITE_DIR = BASE_DIR / "site"
for _d in (DATA_DIR, QUEUE_DIR, SITE_DIR):
    _d.mkdir(exist_ok=True)

DB_PATH = DATA_DIR / "deals.db"
QUEUE_FILE = QUEUE_DIR / "shorts_queue.json"

AMAZON_TAG = os.getenv("AMAZON_TAG") or "dailysmar0dac-20"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
SITE_URL = (os.getenv("SITE_URL") or "https://fabiomps-tech.github.io/us-deals-engine").rstrip("/")
BRAND_NAME = os.getenv("BRAND_NAME", "Daily Smart Finds US")
# Código do GoatCounter (contador de visitas sem cookies). Vazio = sem contador no site.
GOATCOUNTER_CODE = (os.getenv("GOATCOUNTER_CODE") or "").strip()

US_TZ = "America/New_York"
PEAK_HOURS_US = [12, 18, 21]   # 3 Shorts/dia (horário de Nova York; no inverno = 14h, 20h e 23h de Brasília)

# Vídeo-hub 16:9 que deve ser o "Vídeo relacionado" dos Shorts (ID do YouTube). A API oficial não tem esse
# campo: o uploader registra a pendência no log e o vínculo é feito no YouTube Studio.
RELATED_VIDEO_ID = (os.getenv("RELATED_VIDEO_ID") or "").strip()

# Aviso obrigatório (Amazon Associates Operating Agreement + FTC 16 CFR Part 255)
AFFILIATE_DISCLOSURE = (
    "As an Amazon Associate I earn from qualifying purchases. "
    "This site contains affiliate links (#ad): if you buy through them, we may earn a commission "
    "at no extra cost to you. Prices and availability are accurate as of the time indicated and "
    "are subject to change; check the current price on Amazon before purchasing."
)

RSS_FEEDS = {
    "slickdeals_frontpage": "https://slickdeals.net/newsearch.php?mode=frontpage&searcharea=deals&searchin=first&rss=1",
    "slickdeals_amazon": "https://slickdeals.net/newsearch.php?q=amazon&searcharea=deals&searchin=first&rss=1",
}

HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; us-deals-engine/1.0)"}
HTTP_TIMEOUT = 15
MAX_ITEMS_PER_FEED = 40
MAX_ENRICH_PER_RUN = 12

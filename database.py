"""Camada SQLite (data/deals.db)."""
import json
import sqlite3
from datetime import datetime, timezone

from config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS deals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asin TEXT NOT NULL UNIQUE,
    source TEXT,
    raw_title TEXT,
    raw_summary TEXT,
    source_link TEXT,
    affiliate_url TEXT NOT NULL,
    en_title TEXT,
    category TEXT,
    bullets_json TEXT,
    short_script TEXT,
    pin_title TEXT,
    pin_desc TEXT,
    social_post TEXT,
    status TEXT NOT NULL DEFAULT 'new',      -- new | ready | error
    queued_short INTEGER NOT NULL DEFAULT 0,
    scheduled_us_iso TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_deals_status ON deals(status);
"""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect() as c:
        c.executescript(SCHEMA)
        cols = {r[1] for r in c.execute("PRAGMA table_info(deals)")}
        if "stock_query" not in cols:
            c.execute("ALTER TABLE deals ADD COLUMN stock_query TEXT")


def insert_raw(asin, source, raw_title, raw_summary, source_link, affiliate_url):
    """Insere deal novo; ignora ASIN já existente. Retorna True se inseriu."""
    with connect() as c:
        cur = c.execute(
            """INSERT OR IGNORE INTO deals
               (asin, source, raw_title, raw_summary, source_link, affiliate_url, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (asin, source, raw_title, raw_summary, source_link, affiliate_url, _now(), _now()),
        )
        return cur.rowcount == 1


def pending_enrichment(limit):
    with connect() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM deals WHERE status='new' ORDER BY created_at DESC LIMIT ?", (limit,))]


def save_enrichment(asin, data):
    with connect() as c:
        c.execute(
            """UPDATE deals SET en_title=?, category=?, bullets_json=?, short_script=?, pin_title=?,
               pin_desc=?, social_post=?, stock_query=?, status='ready', updated_at=? WHERE asin=?""",
            (data["en_title"], data["category"], json.dumps(data["bullets"], ensure_ascii=False),
             data["short_script"], data["pin_title"], data["pin_desc"], data["social_post"],
             data.get("stock_query"), _now(), asin),
        )


def mark_error(asin):
    with connect() as c:
        c.execute("UPDATE deals SET status='error', updated_at=? WHERE asin=?", (_now(), asin))


def _with_current_tag(r):
    """Sempre monta o link com a tag atual (troca de tag não exige reprocessar o banco)."""
    from config import AMAZON_TAG
    r["affiliate_url"] = f"https://www.amazon.com/dp/{r['asin']}?tag={AMAZON_TAG}"
    r["bullets"] = json.loads(r.get("bullets_json") or "[]")
    return r


def ready_deals(limit=200):
    with connect() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM deals WHERE status='ready' ORDER BY created_at DESC LIMIT ?", (limit,))]
    return [_with_current_tag(r) for r in rows]


def unqueued_ready():
    with connect() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM deals WHERE status='ready' AND queued_short=0 ORDER BY created_at ASC")]
    return [_with_current_tag(r) for r in rows]


def mark_queued(asin, scheduled_us_iso):
    with connect() as c:
        c.execute("UPDATE deals SET queued_short=1, scheduled_us_iso=?, updated_at=? WHERE asin=?",
                  (scheduled_us_iso, _now(), asin))


def latest_scheduled():
    with connect() as c:
        row = c.execute("SELECT MAX(scheduled_us_iso) AS m FROM deals WHERE queued_short=1").fetchone()
        return row["m"] if row else None

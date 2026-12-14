"""Agenda itens prontos nos horários nobres dos EUA e exporta queue/shorts_queue.json."""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import curation
import database as db
from config import AFFILIATE_DISCLOSURE, PEAK_HOURS_US, QUEUE_FILE, US_TZ

TZ = ZoneInfo(US_TZ)


def next_peak_slot(after):
    """Próximo horário nobre (America/New_York) estritamente após `after`."""
    after = after.astimezone(TZ)
    for day in range(0, 8):
        base = (after + timedelta(days=day)).date()
        for h in sorted(PEAK_HOURS_US):
            slot = datetime(base.year, base.month, base.day, h, 0, tzinfo=TZ)
            if slot > after:
                return slot
    raise RuntimeError("Nenhum horário nobre encontrado")


def publish():
    db.init_db()
    now = datetime.now(TZ)
    last = db.latest_scheduled()
    cursor = max(now, datetime.fromisoformat(last).astimezone(TZ)) if last else now
    for deal in db.unqueued_ready():
        if curation.excluded(deal):
            continue
        cursor = next_peak_slot(cursor)
        db.mark_queued(deal["asin"], cursor.isoformat())

    queue = []
    for d in db.ready_deals(limit=1000):
        if not d["queued_short"] or not d["scheduled_us_iso"] or curation.excluded(d):
            continue
        if datetime.fromisoformat(d["scheduled_us_iso"]) < now - timedelta(days=1):
            continue  # mantém só o que ainda vai sair (ou saiu nas últimas 24h)
        queue.append({
            "asin": d["asin"],
            "source": d.get("source") or "",
            "scheduled_us_iso": d["scheduled_us_iso"],
            "affiliate_url": d["affiliate_url"],
            "youtube_short": {"title": f"{d['en_title']} #shorts #ad"[:100], "script": d["short_script"],
                              "description": f"{d['short_script']}\n\n{AFFILIATE_DISCLOSURE}"},
            "pinterest": {"title": d["pin_title"], "description": d["pin_desc"], "link": d["affiliate_url"]},
            "social_post": d["social_post"],
            "_gift": curation.gift_score(d),
        })
    # Na temporada: presentes primeiro; depois Slickdeals antes de itens antigos do CamelCamelCamel
    queue.sort(key=lambda x: (-x.get("_gift", 0), 0 if str(x.get("source") or "").startswith("slickdeals") else 1,
                              x["scheduled_us_iso"]))
    for x in queue:
        x.pop("_gift", None)
    QUEUE_FILE.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[publish] {len(queue)} itens em {QUEUE_FILE.name}")
    return len(queue)


if __name__ == "__main__":
    publish()

"""Publica automaticamente os itens renderizados (output/manifest.json) no YouTube e no Pinterest.

YouTube  : YouTube Data API v3 (upload resumível), agendado com publishAt.
           Env: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
Pinterest: API v5 (Pin de imagem), renovando o access token via refresh token.
           Env: PINTEREST_APP_ID, PINTEREST_APP_SECRET, PINTEREST_REFRESH_TOKEN
           Opcional: PINTEREST_BOARD_ID (senão usa o board "Amazon Finds - Daily Deals")

Plataforma sem credenciais é pulada. Itens publicados vão para data/published.json e data/social_log.json.
"""
import base64
import json
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def _env(k):
    """Credential from env with any stray whitespace (copy/paste artifacts) removed."""
    v = os.getenv(k)
    return "".join(v.split()) if v else v

import requests

import curation
from config import BASE_DIR, RELATED_VIDEO_ID, SITE_URL, US_TZ
from publisher import next_peak_slot

OUT = BASE_DIR / "output"
MANIFEST = OUT / "manifest.json"
PUBLISHED = BASE_DIR / "data" / "published.json"
LOG = BASE_DIR / "data" / "social_log.json"
BOARD_NAME = "Amazon Finds - Daily Deals"
MIN_RENDER_VERSION = 3
PINTEREST_USERNAME = "dailysmartfinds_us"          # única conta em que o projeto pode publicar
TIMEOUT = 60


def _load(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _save(path, data):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ------------------------------------------------------------------ YouTube
def youtube_token():
    cid, sec, rt = (_env(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))
    if not (cid and sec and rt):
        return None
    r = requests.post("https://oauth2.googleapis.com/token", timeout=TIMEOUT, data={
        "client_id": cid, "client_secret": sec, "refresh_token": rt, "grant_type": "refresh_token"})
    if r.status_code != 200:
        try:
            err = r.json()
            detail = f"{err.get('error')}: {err.get('error_description', '')}"
        except ValueError:
            detail = r.text[:200]
        print(f"[social] YouTube token error -> {detail} | id_len={len(cid)} secret_len={len(sec)} refresh_len={len(rt)}")
    r.raise_for_status()
    return r.json()["access_token"]


def youtube_upload(token, video_path, title, description, publish_at_utc):
    meta = {
        "snippet": {"title": title[:100], "description": description[:4900], "categoryId": "26",
                    "tags": ["amazon finds", "deals", "shorts"], "defaultLanguage": "en"},
        "status": {"privacyStatus": "private", "publishAt": publish_at_utc,
                   "selfDeclaredMadeForKids": False, "containsSyntheticMedia": False},
    }
    size = video_path.stat().st_size
    init = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)},
        data=json.dumps(meta), timeout=TIMEOUT)
    init.raise_for_status()
    with open(video_path, "rb") as f:
        up = requests.put(init.headers["Location"], data=f, timeout=600,
                          headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"})
    up.raise_for_status()
    body = up.json()
    return body["id"], body.get("snippet", {}).get("channelId")


# ------------------------------------------------------------------ Pinterest
def pinterest_token():
    app, sec, rt = (_env(k) for k in ("PINTEREST_APP_ID", "PINTEREST_APP_SECRET", "PINTEREST_REFRESH_TOKEN"))
    if not (app and sec and rt):
        return None
    basic = base64.b64encode(f"{app}:{sec}".encode()).decode()
    r = requests.post("https://api.pinterest.com/v5/oauth/token", timeout=TIMEOUT,
                      headers={"Authorization": f"Basic {basic}"},
                      data={"grant_type": "refresh_token", "refresh_token": rt})
    r.raise_for_status()
    return r.json()["access_token"]


def pinterest_account_ok(token):
    """Só publica se o token for da conta Business do projeto (nunca em outra conta, ex.: pessoal)."""
    r = requests.get("https://api.pinterest.com/v5/user_account", timeout=TIMEOUT,
                     headers={"Authorization": f"Bearer {token}"})
    r.raise_for_status()
    if (r.json().get("username") or "").lower() != PINTEREST_USERNAME:
        print(f"[social] ERRO Pinterest: o token não é de @{PINTEREST_USERNAME}; nada será publicado lá")
        return False
    return True


def pin_link(asin):
    return f"{SITE_URL}/?asin={asin}"


def pin_backlog(manifest, log, limit):
    """Shorts já enviados ao YouTube que ainda não viraram Pin (mais recentes primeiro)."""
    rows = [(v.get("uploaded_at") or "", a) for a, v in log.items()
            if v.get("youtube_id") and not v.get("pin_id") and a in manifest
            and not curation.excluded({"en_title": manifest[a].get("pinterest_title")})
            and (BASE_DIR / manifest[a]["pin"]).exists()]
    return [a for _, a in sorted(rows, reverse=True)][:limit]


def pinterest_board(token):
    if os.getenv("PINTEREST_BOARD_ID"):
        return _env("PINTEREST_BOARD_ID")
    h = {"Authorization": f"Bearer {token}"}
    bookmark = None
    while True:
        r = requests.get("https://api.pinterest.com/v5/boards", headers=h, timeout=TIMEOUT,
                         params={"page_size": 100, **({"bookmark": bookmark} if bookmark else {})})
        r.raise_for_status()
        data = r.json()
        for b in data.get("items", []):
            if b.get("name") == BOARD_NAME:
                return b["id"]
        bookmark = data.get("bookmark")
        if not bookmark:
            break
    r = requests.post("https://api.pinterest.com/v5/boards", headers=h, timeout=TIMEOUT,
                      json={"name": BOARD_NAME, "privacy": "PUBLIC"})
    r.raise_for_status()
    return r.json()["id"]


def pinterest_pin(token, board_id, png_path, title, description, link):
    r = requests.post("https://api.pinterest.com/v5/pins", timeout=TIMEOUT,
                      headers={"Authorization": f"Bearer {token}"},
                      json={"board_id": board_id, "title": title[:100], "description": description[:500],
                            "link": link, "alt_text": title[:500],
                            "media_source": {"source_type": "image_base64", "content_type": "image/png",
                                             "data": base64.b64encode(png_path.read_bytes()).decode()}})
    r.raise_for_status()
    return r.json()["id"]


# ------------------------------------------------------------------ orquestração
def publish_slot(iso_hint, used, now=None):
    """Próximo horário nobre dos EUA livre, a partir de agora + 30 min.

    A data da fila (iso_hint) é ignorada: a fila tem centenas de itens e as datas dela chegam a meses
    no futuro, o que agendava Shorts para semanas depois e deixava dias sem vídeo."""
    tz = ZoneInfo(US_TZ)
    floor = (now or datetime.now(tz)).astimezone(tz) + timedelta(minutes=30)
    used_dt = {datetime.fromisoformat(u).astimezone(tz) for u in used if u}
    t = next_peak_slot(floor)
    while t in used_dt:
        t = next_peak_slot(t)
    used.add(t.isoformat())
    return t


YT_CHANNEL_ID = os.getenv("YT_CHANNEL_ID") or "UCamH3qMKFNCUXxwM1uYH7JQ"  # Daily Smart Finds US
YT_PAUSE = BASE_DIR / "data" / "youtube_paused.json"


def publish(limit=3):
    manifest = _load(MANIFEST, {})
    published = set(_load(PUBLISHED, []))
    log = _load(LOG, {})
    today = datetime.now(timezone.utc).date().isoformat()
    done_today = sum(1 for v in log.values() if (v.get("uploaded_at") or "").startswith(today))
    if done_today >= limit:
        print(f"[social] já foram enviados {done_today} itens hoje (limite {limit}); nada a fazer")
        return 0
    limit -= done_today
    # só o formato atual (com #N); renders antigos ficam no ramo media, mas não são enviados
    todo = [(a, m) for a, m in manifest.items()
            if a not in published and m.get("v", 1) >= MIN_RENDER_VERSION][:limit]
    if not todo:
        print("[social] nenhum Short novo para publicar")

    try:
        yt = youtube_token()
    except requests.HTTPError as e:
        print(f"[social] YouTube: falha no token ({e.response.status_code}) — pulando")
        yt = None
    try:
        pt = pinterest_token()
        if pt and not pinterest_account_ok(pt):
            pt = None
        board = pinterest_board(pt) if pt else None
    except requests.HTTPError as e:
        print(f"[social] Pinterest: falha no token/board ({e.response.status_code}) — pulando")
        pt = board = None
    if yt and YT_PAUSE.exists():
        print(f"[social] YouTube pausado ({YT_PAUSE.name}): {YT_PAUSE.read_text(encoding='utf-8')[:200]}")
        yt = None
    if not yt and not pt:
        print("[social] sem credenciais de YouTube/Pinterest; nada publicado")
        return 0

    used = {v.get("youtube_publish_at") for v in log.values() if v.get("youtube_publish_at")}
    done = 0
    for asin, m in todo:
        entry = log.get(asin, {})
        try:
            if yt and not entry.get("youtube_id"):
                when = publish_slot(m.get("publish_at_us_iso"), used)
                utc = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                vid, channel = youtube_upload(yt, BASE_DIR / m["short"], m["youtube_title"],
                                              m["youtube_description"], utc)
                if channel and channel != YT_CHANNEL_ID:
                    msg = (f"token enviou para o canal {channel}, esperado {YT_CHANNEL_ID}; "
                           f"vídeo {vid} (privado) deve ser apagado. Gere um novo YT_REFRESH_TOKEN escolhendo o canal certo.")
                    print(f"[social] ERRO canal errado: {msg}")
                    _save(YT_PAUSE, {"reason": msg, "wrong_videos": [vid]})
                    yt = None
                else:
                    entry["youtube_id"] = vid
                    entry["youtube_publish_at"] = when.isoformat()
                    entry["n"] = m.get("n")
                    entry["voice"] = m.get("voice")
                    entry["uploaded_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                    print(f"[social] {asin}: YouTube {vid} agendado {when:%Y-%m-%d %H:%M} ET")
                    if RELATED_VIDEO_ID:           # sem campo na API: vínculo manual no Studio
                        entry["related_video_pending"] = RELATED_VIDEO_ID
                        print(f"[social] {asin}: vincular o vídeo relacionado {RELATED_VIDEO_ID} em "
                              f"https://studio.youtube.com/video/{vid}/edit")
            if pt and not entry.get("pin_id"):
                entry["pin_id"] = pinterest_pin(pt, board, BASE_DIR / m["pin"], m["pinterest_title"],
                                                m["pinterest_desc"], pin_link(asin))
                print(f"[social] {asin}: Pin {entry['pin_id']}")
        except requests.HTTPError as e:
            print(f"[social] {asin}: erro {e.response.status_code} {e.response.text[:200]}")
        log[asin] = entry
        if (not yt or entry.get("youtube_id")) and (not pt or entry.get("pin_id")):
            published.add(asin)
            done += 1
    for asin in (pin_backlog(manifest, log, limit) if pt else []):
        m = manifest[asin]
        try:
            log[asin]["pin_id"] = pinterest_pin(pt, board, BASE_DIR / m["pin"], m["pinterest_title"],
                                                m["pinterest_desc"], pin_link(asin))
            print(f"[social] {asin}: Pin {log[asin]['pin_id']} (Short já enviado)")
        except requests.HTTPError as e:
            print(f"[social] {asin}: erro no Pin {e.response.status_code} {e.response.text[:200]}")
    _save(LOG, log)
    _save(PUBLISHED, sorted(published))
    print(f"[social] {done} itens publicados")
    return done


if __name__ == "__main__":
    publish()

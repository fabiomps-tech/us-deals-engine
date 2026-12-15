"""Relatório diário (sem IA): confere se tudo o que estava previsto para o dia aconteceu.

Verifica, nas últimas 24 h:
  - execuções dos workflows (atualização de ofertas a cada 3 h e geração/envio diário de Shorts);
  - Shorts enviados ao YouTube hoje (meta: 3) e se os que já passaram do horário estão públicos;
  - se o envio ao YouTube está pausado (data/youtube_paused.json);
  - ofertas novas no banco e atualização da vitrine;
  - Pinterest (pins de hoje, quando configurado);
  - views de cada Short (YouTube Data API, só leitura com chave) e o teste A/B de voz;
  - visitas do site, origem e cliques em "View on Amazon" (GoatCounter API), quando configurado.

Histórico dia a dia: data/report_history.json (o workflow grava na main).
Saída: uma issue por dia no repositório (o GitHub avisa por e-mail/app). Rodar de novo no mesmo dia ATUALIZA a
issue do dia. Título com ⚠️ se algo falhou.
Env: GITHUB_TOKEN, GITHUB_REPOSITORY; opcionais YT_API_KEY, GOATCOUNTER_CODE + GOATCOUNTER_TOKEN.
Vendas e comissões da Amazon não têm API: ficam fora (o relatório diz isso).
"""
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parent
REPO = os.getenv("GITHUB_REPOSITORY", "fabiomps-tech/us-deals-engine")
TOKEN = os.getenv("GITHUB_TOKEN", "")
API = f"https://api.github.com/repos/{REPO}"
H = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json"}
BRT = timezone(timedelta(hours=-3))
SHORTS_PER_DAY = 5
OWNER = REPO.split("/")[0]
HISTORY = BASE / "data" / "report_history.json"
YT_API_KEY = os.getenv("YT_API_KEY", "").strip()
GC_CODE = os.getenv("GOATCOUNTER_CODE", "").strip()
GC_TOKEN = os.getenv("GOATCOUNTER_TOKEN", "").strip()
AMAZON_NOTE = ("Vendas e comissões da Amazon não têm API: confira no painel do Amazon Associates "
               "(Reports). O relatório mede cliques em \"View on Amazon\" como sinal mais próximo.")


def youtube_stats(ids):
    """{video_id: views} via YouTube Data API v3 (videos.list, só leitura com chave). None sem chave/erro."""
    if not YT_API_KEY or not ids:
        return None
    out = {}
    try:
        for i in range(0, len(ids), 50):
            r = requests.get("https://www.googleapis.com/youtube/v3/videos", timeout=30,
                             params={"part": "statistics", "id": ",".join(ids[i:i + 50]), "key": YT_API_KEY})
            r.raise_for_status()
            for it in r.json().get("items", []):
                out[it["id"]] = int(it.get("statistics", {}).get("viewCount", 0))
    except (requests.RequestException, ValueError, KeyError) as e:
        print(f"YouTube Data API: {e}")
        return None
    return out


def goatcounter(day):
    """Visitas, origens e cliques no botão da Amazon no dia (GoatCounter API v0). None sem configuração/erro."""
    if not (GC_CODE and GC_TOKEN):
        return None
    base = f"https://{GC_CODE}.goatcounter.com/api/v0"
    h = {"Authorization": f"Bearer {GC_TOKEN}", "Content-Type": "application/json"}
    # end igual a start (só a data) vira uma janela de duração zero e a API devolve 0: usar o dia inteiro.
    p = {"start": f"{day.isoformat()}T00:00:00Z", "end": f"{day.isoformat()}T23:59:59Z"}
    try:
        tot = requests.get(f"{base}/stats/total", headers=h, params=p, timeout=30)
        tot.raise_for_status()
        refs = requests.get(f"{base}/stats/toprefs", headers=h, params={**p, "limit": 5}, timeout=30)
        refs.raise_for_status()
        hits = requests.get(f"{base}/stats/hits", headers=h, params={**p, "limit": 100}, timeout=30)
        hits.raise_for_status()
    except requests.RequestException as e:
        print(f"GoatCounter: {e}")
        return None
    t = tot.json()
    clicks = sum(x.get("count", 0) for x in hits.json().get("hits", [])
                 if str(x.get("path", "")).startswith("amazon-click"))
    return {"visits": t.get("total", 0) - t.get("total_events", 0) if "total_events" in t else t.get("total", 0),
            "amazon_clicks": clicks,
            "refs": [(x.get("name") or "(direct)", x.get("count", 0)) for x in refs.json().get("stats", [])][:5]}


def runs_since(workflow, since):
    r = requests.get(f"{API}/actions/workflows/{workflow}/runs", headers=H, timeout=30,
                     params={"created": f">={since:%Y-%m-%dT%H:%M:%SZ}", "per_page": 50})
    r.raise_for_status()
    return [x for x in r.json().get("workflow_runs", []) if x.get("status") == "completed"]


def youtube_public(video_id):
    try:
        r = requests.get("https://www.youtube.com/oembed", timeout=20,
                         params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"})
    except requests.RequestException:
        return None
    return r.status_code == 200


def main():
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=24)
    ok, problems, lines = True, [], []

    # 1) Workflows
    for wf, label, expected in (("update_deals.yml", "Atualização de ofertas", 4),
                                ("render_media.yml", "Geração/envio de Shorts", 1)):
        try:
            runs = runs_since(wf, since)
        except requests.RequestException as e:
            problems.append(f"Não consegui ler as execuções de {label}: {e}")
            continue
        good = sum(1 for x in runs if x.get("conclusion") == "success")
        bad = [x for x in runs if x.get("conclusion") not in ("success", "skipped", "cancelled")]
        lines.append(f"- {label}: {good} execuções com sucesso, {len(bad)} com falha (esperado ≥ {expected})")
        if bad:
            problems.append(f"{label}: {len(bad)} execução(ões) falharam — " +
                            ", ".join(x["html_url"] for x in bad[:3]))
        if good < expected:
            problems.append(f"{label}: só {good} execuções bem-sucedidas nas últimas 24 h (esperado ≥ {expected})")

    # 2) YouTube
    log = json.loads((BASE / "data/social_log.json").read_text(encoding="utf-8") or "{}")
    today_brt = now.astimezone(BRT).date()
    sent_today = {a: v for a, v in log.items() if v.get("uploaded_at")
                  and datetime.fromisoformat(v["uploaded_at"]).astimezone(BRT).date() == today_brt}
    lines.append(f"- Shorts enviados ao YouTube hoje: {len(sent_today)} de {SHORTS_PER_DAY}")
    if len(sent_today) < SHORTS_PER_DAY:
        problems.append(f"YouTube: só {len(sent_today)} Shorts enviados hoje (meta {SHORTS_PER_DAY})")
    for asin, v in sorted(log.items(), key=lambda kv: kv[1].get("youtube_publish_at", "")):
        pub = v.get("youtube_publish_at")
        if not pub or not v.get("youtube_id"):
            continue
        when = datetime.fromisoformat(pub)
        if not (since <= when.astimezone(timezone.utc) <= now):
            continue
        public = youtube_public(v["youtube_id"])
        hora = when.astimezone(BRT).strftime("%H:%M")
        status = {True: "público ✅", False: "NÃO público ⚠️", None: "não verificado"}[public]
        lines.append(f"  - {hora} BRT · https://youtube.com/shorts/{v['youtube_id']} · {status}")
        if public is False:
            problems.append(f"YouTube: o Short {v['youtube_id']} ({hora}) não está público")
    if (BASE / "data/youtube_paused.json").exists():
        problems.append("YouTube está PAUSADO (data/youtube_paused.json): "
                        + (BASE / "data/youtube_paused.json").read_text(encoding="utf-8")[:300])

    # 3) Pinterest
    pins = sum(1 for v in log.values() if v.get("pin_id") and v.get("uploaded_at")
               and datetime.fromisoformat(v["uploaded_at"]).astimezone(BRT).date() == today_brt)
    lines.append(f"- Pins publicados hoje: {pins} (Pinterest aguardando aprovação do app)" if pins == 0
                 else f"- Pins publicados hoje: {pins}")

    # 4) Ofertas e vitrine
    new = None
    try:
        with sqlite3.connect(BASE / "data/deals.db") as c:
            new = c.execute("SELECT COUNT(*) FROM deals WHERE created_at >= ?",
                            (since.isoformat(timespec="seconds"),)).fetchone()[0]
            ready = c.execute("SELECT COUNT(*) FROM deals WHERE status='ready'").fetchone()[0]
            errors = c.execute("SELECT COUNT(*) FROM deals WHERE status='error' AND updated_at >= ?",
                               (since.isoformat(timespec="seconds"),)).fetchone()[0]
        lines.append(f"- Ofertas novas nas últimas 24 h: {new} · total na vitrine: {ready} · erros de texto (IA): {errors}")
        if new == 0:
            problems.insert(0, "🚨 0 ofertas novas em 24 h — a coleta parou (feeds do Slickdeals ou Gemini). "
                               "Veja os logs de \"Update deals\".")
        if errors >= 5:
            problems.append(f"{errors} ofertas com erro de texto (cota ou chave do Gemini?)")
    except sqlite3.Error as e:
        problems.append(f"Banco de ofertas ilegível: {e}")
    try:
        site = json.loads((BASE / "site/deals.json").read_text(encoding="utf-8"))
        upd = datetime.fromisoformat(site["updated_et"])
        age_h = (now - upd.astimezone(timezone.utc)).total_seconds() / 3600
        lines.append(f"- Vitrine atualizada há {age_h:.1f} h")
        if age_h > 8:
            problems.append(f"Vitrine sem atualização há {age_h:.0f} h")
    except (OSError, KeyError, ValueError) as e:
        problems.append(f"Não consegui ler site/deals.json: {e}")

    # 5) Views dos Shorts, teste A/B de voz e histórico dia a dia
    history = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else {}
    today_key = today_brt.isoformat()
    prev_key = max((k for k in history if k < today_key), default=None)
    prev_views = (history.get(prev_key) or {}).get("views", {}) if prev_key else {}
    vids = {v["youtube_id"]: (a, v) for a, v in log.items() if v.get("youtube_id")}
    views = youtube_stats(sorted(vids))
    snap = {"deals_new_24h": new, "shorts_sent": len(sent_today)}
    lines += ["", "### YouTube (views por Short)"]
    if views is None:
        lines.append("- Views indisponíveis: crie a chave da YouTube Data API e salve como secret `YT_API_KEY`.")
    else:
        snap["views"] = views
        total, total_prev = sum(views.values()), sum(prev_views.values())
        lines.append(f"- Total: {total} views" + (f" (+{total - total_prev} desde {prev_key})" if prev_key else ""))
        rows = sorted(vids.items(), key=lambda kv: kv[1][1].get("youtube_publish_at", ""), reverse=True)[:12]
        lines += ["", "| Short | # | Voz | Publicado (BRT) | Views | Δ dia |", "|---|---|---|---|---|---|"]
        for vid, (asin, v) in rows:
            pub = v.get("youtube_publish_at")
            when = datetime.fromisoformat(pub).astimezone(BRT).strftime("%d/%m %H:%M") if pub else "-"
            cur = views.get(vid)
            delta = (cur - prev_views[vid]) if cur is not None and vid in prev_views else None
            voice = (v.get("voice") or "antiga").replace("en-US-", "").replace("Neural", "")
            lines.append(f"| [{vid}](https://youtube.com/shorts/{vid}) | {v.get('n') or '-'} | {voice} | {when} | "
                         f"{cur if cur is not None else '-'} | {'' if delta is None else f'+{delta}'} |")
        ab = {}
        for vid, (asin, v) in vids.items():
            if v.get("voice") and vid in views:
                ab.setdefault(v["voice"], []).append(views[vid])
        if ab:
            lines += ["", "**Teste A/B de voz** (média de views por Short): " + " · ".join(
                f"{k.replace('en-US-', '').replace('Neural', '')}: {sum(x) / len(x):.0f} ({len(x)} vídeos)"
                for k, x in sorted(ab.items()))]
            if min(len(x) for x in ab.values()) < 10:
                lines.append("_Ainda pouca amostra (menos de 10 vídeos por voz); não tire conclusão._")

    # 6) Site (GoatCounter)
    lines += ["", "### Site (visitas de ontem e hoje)"]
    gc_any = False
    for day in (today_brt - timedelta(days=1), today_brt):
        gc = goatcounter(day)
        if gc is None:
            continue
        gc_any = True
        refs = ", ".join(f"{n} ({c})" for n, c in gc["refs"]) or "-"
        lines.append(f"- {day:%d/%m}: {gc['visits']} visitas · {gc['amazon_clicks']} cliques em \"View on Amazon\" · "
                     f"origem: {refs}")
        snap.setdefault("site", {})[day.isoformat()] = gc
    if not gc_any:
        lines.append("- Visitas indisponíveis: configure o GoatCounter (variável `GOATCOUNTER_CODE` + secret "
                     "`GOATCOUNTER_TOKEN`).")
    lines += ["", "### Vendas", f"- {AMAZON_NOTE}"]

    history[today_key] = snap
    keep = sorted(history)[-120:]
    HISTORY.parent.mkdir(exist_ok=True)
    HISTORY.write_text(json.dumps({k: history[k] for k in keep}, ensure_ascii=False, indent=1), encoding="utf-8")

    ok = not problems
    date_label = now.astimezone(BRT).strftime("%d/%m/%Y")
    title = f"{'✅' if ok else '⚠️'} Relatório diário {date_label} — " + ("tudo certo" if ok else f"{len(problems)} ponto(s) de atenção")
    body = "\n".join([
        f"Relatório automático das últimas 24 h (gerado {now.astimezone(BRT):%d/%m %H:%M} BRT).", "",
        "### Resumo", *lines, "",
        "### Pontos de atenção", *([f"- {p}" for p in problems] or ["- Nenhum 🎉"]), "",
        f"Painel de execuções: https://github.com/{REPO}/actions · Vitrine: https://{OWNER}.github.io/{REPO.split('/')[1]}/",
        "", f"@{OWNER}",
    ])
    print(title)
    print(body)
    if not TOKEN:
        return
    existing = requests.get(f"{API}/issues", headers=H, timeout=30,
                            params={"labels": "relatorio", "state": "all", "per_page": 5}).json()
    same_day = [i for i in existing if date_label in (i.get("title") or "")] if isinstance(existing, list) else []
    if same_day:                                   # rodou de novo hoje: atualiza a issue do dia
        num = same_day[0]["number"]
        r = requests.patch(f"{API}/issues/{num}", headers=H, timeout=30,
                           json={"title": title, "body": body + f"\n\n_Atualizado {now.astimezone(BRT):%H:%M} BRT._",
                                 "state": "open"})
        r.raise_for_status()
        print("issue atualizada:", r.json().get("html_url"))
        return
    requests.post(f"{API}/labels", headers=H, timeout=30,
                  json={"name": "relatorio", "color": "fbbf24", "description": "Relatório diário automático"})
    # fecha relatórios anteriores e abre o de hoje
    old = requests.get(f"{API}/issues", headers=H, timeout=30,
                       params={"labels": "relatorio", "state": "open", "per_page": 30}).json()
    for i in old if isinstance(old, list) else []:
        requests.patch(f"{API}/issues/{i['number']}", headers=H, json={"state": "closed"}, timeout=30)
    r = requests.post(f"{API}/issues", headers=H, timeout=30,
                      json={"title": title, "body": body, "labels": ["relatorio"]})
    r.raise_for_status()
    print("issue:", r.json().get("html_url"))


if __name__ == "__main__":
    main()

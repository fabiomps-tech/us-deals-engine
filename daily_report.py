"""Relatório diário (sem IA): confere se tudo o que estava previsto para o dia aconteceu.

Verifica, nas últimas 24 h:
  - execuções dos workflows (atualização de ofertas a cada 3 h e geração/envio diário de Shorts);
  - Shorts enviados ao YouTube hoje (meta: 3) e se os que já passaram do horário estão públicos;
  - se o envio ao YouTube está pausado (data/youtube_paused.json);
  - ofertas novas no banco e atualização da vitrine;
  - Pinterest (pins de hoje, quando configurado).

Saída: abre uma issue no repositório (o GitHub avisa por e-mail/app). Título com ⚠️ se algo falhou.
Env: GITHUB_TOKEN, GITHUB_REPOSITORY.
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
SHORTS_PER_DAY = 3
OWNER = REPO.split("/")[0]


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
    try:
        with sqlite3.connect(BASE / "data/deals.db") as c:
            new = c.execute("SELECT COUNT(*) FROM deals WHERE created_at >= ?",
                            (since.isoformat(timespec="seconds"),)).fetchone()[0]
            ready = c.execute("SELECT COUNT(*) FROM deals WHERE status='ready'").fetchone()[0]
            errors = c.execute("SELECT COUNT(*) FROM deals WHERE status='error' AND updated_at >= ?",
                               (since.isoformat(timespec="seconds"),)).fetchone()[0]
        lines.append(f"- Ofertas novas nas últimas 24 h: {new} · total na vitrine: {ready} · erros de texto (IA): {errors}")
        if new == 0:
            problems.append("Nenhuma oferta nova em 24 h (feeds ou Gemini podem estar com problema)")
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
    if isinstance(existing, list) and any(date_label in (i.get("title") or "") for i in existing):
        print("Relatório de hoje já existe; nada a fazer")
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

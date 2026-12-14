"""Testes rápidos (sem rede) do agendamento, do roteiro dos Shorts e da vitrine. Rodar: python -m pytest -q"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import publish_social  # noqa: E402
import render_short  # noqa: E402
import site_builder  # noqa: E402
from config import PEAK_HOURS_US  # noqa: E402

ET = ZoneInfo("America/New_York")


def test_publish_slot_ignora_data_distante_da_fila():
    now = datetime(2026, 12, 12, 11, 0, tzinfo=ET)
    used = set()
    t = publish_social.publish_slot("2027-08-03T21:00:00-04:00", used, now=now)
    assert t == datetime(2026, 12, 12, 12, 0, tzinfo=ET)


def test_publish_slot_pula_horarios_ocupados_e_respeita_30_min():
    now = datetime(2026, 12, 12, 14, 45, tzinfo=ET)      # 15:00 fica a menos de 30 min
    used = {datetime(2026, 12, 12, 18, 0, tzinfo=ET).isoformat()}
    t1 = publish_social.publish_slot(None, used, now=now)
    t2 = publish_social.publish_slot(None, used, now=now)
    t3 = publish_social.publish_slot(None, used, now=now)
    assert [t1.hour, t2.hour, t3.hour] == [21, 9, 12]
    assert t1.date() == now.date() and t2.date() == now.date() + timedelta(days=1)
    assert all(t.hour in PEAK_HOURS_US for t in (t1, t2, t3))


def test_publish_slot_reconhece_horario_usado_em_utc():
    now = datetime(2026, 12, 12, 11, 0, tzinfo=ET)
    used = {datetime(2026, 12, 12, 17, 0, tzinfo=timezone.utc).isoformat()}   # = 12:00 ET
    assert publish_social.publish_slot(None, used, now=now).hour == 15


def test_short_name_corta_no_primeiro_trecho():
    assert render_short.short_name("CRAFTSMAN V20 Cordless Leaf Blower Kit, Brushless (CMCBL730P1)") == \
        "CRAFTSMAN V20 Cordless Leaf Blower Kit"
    assert render_short.short_name("Echo Dot (5th Gen) - Smart speaker with Alexa") == "Echo Dot"
    assert len(render_short.short_name("one two three four five six seven eight").split()) == 6


def item(n=231):
    return {"n": n, "asin": "B0TEST0001", "title": "KitchenAid Go Cordless Hand Mixer with Battery",
            "short": "KitchenAid Go Cordless Hand Mixer", "category": "Kitchen",
            "bullets": ["Was $79.99, now only 5 speeds for whipping cream and mixing batter quickly at home today",
                        "Second bullet"]}


def test_roteiro_curto_sem_preco_e_com_numero(monkeypatch):
    monkeypatch.setattr(render_short.curation, "hook", lambda now=None: "")   # fora da temporada
    s = render_short.build_script(item())
    assert s.startswith("KitchenAid Go Cordless Hand Mixer.")
    assert "Prices can change anytime" in s and "Find number 231 on our deals page. Link in bio." in s
    assert "$" not in s
    assert len(s.split()) <= 40                          # ~15 s de fala


def test_gancho_de_natal_e_curadoria():
    import curation
    dec = datetime(2026, 12, 14, 12, 0, tzinfo=ET)
    assert curation.season(dec) == "gift" and curation.hook(dec)
    assert curation.season(datetime(2026, 12, 28, tzinfo=ET)) == "after"
    assert curation.season(datetime(2026, 3, 1, tzinfo=ET)) is None
    assert curation.excluded({"en_title": "Silent Night 2 [DVD]", "category": "Other"})
    assert not curation.excluded({"en_title": "LEGO Classic Suitcase", "category": "Toys & Games"})
    assert curation.price_usd({"raw_title": "Case - down 9.98% ($0.81) to $7.31 from $8.12"}) == 7.31
    assert curation.price_usd({"raw_title": "Nathan QuickStart 15L Black $31.35"}) == 31.35


def test_voz_ab_fixa_por_oferta():
    assert render_short.voice_for(230) == "en-US-GuyNeural"
    assert render_short.voice_for(231) == "en-US-JennyNeural"
    assert render_short.voice_for(231) == render_short.voice_for(231)


def test_textos_do_youtube_trazem_numero_e_aviso():
    it = item()
    assert "#231" in render_short.youtube_title(it) and "#ad" in render_short.youtube_title(it)
    desc = render_short.youtube_description(it)
    assert desc.startswith("Find #231 on our deals page") and "?n=231" in desc
    assert "As an Amazon Associate I earn from qualifying purchases" in desc


def test_pulso_da_chamada_final():
    s = render_short.pulse_scales()
    assert len(s) == render_short.CTA_FRAMES and max(s) > 1.05 and min(s) < 0.95


def test_contador_de_visitas_desligado_sem_codigo(monkeypatch):
    monkeypatch.setattr(site_builder, "GOATCOUNTER_CODE", "")
    assert site_builder.analytics_tag() == ""
    monkeypatch.setattr(site_builder, "GOATCOUNTER_CODE", "dailysmartfindsus")
    assert "dailysmartfindsus.goatcounter.com/count" in site_builder.analytics_tag()
    monkeypatch.setattr(site_builder, "GOATCOUNTER_CODE", 'x"><script>')
    assert site_builder.analytics_tag() == ""


def test_videos_de_hoje(monkeypatch):
    now = datetime(2026, 12, 12, 20, 0, tzinfo=timezone.utc)
    log = {"A1": {"youtube_id": "v1", "youtube_publish_at": "2026-12-12T10:00:00-05:00"},   # público há 5 h
           "A2": {"youtube_id": "v2", "youtube_publish_at": "2026-12-12T18:00:00-05:00"},   # ainda não saiu
           "A3": {"youtube_id": "v3", "youtube_publish_at": "2026-12-09T10:00:00-05:00"}}   # antigo
    monkeypatch.setattr(site_builder, "_social_log", lambda: log)
    by_asin = {"A1": {"id": 11}, "A2": {"id": 12}, "A3": {"id": 13}}
    assert site_builder.todays_video_ns(now, by_asin) == [11]
    assert site_builder.video_ns(by_asin) == {11, 12, 13}


def test_modelo_do_site_tem_busca_por_numero_e_aviso():
    t = site_builder.TEMPLATE
    assert "Type the # from the video" in t and "View on Amazon" in t
    assert "As an Amazon Associate I earn from qualifying purchases" in t
    assert "grid-cols-2" in t

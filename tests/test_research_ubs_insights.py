# -*- coding: utf-8 -*-
"""Testes de data/research/ubs_insights.py - mocka requests.get, nunca
faz chamada de rede. Fixtures reais capturadas em 04/12/2026:
- ubs_insights_sitemap_20261204.xml: recorte real de <url> do sitemap
  verdadeiro (ubs.com/global/en.sitemap.xml) - 2 boletins diários do CIO
  House View com slug válido (latest-30112026/latest-27112026.html,
  devem bater o filtro), 1 com slug fora do padrão esperado
  (latest-310826.html, 6 dígitos - não deve entrar) e 1 página de outra
  seção (global-wealth-report.html, deve ser ignorada).
- ubs_insights_article_20261204.html: <title> + bloco ld+json real
  (@type Article, headline/dateModified/author) da página
  .../daily/2026/latest-30112026.html."""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import data.research.ubs_insights as ubs_mod

_FIXTURES = Path(__file__).parent / "fixtures" / "research"
_SITEMAP = (_FIXTURES / "ubs_insights_sitemap_20261204.xml").read_bytes()
_ARTIGO = (_FIXTURES / "ubs_insights_article_20261204.html").read_text(encoding="utf-8")


def _resp(status_code=200, content=b"", text="", headers=None):
    class _R:
        pass
    r = _R()
    r.status_code = status_code
    r.content = content
    r.text = text
    r.headers = headers or {"content-type": "application/xml"}
    return r


@pytest.fixture(autouse=True)
def _sem_robots_check():
    with patch.object(ubs_mod, "permitido", return_value=True):
        yield


def test_candidatos_do_sitemap_filtra_so_house_view_daily_com_slug_valido():
    candidatos = ubs_mod._candidatos_do_sitemap(_SITEMAP)
    locs = [loc for _, loc in candidatos]
    assert (
        "https://www.ubs.com/global/en/wealthmanagement/insights/chief-investment-office/"
        "house-view/daily/2026/latest-30112026.html" in locs
    )
    assert (
        "https://www.ubs.com/global/en/wealthmanagement/insights/chief-investment-office/"
        "house-view/daily/2026/latest-27112026.html" in locs
    )
    assert not any("latest-310826" in loc for loc in locs)  # slug fora do padrao DDMMYYYY
    assert not any("global-wealth-report" in loc for loc in locs)  # fora do prefixo
    assert len(candidatos) == 2


def test_candidatos_ordenados_por_data_do_slug_desc():
    candidatos = ubs_mod._candidatos_do_sitemap(_SITEMAP)
    datas = [d for d, _ in candidatos]
    assert datas == sorted(datas, reverse=True)
    assert datas[0] == "2026-11-30"


def test_data_do_slug_extrai_corretamente():
    assert ubs_mod._data_do_slug(
        "/global/en/wealthmanagement/insights/chief-investment-office/house-view/daily/2026/latest-04122026.html"
    ) == "2026-12-04"


def test_data_do_slug_formato_invalido_devolve_none():
    assert ubs_mod._data_do_slug(".../latest-310826.html") is None
    assert ubs_mod._data_do_slug(".../sem-data-no-nome.html") is None


def test_item_le_headline_e_datemodified_do_ld_json_real():
    item = ubs_mod._item(
        _ARTIGO,
        "https://www.ubs.com/global/en/wealthmanagement/insights/chief-investment-office/"
        "house-view/daily/2026/latest-30112026.html",
        "2026-11-30",
    )
    assert item is not None
    assert item["titulo"] == "Fundamentals remain constructive as markets face tests"
    assert item["data"] == "2026-11-30"
    assert item["casa"] == "UBS CIO Insights"
    assert item["autor"] == "Chief Investment Office"
    assert item["tipo"] == "MACRO"


def test_item_usa_lastmod_como_fallback_quando_datemodified_ausente():
    html_sem_datemodified = (
        '<script type="application/ld+json">{"@type":"Article",'
        '"headline":"Titulo sem dateModified"}</script>'
    )
    item = ubs_mod._item(html_sem_datemodified, "https://x/y", "2026-11-30")
    assert item is not None
    assert item["data"] == "2026-11-30"


def test_item_sem_bloco_article_devolve_none():
    assert ubs_mod._item("<html><body>sem nada</body></html>", "https://x/y", "2026-11-30") is None


def test_item_sem_titulo_e_sem_data_devolve_none():
    html_sem_titulo = '<script type="application/ld+json">{"@type":"Article","headline":""}</script>'
    assert ubs_mod._item(html_sem_titulo, "https://x/y", "2026-11-30") is None


def test_obter_relatorios_sucesso_fim_a_fim():
    with patch.object(ubs_mod.requests, "get") as mock_get:
        mock_get.side_effect = [
            _resp(200, content=_SITEMAP),
            _resp(200, text=_ARTIGO),
            _resp(200, text=_ARTIGO),
        ]
        resultado = ubs_mod.obter_relatorios()
    assert resultado is not None
    assert len(resultado) == 2
    assert ubs_mod.motivo_ultima_falha() is None


def test_obter_relatorios_sitemap_sem_candidato_e_lista_vazia_nao_none():
    sitemap_vazio = (
        b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<url><loc>https://www.ubs.com/global/en/wealthmanagement/insights.html</loc></url>"
        b"</urlset>"
    )
    with patch.object(ubs_mod.requests, "get", return_value=_resp(200, content=sitemap_vazio)):
        resultado = ubs_mod.obter_relatorios()
    assert resultado == []


def test_obter_relatorios_sitemap_http_erro_retorna_none_com_motivo():
    with patch.object(ubs_mod.requests, "get", return_value=_resp(503)):
        resultado = ubs_mod.obter_relatorios()
    assert resultado is None
    assert "503" in ubs_mod.motivo_ultima_falha()


def test_obter_relatorios_sitemap_malformado_retorna_none():
    with patch.object(ubs_mod.requests, "get", return_value=_resp(200, content=b"nao e xml")):
        resultado = ubs_mod.obter_relatorios()
    assert resultado is None
    assert "XML" in ubs_mod.motivo_ultima_falha()


def test_obter_relatorios_excecao_de_rede_no_sitemap_registra_motivo():
    with patch.object(ubs_mod.requests, "get", side_effect=ConnectionError("DNS falhou")):
        resultado = ubs_mod.obter_relatorios()
    assert resultado is None
    assert "ConnectionError" in ubs_mod.motivo_ultima_falha()


def test_obter_relatorios_todas_as_paginas_falham_retorna_none():
    with patch.object(ubs_mod.requests, "get") as mock_get:
        mock_get.side_effect = [_resp(200, content=_SITEMAP)] + [_resp(404) for _ in range(ubs_mod._MAX_ITENS)]
        resultado = ubs_mod.obter_relatorios()
    assert resultado is None
    assert "nenhuma página individual respondeu" in ubs_mod.motivo_ultima_falha()


def test_obter_relatorios_1_pagina_falha_isolada_nao_derruba_as_outras():
    pagina_sem_titulo = "<html><head></head></html>"
    with patch.object(ubs_mod.requests, "get") as mock_get:
        mock_get.side_effect = [
            _resp(200, content=_SITEMAP),
            _resp(200, text=pagina_sem_titulo),
            _resp(200, text=_ARTIGO),
        ]
        resultado = ubs_mod.obter_relatorios()
    assert resultado is not None
    assert len(resultado) == 1


def test_obter_relatorios_respeita_robots_no_sitemap():
    with patch.object(ubs_mod, "permitido", return_value=False):
        resultado = ubs_mod.obter_relatorios()
    assert resultado is None
    assert "robots" in ubs_mod.motivo_ultima_falha()


def test_obter_relatorios_limita_numero_de_paginas_buscadas():
    with patch.object(ubs_mod.requests, "get") as mock_get:
        mock_get.side_effect = [_resp(200, content=_SITEMAP)] + [
            _resp(200, text=_ARTIGO) for _ in range(50)
        ]
        ubs_mod.obter_relatorios()
    assert mock_get.call_count <= 1 + ubs_mod._MAX_ITENS


def test_testar_conexao_respeita_robots_txt():
    with patch.object(ubs_mod, "permitido", return_value=False):
        ok, detalhe = ubs_mod.testar_conexao()
    assert ok is False
    assert "robots" in detalhe


def test_testar_conexao_ok():
    with patch.object(ubs_mod.requests, "get", return_value=_resp(200, content=_SITEMAP)):
        ok, detalhe = ubs_mod.testar_conexao()
    assert ok is True

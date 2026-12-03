# -*- coding: utf-8 -*-
"""Testes de data/earnings/editorial.py - a ponte entre o Earnings
Reviewer e a sintese editorial do Morning Call (Modulo 3). Usa as
MESMAS notas reais de test_earnings_reviewer.py (Vale/Apple) pra
verificar que a chamada editorial sai com numero real, fonte e formato
de bullet compativel com jobs/morning_call.py."""

import json
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from data.earnings import cvm_dre, editorial, reviewer, sec_xbrl

_DIR = Path(__file__).parent / "fixtures" / "earnings"
_VALE_CSV = pd.read_csv(_DIR / "cvm_itr_dre_con_vale3_2026.csv", sep=";", encoding="latin1")


def _fake_serie_conceito_aapl(cik, tag):
    caminho = _DIR / f"sec_aapl_{tag}.json"
    if not caminho.exists():
        return None
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)["units"]["USD"]


@pytest.fixture(autouse=True)
def _limpa_cache():
    cvm_dre._dre_itr_ano.clear()
    yield
    cvm_dre._dre_itr_ano.clear()


@pytest.fixture
def nota_vale():
    with patch.object(cvm_dre, "obter_cnpj", return_value="33.592.510/0001-54"), \
         patch.object(cvm_dre, "_baixar_csv_do_zip", return_value=_VALE_CSV):
        return reviewer.montar_nota_br("VALE3", 2026, 2)


@pytest.fixture
def nota_aapl():
    with patch.object(sec_xbrl, "obter_cik", return_value=320193), \
         patch.object(sec_xbrl, "_serie_conceito", side_effect=_fake_serie_conceito_aapl):
        return reviewer.montar_nota_internacional("AAPL", "2026-03-29", "2026-06-27", "2025-03-30", "2025-06-28")


def test_chamada_vale_tem_numero_real_e_variacao_a_a_e_t_t(nota_vale):
    chamada = editorial.montar_chamada_editorial(nota_vale)
    assert chamada is not None
    assert chamada["ticker"] == "VALE3"
    assert "VALE S.A." in chamada["titulo"]
    assert "R$53,0 bi" in chamada["resumo"] or "R$53.0 bi" in chamada["resumo"]
    assert "a/a" in chamada["resumo"] and "t/t" in chamada["resumo"]
    assert chamada["link"] == nota_vale["fontes"][0]["url"]


def test_chamada_aapl_tem_numero_real_em_dolar(nota_aapl):
    chamada = editorial.montar_chamada_editorial(nota_aapl)
    assert chamada is not None
    assert "US$109,4 bi" in chamada["resumo"].replace(".", ",") or "US$109.4 bi" in chamada["resumo"]
    assert chamada["link"].startswith("https://data.sec.gov")


def test_chamada_nota_indisponivel_devolve_none():
    assert editorial.montar_chamada_editorial({"disponivel": False}) is None


def test_chamada_sem_nenhum_numero_devolve_none():
    nota = {
        "disponivel": True, "ticker": "X3", "empresa": "X", "periodo_label": "1T2026",
        "moeda": "REAL", "escala_moeda": "MIL", "metricas": {
            "receita_liquida": {"atual": None}, "lucro_liquido_consolidado": {"atual": None},
        },
        "fontes": [{"url": "https://x", "nome": "X"}], "interpretacoes": [],
    }
    assert editorial.montar_chamada_editorial(nota) is None


def test_montar_chamadas_editoriais_filtra_indisponiveis(nota_vale):
    chamadas = editorial.montar_chamadas_editoriais([nota_vale, {"disponivel": False}])
    assert len(chamadas) == 1
    assert chamadas[0]["ticker"] == "VALE3"


def test_bullet_tem_formato_compativel_com_morning_call(nota_vale):
    chamada = editorial.montar_chamada_editorial(nota_vale)
    bullet = editorial.chamada_para_bullet(chamada)
    assert bullet.startswith("- ")
    assert " — https://" in bullet


def test_fmt_moeda_bi_mi_e_sinal_negativo():
    assert editorial._fmt_moeda(5_000_000.0, "REAL", "MIL") == "R$5.0 bi"
    assert editorial._fmt_moeda(-5_000_000.0, "REAL", "MIL") == "-R$5.0 bi"
    assert editorial._fmt_moeda(None, "REAL", "MIL") == "indisponível"


def test_fmt_variacao_direcao_correta():
    assert "alta" in editorial._fmt_variacao(10.0, "a/a")
    assert "queda" in editorial._fmt_variacao(-10.0, "a/a")
    assert editorial._fmt_variacao(None, "a/a") is None


# ---------------------------------------------------------------------
# notas_earnings_do_dia (integração Earnings Reviewer -> Morning Call,
# ligada em 2026-12-02 - ver docstring do módulo e
# docs/auditoria-morning-call-cvm-calendario-20261201.md achado 2.1).
# ---------------------------------------------------------------------

def _doc_resultado(data_entrega, data_referencia, tipo="RESULTADOS"):
    return {"tipo": tipo, "data": data_entrega, "data_referencia": data_referencia}


def test_trimestre_da_data_referencia_mapeia_fim_de_trimestre():
    assert editorial._trimestre_da_data_referencia("2026-03-31") == (2026, 1)
    assert editorial._trimestre_da_data_referencia("2026-06-30") == (2026, 2)
    assert editorial._trimestre_da_data_referencia("2026-09-30") == (2026, 3)
    assert editorial._trimestre_da_data_referencia("2026-12-31") == (2026, 4)


def test_trimestre_da_data_referencia_none_quando_ausente_ou_ilegivel():
    assert editorial._trimestre_da_data_referencia(None) is None
    assert editorial._trimestre_da_data_referencia("") is None
    assert editorial._trimestre_da_data_referencia("não é uma data") is None


def test_notas_earnings_do_dia_acha_quem_protocolou_no_dia_pedido(nota_vale):
    hoje = date(2026, 11, 13)
    documentos = {
        "VALE3": [_doc_resultado("2026-11-13", "2026-06-30")],
        # protocolou noutro dia - escopo e' "so' hoje", nao entra
        "PETR4": [_doc_resultado("2026-11-10", "2026-06-30")],
    }
    with patch.object(editorial, "obter_documentos_cvm", side_effect=lambda t: documentos.get(t, [])), \
         patch.object(editorial, "montar_nota_br", return_value=nota_vale) as mock_montar:
        notas = editorial.notas_earnings_do_dia(["VALE3", "PETR4"], hoje)
    assert len(notas) == 1
    assert notas[0]["ticker"] == "VALE3"
    mock_montar.assert_called_once_with("VALE3", 2026, 2)


def test_notas_earnings_do_dia_vazio_quando_nenhum_ticker_protocolou_hoje():
    with patch.object(editorial, "obter_documentos_cvm", return_value=[]), \
         patch.object(editorial, "montar_nota_br") as mock_montar:
        assert editorial.notas_earnings_do_dia(["VALE3"], date(2026, 11, 13)) == []
    mock_montar.assert_not_called()


def test_notas_earnings_do_dia_ignora_documento_de_outro_tipo():
    documentos = [_doc_resultado("2026-11-13", "2026-06-30", tipo="FATO_RELEVANTE")]
    with patch.object(editorial, "obter_documentos_cvm", return_value=documentos), \
         patch.object(editorial, "montar_nota_br") as mock_montar:
        assert editorial.notas_earnings_do_dia(["VALE3"], date(2026, 11, 13)) == []
    mock_montar.assert_not_called()


def test_notas_earnings_do_dia_ignora_documento_sem_data_referencia_legivel():
    documentos = [_doc_resultado("2026-11-13", None)]
    with patch.object(editorial, "obter_documentos_cvm", return_value=documentos), \
         patch.object(editorial, "montar_nota_br") as mock_montar:
        assert editorial.notas_earnings_do_dia(["VALE3"], date(2026, 11, 13)) == []
    mock_montar.assert_not_called()


def test_notas_earnings_do_dia_falha_de_1_ticker_nao_derruba_os_outros(nota_vale):
    """Mesmo espírito do resto do Morning Call: falha de 1 fonte nunca
    derruba a edição/lista inteira."""
    def _documentos(ticker):
        if ticker == "PETR4":
            raise RuntimeError("CVM fora do ar")
        return [_doc_resultado("2026-11-13", "2026-06-30")]

    with patch.object(editorial, "obter_documentos_cvm", side_effect=_documentos), \
         patch.object(editorial, "montar_nota_br", return_value=nota_vale):
        notas = editorial.notas_earnings_do_dia(["PETR4", "VALE3"], date(2026, 11, 13))
    assert len(notas) == 1 and notas[0]["ticker"] == "VALE3"


def test_notas_earnings_do_dia_falha_ao_montar_nota_nao_derruba_os_outros(nota_vale):
    def _montar(ticker, ano, trimestre):
        if ticker == "PETR4":
            raise RuntimeError("DRE indisponível")
        return nota_vale

    documentos = [_doc_resultado("2026-11-13", "2026-06-30")]
    with patch.object(editorial, "obter_documentos_cvm", return_value=documentos), \
         patch.object(editorial, "montar_nota_br", side_effect=_montar):
        notas = editorial.notas_earnings_do_dia(["PETR4", "VALE3"], date(2026, 11, 13))
    assert len(notas) == 1 and notas[0]["ticker"] == "VALE3"

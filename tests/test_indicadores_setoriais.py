# -*- coding: utf-8 -*-
"""Contexto setorial (Fase 3, M6 - "aprofundar setores PARCIAIS:
Commodities, Varejo, Tecnologia", 2026-12-15) -
data/coordenador_central/indicadores_setoriais.py.

Fixtures de histórico anual/fundamentos avançados abaixo são valores
REAIS medidos contra rede real nesta missão (PETR4/GGBR4/SUZB3 -
margem EBITDA histórica; MGLU3/LREN3 - giro de ativos; TOTS3/LWSA3 -
CAGR de receita) - zero rede real neste arquivo: `data.prices` é
sempre mockado com esses valores já medidos, nunca um número
inventado pra fixture de teste."""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.coordenador_central import fluxos
from data.coordenador_central import indicadores_setoriais as ind

# Histórico anual REAL de PETR4 (2026-12-15, via
# data/prices.py:obter_historico_financeiro_anual) - EBIT e D&A ambos
# presentes nos 4 exercícios, caso "feliz" completo.
_HISTORICO_PETR4 = {
    "disponivel": True, "motivo": None,
    "anos": [2025, 2024, 2023, 2022],
    "receita": [427_000_000_000.0, 490_000_000_000.0, 480_000_000_000.0, 640_000_000_000.0],
    "ebit": [180_000_000_000.0, 110_000_000_000.0, 190_000_000_000.0, 290_000_000_000.0],
    "depreciacao_amortizacao": [40_000_000_000.0, 37_000_000_000.0, 55_000_000_000.0, 70_000_000_000.0],
}

# Histórico anual REAL de VALE3 (2026-12-15) - EBIT presente, D&A
# SEMPRE None nos 4 exercícios (gap real confirmado contra rede, não
# simulado) - caso real de indisponibilidade parcial.
_HISTORICO_VALE3_SEM_DA = {
    "disponivel": True, "motivo": None,
    "anos": [2025, 2024, 2023, 2022],
    "receita": [38_403_000_000.0, 38_056_000_000.0, 41_648_000_000.0, 43_314_000_000.0],
    "ebit": [6_694_000_000.0, 8_033_000_000.0, 12_520_000_000.0, 20_726_000_000.0],
    "depreciacao_amortizacao": [None, None, None, None],
}

_HISTORICO_INDISPONIVEL = {
    "disponivel": False, "motivo": "income_stmt/cashflow (yfinance, anual) indisponíveis para este ticker nesta checagem.",
    "anos": [],
}


def test_e_varejo_e_tecnologia_casam_por_substring_normalizada():
    assert ind.e_varejo("Varejo") is True
    assert ind.e_varejo("Mineração e Siderurgia") is False
    assert ind.e_tecnologia("Tecnologia") is True
    assert ind.e_tecnologia("Varejo") is False
    # Vazio/None nunca casa com nada (mesmo padrão de valuation_setorial.py).
    assert ind.e_varejo(None, "") is False


def test_montar_contexto_setorial_commodity_calcula_margem_ebitda_historica_real():
    with patch("data.coordenador_central.indicadores_setoriais.prices.obter_historico_financeiro_anual",
               return_value=_HISTORICO_PETR4):
        ctx = ind.montar_contexto_setorial("PETR4", "Petróleo e Gás")
    assert ctx["aplica"] is True
    assert ctx["setor_contexto"] == "COMMODITY"
    margem = ctx["indicadores"]["margem_ebitda_historica"]
    assert margem["disponivel"] is True
    assert margem["anos"] == [2025, 2024, 2023, 2022]
    # EBITDA 2025 = 180bi + 40bi = 220bi; margem = 220/427 ~ 51,52%.
    assert margem["atual_pct"] == pytest.approx(51.52, abs=0.05)
    assert len(margem["serie_pct"]) == 4
    assert margem["situacao_vs_media_historica"] in (
        "ACIMA_DA_MEDIA_HISTORICA", "ABAIXO_DA_MEDIA_HISTORICA", "PROXIMA_DA_MEDIA_HISTORICA",
    )
    assert ctx["lacunas_documentadas"]  # lacuna do ciclo de commodity sempre citada


def test_margem_ebitda_historica_indisponivel_quando_da_falta_em_todos_os_anos():
    """Caso real de VALE3 (2026-12-15): D&A vem None em todo o histórico
    retornado pelo yfinance - nunca estimado, `disponivel=False` com
    motivo real, não um 0% fabricado."""
    with patch("data.coordenador_central.indicadores_setoriais.prices.obter_historico_financeiro_anual",
               return_value=_HISTORICO_VALE3_SEM_DA):
        ctx = ind.montar_contexto_setorial("VALE3", "Mineração e Siderurgia")
    margem = ctx["indicadores"]["margem_ebitda_historica"]
    assert margem["disponivel"] is False
    assert margem["atual_pct"] is None
    assert margem["serie_pct"] == []
    assert "indisponível" in margem["motivo"] or "retornados" in margem["motivo"]


def test_margem_ebitda_historica_quando_fonte_falhou_por_completo():
    with patch("data.coordenador_central.indicadores_setoriais.prices.obter_historico_financeiro_anual",
               return_value=_HISTORICO_INDISPONIVEL):
        ctx = ind.montar_contexto_setorial("XPTO3", "Petróleo e Gás")
    margem = ctx["indicadores"]["margem_ebitda_historica"]
    assert margem["disponivel"] is False
    assert margem["motivo"] == _HISTORICO_INDISPONIVEL["motivo"]


def test_montar_contexto_setorial_varejo_usa_giro_de_ativos_real():
    # Giro de ativos REAL de MGLU3 (2026-12-15, obter_fundamentos_avancados).
    fund_avancados_mglu3 = {"giro_ativos": 1.0208969876361993, "cagr_receita_3a_pct": None,
                             "anos_disponiveis_receita": []}
    with patch("data.coordenador_central.indicadores_setoriais.prices.obter_fundamentos_avancados",
               return_value=fund_avancados_mglu3):
        ctx = ind.montar_contexto_setorial("MGLU3", "Varejo",
                                            fundamentos_historicos={"disponivel": False, "motivo": "sem CVM"})
    assert ctx["aplica"] is True
    assert ctx["setor_contexto"] == "VAREJO"
    assert ctx["indicadores"]["giro_ativos"] == pytest.approx(1.0209, abs=0.001)
    assert ctx["indicadores"]["roic_historico"]["disponivel"] is False
    assert "Same Store Sales" in ctx["lacunas_documentadas"][0]


def test_montar_contexto_setorial_varejo_repassa_roic_historico_ja_calculado():
    """roic_historico vem de `fundamentos_historicos` (já calculado pelo
    fluxo do Comitê via serie_historica_br) - este módulo nunca chama a
    CVM diretamente, só reaproveita o que já chegou pronto."""
    historico_br = {"disponivel": True, "roic_pct": {"serie": [4.2, 3.5, 6.6, 5.0], "tendencia": "ESTABILIDADE"}}
    with patch("data.coordenador_central.indicadores_setoriais.prices.obter_fundamentos_avancados",
               return_value={"giro_ativos": 0.8}):
        ctx = ind.montar_contexto_setorial("LREN3", "Varejo", fundamentos_historicos=historico_br)
    roic = ctx["indicadores"]["roic_historico"]
    assert roic["disponivel"] is True
    assert roic["serie_pct"] == [4.2, 3.5, 6.6, 5.0]
    assert roic["tendencia"] == "ESTABILIDADE"


def test_montar_contexto_setorial_tecnologia_usa_cagr_receita_real():
    # CAGR REAL de TOTS3 (2026-12-15, obter_fundamentos_avancados).
    fund_avancados_tots3 = {"cagr_receita_3a_pct": 15.021868810152661,
                             "anos_disponiveis_receita": [2025, 2024, 2023, 2022], "giro_ativos": None}
    with patch("data.coordenador_central.indicadores_setoriais.prices.obter_fundamentos_avancados",
               return_value=fund_avancados_tots3):
        ctx = ind.montar_contexto_setorial("TOTS3", "Tecnologia")
    assert ctx["aplica"] is True
    assert ctx["setor_contexto"] == "TECNOLOGIA"
    assert ctx["indicadores"]["cagr_receita_3a_pct"] == pytest.approx(15.02, abs=0.01)
    assert ctx["indicadores"]["anos_disponiveis_receita"] == [2025, 2024, 2023, 2022]
    assert "unit economics" in ctx["lacunas_documentadas"][0]


def test_montar_contexto_setorial_fora_de_escopo_nao_aplica():
    """Utilities/Imobiliário/Seguradoras e qualquer outro setor fora dos
    3 desta missão - 'aplica=False', nunca um bloqueio novo."""
    for setor in ("Energia Elétrica", "Shoppings e Imóveis", "Seguros", "Bancos", None, ""):
        ctx = ind.montar_contexto_setorial("QUALQUER3", setor)
        assert ctx == {"aplica": False, "setor_contexto": None, "indicadores": {}, "lacunas_documentadas": []}


def test_montar_contexto_setorial_ticker_vazio_nao_aplica():
    assert ind.montar_contexto_setorial("", "Varejo")["aplica"] is False
    assert ind.montar_contexto_setorial(None, "Varejo")["aplica"] is False


# ---------------------------------------------------------------------
# Integração com fluxos.py:_anexar_contexto_setorial - ADITIVO, nunca
# toca em dcf_operacional/sinal_comite já montados; falha isolada vira
# aplica=False com motivo, nunca propaga.
# ---------------------------------------------------------------------

def test_anexar_contexto_setorial_e_aditivo_e_nao_toca_outras_chaves():
    consolidado = {"sinal_comite": {"preco_alvo_modelo": 42.0}, "dcf_operacional": {"disponivel": True}}
    resultados = {
        "analise_ticker": {
            "dados": {
                "fundamentos": {"setor": "Varejo"},
                "fundamentos_historicos": {"disponivel": False, "motivo": "sem CVM"},
            },
        },
    }
    with patch("data.coordenador_central.indicadores_setoriais.prices.obter_fundamentos_avancados",
               return_value={"giro_ativos": 0.9}):
        fluxos._anexar_contexto_setorial(consolidado, resultados, "LREN3")
    assert consolidado["sinal_comite"] == {"preco_alvo_modelo": 42.0}
    assert consolidado["dcf_operacional"] == {"disponivel": True}
    assert consolidado["contexto_setorial"]["aplica"] is True
    assert consolidado["contexto_setorial"]["setor_contexto"] == "VAREJO"


def test_anexar_contexto_setorial_falha_isolada_vira_aplica_false_sem_propagar():
    consolidado = {"sinal_comite": {"preco_alvo_modelo": 10.0}}
    resultados = {"analise_ticker": {"dados": {"fundamentos": {"setor": "Varejo"}}}}
    with patch("data.coordenador_central.indicadores_setoriais.prices.obter_fundamentos_avancados",
               side_effect=RuntimeError("falha de rede simulada")):
        fluxos._anexar_contexto_setorial(consolidado, resultados, "LREN3")
    assert consolidado["sinal_comite"] == {"preco_alvo_modelo": 10.0}
    assert consolidado["contexto_setorial"]["aplica"] is False
    assert "motivo" in consolidado["contexto_setorial"]

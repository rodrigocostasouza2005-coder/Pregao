# -*- coding: utf-8 -*-
"""Framework de red flags de qualidade contábil (Fase 3, módulo M2,
2026-12-15) - data/coordenador_central/qualidade_contabil.py. Regra
testada em TODO caso: nenhum red flag aqui pode setar
`disponivel=False`/bloquear nada - são sempre alertas informativos
anexados, nunca um bloqueio novo (os 2 únicos bloqueios reais do
projeto continuam em premissas_operacional.py/dcf_operacional.py,
intocados por esta missão)."""
from unittest.mock import patch

import pytest

from data.coordenador_central import qualidade_contabil as qc


def _historico(anos, **series):
    """'anos' do mais recente pro mais antigo (mesma convenção real de
    data/prices.py:obter_historico_financeiro_anual); séries omitidas
    viram listas de None do mesmo tamanho."""
    n = len(anos)
    base = {"disponivel": True, "motivo": None, "anos": anos}
    for campo in ("receita", "ebit", "capex", "net_income", "fco", "interest_expense"):
        base[campo] = series.get(campo, [None] * n)
    return base


# ---------------------------------------------------------------------------
# Red flag 1: divergência lucro x caixa (Net Income > FCO consistente)
# ---------------------------------------------------------------------------

def test_alerta_lucro_maior_que_caixa_em_todos_os_anos():
    historico = _historico(
        [2025, 2024, 2023, 2022],
        net_income=[130.0, 120.0, 110.0, 100.0],
        fco=[90.0, 85.0, 80.0, 75.0],
    )
    r = qc.calcular_alertas_qualidade("TESTE", historico=historico)
    assert r["disponivel"] is True
    tipos = [a["tipo"] for a in r["alertas"]]
    assert qc.TIPO_ALERTA_LUCRO_CAIXA in tipos
    alerta = next(a for a in r["alertas"] if a["tipo"] == qc.TIPO_ALERTA_LUCRO_CAIXA)
    assert alerta["severidade"] == "alerta"  # nunca "bloqueio"


def test_sem_alerta_lucro_caixa_quando_caixa_as_vezes_supera_lucro():
    historico = _historico(
        [2025, 2024, 2023, 2022],
        net_income=[130.0, 120.0, 110.0, 100.0],
        fco=[150.0, 85.0, 80.0, 75.0],  # 2025: FCO > lucro - quebra a consistência
    )
    r = qc.calcular_alertas_qualidade("TESTE", historico=historico)
    tipos = [a["tipo"] for a in r["alertas"]]
    assert qc.TIPO_ALERTA_LUCRO_CAIXA not in tipos


def test_sem_alerta_lucro_caixa_com_menos_de_3_pontos():
    historico = _historico(
        [2025, 2024], net_income=[130.0, 120.0], fco=[90.0, 85.0],
    )
    r = qc.calcular_alertas_qualidade("TESTE", historico=historico)
    tipos = [a["tipo"] for a in r["alertas"]]
    assert qc.TIPO_ALERTA_LUCRO_CAIXA not in tipos


# ---------------------------------------------------------------------------
# Red flag 2: cobertura de juros deteriorando
# ---------------------------------------------------------------------------

def test_alerta_cobertura_juros_caindo_e_abaixo_do_limiar():
    # cronológico: 2022->2025; cobertura = ebit/|interest_expense|
    # 2022: 10/2=5.0 · 2023: 9/3=3.0 · 2024: 8/4.5=1.78 · 2025: 7/6=1.167
    historico = _historico(
        [2025, 2024, 2023, 2022],
        ebit=[7.0, 8.0, 9.0, 10.0],
        interest_expense=[6.0, 4.5, 3.0, 2.0],
    )
    r = qc.calcular_alertas_qualidade("TESTE", historico=historico)
    tipos = [a["tipo"] for a in r["alertas"]]
    assert qc.TIPO_ALERTA_COBERTURA_JUROS in tipos
    alerta = next(a for a in r["alertas"] if a["tipo"] == qc.TIPO_ALERTA_COBERTURA_JUROS)
    assert alerta["evidencia"]["cobertura_juros"][-1] < qc.LIMIAR_COBERTURA_JUROS_RISCO


def test_sem_alerta_cobertura_juros_quando_cai_mas_fica_acima_do_limiar():
    # mesma queda consistente, mas termina em 2.0x (>= 1.5x) - não dispara.
    historico = _historico(
        [2025, 2024, 2023, 2022],
        ebit=[8.0, 8.5, 9.0, 10.0],
        interest_expense=[4.0, 3.0, 2.25, 2.0],  # coberturas: 5.0, 4.0, 3.0, 2.0 (2022->2025)
    )
    r = qc.calcular_alertas_qualidade("TESTE", historico=historico)
    tipos = [a["tipo"] for a in r["alertas"]]
    assert qc.TIPO_ALERTA_COBERTURA_JUROS not in tipos


def test_sem_alerta_cobertura_juros_quando_nao_cai_consistentemente():
    # Cronológico (2022->2025): cobertura 5,0 -> 3,0 -> 4,0 (bump) -> 1,25
    # - cai no geral, mas NÃO é monotônica (sobe em 2024 antes de cair de
    # novo em 2025) - não deve disparar, mesmo terminando abaixo do limiar.
    historico = _historico(
        [2025, 2024, 2023, 2022],
        ebit=[10.0, 8.0, 9.0, 10.0],
        interest_expense=[8.0, 2.0, 3.0, 2.0],
    )
    r = qc.calcular_alertas_qualidade("TESTE", historico=historico)
    tipos = [a["tipo"] for a in r["alertas"]]
    assert qc.TIPO_ALERTA_COBERTURA_JUROS not in tipos


# ---------------------------------------------------------------------------
# Red flag 3: CAPEX estrutural alto (mesmo padrão real do RAIL3/#451)
# ---------------------------------------------------------------------------

def test_alerta_capex_estrutural_alto_padrao_rail3_real():
    # CAPEX/receita real do RAIL3 (docs/investigacao-capex-estrutural-
    # rail3-20261214.md, seção 1): 27,6% -> 33,7% -> 39,4% -> 44,0%
    # (2022->2025), alta estritamente monotônica nos 4 anos.
    historico = _historico(
        [2025, 2024, 2023, 2022],
        receita=[13847.8, 13936.4, 10937.7, 9841.5],
        capex=[6096.3, 5492.7, 3689.9, 2717.7],
    )
    r = qc.calcular_alertas_qualidade("RAIL3", historico=historico)
    tipos = [a["tipo"] for a in r["alertas"]]
    assert qc.TIPO_ALERTA_CAPEX_ESTRUTURAL in tipos
    alerta = next(a for a in r["alertas"] if a["tipo"] == qc.TIPO_ALERTA_CAPEX_ESTRUTURAL)
    assert alerta["severidade"] == "alerta"
    razoes = alerta["evidencia"]["capex_sobre_receita"]
    assert razoes == sorted(razoes)  # estritamente crescente, cronológico


def test_sem_alerta_capex_quando_ha_recuo_no_meio_da_serie():
    historico = _historico(
        [2025, 2024, 2023, 2022],
        receita=[100.0, 100.0, 100.0, 100.0],
        capex=[30.0, 20.0, 25.0, 15.0],  # 2023 recua frente a 2024 - quebra a consistência
    )
    r = qc.calcular_alertas_qualidade("TESTE", historico=historico)
    tipos = [a["tipo"] for a in r["alertas"]]
    assert qc.TIPO_ALERTA_CAPEX_ESTRUTURAL not in tipos


def test_tickers_saudaveis_sem_nenhum_alerta_a_toa():
    # Caso saudável sintético (inspirado em SBSP3/VAMO3/WEGE3 reais da
    # investigação): lucro abaixo do caixa operacional, cobertura de
    # juros alta e estável, CAPEX/receita baixo e estável - nenhum dos 3
    # red flags deve disparar.
    historico = _historico(
        [2025, 2024, 2023, 2022],
        receita=[100.0, 95.0, 90.0, 85.0],
        ebit=[20.0, 19.0, 18.0, 17.0],
        capex=[3.0, 2.9, 2.8, 2.7],
        net_income=[12.0, 11.0, 10.5, 10.0],
        fco=[18.0, 17.0, 16.0, 15.0],
        interest_expense=[1.0, 1.0, 1.0, 1.0],
    )
    r = qc.calcular_alertas_qualidade("SAUDAVEL", historico=historico)
    assert r["disponivel"] is True
    assert r["alertas"] == []


# ---------------------------------------------------------------------------
# Disponibilidade / robustez
# ---------------------------------------------------------------------------

def test_historico_indisponivel_vira_disponivel_false_com_motivo_sem_lancar_excecao():
    r = qc.calcular_alertas_qualidade("TESTE", historico={"disponivel": False, "motivo": "sem dado"})
    assert r["disponivel"] is False
    assert r["motivo"] == "sem dado"
    assert r["alertas"] == []


def test_busca_proprio_historico_quando_nao_fornecido():
    historico_fake = _historico(
        [2025, 2024, 2023], net_income=[10.0, 9.0, 8.0], fco=[5.0, 4.0, 3.0],
    )
    with patch.object(qc.prices, "obter_historico_financeiro_anual", return_value=historico_fake) as mock_fn:
        r = qc.calcular_alertas_qualidade("TESTE")
    mock_fn.assert_called_once_with("TESTE")
    assert r["disponivel"] is True
    assert any(a["tipo"] == qc.TIPO_ALERTA_LUCRO_CAIXA for a in r["alertas"])


def test_excecao_na_busca_de_historico_nao_propaga():
    with patch.object(qc.prices, "obter_historico_financeiro_anual", side_effect=RuntimeError("boom")):
        r = qc.calcular_alertas_qualidade("TESTE")
    assert r["disponivel"] is False
    assert "boom" in r["motivo"]
    assert r["alertas"] == []


def test_nenhum_red_flag_pode_setar_disponivel_false_no_resultado_em_si():
    # Mesmo no cenário com TODOS os 3 red flags disparando, 'disponivel'
    # continua True (red flags nunca bloqueiam) - diferente dos 2 guards
    # reais (premissas_operacional.py/dcf_operacional.py), que setam
    # disponivel=False quando disparam.
    historico = _historico(
        [2025, 2024, 2023, 2022],
        receita=[100.0, 90.0, 80.0, 70.0],
        ebit=[7.0, 8.0, 9.0, 10.0],
        capex=[40.0, 30.0, 20.0, 10.0],
        net_income=[15.0, 14.0, 13.0, 12.0],
        fco=[10.0, 9.0, 8.0, 7.0],
        interest_expense=[6.0, 4.5, 3.0, 2.0],
    )
    r = qc.calcular_alertas_qualidade("TESTE", historico=historico)
    assert r["disponivel"] is True
    assert len(r["alertas"]) == 3
    assert all(a["severidade"] == "alerta" for a in r["alertas"])

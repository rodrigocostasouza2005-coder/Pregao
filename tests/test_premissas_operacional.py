# -*- coding: utf-8 -*-
"""Alimentador automático do DCF operacional (data/coordenador_central/
premissas_operacional.py) - missão "integração DCF operacional"
(2026-12-11/14, Fase 2.2, ver docs/auditoria-valuation-institucional-
nucleo-dcf-wacc-20261211.md). Fundamentos e histórico anual (yfinance
income_stmt/cashflow) usados como fixtures abaixo são REAIS, medidos
contra rede real em 2026-12-14 nesta missão - zero rede real NESTE
arquivo: data.macro é sempre mockado (mesmo padrão de test_premissas_
automaticas.py) e data/prices.py:obter_historico_financeiro_anual é
mockado com os valores JÁ medidos (nunca um número inventado pra
fixture de teste)."""
import statistics
import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.coordenador_central import premissas_automaticas as pa
from data.coordenador_central import premissas_operacional as po
from data.coordenador_central.dcf_operacional import calcular_dcf_operacional, resolver_margem_ebit_implicita

_CURVA_PRE_FAKE = pd.DataFrame({
    "dias_uteis": [21, 252, 1260, 2520],
    "taxa_aa_pct": [13.75, 13.59, 14.21, 14.37],
    "data_referencia": ["2026-11-27"] * 4,
})
_FOCUS_IPCA_FAKE = pd.DataFrame({
    "ano_referencia": [2026, 2027, 2028],
    "mediana_pct": [5.15, 5.12, 4.00],
})

# Fundamentos reais de RADL3 (medidos em 2026-12-14, via data/radar.py:
# linha_valuation) - não-financeira, caminho DCF; usada como caso
# "feliz" (os 5 vetores + alíquota são todos calculáveis a partir do
# histórico real).
_FUNDAMENTOS_RADL3 = {
    "setor": "Saúde", "moeda": "BRL", "moeda_fonte": "BRL", "preco": 15.729999542236328,
    "valor_mercado": 27504474112, "divida_liquida": 8205437824, "ebitda": 3808123904,
    "beta": 1.2868494725303186, "roe": 19.725001, "payout_ratio": 0.4078,
    "fluxo_caixa_livre": 1747230464, "consultado_em": "2026-12-14T10:22:03-03:00",
}
_HISTORICO_RADL3 = {
    "disponivel": True, "motivo": None, "anos": [2025, 2024, 2023, 2022],
    "receita": [44250449000.0, 38871522000.0, 33973790000.0, 29067380000.0],
    "ebit": [2514058000.0, 2231720000.0, 1954480000.0, 1752432000.0],
    "depreciacao_amortizacao": [1048929000.0, 911965000.0, 797690000.0, 700166000.0],
    "capex": [1402977000.0, 1283653000.0, 1304581000.0, 1188782000.0],
    "variacao_capital_giro_consumo": [814218000.0, 178173000.0, 1465364000.0, 962608000.0],
    "tax_provision": [147812000.0, 207621000.0, 129550000.0, 178241000.0],
    "pretax_income": [1448055000.0, 1418994000.0, 1216693000.0, 1193209000.0],
    "fonte": "yfinance (income_stmt/cashflow, anual)",
}

# Fundamentos reais de PETR4 (medidos em 2026-12-14) - achado real desta
# missão: o income_stmt ANUAL do yfinance pra este ticker reporta
# 'Operating Revenue' (R$89,2bi) MUITO abaixo do EBITDA já reportado
# por tk.info pro MESMO ticker (R$269,6bi) - contabilmente impossível,
# confirma inconsistência de escala nos dados estruturais anuais do
# yfinance especificamente pra PETR4.SA nesta checagem. Usado pra travar
# a regressão do guard em montar_premissas_dcf_operacional que bloqueia
# em vez de calcular um preço-alvo fabricado a partir desse dado.
_FUNDAMENTOS_PETR4 = {
    "setor": "Petróleo e Gás", "moeda": "BRL", "moeda_fonte": "BRL", "preco": 39.970001220703125,
    "valor_mercado": 546129543168, "divida_liquida": 299869011968, "ebitda": 269578993664,
    "beta": 0.6005504262178393, "roe": 30.236998, "payout_ratio": 0.3339,
    "fluxo_caixa_livre": 115579871232, "consultado_em": "2026-12-14T10:22:15-03:00",
}
_HISTORICO_PETR4 = {
    "disponivel": True, "motivo": None, "anos": [2025, 2024, 2023, 2022],
    "receita": [89195000000.0, 91416000000.0, 102409000000.0, 124474000000.0],
    "ebit": [30891000000.0, 14983000000.0, 39012000000.0, 56715000000.0],
    "depreciacao_amortizacao": [15147000000.0, 12479000000.0, 13280000000.0, 13218000000.0],
    "capex": [19521000000.0, 14644000000.0, 12114000000.0, 9581000000.0],
    "variacao_capital_giro_consumo": [4456000000.0, 3689000000.0, 3815000000.0, 9173000000.0],
    "tax_provision": [7075000000.0, 3537000000.0, 10401000000.0, 16770000000.0],
    "pretax_income": [26795000000.0, 11142000000.0, 35396000000.0, 53525000000.0],
    "fonte": "yfinance (income_stmt/cashflow, anual)",
}

# Fundamentos/histórico reais de CSNA3 (medidos em 2026-12-14) - caso
# real de histórico INCOMPLETO: yfinance não reporta nenhuma linha de
# D&A (nem "Depreciation And Amortization") pra este ticker em nenhum
# dos 4 anos - ausência real da fonte, não falha de rede.
_FUNDAMENTOS_CSNA3 = {
    "setor": "Mineração e Siderurgia", "moeda": "BRL", "moeda_fonte": "BRL", "preco": 2.799999952316284,
    "valor_mercado": 3713062912, "divida_liquida": 42880790528, "ebitda": 5794569216,
    "beta": 1.7114920210788303, "roe": -21.279, "payout_ratio": 95.3245,
    "fluxo_caixa_livre": 836963968, "consultado_em": "2026-12-14T10:22:21-03:00",
}
_HISTORICO_CSNA3 = {
    "disponivel": True, "motivo": None, "anos": [2025, 2024, 2023, 2022],
    "receita": [51315548000.0, 50581428000.0, 51980417000.0, 51034214000.0],
    "ebit": [2708093000.0, 3057637000.0, 5205191000.0, 7194468000.0],
    "depreciacao_amortizacao": [None, None, None, None],
    "capex": [5935897000.0, 5494335000.0, 4408119000.0, 5376328000.0],
    "variacao_capital_giro_consumo": [1249204000.0, -4478756000.0, -4689666000.0, 4666683000.0],
    "tax_provision": [-172792000.0, -5208000.0, 632718000.0, 1958739000.0],
    "pretax_income": [-1679518000.0, -1543349000.0, 1035367000.0, 4126437000.0],
    "fonte": "yfinance (income_stmt/cashflow, anual)",
}


def _premissas_dcf_mock(**overrides):
    base = {
        "wacc": 0.15, "g_terminal": 0.069, "acoes": 1_748_536_297.0, "divida_liquida": 0.0,
        "moeda": "BRL", "fonte_premissas": "mock do motor agregado", "data_base": "2026-12-14",
        "motivo_bloqueio": None, "tipo_bloqueio": None, "metodo_wacc": "KE_PURO_FCFE_APROXIMADO",
        "classificacao_g": None,
    }
    base.update(overrides)
    return base


@pytest.fixture(autouse=True)
def _macro_mockado():
    """Mesmo padrão de test_premissas_automaticas.py: zero rede real -
    data.macro sempre mockado (usado só pelo caminho premissas_dcf=None,
    que chama pa.montar_premissas_dcf internamente)."""
    with patch.object(pa.macro, "obter_curva_pre", return_value=_CURVA_PRE_FAKE), \
         patch.object(pa.macro, "obter_focus_ipca", return_value=_FOCUS_IPCA_FAKE), \
         patch.object(pa.prices, "obter_payout_calculado",
                      return_value={"payout_ratio_calculado": None, "disponivel": False,
                                    "motivo": "mock padrão de teste - sem fallback real"}):
        yield


# ============================================================
# Propagação / curto-circuito (nunca uma 2a chamada de CAPM/rede)
# ============================================================

def test_propaga_motivo_e_tipo_quando_premissas_dcf_agregado_ja_bloqueada():
    bloqueada = {
        "motivo_bloqueio": "ROE sustentável negativo (mock).",
        "tipo_bloqueio": pa.TIPO_BLOQUEIO_REJEICAO_MODELO,
        "fonte_premissas": None, "data_base": "", "classificacao_g": None,
    }
    with patch.object(po.prices, "obter_historico_financeiro_anual") as mock_hist:
        r = po.montar_premissas_dcf_operacional("RADL3", _FUNDAMENTOS_RADL3, bloqueada)
    mock_hist.assert_not_called()  # nunca busca histórico se o Ke/g de origem já está bloqueado
    assert r["motivo_bloqueio"] is not None
    assert "ROE sustentável negativo" in r["motivo_bloqueio"]
    assert r["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_REJEICAO_MODELO


def test_bloqueia_banco_seguradora_sem_ebit_tradicional():
    fundamentos = dict(_FUNDAMENTOS_RADL3, setor="Seguros")
    with patch.object(po.prices, "obter_historico_financeiro_anual") as mock_hist:
        r = po.montar_premissas_dcf_operacional("BBSE3", fundamentos, _premissas_dcf_mock())
    mock_hist.assert_not_called()
    assert r["motivo_bloqueio"] is not None
    assert "COSIF" in r["motivo_bloqueio"]


def test_bloqueia_quando_acoes_indisponivel():
    premissas_dcf = _premissas_dcf_mock(acoes=None)
    fundamentos = dict(_FUNDAMENTOS_RADL3)
    fundamentos.pop("valor_mercado")
    with patch.object(po.prices, "obter_historico_financeiro_anual") as mock_hist:
        r = po.montar_premissas_dcf_operacional("RADL3", fundamentos, premissas_dcf)
    mock_hist.assert_not_called()
    assert r["motivo_bloqueio"] is not None
    assert "Ações implícitas" in r["motivo_bloqueio"]


def test_bloqueia_sem_divida_liquida_real():
    fundamentos = dict(_FUNDAMENTOS_RADL3)
    fundamentos.pop("divida_liquida")
    with patch.object(po.prices, "obter_historico_financeiro_anual") as mock_hist:
        r = po.montar_premissas_dcf_operacional("RADL3", fundamentos, _premissas_dcf_mock())
    mock_hist.assert_not_called()
    assert r["motivo_bloqueio"] is not None
    assert "Dívida líquida real" in r["motivo_bloqueio"]
    assert "FCFF" in r["motivo_bloqueio"]


def test_bloqueia_quando_historico_anual_indisponivel():
    with patch.object(po.prices, "obter_historico_financeiro_anual",
                       return_value={"disponivel": False, "motivo": "income_stmt vazio (mock).", "anos": []}):
        r = po.montar_premissas_dcf_operacional("RADL3", _FUNDAMENTOS_RADL3, _premissas_dcf_mock())
    assert r["motivo_bloqueio"] is not None
    assert "Histórico financeiro anual" in r["motivo_bloqueio"]


# ============================================================
# Reaproveitamento de Ke/g/ações - NUNCA recalculado por este módulo
# ============================================================

def test_reusa_wacc_g_terminal_acoes_do_premissas_dcf_sem_recalcular():
    premissas_dcf = _premissas_dcf_mock(wacc=0.1998, g_terminal=0.0690, acoes=1_748_536_297.0)
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3):
        r = po.montar_premissas_dcf_operacional("RADL3", _FUNDAMENTOS_RADL3, premissas_dcf)
    assert r["motivo_bloqueio"] is None
    assert r["wacc"] == premissas_dcf["wacc"]
    assert r["g_terminal"] == premissas_dcf["g_terminal"]
    assert r["acoes"] == premissas_dcf["acoes"]


def test_usa_divida_liquida_real_do_fundamentos_nao_a_zerada_do_agregado():
    """Diferente do motor agregado (que zera a dívida por tratar o FCF
    como proxy de FCFE) - aqui o fluxo é FCFF genuíno (NOPAT-based),
    então a dívida líquida REAL (fundamentos['divida_liquida']) é usada,
    nunca o 0.0 que premissas_dcf['divida_liquida'] carrega."""
    premissas_dcf = _premissas_dcf_mock(divida_liquida=0.0)
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3):
        r = po.montar_premissas_dcf_operacional("RADL3", _FUNDAMENTOS_RADL3, premissas_dcf)
    assert r["motivo_bloqueio"] is None
    assert r["divida_liquida"] == _FUNDAMENTOS_RADL3["divida_liquida"]
    assert r["divida_liquida"] != 0.0
    assert r["metodo_wacc"] == "KE_SOBRE_FCFF_DIVIDA_REAL"


# ============================================================
# WACC completo via Kd implícito (Fase 3, módulo M1, 2026-12-15) -
# _kd_implicito/_compor_wacc isolados + integração via
# montar_premissas_dcf_operacional (obter_fundamentos_avancados sempre
# mockado - zero rede real neste arquivo).
# ============================================================

def test_kd_implicito_none_quando_despesa_financeira_ausente():
    r = po._kd_implicito(None, 1_000_000.0)
    assert r["kd"] is None
    assert "despesa financeira" in r["motivo"]


def test_kd_implicito_none_quando_divida_bruta_ausente():
    r = po._kd_implicito(-50_000.0, None)
    assert r["kd"] is None


def test_kd_implicito_caso_trivial_divida_bruta_zero_ou_negativa():
    r = po._kd_implicito(-50_000.0, 0.0)
    assert r["kd"] is None
    assert "caso trivial" in r["motivo"]
    r2 = po._kd_implicito(-50_000.0, -10.0)
    assert r2["kd"] is None


def test_kd_implicito_usa_abs_da_despesa_financeira():
    # Interest Expense pode vir negativo (convenção de despesa) - kd
    # sempre positivo via abs(), nunca inverte o sinal do resultado.
    r = po._kd_implicito(-80_000.0, 1_000_000.0)
    assert r["kd"] == pytest.approx(0.08)


def test_kd_implicito_none_quando_resultado_nao_positivo():
    # despesa financeira "negativa" na convenção da fonte (receita
    # financeira líquida, não uma despesa real) -> abs() daria positivo
    # artificialmente; aqui cobrimos o caso em que o cálculo já dá <= 0
    # mesmo após abs (interest_expense == 0.0).
    r = po._kd_implicito(0.0, 1_000_000.0)
    assert r["kd"] is None
    assert "não positiva" in r["motivo"]


def test_compor_wacc_cai_pro_ke_puro_quando_kd_indisponivel():
    kd_info = {"kd": None, "motivo": "mock: Kd indisponível."}
    r = po._compor_wacc(ke=0.15, kd_info=kd_info, divida_bruta=1_000.0, valor_mercado=10_000.0, aliquota_impostos=0.30)
    assert r["wacc"] == 0.15
    assert r["metodo_wacc"] == "KE_SOBRE_FCFF_DIVIDA_REAL"
    assert r["motivo_kd_indisponivel"] == "mock: Kd indisponível."


def test_compor_wacc_caso_trivial_divida_bruta_zero_e_ke_puro_sem_vies():
    kd_info = {"kd": 0.10, "motivo": None}  # nunca deveria chegar aqui com kd preenchido e D=0, mas o guard cobre
    r = po._compor_wacc(ke=0.15, kd_info=kd_info, divida_bruta=0.0, valor_mercado=10_000.0, aliquota_impostos=0.30)
    assert r["wacc"] == 0.15
    assert r["metodo_wacc"] == "KE_SOBRE_FCFF_DIVIDA_REAL"
    assert r["peso_divida"] == 0.0
    assert r["peso_patrimonio"] == 1.0


def test_compor_wacc_kd_maior_ou_igual_ke_e_implausivel_cai_pro_ke_puro():
    """Achado real (ABEV3, 2026-12-15): base de dívida bruta pequena fez
    o Kd implícito sair > 100% a.a., maior que o próprio Ke - sem esta
    guarda, o WACC ponderado poderia superar o Ke (bug de sinal: dívida
    nunca é a fonte de capital mais cara numa estrutura real)."""
    kd_info = {"kd": 1.0022, "motivo": None}  # Kd implícito > 100% a.a. (artefato real, ABEV3)
    r = po._compor_wacc(ke=0.1491, kd_info=kd_info, divida_bruta=100.0, valor_mercado=9_000.0, aliquota_impostos=0.08)
    assert r["wacc"] == pytest.approx(0.1491)
    assert r["metodo_wacc"] == "KE_SOBRE_FCFF_DIVIDA_REAL"
    assert "não é economicamente plausível" in r["motivo_kd_indisponivel"]
    assert r["kd_usado"] is None


def test_compor_wacc_kd_igual_ke_tambem_implausivel():
    kd_info = {"kd": 0.15, "motivo": None}
    r = po._compor_wacc(ke=0.15, kd_info=kd_info, divida_bruta=100.0, valor_mercado=9_000.0, aliquota_impostos=0.10)
    assert r["wacc"] == pytest.approx(0.15)
    assert r["metodo_wacc"] == "KE_SOBRE_FCFF_DIVIDA_REAL"


def test_compor_wacc_pondera_estrutura_de_capital_e_fica_entre_ke_e_kd_apos_imposto():
    e, d = 7_000.0, 3_000.0
    ke, kd, aliquota = 0.20, 0.08, 0.30
    kd_info = {"kd": kd, "motivo": None}
    r = po._compor_wacc(ke=ke, kd_info=kd_info, divida_bruta=d, valor_mercado=e, aliquota_impostos=aliquota)
    esperado = (e / (e + d)) * ke + (d / (e + d)) * kd * (1 - aliquota)
    assert r["wacc"] == pytest.approx(esperado)
    assert r["metodo_wacc"] == "WACC_KD_IMPLICITO_YFINANCE"
    # Kd após imposto é menor que Ke (caso típico) -> WACC fica estritamente
    # entre Kd*(1-aliquota) e Ke, e sempre < Ke (nunca um bug de sinal).
    assert kd * (1 - aliquota) < r["wacc"] < ke
    assert r["peso_divida"] == pytest.approx(d / (e + d))
    assert r["peso_patrimonio"] == pytest.approx(e / (e + d))


# ============================================================
# Integração: WACC completo via montar_premissas_dcf_operacional
# (RAIL3-like - empresa alavancada - e caso trivial sem dívida bruta)
# ============================================================

# Fundamentos sintéticos "RAIL3-like" (estrutura alavancada, dívida
# líquida ~87% do valor de mercado - mesmo padrão citado na missão) -
# divida_bruta/interest_expense são valores ILUSTRATIVOS construídos
# pra validar a FÓRMULA (peso de capital/sinal do WACC), não uma
# medição de rede nesta suíte (a medição de rede real acontece na
# validação manual fora dos testes, documentada no PR).
_FUNDAMENTOS_ALAVANCADA = dict(
    _FUNDAMENTOS_RADL3,
    valor_mercado=10_000_000_000.0,
    divida_liquida=8_700_000_000.0,
    divida_bruta=9_500_000_000.0,
)


def test_wacc_completo_fica_abaixo_do_ke_puro_para_empresa_alavancada():
    """Caso típico (dívida mais barata que capital próprio, após
    benefício fiscal): WACC completo < Ke puro - nunca o contrário
    (bug de sinal)."""
    ke = 0.1998
    premissas_dcf = _premissas_dcf_mock(wacc=ke, g_terminal=0.0690, acoes=1_748_536_297.0)
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3), \
         patch.object(po.prices, "obter_fundamentos_avancados",
                      return_value={"interest_expense": -950_000_000.0}):
        r = po.montar_premissas_dcf_operacional("RAIL3", _FUNDAMENTOS_ALAVANCADA, premissas_dcf)
    assert r["motivo_bloqueio"] is None
    assert r["metodo_wacc"] == "WACC_KD_IMPLICITO_YFINANCE"
    assert r["kd_implicito"] == pytest.approx(950_000_000.0 / 9_500_000_000.0)
    assert r["ke_puro"] == pytest.approx(ke)
    assert r["wacc"] < r["ke_puro"]
    assert r["peso_divida_wacc"] > 0.0


def test_wacc_completo_sem_divida_bruta_cai_pro_ke_puro_sem_chamar_avancados():
    """Fixtures já existentes (RADL3 sem divida_bruta no dict de
    fundamentos) continuam no comportamento Ke puro de sempre - nunca
    dispara a chamada nova a obter_fundamentos_avancados quando a
    dívida bruta já está ausente (custo de rede evitado)."""
    premissas_dcf = _premissas_dcf_mock(wacc=0.1998, g_terminal=0.0690, acoes=1_748_536_297.0)
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3), \
         patch.object(po.prices, "obter_fundamentos_avancados") as mock_avancados:
        r = po.montar_premissas_dcf_operacional("RADL3", _FUNDAMENTOS_RADL3, premissas_dcf)
    mock_avancados.assert_not_called()
    assert r["motivo_bloqueio"] is None
    assert r["metodo_wacc"] == "KE_SOBRE_FCFF_DIVIDA_REAL"
    assert r["wacc"] == pytest.approx(0.1998)


def test_wacc_completo_falha_ao_buscar_avancados_nunca_bloqueia_cai_pro_ke_puro():
    fundamentos = dict(_FUNDAMENTOS_ALAVANCADA)
    premissas_dcf = _premissas_dcf_mock(wacc=0.1998, g_terminal=0.0690, acoes=1_748_536_297.0)
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3), \
         patch.object(po.prices, "obter_fundamentos_avancados", side_effect=RuntimeError("yfinance fora do ar")):
        r = po.montar_premissas_dcf_operacional("RAIL3", fundamentos, premissas_dcf)
    assert r["motivo_bloqueio"] is None
    assert r["metodo_wacc"] == "KE_SOBRE_FCFF_DIVIDA_REAL"
    assert r["wacc"] == pytest.approx(0.1998)


def test_wacc_completo_divida_bruta_zero_e_caso_trivial_wacc_igual_ke():
    fundamentos = dict(_FUNDAMENTOS_RADL3, divida_bruta=0.0)
    premissas_dcf = _premissas_dcf_mock(wacc=0.1998, g_terminal=0.0690, acoes=1_748_536_297.0)
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3), \
         patch.object(po.prices, "obter_fundamentos_avancados") as mock_avancados:
        r = po.montar_premissas_dcf_operacional("RADL3", fundamentos, premissas_dcf)
    mock_avancados.assert_not_called()  # divida_bruta <= 0 -> nem tenta buscar interest_expense
    assert r["motivo_bloqueio"] is None
    assert r["wacc"] == pytest.approx(0.1998)
    assert r["metodo_wacc"] == "KE_SOBRE_FCFF_DIVIDA_REAL"
    assert r["peso_divida_wacc"] == 0.0


def test_wacc_completo_nao_afeta_guard_de_patrimonio_negativo_preexistente():
    """O guard RAIL3 (#452, patrimônio negativo) continua funcionando -
    aqui com divida_liquida sintética grande o bastante pra estourar o
    valor da firma mesmo com o WACC completo (menor que Ke) calculado;
    o teste só confirma que o bloqueio dispara olhando pro resultado
    real do cálculo, não assume o número."""
    fundamentos = dict(_FUNDAMENTOS_ALAVANCADA, divida_liquida=500_000_000_000.0)
    premissas_dcf = _premissas_dcf_mock(wacc=0.1998, g_terminal=0.0690, acoes=1_748_536_297.0)
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3), \
         patch.object(po.prices, "obter_fundamentos_avancados",
                      return_value={"interest_expense": -950_000_000.0}):
        premissas_op = po.montar_premissas_dcf_operacional("RAIL3", fundamentos, premissas_dcf)
    assert premissas_op["motivo_bloqueio"] is None  # premissas em si calculam normalmente
    resultado = calcular_dcf_operacional(premissas_op, preco_atual=fundamentos["preco"])
    assert resultado["disponivel"] is False
    assert resultado["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_REJEICAO_MODELO


# ============================================================
# Gap de teste achado na auditoria independente da PR #457 (2026-12-15):
# nenhum teste existente exercitava resolver_margem_ebit_implicita (M4)
# em cima de um premissas_op com WACC COMPLETO via Kd implícito (M1) -
# cada peça era testada isoladamente (M1: wacc completo < ke_puro; M4:
# reverse lê p['wacc']), mas nunca a composição ponta a ponta pra uma
# empresa alavancada real. resolver_margem_ebit_implicita nunca lê
# 'ke_puro' (só 'wacc', repassado por dict(p) em _preco_em_delta_margem)
# - mas sem este teste, um refactor futuro que renomeasse/trocasse a
# chave usada por montar_premissas_dcf_operacional não seria pego por
# nenhum teste de regressão deste módulo.
# ============================================================

def test_reverse_operacional_usa_wacc_completo_do_m1_nao_ke_puro():
    """Empresa alavancada (fixture _FUNDAMENTOS_ALAVANCADA, mesmo padrão
    RAIL3-like dos testes de WACC completo acima): monta premissas_op
    reais (WACC completo < Ke puro, confirmado por
    test_wacc_completo_fica_abaixo_do_ke_puro_para_empresa_alavancada).
    Gera um preço de mercado sintético com o motor operacional
    descontado ao WACC completo (premissas_op tal como está) e confirma
    que resolver_margem_ebit_implicita reproduz delta≈0 - ou seja, usa de
    fato a MESMA taxa de desconto (completa) que gerou o preço, não uma
    Ke puro desatualizada. Prova por contraste: resolver com uma cópia
    das premissas em que 'wacc' foi trocado pelo Ke puro (mesmo dict,
    só essa chave diferente) sobre o MESMO preço-alvo exige um delta de
    margem POSITIVO e claramente diferente de zero (desconto maior =>
    preço-alvo menor no mesmo delta => precisa de mais margem pra
    alcançar o mesmo preço) - confirma que as duas taxas levam a
    respostas diferentes, logo o resultado com premissas_op reais não é
    uma coincidência numérica."""
    ke = 0.1998
    premissas_dcf = _premissas_dcf_mock(wacc=ke, g_terminal=0.0690, acoes=1_748_536_297.0)
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3), \
         patch.object(po.prices, "obter_fundamentos_avancados",
                      return_value={"interest_expense": -950_000_000.0}):
        premissas_op = po.montar_premissas_dcf_operacional("RAIL3", _FUNDAMENTOS_ALAVANCADA, premissas_dcf)
    assert premissas_op["motivo_bloqueio"] is None
    assert premissas_op["metodo_wacc"] == "WACC_KD_IMPLICITO_YFINANCE"
    assert premissas_op["wacc"] < premissas_op["ke_puro"]

    preco_sintetico = calcular_dcf_operacional(premissas_op)["preco_alvo"]

    resultado_wacc_completo = resolver_margem_ebit_implicita(premissas_op, preco_sintetico)
    assert resultado_wacc_completo["disponivel"] is True
    assert resultado_wacc_completo["delta_margem_ebit_implicito_pp"] == pytest.approx(0.0, abs=1e-2)

    premissas_op_com_ke_puro = dict(premissas_op, wacc=premissas_op["ke_puro"])
    resultado_ke_puro = resolver_margem_ebit_implicita(premissas_op_com_ke_puro, preco_sintetico)
    assert resultado_ke_puro["disponivel"] is True
    assert resultado_ke_puro["delta_margem_ebit_implicito_pp"] > 1.0  # claramente != 0, prova do contraste


# ============================================================
# Achado real: guarda de consistência EBITDA > receita (PETR4)
# ============================================================

def test_guarda_bloqueia_quando_ebitda_reportado_excede_receita_extraida():
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_PETR4):
        r = po.montar_premissas_dcf_operacional("PETR4", _FUNDAMENTOS_PETR4, _premissas_dcf_mock())
    assert r["motivo_bloqueio"] is not None
    assert "impossível" in r["motivo_bloqueio"]
    assert "EBITDA" in r["motivo_bloqueio"]


# ============================================================
# Achado real: histórico incompleto (CSNA3, sem D&A)
# ============================================================

def test_bloqueia_quando_da_historico_ausente_csna3():
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_CSNA3):
        r = po.montar_premissas_dcf_operacional("CSNA3", _FUNDAMENTOS_CSNA3, _premissas_dcf_mock())
    assert r["motivo_bloqueio"] is not None
    assert "Depreciação" in r["motivo_bloqueio"]


# ============================================================
# Regra de derivação dos 5 vetores (RADL3, histórico real)
# ============================================================

def test_vetor_crescimento_receita_e_fade_linear_da_mediana_historica_ate_g_terminal():
    g_terminal = 0.0690
    premissas_dcf = _premissas_dcf_mock(g_terminal=g_terminal)
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3):
        r = po.montar_premissas_dcf_operacional("RADL3", _FUNDAMENTOS_RADL3, premissas_dcf)
    assert r["motivo_bloqueio"] is None
    receita = _HISTORICO_RADL3["receita"]
    crescimentos_yoy = [receita[i] / receita[i + 1] - 1 for i in range(len(receita) - 1)]
    taxa_inicial = statistics.median(crescimentos_yoy)
    vetor = r["crescimento_receita"]
    assert len(vetor) == 5
    assert vetor[0] == pytest.approx(taxa_inicial)
    assert vetor[-1] == pytest.approx(g_terminal)
    # fade LINEAR: ano 3 (índice 2, meio do caminho) fica exatamente na
    # média aritmética entre taxa_inicial e g_terminal.
    assert vetor[2] == pytest.approx((taxa_inicial + g_terminal) / 2)


def test_vetores_margem_ebit_da_capex_capital_giro_sao_constantes_na_mediana_historica():
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3):
        r = po.montar_premissas_dcf_operacional("RADL3", _FUNDAMENTOS_RADL3, _premissas_dcf_mock())
    assert r["motivo_bloqueio"] is None
    receita = _HISTORICO_RADL3["receita"]
    ebit = _HISTORICO_RADL3["ebit"]
    da = _HISTORICO_RADL3["depreciacao_amortizacao"]
    capex = _HISTORICO_RADL3["capex"]
    consumo_cg = _HISTORICO_RADL3["variacao_capital_giro_consumo"]

    margem_mediana = statistics.median(e / rc for e, rc in zip(ebit, receita))
    da_mediana = statistics.median(d / rc for d, rc in zip(da, receita))
    capex_mediana = statistics.median(c / rc for c, rc in zip(capex, receita))
    razoes_cg = [
        consumo_cg[i] / (receita[i] - receita[i + 1])
        for i in range(len(receita) - 1)
    ]
    cg_mediana = statistics.median(razoes_cg)

    assert r["margem_ebit"] == [pytest.approx(margem_mediana)] * 5
    assert r["da_sobre_receita"] == [pytest.approx(da_mediana)] * 5
    assert r["capex_sobre_receita"] == [pytest.approx(capex_mediana)] * 5
    assert r["capital_giro_sobre_receita_incremental"] == [pytest.approx(cg_mediana)] * 5


def test_aliquota_impostos_so_considera_anos_com_lucro_antes_de_impostos_positivo():
    # CSNA3 tem 2 anos de prejuízo (pretax negativo) e 2 anos de lucro -
    # usa SÓ os 2 anos de lucro real, nunca inventa uma alíquota pros
    # anos de prejuízo. D&A ausente bloquearia o fluxo oficial (ver
    # teste acima) - aqui isolamos só a regra da alíquota, chamando
    # _construir_vetores_operacionais diretamente com D&A sintético
    # só pra não bloquear antes de chegar na alíquota.
    historico = dict(_HISTORICO_CSNA3, depreciacao_amortizacao=[1.0, 1.0, 1.0, 1.0])
    vetores = po._construir_vetores_operacionais(historico, g_terminal=0.069)
    assert vetores["motivo"] is None
    tax_provision = _HISTORICO_CSNA3["tax_provision"]
    pretax = _HISTORICO_CSNA3["pretax_income"]
    aliquotas_esperadas = [tp / pt for tp, pt in zip(tax_provision, pretax) if pt > 0]
    assert len(aliquotas_esperadas) == 2
    assert vetores["aliquota_impostos"] == pytest.approx(statistics.median(aliquotas_esperadas))


def test_capital_giro_incremental_bloqueia_quando_nenhum_par_valido():
    """Nunca inventa o vetor: se não há nenhum ano com ΔReceita != 0 e
    consumo de capital de giro real simultaneamente disponível, bloqueia
    com motivo explícito em vez de preencher com 0 ou média arbitrária."""
    historico = dict(_HISTORICO_RADL3, variacao_capital_giro_consumo=[None, None, None, None])
    vetores = po._construir_vetores_operacionais(historico, g_terminal=0.069)
    assert vetores["motivo"] is not None
    assert "capital de giro" in vetores["motivo"]


# ============================================================
# Ponta a ponta: premissas -> calcular_dcf_operacional (RADL3, real)
# ============================================================

def test_ponta_a_ponta_radl3_gera_preco_alvo_a_partir_de_dado_real():
    premissas_dcf = _premissas_dcf_mock(wacc=0.1998, g_terminal=0.0690, acoes=1_748_536_251.0)
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3):
        premissas_op = po.montar_premissas_dcf_operacional("RADL3", _FUNDAMENTOS_RADL3, premissas_dcf)
    assert premissas_op["motivo_bloqueio"] is None
    resultado = calcular_dcf_operacional(premissas_op, preco_atual=_FUNDAMENTOS_RADL3["preco"])
    assert resultado["disponivel"] is True
    assert len(resultado["projecao"]) == 5
    assert resultado["divida_liquida"] == _FUNDAMENTOS_RADL3["divida_liquida"]
    # upside/margem de segurança calculáveis porque preco_atual foi informado
    assert resultado["upside_pct"] is not None


def test_quando_premissas_dcf_nao_fornecida_calcula_via_montar_premissas_dcf_real():
    """premissas_dcf=None (uso standalone/testes) - esta função chama
    pa.montar_premissas_dcf por conta própria (macro mockada pela
    fixture autouse), nunca reimplementa a fórmula do CAPM."""
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3):
        r = po.montar_premissas_dcf_operacional("RADL3", _FUNDAMENTOS_RADL3, premissas_dcf=None)
    assert r["motivo_bloqueio"] is None
    esperado = pa.montar_premissas_dcf("RADL3", _FUNDAMENTOS_RADL3)
    assert r["wacc"] == pytest.approx(esperado["wacc"])
    assert r["g_terminal"] == pytest.approx(esperado["g_terminal"])


# ============================================================
# comparar_premissas_research_vs_modelo (Fase 2, parte A, 2026-12-14) -
# NUNCA alimenta o cálculo, só exibe research_premissas (texto livre
# extraído por IA) ao lado do vetor que o modelo já derivou do
# histórico real. Zero rede real aqui: listar_premissas sempre mockado
# (mesmo padrão de test_research_comparador.py).
# ============================================================

def _premissas_op_ok():
    with patch.object(po.prices, "obter_historico_financeiro_anual", return_value=_HISTORICO_RADL3):
        return po.montar_premissas_dcf_operacional(
            "RADL3", _FUNDAMENTOS_RADL3, _premissas_dcf_mock(wacc=0.1998, g_terminal=0.0690, acoes=1_748_536_251.0),
        )


def test_research_vazio_retorna_disponivel_false_sem_inventar_ausencia():
    """Regra inegociável do Rodrigo: research_premissas sem nenhuma linha
    pro ticker (caso mais comum hoje) nunca vira um dado fabricado - só
    disponivel=False com motivo explícito, mas o dado_historico_observado
    (vetor do modelo) continua presente, pois é independente."""
    premissas_op = _premissas_op_ok()
    with patch.object(po, "listar_premissas", return_value=[]):
        resultado = po.comparar_premissas_research_vs_modelo("RADL3", premissas_op)
    assert resultado["disponivel"] is False
    assert "nenhuma publicação" in resultado["motivo"]
    assert resultado["estimativa_externa_identificada"] == []
    assert resultado["dado_historico_observado"]["disponivel"] is True
    assert resultado["dado_historico_observado"]["crescimento_receita_ano1_pct"] == premissas_op["crescimento_receita"][0]
    assert resultado["dado_historico_observado"]["margem_ebit_mediana_pct"] == premissas_op["margem_ebit"][0]


def test_banco_research_fora_do_ar_nunca_lanca_excecao():
    premissas_op = _premissas_op_ok()
    with patch.object(po, "listar_premissas", return_value=None):
        resultado = po.comparar_premissas_research_vs_modelo("RADL3", premissas_op)
    assert resultado["disponivel"] is False
    assert "indisponível" in resultado["motivo"]


def test_consulta_research_falha_nunca_propaga_excecao():
    premissas_op = _premissas_op_ok()
    with patch.object(po, "listar_premissas", side_effect=RuntimeError("Supabase fora do ar")):
        resultado = po.comparar_premissas_research_vs_modelo("RADL3", premissas_op)
    assert resultado["disponivel"] is False
    assert "falhou" in resultado["motivo"]


def test_research_com_publicacao_monta_comparacao_lado_a_lado_sem_alterar_modelo():
    """Desde a Fase 3/M3 (2026-12-14), cada campo só entra na comparação
    automática se o gate de verificação (ver data/research/resumir.py:
    verificar_e_filtrar_premissas) tiver classificado aquele item como
    VERIFICADA - a publicação mock abaixo carrega esse metadado dentro de
    projecoes['_gate'] (coluna jsonb existente, sem schema novo)."""
    premissas_op = _premissas_op_ok()
    crescimento_antes = list(premissas_op["crescimento_receita"])
    publicacoes = [{
        "casa": "Genial Analisa", "data_publicacao": "2026-12-01",
        "projecoes": {
            "receita": "crescimento de 12% a.a.", "ebitda_margem": "margem de 22%", "lucro": None,
            "_gate": {
                "projecoes": {
                    "receita": {"status": "VERIFICADA", "citacao": "crescimento de 12% a.a."},
                    "ebitda_margem": {"status": "VERIFICADA", "citacao": "margem de 22%"},
                },
                "premissas": [{"texto": "ganho de market share em farma", "status": "VERIFICADA", "citacao": "..."}],
                "riscos": [],
            },
        },
        "premissas": ["ganho de market share em farma"], "recomendacao": "COMPRA", "link": "https://x/1",
    }]
    with patch.object(po, "listar_premissas", return_value=publicacoes):
        resultado = po.comparar_premissas_research_vs_modelo("RADL3", premissas_op)
    assert resultado["disponivel"] is True
    assert resultado["n_publicacoes_com_premissas"] == 1
    estimativa = resultado["estimativa_externa_identificada"][0]
    assert estimativa["casa"] == "Genial Analisa"
    assert estimativa["crescimento_ou_receita_mencionado"] == "crescimento de 12% a.a."
    assert estimativa["margem_ebitda_mencionada"] == "margem de 22%"
    assert estimativa["premissas_texto"] == ["ganho de market share em farma"]
    # nunca altera o dict já calculado pelo modelo
    assert premissas_op["crescimento_receita"] == crescimento_antes


def test_research_premissa_parcialmente_sustentada_nunca_entra_automatico():
    """Regra do Rodrigo (Fase 3/M3): PARCIALMENTE_SUSTENTADA é persistida
    (fica em research_premissas pra revisão humana), mas NUNCA tratada
    como confirmada por este consumidor automático - só VERIFICADA
    aparece em estimativa_externa_identificada."""
    premissas_op = _premissas_op_ok()
    publicacoes = [{
        "casa": "Genial Analisa", "data_publicacao": "2026-12-01",
        "projecoes": {
            "receita": "crescimento de 12% a.a.",
            "_gate": {"projecoes": {"receita": {"status": "PARCIALMENTE_SUSTENTADA"}}, "premissas": [], "riscos": []},
        },
        "premissas": [], "recomendacao": None, "link": "https://x/3",
    }]
    with patch.object(po, "listar_premissas", return_value=publicacoes):
        resultado = po.comparar_premissas_research_vs_modelo("RADL3", premissas_op)
    assert resultado["estimativa_externa_identificada"][0]["crescimento_ou_receita_mencionado"] is None


def test_research_linha_sem_metadado_de_gate_nunca_vira_verificada_por_omissao():
    """Linha gravada sem NENHUM metadado de gate (ex: caminho antigo, ou
    qualquer gap futuro) é tratada como status DESCONHECIDO - conservador
    de propósito, nunca assume VERIFICADA só por ausência de informação."""
    premissas_op = _premissas_op_ok()
    publicacoes = [{
        "casa": "Genial Analisa", "data_publicacao": "2026-12-01",
        "projecoes": {"receita": "crescimento de 12% a.a."},
        "premissas": ["premissa sem gate"], "recomendacao": None, "link": "https://x/4",
    }]
    with patch.object(po, "listar_premissas", return_value=publicacoes):
        resultado = po.comparar_premissas_research_vs_modelo("RADL3", premissas_op)
    estimativa = resultado["estimativa_externa_identificada"][0]
    assert estimativa["crescimento_ou_receita_mencionado"] is None
    assert estimativa["premissas_texto"] == []


def test_dcf_bloqueado_ainda_assim_tenta_mostrar_research_se_houver():
    """dado_historico_observado e estimativa_externa_identificada são
    independentes - DCF operacional bloqueado não impede de mostrar o
    que o research já tinha publicado (mas nunca finge ter vetor do
    modelo que não existe)."""
    bloqueado = po._bloqueado("EBIT histórico indisponível (mock).", "BRL", "2026-12-14")
    publicacoes = [{
        "casa": "XP Investimentos", "data_publicacao": "2026-11-20",
        "projecoes": {
            "receita": None, "ebitda_margem": None, "lucro": "crescimento de lucro de 8%",
            "_gate": {"projecoes": {"lucro": {"status": "VERIFICADA", "citacao": "..."}}, "premissas": [], "riscos": []},
        },
        "premissas": [], "recomendacao": "MANTER", "link": "https://x/2",
    }]
    with patch.object(po, "listar_premissas", return_value=publicacoes):
        resultado = po.comparar_premissas_research_vs_modelo("ITSA4", bloqueado)
    assert resultado["disponivel"] is True
    assert resultado["dado_historico_observado"]["disponivel"] is False
    assert "bloqueado" in resultado["dado_historico_observado"]["motivo"]
    assert resultado["estimativa_externa_identificada"][0]["lucro_mencionado"] == "crescimento de lucro de 8%"


def test_premissas_dcf_operacional_nao_fornecida():
    with patch.object(po, "listar_premissas", return_value=[]):
        resultado = po.comparar_premissas_research_vs_modelo("RADL3", None)
    assert resultado["dado_historico_observado"]["disponivel"] is False
    assert "não foram fornecidas" in resultado["dado_historico_observado"]["motivo"]


# ============================================================
# comparar_premissas_tres_fontes (Fase 3, módulo M4, 2026-12-15 - reverse
# DCF) - reaproveita comparar_premissas_research_vs_modelo (sem alterar
# seu comportamento, testado acima) e acrescenta a 3ª fonte,
# premissa_implicita_mercado. Zero rede real: listar_premissas sempre
# mockado (mesmo padrão da seção acima); os reverses em si (dcf.py/
# dcf_operacional.py) são puros, zero rede.
# ============================================================

def _premissas_dcf_agregado_completo(**overrides):
    base = {
        "fcf_base": 1_747_230_464.0,
        "crescimento_fcf_otimista": 0.0790,
        "crescimento_fcf_base": 0.0690,
        "crescimento_fcf_pessimista": 0.0590,
        "wacc": 0.1998, "g_terminal": 0.0690,
        "divida_liquida": 0.0, "acoes": 1_748_536_251.0,
        "moeda": "BRL", "fonte_premissas": "mock do motor agregado", "data_base": "2026-12-14",
        "motivo_bloqueio": None, "tipo_bloqueio": None, "metodo_wacc": "KE_PURO_FCFE_APROXIMADO",
        "classificacao_g": None,
    }
    base.update(overrides)
    return base


def test_tres_fontes_inclui_premissa_implicita_de_mercado_sem_alterar_research_vs_modelo():
    premissas_op = _premissas_op_ok()
    premissas_agregado = _premissas_dcf_agregado_completo()
    with patch.object(po, "listar_premissas", return_value=[]):
        comparacao_2_fontes = po.comparar_premissas_research_vs_modelo("RADL3", premissas_op)
        resultado = po.comparar_premissas_tres_fontes("RADL3", premissas_op, premissas_agregado, preco_atual=15.73)

    # As 2 fontes antigas continuam IDÊNTICAS (função irmã, não alterou o
    # contrato existente nem a função reaproveitada).
    assert resultado["dado_historico_observado"] == comparacao_2_fontes["dado_historico_observado"]
    assert resultado["estimativa_externa_identificada"] == comparacao_2_fontes["estimativa_externa_identificada"]
    assert resultado["disponivel"] == comparacao_2_fontes["disponivel"]

    mercado = resultado["premissa_implicita_mercado"]
    assert mercado["disponivel"] is True
    crescimento = mercado["crescimento_terminal_implicito_motor_agregado"]
    margem = mercado["margem_ebit_implicita_motor_operacional"]
    assert crescimento["disponivel"] is True
    assert margem["disponivel"] is True
    # Prova de round-trip de cada motor, repassada intacta.
    assert crescimento["preco_alvo_round_trip"] == pytest.approx(15.73, rel=1e-3)
    assert margem["preco_alvo_round_trip"] == pytest.approx(15.73, rel=1e-3)

    assert set(resultado["rotulos"]) == {
        "dado_historico_observado", "premissa_implicita_mercado", "estimativa_externa_identificada",
    }
    # Nenhuma das 3 fontes é rotulada como "melhor" - checagem textual da
    # nota metodológica (regra inegociável do Rodrigo).
    assert "nenhuma" in resultado["nota_metodologica"].lower()


def test_tres_fontes_sem_preco_atual_nao_tenta_bisseccao():
    premissas_op = _premissas_op_ok()
    premissas_agregado = _premissas_dcf_agregado_completo()
    with patch.object(po, "listar_premissas", return_value=[]):
        resultado = po.comparar_premissas_tres_fontes("RADL3", premissas_op, premissas_agregado, preco_atual=None)
    mercado = resultado["premissa_implicita_mercado"]
    assert mercado["disponivel"] is False
    assert mercado["crescimento_terminal_implicito_motor_agregado"]["disponivel"] is False
    assert mercado["margem_ebit_implicita_motor_operacional"]["disponivel"] is False


def test_tres_fontes_motor_agregado_bloqueado_banco_nao_tenta_bisseccao():
    """Banco/seguradora: nenhum dos 2 motores de DCF FCFF se aplica (ver
    valuation_setorial.py:metodo_adequado) - o reverse recusa de forma
    explícita em vez de tentar bisseção sobre premissas que não existem
    pra essa estrutura de capital."""
    bloqueado_operacional = po._bloqueado("instituição financeira - P/VP Gordon, não DCF FCFF.", "BRL", "2026-12-14")
    bloqueado_agregado = {"motivo_bloqueio": "instituição financeira - P/VP Gordon, não DCF FCFF.", "wacc": None}
    with patch.object(po, "listar_premissas", return_value=[]):
        resultado = po.comparar_premissas_tres_fontes("ITUB4", bloqueado_operacional, bloqueado_agregado, preco_atual=30.0)
    mercado = resultado["premissa_implicita_mercado"]
    assert mercado["disponivel"] is False
    assert "bloqueado" in mercado["crescimento_terminal_implicito_motor_agregado"]["motivo"]
    assert "bloqueado" in mercado["margem_ebit_implicita_motor_operacional"]["motivo"]


def test_tres_fontes_premissas_agregado_nao_fornecida():
    premissas_op = _premissas_op_ok()
    with patch.object(po, "listar_premissas", return_value=[]):
        resultado = po.comparar_premissas_tres_fontes("RADL3", premissas_op, None, preco_atual=15.73)
    mercado = resultado["premissa_implicita_mercado"]
    assert mercado["crescimento_terminal_implicito_motor_agregado"]["disponivel"] is False
    assert "não foram fornecidas" in mercado["crescimento_terminal_implicito_motor_agregado"]["motivo"]
    # margem operacional continua funcionando normalmente (independente)
    assert mercado["margem_ebit_implicita_motor_operacional"]["disponivel"] is True

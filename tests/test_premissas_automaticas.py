# -*- coding: utf-8 -*-
"""Premissas automáticas de valuation (CAPM + crescimento sustentável) -
data/coordenador_central/premissas_automaticas.py. Missão "premissas
automáticas sempre presentes" (2026-11-29): o DCF e o modelo setorial
P/VP Gordon exigem premissas explícitas (WACC/Ke/g); este módulo monta
essas premissas 100% a partir de dado real + 2 constantes documentadas
(config.ERP_BRASIL, config.CRESCIMENTO_REAL_TETO_PADRAO) - nunca inventa
número ad-hoc por ticker. Zero rede real: data.macro é sempre mockado
aqui (os números reais de PETR4/BBSE3 vêm testados separadamente, numa
sessão com rede real, documentada na PR)."""
import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import config
from data.coordenador_central import premissas_automaticas as pa
from data.coordenador_central.valuation_setorial import (
    CLASSIFICACAO_G_ROE_SUSTENTAVEL,
    CLASSIFICACAO_G_TETO_MACRO_COMMODITY,
    CLASSIFICACAO_G_TETO_MACRO_GROWTH,
    METODO_DCF_FCFF,
    METODO_PVP_GORDON,
)

_CURVA_PRE_FAKE = pd.DataFrame({
    "dias_uteis": [21, 252, 1260, 2520],
    "taxa_aa_pct": [13.75, 13.59, 14.21, 14.37],
    "data_referencia": ["2026-11-27"] * 4,
})

_FOCUS_IPCA_FAKE = pd.DataFrame({
    "ano_referencia": [2026, 2027, 2028],
    "mediana_pct": [5.15, 5.12, 4.00],
})

# Fundamentos reais de PETR4 (medidos em 2026-11-29, ver
# data/radar.py:linha_valuation) - não-financeira, caminho DCF.
_FUNDAMENTOS_PETR4 = {
    "setor": "Petróleo e Gás", "beta": 0.6067, "roe": 30.236998, "payout_ratio": 0.3339,
    "fluxo_caixa_livre": 115_579_871_232.0, "preco": 42.14, "valor_mercado": 575_779_307_520.0,
    "moeda": "BRL", "moeda_fonte": "BRL", "consultado_em": "2026-11-29T22:00:00-03:00",
}

# Fundamentos reais de BBSE3 (medidos em 2026-11-29) - financeira, caminho
# P/VP Gordon.
_FUNDAMENTOS_BBSE3 = {
    "setor": "Seguros", "beta": 0.3685, "roe": 69.745004, "payout_ratio": 0.96839994,
    "preco": 37.34, "pvp": 5.378079, "moeda": "BRL", "moeda_fonte": "BRL",
    "consultado_em": "2026-11-29T22:00:00-03:00",
}

# Fundamentos reais de VALE3 (medidos em 2026-11-30, ver
# data/radar.py:linha_valuation) - commodity (Mineração e Siderurgia),
# caso real da missão "metodologia dedicada pra commodity/growth":
# payout de 508,2% (distribuição de caixa acima do lucro do período,
# ano atípico) faz ROE × (1 − payout) sair negativo.
_FUNDAMENTOS_VALE3 = {
    "setor": "Mineração e Siderurgia", "beta": 0.3886956648627535, "roe": 0.262, "payout_ratio": 5.0819,
    "receita_yoy_pct": -3.9, "fluxo_caixa_livre": 8_636_250_112.0, "preco": 57.7400016784668,
    "valor_mercado": 245_727_805_440.0, "moeda": "BRL", "moeda_fonte": "BRL",
    "consultado_em": "2026-11-30T15:22:30-03:00",
}

# Fundamentos reais de MGLU3 (medidos em 2026-11-30) - growth-prone
# (Varejo), caso real da missão: payout real baixo (22,95%) mas ROE do
# período marginal/negativo (empresa em reestruturação) faz
# ROE × (1 − payout) sair negativo. receita_yoy_pct real (-0,9%) é
# achatada, NÃO "alta" - por isso a classificação growth usada aqui não
# exige crescimento de receita alto (ver docstring de
# valuation_setorial.py pro porquê desta escolha).
_FUNDAMENTOS_MGLU3 = {
    "setor": "Varejo", "beta": 2.96130968753019, "roe": -0.061, "payout_ratio": 0.22950001,
    "receita_yoy_pct": -0.9, "fluxo_caixa_livre": 2_670_976_768.0, "preco": 11.710000038146973,
    "valor_mercado": 9_091_145_728.0, "moeda": "BRL", "moeda_fonte": "BRL",
    "consultado_em": "2026-11-30T15:22:34-03:00",
}


@pytest.fixture(autouse=True)
def _macro_mockado():
    # prices.obter_payout_calculado (fallback real de payout, 2026-12-07)
    # mockado como INDISPONÍVEL por padrão - mesmo comportamento de antes
    # desta missão pros testes existentes que removem payout_ratio
    # deliberadamente (ainda bloqueiam, "zero rede real" preservado).
    # Testes específicos do fallback (ver seção dedicada abaixo) sobrescrevem
    # este mock pra simular sucesso.
    with patch.object(pa.macro, "obter_curva_pre", return_value=_CURVA_PRE_FAKE), \
         patch.object(pa.macro, "obter_focus_ipca", return_value=_FOCUS_IPCA_FAKE), \
         patch.object(pa.prices, "obter_payout_calculado",
                       return_value={"payout_ratio_calculado": None, "disponivel": False,
                                     "motivo": "mock padrão de teste - sem fallback real"}):
        yield


# ============================================================
# Rf (curva ANBIMA) e IPCA prospectivo
# ============================================================

def test_rf_5anos_usa_vertice_exato_1260_dias_uteis():
    info = pa._rf_5anos()
    assert info["motivo"] is None
    assert info["vertice_dias_uteis"] == 1260
    assert info["valor"] == pytest.approx(0.1421, abs=1e-4)


def test_rf_5anos_interpola_quando_vertice_exato_falta():
    sem_1260 = _CURVA_PRE_FAKE[_CURVA_PRE_FAKE["dias_uteis"] != 1260]
    with patch.object(pa.macro, "obter_curva_pre", return_value=sem_1260):
        info = pa._rf_5anos()
    assert info["motivo"] is None
    # interpolado entre 252 (13.59%) e 2520 (14.37%) - resultado entre os dois
    assert 0.1359 < info["valor"] < 0.1437


def test_rf_5anos_motivo_quando_curva_indisponivel():
    with patch.object(pa.macro, "obter_curva_pre", return_value=None):
        info = pa._rf_5anos()
    assert info["valor"] is None
    assert "ANBIMA" in info["motivo"]


def test_ipca_prospectivo_usa_ano_seguinte_ao_corrente():
    info = pa._ipca_prospectivo()
    assert info["motivo"] is None
    assert info["ano_referencia"] in (2027, 2028)  # próximo ano a partir de "hoje" do teste


def test_ipca_prospectivo_motivo_quando_focus_indisponivel():
    with patch.object(pa.macro, "obter_focus_ipca", return_value=None):
        info = pa._ipca_prospectivo()
    assert info["valor"] is None
    assert "Focus" in info["motivo"]


# ============================================================
# contexto_macro (Fase F, docs/auditoria-valuation-autonomo-cenarios-
# 20261130.md) - dado cru de Rf/IPCA pra pareceres.py:_parecer_macro
# montar um parecer próprio. Reaproveita EXATAMENTE _rf_5anos()/
# _ipca_prospectivo()/_g_teto_macro() já testados acima - nenhum cálculo
# novo, só exposição pública do que este módulo já calcula internamente.
# ============================================================

def test_contexto_macro_traz_rf_ipca_e_teto_com_dado_real():
    contexto = pa.contexto_macro()
    assert contexto["rf"]["valor"] == pytest.approx(0.1421, abs=1e-4)
    assert contexto["ipca"]["valor"] == pytest.approx(0.0512, abs=1e-4)
    assert contexto["erp"] == config.ERP_BRASIL
    # teto = (1+ipca)*(1+crescimento_real) - 1, mesma fórmula de _g_teto_macro
    teto_esperado = (1 + 0.0512) * (1 + config.CRESCIMENTO_REAL_TETO_PADRAO) - 1
    assert contexto["teto_crescimento_perpetuo"] == pytest.approx(teto_esperado, abs=1e-6)
    # sem beta informado, não inventa Ke pra nenhum ticker
    assert contexto["beta_ticker"] is None
    assert contexto["ke_ticker"] is None


def test_contexto_macro_com_beta_calcula_ke_do_ticker_mesma_formula_do_capm_automatico():
    """Desde 2026-12-09 (missão "normalizar Rf de perpetuidade"), o Ke do
    ticker usa a Rf NORMALIZADA ('rf_normalizada'), não a curva ANBIMA à
    vista ('rf', que passou a ser só contexto/diagnóstico) - ver docstring
    de premissas_automaticas.py item 1 e config.py:TAXA_REAL_NEUTRA_BCB."""
    contexto = pa.contexto_macro(beta=0.6067)
    assert contexto["beta_ticker"] == 0.6067
    ke_esperado = pa._ke_capm(0.6067, contexto["rf_normalizada"]["valor"])
    assert contexto["ke_ticker"] == pytest.approx(ke_esperado, abs=1e-9)


def test_contexto_macro_rf_normalizada_usa_ipca_e_taxa_real_neutra_bcb():
    """Rf normalizada = (1+IPCA Focus)×(1+TAXA_REAL_NEUTRA_BCB)−1 - mesma
    convenção de Fisher do teto macro de crescimento, com a taxa real do
    Banco Central (RPM) em vez do crescimento real conservador do
    projeto."""
    contexto = pa.contexto_macro()
    esperado = (1 + 0.0512) * (1 + config.TAXA_REAL_NEUTRA_BCB) - 1
    assert contexto["rf_normalizada"]["valor"] == pytest.approx(esperado, abs=1e-6)
    assert contexto["rf_normalizada"]["motivo"] is None


def test_contexto_macro_ke_sobrevive_quando_curva_pre_indisponivel_mas_ipca_ok():
    """Achado de robustez desta missão: o Ke automático NÃO depende mais
    da curva ANBIMA à vista (só depende de IPCA Focus + beta) - uma
    falha isolada da ANBIMA não bloqueia mais o Ke/DCF/P-VP Gordon
    automáticos, porque a Rf normalizada (quem de fato alimenta o Ke)
    nunca leu essa curva. 'rf' (diagnóstico/contexto) continua reportando
    a falha real da ANBIMA - só não contamina mais o Ke."""
    with patch.object(pa.macro, "obter_curva_pre", return_value=None):
        contexto = pa.contexto_macro(beta=0.6067)
    assert contexto["rf"]["valor"] is None
    assert "ANBIMA" in contexto["rf"]["motivo"]
    assert contexto["rf_normalizada"]["valor"] is not None
    assert contexto["ke_ticker"] is not None


def test_contexto_macro_motivo_quando_ipca_indisponivel_nunca_quebra():
    with patch.object(pa.macro, "obter_focus_ipca", return_value=None):
        contexto = pa.contexto_macro()
    assert contexto["ipca"]["valor"] is None
    assert "Focus" in contexto["ipca"]["motivo"]
    assert contexto["teto_crescimento_perpetuo"] is None
    # Rf continua disponível - ausência de IPCA não contamina o Rf
    assert contexto["rf"]["valor"] == pytest.approx(0.1421, abs=1e-4)


# ============================================================
# g sustentável
# ============================================================

def test_g_sustentavel_usa_roe_quando_abaixo_do_teto():
    # ROE baixo e payout baixo -> g_roe pequeno, abaixo do teto macro
    info = pa._g_sustentavel(roe_pct=5.0, payout=0.5, ipca_decimal=0.05)
    assert info["motivo"] is None
    assert info["g_base"] == pytest.approx(info["g_roe"])
    assert info["g_base"] < info["teto"]


def test_g_sustentavel_trava_no_teto_quando_roe_estoura():
    # ROE muito alto (ex.: PETR4 real) -> teto macro vence
    info = pa._g_sustentavel(roe_pct=30.237, payout=0.3339, ipca_decimal=0.0512)
    assert info["motivo"] is None
    assert info["g_base"] == pytest.approx(info["teto"])
    assert info["g_roe"] > info["teto"]


def test_g_sustentavel_bloqueia_quando_payout_consome_mais_que_roe():
    info = pa._g_sustentavel(roe_pct=2.0, payout=1.5, ipca_decimal=0.05)
    assert info["g_base"] is None
    assert "negativo" in info["motivo"]


def test_g_sustentavel_motivo_quando_campo_faltando():
    assert pa._g_sustentavel(None, 0.5, 0.05)["motivo"] is not None
    assert pa._g_sustentavel(5.0, None, 0.05)["motivo"] is not None
    assert pa._g_sustentavel(5.0, 0.5, None)["motivo"] is not None


def test_texto_g_limitado_por_teto_macro_none_quando_g_roe_nao_estoura():
    assert pa.texto_g_limitado_por_teto_macro(0.05, 0.0690) is None  # g_roe < teto
    assert pa.texto_g_limitado_por_teto_macro(0.0690, 0.0690) is None  # igual não é "estourar"
    assert pa.texto_g_limitado_por_teto_macro(None, 0.0690) is None
    assert pa.texto_g_limitado_por_teto_macro(0.18, None) is None


def test_texto_g_limitado_por_teto_macro_cita_os_dois_numeros_quando_estoura():
    texto = pa.texto_g_limitado_por_teto_macro(0.1822, 0.0690)
    assert texto is not None
    assert "6.90%" in texto
    assert "18.22%" in texto


# ============================================================
# montar_premissas_dcf (não-financeira)
# ============================================================

def test_montar_premissas_dcf_sucesso_com_dado_real_petr4():
    premissas = pa.montar_premissas_dcf("PETR4", _FUNDAMENTOS_PETR4)
    assert premissas["motivo_bloqueio"] is None
    assert premissas["tipo_bloqueio"] is None
    assert premissas["fcf_base"] == _FUNDAMENTOS_PETR4["fluxo_caixa_livre"]
    assert premissas["divida_liquida"] == 0.0
    assert premissas["metodo_wacc"] == "KE_PURO_FCFE_APROXIMADO"
    # Ke = Rf normalizada + beta * ERP (desde 2026-12-09 - ver docstring
    # do módulo item 1). Rf normalizada = (1+IPCA Focus 5.12%)×
    # (1+TAXA_REAL_NEUTRA_BCB 5%)-1, NÃO mais o vértice ANBIMA à vista
    # (14.21% na fixture) - ver config.py:TAXA_REAL_NEUTRA_BCB.
    rf_normalizada_esperada = (1 + 0.0512) * (1 + config.TAXA_REAL_NEUTRA_BCB) - 1
    ke_esperado = rf_normalizada_esperada + 0.6067 * config.ERP_BRASIL
    assert premissas["wacc"] == pytest.approx(ke_esperado, abs=1e-3)
    assert premissas["g_terminal"] < premissas["wacc"]
    assert premissas["crescimento_fcf_otimista"] > premissas["crescimento_fcf_base"] > premissas["crescimento_fcf_pessimista"]
    assert premissas["acoes"] == pytest.approx(
        _FUNDAMENTOS_PETR4["valor_mercado"] / _FUNDAMENTOS_PETR4["preco"],
    )
    assert "Damodaran" in premissas["fonte_premissas"]
    assert "Ke puro" in premissas["fonte_premissas"]


@pytest.mark.parametrize("campo", ["beta", "roe", "payout_ratio", "fluxo_caixa_livre", "preco", "valor_mercado"])
def test_montar_premissas_dcf_bloqueia_quando_campo_real_falta(campo):
    fundamentos = dict(_FUNDAMENTOS_PETR4)
    fundamentos[campo] = None
    premissas = pa.montar_premissas_dcf("PETR4", fundamentos)
    assert premissas["motivo_bloqueio"] is not None
    # Caso 2 (dado ausente): fluxos.analisar_ticker trata isso como "não
    # acionado" pro gate de status (CONCLUIDA/PARCIAL) - ver
    # test_coordenador_central_fluxos.py:
    # test_analisar_ticker_pula_model_builder_e_reviewer_quando_premissas_bloqueadas_por_dado_ausente.
    assert premissas["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_DADO_AUSENTE


def test_montar_premissas_dcf_bloqueia_quando_moeda_incompativel():
    fundamentos = dict(_FUNDAMENTOS_PETR4)
    fundamentos["moeda_fonte"] = "USD"
    premissas = pa.montar_premissas_dcf("PETR4", fundamentos)
    assert premissas["motivo_bloqueio"] is not None
    assert "moeda" in premissas["motivo_bloqueio"]
    assert premissas["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_DADO_AUSENTE


def test_montar_premissas_dcf_sobrevive_quando_curva_pre_indisponivel():
    """Achado de robustez desta missão (2026-12-09): o Ke automático usa
    a Rf NORMALIZADA (IPCA Focus + taxa real neutra do BC), que nunca lê
    a curva ANBIMA à vista - uma falha isolada da ANBIMA não bloqueia
    mais o DCF automático (antes desta missão, bloqueava). O diagnóstico
    (_diagnostico.rf_vista_anbima) continua registrando a falha real,
    só não contamina mais o cálculo."""
    with patch.object(pa.macro, "obter_curva_pre", return_value=None):
        premissas = pa.montar_premissas_dcf("PETR4", _FUNDAMENTOS_PETR4)
    assert premissas["motivo_bloqueio"] is None
    assert premissas["tipo_bloqueio"] is None
    assert premissas["wacc"] is not None
    assert premissas["_diagnostico"]["rf_vista_anbima"] is None


def test_montar_premissas_dcf_bloqueia_quando_ipca_indisponivel():
    """A Rf normalizada depende de IPCA Focus (não mais da ANBIMA) -
    IPCA indisponível agora é quem bloqueia o automático por Rf/g
    ausentes, não mais a curva ANBIMA à vista."""
    with patch.object(pa.macro, "obter_focus_ipca", return_value=None):
        premissas = pa.montar_premissas_dcf("PETR4", _FUNDAMENTOS_PETR4)
    assert premissas["motivo_bloqueio"] is not None
    assert "Focus" in premissas["motivo_bloqueio"]
    assert premissas["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_DADO_AUSENTE


# ============================================================
# tipo_bloqueio: DADO_AUSENTE (insumo real faltando/fonte externa
# falhou) x REJEICAO_MODELO (insumos presentes, checagem de viabilidade
# do próprio modelo falha) - ver docstring das 2 constantes em
# premissas_automaticas.py. A distinção é o que fluxos.analisar_ticker
# usa pra decidir se o bloqueio conta ou não contra CONCLUIDA/PARCIAL
# (achado real: a PR #373 colapsou os 2 casos num só e fez a taxa de
# CONCLUIDA do Comitê Noturno cair de verdade em produção).
# ============================================================

def test_montar_premissas_dcf_rejeicao_modelo_quando_ke_automatico_nao_supera_g():
    # beta MUITO negativo -> Ke (CAPM automático) sai negativo mesmo com
    # Rf positivo; ROE/payout reais (iguais a PETR4) produzem g_base > 0
    # (travado pelo teto macro) -> Ke <= g_base, apesar de TODO insumo
    # real (beta/ROE/payout/Rf/IPCA) estar presente e ter sido usado.
    fundamentos = dict(_FUNDAMENTOS_PETR4)
    fundamentos["beta"] = -2.0
    premissas = pa.montar_premissas_dcf("PETR4", fundamentos)
    assert premissas["motivo_bloqueio"] is not None
    assert "Custo de capital próprio" in premissas["motivo_bloqueio"]
    assert premissas["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_REJEICAO_MODELO


def test_montar_premissas_dcf_rejeicao_modelo_quando_payout_consome_mais_que_roe():
    # ROE e payout reais e presentes, mas payout > 1 -> crescimento
    # sustentável (ROE x (1 - payout)) sai negativo - falha do modelo
    # sobre dado presente, não ausência de dado. Setor/ticker NEUTROS
    # (nem commodity, nem growth-prone - "Bens de Capital e Industrial",
    # WEGE3) de propósito: este teste cobre o bloqueio REJEICAO_MODELO
    # puro (sem o escape de teto macro); commodity/growth têm seus
    # próprios testes abaixo (test_montar_premissas_dcf_commodity_* /
    # test_montar_premissas_dcf_growth_*).
    fundamentos = dict(_FUNDAMENTOS_PETR4)
    fundamentos["setor"] = "Bens de Capital e Industrial"
    fundamentos["roe"] = 5.0
    fundamentos["payout_ratio"] = 1.5
    premissas = pa.montar_premissas_dcf("WEGE3", fundamentos)
    assert premissas["motivo_bloqueio"] is not None
    assert "negativo" in premissas["motivo_bloqueio"]
    assert premissas["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_REJEICAO_MODELO
    assert premissas["classificacao_g"] == CLASSIFICACAO_G_ROE_SUSTENTAVEL


# ============================================================
# Classificação commodity/growth do crescimento perpétuo (missão
# "metodologia dedicada pra commodity/growth", 2026-11-30) - ver
# docstring de data/coordenador_central/valuation_setorial.py pro
# racional completo. Casos reais: VALE3 (commodity) e MGLU3 (growth),
# os 2 tickers que a auditoria (docs/auditoria-valuation-autonomo-
# cenarios-20261130.md) expôs com g negativo bloqueado.
# ============================================================

def test_montar_premissas_dcf_commodity_usa_teto_macro_quando_g_roe_negativo_vale3():
    premissas = pa.montar_premissas_dcf("VALE3", _FUNDAMENTOS_VALE3)
    assert premissas["motivo_bloqueio"] is None
    assert premissas["tipo_bloqueio"] is None
    assert premissas["classificacao_g"] == CLASSIFICACAO_G_TETO_MACRO_COMMODITY
    assert premissas["g_roe_rejeitado_para_teto_macro"] is True
    # g_roe real negativo fica registrado no diagnóstico, nunca escondido
    assert premissas["_diagnostico"]["g_roe"] < 0
    # g_terminal usado é o teto macro (Focus IPCA + crescimento real
    # conservador), nunca o g_roe negativo
    teto_esperado = (1 + 0.0512) * (1 + config.CRESCIMENTO_REAL_TETO_PADRAO) - 1
    assert premissas["g_terminal"] == pytest.approx(teto_esperado, abs=1e-6)
    assert premissas["g_terminal"] > 0
    assert "teto macro" in premissas["fonte_premissas"]


def test_montar_premissas_dcf_growth_usa_teto_macro_quando_g_roe_negativo_mglu3():
    premissas = pa.montar_premissas_dcf("MGLU3", _FUNDAMENTOS_MGLU3)
    assert premissas["motivo_bloqueio"] is None
    assert premissas["tipo_bloqueio"] is None
    assert premissas["classificacao_g"] == CLASSIFICACAO_G_TETO_MACRO_GROWTH
    assert premissas["g_roe_rejeitado_para_teto_macro"] is True
    assert premissas["_diagnostico"]["g_roe"] < 0
    teto_esperado = (1 + 0.0512) * (1 + config.CRESCIMENTO_REAL_TETO_PADRAO) - 1
    assert premissas["g_terminal"] == pytest.approx(teto_esperado, abs=1e-6)
    assert premissas["g_terminal"] > 0
    assert "teto macro" in premissas["fonte_premissas"]


def test_commodity_nao_usa_teto_macro_quando_g_roe_ja_e_valido():
    # "Não refazer o que já funciona": payout real de PETR4 (33,4%) dá
    # g_roe positivo (travado pelo teto via min(), comportamento da PR
    # #373) - mesmo sendo setor de commodity (Petróleo e Gás), o escape
    # de teto macro NÃO deve disparar porque não há motivo (g_roe já é
    # válido). Confirma que o fallback só age quando g_roe sai negativo.
    premissas = pa.montar_premissas_dcf("PETR4", _FUNDAMENTOS_PETR4)
    assert premissas["motivo_bloqueio"] is None
    assert premissas["classificacao_g"] == CLASSIFICACAO_G_TETO_MACRO_COMMODITY
    assert premissas["g_roe_rejeitado_para_teto_macro"] is False


def test_growth_com_payout_alto_nao_e_elegivel_e_continua_bloqueando():
    # Setor growth-prone (Varejo), mas payout ALTO (acima de
    # config.PAYOUT_MAXIMO_GROWTH) - não é reinvestimento agressivo, é
    # uma empresa madura distribuindo normalmente; um ROE negativo aqui
    # é um achado real a reportar, não uma característica estrutural do
    # setor. O escape de teto macro não deve disparar.
    fundamentos = dict(_FUNDAMENTOS_MGLU3)
    fundamentos["payout_ratio"] = 0.80
    premissas = pa.montar_premissas_dcf("MGLU3", fundamentos)
    assert premissas["motivo_bloqueio"] is not None
    assert "negativo" in premissas["motivo_bloqueio"]
    assert premissas["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_REJEICAO_MODELO
    assert premissas["classificacao_g"] == CLASSIFICACAO_G_ROE_SUSTENTAVEL


def test_setor_neutro_com_g_roe_negativo_continua_bloqueando():
    # Garantia de não-regressão geral: setor que não é commodity nem
    # growth-prone continua bloqueando normalmente quando g_roe sai
    # negativo - comportamento da PR #373, inalterado por esta missão.
    fundamentos = dict(_FUNDAMENTOS_PETR4)
    fundamentos["setor"] = "Energia Elétrica"
    fundamentos["roe"] = 5.0
    fundamentos["payout_ratio"] = 1.5
    premissas = pa.montar_premissas_dcf("CMIG4", fundamentos)
    assert premissas["motivo_bloqueio"] is not None
    assert premissas["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_REJEICAO_MODELO
    assert premissas["classificacao_g"] == CLASSIFICACAO_G_ROE_SUSTENTAVEL


# ============================================================
# montar_premissas_pvp_gordon (financeira)
# ============================================================

def test_montar_premissas_pvp_gordon_sucesso_com_dado_real_bbse3():
    premissas = pa.montar_premissas_pvp_gordon("BBSE3", _FUNDAMENTOS_BBSE3)
    assert premissas["motivo_bloqueio"] is None
    assert premissas["tipo_bloqueio"] is None
    assert premissas["roe"] == pytest.approx(0.69745004)
    assert premissas["vpa"] == pytest.approx(37.34 / 5.378079)
    # Ke = Rf normalizada + beta * ERP (desde 2026-12-09) - ver nota
    # equivalente em test_montar_premissas_dcf_sucesso_com_dado_real_petr4.
    rf_normalizada_esperada = (1 + 0.0512) * (1 + config.TAXA_REAL_NEUTRA_BCB) - 1
    ke_esperado = rf_normalizada_esperada + 0.3685 * config.ERP_BRASIL
    assert premissas["ke"] == pytest.approx(ke_esperado, abs=1e-3)
    # payout altíssimo (96,8%) -> g sustentável baixo, travado pelo ROE, não pelo teto macro
    assert premissas["g"] < 0.05
    assert premissas["_metodo"] == METODO_PVP_GORDON


# ============================================================
# Transparência: g_limitado_por_teto_macro (2026-12-07, Opção 2 de
# docs/auditoria-pvp-gordon-bancos-20261207.md - "reforçar transparência,
# sem mudar nenhum número"). O flag só nomeia o que `_g_sustentavel` já
# fazia desde a PR #373 (g_base = min(g_roe, teto)) - nunca muda g_base,
# nunca muda ke/vpa/preço justo.
# ============================================================

def test_montar_premissas_pvp_gordon_nao_sinaliza_teto_quando_g_roe_ja_e_menor_bbse3():
    """BBSE3: payout altíssimo (96,8%) -> g_roe (≈2,2%) já fica bem abaixo
    do teto macro - o teto NUNCA entra em jogo aqui, então o flag é False
    e nenhum texto é produzido (mesmo caso real da auditoria: BBSE3 usa o
    próprio g_roe, não o teto)."""
    premissas = pa.montar_premissas_pvp_gordon("BBSE3", _FUNDAMENTOS_BBSE3)
    diag = premissas["_diagnostico"]
    assert diag["g_roe"] < diag["g_teto"]
    assert premissas["g_limitado_por_teto_macro"] is False
    assert premissas["texto_g_limitado_por_teto_macro"] is None
    # g_base continua sendo o g_roe (comportamento inalterado desde a PR #373)
    assert premissas["g"] == pytest.approx(diag["g_roe"])


def test_montar_premissas_pvp_gordon_sinaliza_teto_quando_g_roe_estoura_bpac11():
    """Caso real da missão (BPAC11, fallback de payout real - mesmo
    cenário de test_montar_premissas_pvp_gordon_desbloqueado_por_fallback_
    de_payout_bpac11 acima): ROE alto (24,36%) e payout baixo (25,2%)
    fazem g_roe (≈18,2%) estourar bem acima do teto macro - exatamente o
    achado da auditoria P/VP Gordon. O flag precisa ficar True e o texto
    precisa citar os dois números (teto usado e o que o ROE sugeriria),
    SEM mudar g_base (que continua sendo o teto, como já era antes desta
    missão)."""
    with patch.object(pa.prices, "obter_payout_calculado",
                       return_value={"payout_ratio_calculado": 0.2520728, "disponivel": True,
                                     "fonte": "yfinance — income_stmt/cashflow, ano fiscal 2025 — fallback real "
                                              "usado porque tk.info não reportou payoutRatio."}):
        premissas = pa.montar_premissas_pvp_gordon("BPAC11", _FUNDAMENTOS_BPAC11_SEM_PAYOUT)
    diag = premissas["_diagnostico"]
    assert diag["g_roe"] > diag["g_teto"]
    assert premissas["g_limitado_por_teto_macro"] is True
    assert premissas["g"] == pytest.approx(diag["g_teto"])  # g_base inalterado: continua o teto
    texto = premissas["texto_g_limitado_por_teto_macro"]
    assert texto is not None
    assert "teto macro" in texto
    assert "ROE" in texto


def test_montar_premissas_pvp_gordon_bloqueia_sem_vpa():
    fundamentos = dict(_FUNDAMENTOS_BBSE3)
    fundamentos["pvp"] = None
    premissas = pa.montar_premissas_pvp_gordon("BBSE3", fundamentos)
    assert premissas["motivo_bloqueio"] is not None
    assert "patrimonial" in premissas["motivo_bloqueio"]
    assert premissas["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_DADO_AUSENTE


def test_montar_premissas_pvp_gordon_rejeicao_modelo_quando_payout_consome_mais_que_roe():
    fundamentos = dict(_FUNDAMENTOS_BBSE3)
    fundamentos["roe"] = 5.0
    fundamentos["payout_ratio"] = 1.5
    premissas = pa.montar_premissas_pvp_gordon("BBSE3", fundamentos)
    assert premissas["motivo_bloqueio"] is not None
    assert "negativo" in premissas["motivo_bloqueio"]
    assert premissas["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_REJEICAO_MODELO


# ============================================================
# Fallback real de payout (2026-12-07, achado real BPAC11 - Banco BTG
# Pactual): tk.info não reporta 'payoutRatio' pra este ticker
# (confirmado com rede real), o que bloqueava o P/VP Gordon (método
# correto pro setor financeiro) e fazia o Comitê cair pro fallback
# mecânico de P/L setorial. data/prices.py:obter_payout_calculado
# (dividendos pagos ÷ lucro líquido, income_stmt/cashflow) é tentado
# ANTES de desistir - fallback REAL, nunca aproximação inventada, e só
# chamado quando payout_ratio (tk.info) já veio None (zero custo extra
# pro caso comum, ver _payout_real). Fundamentos de BPAC11 abaixo
# (exceto payout_ratio, deliberadamente None) são os mesmos medidos com
# rede real em 2026-12-07 (ver docs/relatório desta missão).
# ============================================================

_FUNDAMENTOS_BPAC11_SEM_PAYOUT = {
    "setor": "Serviços Financeiros Diversos", "beta": 1.7810721336729973, "roe": 24.363,
    "payout_ratio": None, "preco": 33.57, "pvp": 3.3456762,
    "moeda": "BRL", "moeda_fonte": "BRL", "consultado_em": "2026-12-07T10:00:00-03:00",
}


def test_payout_real_usa_primario_quando_disponivel_e_nunca_chama_fallback():
    with patch.object(pa.prices, "obter_payout_calculado") as mock_fallback:
        info = pa._payout_real("PETR4", _FUNDAMENTOS_PETR4)
    assert info == {"payout": pytest.approx(0.3339), "fonte": None}
    mock_fallback.assert_not_called()


def test_payout_real_cai_pro_fallback_quando_primario_ausente():
    with patch.object(pa.prices, "obter_payout_calculado",
                       return_value={"payout_ratio_calculado": 0.2520728, "disponivel": True,
                                     "fonte": "yfinance — income_stmt/cashflow, fallback real"}):
        info = pa._payout_real("BPAC11", _FUNDAMENTOS_BPAC11_SEM_PAYOUT)
    assert info["payout"] == pytest.approx(0.2520728)
    assert "fallback real" in info["fonte"]


def test_payout_real_none_quando_primario_e_fallback_indisponiveis():
    with patch.object(pa.prices, "obter_payout_calculado",
                       return_value={"payout_ratio_calculado": None, "disponivel": False, "motivo": "indisponível"}):
        info = pa._payout_real("BPAC11", _FUNDAMENTOS_BPAC11_SEM_PAYOUT)
    assert info == {"payout": None, "fonte": None}


def test_payout_real_nunca_propaga_excecao_do_fallback():
    """Mesmo princípio de isolamento do resto do Coordenador Central: uma
    falha inesperada no fallback (ex.: Yahoo bloqueado) nunca derruba o
    fluxo - vira ausência explícita, igual a qualquer outro dado faltando."""
    with patch.object(pa.prices, "obter_payout_calculado", side_effect=RuntimeError("yfinance indisponível")):
        info = pa._payout_real("BPAC11", _FUNDAMENTOS_BPAC11_SEM_PAYOUT)
    assert info == {"payout": None, "fonte": None}


def test_montar_premissas_pvp_gordon_desbloqueado_por_fallback_de_payout_bpac11():
    """Caso real da missão: BPAC11 (banco) tem payout_ratio ausente no
    tk.info - sem o fallback, isso bloqueava o P/VP Gordon (DADO_AUSENTE,
    "payout (payoutRatio)" em faltantes) e o Comitê caía pro P/L
    setorial mecânico. Com o fallback real disponível, o payout deixa de
    ser o bloqueador."""
    with patch.object(pa.prices, "obter_payout_calculado",
                       return_value={"payout_ratio_calculado": 0.2520728, "disponivel": True,
                                     "fonte": "yfinance — income_stmt/cashflow, ano fiscal 2025 — fallback real "
                                              "usado porque tk.info não reportou payoutRatio."}):
        premissas = pa.montar_premissas_pvp_gordon("BPAC11", _FUNDAMENTOS_BPAC11_SEM_PAYOUT)
    assert premissas["motivo_bloqueio"] is None
    assert premissas["tipo_bloqueio"] is None
    assert premissas["g"] is not None
    assert premissas["fonte_payout_fallback"] is not None
    assert "fallback real" in premissas["fonte_payout_fallback"]
    assert "fallback real" in premissas["fonte_premissas"]


def test_montar_premissas_pvp_gordon_ainda_bloqueia_quando_fallback_tambem_indisponivel():
    """Controle negativo: sem payout_ratio E sem fallback disponível,
    continua bloqueando por DADO_AUSENTE - o fallback nunca inventa valor
    quando a fonte real (income_stmt/cashflow) também não tem o dado."""
    premissas = pa.montar_premissas_pvp_gordon("BPAC11", _FUNDAMENTOS_BPAC11_SEM_PAYOUT)
    assert premissas["motivo_bloqueio"] is not None
    assert "payout" in premissas["motivo_bloqueio"]
    assert premissas["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_DADO_AUSENTE


# ============================================================
# Despachante (escolha DCF x P/VP Gordon por setor)
# ============================================================

def test_despachante_escolhe_dcf_para_nao_financeira():
    resultado = pa.montar_premissas_automaticas("PETR4", _FUNDAMENTOS_PETR4, "Petróleo e Gás")
    assert resultado["metodo"] == METODO_DCF_FCFF
    assert resultado["premissas"]["motivo_bloqueio"] is None
    assert "fcf_base" in resultado["premissas"]


def test_despachante_escolhe_pvp_gordon_para_seguradora():
    resultado = pa.montar_premissas_automaticas("BBSE3", _FUNDAMENTOS_BBSE3, "Seguros")
    assert resultado["metodo"] == METODO_PVP_GORDON
    assert resultado["premissas"]["motivo_bloqueio"] is None
    assert "vpa" in resultado["premissas"]


# ============================================================
# roic_vs_ke (2026-12-04, Fase 3 da missão "indicadores fundamentalistas"
# - docs/auditoria-indicadores-fundamentalistas-20261203.md, item 31):
# compara ROIC (CVM, via serie_historica_br) contra Ke (CAPM) -
# reaproveita contexto_macro()/_ke_capm já testados acima, zero fórmula
# nova. Validado com rede real (ANBIMA/Focus) contra beta/ROIC plausíveis
# de PETR4/WEGE3/ITUB4 antes de escrever estes testes mockados (mesma
# convenção do resto deste arquivo - ver docstring do módulo no topo).
#
# CORREÇÃO 2026-12-22 (achado F3 CONFIRMED da auditoria 2026-12-22,
# Crítico): o parâmetro `roic_ttm_pct` destes testes representa o ROIC
# JÁ EM BASE TTM (não mais o trimestral isolado) - os valores numéricos
# usados abaixo (15.0, 5.0 etc.) são só exemplos genéricos, a MECÂNICA da
# função (subtração/motivo/rótulo) não mudou, só a semântica do dado de
# entrada. Testes de que o TTM em si é calculado corretamente (soma de
# NOPAT de 4 trimestres consecutivos, suspensão quando não há janela sem
# buraco) estão em tests/test_earnings_reviewer_balanco_fluxo_caixa.py.
# ============================================================

def test_roic_vs_ke_calcula_diferenca_em_pp_quando_os_dois_existem():
    resultado = pa.roic_vs_ke(15.0, 0.6067)
    # Ke usa a Rf NORMALIZADA desde 2026-12-09 (ver contexto_macro).
    ke_esperado_pct = pa._ke_capm(0.6067, pa.contexto_macro().get("rf_normalizada", {}).get("valor")) * 100
    assert resultado["roic_pct"] == 15.0
    assert resultado["ke_pct"] == pytest.approx(ke_esperado_pct, abs=1e-6)
    assert resultado["diferenca_pp"] == pytest.approx(15.0 - ke_esperado_pct, abs=1e-6)
    assert resultado["motivo"] is None


def test_roic_vs_ke_rotulo_nunca_afirma_wacc_completo():
    """Ressalva obrigatória da auditoria: falta Kd real (CVM não isola
    despesa financeira) - o rótulo tem que deixar isso explícito em
    QUALQUER caminho (com ou sem os dois números disponíveis), pra UI
    nunca apresentar isso como "ROIC vs WACC"."""
    com_dado = pa.roic_vs_ke(15.0, 0.6067)
    sem_dado = pa.roic_vs_ke(None, None)
    for resultado in (com_dado, sem_dado):
        assert "Ke" in resultado["rotulo_ke"]
        assert "WACC" in resultado["rotulo_ke"]
        assert "completo" in resultado["rotulo_ke"]


def test_roic_vs_ke_diferenca_negativa_quando_roic_abaixo_do_custo_de_capital():
    resultado = pa.roic_vs_ke(5.0, 1.5)
    assert resultado["diferenca_pp"] < 0
    assert resultado["motivo"] is None


def test_roic_vs_ke_repassa_motivo_real_quando_ttm_suspenso():
    """Quando serie_historica_br não consegue montar um TTM real (ex:
    buraco de trimestre no meio da janela), ela devolve roic_ttm_pct=None
    com um motivo específico - roic_vs_ke precisa repassar ESSE motivo
    (não um genérico "ROIC trimestral (CVM)") pra quem for investigar por
    quê a comparação sumiu."""
    motivo_real = (
        "ROIC TTM indisponível: menos de 4 trimestres civis CONSECUTIVOS "
        "(sem trimestre faltante no meio da janela) com NOPAT e capital "
        "investido calculáveis."
    )
    resultado = pa.roic_vs_ke(None, 0.6067, roic_ttm_motivo=motivo_real)
    assert resultado["roic_pct"] is None
    assert resultado["diferenca_pp"] is None
    assert motivo_real in resultado["motivo"]


def test_roic_vs_ke_motivo_quando_roic_ausente():
    resultado = pa.roic_vs_ke(None, 0.6067)
    assert resultado["roic_pct"] is None
    assert resultado["ke_pct"] is None
    assert resultado["diferenca_pp"] is None
    assert "ROIC" in resultado["motivo"]


def test_roic_vs_ke_motivo_quando_beta_ausente_nunca_inventa_ke():
    resultado = pa.roic_vs_ke(15.0, None)
    assert resultado["roic_pct"] == 15.0
    assert resultado["ke_pct"] is None
    assert resultado["diferenca_pp"] is None
    assert "Ke" in resultado["motivo"] or "CAPM" in resultado["motivo"]


def test_roic_vs_ke_sobrevive_quando_curva_pre_indisponivel():
    """Mesmo achado de robustez do DCF/P-VP Gordon (2026-12-09): Ke usa a
    Rf normalizada (IPCA + taxa real neutra do BC), não a curva ANBIMA à
    vista - uma falha isolada da ANBIMA não derruba mais o Ke/ROIC vs Ke."""
    with patch.object(pa.macro, "obter_curva_pre", return_value=None):
        resultado = pa.roic_vs_ke(15.0, 0.6067)
    assert resultado["ke_pct"] is not None
    assert resultado["diferenca_pp"] is not None
    assert resultado["motivo"] is None


def test_roic_vs_ke_motivo_quando_ipca_indisponivel():
    """A Rf normalizada depende de IPCA Focus - sem IPCA, não há como
    normalizar a Rf, então Ke/ROIC vs Ke ficam indisponíveis (mesmo
    padrão de antes, só a fonte do bloqueio mudou de ANBIMA pra Focus)."""
    with patch.object(pa.macro, "obter_focus_ipca", return_value=None):
        resultado = pa.roic_vs_ke(15.0, 0.6067)
    assert resultado["ke_pct"] is None
    assert resultado["diferenca_pp"] is None
    assert resultado["motivo"] is not None

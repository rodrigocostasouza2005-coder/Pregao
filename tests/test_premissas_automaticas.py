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
from data.coordenador_central.valuation_setorial import METODO_DCF_FCFF, METODO_PVP_GORDON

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


@pytest.fixture(autouse=True)
def _macro_mockado():
    with patch.object(pa.macro, "obter_curva_pre", return_value=_CURVA_PRE_FAKE), \
         patch.object(pa.macro, "obter_focus_ipca", return_value=_FOCUS_IPCA_FAKE):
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
    # Ke = Rf + beta * ERP
    ke_esperado = 0.1421 + 0.6067 * config.ERP_BRASIL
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


def test_montar_premissas_dcf_bloqueia_quando_curva_pre_indisponivel():
    with patch.object(pa.macro, "obter_curva_pre", return_value=None):
        premissas = pa.montar_premissas_dcf("PETR4", _FUNDAMENTOS_PETR4)
    assert premissas["motivo_bloqueio"] is not None
    assert "ANBIMA" in premissas["motivo_bloqueio"]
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
    # sobre dado presente, não ausência de dado.
    fundamentos = dict(_FUNDAMENTOS_PETR4)
    fundamentos["roe"] = 5.0
    fundamentos["payout_ratio"] = 1.5
    premissas = pa.montar_premissas_dcf("PETR4", fundamentos)
    assert premissas["motivo_bloqueio"] is not None
    assert "negativo" in premissas["motivo_bloqueio"]
    assert premissas["tipo_bloqueio"] == pa.TIPO_BLOQUEIO_REJEICAO_MODELO


# ============================================================
# montar_premissas_pvp_gordon (financeira)
# ============================================================

def test_montar_premissas_pvp_gordon_sucesso_com_dado_real_bbse3():
    premissas = pa.montar_premissas_pvp_gordon("BBSE3", _FUNDAMENTOS_BBSE3)
    assert premissas["motivo_bloqueio"] is None
    assert premissas["tipo_bloqueio"] is None
    assert premissas["roe"] == pytest.approx(0.69745004)
    assert premissas["vpa"] == pytest.approx(37.34 / 5.378079)
    ke_esperado = 0.1421 + 0.3685 * config.ERP_BRASIL
    assert premissas["ke"] == pytest.approx(ke_esperado, abs=1e-3)
    # payout altíssimo (96,8%) -> g sustentável baixo, travado pelo ROE, não pelo teto macro
    assert premissas["g"] < 0.05
    assert premissas["_metodo"] == METODO_PVP_GORDON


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

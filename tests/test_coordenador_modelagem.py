# -*- coding: utf-8 -*-
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest

from data.coordenador_central import modelagem

def test_model_builder_sem_premissas_nao_inventa():
    resultado = modelagem.modelar_empresa('PETR4', None, preco_atual=30)
    assert resultado['disponivel'] is False
    assert resultado['campos_faltantes'] == ['premissas_dcf']
    assert resultado['cenarios'] == {}

def _premissas():
    return {
        "fcf_base": 1000.0, "wacc": 0.10, "g_terminal": 0.03,
        "divida_liquida": 100.0, "acoes": 100.0,
        "crescimento_fcf_otimista": 0.12, "crescimento_fcf_base": 0.08,
        "crescimento_fcf_pessimista": 0.02, "moeda": "BRL",
        "fonte_premissas": "CVM/yfinance + premissas manuais",
        "data_base": "2026-09-30",
    }


def test_model_builder_entrega_tres_cenarios_e_sensibilidade():
    resultado = modelagem.modelar_empresa("PETR4", _premissas(), preco_atual=30.0)
    assert resultado["disponivel"] is True
    assert set(resultado["cenarios"]) == {"otimista", "base", "pessimista"}
    assert resultado["sensibilidade"]["disponivel"] is True


def test_model_builder_bloqueia_moeda_incompativel():
    premissas = _premissas()
    premissas["motivo_bloqueio"] = "Moeda USD difere da cotação BRL."
    resultado = modelagem.modelar_empresa("PETR4", premissas, preco_atual=30.0)
    assert resultado["disponivel"] is False
    assert "Moeda" in resultado["motivo"]


def test_valuation_reviewer_revisa_saida_do_model_builder():
    modelo = modelagem.modelar_empresa("PETR4", _premissas(), preco_atual=30.0)
    revisao = modelagem.revisar_valuation("PETR4", modelo)
    assert revisao["disponivel"] is True
    assert revisao["aprovado"] is True
    assert revisao["precos_alvo_revisados"]["base"] == modelo["cenarios"]["base"]["preco_alvo"]


def test_valuation_reviewer_nao_revisa_modelo_indisponivel():
    revisao = modelagem.revisar_valuation("PETR4", {"disponivel": False, "motivo": "sem premissas"})
    assert revisao["disponivel"] is False
    assert "Model Builder" in revisao["motivo"]


# ============================================================
# Despacho P/VP Gordon (2026-11-29, premissas automáticas) - ticker
# financeiro/seguradora: premissas_dcf["_metodo"] == METODO_PVP_GORDON
# chaveia modelar_empresa pro motor de valuation_setorial.py em vez do
# DCF de FCFF, mesmo contrato de entrada (só `premissas_dcf`).
# ============================================================

def _premissas_pvp_gordon():
    return {
        "roe": 0.697, "ke": 0.169, "g": 0.022, "vpa": 6.94,
        "moeda": "BRL", "fonte_premissas": "CAPM automático + ROE/VPA do yfinance",
        "data_base": "2026-11-29", "_metodo": "PVP_GORDON",
    }


def test_model_builder_despacha_pvp_gordon_quando_metodo_marcado():
    resultado = modelagem.modelar_empresa("BBSE3", _premissas_pvp_gordon(), preco_atual=37.34)
    assert resultado["disponivel"] is True
    assert resultado["metodo_valuation"] == "PVP_GORDON"
    assert set(resultado["cenarios"]) == {"pessimista", "base", "otimista"}
    # Sem WACC nesse método - sensibilidade é estruturalmente None, não
    # {"disponivel": False, ...} (isso seria lido como falha pela revisão).
    assert resultado["sensibilidade"] is None
    base = resultado["cenarios"]["base"]
    assert base["preco_alvo"] == pytest.approx((0.697 - 0.022) / (0.169 - 0.022) * 6.94)
    # Cenários variam só g (± config.BANDA_CENARIOS_G_PP), nunca Ke/ROE.
    assert resultado["cenarios"]["otimista"]["ke"] == resultado["cenarios"]["pessimista"]["ke"]
    assert resultado["cenarios"]["otimista"]["g"] > resultado["cenarios"]["base"]["g"] > resultado["cenarios"]["pessimista"]["g"]


def test_model_builder_pvp_gordon_bloqueia_com_motivo_real():
    premissas = _premissas_pvp_gordon()
    premissas["motivo_bloqueio"] = "beta indisponível"
    resultado = modelagem.modelar_empresa("BBSE3", premissas, preco_atual=37.34)
    assert resultado["disponivel"] is False
    assert resultado["metodo_valuation"] == "PVP_GORDON"
    assert "beta" in resultado["motivo"]


def test_valuation_reviewer_nao_exige_sensibilidade_pro_pvp_gordon():
    """Achado que este teste trava: sem a exceção em revisar_valuation,
    TODO modelo P/VP Gordon sairia "COM RESSALVAS" por um achado de
    'sensibilidade indisponível' que não é uma falha real - esse método
    nunca tem matriz WACC x crescimento (não há WACC nele)."""
    modelo = modelagem.modelar_empresa("BBSE3", _premissas_pvp_gordon(), preco_atual=37.34)
    revisao = modelagem.revisar_valuation("BBSE3", modelo)
    assert revisao["disponivel"] is True
    assert revisao["aprovado"] is True
    assert revisao["achados"] == []
    assert revisao["metodo_valuation"] == "PVP_GORDON"

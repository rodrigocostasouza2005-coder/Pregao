# -*- coding: utf-8 -*-
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest

import config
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


# ============================================================
# Valor esperado ponderado por cenário (Fase B, docs/auditoria-
# valuation-autonomo-cenarios-20261130.md) - heurística FIXA 25/50/25
# de config.PROBABILIDADES_CENARIOS_DCF, nunca uma calibração
# estatística. Aritmética trivial sobre os cenários já calculados, mas
# precisa ficar None (nunca um número fabricado) quando os 3 cenários
# não existirem.
# ============================================================

def test_valor_esperado_dcf_fcff_pondera_25_50_25():
    """PETR4-like: confirma a conta Σ probabilidade_i × preço_alvo_i
    exatamente com a heurística 25/50/25 de config.py, batendo contra os
    3 preços-alvo reais que o próprio DCF calculou (não um número
    hardcoded independente do cálculo)."""
    resultado = modelagem.modelar_empresa("PETR4", _premissas(), preco_atual=30.0)
    assert resultado["disponivel"] is True
    cenarios = resultado["cenarios"]
    probs = config.PROBABILIDADES_CENARIOS_DCF
    esperado = sum(probs[c] * cenarios[c]["preco_alvo"] for c in probs)
    valor_esperado = resultado["valor_esperado"]
    assert valor_esperado is not None
    assert valor_esperado["valor"] == pytest.approx(esperado)
    assert valor_esperado["probabilidades"] == probs
    assert valor_esperado["heuristica"] is True
    # Valor esperado fica estritamente entre pessimista e otimista, e
    # mais perto da base (peso 50%) do que qualquer cenário isolado.
    assert cenarios["pessimista"]["preco_alvo"] < valor_esperado["valor"] < cenarios["otimista"]["preco_alvo"]


def test_valor_esperado_ausente_quando_dcf_bloqueado_bpac11_like():
    """BPAC11 real (auditoria 2026-11-30): payout ausente bloqueia o DCF
    inteiro - `cenarios={}`. O valor esperado precisa ficar None, nunca
    um número fabricado sobre cenário vazio."""
    premissas = _premissas()
    premissas["motivo_bloqueio"] = (
        "Dado(s) real(is) indisponível(is) para montar premissas automáticas do P/VP "
        "justificado: payout (payoutRatio)."
    )
    resultado = modelagem.modelar_empresa("BPAC11", premissas, preco_atual=30.0)
    assert resultado["disponivel"] is False
    assert resultado["cenarios"] == {}
    assert resultado["valor_esperado"] is None


def test_valor_esperado_pvp_gordon_pondera_25_50_25_bbse3_like():
    """BBSE3 real (ROE/Ke/VPA reais da auditoria): mesma heurística
    25/50/25 aplicada aos cenários do P/VP Gordon (que variam só `g`),
    mesmo sem WACC/sensibilidade nesse método - as duas coisas são
    independentes (ver docstring de `_valor_esperado_ponderado`)."""
    resultado = modelagem.modelar_empresa("BBSE3", _premissas_pvp_gordon(), preco_atual=37.34)
    assert resultado["disponivel"] is True
    assert resultado["sensibilidade"] is None
    cenarios = resultado["cenarios"]
    probs = config.PROBABILIDADES_CENARIOS_DCF
    esperado = sum(probs[c] * cenarios[c]["preco_alvo"] for c in probs)
    valor_esperado = resultado["valor_esperado"]
    assert valor_esperado is not None
    assert valor_esperado["valor"] == pytest.approx(esperado)
    assert cenarios["pessimista"]["preco_alvo"] < valor_esperado["valor"] < cenarios["otimista"]["preco_alvo"]


def test_valor_esperado_ausente_quando_pvp_gordon_bloqueado():
    premissas = _premissas_pvp_gordon()
    premissas["motivo_bloqueio"] = "beta indisponível"
    resultado = modelagem.modelar_empresa("BBSE3", premissas, preco_atual=37.34)
    assert resultado["disponivel"] is False
    assert resultado["cenarios"] == {}
    assert resultado["valor_esperado"] is None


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

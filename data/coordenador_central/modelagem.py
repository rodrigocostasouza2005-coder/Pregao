# -*- coding: utf-8 -*-
"""Especialistas independentes de modelagem e revisão de valuation.

Wrappers determinísticos: reaproveitam os motores DCF/P-VP Gordon
existentes e não criam premissas, preços, moedas ou fontes ausentes.

Despacho DCF vs. P/VP Gordon (2026-11-29, premissas automáticas): o
contrato de entrada continua sendo só `premissas_dcf` (dict) - a chave
reservada `_metodo` dentro dele, montada por data/coordenador_central/
premissas_automaticas.py quando o ticker é instituição financeira/
seguradora, decide qual motor usar. Ausência da chave (caminho manual
da UI, que só expõe premissas de DCF) continua caindo no DCF de FCFF,
comportamento inalterado."""
from __future__ import annotations

import config
from data.coordenador_central.dcf import calcular_dcf, calcular_sensibilidade_dcf
from data.coordenador_central.valuation_setorial import (
    METODO_DCF_FCFF,
    METODO_PVP_GORDON,
    calcular_pvp_justo_gordon,
)


def _cenarios_pvp_gordon(premissas_dcf: dict, calculo_base: dict, preco_atual) -> dict:
    """Mesmo formato de `cenarios` do DCF (pessimista/base/otimista, cada
    um com 'preco_alvo'/'upside_pct') pra que consolidacao.py/pareceres.py
    leiam sem precisar saber qual motor rodou - só varia `g` em torno do
    g_base aprovado (Ke e ROE ficam fixos; é o crescimento perpétuo que
    tem banda, nunca o custo de capital)."""
    if not calculo_base.get("disponivel"):
        return {}
    g_base = calculo_base["premissas"]["g"]
    banda = config.BANDA_CENARIOS_G_PP
    cenarios = {}
    for chave, delta, rotulo in (
        ("pessimista", -banda, "PESSIMISTA"), ("base", 0.0, "BASE"), ("otimista", banda, "OTIMISTA"),
    ):
        if delta == 0.0:
            resultado = calculo_base
        else:
            variado = {**premissas_dcf, "g": g_base + delta}
            resultado = calcular_pvp_justo_gordon(variado, preco_atual=preco_atual)
        if not resultado.get("disponivel"):
            continue
        p = resultado["premissas"]
        cenarios[chave] = {
            "rotulo": rotulo, "preco_alvo": resultado["preco_alvo"], "upside_pct": resultado.get("upside_pct"),
            "pvp_justo": resultado["pvp_justo"], "roe": p["roe"], "ke": p["ke"], "g": p["g"], "vpa": p["vpa"],
        }
    return cenarios


def modelar_empresa(ticker: str = None, premissas_dcf: dict | None = None, preco_atual=None, **_kwargs) -> dict:
    ticker = (ticker or "").strip().upper()
    if not isinstance(premissas_dcf, dict):
        return {
            "disponivel": False, "ticker": ticker, "metodo_valuation": None,
            "motivo": "Premissas explícitas não fornecidas; Model Builder não estima taxas automaticamente.",
            "campos_faltantes": ["premissas_dcf"], "cenarios": {}, "sensibilidade": None,
        }

    if premissas_dcf.get("_metodo") == METODO_PVP_GORDON:
        calculo = calcular_pvp_justo_gordon(premissas_dcf, preco_atual=preco_atual)
        cenarios = _cenarios_pvp_gordon(premissas_dcf, calculo, preco_atual)
        return {
            "disponivel": bool(calculo.get("disponivel")),
            "ticker": ticker,
            "metodo_valuation": METODO_PVP_GORDON,
            # calculo["metodo"] é o CÓDIGO curto ("PVP_GORDON", ver
            # valuation_setorial.METODO_PVP_GORDON) - pareceres.py usa este
            # campo como texto de fallback na tese do analista quando não
            # há motivo de bloqueio; "descricao" é a frase legível
            # ("P/VP justificado por rentabilidade — ..."), mesmo texto já
            # usado em ui/visao_360_tab.py pro método aplicável.
            "metodo": calculo.get("descricao") or calculo.get("metodo"),
            "moeda": calculo.get("moeda") or premissas_dcf.get("moeda"),
            "preco_atual": preco_atual,
            "cenarios": cenarios,
            "premissas": calculo.get("premissas") or premissas_dcf,
            "fonte_premissas": calculo.get("fonte_premissas") or premissas_dcf.get("fonte_premissas"),
            "data_base": calculo.get("data_base") or premissas_dcf.get("data_base"),
            # Sensibilidade (matriz WACC × crescimento) não existe pro P/VP
            # Gordon - não há WACC nesse método (ver valuation_setorial.py).
            # None explícito (não {"disponivel": False, ...}) pra
            # revisar_valuation saber que a ausência é estrutural, não uma
            # falha a apontar como achado de auditoria.
            "sensibilidade": None,
            "motivo": calculo.get("motivo"),
            "campos_faltantes": calculo.get("campos_faltantes") or [],
        }

    calculo = calcular_dcf(premissas_dcf, preco_atual=preco_atual)
    sensibilidade = calcular_sensibilidade_dcf(premissas_dcf, preco_atual=preco_atual) if calculo.get("disponivel") else {"disponivel": False, "motivo": calculo.get("motivo"), "linhas": []}
    return {
        "disponivel": bool(calculo.get("disponivel")),
        "ticker": ticker,
        "metodo_valuation": METODO_DCF_FCFF,
        "metodo": calculo.get("metodo"),
        "moeda": calculo.get("moeda") or premissas_dcf.get("moeda"),
        "preco_atual": preco_atual,
        "cenarios": calculo.get("cenarios") or {},
        "premissas": calculo.get("premissas") or premissas_dcf,
        "fonte_premissas": calculo.get("fonte_premissas") or premissas_dcf.get("fonte_premissas"),
        "data_base": calculo.get("data_base") or premissas_dcf.get("data_base"),
        "sensibilidade": sensibilidade,
        "motivo": calculo.get("motivo"),
        "campos_faltantes": calculo.get("campos_faltantes") or [],
    }


def revisar_valuation(ticker: str = None, model_builder: dict | None = None, **_kwargs) -> dict:
    ticker = (ticker or "").strip().upper()
    modelo = model_builder if isinstance(model_builder, dict) else {}
    if not modelo.get("disponivel"):
        return {"disponivel": False, "ticker": ticker, "motivo": "Model Builder não entregou um valuation válido; revisão independente bloqueada.", "achados": [], "limitacoes": [modelo.get("motivo") or "Modelo indisponível."]}
    metodo_valuation = modelo.get("metodo_valuation")
    cenarios = modelo.get("cenarios") or {}
    chaves = ("pessimista", "base", "otimista")
    alvos = {k: (cenarios.get(k) or {}).get("preco_alvo") for k in chaves}
    ausentes = [k for k, v in alvos.items() if not isinstance(v, (int, float)) or isinstance(v, bool)]
    if ausentes:
        return {"disponivel": False, "ticker": ticker, "motivo": "Cenários sem preço-alvo numérico: " + ", ".join(ausentes), "achados": [], "limitacoes": ["Revisão não substitui premissas ausentes."]}
    ordem = alvos["pessimista"] <= alvos["base"] <= alvos["otimista"]
    achados = []
    if not ordem:
        achados.append({"tipo": "INCONSISTENCIA", "descricao": "Os preços-alvo não respeitam a ordem pessimista ≤ base ≤ otimista."})
    if not modelo.get("fonte_premissas"):
        achados.append({"tipo": "RASTREABILIDADE", "descricao": "Fonte das premissas não identificada."})
    if not modelo.get("data_base"):
        achados.append({"tipo": "RASTREABILIDADE", "descricao": "Data-base do modelo não identificada."})
    sens = modelo.get("sensibilidade") or {}
    # P/VP Gordon não tem matriz de sensibilidade (não há WACC nesse
    # método - ver modelar_empresa acima); só o DCF de FCFF é auditado
    # nesse critério, senão todo modelo setorial sairia "com ressalvas"
    # por um motivo que não é uma falha real.
    if metodo_valuation != METODO_PVP_GORDON and not sens.get("disponivel"):
        achados.append({"tipo": "SENSIBILIDADE", "descricao": "Matriz de sensibilidade indisponível."})
    return {
        "disponivel": True, "ticker": ticker, "aprovado": ordem and not achados,
        "precos_alvo_revisados": alvos, "moeda": modelo.get("moeda"),
        "metodo_valuation": metodo_valuation,
        "achados": achados,
        "limitacoes": ["Revisão determinística; não substitui validação humana das premissas e dos documentos de origem."],
        "fonte_premissas": modelo.get("fonte_premissas"), "data_base": modelo.get("data_base"),
    }


def extrair_model_builder(bruto: dict) -> dict:
    disponivel = bool(bruto.get("disponivel"))
    evidencias = []
    if bruto.get("fonte_premissas"):
        evidencias.append({"fonte": bruto["fonte_premissas"], "data": bruto.get("data_base"), "link": None, "titulo": "Premissas do modelo de valuation"})
    resumo = "Valuation calculado em três cenários." if disponivel else bruto.get("motivo") or "Modelagem indisponível."
    return {"disponivel": disponivel, "resumo": resumo, "evidencias": evidencias, "motivo_indisponivel": None if disponivel else resumo, "dados": bruto}


def extrair_valuation_reviewer(bruto: dict) -> dict:
    disponivel = bool(bruto.get("disponivel"))
    evidencias = [{"fonte": bruto.get("fonte_premissas"), "data": bruto.get("data_base"), "link": None, "titulo": "Revisão independente do valuation"}] if bruto.get("fonte_premissas") else []
    resumo = ("Revisão concluída: " + ("aprovado." if bruto.get("aprovado") else "com ressalvas.")) if disponivel else bruto.get("motivo") or "Revisão indisponível."
    return {"disponivel": disponivel, "resumo": resumo, "evidencias": evidencias, "motivo_indisponivel": None if disponivel else resumo, "dados": bruto}

# -*- coding: utf-8 -*-
import pytest

from data.coordenador_central.dcf_operacional import (
    calcular_cenarios_dcf_operacional,
    calcular_dcf_operacional,
    calcular_sensibilidade_capex_crescimento_dcf_operacional,
    calcular_sensibilidade_dcf_operacional,
    resolver_margem_ebit_implicita,
)


def _premissas(**overrides):
    p = {
        "receita_base": 1000.0,
        "crescimento_receita": [0.10, 0.08, 0.06, 0.05, 0.04],
        "margem_ebit": [0.15, 0.16, 0.17, 0.17, 0.18],
        "aliquota_impostos": 0.30,
        "da_sobre_receita": [0.03] * 5,
        "capex_sobre_receita": [0.04] * 5,
        "capital_giro_sobre_receita_incremental": [0.10] * 5,
        "wacc": 0.12,
        "g_terminal": 0.03,
        "divida_liquida": 200.0,
        "acoes": 100.0,
        "moeda": "BRL",
        "fonte_premissas": "premissas manuais para teste",
        "data_base": "2026-11-04",
    }
    p.update(overrides)
    return p


def test_dcf_operacional_calcula_projecao_completa_e_preco_alvo():
    r = calcular_dcf_operacional(_premissas(), preco_atual=10.0)
    assert r["disponivel"] is True
    assert len(r["projecao"]) == 5
    ano1 = r["projecao"][0]
    receita = 1100.0
    ebit = receita * 0.15
    nopat = ebit * 0.70
    da = receita * 0.03
    capex = receita * 0.04
    delta_cg = (receita - 1000.0) * 0.10
    assert ano1["fcf"] == pytest.approx(nopat + da - capex - delta_cg)
    assert r["preco_alvo"] > 0
    assert r["upside_pct"] is not None
    assert r["projecao"][-1]["ano"] == 5


def test_dcf_operacional_nao_inventa_drivers_ausentes():
    r = calcular_dcf_operacional({"receita_base": 1000.0})
    assert r["disponivel"] is False
    assert "wacc" in r["campos_faltantes"]
    assert r["projecao"] == []


def test_dcf_operacional_exige_cinco_anos_por_driver():
    r = calcular_dcf_operacional(_premissas(crescimento_receita=[0.1, 0.1]))
    assert r["disponivel"] is False
    assert r["campos_faltantes"] == ["crescimento_receita"]


def test_dcf_operacional_bloqueia_wacc_menor_que_g_terminal():
    r = calcular_dcf_operacional(_premissas(wacc=0.03, g_terminal=0.03))
    assert r["disponivel"] is False
    assert "WACC" in r["motivo"]


def test_dcf_operacional_bloqueia_fcf_terminal_nao_positivo():
    r = calcular_dcf_operacional(_premissas(
        margem_ebit=[-0.50] * 5,
        capex_sobre_receita=[0.20] * 5,
        da_sobre_receita=[0.01] * 5,
    ))
    assert r["disponivel"] is False
    assert "FCF terminal" in r["motivo"]
    assert len(r["projecao"]) == 5


def test_dcf_operacional_nao_aceita_nan_ou_booleano():
    r = calcular_dcf_operacional(_premissas(wacc=float("nan")))
    assert r["disponivel"] is False
    r = calcular_dcf_operacional(_premissas(acoes=True))
    assert r["disponivel"] is False


# ---------------------------------------------------------------------------
# Guard de patrimônio negativo (docs/investigacao-capex-estrutural-
# rail3-20261214.md, seção 7 - caso real: RAIL3). valor_empresa cobre menos
# de 1x a dívida líquida real -> patrimônio negativo não existe
# economicamente (responsabilidade limitada dos acionistas); bloqueia em
# vez de dividir por ações e devolver um preço-alvo estruturalmente
# negativo sem significado.
# ---------------------------------------------------------------------------

def test_dcf_operacional_bloqueia_patrimonio_negativo_tipo_rejeicao_modelo():
    # Vetores sintéticos que reproduzem o mecanismo real do RAIL3 (seção 4
    # da investigação): CAPEX estruturalmente alto (mediana 36,57% da
    # receita, igual ao real), margem/capital de giro deixam o FCF
    # POSITIVO mas fino (nunca <= 0) e o WACC (Ke) alto (19%, igual ao
    # real) - o valor da firma resultante é pequeno demais pra cobrir uma
    # dívida líquida grande.
    wacc = 0.19
    capex_sobre_receita = 0.3657
    base = _premissas(
        margem_ebit=[0.3135] * 5,
        capex_sobre_receita=[capex_sobre_receita] * 5,
        da_sobre_receita=[0.1821] * 5,
        capital_giro_sobre_receita_incremental=[0.3870] * 5,
        aliquota_impostos=0.2731,
        wacc=wacc,
        g_terminal=0.069,
    )
    # dívida líquida ínfima primeiro, só para descobrir o valor_empresa
    # real destas premissas (divida_liquida não entra na projeção/FCF,
    # só na subtração final - não "inventa" o número, só o revela).
    referencia = calcular_dcf_operacional(dict(base, divida_liquida=1.0))
    assert referencia["disponivel"] is True
    assert all(ano["fcf"] > 0 for ano in referencia["projecao"])  # positivo, igual ao RAIL3 real
    valor_empresa = referencia["valor_empresa"]

    divida_liquida_grande = valor_empresa + 5_000_000.0
    r = calcular_dcf_operacional(dict(base, divida_liquida=divida_liquida_grande))
    patrimonio = valor_empresa - divida_liquida_grande

    assert r["disponivel"] is False
    assert r["metodo"] == "DCF operacional de 5 anos + Gordon Growth"
    assert r["tipo_bloqueio"] == "REJEICAO_MODELO"
    assert r["campos_faltantes"] == []
    # a projeção em si é válida (só a conversão final pra patrimônio/preço
    # falha) - não deve vir vazia, ao contrário dos bloqueios de premissas
    # ausentes/inválidas.
    assert len(r["projecao"]) == 5
    assert "preco_alvo" not in r
    assert f"{valor_empresa:,.0f}" in r["motivo"]
    assert f"{divida_liquida_grande:,.0f}" in r["motivo"]
    assert f"{patrimonio:,.0f}" in r["motivo"]
    assert f"{capex_sobre_receita:.1%}" in r["motivo"]  # mediana de capex_sobre_receita
    assert f"{wacc:.1%}" in r["motivo"]  # wacc (Ke)
    assert "5 exerc" in r["motivo"]


def test_dcf_operacional_patrimonio_exatamente_zero_bloqueia():
    # Regra é "<=0", não "<0" - borda explícita.
    base = _premissas()
    referencia = calcular_dcf_operacional(dict(base, divida_liquida=1.0))
    valor_empresa = referencia["valor_empresa"]
    r = calcular_dcf_operacional(dict(base, divida_liquida=valor_empresa))
    assert r["disponivel"] is False
    assert r["tipo_bloqueio"] == "REJEICAO_MODELO"
    assert "0" in r["motivo"]


def test_dcf_operacional_empresa_saudavel_continua_calculando_sem_regressao():
    # Patrimônio claramente positivo (divida_liquida pequena frente ao
    # valor da firma, como SBSP3/VAMO3/CSMG3 na amostra real da
    # investigação) - o guard novo não deve bloquear nem alterar o
    # resultado de nenhuma empresa saudável.
    r = calcular_dcf_operacional(_premissas(divida_liquida=50.0), preco_atual=10.0)
    assert r["disponivel"] is True
    assert r.get("tipo_bloqueio") is None
    assert r["preco_alvo"] > 0
    assert r["valor_patrimonio"] > 0
    assert len(r["projecao"]) == 5


def test_dcf_operacional_calcula_margem_de_seguranca_quando_ha_preco_atual():
    r = calcular_dcf_operacional(_premissas(), preco_atual=10.0)
    assert r["margem_seguranca_pct"] == pytest.approx((1 - 10.0 / r["preco_alvo"]) * 100)


def test_dcf_operacional_margem_de_seguranca_ausente_sem_preco_atual():
    r = calcular_dcf_operacional(_premissas())
    assert r["margem_seguranca_pct"] is None


# ---------------------------------------------------------------------------
# Cenários (delta uniforme no crescimento de receita)
# ---------------------------------------------------------------------------

def test_cenarios_operacional_base_igual_ao_calculo_direto():
    base_direto = calcular_dcf_operacional(_premissas(), preco_atual=10.0)
    r = calcular_cenarios_dcf_operacional(_premissas(), preco_atual=10.0)
    assert r["disponivel"] is True
    assert r["cenarios"]["base"]["preco_alvo"] == pytest.approx(base_direto["preco_alvo"])


def test_cenarios_operacional_otimista_maior_que_pessimista():
    r = calcular_cenarios_dcf_operacional(
        _premissas(), delta_otimista_pp=3.0, delta_pessimista_pp=-3.0, preco_atual=10.0,
    )
    assert r["disponivel"] is True
    alvo_otimista = r["cenarios"]["otimista"]["preco_alvo"]
    alvo_base = r["cenarios"]["base"]["preco_alvo"]
    alvo_pessimista = r["cenarios"]["pessimista"]["preco_alvo"]
    assert alvo_otimista > alvo_base > alvo_pessimista


def test_cenarios_operacional_delta_zero_fica_igual_ao_base_nos_tres():
    r = calcular_cenarios_dcf_operacional(_premissas(), preco_atual=10.0)
    alvos = {c: r["cenarios"][c]["preco_alvo"] for c in ("otimista", "base", "pessimista")}
    assert alvos["otimista"] == pytest.approx(alvos["base"])
    assert alvos["pessimista"] == pytest.approx(alvos["base"])


def test_cenarios_operacional_nao_inventa_premissas_ausentes():
    r = calcular_cenarios_dcf_operacional({"receita_base": 1000.0})
    assert r["disponivel"] is False
    assert r["cenarios"] == {}


# ---------------------------------------------------------------------------
# Sensibilidade (WACC x crescimento terminal)
# ---------------------------------------------------------------------------

def test_sensibilidade_operacional_matriz_5x5_com_centro_igual_ao_base():
    r = calcular_sensibilidade_dcf_operacional(_premissas(), preco_atual=10.0)
    assert r["disponivel"] is True
    assert len(r["linhas"]) == 5
    linha_central = r["linhas"][2]
    assert linha_central["delta_wacc"] == 0.0
    assert len(linha_central["celulas"]) == 5
    celula_central = linha_central["celulas"][2]
    assert celula_central["delta_g"] == 0.0
    assert celula_central["preco_alvo"] == pytest.approx(r["preco_alvo_base"])


def test_sensibilidade_operacional_preco_alvo_cai_quando_wacc_sobe():
    r = calcular_sensibilidade_dcf_operacional(_premissas(), preco_atual=10.0)
    linha_wacc_menor = next(l for l in r["linhas"] if l["delta_wacc"] == -0.02)
    linha_wacc_maior = next(l for l in r["linhas"] if l["delta_wacc"] == 0.02)
    preco_wacc_menor = next(c for c in linha_wacc_menor["celulas"] if c["delta_g"] == 0.0)["preco_alvo"]
    preco_wacc_maior = next(c for c in linha_wacc_maior["celulas"] if c["delta_g"] == 0.0)["preco_alvo"]
    assert preco_wacc_menor > preco_wacc_maior


def test_sensibilidade_operacional_sem_premissas_nao_disponivel():
    r = calcular_sensibilidade_dcf_operacional({"receita_base": 1000.0})
    assert r["disponivel"] is False
    assert r["linhas"] == []


# ---------------------------------------------------------------------------
# Sensibilidade estendida (Fase 3, M5 - CAPEX/receita x crescimento de
# receita, mesma mecânica de dict copiado + override + recálculo real da
# função WACC x g acima, função irmã - ver docstring de
# calcular_sensibilidade_capex_crescimento_dcf_operacional pro porquê de
# não ter virado um parâmetro novo na função existente).
# ---------------------------------------------------------------------------

def test_sensibilidade_capex_crescimento_matriz_5x5_com_centro_igual_ao_base():
    r = calcular_sensibilidade_capex_crescimento_dcf_operacional(_premissas(), preco_atual=10.0)
    assert r["disponivel"] is True
    assert len(r["linhas"]) == 5
    linha_central = r["linhas"][2]
    assert linha_central["delta_capex_pp"] == 0.0
    assert len(linha_central["celulas"]) == 5
    celula_central = next(c for c in linha_central["celulas"] if c["delta_crescimento_pp"] == 0.0)
    assert celula_central["preco_alvo"] == pytest.approx(r["preco_alvo_base"])


def test_sensibilidade_capex_crescimento_preco_alvo_cai_quando_capex_sobe():
    r = calcular_sensibilidade_capex_crescimento_dcf_operacional(
        _premissas(), preco_atual=10.0, passos_capex_pp=(-1.0, 0.0, 1.0, 2.0, 3.0),
    )
    linha_capex_menor = next(l for l in r["linhas"] if l["delta_capex_pp"] == -1.0)
    linha_capex_maior = next(l for l in r["linhas"] if l["delta_capex_pp"] == 3.0)
    preco_capex_menor = next(c for c in linha_capex_menor["celulas"] if c["delta_crescimento_pp"] == 0.0)["preco_alvo"]
    preco_capex_maior = next(c for c in linha_capex_maior["celulas"] if c["delta_crescimento_pp"] == 0.0)["preco_alvo"]
    assert preco_capex_menor > preco_capex_maior


def test_sensibilidade_capex_crescimento_preco_alvo_sobe_com_crescimento_maior():
    r = calcular_sensibilidade_capex_crescimento_dcf_operacional(_premissas(), preco_atual=10.0)
    linha_central = r["linhas"][2]
    preco_crescimento_menor = next(c for c in linha_central["celulas"] if c["delta_crescimento_pp"] == -3.0)["preco_alvo"]
    preco_crescimento_maior = next(c for c in linha_central["celulas"] if c["delta_crescimento_pp"] == 3.0)["preco_alvo"]
    assert preco_crescimento_maior > preco_crescimento_menor


def test_sensibilidade_capex_crescimento_sem_premissas_nao_disponivel():
    r = calcular_sensibilidade_capex_crescimento_dcf_operacional({"receita_base": 1000.0})
    assert r["disponivel"] is False
    assert r["linhas"] == []


def test_sensibilidade_capex_crescimento_rail3_real_confirma_capex_deprime_preco():
    # Mesmos vetores sintéticos (seção 4 da investigação real RAIL3,
    # docs/investigacao-capex-estrutural-rail3-20261214.md) usados no
    # teste de bloqueio de patrimônio negativo acima - aqui com dívida
    # líquida pequena (pra o DCF ficar disponível em toda a matriz) só
    # pra confirmar que a sensibilidade reproduz o que já se sabe:
    # CAPEX mais alto deprime o preço-alvo, CAPEX mais baixo o eleva.
    base = _premissas(
        margem_ebit=[0.3135] * 5,
        capex_sobre_receita=[0.3657] * 5,
        da_sobre_receita=[0.1821] * 5,
        capital_giro_sobre_receita_incremental=[0.3870] * 5,
        aliquota_impostos=0.2731,
        wacc=0.19,
        g_terminal=0.069,
        divida_liquida=1.0,
    )
    r = calcular_sensibilidade_capex_crescimento_dcf_operacional(
        base, passos_capex_pp=(-2.0, -1.0, 0.0, 1.0, 2.0),
    )
    assert r["disponivel"] is True
    precos_por_delta_capex = {
        l["delta_capex_pp"]: next(c for c in l["celulas"] if c["delta_crescimento_pp"] == 0.0)["preco_alvo"]
        for l in r["linhas"]
    }
    deltas_ordenados = sorted(precos_por_delta_capex)
    precos_ordenados = [precos_por_delta_capex[d] for d in deltas_ordenados]
    # CAPEX crescente (linhas em ordem) -> preço-alvo estritamente decrescente.
    assert all(precos_ordenados[i] > precos_ordenados[i + 1] for i in range(len(precos_ordenados) - 1))


# ============================================================================
# resolver_margem_ebit_implicita (Fase 3, módulo M4 - reverse DCF sobre o
# motor operacional) - testes puros, zero rede.
# ============================================================================

def test_reverse_dcf_operacional_acha_delta_margem_que_reproduz_preco_sintetico():
    premissas = _premissas()
    margem_mais_5pp = [x + 0.05 for x in premissas["margem_ebit"]]
    preco_sintetico = calcular_dcf_operacional({**premissas, "margem_ebit": margem_mais_5pp})["preco_alvo"]

    resultado = resolver_margem_ebit_implicita(premissas, preco_sintetico)

    assert resultado["disponivel"] is True
    assert resultado["delta_margem_ebit_implicito_pp"] == pytest.approx(5.0, abs=1e-2)
    # Round-trip: recalcular com o delta encontrado tem que bater com o
    # preço de mercado usado como alvo (prova de convergência da bisseção).
    assert resultado["preco_alvo_round_trip"] == pytest.approx(preco_sintetico, rel=1e-4)
    assert abs(resultado["diferenca_round_trip_pct"]) < 0.01
    assert resultado["margem_ebit_implicita_vetor"] == pytest.approx(margem_mais_5pp, abs=1e-3)


def test_reverse_dcf_operacional_sem_solucao_quando_guard_bloqueia_toda_a_faixa():
    # Mesmos vetores sintéticos da investigação real RAIL3 (ver teste de
    # sensibilidade CAPEX x crescimento acima), com dívida líquida real
    # (alta) - o guard de patrimônio negativo bloqueia o cálculo em TODO o
    # intervalo plausível de margem testado (nem +50pp de margem EBIT
    # sustenta o patrimônio positivo contra essa dívida) - resultado
    # VÁLIDO (achado real sobre a estrutura de capital), não um erro.
    base = _premissas(
        margem_ebit=[0.3135] * 5,
        capex_sobre_receita=[0.3657] * 5,
        da_sobre_receita=[0.1821] * 5,
        capital_giro_sobre_receita_incremental=[0.3870] * 5,
        aliquota_impostos=0.2731,
        wacc=0.19,
        g_terminal=0.069,
        divida_liquida=40_000_000_000.0,
        receita_base=9_000_000_000.0,
        acoes=1_460_000_000.0,
    )
    resultado = resolver_margem_ebit_implicita(base, preco_mercado=20.0)

    assert resultado["disponivel"] is False
    assert resultado["tipo_resultado"] == "SEM_SOLUCAO_GUARD_PATRIMONIO_NEGATIVO"
    assert resultado["delta_margem_ebit_implicito_pp"] is None


def test_reverse_dcf_operacional_sem_solucao_quando_preco_acima_do_teto_plausivel():
    premissas = _premissas()
    preco_no_teto = calcular_dcf_operacional(
        {**premissas, "margem_ebit": [x + 0.50 for x in premissas["margem_ebit"]]}
    )["preco_alvo"]
    resultado = resolver_margem_ebit_implicita(premissas, preco_no_teto * 10, delta_max_pp=50.0)

    assert resultado["disponivel"] is False
    assert resultado["tipo_resultado"] == "SEM_SOLUCAO_ACIMA_DO_TETO_PLAUSIVEL"


def test_reverse_dcf_operacional_recusa_quando_motor_ja_bloqueado():
    resultado = resolver_margem_ebit_implicita({"motivo_bloqueio": "instituição financeira"}, 20.0)
    assert resultado["disponivel"] is False
    assert "bloqueado" in resultado["motivo"]


def test_reverse_dcf_operacional_recusa_premissas_sem_margem_ebit():
    resultado = resolver_margem_ebit_implicita({"wacc": 0.12}, 20.0)
    assert resultado["disponivel"] is False
    assert resultado["delta_margem_ebit_implicito_pp"] is None


def test_reverse_dcf_operacional_recusa_preco_mercado_invalido():
    assert resolver_margem_ebit_implicita(_premissas(), 0.0)["disponivel"] is False
    assert resolver_margem_ebit_implicita(_premissas(), None)["disponivel"] is False

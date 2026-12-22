# -*- coding: utf-8 -*-
"""Testes puros do DCF de três cenários."""
from unittest.mock import patch

import pytest

from data.coordenador_central.dcf import (
    calcular_dcf, calcular_sensibilidade_dcf, resolver_crescimento_implicito,
)
from data.coordenador_central import premissas_automaticas as _pa


# montar_pareceres() (testado abaixo em test_pareceres_nao_atribuem_dcf_
# ao_reviewer_sem_execucao_do_model_builder) sempre chama
# premissas_automaticas.contexto_macro() pra montar o parecer do Macro
# Analyst (Fase F, pareceres.py:_parecer_macro) - mocka-se aqui pra este
# arquivo (testes puros, zero rede) não bater em data/macro.py de verdade.
@pytest.fixture(autouse=True)
def _contexto_macro_mockado():
    with patch.object(_pa, "contexto_macro", return_value={
        "rf": {"valor": None, "motivo": "mockado neste teste"},
        "ipca": {"valor": None, "motivo": "mockado neste teste"},
        "erp": None, "erp_fonte": None, "crescimento_real_teto": None,
        "teto_crescimento_perpetuo": None, "beta_ticker": None, "ke_ticker": None,
    }):
        yield


def _premissas(**sobrescritas):
    base = {
        "fcf_base": 1000.0,
        "crescimento_fcf_otimista": 0.12,
        "crescimento_fcf_base": 0.08,
        "crescimento_fcf_pessimista": 0.02,
        "wacc": 0.12,
        "g_terminal": 0.03,
        "divida_liquida": 500.0,
        "acoes": 100.0,
        "fonte_premissas": "teste",
        "data_base": "2026-11-04",
    }
    base.update(sobrescritas)
    return base


def test_dcf_calcula_tres_cenarios_e_ordena_alvos():
    resultado = calcular_dcf(_premissas(), preco_atual=20.0)
    assert resultado["disponivel"] is True
    cenarios = resultado["cenarios"]
    assert set(cenarios) == {"otimista", "base", "pessimista"}
    assert cenarios["otimista"]["preco_alvo"] > cenarios["base"]["preco_alvo"]
    assert cenarios["base"]["preco_alvo"] > cenarios["pessimista"]["preco_alvo"]
    assert cenarios["base"]["upside_pct"] is not None
    assert len(cenarios["base"]["projecao"]) == 5


def test_dcf_nao_inventa_premissas_ausentes():
    resultado = calcular_dcf({"fcf_base": 100.0}, preco_atual=10.0)
    assert resultado["disponivel"] is False
    assert "wacc" in resultado["campos_faltantes"]
    assert resultado["cenarios"] == {}


def test_dcf_bloqueia_wacc_menor_ou_igual_ao_crescimento_terminal():
    resultado = calcular_dcf(_premissas(wacc=0.03, g_terminal=0.03), preco_atual=10.0)
    assert resultado["disponivel"] is False
    assert "WACC" in resultado["motivo"]


def test_dcf_bloqueia_fcf_negativo_e_acoes_invalidas():
    assert calcular_dcf(_premissas(fcf_base=-10), 10)["disponivel"] is False
    assert calcular_dcf(_premissas(acoes=0), 10)["disponivel"] is False


def test_dcf_aceita_caixa_liquido_como_divida_negativa():
    resultado = calcular_dcf(_premissas(divida_liquida=-500), preco_atual=20)
    assert resultado["disponivel"] is True
    assert resultado["cenarios"]["base"]["valor_patrimonio"] > resultado["cenarios"]["base"]["valor_empresa"]



# ============================================================================
# Guard de patrimônio negativo (Etapa 1.2, 2026-12-22) - mesmo racional do
# RAIL3 em dcf_operacional.py, replicado por cenário porque calcular_dcf
# produz três cenários independentes.
# ============================================================================

def test_dcf_bloqueia_cenario_com_patrimonio_negativo_sem_bloquear_os_outros():
    # Dívida líquida entre o valor da firma do cenário pessimista (~10979.6
    # com as taxas-padrão de _premissas) e o do cenário base (~14030.8) -
    # só o pessimista deveria cruzar pra patrimônio negativo.
    resultado = calcular_dcf(_premissas(divida_liquida=12000.0), preco_atual=20.0)
    assert resultado["disponivel"] is True  # premissas em si eram suficientes

    pessimista = resultado["cenarios"]["pessimista"]
    assert pessimista["disponivel"] is False
    assert pessimista["preco_alvo"] is None
    assert pessimista["upside_pct"] is None
    assert pessimista["tipo_bloqueio"] == _pa.TIPO_BLOQUEIO_REJEICAO_MODELO
    assert "patrim" in pessimista["motivo"].lower()
    # Transparência: valor da firma/dívida continuam expostos mesmo bloqueado.
    assert pessimista["valor_empresa"] < pessimista["divida_liquida"]

    base = resultado["cenarios"]["base"]
    otimista = resultado["cenarios"]["otimista"]
    assert base["disponivel"] is True and base["preco_alvo"] is not None
    assert otimista["disponivel"] is True and otimista["preco_alvo"] is not None


def test_sensibilidade_dcf_marca_celula_indisponivel_quando_patrimonio_fica_negativo():
    resultado = calcular_sensibilidade_dcf(_premissas(divida_liquida=11300.0), preco_atual=20.0)
    assert resultado["disponivel"] is True

    linha_wacc_alto = next(l for l in resultado["linhas"] if l["delta_wacc"] == pytest.approx(0.02))
    celula_bloqueada = linha_wacc_alto["celulas"][0]
    assert celula_bloqueada["disponivel"] is False
    assert celula_bloqueada["preco_alvo"] is None
    assert celula_bloqueada["motivo"] is not None and "patrim" in celula_bloqueada["motivo"].lower()

    linha_wacc_base = next(l for l in resultado["linhas"] if l["delta_wacc"] == pytest.approx(0.0))
    celula_disponivel = linha_wacc_base["celulas"][2]
    assert celula_disponivel["disponivel"] is True
    assert celula_disponivel["preco_alvo"] is not None


def test_reverse_dcf_agregado_acha_fronteira_quando_guard_bloqueia_g_baixo():
    # Dívida líquida entre o valor da firma do cenário base em g=0 (~11436.9)
    # e em g=0.07 (~22331.1) - o guard bloqueia g_terminal baixo, mas existe
    # solução em g mais alto porque valor_empresa(g) é monótono crescente
    # (Gordon Growth).
    premissas = _premissas(divida_liquida=12500.0)
    bloqueado_em_zero = calcular_dcf({**premissas, "g_terminal": 0.0})["cenarios"]["base"]
    assert bloqueado_em_zero["disponivel"] is False
    disponivel_em_007 = calcular_dcf({**premissas, "g_terminal": 0.07})["cenarios"]["base"]
    assert disponivel_em_007["disponivel"] is True

    preco_sintetico = disponivel_em_007["preco_alvo"]
    resultado = resolver_crescimento_implicito(premissas, preco_sintetico)

    assert resultado["disponivel"] is True
    assert resultado["g_terminal_implicito"] == pytest.approx(0.07, abs=1e-3)
    # Prova de que a fronteira foi de fato buscada (não ficou presa em g=0,
    # que estava bloqueado pelo guard).
    assert resultado["dominio_busca"]["minimo"] > 0.0
    assert resultado["preco_alvo_round_trip"] == pytest.approx(preco_sintetico, rel=1e-4)


def test_fluxo_monta_premissas_somente_com_dados_observados_e_taxas_manuais():
    from data.coordenador_central.fluxos import _anexar_premissas_dcf

    resultados = {"analise_ticker": {"dados": {"fundamentos": {
        "fluxo_caixa_livre": 1000.0, "ebitda": 500.0,
        "divida_liquida_ebitda": 1.2, "valor_mercado": 10000.0,
        "preco": 20.0, "moeda": "BRL", "moeda_fonte": "BRL", "consultado_em": "2026-11-04",
    }}}}
    taxas = {
        "crescimento_fcf_otimista": 12, "crescimento_fcf_base": 8,
        "crescimento_fcf_pessimista": 2, "wacc": 12, "g_terminal": 3,
    }
    _anexar_premissas_dcf(resultados, taxas)
    premissas = resultados["analise_ticker"]["dados"]["premissas_dcf"]
    assert premissas["fcf_base"] == 1000.0
    assert premissas["divida_liquida"] == 600.0
    assert premissas["acoes"] == 500.0
    assert premissas["wacc"] == 0.12
    assert premissas["crescimento_fcf_base"] == 0.08


# ============================================================================
# resolver_crescimento_implicito (Fase 3, módulo M4 - reverse DCF sobre o
# motor agregado) - testes puros, zero rede.
# ============================================================================

def test_reverse_dcf_agregado_acha_g_que_reproduz_preco_de_mercado_sintetico():
    premissas = _premissas()
    # Preço de mercado sintético: o próprio preço-alvo com g=0.05 (dentro
    # do domínio [0, wacc=0.12)) - prova que a bisseção converge pro MESMO
    # g usado para gerar o preço, não um número aproximado qualquer.
    preco_sintetico = calcular_dcf({**premissas, "g_terminal": 0.05})["cenarios"]["base"]["preco_alvo"]

    resultado = resolver_crescimento_implicito(premissas, preco_sintetico)

    assert resultado["disponivel"] is True
    assert resultado["g_terminal_implicito"] == pytest.approx(0.05, abs=1e-4)
    # Round-trip: recalcular com o g encontrado tem que bater com o preço de
    # mercado usado como alvo (prova de convergência correta da bisseção).
    assert resultado["preco_alvo_round_trip"] == pytest.approx(preco_sintetico, rel=1e-4)
    assert abs(resultado["diferenca_round_trip_pct"]) < 0.01


def test_reverse_dcf_agregado_sem_solucao_quando_g_implicito_seria_negativo():
    premissas = _premissas()
    preco_em_g0 = calcular_dcf({**premissas, "g_terminal": 0.0})["cenarios"]["base"]["preco_alvo"]
    # Preço de mercado abaixo do preço-alvo em g=0% só seria explicável com
    # g negativo - fora do domínio aceito por calcular_dcf (guard "g < 0").
    resultado = resolver_crescimento_implicito(premissas, preco_em_g0 * 0.5)

    assert resultado["disponivel"] is False
    assert resultado["tipo_resultado"] == "SEM_SOLUCAO_G_IMPLICITO_NEGATIVO"
    assert resultado["g_terminal_implicito"] is None


def test_reverse_dcf_agregado_recusa_quando_motor_ja_bloqueado():
    resultado = resolver_crescimento_implicito({"motivo_bloqueio": "instituição financeira"}, 20.0)
    assert resultado["disponivel"] is False
    assert "bloqueado" in resultado["motivo"]


def test_reverse_dcf_agregado_recusa_premissas_insuficientes():
    resultado = resolver_crescimento_implicito({"wacc": 0.12}, 20.0)
    assert resultado["disponivel"] is False
    assert resultado["g_terminal_implicito"] is None


def test_reverse_dcf_agregado_recusa_preco_mercado_invalido():
    resultado = resolver_crescimento_implicito(_premissas(), 0.0)
    assert resultado["disponivel"] is False
    resultado2 = resolver_crescimento_implicito(_premissas(), None)
    assert resultado2["disponivel"] is False


def test_fluxo_nao_inventa_dados_base_quando_fundamentos_faltam():
    from data.coordenador_central.fluxos import _anexar_premissas_dcf

    resultados = {"analise_ticker": {"dados": {"fundamentos": {"preco": 10.0}}}}
    taxas = {
        "crescimento_fcf_otimista": 12, "crescimento_fcf_base": 8,
        "crescimento_fcf_pessimista": 2, "wacc": 12, "g_terminal": 3,
    }
    _anexar_premissas_dcf(resultados, taxas)
    premissas = resultados["analise_ticker"]["dados"]["premissas_dcf"]
    resultado = calcular_dcf(premissas, preco_atual=10)
    assert resultado["disponivel"] is False
    assert "Moeda de origem" in resultado["motivo"]



def test_pareceres_nao_atribuem_dcf_ao_reviewer_sem_execucao_do_model_builder():
    from data.coordenador_central.pareceres import montar_pareceres

    premissas = _premissas()
    premissas["moeda"] = "BRL"
    resultado = montar_pareceres({
        "analise_ticker": {"dados": {
            "fundamentos": {"preco": 20.0, "pl": 10.0},
            "premissas_dcf": premissas,
        }},
    }, ticker="TEST3")
    model_builder = next(a for a in resultado["analistas"] if a["id"] == "model_builder")
    reviewer = next(a for a in resultado["analistas"] if a["id"] == "valuation_reviewer")
    # O parecer não executa especialistas implicitamente nem apresenta
    # um DCF como revisado quando o fluxo não acionou Model Builder.
    assert model_builder["recomendacao"] == "INSUFICIENTE"
    assert reviewer["recomendacao"] == "INSUFICIENTE"
    assert reviewer["preco_alvo"] is None



def test_fluxo_bloqueia_calculo_quando_moeda_da_cotacao_e_fonte_divergem():
    from data.coordenador_central.fluxos import _anexar_premissas_dcf

    resultados = {"analise_ticker": {"dados": {"fundamentos": {
        "fluxo_caixa_livre": 1000.0, "ebitda": 500.0,
        "divida_liquida_ebitda": 1.2, "valor_mercado": 10000.0,
        "preco": 20.0, "moeda": "BRL", "moeda_fonte": "USD",
    }}}}
    taxas = {
        "crescimento_fcf_otimista": 12, "crescimento_fcf_base": 8,
        "crescimento_fcf_pessimista": 2, "wacc": 12, "g_terminal": 3,
    }
    _anexar_premissas_dcf(resultados, taxas)
    premissas = resultados["analise_ticker"]["dados"]["premissas_dcf"]
    resultado = calcular_dcf(premissas, preco_atual=20)
    assert resultado["disponivel"] is False
    assert "Moeda" in resultado["motivo"]


def test_sensibilidade_dcf_matriz_5x5_e_centro_igual_ao_cenario_base():
    from data.coordenador_central.dcf import calcular_sensibilidade_dcf

    premissas = _premissas()
    resultado = calcular_sensibilidade_dcf(premissas, preco_atual=20)
    assert resultado["disponivel"] is True
    assert len(resultado["linhas"]) == 5
    assert all(len(linha["celulas"]) == 5 for linha in resultado["linhas"])
    centro = resultado["linhas"][2]["celulas"][2]["preco_alvo"]
    base = calcular_dcf(premissas, preco_atual=20)["cenarios"]["base"]["preco_alvo"]
    assert centro == base


def test_sensibilidade_dcf_bloqueia_premissas_invalidas_sem_inventar():
    from data.coordenador_central.dcf import calcular_sensibilidade_dcf

    resultado = calcular_sensibilidade_dcf(_premissas(wacc=0.02, g_terminal=0.03), preco_atual=20)
    assert resultado["disponivel"] is False
    assert resultado["linhas"] == []



def test_dcf_preserva_origem_e_fonte_da_divida_para_auditoria():
    premissas = _premissas(
        origem_divida_liquida="CVM — balanço patrimonial consolidado",
        fonte_divida_liquida="CVM ITR 2T2026",
    )
    resultado = calcular_dcf(premissas, preco_atual=20.0)
    assert resultado["disponivel"] is True
    assert resultado["premissas"]["origem_divida_liquida"] == "CVM — balanço patrimonial consolidado"
    assert resultado["premissas"]["fonte_divida_liquida"] == "CVM ITR 2T2026"


# ============================================================
# Gap Ke-g estruturalmente alto degrada a recomendação do parecer de
# Valuation (2026-12-08, ver docs/auditoria-pvp-gordon-bancos-20261207.md
# e pareceres.py:_parecer_valuation). Cenário real confirmado em produção
# (BPAC11, Model Builder/P-VP Gordon) e em dado real de DCF automático
# não-financeiro (CSNA3, ke~26,9%/g~6,9%, gap~20pp) - ver relato da PR.
# Os dois testes abaixo usam premissas sintéticas (mesma ordem de
# grandeza do caso real) pra garantir cobertura determinística, não
# dependente de rede.
# ============================================================

def test_parecer_valuation_degrada_recomendacao_quando_gap_ke_g_extremo():
    """Gap Ke-g > LIMIAR_KE_GAP_G_PP (análogo a BPAC11/CSNA3, ~20,7 p.p.):
    o DCF calcula um upside fortemente negativo (matematicamente correto),
    mas a recomendação não pode virar VENDA de confiança plena - precisa
    degradar para NEUTRO, preservando o número exibido intacto."""
    from data.coordenador_central.pareceres import _parecer_valuation

    premissas = _premissas(
        wacc=0.2756, g_terminal=0.069,
        crescimento_fcf_otimista=0.079, crescimento_fcf_base=0.069, crescimento_fcf_pessimista=0.059,
        divida_liquida=0.0,
    )
    premissas["moeda"] = "BRL"
    analise = {
        "fundamentos": {"preco": 200.0, "pl": None, "moeda": "BRL"},
        "comparativo_setorial": {},
        "premissas_dcf": premissas,
    }

    # O upside "cru" do DCF (sem nenhuma correção) seria fortemente
    # negativo e, pela regra antiga (upside <= -10 => VENDA), teria virado
    # VENDA - prova de que este cenário de fato aciona a degradação.
    upside_cru = calcular_dcf(premissas, preco_atual=200.0)["cenarios"]["base"]["upside_pct"]
    assert upside_cru <= -10

    parecer = _parecer_valuation(analise, {}, [])
    assert parecer["dcf"]["disponivel"] is True
    # Número exibido INALTERADO - mesmo valor cru do DCF.
    assert parecer["upside_pct"] == upside_cru
    assert parecer["preco_alvo"] == calcular_dcf(premissas, preco_atual=200.0)["cenarios"]["base"]["preco_alvo"]
    # Só o rótulo/recomendação degradam.
    assert parecer["recomendacao"] == "NEUTRO"
    assert "GAP" in parecer["vies"].upper() and "Ke" in parecer["vies"]
    assert any("Ke" in c and "g" in c.lower() for c in parecer["contras"])


def test_parecer_valuation_mantem_comportamento_com_gap_ke_g_normal():
    """Caso de controle: gap Ke-g abaixo do limiar (9 p.p. - LIMIAR_KE_GAP_G_PP
    recalibrado pra 11 p.p. em 2026-12-10, ver docs/auditoria-valuation-
    integridade-20261210.md item C2 e o comentário de LIMIAR_KE_GAP_G_PP em
    valuation_setorial.py) com upside igualmente negativo (<=-10) - precisa
    CONTINUAR virando VENDA, exatamente como antes desta correção, pra provar
    que o caso comum não quebrou."""
    from data.coordenador_central.pareceres import _parecer_valuation

    premissas = _premissas(
        wacc=0.15, g_terminal=0.06,
        crescimento_fcf_otimista=0.07, crescimento_fcf_base=0.06, crescimento_fcf_pessimista=0.05,
        divida_liquida=0.0,
    )
    premissas["moeda"] = "BRL"
    analise = {
        "fundamentos": {"preco": 200.0, "pl": None, "moeda": "BRL"},
        "comparativo_setorial": {},
        "premissas_dcf": premissas,
    }

    upside_cru = calcular_dcf(premissas, preco_atual=200.0)["cenarios"]["base"]["upside_pct"]
    assert upside_cru <= -10

    parecer = _parecer_valuation(analise, {}, [])
    assert parecer["dcf"]["disponivel"] is True
    assert parecer["upside_pct"] == upside_cru
    assert parecer["recomendacao"] == "VENDA"
    assert parecer["vies"] == "VALOR INTRÍNSECO ABAIXO DO PREÇO"

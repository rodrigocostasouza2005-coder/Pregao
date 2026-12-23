# -*- coding: utf-8 -*-
"""Testes do fallback mecânico de P/L setorial em
data/coordenador_central/pareceres.py:_parecer_valuation (2026-12-08, ver
docs/auditoria-fallback-pl-setorial-20261208.md) - mesmo padrão sintético
determinístico de tests/test_coordenador_dcf.py (PR #421): fixtures
numéricas fixas, zero chamada de rede, análogas aos casos reais medidos
na auditoria (citados em cada teste).

Dois fixes cobertos, ambos no espírito "nenhum preço-alvo/upside muda,
só a confiança da recomendação (COMPRA/VENDA -> NEUTRO)":

  Fix A - o fallback por P/L setorial nunca pondera por ROE/qualidade.
  Quando ROE próprio e ROE mediano do setor contradizem a direção do
  P/L (prêmio com ROE alto, ou desconto com ROE baixo), degrada pra
  NEUTRO.

  Fix B - o `pl` usado no fallback é validado contra P/VP e ROE da
  própria ação pela identidade contábil P/VP = P/L × ROE; quando o
  desvio excede LIMIAR_PVP_IMPLICITO_DESVIO_REL, o `pl` é descartado
  SÓ deste fallback (alvo_proprio vira None, igual a pl ausente hoje).
"""
from data.coordenador_central.pareceres import _parecer_valuation


def _analise(preco, pl, pl_setor, roe=None, roe_setor=None, pvp=None):
    """Monta o payload mínimo que _parecer_valuation espera, sem DCF
    (premissas_dcf ausente -> alvo_dcf is None -> é o fallback por P/L
    setorial quem decide, cenário comum aos dois fixes)."""
    return {
        "fundamentos": {"preco": preco, "pl": pl, "roe": roe, "pvp": pvp, "moeda": "R$"},
        "comparativo_setorial": {"pl_mediana": pl_setor, "roe_mediana": roe_setor},
        "premissas_dcf": None,
    }


# ============================================================
# Fix A - ROE contradiz a direção do P/L setorial
# ============================================================

def test_venda_degrada_para_neutro_quando_premio_tem_roe_acima_do_setor():
    """Análogo real a ITUB4 (preço R$39,14; P/L 9,25x vs mediana 5,75x;
    ROE 20,96%) e WEGE3 (ROE 29,88%, não é banco) - a auditoria mostrou
    os dois recebendo VENDA (upside ~-37,8%) só porque negociam a prêmio
    de P/L, mesmo com ROE acima da mediana do setor. Com roe >= roe_setor,
    o prêmio é plausivelmente qualidade, não sobrepreço - degrada."""
    analise = _analise(preco=39.14, pl=9.253, pl_setor=5.75, roe=20.956, roe_setor=12.0)
    parecer = _parecer_valuation(analise, {}, [])

    assert parecer["dcf"]["disponivel"] is False
    # Números exibidos INALTERADOS - mesmo alvo/upside de sempre.
    upside_esperado = (5.75 / 9.253 - 1) * 100
    assert parecer["upside_pl_setorial_pct"] == upside_esperado
    assert parecer["upside_pct"] == upside_esperado
    assert parecer["preco_alvo"] == 39.14 * 5.75 / 9.253
    # Só o rótulo/recomendação degradam.
    assert parecer["recomendacao"] == "NEUTRO"
    assert "ROE" in parecer["vies"] and "BAIXA CONFIABILIDADE" in parecer["vies"]
    assert any("ROE" in c and "qualidade" in c.lower() for c in parecer["contras"])


def test_compra_degrada_para_neutro_quando_desconto_tem_roe_abaixo_do_setor():
    """Possível "value trap": desconto de P/L (upside_proprio >= 10) com
    ROE próprio <= ROE mediano do setor - o desconto pode refletir
    fundamento mais fraco, não pechincha. Degrada pra NEUTRO."""
    analise = _analise(preco=10.01, pl=3.667, pl_setor=7.15, roe=5.0, roe_setor=20.0)
    parecer = _parecer_valuation(analise, {}, [])

    upside_esperado = (7.15 / 3.667 - 1) * 100
    assert upside_esperado >= 10
    assert parecer["upside_pct"] == upside_esperado
    assert parecer["preco_alvo"] == 10.01 * 7.15 / 3.667
    assert parecer["recomendacao"] == "NEUTRO"
    assert "ROE" in parecer["vies"] and "BAIXA CONFIABILIDADE" in parecer["vies"]
    assert any("value trap" in c.lower() for c in parecer["contras"])


def test_venda_mantida_quando_roe_tambem_esta_abaixo_do_setor():
    """Caso de controle: prêmio de P/L (upside <= -10) com ROE próprio
    TAMBÉM abaixo da mediana do setor - o sinal de ROE CONFIRMA a leitura
    do P/L (nada de qualidade escondida), não contradiz - precisa
    CONTINUAR em VENDA, exatamente como antes do Fix A."""
    analise = _analise(preco=39.14, pl=9.253, pl_setor=5.75, roe=8.0, roe_setor=12.0)
    parecer = _parecer_valuation(analise, {}, [])

    assert parecer["recomendacao"] == "VENDA"
    assert parecer["vies"] == "PRÊMIO RELATIVO"


def test_compra_mantida_quando_roe_tambem_esta_acima_do_setor():
    """Caso de controle análogo real a PINE4 (ROE 41,98%, o maior do
    grupo testado na auditoria, com P/L baixo -> COMPRA +95,1%): ROE
    acima da mediana do setor CONFIRMA a leitura de desconto do P/L -
    precisa CONTINUAR em COMPRA, provando que o caso comum não quebrou."""
    analise = _analise(preco=10.01, pl=3.667, pl_setor=7.15, roe=25.0, roe_setor=12.0)
    parecer = _parecer_valuation(analise, {}, [])

    assert parecer["recomendacao"] == "COMPRA"
    assert parecer["vies"] == "DESCONTO RELATIVO"


# ============================================================
# Fix B - P/L inconsistente com P/VP/ROE da própria ação (identidade
# contábil P/VP = P/L × ROE) - blindagem LOCAL deste fallback
# ============================================================

def test_pl_descartado_do_fallback_quando_inconsistente_com_pvp_roe_caso_bpac11():
    """Fixture SINTÉTICA com os números REAIS medidos em 2026-12-08 pra
    BPAC11 (rede real, yfinance, ver docs/auditoria-fallback-pl-
    setorial-20261208.md item 5 e a investigação desta missão): preço
    R$54,35, P/L trailing 88,52x, P/VP 3,246x, ROE 24,363%. P/VP
    implícito pelo P/L/ROE = 88,52 * 0,24363 ≈ 21,57x - desvio de
    ~564% frente ao P/VP real, muito acima do limiar de 200%
    (LIMIAR_PVP_IMPLICITO_DESVIO_REL). Fixa (não depende de rede) -
    documentado como fato medido, não hipótese; se o dado do provedor
    for corrigido no futuro, este teste segue válido por ser sintético."""
    analise = _analise(preco=54.35, pl=88.518, pl_setor=5.75, roe=24.363, roe_setor=7.15, pvp=3.246)
    parecer = _parecer_valuation(analise, {}, [])

    assert parecer["dcf"]["disponivel"] is False
    # alvo_proprio vira None, igual a quando pl já é None hoje.
    assert parecer["preco_alvo_pl_setorial"] is None
    assert parecer["upside_pl_setorial_pct"] is None
    assert parecer["preco_alvo"] is None
    assert parecer["upside_pct"] is None
    assert parecer["recomendacao"] == "INSUFICIENTE"
    assert parecer["vies"] == "VALUATION INSUFICIENTE"
    # Limitação visível, citando os dois valores reais (pl cru e o P/L
    # implícito pelo P/VP/ROE reais) - nunca escondendo o motivo.
    assert len(parecer["limitacoes"]) == 1
    texto = parecer["limitacoes"][0]
    assert "88.5" in texto or "88,5" in texto
    assert any("88.5" in c or "88,5" in c for c in parecer["contras"])


def test_pl_mantido_no_fallback_quando_consistente_com_pvp_roe_caso_itub4():
    """Caso de controle com os números REAIS medidos em 2026-12-08 pra
    ITUB4 (rede real, yfinance): P/L 9,253x, P/VP 1,882x, ROE 20,956% -
    desvio real de ~3,0%, bem abaixo do limiar. O fallback precisa
    CONTINUAR calculando alvo_proprio normalmente, provando que o caso
    saudável não quebrou com o Fix B."""
    analise = _analise(preco=39.14, pl=9.253, pl_setor=5.75, roe=20.956, roe_setor=20.956, pvp=1.882)
    parecer = _parecer_valuation(analise, {}, [])

    assert parecer["preco_alvo_pl_setorial"] is not None
    assert parecer["preco_alvo_pl_setorial"] == 39.14 * 5.75 / 9.253
    assert parecer["limitacoes"] == []
    assert not any("descartado" in c.lower() for c in parecer["contras"])


# ============================================================
# Guard de patrimônio negativo no DCF (Etapa 1.2, 2026-12-22) - distinguir
# "DCF bloqueado por patrimônio negativo" de "DCF indisponível por falta de
# premissas": premissas aqui são COMPLETAS (dcf["disponivel"] True), só o
# cenário-base projeta patrimônio negativo (dívida líquida > valor da
# firma nesse cenário) - ver data/coordenador_central/dcf.py:calcular_dcf.
# ============================================================

def test_dcf_bloqueado_por_patrimonio_negativo_nao_finge_metodo_dcf_nem_falta_de_premissas():
    premissas_dcf = {
        "fcf_base": 1000.0, "wacc": 0.12, "g_terminal": 0.03,
        "crescimento_fcf_otimista": 0.12, "crescimento_fcf_base": 0.08,
        "crescimento_fcf_pessimista": 0.02,
        # Valor da firma do cenário base com estas taxas é ~R$14.030,80 -
        # dívida líquida acima disso cruza pro guard de patrimônio negativo.
        "divida_liquida": 14500.0, "acoes": 100.0,
        "fonte_premissas": "teste", "data_base": "2026-12-22",
    }
    analise = {
        "fundamentos": {"preco": 20.0, "pl": 9.0, "roe": 15.0, "pvp": 1.2, "moeda": "R$"},
        "comparativo_setorial": {"pl_mediana": 10.0, "roe_mediana": 14.0},
        "premissas_dcf": premissas_dcf,
    }
    parecer = _parecer_valuation(analise, {}, [])

    # Premissas eram suficientes - não é o caso "DCF indisponível".
    assert parecer["dcf"]["disponivel"] is True
    assert parecer["dcf"]["cenarios"]["base"]["disponivel"] is False
    # Sem outro preço-alvo, cai pro fallback de P/L setorial (número
    # inalterado - só a explicação do porquê do DCF não decidir muda).
    assert parecer["preco_alvo"] == parecer["preco_alvo_pl_setorial"]
    # O método não pode alegar "DCF... como alvo principal" (seria falso -
    # quem decidiu foi o P/L) nem "falta de premissas" (também falso - o
    # bloqueio é do guard de patrimônio, não de dado ausente).
    assert "alvo principal" not in parecer["metodo"]
    assert parecer["metodo"] != "Preço atual × P/L mediano setorial ÷ P/L atual; DCF não calculado por falta de premissas explícitas."
    assert "patrim" in parecer["metodo"].lower()
    assert "patrim" in (parecer["preco_alvo_rotulo"] or "").lower()
    assert any("patrim" in c.lower() for c in parecer["contras"])
    assert any("patrim" in c.lower() for c in parecer["limitacoes"])

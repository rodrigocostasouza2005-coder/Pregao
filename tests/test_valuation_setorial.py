# -*- coding: utf-8 -*-
"""Seleção de método de valuation por estrutura de capital + P/VP justo de
Gordon (data/coordenador_central/valuation_setorial.py).

Nasceu da revisão estrutural de 2026-11-28: a tela oferecia DCF de FCFF
líquido de dívida para BBSE3 (seguradora), onde a dívida líquida é insumo
da operação e o FCF não tem significado de FCFF. Zero rede, zero IA.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.coordenador_central import valuation_setorial as vs

# Dados REAIS de BBSE3 medidos em 2026-11-28 (data/radar.py:linha_valuation).
_BBSE3_ROE_PCT = 69.745004
_BBSE3_PRECO = 37.34
_BBSE3_PVP = 5.378079


# ============================================================
# Classificação de método
# ============================================================

def test_seguradora_e_banco_nao_recebem_dcf_de_fcff():
    for setores in (
        ("Seguros",),
        ("Insurance - Diversified",),
        ("Financial Services", "Insurance - Diversified"),
        ("Bancos",),
        ("Previdência",),
    ):
        escolha = vs.metodo_adequado(*setores)
        assert escolha["metodo"] == vs.METODO_PVP_GORDON, setores
        assert escolha["dcf_fcff_aplicavel"] is False
        # a escolha vem SEMPRE com o porquê (item 7 do pedido)
        assert "dívida líquida" in escolha["justificativa"]
        assert "ROE" in escolha["premissas_necessarias"]


def test_empresa_nao_financeira_continua_no_motor_unico_de_dcf():
    escolha = vs.metodo_adequado("Petróleo e Gás")
    assert escolha["metodo"] == vs.METODO_DCF_FCFF
    assert escolha["dcf_fcff_aplicavel"] is True
    assert "WACC" in escolha["premissas_necessarias"]


def test_setor_desconhecido_ou_ausente_nao_vira_instituicao_financeira():
    """Ausência de setor nunca pode mudar o método por acidente - cai no
    padrão do projeto, que é o motor único de DCF."""
    assert vs.e_instituicao_financeira(None, "", "   ") is False
    assert vs.metodo_adequado(None)["metodo"] == vs.METODO_DCF_FCFF


# ============================================================
# P/VP justo de Gordon
# ============================================================

def test_pvp_justo_segue_a_identidade_de_gordon():
    """ROE 20%, g 4%, Ke 12% -> P/VP justo = (0,20-0,04)/(0,12-0,04) = 2,0.
    Com VPA 10 -> preço justo 20."""
    resultado = vs.calcular_pvp_justo_gordon(
        {"roe": 0.20, "g": 0.04, "ke": 0.12, "vpa": 10.0, "moeda": "BRL"},
        preco_atual=16.0,
    )
    assert resultado["disponivel"] is True
    assert abs(resultado["pvp_justo"] - 2.0) < 1e-9
    assert abs(resultado["preco_alvo"] - 20.0) < 1e-9
    assert abs(resultado["upside_pct"] - 25.0) < 1e-9
    # payout implícito = 1 - g/ROE = 1 - 0,04/0,20 = 0,8
    assert abs(resultado["payout_implicito"] - 0.8) < 1e-9


def test_bbse3_com_premissas_explicitas_produz_preco_justo_coerente():
    """Caso de teste da missão: BBSE3 com ROE real e premissas do analista.
    O VPA vem da identidade preço ÷ P/VP (a fonte não publica VPA)."""
    vpa = vs.vpa_implicito(_BBSE3_PRECO, _BBSE3_PVP)
    assert vpa is not None and abs(vpa - _BBSE3_PRECO / _BBSE3_PVP) < 1e-9

    resultado = vs.calcular_pvp_justo_gordon(
        {"roe": _BBSE3_ROE_PCT / 100, "g": 0.05, "ke": 0.14, "vpa": vpa, "moeda": "BRL",
         "fonte_premissas": "ROE: yfinance; Ke e g: premissas do analista", "data_base": "2026-11-28"},
        preco_atual=_BBSE3_PRECO,
    )
    assert resultado["disponivel"] is True
    # (0,69745 - 0,05) / (0,14 - 0,05) = 7,194x de P/VP justo
    assert abs(resultado["pvp_justo"] - (0.69745004 - 0.05) / 0.09) < 1e-6
    # ROE muito acima do Ke => múltiplo justo acima do atual => upside
    assert resultado["pvp_justo"] > _BBSE3_PVP
    assert resultado["upside_pct"] > 0
    assert resultado["fonte_premissas"].startswith("ROE: yfinance")


def test_nenhuma_taxa_e_inventada_quando_premissa_falta():
    """Mesmo contrato de data/coordenador_central/dcf.py: sem premissa
    explícita, indisponível com os campos faltantes NOMEADOS - nunca um
    Ke/g padrão silencioso."""
    resultado = vs.calcular_pvp_justo_gordon({"roe": 0.20, "vpa": 10.0})
    assert resultado["disponivel"] is False
    assert set(resultado["campos_faltantes"]) == {"ke", "g"}
    assert "nenhuma taxa foi estimada" in resultado["motivo"].lower()

    vazio = vs.calcular_pvp_justo_gordon(None)
    assert vazio["disponivel"] is False
    assert set(vazio["campos_faltantes"]) == {"roe", "ke", "g", "vpa"}


def test_motivo_bloqueio_explicito_tem_prioridade_sobre_campos_faltantes():
    """Mesmo padrão de dcf.py: quando quem monta as premissas (ex.:
    data/coordenador_central/premissas_automaticas.py) já tem um motivo
    REAL e específico (ex.: beta indisponível, antes mesmo de calcular
    Ke), esse motivo chega intacto - não é substituído por um
    'campos_faltantes' genérico."""
    resultado = vs.calcular_pvp_justo_gordon({
        "motivo_bloqueio": "beta indisponível (histórico insuficiente).",
        "roe": None, "ke": None, "g": None, "vpa": None,
    })
    assert resultado["disponivel"] is False
    assert resultado["campos_faltantes"] == []
    assert resultado["motivo"] == "beta indisponível (histórico insuficiente)."


def test_ke_menor_ou_igual_a_g_nao_produz_multiplo():
    """Ke <= g faz o denominador zerar/inverter - o múltiplo explodiria
    (ou sairia negativo) e a tela mostraria um preço justo absurdo."""
    for ke, g in ((0.05, 0.05), (0.04, 0.06), (-0.02, 0.01)):
        resultado = vs.calcular_pvp_justo_gordon({"roe": 0.20, "ke": ke, "g": g, "vpa": 10.0})
        assert resultado["disponivel"] is False, (ke, g)
        assert "maior que o crescimento perpétuo" in resultado["motivo"]
        assert resultado.get("preco_alvo") is None


def test_roe_abaixo_do_crescimento_e_resultado_real_nao_preco_negativo():
    resultado = vs.calcular_pvp_justo_gordon({"roe": 0.03, "ke": 0.12, "g": 0.05, "vpa": 10.0})
    assert resultado["disponivel"] is False
    assert "destruindo valor" in resultado["motivo"]
    assert resultado.get("preco_alvo") is None


def test_patrimonio_negativo_invalida_o_multiplo():
    resultado = vs.calcular_pvp_justo_gordon({"roe": 0.20, "ke": 0.12, "g": 0.04, "vpa": -3.0})
    assert resultado["disponivel"] is False
    assert "positivo" in resultado["motivo"]


def test_vpa_implicito_degrada_sem_inventar():
    assert vs.vpa_implicito(None, 2.0) is None
    assert vs.vpa_implicito(10.0, None) is None
    assert vs.vpa_implicito(10.0, 0) is None


# ============================================================
# Transparência: aviso quando Ke está muito acima do g usado (2026-12-07,
# Opção 2 de docs/auditoria-pvp-gordon-bancos-20261207.md - "reforçar
# transparência, sem mudar nenhum número"). NUNCA entra em
# pvp_justo/preco_alvo/upside_pct - só nomeia explicitamente um gap Ke−g
# já grande, explicando que é o método (Ke via CAPM com Rf à vista) sob
# o regime de juros atual, não um defeito do papel específico.
#
# LIMIAR_KE_GAP_G_PP (11 p.p. desde 2026-12-10, recalibrado pela PR de
# fix/valuation-rf-threshold - ver docs/auditoria-valuation-integridade-
# 20261210.md item C2 e o comentário completo de LIMIAR_KE_GAP_G_PP em
# valuation_setorial.py) foi originalmente calibrado com dado real do
# pipeline completo (data/radar.py:linha_valuation -> premissas_automaticas
# -> calcular_pvp_justo_gordon), rede real, 2026-12-07, contra a Rf
# ANTIGA (curva ANBIMA à vista). A PR #425 (2026-12-09) normalizou essa
# Rf, baixando o Ke (e o gap Ke−g) ~3,94 p.p. pra todo o universo - os
# fixtures abaixo foram REFRESCADOS em 2026-12-10, mesmo pipeline, dado
# real de hoje contra a Rf NORMALIZADA (não mais os números de 2026-12-07
# contra a Rf antiga). BPAC11 (gap real medido hoje: 16,7 p.p.) e PSSA3
# (gap real medido hoje: 9,9 p.p.) são os dois casos reais usados abaixo
# - nenhum dos dois foi fabricado, ambos vêm do mesmo pipeline/dia da
# recalibração.
# ============================================================

# ROE/Ke/g/VPA reais do BPAC11 nesta consulta (2026-12-10, pipeline
# completo pós-PR #425/pós-recalibração - payout via fallback real).
# Gap Ke−g ≈ 16,7 p.p. - bem acima do novo limiar (11 p.p.).
_BPAC11_ROE, _BPAC11_KE, _BPAC11_G, _BPAC11_VPA = 0.24363, 0.2359180666853622, 0.06895739999999995, 16.743999698125617

# ROE/Ke/g/VPA reais de PSSA3 (Porto Seguro) nesta consulta (2026-12-10,
# mesmo pipeline/dia) - banco/seguradora real do universo coberto pelo
# PREGÃO com gap Ke−g medido hoje ≈9,9 p.p., abaixo do novo limiar de
# 11 p.p. - caso negativo real, não fabricado.
_PSSA3_ROE, _PSSA3_KE, _PSSA3_G, _PSSA3_VPA = 0.23405, 0.1675914282195337, 0.06895739999999995, 26.093999807338218


def test_aviso_ke_gap_alto_dispara_com_gap_real_grande_bpac11():
    resultado = vs.calcular_pvp_justo_gordon(
        {"roe": _BPAC11_ROE, "ke": _BPAC11_KE, "g": _BPAC11_G, "vpa": _BPAC11_VPA, "moeda": "BRL"},
        preco_atual=53.71,
    )
    assert resultado["disponivel"] is True
    assert resultado["ke_gap_g_pp"] == pytest.approx(16.7, abs=0.1)
    assert resultado["aviso_ke_gap_alto"] is True
    assert resultado["aviso_ke_gap_texto"] is not None
    assert "regime de juros" in resultado["aviso_ke_gap_texto"] or "juro real" in resultado["aviso_ke_gap_texto"]
    # deixa explícito que é característica do método, não defeito do papel específico
    assert "não é um defeito" in resultado["aviso_ke_gap_texto"]
    assert "cara" in resultado["aviso_ke_gap_texto"]
    # o aviso NUNCA altera o número calculado
    pvp_esperado = (_BPAC11_ROE - _BPAC11_G) / (_BPAC11_KE - _BPAC11_G)
    assert resultado["pvp_justo"] == pytest.approx(pvp_esperado)


def test_aviso_ke_gap_alto_nao_dispara_com_gap_real_pequeno_pssa3():
    """Caso negativo real (não fabricado): PSSA3, mesmo pipeline/dia do
    BPAC11 acima, tem o gap Ke−g abaixo do limiar - o aviso não deve
    aparecer, provando que o flag não é sempre-verdadeiro pro setor
    financeiro inteiro."""
    resultado = vs.calcular_pvp_justo_gordon(
        {"roe": _PSSA3_ROE, "ke": _PSSA3_KE, "g": _PSSA3_G, "vpa": _PSSA3_VPA, "moeda": "BRL"},
        preco_atual=40.97,
    )
    assert resultado["disponivel"] is True
    assert resultado["ke_gap_g_pp"] == pytest.approx(9.86, abs=0.1)
    assert resultado["ke_gap_g_pp"] < vs.LIMIAR_KE_GAP_G_PP
    assert resultado["aviso_ke_gap_alto"] is False
    assert resultado["aviso_ke_gap_texto"] is None


def test_texto_aviso_ke_gap_alto_e_none_sem_os_dois_numeros():
    assert vs.texto_aviso_ke_gap_alto(None, 0.05) is None
    assert vs.texto_aviso_ke_gap_alto(0.20, None) is None


def test_texto_aviso_ke_gap_alto_respeita_limiar_explicito():
    # gap de exatamente 10 p.p. - não dispara com limiar 15, dispara com limiar 5
    assert vs.texto_aviso_ke_gap_alto(0.15, 0.05, limiar_pp=15.0) is None
    assert vs.texto_aviso_ke_gap_alto(0.15, 0.05, limiar_pp=5.0) is not None
    assert vs.vpa_implicito(0, 2.0) is None
    assert vs.vpa_implicito(True, 2.0) is None


def test_upside_so_existe_com_cotacao_valida():
    premissas = {"roe": 0.20, "ke": 0.12, "g": 0.04, "vpa": 10.0}
    assert vs.calcular_pvp_justo_gordon(premissas)["upside_pct"] is None
    assert vs.calcular_pvp_justo_gordon(premissas, preco_atual=0)["upside_pct"] is None
    # preço justo == cotação => potencial nulo (tolerância de ponto
    # flutuante: o múltiplo passa por duas divisões antes de voltar a 20).
    assert abs(vs.calcular_pvp_justo_gordon(premissas, preco_atual=20.0)["upside_pct"]) < 1e-9


# ============================================================
# REVISÃO INDEPENDENTE DA PR #372 (achados 5 e 9)
# ============================================================

def test_classificacao_funciona_com_setor_e_industria_do_yfinance():
    """Achado 5: a Visão 360 usava `config.info_ativo(ticker)` como
    "fallback yfinance" pra decidir o setor, mas essa função NUNCA
    devolve setor/indústria (só ticker/mercado/pais/moeda/
    simbolo_provedor) - era código morto. Na prática, banco/seguradora
    fora do dict curado `config.IBOVESPA_SETORES` caía silenciosamente
    como não-financeiro e recebia o DCF de FCFF inadequado.

    O fallback real é o perfil institucional, que traz estes rótulos.
    Este teste fixa que eles bastam sozinhos, sem o rótulo interno."""
    # só os rótulos do yfinance, sem nenhum setor interno (caso de um
    # banco/seguradora fora do universo curado)
    assert vs.metodo_adequado(None, None, "Financial Services",
                              "Insurance - Property & Casualty")["metodo"] == vs.METODO_PVP_GORDON
    assert vs.metodo_adequado(None, None, "Financial Services",
                              "Banks - Regional")["metodo"] == vs.METODO_PVP_GORDON
    # e uma não-financeira com rótulos do yfinance segue no DCF
    assert vs.metodo_adequado(None, None, "Energy",
                              "Oil & Gas Integrated")["metodo"] == vs.METODO_DCF_FCFF



# ============================================================
# Classificação commodity/growth do crescimento perpétuo (missão
# "metodologia dedicada pra commodity/growth", 2026-11-30) - ver
# docstring do módulo pro racional completo. metodo_adequado continua
# sempre devolvendo METODO_DCF_FCFF pra estes setores (o motor de
# cálculo não muda, só `classificacao_g` - ver
# data/coordenador_central/premissas_automaticas.py).
# ============================================================

def test_e_commodity_reconhece_setores_curados_e_rotulos_yfinance():
    for setores in (
        ("Mineração e Siderurgia",), ("Petróleo e Gás",), ("Agro e Alimentos",), ("Papel e Celulose",),
        ("Other Industrial Metals & Mining",), ("Steel",), ("Oil & Gas Integrated",),
        ("Paper & Paper Products",),
    ):
        assert vs.e_commodity(*setores), setores


def test_e_commodity_nao_reconhece_setor_neutro_ou_ausente():
    assert vs.e_commodity("Varejo") is False
    assert vs.e_commodity("Energia Elétrica") is False
    assert vs.e_commodity(None, "", "   ") is False


def test_metodo_adequado_commodity_classifica_g_teto_macro_independente_de_payout():
    # Commodity é sempre elegível ao escape de teto macro quando g_roe
    # sai negativo - não depende de payout (diferente de growth).
    for payout in (None, 0.0, 5.0819, -1.0):
        escolha = vs.metodo_adequado("Mineração e Siderurgia", payout=payout)
        assert escolha["metodo"] == vs.METODO_DCF_FCFF
        assert escolha["dcf_fcff_aplicavel"] is True
        assert escolha["classificacao_g"] == vs.CLASSIFICACAO_G_TETO_MACRO_COMMODITY
        assert escolha["justificativa_g"]


def test_metodo_adequado_growth_exige_setor_e_payout_baixo():
    # Setor growth-prone + payout baixo (< config.PAYOUT_MAXIMO_GROWTH) -> growth
    escolha = vs.metodo_adequado("Varejo", payout=0.2295)
    assert escolha["classificacao_g"] == vs.CLASSIFICACAO_G_TETO_MACRO_GROWTH
    assert "22.9%" in escolha["justificativa_g"]

    # Setor growth-prone, mas payout ALTO -> continua ROE sustentável (padrão)
    escolha_payout_alto = vs.metodo_adequado("Varejo", payout=0.80)
    assert escolha_payout_alto["classificacao_g"] == vs.CLASSIFICACAO_G_ROE_SUSTENTAVEL

    # Setor growth-prone, mas payout ausente (None) -> não dá pra avaliar "baixo", fica no padrão
    escolha_sem_payout = vs.metodo_adequado("Tecnologia", payout=None)
    assert escolha_sem_payout["classificacao_g"] == vs.CLASSIFICACAO_G_ROE_SUSTENTAVEL

    # Setor neutro, payout baixo -> não é growth-prone, fica no padrão
    escolha_setor_neutro = vs.metodo_adequado("Energia Elétrica", payout=0.10)
    assert escolha_setor_neutro["classificacao_g"] == vs.CLASSIFICACAO_G_ROE_SUSTENTAVEL


def test_metodo_adequado_instituicao_financeira_nao_tem_classificacao_g():
    # P/VP Gordon é um motor próprio (g vem direto da premissa do
    # analista/automática) - a classificação commodity/growth do DCF de
    # FCFF não se aplica, nunca None por omissão.
    escolha = vs.metodo_adequado("Seguros", payout=0.97)
    assert escolha["metodo"] == vs.METODO_PVP_GORDON
    assert escolha["classificacao_g"] is None
    assert escolha["justificativa_g"] is None


def test_metodo_adequado_nao_financeira_sem_commodity_growth_classifica_roe_sustentavel():
    escolha = vs.metodo_adequado("Bens de Capital e Industrial", payout=0.40)
    assert escolha["metodo"] == vs.METODO_DCF_FCFF
    assert escolha["classificacao_g"] == vs.CLASSIFICACAO_G_ROE_SUSTENTAVEL
    assert escolha["justificativa_g"] is None


def test_setor_bloqueado_pela_cvm_e_sempre_reconhecido_como_financeiro():
    """Achado 9: `data/earnings/reviewer.py:SETORES_PLANO_CONTAS_
    INCOMPATIVEL` (casamento EXATO, decide se o plano de contas da CVM é
    incompatível) e `e_instituicao_financeira` (substring, decide o
    MODELO DE VALUATION) são duas listas deliberadamente diferentes, mas
    não podem divergir num sentido: tudo que é bloqueado lá tem de ser
    reconhecido como financeiro aqui.

    Sem este invariante, acrescentar um setor só em reviewer.py faria a
    empresa perder a nota da CVM E ainda receber o DCF de FCFF errado -
    exatamente o defeito que valuation_setorial.py existe pra evitar."""
    from data.earnings.reviewer import SETORES_PLANO_CONTAS_INCOMPATIVEL

    for setor in SETORES_PLANO_CONTAS_INCOMPATIVEL:
        assert vs.e_instituicao_financeira(setor), (
            f"setor {setor!r} bloqueia a nota da CVM mas não é reconhecido como "
            "instituição financeira pelo seletor de método de valuation"
        )
        assert vs.metodo_adequado(setor)["metodo"] == vs.METODO_PVP_GORDON

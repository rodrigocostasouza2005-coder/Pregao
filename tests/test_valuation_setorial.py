# -*- coding: utf-8 -*-
"""Seleção de método de valuation por estrutura de capital + P/VP justo de
Gordon (data/coordenador_central/valuation_setorial.py).

Nasceu da revisão estrutural de 2026-11-28: a tela oferecia DCF de FCFF
líquido de dívida para BBSE3 (seguradora), onde a dívida líquida é insumo
da operação e o FCF não tem significado de FCFF. Zero rede, zero IA.
"""
import sys
from pathlib import Path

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

# -*- coding: utf-8 -*-
"""Testes do bloco balanco_fluxo_caixa de data/earnings/reviewer.py
(ROIC, dívida líquida histórica, EBITDA/FCO/FCF/CAPEX/dividendos
acumulados no ano) - complementa test_earnings_reviewer.py (que cobre
só DRE/YoY/QoQ/educação financeira/comparação de versões).

Ponta a ponta com dados REAIS (mesmas fixtures de test_earnings_cvm_dre.py/
test_earnings_cvm_balanco.py/test_earnings_cvm_dfc.py, VALE S.A. - CNPJ
33.592.510/0001-54), e testes unitários sincéticos de serie_historica_br
(mesmo padrão de test_earnings_reviewer.py: patch.object em
trimestres_candidatos_br/montar_nota_br, decoupled de date.today())."""

from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from data.earnings import cvm_balanco, cvm_dfc, cvm_dre, reviewer

_DIR = Path(__file__).parent / "fixtures" / "earnings"
_VALE_DRE = pd.read_csv(_DIR / "cvm_itr_dre_con_vale3_2026.csv", sep=";", encoding="latin1")
_VALE_BPA = pd.read_csv(_DIR / "cvm_itr_bpa_con_vale3_2026.csv", sep=";", encoding="latin1")
_VALE_BPP = pd.read_csv(_DIR / "cvm_itr_bpp_con_vale3_2026.csv", sep=";", encoding="latin1")
_VALE_DFC_MI = pd.read_csv(_DIR / "cvm_itr_dfc_mi_con_vale3_2026.csv", sep=";", encoding="latin1")
_CNPJ_VALE = "33.592.510/0001-54"


def _fake_balanco_zip(url, nome_no_zip):
    if "BPA" in nome_no_zip:
        return _VALE_BPA
    if "BPP" in nome_no_zip:
        return _VALE_BPP
    return None


def _fake_dfc_zip(url, nome_no_zip):
    if "DFC_MI" in nome_no_zip:
        return _VALE_DFC_MI
    return None


@pytest.fixture(autouse=True)
def _limpa_caches():
    cvm_dre._dre_itr_ano.clear()
    cvm_balanco._bpa_itr_ano.clear()
    cvm_balanco._bpp_itr_ano.clear()
    cvm_dfc._dfc_itr_ano.clear()
    yield
    cvm_dre._dre_itr_ano.clear()
    cvm_balanco._bpa_itr_ano.clear()
    cvm_balanco._bpp_itr_ano.clear()
    cvm_dfc._dfc_itr_ano.clear()


def _montar_nota_vale(ano, trimestre):
    with patch.object(cvm_dre, "obter_cnpj", return_value=_CNPJ_VALE), \
         patch.object(cvm_dre, "_baixar_csv_do_zip", return_value=_VALE_DRE), \
         patch.object(cvm_balanco, "obter_cnpj", return_value=_CNPJ_VALE), \
         patch.object(cvm_balanco, "_baixar_csv_do_zip", side_effect=_fake_balanco_zip), \
         patch.object(cvm_dfc, "obter_cnpj", return_value=_CNPJ_VALE), \
         patch.object(cvm_dfc, "_baixar_csv_do_zip", side_effect=_fake_dfc_zip):
        return reviewer.montar_nota_br("VALE3", ano, trimestre)


# ---------------------------------------------------------------------
# PONTA A PONTA (VALE3 real) - números conferidos manualmente contra os
# CSVs reais da CVM (2026-11-01), mesma metodologia de test_earnings_
# reviewer.py e test_earnings_cvm_dre.py/cvm_balanco.py/cvm_dfc.py.
# ---------------------------------------------------------------------

def test_vale_q2_2026_roic_e_aliquota_efetiva_reais():
    """EBIT isolado do 2T26 (R$11.342 milhões) * (1 - alíquota efetiva
    real do trimestre, calculada a partir do imposto reportado R$1.853
    milhões / resultado antes tributos R$8.894 milhões = 20,83%) /
    capital investido (PL R$201.467mi + dívida R$98.034mi - caixa
    R$28.871mi = R$270.630mi) ≈ 3,32% - NUNCA uma alíquota-padrão fixa."""
    nota = _montar_nota_vale(2026, 2)
    bfc = nota["balanco_fluxo_caixa"]
    assert bfc["aliquota_efetiva_pct"] == pytest.approx(20.834270294580616, rel=1e-6)
    assert bfc["roic_pct"] == pytest.approx(3.3178055142403524, rel=1e-6)


def test_vale_q1_2026_divida_liquida_fco_capex_dividendos_reais():
    """Dívida líquida (fim do 1T26): (CP R$3.954mi + LP R$94.366mi) -
    caixa R$26.540mi = R$71.780mi. FCO/CAPEX/dividendos sempre YTD
    (ver cvm_dfc.py) - FCO R$9.777mi, CAPEX (soma de linhas 'imobilizado'
    negativas) R$6.244mi, FCF = FCO-CAPEX = R$3.533mi, dividendos pagos
    R$14.465mi, EBITDA YTD = EBIT YTD (R$12.668mi, 1T=isolado=YTD) +
    depreciação YTD (R$4.435mi) = R$17.103mi - TODOS em reais ABSOLUTOS
    (×1.000, escala_moeda='MIL' da VALE - bug real encontrado e corrigido
    na auditoria 2026-11-01: sem a escala, esses valores ficavam 1000x
    menores que o real, inclusive no cálculo do DCF)."""
    nota = _montar_nota_vale(2026, 1)
    bfc = nota["balanco_fluxo_caixa"]
    assert bfc["divida_liquida_atual"] == pytest.approx(71780000.0 * 1000)
    assert bfc["fco_ytd"] == pytest.approx(9777000.0 * 1000)
    assert bfc["capex_ytd"] == pytest.approx(6244000.0 * 1000)
    assert bfc["fcf_ytd"] == pytest.approx(3533000.0 * 1000)
    assert bfc["dividendos_pagos_ytd"] == pytest.approx(14465000.0 * 1000)
    assert bfc["ebitda_ytd"] == pytest.approx(17103000.0 * 1000)
    assert bfc["metodo_dfc"] == "MI"


def test_vale_q2_2026_ebitda_ytd_soma_2_trimestres_de_ebit():
    """EBITDA YTD do 2T26 soma EBIT ISOLADO do 1T26 (R$12.668mi) + 2T26
    (R$11.342mi) = R$24.010mi - que por coincidência bate EXATAMENTE
    com o '3.05 ÚLTIMO' acumulado Jan-Jun que a própria CVM reporta
    (confirmação independente de que _ebit_acumulado_no_ano_absoluto
    soma corretamente) - + depreciação YTD do 2T26 (R$9.038mi) =
    R$33.048mi, em reais absolutos (×1.000)."""
    nota = _montar_nota_vale(2026, 2)
    assert nota["balanco_fluxo_caixa"]["ebitda_ytd"] == pytest.approx(33048000.0 * 1000)


def test_vale_q2_2026_sem_dado_do_ano_anterior_fica_none_no_balanco():
    """Fixture só tem 2026 - balanço/comparação YoY de dívida líquida e
    EBITDA do 'ano anterior' (que exigiria o zip de 2025) ficam None,
    nunca um valor adivinhado/zero."""
    nota = _montar_nota_vale(2026, 2)
    bfc = nota["balanco_fluxo_caixa"]
    assert bfc["divida_liquida_ano_anterior"] is None
    assert bfc["divida_liquida_yoy_variacao_pct"] is None
    assert bfc["ebitda_ytd_ano_anterior"] is None
    # mas FCO/CAPEX/dividendos YoY SIM existem - vêm do PENÚLTIMO
    # dentro do MESMO zip de 2026 (ver cvm_dfc.py), não exigem zip de 2025
    assert bfc["fco_ytd_ano_anterior"] is not None
    assert bfc["fco_ytd_yoy_variacao_pct"] is not None


def test_escala_mil_aplicada_ebit_isolado_nao_fica_1000x_menor():
    """Bug real encontrado em auditoria (2026-11-01): antes da correção,
    _montar_balanco_fluxo_caixa não aplicava escala_moeda ('MIL') aos
    valores absolutos - R$9.777 milhões de FCO virava '9777000.0' (nove
    milhões, não nove bilhões) ao ser formatado como se já fosse real
    absoluto. divida_liquida_atual precisa ser >= R$1 milhão real pra um
    balanço do tamanho da VALE (nunca um valor na casa de R$10 mil, que
    seria o sintoma do bug sem a escala)."""
    nota = _montar_nota_vale(2026, 1)
    bfc = nota["balanco_fluxo_caixa"]
    assert bfc["divida_liquida_atual"] > 1_000_000.0
    assert bfc["fco_ytd"] > 1_000_000.0
    assert bfc["ebitda_ytd"] > 1_000_000.0


def test_banco_bloqueado_nunca_calcula_balanco_fluxo_caixa():
    """ITUB4 (Bancos) é bloqueado pelo guard de plano de contas ANTES
    de chegar em _montar_balanco_fluxo_caixa - nota fica disponivel=False
    e nem tenta consultar Balanço/DFC (não há a chave balanco_fluxo_caixa
    nem ela aparece parcialmente calculada com rótulo errado)."""
    with patch.object(cvm_balanco, "obter_balanco_trimestral") as mock_balanco, \
         patch.object(cvm_dfc, "obter_fluxo_caixa_trimestral") as mock_dfc:
        nota = reviewer.montar_nota_br("ITUB4", 2026, 2)
    assert nota["disponivel"] is False
    assert "balanco_fluxo_caixa" not in nota
    mock_balanco.assert_not_called()
    mock_dfc.assert_not_called()


def test_balanco_indisponivel_gera_limitacao_de_roic_e_divida():
    """Quando o balanço não pode ser obtido (fonte fora do ar), ROIC e
    dívida líquida ficam None com uma LIMITAÇÃO explícita cada - nunca
    um valor calculado parcialmente."""
    with patch.object(cvm_dre, "obter_cnpj", return_value=_CNPJ_VALE), \
         patch.object(cvm_dre, "_baixar_csv_do_zip", return_value=_VALE_DRE), \
         patch.object(cvm_balanco, "obter_balanco_trimestral", return_value=None), \
         patch.object(cvm_dfc, "obter_fluxo_caixa_trimestral", return_value=None):
        nota = reviewer.montar_nota_br("VALE3", 2026, 2)
    bfc = nota["balanco_fluxo_caixa"]
    assert bfc["roic_pct"] is None
    assert bfc["divida_liquida_atual"] is None
    assert any("ROIC" in lim for lim in nota["limitacoes"])
    assert any("Dívida líquida" in lim for lim in nota["limitacoes"])


def test_aliquota_nao_disponivel_bloqueia_roic_sem_assumir_padrao():
    """Resultado antes dos tributos negativo (prejuízo) - alíquota
    efetiva não tem significado econômico, ROIC fica None com limitação
    explícita, NUNCA cai pra uma alíquota-padrão tipo 34%."""
    dre_sintetico = pd.DataFrame([
        {"CNPJ_CIA": _CNPJ_VALE, "DT_REFER": "2026-06-30", "DENOM_CIA": "VALE S.A.",
         "ORDEM_EXERC": "ÚLTIMO", "DT_INI_EXERC": "2026-04-01", "DT_FIM_EXERC": "2026-06-30",
         "CD_CONTA": cod, "VL_CONTA": valor, "MOEDA": "REAL", "ESCALA_MOEDA": "MIL"}
        for cod, valor in [
            ("3.01", 1000.0), ("3.02", -500.0), ("3.03", 500.0), ("3.05", -100.0),
            ("3.07", -200.0), ("3.08", 50.0), ("3.11", -150.0), ("3.11.01", -150.0),
        ]
    ])
    with patch.object(cvm_dre, "obter_cnpj", return_value=_CNPJ_VALE), \
         patch.object(cvm_dre, "_baixar_csv_do_zip", return_value=dre_sintetico), \
         patch.object(cvm_balanco, "obter_balanco_trimestral",
                       return_value={"patrimonio_liquido": 1000.0, "divida_total": 500.0, "caixa_equivalentes": 100.0}), \
         patch.object(cvm_dfc, "obter_fluxo_caixa_trimestral", return_value=None):
        nota = reviewer.montar_nota_br("VALE3", 2026, 2)
    bfc = nota["balanco_fluxo_caixa"]
    assert bfc["aliquota_efetiva_pct"] is None
    assert bfc["roic_pct"] is None
    assert any("alíquota" in lim.lower() for lim in nota["limitacoes"])


def test_capital_investido_negativo_bloqueia_roic():
    """Patrimônio líquido muito negativo deixa capital investido <= 0 -
    ROIC sem significado econômico nesse caso, None (nunca um percentual
    com denominador negativo, que inverteria o sinal de forma confusa).

    Achado real (auditoria de continuação, 2026-11-23): a limitação
    textual gerada neste caso dizia "balanço... não pôde ser obtido" -
    falso, o balanço FOI obtido (os 3 componentes estão presentes
    acima), o problema real é capital investido <= 0. Agora a limitação
    distingue os dois motivos (ver _MOTIVO_ROIC_CAPITAL_INVESTIDO_NEGATIVO
    em data/earnings/reviewer.py)."""
    dre_sintetico = pd.DataFrame([
        {"CNPJ_CIA": _CNPJ_VALE, "DT_REFER": "2026-06-30", "DENOM_CIA": "VALE S.A.",
         "ORDEM_EXERC": "ÚLTIMO", "DT_INI_EXERC": "2026-04-01", "DT_FIM_EXERC": "2026-06-30",
         "CD_CONTA": cod, "VL_CONTA": valor, "MOEDA": "REAL", "ESCALA_MOEDA": "MIL"}
        for cod, valor in [
            ("3.01", 1000.0), ("3.02", -500.0), ("3.03", 500.0), ("3.05", 100.0),
            ("3.07", 100.0), ("3.08", -30.0), ("3.11", 70.0), ("3.11.01", 70.0),
        ]
    ])
    with patch.object(cvm_dre, "obter_cnpj", return_value=_CNPJ_VALE), \
         patch.object(cvm_dre, "_baixar_csv_do_zip", return_value=dre_sintetico), \
         patch.object(cvm_balanco, "obter_balanco_trimestral",
                       return_value={"patrimonio_liquido": -5000.0, "divida_total": 100.0, "caixa_equivalentes": 50.0}), \
         patch.object(cvm_dfc, "obter_fluxo_caixa_trimestral", return_value=None):
        nota = reviewer.montar_nota_br("VALE3", 2026, 2)
    assert nota["balanco_fluxo_caixa"]["roic_pct"] is None
    limitacao_roic = next(lim for lim in nota["limitacoes"] if "ROIC" in lim)
    assert "capital investido" in limitacao_roic.lower()
    assert "não pôde ser obtido" not in limitacao_roic


def test_balanco_ausente_mantem_mensagem_original_de_roic_indisponivel():
    """Contraste direto com o teste acima: quando o balanço de verdade
    NÃO foi obtido (fonte fora do ar - mesmo cenário de
    test_balanco_indisponivel_gera_limitacao_de_roic_e_divida), a
    limitação continua sendo a mensagem original ("não pôde ser
    obtido") - a correção de texto não reaproveitou a mensagem errada
    pro caso em que ela já estava certa."""
    with patch.object(cvm_dre, "obter_cnpj", return_value=_CNPJ_VALE), \
         patch.object(cvm_dre, "_baixar_csv_do_zip", return_value=_VALE_DRE), \
         patch.object(cvm_balanco, "obter_balanco_trimestral", return_value=None), \
         patch.object(cvm_dfc, "obter_fluxo_caixa_trimestral", return_value=None):
        nota = reviewer.montar_nota_br("VALE3", 2026, 2)
    limitacao_roic = next(lim for lim in nota["limitacoes"] if "ROIC" in lim)
    assert "não pôde ser obtido" in limitacao_roic
    assert "capital investido" not in limitacao_roic.lower()


# ---------------------------------------------------------------------
# UNITÁRIO de serie_historica_br (mesmo padrão de test_earnings_
# reviewer.py: sintético, decoupled de date.today()) - cobre os campos
# NOVOS da série (roic_pct/divida_liquida/ebitda_ytd/fco_ytd/fcf_ytd/
# capex_ytd/dividendos_pagos_ytd), incluindo a tendência INVERTIDA de
# dívida líquida (subir = DETERIORACAO, não RECUPERACAO).
# ---------------------------------------------------------------------

def _nota_com_bfc(periodo_label, roic_pct, divida_liquida, divida_liquida_yoy, ebitda_yoy, capex_yoy, dividendos_yoy):
    return {
        "disponivel": True, "periodo_label": periodo_label,
        "metricas": {
            "receita_liquida": {"yoy_variacao_pct": 0.0},
            "ebit": {"yoy_variacao_pct": 0.0},
            "lucro_liquido_consolidado": {"yoy_variacao_pct": 0.0},
        },
        "margem_bruta_pct": 30.0,
        "balanco_fluxo_caixa": {
            "roic_pct": roic_pct, "divida_liquida_atual": divida_liquida,
            "divida_liquida_yoy_variacao_pct": divida_liquida_yoy,
            "ebitda_ytd_yoy_variacao_pct": ebitda_yoy,
            "fco_ytd_yoy_variacao_pct": 0.0, "fcf_ytd_yoy_variacao_pct": 0.0,
            "capex_ytd_yoy_variacao_pct": capex_yoy,
            "dividendos_pagos_ytd_yoy_variacao_pct": dividendos_yoy,
        },
    }


def test_serie_historica_br_roic_tendencia_recuperacao():
    notas = {
        (2026, 1): _nota_com_bfc("1T2026", 5.0, 1000.0, None, None, None, None),
        (2026, 2): _nota_com_bfc("2T2026", 10.0, 1000.0, None, None, None, None),
    }
    with patch.object(reviewer, "trimestres_candidatos_br", return_value=[(2026, 2), (2026, 1)]), \
         patch.object(reviewer, "montar_nota_br", side_effect=lambda t, a, tri: notas[(a, tri)]):
        serie = reviewer.serie_historica_br("WEGE3", n_trimestres=2)
    assert serie["roic_pct"]["serie"] == [5.0, 10.0]
    assert serie["roic_pct"]["tendencia"] == "RECUPERACAO"


def test_serie_historica_br_divida_liquida_subindo_e_deterioracao_nunca_recuperacao():
    """Achado real documentado no código (2026-11-01): _tendencia() por
    padrão trata 'valor sobe' como melhora (RECUPERACAO) - pra dívida
    líquida é o INVERSO. Dívida crescendo 10% a.a. ano após ano deve
    virar DETERIORACAO, nunca RECUPERACAO."""
    notas = {
        (2026, 1): _nota_com_bfc("1T2026", None, 1000.0, 2.0, None, None, None),
        (2026, 2): _nota_com_bfc("2T2026", None, 1100.0, 10.0, None, None, None),
    }
    with patch.object(reviewer, "trimestres_candidatos_br", return_value=[(2026, 2), (2026, 1)]), \
         patch.object(reviewer, "montar_nota_br", side_effect=lambda t, a, tri: notas[(a, tri)]):
        serie = reviewer.serie_historica_br("WEGE3", n_trimestres=2)
    assert serie["divida_liquida"]["tendencia"] == "DETERIORACAO"


def test_serie_historica_br_divida_liquida_caindo_e_recuperacao():
    notas = {
        (2026, 1): _nota_com_bfc("1T2026", None, 1000.0, 10.0, None, None, None),
        (2026, 2): _nota_com_bfc("2T2026", None, 900.0, 2.0, None, None, None),
    }
    with patch.object(reviewer, "trimestres_candidatos_br", return_value=[(2026, 2), (2026, 1)]), \
         patch.object(reviewer, "montar_nota_br", side_effect=lambda t, a, tri: notas[(a, tri)]):
        serie = reviewer.serie_historica_br("WEGE3", n_trimestres=2)
    assert serie["divida_liquida"]["tendencia"] == "RECUPERACAO"


def test_serie_historica_br_capex_e_dividendos_sao_so_direcao_nao_julgamento():
    """CAPEX/dividendos não têm 'bom' ou 'ruim' universal - a série só
    reporta a DIREÇÃO real (RECUPERACAO=subiu, DETERIORACAO=caiu),
    mesma convenção de receita/EBIT/lucro (nunca um rótulo de valor)."""
    notas = {
        (2026, 1): _nota_com_bfc("1T2026", None, None, None, None, -5.0, -5.0),
        (2026, 2): _nota_com_bfc("2T2026", None, None, None, None, 15.0, 15.0),
    }
    with patch.object(reviewer, "trimestres_candidatos_br", return_value=[(2026, 2), (2026, 1)]), \
         patch.object(reviewer, "montar_nota_br", side_effect=lambda t, a, tri: notas[(a, tri)]):
        serie = reviewer.serie_historica_br("WEGE3", n_trimestres=2)
    assert serie["capex_ytd"]["tendencia"] == "RECUPERACAO"
    assert serie["dividendos_pagos_ytd"]["tendencia"] == "RECUPERACAO"


# ---------------------------------------------------------------------
# ROIC TTM (2026-12-22, correção da comparação ROIC vs Ke - achado F3
# CONFIRMED da auditoria 2026-12-22, Crítico): roic_pct (acima) é nível
# TRIMESTRAL ISOLADO, incompatível em base temporal com Ke (sempre
# anual) - roic_ttm_pct soma o NOPAT isolado dos últimos 4 trimestres
# CIVIS CONSECUTIVOS / capital investido do trimestre mais recente dessa
# janela. Sem janela de 4 consecutivos sem buraco, suspende com motivo
# explícito - nunca anualiza por aproximação (x4) nem preenche o buraco.
# ---------------------------------------------------------------------

def _nota_com_ttm(periodo_label, nopat_isolado_abs, capital_investido_atual_abs, roic_pct=None):
    return {
        "disponivel": True, "periodo_label": periodo_label,
        "metricas": {
            "receita_liquida": {"yoy_variacao_pct": 0.0},
            "ebit": {"yoy_variacao_pct": 0.0},
            "lucro_liquido_consolidado": {"yoy_variacao_pct": 0.0},
        },
        "margem_bruta_pct": 30.0,
        "balanco_fluxo_caixa": {
            "roic_pct": roic_pct,
            "nopat_isolado_abs": nopat_isolado_abs,
            "capital_investido_atual_abs": capital_investido_atual_abs,
        },
    }


def test_roic_ttm_soma_nopat_de_4_trimestres_consecutivos_sobre_capital_mais_recente():
    """Caso normal: 4 trimestres civis consecutivos (1T a 4T2026), cada
    um com NOPAT isolado diferente (inclusive um trimestre sazonalmente
    mais forte, tipo Q4 de varejo) - TTM = soma dos 4 NOPAT / capital
    investido do trimestre MAIS RECENTE (4T), nunca a média ingênua nem
    o trimestre isolado x4."""
    notas = {
        (2026, 1): _nota_com_ttm("1T2026", 100.0, 1000.0),
        (2026, 2): _nota_com_ttm("2T2026", 120.0, 1020.0),
        (2026, 3): _nota_com_ttm("3T2026", 90.0, 1010.0),
        (2026, 4): _nota_com_ttm("4T2026", 300.0, 1100.0),  # trimestre sazonalmente forte (ex: Q4 varejo)
    }
    with patch.object(reviewer, "trimestres_candidatos_br",
                       return_value=[(2026, 4), (2026, 3), (2026, 2), (2026, 1)]), \
         patch.object(reviewer, "montar_nota_br", side_effect=lambda t, a, tri: notas[(a, tri)]):
        serie = reviewer.serie_historica_br("LREN3", n_trimestres=4)

    nopat_ttm_esperado = 100.0 + 120.0 + 90.0 + 300.0
    roic_ttm_esperado = nopat_ttm_esperado / 1100.0 * 100
    assert serie["roic_ttm_pct"]["valor"] == pytest.approx(roic_ttm_esperado)
    assert serie["roic_ttm_pct"]["motivo"] is None
    # Nunca igual à aproximação ingênua de multiplicar o último
    # trimestre isolado por 4 (300/1100*100*4) - é exatamente esse tipo
    # de distorção sazonal que o TTM real evita.
    roic_ttm_ingenuo = (300.0 / 1100.0 * 100) * 4
    assert serie["roic_ttm_pct"]["valor"] != pytest.approx(roic_ttm_ingenuo)


def test_roic_ttm_suspenso_quando_ha_buraco_no_meio_da_janela():
    """3T2026 está ausente (DRE indisponível naquele trimestre) - os 4
    trimestres com dado válido mais recentes (1T2025 a 2T2026, pulando
    3T2025/4T2025 não, mas faltando 3T2026) NÃO cobrem 12 meses reais
    consecutivos. TTM deve ficar indisponível com motivo explícito, nunca
    aproximado somando trimestres não-consecutivos."""
    notas = {
        (2025, 4): _nota_com_ttm("4T2025", 80.0, 950.0),
        (2026, 1): _nota_com_ttm("1T2026", 100.0, 1000.0),
        (2026, 2): _nota_com_ttm("2T2026", 120.0, 1020.0),
        (2026, 3): {"disponivel": False, "motivo": "DRE indisponível neste trimestre."},
        (2026, 4): _nota_com_ttm("4T2026", 300.0, 1100.0),
    }
    with patch.object(reviewer, "trimestres_candidatos_br",
                       return_value=[(2026, 4), (2026, 3), (2026, 2), (2026, 1), (2025, 4)]), \
         patch.object(reviewer, "montar_nota_br", side_effect=lambda t, a, tri: notas[(a, tri)]):
        serie = reviewer.serie_historica_br("LREN3", n_trimestres=5)

    assert serie["roic_ttm_pct"]["valor"] is None
    assert "CONSECUTIVOS" in serie["roic_ttm_pct"]["motivo"]


def test_roic_ttm_suspenso_quando_menos_de_4_trimestres_com_dado():
    """Empresa com só 2 trimestres de histórico disponível (ex: recém-
    listada) - nunca aproxima TTM com menos de 4 pontos reais."""
    notas = {
        (2026, 1): _nota_com_ttm("1T2026", 100.0, 1000.0),
        (2026, 2): _nota_com_ttm("2T2026", 120.0, 1020.0),
    }
    with patch.object(reviewer, "trimestres_candidatos_br", return_value=[(2026, 2), (2026, 1)]), \
         patch.object(reviewer, "montar_nota_br", side_effect=lambda t, a, tri: notas[(a, tri)]):
        serie = reviewer.serie_historica_br("NOVA3", n_trimestres=2)

    assert serie["roic_ttm_pct"]["valor"] is None
    assert serie["roic_ttm_pct"]["motivo"] is not None


def test_roic_ttm_nao_quebra_quando_nopat_ou_capital_ausente_em_algum_trimestre():
    """Trimestre com roic_pct calculado mas, por algum motivo, sem
    nopat_isolado_abs/capital_investido_atual_abs (defensivo - não deve
    acontecer na prática, já que ambos são preenchidos juntos em
    _montar_balanco_fluxo_caixa, mas a série não pode quebrar nem
    inventar valor se isso ocorrer)."""
    notas = {
        (2026, 1): _nota_com_ttm("1T2026", None, None, roic_pct=5.0),
        (2026, 2): _nota_com_ttm("2T2026", 120.0, 1020.0),
        (2026, 3): _nota_com_ttm("3T2026", 90.0, 1010.0),
        (2026, 4): _nota_com_ttm("4T2026", 300.0, 1100.0),
    }
    with patch.object(reviewer, "trimestres_candidatos_br",
                       return_value=[(2026, 4), (2026, 3), (2026, 2), (2026, 1)]), \
         patch.object(reviewer, "montar_nota_br", side_effect=lambda t, a, tri: notas[(a, tri)]):
        serie = reviewer.serie_historica_br("LREN3", n_trimestres=4)

    assert serie["roic_ttm_pct"]["valor"] is None
    assert serie["roic_ttm_pct"]["motivo"] is not None


def test_serie_historica_br_exception_num_trimestre_e_logada_e_pulada(capsys):
    """Achado real (auditoria de continuação, 2026-11-23): único bloco
    except deste arquivo sem log (os outros sempre fazem print/
    registrar_tentativa) - uma exceção REAL dentro de montar_nota_br
    (ex: KeyError por dado malformado da CVM) ficava indistinguível de
    "trimestre sem DRE disponível" (caminho normal). Agora loga a causa
    sem mudar o comportamento: o trimestre problemático é pulado, os
    demais da série continuam normalmente, nunca interpola."""
    nota_ok = {
        "disponivel": True, "periodo_label": "2T2026",
        "metricas": {"receita_liquida": {"yoy_variacao_pct": 5.0},
                     "ebit": {"yoy_variacao_pct": 5.0},
                     "lucro_liquido_consolidado": {"yoy_variacao_pct": 5.0}},
        "margem_bruta_pct": 30.0,
    }

    def _montar(ticker, ano, tri):
        if (ano, tri) == (2026, 1):
            raise KeyError("CD_CONTA malformado")
        return nota_ok

    with patch.object(reviewer, "trimestres_candidatos_br", return_value=[(2026, 2), (2026, 1)]), \
         patch.object(reviewer, "montar_nota_br", side_effect=_montar):
        serie = reviewer.serie_historica_br("WEGE3", n_trimestres=2)
    assert serie["disponivel"] is True
    assert serie["roic_pct"]["serie"] == []  # só a nota sintética sem balanco_fluxo_caixa
    saida = capsys.readouterr().out
    assert "serie_historica_br" in saida
    assert "CD_CONTA malformado" in saida


def test_serie_historica_br_sem_bfc_fica_none_sem_quebrar():
    """Nota sem a chave 'balanco_fluxo_caixa' (ex: formato antigo, ou
    bloco indisponível por completo) não quebra serie_historica_br -
    campos novos ficam com série vazia e tendência None."""
    notas = {
        (2026, 1): {
            "disponivel": True, "periodo_label": "1T2026",
            "metricas": {"receita_liquida": {"yoy_variacao_pct": 1.0},
                         "ebit": {"yoy_variacao_pct": 1.0},
                         "lucro_liquido_consolidado": {"yoy_variacao_pct": 1.0}},
            "margem_bruta_pct": 30.0,
        },
    }
    with patch.object(reviewer, "trimestres_candidatos_br", return_value=[(2026, 1)]), \
         patch.object(reviewer, "montar_nota_br", side_effect=lambda t, a, tri: notas[(a, tri)]):
        serie = reviewer.serie_historica_br("WEGE3", n_trimestres=1)
    assert serie["disponivel"] is True
    assert serie["roic_pct"]["serie"] == []
    assert serie["roic_pct"]["tendencia"] is None


# ---------------------------------------------------------------------
# conversao_ebitda_caixa_pct (2026-12-04, Fase 3 da missão "indicadores
# fundamentalistas" - docs/auditoria-indicadores-fundamentalistas-
# 20261203.md, item "trivial": FCO/EBITDA, ambos já calculados neste
# mesmo bloco - zero requisição nova). Ponta a ponta com VALE3 real
# (mesma fixture de test_vale_q1_2026_divida_liquida_fco_capex_
# dividendos_reais acima) + unitário de serie_historica_br.
# ---------------------------------------------------------------------

def test_vale_q1_2026_conversao_ebitda_caixa_real():
    """FCO YTD R$9.777mi / EBITDA YTD R$17.103mi (mesmos 2 números já
    conferidos em test_vale_q1_2026_divida_liquida_fco_capex_dividendos_
    reais) = 57,17% - nível (FCO/EBITDA), não variação."""
    nota = _montar_nota_vale(2026, 1)
    bfc = nota["balanco_fluxo_caixa"]
    assert bfc["conversao_ebitda_caixa_pct"] == pytest.approx(
        (9777000.0 * 1000) / (17103000.0 * 1000) * 100, rel=1e-6
    )


def test_banco_bloqueado_tambem_bloqueia_conversao_ebitda_caixa():
    """ITUB4 (guard de plano de contas) nem chega a calcular
    balanco_fluxo_caixa - conversao_ebitda_caixa_pct nunca aparece
    parcialmente calculada (mesmo teste de
    test_banco_bloqueado_nunca_calcula_balanco_fluxo_caixa, focado no
    campo novo)."""
    with patch.object(cvm_balanco, "obter_balanco_trimestral") as mock_balanco, \
         patch.object(cvm_dfc, "obter_fluxo_caixa_trimestral") as mock_dfc:
        nota = reviewer.montar_nota_br("ITUB4", 2026, 2)
    assert nota["disponivel"] is False
    assert "balanco_fluxo_caixa" not in nota
    mock_balanco.assert_not_called()
    mock_dfc.assert_not_called()


def test_conversao_ebitda_caixa_none_quando_ebitda_zero_ou_negativo():
    """Mesmo motivo de divida_liquida_ebitda (data/prices.py) e
    _ev_ebitda (data/radar.py): EBITDA <= 0 faria a razão PARECER
    'conversão alta' justamente no caso mais grave (EBITDA negativo) -
    nunca calculado por aproximação."""
    with patch.object(cvm_dre, "obter_cnpj", return_value=_CNPJ_VALE), \
         patch.object(cvm_dre, "_baixar_csv_do_zip", return_value=_VALE_DRE), \
         patch.object(cvm_balanco, "obter_cnpj", return_value=_CNPJ_VALE), \
         patch.object(cvm_balanco, "_baixar_csv_do_zip", side_effect=_fake_balanco_zip), \
         patch.object(cvm_dfc, "obter_cnpj", return_value=_CNPJ_VALE), \
         patch.object(cvm_dfc, "_baixar_csv_do_zip", side_effect=_fake_dfc_zip), \
         patch.object(reviewer, "_ebit_acumulado_no_ano_absoluto", return_value=-1e15):
        nota = reviewer.montar_nota_br("VALE3", 2026, 1)
    bfc = nota["balanco_fluxo_caixa"]
    assert bfc["ebitda_ytd"] is not None and bfc["ebitda_ytd"] <= 0
    assert bfc["conversao_ebitda_caixa_pct"] is None


def test_serie_historica_br_conversao_ebitda_caixa_e_nivel_nao_variacao():
    """conversao_ebitda_caixa_pct na série é NÍVEL (FCO/EBITDA em cada
    trimestre), não variação YoY - mesma convenção de margem_bruta_pct/
    roic_pct (ver 'serie'/'tendencia' em vez de 'yoy_pct_serie')."""
    notas = {
        (2026, 1): {
            "disponivel": True, "periodo_label": "1T2026",
            "metricas": {"receita_liquida": {"yoy_variacao_pct": 0.0},
                         "ebit": {"yoy_variacao_pct": 0.0},
                         "lucro_liquido_consolidado": {"yoy_variacao_pct": 0.0}},
            "margem_bruta_pct": 30.0,
            "balanco_fluxo_caixa": {"conversao_ebitda_caixa_pct": 50.0},
        },
        (2026, 2): {
            "disponivel": True, "periodo_label": "2T2026",
            "metricas": {"receita_liquida": {"yoy_variacao_pct": 0.0},
                         "ebit": {"yoy_variacao_pct": 0.0},
                         "lucro_liquido_consolidado": {"yoy_variacao_pct": 0.0}},
            "margem_bruta_pct": 30.0,
            "balanco_fluxo_caixa": {"conversao_ebitda_caixa_pct": 70.0},
        },
    }
    with patch.object(reviewer, "trimestres_candidatos_br", return_value=[(2026, 2), (2026, 1)]), \
         patch.object(reviewer, "montar_nota_br", side_effect=lambda t, a, tri: notas[(a, tri)]):
        serie = reviewer.serie_historica_br("WEGE3", n_trimestres=2)
    assert serie["conversao_ebitda_caixa_pct"]["serie"] == [50.0, 70.0]
    assert serie["conversao_ebitda_caixa_pct"]["tendencia"] == "RECUPERACAO"

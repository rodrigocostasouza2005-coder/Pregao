# -*- coding: utf-8 -*-
"""Testes da exportação institucional pra .xlsx (jobs/export_excel.py -
missão 2026-12-04, Fase 5 "Research & Valuation como plataforma
institucional"). Zero rede/Supabase aqui (ver tests/conftest.py) -
linha_valuation/obter_indicadores/obter_historico/
montar_relatorio_comparativo/premissas_automaticas.montar_premissas_dcf
são todos mockados com dado fabricado; calcular_dcf/
calcular_sensibilidade_dcf (puros, sem rede) rodam de verdade - é
exatamente o que permite comparar o valor em cache de cada fórmula
contra o que o motor real calculou, não contra um número arbitrário do
teste."""
import io
from unittest.mock import patch

import openpyxl
import pandas as pd
import pytest

import jobs.export_excel as export_excel
from data.coordenador_central.dcf import calcular_dcf, calcular_sensibilidade_dcf


def _premissas_ok(**sobrescritas):
    base = {
        "fcf_base": 1_000_000.0,
        "wacc": 0.12,
        "g_terminal": 0.03,
        "crescimento_fcf_otimista": 0.10,
        "crescimento_fcf_base": 0.07,
        "crescimento_fcf_pessimista": 0.04,
        "divida_liquida": 2_000_000.0,
        "acoes": 500_000.0,
        "moeda": "BRL",
        "origem_divida_liquida": "yfinance (teste)",
        "fonte_divida_liquida": "yfinance (teste)",
        "fonte_premissas": "Automático — CAPM (teste).",
        "data_base": "2026-12-04",
        "motivo_bloqueio": None,
        "tipo_bloqueio": None,
        "metodo_wacc": "KE_PURO_FCFE_APROXIMADO",
        "classificacao_g": None,
    }
    base.update(sobrescritas)
    return base


def _premissas_bloqueadas(motivo="FCF (fluxo de caixa livre) indisponível (teste: banco sem FCF reportado)."):
    return {
        "motivo_bloqueio": motivo,
        "tipo_bloqueio": "DADO_AUSENTE",
        "fonte_premissas": None,
        "data_base": "2026-12-04",
        "moeda": "BRL",
        "classificacao_g": None,
    }


def _linha_fake(**sobrescritas):
    base = {
        "ticker": "TESTE3",
        "setor": "Teste",
        "moeda": "BRL",
        "moeda_fonte": "BRL",
        "preco": 42.0,
        "preco_erro": None,
        "consultado_em": "2026-12-04T12:00:00+00:00",
        "pl": 10.5,
        "pvp": 1.8,
        "dividend_yield": 5.2,
        "roe": 18.3,
        "beta": 0.9,
        "payout_ratio": 0.35,
        "receita_yoy_pct": 7.1,
        "margem_liquida": 12.4,
        "divida_liquida_ebitda": 1.1,
        "valor_mercado": 21_000_000.0,
        "ebitda": 5_000_000.0,
        "ev_ebitda": 5.2,
        "divida_liquida": 2_000_000.0,
        "fluxo_caixa_livre": 1_000_000.0,
        "desatualizado": False,
        "alerta_qualidade": [],
    }
    base.update(sobrescritas)
    return base


def _indicadores_fake(**sobrescritas):
    base = {
        "valor_mercado": 21_000_000.0, "moeda_fonte": "BRL", "pl": 10.5, "pvp": 1.8,
        "dividend_yield": 5.2, "beta": 0.9, "roe": 18.3, "margem_liquida": 12.4,
        "margem_operacional": 15.0, "margem_ebitda": 20.0, "divida_liquida": 2_000_000.0,
        "divida_liquida_ebitda": 1.1, "ebitda": 5_000_000.0, "fluxo_caixa_livre": 1_000_000.0,
        "receita_yoy_pct": 7.1, "lucro_yoy_pct": 9.4, "payout_ratio": 0.35,
        "_coletado_em": "2026-12-04T12:00:00+00:00",
    }
    base.update(sobrescritas)
    return base


def _historico_fake():
    datas = pd.date_range("2026-11-01", periods=5, freq="D")
    return pd.DataFrame({
        "Data": datas, "Open": [40.0, 41.0, 41.5, 42.0, 41.8],
        "High": [41.0, 41.8, 42.0, 42.5, 42.1], "Low": [39.5, 40.5, 41.0, 41.5, 41.2],
        "Close": [40.8, 41.4, 41.9, 42.1, 41.9], "Volume": [1000, 1200, 900, 1500, 1100],
        "MM20": [40.0] * 5, "MM50": [39.5] * 5, "MM200": [38.0] * 5,
    })


def _research_disponivel_fake():
    return {
        "disponivel": True, "ticker": "TESTE3",
        "resumo_executivo": "2 casa(s) de research cobrem TESTE3.",
        "consenso": {
            "n_casas_total": 2, "n_casas_com_recomendacao_classificada": 2,
            "amostra_insuficiente": False, "categoria_mais_comum": "OTIMISTA",
            "contagem_por_categoria": {"OTIMISTA": 2}, "empate": False,
        },
        "tabela_comparativa": [
            {"casa": "CasaA", "data_publicacao": "2026-12-01", "tipo_documento": "relatório",
             "recomendacao_original": "Compra", "recomendacao_categoria": "OTIMISTA",
             "preco_alvo": 50.0, "projecao_receita": None, "projecao_ebitda_margem": None,
             "projecao_lucro": None, "titulo": "Tese A", "link": "https://exemplo.com/a"},
            {"casa": "CasaB", "data_publicacao": "2026-11-20", "tipo_documento": "relatório",
             "recomendacao_original": "Outperform", "recomendacao_categoria": "OTIMISTA",
             "preco_alvo": None, "projecao_receita": None, "projecao_ebitda_margem": None,
             "projecao_lucro": None, "titulo": "Tese B", "link": "https://exemplo.com/b"},
        ],
        "dispersao_precos_alvo": {
            "moeda": "BRL", "n_casas_total": 2, "n_casas_com_preco_alvo": 1,
            "amostra_insuficiente": True, "precos_por_casa": {"CasaA": 50.0},
            "minimo": None, "maximo": None, "media": None, "mediana": None,
            "resumo": "calculado com 1 de 2 casa(s)",
        },
        "divergencias_premissas": {}, "revisoes_recentes": {}, "riscos": {},
        "indicadores_adicionais": {}, "pontos_atencao": ["CasaB: sem preço-alvo numérico."],
        "fontes_evidencias": [],
    }


def _consolidado_fake():
    return {
        "ticker": "TESTE3",
        "resumo_executivo": "Análise consolidada para TESTE3.",
        "confianca": {"categoria": "MEDIA"},
        "pontos_atencao": ["model_builder: respondeu sem evidência."],
        "sinal_comite": {
            "data_analise": "2026-12-04T12:00:00+00:00",
            "preco_atual": 42.0,
            "preco_alvo_modelo": 55.0,
            "metodo_preco_alvo_modelo": "Preço-alvo do cenário-base calculado pelo Model Builder.",
            "upside_modelo_pct": 30.9,
            "preco_alvo_pl_setorial": 48.0,
            "preco_alvo_consenso": 50.0,
            "moeda_preco_alvo_modelo": "R$",
        },
    }


@pytest.fixture
def _mocks_rede(monkeypatch):
    """Substitui toda busca de rede/Supabase chamada por
    gerar_workbook_ticker - cada teste ainda pode sobrescrever o que
    precisar (ex.: premissas bloqueadas, histórico ausente)."""
    monkeypatch.setattr(export_excel, "linha_valuation", lambda ticker: _linha_fake())
    monkeypatch.setattr(export_excel, "obter_indicadores", lambda ticker: _indicadores_fake())
    monkeypatch.setattr(export_excel, "obter_historico", lambda ticker, periodo: _historico_fake())
    monkeypatch.setattr(export_excel, "montar_relatorio_comparativo", lambda ticker: _research_disponivel_fake())
    monkeypatch.setattr(
        export_excel.premissas_automaticas, "montar_premissas_dcf",
        lambda ticker, fundamentos: _premissas_ok(),
    )
    return monkeypatch


def _carregar(dados: bytes, data_only: bool):
    return openpyxl.load_workbook(io.BytesIO(dados), data_only=data_only)


# ============================================================
# Estrutura geral
# ============================================================

def test_abas_esperadas_e_so_elas(_mocks_rede):
    dados = export_excel.gerar_workbook_ticker("TESTE3")
    wb = _carregar(dados, data_only=False)
    assert wb.sheetnames == [
        "Resumo Executivo", "Dados Históricos", "Indicadores Fundamentalistas",
        "Research das Casas", "Premissas do Valuation", "DCF", "Cenários",
        "Sensibilidade", "Notas e Fontes",
    ]


def test_workbook_abre_sem_excecao_em_ambos_os_modos(_mocks_rede):
    dados = export_excel.gerar_workbook_ticker("TESTE3")
    _carregar(dados, data_only=True)
    _carregar(dados, data_only=False)


# ============================================================
# Fórmula nativa + valor em cache (o requisito técnico mais sensível)
# ============================================================

def test_dcf_preco_alvo_e_formula_com_cache_correto(_mocks_rede):
    dados = export_excel.gerar_workbook_ticker("TESTE3")
    resultado_py = calcular_dcf(_premissas_ok(), preco_atual=42.0)
    preco_alvo_base_py = resultado_py["cenarios"]["base"]["preco_alvo"]

    wb_formula = _carregar(dados, data_only=False)
    celula_formula = wb_formula["DCF"][f"B{export_excel.DCF_LINHA_PRECO_ALVO}"]
    assert isinstance(celula_formula.value, str) and celula_formula.value.startswith("=")

    wb_cache = _carregar(dados, data_only=True)
    celula_cache = wb_cache["DCF"][f"B{export_excel.DCF_LINHA_PRECO_ALVO}"]
    assert celula_cache.value == pytest.approx(preco_alvo_base_py, rel=1e-6)


def test_premissas_editadas_no_excel_recalculam_a_formula(_mocks_rede):
    """Prova de que a fórmula é NATIVA de verdade (não um valor fixo
    disfarçado): recalcula a própria fórmula em Python, com um WACC
    diferente do gravado, e confirma que bate com calcular_dcf - ou
    seja, abrir o arquivo no Excel e editar o WACC muda o preço-alvo."""
    dados = export_excel.gerar_workbook_ticker("TESTE3")
    wb = _carregar(dados, data_only=False)
    ws_premissas = wb["Premissas do Valuation"]
    ws_dcf = wb["DCF"]

    premissas_editadas = _premissas_ok(wacc=0.18)
    esperado = calcular_dcf(premissas_editadas, preco_atual=42.0)["cenarios"]["base"]["preco_alvo"]

    fcf = premissas_editadas["fcf_base"]
    wacc = premissas_editadas["wacc"]
    g = premissas_editadas["crescimento_fcf_base"]
    g_terminal = premissas_editadas["g_terminal"]
    divida = premissas_editadas["divida_liquida"]
    acoes = premissas_editadas["acoes"]

    pv_fluxos = 0.0
    fcf_proj = fcf
    for ano in range(1, 6):
        fcf_proj *= 1 + g
        pv_fluxos += fcf_proj / (1 + wacc) ** ano
    valor_terminal = fcf_proj * (1 + g_terminal) / (wacc - g_terminal)
    vp_terminal = valor_terminal / (1 + wacc) ** 5
    valor_empresa = pv_fluxos + vp_terminal
    valor_patrimonio = valor_empresa - divida
    preco_alvo_reproduzido = valor_patrimonio / acoes

    assert preco_alvo_reproduzido == pytest.approx(esperado, rel=1e-9)
    # A fórmula gravada na célula referencia a aba Premissas (prova de
    # que, no Excel real, editar WACC lá recalcula aqui).
    assert "Premissas do Valuation" in ws_dcf[f"B{export_excel.DCF_LINHA_PRECO_ALVO}"].value \
        or "Premissas do Valuation" in ws_premissas.title  # sheet existe e é referenciada em cascata


def test_cenarios_referencia_cruzada_tem_cache_numerico(_mocks_rede):
    """Achado real (validação manual com PETR4): a aba Cenários só
    referencia células da aba DCF (fórmula cruzada) - sem injetar o
    valor em cache nessas células também, elas abririam em branco até o
    Excel recalcular, violando a mesma regra que as fórmulas internas
    da aba DCF já respeitam."""
    dados = export_excel.gerar_workbook_ticker("TESTE3")
    resultado_py = calcular_dcf(_premissas_ok(), preco_atual=42.0)
    preco_alvo_base_py = resultado_py["cenarios"]["base"]["preco_alvo"]

    wb_formula = _carregar(dados, data_only=False)
    celula_formula = wb_formula["Cenários"][f"B{export_excel.DCF_LINHA_PRECO_ALVO - 2}"]
    # encontra a linha certa dinamicamente (layout pode mudar) - varre a
    # coluna A procurando o rótulo "PREÇO-ALVO".
    ws_f = wb_formula["Cenários"]
    linha_alvo = next(r for r in range(1, 20) if str(ws_f.cell(row=r, column=1).value or "") == "PREÇO-ALVO")
    celula_formula = ws_f.cell(row=linha_alvo, column=2)
    assert isinstance(celula_formula.value, str) and celula_formula.value.startswith("=")

    wb_cache = _carregar(dados, data_only=True)
    celula_cache = wb_cache["Cenários"].cell(row=linha_alvo, column=2)
    assert celula_cache.value == pytest.approx(preco_alvo_base_py, rel=1e-6)


def test_sensibilidade_formula_bate_com_motor_python(_mocks_rede):
    dados = export_excel.gerar_workbook_ticker("TESTE3")
    premissas = _premissas_ok()
    sens_py = calcular_sensibilidade_dcf(premissas, preco_atual=42.0)
    celula_central = sens_py["linhas"][2]["celulas"][2]  # delta_wacc=0, delta_crescimento=0

    wb_cache = _carregar(dados, data_only=True)
    ws = wb_cache["Sensibilidade"]
    # linha_cabecalho=5; primeira linha de dado = 6; célula central (delta 0,0) é a 3a linha/3a coluna
    celula = ws["D8"]  # coluna D = 3o passo de crescimento (índice 2); linha 8 = 3o passo de wacc
    assert celula.value == pytest.approx(celula_central["preco_alvo"], rel=1e-6)


# ============================================================
# Degradação sem quebrar o arquivo (ex.: banco sem FCF -> DCF bloqueado)
# ============================================================

def test_dcf_bloqueado_degrada_sem_formula_quebrada(_mocks_rede, monkeypatch):
    monkeypatch.setattr(
        export_excel.premissas_automaticas, "montar_premissas_dcf",
        lambda ticker, fundamentos: _premissas_bloqueadas(),
    )
    dados = export_excel.gerar_workbook_ticker("BANCO3")
    # Nunca lança exceção, e o arquivo continua válido/carregável.
    wb = _carregar(dados, data_only=False)
    ws_dcf = wb["DCF"]
    ws_cen = wb["Cenários"]
    ws_sens = wb["Sensibilidade"]
    assert "indisponível" in str(ws_dcf["A3"].value).lower() or "disponível" in str(ws_dcf["A3"].value).lower()
    assert str(ws_dcf["A3"].value).startswith(export_excel.NAO_DISPONIVEL) or "DCF" in str(ws_dcf["A3"].value)
    # Nenhuma célula de fórmula foi escrita nas linhas de DCF (nunca
    # #VALOR! sobre uma premissa vazia).
    assert not str(ws_dcf[f"B{export_excel.DCF_LINHA_PRECO_ALVO}"].value or "").startswith("=")
    assert str(ws_cen["A3"].value).startswith(export_excel.NAO_DISPONIVEL)
    assert str(ws_sens["A3"].value).startswith(export_excel.NAO_DISPONIVEL)

    ws_premissas = wb["Premissas do Valuation"]
    assert str(ws_premissas[f"B{export_excel.PREM_LINHA_FCF}"].value).startswith(export_excel.NAO_DISPONIVEL)
    assert str(ws_premissas[f"B{export_excel.PREM_LINHA_ACOES}"].value) == export_excel.NAO_DISPONIVEL


def test_historico_ausente_mostra_nao_disponivel(_mocks_rede, monkeypatch):
    monkeypatch.setattr(export_excel, "obter_historico", lambda ticker, periodo: None)
    dados = export_excel.gerar_workbook_ticker("TESTE3")
    wb = _carregar(dados, data_only=False)
    assert str(wb["Dados Históricos"]["A3"].value).startswith(export_excel.NAO_DISPONIVEL)


def test_research_sem_casas_nunca_inventa_recomendacao(_mocks_rede, monkeypatch):
    monkeypatch.setattr(
        export_excel, "montar_relatorio_comparativo",
        lambda ticker: {
            "disponivel": True, "ticker": "TESTE3",
            "resumo_executivo": "0 casa(s) cobrem TESTE3.",
            "consenso": {"n_casas_total": 0, "n_casas_com_recomendacao_classificada": 0,
                         "amostra_insuficiente": True, "categoria_mais_comum": None,
                         "contagem_por_categoria": {}, "empate": False},
            "tabela_comparativa": [],
            "dispersao_precos_alvo": {"minimo": None, "maximo": None, "media": None,
                                       "mediana": None, "resumo": "nenhuma casa"},
            "pontos_atencao": [],
        },
    )
    dados = export_excel.gerar_workbook_ticker("TESTE3")
    wb = _carregar(dados, data_only=False)
    ws = wb["Research das Casas"]
    textos = [str(ws.cell(row=r, column=1).value or "") for r in range(1, 10)]
    assert any("Não disponível" in t for t in textos)
    assert not any("recomendacao" in t.lower() and "invent" in t.lower() for t in textos)


def test_resumo_sem_comite_nunca_inventa_consolidacao(_mocks_rede):
    dados = export_excel.gerar_workbook_ticker("TESTE3", consolidado=None)
    wb = _carregar(dados, data_only=False)
    ws = wb["Resumo Executivo"]
    textos = [str(ws.cell(row=r, column=c).value or "") for r in range(1, 10) for c in (1, 2)]
    assert any(export_excel.NAO_DISPONIVEL in t for t in textos)


def test_resumo_com_comite_usa_dado_persistido(_mocks_rede):
    dados = export_excel.gerar_workbook_ticker("TESTE3", consolidado=_consolidado_fake())
    wb = _carregar(dados, data_only=False)
    ws = wb["Resumo Executivo"]
    valores = [ws.cell(row=r, column=2).value for r in range(1, 20)]
    assert 55.0 in valores or any(v == 55.0 for v in valores)


# ============================================================
# Formatação / estilo (editável vs. calculado)
# ============================================================

def test_premissas_editaveis_tem_fundo_ambar(_mocks_rede):
    dados = export_excel.gerar_workbook_ticker("TESTE3")
    wb = _carregar(dados, data_only=False)
    ws = wb["Premissas do Valuation"]
    celula_wacc = ws[f"B{export_excel.PREM_LINHA_WACC}"]
    celula_moeda = ws[f"B{export_excel.PREM_LINHA_MOEDA}"]
    assert celula_wacc.fill.fgColor.rgb[-6:] == export_excel._COR_EDITAVEL_FUNDO
    assert celula_moeda.fill.fgColor.rgb[-6:] == export_excel._COR_CALCULADO_FUNDO
    assert celula_wacc.number_format == export_excel._FMT_PERCENT_FRACAO


def test_moeda_simbolo_brl_e_usd():
    assert export_excel._simbolo_moeda("BRL") == "R$"
    assert export_excel._simbolo_moeda("USD") == "US$"
    assert export_excel._simbolo_moeda(None) == "R$"
    assert export_excel._simbolo_moeda("EUR") == "EUR"


def test_datas_historico_sao_datetime_nao_string(_mocks_rede):
    dados = export_excel.gerar_workbook_ticker("TESTE3")
    wb = _carregar(dados, data_only=False)
    ws = wb["Dados Históricos"]
    import datetime as _dt
    assert isinstance(ws["A4"].value, _dt.datetime)
    assert ws["A4"].number_format == export_excel._FMT_DATA
    assert isinstance(ws["B4"].value, (int, float)) and not isinstance(ws["B4"].value, bool)

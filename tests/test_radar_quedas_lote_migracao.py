# -*- coding: utf-8 -*-
"""Regressão da migração do RADAR DE QUEDAS pro lote de cotação (achado
#3 da auditoria 2026-12-01, docs/auditoria-mercado-macro-setores-radar-
20261201.md): `painel_monitorados`/`processar_monitoramento`
(data/radar_quedas.py) faziam N chamadas individuais a
data/prices.py:obter_cotacao (1 yf.Ticker().fast_info POR TICKER) onde
já existia data/mercado.py:obter_cotacoes_lote (1 única requisição em
lote). Migrados pra usar o lote - ver docstring de ambas as funções.

Cobre:
- obter_cotacoes_lote devolve fechamento_anterior/cotacao_em/
  tipo_cotacao (campos novos, ADITIVOS) com o MESMO valor que
  obter_cotacao devolveria pro mesmo ticker (mesma fonte simulada).
- painel_monitorados/processar_monitoramento chamam obter_cotacoes_lote
  1 ÚNICA VEZ com TODOS os tickers (nunca mais 1 obter_cotacao por
  ticker em loop).
- 1 ticker ausente/com erro dentro do lote não derruba a avaliação dos
  outros tickers monitorados (mesmo comportamento de falha isolada que
  o loop anterior já tinha).
- Nenhum consumidor PRÉ-EXISTENTE de obter_cotacoes_lote (watchlist,
  setores, posições de risco) muda de comportamento com os campos
  novos - cobertura própria em tests/test_mercado.py, test_radar.py,
  test_secoes_watchlist_redesign.py, test_visao_geral_terminal.py
  (não duplicada aqui, só referenciada).

Uso: pytest tests/test_radar_quedas_lote_migracao.py (venv do
projeto)."""
from unittest.mock import patch

import pandas as pd

import data.mercado as mercado_mod
import data.prices as prices_mod
import data.radar_quedas as radar_mod


def _df_lote(pares):
    """DataFrame multi-nível no formato de yf.download(group_by='ticker')
    pra VÁRIOS símbolos de uma vez - pares = {symbol: [closes]}."""
    partes = {}
    for symbol, closes in pares.items():
        idx = pd.date_range("2026-11-01", periods=len(closes), freq="D")
        partes[symbol] = pd.DataFrame({"Close": closes, "Volume": [1000.0] * len(closes)}, index=idx)
    return pd.concat(partes, axis=1)


def _fast_info(last_price, previous_close):
    return {
        "lastPrice": last_price, "previousClose": previous_close,
        "dayHigh": last_price * 1.01, "dayLow": last_price * 0.99,
        "lastVolume": 1000.0, "yearHigh": last_price * 1.5, "yearLow": last_price * 0.5,
    }


def test_lote_estendido_bate_com_cotacao_individual_mesmo_ticker():
    """fechamento_anterior/tipo_cotacao do lote precisam ser EXATAMENTE
    os mesmos que obter_cotacao devolveria pro mesmo ticker (mesma fonte
    simulada: fechamento 100.0 -> 95.9, variação -4,1%). cotacao_em não
    precisa ser idêntico (timestamp da consulta, não do dado), só
    presente e no formato ISO."""
    df = _df_lote({"PETR4.SA": [100.0, 95.9]})
    with patch.object(mercado_mod, "_baixar_lote", return_value=df):
        lote = mercado_mod.obter_cotacoes_lote(("PETR4",))["PETR4"]

    with patch.object(prices_mod, "_fast_info_com_retry", return_value=_fast_info(95.9, 100.0)):
        individual = prices_mod.obter_cotacao.__wrapped__("PETR4")

    assert lote["erro"] is None and individual["erro"] is None
    assert lote["preco"] == individual["preco"] == 95.9
    assert lote["fechamento_anterior"] == individual["fechamento_anterior"] == 100.0
    assert abs(lote["variacao_pct"] - individual["variacao_pct"]) < 0.01
    assert lote["tipo_cotacao"] == individual["tipo_cotacao"] == prices_mod.TIPO_COTACAO_ATRASADA
    assert lote["cotacao_em"] and individual["cotacao_em"]  # ambos presentes, formato ISO


def test_lote_estendido_nao_quebra_os_4_campos_originais_pra_consumidores_antigos():
    """Campos novos são ADITIVOS - os 4 campos que app.py/ui/secoes.py/
    ui/setores_tab.py/ui/visao_geral.py/data/radar.py já leem
    (preco/variacao_pct/volume_financeiro/erro) continuam presentes e
    com o mesmo significado de antes."""
    df = _df_lote({"PETR4.SA": [100.0, 95.9]})
    with patch.object(mercado_mod, "_baixar_lote", return_value=df):
        resultado = mercado_mod.obter_cotacoes_lote(("PETR4",))["PETR4"]
    for campo in ("preco", "variacao_pct", "volume_financeiro", "erro"):
        assert campo in resultado


def test_painel_monitorados_chama_lote_1_vez_com_todos_os_tickers():
    """Antes: N chamadas de obter_cotacao (1 por ticker). Depois: 1 única
    chamada de obter_cotacoes_lote com a tupla de todos os tickers."""
    recs = [
        {"ticker": "PETR4", "casa": "Safra Corretora", "carteira": "Top 10"},
        {"ticker": "VALE3", "casa": "Safra Corretora", "carteira": "Top 10"},
        {"ticker": "BBAS3", "casa": "Safra Corretora", "carteira": "Top 10"},
    ]
    cotacoes = {
        "PETR4": {"preco": 36.0, "fechamento_anterior": 38.0, "erro": None},
        "VALE3": {"preco": 57.6, "fechamento_anterior": 60.0, "erro": None},
        "BBAS3": {"preco": 10.5, "fechamento_anterior": 10.0, "erro": None},
    }
    radar_mod.painel_monitorados.clear()
    with patch.object(radar_mod, "listar_carteiras", return_value=recs), \
         patch.object(radar_mod, "obter_cotacoes_lote", return_value=cotacoes) as lote:
        resultado = radar_mod.painel_monitorados()
    lote.assert_called_once_with(("BBAS3", "PETR4", "VALE3"))
    assert len(resultado) == 3
    assert {l["ticker"] for l in resultado} == {"PETR4", "VALE3", "BBAS3"}


def test_processar_monitoramento_chama_lote_1_vez_nunca_obter_cotacao_por_ticker():
    """Confirma que obter_cotacao não é mais um atributo usado no loop de
    processar_monitoramento - o módulo nem importa mais obter_cotacao."""
    assert not hasattr(radar_mod, "obter_cotacao")
    item = {"ticker": "PETR4", "casa": "Safra Corretora", "carteira": "Top 10 Ações"}
    with patch.object(radar_mod, "coletar_carteiras_genial", return_value=None), \
         patch.object(radar_mod, "coletar_carteiras_safra", return_value=[item]), \
         patch.object(radar_mod, "coletar_carteiras_itau", return_value=None), \
         patch.object(radar_mod, "salvar_carteiras", return_value=(True, None, None)), \
         patch.object(radar_mod, "listar_carteiras", return_value=[item]), \
         patch.object(radar_mod, "obter_cotacoes_lote",
                       return_value={"PETR4": {"preco": 99.0, "fechamento_anterior": 100.0, "erro": None}}) as lote:
        resultado = radar_mod.processar_monitoramento()
    lote.assert_called_once_with(("PETR4",))
    assert resultado["coleta_ok"] is True
    assert resultado["cotacoes_falhas"] == 0


def test_painel_monitorados_1_ticker_com_erro_no_lote_nao_derruba_os_outros():
    """Ticker ausente/com erro dentro do lote degrada SÓ pra ele (estado
    SEM_COTACAO), os outros 2 tickers continuam avaliados normalmente -
    mesmo comportamento de falha isolada que o loop de obter_cotacao por
    ticker já garantia antes da migração."""
    recs = [
        {"ticker": "PETR4", "casa": "Safra Corretora", "carteira": "Top 10"},
        {"ticker": "VALE3", "casa": "Safra Corretora", "carteira": "Top 10"},
        {"ticker": "ITUB4", "casa": "Safra Corretora", "carteira": "Top 10"},
    ]
    cotacoes = {
        "PETR4": {"preco": 36.0, "fechamento_anterior": 38.0, "erro": None},    # -5,26% -> ALERTA
        "VALE3": {"erro": "sem dado"},                                          # ausente do lote
        "ITUB4": {"preco": 30.0, "fechamento_anterior": 30.0, "erro": None},    # 0% -> NORMAL
    }
    radar_mod.painel_monitorados.clear()
    with patch.object(radar_mod, "listar_carteiras", return_value=recs), \
         patch.object(radar_mod, "obter_cotacoes_lote", return_value=cotacoes):
        resultado = radar_mod.painel_monitorados()
    por_ticker = {l["ticker"]: l for l in resultado}
    assert por_ticker["PETR4"]["estado"] == "ALERTA"
    assert por_ticker["VALE3"]["estado"] == "SEM_COTACAO" and por_ticker["VALE3"]["variacao_pct"] is None
    assert por_ticker["ITUB4"]["estado"] == "NORMAL"


def test_processar_monitoramento_1_ticker_com_erro_no_lote_nao_derruba_os_outros():
    """Mesmo cenário, agora no caminho de processar_monitoramento:
    VALE3 falha (sem dado no lote) mas PETR4 ainda é avaliado e gera
    alerta normalmente - cotacoes_falhas conta exatamente 1."""
    itens = [
        {"ticker": "PETR4", "casa": "Safra Corretora", "carteira": "Top 10 Ações"},
        {"ticker": "VALE3", "casa": "Safra Corretora", "carteira": "Top 10 Ações"},
    ]
    cotacoes = {
        "PETR4": {"preco": 90.0, "fechamento_anterior": 100.0, "erro": None},  # -10% -> ALERTA
        "VALE3": {"erro": "sem dado"},
    }
    with patch.object(radar_mod, "coletar_carteiras_genial", return_value=None), \
         patch.object(radar_mod, "coletar_carteiras_safra", return_value=itens), \
         patch.object(radar_mod, "coletar_carteiras_itau", return_value=None), \
         patch.object(radar_mod, "salvar_carteiras", return_value=(True, None, None)), \
         patch.object(radar_mod, "listar_carteiras", return_value=itens), \
         patch.object(radar_mod, "obter_cotacoes_lote", return_value=cotacoes), \
         patch.object(radar_mod, "registrar_alerta", return_value=(True, 1)):
        resultado = radar_mod.processar_monitoramento()
    assert resultado["coleta_ok"] is True
    assert resultado["cotacoes_falhas"] == 1
    assert resultado["total_tickers"] == 2
    assert len(resultado["alertas_novos"]) == 1
    assert resultado["alertas_novos"][0]["ticker"] == "PETR4"


def test_painel_monitorados_antes_e_depois_mesmo_resultado_pra_mesmas_cotacoes():
    """linhas_monitorados (pura, sem rede) é a mesma função de antes - a
    migração só troca COMO as cotações chegam até ela (lote em vez de N
    chamadas), nunca o cálculo em si. Constrói o mesmo dict ticker->
    cotacao que o loop antigo (1 obter_cotacao por ticker) e o lote novo
    produziriam igualmente, e confirma que linhas_monitorados dá o MESMO
    resultado nos dois casos (já que o formato de cada cotacao individual
    é idêntico nos dois caminhos)."""
    recs = [
        {"ticker": "PETR4", "casa": "Safra Corretora", "carteira": "Top 10", "empresa": "Petrobras"},
        {"ticker": "VALE3", "casa": "Safra Corretora", "carteira": "Top 10", "empresa": "Vale"},
    ]
    cotacoes_estilo_antigo = {
        "PETR4": {"preco": 36.0, "fechamento_anterior": 38.0, "erro": None},
        "VALE3": {"preco": 57.6, "fechamento_anterior": 60.0, "erro": None},
    }
    cotacoes_estilo_novo = {  # mesmo conteúdo + os 3 campos novos aditivos do lote
        "PETR4": {**cotacoes_estilo_antigo["PETR4"], "cotacao_em": "x", "tipo_cotacao": "y"},
        "VALE3": {**cotacoes_estilo_antigo["VALE3"], "cotacao_em": "x", "tipo_cotacao": "y"},
    }
    linhas_antes = radar_mod.linhas_monitorados(recs, cotacoes_estilo_antigo)
    linhas_depois = radar_mod.linhas_monitorados(recs, cotacoes_estilo_novo)
    # campos lidos por linhas_monitorados (ticker/empresa/casas/carteiras/
    # preco/fechamento_anterior/variacao_pct/distancia_gatilho_pp/estado)
    # têm que bater 1:1 - os campos novos do lote não são lidos aqui.
    assert linhas_antes == linhas_depois

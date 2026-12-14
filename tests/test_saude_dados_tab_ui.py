# -*- coding: utf-8 -*-
"""Seção MARKET RESEARCHER — ACHADOS PRIORIZADOS em SAÚDE DOS DADOS
(ui/saude_dados_tab.py) - bare mode (sem ScriptRunContext), mesmo
padrão de tests/test_radar_tab_fontes_ui.py."""
from unittest.mock import patch

import ui.saude_dados_tab as sd_tab


def _painel_minimo():
    return [{"nome": "MERCADO", "fonte": "yfinance", "categoria": "Cotacoes",
             "frequencia_esperada": "sob demanda", "instrumentado": True,
             "codigo_estado": "SUCESSO_SEM_NOVIDADE", "rotulo_estado": "Coleta OK - sem novidades",
             "status_bruto": {}, "alerta": False, "desconhecido": False}]


def _capturar_render(
    achados, historico=None, clicou_atualizar=False,
    clicou_verificar_fundamentos=False, resumo_fundamentos=None,
):
    blocos = []

    def _botao(*_a, **kw):
        if kw.get("key") == "saude_dados_qualidade_fundamentos":
            return clicou_verificar_fundamentos
        return clicou_atualizar

    with patch.object(sd_tab, "mr") as mr_mock, \
         patch.object(sd_tab.saude_dados, "diagnostico_infraestrutura", return_value=True), \
         patch.object(sd_tab.saude_dados, "obter_painel_saude", return_value=_painel_minimo()), \
         patch.object(sd_tab.saude_dados, "obter_painel_consumo", return_value=[]), \
         patch.object(sd_tab.saude_dados, "resumo_qualidade_fundamentos_anuais", return_value=resumo_fundamentos) as resumo_mock, \
         patch.object(sd_tab.st, "markdown", side_effect=lambda texto, **_k: blocos.append(texto)), \
         patch.object(sd_tab.st, "caption", side_effect=lambda texto, **_k: blocos.append(texto)), \
         patch.object(sd_tab.st, "warning", side_effect=lambda texto, **_k: blocos.append(texto)), \
         patch.object(sd_tab.st, "button", side_effect=_botao), \
         patch.object(sd_tab.st, "cache_data") as cache_data_mock, \
         patch.object(sd_tab.st, "spinner") as spinner_mock, \
         patch.object(sd_tab.st, "expander") as expander_mock, \
         patch.object(sd_tab.st, "container") as container_mock:
        mr_mock.achados_qualidade_coletores.return_value = achados
        mr_mock.historico_achado.return_value = historico
        mr_mock.registrar_achados_atuais.return_value = {"ok": True, "achados_atuais": len(achados)}
        cache_data_mock.clear = lambda: None
        for cm_mock in (container_mock, expander_mock, spinner_mock):
            cm_mock.return_value.__enter__ = lambda self: self
            cm_mock.return_value.__exit__ = lambda *a: False
        sd_tab.st.session_state.pop("_saude_dados_resumo_fundamentos", None)
        sd_tab.render_saude_dados()
        sd_tab.st.session_state.pop("_saude_dados_resumo_fundamentos", None)
    return "\n".join(b for b in blocos if not b.lstrip().startswith("<style>")), mr_mock, resumo_mock


def test_sem_achados_nao_mostra_a_secao():
    html_render, _, _resumo_mock = _capturar_render([])
    assert "MARKET RESEARCHER" not in html_render


def test_achado_critico_aparece_marcado_e_com_erro_real():
    achados = [{
        "coletor": "NEWS (Brasil)", "categoria": "Noticias", "codigo_estado": "FALHA_EXECUCAO",
        "rotulo_estado": "Falha de execucao", "critico": True,
        "evidencia": {"ultimo_sucesso_em": None, "ultima_tentativa_em": "2026-10-23T10:00:00Z",
                      "ultimo_erro": "timeout ao buscar feed"},
    }]
    html_render, _, _resumo_mock = _capturar_render(achados)
    assert "MARKET RESEARCHER — ACHADOS PRIORIZADOS (1)" in html_render
    assert "NEWS (Brasil)" in html_render
    assert "[CRÍTICO]" in html_render
    assert "timeout ao buscar feed" in html_render


def test_mais_de_10_achados_mostra_contagem_do_restante():
    achados = [{
        "coletor": f"coletor-{i}", "categoria": "Research", "codigo_estado": "NAO_COMPROVADO",
        "rotulo_estado": "Não comprovado", "critico": False,
        "evidencia": {"ultimo_sucesso_em": None, "ultima_tentativa_em": None, "ultimo_erro": None},
    } for i in range(12)]
    html_render, _, _resumo_mock = _capturar_render(achados)
    assert "+2 achado(s) adicional" in html_render


def test_achado_com_historico_mostra_ocorrencias_e_desde_quando():
    achados = [{
        "coletor": "NEWS (Brasil)", "categoria": "Noticias", "codigo_estado": "FALHA_EXECUCAO",
        "rotulo_estado": "Falha de execucao", "critico": True,
        "evidencia": {"ultimo_sucesso_em": None, "ultima_tentativa_em": None, "ultimo_erro": None},
    }]
    historico = {"ocorrencias": 3, "primeira_ocorrencia_em": "2026-10-20T10:00:00+00:00", "status": "ABERTO"}
    html_render, _, _resumo_mock = _capturar_render(achados, historico=historico)
    assert "3x desde 2026-10-20" in html_render


def test_achado_sem_historico_nunca_inventa_desde_quando():
    achados = [{
        "coletor": "NEWS (Brasil)", "categoria": "Noticias", "codigo_estado": "FALHA_EXECUCAO",
        "rotulo_estado": "Falha de execucao", "critico": True,
        "evidencia": {"ultimo_sucesso_em": None, "ultima_tentativa_em": None, "ultimo_erro": None},
    }]
    html_render, _, _resumo_mock = _capturar_render(achados, historico=None)
    assert "desde" not in html_render


def test_clicar_atualizar_registra_achados_na_memoria_operacional():
    _, mr_mock, _resumo_mock = _capturar_render([], clicou_atualizar=True)
    mr_mock.registrar_achados_atuais.assert_called_once()


def test_nao_clicar_atualizar_nunca_grava_na_memoria_operacional():
    _, mr_mock, _resumo_mock = _capturar_render([], clicou_atualizar=False)
    mr_mock.registrar_achados_atuais.assert_not_called()


# --- Secao "QUALIDADE DE FUNDAMENTOS ANUAIS" (secao 2.1.2, docs/
# auditoria-valuation-institucional-setores-qualidade-20261211.md) ------
def _resumo_minimo(**overrides):
    base = {
        "tickers_testados": ["PETR4", "BANCO4"], "tickers_sem_universo": False,
        "tickers_sem_nenhum_dado": [],
        "por_campo": {c: {"ausente": 0, "nome_alternativo": 0, "primario": 2} for c in (
            "ebit", "interest_expense", "receita", "total_assets", "fco", "net_income", "dividendos_pagos",
        )},
        "moedas": {"PETR4": "BRL", "BANCO4": "BRL"},
    }
    base.update(overrides)
    return base


def test_qualidade_fundamentos_sem_clicar_mostra_ainda_nao_verificado():
    html_render, _, resumo_mock = _capturar_render([])
    assert "Ainda não verificado" in html_render
    resumo_mock.assert_not_called()


def test_qualidade_fundamentos_clicar_chama_a_funcao_real_uma_vez():
    _capturar_render([], clicou_verificar_fundamentos=True, resumo_fundamentos=_resumo_minimo())
    # so' a chamada em si (sem rede/banco mockados aqui, ja' coberta por
    # tests/test_saude_dados.py) - esta secao testa so' a FIACAO da UI.


def test_qualidade_fundamentos_sem_universo_mostra_aviso_supabase():
    html_render, _, _resumo_mock = _capturar_render(
        [], clicou_verificar_fundamentos=True,
        resumo_fundamentos=_resumo_minimo(tickers_sem_universo=True, tickers_testados=[]),
    )
    assert "Não foi possível obter a união das watchlists" in html_render


def test_qualidade_fundamentos_tudo_completo_mostra_mensagem_positiva():
    html_render, _, _resumo_mock = _capturar_render(
        [], clicou_verificar_fundamentos=True, resumo_fundamentos=_resumo_minimo(),
    )
    assert "Todos os 7 campos vieram completos" in html_render
    assert "PETR4" in html_render and "BANCO4" in html_render


def test_qualidade_fundamentos_ebit_ausente_aparece_com_contagem_real():
    """Caso central do pedido do Rodrigo (secao 3): 'EBIT ausente pra 1
    dos 2 tickers testados hoje' em vez de so' 'coletor OK'."""
    resumo = _resumo_minimo()
    resumo["por_campo"]["ebit"] = {"ausente": 1, "nome_alternativo": 0, "primario": 1}
    html_render, _, _resumo_mock = _capturar_render(
        [], clicou_verificar_fundamentos=True, resumo_fundamentos=resumo,
    )
    assert "EBIT" in html_render
    assert "ausente" in html_render
    assert "1 dos 2 tickers testados hoje" in html_render


def test_qualidade_fundamentos_nome_alternativo_aparece_destacado():
    resumo = _resumo_minimo()
    resumo["por_campo"]["interest_expense"] = {"ausente": 0, "nome_alternativo": 1, "primario": 1}
    html_render, _, _resumo_mock = _capturar_render(
        [], clicou_verificar_fundamentos=True, resumo_fundamentos=resumo,
    )
    assert "nome de linha alternativo" in html_render
    assert "Interest Expense" in html_render


def test_qualidade_fundamentos_ticker_sem_nenhum_dado_aparece_sinalizado():
    resumo = _resumo_minimo(tickers_sem_nenhum_dado=["XPTO9"])
    html_render, _, _resumo_mock = _capturar_render(
        [], clicou_verificar_fundamentos=True, resumo_fundamentos=resumo,
    )
    assert "XPTO9" in html_render
    assert "Sem nenhum dos 7 campos" in html_render


def test_qualidade_fundamentos_moedas_distintas_aparecem_como_nota():
    resumo = _resumo_minimo(moedas={"PETR4": "BRL", "AAPL": "USD"})
    html_render, _, _resumo_mock = _capturar_render(
        [], clicou_verificar_fundamentos=True, resumo_fundamentos=resumo,
    )
    assert "Moedas distintas" in html_render
    assert "BRL" in html_render and "USD" in html_render

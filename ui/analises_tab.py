# -*- coding: utf-8 -*-
"""Area ANALISES do PREGAO 2.0 (ui/navegacao.py). Empresas = a antiga
EQUITY (continua em app.py, intocada no miolo); aqui ficam a barra de
vinculos da empresa (empresa -> setor/noticias/radar/fundamentos) e a
subaba Fundamentos. Valuation/Teses vem de ui/radar_tab.py.

render_fundamentos abaixo (tabela "FUNDAMENTOS - WATCHLIST") so' mostra
o que a fonte reporta HOJE pra cada ticker da watchlist
(data/prices.py:obter_indicadores, Yahoo Finance, cache de 12h) - isso
continua vale (auditoria 2026-11-05, ver nota abaixo).

ATUALIZACAO (auditoria 2026-11-05): a frase original deste docstring
("ROIC, divida liquida historica, fluxo de caixa operacional/livre,
CAPEX e dividendos em serie historica ainda nao tem fonte integrada")
ficou desatualizada - Earnings Reviewer (data/earnings/reviewer.py:
serie_historica_br, so' Brasil) ganhou esses 4 blocos em 2026-11-01/02
(Fase 1/2, balanco patrimonial + DFC via CVM) e eles JA alimentam a
CONCLUSAO DE INVESTIMENTO abaixo - ver _secao_crescimento_rentabilidade
(ROIC), _secao_estrutura_capital (divida liquida historica) e
_secao_geracao_caixa (FCO/CAPEX/FCF/dividendos YTD), todas consumindo
_ultimo_bfc(historico). Disponibilidade ainda varia por ticker/trimestre
(banco/seguradora com plano de contas proprio, calendario fiscal
internacional nao detectado) - quando falta, a secao 14 (Lacunas de
informacao, _TEXTOS_LACUNA) diz o motivo real, nunca estima.

GAP REAL REMANESCENTE (nao fechado nesta auditoria, decisao deliberada):
a tabela "FUNDAMENTOS - WATCHLIST" (render_fundamentos) continua so'
ponto atual (yfinance) pra TODOS os tickers da watchlist, renderizada
sem gate de botao no primeiro load. Plugar serie_historica_br ali
multiplicaria N consultas CVM (balanco+DFC por trimestre candidato) por
ticker da watchlist a cada abertura da aba, sem cache dedicado pro custo
disso (o cache de 12h hoje e' so' do yfinance) e sem cobertura
internacional (serie_historica_br e' so' Brasil) - misturar linha com e
sem historico na mesma tabela comparativa exigiria um desenho de UI
proprio (ex.: sob demanda por ticker, como o comparativo setorial em
_dialog_comparativo_setor_empresa). Isso e' trabalho de escopo maior que
"integracao de leitura simples" - fica documentado como pendencia, fora
desta rodada."""

import html
from collections import Counter
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import streamlit as st

import config
from data.coordenador_central import persistencia as coordenador_persistencia
from data.coordenador_central.dcf import calcular_dcf, calcular_sensibilidade_dcf
from data.earnings import reviewer as earnings_reviewer
from data.market_researcher import analise_ticker, consenso_research
from data.prices import obter_cotacao, obter_indicadores
from data.research.comparador import montar_relatorio_comparativo
from data.radar import (
    TIPO_CALCULO, TIPO_ESTIMATIVA_TERCEIRO, TIPO_FATO, TIPO_HIPOTESE, TIPO_INSUFICIENTE,
    comparaveis_setor,
)
from data.research.historico import historico_ticker
from data.research.tese import scorecard
from data.research.sinal import calcular_sinal_comite
from ui import navegacao
from ui.design_system import (
    classe_sinal, divisor, lista_compacta, numero_financeiro_html, subtitulo, variacao_html,
)
from ui.setores_tab import ir_para_setor, setores_do_ticker

TZ_SP = ZoneInfo("America/Sao_Paulo")


def _ir_noticias_do_ticker(ticker: str, watchlist: tuple):
    # o filtro de NOTICIAS > Empresas so' oferece tickers da watchlist
    if ticker in watchlist:
        st.session_state["news_pill_ticker"] = ticker
    navegacao.ir_para("noticias", "empresas")


def _ir_radar_do_ticker(ticker: str):
    st.session_state["rq_ticker"] = ticker
    navegacao.ir_para("radar", "alertas")


def barra_contexto_empresa(ticker: str, prefs: dict):
    """Vinculos contextuais da empresa selecionada. Setor so' aparece se o
    ticker estiver na lista curada de algum setor (data/news_setores) -
    nunca por semelhanca de nome."""
    setores = setores_do_ticker(ticker)
    botoes = [("Notícias ↗", _ir_noticias_do_ticker, (ticker, tuple(prefs.get("watchlist") or [])), "Notícias desta empresa (NOTÍCIAS › Empresas)"),
              ("Radar ↗", _ir_radar_do_ticker, (ticker,), "Alertas de queda deste ativo (RADAR › Alertas)"),
              ("Fundamentos ↗", navegacao.ir_para, ("analises", "fundamentos"), "ANÁLISES › Fundamentos"),
              ("Valuation ↗", navegacao.ir_para, ("valuation", "parecer"), "VALUATION › Parecer do Comitê")]
    botoes += [(f"Setor: {s} ↗", ir_para_setor, (s,), "NOTÍCIAS › Visão por Setor") for s in setores]
    with st.container(key="empresa_contexto"):
        cols = st.columns(len(botoes))
        for i, (rotulo, fn, args, ajuda) in enumerate(botoes):
            with cols[i]:
                st.button(rotulo, key=f"empresa_ctx_{i}_{ticker}", on_click=fn, args=args, help=ajuda,
                          width="stretch")
    if not setores:
        st.caption("Setor não classificado para este ativo.")


@st.cache_data(ttl=90, show_spinner=False)
def _analise_ticker_cacheada(ticker: str) -> dict:
    """Cache na camada de UI (data/market_researcher.py não importa
    Streamlit de propósito - usado também fora de sessão) - mesmo TTL
    de data/radar.py:linha_valuation (90s, o bloco mais sensível ao
    tempo dentro da análise agregada), evita recompor tudo a cada
    rerun do Streamlit (troca de widget na mesma página, etc)."""
    return analise_ticker(ticker)


# ============================================================
# COMPARATIVO SETORIAL DE MÚLTIPLOS (2026-10-27)
#
# ANÁLISES › Empresas mostrava P/L, P/VP, ROE e DÍV/EBITDA do ticker
# isolados, sem nenhum ponto de referência - o usuário precisava ir até
# RADAR › Valuation (ui/radar_tab.py:_dialog_comparaveis) pra ver a
# mediana do setor pro MESMO múltiplo, perdendo o contexto do ticker que
# estava analisando. Esta seção só CONSOME data/radar.py:comparaveis_setor
# (mesma função que RADAR já usa) - nenhuma consulta nova, nenhum cálculo
# novo, nenhuma chamada de IA. Sob demanda (botão), não no primeiro
# render - mesmo motivo de radar_tab.py: evita N consultas yfinance em
# cascata (1 por par do setor) a cada vez que a página abre.
# ============================================================

@st.dialog("COMPARATIVO SETORIAL DE MÚLTIPLOS", width="large")
def _dialog_comparativo_setor_empresa(ticker: str, prefs: dict):
    fmt = prefs["formato_numerico"]
    with st.spinner("Calculando medianas do setor (consulta ao vivo, pode levar alguns segundos)..."):
        try:
            comp = comparaveis_setor(ticker)
        except Exception:
            st.warning(f"Comparativo setorial de {ticker} indisponível agora (fonte não respondeu).")
            return
    if comp.get("insuficiente"):
        st.warning(f"Dado insuficiente pra comparação setorial de {ticker}: "
                    f"{comp.get('motivo', 'sem pares válidos')}.")
        return
    st.caption(f"Setor: {comp['setor']} · {comp['pares_considerados']} papéis no universo (Ibovespa)")
    for rotulo, chave, sufixo in (
        ("P/L", "pl_mediana", "x"), ("P/VP", "pvp_mediana", "x"), ("Dividend yield", "dy_mediana", "%"),
    ):
        valor = comp.get(chave)
        n = comp.get(f"{chave}_n", 0)
        if valor is None:
            st.markdown(f"**{rotulo}**: dado insuficiente (menos de 3 pares com valor válido - {n} disponível(is))")
        else:
            texto_valor = config.formatar_multiplo(valor, 2, fmt) if sufixo == "x" else (
                config.formatar_numero(valor, 2, fmt) + "%"
            )
            st.markdown(f"**{rotulo} mediano do setor**: {texto_valor} ({n} pares considerados)")
    st.caption(
        "Mediana calculada agora, sobre os múltiplos atuais do yfinance pros outros papéis do mesmo "
        "setor (classificação setorial própria do PREGÃO) - não é um índice oficial nem estimativa de "
        "analista, é um cálculo interno pra dar contexto relativo. Limitação: P/L e P/VP comparam preço "
        "contra lucro/patrimônio contábil do momento - empresas com margens, crescimento ou estrutura de "
        "capital diferentes dentro do mesmo setor podem justificar múltiplos diferentes; isto não é um "
        "preço justo nem uma recomendação."
    )


# ============================================================
# HISTÓRICO, EVOLUÇÃO E PERSPECTIVAS - "COMPANY 360" (2026-11-06)
#
# Diálogo sob demanda (mesmo padrão de custo de
# _dialog_comparativo_setor_empresa acima: nunca no primeiro render,
# só quando o usuário clica) que amplia a janela trimestral usada pela
# Conclusão de Investimento (4 trimestres civis, ~1 ano) para 12
# trimestres civis (~3 anos), na MESMA fonte determinística
# (earnings_reviewer.serie_historica_br, zero cálculo novo - só um
# `n_trimestres` maior) e reaproveita as MESMAS funções analíticas puras
# já existentes neste módulo (_secao_qualidade_negocio,
# _secao_crescimento_rentabilidade, _secao_estrutura_capital,
# _secao_geracao_caixa, _montar_cenarios, _secao_riscos_invalidacao,
# _secao_catalisadores) - nenhuma lógica de cálculo nova é criada aqui,
# nenhum dado financeiro é inventado quando a série não cobrir um ponto.
#
# "Premissas atualizadas pelo Comitê": cross-referência só de LEITURA
# com o Coordenador Central (data/coordenador_central/persistencia.py) -
# mostra a modelagem (Model Builder) mais recente já persistida pra este
# ticker QUANDO EXISTIR; nunca inventa isso quando não houver nenhuma
# análise do comitê registrada (ou quando o Supabase estiver fora do
# ar - os dois casos têm motivo distinto, nunca a mesma mensagem). Zero
# execução nova é disparada daqui - só leitura do que já foi persistido
# por ui/coordenador_tab.py.
# ============================================================

@st.cache_data(ttl=90, show_spinner=False)
def _historico_3anos_cacheado(ticker: str) -> dict:
    """Mesma fonte/mesma forma de retorno de
    data/market_researcher.py:historico_fundamentos (que usa o padrão
    de 4 trimestres, ~1 ano, pra Conclusão de Investimento), só com uma
    janela de 12 trimestres civis (~3 anos) - pedido específico desta
    página (ANÁLISES › Empresas), sob demanda (nunca na tabela de
    watchlist inteira - ver docstring no topo do arquivo sobre o custo
    de multiplicar consultas CVM por ticker da watchlist; aqui é sempre
    1 ticker por vez, o mesmo já selecionado na página). Só Brasil
    nesta versão (CVM) - mesma limitação de historico_fundamentos."""
    if (config.info_ativo(ticker) or {}).get("pais") != "Brasil":
        return {
            "disponivel": False,
            "motivo": "série histórica trimestral só cobre empresas brasileiras nesta versão "
                      "(CVM) - calendário fiscal de empresa internacional não é detectado "
                      "automaticamente (ver limitações do Earnings Reviewer).",
        }
    return earnings_reviewer.serie_historica_br(ticker, n_trimestres=12)


@st.cache_data(ttl=90, show_spinner=False)
def _execucao_comite_cacheada(ticker: str) -> dict:
    """Só LEITURA (nenhuma execução nova disparada daqui) da análise mais
    recente do Coordenador Central (comitê de especialistas, ver
    ui/coordenador_tab.py) já persistida pra este ticker - usado só pra
    avisar quando o comitê (Model Builder) já atualizou premissas de DCF
    pra este ativo. `disponivel`=False (fonte fora do ar) é um motivo
    DIFERENTE de `encontrada`=False (fonte respondeu, nenhuma análise
    deste ticker ainda) - nunca a mesma mensagem pros dois."""
    try:
        analises = coordenador_persistencia.listar_analises_recentes(limite=100)
    except Exception:
        return {"disponivel": False, "motivo": "indisponível agora (fonte não respondeu)."}
    if analises is None:
        return {"disponivel": False, "motivo": "indisponível agora (Supabase fora do ar)."}
    candidatas = [
        a for a in analises
        if (a.get("ticker") or "").strip().upper() == ticker.upper()
        and a.get("status") != "ERRO" and a.get("resultado")
    ]
    if not candidatas:
        return {"disponivel": True, "encontrada": False}
    mais_recente = candidatas[0]  # listar_analises_recentes já vem ordenado desc por iniciado_em
    resultado = mais_recente.get("resultado") or {}
    analistas = (resultado.get("pareceres_analistas") or {}).get("analistas") or []
    modelo = next((a for a in analistas if a.get("id") == "model_builder"), None)
    premissas_modelo = (modelo or {}).get("premissas") or {}
    return {
        "disponivel": True, "encontrada": True,
        "data": mais_recente.get("iniciado_em"),
        "modelo_disponivel": bool(modelo and modelo.get("recomendacao") == "MODELADO"),
        "premissas": premissas_modelo or None,
        "origem_divida_liquida": premissas_modelo.get("origem_divida_liquida"),
    }


_COR_TENDENCIA_HISTORICO = {
    "RECUPERACAO": "var(--alta)", "DETERIORACAO": "var(--baixa)", "ESTABILIDADE": "var(--cinza)",
}


def _badge_tendencia_html(tendencia: str | None) -> str:
    """Badge compacto RECUPERAÇÃO/DETERIORAÇÃO/ESTABILIDADE - só rotula a
    tendência que data/earnings/reviewer.py:_tendencia já calcula sobre
    a série real (primeiro vs. último ponto válido da janela), nenhum
    cálculo novo aqui."""
    if not tendencia:
        return "<span class='cinza' style='font-size:0.64rem;'>sem tendência (menos de 2 pontos)</span>"
    rotulo = html.escape(_ROTULO_TENDENCIA.get(tendencia, tendencia).upper())
    cor = _COR_TENDENCIA_HISTORICO.get(tendencia, "var(--cinza)")
    return f"<span style='color:{cor}; font-size:0.64rem; font-weight:700; letter-spacing:0.03em;'>{rotulo}</span>"


def _linha_tabela_historico_3anos(rotulo: str, serie: list, tendencia, formatador) -> str:
    """1 linha da tabela de histórico de 3 anos: MÉTRICA | TENDÊNCIA |
    ÚLTIMO PONTO VÁLIDO | MÍNIMO | MÁXIMO | PONTOS VÁLIDOS/JANELA. Nunca
    assume alinhamento posicional entre a série (que pode ter menos
    pontos que a janela de 12 trimestres quando falta o YoY de algum
    trimestre isolado - ver docstring de serie_historica_br) e os
    rótulos de período - por isso mostra o ÚLTIMO PONTO REAL disponível
    na série, nunca "o período mais recente da janela" (que poderia não
    ter dado nesta série específica)."""
    serie = serie or []
    pontos = [v for v in serie if v is not None]
    if not pontos:
        return (f"<tr><td style='padding:0.2rem 0.4rem 0.2rem 0;'>{html.escape(rotulo)}</td>"
                f"<td colspan='5' class='cinza' style='padding:0.2rem 0.4rem;'>dado insuficiente nesta janela</td></tr>")
    badge = _badge_tendencia_html(tendencia)
    ultimo, minimo, maximo = formatador(pontos[-1]), formatador(min(pontos)), formatador(max(pontos))
    return (
        f"<tr><td style='padding:0.2rem 0.4rem 0.2rem 0;'>{html.escape(rotulo)}</td>"
        f"<td style='padding:0.2rem 0.4rem;'>{badge}</td>"
        f"<td style='padding:0.2rem 0.4rem; text-align:right;' class='neutro'>{ultimo}</td>"
        f"<td style='padding:0.2rem 0.4rem; text-align:right;' class='cinza'>{minimo}</td>"
        f"<td style='padding:0.2rem 0.4rem; text-align:right;' class='cinza'>{maximo}</td>"
        f"<td style='padding:0.2rem 0 0.2rem 0.4rem; text-align:right;' class='cinza'>{len(pontos)}/{len(serie)}</td></tr>"
    )


def _tabela_historico_3anos_html(historico3: dict, fmt: str) -> tuple:
    """Tabela HTML compacta (mesmo padrão de render_fundamentos, acima)
    com a série REAL dos últimos até 12 trimestres civis (CVM) - receita,
    EBIT, lucro líquido (YoY), margem bruta e ROIC (nível), dívida
    líquida (nível e YoY) e EBITDA/FCO/FCF/CAPEX/dividendos acumulados no
    ano (YoY). Retorna (tabela_html, legenda_da_janela)."""
    pct = lambda v: f"{v:+.1f}%"  # noqa: E731
    nivel_pct = lambda v: config.formatar_numero(v, 1, fmt) + "%"  # noqa: E731
    reais = lambda v: _fmt_reais(v, fmt)  # noqa: E731
    linhas = [
        _linha_tabela_historico_3anos("Receita líquida (YoY)", historico3["receita_liquida"]["yoy_pct_serie"],
                                       historico3["receita_liquida"]["tendencia"], pct),
        _linha_tabela_historico_3anos("EBIT (YoY)", historico3["ebit"]["yoy_pct_serie"],
                                       historico3["ebit"]["tendencia"], pct),
        _linha_tabela_historico_3anos("Lucro líquido consolidado (YoY)",
                                       historico3["lucro_liquido_consolidado"]["yoy_pct_serie"],
                                       historico3["lucro_liquido_consolidado"]["tendencia"], pct),
        _linha_tabela_historico_3anos("Margem bruta (nível)", historico3["margem_bruta_pct"]["serie"],
                                       historico3["margem_bruta_pct"]["tendencia"], nivel_pct),
        _linha_tabela_historico_3anos("ROIC trimestral (nível, não anualizado)", historico3["roic_pct"]["serie"],
                                       historico3["roic_pct"]["tendencia"], nivel_pct),
        _linha_tabela_historico_3anos("Dívida líquida (nível)", historico3["divida_liquida"]["serie"],
                                       None, reais),
        _linha_tabela_historico_3anos("Dívida líquida (YoY)", historico3["divida_liquida"]["yoy_pct_serie"],
                                       historico3["divida_liquida"]["tendencia"], pct),
        _linha_tabela_historico_3anos("EBITDA acum. no ano (YoY)", historico3["ebitda_ytd"]["yoy_pct_serie"],
                                       historico3["ebitda_ytd"]["tendencia"], pct),
        _linha_tabela_historico_3anos("Fluxo de caixa operacional acum. no ano (YoY)",
                                       historico3["fco_ytd"]["yoy_pct_serie"], historico3["fco_ytd"]["tendencia"], pct),
        _linha_tabela_historico_3anos("Fluxo de caixa livre acum. no ano (YoY)",
                                       historico3["fcf_ytd"]["yoy_pct_serie"], historico3["fcf_ytd"]["tendencia"], pct),
        _linha_tabela_historico_3anos("CAPEX acum. no ano (YoY)", historico3["capex_ytd"]["yoy_pct_serie"],
                                       historico3["capex_ytd"]["tendencia"], pct),
        _linha_tabela_historico_3anos("Dividendos pagos acum. no ano (YoY)",
                                       historico3["dividendos_pagos_ytd"]["yoy_pct_serie"],
                                       historico3["dividendos_pagos_ytd"]["tendencia"], pct),
    ]
    periodos = historico3.get("periodos") or []
    legenda = (f"Janela considerada: {periodos[0]} a {periodos[-1]} ({len(periodos)} trimestre(s) com DRE "
               "disponível na CVM, de até 12 trimestres civis pedidos) - fonte: CVM (ITR), mesma nota "
               "trimestral usada em Revisão de Resultados." if periodos else
               "Janela de 3 anos sem nenhum trimestre com DRE disponível na CVM.")
    tabela = (
        "<div style='overflow-x:auto; overflow-y:hidden;'><table style='width:100%; font-size:0.76rem; "
        "border-collapse:collapse;'><thead><tr class='cinza' style='font-size:0.62rem;'>"
        "<th style='text-align:left; padding:0 0.4rem 0.2rem 0;'>MÉTRICA</th>"
        "<th style='text-align:left; padding:0 0.4rem 0.2rem;'>TENDÊNCIA (JANELA)</th>"
        "<th style='text-align:right; padding:0 0.4rem 0.2rem;'>ÚLTIMO PONTO</th>"
        "<th style='text-align:right; padding:0 0.4rem 0.2rem;'>MÍN. NA JANELA</th>"
        "<th style='text-align:right; padding:0 0.4rem 0.2rem;'>MÁX. NA JANELA</th>"
        "<th style='text-align:right; padding:0 0 0.2rem 0.4rem;'>PONTOS VÁLIDOS</th></tr></thead>"
        f"<tbody>{''.join(linhas)}</tbody></table></div>"
    )
    return tabela, legenda


def _render_multiplos_atuais_empresa(fundamentos: dict | None, fmt: str):
    subtitulo("Múltiplos e indicadores atuais (ponto, FATO)")
    if not fundamentos:
        st.caption("Múltiplos atuais indisponíveis agora (fonte não respondeu).")
        return
    linhas = [
        ("P/L", _celula(fundamentos.get("pl"), lambda v: config.formatar_multiplo(v, 2, fmt))),
        ("P/VP", _celula(fundamentos.get("pvp"), lambda v: config.formatar_multiplo(v, 2, fmt))),
        ("DY 12M", _celula(fundamentos.get("dividend_yield"), lambda v: config.formatar_numero(v, 2, fmt) + "%")),
        ("ROE", _celula(fundamentos.get("roe"), lambda v: config.formatar_numero(v, 2, fmt) + "%")),
        ("EV/EBITDA", _celula(fundamentos.get("ev_ebitda"), lambda v: config.formatar_multiplo(v, 1, fmt))),
        ("DÍV. LÍQ./EBITDA", _celula(fundamentos.get("divida_liquida_ebitda"),
                                      lambda v: config.formatar_numero(v, 1, fmt) + "x")),
    ]
    st.markdown(
        "<div style='display:flex; flex-wrap:wrap; gap:1.2rem; margin:0.2rem 0 0.4rem 0;'>" + "".join(
            f"<div><div class='cinza' style='font-size:0.6rem; letter-spacing:0.04em;'>{rot}</div>"
            f"<div class='neutro' style='font-size:0.88rem; font-weight:700;'>{val}</div></div>"
            for rot, val in linhas
        ) + "</div>",
        unsafe_allow_html=True,
    )
    st.caption(
        "Ponto atual (yfinance) - série histórica de múltiplos e de ROE não é calculada nesta versão (só o "
        "ponto de hoje existe pra esses dois indicadores, nunca estimado); o histórico real acima (CVM) cobre "
        "receita, EBIT, lucro líquido, margem bruta, ROIC, dívida líquida e fluxo de caixa."
    )


def _render_evolucao_operacional_empresa(fundamentos: dict | None, historico3: dict):
    subtitulo("Evolução operacional (mesma janela de 3 anos)")
    lacunas_locais = set()
    blocos = [
        _secao_qualidade_negocio(historico3, lacunas_locais),
        _secao_crescimento_rentabilidade(fundamentos, historico3, lacunas_locais),
        _secao_estrutura_capital(fundamentos, historico3, lacunas_locais),
        _secao_geracao_caixa(fundamentos, historico3, lacunas_locais),
    ]
    for bloco in blocos:
        tipo = bloco["tipo_evidencia"]
        if tipo == TIPO_INSUFICIENTE:
            st.caption(f"{bloco['pergunta']}: {bloco['resposta']}")
            continue
        rotulo, cor = _ROTULO_EVIDENCIA.get(tipo, (None, None))
        prefixo = f"<span style='color:{cor};'>[{rotulo}]</span> " if rotulo else ""
        st.markdown(
            f"<div style='font-size:0.78rem; margin-bottom:0.25rem;'><b>{html.escape(bloco['pergunta'])}:</b> "
            f"{prefixo}{html.escape(bloco['resposta'])}</div>",
            unsafe_allow_html=True,
        )


def _render_perspectivas_riscos_empresa(historico3: dict, catalisadores, riscos, cobertura):
    subtitulo("Perspectivas (cenários otimista, base e pessimista)")
    cenario = _montar_cenarios(historico3, catalisadores, riscos, cobertura)
    if cenario["tipo_evidencia"] == TIPO_INSUFICIENTE:
        st.caption(cenario["resposta"])
    else:
        st.markdown(f"<div style='font-size:0.78rem;'>{html.escape(cenario['resposta'])}</div>",
                    unsafe_allow_html=True)

    subtitulo("Catalisadores")
    bloco_cat = _secao_catalisadores(catalisadores)
    if bloco_cat["tipo_evidencia"] == TIPO_INSUFICIENTE:
        st.caption(bloco_cat["resposta"])
    else:
        st.markdown(f"<div style='font-size:0.78rem;'>{html.escape(bloco_cat['resposta'])}</div>",
                    unsafe_allow_html=True)

    subtitulo("Riscos e invalidação da tese")
    bloco_risco = _secao_riscos_invalidacao(riscos, None)
    if bloco_risco["tipo_evidencia"] == TIPO_INSUFICIENTE:
        st.caption(bloco_risco["resposta"])
    else:
        st.markdown(f"<div style='font-size:0.78rem;'>{html.escape(bloco_risco['resposta'])}</div>",
                    unsafe_allow_html=True)


def _render_premissas_comite_empresa(ticker: str):
    subtitulo("Premissas atualizadas pelo Comitê")
    try:
        info = _execucao_comite_cacheada(ticker)
    except Exception:
        info = {"disponivel": False, "motivo": "indisponível agora (fonte não respondeu)."}
    if not info.get("disponivel"):
        st.caption(f"Comitê (Coordenador Central): {info.get('motivo')}")
        return
    if not info.get("encontrada"):
        st.caption(f"Nenhuma análise do Comitê (Coordenador Central) registrada ainda para {ticker} nesta instalação.")
        return
    quando = _fmt_gerado_em(info.get("data"))
    premissas = info.get("premissas")
    if info.get("modelo_disponivel") and premissas:
        origem_dl = info.get("origem_divida_liquida")
        partes = []
        if premissas.get("wacc") is not None:
            partes.append(f"WACC {premissas['wacc'] * 100:.1f}%")
        if premissas.get("crescimento_fcf_base") is not None:
            partes.append(f"crescimento FCF base {premissas['crescimento_fcf_base'] * 100:.1f}%")
        if premissas.get("divida_liquida") is not None:
            texto_dl = f"dívida líquida {_fmt_reais(premissas['divida_liquida'], 'BR')}"
            if origem_dl:
                texto_dl += f" ({origem_dl})"
            partes.append(texto_dl)
        corpo = "; ".join(partes) + "." if partes else "premissas não detalhadas nesta execução."
        st.markdown(
            f"<span style='color:var(--ciano); font-size:0.62rem; letter-spacing:0.04em;'>"
            f"[CÁLCULO INTERNO DO COMITÊ]</span> Última modelagem (Model Builder) registrada em {quando}: {corpo}",
            unsafe_allow_html=True,
        )
    else:
        st.caption(f"O Comitê já analisou {ticker} em {quando}, mas sem modelagem (Model Builder) concluída "
                   "nesta execução.")
    st.caption(
        "Ver COORDENADOR CENTRAL › Histórico para o registro completo (especialistas, evidências e "
        "sensibilidade) - as premissas do comitê podem diferir das exibidas nesta página (fontes e datas "
        "distintas); esta seção só avisa quando o comitê já atualizou alguma, nunca inventa isso."
    )


@st.dialog("HISTÓRICO, EVOLUÇÃO E PERSPECTIVAS — 3 ANOS", width="large")
def _dialog_historico_evolucao_empresa(ticker: str, prefs: dict, analise: dict):
    """"Company 360" sob demanda - histórico real de até 3 anos (CVM),
    múltiplos atuais, evolução operacional, perspectivas, catalisadores,
    riscos e premissas do Comitê, tudo reaproveitando dados/funções já
    existentes neste módulo (ver bloco de comentários acima)."""
    fmt = prefs["formato_numerico"]
    fundamentos = analise.get("fundamentos")
    catalisadores = analise.get("catalisadores")
    riscos = analise.get("riscos_indicadores")
    cobertura = analise.get("cobertura_research")

    with st.spinner("Consultando histórico trimestral na CVM (até 12 trimestres, pode levar alguns segundos)..."):
        try:
            historico3 = _historico_3anos_cacheado(ticker)
        except Exception:
            historico3 = {"disponivel": False, "motivo": "indisponível agora (fonte não respondeu)."}

    if not historico3.get("disponivel"):
        st.caption(f"Histórico trimestral (3 anos) indisponível: "
                   f"{historico3.get('motivo') or 'motivo não especificado'}.")
        historico_para_evolucao = analise.get("fundamentos_historicos") or {}
    else:
        tabela_html, legenda = _tabela_historico_3anos_html(historico3, fmt)
        st.caption(legenda)
        st.markdown(tabela_html, unsafe_allow_html=True)
        historico_para_evolucao = historico3
    divisor()

    _render_multiplos_atuais_empresa(fundamentos, fmt)
    divisor()
    _render_evolucao_operacional_empresa(fundamentos, historico_para_evolucao)
    divisor()
    _render_perspectivas_riscos_empresa(historico_para_evolucao, catalisadores, riscos, cobertura)
    divisor()
    _render_premissas_comite_empresa(ticker)

    st.caption(
        "Histórico real (CVM/ITR) e evolução derivada só dos dados já coletados - nunca uma recomendação de "
        "compra/venda nem preço-alvo do Pregão. Catalisadores, riscos e cenários reaproveitam exatamente as "
        "mesmas funções da Conclusão de Investimento (mais abaixo nesta página), só com uma janela trimestral "
        "maior; sem evidência suficiente, a resposta diz isso explicitamente, nunca estima."
    )


def render_equity_research_executivo(ticker: str, prefs: dict):
    """ANÁLISES › Empresas: síntese executiva de equity research pro
    ticker selecionado - agrega data/market_researcher.py:analise_ticker
    (fundamentos + catalisadores + mudança de tese/CVM + risco de
    indicador + cobertura de research entre casas), sem nenhuma consulta
    nova (tudo já calculado por RADAR/Market Makers/Market Researcher).
    Cada bloco mostra o que existe e diz explicitamente o que não existe
    - nunca inventa recomendação, preço-alvo ou conclusão do Pregão;
    preço-alvo/recomendação exibidos são sempre da casa de research que
    publicou (ESTIMATIVA DE TERCEIRO), nunca um cálculo próprio."""
    fmt = prefs["formato_numerico"]
    try:
        analise = _analise_ticker_cacheada(ticker)
    except Exception:
        st.warning(f"Análise executiva de {ticker} indisponível agora (fonte não respondeu).")
        return

    fundamentos = analise.get("fundamentos")
    catalisadores = analise.get("catalisadores")
    mudancas = analise.get("mudancas_tese")
    riscos = analise.get("riscos_indicadores")
    cobertura = analise.get("cobertura_research")
    indisponiveis = analise.get("fontes_indisponiveis") or []

    with st.container(border=True):
        st.markdown('<div class="painel-titulo">EQUITY RESEARCH — SÍNTESE EXECUTIVA</div>', unsafe_allow_html=True)
        st.markdown(
            f"<div class='cinza' style='font-size:0.78rem;'>{ticker}: "
            f"{len(catalisadores) if catalisadores else 0} catalisador(es) nos próximos 60 dias · "
            f"{len(mudancas) if mudancas else 0} mudança(s) de tese/CVM recente(s) · "
            f"{len(riscos) if riscos else 0} alerta(s) de risco nos indicadores · "
            f"{len((cobertura or {}).get('cobertura') or [])} casa(s) de research com cobertura recente.</div>",
            unsafe_allow_html=True,
        )
        if indisponiveis:
            st.caption(f"Indisponível nesta execução: {', '.join(indisponiveis)}.")

        subtitulo("Momento da empresa")
        if fundamentos is None:
            st.caption("Fundamentos indisponíveis agora (fonte não respondeu).")
        else:
            blocos_ind = [
                ("P/L", _celula(fundamentos.get("pl"), lambda v: config.formatar_multiplo(v, 2, fmt))),
                ("P/VP", _celula(fundamentos.get("pvp"), lambda v: config.formatar_multiplo(v, 2, fmt))),
                ("ROE", _celula(fundamentos.get("roe"), lambda v: config.formatar_numero(v, 2, fmt) + "%")),
                ("DÍV/EBITDA", _celula(fundamentos.get("divida_liquida_ebitda"),
                                       lambda v: config.formatar_numero(v, 1, fmt) + "x")),
            ]
            st.markdown(
                "<div style='display:flex; flex-wrap:wrap; gap:1.4rem; margin:0.3rem 0 0.5rem 0;'>" + "".join(
                    f"<div><div class='cinza' style='font-size:0.6rem; letter-spacing:0.04em;'>{rot}</div>"
                    f"<div class='neutro' style='font-size:0.92rem; font-weight:700; margin-top:0.1rem;'>{val}</div></div>"
                    for rot, val in blocos_ind
                ) + "</div>",
                unsafe_allow_html=True,
            )
            for alerta in fundamentos.get("alerta_qualidade") or []:
                st.warning(alerta)
            if st.button("Comparar com o setor ↗", key=f"empresa_comp_setor_{ticker}",
                          help="P/L, P/VP e dividend yield mediano dos outros papéis do mesmo setor "
                               "(RADAR/data/radar.py:comparaveis_setor) - consulta ao vivo sob demanda."):
                _dialog_comparativo_setor_empresa(ticker, prefs)

        subtitulo("Catalisadores")
        if catalisadores is None:
            st.caption("Catalisadores indisponíveis agora.")
        elif not catalisadores:
            st.caption("Nenhum catalisador (resultado/proventos) identificado nos próximos 60 dias.")
        else:
            lista_compacta(
                f"{c['categoria']} em {c['data'].strftime('%d/%m/%Y')} ({'confirmado' if c.get('confirmado') else 'estimado/prazo regulatório'})"
                for c in catalisadores
            )

        subtitulo("Mudanças de tese e CVM")
        if mudancas is None:
            st.caption("Mudanças de tese indisponíveis agora.")
        elif not mudancas:
            st.caption("Nenhuma mudança de tese/CVM verificada recentemente.")
        else:
            def _linha_mudanca(m):
                if m.get("fonte_url"):
                    fonte = f" — <a href='{html.escape(m['fonte_url'], quote=True)}' target='_blank' style='color:var(--cinza);'>{html.escape(m.get('fonte_label') or 'fonte')}</a>"
                elif m.get("fonte_label"):
                    fonte = f" — {html.escape(m['fonte_label'])}"
                else:
                    fonte = ""
                return f"{m['data_evento'].strftime('%d/%m/%Y')}: {html.escape(m['descricao'])}{fonte}"
            lista_compacta(_linha_mudanca(m) for m in mudancas)

        subtitulo("Research das casas")
        # cobertura["cobertura"] é None quando o PRÓPRIO banco de research
        # está indisponível (ver data/market_researcher.py:cobertura_cruzada_casas)
        # - distinto de [] (banco respondeu, nenhuma casa publicou). Bug
        # real encontrado validando com WEGE3/PETR4 (23/10/2026, Fase 2):
        # a versão anterior tratava os dois como "nenhuma casa publicou",
        # escondendo que a fonte nem respondeu.
        if cobertura is None or cobertura.get("cobertura") is None:
            st.caption("Cobertura de research indisponível agora (banco fora do ar).")
        else:
            itens_cobertura = cobertura.get("cobertura") or []
            if not itens_cobertura:
                st.caption("Nenhuma casa monitorada publicou research recente sobre este ativo.")
            else:
                def _linha_cobertura(item):
                    rec = f" · {html.escape(item['recomendacao'])}" if item.get("recomendacao") else ""
                    return (
                        f"<b>{html.escape(item['casa'])}</b> ({str(item['data'])[:10]}){rec}: "
                        f"<a href='{html.escape(item['link'], quote=True)}' target='_blank' style='color:var(--ciano);'>"
                        f"{html.escape(item.get('titulo') or 'ver relatório')}</a>"
                    )
                lista_compacta(_linha_cobertura(item) for item in itens_cobertura)
            if cobertura.get("sem_cobertura"):
                st.caption(f"Sem cobertura recente: {', '.join(cobertura['sem_cobertura'])}.")
            if cobertura.get("divergencia"):
                por_casa = ", ".join(f"{k}: {v}" for k, v in cobertura["divergencia"]["por_casa"].items())
                st.warning(f"Recomendação diverge entre casas — {por_casa}.")

        st.caption(
            "Síntese objetiva a partir de dados já verificados (RADAR/Market Makers/Market Researcher) — "
            "nunca uma recomendação ou preço-alvo do Pregão. Preço-alvo/recomendação de casas de research são "
            "sempre ESTIMATIVA DE TERCEIRO, nunca um cálculo ou opinião própria do Pregão."
        )

        if st.button(
            "Histórico, evolução e perspectivas (3 anos) ↗", key=f"empresa_historico_3anos_{ticker}",
            help="Receita/EBITDA/margens/lucro líquido/dívida líquida/ROIC/fluxo de caixa (CVM, até 12 "
                 "trimestres) + evolução operacional, cenários, riscos e premissas atualizadas pelo Comitê — "
                 "consulta sob demanda (pode levar alguns segundos).",
        ):
            _dialog_historico_evolucao_empresa(ticker, prefs, analise)


# ============================================================
# CONCLUSÃO DE INVESTIMENTO (2026-10-23, reformulada em 14 seções 2026-10-30)
#
# Complemento de render_equity_research_executivo (acima): aquele painel
# já mostra momento/catalisadores/mudanças/research das casas - aqui
# sintetiza isso numa conclusão fundamentalista completa (resumo
# executivo, qualidade do negócio, crescimento/rentabilidade, estrutura
# de capital, geração de caixa, tese positiva/negativa, valuation,
# catalisadores, riscos/invalidação, consenso de research, cenários,
# confiança e lacunas). _montar_conclusao é função pura (sem Streamlit,
# sem IA): cada resposta cita só o que já está em `analise` (mesmo dict
# de analise_ticker, via _analise_ticker_cacheada - zero consulta nova)
# ou declara "dado insuficiente" explícito. Nunca emite recomendação de
# compra/venda - esse conceito não existe no retorno da função.
#
# Lacunas estruturais (ROIC, dívida líquida histórica, fluxo de caixa
# operacional/livre/CAPEX/dividendos históricos, EV/EBIT, DCF, série
# histórica internacional) são registradas UMA VEZ em `_TEXTOS_LACUNA` e
# só citadas por nome nas seções analíticas (nunca repetidas por
# extenso) - o texto completo mora só na seção 14 (Lacunas de
# informação), pedido explícito de não duplicar lacuna em várias seções.
# ============================================================

_ROTULO_TENDENCIA = {
    "RECUPERACAO": "recuperação", "DETERIORACAO": "deterioração", "ESTABILIDADE": "estabilidade",
}

_TEXTOS_LACUNA = {
    "roic": "ROIC: não disponível nesta checagem para este ticker - exige alíquota efetiva real (imposto "
            "de renda/CSLL isolado do trimestre) e balanço patrimonial (patrimônio líquido/dívida/caixa) "
            "simultaneamente; quando algum desses não é reportado isoladamente pela empresa, não "
            "aproximamos com alíquota-padrão nem com valor de outro período.",
    "divida_historica": "Dívida líquida em série histórica: balanço patrimonial (CVM) indisponível para "
            "este ticker nos trimestres verificados nesta checagem.",
    "geracao_caixa": "Fluxo de caixa operacional, CAPEX, fluxo de caixa livre e/ou dividendos pagos "
            "(acumulados no ano, CVM): um ou mais desses itens não foi identificado no Fluxo de Caixa "
            "desta empresa nos trimestres verificados - CAPEX/dividendos são identificados por "
            "palavra-chave na demonstração; quando a empresa não usa um rótulo reconhecido, o campo "
            "fica indisponível em vez de aproximado.",
    "ev_ebit": "EV/EBIT: EBIT trimestral isolado da CVM não cobre o 4º trimestre e não há EBIT anual "
            "consolidado ponto a ponto integrado nesta versão - aproximar via margem operacional "
            "seria estimativa, não dado reportado, por isso não foi calculado.",
    "dcf": "Valuation por fluxo de caixa descontado (DCF): bloqueado por falta de fluxo de caixa livre "
            "ANUAL (ponto atual do yfinance, TTM) para este ticker - o acumulado no ano (YTD) da CVM "
            "(ver Geração de caixa, acima) nunca chega ao 4º trimestre nesta integração (mesmo motivo "
            "do EV/EBIT, abaixo), então é sempre 3/6/9 meses e não serve de base anual sem fabricar uma "
            "anualização; por isso não alimenta o DCF. Quando o ponto do yfinance existe, o DCF ainda "
            "depende de você informar taxa de crescimento e taxa de desconto no painel (nunca um "
            "padrão interno).",
    "historico_internacional": "Série histórica trimestral para empresas internacionais: calendário "
            "fiscal não é detectado automaticamente nesta versão - só empresas brasileiras (CVM) têm "
            "série histórica confiável hoje.",
}

_MOTIVO_FONTE_INDISPONIVEL = {
    "fundamentos": "Fundamentos (cotação/múltiplos) indisponíveis nesta checagem (fonte não respondeu).",
    "contexto_mercado": "Catalisadores/mudanças de tese/riscos de indicador indisponíveis nesta checagem.",
    "cobertura_research": "Cobertura de research entre casas indisponível nesta checagem (banco fora do ar).",
    "historico_fundamentos": "Histórico trimestral de fundamentos indisponível nesta checagem.",
    "comparativo_setorial": "Comparativo setorial de múltiplos indisponível nesta checagem.",
}


def _secao_qualidade_negocio(historico: dict, lacunas_ativas: set) -> dict:
    if not (historico or {}).get("disponivel"):
        motivo = (historico or {}).get("motivo", "histórico trimestral indisponível nesta checagem.")
        if "internacional" in motivo or "calendário fiscal" in motivo:
            lacunas_ativas.add("historico_internacional")
        return {"pergunta": "Qualidade do negócio",
                "resposta": f"Dado insuficiente: {motivo}", "tipo_evidencia": TIPO_INSUFICIENTE}
    margem = historico.get("margem_bruta_pct", {})
    receita = historico.get("receita_liquida", {})
    tend_margem, tend_receita = margem.get("tendencia"), receita.get("tendencia")
    partes = []
    if tend_margem:
        partes.append(f"margem bruta em {_ROTULO_TENDENCIA[tend_margem]}")
    if tend_receita:
        partes.append(f"receita líquida em {_ROTULO_TENDENCIA[tend_receita]} (YoY)")
    periodos = f"{historico['periodos'][0]} a {historico['periodos'][-1]}"
    if partes:
        resposta = (f"{'; '.join(partes).capitalize()} nos trimestres observados ({periodos}, fonte "
                    "CVM - ITR, DRE consolidada).")
        tipo = TIPO_CALCULO
    else:
        resposta = (f"Trimestres disponíveis ({periodos}) insuficientes para apontar tendência (menos "
                    "de 2 pontos válidos de margem bruta ou receita).")
        tipo = TIPO_INSUFICIENTE
    return {"pergunta": "Qualidade do negócio", "resposta": resposta, "tipo_evidencia": tipo}


def _ultimo_bfc(historico: dict) -> dict:
    """balanco_fluxo_caixa da nota mais recente da série, ou {} se a
    série não está disponível - helper pra não repetir esse acesso
    aninhado nas 3 seções que usam esse bloco."""
    if not (historico or {}).get("disponivel"):
        return {}
    return (historico.get("ultima_nota") or {}).get("balanco_fluxo_caixa") or {}


def _secao_crescimento_rentabilidade(fundamentos: dict, historico: dict, lacunas_ativas: set) -> dict:
    partes = []
    tem_calculo = False  # qualquer tendência/ROIC é derivado (CÁLCULO), não FATO bruto
    if (historico or {}).get("disponivel"):
        lucro_t = historico.get("lucro_liquido_consolidado", {}).get("tendencia")
        ebit_t = historico.get("ebit", {}).get("tendencia")
        if lucro_t:
            partes.append(f"lucro líquido em {_ROTULO_TENDENCIA[lucro_t]} (YoY)")
            tem_calculo = True
        if ebit_t:
            partes.append(f"EBIT em {_ROTULO_TENDENCIA[ebit_t]} (YoY)")
            tem_calculo = True
    roe = (fundamentos or {}).get("roe")
    if roe is not None:
        partes.append(f"ROE atual (ponto, yfinance): {roe:.1f}%")

    bfc = _ultimo_bfc(historico)
    roic = bfc.get("roic_pct")
    roic_tendencia = (historico or {}).get("roic_pct", {}).get("tendencia")
    if roic is not None:
        aliquota = bfc.get("aliquota_efetiva_pct")
        texto_roic = f"ROIC do trimestre mais recente (cálculo interno, não anualizado): {roic:.1f}%"
        if aliquota is not None:
            texto_roic += f" (alíquota efetiva real {aliquota:.1f}%)"
        if roic_tendencia:
            texto_roic += f" - {_ROTULO_TENDENCIA[roic_tendencia]} nos trimestres observados"
        partes.append(texto_roic)
        tem_calculo = True
    else:
        lacunas_ativas.add("roic")

    if partes:
        resposta = "; ".join(partes) + "."
        # qualquer tendência/ROIC no texto é CÁLCULO INTERNO (derivado);
        # resposta mista (ex: tendência + ROE bruto) nunca é rotulada
        # FATO puro - só quando o ÚNICO conteúdo é um valor reportado
        # cru (ROE sem nenhuma tendência/ROIC) o rótulo é FATO.
        tipo = TIPO_CALCULO if tem_calculo else TIPO_FATO
    else:
        resposta = "Dado insuficiente: sem histórico de lucro/EBIT, ROE nem ROIC disponíveis agora (ver Lacunas)."
        tipo = TIPO_INSUFICIENTE
    return {"pergunta": "Crescimento e rentabilidade", "resposta": resposta, "tipo_evidencia": tipo}


def _secao_estrutura_capital(fundamentos: dict, historico: dict, lacunas_ativas: set) -> dict:
    dl_ebitda = (fundamentos or {}).get("divida_liquida_ebitda")
    partes = []
    tipo = TIPO_INSUFICIENTE
    if dl_ebitda is not None:
        leitura = "elevada" if dl_ebitda > 4 else ("moderada" if dl_ebitda > 2 else "baixa")
        partes.append(f"Dívida líquida/EBITDA atual (ponto, yfinance): {dl_ebitda:.1f}x ({leitura})")
        tipo = TIPO_FATO

    bfc = _ultimo_bfc(historico)
    dl_atual = bfc.get("divida_liquida_atual")
    dl_tendencia = (historico or {}).get("divida_liquida", {}).get("tendencia")
    if dl_atual is not None:
        texto_dl = f"dívida líquida (CVM, fim do trimestre mais recente): {_fmt_reais(dl_atual, 'BR')}"
        if dl_tendencia:
            texto_dl += f" - {_ROTULO_TENDENCIA[dl_tendencia]} na série observada (YoY)"
        partes.append(texto_dl)
        tipo = TIPO_CALCULO
    else:
        lacunas_ativas.add("divida_historica")

    if not partes:
        return {"pergunta": "Estrutura de capital",
                "resposta": "Dado insuficiente: dívida líquida (ponto ou série histórica) indisponível agora (ver Lacunas).",
                "tipo_evidencia": TIPO_INSUFICIENTE}
    return {"pergunta": "Estrutura de capital", "resposta": "; ".join(partes) + ".", "tipo_evidencia": tipo}


def _secao_geracao_caixa(fundamentos: dict, historico: dict, lacunas_ativas: set) -> dict:
    fcf_ponto = (fundamentos or {}).get("fluxo_caixa_livre")
    partes = []
    if fcf_ponto is not None:
        partes.append(f"fluxo de caixa livre atual (ponto, yfinance): {_fmt_reais(fcf_ponto, 'BR')}")

    bfc = _ultimo_bfc(historico)
    fco, capex, fcf_ytd, dividendos = (bfc.get("fco_ytd"), bfc.get("capex_ytd"),
                                        bfc.get("fcf_ytd"), bfc.get("dividendos_pagos_ytd"))
    algum_ytd = any(v is not None for v in (fco, capex, fcf_ytd, dividendos))
    if algum_ytd:
        sub_partes = []
        if fco is not None:
            t = (historico or {}).get("fco_ytd", {}).get("tendencia")
            sub_partes.append(f"FCO {_fmt_reais(fco, 'BR')}" + (f" ({_ROTULO_TENDENCIA[t]} YoY)" if t else ""))
        if capex is not None:
            t = (historico or {}).get("capex_ytd", {}).get("tendencia")
            sub_partes.append(f"CAPEX {_fmt_reais(capex, 'BR')}" + (f" ({_ROTULO_TENDENCIA[t]} YoY)" if t else ""))
        if fcf_ytd is not None:
            t = (historico or {}).get("fcf_ytd", {}).get("tendencia")
            sub_partes.append(f"FCF {_fmt_reais(fcf_ytd, 'BR')}" + (f" ({_ROTULO_TENDENCIA[t]} YoY)" if t else ""))
        if dividendos is not None:
            t = (historico or {}).get("dividendos_pagos_ytd", {}).get("tendencia")
            sub_partes.append(f"dividendos pagos {_fmt_reais(dividendos, 'BR')}" + (f" ({_ROTULO_TENDENCIA[t]} YoY)" if t else ""))
        partes.append("acumulado no ano até o trimestre mais recente (CVM, fonte: Demonstração de Fluxo de "
                       "Caixa): " + ", ".join(sub_partes))
    if any(v is None for v in (fco, capex, fcf_ytd, dividendos)):
        lacunas_ativas.add("geracao_caixa")

    if not partes:
        return {"pergunta": "Geração de caixa",
                "resposta": "Dado insuficiente: nenhuma fonte de fluxo de caixa disponível agora (ver Lacunas).",
                "tipo_evidencia": TIPO_INSUFICIENTE}
    tipo = TIPO_CALCULO if algum_ytd else TIPO_FATO
    return {"pergunta": "Geração de caixa", "resposta": "; ".join(partes) + ".", "tipo_evidencia": tipo}


def _secao_tese_positiva(cobertura_lista: list) -> dict:
    """Só recomendação ESTRUTURADA de casa de research sustenta uma
    leitura positiva aqui - um catalisador futuro (resultado/proventos
    agendado) é FATO neutro de calendário, nunca um argumento bullish
    por si só (ver seção "Catalisadores", que já lista isso separado;
    regra explícita do pedido: não classificar evento futuro como
    argumento positivo automaticamente)."""
    recomendacoes = [c for c in (cobertura_lista or []) if c.get("recomendacao")]
    if not recomendacoes:
        return {"pergunta": "Tese positiva",
                "resposta": "Dado insuficiente: nenhuma recomendação estruturada identificada nas fontes "
                            "monitoradas (ver Catalisadores pros eventos futuros já agendados, que não são "
                            "argumento positivo por si só).",
                "tipo_evidencia": TIPO_INSUFICIENTE}
    partes = [f"{r['casa']}: {r['recomendacao']} ({str(r['data'])[:10]})" for r in recomendacoes]
    return {"pergunta": "Tese positiva", "resposta": "; ".join(partes) + ".", "tipo_evidencia": TIPO_FATO}


def _secao_tese_negativa(fundamentos: dict, divergencia, sem_cobertura: list) -> dict:
    contrarios = list((fundamentos or {}).get("alerta_qualidade") or [])
    if divergencia:
        contrarios.append(divergencia["descricao"])
    if sem_cobertura:
        contrarios.append(f"sem cobertura recente de: {', '.join(sem_cobertura)}")
    if not contrarios:
        return {"pergunta": "Tese negativa",
                "resposta": "Nenhum alerta de qualidade nos indicadores monitorados (P/L, margem, "
                            "dívida/EBITDA) nem divergência de recomendação entre casas.",
                "tipo_evidencia": TIPO_CALCULO if fundamentos else TIPO_INSUFICIENTE}
    return {"pergunta": "Tese negativa", "resposta": "; ".join(contrarios) + ".",
            "tipo_evidencia": TIPO_CALCULO if fundamentos else TIPO_INSUFICIENTE}


def _fcf_para_dcf(fundamentos: dict | None, historico: dict | None) -> tuple:
    """(valor, rotulo_fonte) do FCF a usar no DCF - SÓ o ponto atual do
    yfinance (TTM, qualquer mercado): calcular_dcf exige um `fcf_base`
    JÁ ANUAL ("não anualizar novamente", ver data/coordenador_central/
    dcf.py), e o acumulado no ano (YTD) da CVM nesta integração NUNCA
    chega ao 4º trimestre (ver cvm_dre.py - Q4 exigiria subtrair o
    acumulado anual da DFP pelo YTD do 3º trimestre, fora do escopo
    desta versão; mesmo motivo já documentado em
    _TEXTOS_LACUNA['ev_ebit']) - ou seja, o YTD disponível aqui é sempre
    3, 6 ou 9 meses, nunca o ano completo.

    BUG REAL CORRIGIDO (2026-11-23, auditoria Fase 3 Valuation): até
    esta correção, este helper devolvia o FCF YTD da CVM como fallback e
    ele era usado DIRETO como `fcf_base` (ver controle_dcf_inline) -
    tratado como se já fosse anual, sem nenhuma anualização. Como o DCF
    escala linearmente com `fcf_base`, isso subavaliava o preço-alvo
    sempre que só o YTD estava disponível (medido: FCF anual real
    R$1.000.000.000 -> preço-alvo R$119,42; o mesmo cálculo com
    R$500.000.000, equivalente a um YTD de 2º trimestre/metade do ano,
    usado no lugar do anual -> R$54,71, menos da metade, só pela base
    errada - ver tests/test_analises_conclusao_investimento_ui.py).
    Anualizar via multiplicação (x4, x2, x4/3) seria estimativa não
    reportada pela fonte - mesma razão pela qual o projeto já evita isso
    pro ROIC (não anualizado, documentado) e pro EV/EBIT (lacuna
    explícita); por isso o YTD da CVM não alimenta mais o DCF - o motor
    bloqueia (lacuna 'dcf') em vez de usar uma base de tempo incompatível
    com a premissa de FCF anual."""
    fcf_ponto = (fundamentos or {}).get("fluxo_caixa_livre")
    if fcf_ponto is not None:
        return fcf_ponto, "fluxo de caixa livre atual (yfinance, TTM)"
    return None, None


def _secao_valuation(fundamentos: dict, historico: dict, setorial: dict | None, lacunas_ativas: set) -> dict:
    lacunas_ativas.add("ev_ebit")
    fcf_dcf, _ = _fcf_para_dcf(fundamentos, historico)
    if fcf_dcf is None:
        lacunas_ativas.add("dcf")
    if not fundamentos or fundamentos.get("preco") is None:
        return {"pergunta": "Valuation",
                "resposta": "Dado insuficiente: sem cotação ou múltiplos disponíveis agora (ver Lacunas).",
                "tipo_evidencia": TIPO_INSUFICIENTE}

    pl, pvp, dy = fundamentos.get("pl"), fundamentos.get("pvp"), fundamentos.get("dividend_yield")
    ev_ebitda = fundamentos.get("ev_ebitda")
    partes = []
    if pl is not None:
        partes.append(f"P/L {pl:.1f}x")
    if pvp is not None:
        partes.append(f"P/VP {pvp:.2f}x")
    if dy is not None:
        partes.append(f"dividend yield {dy:.1f}%")
    if ev_ebitda is not None:
        partes.append(f"EV/EBITDA {ev_ebitda:.1f}x (cálculo interno)")
    texto_multiplos = ", ".join(partes) if partes else (
        "sem múltiplos comparáveis (lucro/patrimônio/EBITDA negativo ou indisponível)"
    )

    texto_setorial = ""
    if setorial and not setorial.get("insuficiente"):
        comp = []
        if setorial.get("pl_mediana") is not None and pl is not None:
            comp.append(f"P/L setor {setorial['pl_mediana']:.1f}x ({setorial['pl_mediana_n']} pares)")
        if setorial.get("pvp_mediana") is not None and pvp is not None:
            comp.append(f"P/VP setor {setorial['pvp_mediana']:.2f}x ({setorial['pvp_mediana_n']} pares)")
        if setorial.get("dy_mediana") is not None and dy is not None:
            comp.append(f"DY setor {setorial['dy_mediana']:.1f}% ({setorial['dy_mediana_n']} pares)")
        if comp:
            texto_setorial = f" Mediana do setor ({setorial.get('setor')}): {', '.join(comp)}."
    elif setorial and setorial.get("insuficiente"):
        texto_setorial = f" Comparação setorial indisponível ({setorial.get('motivo', 'sem pares suficientes')})."

    desatualizado = " Múltiplos desatualizados (mais de 24h sem coleta nova)." if fundamentos.get("desatualizado") else ""
    if fcf_dcf is not None:
        texto_dcf = (" DCF: fluxo de caixa livre disponível - informe taxa de crescimento e taxa "
                     "de desconto no painel abaixo para calcular (nenhuma das duas é assumida por padrão).")
    else:
        texto_dcf = " Valuation por fluxo de caixa descontado (DCF) não calculado nesta checagem (ver Lacunas)."
    resposta = (f"Múltiplos reportados agora: {texto_multiplos}.{texto_setorial}{desatualizado} EV/EBIT não "
                f"calculado nesta checagem (ver Lacunas).{texto_dcf}")
    tipo = TIPO_CALCULO if ev_ebitda is not None else (TIPO_FATO if partes else TIPO_INSUFICIENTE)
    return {"pergunta": "Valuation", "resposta": resposta, "tipo_evidencia": tipo}


def _secao_catalisadores(catalisadores) -> dict:
    if catalisadores is None:
        return {"pergunta": "Catalisadores",
                "resposta": "Dado insuficiente: fonte de catalisadores indisponível nesta checagem.",
                "tipo_evidencia": TIPO_INSUFICIENTE}
    proximos = sorted([c for c in catalisadores if c["data"] >= date.today()], key=lambda c: c["data"])
    if not proximos:
        return {"pergunta": "Catalisadores",
                "resposta": "Nenhum catalisador (resultado corporativo/proventos) identificado nos "
                            "próximos 60 dias nas fontes monitoradas.",
                "tipo_evidencia": TIPO_FATO}
    partes = [f"{c['categoria']} em {c['data'].strftime('%d/%m/%Y')} "
              f"({'confirmado' if c.get('confirmado') else 'estimado/prazo regulatório'})" for c in proximos]
    tipo = TIPO_FATO if any(c.get("confirmado") for c in proximos) else TIPO_ESTIMATIVA_TERCEIRO
    return {"pergunta": "Catalisadores", "resposta": "; ".join(partes) + ".", "tipo_evidencia": tipo}


def _secao_riscos_invalidacao(riscos, tese: dict | None) -> dict:
    riscos_tese_usuario = (tese or {}).get("riscos") or []
    invalidadores = list(riscos or []) + list(riscos_tese_usuario)
    if not invalidadores:
        return {"pergunta": "Riscos e invalidação da tese",
                "resposta": "Dado insuficiente: nenhum risco estrutural identificado nos indicadores "
                            "monitorados; registre riscos específicos em RESEARCH › Minha Tese.",
                "tipo_evidencia": TIPO_INSUFICIENTE}
    origem = " (inclui riscos registrados na sua Tese própria)" if riscos_tese_usuario else ""
    return {"pergunta": "Riscos e invalidação da tese", "resposta": "; ".join(invalidadores) + f".{origem}",
            "tipo_evidencia": TIPO_CALCULO if riscos else TIPO_HIPOTESE}


def _secao_consenso_research(cobertura: dict | None) -> dict:
    consenso = consenso_research(cobertura)
    if not consenso.get("disponivel"):
        return {"pergunta": "Consenso de Research",
                "resposta": f"Dado insuficiente: {consenso.get('motivo')}", "tipo_evidencia": TIPO_INSUFICIENTE}
    itens = consenso["itens"]
    if not itens and not consenso["casas_sem_cobertura"]:
        return {"pergunta": "Consenso de Research",
                "resposta": "Nenhuma casa de research monitorada está cadastrada.", "tipo_evidencia": TIPO_INSUFICIENTE}
    partes = [f"{i['casa']}: {i.get('recomendacao') or 'sem recomendação estruturada'} "
              f"({str(i['data'])[:10]})" for i in itens]
    resumo = (f"{consenso['n_casas_cobrindo']} casa(s) com cobertura recente, "
              f"{consenso['n_casas_sem_cobertura']} sem cobertura ({', '.join(consenso['casas_sem_cobertura']) or '—'}). "
              "Ausência de cobertura não é lida como sinal positivo ou negativo.")
    texto = ("; ".join(partes) + f". {resumo}") if partes else resumo
    if consenso["divergencia"]:
        texto += f" {consenso['divergencia']['descricao']}"
    return {"pergunta": "Consenso de Research", "resposta": texto,
            "tipo_evidencia": TIPO_ESTIMATIVA_TERCEIRO if itens else TIPO_FATO}


def _montar_cenarios(historico: dict | None, catalisadores, riscos, cobertura: dict | None) -> dict:
    """3 leituras qualitativas (nunca preço-alvo nem probabilidade),
    combinando só o que já foi calculado nas seções acima: tendência de
    fundamentos (histórico real), catalisadores futuros confirmados,
    riscos/divergência já identificados. HIPÓTESE DO ANALISTA (do
    Pregão) - exercício de leitura de cenário, nunca previsão."""
    tendencias = []
    if (historico or {}).get("disponivel"):
        for rotulo, chave in (("receita líquida", "receita_liquida"), ("EBIT", "ebit"),
                               ("lucro líquido", "lucro_liquido_consolidado")):
            t = historico.get(chave, {}).get("tendencia")
            if t:
                tendencias.append((rotulo, t))
    confirmados = [c for c in (catalisadores or []) if c.get("confirmado") and c["data"] >= date.today()]
    n_riscos = len(riscos or [])
    divergencia = (cobertura or {}).get("divergencia")

    if not (tendencias or confirmados or n_riscos or divergencia):
        return {"pergunta": "Cenários (otimista, base e pessimista)",
                "resposta": "Dado insuficiente pros 3 cenários: nenhuma tendência histórica de "
                            "fundamentos, catalisador confirmado ou risco identificado para compor uma "
                            "leitura qualitativa (otimista, base ou pessimista) nesta checagem.",
                "tipo_evidencia": TIPO_INSUFICIENTE}

    recuperacao = [r for r, t in tendencias if t == "RECUPERACAO"]
    deterioracao = [r for r, t in tendencias if t == "DETERIORACAO"]
    estaveis = [r for r, t in tendencias if t == "ESTABILIDADE"]

    qualificadas = [f"{r} estável" for r in estaveis] + [f"{r} em recuperação" for r in recuperacao] + \
                   [f"{r} em deterioração" for r in deterioracao]
    base = "; ".join(qualificadas) or "sem tendência clara nos fundamentos disponíveis"
    if confirmados:
        base += f"; {len(confirmados)} catalisador(es) confirmado(s) nos próximos 60 dias"

    if recuperacao:
        otimista = f"se {', '.join(recuperacao)} continuar(em) em recuperação"
    else:
        otimista = "se a tendência atual de fundamentos se mantiver ou melhorar"
    if confirmados:
        otimista += (f" e os catalisadores confirmados ({', '.join(c['categoria'] for c in confirmados[:2])}) "
                      "se concretizarem favoravelmente")

    if deterioracao:
        pessimista = f"se {', '.join(deterioracao)} continuar(em) em deterioração"
    else:
        pessimista = "se a tendência de fundamentos piorar"
    pessimista += (f", considerando {n_riscos} risco(s) de indicador já identificado(s)" if n_riscos
                   else ", sem nenhum risco de indicador identificado ainda")
    if divergencia:
        pessimista += "; recomendação já diverge entre casas de research, reforçando a incerteza"

    resposta = (f"OTIMISTA: {otimista.capitalize()}. BASE: cenário apoiado em {base}. "
                f"PESSIMISTA: {pessimista.capitalize()}.")
    return {"pergunta": "Cenários (otimista, base e pessimista)", "resposta": resposta,
            "tipo_evidencia": TIPO_HIPOTESE}


# ============================================================
# CONFIANÇA DA ANÁLISE - metodologia v2 (2026-11-02, Fase 1 da
# reformulação de ANÁLISES - correção de causa raiz, não cosmética).
#
# BUG REAL CORRIGIDO (caso BEEF3/Minerva S.A., diagnosticado antes desta
# versão): a v1 fazia média ARITMÉTICA SIMPLES do peso de evidência das
# 11 seções analíticas abaixo, todas com peso IGUAL entre si. A DRE
# oficial da CVM é insumo EXCLUSIVO de "Qualidade do negócio" - se ela
# falha, só essa seção virava DADO_INSUFICIENTE (peso 0). A seção
# vizinha "Crescimento e rentabilidade" também recebe a DRE, mas tem
# FALLBACK pro ROE do yfinance (que não depende de CNPJ/CVM nenhum) -
# com esse fallback disponível, ela continuava CALCULO_INTERNO mesmo
# com a DRE 100% indisponível. Resultado: um ticker com a demonstração
# financeira oficial completamente indisponível podia chegar a 70-80/100
# (ALTA), porque a média simples deixava as outras ~9 seções comuns
# COMPENSAREM matematicamente a perda de 1 seção crítica - a fórmula não
# distinguia "faltou uma seção crítica" de "faltou uma seção qualquer".
#
# v2 tem DUAS mudanças independentes (zero chamada de IA - cálculo
# determinístico sobre dado já estruturado, mesmo princípio do resto do
# projeto):
#
# 1. PESO DIFERENCIADO POR CRITICIDADE DA SEÇÃO (_PESO_CONFIANCA_POR_SECAO
#    abaixo) - seções que dependem da demonstração financeira oficial
#    (Qualidade do negócio, Crescimento e rentabilidade) ou que carregam
#    o núcleo da decisão de investimento (Estrutura de capital, Geração
#    de caixa, Valuation) pesam MAIS que seções acessórias (Catalisadores
#    e Cenários - calendário/síntese qualitativa, nunca fundamento). Essa
#    mudança sozinha JÁ reduz o score quando uma seção crítica falha, mas
#    sozinha NÃO basta - outras seções fortes ainda podem empurrar o
#    score ponderado de volta pra cima de 70 (ver teste de regressão do
#    BEEF3, que prova isso: o score ponderado bruto do cenário simulado
#    ainda fecha >=70). Por isso a regra 2, independente:
#
# 2. PISO EXPLÍCITO (CAP), NÃO COMPENSÁVEL: se a demonstração financeira
#    oficial está indisponível (fundamentos_historicos.disponivel=False -
#    não "uma seção qualquer", especificamente a DRE/CVM), o nível NUNCA
#    pode ser classificado como ALTA, mesmo que o score ponderado dê
#    90/100. Implementado como regra explícita (if/then) DEPOIS do
#    cálculo do score - nunca como mais um peso dentro da média, que
#    outras seções poderiam compensar. É precisamente o que faltava pro
#    bug do BEEF3 não se repetir.
#
# Fatores adicionais pedidos (cobertura/atualidade/qualidade de fonte/
# consistência entre fontes/completude histórica/qualidade do modelo/
# divergências) - nesta v2 só "atualidade" tem sinal determinístico já
# existente no projeto pra reaproveitar sem inventar nada novo:
# data/radar.py:_indicadores_desatualizados, já exposto em
# fundamentos["desatualizado"] (mesmo campo que _secao_valuation acima
# já usa pro aviso "múltiplos desatualizados"). Quando os fundamentos
# vêm do fallback/cache (>24h sem coleta nova), aplica um DESCONTO FIXO
# no score (nunca um cap - dado desatualizado é pior, não um buraco
# crítico equivalente à ausência da DRE). Os demais fatores (qualidade
# de fonte, consistência entre fontes, completude histórica, qualidade
# do modelo financeiro) não têm hoje um sinal estruturado equivalente no
# projeto pra reaproveitar sem estimar o que não existe - ficam de fora
# desta v2 como LACUNA EXPLÍCITA (documentada, não esquecida), mesmo
# princípio de honestidade do resto do projeto.
#
# Esta função NUNCA calcula nem expõe "risco da tese" (não é a mesma
# coisa que confiança da análise - ver o texto fixo acrescentado em
# bloco_confianca, abaixo em _montar_conclusao, que diferencia os dois
# conceitos explicitamente pro usuário). Risco da tese dependeria de
# valuation justo real com banda de erro (DCF completo/comparáveis) -
# isso é Fase 2 desta reformulação, ainda não implementada; nenhum
# número de risco é inventado aqui enquanto essa fonte não existir.
#
# DECISÃO DE ONDE ESTA FUNÇÃO MORA: fica em ui/analises_tab.py (não
# extraída pra um módulo data/radar_confianca.py) porque hoje só tem 1
# consumidor (_montar_conclusao, abaixo). É função PURA (zero Streamlit,
# zero I/O) de propósito, então pode ser movida verbatim pra data/ no
# futuro se outro consumidor aparecer - o Coordenador Central
# (data/coordenador_central/consolidacao.py, que já tem sua própria
# CONFIANCA_INSUFICIENTE/categoria) está deliberadamente fora do escopo
# desta fase e não foi tocado.
# ============================================================

_PESO_CONFIANCA_POR_TIPO = {
    TIPO_FATO: 1.0, TIPO_CALCULO: 0.9, TIPO_ESTIMATIVA_TERCEIRO: 0.7,
    TIPO_HIPOTESE: 0.4, TIPO_INSUFICIENTE: 0.0,
}

# Peso de CRITICIDADE por seção (independente do peso por tipo de
# evidência acima) - escala 0,5 (acessória) a 1,5 (crítica/depende da
# demonstração financeira oficial). A soma dos pesos (10,8) só serve pra
# normalizar o score final em 0-100; não tem significado isolado.
_PESO_CONFIANCA_POR_SECAO = {
    "Qualidade do negócio": 1.5,                      # só existe com a DRE oficial (CVM) - sem fallback
    "Crescimento e rentabilidade": 1.5,                # idealmente DRE; tem fallback de ROE (yfinance) - risco mitigado pelo CAP, não pelo peso
    "Estrutura de capital": 1.2,                        # risco de solvência - núcleo da decisão de investimento
    "Geração de caixa": 1.2,                            # sustentabilidade do negócio - núcleo da decisão
    "Valuation": 1.2,                                   # múltiplos/preço - núcleo da decisão
    "Riscos e invalidação da tese": 1.0,                # qualitativo, mas estrutural pra qualquer tese
    "Tese negativa": 0.8,
    "Consenso de Research": 0.8,
    "Tese positiva": 0.6,                               # sinal de sentimento de terceiros, não fundamento
    "Catalisadores": 0.5,                               # calendário - acessório
    "Cenários (otimista, base e pessimista)": 0.5,      # síntese qualitativa, já HIPOTESE por natureza
}

_PENALIDADE_DESATUALIZADO_PTS = 10  # desconto fixo (não-cap) quando fundamentos vêm do fallback/cache (>24h)


def _calcular_confianca(blocos_avaliados: list, *, historico: dict | None = None,
                         fundamentos: dict | None = None) -> dict:
    """Confiança da ANÁLISE (qualidade/cobertura dos dados usados neste
    levantamento) - NUNCA confiança da TESE nem probabilidade de a ação
    subir (ver bloco de comentários acima pra metodologia completa e
    justificativa de cada peso). Score 0-100 = média PONDERADA (peso de
    criticidade da seção × peso do tipo de evidência) das seções
    analíticas avaliadas, com desconto fixo se os fundamentos vierem de
    fallback/cache desatualizado; nível ALTA (score>=70) / MÉDIA
    (score>=40) / BAIXA. PISO EXPLÍCITO, não compensável: nível nunca é
    ALTA se a demonstração financeira oficial (historico.disponivel)
    estiver indisponível - regra aplicada DEPOIS do score, independente
    dele (ver teste de regressão do caso real BEEF3/Minerva)."""
    # Só marcar DRE como indisponível quando o pipeline BR informou isso
    # explicitamente. `historico=None` também é o estado normal para ativos
    # internacionais/BDRs nesta versão (série histórica internacional ainda
    # não integrada); ausência de série não prova falha da DRE/CVM.
    dre_indisponivel = isinstance(historico, dict) and historico.get("disponivel") is False

    if not blocos_avaliados:
        return {"nivel": "BAIXA", "score": 0, "motivo": "nenhuma seção avaliável.",
                "penalidades_aplicadas": [], "dre_indisponivel": dre_indisponivel}

    pesos_secao = [_PESO_CONFIANCA_POR_SECAO.get(b["pergunta"], 1.0) for b in blocos_avaliados]
    pesos_tipo = [_PESO_CONFIANCA_POR_TIPO.get(b["tipo_evidencia"], 0.0) for b in blocos_avaliados]
    soma_pesos_secao = sum(pesos_secao) or 1.0
    score_bruto = sum(pt * ps for pt, ps in zip(pesos_tipo, pesos_secao)) / soma_pesos_secao * 100

    penalidades: list = []
    desatualizado = bool((fundamentos or {}).get("desatualizado"))
    score_float = score_bruto
    if desatualizado:
        score_float = max(0.0, score_float - _PENALIDADE_DESATUALIZADO_PTS)
        penalidades.append(
            f"-{_PENALIDADE_DESATUALIZADO_PTS} pontos: fundamentos (múltiplos/indicadores) vieram do "
            "fallback/cache (mais de 24h sem nova coleta) - dado menos atual que o normal."
        )

    score = round(score_float)
    nivel = "ALTA" if score >= 70 else ("MÉDIA" if score >= 40 else "BAIXA")

    if dre_indisponivel and nivel == "ALTA":
        nivel = "MÉDIA"
        penalidades.append(
            "Nível travado em MÉDIA (nunca ALTA): demonstração financeira oficial (DRE/CVM) indisponível "
            "nesta checagem - nenhuma outra seção compensa a ausência desta fonte crítica."
        )

    contagem = Counter(b["tipo_evidencia"] for b in blocos_avaliados)
    _rotulos_contagem = {**{k: v[0] for k, v in _ROTULO_EVIDENCIA.items()}, TIPO_INSUFICIENTE: "DADO INSUFICIENTE"}
    detalhe = ", ".join(f"{_rotulos_contagem.get(k, k)}: {v}" for k, v in contagem.items())
    motivo = (f"{len(blocos_avaliados)} seção(ões) avaliadas - {detalhe}. Score = média ponderada (peso de "
              "criticidade da seção × peso do tipo de evidência: FATO=1,0 · CÁLCULO INTERNO=0,9 · "
              "ESTIMATIVA DE TERCEIRO=0,7 · HIPÓTESE DO ANALISTA=0,4 · DADO INSUFICIENTE=0,0) × 100.")
    if penalidades:
        motivo += " " + " ".join(penalidades)

    return {
        "nivel": nivel, "score": score, "motivo": motivo,
        "penalidades_aplicadas": penalidades, "dre_indisponivel": dre_indisponivel,
    }


def _montar_conclusao(analise: dict, tese: dict | None) -> list:
    """Lista de {pergunta, resposta, tipo_evidencia} com as 14 seções da
    Conclusão de Investimento - "dado insuficiente" é uma resposta
    honesta aqui, não um placeholder a esconder."""
    fundamentos = analise.get("fundamentos")
    catalisadores = analise.get("catalisadores")
    riscos = analise.get("riscos_indicadores")
    cobertura = analise.get("cobertura_research") or {}
    cobertura_lista = cobertura.get("cobertura")
    sem_cobertura = cobertura.get("sem_cobertura") or []
    divergencia = cobertura.get("divergencia")
    fontes_indisponiveis = analise.get("fontes_indisponiveis") or []
    historico = analise.get("fundamentos_historicos")
    setorial = analise.get("comparativo_setorial")
    proximos_cat = sorted(
        [c for c in (catalisadores or []) if c["data"] >= date.today()], key=lambda c: c["data"]
    )

    lacunas_ativas = set()

    secoes_analiticas = [
        _secao_qualidade_negocio(historico, lacunas_ativas),
        _secao_crescimento_rentabilidade(fundamentos, historico, lacunas_ativas),
        _secao_estrutura_capital(fundamentos, historico, lacunas_ativas),
        _secao_geracao_caixa(fundamentos, historico, lacunas_ativas),
        _secao_tese_positiva(cobertura_lista),
        _secao_tese_negativa(fundamentos, divergencia, sem_cobertura),
        _secao_valuation(fundamentos, historico, setorial, lacunas_ativas),
        _secao_catalisadores(catalisadores),
        _secao_riscos_invalidacao(riscos, tese),
        _secao_consenso_research(cobertura if analise.get("cobertura_research") is not None else None),
        _montar_cenarios(historico, catalisadores, riscos, cobertura),
    ]

    sinal_comite = calcular_sinal_comite(analise)
    bloco_sinal = {
        "pergunta": "Sinal do Comitê",
        "resposta": (
            f"{sinal_comite['sinal']} · score {sinal_comite['score'] if sinal_comite['score'] is not None else '—'} · "
            f"confiança {sinal_comite['confianca']}. {sinal_comite['justificativa']} "
            + ("Fatores favoráveis: " + "; ".join(sinal_comite.get("favoraveis") or []) + ". "
               if sinal_comite.get("favoraveis") else "")
            + ("Fatores contrários: " + "; ".join(sinal_comite.get("contrarios") or []) + ". "
               if sinal_comite.get("contrarios") else "")
            + sinal_comite["aviso"]
        ),
        "tipo_evidencia": TIPO_CALCULO if sinal_comite["sinal"] != "INSUFICIENTE" else TIPO_INSUFICIENTE,
    }
    confianca = _calcular_confianca(secoes_analiticas, historico=historico, fundamentos=fundamentos)
    bloco_confianca = {
        "pergunta": "Confiança da análise",
        "resposta": (f"{confianca['nivel']} ({confianca['score']}/100). {confianca['motivo']} "
                     "Esta confiança mede a QUALIDADE/COBERTURA dos dados usados nesta análise - não é a "
                     "probabilidade de a ação subir, nem o risco da tese (valuation justo com banda de "
                     "erro) - esse segundo conceito depende de uma fase futura ainda não implementada e "
                     "não é estimado aqui."),
        "tipo_evidencia": TIPO_CALCULO,
    }

    textos_lacuna = [_TEXTOS_LACUNA[k] for k in sorted(lacunas_ativas)]
    textos_lacuna += list(dict.fromkeys(
        _MOTIVO_FONTE_INDISPONIVEL.get(f, f"Fonte '{f}' indisponível nesta checagem.")
        for f in fontes_indisponiveis
    ))
    # cada texto em _TEXTOS_LACUNA/_MOTIVO_FONTE_INDISPONIVEL já termina
    # com ponto final - bug real encontrado na validação (2026-11-02):
    # "; ".join(...) + "." duplicava o ponto final do último item
    # ("...por isso não foi calculado.." - cosmético, mas falava mal da
    # qualidade do texto principal). strip() antes de juntar.
    bloco_lacunas = {
        "pergunta": "Lacunas de informação",
        "resposta": (("; ".join(t.rstrip(".") for t in textos_lacuna) + ".") if textos_lacuna else
                     "Nenhuma lacuna estrutural adicional identificada nesta checagem.") +
                    " Esta síntese organiza evidência real já coletada - não é e não substitui "
                    "recomendação de compra ou venda.",
        "tipo_evidencia": TIPO_INSUFICIENTE,
    }

    n_fatos_calculos = sum(1 for b in secoes_analiticas if b["tipo_evidencia"] in (TIPO_FATO, TIPO_CALCULO))
    resumo_partes = [f"{confianca['nivel']} confiança ({confianca['score']}/100)",
                     f"{n_fatos_calculos} de {len(secoes_analiticas)} seções com FATO ou CÁLCULO INTERNO"]
    if divergencia:
        resumo_partes.append("recomendação diverge entre casas de research")
    if proximos_cat:
        resumo_partes.append(f"{len(proximos_cat)} catalisador(es) nos próximos 60 dias")
    bloco_resumo = {
        "pergunta": "Resumo executivo",
        "resposta": "; ".join(resumo_partes) + ". Ver seções abaixo para a análise completa.",
        "tipo_evidencia": TIPO_CALCULO,
    }

    return [bloco_resumo] + secoes_analiticas + [bloco_sinal, bloco_confianca, bloco_lacunas]


# rótulo + cor por tipo de evidência (pedido do redesign institucional:
# "diferencie dados observados, conclusões dos agentes, hipóteses e
# alertas" - antes FATO/CALCULO/ESTIMATIVA/HIPOTESE renderizavam todos
# com o mesmo st.markdown, sem nenhuma pista visual da natureza de cada
# resposta). Mesma linguagem de tag monoespaçada já usada em
# ui/mercado_tab.py (_tag_fato_interpretacao) e ui/news_tab.py (selo-*).
_ROTULO_EVIDENCIA = {
    TIPO_FATO: ("FATO", "var(--cinza)"),
    TIPO_CALCULO: ("CÁLCULO INTERNO", "var(--ciano)"),
    TIPO_ESTIMATIVA_TERCEIRO: ("ESTIMATIVA DE TERCEIRO", "var(--destaque)"),
    TIPO_HIPOTESE: ("HIPÓTESE DO ANALISTA", "var(--destaque)"),
}


_ROTULOS_CAMPOS_DCF_INLINE = {
    "fcf_base": "fluxo de caixa livre atual",
    "wacc": "taxa de desconto / WACC",
    "g_terminal": "taxa de crescimento perpétuo",
    "divida_liquida": "dívida líquida (yfinance)",
    "acoes": "número de ações implícito (valor de mercado ÷ preço atual)",
    "crescimento_fcf_otimista": "taxa de crescimento (cenário otimista)",
    "crescimento_fcf_base": "taxa de crescimento (cenário base)",
    "crescimento_fcf_pessimista": "taxa de crescimento (cenário pessimista)",
}


def controle_dcf_inline(ticker: str, fundamentos: dict | None, historico: dict | None):
    """Controle INLINE (efeito imediato, no próprio painel - nunca um
    formulário separado) pra calcular o DCF só quando o usuário informar
    as duas premissas - o PREGÃO nunca assume taxa de crescimento nem
    taxa de desconto por padrão (number_input sem `value` fixo, começa
    vazio/None). Só aparece quando há fluxo de caixa livre ANUAL pra
    descontar - ponto atual do yfinance (TTM); o acumulado no ano (YTD)
    da CVM NÃO alimenta este painel (nunca é um ano completo nesta
    integração - ver _fcf_para_dcf/_TEXTOS_LACUNA['dcf']).

    Dedup 2026-11-18 (auditoria de lógica duplicada): este painel tinha
    um 3º motor de DCF embutido (_dcf_calculo, removido aqui) que
    resolvia o MESMO problema do motor #1 do Model Builder
    (data/coordenador_central/dcf.py:calcular_dcf - FCF + crescimento +
    WACC -> preço justo via Gordon Growth), só que de forma mais pobre:
    1 único cenário, sem matriz de sensibilidade, e comparando o valor
    presente total do FCF direto contra o valor de mercado (equity) SEM
    nunca subtrair a dívida líquida - metodologicamente inconsistente
    sempre que o FCF usado não é já líquido de dívida. Agora chama
    calcular_dcf/calcular_sensibilidade_dcf diretamente - zero lógica de
    desconto duplicada - e ganha de graça: (1) dívida líquida de fato
    subtraída (yfinance - já buscada, só não estava exposta até
    aqui, ver linha_valuation em data/radar.py) pra chegar num preço-
    alvo POR AÇÃO comparável à cotação atual, em vez de comparar valor
    total a valor de mercado; (2) a matriz de sensibilidade (WACC x
    crescimento) que o motor #1 já calculava e esta tela nunca mostrou.

    Esta tela continua coletando só 2 premissas (crescimento e
    desconto, nunca um intervalo otimista/pessimista) - nunca inventa um
    terceiro número. Por isso os cenários otimista/base/pessimista do
    motor #1 recebem a MESMA taxa de crescimento informada (o motor
    exige os 3, tudo-ou-nada; preencher com valores diferentes sem o
    usuário ter informado um intervalo seria inventar dado) - resultado
    idêntico nos 3, o que é esperado e fica dito explicitamente no
    rodapé. O crescimento perpétuo (g_terminal) também reaproveita a
    mesma taxa - preserva o comportamento numérico do motor antigo, que
    já usava um único "g" tanto na projeção de 5 anos quanto no valor
    terminal."""
    fcf, fonte_fcf = _fcf_para_dcf(fundamentos, historico)
    if fcf is None:
        return
    with st.container(key=f"dcf_inline_{ticker}"):
        cols = st.columns(2)
        crescimento = cols[0].number_input(
            "Taxa de crescimento esperada (% a.a., premissa sua)", value=None, step=0.5,
            key=f"dcf_crescimento_{ticker}", help="Obrigatória pro DCF - o PREGÃO nunca assume um valor padrão.",
        )
        desconto = cols[1].number_input(
            "Taxa de desconto / WACC (% a.a., premissa sua)", value=None, step=0.5,
            key=f"dcf_desconto_{ticker}", help="Obrigatória pro DCF - o PREGÃO nunca assume um valor padrão.",
        )
        if crescimento is None or desconto is None:
            st.caption("Informe as duas premissas acima para calcular o valor justo por DCF.")
            return

        fundamentos = fundamentos or {}
        preco_atual = _numero_finito(fundamentos.get("preco"))
        valor_mercado = _numero_finito(fundamentos.get("valor_mercado"))
        acoes = (
            valor_mercado / preco_atual
            if valor_mercado is not None and preco_atual is not None and preco_atual > 0 else None
        )
        g = crescimento / 100
        premissas = {
            "fcf_base": fcf,
            "wacc": desconto / 100,
            "g_terminal": g,
            "crescimento_fcf_otimista": g,
            "crescimento_fcf_base": g,
            "crescimento_fcf_pessimista": g,
            "divida_liquida": fundamentos.get("divida_liquida"),
            "acoes": acoes,
            "moeda": fundamentos.get("moeda"),
            "origem_divida_liquida": "yfinance — dívida líquida reportada (totalDebt - totalCash)",
            "fonte_divida_liquida": "yfinance",
            "fonte_premissas": (
                f"FCF: {fonte_fcf}; dívida líquida e ações implícitas (valor de mercado ÷ preço): "
                "yfinance; crescimento e WACC: premissa sua, aplicada igualmente aos 3 cenários "
                "(esta tela coleta uma única taxa, não um intervalo)."
            ),
        }
        resultado = calcular_dcf(premissas, preco_atual=preco_atual)
        if not resultado["disponivel"]:
            motivo = resultado["motivo"]
            faltantes = [_ROTULOS_CAMPOS_DCF_INLINE.get(c, c) for c in (resultado.get("campos_faltantes") or [])]
            if faltantes:
                motivo += " Campos ausentes: " + ", ".join(faltantes) + "."
            st.warning(f"DCF não calculado: {motivo}")
            return

        base = resultado["cenarios"]["base"]
        if not base.get("disponivel", True):
            # Guard de patrimônio negativo (ver data/coordenador_central/
            # dcf.py:calcular_dcf) - `resultado["disponivel"]` fica True
            # (premissas suficientes) mesmo com o cenário-base bloqueado;
            # sem este check, `alvo`/`upside` abaixo viriam None e a
            # mensagem mostraria "—" sem explicar o porquê.
            st.warning(f"DCF (cenário base) não calculado: {base.get('motivo')}")
            return
        alvo = base["preco_alvo"]
        upside = base.get("upside_pct")
        st.markdown(
            f"<span style='font-size:0.62rem; letter-spacing:0.04em; color:var(--ciano);'>"
            f"[CÁLCULO INTERNO sobre HIPÓTESE DO ANALISTA - informado por você]</span> "
            f"Preço-alvo estimado (DCF, 5 anos de projeção + Gordon Growth, líquido de dívida): "
            f"{_fmt_reais(alvo, 'BR')}"
            + (f" (potencial indicativo {upside:+.1f}% vs. preço atual)."
               if isinstance(upside, (int, float)) else "."),
            unsafe_allow_html=True,
        )
        st.caption(
            f"Premissas: {fonte_fcf} = {_fmt_reais(fcf, 'BR')} · "
            f"crescimento {crescimento:.1f}% a.a. e desconto {desconto:.1f}% a.a. informados por você "
            "(mesma taxa usada no crescimento perpétuo e nos cenários otimista/base/pessimista - esta "
            "tela não coleta um intervalo) · dívida líquida e ações implícitas via yfinance. "
            "Não é recomendação de compra ou venda."
        )

        # Rastreabilidade (2026-11-23, auditoria Fase 3 Valuation): até esta
        # correção, esta tela só mostrava o preço-alvo final - os números
        # intermediários do motor (VP dos fluxos, valor terminal, valor da
        # firma, dívida subtraída) já eram calculados em calcular_dcf, só
        # não apareciam aqui (ui/dcf_operacional.py, simulador do motor #2,
        # já mostrava esse detalhamento - esta tela do motor #1 não).
        # Nenhum número novo é calculado - só exposição do que o motor #1
        # já devolve em resultado["cenarios"]["base"].
        with st.expander("Como o Pregão chegou nesse preço-alvo (detalhamento do cálculo)"):
            st.caption(
                f"VP dos fluxos explícitos (5 anos): {_fmt_reais(base.get('valor_presente_fluxos'), 'BR')}  +  "
                f"VP do valor terminal: {_fmt_reais(base.get('valor_presente_terminal'), 'BR')}  "
                f"=  Valor da firma: {_fmt_reais(base.get('valor_empresa'), 'BR')}"
            )
            st.caption(
                f"Valor da firma: {_fmt_reais(base.get('valor_empresa'), 'BR')}  −  "
                f"Dívida líquida: {_fmt_reais(base.get('divida_liquida'), 'BR')}  "
                f"=  Valor do patrimônio: {_fmt_reais(base.get('valor_patrimonio'), 'BR')}"
            )
            acoes_base = base.get("acoes")
            st.caption(
                f"Valor do patrimônio ÷ Ações ({config.formatar_numero(acoes_base, 0, 'BR') if acoes_base else '—'}) "
                f"=  Preço-alvo: {_fmt_reais(alvo, 'BR')}"
            )
            st.caption(
                "A tabela de sensibilidade abaixo mostra qual das duas premissas que você informou "
                "(WACC ou crescimento) move mais o preço-alvo - compare a variação ao longo de uma linha "
                "(WACC fixo, crescimento variando) com a variação ao longo de uma coluna (crescimento fixo, "
                "WACC variando)."
            )

        sensibilidade = calcular_sensibilidade_dcf(premissas, preco_atual=preco_atual)
        if sensibilidade.get("disponivel"):
            with st.expander("Sensibilidade do preço-alvo (WACC × crescimento)"):
                st.caption(
                    "Preço-alvo por ação variando WACC (linhas) e a taxa de crescimento informada "
                    "(colunas), em pontos percentuais - demais premissas constantes."
                )
                linhas_tabela = []
                for linha in sensibilidade["linhas"]:
                    linha_tab = {"WACC": f"{linha['wacc'] * 100:.1f}%"}
                    for celula in linha["celulas"]:
                        rotulo_coluna = f"cresc. {celula['crescimento_fcf'] * 100:.1f}%"
                        linha_tab[rotulo_coluna] = (
                            _fmt_reais(celula["preco_alvo"], "BR") if celula.get("disponivel") else "—"
                        )
                    linhas_tabela.append(linha_tab)
                st.dataframe(linhas_tabela, hide_index=True, width="stretch")


def render_conclusao_investimento(ticker: str, prefs: dict, usuario: dict):
    """Painel final de ANÁLISES › Empresas (depois de NOTÍCIAS/CVM, pra
    fechar a análise com uma síntese depois de ver todo o detalhe) -
    reaproveita o mesmo _analise_ticker_cacheada de
    render_equity_research_executivo (zero consulta nova) + a Tese
    própria do usuário, se existir (data/research/tese.py:scorecard)."""
    try:
        analise = _analise_ticker_cacheada(ticker)
    except Exception:
        st.warning(f"Conclusão de investimento para {ticker} indisponível agora (fonte não respondeu).")
        return
    tese = scorecard(usuario["sub"], ticker)

    with st.container(border=True):
        st.markdown('<div class="painel-titulo">CONCLUSÃO DE INVESTIMENTO</div>', unsafe_allow_html=True)
        gerado_em = analise.get("gerado_em")
        if gerado_em:
            try:
                quando = gerado_em.astimezone(TZ_SP).strftime("%d/%m/%Y %H:%M")
            except (AttributeError, ValueError, OverflowError):
                quando = str(gerado_em)[:16]
            st.caption(f"Data de referência desta análise: {quando} (horário de Brasília) - dados pontuais "
                       "podem ser mais antigos, ver aviso de cada seção.")
        for bloco in _montar_conclusao(analise, tese):
            subtitulo(bloco["pergunta"])
            tipo = bloco["tipo_evidencia"]
            if tipo == TIPO_INSUFICIENTE:
                st.caption(bloco["resposta"])
            else:
                rotulo, cor = _ROTULO_EVIDENCIA.get(tipo, (None, None))
                prefixo = f"<span style='color:{cor};'>[{rotulo}]</span> " if rotulo else ""
                st.markdown(
                    f"<div style='font-size:0.78rem; letter-spacing:0.02em;'>{prefixo}{html.escape(bloco['resposta'])}</div>",
                    unsafe_allow_html=True,
                )
            if bloco["pergunta"] == "Valuation":
                controle_dcf_inline(ticker, analise.get("fundamentos"), analise.get("fundamentos_historicos"))
        if tese:
            st.caption(
                f"Você já registrou uma Tese própria para {ticker} em {str(tese['registrado_em'])[:10]} "
                f"({tese['n_versoes']} versão(ões)) — ver RESEARCH › Minha Tese."
            )
        else:
            st.caption("Você ainda não registrou uma Tese própria para este ativo — ver RESEARCH › Minha Tese.")


# ============================================================
# COMPARATIVO DE CASAS DE ANÁLISE (Fase D, 2026-10-30)
#
# Consome data/research/comparador.py:montar_relatorio_comparativo -
# le so' a biblioteca PERMANENTE de premissas/projecoes
# (research_premissas), ja' estruturada por outra pipeline
# (data/research/resumir.py). Nenhuma chamada de IA nesta integracao de
# UI (o modulo de origem e' 100% determinístico - ver docstring dele e
# o teste tests/test_research_comparador.py:test_modulo_nao_importa_
# nada_de_ia). Reaproveita exatamente o mesmo mecanismo de "ticker em
# foco" das demais secoes desta aba (parametro `ticker`, vindo de
# app.py:ticker_selecionado) - nenhum seletor novo e redundante.
#
# Riscos e indicadores adicionais (ROE/ROIC) sao gaps HONESTOS da
# pipeline de extracao atual (nunca inventados) - a secao mostra
# disponivel=False com o motivo, em vez de omitir ou estimar.
# ============================================================

@st.cache_data(ttl=90, show_spinner=False)
def _comparativo_casas_cacheado(ticker: str) -> dict:
    """Cache na camada de UI (data/research/comparador.py nao importa
    Streamlit de proposito - usado tambem fora de sessao) - mesmo TTL
    de _analise_ticker_cacheada acima."""
    return montar_relatorio_comparativo(ticker)


def _render_riscos_e_indicadores(relatorio: dict, fmt: str):
    """Riscos (POR CASA, extraidos do texto do relatorio - nunca
    inventados) + Indicadores adicionais (ROE real do yfinance, ROIC
    honestamente indisponivel, riscos_mercado deterministicos) -
    fechamento do gap (2026-11-01, pedido do Rodrigo). Renderiza o DADO
    REAL quando disponivel; cai pro motivo honesto quando nao."""
    cols2 = st.columns(2)
    with cols2[0]:
        subtitulo("Riscos")
        riscos = relatorio["riscos"]
        if riscos.get("disponivel"):
            st.caption(f"{riscos['n_casas_com_riscos_extraidos']} de {riscos['n_casas_total']} casa(s) "
                       "com risco extraido do relatorio mais recente — nunca inventado.")
            for casa, info in sorted(riscos["por_casa"].items()):
                link = info.get("link")
                rotulo = f"[{casa}]({link})" if link else casa
                itens = "; ".join(info["riscos"])
                st.markdown(f"- {rotulo} ({info.get('data_publicacao') or '—'}): {itens}", unsafe_allow_html=False)
        else:
            st.caption(riscos["motivo"])

    with cols2[1]:
        subtitulo("Indicadores adicionais (ROE/ROIC)")
        ind = relatorio["indicadores_adicionais"]
        if ind.get("disponivel"):
            roe = ind.get("roe")
            st.markdown(f"**ROE:** {config.formatar_numero(roe, 2, fmt) + '%' if roe is not None else '—'} "
                        "<span class='cinza' style='font-size:0.68rem;'>(FATO, yfinance)</span>", unsafe_allow_html=True)
            if ind.get("roic_disponivel"):
                roic_texto = config.formatar_numero(ind["roic"], 2, fmt) + "%"
                tendencia_rotulo = _ROTULO_TENDENCIA.get(ind.get("roic_tendencia"))
                if tendencia_rotulo:
                    roic_texto += f" ({tendencia_rotulo})"
                st.markdown(f"**ROIC:** {roic_texto} "
                            "<span class='cinza' style='font-size:0.68rem;'>(CÁLCULO INTERNO, trimestre mais "
                            "recente, não anualizado)</span>", unsafe_allow_html=True)
            else:
                st.caption(f"ROIC: não disponível — {ind['roic_motivo']}")
            if ind.get("riscos_mercado"):
                st.markdown("**Riscos de mercado (determinístico, dados da empresa):**")
                for alerta in ind["riscos_mercado"]:
                    st.caption(f"- {alerta}")
        else:
            st.caption(ind.get("motivo") or "indicadores fundamentalistas indisponíveis agora.")


def render_comparativo_casas(ticker: str, prefs: dict):
    """ANÁLISES › Empresas: comparativo estruturado entre casas de
    research pro ticker selecionado - estado atual por casa, consenso/
    dispersao de preco-alvo, divergencias (numerica/qualitativa/
    premissas), evolucao historica e fontes/evidencias. Cada secao
    mostra o que existe e declara explicitamente amostra insuficiente/
    dado ausente - nunca uma conclusao do Pregão nem preco-alvo
    proprio; preco-alvo/recomendacao exibidos sao sempre ESTIMATIVA DE
    TERCEIRO (da casa que publicou), em BRL (ver nota de moeda em
    data/research/comparador.py)."""
    fmt = prefs["formato_numerico"]
    try:
        relatorio = _comparativo_casas_cacheado(ticker)
    except Exception:
        st.warning(f"Comparativo de casas de research para {ticker} indisponível agora (fonte não respondeu).")
        return

    with st.container(border=True):
        st.markdown('<div class="painel-titulo">COMPARATIVO DE CASAS DE ANÁLISE</div>', unsafe_allow_html=True)

        if not relatorio.get("disponivel"):
            st.caption(f"Comparativo indisponível agora: {relatorio.get('motivo') or 'banco de research fora do ar'}.")
            return

        st.markdown(
            f"<div class='cinza' style='font-size:0.78rem;'>{relatorio['resumo_executivo']}</div>",
            unsafe_allow_html=True,
        )

        if not relatorio.get("tabela_comparativa"):
            st.caption("Nenhuma casa monitorada tem publicação estruturada sobre este ticker na biblioteca "
                       "permanente de research ainda.")
            # indicadores_adicionais (ROE real, yfinance) nunca depende de
            # cobertura de research - continua mostrado mesmo sem nenhuma
            # casa (achado real na validação visual, 2026-11-01: ROE
            # ficava escondido por este early-return, mesmo quando a
            # consulta real ao yfinance tinha dado disponível).
            _render_riscos_e_indicadores(relatorio, fmt)
            return

        subtitulo("Tabela comparativa (estado mais recente por casa)")
        linhas = []
        for linha in relatorio["tabela_comparativa"]:
            rec = (f"{linha['recomendacao_original']} ({linha['recomendacao_categoria']})"
                   if linha.get("recomendacao_original") else "—")
            linhas.append({
                "Casa": linha["casa"],
                "Data publicação": linha.get("data_publicacao") or "—",
                "Tipo de documento": linha.get("tipo_documento") or "—",
                "Recomendação (original/categoria)": rec,
                "Preço-alvo (BRL)": _fmt_reais(linha.get("preco_alvo"), fmt),
                "Projeção receita": linha.get("projecao_receita") or "—",
                "Projeção margem EBITDA": linha.get("projecao_ebitda_margem") or "—",
                "Projeção lucro": linha.get("projecao_lucro") or "—",
            })
        st.dataframe(linhas, hide_index=True, width="stretch")

        cols = st.columns(2)
        with cols[0]:
            subtitulo("Consenso de recomendação")
            consenso = relatorio["consenso"]
            if consenso["categoria_mais_comum"]:
                st.markdown(
                    f"{consenso['categoria_mais_comum']} "
                    f"({consenso['contagem_por_categoria'][consenso['categoria_mais_comum']]} de "
                    f"{consenso['n_casas_com_recomendacao_classificada']} casa(s) classificada(s))."
                )
            elif consenso["amostra_insuficiente"]:
                st.caption(
                    f"Amostra insuficiente ({consenso['n_casas_com_recomendacao_classificada']} de "
                    f"{consenso['n_casas_total']} casa(s) com recomendação classificada; mínimo de 2 exigido)."
                )
            else:
                st.caption("Empate entre categorias de recomendação — sem consenso claro.")

        with cols[1]:
            subtitulo("Dispersão de preço-alvo (BRL)")
            dispersao = relatorio["dispersao_precos_alvo"]
            if dispersao["amostra_insuficiente"]:
                st.caption(dispersao["resumo"])
            else:
                st.markdown(
                    f"Min {_fmt_reais(dispersao['minimo'], fmt)} · Máx {_fmt_reais(dispersao['maximo'], fmt)} · "
                    f"Média {_fmt_reais(dispersao['media'], fmt)} · Mediana {_fmt_reais(dispersao['mediana'], fmt)}"
                )
                st.caption(dispersao["resumo"])

        divergencias = relatorio["divergencias_premissas"]
        div_rec = divergencias["recomendacao"]
        subtitulo("Divergências")
        if div_rec["numerica"] or div_rec["qualitativa"]:
            partes = []
            if div_rec["numerica"]:
                partes.append("NUMÉRICA (preços-alvo distantes)")
            if div_rec["qualitativa"]:
                partes.append("QUALITATIVA (categorias de recomendação diferentes)")
            extra = ""
            if div_rec["casa_mais_otimista"]:
                extra = (f" Casa mais otimista: {div_rec['casa_mais_otimista']}. Casa mais cautelosa: "
                         f"{div_rec['casa_mais_cautelosa']} (critério: {div_rec['criterio_otimismo']}).")
            st.warning(f"Divergência {' e '.join(partes)} entre as casas.{extra}")
        else:
            st.caption("Nenhuma divergência numérica ou qualitativa detectada entre as casas com dado suficiente "
                       "pra comparar.")

        premissas_div = divergencias["premissas"]["premissas_divergentes"]
        if premissas_div:
            st.markdown("Premissas mencionadas por algumas casas e não por outras pro mesmo ticker "
                        "(fato observado, sem inferir o motivo):")
            for item in premissas_div:
                st.markdown(
                    f"- \"{item['premissa']}\" — mencionada por {', '.join(item['casas_que_mencionam'])}; "
                    f"não mencionada por {', '.join(item['casas_que_nao_mencionam'])}."
                )
        elif divergencias["premissas"]["amostra_insuficiente"]:
            st.caption("Amostra insuficiente pra comparar premissas entre casas (menos de 2 casas com premissas "
                       "extraídas pro estado mais recente).")
        else:
            st.caption("Nenhuma divergência de premissas identificada entre as casas.")

        subtitulo("Revisões recentes / evolução histórica")
        revisoes = relatorio["revisoes_recentes"]
        if not revisoes:
            st.caption("Sem evolução histórica disponível pra este ticker.")
        else:
            for casa, dados in sorted(revisoes.items()):
                texto_atual = f"**{casa}** — atual: {dados.get('recomendacao_atual') or '—'}"
                if dados.get("preco_alvo_atual") is not None:
                    texto_atual += f" · {_fmt_reais(dados['preco_alvo_atual'], fmt)}"
                if dados.get("data_publicacao_atual"):
                    texto_atual += f" ({dados['data_publicacao_atual']})"
                st.markdown(texto_atual)
                if dados.get("mudou_recomendacao_ou_alvo_hoje"):
                    st.caption("Mudança de recomendação/preço-alvo persistida hoje (ver histórico estruturado).")
                publicacoes_antigas = dados.get("publicacoes_historicas") or []
                if publicacoes_antigas:
                    with st.expander(f"Publicações anteriores de {casa} ({len(publicacoes_antigas)}) — histórico, nunca o estado atual"):
                        for pub in publicacoes_antigas:
                            rec = f" · {pub['recomendacao']}" if pub.get("recomendacao") else ""
                            alvo = f" · {_fmt_reais(pub['preco_alvo'], fmt)}" if pub.get("preco_alvo") is not None else ""
                            st.markdown(
                                f"- {pub.get('data_publicacao') or '—'}{rec}{alvo}: "
                                f"[{pub.get('titulo') or 'ver relatório'}]({pub.get('link')})"
                            )
                if not dados.get("historico_estruturado_disponivel"):
                    st.caption(f"{casa}: sem histórico de mudança de recomendação registrado para este "
                               "ativo — não é um erro, essa informação específica ainda não existe para "
                               "esta casa.")

        _render_riscos_e_indicadores(relatorio, fmt)

        if relatorio.get("pontos_atencao"):
            subtitulo("Pontos de atenção")
            for aviso in relatorio["pontos_atencao"]:
                st.caption(f"- {aviso}")

        if relatorio.get("fontes_evidencias"):
            with st.expander(f"Fontes/evidências ({len(relatorio['fontes_evidencias'])})"):
                for fonte in relatorio["fontes_evidencias"]:
                    st.markdown(
                        f"- **{fonte['casa']}** ({fonte.get('data_publicacao') or '—'}): "
                        f"[{fonte.get('titulo') or 'ver relatório'}]({fonte.get('link')})"
                    )

        st.caption(
            "Comparativo determinístico sobre a biblioteca permanente de research (research_premissas) — "
            "nenhuma recomendação própria do PREGÃO, nenhuma chamada de IA nesta integração. Preço-alvo em "
            "BRL, sempre ESTIMATIVA DE TERCEIRO (da casa que publicou)."
        )


def _rotulo_coleta(ind: dict) -> str | None:
    """Quando o dado foi coletado (obter_indicadores guarda _coletado_em
    em toda coleta valida e o propaga no fallback). None = nenhum campo
    disponivel (fonte fora e sem coleta anterior)."""
    if not any(v is not None for k, v in ind.items() if not k.startswith("_") and k != "beta"):
        return None
    bruto = ind.get("_coletado_em")
    if not bruto:
        return "—"
    try:
        quando = datetime.fromisoformat(bruto)
        if quando.tzinfo is None:
            quando = quando.replace(tzinfo=TZ_SP)
        else:
            quando = quando.astimezone(TZ_SP)
    except (TypeError, ValueError, OverflowError):
        return "—"
    return quando.strftime("%d/%m %H:%M")


def _celula(valor, formatador):
    return formatador(valor) if valor is not None else "—"



# Mapeamento inicial explícito; fatores são indicadores relacionados, não
# uma estimativa automática de causalidade ou recomendação de investimento.
_UNIDADE_FATOR = {
    "BZ=F": "US$/barril",
    "CL=F": "US$/barril",
    "USDBRL=X": "R$/US$",
    "ZC=F": "¢/bushel",
    "ZS=F": "¢/bushel",
    "LE=F": "¢/lb",
    "HG=F": "¢/lb",
}

_FATORES_POR_TICKER = {
    "PETR3": [("Petróleo Brent", "BZ=F"), ("Petróleo WTI", "CL=F"), ("USD/BRL", "USDBRL=X")],
    "PETR4": [("Petróleo Brent", "BZ=F"), ("Petróleo WTI", "CL=F"), ("USD/BRL", "USDBRL=X")],
    "PRIO3": [("Petróleo Brent", "BZ=F"), ("Petróleo WTI", "CL=F"), ("USD/BRL", "USDBRL=X")],
    "BRAV3": [("Petróleo Brent", "BZ=F"), ("Petróleo WTI", "CL=F"), ("USD/BRL", "USDBRL=X")],
    "RECV3": [("Petróleo Brent", "BZ=F"), ("Petróleo WTI", "CL=F"), ("USD/BRL", "USDBRL=X")],
    "VALE3": [("Minério de ferro: série específica não validada", ""), ("USD/BRL", "USDBRL=X")],
    "SUZB3": [("Celulose: série específica não integrada", ""), ("USD/BRL", "USDBRL=X")],
    "KLBN11": [("Celulose: série específica não integrada", ""), ("USD/BRL", "USDBRL=X")],
    "JBSS3": [("Milho", "ZC=F"), ("Soja", "ZS=F"), ("Boi gordo (proxy)", "LE=F"), ("USD/BRL", "USDBRL=X")],
    "BEEF3": [("Milho", "ZC=F"), ("Soja", "ZS=F"), ("Boi gordo (proxy)", "LE=F"), ("USD/BRL", "USDBRL=X")],
    "MRFG3": [("Milho", "ZC=F"), ("Soja", "ZS=F"), ("Boi gordo (proxy)", "LE=F"), ("USD/BRL", "USDBRL=X")],
    "GGBR4": [("Minério de ferro: série específica não validada", ""), ("Sucata/aço: sem série integrada", ""), ("USD/BRL", "USDBRL=X")],
    "CSNA3": [("Minério de ferro: série específica não validada", ""), ("USD/BRL", "USDBRL=X")],
    "WEGE3": [("Cobre", "HG=F"), ("USD/BRL", "USDBRL=X")],
}

def _numero_finito(valor):
    """Converte valores externos em float finito; dados ruins viram indisponíveis."""
    try:
        numero = float(valor)
    except (TypeError, ValueError, OverflowError):
        return None
    return numero if numero == numero and abs(numero) != float("inf") else None


def _fmt_reais(valor, fmt):
    numero = _numero_finito(valor)
    if numero is None:
        return "—"
    return "R$ " + config.formatar_numero(numero, 2, fmt)


def _potencial_pct(preco_alvo, preco_atual):
    alvo = _numero_finito(preco_alvo)
    atual = _numero_finito(preco_atual)
    if alvo is None or atual is None or atual <= 0 or alvo <= 0:
        return None
    potencial = (alvo / atual - 1) * 100
    return potencial if _numero_finito(potencial) is not None else None


# === API pública reaproveitada por ANÁLISES > Visão 360 ====================
#
# A Visão 360 (ui/visao_360_tab.py, redesign 2026-11-26) consome 2 peças
# que já existiam e eram testadas AQUI - o loader cacheado do comparativo
# de casas e o potencial indicativo de um preço-alvo contra a cotação.
# Expor por um nome público (em vez de a outra tela importar o nome
# privado, ou pior, recriar os dois) mantém UMA implementação e UM cache
# por ticker. Os nomes privados continuam existindo porque são usados
# dezenas de vezes neste módulo; nenhum ponto de chamada mudou.
comparativo_casas_cacheado = _comparativo_casas_cacheado
potencial_pct = _potencial_pct


def _alvo_positivo(snapshot):
    """Preço-alvo do snapshot informado, sem recorrer a registros antigos."""
    if not isinstance(snapshot, dict):
        return None
    alvo = _numero_finito(snapshot.get("preco_alvo"))
    return alvo if alvo is not None and alvo > 0 else None


def _dias_desde_captura(valor, hoje=None):
    """Idade em dias do registro persistido; None se a data não for legível."""
    if not valor:
        return None
    try:
        texto = str(valor).strip()
        instante = datetime.fromisoformat(texto.replace("Z", "+00:00"))
        if instante.tzinfo is None:
            instante = instante.replace(tzinfo=TZ_SP)
        data_registro = instante.astimezone(TZ_SP).date()
    except (TypeError, ValueError, OverflowError):
        try:
            data_registro = date.fromisoformat(str(valor)[:10])
        except (TypeError, ValueError, OverflowError):
            return None
    referencia = hoje or datetime.now(TZ_SP).date()
    return (referencia - data_registro).days


def _reais_html_ou_traco(valor, fmt: str) -> str:
    """numero_financeiro_html() (design_system) quando o valor e' um numero
    real; '—' plano (sem span/cor) quando a fonte nao devolveu nada - mesma
    distincao FATO vs. ausencia que o resto da tela usa, nunca inventa um
    0,00 pra disfarcar dado faltante."""
    numero = _numero_finito(valor)
    if numero is None:
        return "—"
    return numero_financeiro_html(numero, 2, fmt, prefixo="R$ ")


def _linha_tabela_html(celulas: list) -> str:
    """1 <tr> compacto, mesmo padrao visual das demais tabelas desta tela
    (render_fundamentos, acima): cada item de `celulas` e' (texto_html,
    alinhamento) - alinhamento 'd' (direita, numero) ou 'e' (esquerda,
    texto)."""
    tds = "".join(
        f"<td style='padding:0.2rem 0.4rem; text-align:{'right' if alinhamento == 'd' else 'left'};'>{texto}</td>"
        for texto, alinhamento in celulas
    )
    return f"<tr>{tds}</tr>"


def _tabela_html(cabecalhos: list, linhas_html: list) -> str:
    """Tabela HTML compacta terminal - mesma estrutura de render_fundamentos
    (thead cinza 0.66rem, tbody 0.78rem, sem bordas pesadas) - usada aqui
    pra manter RESEARCH & FATORES DE MERCADO no mesmo padrão visual do
    resto da tela de Fundamentos, em vez de st.dataframe (grade genérica,
    padding/tipografia diferentes do terminal)."""
    ths = "".join(
        f"<th style='text-align:{'right' if alinhamento == 'd' else 'left'}; padding:0 0.4rem 0.2rem 0;'>{html.escape(rotulo)}</th>"
        for rotulo, alinhamento in cabecalhos
    )
    return (
        "<div style='overflow-x:auto; overflow-y:hidden;'><table style='width:100%; font-size:0.78rem; "
        "border-collapse:collapse;'><thead><tr class='cinza' style='font-size:0.66rem;'>"
        f"{ths}</tr></thead><tbody>{''.join(linhas_html)}</tbody></table></div>"
    )


def _render_research_e_fatores(ticker: str, fmt: str):
    """Mostra apenas alvos realmente persistidos e cotações de fatores mapeados."""
    with st.container(border=True):
        st.markdown('<div class="painel-titulo">RESEARCH & FATORES DE MERCADO</div>', unsafe_allow_html=True)
        st.markdown(
            f"<div style='font-size:0.82rem; margin:0 0 0.4rem 0;'>"
            f"<span style='color:var(--destaque); font-weight:700;'>{html.escape(ticker)}</span> "
            f"<span class='cinza'>· cobertura estruturada disponível</span></div>",
            unsafe_allow_html=True,
        )
        try:
            snapshots = historico_ticker("genial", ticker, limite=5)
        except Exception:
            snapshots = []
        validos = [
            s for s in snapshots
            if (_numero_finito(s.get("preco_alvo")) or 0) > 0
        ]
        ultimo = snapshots[0] if snapshots else None
        alvo_atual = _alvo_positivo(ultimo)
        if alvo_atual is not None:
            cot = obter_cotacao(ticker)
            preco = cot.get("preco") if not cot.get("erro") else None
            potencial = _potencial_pct(alvo_atual, preco)
            metricas = [
                ("PREÇO-ALVO GENIAL", _reais_html_ou_traco(alvo_atual, fmt)),
                ("PREÇO ATUAL", _reais_html_ou_traco(preco, fmt)),
                ("POTENCIAL INDICATIVO", variacao_html(potencial, fmt, casas=1) if potencial is not None else "—"),
            ]
            st.markdown(
                "<div style='display:flex; flex-wrap:wrap; gap:1.4rem; margin:0.1rem 0 0.5rem 0;'>" + "".join(
                    f"<div><div class='cinza' style='font-size:0.6rem; letter-spacing:0.04em;'>{rot}</div>"
                    f"<div style='font-size:0.92rem; font-weight:700;'>{val}</div></div>"
                    for rot, val in metricas
                ) + "</div>",
                unsafe_allow_html=True,
            )
            st.caption("Preço do ativo consultado no Yahoo Finance; o atraso pode variar. O potencial é indicativo e usa o último preço retornado, não uma cotação executável.")
            captura = ultimo.get("capturado_em")
            st.caption(f"Último registro persistido: {captura or 'data indisponível'}. O histórico registra mudanças, não necessariamente o relatório mais recente.")
            idade_alvo = _dias_desde_captura(captura)
            if idade_alvo is not None and idade_alvo > 90:
                st.warning(f"Preço-alvo registrado há {idade_alvo} dias. Pode estar desatualizado; confirme a nota original da Genial antes de usar.")
        else:
            st.info("O registro mais recente não contém preço-alvo positivo válido. Um alvo histórico anterior não será apresentado como se fosse o atual.")
        st.caption("Fonte estruturada disponível nesta tela: Genial. Não há consenso multi-casa calculado enquanto os alvos comparáveis das demais casas não estiverem integrados.")
        navegacao.link(
            "Ver DCF proprietário com cenários (VALUATION) ↗", "valuation", "simulador",
            chave=f"research_dcf_{ticker}", ajuda="Preço-alvo por DCF (otimista/base/pessimista) calculado pelo Comitê, não listado aqui.",
        )
        if validos:
            subtitulo("Histórico recente de preço-alvo e recomendação")
            linhas_hist = [
                _linha_tabela_html([
                    (html.escape(str(s.get("capturado_em") or "—")[:10]), "e"),
                    (html.escape(str(s.get("casa") or "genial").upper()), "e"),
                    (html.escape(str(s.get("recomendacao") or "—")), "e"),
                    (_reais_html_ou_traco(s.get("preco_alvo"), fmt), "d"),
                ])
                for s in validos
            ]
            st.markdown(
                _tabela_html(
                    [("DATA DE CAPTURA", "e"), ("CASA", "e"), ("RECOMENDAÇÃO", "e"), ("PREÇO-ALVO", "d")],
                    linhas_hist,
                ),
                unsafe_allow_html=True,
            )
        elif not snapshots:
            st.info("Ainda não há preço-alvo estruturado e persistido para este ticker.")
        fatores = _FATORES_POR_TICKER.get(ticker, [])
        if not fatores:
            st.caption("Ainda não há mapeamento curado de commodities/fatores para este ticker.")
            return
        subtitulo("Commodities e fatores relacionados")
        linhas_fatores = []
        for nome, simbolo in fatores:
            if not simbolo:
                linhas_fatores.append(_linha_tabela_html([
                    (html.escape(nome), "e"), ("—", "e"), ("—", "d"),
                    (html.escape("não integrada"), "e"), ("—", "d"), (html.escape("Sem série integrada"), "e"),
                ]))
                continue
            dado = obter_cotacao(simbolo)
            if dado.get("erro"):
                linhas_fatores.append(_linha_tabela_html([
                    (html.escape(nome), "e"), (html.escape(simbolo), "e"), ("—", "d"),
                    (html.escape(_UNIDADE_FATOR.get(simbolo, "unidade não validada")), "e"),
                    ("—", "d"), (html.escape("Indisponível no provedor"), "e"),
                ]))
                continue
            preco_fator = dado.get("preco")
            variacao_pct = _numero_finito(dado.get("variacao_pct"))
            numero_fator = _numero_finito(preco_fator)
            if numero_fator is None:
                cotacao_html = "—"
            elif simbolo == "USDBRL=X":
                cotacao_html = numero_financeiro_html(numero_fator, 2, fmt, prefixo="R$ ")
            else:
                cotacao_html = numero_financeiro_html(numero_fator, 2, fmt)
            variacao_html_cel = variacao_html(variacao_pct, fmt, casas=2) if variacao_pct is not None else "—"
            linhas_fatores.append(_linha_tabela_html([
                (html.escape(nome), "e"), (html.escape(simbolo), "e"), (cotacao_html, "d"),
                (html.escape(_UNIDADE_FATOR.get(simbolo, "unidade não validada")), "e"),
                (variacao_html_cel, "d"),
                (html.escape("Yahoo Finance · pode haver atraso" if numero_fator is not None else "Cotação indisponível"), "e"),
            ]))
        st.markdown(
            _tabela_html(
                [("FATOR", "e"), ("CONTRATO", "e"), ("COTAÇÃO", "d"), ("UNIDADE", "e"), ("VARIAÇÃO", "d"), ("FONTE/STATUS", "e")],
                linhas_fatores,
            ),
            unsafe_allow_html=True,
        )
        st.caption("Relações são um mapa inicial de exposição econômica, não prova de causalidade. Algumas séries são proxies e devem ser refinadas; cotações podem estar atrasadas ou indisponíveis.")


# Colunas da tabela "FUNDAMENTOS - WATCHLIST" cujo SINAL (>=0 / <0) e' um
# FATO de qualidade/rentabilidade - cor via classe_sinal() (design_system)
# faz sentido (margem/ROE negativos e FCF negativo sao sempre um alerta
# real, independente da empresa). VALOR DE MERCADO, P/L, P/VP, DY,
# DIVIDA LIQUIDA e DL/EBITDA ficam neutros de proposito: sao niveis/
# multiplos, nao uma "variacao" com leitura binaria boa/ma pelo sinal
# (ver design_system.py, ponto 2 da docstring - nem todo numero vira
# colorido so' porque tem sinal).
_CAMPOS_SINAL_FUNDAMENTOS = {"roe", "margem_liquida", "margem_operacional", "margem_ebitda", "fluxo_caixa_livre"}


def render_fundamentos(prefs: dict):
    fmt = prefs["formato_numerico"]
    watchlist = prefs.get("watchlist") or []
    with st.container(border=True):
        st.markdown('<div class="painel-titulo">FUNDAMENTOS — WATCHLIST</div>', unsafe_allow_html=True)
        if not watchlist:
            st.info("Adicione tickers na watchlist para comparar fundamentos.")
            return
        pct = lambda v: config.formatar_numero(v, 2, fmt) + "%"  # noqa: E731
        mult = lambda v: config.formatar_multiplo(v, 2, fmt)  # noqa: E731
        vm = lambda v: config.formatar_valor_mercado(v, fmt)  # noqa: E731
        colunas = [
            ("VALOR DE MERCADO", "valor_mercado", vm), ("P/L", "pl", mult), ("P/VP", "pvp", mult),
            ("DY 12M", "dividend_yield", pct), ("ROE", "roe", pct), ("M. LÍQUIDA", "margem_liquida", pct),
            ("M. OPERAC.", "margem_operacional", pct), ("M. EBITDA", "margem_ebitda", pct),
            ("FLUXO DE CAIXA LIVRE", "fluxo_caixa_livre", vm),
            ("DÍV. LÍQUIDA", "divida_liquida", vm),
            ("DL/EBITDA", "divida_liquida_ebitda", lambda v: config.formatar_numero(v, 1, fmt) + "x"),
        ]
        linhas = []
        for t in watchlist:
            ind = obter_indicadores(t)
            nome_t = f"<span style='color:var(--destaque); font-weight:600;'>{t}</span>"
            coleta = _rotulo_coleta(ind)
            if coleta is None:
                # nenhum campo veio (nem do fallback): fonte fora, nao "campo
                # nao informado" - linha inteira marcada como indisponivel
                linhas.append(f"<tr><td style='padding:0.2rem 0.4rem 0.2rem 0;'>{nome_t}</td>"
                              f"<td colspan='{len(colunas) + 1}' class='cinza' style='padding:0.2rem 0.4rem;'>"
                              f"indisponível agora (fonte não respondeu)</td></tr>")
                continue
            celulas_linha = []
            for _, c, f in colunas:
                valor = ind.get(c)
                texto = _celula(valor, f)
                # numero_financeiro_html() nao serve aqui direto: vm()/mult()
                # ja' devolvem o texto final (bi/mi compacto, "N.M." pra
                # multiplo nao significativo) - reaproveita a MESMA classe CSS
                # (.ds-numero, tabular-nums) que o helper gera, sem duplicar a
                # formatacao numerica que ja' veio de config.formatar_*.
                classe = classe_sinal(valor) if (valor is not None and c in _CAMPOS_SINAL_FUNDAMENTOS) else "neutro"
                celulas_linha.append(
                    f"<td style='padding:0.2rem 0.4rem; text-align:right;'>"
                    f"<span class='ds-numero {classe}'>{texto}</span></td>"
                )
            celulas = "".join(celulas_linha)
            linhas.append(f"<tr><td style='padding:0.2rem 0.4rem 0.2rem 0;'>{nome_t}</td>{celulas}"
                          f"<td style='padding:0.2rem 0 0.2rem 0.4rem; text-align:right;' class='cinza'>{coleta}</td></tr>")
        cabecalho = "".join(f"<th style='text-align:right; padding:0 0.4rem 0.2rem;'>{r}</th>"
                            for r, _, _ in colunas)
        st.markdown(
            "<div style='overflow-x:auto; overflow-y:hidden;'><table style='width:100%; font-size:0.78rem; "
            "border-collapse:collapse;'><thead><tr class='cinza' style='font-size:0.66rem;'>"
            f"<th style='text-align:left; padding:0 0.4rem 0.2rem 0;'>TICKER</th>{cabecalho}"
            "<th style='text-align:right; padding:0 0 0.2rem 0.4rem;'>COLETA</th></tr>"
            f"</thead><tbody>{''.join(linhas)}</tbody></table></div>",
            unsafe_allow_html=True,
        )
        st.caption(
            "Dados REPORTADOS pela fonte (Yahoo Finance, últimos 12 meses), atualizados a cada 12h; — = campo "
            "não informado pela fonte (nunca estimado). COLETA = quando o dado foi obtido (Brasília); se a fonte "
            "falhou agora, vale a última coleta bem-sucedida, com a data dela. Esta tabela compara a watchlist "
            "inteira só no PONTO ATUAL - série histórica trimestral real de receita/lucro/ROIC/dívida líquida/"
            "fluxo de caixa (CVM) existe por ticker individual em ANÁLISES › Empresas › Conclusão de "
            "Investimento (Earnings Reviewer); documentos de resultado oficiais ficam em NOTÍCIAS › Documentos CVM."
        )
    if watchlist:
        ticker_foco = st.selectbox("AÇÃO PARA RESEARCH & FATORES", options=watchlist, key="fund_research_ticker")
        _render_research_e_fatores(ticker_foco, fmt)
    cols = st.columns(2)
    with cols[0]:
        navegacao.link("Documentos de resultado (CVM) ↗", "noticias", "documentos", chave="fund_cvm", width="stretch")
    with cols[1]:
        navegacao.link("Valuation por múltiplos ↗", "valuation", "parecer", chave="fund_val", width="stretch")


# ============================================================
# REVISÃO DE RESULTADOS TRIMESTRAIS (2026-10-26)
#
# Integra o Earnings Reviewer (data/earnings/reviewer.py + cvm_dre.py/
# sec_xbrl.py) na aba ANÁLISES › Empresas - esses módulos já existiam
# prontos, testados e 100% determinísticos (zero IA), mas sem NENHUM
# consumidor de UI (confirmado por busca no repositório inteiro antes
# de começar esta integração: zero import de data.earnings em ui/*.py
# ou jobs/*.py). Esta seção só CONSOME o que reviewer.py já calcula -
# nenhuma conta nova, nenhuma estimativa, nenhuma chamada de IA.
#
# Isolamento de falha (mesmo padrão de data/sintese_mercado.py e
# data/market_researcher.py): _gerar_nota_earnings nunca deixa uma
# exceção da fonte (CVM/SEC fora do ar, dado malformado) escapar pra
# quem chama - devolve disponivel=False com motivo explícito. Isso
# garante que abrir a revisão de UM ticker nunca derruba a tela nem
# contamina a revisão de outro ticker chamado depois (mesma função,
# chamada de novo) - ver tests/test_analises_earnings_review_ui.py.
# ============================================================

_ROTULOS_METRICAS_EARNINGS = (
    ("receita_liquida", "Receita líquida"),
    ("resultado_bruto", "Resultado bruto"),
    ("ebit", "EBIT"),
    ("resultado_antes_tributos", "Resultado antes de tributos"),
    ("lucro_liquido_consolidado", "Lucro líquido consolidado"),
)
# lucro_liquido_controladora só existe no plano de contas da CVM
# (cvm_dre.CONTAS_DRE) - sec_xbrl.TAGS_POR_METRICA nunca tenta essa
# conta pra empresas internacionais, então essa linha é estrutural
# (não aplicável), nunca "fonte não respondeu" - por isso só entra na
# tabela quando pais_code == "BR" (ver _linhas_metricas_earnings).
_ROTULO_LUCRO_CONTROLADORA_BR = ("lucro_liquido_controladora", "Lucro líquido - controladora")

_PREFIXO_MOEDA_EARNINGS = {"REAL": "R$", "USD": "US$"}
_ESCALA_EARNINGS = {"MIL": 1_000.0, "MILHAO": 1_000_000.0}

# Movidos pra data/earnings/reviewer.py em 2026-10-30 (evolução da Conclusão
# de Investimento - data/market_researcher.py também precisa enumerar
# trimestres civis, sem acoplar em ui/). Alias mantido com o nome privado
# original - testes existentes (tests/test_analises_earnings_review_ui.py)
# chamam esses nomes direto neste módulo, zero mudança de comportamento.
_trimestres_candidatos_br = earnings_reviewer.trimestres_candidatos_br
_ultimo_trimestre_civil = earnings_reviewer.ultimo_trimestre_civil


def _mesmo_dia_ano_anterior(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:
        return d.replace(year=d.year - 1, day=28)  # 29/02 em ano não bissexto


def _fmt_moeda_earnings(valor, moeda, escala_moeda=None, fmt="BR") -> str:
    """Valor monetário compacto (R$/US$ ... bi/mi), com sinal explícito
    pra prejuízo - mesma lógica de data/earnings/editorial.py:_fmt_moeda,
    reimplementada aqui (não importada) de propósito: a UI não deve
    depender de função privada (prefixo `_`) de outro módulo que pode
    mudar sem aviso - mesmo raciocínio de cvm_dre.py ao duplicar
    _baixar_csv_do_zip em vez de importar de data/cvm.py."""
    if valor is None:
        return "indisponível"
    absoluto = valor * _ESCALA_EARNINGS.get((escala_moeda or "").upper(), 1.0)
    prefixo = _PREFIXO_MOEDA_EARNINGS.get((moeda or "").upper(), f"{moeda or ''} ")
    grandeza = abs(absoluto)
    if grandeza >= 1_000_000_000:
        texto = f"{prefixo}{config.formatar_numero(grandeza / 1_000_000_000, 1, fmt)} bi"
    elif grandeza >= 1_000_000:
        texto = f"{prefixo}{config.formatar_numero(grandeza / 1_000_000, 1, fmt)} mi"
    else:
        texto = f"{prefixo}{config.formatar_numero(grandeza, 0, fmt)}"
    return ("-" if absoluto < 0 else "") + texto


def _fmt_variacao_pct_earnings(pct, limiar: float = 1.0) -> str:
    """'indisponível' (nunca 0/estimado) quando a fonte não devolveu o
    número; caso contrário, sempre mostra o valor REAL, rotulando
    'estável' quando |pct| < limiar - estável é um FATO (variação
    pequena/neutra), nunca confundido com dado ausente."""
    if pct is None:
        return "indisponível"
    rotulo = "alta" if pct > limiar else ("queda" if pct < -limiar else "estável")
    return f"{pct:+.1f}% ({rotulo})"


def _linhas_metricas_earnings(nota: dict, pais_code: str, fmt: str) -> list:
    moeda, escala = nota.get("moeda"), nota.get("escala_moeda")
    rotulos = list(_ROTULOS_METRICAS_EARNINGS)
    if pais_code == "BR":
        rotulos.append(_ROTULO_LUCRO_CONTROLADORA_BR)
    linhas = []
    for chave, rotulo in rotulos:
        valores = nota.get("metricas", {}).get(chave)
        if valores is None:
            linhas.append({"Conta": rotulo, "Valor atual": "indisponível",
                            "Variação YoY": "indisponível", "Variação QoQ": "indisponível"})
            continue
        # QoQ nao e' calculado NA NOTA INTERNACIONAL (montar_nota_internacional
        # nunca adiciona qoq_variacao_pct - ver docstring de reviewer.py) -
        # distinto de "fonte nao respondeu": e' uma limitacao estrutural
        # desta chamada, por isso o rotulo e' diferente de "indisponivel".
        qoq_texto = ("não calculado nesta nota (ver Limitações)" if pais_code != "BR"
                     else _fmt_variacao_pct_earnings(valores.get("qoq_variacao_pct")))
        linhas.append({
            "Conta": rotulo,
            "Valor atual": _fmt_moeda_earnings(valores.get("atual"), moeda, escala, fmt),
            "Variação YoY": _fmt_variacao_pct_earnings(valores.get("yoy_variacao_pct")),
            "Variação QoQ": qoq_texto,
        })
    return linhas


def _fmt_gerado_em(valor: str) -> str:
    if not valor:
        return "—"
    try:
        instante = datetime.fromisoformat(str(valor))
        if instante.tzinfo is None:
            instante = instante.replace(tzinfo=timezone.utc)
        return instante.astimezone(TZ_SP).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError, OverflowError):
        return str(valor)[:10]


def _gerar_nota_earnings(ticker: str, pais_code: str, periodo: dict) -> dict:
    """Gera a nota do Earnings Reviewer pra 1 ticker, isolada por
    try/except (mesmo padrão de data/sintese_mercado.py e
    data/market_researcher.py): qualquer falha na consulta à fonte
    (CVM/SEC fora do ar, dado malformado, exceção inesperada) vira
    disponivel=False com motivo explícito - NUNCA propaga, nunca
    derruba a tela, nunca afeta a revisão de outro ticker chamado
    depois nesta mesma sessão. Persistência (salvar_versao) também é
    best-effort: se o Supabase falhar na gravação, a nota JÁ CALCULADA
    ainda é mostrada (falha de persistência não é falha de exibição)."""
    try:
        if pais_code == "BR":
            nota = earnings_reviewer.montar_nota_br(ticker, periodo["ano"], periodo["trimestre"])
        else:
            nota = earnings_reviewer.montar_nota_internacional(
                ticker, periodo["inicio"], periodo["fim"], periodo["inicio_ant"], periodo["fim_ant"],
            )
    except Exception:
        # nunca expõe tipo/mensagem bruta da exceção na tela (mesmo
        # principio de data/research/resumir.py:_log_erro_ia - detalhe
        # tecnico fica so' no log, aqui nem logado por falta de logger
        # dedicado nesta integracao, so' nunca mostrado ao usuario).
        return {
            "ticker": ticker.upper(), "pais": pais_code, "disponivel": False,
            "motivo": "falha ao consultar a fonte agora (CVM/SEC indisponível ou dado malformado).",
        }
    if nota.get("disponivel"):
        try:
            earnings_reviewer.salvar_versao(nota)
        except Exception:
            pass
    return nota


def _historico_revisao_earnings(nota: dict) -> dict:
    """{'anterior': conteudo_da_ultima_nota_persistida|None, 'mudancas':
    list} - NUNCA sobrescreve nem apaga a versão anterior (só lê, via
    reviewer.obter_ultima_versao); isolado por try/except pra uma falha
    de leitura do histórico não derrubar a revisão atual, que já foi
    calculada com sucesso."""
    if not nota.get("disponivel"):
        return {"anterior": None, "mudancas": []}
    try:
        anterior = earnings_reviewer.obter_ultima_versao(
            nota["ticker"], nota["pais"], excluir_periodo=nota.get("periodo_label"),
        )
    except Exception:
        anterior = None
    try:
        mudancas = earnings_reviewer.comparar_com_versao_anterior(nota, anterior)
    except Exception:
        mudancas = []
    return {"anterior": anterior, "mudancas": mudancas}


def _bloco_interpretacao_earnings(texto: str):
    """Bloco visualmente separado pra [INTERPRETAÇÃO] (nunca misturado
    na mesma linha de um FATO sem rótulo) - borda lateral colorida,
    mesmo princípio visual de data/research resumos (_bloco_resumo em
    ui/research_tab.py), cor diferente pra não confundir com fato."""
    st.markdown(
        f"<div style='border-left:3px solid var(--destaque); padding:0.25rem 0 0.25rem 0.6rem; "
        f"margin:0.3rem 0; font-size:0.78rem; background:color-mix(in srgb, var(--neutro) 3%, transparent);'>{html.escape(texto)}</div>",
        unsafe_allow_html=True,
    )


def _bloco_educacao_financeira_earnings(texto: str):
    """Bloco visualmente separado pra [O QUE ISSO SIGNIFICA] (educação
    financeira determinística, data/earnings/reviewer.py:
    _nota_educativa_receita_vs_lucro) - cor diferente da usada em
    [INTERPRETAÇÃO] (var(--destaque) acima) de propósito: aqui é um
    conceito geral de finanças ancorado no número desta empresa, nunca
    uma leitura do resultado dela nem recomendação."""
    st.markdown(
        f"<div style='border-left:3px solid var(--ciano); padding:0.25rem 0 0.25rem 0.6rem; "
        f"margin:0.3rem 0; font-size:0.78rem; background:color-mix(in srgb, var(--neutro) 3%, transparent);'>{html.escape(texto)}</div>",
        unsafe_allow_html=True,
    )


def render_revisao_resultados(ticker: str, prefs: dict):
    """ANÁLISES › Empresas: nota estruturada de resultado trimestral
    (Earnings Reviewer) pro ticker selecionado - só números já
    normalizados por cvm_dre.py (Brasil) ou sec_xbrl.py (EUA/registrados
    em config.ATIVOS_CADASTRO_US), ZERO chamada de IA/estimativa nesta
    integração (reaproveita só o que data/earnings/reviewer.py já
    calcula). Reaproveita o versionamento append-only já existente
    (salvar_versao/comparar_com_versao_anterior) - nunca sobrescreve a
    nota anterior do mesmo ticker/período.

    Período: para empresas brasileiras, a UI já sabe enumerar
    trimestres civis (1T/2T/3T - Q4 fora de escopo, ver cvm_dre.py) e
    oferece o mais recente por padrão, com os anteriores disponíveis no
    seletor (controle inline, efeito imediato). Para empresas
    internacionais, o calendário fiscal real não é detectado
    automaticamente (limitação já documentada em reviewer.py) - a UI
    oferece um ponto de partida editável (trimestre civil) e pede
    confirmação das datas exatas do 10-Q/10-K antes de consultar."""
    fmt = prefs["formato_numerico"]
    hoje = datetime.now(TZ_SP).date()
    pais_cfg = config.info_ativo(ticker).get("pais")
    pais_code = "BR" if pais_cfg == "Brasil" else "US"

    with st.container(border=True):
        st.markdown('<div class="painel-titulo">REVISÃO DE RESULTADOS TRIMESTRAIS</div>', unsafe_allow_html=True)
        st.caption(
            "Nota determinística a partir de dados oficiais (CVM/SEC) - nunca gerada por IA. "
            "FATOS (números e variações já calculadas) ficam no corpo do texto; blocos destacados "
            "marcados [INTERPRETAÇÃO] são leituras derivadas só dos deltas já calculados, nunca texto livre."
        )

        if pais_code == "BR":
            candidatos = _trimestres_candidatos_br(hoje)
            if not candidatos:
                st.info("Nenhum trimestre civil (1T-3T) já encerrado ainda para calcular.")
                return
            rotulos = [f"{tri}T{ano}" for ano, tri in candidatos]
            escolha = st.selectbox(
                "Trimestre", rotulos, index=0, key=f"earnings_periodo_br_{ticker}",
                help="Trimestre civil já encerrado - a disponibilidade real depende da CVM já ter publicado o ITR correspondente.",
            )
            ano, tri = candidatos[rotulos.index(escolha)]
            periodo = {"ano": ano, "trimestre": tri}
        else:
            inicio_padrao, fim_padrao = _ultimo_trimestre_civil(hoje)
            col1, col2 = st.columns(2)
            inicio = col1.date_input("Início do trimestre reportado", value=inicio_padrao,
                                      key=f"earnings_inicio_us_{ticker}")
            fim = col2.date_input("Fim do trimestre reportado", value=fim_padrao,
                                   key=f"earnings_fim_us_{ticker}")
            st.caption(
                "Empresa internacional: o PREGÃO não detecta o calendário fiscal automaticamente (pode ser "
                "diferente do calendário civil) - confirme as datas exatas do período reportado no 10-Q/10-K "
                "antes de consultar. A comparação anual usa a mesma data um ano antes."
            )
            inicio_ant, fim_ant = _mesmo_dia_ano_anterior(inicio), _mesmo_dia_ano_anterior(fim)
            periodo = {
                "inicio": inicio.isoformat(), "fim": fim.isoformat(),
                "inicio_ant": inicio_ant.isoformat(), "fim_ant": fim_ant.isoformat(),
            }

        nota = _gerar_nota_earnings(ticker, pais_code, periodo)

        if not nota.get("disponivel"):
            st.info(f"Revisão indisponível para {ticker} neste período: "
                    f"{nota.get('motivo') or 'motivo não especificado'}.")
            return

        nomes_fonte = ", ".join(dict.fromkeys(f.get("nome") for f in (nota.get("fontes") or []) if f.get("nome")))
        st.markdown(f"**{nota.get('empresa') or ticker}** ({nota['ticker']}) · {nota['periodo_label']}")
        st.caption(
            f"Análise gerada em {_fmt_gerado_em(nota.get('gerado_em'))} · "
            f"fonte: {nomes_fonte or 'não identificada'} ({'CVM' if pais_code == 'BR' else 'SEC'})."
        )

        st.dataframe(_linhas_metricas_earnings(nota, pais_code, fmt), hide_index=True, width="stretch")

        if nota.get("margem_bruta_pct") is not None:
            texto_margem = f"Margem bruta: {config.formatar_numero(nota['margem_bruta_pct'], 1, fmt)}%"
            anterior_pct = nota.get("margem_bruta_yoy_anterior_pct")
            if anterior_pct is not None:
                delta = nota["margem_bruta_pct"] - anterior_pct
                texto_margem += (f" · mesmo período ano anterior: {config.formatar_numero(anterior_pct, 1, fmt)}% "
                                  f"({delta:+.1f} p.p.)")
            else:
                texto_margem += " · sem margem bruta do mesmo período do ano anterior pra comparar"
            st.markdown(texto_margem)
        else:
            st.caption("Margem bruta: indisponível (receita líquida ou resultado bruto não reportados no trimestre isolado).")

        interpretacoes = nota.get("interpretacoes") or []
        if interpretacoes:
            for texto in interpretacoes:
                _bloco_interpretacao_earnings(texto)
        else:
            st.caption("Nenhuma [INTERPRETAÇÃO] gerada nesta nota (variação de margem bruta abaixo do limiar de "
                       "1 p.p., ou dado insuficiente pra calculá-la).")

        for texto_educativo in nota.get("educacao_financeira") or []:
            _bloco_educacao_financeira_earnings(texto_educativo)

        historico = _historico_revisao_earnings(nota)
        anterior, mudancas = historico["anterior"], historico["mudancas"]
        if anterior is None:
            st.caption("Primeira revisão registrada para este ticker (sem versão anterior persistida pra comparar).")
        elif mudancas:
            for m in mudancas:
                st.warning(
                    f"{m['metrica']}: mudou de {m['direcao_anterior']} pra {m['direcao_atual']} (YoY) entre "
                    f"{m['periodo_anterior']} e {m['periodo_atual']}."
                )
        else:
            st.caption(f"Nenhuma métrica mudou de direção (YoY) desde a última revisão persistida "
                       f"({anterior.get('periodo_label', '—')}).")

        with st.expander("Limitações desta nota"):
            for lim in nota.get("limitacoes") or []:
                st.caption(f"- {lim}")

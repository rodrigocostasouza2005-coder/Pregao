# -*- coding: utf-8 -*-
"""ANÁLISES > Visão 360 - a tela de análise de UM ativo no PREGÃO.

HISTÓRICO
---------
Nasceu na missão visao-360-empresa-20261124 (pedido do Rodrigo) como
camada de COMPOSIÇÃO mínima sobre 4 peças já existentes (perfil da
empresa, múltiplos + DCF, veredito do Comitê, cotação), resolvendo o item
de BACKLOG.md "EQUITY não é 'Company 360'": até então a jornada "como a
empresa ganha dinheiro, quanto custa agora, quanto deveria custar e o que
o Comitê acha disso" estava espalhada em ANÁLISES > Empresas/Fundamentos/
Perfil da Empresa, VALUATION > Parecer do Comitê/Simulador DCF e COMITÊ,
cada uma com seu próprio seletor de ticker desconectado das outras.

REDESIGN COMPLETO (missão visao-360-redesign-20261126, pedido do Rodrigo:
"a interface está visualmente desorganizada, com excesso de informações
mal hierarquizadas... parece mais um relatório bruto de dados do que um
terminal profissional de investimentos"). O que mudou:

1. A tela deixou de ter 4 blocos empilhados em largura total e passou a
   ter uma HIERARQUIA explícita em 3 andares:
   - DECISÃO (sempre visível, topo): cabeçalho do ativo com o preço
     dominante + veredito do Comitê (recomendação, confiança, preço-alvo,
     potencial, score, cobertura).
   - ANÁLISE (sempre visível): visão executiva do negócio/momento/riscos/
     posicionamento, indicadores fundamentalistas por categoria e
     valuation (resumo + modelos + cenários).
   - APROFUNDAMENTO (uma seção por vez, via seletor): pareceres dos
     especialistas, research das casas, evidências/divergências, notícias
     e histórico de análises. Seletor em vez de st.tabs de propósito:
     st.tabs EXECUTA todas as abas em todo rerun (e aqui cada seção tem
     custo real de rede/Supabase), além de empilhar ~5 telas de conteúdo
     numa rolagem só - o oposto de "informação encontrável rapidamente".
2. Recomendação e CONFIANÇA ficaram visualmente separadas (pedido
   explícito): "COMPRA / CONFIANÇA BAIXA" mostra o sinal positivo mas com
   um aviso dedicado de evidência insuficiente - nunca a mesma sensação
   de segurança de uma recomendação com evidência robusta.
3. Blocos reaproveitados em vez de duplicados (ver "REUSO" abaixo).

ESTE MÓDULO NÃO CALCULA NADA NOVO
---------------------------------
Nenhum número desta tela é calculado aqui: cada valor vem pronto da camada
de dados ou do consolidado já persistido pelo Comitê. Em particular:
- Recomendação, confiança, score, preços-alvo e potencial do Comitê vêm
  inteiros de `consolidado["sinal_comite"]`/`["confianca"]`
  (data/coordenador_central/consolidacao.py) - esta tela NUNCA recalcula,
  reordena nem "melhora" esses campos (regra da missão: problema de lógica
  no Comitê se documenta, não se corrige junto de um redesign visual).
- Múltiplos/indicadores vêm de data/radar.py:linha_valuation; ROIC e
  receita YoY vêm do parecer do Market Researcher quando existir (nunca
  estimados quando não existir).
- Cenários de DCF vêm de `model_builder["cenarios"]` (motor único em
  data/coordenador_central/dcf.py); o DCF interativo é o MESMO
  ui/analises_tab.py:controle_dcf_inline de sempre.
- "Cobertura" do veredito é CONTAGEM de pareceres que produziram
  recomendação (ver `_cobertura_comite`) - leitura do que já existe, nunca
  um critério novo de qualidade.

REUSO (nada aqui é uma segunda implementação)
---------------------------------------------
- Perfil da empresa, parecer de especialista, casas de research,
  divergência entre especialistas, síntese final e síntese de IA: API
  pública de ui/coordenador_tab.py (render_perfil_*,
  render_parecer_especialista, render_casas_research,
  render_divergencia_comite, render_sintese_final, render_sintese_ia,
  obter_perfil_para_tela, badges) - ver o bloco "API PÚBLICA DE
  COMPOSIÇÃO" lá, criado nesta missão exatamente pra esta tela não
  duplicar aqueles blocos.
- DCF interativo: ui/analises_tab.py (controle_dcf_inline, potencial_pct).
- Cobertura de research por ticker (existente/monitorada sem publicação/
  indisponível, consenso, potencial, histórico): data/research/
  comparador.py:cobertura_por_ticker (missão "cobertura de research",
  2026-12-04) - por sua vez reaproveita montar_relatorio_comparativo por
  dentro (consenso/dispersão/divergência/fontes NUNCA recalculados aqui).
- Notícias do ticker: ui/news_tab.py:render_news_ticker (a mesma lista
  densa de manchete/hora/selo/fonte/link usada em TOP MERCADO).
- Gráfico de cotação (pedido do Rodrigo, 2026-12-07): ui/graficos.py:
  renderizar_grafico_preco - o MESMO componente de VISÃO GERAL e ANÁLISES
  > Empresas/EQUITY (período, indicadores técnicos opcionais RSI/MACD/
  Bollinger e degradação honesta quando a fonte não responde já vêm de
  lá, nada reimplementado nesta tela).
- Visual: ui/design_system.py (faixa_metricas_html, tabela_html,
  badge_html, rotulo_html, secao, vazio, moeda_html, pct_html,
  variacao_html) - zero hex solto, zero card de SaaS, zero
  `"verde" if x > 0` reinventado.

PRINCÍPIO QUE A SUÍTE PROVA (tests/test_visao_360_tab.py)
---------------------------------------------------------
Dado ausente em QUALQUER seção degrada com motivo explícito - nunca
inventa número, nunca fica em silêncio vazio. Em especial, "nunca
analisado pelo Comitê" (listar_analises_por_ticker devolve []) e "não foi
possível checar se já foi analisado" (Supabase indisponível, devolve None)
são avisos DISTINTOS - confundir os dois diria a um usuário que um ticker
nunca visto pelo Comitê foi conferido e está limpo, quando na verdade a
conferência nem rodou. Mensagem de erro técnico (exceção, SQL, nome de
coluna) nunca vai pra tela do usuário nesta reformulação - só o fato de a
fonte não ter respondido."""

import html
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st
from streamlit.errors import (
    StreamlitInvalidFormCallbackError,
    StreamlitInvalidLayoutContextError,
)

import config
from data.coordenador_central import indicadores_setoriais, premissas_automaticas, valuation_setorial
from data.coordenador_central.persistencia import listar_analises_por_ticker, obter_analise
from data.market_makers import contexto_ticker
from data.prices import obter_cotacao, obter_fundamentos_avancados, obter_indicadores
from data.radar import linha_valuation
from data.research.comparador import cobertura_por_ticker
from ui import coordenador_tab as comite_ui
from ui import design_system as ds
from ui import graficos
from ui import navegacao
from ui.analises_tab import controle_dcf_inline, potencial_pct
from ui.news_tab import render_news_ticker

TZ_SP = ZoneInfo("America/Sao_Paulo")

# Períodos do gráfico de cotação desta tela (pedido do Rodrigo,
# 2026-12-07): só os rótulos diários/semanais de config.PERIODOS_GRAFICO -
# sem 1D/1S (intradiário) de propósito, a Visão 360 é uma tela de análise
# (tese/fundamentos/valuation), não de acompanhamento de pregão minuto a
# minuto (isso já existe em ANÁLISES > Empresas/EQUITY). Mesmos rótulos,
# mesma função de dado - zero período novo inventado aqui.
_PERIODOS_GRAFICO_V360 = ["1M", "3M", "6M", "1A", "5A"]


def _tema_atual(prefs: dict) -> dict:
    """Mesmo padrão de ui/visao_geral.py/ui/mercado_tab.py/ui/macro_tab.py
    (cada módulo que desenha gráfico Plotly tem a sua, 1 linha): tema de
    cores escolhido em CONFIG, com fallback pro ÂMBAR padrão."""
    return config.TEMAS.get(prefs.get("tema"), config.TEMAS["AMBAR"])

# CSS próprio da tela (mesmo padrão de ui/coordenador_tab.py:_injetar_css e
# ui/news_tab.py: classe com prefixo do módulo, injetada uma vez por render).
# Só o que é ESPECÍFICO desta página mora aqui - tudo que se repete em mais
# de uma aba foi pro design system (ui/design_system.py + style.css).
#
# Responsividade (prioridade desktop, mas sem quebrar notebook/tablet): toda
# grade usa `auto-fit`/`flex-wrap`, nunca largura fixa, e o único breakpoint
# é >=1024px - o MESMO "tablet largo" já estabelecido em style.css (ver
# commit "sidebar touch empurra conteudo em tablets largos"), nunca um
# número novo.
_CSS_V360 = """
/* Compensação do -1rem do Streamlit nos blocos de HTML cru desta tela -
   mesma regra (e mesmo motivo medido com Playwright) documentada em
   style.css, seção "COMPENSAÇÃO DO -1rem DO STREAMLIT". Sem isto, o
   elemento seguinte a um destes blocos sobe 16px e fica por cima da
   última linha dele (visto: a faixa de ações rápidas cobrindo a linha de
   status da cotação). */
[data-testid="stMarkdownContainer"] > .v360-cabecalho:last-child,
[data-testid="stMarkdownContainer"] > .v360-veredito:last-child,
[data-testid="stMarkdownContainer"] > .v360-cenarios:last-child,
[data-testid="stMarkdownContainer"] > .v360-texto:last-child,
[data-testid="stMarkdownContainer"] > .v360-nota:last-child { margin-bottom: 1rem; }

/* --- cabeçalho do ativo --- */
.v360-cab { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0.3rem 0.7rem; margin-bottom: 0.35rem; }
.v360-ticker { font-size: 1.5rem; font-weight: 700; color: var(--destaque); letter-spacing: 0.02em; line-height: 1.1; }
.v360-nome { font-size: 0.86rem; color: var(--neutro); min-width: 0; overflow-wrap: anywhere; }
.v360-cab-selos { display: flex; flex-wrap: wrap; gap: 0.3rem; margin-left: auto; }
.v360-preco { font-size: 2rem; font-weight: 700; line-height: 1.05; color: var(--neutro); font-variant-numeric: tabular-nums; }
.v360-preco-var { font-size: 1rem; font-weight: 700; line-height: 1.3; }
.v360-cotacao {
    display: grid; grid-template-columns: minmax(140px, max-content) minmax(120px, max-content) 1fr;
    gap: 0.2rem 1.6rem; align-items: end; margin: 0.15rem 0 0.1rem 0;
}
.v360-cotacao-extra { min-width: 0; }
.v360-status { font-size: 0.64rem; color: var(--cinza); margin-top: 0.3rem; line-height: 1.5; }
@media (max-width: 1023px) {
    .v360-cotacao { grid-template-columns: 1fr; gap: 0.3rem; }
    .v360-cotacao-extra { grid-column: 1; }
    .v360-preco { font-size: 1.6rem; }
    .v360-ticker { font-size: 1.25rem; }
}

/* --- veredito do Comitê: recomendação e confiança nunca no mesmo peso --- */
.v360-veredito { display: grid; grid-template-columns: minmax(260px, 1.1fr) minmax(0, 2fr); gap: 0.4rem 1.5rem; align-items: start; }
.v360-rec { font-size: 1.5rem; font-weight: 700; line-height: 1.1; letter-spacing: 0.02em; }
.v360-conf { display: flex; align-items: center; gap: 0.4rem; margin-top: 0.3rem; }
.v360-conf-barra { display: inline-flex; gap: 2px; }
.v360-conf-passo { width: 14px; height: 5px; background: var(--borda); }
.v360-conf-passo-on { background: currentColor; }
.v360-aviso-confianca {
    font-size: 0.68rem; color: var(--destaque); border-left: 2px solid var(--destaque);
    padding: 0.15rem 0 0.15rem 0.5rem; margin-top: 0.35rem; line-height: 1.45;
}
@media (max-width: 1023px) { .v360-veredito { grid-template-columns: 1fr; } }

/* --- texto analítico: nunca ocupa a largura toda de um terminal largo
   (linha longa demais destrói a legibilidade) --- */
.v360-texto { font-size: 0.78rem; line-height: 1.55; max-width: 78ch; }
.v360-nota { font-size: 0.66rem; color: var(--cinza); line-height: 1.5; margin-top: 0.2rem; }

/* --- cenários de valuation lado a lado --- */
.v360-cenarios { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 0.6rem; margin: 0.3rem 0 0.4rem 0; }
.v360-cenario { border-left: 2px solid var(--borda); padding-left: 0.55rem; min-width: 0; }
.v360-cenario-base { border-left-color: var(--destaque); }
.v360-cenario-valor { font-size: 1.05rem; font-weight: 700; font-variant-numeric: tabular-nums; }

/* --- lista de especialistas (coluna esquerda do aprofundamento) --- */
.st-key-v360_especialista [role="radiogroup"] { gap: 0.1rem; }
.st-key-v360_especialista label p { font-size: 0.72rem !important; }

/* --- seletores (fita de ticker e seções de aprofundamento): mesma
   linguagem da subnavegação do app (texto + sublinhado âmbar, sem caixa
   preenchida), escopada por chave de container pra não afetar os pills de
   filtro de outras abas. Ver .st-key-nav_sub em style.css. --- */
.st-key-v360_aprofundar [data-testid="stButtonGroup"] { gap: 0.1rem !important; border-bottom: 1px solid var(--borda); }
.st-key-v360_aprofundar [data-testid="stButtonGroup"] button {
    background-color: transparent !important; border: none !important;
    border-bottom: 2px solid transparent !important; box-shadow: none !important;
    border-radius: 0 !important; color: var(--cinza) !important; font-size: 0.7rem !important;
    letter-spacing: 0.04em; padding: 0.3rem 0.75rem !important; min-height: 32px !important;
    flex: 0 0 auto !important; white-space: nowrap;
}
.st-key-v360_aprofundar [data-testid="stButtonGroup"] button:hover { color: var(--destaque) !important; }
.st-key-v360_aprofundar [data-testid="stButtonGroup"] button[aria-checked="true"],
.st-key-v360_aprofundar [data-testid="stButtonGroup"] button[aria-pressed="true"] {
    background-color: transparent !important; border-bottom: 2px solid var(--destaque) !important;
    color: var(--destaque) !important; font-weight: 600;
}
/* ações rápidas: botões de vínculo discretos, não uma fileira de CTAs.
   Cada coluna encolhe pro tamanho do próprio botão (`flex: 0 0 auto`) e a
   fileira quebra linha quando não couber - com as colunas padrão do
   Streamlit (largura igual) o rótulo era cortado em telas de 1024px
   ("Fundamentos ↗" virava "Fundament…", medido no Playwright) e ficava
   esticado em telas largas. */
.st-key-v360_acoes [data-testid="stHorizontalBlock"] {
    flex-wrap: wrap !important;
    gap: 0.3rem !important;
}
.st-key-v360_acoes [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
    flex: 0 0 auto !important;
    width: auto !important;
    min-width: 0 !important;
}
.st-key-v360_acoes button {
    background-color: transparent !important; border: 1px solid var(--borda) !important;
    border-radius: 0 !important; color: var(--cinza) !important; font-size: 0.66rem !important;
    padding: 0.15rem 0.4rem !important; min-height: 26px !important;
}
.st-key-v360_acoes button:hover { color: var(--destaque) !important; border-color: var(--destaque) !important; }
"""


def _injetar_css():
    st.markdown(f"<style>{_CSS_V360}</style>", unsafe_allow_html=True)
    # blocos reaproveitados de COMITÊ emitem markup .coord-* - sem o CSS
    # daquele módulo eles renderizariam sem estilo nesta tela (bug real
    # corrigido nesta missão, ver coordenador_tab.injetar_css).
    comite_ui.injetar_css()


# ============================================================
# Carga de dados - cada fonte isolada, cada falha com motivo próprio.
# ============================================================

def _nome_empresa(ticker: str) -> str | None:
    """Nome de exibição da empresa - delega pra ui/coordenador_tab.py
    (cascata config.TICKER_NOME -> obter_nome_yf cacheado 24h). Esta tela
    tinha uma CÓPIA dessa cascata até 2026-11-26; agora é a função pública
    de lá, uma implementação só."""
    ticker = (ticker or "").strip().upper()
    if not ticker:
        return None
    try:
        return comite_ui.nome_empresa_exibicao(ticker)
    except Exception:
        return None


@st.cache_data(ttl=90, show_spinner=False)
def _contexto_cacheado(ticker: str) -> dict:
    """Catalisadores confirmados/estimados dos próximos 60 dias, mudanças
    de tese/CVM recentes e alertas de qualidade do indicador, pro bloco
    "Momento atual" - data/market_makers.py:contexto_ticker, a MESMA
    função que RADAR já usa por ticker (nenhum coletor novo).

    Cache na camada de UI (data/market_makers.py não importa Streamlit de
    propósito - é usado também fora de sessão, pelo Morning Call), mesmo
    TTL de ui/analises_tab.py:_analise_ticker_cacheada. NÃO usa
    `analise_ticker` (que embrulha este mesmo contexto) de propósito:
    aquela função também dispara comparaveis_setor (N consultas yfinance,
    1 por par do setor) e a série trimestral da CVM - custo que o projeto
    só paga sob demanda, nunca no primeiro render de uma página."""
    return contexto_ticker(ticker)


@st.cache_data(ttl=90, show_spinner=False)
def _carregar_comite(ticker: str) -> dict:
    """Última análise do Comitê já persistida pra este ticker, como um
    estado explícito - nunca um `None` ambíguo:

    - "ok": `consolidado` disponível (+ metadados da execução).
    - "nunca": a fonte respondeu e não existe análise deste ticker.
    - "indisponivel": a fonte NÃO respondeu - não se sabe se existe.
    - "erro": a execução mais recente terminou em erro.
    - "sem_resultado": existe execução, ainda sem consolidado (em
      andamento).

    Zero execução nova é disparada daqui (só leitura do que o Comitê já
    persistiu), e os 5 estados têm mensagem própria na tela - "nunca" e
    "indisponivel" jamais compartilham texto (ver docstring do módulo).

    Cacheado (mesmo TTL de `_contexto_cacheado` acima): Streamlit
    reexecuta o script inteiro em cada interação de widget (clique no
    segmented-control, edição de premissa do DCF), e `limite=12`
    (antes `limite=1`) trouxe 12x mais linhas do Supabase por leitura -
    sem cache, toda interação da tela disparava essa leitura maior de
    novo. TTL curto de propósito: não precisa ficar eternamente fresco,
    só não pode recarregar em todo rerun de widget."""
    try:
        analises = listar_analises_por_ticker(ticker, limite=12)
    except Exception:
        analises = None
    if analises is None:
        return {"estado": "indisponivel", "analises": []}
    if not analises:
        return {"estado": "nunca", "analises": []}

    analise_id = (analises[0] or {}).get("id")
    analise = obter_analise(analise_id) if analise_id else None
    if analise is None:
        return {"estado": "indisponivel", "analises": analises}
    if analise.get("status") == "ERRO":
        return {
            "estado": "erro", "analises": analises, "analise": analise,
            "motivo": analise.get("erro") or "motivo não especificado",
        }
    consolidado = analise.get("resultado")
    if not consolidado:
        return {"estado": "sem_resultado", "analises": analises, "analise": analise}
    return {"estado": "ok", "analises": analises, "analise": analise, "consolidado": consolidado}


def _analista(consolidado: dict, analista_id: str) -> dict | None:
    """1 parecer específico dentro do consolidado (ex.: "model_builder",
    "market_researcher") - só leitura, nunca altera o dict."""
    analistas = ((consolidado or {}).get("pareceres_analistas") or {}).get("analistas") or []
    return next((a for a in analistas if a.get("id") == analista_id), None)


def _reais(valor, fmt: str, fallback: str = "—", moeda: str = "R$", casas: int = 2) -> str:
    """Valor monetário no formato de número que o USUÁRIO escolheu
    (prefs["formato_numerico"], BR ou US) - atalho local pra
    `design_system.moeda_html(..., formato=fmt)`, que esta tela chama
    dezenas de vezes. Nunca formata número aqui; só repassa."""
    return ds.moeda_html(valor, moeda, casas=casas, fallback=fallback, formato=fmt)


def _escolha_estavel(chave_widget: str, opcoes: list, padrao: str) -> tuple:
    """Mesma proteção que app.py:_escolha_estavel: `st.segmented_control`
    devolve None quando o usuário clica de novo na opção já selecionada -
    sem isto, reclicar a seção aberta jogaria o usuário de volta pra
    primeira. Devolve (ultima_escolha_valida, chave_de_memoria)."""
    chave_memoria = chave_widget + "_valido"
    ultimo = st.session_state.get(chave_memoria, padrao)
    return (ultimo if ultimo in opcoes else padrao), chave_memoria


# ============================================================
# BLOCO A - Cabeçalho do ativo: identidade + cotação dominante + status.
# ============================================================

_PREFIXO_STATUS_COTACAO = {
    "TEMPO REAL": ds.NIVEL_OK,
    "ATRASADA": ds.NIVEL_ALERTA,
    "CACHE": ds.NIVEL_ALERTA,
}


def _selo_status_cotacao(tipo_cotacao: str | None) -> str:
    """Selo do status da cotação a partir do PRÓPRIO rótulo que
    data/prices.py:obter_cotacao devolve (hoje "ATRASADA (Yahoo Finance;
    atraso pode variar)") - lê a primeira palavra-chave e escolhe o nível
    do selo; rótulo desconhecido cai em neutro em vez de afirmar tempo
    real. Nunca inventa "tempo real" quando a fonte não garante isso."""
    texto = str(tipo_cotacao or "").strip()
    if not texto:
        return ds.badge_html("ORIGEM NÃO INFORMADA", ds.NIVEL_NEUTRO)
    rotulo = texto.split("(")[0].strip().rstrip(";").upper() or texto.upper()
    nivel = next((n for p, n in _PREFIXO_STATUS_COTACAO.items() if rotulo.startswith(p)), ds.NIVEL_NEUTRO)
    return ds.badge_html(rotulo, nivel)


def _hora_consulta(cotacao_em: str | None) -> str | None:
    """Hora da consulta (horário de Brasília) a partir do ISO que
    obter_cotacao grava - `cotacao_em` é a hora da CONSULTA, não a do
    último negócio (fast_info não expõe isso), e o rótulo na tela diz
    exatamente isso."""
    if not cotacao_em:
        return None
    try:
        quando = datetime.fromisoformat(str(cotacao_em).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    try:
        return quando.astimezone(TZ_SP).strftime("%d/%m %H:%M")
    except (ValueError, OverflowError):
        return None


def _render_cabecalho(ticker: str, linha: dict | None, prefs: dict):
    """Identidade do ativo + cotação, com o PREÇO visualmente dominante
    (pedido explícito: ticker, nome e preço não podem ficar perdidos em
    elementos pequenos). Hierarquia: 1) ticker/nome, 2) preço, 3)
    variação, 4) status da cotação, 5) complementares (máx/mín, volume,
    52 semanas, setor/mercado).

    Emitido como UM bloco de HTML (sem widget do Streamlit no meio) de
    propósito: é a única forma de garantir o alinhamento exato entre preço
    e variação na mesma linha de base - st.columns introduz gaps próprios
    e quebra esse alinhamento em telas estreitas."""
    fmt = prefs["formato_numerico"]
    nome = _nome_empresa(ticker)
    try:
        cot = obter_cotacao(ticker)
    except Exception as exc:
        # motivo técnico fica no log, nunca na tela (regra da missão)
        print(f"[visao_360] cotação indisponível pra {ticker}: {exc!r}")
        cot = {"erro": "fonte de cotação não respondeu"}

    selos = []
    info = config.info_ativo(ticker) or {}
    # moeda do ATIVO (não a do usuário/formato) - ativos US (NVDA/AAPL/MSFT
    # cadastrados em config.ATIVOS_CADASTRO_US) têm moeda="USD" aqui; o
    # resto do app (B3) cai no default "BRL" já embutido em info_ativo().
    # `_reais()` quer o SÍMBOLO ("R$"/"US$", mesmo padrão das outras 10
    # chamadas desta tela na seção VALUATION); `formatar_valor_mercado`
    # quer o CÓDIGO ("BRL"/"USD" - ver sua assinatura em config.py).
    moeda_cod = info.get("moeda") or "BRL"
    moeda_simb = config.PREFIXO_MOEDA.get(moeda_cod, "R$")
    mercado = info.get("mercado") or info.get("pais")
    if mercado:
        selos.append(ds.badge_html(str(mercado), ds.NIVEL_NEUTRO))
    setor = (linha or {}).get("setor") or config.IBOVESPA_SETORES.get(ticker)
    if setor:
        selos.append(ds.badge_html(str(setor), ds.NIVEL_NEUTRO))
    selos.append(_selo_status_cotacao(None if cot.get("erro") else cot.get("tipo_cotacao")))
    if cot.get("erro"):
        selos.append(ds.badge_html("COTAÇÃO INDISPONÍVEL", ds.NIVEL_ERRO))

    identidade = (
        "<div class='v360-cab'>"
        f"<span class='v360-ticker'>{html.escape(ticker)}</span>"
        + (f"<span class='v360-nome'>{html.escape(nome)}</span>" if nome else "")
        + f"<span class='v360-cab-selos'>{''.join(selos)}</span></div>"
    )

    if cot.get("erro"):
        st.markdown(
            "<div class='v360-cabecalho'>" + identidade
            + "<div class='v360-cotacao'><div>" + ds.rotulo_html("PREÇO")
            + "<div class='v360-preco'>—</div></div></div>"
            + "<div class='v360-status'>Preço atual indisponível agora: a fonte de cotação "
              "(Yahoo Finance) não respondeu nesta consulta. As demais seções desta tela "
              "continuam válidas - elas não dependem da cotação do momento.</div></div>",
            unsafe_allow_html=True,
        )
        return

    extras = []
    if cot.get("maxima_dia") is not None or cot.get("minima_dia") is not None:
        extras.append((
            "MÁX/MÍN DIA",
            _reais(cot.get("maxima_dia"), fmt, moeda=moeda_simb) + " / "
            + _reais(cot.get("minima_dia"), fmt, moeda=moeda_simb),
        ))
    if cot.get("volume") is not None:
        extras.append(("VOLUME", ds.numero_financeiro_html(cot["volume"], 0, fmt)))
    if cot.get("maxima_52s") is not None or cot.get("minima_52s") is not None:
        extras.append((
            "52 SEMANAS",
            _reais(cot.get("minima_52s"), fmt, moeda=moeda_simb) + " / "
            + _reais(cot.get("maxima_52s"), fmt, moeda=moeda_simb),
        ))
    if (linha or {}).get("valor_mercado") is not None:
        extras.append((
            "VALOR DE MERCADO",
            html.escape(config.formatar_valor_mercado(linha["valor_mercado"], fmt, moeda=moeda_cod)),
        ))

    variacao_abs = cot.get("variacao")
    bloco_variacao = (
        f"<div class='v360-preco-var {ds.classe_sinal(cot['variacao_pct'])}'>"
        + (ds.numero_financeiro_html(variacao_abs, 2, fmt, com_sinal=True) + " "
           if isinstance(variacao_abs, (int, float)) else "")
        + ds.variacao_html(cot["variacao_pct"], fmt) + "</div>"
    )
    hora = _hora_consulta(cot.get("cotacao_em"))
    st.markdown(
        "<div class='v360-cabecalho'>" + identidade
        + "<div class='v360-cotacao'>"
        + "<div>" + ds.rotulo_html("PREÇO")
        + f"<div class='v360-preco'>{_reais(cot.get('preco'), fmt, moeda=moeda_simb)}</div></div>"
        + "<div>" + ds.rotulo_html("VARIAÇÃO DO DIA") + bloco_variacao + "</div>"
        # minimo=168: "MÁX/MÍN DIA" e "52 SEMANAS" são valores COMPOSTOS
        # ("R$ 38,94 / R$ 37,80") e o número nunca quebra linha - medido a
        # 1024px, com uma coluna menor o segundo valor era cortado com
        # reticências e o usuário perdia a mínima do dia.
        + f"<div class='v360-cotacao-extra'>{ds.faixa_metricas_html(extras, minimo=168)}</div>"
        + "</div>"
        + "<div class='v360-status'>"
        + html.escape(str(cot.get("tipo_cotacao") or "Origem da cotação não informada"))
        + (f" · consultado em {html.escape(hora)} (horário de Brasília)" if hora else "")
        + ". O horário é o da CONSULTA, não o do último negócio.</div></div>",
        unsafe_allow_html=True,
    )


def _render_grafico_cotacao(ticker: str, prefs: dict):
    """Gráfico de cotação do ativo (pedido do Rodrigo, 2026-12-07: a Visão
    360 mostrava o preço só como número estático no cabeçalho, sem a
    evolução histórica que dá contexto pra qualquer leitura de tese/
    valuation). Reaproveita o MESMO componente compartilhado de
    ui/graficos.py:renderizar_grafico_preco - a mesma função que já
    alimenta o gráfico principal da VISÃO GERAL e de ANÁLISES > Empresas/
    EQUITY - então nenhum dado novo é buscado e nenhuma lógica de gráfico
    é duplicada aqui: mesma fonte (data/prices.py:obter_historico, com
    fallback honesto - `st.warning` próprio, nunca gráfico vazio/quebrado -
    quando a rede não responde ou o ticker não tem histórico suficiente),
    mesmo seletor de período, e os MESMOS indicadores técnicos opcionais
    (Bandas de Bollinger/RSI/MACD, `st.pills` inline, desligados por
    padrão) que a função já oferece a qualquer chamador - nenhum parâmetro
    novo precisou ser criado em ui/graficos.py pra isso.

    Funciona pra qualquer ticker cadastrado (B3 ou os pilotos US -
    NVDA/AAPL/MSFT -, bancos/seguradoras incluídos): o componente não
    distingue setor nem moeda, só o histórico de preço em si."""
    tema = _tema_atual(prefs)
    graficos.renderizar_grafico_preco(
        ticker, prefs, tema, key_prefix="v360_grafico",
        periodos=_PERIODOS_GRAFICO_V360, periodo_padrao="6M", altura=380,
        permitir_comparar_ibov=False, permitir_mm=False, mostrar_stats_periodo=True,
    )


def _render_acoes_rapidas(ticker: str):
    """Ações rápidas = só vínculos pra funcionalidades que JÁ existem
    (nunca um botão decorativo): o detalhe de cada área continua na área
    dela, esta tela é o ponto de partida. Mesmo mecanismo de
    ui/navegacao.py:link usado pelo resto do app."""
    destinos = [
        ("Notícias ↗", "noticias", "empresas"),
        ("Research ↗", "research", "feed"),
        ("Fundamentos ↗", "analises", "fundamentos"),
        ("Valuation ↗", "valuation", "parecer"),
        ("Comitê ↗", "comite", "historico"),
    ]
    with st.container(key="v360_acoes"):
        # 1 coluna por destino; a LARGURA de cada uma é resolvida no CSS
        # (ver _CSS_V360, ".st-key-v360_acoes"): cada coluna encolhe pro
        # tamanho do botão e a fileira quebra linha quando precisa. Com as
        # colunas de largura igual do Streamlit, os botões ficavam gigantes
        # a 1920px e com o rótulo cortado a 1024px.
        colunas = st.columns(len(destinos))
        for coluna, (rotulo, area, sub) in zip(colunas, destinos):
            with coluna:
                # sem width="stretch": o botão fica do tamanho do próprio
                # rótulo (medido a 1024px, esticado ele cortava
                # "Fundamentos ↗" em "Fundament…"), e a coluna extra no fim
                # mantém todos agrupados à esquerda em telas largas.
                navegacao.link(
                    rotulo, area, sub, chave=f"v360_acao_{area}_{sub}_{ticker}", ticker=ticker,
                )


def _workbook_excel_bytes(ticker: str, consolidado: dict | None) -> bytes:
    # import tardio (mesmo motivo de jobs.morning_call_pdf em
    # ui/morning_call_tab.py): openpyxl/jobs.export_excel só carregam
    # quando alguém realmente clica em exportar, não em todo rerun da
    # tela.
    from jobs.export_excel import gerar_workbook_ticker

    return gerar_workbook_ticker(ticker, consolidado=consolidado)


def _render_exportar_excel(ticker: str, consolidado: dict | None):
    """Botão "EXPORTAR PARA EXCEL (.XLSX)" - workbook institucional com as
    8 abas de dado real (Resumo/Histórico/Indicadores/Research/Premissas/
    DCF/Cenários/Sensibilidade), ver jobs/export_excel.py. Gera sob
    demanda (clique), nunca em todo rerun: montar o workbook chama rede de
    verdade (yfinance, research das casas) - mesmo padrão em dois passos
    (GERAR depois BAIXAR) já usado em ui/morning_call_tab.py pro PDF, pra
    não recomputar a cada interação de outro widget da tela."""
    chave_bytes = f"v360_xlsx_bytes_{ticker}"
    chave_em = f"v360_xlsx_em_{ticker}"
    with st.container(key="v360_exportar_excel"):
        tem_arquivo = bool(st.session_state.get(chave_bytes))
        rotulo = "ATUALIZAR EXCEL (.XLSX)" if tem_arquivo else "EXPORTAR PARA EXCEL (.XLSX)"
        # Mesma defesa de ui/navegacao.py:link() (ver docstring dela): em
        # suíte completa (milhares de execuções de AppTest no mesmo
        # processo), o Streamlit 1.64 as vezes acusa current_form_id()
        # não-vazio pra um st.button() que não está literalmente dentro de
        # nenhum st.form() deste script (confirmado na prática - zero
        # st.form em ui/visao_360_tab.py, e o mesmo botão roda limpo
        # isolado ou em combinações pequenas; só aparece em escala). Sem
        # este try/except um hiccup de estado do runtime de teste/produção
        # faz a tela INTEIRA (Veredito, Fundamentos, Valuation...) cair,
        # não só o botão - exatamente o que nunca pode acontecer aqui.
        try:
            clicado = st.button(rotulo, key=f"v360_xlsx_btn_{ticker}")
        except (StreamlitInvalidFormCallbackError, StreamlitInvalidLayoutContextError) as exc:
            print(f"[visao_360] st.button de exportar Excel recusado (contexto de form espúrio) pra {ticker}: {exc!r}")
            st.caption(
                "Exportação para Excel indisponível nesta execução (hiccup de renderização) - "
                "atualize a página e tente de novo."
            )
            clicado = False
        if clicado:
            with st.spinner("Montando o workbook (.xlsx) - cotação, indicadores, research e DCF..."):
                try:
                    dados = _workbook_excel_bytes(ticker, consolidado)
                    st.session_state[chave_bytes] = dados
                    st.session_state[chave_em] = datetime.now()
                except Exception as exc:
                    print(f"[visao_360] export_excel falhou pra {ticker}: {exc!r}")
                    st.error(
                        "Não foi possível gerar o Excel agora (alguma fonte de dados não respondeu). "
                        "Tente novamente em alguns instantes."
                    )
        dados = st.session_state.get(chave_bytes)
        if dados:
            gerado_em = st.session_state.get(chave_em)
            if gerado_em:
                st.caption(f"Workbook gerado em {gerado_em.strftime('%d/%m/%Y às %H:%M:%S')}.")
            st.download_button(
                "BAIXAR EXCEL (.XLSX)", dados,
                file_name=f"pregao-{ticker.lower()}-{datetime.now().strftime('%Y-%m-%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"v360_xlsx_baixar_{ticker}",
            )


# ============================================================
# BLOCO B - Veredito do Comitê (resumo executivo da decisão).
# ============================================================

_NIVEL_CONFIANCA = {"ALTA": (3, ds.NIVEL_OK), "MEDIA": (2, ds.NIVEL_ALERTA),
                    "BAIXA": (1, ds.NIVEL_ERRO), "INSUFICIENTE": (0, ds.NIVEL_NEUTRO)}

_COR_NIVEL = {ds.NIVEL_OK: "var(--alta)", ds.NIVEL_ALERTA: "var(--destaque)",
              ds.NIVEL_ERRO: "var(--baixa)", ds.NIVEL_NEUTRO: "var(--cinza)"}


def _barra_confianca_html(categoria: str) -> str:
    """Confiança como MEDIDOR (3 passos preenchidos conforme a
    categoria), ao lado do selo textual - é o que separa visualmente
    "confiança" de "recomendação" em vez de duas palavras do mesmo
    tamanho lado a lado (pedido explícito: "COMPRA / CONFIANÇA BAIXA"
    nunca pode passar a mesma sensação de segurança de uma recomendação
    com evidência robusta). Nenhuma categoria nova é inventada: são as 4
    que data/coordenador_central/consolidacao.py:_confianca já devolve."""
    passos, nivel = _NIVEL_CONFIANCA.get(str(categoria or "").upper(), (0, ds.NIVEL_NEUTRO))
    blocos = "".join(
        f"<span class='v360-conf-passo{' v360-conf-passo-on' if i < passos else ''}'></span>"
        for i in range(3)
    )
    return (
        f"<div class='v360-conf' style='color:{_COR_NIVEL[nivel]};'>"
        f"{comite_ui.badge_confianca_html(categoria)}"
        f"<span class='v360-conf-barra'>{blocos}</span></div>"
    )


def _cobertura_comite(consolidado: dict) -> dict:
    """CONTAGEM de cobertura do veredito (campo pedido explicitamente):
    quantos especialistas acionados de fato produziram um parecer com
    recomendação, de quantos no total.

    "Produziu análise" = o parecer existe e a recomendação dele não é
    "INSUFICIENTE" (o rótulo que data/coordenador_central/pareceres.py já
    usa pra "sem base pra opinar"). É LEITURA do que o Comitê gravou -
    esta tela não cria um critério de qualidade novo nem reclassifica
    nenhum parecer; `especialistas_sem_parecer` existe pra o painel de
    evidências dizer QUEM ficou sem base, nunca pra esconder isso.

    CAMADA DIFERENTE de "especialista(s) acionado(s)" (confiança/resumo
    executivo, ver data/coordenador_central/consolidacao.py:_confianca e
    _resumo_executivo) - achado real de confusão na tela (BPAC11,
    auditoria 2026-12-07): as duas contagens ficam próximas e PARECEM a
    mesma pergunta, mas não são.

    `n_total` aqui é FIXO em 7 (os 7 papéis/assentos do Comitê que
    pareceres.montar_pareceres sempre preenche: market_researcher,
    earnings_reviewer, valuation_comparables, macro_analyst,
    model_builder, valuation_reviewer, bear_case - ver pareceres.py:
    `analistas` sempre tem esses 7 itens, mesmo quando o papel não teve
    dado pra opinar e o parecer dele sai "INSUFICIENTE").

    O "de 6" (ou outro N) do resumo executivo/confiança é a CAMADA DE
    COLETA DE DADOS: quantos especialistas foram de fato ACIONADOS nesta
    rodada (resultados de executor.py, que pode variar por ticker -
    ex.: model_builder/valuation_reviewer entram como "pulado" quando
    bloqueados por dado ausente, encolhendo esse denominador). Os dois
    números medem coisas genuinamente diferentes (papéis fixos do
    Comitê x chamadas de coleta de dado realmente disparadas) - não é
    bug de cálculo, é falta de rótulo que deixe isso claro lado a lado;
    por isso a correção aqui é só de rótulo/nota (ver chamadas abaixo),
    nunca de lógica."""
    analistas = ((consolidado or {}).get("pareceres_analistas") or {}).get("analistas") or []
    com_parecer, sem_parecer = [], []
    for analista in analistas:
        nome = str(analista.get("nome") or analista.get("id") or "especialista")
        if str(analista.get("recomendacao") or "INSUFICIENTE").upper() == "INSUFICIENTE":
            sem_parecer.append(nome)
        else:
            com_parecer.append(nome)
    return {
        "n_com_parecer": len(com_parecer), "n_total": len(analistas),
        "especialistas_com_parecer": com_parecer, "especialistas_sem_parecer": sem_parecer,
    }


# Rótulo de exibição dos 3 preços-alvo de `sinal_comite` - FONTE ÚNICA.
# _render_veredito e _render_valuation mostram os 3 MESMOS campos (vêm
# do mesmo dict, sem nenhum cálculo novo) em 2 lugares diferentes da
# tela; antes desta correção cada função tinha seu próprio texto
# literal e os rótulos divergiam entre si pro mesmo número (achado de
# revisão independente). Qualquer rótulo novo pros 3 campos entra aqui,
# nunca como string solta dentro de uma das 2 funções.
_ROTULO_PRECO_ALVO = {
    # "MODELO", não "DCF": `preco_alvo_modelo` tem DOIS caminhos de origem
    # na consolidação (DCF do Model Builder e, quando ele não roda, o
    # fallback legado da estimativa mecânica por P/L setorial). Rotular o
    # campo como "DCF" fazia a tela afirmar um método que podia não ser o
    # que produziu aquele número - mesma autocontradição apontada pela
    # revisão independente da PR #372 na nota de modelo abaixo. O método
    # REAL de cada análise aparece logo abaixo da faixa, vindo de
    # `sinal_comite["metodo_preco_alvo_modelo"]`.
    "preco_alvo_modelo": "PREÇO JUSTO · MODELO",
    "preco_alvo_pl_setorial": "REFERÊNCIA · P/L SETORIAL",
    "preco_alvo_consenso": "CONSENSO DAS CASAS",
}


# Regra de corte do score, copiada do ÚNICO lugar que a aplica
# (data/research/sinal.py:calcular_sinal_comite) pra poder ser EXIBIDA -
# nunca reaplicada aqui (esta tela não decide recomendação nenhuma).
_LIMIAR_SCORE_COMPRA = 4
_MINIMO_DIMENSOES_SCORE = 3


def _render_score_detalhado(sinal: dict, confianca: dict):
    """Como o score foi formado - item 14 do pedido ("precisa ser
    transparente: quais dimensões avaliadas, peso de cada uma, critérios,
    como dado ausente afeta o score").

    Nada aqui é calculado: `criterios` (grupo, pontos, justificativa,
    fonte), `dimensoes_avaliadas` e `dimensoes_nao_avaliadas` já vêm
    prontos do consolidado. Achado real da auditoria de 2026-11-28: esses
    campos SEMPRE existiram em `sinal_comite` e NENHUMA tela do app os
    lia (confirmado por grep em ui/*.py) - o usuário via "SCORE 5" sem
    nenhuma forma de saber de onde vinha, que é exatamente a reclamação
    do item 14. Em BBSE3 o +5 vinha de 4 critérios de rentabilidade/
    caixa e de nenhum de valuation ou crescimento.

    Fica num expander: é aprofundamento de quem quer auditar o número,
    não informação de primeira leitura (regra de UX: conclusão primeiro,
    aprofundamento opcional)."""
    criterios = [c for c in (sinal.get("criterios") or []) if isinstance(c, dict)]
    nao_avaliadas = [str(d) for d in (confianca.get("dimensoes_nao_avaliadas") or [])]
    if not criterios and not nao_avaliadas:
        return

    score = sinal.get("score")
    n_dimensoes = sinal.get("dimensoes_avaliadas")
    titulo = "Como o score foi calculado"
    if score is not None and n_dimensoes is not None:
        titulo += f" ({score:+d} em {n_dimensoes} dimensão(ões))"
    with st.expander(titulo):
        if criterios:
            st.markdown(
                ds.tabela_html(
                    [("Dimensão", "e"), ("Pontos", "d"), ("Leitura", "e"), ("Fonte", "e")],
                    [[
                        (html.escape(str(c.get("grupo") or "—")), "e"),
                        (f"<span class='{ds.classe_sinal(c.get('pontos'))}'>"
                         + html.escape(f"{int(c['pontos']):+d}" if isinstance(c.get("pontos"), int) else "—")
                         + "</span>", "d"),
                        (html.escape(str(c.get("justificativa") or "—")), "e"),
                        (html.escape(str(c.get("fonte") or "—")), "e"),
                    ] for c in criterios],
                    min_largura=640,
                ),
                unsafe_allow_html=True,
            )
        # "Como dado ausente afeta o score" (pedido literal): dimensão que
        # não pôde ser avaliada não pontua - nem a favor, nem contra.
        if nao_avaliadas:
            ds.secao("Dimensões que não entraram no score", f"{len(nao_avaliadas)} de "
                     f"{len(criterios) + len(nao_avaliadas)}")
            ds.lista_compacta(html.escape(d) for d in nao_avaliadas)
            st.markdown(
                "<div class='v360-nota'>Dimensão sem dado disponível não pontua — nem a favor, nem "
                "contra. O score é a SOMA do que pôde ser avaliado, então um papel com menos "
                "dimensões cobertas tem um score menos informativo que outro com todas, mesmo que o "
                "número final seja parecido.</div>",
                unsafe_allow_html=True,
            )
        st.markdown(
            f"<div class='v360-nota'>Regra de corte (data/research/sinal.py, não reaplicada aqui): "
            f"score ≥ +{_LIMIAR_SCORE_COMPRA} → COMPRA · score ≤ −{_LIMIAR_SCORE_COMPRA} → VENDA · "
            f"entre os dois → NEUTRO. Menos de {_MINIMO_DIMENSOES_SCORE} dimensões avaliadas → "
            "INSUFICIENTE (sem sinal direcional), e fundamento marcado como desatualizado bloqueia "
            "o sinal direcional. O score NÃO inclui DCF, preço justo nem preço-alvo de casa — é só "
            "o saldo dos indicadores acima.</div>",
            unsafe_allow_html=True,
        )


def _render_resumo_executivo_detalhado(consolidado: dict):
    """Item 5 do pedido ("Visão 360 - expor dados ocultos", 2026-12-18):
    síntese real da análise - tese central, fatores positivos/riscos,
    qualidade financeira/operacional, avaliação intrínseca e divergências
    entre modelos. Tudo lido de `consolidado['resumo_executivo_
    detalhado']`, já montado por data/coordenador_central/
    consolidacao.py:montar_resumo_executivo_detalhado (determinístico,
    zero IA nova) - nunca recalculado aqui.

    Fica num expander: complementa (nunca substitui) a frase de
    cobertura de `consolidado['resumo_executivo']` já exibida acima -
    quem quer só o veredito rápido não precisa abrir isto."""
    detalhado = consolidado.get("resumo_executivo_detalhado")
    if not isinstance(detalhado, dict) or detalhado.get("disponivel") is False:
        return
    with st.expander("Síntese detalhada da análise"):
        st.markdown(f"<div class='v360-texto'>{html.escape(str(detalhado.get('tese_central') or ''))}</div>",
                    unsafe_allow_html=True)

        divergencia = detalhado.get("divergencias_entre_modelos") or {}
        if divergencia.get("disponivel") and divergencia.get("texto"):
            nivel_cor = "var(--destaque)" if divergencia.get("divergente") else "var(--cinza)"
            st.markdown(
                f"<div class='v360-aviso-confianca' style='color:{nivel_cor}; border-left-color:{nivel_cor};'>"
                f"{html.escape(str(divergencia['texto']))}</div>",
                unsafe_allow_html=True,
            )
        elif divergencia.get("motivo"):
            st.markdown(
                f"<div class='v360-nota'>Divergência entre motores de preço-alvo não avaliada: "
                f"{html.escape(str(divergencia['motivo']))}</div>",
                unsafe_allow_html=True,
            )

        positivos = [str(p) for p in (detalhado.get("fatores_positivos") or [])]
        riscos = [str(r) for r in (detalhado.get("riscos") or [])]
        if positivos:
            ds.subtitulo("Fatores positivos")
            ds.lista_compacta(html.escape(p) for p in positivos)
        if riscos:
            ds.subtitulo("Riscos e pontos de atenção")
            ds.lista_compacta(html.escape(r) for r in riscos)

        qualidade = detalhado.get("qualidade_financeira_operacional") or {}
        if qualidade.get("texto"):
            ds.subtitulo("Qualidade financeira/operacional")
            st.markdown(f"<div class='v360-nota'>{html.escape(str(qualidade['texto']))}</div>",
                        unsafe_allow_html=True)

        premissas = [str(p) for p in (detalhado.get("premissas_mais_influentes") or [])]
        if premissas:
            ds.subtitulo("Premissas que mais influenciam o valuation")
            ds.lista_compacta(html.escape(p) for p in premissas)

        if detalhado.get("nota_metodologica"):
            st.markdown(
                f"<div class='v360-nota'>{html.escape(str(detalhado['nota_metodologica']))}</div>",
                unsafe_allow_html=True,
            )


def _render_veredito(ticker: str, comite: dict, prefs: dict):
    """Resumo executivo do Comitê no topo da tela: RECOMENDAÇÃO,
    CONFIANÇA, PREÇO-ALVO, POTENCIAL, SCORE e COBERTURA - organizados em
    2 colunas (o "o quê" à esquerda, os números à direita) em vez de 6
    cards competindo entre si.

    Nenhum valor é recalculado: tudo vem de `consolidado["sinal_comite"]`
    e `["confianca"]`. Os 4 estados sem veredito (nunca analisado, fonte
    indisponível, execução com erro, execução sem consolidado) têm texto
    próprio e sempre oferecem o CTA de executar o Comitê."""
    estado = comite["estado"]
    if estado != "ok":
        if estado == "indisponivel":
            st.warning(
                f"Não foi possível verificar se {html.escape(ticker)} já foi analisado pelo Comitê agora "
                "(Supabase indisponível no momento) — isto é diferente de 'nunca analisado': a conferência "
                "não rodou, não se sabe ainda se existe uma análise ou não."
            )
        elif estado == "nunca":
            st.info(f"O Comitê ainda não analisou {html.escape(ticker)} nesta instalação.")
        elif estado == "erro":
            st.error(
                "A análise mais recente deste ticker terminou em erro: "
                f"{html.escape(str(comite.get('motivo')))}."
            )
        else:
            st.info("A análise mais recente deste ticker ainda não tem resultado consolidado "
                    "(pode estar em andamento).")
        navegacao.link(
            "Executar Comitê para este ticker ↗", "comite", "visao-geral",
            chave=f"v360_executar_comite_{ticker}", ticker=ticker,
        )
        return

    fmt = prefs["formato_numerico"]
    consolidado = comite["consolidado"]
    sinal = consolidado.get("sinal_comite") or {}
    confianca = consolidado.get("confianca") or {}
    recomendacao = str(sinal.get("sinal") or "INSUFICIENTE")
    categoria_confianca = str(confianca.get("categoria") or "INSUFICIENTE").upper()
    cobertura = _cobertura_comite(consolidado)
    moeda = sinal.get("moeda_preco_alvo_modelo") or "R$"
    upside = sinal.get("upside_modelo_pct")

    esquerda = (
        ds.rotulo_html("RECOMENDAÇÃO DO COMITÊ")
        + f"<div class='v360-rec' style='color:{comite_ui.cor_recomendacao(recomendacao)};'>"
        + html.escape(recomendacao) + "</div>"
        + _barra_confianca_html(categoria_confianca)
    )
    # Recomendação acionável + confiança fraca: o aviso é o PONTO desta
    # reformulação (pedido explícito) - um sinal positivo sustentado por
    # evidência insuficiente nunca pode parecer seguro.
    if recomendacao.upper() in ("COMPRA", "VENDA") and categoria_confianca in ("BAIXA", "INSUFICIENTE"):
        esquerda += (
            "<div class='v360-aviso-confianca'>Sinal direcional com evidência "
            f"{'insuficiente' if categoria_confianca == 'INSUFICIENTE' else 'fraca'}: a recomendação "
            f"é {html.escape(recomendacao)}, mas a confiança da consolidação é "
            f"{html.escape(categoria_confianca)} — trate como hipótese a confirmar, não como conclusão.</div>"
        )
    if confianca.get("justificativa"):
        esquerda += f"<div class='v360-nota'>{html.escape(str(confianca['justificativa']))}</div>"
    # As DUAS confianças, quando divergem (campo novo da consolidação,
    # 2026-11-28): a categoria exibida acima mede evidência de
    # especialista; o score mede quantas dimensões quantitativas foram
    # avaliadas. Para BBSE3 eram BAIXA e MEDIA ao mesmo tempo, e a tela
    # mostrava só uma sem dizer que existia outra - ver
    # data/coordenador_central/consolidacao.py:_qualificar_confianca.
    if confianca.get("divergem_entre_si") and confianca.get("categoria_score_quantitativo"):
        medidas = confianca.get("o_que_cada_confianca_mede") or {}
        # "a mais exigente" é AFIRMADO só quando a consolidação de fato
        # comparou as duas na escala de rigor e a exibida venceu (campo
        # `categoria_mais_exigente`). Antes a frase era fixa, sem que nada
        # no código tivesse ordenado as duas escalas - achado da revisão
        # independente da PR #372.
        mais_exigente = confianca.get("categoria_mais_exigente")
        if mais_exigente and str(mais_exigente).upper() == str(categoria_confianca).upper():
            fecho = "A exibida acima é a mais cautelosa das duas."
        elif mais_exigente:
            fecho = (f"A leitura mais cautelosa das duas é {html.escape(str(mais_exigente))}.")
        else:
            fecho = "As duas medem coisas diferentes e não são intercambiáveis."
        esquerda += (
            "<div class='v360-nota'>Há duas leituras de confiança nesta análise e elas divergem: "
            f"<b>{html.escape(str(categoria_confianca))}</b> por "
            f"{html.escape(str(medidas.get('categoria') or 'evidência dos especialistas'))}, e "
            f"<b>{html.escape(str(confianca['categoria_score_quantitativo']))}</b> por "
            f"{html.escape(str(medidas.get('categoria_score_quantitativo') or 'cobertura do score'))}. "
            f"{fecho}</div>"
        )
    # O que a análise NÃO conseguiu sustentar - item 8 do pedido
    # ("se valuation não estiver calculado, isso deve limitar
    # explicitamente a convicção"). Lista estruturada da consolidação,
    # nunca um texto montado aqui.
    for limitacao in (confianca.get("limitacoes") or []):
        esquerda += (
            f"<div class='v360-aviso-confianca'>Limite de convicção: {html.escape(str(limitacao))}</div>"
        )

    # MESMA deduplicação do Resumo de VALUATION (ver _render_valuation):
    # sem DCF, `preco_alvo_modelo` é uma CÓPIA de `preco_alvo_pl_setorial`,
    # e exibir os dois aqui mostrava 1 proxy fraco 2x - um deles atribuído
    # a "Model Builder", que não produziu nada nesta análise. A 1a correção
    # deste bug só tratou o Resumo e deixou o Veredito intacto; as duas
    # faixas montam a mesma informação e precisam da mesma regra.
    duplicata_pl = sinal.get("origem_preco_alvo_modelo") == "PL_SETORIAL"
    metricas = []
    if not duplicata_pl:
        metricas += [
            (_ROTULO_PRECO_ALVO["preco_alvo_modelo"],
             _reais(sinal.get("preco_alvo_modelo"), fmt, fallback="não calculado", moeda=moeda), "Model Builder"),
            ("POTENCIAL", ds.variacao_html(upside, fmt) if isinstance(upside, (int, float)) else "—",
             "sobre a cotação"),
        ]
    metricas += [
        ("SCORE", html.escape(str(sinal.get("score"))) if sinal.get("score") is not None else "—",
         "sinal quantitativo"),
        ("COBERTURA", f"{cobertura['n_com_parecer']}/{cobertura['n_total']}",
         "pareceres do Comitê · 7 papéis fixos"),
        (_ROTULO_PRECO_ALVO["preco_alvo_pl_setorial"],
         _reais(sinal.get("preco_alvo_pl_setorial"), fmt, fallback="não calculado", moeda=moeda),
         "múltiplo relativo" + (" · também usado como preço justo" if duplicata_pl else "")),
        (_ROTULO_PRECO_ALVO["preco_alvo_consenso"],
         _reais(sinal.get("preco_alvo_consenso"), fmt, fallback="não disponível", moeda=moeda), "casas de research"),
    ]
    st.markdown(
        "<div class='v360-veredito'>"
        f"<div>{esquerda}</div>"
        f"<div>{ds.faixa_metricas_html(metricas, grande=True, minimo=138)}</div>"
        "</div>",
        unsafe_allow_html=True,
    )

    if consolidado.get("resumo_executivo"):
        st.markdown(
            f"<div class='v360-texto' style='margin-top:0.3rem;'>"
            f"{html.escape(str(consolidado['resumo_executivo']))}</div>",
            unsafe_allow_html=True,
        )
        # Achado real (BPAC11, auditoria 2026-12-07): esta frase ("X de Y
        # especialista(s) acionado(s)...") e a COBERTURA acima ("X/7") usam
        # denominadores diferentes de propósito (ver docstring de
        # _cobertura_comite) - sem este aviso, 2 números parecidos lado a
        # lado parecem contradição/erro de conta, não são.
        st.markdown(
            "<div class='v360-nota' title='COBERTURA mede os 7 papéis fixos de parecer do Comitê "
            "(market/earnings/valuation/macro/model builder/valuation reviewer/bear case) - sempre 7, "
            "mesmo quando um papel não teve dado pra opinar. Esta frase mede uma camada diferente: quantos "
            "especialistas de COLETA DE DADO foram de fato acionados nesta rodada especifica (pode variar "
            "por ticker, ex.: model builder/valuation reviewer pulados por payout ausente). Não é a mesma "
            "pergunta, e os dois números corretos podem divergir.'>"
            "ⓘ \"Especialista(s) acionado(s)\" acima é a camada de coleta de dado - "
            "diferente da COBERTURA de pareceres do Comitê (7 papéis fixos, ver acima/abaixo)."
            "</div>",
            unsafe_allow_html=True,
        )
    _render_resumo_executivo_detalhado(consolidado)
    if sinal.get("justificativa"):
        st.markdown(f"<div class='v360-nota'>{html.escape(str(sinal['justificativa']))}</div>",
                    unsafe_allow_html=True)
    quando = comite_ui.fmt_data((comite.get("analise") or {}).get("iniciado_em"))
    st.markdown(
        f"<div class='v360-nota'>Análise do Comitê de {html.escape(quando)}. O score quantitativo "
        "(ROE, margem, dívida, FCF, crescimento e P/L relativo, sem DCF) é calculado de forma "
        "INDEPENDENTE do parecer de Valuation (que vem do upside do DCF) — os dois podem divergir "
        "para o mesmo ticker, e isso não é erro.</div>",
        unsafe_allow_html=True,
    )
    _render_score_detalhado(sinal, confianca)
    # Link sempre-visível no nível DECISÃO - existia aqui antes do
    # redesign de 2026-11-26 e foi enterrado por engano dentro de
    # APROFUNDAMENTO > HISTÓRICO DE ANÁLISES, atrás do seletor de seção
    # (achado de revisão independente). O histórico completo continua
    # disponível lá (com a lista de execuções), mas o atalho pro
    # registro completo no Comitê precisa estar visível sem precisar
    # abrir aprofundamento nenhum.
    navegacao.link(
        "Ver histórico completo ↗", "comite", "historico",
        chave=f"v360_veredito_historico_{ticker}", ticker=ticker,
    )


# ============================================================
# BLOCO C - Visão executiva: negócio, momento, riscos, posicionamento.
# ============================================================

def _render_momento_mercado(ticker: str):
    """Catalisadores dos próximos 60 dias e mudanças de tese/CVM recentes
    - o lado "acontecimentos" do momento atual (o lado "perspectivas" vem
    do perfil de research, ao lado). Só repassa o que
    data/market_makers.py:contexto_ticker devolve; lista vazia é um
    resultado REAL (nenhum evento na janela), com texto próprio."""
    try:
        contexto = _contexto_cacheado(ticker)
    except Exception as exc:
        print(f"[visao_360] contexto de mercado indisponível pra {ticker}: {exc!r}")
        ds.vazio("Catalisadores e mudanças recentes indisponíveis agora (a fonte não respondeu).")
        return

    catalisadores = contexto.get("catalisadores") or []
    mudancas = contexto.get("mudancas") or []
    ds.subtitulo("Catalisadores (próximos 60 dias)")
    if catalisadores:
        linhas = []
        for item in catalisadores:
            data_evento = item.get("data")
            quando = data_evento.strftime("%d/%m/%Y") if hasattr(data_evento, "strftime") else "—"
            status = item.get("status_label") or ("confirmado" if item.get("confirmado") else "estimado")
            linhas.append(
                f"{html.escape(str(item.get('categoria') or 'evento'))} em {html.escape(quando)} "
                f"<span class='cinza'>({html.escape(str(status))})</span>"
            )
        ds.lista_compacta(linhas)
    else:
        ds.vazio("Nenhum catalisador (resultado, proventos ou assembleia) nos próximos 60 dias.")

    if mudancas:
        linhas_mudanca = []
        for item in mudancas:
            data_evento = item.get("data_evento")
            quando = data_evento.strftime("%d/%m/%Y") if hasattr(data_evento, "strftime") else "—"
            fonte = ""
            if item.get("fonte_url"):
                fonte = (
                    f" — <a href='{html.escape(str(item['fonte_url']), quote=True)}' target='_blank' "
                    f"rel='noopener' class='cinza'>{html.escape(str(item.get('fonte_label') or 'fonte'))}</a>"
                )
            elif item.get("fonte_label"):
                fonte = f" — {html.escape(str(item['fonte_label']))}"
            linhas_mudanca.append(f"{html.escape(quando)}: {html.escape(str(item.get('descricao') or ''))}{fonte}")
        ds.subtitulo("Mudanças recentes (tese / CVM)")
        ds.lista_compacta(linhas_mudanca)


# As perguntas do perfil cuja ÚNICA fonte possível é research de casa
# monitorada (ver data/empresa_perfil.py:_perguntas) - quando não há
# cobertura, TODAS ficam indisponíveis pelo MESMO motivo, e repetir a
# explicação em cada uma era exatamente o "frase vazia repetida" que o
# pedido proíbe. A causa é dita UMA vez por `_render_cobertura_research`.
_PERGUNTAS_DEPENDENTES_DE_RESEARCH = (
    ("concorrentes", "concorrentes"),
    ("posicao_competitiva", "posição competitiva"),
    ("vantagens_competitivas", "vantagens competitivas"),
    ("drivers_de_receita", "drivers de receita"),
    ("estrutura_de_custo", "estrutura de custo"),
    ("riscos", "riscos"),
    ("perspectivas", "perspectivas"),
)


def _render_cobertura_research(perfil: dict | None) -> set:
    """Diz UMA vez que este ativo não tem cobertura de research e lista,
    de forma compacta, o que depende dela - devolvendo o conjunto de
    perguntas que as seções abaixo devem então OMITIR em vez de repetir o
    mesmo motivo (item 5 do pedido: "PROIBIDO mensagem tipo 'nenhuma casa
    de research monitorada publicou trecho explícito...' como análise - se
    não há info, tratar de forma compacta e inteligente, não como frase
    vazia repetida").

    Reproduzido com BBSE3: 7 das 18 perguntas do perfil voltavam
    indisponíveis com o MESMO parágrafo, que aparecia 7 vezes espalhado
    por 3 blocos da tela. Ausência de informação continua visível e
    explícita (nunca escondida, nunca tratada como evidência positiva) -
    só deixa de ser dita 7 vezes.

    Devolve o conjunto VAZIO quando há cobertura: aí cada pergunta volta
    a se explicar sozinha, porque os motivos passam a ser diferentes entre
    si (uma casa pode cobrir receita e não cobrir concorrência)."""
    perguntas = (perfil or {}).get("perguntas") or {}
    research = (perfil or {}).get("research") or {}
    if research.get("casas"):
        return set()

    sem_resposta = [
        (chave, rotulo) for chave, rotulo in _PERGUNTAS_DEPENDENTES_DE_RESEARCH
        if not (perguntas.get(chave) or {}).get("disponivel")
    ]
    if len(sem_resposta) < 2:
        return set()

    motivo = str(research.get("motivo") or "").strip()
    st.markdown(
        f"{ds.badge_html('SEM COBERTURA DE RESEARCH', ds.NIVEL_ALERTA)}"
        "<div class='v360-texto' style='margin-top:0.3rem;'>Nenhuma casa de análise monitorada tem "
        "relatório estruturado sobre este ativo na base do PREGÃO. Isso deixa "
        f"<b>{len(sem_resposta)}</b> pontos da análise qualitativa sem resposta: "
        + html.escape(", ".join(rotulo for _, rotulo in sem_resposta))
        + ". Os indicadores financeiros, o valuation e o veredito do Comitê abaixo não dependem de "
        "research e continuam válidos — mas a leitura qualitativa do negócio fica incompleta, e "
        "<b>ausência de informação não é sinal favorável</b>.</div>"
        + (f"<div class='v360-nota'>Situação apurada na base: {html.escape(motivo)}.</div>" if motivo else ""),
        unsafe_allow_html=True,
    )
    return {chave for chave, _ in sem_resposta}


def _render_pergunta_perfil(perguntas: dict, chave: str, rotulo: str, omitir: set):
    """1 pergunta do perfil, a menos que a causa da ausência já tenha
    sido dita uma vez por `_render_cobertura_research` (aí omitir)."""
    if chave in omitir:
        return
    comite_ui.render_perfil_pergunta((perguntas or {}).get(chave), rotulo)


def _render_visao_executiva(ticker: str, perfil: dict | None, motivo_perfil: str | None):
    """Visão executiva do negócio em 4 blocos, 2 por linha (pedido
    explícito: "não exibir como parágrafos enormes... leitura inicial
    precisa ser rápida"): O NEGÓCIO | MOMENTO ATUAL na primeira linha,
    PRINCIPAIS RISCOS | POSICIONAMENTO COMPETITIVO na segunda.

    Os 4 blocos são os MESMOS renderizadores de ui/coordenador_tab.py
    (API pública render_perfil_*) - a diferença é só o arranjo: lá as 18
    perguntas do perfil saem numa coluna vertical única, e "riscos" fica
    enterrado no meio de "momento atual"; aqui risco é um bloco de
    primeira classe (é o que quebra a tese) e nada ocupa a largura toda
    de um terminal largo."""
    perguntas = (perfil or {}).get("perguntas") or {}
    if perfil is None:
        ds.vazio(str(motivo_perfil or "Perfil da empresa indisponível no momento."))
        return

    # A causa comum de ausência, dita UMA vez acima dos 4 blocos (ver
    # _render_cobertura_research) - as perguntas em `omitir` já estão
    # explicadas e não repetem o motivo cada uma.
    omitir = _render_cobertura_research(perfil)

    linha1_esq, linha1_dir = st.columns(2, gap="medium")
    with linha1_esq:
        ds.secao("O negócio", "o que faz e como ganha dinheiro")
        comite_ui.render_perfil_identificacao(perfil.get("identificacao") or {}, perguntas)
        # "Drivers de receita" e "estrutura de custo" são o lado "COMO
        # ganha dinheiro" do item 4 do pedido (fontes de receita, drivers
        # de receita/lucro, estrutura de custo) e já eram CONTADOS na nota
        # de cobertura de research - mas nenhuma chamada os renderizava em
        # lugar nenhum da tela, então a contagem prometia 7 pontos sem
        # resposta e a tela só tinha 5 blocos onde procurá-los (achado da
        # revisão independente da PR #372). Entram aqui, no bloco que já
        # responde "como ganha dinheiro".
        _render_pergunta_perfil(perguntas, "drivers_de_receita", "Drivers de receita", omitir)
        _render_pergunta_perfil(perguntas, "estrutura_de_custo", "Estrutura de custo", omitir)
    with linha1_dir:
        ds.secao("Momento atual", "acontecimentos e perspectivas")
        _render_pergunta_perfil(perguntas, "perspectivas", "Perspectivas", omitir)
        _render_pergunta_perfil(perguntas, "pressoes_de_margem", "Pressões sobre a margem", omitir)
        _render_momento_mercado(ticker)

    linha2_esq, linha2_dir = st.columns(2, gap="medium")
    with linha2_esq:
        ds.secao("Principais riscos", "o que quebraria a tese")
        _render_pergunta_perfil(perguntas, "riscos", "Riscos identificados", omitir)
        if "riscos" in omitir:
            # O bloco de risco nunca pode ficar visualmente vazio: risco é
            # o que quebra a tese, e uma seção em branco aqui se lê como
            # "não há riscos" - o oposto do que a ausência de dado diz.
            ds.vazio("Nenhum risco de relatório de casa está disponível para este ativo (ver a nota de "
                     "cobertura acima). Os riscos quantitativos detectados nos próprios indicadores, "
                     "quando existem, aparecem nos pontos contrários do veredito.")
        comite_ui.render_perfil_pergunta_quebra_tese(perguntas.get("o_que_quebraria_a_tese"))
    with linha2_dir:
        # As 3 perguntas, uma a uma, em vez de render_perfil_posicionamento
        # (que embute um subtítulo "Posicionamento competitivo" próprio) -
        # com o cabeçalho de seção acima, o subtítulo embutido repetia o
        # mesmo rótulo 2x seguidas na tela (visto no Playwright).
        ds.secao("Posicionamento competitivo", "concorrentes, vantagens, barreiras")
        _render_pergunta_perfil(perguntas, "posicao_competitiva", "Posição competitiva", omitir)
        _render_pergunta_perfil(perguntas, "vantagens_competitivas", "Vantagens competitivas", omitir)
        _render_pergunta_perfil(perguntas, "concorrentes", "Concorrentes", omitir)
        if {"posicao_competitiva", "vantagens_competitivas", "concorrentes"} <= omitir:
            ds.vazio("Posicionamento competitivo não avaliado: as 3 perguntas deste bloco só têm "
                     "resposta a partir de relatório de casa monitorada (ver a nota de cobertura acima).")

    # Bloco C/E (2026-12-07, reformulação do Perfil da Empresa - ver
    # docs/auditoria-perfil-empresa-reformulacao-20261203.md): qualidade
    # da gestão (concentração acionária + conselho executivo real,
    # yfinance; série completa de ROIC trimestral, CVM) e risco
    # financeiro (beta + alertas deterministicos de qualidade) - dado
    # real já calculado em outro módulo do projeto, nunca exposto nesta
    # tela antes desta missão. Mesmos renderizadores públicos de
    # ui/coordenador_tab.py usados pelos demais blocos acima.
    linha3_esq, linha3_dir = st.columns(2, gap="medium")
    with linha3_esq:
        ds.secao("Qualidade da gestão", "governança e alocação de capital")
        comite_ui.render_perfil_governanca(perfil.get("governanca") or {})
        comite_ui.render_perfil_alocacao_capital(perfil.get("alocacao_capital_historica") or {})
    with linha3_dir:
        ds.secao("Risco financeiro", "beta e alertas determinísticos de qualidade")
        comite_ui.render_perfil_risco_financeiro(perfil.get("risco_financeiro") or {})


# ============================================================
# BLOCO D - Indicadores fundamentalistas por categoria.
# ============================================================

def _motivos_indicador_ausente(consolidado: dict | None, perfil: dict | None,
                                indicadores_fonte: dict | None = None) -> list:
    """Por que indicadores específicos saem vazios NESTE ticker, usando só
    motivos que outras camadas JÁ apuraram.

    Item 15 do pedido ("indicador de rentabilidade indisponível na área
    fundamentalista enquanto o especialista mostra ROE") e item 6
    ("cada indicador... interpretação"). Achado real em BBSE3: ROIC,
    crescimento de receita e P/L mediano do setor apareciam como "—" na
    grade, enquanto o motivo EXATO de cada um já existia calculado em
    outro módulo e nunca era mostrado em nenhuma tela:

    - ROIC: `perfil["research"]["indicadores_adicionais"]["roic_motivo"]`
      = seguradora usa plano de contas COSIF, então os códigos de conta
      do plano industrial não significam receita líquida - dado não
      calculado de propósito, pra não rotular número errado.
    - Crescimento de receita: mesmo bloqueio (vem da mesma série da CVM).
    - P/L mediano do setor: `comparativo_setorial["motivo"]` = "menos de
      3 pares do setor com dado válido" (o setor "Seguros" tem 3 papéis
      no universo do PREGÃO, logo 2 pares) - limite ESTRUTURAL, não
      falha transitória: nunca vai preencher sozinho.

    Sem isso, "—" se lê como "a fonte falhou agora, tente depois", quando
    na verdade é uma lacuna conhecida e permanente pro setor."""
    motivos = []
    adicionais = ((perfil or {}).get("research") or {}).get("indicadores_adicionais") or {}
    roic_motivo = str(adicionais.get("roic_motivo") or "").strip()
    indicadores_comite = (_analista(consolidado or {}, "market_researcher") or {}).get("indicadores") or {}
    if roic_motivo and not adicionais.get("roic_disponivel"):
        motivos.append(("ROIC", roic_motivo.rstrip(".")))
        # Crescimento de receita vem da MESMA série trimestral da CVM que
        # o ROIC (data/earnings/reviewer.py:serie_historica_br), logo o
        # mesmo bloqueio de plano de contas o derruba junto. A docstring
        # acima sempre listou os 3 indicadores, mas o corpo só emitia
        # motivo pra 2 - a categoria "Crescimento" ficava com "0 de 1
        # indicadores disponíveis" e nenhuma explicação (achado da revisão
        # independente da PR #372).
        #
        # 2026-11-30 (item 2 do backlog de lacunas): desde que a Visão 360
        # passou a ter um FALLBACK pro yfinance (receita_yoy_pct, ponto
        # atual do provedor, ver _render_fundamentos), o indicador só fica
        # de fato ausente quando NENHUMA das duas fontes tem valor - com
        # o fallback preenchido, a categoria mostra o número (rotulado
        # "yfinance") em vez deste motivo, que passaria a ser uma
        # contradição ("motivo: ausente" ao lado de um valor presente).
        receita_yoy_fonte = (indicadores_fonte or {}).get("receita_yoy_pct")
        if indicadores_comite.get("receita_liquida_yoy_pct") is None and receita_yoy_fonte is None:
            motivos.append((
                "Crescimento de receita (YoY)",
                "depende da mesma série trimestral da CVM bloqueada acima - sem ela não há "
                "comparação anual de receita para este ativo (nem o ponto atual do yfinance trouxe "
                "um valor nesta consulta)",
            ))

    setorial = (((consolidado or {}).get("visao_especialistas") or {}).get("analise_ticker") or {})
    setorial = ((setorial.get("dados") or {}).get("comparativo_setorial")) or {}
    if indicadores_comite.get("pl_mediana_setor_x") is None and setorial.get("motivo"):
        detalhe = str(setorial["motivo"]).rstrip(".")
        if setorial.get("setor"):
            detalhe += (f" — o setor \"{setorial['setor']}\" tem "
                        f"{setorial.get('pares_considerados')} par(es) comparável(is) no universo do PREGÃO")
        motivos.append(("P/L mediana do setor", detalhe))
    return motivos


def _render_fundamentos(ticker: str, linha: dict | None, consolidado: dict | None, prefs: dict,
                        perfil: dict | None = None):
    """Indicadores por CATEGORIA (Valuation, Rentabilidade, Crescimento,
    Saúde financeira) em vez de uma fileira única de 7 números sem
    agrupamento - cada categoria só mostra o que a fonte de fato reportou
    pra ESTE ticker, e uma categoria sem nenhum indicador disponível diz o
    motivo real em vez de desaparecer em silêncio ou exibir "—" em tudo.

    Fontes: data/radar.py:linha_valuation (yfinance, ponto atual) para
    múltiplos/margens/dívida/FCF; ROIC trimestral, receita YoY e a mediana
    de P/L do setor vêm do parecer do Market Researcher (indicadores já
    calculados pelo Comitê) QUANDO existir análise - nunca estimados
    quando não existir. Nenhum indicador é calculado aqui."""
    fmt = prefs["formato_numerico"]
    linha = linha or {}
    indicadores_comite = (_analista(consolidado or {}, "market_researcher") or {}).get("indicadores") or {}
    # obter_indicadores: MESMA chamada (cache de 12h por ticker) que
    # linha_valuation já fez acima - zero requisição nova de rede. Usada só
    # pelas 2 margens que linha_valuation não repassa no dict dele
    # (margem EBITDA e margem operacional), pedidas explicitamente na lista
    # de indicadores da missão.
    try:
        indicadores_fonte = obter_indicadores(ticker) or {}
    except Exception as exc:
        print(f"[visao_360] margens adicionais indisponíveis pra {ticker}: {exc!r}")
        indicadores_fonte = {}

    # obter_fundamentos_avancados (2026-12-04, Fase 3 da missão
    # "indicadores fundamentalistas" - docs/auditoria-indicadores-
    # fundamentalistas-20261203.md, itens "médio esforço"): EV/EBIT,
    # cobertura de juros, giro de ativos, FCO puro e CAGR de receita de 3
    # anos - chamada NOVA de rede (tk.income_stmt/balance_sheet/cashflow,
    # nunca usados antes), mas SÓ aqui (Visão 360 de 1 ticker), nunca
    # dentro de data/radar.py:linha_valuation (que roda em loop pra cada
    # ticker da watchlist) - mesmo princípio de "carregado sob demanda"
    # já aplicado a comparaveis_setor.
    try:
        fund_avancados = obter_fundamentos_avancados(ticker) or {}
    except Exception as exc:
        print(f"[visao_360] fundamentos avançados (EV/EBIT, cobertura de juros, giro de ativos, FCO, "
              f"CAGR receita) indisponíveis pra {ticker}: {exc!r}")
        fund_avancados = {}

    # ROIC vs Ke (item 31 da auditoria): reaproveita o ROIC trimestral já
    # calculado pelo Comitê (indicadores_comite, CVM) + beta já lido de
    # linha_valuation - zero fonte nova. Ver ressalva explícita no
    # rótulo devolvido (Ke, nunca WACC completo).
    # 2026-12-22 (correção ROIC vs Ke, achado F3 da auditoria): passa o
    # ROIC em base TTM (data/earnings/reviewer.py:serie_historica_br),
    # nunca mais o trimestral isolado (bases temporais incompatíveis com
    # o Ke anual - ver docstring de roic_vs_ke). "ROIC TRIMESTRAL" (linha
    # abaixo) continua usando o nível isolado, sem relação com esta
    # comparação.
    roic_ke = premissas_automaticas.roic_vs_ke(
        indicadores_comite.get("roic_ttm_pct"), linha.get("beta"),
        roic_ttm_motivo=indicadores_comite.get("roic_ttm_motivo"),
    )

    def num(valor, casas=2, sufixo="", prefixo=""):
        if not isinstance(valor, (int, float)) or isinstance(valor, bool):
            return None
        return ds.numero_financeiro_html(valor, casas, fmt, prefixo=prefixo, sufixo=sufixo)

    def moeda(valor):
        if not isinstance(valor, (int, float)) or isinstance(valor, bool):
            return None
        return html.escape(config.formatar_valor_mercado(valor, fmt))

    # CAGR de receita (3 anos, yfinance anual) - rótulo com o intervalo
    # REAL de anos usado (nunca "5-10 anos" genérico - achado crítico #2
    # da auditoria: a fonte só entrega ~5 pontos anuais, e a coluna mais
    # antiga costuma vir sem receita, testado em PETR4/WEGE3/ITUB4).
    anos_cagr = fund_avancados.get("anos_disponiveis_receita") or []
    nota_cagr = f"yfinance · base {min(anos_cagr)}–{max(anos_cagr)}" if anos_cagr else "yfinance"
    # ROIC vs Ke: diferença em p.p. (ROIC - Ke) com cor/sinal (positivo =
    # ROIC acima do custo de capital próprio) - rótulo sempre deixa
    # explícito que é Ke, nunca WACC completo.
    roic_ke_diferenca = (
        ds.variacao_html(roic_ke["diferenca_pp"], fmt)
        if isinstance(roic_ke.get("diferenca_pp"), (int, float)) else None
    )

    # Crescimento (2026-11-30, item 2 do backlog de lacunas da Visão 360 -
    # docs/lacunas-visao-360-20261126.md): receita YoY prioriza a série
    # trimestral da CVM do Comitê (mais precisa, mas só existe depois de
    # uma análise e só pra empresas brasileiras) e cai pro ponto atual do
    # yfinance (receita_yoy_pct, exposto em data/prices.py:obter_indicadores)
    # quando a do Comitê não existir. As DUAS fontes nunca são a mesma
    # métrica (trimestral vs. ponto atual do provedor) - o rótulo da nota
    # muda ("Comitê" vs. "yfinance") pra nunca deixar a tela sugerir que é
    # o mesmo número. Lucro YoY não tem equivalente no Comitê nesta versão
    # (pareceres.py não calcula essa série) - vem só do yfinance.
    receita_yoy_comite = indicadores_comite.get("receita_liquida_yoy_pct")
    receita_yoy_fonte = indicadores_fonte.get("receita_yoy_pct")
    if isinstance(receita_yoy_comite, (int, float)):
        receita_yoy_valor = ds.variacao_html(receita_yoy_comite, fmt)
        receita_yoy_nota = "Comitê · série trimestral CVM"
    elif isinstance(receita_yoy_fonte, (int, float)):
        receita_yoy_valor = ds.variacao_html(receita_yoy_fonte, fmt)
        receita_yoy_nota = "yfinance · ponto atual, não é a série trimestral da CVM"
    else:
        receita_yoy_valor, receita_yoy_nota = None, "Comitê"
    lucro_yoy_fonte = indicadores_fonte.get("lucro_yoy_pct")
    lucro_yoy_valor = ds.variacao_html(lucro_yoy_fonte, fmt) if isinstance(lucro_yoy_fonte, (int, float)) else None

    categorias = [
        ("Valuation", [
            ("P/L", num(linha.get("pl")), None),
            ("P/VP", num(linha.get("pvp")), None),
            ("EV/EBITDA", num(linha.get("ev_ebitda"), casas=1), None),
            # EV/EBIT e P/FCF (2026-12-04, Fase 3 "indicadores
            # fundamentalistas"): EV/EBIT vem de obter_fundamentos_avancados
            # (médio esforço, nova leitura do income_stmt anual do
            # yfinance) - None pra bancos/seguradoras (EBIT não existe no
            # plano de contas desse setor, ver _setor_financeiro em
            # data/prices.py). P/FCF é trivial (valor de mercado/FCF já
            # lidos por obter_indicadores, só repassados por linha_valuation).
            ("EV/EBIT", num(fund_avancados.get("ev_ebit"), casas=1), "yfinance · anual"),
            ("P/FCF", num(linha.get("p_fcf"), casas=1), None),
            ("P/L MEDIANA SETOR", num(indicadores_comite.get("pl_mediana_setor_x")), "Comitê"),
            ("DIV. YIELD 12M", num(linha.get("dividend_yield"), sufixo="%"), None),
        ], "Múltiplos do ponto atual (yfinance), exceto EV/EBIT (último exercício anual completo). "
           "Série histórica de múltiplos não é calculada nesta versão - só o valor de hoje/do último "
           "exercício existe, nunca estimado."),
        ("Rentabilidade", [
            ("ROE", num(linha.get("roe"), sufixo="%"), None),
            # ROA/margem bruta (2026-12-04, trivial - já lidos no mesmo
            # tk.info de ROE/margem líquida). Margem bruta vem None pra
            # bancos/seguradoras (sem conceito de COGS, ver _setor_financeiro).
            ("ROA", num(linha.get("roa"), sufixo="%"), None),
            ("ROIC TRIMESTRAL", num(indicadores_comite.get("roic_trimestral_pct"), sufixo="%"), "não anualizado"),
            ("MARGEM LÍQUIDA", num(linha.get("margem_liquida"), sufixo="%"), None),
            ("MARGEM BRUTA", num(linha.get("margem_bruta"), sufixo="%"), None),
            ("MARGEM EBITDA", num(indicadores_fonte.get("margem_ebitda"), sufixo="%"), None),
            ("MARGEM OPERACIONAL", num(indicadores_fonte.get("margem_operacional"), sufixo="%"), None),
            # ROIC vs Ke (item 31 da auditoria) - comparação, não um
            # múltiplo isolado; rótulo deixa explícito que Ke não é WACC
            # completo (falta Kd real - ver docstring de
            # data/coordenador_central/premissas_automaticas.py).
            ("ROIC (TTM) − Ke (p.p.)", roic_ke_diferenca, roic_ke.get("rotulo_ke")),
        ], "ROE/ROA/margens vêm do ponto atual (yfinance); ROIC só existe quando o Comitê já "
           "analisou o ticker (exige alíquota efetiva real e balanço no mesmo trimestre - nunca "
           "aproximado com alíquota-padrão). 'ROIC TRIMESTRAL' é o nível do último trimestre "
           "isolado (não anualizado, só pra tendência); 'ROIC (TTM) − Ke' usa o ROIC somado dos "
           "últimos 4 trimestres consecutivos (mesma base anual do Ke) - os dois nunca são o mesmo "
           "número de propósito, bases temporais diferentes. Ke (CAPM) usa o mesmo beta/Rf/ERP do "
           "DCF automático - NÃO é WACC completo (sem Kd real, falta despesa financeira isolada na "
           "CVM)."),
        ("Crescimento", [
            ("RECEITA LÍQUIDA YoY", receita_yoy_valor, receita_yoy_nota),
            ("LUCRO YoY", lucro_yoy_valor, "yfinance · ponto atual"),
            # CAGR de receita de 3 anos (médio esforço - income_stmt
            # anual, nunca usado antes). EBITDA/FCF (YTD YoY, CVM) já
            # eram calculados por serie_historica_br mas nunca repassados
            # a este agregador (achado da auditoria, itens 17/21) - agora
            # vêm de indicadores_comite, só quando o Comitê já analisou.
            ("CAGR RECEITA (3 ANOS)", num(fund_avancados.get("cagr_receita_3a_pct"), sufixo="%"), nota_cagr),
            ("CRESC. EBITDA (ACUM. ANO)", num(indicadores_comite.get("ebitda_ytd_yoy_pct"), sufixo="%"), "Comitê · CVM, YTD"),
            ("CRESC. FCF (ACUM. ANO)", num(indicadores_comite.get("fcf_ytd_yoy_pct"), sufixo="%"), "Comitê · CVM, YTD"),
        ], "Crescimento de receita líquida YoY prioriza a série trimestral da CVM do Comitê (mais "
           "precisa, só existe após uma análise e só para empresas brasileiras); sem ela, usa o ponto atual do "
           "yfinance (mesma fonte das demais categorias) - são métricas diferentes, nunca misturadas "
           "sob o mesmo rótulo. Lucro YoY não tem série equivalente do Comitê nesta versão; vem "
           "sempre do yfinance. Bases de lucro muito pequenas no período anterior podem produzir "
           "variações percentuais extremas (ex: de quase zero para um valor pequeno) - não é erro, "
           "é limitação conhecida da métrica, não filtrada aqui. CAGR de receita usa só os exercícios "
           "anuais reais que o yfinance de fato reportou (ver base no rótulo) - nunca mais que isso. "
           "Crescimento de EBITDA/FCF são acumulados no ano (YTD), não trimestre isolado - a CVM não "
           "desagrega o fluxo de caixa por trimestre."),
        ("Saúde financeira", [
            ("DÍV. LÍQ./EBITDA", num(linha.get("divida_liquida_ebitda"), casas=1, sufixo="x"), None),
            ("DÍVIDA LÍQUIDA", moeda(linha.get("divida_liquida")), None),
            # dívida bruta/liquidez corrente (2026-12-04, trivial) e
            # cobertura de juros/FCO puro (médio esforço, income_stmt/
            # cashflow anual) - cobertura de juros vem None pra bancos/
            # seguradoras (sem EBIT, mesmo guard de EV/EBIT acima).
            ("DÍVIDA BRUTA", moeda(linha.get("divida_bruta")), None),
            ("LIQUIDEZ CORRENTE", num(linha.get("liquidez_corrente"), sufixo="x"), None),
            ("COBERTURA DE JUROS", num(fund_avancados.get("cobertura_juros"), casas=1, sufixo="x"), "yfinance · anual"),
            ("FLUXO DE CAIXA LIVRE", moeda(linha.get("fluxo_caixa_livre")), "TTM"),
            ("FCO (ANUAL)", moeda(fund_avancados.get("fco")), "yfinance · último exercício, sem ajuste"),
            ("CONVERSÃO EBITDA→CAIXA", num(indicadores_comite.get("conversao_ebitda_caixa_pct"), sufixo="%"), "Comitê · CVM, YTD"),
            ("EBITDA", moeda(linha.get("ebitda")), None),
        ], "Dívida líquida/bruta = yfinance (dívida bruta − caixa = dívida líquida). Dívida líquida/"
           "EBITDA e cobertura de juros não são calculadas quando o indicador-base é zero ou negativo "
           "(a razão pareceria baixa/alta justamente no caso mais grave). FCO (anual) é o fluxo de caixa "
           "operacional do yfinance SEM nenhum ajuste, do último exercício fechado - diferente da "
           "conversão EBITDA→caixa, que usa o FCO acumulado no ano (YTD) da CVM."),
        ("Eficiência", [
            # Giro de ativos (médio esforço) - não toca EBIT/EBITDA/
            # margem bruta, por isso NÃO tem o guard de setor financeiro
            # (receita e ativos totais existem pra qualquer setor,
            # inclusive bancos - interpretação é diferente pra uma
            # instituição financeira, mas o dado em si não é inválido).
            ("GIRO DE ATIVOS", num(fund_avancados.get("giro_ativos"), casas=2, sufixo="x"), "yfinance · anual"),
        ], "Giro de ativos = receita total / ativos totais do último exercício anual (yfinance, nunca "
           "usado antes deste módulo). Calculado pra qualquer setor, inclusive bancos/seguradoras - a "
           "interpretação típica do indicador é diferente pra uma instituição financeira (ativos muito "
           "maiores que a receita operacional), mas o número não é bloqueado."),
    ]

    # Contexto setorial (Fase 3, M6, 2026-12-15) - categoria extra, só
    # quando o Comitê já classificou este ticker como Commodities ou
    # Varejo (ver data/coordenador_central/indicadores_setoriais.py).
    # Tecnologia é DELIBERADAMENTE deixada de fora daqui: o CAGR de
    # receita já aparece acima, na categoria "Crescimento", com o
    # intervalo real de anos no rótulo - uma 2a tile idêntica só
    # duplicaria o mesmo número sem adicionar leitura nova (decisão
    # documentada na missão, ver PR). Nenhum cálculo novo acontece
    # aqui - só formata o que `contexto_setorial` já trouxe pronto.
    contexto_setorial = (consolidado or {}).get("contexto_setorial") or {}
    setor_contexto = contexto_setorial.get("setor_contexto")
    if setor_contexto in ("COMMODITY", "VAREJO"):
        indicadores_setor = contexto_setorial.get("indicadores") or {}
        itens_setor = []
        notas_extra = []

        if setor_contexto == "COMMODITY":
            margem_info = indicadores_setor.get("margem_ebitda_historica") or {}
            if margem_info.get("disponivel"):
                anos_margem = margem_info.get("anos") or []
                itens_setor.append((
                    "MARGEM EBITDA (ÚLTIMO EXERCÍCIO)", num(margem_info.get("atual_pct"), sufixo="%"),
                    f"yfinance · anual · {anos_margem[0]}" if anos_margem else "yfinance · anual",
                ))
                itens_setor.append((
                    "MÉDIA HISTÓRICA MARGEM EBITDA", num(margem_info.get("media_historica_pct"), sufixo="%"),
                    f"{max(len(anos_margem) - 1, 0)} exercício(s) anterior(es)" if len(anos_margem) > 1 else None,
                ))
                situacao_rotulo = {
                    "ACIMA_DA_MEDIA_HISTORICA": "acima da média histórica",
                    "ABAIXO_DA_MEDIA_HISTORICA": "abaixo da média histórica",
                    "PROXIMA_DA_MEDIA_HISTORICA": "próxima da média histórica",
                }.get(margem_info.get("situacao_vs_media_historica"))
                if situacao_rotulo:
                    notas_extra.append(
                        f"Margem EBITDA do último exercício está {situacao_rotulo} "
                        f"(diferença de pelo menos {indicadores_setoriais.LIMIAR_MARGEM_VS_MEDIA_PP:.0f} p.p. "
                        "pra sair de \"próxima\" — referência de contexto, não um sinal de ciclo de "
                        "matéria-prima de verdade)."
                    )
            else:
                itens_setor.append(("MARGEM EBITDA (ÚLTIMO EXERCÍCIO)", None, margem_info.get("motivo")))
                itens_setor.append(("MÉDIA HISTÓRICA MARGEM EBITDA", None, margem_info.get("motivo")))
        else:  # VAREJO
            itens_setor.append((
                "GIRO DE ATIVOS (CONTEXTO SETORIAL)", num(indicadores_setor.get("giro_ativos"), casas=2, sufixo="x"),
                "yfinance · anual · varejo é intensivo em giro, não em margem",
            ))

        roic_info = indicadores_setor.get("roic_historico") or {}
        serie_roic = roic_info.get("serie_pct") or []
        if roic_info.get("disponivel") and serie_roic:
            tendencia_rotulo = {
                "RECUPERACAO": "em recuperação (subindo)",
                "DETERIORACAO": "em deterioração (caindo)",
                "ESTABILIDADE": "estável",
            }.get(roic_info.get("tendencia")) or "sem tendência suficiente nesta janela"
            itens_setor.append((
                "ROIC TRIMESTRAL (ÚLTIMO PERÍODO)", num(serie_roic[-1], sufixo="%"),
                f"CVM · não anualizado · tendência: {tendencia_rotulo}",
            ))
        else:
            itens_setor.append(("ROIC TRIMESTRAL (ÚLTIMO PERÍODO)", None, roic_info.get("motivo")))

        lacunas_setor = " ".join(contexto_setorial.get("lacunas_documentadas") or [])
        nota_setor = " ".join(notas_extra + ([lacunas_setor] if lacunas_setor else []))
        categorias.append((
            f"Contexto setorial · {'Commodities' if setor_contexto == 'COMMODITY' else 'Varejo'}",
            itens_setor, nota_setor or "Indicadores adicionais pra qualificar a confiança do resultado "
                                        "neste setor - nunca um ajuste do preço-alvo em si.",
        ))

    for titulo, itens, nota_fonte in categorias:
        n_disponiveis = sum(1 for _, valor, _ in itens if valor)
        # O indicador SEMPRE aparece na grade, mesmo sem valor (fallback
        # "—", igual às demais telas do app) - só a contagem no rótulo da
        # seção reflete quantos têm valor real. Descartar o campo inteiro
        # da grade quando falta valor (comportamento anterior) escondia a
        # existência do indicador em vez de dizer honestamente que ele
        # não foi reportado para este ticker nesta consulta.
        itens_grade = [(rotulo, valor or "—", nota) for rotulo, valor, nota in itens]
        ds.secao(titulo, f"{n_disponiveis} de {len(itens)} indicadores disponíveis")
        st.markdown(ds.faixa_metricas_html(itens_grade, minimo=142), unsafe_allow_html=True)
        st.markdown(f"<div class='v360-nota'>{html.escape(nota_fonte)}</div>", unsafe_allow_html=True)

    # Por que um indicador específico está vazio NESTE ticker - motivo
    # real já apurado por outra camada, nunca um texto genérico.
    motivos_ausencia = _motivos_indicador_ausente(consolidado, perfil, indicadores_fonte)
    if motivos_ausencia:
        ds.secao("Indicadores não calculados para este ativo", f"{len(motivos_ausencia)} com motivo conhecido")
        ds.lista_compacta(
            f"<b>{html.escape(rotulo)}</b>: {html.escape(detalhe)}" for rotulo, detalhe in motivos_ausencia
        )
        st.markdown(
            "<div class='v360-nota'>Esses indicadores não aparecem por uma limitação conhecida da fonte "
            "para este setor — não é uma falha momentânea que se resolve recarregando a página.</div>",
            unsafe_allow_html=True,
        )

    if linha.get("preco_erro"):
        ds.vazio("A cotação usada nos múltiplos não foi obtida nesta consulta - múltiplos que dependem "
                 "do preço (P/L, P/VP, EV/EBITDA, dividend yield) podem estar defasados.")
    if linha.get("desatualizado"):
        ds.vazio("Os fundamentos exibidos vêm de uma coleta anterior (a fonte não respondeu agora) - "
                 "são dados reais, mas não do momento.")
    for alerta in (linha.get("alerta_qualidade") or []):
        st.warning(f"Alerta de qualidade no próprio dado: {alerta}.")


# ============================================================
# BLOCO E - Valuation: resumo, modelos e cenários.
# ============================================================

_ROTULO_CENARIO = {"pessimista": "BEAR · PESSIMISTA", "base": "BASE", "otimista": "BULL · OTIMISTA"}


def _cenarios_dcf_disponiveis(model_builder: dict) -> list:
    """Os cenários que de fato têm preço-alvo numérico, na ordem de
    leitura (bear -> base -> bull). Extraído de `_render_cenarios_dcf`
    pra que o CABEÇALHO da seção possa ser decidido antes de renderizar
    (uma seção "Cenários" vazia é pior que nenhuma seção)."""
    cenarios = (model_builder or {}).get("cenarios") or {}
    return [
        (chave, cenarios.get(chave) or {}) for chave in ("pessimista", "base", "otimista")
        if isinstance((cenarios.get(chave) or {}).get("preco_alvo"), (int, float))
    ]


def _tem_cenarios_dcf(model_builder: dict) -> bool:
    return bool(_cenarios_dcf_disponiveis(model_builder))


def _render_cenarios_dcf(model_builder: dict, prefs: dict):
    """Os 3 cenários do DCF do Comitê lado a lado (bear/base/bull), com
    preço-alvo, potencial e as 2 premissas que mudam entre eles
    (crescimento do FCF e WACC) - comparáveis na horizontal, que é a
    leitura que a tabela vertical do parecer não dá.

    Zero cálculo: lê `model_builder["cenarios"]`, produzido pelo motor
    único (data/coordenador_central/dcf.py). O detalhamento completo
    (premissas, valor da firma, matriz 5×5 de sensibilidade WACC ×
    crescimento) NÃO é repetido aqui - continua só no parecer do Model
    Builder, no aprofundamento. Um resumo de 1 linha da sensibilidade
    (ver `_render_sensibilidade_resumo`, chamado logo depois deste bloco
    em `_render_valuation`) passou a aparecer na Visão 360 a partir da
    Fase A de `docs/auditoria-valuation-autonomo-cenarios-20261130.md`,
    mas a tabela completa continua só no Comitê - decisão de UX tomada
    nesta missão (o documento deixava em aberto "decidir com o Rodrigo
    se ela deveria também aparecer"), pra não duplicar a matriz inteira
    na mesma tela."""
    disponiveis = _cenarios_dcf_disponiveis(model_builder)
    if not disponiveis:
        return False
    fmt = prefs["formato_numerico"]
    moeda = str(model_builder.get("moeda") or "R$")
    blocos = []
    for chave, cenario in disponiveis:
        upside = cenario.get("upside_pct")
        blocos.append(
            f"<div class='v360-cenario{' v360-cenario-base' if chave == 'base' else ''}'>"
            + ds.rotulo_html(_ROTULO_CENARIO[chave])
            + f"<div class='v360-cenario-valor'>{_reais(cenario.get('preco_alvo'), fmt, moeda=moeda)}</div>"
            + "<div style='font-size:0.72rem;'>"
            + (ds.variacao_html(upside, fmt) if isinstance(upside, (int, float)) else "—")
            + "</div>"
            + f"<div class='v360-nota'>cresc. FCF {ds.pct_html(cenario.get('crescimento_fcf'))} · "
              f"WACC {ds.pct_html(cenario.get('wacc'))}</div></div>"
        )
    st.markdown("<div class='v360-cenarios'>" + "".join(blocos) + "</div>", unsafe_allow_html=True)
    return True


def _texto_sensibilidade_dcf(sensibilidade: dict | None, fmt: str) -> str | None:
    """Frase de 1 linha com a sensibilidade do preço-alvo-base a um passo
    de WACC e a um passo de crescimento do FCF, lida da matriz 5×5 JÁ
    CALCULADA por `calcular_sensibilidade_dcf` (data/coordenador_central/
    dcf.py:137-191) - nenhum DCF novo é executado aqui, só 2 células já
    computadas da matriz são lidas e comparadas ao preço-alvo-base pra
    virar 1 variação percentual cada (mesma aritmética trivial de
    `upside_pct`, não um cálculo de valuation novo). A tabela 5×5
    completa continua só no aprofundamento do parecer do Comitê
    (`ui/coordenador_tab.py`) - aqui é resumo, não duplicação.

    `sensibilidade is None` é o caso ESTRUTURAL do P/VP Gordon (não há
    WACC nesse método - `modelagem.py:88`) e `disponivel=False` é o caso
    em que o DCF de FCFF não rodou - os dois retornam None (nenhuma nota,
    nenhuma tabela vazia), igual ao tratamento que `revisar_valuation`
    (modelagem.py:137) já dá: ausência estrutural não é erro."""
    if not isinstance(sensibilidade, dict) or not sensibilidade.get("disponivel"):
        return None
    linhas = sensibilidade.get("linhas") or []
    passos_wacc = sensibilidade.get("passos_wacc") or []
    passos_crescimento = sensibilidade.get("passos_crescimento") or []

    def _preco_alvo(delta_wacc_alvo: float, delta_crescimento_alvo: float):
        for linha_sens in linhas:
            if linha_sens.get("delta_wacc") == delta_wacc_alvo:
                for celula in linha_sens.get("celulas") or []:
                    if celula.get("delta_crescimento") == delta_crescimento_alvo and celula.get("disponivel"):
                        preco = celula.get("preco_alvo")
                        return preco if isinstance(preco, (int, float)) else None
        return None

    def _menor_passo_positivo(passos):
        positivos = sorted(p for p in passos if isinstance(p, (int, float)) and p > 0)
        return positivos[0] if positivos else None

    preco_base = _preco_alvo(0.0, 0.0)
    if not isinstance(preco_base, (int, float)) or preco_base == 0:
        return None

    partes = []
    passo_wacc = _menor_passo_positivo(passos_wacc)
    if passo_wacc is not None:
        preco_wacc = _preco_alvo(passo_wacc, 0.0)
        if preco_wacc is not None:
            var_wacc = (preco_wacc / preco_base - 1) * 100
            partes.append(
                f"±{passo_wacc * 100:.0f} p.p. de WACC muda o preço-alvo em {ds.variacao_html(var_wacc, fmt)}"
            )

    passo_cresc = _menor_passo_positivo(passos_crescimento)
    if passo_cresc is not None:
        preco_cresc = _preco_alvo(0.0, passo_cresc)
        if preco_cresc is not None:
            var_cresc = (preco_cresc / preco_base - 1) * 100
            partes.append(
                f"±{passo_cresc * 100:.0f} p.p. de crescimento do FCF muda o preço-alvo em "
                f"{ds.variacao_html(var_cresc, fmt)}"
            )

    if not partes:
        return None
    return "Sensibilidade do preço-alvo (cenário-base do DCF): " + "; ".join(partes) + "."


def _texto_valor_esperado(valor_esperado: dict | None, moeda: str, fmt: str) -> str | None:
    """Frase de 1 linha com o valor esperado ponderado pelos 3 cenários do
    Model Builder (Fase B, docs/auditoria-valuation-autonomo-cenarios-
    20261130.md, seções 2.3/4) - `Σ probabilidade_i × preço_alvo_i`, JÁ
    CALCULADO por `data/coordenador_central/modelagem.py:
    _valor_esperado_ponderado` (zero cálculo aqui).

    As probabilidades são a HEURÍSTICA FIXA de `config.
    PROBABILIDADES_CENARIOS_DCF` (25/50/25, decisão de produto já tomada
    pelo Rodrigo) - rotulada aqui explicitamente como heurística, nunca
    como probabilidade calibrada estatisticamente, pra não dar falsa
    sensação de rigor (aviso explícito da seção 5 do documento de
    auditoria). `valor_esperado is None` cobre tanto `cenarios={}` (DCF/
    P-VP Gordon bloqueado, ex.: BPAC11 sem payout) quanto qualquer um dos
    3 cenários individualmente sem preço-alvo - nada é renderizado nesses
    casos, igual ao tratamento que `_texto_sensibilidade_dcf` já dá pra
    ausência estrutural."""
    if not isinstance(valor_esperado, dict):
        return None
    valor = valor_esperado.get("valor")
    if not isinstance(valor, (int, float)) or isinstance(valor, bool):
        return None
    probs = valor_esperado.get("probabilidades") or {}
    pess, base, otim = probs.get("pessimista"), probs.get("base"), probs.get("otimista")
    rotulo_prob = (
        f"{pess:.0%}/{base:.0%}/{otim:.0%}"
        if all(isinstance(p, (int, float)) and not isinstance(p, bool) for p in (pess, base, otim))
        else "heurística fixa"
    )
    return (
        f"Valor esperado ponderado ({rotulo_prob}, pessimista/base/otimista): "
        f"{_reais(valor, fmt, moeda=moeda)} — heurística de produto, NÃO é probabilidade calibrada "
        "estatisticamente."
    )


def _render_valor_esperado_resumo(model_builder: dict, moeda: str, prefs: dict) -> bool:
    """Resumo de 1 linha do valor esperado ponderado pelos 3 cenários
    (Fase B de docs/auditoria-valuation-autonomo-cenarios-20261130.md,
    seção 4): decisão de produto já tomada pelo Rodrigo (heurística fixa
    25/50/25) - só exibe a frase com o rótulo explícito de heurística
    (ver `_texto_valor_esperado`), nunca um número sem o aviso ao lado.
    Retorna False sem renderizar nada quando o valor esperado não existe
    (DCF/P-VP Gordon bloqueado ou cenário individual ausente)."""
    fmt = prefs["formato_numerico"]
    texto = _texto_valor_esperado((model_builder or {}).get("valor_esperado"), moeda, fmt)
    if texto is None:
        return False
    st.markdown(f"<div class='v360-nota' title='Heurística fixa de produto (25/50/25), não calibrada estatisticamente.'>{texto}</div>", unsafe_allow_html=True)
    return True


def _render_sensibilidade_resumo(model_builder: dict, prefs: dict) -> bool:
    """Resumo de 1 linha da matriz de sensibilidade do DCF (WACC ×
    crescimento), decisão de UX da Fase A de
    `docs/auditoria-valuation-autonomo-cenarios-20261130.md` (seção 4):
    o documento identificou que a matriz 5×5 só aparecia no aprofundamento
    do parecer do Comitê, nunca na Visão 360, e deixou em aberto "decidir
    com o Rodrigo se ela deveria também aparecer (resumida)... sem
    duplicar a tabela completa". Decisão tomada nesta missão (sessão
    autônoma, risco classificado como baixo pelo próprio documento): expor
    só a frase de 1 linha, nunca a tabela 5×5 inteira (essa continua só no
    Comitê). Retorna False sem renderizar nada quando a sensibilidade é
    estruturalmente ausente (P/VP Gordon) ou indisponível."""
    fmt = prefs["formato_numerico"]
    texto = _texto_sensibilidade_dcf((model_builder or {}).get("sensibilidade"), fmt)
    if texto is None:
        return False
    st.markdown(f"<div class='v360-nota'>{texto}</div>", unsafe_allow_html=True)
    return True


# ============================================================
# DCF operacional automático + reverse DCF (missão "Visão 360 - expor
# dados ocultos", 2026-12-18) - todo número abaixo já está calculado em
# `consolidado['dcf_operacional']`/`consolidado['reverse_dcf']` (data/
# coordenador_central/fluxos.py:_anexar_dcf_operacional/_reverse_dcf) e
# em `consolidado['dcf_operacional']['alertas_qualidade']` (data/
# coordenador_central/qualidade_contabil.py) - a auditoria que originou
# esta missão encontrou que esses três recursos JÁ RODAVAM em produção,
# testados, mas a UI nunca lia as chaves certas. Nada aqui recalcula
# nada: é composição sobre o consolidado, mesmo princípio do resto deste
# módulo (ver docstring do topo do arquivo)."""

_ROTULO_NIVEL_ALERTA_QUALIDADE = {
    "alerta": ds.NIVEL_ALERTA,
}


def _render_alertas_qualidade(dcf_operacional: dict):
    """Item 2 do pedido: red flags de qualidade contábil (data/
    coordenador_central/qualidade_contabil.py) - cada um já vem com tipo,
    mensagem e evidência; `severidade` do módulo é sempre "alerta"
    (nunca "bloqueio" - ver docstring daquele módulo), reaproveitada
    aqui, nunca substituída por uma escala nova.

    Exigência explícita do Rodrigo: deixar INEQUÍVOCO, visual e
    textualmente, que isto é sinal de qualidade de DADO/CONTÁBIL - nunca
    recomendação de compra/venda. O banner de aviso é renderizado mesmo
    quando a lista está vazia (confirma que a checagem rodou e não achou
    nada), e também quando `disponivel=False` (explica por que não deu
    pra nem tentar) - nunca um silêncio ambíguo entre "sem red flag" e
    "não checou"."""
    alertas = dcf_operacional.get("alertas_qualidade")
    if alertas is None:
        return  # análise antiga/mock sem esta chave - nunca finge ter checado
    ds.subtitulo("Alertas de qualidade contábil")
    st.markdown(
        "<div class='v360-aviso-confianca'>Isto é sinal de QUALIDADE DE DADO/CONTÁBIL (lucro vs. caixa, "
        "cobertura de juros, CAPEX estrutural) — <b>NUNCA uma recomendação de compra ou venda</b>. "
        "Avalie junto do resto da tese do Comitê, nunca como veredito isolado.</div>",
        unsafe_allow_html=True,
    )
    if not alertas:
        ds.vazio("Nenhum red flag de qualidade contábil disparado nesta análise (ou histórico anual "
                 "insuficiente para avaliar os 3 padrões).")
        return
    linhas = []
    for alerta in alertas:
        if not isinstance(alerta, dict):
            continue
        nivel = _ROTULO_NIVEL_ALERTA_QUALIDADE.get(str(alerta.get("severidade") or "").lower(), ds.NIVEL_ALERTA)
        linhas.append(
            ds.badge_html(str(alerta.get("tipo") or "ALERTA").upper().replace("_", " "), nivel)
            + " " + html.escape(str(alerta.get("mensagem") or ""))
        )
    ds.lista_compacta(linhas)


def _render_margem_seguranca(dcf_operacional: dict, fmt: str):
    """Item 4 do pedido: margem de segurança (dcf_operacional.py:
    `margem_seguranca_pct`, já calculada - `(1 - preço/valor_intrínseco)
    × 100`) - nunca confundida com "potencial"/upside, que já aparece em
    outro lugar da tela (ver `_render_veredito`/`_ROTULO_PRECO_ALVO`):
    margem de segurança é sobre QUANTO O PREÇO PODE CAIR e ainda estar
    dentro da tese; potencial/upside é sobre quanto pode SUBIR até o
    preço-alvo. Os dois partem do MESMO valor intrínseco, lidos de
    ângulos opostos - nota explícita abaixo pra nunca ficar ambíguo."""
    if not dcf_operacional.get("disponivel"):
        return
    margem = dcf_operacional.get("margem_seguranca_pct")
    alvo = dcf_operacional.get("preco_alvo")
    moeda = dcf_operacional.get("moeda") or "R$"
    ds.subtitulo("Margem de segurança (motor operacional)")
    if margem is None:
        ds.vazio("Margem de segurança indisponível: falta a cotação atual pra comparar com o valor "
                 "intrínseco do motor operacional (upside/margem de segurança exigem os dois).")
        return
    metricas = [
        ("VALOR INTRÍNSECO", _reais(alvo, fmt, moeda=moeda), "DCF operacional bottom-up"),
        ("MARGEM DE SEGURANÇA", ds.variacao_html(margem, fmt), "preço atual vs. valor intrínseco"),
    ]
    st.markdown(ds.faixa_metricas_html(metricas, minimo=170), unsafe_allow_html=True)
    st.markdown(
        "<div class='v360-nota'>Margem de segurança ≠ potencial de valorização (upside, exibido no "
        "Veredito/Resumo acima): margem de segurança mede a folga entre o preço ATUAL e o valor "
        "intrínseco (quanto o preço pode cair e ainda estar dentro da tese); potencial mede quanto o "
        "preço pode SUBIR até o preço-alvo. Valor negativo de margem de segurança significa que o preço "
        "atual já está ACIMA do valor intrínseco deste motor — não há folga de proteção.</div>",
        unsafe_allow_html=True,
    )


def _render_projecao_operacional(dcf_operacional: dict, fmt: str):
    """Item 3 do pedido: projeção ano a ano alimentada pelos vetores REAIS
    já calculados automaticamente (data/coordenador_central/
    premissas_operacional.py), reaproveitando o MESMO padrão visual do
    simulador manual (ui/dcf_operacional.py) - mas aqui a origem de cada
    premissa é exposta (`_diagnostico`, já calculado por premissas_
    operacional.py) em vez de "100% premissa digitada".

    Distinção visual pedida explicitamente: histórico real (ano-base,
    rótulo "histórico real") vs. projeção automática (5 anos seguintes,
    rótulo "projeção · fade automático") - nunca a mesma aparência pros
    dois, que têm nível de certeza diferente. Não há premissa manual
    neste caminho automático (diferente do simulador de ui/
    dcf_operacional.py) - por isso só duas categorias aparecem aqui."""
    if not dcf_operacional.get("disponivel"):
        motivo = dcf_operacional.get("motivo") or "motivo não informado nesta análise."
        ds.vazio(f"Projeção operacional indisponível: {motivo}")
        return
    premissas = dcf_operacional.get("premissas") or {}
    diagnostico = premissas.get("_diagnostico") or {}
    moeda = dcf_operacional.get("moeda") or "R$"
    projecao = dcf_operacional.get("projecao") or []
    anos_hist = premissas.get("historico_anos_usados") or []
    receita_base = premissas.get("receita_base")

    fonte = dcf_operacional.get("fonte_premissas")
    if fonte:
        st.markdown(
            f"<div class='v360-nota'>Origem das premissas: {html.escape(str(fonte))}</div>",
            unsafe_allow_html=True,
        )

    # Origem de CADA premissa (pedido explícito: "crescimento ano 1: X%,
    # de onde: mediana histórica N anos") - só o que `_diagnostico` já
    # trouxe calculado, nunca um texto novo inventado aqui.
    origens = []
    if diagnostico.get("taxa_inicial_crescimento") is not None:
        n = len(diagnostico.get("crescimentos_yoy_historicos") or [])
        origens.append(
            f"Crescimento de receita (ano 1): {diagnostico['taxa_inicial_crescimento']:+.1%} — mediana "
            f"de {n} crescimento(s) YoY histórico(s) real(is); converge linearmente até o crescimento "
            f"perpétuo (g terminal) no ano 5."
        )
    if diagnostico.get("margem_ebit_mediana") is not None:
        n = len(diagnostico.get("margens_historicas") or [])
        origens.append(
            f"Margem EBIT (constante, 5 anos): {diagnostico['margem_ebit_mediana']:.1%} — mediana de "
            f"{n} exercício(s) real(is) (EBIT ÷ receita)."
        )
    if diagnostico.get("da_sobre_receita_mediana") is not None:
        n = len(diagnostico.get("da_sobre_receita_historicas") or [])
        origens.append(
            f"D&A/receita (constante, 5 anos): {diagnostico['da_sobre_receita_mediana']:.1%} — mediana "
            f"de {n} exercício(s) real(is)."
        )
    if diagnostico.get("capex_sobre_receita_mediana") is not None:
        n = len(diagnostico.get("capex_sobre_receita_historicas") or [])
        origens.append(
            f"CAPEX/receita (constante, 5 anos): {diagnostico['capex_sobre_receita_mediana']:.1%} — "
            f"mediana de {n} exercício(s) real(is)."
        )
    if diagnostico.get("aliquota_efetiva_mediana") is not None:
        n = len(diagnostico.get("aliquotas_historicas_anos_com_lucro") or [])
        origens.append(
            f"Alíquota efetiva de impostos: {diagnostico['aliquota_efetiva_mediana']:.1%} — mediana de "
            f"{n} exercício(s) real(is) com lucro antes de impostos positivo."
        )
    if origens:
        with st.expander("De onde vem cada premissa desta projeção"):
            ds.lista_compacta(html.escape(o) for o in origens)

    cabecalhos = [("Ano", "e"), ("Origem", "e"), ("Receita", "d"), ("EBIT", "d"), ("NOPAT", "d"),
                  ("D&A", "d"), ("CAPEX", "d"), ("FCF", "d")]
    linhas_tabela = []
    if isinstance(receita_base, (int, float)) and not isinstance(receita_base, bool):
        ano_label = str(anos_hist[0]) if anos_hist else "ano-base"
        linhas_tabela.append([
            (html.escape(ano_label), "e"),
            (ds.badge_html("HISTÓRICO REAL", ds.NIVEL_NEUTRO), "e"),
            (_reais(receita_base, fmt, moeda=moeda), "d"),
            ("—", "d"), ("—", "d"), ("—", "d"), ("—", "d"), ("—", "d"),
        ])
    for item in projecao:
        linhas_tabela.append([
            (f"Ano {item.get('ano')}", "e"),
            (ds.badge_html("PROJEÇÃO · FADE AUTOMÁTICO", ds.NIVEL_ALERTA), "e"),
            (_reais(item.get("receita"), fmt, moeda=moeda), "d"),
            (_reais(item.get("ebit"), fmt, moeda=moeda), "d"),
            (_reais(item.get("nopat"), fmt, moeda=moeda), "d"),
            (_reais(item.get("depreciacao_amortizacao"), fmt, moeda=moeda), "d"),
            (_reais(item.get("capex"), fmt, moeda=moeda), "d"),
            (_reais(item.get("fcf"), fmt, moeda=moeda), "d"),
        ])
    if linhas_tabela:
        st.markdown(ds.tabela_html(cabecalhos, linhas_tabela, min_largura=760), unsafe_allow_html=True)


def _render_reverse_dcf(consolidado: dict, model_builder: dict, dcf_operacional: dict):
    """Item 1 do pedido: reverse DCF - que crescimento perpétuo (motor
    agregado) e que margem EBIT (motor operacional) o MERCADO já embute
    no preço de hoje, lado a lado com a premissa EQUIVALENTE do DCF
    tradicional (mesmo motor). `consolidado['reverse_dcf']` já vem
    calculado por data/coordenador_central/fluxos.py:_reverse_dcf (zero
    cálculo nesta função). 'Sem solução' dentro do intervalo plausível é
    um resultado VÁLIDO do modelo (as funções de origem já documentam
    isso) - nunca escondido nem tratado como erro aqui."""
    reverse = consolidado.get("reverse_dcf")
    if not isinstance(reverse, dict):
        return
    agregado = reverse.get("crescimento_terminal_implicito_motor_agregado") or {}
    operacional = reverse.get("margem_ebit_implicita_motor_operacional") or {}
    if not agregado and not operacional:
        return

    ds.subtitulo("Premissas implícitas de mercado (Reverse DCF)")
    st.markdown(
        "<div class='v360-nota'>Pergunta inversa do DCF: dado o preço de HOJE, que premissa o mercado já "
        "embute? Comparação direta com a premissa equivalente usada no DCF tradicional do mesmo motor — "
        "nenhum preço-alvo é recalculado aqui, e 'sem solução dentro do intervalo plausível' é um "
        "resultado válido do modelo, não um erro.</div>",
        unsafe_allow_html=True,
    )

    premissas_agregado = model_builder.get("premissas") or {}
    g_premissa = premissas_agregado.get("g_terminal")
    if agregado.get("disponivel"):
        metricas = [("CRESCIMENTO IMPLÍCITO (MERCADO)", ds.pct_html(agregado.get("g_terminal_implicito")),
                     "motor agregado · DCF")]
        if isinstance(g_premissa, (int, float)) and not isinstance(g_premissa, bool):
            metricas.append(("PREMISSA EQUIVALENTE (DCF TRADICIONAL)", ds.pct_html(g_premissa),
                              "g terminal usado no DCF do Comitê"))
        st.markdown(ds.faixa_metricas_html(metricas, minimo=190), unsafe_allow_html=True)
    elif agregado.get("motivo"):
        st.markdown(
            f"<div class='v360-nota'>Crescimento implícito (motor agregado) indisponível: "
            f"{html.escape(str(agregado['motivo']))}</div>",
            unsafe_allow_html=True,
        )

    margem_vetor_op = (dcf_operacional.get("premissas") or {}).get("margem_ebit") or []
    margem_premissa = margem_vetor_op[0] if margem_vetor_op else None
    if operacional.get("disponivel"):
        delta = operacional.get("delta_margem_ebit_implicito_pp")
        margem_vetor_implicito = operacional.get("margem_ebit_implicita_vetor") or []
        margem_implicita = margem_vetor_implicito[0] if margem_vetor_implicito else None
        rotulo_delta = f"delta de {delta:+.1f} p.p. sobre a mediana histórica" if delta is not None else "motor operacional"
        metricas = [("MARGEM EBIT IMPLÍCITA (MERCADO)", ds.pct_html(margem_implicita), rotulo_delta)]
        if isinstance(margem_premissa, (int, float)) and not isinstance(margem_premissa, bool):
            metricas.append(("PREMISSA EQUIVALENTE (DCF OPERACIONAL)", ds.pct_html(margem_premissa),
                              "margem EBIT mediana histórica usada no DCF operacional"))
        st.markdown(ds.faixa_metricas_html(metricas, minimo=190), unsafe_allow_html=True)
    elif operacional.get("motivo"):
        st.markdown(
            f"<div class='v360-nota'>Margem EBIT implícita (motor operacional) indisponível: "
            f"{html.escape(str(operacional['motivo']))}</div>",
            unsafe_allow_html=True,
        )


def _render_dcf_operacional(ticker: str, consolidado: dict, model_builder: dict, prefs: dict):
    """Seção "DCF Operacional (bottom-up automático)" - reúne os itens
    1-4 da missão "Visão 360 - expor dados ocultos" (2026-12-18): reverse
    DCF, red flags de qualidade contábil, projeção ano a ano e margem de
    segurança. Tudo lido de `consolidado['dcf_operacional']`/
    `consolidado['reverse_dcf']`, já calculados por data/
    coordenador_central/fluxos.py em TODO `analisar_ticker` - nunca
    recalculado aqui."""
    fmt = prefs["formato_numerico"]
    dcf_operacional = consolidado.get("dcf_operacional")
    if not isinstance(dcf_operacional, dict):
        return
    ds.secao("DCF operacional (bottom-up automático)",
             "projeção receita → EBIT → NOPAT → FCF, histórico real + fade automático")
    if not dcf_operacional.get("disponivel"):
        ds.vazio(
            f"DCF operacional indisponível para {html.escape(ticker)}: "
            f"{html.escape(str(dcf_operacional.get('motivo') or 'motivo não informado nesta análise.'))}"
        )
        # Red flags/reverse DCF continuam úteis mesmo com o motor
        # operacional bloqueado - alertas_qualidade usa só histórico
        # anual (não depende do DCF ter calculado) e o reverse do motor
        # AGREGADO pode continuar disponível mesmo com o operacional
        # bloqueado.
        _render_alertas_qualidade(dcf_operacional)
        _render_reverse_dcf(consolidado, model_builder, dcf_operacional)
        return

    divergencia = dcf_operacional.get("divergencia_vs_motor_agregado_pct")
    alvo_agregado = dcf_operacional.get("preco_alvo_motor_agregado")
    if isinstance(divergencia, (int, float)) and not isinstance(divergencia, bool):
        st.markdown(
            "<div class='v360-nota'>Divergência vs. motor agregado (DCF do Comitê, "
            + _reais(alvo_agregado, fmt, moeda=dcf_operacional.get("moeda") or "R$")
            + f"): {ds.variacao_html(divergencia, fmt)}. Os dois motores respondem a mesma pergunta com "
            "premissas estruturalmente diferentes (Ke puro sobre FCFE líquido de dívida x WACC sobre "
            "FCFF com dívida real) - divergir não é erro, mas uma divergência grande merece checar as "
            "premissas de cada um antes de usar qualquer um dos dois isoladamente.</div>",
            unsafe_allow_html=True,
        )
    _render_margem_seguranca(dcf_operacional, fmt)
    _render_alertas_qualidade(dcf_operacional)
    with st.expander("Projeção ano a ano e origem das premissas"):
        _render_projecao_operacional(dcf_operacional, fmt)
    _render_reverse_dcf(consolidado, model_builder, dcf_operacional)


def _render_valuation(ticker: str, linha: dict | None, comite: dict, prefs: dict,
                      perfil: dict | None = None):
    """Seção central do terminal, em 3 partes claramente separadas:

    1. RESUMO - preço atual, preço justo de cada modelo que existe,
       potencial, modelo utilizado, data-base e status do cálculo.
    2. MODELOS - DCF do Comitê (com os 3 cenários), múltiplo relativo
       (P/L setorial), consenso das casas e o DCF interativo com as
       premissas do usuário, cada um com sua origem explícita. Modelos
       diferentes apontando preços diferentes é esperado, não bug - fica
       dito na tela.
    3. CENÁRIOS - bear/base/bull quando o Model Builder tiver rodado.

    NENHUM modelo, premissa ou cálculo novo é introduzido aqui: os preços
    justos vêm do consolidado do Comitê e o DCF interativo é o mesmo
    controle_dcf_inline de ANÁLISES > Empresas. Lacunas estruturais (ex.:
    não existe modelo setorial específico - banco/seguradora/utility usam
    o mesmo DCF genérico) estão documentadas no relatório da missão, não
    improvisadas aqui."""
    fmt = prefs["formato_numerico"]
    linha = linha or {}
    consolidado = comite.get("consolidado") or {}
    sinal = consolidado.get("sinal_comite") or {}
    model_builder = _analista(consolidado, "model_builder") or {}
    moeda = sinal.get("moeda_preco_alvo_modelo") or model_builder.get("moeda") or "R$"
    preco_atual = linha.get("preco") if linha.get("preco") is not None else sinal.get("preco_atual")

    alvo_modelo = sinal.get("preco_alvo_modelo")
    alvo_pl = sinal.get("preco_alvo_pl_setorial")
    alvo_consenso = sinal.get("preco_alvo_consenso")
    upside_modelo = sinal.get("upside_modelo_pct")

    # Quando o DCF não roda, a consolidação copia a estimativa por P/L
    # setorial para `preco_alvo_modelo` - os dois campos passam a ter o
    # MESMO número. Mostrar as duas linhas então fazia 1 proxy fraco
    # parecer 2 métodos independentes convergindo no mesmo preço, ainda
    # por cima atribuindo um deles a "Model Builder" e rotulando o
    # potencial como "DCF vs. cotação" quando nenhum DCF existiu (achado
    # da 2a revisão independente da PR #372). A origem agora vem marcada
    # no consolidado (`origem_preco_alvo_modelo`): sendo duplicata, a
    # linha do modelo sai do Resumo e só a do P/L setorial fica - a
    # informação não some, deixa de ser contada duas vezes.
    duplicata_pl = sinal.get("origem_preco_alvo_modelo") == "PL_SETORIAL"
    ds.secao("Resumo", "preço atual × preço justo estimado")
    resumo = [
        ("PREÇO ATUAL", _reais(preco_atual, fmt, fallback="indisponível"),
         comite_ui.fmt_data(sinal.get("preco_atual_consultado_em")) if sinal.get("preco_atual_consultado_em") else None),
    ]
    if not duplicata_pl:
        resumo += [
            (_ROTULO_PRECO_ALVO["preco_alvo_modelo"],
             _reais(alvo_modelo, fmt, fallback="não calculado", moeda=moeda), "Model Builder"),
            ("POTENCIAL", ds.variacao_html(upside_modelo, fmt) if isinstance(upside_modelo, (int, float)) else "—",
             "DCF vs. cotação"),
        ]
    resumo += [
        (_ROTULO_PRECO_ALVO["preco_alvo_pl_setorial"],
         _reais(alvo_pl, fmt, fallback="não calculado", moeda=moeda), "múltiplo relativo"),
        (_ROTULO_PRECO_ALVO["preco_alvo_consenso"],
         _reais(alvo_consenso, fmt, fallback="não disponível", moeda=moeda), "estimativa de terceiro"),
    ]
    st.markdown(ds.faixa_metricas_html(resumo, grande=True, minimo=150), unsafe_allow_html=True)
    if duplicata_pl:
        st.markdown(
            "<div class='v360-nota'>Não há preço justo de modelo próprio nesta análise: o campo de "
            "preço justo do Comitê recebeu a MESMA estimativa por P/L setorial mostrada acima (nenhum "
            "DCF foi calculado), por isso aparece uma vez só — dois rótulos para o mesmo número "
            "sugeririam dois métodos independentes chegando ao mesmo preço.</div>",
            unsafe_allow_html=True,
        )
    _render_potencial_referencias(sinal, alvo_pl, alvo_consenso, preco_atual, fmt)
    _render_valuation_ausente(sinal)

    if comite["estado"] != "ok":
        ds.vazio(
            "Preço justo proprietário (DCF do Comitê), referência por P/L setorial e consenso das casas "
            "só aparecem depois de uma análise do Comitê para este ticker. Abaixo, o modelo aplicável a "
            "esta empresa calcula um preço justo com as premissas que você informar."
        )
    else:
        data_base = model_builder.get("data_base") or comite_ui.fmt_data((comite.get("analise") or {}).get("iniciado_em"))
        # A nota descreve O MÉTODO QUE DE FATO PRODUZIU O NÚMERO exibido -
        # nunca um método fixo, nunca um texto que contradiga a própria
        # faixa de métricas logo acima.
        #
        # Dois bugs distintos foram corrigidos aqui, nesta ordem:
        # (a) a versão original afirmava "Modelo: DCF de 5 anos + Gordon
        #     Growth, líquido de dívida" em TODA análise com consolidado,
        #     inclusive nas (muitas) sem DCF nenhum e inclusive pra
        #     seguradora/banco, onde esse modelo não é o aplicável;
        # (b) a 1a correção passou a checar só `model_builder.recomendacao
        #     == "MODELADO"`, que conhece APENAS o caminho do DCF - mas
        #     `sinal_comite["preco_alvo_modelo"]` também é preenchido pelo
        #     fallback legado da estimativa mecânica por P/L setorial (ver
        #     consolidacao.py, bloco `if alvo_modelo is None:`). Quando o
        #     DCF não rodava e esse fallback preenchia um preço, a tela
        #     mostrava o valor real em "PREÇO JUSTO · DCF" E, logo abaixo,
        #     "Nenhum modelo de preço justo foi executado nesta análise" -
        #     a mesma classe de autocontradição que esta missão veio
        #     eliminar (achado da revisão independente da PR #372).
        #
        # A fonte da verdade agora é a dupla que a consolidação mantém
        # consistente: existe preço justo <=> existe rótulo de método.
        preco_justo = sinal.get("preco_alvo_modelo")
        metodo_usado = sinal.get("metodo_preco_alvo_modelo")
        if duplicata_pl:
            # A nota de deduplicação logo abaixo do Resumo já nomeou o
            # método (estimativa por P/L setorial) e explicou por que só
            # aparece uma vez - repetir aqui seria dizer o mesmo 2x na
            # mesma coluna (regra de UX do pedido: eliminar repetição
            # entre seções). Só a data-base ainda não foi dita.
            st.markdown(
                f"<div class='v360-nota'>Data-base da análise: {html.escape(str(data_base))}.</div>",
                unsafe_allow_html=True,
            )
        elif preco_justo is not None:
            st.markdown(
                "<div class='v360-nota'>Modelo utilizado: "
                + html.escape(str(metodo_usado or "método não identificado nesta análise"))
                + f" · data-base {html.escape(str(data_base))}. Modelos diferentes podem apontar "
                "preços justos diferentes para o mesmo papel — isso é esperado (premissas e fontes "
                "distintas), não um erro.</div>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f"<div class='v360-nota'>Nenhum modelo de preço justo foi executado nesta análise "
                f"(data-base {html.escape(str(data_base))}) — o motivo de cada caminho está acima. "
                "A recomendação do Comitê acima vem do saldo de indicadores, não de uma comparação "
                "entre preço e valor.</div>",
                unsafe_allow_html=True,
            )

    # Cabeçalho "Cenários" só existe quando há cenário pra mostrar. Antes
    # a seção aparecia sempre e, quando o DCF não tinha rodado, repetia
    # pela 2a vez na mesma coluna a informação que `_render_valuation_
    # ausente` já deu logo acima, com mais detalhe (eliminar repetição
    # entre seções é regra explícita de UX do pedido).
    if _tem_cenarios_dcf(model_builder):
        ds.secao("Cenários", "bear / base / bull do DCF do Comitê")
        _render_cenarios_dcf(model_builder, prefs)
        _render_sensibilidade_resumo(model_builder, prefs)
        _render_valor_esperado_resumo(model_builder, moeda, prefs)

    # DCF operacional automático + reverse DCF + red flags de qualidade
    # contábil + margem de segurança (missão "Visão 360 - expor dados
    # ocultos", 2026-12-18) - só existe depois de uma análise do Comitê
    # (mesma condição de `model_builder`/cenários acima).
    if comite["estado"] == "ok":
        _render_dcf_operacional(ticker, consolidado, model_builder, prefs)

    # Qual método se aplica a ESTA empresa vem ANTES de oferecer o DCF:
    # pra banco/seguradora o modelo setorial substitui o DCF genérico
    # (que é estruturalmente inadequado ali, não só impreciso) e o
    # controle de FCF/WACC nem aparece - ver _render_metodo_adequado.
    if _render_metodo_adequado(ticker, linha, prefs, perfil):
        return

    ds.secao("DCF interativo", "premissas informadas por você")
    if linha.get("fluxo_caixa_livre") is None:
        ds.vazio(
            "DCF interativo indisponível para este ticker: não há fluxo de caixa livre ANUAL "
            "(ponto atual do yfinance) para descontar. O acumulado no ano da CVM nunca fecha 12 meses "
            "nesta integração e não serve de base anual sem fabricar uma anualização."
        )
        return
    st.markdown(
        "<div class='v360-nota'>O PREGÃO nunca assume taxa de crescimento nem taxa de desconto: "
        "informe as duas premissas e o preço-alvo é calculado na hora, com a dívida líquida "
        "subtraída e a sensibilidade WACC × crescimento disponível abaixo do resultado.</div>",
        unsafe_allow_html=True,
    )
    try:
        controle_dcf_inline(ticker, linha, None)
    except Exception as exc:
        print(f"[visao_360] DCF interativo falhou pra {ticker}: {exc!r}")
        ds.vazio("Não foi possível calcular o DCF interativo agora.")


def _render_potencial_referencias(sinal: dict, alvo_pl, alvo_consenso, preco_atual, fmt: str):
    """Potencial das referências de preço justo, LIDO do consolidado.

    Correção da missão de 2026-11-28 (pedido explícito: "mover qualquer
    cálculo de upside/potencial que hoje é feito na camada de UI pra a
    camada de consolidação, expondo como campo do resultado, não
    recalculado na tela"). O que acontecia antes: esta função dividia
    `alvo / preco_atual` com a cotação de AGORA (linha_valuation),
    enquanto `sinal_comite` já trazia `upside_pl_setorial_pct` e
    `upside_consenso_pct` calculados contra a cotação da DATA DA ANÁLISE -
    dois potenciais diferentes pro mesmo preço-alvo na mesma tela, com
    data-base diferente e nada dizendo isso ao usuário.

    Agora o caminho normal é `sinal_comite["precos_referencia"]`, que traz
    cada potencial junto do preço-base que o originou. O recálculo local
    (ui/analises_tab.py:potencial_pct, o MESMO helper de produção)
    sobrevive só pro caso em que NÃO existe análise do Comitê - e aí fica
    rotulado como cálculo feito agora, nunca confundido com o número da
    consolidação."""
    referencias = [r for r in (sinal.get("precos_referencia") or []) if isinstance(r, dict)]
    partes = []
    if referencias:
        for referencia in referencias:
            if referencia.get("chave") == "modelo":
                continue  # já aparece como "POTENCIAL" na faixa de métricas acima
            potencial = referencia.get("upside_pct")
            if isinstance(potencial, (int, float)):
                partes.append(
                    f"{html.escape(str(referencia.get('rotulo') or referencia.get('chave')))} "
                    f"{ds.variacao_html(potencial, fmt, casas=1)}"
                )
        if partes:
            base = comite_ui.fmt_data(referencias[0].get("preco_base_em"))
            st.markdown(
                "<div class='v360-nota'>Potencial das referências (calculado na consolidação, "
                f"contra a cotação de {html.escape(base)}): " + " · ".join(partes) + ".</div>",
                unsafe_allow_html=True,
            )
        return

    for rotulo, alvo in (("P/L setorial", alvo_pl), ("consenso das casas", alvo_consenso)):
        potencial = potencial_pct(alvo, preco_atual)
        if potencial is not None:
            partes.append(f"{html.escape(rotulo)} {ds.variacao_html(potencial, fmt, casas=1)}")
    if partes:
        st.markdown(
            "<div class='v360-nota'>Potencial recalculado agora contra a cotação do momento "
            "(sem análise do Comitê para este ticker): " + " · ".join(partes) + ".</div>",
            unsafe_allow_html=True,
        )


# Prefixo LITERAL usado por data/coordenador_central/premissas_automaticas.py
# (função `_bloqueado`) quando bloqueia por FALTA DE DADO real (não por
# rejeição de modelo - ver TIPO_BLOQUEIO_DADO_AUSENTE lá). Usado só por
# `_render_valuation_ausente` abaixo pra decidir se vale avisar que o
# insumo pode já ter voltado a estar disponível - nunca pra mudar nenhum
# número, só pra explicar um achado real (ver comentário na função).
_PREFIXO_MOTIVO_DADO_AUSENTE = "Dado(s) real(is) indisponível(is) para montar premissas automáticas"


def _render_valuation_ausente(sinal: dict):
    """POR QUE não há preço justo - item 7 do pedido ("Sem dado
    suficiente: 'Valuation indisponível — dados insuficientes para uma
    estimativa confiável', explicando o que falta").

    Antes a tela dizia só "não calculado" em 3 campos e seguia adiante;
    o motivo existia espalhado no payload (campos_faltantes do Model
    Builder, motivo do comparativo setorial, contagem de casas) e não era
    exibido em lugar nenhum. Agora vem do campo estruturado
    `motivo_preco_alvo_modelo`, montado na consolidação."""
    motivo = sinal.get("motivo_preco_alvo_modelo") or {}
    motivos = [m for m in (motivo.get("motivos") or []) if isinstance(m, dict)]
    if not motivos:
        return
    # O motivo passa a existir SEMPRE que o DCF real não rodou - inclusive
    # quando a estimativa por P/L setorial preencheu o campo de preço
    # justo. Antes, esse preenchimento suprimia toda esta seção e o
    # analista perdia justamente a lista de premissas que destravariam o
    # DCF (achado da 2a revisão independente da PR #372: são informações
    # complementares, não mutuamente exclusivas). A frase de abertura
    # muda conforme exista ou não algum preço estimado - afirmar
    # "valuation indisponível" com um número na tela seria a mesma
    # autocontradição que esta missão veio eliminar.
    if sinal.get("preco_alvo_modelo") is None:
        ds.vazio("Valuation indisponível — dados insuficientes para uma estimativa confiável. "
                 f"Os {len(motivos)} caminhos de preço justo do terminal estão bloqueados por motivos diferentes:")
    else:
        ds.vazio("Nenhum modelo de valor próprio (DCF) rodou nesta análise. O que bloqueou cada "
                 "caminho mais forte de preço justo:")
    linhas = []
    for item in motivos:
        detalhe = str(item.get("motivo") or "motivo não informado")
        faltantes = [str(c) for c in (item.get("campos_faltantes") or []) if c]
        if faltantes:
            detalhe += f" (falta: {', '.join(faltantes)})"
        linhas.append(f"<b>{html.escape(str(item.get('caminho') or '—'))}</b>: {html.escape(detalhe)}")
    ds.lista_compacta(linhas)

    # Achado real (BPAC11, 2026-12-08 - ver docs/auditoria da missão):
    # este resumo lê a análise JÁ PERSISTIDA do Comitê (_carregar_comite
    # nunca dispara execução nova - só leitura), enquanto a seção "Método
    # aplicável" mais abaixo sempre busca fundamentos FRESCOS
    # (linha_valuation) no instante da renderização. Quando o bloqueio é
    # por "dado real indisponível" (não uma rejeição de modelo), o insumo
    # pode já estar disponível agora - confirmado com rede real pra BPAC11
    # (2026-12-08): o ROE reportado ausente na análise persistida do
    # Comitê veio presente e coerente (24,36%, igual ao indicador
    # fundamentalista da própria tela) numa consulta nova via
    # linha_valuation, porque o yfinance tem falhas transitórias
    # conhecidas nesse tipo de chamada (já documentado em
    # TIPO_BLOQUEIO_DADO_AUSENTE, data/coordenador_central/
    # premissas_automaticas.py). Isso NUNCA foi um bug de cálculo - os dois
    # caminhos usam o fundamento que tinham no momento de cada um; o bug
    # real era a tela não dizer que são dois momentos de consulta
    # diferentes, fazendo um bloqueio antigo parecer contradizer um
    # cálculo novo bem-sucedido. Nenhum número é recalculado aqui - só o
    # texto nomeia os dois momentos.
    consultado_em = sinal.get("preco_atual_consultado_em")
    if consultado_em and any(
        str(item.get("motivo") or "").startswith(_PREFIXO_MOTIVO_DADO_AUSENTE) for item in motivos
    ):
        quando = _hora_consulta(consultado_em) or comite_ui.fmt_data(consultado_em)
        st.markdown(
            "<div class='v360-nota'>Os bloqueios por \"dado real indisponível\" acima refletem os "
            f"fundamentos consultados em {html.escape(str(quando))} (quando esta análise do Comitê "
            "rodou) — a fonte (yfinance) tem falhas transitórias conhecidas nesse tipo de consulta. "
            "Se a seção \"Método aplicável\" mais abaixo (que sempre busca o dado consultado agora) "
            "calcular com sucesso, é porque o insumo voltou a estar disponível — não é uma "
            "contradição entre os dois cálculos, e sim dois momentos de consulta diferentes.</div>",
            unsafe_allow_html=True,
        )


def _render_metodo_adequado(ticker: str, linha: dict, prefs: dict, perfil: dict | None = None):
    """Qual método de valuation se aplica a ESTA empresa, e o modelo
    setorial quando o DCF genérico não serve - item 7 do pedido
    ("métodos adequados ao setor e estrutura da empresa... não obrigar
    DCF pra toda empresa, selecionar método aplicável e explicar a
    escolha").

    Achado estrutural da missão, reproduzido com BBSE3: o terminal tem um
    único motor de valuation próprio (DCF de FCFF líquido de dívida) e o
    oferecia para qualquer empresa - inclusive uma holding de seguros,
    onde a dívida líquida é insumo da operação (e é NEGATIVA em BBSE3:
    −R$ 4,57 bi, que o DCF somaria ao acionista como caixa livre) e o FCF
    não tem significado de FCFF. Ver a docstring de
    data/coordenador_central/valuation_setorial.py.

    Para instituição financeira/seguradora, o controle abaixo calcula o
    P/VP justificado de Gordon — (ROE − g) ÷ (Ke − g) × VPA — com o MESMO
    contrato de premissas do DCF: o PREGÃO nunca assume Ke nem g."""
    # Fontes de setor, da mais curada pra mais ampla. `config.info_ativo`
    # foi REMOVIDO daqui (achado da revisão independente da PR #372): ele
    # nunca devolve "setor"/"industria" - só ticker/mercado/pais/moeda/
    # simbolo_provedor -, então `info.get("setor")` era sempre None e o
    # "fallback yfinance" era código morto. Na prática, qualquer banco ou
    # seguradora fora do dict curado `config.IBOVESPA_SETORES` caía
    # silenciosamente como não-financeiro e recebia o DCF de FCFF errado -
    # exatamente o defeito que valuation_setorial.py existe pra evitar.
    #
    # O fallback REAL é o perfil institucional (data/prices.py:
    # obter_perfil_institucional, via data/empresa_perfil.py), que traz
    # setor e indústria do yfinance - os mesmos campos que já aparecem no
    # cabeçalho "O negócio" desta tela. É dado já buscado e já cacheado
    # nesta renderização: zero requisição nova.
    identificacao = (perfil or {}).get("identificacao") or {}
    escolha = valuation_setorial.metodo_adequado(
        (linha or {}).get("setor"),
        config.IBOVESPA_SETORES.get(ticker),
        identificacao.get("setor"),
        identificacao.get("industria"),
    )

    ds.secao("Método aplicável", "escolhido pela estrutura de capital da empresa")
    st.markdown(
        f"<div class='v360-texto'>{html.escape(str(escolha['descricao']))}</div>"
        f"<div class='v360-nota'>{html.escape(str(escolha['justificativa']))}</div>",
        unsafe_allow_html=True,
    )
    if escolha["dcf_fcff_aplicavel"]:
        return False

    fmt = prefs["formato_numerico"]
    roe_pct = (linha or {}).get("roe")
    vpa = valuation_setorial.vpa_implicito((linha or {}).get("preco"), (linha or {}).get("pvp"))
    if not isinstance(roe_pct, (int, float)) or vpa is None:
        ds.vazio("Múltiplo justo por rentabilidade indisponível para este ticker: exige ROE e "
                 "valor patrimonial por ação (derivado de preço ÷ P/VP), e a fonte de fundamentos "
                 "não reportou os dois nesta consulta.")
        return True

    # Sugestão automática (2026-11-29, premissas automáticas sempre
    # presentes): CAPM (Ke) + crescimento sustentável (g) - ver
    # data/coordenador_central/premissas_automaticas.py. Só PRÉ-POPULA os
    # campos (editáveis, igual sempre foram); o cálculo abaixo continua
    # usando o que está nos campos, nunca o valor automático direto - o
    # analista sempre pode sobrescrever.
    sugestao_pvp = premissas_automaticas.montar_premissas_pvp_gordon(ticker, linha or {})
    ke_sugerido = sugestao_pvp.get("ke")
    g_sugerido = sugestao_pvp.get("g")
    if sugestao_pvp.get("motivo_bloqueio"):
        st.markdown(
            "<div class='v360-nota'>Sugestão automática indisponível para pré-popular os campos: "
            f"{html.escape(str(sugestao_pvp['motivo_bloqueio']))} Informe as duas premissas manualmente "
            "e o múltiplo justo é calculado na hora.</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            "<div class='v360-nota'>Campos pré-preenchidos com a sugestão automática (CAPM: Rf da curva "
            "ANBIMA de 5 anos + beta do PREGÃO + ERP Damodaran; g: ROE × (1 − payout), travado pela "
            "expectativa Focus de IPCA + crescimento real conservador) - edite se quiser.</div>",
            unsafe_allow_html=True,
        )
        # Transparência (2026-12-07, Opção 2 de docs/auditoria-pvp-gordon-
        # bancos-20261207.md): sinaliza quando a SUGESTÃO automática de g
        # usou o teto macro, não o ROE × (1 − payout) do ano - nunca muda
        # g_sugerido, só nomeia a origem pro analista entender o número
        # pré-preenchido antes de editar (ou não) os campos abaixo.
        if sugestao_pvp.get("g_limitado_por_teto_macro"):
            st.markdown(
                "<div class='v360-aviso-confianca'>"
                f"{html.escape(str(sugestao_pvp.get('texto_g_limitado_por_teto_macro') or ''))}</div>",
                unsafe_allow_html=True,
            )
    with st.container(key=f"v360_pvp_{ticker}"):
        colunas = st.columns(2)
        ke = colunas[0].number_input(
            "Custo de capital próprio / Ke (% a.a., sugestão automática - edite se quiser)",
            value=round(ke_sugerido * 100, 2) if isinstance(ke_sugerido, (int, float)) else None, step=0.5,
            key=f"v360_pvp_ke_{ticker}",
            help="Pré-preenchido com Ke via CAPM quando o dado real está disponível - nunca um padrão fixo.",
        )
        g = colunas[1].number_input(
            "Crescimento perpétuo / g (% a.a., sugestão automática - edite se quiser)",
            value=round(g_sugerido * 100, 2) if isinstance(g_sugerido, (int, float)) else None, step=0.25,
            key=f"v360_pvp_g_{ticker}",
            help="Pré-preenchido com o crescimento sustentável automático quando o dado real está disponível - nunca um padrão fixo.",
        )
        if ke is None or g is None:
            st.caption("Informe Ke e g para calcular o múltiplo justo e o preço justo por ação.")
            return True

        resultado = valuation_setorial.calcular_pvp_justo_gordon(
            {
                "roe": float(roe_pct) / 100, "ke": float(ke) / 100, "g": float(g) / 100, "vpa": vpa,
                "moeda": (linha or {}).get("moeda") or "R$",
                "fonte_premissas": (
                    "ROE e P/VP: yfinance (data/radar.py:linha_valuation); VPA: preço ÷ P/VP; "
                    "Ke e g: premissas suas."
                ),
                "data_base": str((linha or {}).get("consultado_em") or ""),
            },
            preco_atual=(linha or {}).get("preco"),
        )
        if not resultado.get("disponivel"):
            ds.vazio(str(resultado.get("motivo") or "Múltiplo justo não calculado com estas premissas."))
            return True

        moeda = str(resultado.get("moeda") or "R$")
        st.markdown(
            ds.faixa_metricas_html([
                ("P/VP JUSTO", ds.numero_financeiro_html(resultado["pvp_justo"], 2, fmt, sufixo="x"),
                 "(ROE − g) ÷ (Ke − g)"),
                ("P/VP ATUAL", ds.numero_financeiro_html((linha or {}).get("pvp"), 2, fmt, sufixo="x"), "hoje"),
                ("PREÇO JUSTO", _reais(resultado["preco_alvo"], fmt, moeda=moeda), "múltiplo justo × VPA"),
                ("POTENCIAL",
                 ds.variacao_html(resultado["upside_pct"], fmt)
                 if isinstance(resultado.get("upside_pct"), (int, float)) else "—", "sobre a cotação"),
                ("PAYOUT IMPLÍCITO", ds.pct_html(resultado.get("payout_implicito")), "1 − g ÷ ROE"),
            ], grande=True, minimo=142),
            unsafe_allow_html=True,
        )
        st.markdown(
            f"<div class='v360-nota'>VPA usado: {_reais(vpa, fmt, moeda=moeda)} por ação "
            f"(preço ÷ P/VP, a fonte não publica VPA direto) · ROE: {ds.pct_html(roe_pct, escala=1.0)}. "
            f"{html.escape(str(resultado.get('observacao') or ''))}</div>",
            unsafe_allow_html=True,
        )
        # Transparência (2026-12-07, Opção 2 de docs/auditoria-pvp-gordon-
        # bancos-20261207.md): aviso de contexto quando Ke está muito
        # acima do g usado (ver valuation_setorial.LIMIAR_KE_GAP_G_PP pra
        # calibração) - NUNCA muda pvp_justo/preco_alvo/upside_pct acima,
        # só explica o número já calculado, usando o Ke/g EFETIVAMENTE
        # usados no cálculo (os dos campos acima, editados ou não).
        if resultado.get("aviso_ke_gap_alto"):
            st.markdown(
                "<div class='v360-aviso-confianca'>"
                f"{html.escape(str(resultado.get('aviso_ke_gap_texto') or ''))}</div>",
                unsafe_allow_html=True,
            )
    return True


# ============================================================
# APROFUNDAMENTO - uma seção por vez (ver docstring do módulo).
# ============================================================

def _render_pareceres(ticker: str, comite: dict):
    """Pareceres dos especialistas com navegação de LISTA LATERAL
    compacta (nome + recomendação) e o parecer completo ao lado - pedido
    explícito: "nunca seis nomes amontoados numa linha pouco legível".

    Também é a opção mais barata: só o parecer selecionado é renderizado
    (st.tabs monta os 6 em todo rerun, e cada parecer inclui tabelas de
    premissas/cenários/sensibilidade). O corpo é
    coordenador_tab.render_parecer_especialista - a MESMA função que
    COMITÊ > Histórico usa, nunca uma segunda versão."""
    if comite["estado"] != "ok":
        ds.vazio("Nenhum parecer de especialista para este ticker: depende de uma análise do Comitê.")
        return
    analistas = ((comite["consolidado"].get("pareceres_analistas") or {}).get("analistas")) or []
    if not analistas:
        ds.vazio("A análise mais recente deste ticker não registrou nenhum parecer de especialista.")
        return

    cobertura = _cobertura_comite(comite["consolidado"])
    rotulos = {}
    for indice, analista in enumerate(analistas):
        nome = str(analista.get("nome") or analista.get("id") or f"Especialista {indice + 1}")
        recomendacao = str(analista.get("recomendacao") or "INSUFICIENTE")
        rotulos[indice] = f"{nome} · {recomendacao}"

    coluna_lista, coluna_parecer = st.columns([0.27, 0.73], gap="medium")
    with coluna_lista:
        ds.secao(
            "Especialistas",
            f"{cobertura['n_com_parecer']} de {cobertura['n_total']} pareceres · 7 papéis fixos do Comitê",
        )
        with st.container(key="v360_especialista"):
            escolhido = st.radio(
                "Especialista", list(rotulos), format_func=rotulos.get,
                key=f"v360_parecer_{ticker}", label_visibility="collapsed",
            )
        if cobertura["especialistas_sem_parecer"]:
            st.markdown(
                "<div class='v360-nota'>Sem base para opinar nesta análise: "
                + html.escape(", ".join(cobertura["especialistas_sem_parecer"]))
                + ". O motivo de cada um está no parecer dele.</div>",
                unsafe_allow_html=True,
            )
    with coluna_parecer:
        analista = analistas[escolhido if escolhido is not None else 0]
        ds.secao(
            str(analista.get("nome") or analista.get("id") or "Especialista"),
            str(analista.get("especialidade") or "") or None,
        )
        comite_ui.render_parecer_especialista(analista, ticker)


@st.cache_data(ttl=90, show_spinner=False)
def _cobertura_research_cacheada(ticker: str) -> dict:
    """Cache na camada de UI (data/research/comparador.py não importa
    Streamlit de propósito) - mesmo TTL de _comparativo_casas_cacheado
    (ui/analises_tab.py), que esta função substitui como fonte da seção
    de Research da Visão 360 (missão "cobertura de research",
    2026-12-04): data/research/comparador.py:cobertura_por_ticker já
    inclui tudo que montar_relatorio_comparativo tinha (consenso,
    dispersão, divergência, fontes - via passthrough, zero cálculo
    duplicado) MAIS o cruzamento com o universo monitorado (CASAS) e o
    potencial implícito/histórico de recomendações que faltavam."""
    return cobertura_por_ticker(ticker)


def _render_research(ticker: str, perfil: dict | None, comite: dict, prefs: dict):
    """Research das casas: 4 grupos SEPARADOS visualmente (pedido
    explícito do Rodrigo, nunca misturados) - cobertura EXISTENTE
    (publicação estruturada deste ticker: recomendação, preço-alvo,
    potencial implícito, histórico de versões, link pra fonte),
    cobertura MONITORADA sem publicação (casa que o projeto tenta
    coletar mas ainda não tem nada deste ativo - nunca lido como sinal
    positivo/negativo), cobertura INDISPONÍVEL (bloqueio técnico
    confirmado, mesma lista pra qualquer ticker) e consenso/divergência
    (calculado SÓ com amostra suficiente, nunca com casa sem dado).

    Fonte: data/research/comparador.py:cobertura_por_ticker (100%
    determinístico, zero IA) via o loader cacheado acima - reaproveita
    montar_relatorio_comparativo por dentro (consenso/dispersão/
    divergência/fontes nunca recalculados aqui). O consenso já calculado
    pelo perfil da empresa (dispersão de preço-alvo, casa mais otimista/
    cautelosa, quem mudou hoje) continua reaproveitado de
    coordenador_tab.render_perfil_research_consenso. Quando o Comitê já
    rodou, as publicações que ELE usou aparecem pelo renderizador de
    casas de sempre.

    Estados vazios são curtos e voltados ao usuário ("sem cobertura
    disponível") - nenhuma mensagem de migration, SQL, nome de coluna ou
    exceção interna chega à tela (regra explícita da missão); o detalhe
    técnico vai pro log do servidor."""
    fmt = prefs["formato_numerico"]
    try:
        cobertura = _cobertura_research_cacheada(ticker)
    except Exception as exc:
        print(f"[visao_360] cobertura de research indisponível pra {ticker}: {exc!r}")
        cobertura = None

    n_monitoradas = cobertura.get("n_monitoradas") if cobertura else None
    ds.secao(
        "Casas monitoradas",
        f"estado mais recente por casa — {n_monitoradas} monitorada(s)" if n_monitoradas is not None
        else "estado mais recente por casa",
    )

    if cobertura is None or not cobertura.get("disponivel"):
        motivo = (cobertura or {}).get("motivo") or "a base monitorada não respondeu nesta consulta."
        ds.vazio(f"Research das casas indisponível agora: {motivo}")
    elif not cobertura.get("cobertura_existente"):
        ds.vazio("Sem cobertura disponível para este ativo: nenhuma casa monitorada publicou "
                 "research estruturado sobre ele.")
    else:
        linhas = []
        for item in cobertura["cobertura_existente"]:
            recomendacao = item.get("recomendacao") or item.get("categoria_recomendacao")
            historico = item.get("historico_recomendacoes") or []
            rotulo_casa = html.escape(str(item.get("casa") or "—"))
            if not item.get("atualmente_monitorada"):
                rotulo_casa += " <span class='v360-nota'>(monitoramento encerrado)</span>"
            if item.get("potencial_pct") is not None:
                celula_potencial = ds.variacao_html(item["potencial_pct"], fmt, casas=1)
            else:
                celula_potencial = html.escape(str(item.get("potencial_pct_motivo_indisponivel") or "—"))
            link = item.get("link")
            celula_link = (
                f"<a href='{html.escape(str(link), quote=True)}' target='_blank' rel='noopener'>ver relatório</a>"
                if link else "—"
            )
            linhas.append([
                (f"<b>{rotulo_casa}</b>", "e"),
                (comite_ui.badge_recomendacao_html(recomendacao) if recomendacao else "—", "e"),
                (_reais(item.get("preco_alvo"), fmt, fallback="não publicado"), "d"),
                (celula_potencial, "d"),
                (html.escape(str(item.get("data_publicacao") or "—")), "e"),
                (f"{len(historico)} versão(ões) anterior(es)" if historico else "—", "e"),
                (celula_link, "e"),
            ])
        st.markdown(
            ds.tabela_html(
                [("Casa", "e"), ("Recomendação", "e"), ("Preço-alvo (BRL)", "d"), ("Potencial", "d"),
                 ("Publicação", "e"), ("Histórico", "e"), ("Fonte", "e")],
                linhas, min_largura=880,
            ),
            unsafe_allow_html=True,
        )
        consenso = cobertura.get("consenso") or {}
        dispersao = cobertura.get("dispersao_precos_alvo") or {}
        resumo_consenso = []
        if consenso.get("categoria_mais_comum"):
            contagem = (consenso.get("contagem_por_categoria") or {}).get(consenso["categoria_mais_comum"])
            resumo_consenso.append((
                "CONSENSO", html.escape(str(consenso["categoria_mais_comum"])),
                f"{contagem} de {consenso.get('n_casas_com_recomendacao_classificada')} casa(s)",
            ))
        if not dispersao.get("amostra_insuficiente"):
            resumo_consenso += [
                ("ALVO MÍNIMO", _reais(dispersao.get("minimo"), fmt), None),
                ("ALVO MEDIANO", _reais(dispersao.get("mediana"), fmt), None),
                ("ALVO MÁXIMO", _reais(dispersao.get("maximo"), fmt), None),
            ]
        if resumo_consenso:
            st.markdown(ds.faixa_metricas_html(resumo_consenso, minimo=140), unsafe_allow_html=True)
        elif consenso.get("amostra_insuficiente"):
            ds.vazio("Amostra insuficiente para apurar consenso: menos de 2 casas com recomendação "
                     "classificada para este ativo.")

        divergencia = cobertura.get("divergencia_recomendacao") or {}
        if divergencia.get("numerica") or divergencia.get("qualitativa"):
            tipos = []
            if divergencia.get("numerica"):
                tipos.append("preços-alvo distantes entre si")
            if divergencia.get("qualitativa"):
                tipos.append("categorias de recomendação diferentes")
            extra = ""
            if divergencia.get("casa_mais_otimista") and divergencia.get("casa_mais_cautelosa"):
                extra = (f" Mais otimista: {divergencia['casa_mais_otimista']} · mais cautelosa: "
                         f"{divergencia['casa_mais_cautelosa']}.")
            st.warning(f"As casas divergem sobre este ativo ({' e '.join(tipos)}).{extra}")
        else:
            st.markdown("<div class='v360-nota'>As casas com dado suficiente para comparar convergem "
                        "em recomendação e preço-alvo.</div>", unsafe_allow_html=True)

        if cobertura.get("fontes_evidencias"):
            with st.expander(f"Publicações e links ({len(cobertura['fontes_evidencias'])})"):
                ds.lista_compacta(
                    f"<b>{html.escape(str(f.get('casa') or '—'))}</b> "
                    f"({html.escape(str(f.get('data_publicacao') or '—'))}): "
                    + (f"<a href='{html.escape(str(f.get('link')), quote=True)}' target='_blank' "
                       f"rel='noopener'>{html.escape(str(f.get('titulo') or 'ver relatório'))}</a>"
                       if f.get("link") else html.escape(str(f.get("titulo") or "ver relatório")))
                    for f in cobertura["fontes_evidencias"]
                )

    # Cobertura MONITORADA sem publicação - grupo separado, nunca
    # misturado com a tabela acima nem lido como sinal positivo/negativo.
    sem_publicacao = (cobertura or {}).get("cobertura_monitorada_sem_publicacao") or []
    if cobertura and cobertura.get("disponivel") and sem_publicacao:
        ds.secao(
            "Casas monitoradas sem publicação",
            f"{len(sem_publicacao)} de {cobertura.get('n_monitoradas')} casa(s) monitorada(s) "
            "ainda sem research estruturado deste ativo",
        )
        ds.lista_compacta(
            f"{html.escape(str(c.get('casa') or '—'))} "
            f"<span class='v360-nota'>({html.escape(str(c.get('fonte') or '—'))})</span>"
            for c in sem_publicacao
        )
        st.markdown(
            "<div class='v360-nota'>Ausência de publicação não é sinal favorável nem desfavorável — "
            "é apenas ausência de dado até agora.</div>", unsafe_allow_html=True,
        )

    # Cobertura INDISPONÍVEL (bloqueio técnico) - metadado de CASAS, a
    # MESMA lista independente do ticker; sempre disponível mesmo quando
    # o banco de research_premissas está fora do ar.
    indisponiveis = (cobertura or {}).get("cobertura_indisponivel") or []
    if indisponiveis:
        with st.expander(f"Cobertura indisponível — bloqueio técnico confirmado ({len(indisponiveis)} instituição(ões))"):
            st.markdown(
                "<div class='v360-nota'>Instituições que o projeto decidiu NÃO tentar coletar "
                "(robots.txt, bloqueio de borda, paywall/login ou ausência de mecanismo de descoberta "
                "— nunca contornado). Lista fixa, independente do ativo.</div>", unsafe_allow_html=True,
            )
            ds.lista_compacta(
                f"<b>{html.escape(str(c.get('casa') or '—'))}</b>: "
                f"{html.escape(str(c.get('motivo_indisponivel') or 'motivo não registrado'))}"
                for c in indisponiveis
            )

    ds.secao("Consenso e divergência consolidados", "cálculo do perfil da empresa")
    if perfil is None:
        ds.vazio("Consenso consolidado indisponível: o perfil da empresa não foi carregado nesta consulta.")
    else:
        comite_ui.render_perfil_research_consenso(perfil.get("research") or {})

    if comite["estado"] == "ok":
        casas_comite = (comite["consolidado"].get("pareceres_analistas") or {}).get("casas_research") or []
        if casas_comite:
            ds.secao("Publicações usadas pelo Comitê", f"{len(casas_comite)} casa(s)")
            comite_ui.render_casas_research(
                casas_comite,
                (comite["consolidado"].get("pareceres_analistas") or {}).get("preco_alvo_consenso") or {},
            )

    st.markdown(
        "<div class='v360-nota'>Recomendação e preço-alvo exibidos aqui são sempre ESTIMATIVA DE "
        "TERCEIRO (da casa que publicou), em BRL — nunca uma recomendação ou preço-alvo próprio do "
        "PREGÃO. O POTENCIAL é CÁLCULO INTERNO do PREGÃO (preço-alvo da casa vs. cotação atual) — "
        "nenhuma casa monitorada reporta esse número pronto.</div>",
        unsafe_allow_html=True,
    )


def _render_evidencias(comite: dict):
    """Evidências, divergências e pontos que precisam de revisão numa
    estrutura visual própria - não como 4 accordions genéricos soltos
    (pedido explícito). Ordem: o que SUSTENTA a recomendação (evidências,
    com fonte e data), onde o Comitê DIVERGE de si mesmo (entre
    especialistas, e comparador × memória de research), o que ficou sem
    base, e por último a conclusão determinística completa + a leitura de
    IA quando existir.

    Divergência é tratada como informação de DECISÃO (fica visível, com
    selo), nunca como mensagem técnica escondida. Nada aqui é recalculado:
    os campos vêm prontos de data/coordenador_central/consolidacao.py."""
    if comite["estado"] != "ok":
        ds.vazio("Evidências e divergências dependem de uma análise do Comitê para este ticker.")
        return
    consolidado = comite["consolidado"]

    evidencias = consolidado.get("evidencias") or []
    ds.secao("Evidências utilizadas", f"{len(evidencias)} registro(s)")
    if evidencias:
        st.markdown(
            ds.tabela_html(
                [("Especialista", "e"), ("Fonte", "e"), ("Data", "e"), ("Evidência", "e")],
                [[
                    (html.escape(str(e.get("especialista") or "—")), "e"),
                    (html.escape(str(e.get("fonte") or "—")), "e"),
                    (html.escape(comite_ui.fmt_data(e.get("data"))), "e"),
                    (html.escape(str(e.get("titulo") or "—")), "e"),
                ] for e in evidencias],
                min_largura=620,
            ),
            unsafe_allow_html=True,
        )
    else:
        ds.vazio("Esta análise não registrou evidência estruturada — a recomendação se apoia apenas "
                 "nos indicadores quantitativos dos pareceres.")

    divergencias = consolidado.get("divergencias") or {}
    entre_especialistas = divergencias.get("entre_analistas_comite")
    cross = divergencias.get("cross_comparador_memoria") or {}
    itens_cross = cross.get("divergencias") or []
    ds.secao("Divergências", "informação de decisão, não aviso técnico")
    if entre_especialistas:
        comite_ui.render_divergencia_comite(entre_especialistas, consolidado.get("ticker"))
    if itens_cross:
        st.markdown(
            f"<div style='margin:0.3rem 0;'>{ds.badge_html('COMPARADOR × MEMÓRIA DE RESEARCH', ds.NIVEL_ALERTA)}"
            f"<span class='v360-nota' style='margin-left:0.4rem;'>{len(itens_cross)} campo(s) em que a "
            "leitura mais recente das casas não bate com o que está na memória permanente de research "
            "— mesmo tipo de dado, duas fontes.</span></div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            ds.tabela_html(
                [("Casa", "e"), ("Tipo", "e"), ("Campo", "e"), ("Comparador", "e"), ("Memória", "e")],
                [[
                    (html.escape(str(d.get("casa") or "—")), "e"),
                    (html.escape(str(d.get("tipo") or "—")), "e"),
                    (html.escape(str(d.get("campo") or "—")), "e"),
                    (html.escape(str(d.get("comparador") or "—")), "e"),
                    (html.escape(str(d.get("memoria_research") or "—")), "e"),
                ] for d in itens_cross],
                min_largura=640,
            ),
            unsafe_allow_html=True,
        )
    if not entre_especialistas and not itens_cross:
        ds.vazio("Nenhuma divergência registrada nesta análise.")

    pontos = consolidado.get("pontos_atencao") or []
    cobertura = _cobertura_comite(consolidado)
    ds.secao("Pontos de revisão e dados insuficientes", f"{len(pontos)} ponto(s) de atenção")
    if pontos:
        ds.lista_compacta(html.escape(str(p)) for p in pontos)
    else:
        ds.vazio("A consolidação não marcou nenhum ponto para revisão humana nesta análise.")
    if cobertura["especialistas_sem_parecer"]:
        ds.vazio("Sem base para opinar nesta análise: "
                 + ", ".join(cobertura["especialistas_sem_parecer"])
                 + " — o motivo de cada um está no parecer dele (aba Pareceres).")

    with st.expander("Conclusão consolidada completa e material de apoio"):
        comite_ui.render_sintese_final(consolidado)
    if consolidado.get("sintese_divergencia_comite_ia") or consolidado.get("sintese_qualitativa_research_ia"):
        comite_ui.render_sintese_ia(consolidado)


def _render_historico_analises(ticker: str, comite: dict):
    """Histórico de análises do Comitê para este ticker - data, status,
    recomendação e confiança de cada execução já persistida, numa tabela
    compacta (a lista vem de `listar_analises_por_ticker`, já carregada
    pro veredito: zero consulta nova). Abrir o registro completo continua
    sendo em COMITÊ > Histórico, por link."""
    analises = comite.get("analises") or []
    if comite["estado"] == "indisponivel":
        ds.vazio("Histórico de análises indisponível agora: não foi possível consultar a base. "
                 "Isto é diferente de 'nunca analisado'.")
        return
    if not analises:
        ds.vazio(f"O Comitê nunca analisou {ticker} nesta instalação.")
        navegacao.link(
            "Executar Comitê para este ticker ↗", "comite", "visao-geral",
            chave=f"v360_executar_comite_hist_{ticker}", ticker=ticker,
        )
        return

    ds.secao("Análises do Comitê", f"{len(analises)} execução(ões) registrada(s)")
    linhas = []
    for item in analises:
        status = str(item.get("status") or "—")
        nivel = ds.NIVEL_OK if status == "CONCLUIDA" else (
            ds.NIVEL_ERRO if status == "ERRO" else ds.NIVEL_ALERTA)
        resultado = item.get("resultado") or {}
        recomendacao = ((resultado.get("sinal_comite") or {}).get("sinal")) if resultado else None
        confianca = ((resultado.get("confianca") or {}).get("categoria")) if resultado else None
        linhas.append([
            (html.escape(comite_ui.fmt_data(item.get("iniciado_em"))), "e"),
            (ds.badge_html(status, nivel), "e"),
            (comite_ui.badge_recomendacao_html(recomendacao) if recomendacao else "—", "e"),
            (comite_ui.badge_confianca_html(confianca) if confianca else "—", "e"),
        ])
    st.markdown(
        ds.tabela_html(
            [("Data", "e"), ("Status", "e"), ("Recomendação", "e"), ("Confiança", "e")],
            linhas, min_largura=520,
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        "<div class='v360-nota'>Recomendação e confiança por execução vêm do consolidado gravado na "
        "época — uma análise antiga nunca é reinterpretada com os dados de hoje.</div>",
        unsafe_allow_html=True,
    )
    navegacao.link(
        "Abrir registro completo no Comitê ↗", "comite", "historico",
        chave=f"v360_historico_comite_{ticker}", ticker=ticker,
    )


def _render_noticias(ticker: str, perfil: dict | None, prefs: dict):
    """Notícias do ticker - 2 fontes DIFERENTES, nenhuma substitui a
    outra, cada uma com seu próprio rótulo:

    1. Lista curada de `data/empresa_perfil.py` (perfil['noticias_recentes']) -
       metadado com selo de confiabilidade próprio, a mesma que
       ui/coordenador_tab.py:render_perfil_noticias expõe em ANÁLISES >
       Perfil da Empresa. Existia aqui até o redesign de 2026-11-26 ter
       trocado a seção pelo feed genérico por engano (achado de revisão
       independente - a PR afirmava não ter removido nada); reincorporada
       em 2026-11-27, ANTES do feed genérico (mais específica pro ticker).
    2. Feed geral de ui/news_tab.py:render_news_ticker (a mesma lista
       densa de hora/selo/manchete/fontes/link usada em TOP MERCADO,
       incluindo o status de verificação da manchete) - continua existindo,
       com a fonte só consultada quando esta seção é a selecionada."""
    ds.secao("Notícias curadas do perfil da empresa", "lista específica deste ticker, com selo próprio")
    if perfil is not None:
        comite_ui.render_perfil_noticias(perfil)
    else:
        ds.vazio("Perfil da empresa indisponível no momento - a lista curada de notícias depende dele.")

    ds.secao("Feed geral de notícias", "mesma fonte de TOP MERCADO")
    try:
        render_news_ticker(ticker, prefs)
    except Exception as exc:
        print(f"[visao_360] notícias indisponíveis pra {ticker}: {exc!r}")
        ds.vazio("Notícias indisponíveis agora: a fonte não respondeu nesta consulta.")


# ============================================================
# Composição final.
# ============================================================

_SECAO_PARECERES = "PARECERES DOS ESPECIALISTAS"
_SECAO_RESEARCH = "RESEARCH E CONSENSO"
_SECAO_EVIDENCIAS = "EVIDÊNCIAS E DIVERGÊNCIAS"
_SECAO_NOTICIAS = "NOTÍCIAS"
_SECAO_HISTORICO = "HISTÓRICO DE ANÁLISES"


def render_visao_360(ticker: str, prefs: dict):
    """A tela inteira, nos 3 andares descritos na docstring do módulo.

    Ordem das chamadas de dados é deliberada: cotação, múltiplos e perfil
    (sempre necessários) primeiro; o consolidado do Comitê em seguida
    (uma leitura, reaproveitada pelo veredito, fundamentos, valuation,
    pareceres, evidências e histórico - nunca relida por seção); e as
    fontes caras (research das casas, notícias) só dentro da seção de
    aprofundamento que o usuário abriu."""
    ticker = (ticker or "").strip().upper()
    if not ticker:
        st.info("Selecione um ticker para ver a Visão 360.")
        return
    _injetar_css()

    try:
        linha = linha_valuation(ticker)
    except Exception as exc:
        print(f"[visao_360] múltiplos indisponíveis pra {ticker}: {exc!r}")
        linha = None
    perfil, motivo_perfil = comite_ui.obter_perfil_para_tela(ticker)
    comite = _carregar_comite(ticker)

    # --- ANDAR 1: DECISÃO ---
    with st.container(border=True):
        _render_cabecalho(ticker, linha, prefs)
        _render_acoes_rapidas(ticker)
        _render_exportar_excel(ticker, comite.get("consolidado"))

    with st.container(border=True):
        ds.painel_titulo("VEREDITO DO COMITÊ")
        _render_veredito(ticker, comite, prefs)

    # --- ANDAR 2: ANÁLISE ---
    with st.container(border=True):
        ds.painel_titulo("COTAÇÃO")
        _render_grafico_cotacao(ticker, prefs)

    with st.container(border=True):
        ds.painel_titulo("PERFIL DA EMPRESA — VISÃO EXECUTIVA")
        _render_visao_executiva(ticker, perfil, motivo_perfil)

    coluna_fundamentos, coluna_valuation = st.columns([0.42, 0.58], gap="medium")
    with coluna_fundamentos:
        with st.container(border=True):
            ds.painel_titulo("INDICADORES FUNDAMENTALISTAS")
            if linha is None:
                ds.vazio("Indicadores indisponíveis agora: a fonte de fundamentos não respondeu "
                         "nesta consulta.")
            else:
                _render_fundamentos(ticker, linha, comite.get("consolidado"), prefs, perfil)
    with coluna_valuation:
        with st.container(border=True):
            ds.painel_titulo("VALUATION")
            _render_valuation(ticker, linha, comite, prefs, perfil)

    # --- ANDAR 3: APROFUNDAMENTO (uma seção por vez) ---
    with st.container(border=True):
        ds.painel_titulo("APROFUNDAMENTO")
        secoes = [_SECAO_PARECERES, _SECAO_RESEARCH, _SECAO_EVIDENCIAS, _SECAO_NOTICIAS, _SECAO_HISTORICO]
        chave = f"v360_aprofundar_{ticker}"
        padrao, chave_memoria = _escolha_estavel(chave, secoes, secoes[0])
        with st.container(key="v360_aprofundar"):
            escolha = st.segmented_control(
                "Seção de aprofundamento", secoes, default=padrao,
                key=chave, label_visibility="collapsed",
            ) or padrao
        st.session_state[chave_memoria] = escolha

        if escolha == _SECAO_PARECERES:
            _render_pareceres(ticker, comite)
        elif escolha == _SECAO_RESEARCH:
            _render_research(ticker, perfil, comite, prefs)
        elif escolha == _SECAO_EVIDENCIAS:
            _render_evidencias(comite)
        elif escolha == _SECAO_NOTICIAS:
            _render_noticias(ticker, perfil, prefs)
        else:
            _render_historico_analises(ticker, comite)

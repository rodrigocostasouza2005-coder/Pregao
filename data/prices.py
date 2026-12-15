# -*- coding: utf-8 -*-
"""Cotações e histórico de preços via yfinance (tickers da B3, sufixo .SA)."""

import math
import re
import threading
from datetime import datetime, timezone

import pandas as pd
import streamlit as st
import yfinance as yf
from curl_cffi import requests as cffi_requests

import config
from config import PERIODOS_BUFFER, PERIODOS_GRAFICO
from data.coletores_status import registrar_tentativa
from data.earnings.reviewer import SETORES_PLANO_CONTAS_INCOMPATIVEL
from data.supabase_client import obter_cliente

# timeout explicito pra toda chamada yfinance que aceita o parametro
# (.history()/yf.download() - ambas ja tem default interno de 10s nesta
# versao da lib, mas deixamos explicito de proposito em vez de depender
# do default implicito, que pode mudar numa atualizacao futura da lib
# sem aviso). .info/.fast_info/.dividends (propriedades, sem parametro
# nenhum pra passar timeout) NAO aceitam esse argumento - ja vem
# limitadas pelo timeout interno da lib (YfData.get, default=30s,
# confirmado lendo o source da versao instalada) e nao ha' como
# sobrescrever isso sem monkeypatch; documentado em cada chamada abaixo
# em vez de fingir controle que a lib nao oferece.
_TIMEOUT_YF = 15

# cap de tempo de PAREDE (wall-clock) pras propriedades do yfinance que
# nao aceitam parametro de timeout (fast_info/.info/.dividends, ver
# comentario acima) - gap identificado em auditoria de continuidade
# anterior (2026-11-18, docs/continuidade-pregao-20261118-missao-
# master.md: "VALUATION > Parecer" trava >25s neste sandbox quando o
# yfinance nao responde, e a propriedade nao tem como receber timeout=).
# Mesmo valor de _TIMEOUT_YF por consistencia - NAO E' uma medicao de
# latencia real de producao (nao validada; ver _com_timeout_propriedade).
_TIMEOUT_PROPRIEDADE_YF = _TIMEOUT_YF

# texto de "tipo_cotacao" devolvido por obter_cotacao (cotação individual,
# fast_info) - extraído pra constante (2026-12-03, achado #3 da auditoria
# 2026-12-01) pra data/mercado.py:obter_cotacoes_lote poder devolver
# EXATAMENTE o mesmo texto quando migrar data/radar_quedas.py pro lote, em
# vez de duplicar a string em 2 arquivos (risco real de ela divergir numa
# edição futura de só um dos dois lugares).
TIPO_COTACAO_ATRASADA = "ATRASADA (Yahoo Finance; atraso pode variar)"


def _com_timeout_propriedade(obter_valor, descricao: str, timeout_segundos: float | None = None) -> object:
    """Roda 'obter_valor' (callable sem argumento) numa thread separada e
    devolve o resultado, ou lanca TimeoutError com motivo LITERAL (nunca
    um texto generico) se nao voltar dentro de 'timeout_segundos' - unico
    jeito de aplicar um limite de tempo as propriedades do yfinance que
    nao aceitam parametro de timeout (fast_info/.info/.dividends, ver
    _TIMEOUT_YF acima). timeout_segundos=None usa _TIMEOUT_PROPRIEDADE_YF
    LIDO NA HORA DA CHAMADA (nao capturado como default do parametro) -
    permite teste/override via monkeypatch do atributo do modulo.

    Usa threading (nao signal.alarm, que so' funciona na thread principal
    - Streamlit roda cada sessao de usuario numa thread propria) com uma
    thread DAEMON: se o tempo esgotar, esta funcao desiste de ESPERAR e
    propaga o erro honesto pro chamador (que ja' trata qualquer Exception
    sem inventar dado - ver obter_cotacao/_tk_info_com_retry/
    _dividend_yield_12m), mas a chamada de rede bloqueada na thread pode
    continuar rodando em segundo plano at'e terminar por conta propria -
    nao existe forma segura de interromper de fato uma thread no meio de
    uma chamada de rede em C/libcurl. daemon=True garante que isso nunca
    impede o processo do Streamlit de encerrar."""
    if timeout_segundos is None:
        timeout_segundos = _TIMEOUT_PROPRIEDADE_YF
    resultado_ok = {}
    resultado_erro = {}

    def _alvo():
        try:
            resultado_ok["valor"] = obter_valor()
        except Exception as exc:  # repassado integralmente pro chamador, nunca escondido/resumido
            resultado_erro["exc"] = exc

    thread = threading.Thread(target=_alvo, daemon=True)
    thread.start()
    thread.join(timeout=timeout_segundos)
    if thread.is_alive():
        raise TimeoutError(
            f"{descricao} nao respondeu em {timeout_segundos}s "
            "(timeout aplicado pelo PREGAO - a propriedade do yfinance nao aceita timeout= nativo)"
        )
    if "exc" in resultado_erro:
        raise resultado_erro["exc"]
    return resultado_ok.get("valor")

# sufixo de classe de acao (ON/PN/PNA/PNB/UNT) + segmento de listagem (N1/N2/NM/MA/MB)
# no final do nome, ex: "VALE ON NM" -> "VALE". So remove se vier separado
# por espaco: o yfinance as vezes cola o sufixo no nome (sem espaco), caso
# em que a limpeza nao acerta - por isso tickers problematicos tambem
# entram direto no config.TICKER_NOME.
_SUFIXO_CLASSE_ACAO = re.compile(r"\s+(ON|PN[ABC]?|UNT)(\s+(N[1-3]|NM|MA|MB))?\s*$", re.IGNORECASE)

# sufixo juridico no final do longName, ex: "Vale S.A." -> "Vale",
# "BB Seguridade Participacoes S.A." -> remove "S.A." e depois
# "Participacoes" (aplicado em loop, ja que pode ter mais de um no final)
# o "," opcional antes do grupo cobre nomes no formato ingles "Empresa,
# Inc." (BDRs de empresa estrangeira, ex: MELI34 -> "MercadoLibre, Inc."
# do longName do yfinance) - sem isso, so' os sufixos "S.A."/"Participações"
# (formato BR) eram removidos, e o nome usado pra buscar noticia ficava
# com a virgula/sufixo juridico ingles grudado (nunca aparece assim no
# noticiario de verdade, quebrando a busca e o filtro de relevancia)
_SUFIXO_JURIDICO = re.compile(
    r"\s*,?\s*\b(S\.A\.?|S/A|Participações|Holding|Inc\.?|Incorporated|Corp\.?|Corporation|"
    r"Ltd\.?|Limited|LLC|N\.V\.?|PLC|Co\.?|AG|SE)\s*$",
    re.IGNORECASE,
)

# dias corridos aproximados de cada periodo de exibicao, usados pra recortar
# o historico depois de calcular as medias moveis sobre o buffer maior
_DIAS_EXIBICAO = {
    "1mo": 31,
    "3mo": 93,
    "6mo": 186,
    "1y": 366,
    "5y": 1827,
}



def _numero_finito(valor):
    """Converte um valor numérico em float finito; None para lixo/NaN/inf."""
    try:
        numero = float(valor)
    except (TypeError, ValueError, OverflowError):
        return None
    return numero if math.isfinite(numero) else None


def _numero_finito_positivo(valor):
    """Valor finito estritamente positivo, ou None para campo indisponível."""
    numero = _numero_finito(valor)
    return numero if numero is not None and numero > 0 else None


def _para_symbol_yf(ticker: str) -> str:
    """Converte 'PETR4' -> 'PETR4.SA' (mantém se já tiver sufixo, ou se for
    indice/moeda do yfinance, ex: '^BVSP', 'USDBRL=X', que nao levam .SA).

    FASE 3 (ativos EUA, auditoria 2026-10-09): tickers cadastrados em
    config.ATIVOS_CADASTRO_US (grupo-piloto NVDA/AAPL/MSFT) usam o
    `simbolo_provedor` do cadastro DIRETO, sem colar '.SA' - antes desta
    funcao sempre colava '.SA' em QUALQUER ticker sem sufixo, o que
    tornava 'NVDA' em 'NVDA.SA' (invalido no Yahoo Finance). Qualquer
    ticker fora do cadastro US continua no caminho B3 de sempre, zero
    mudanca de comportamento (regressao coberta em tests/test_prices.py)."""
    ticker = ticker.strip().upper()
    if ticker.startswith("^") or "=" in ticker or ticker.endswith(".SA"):
        return ticker
    info = config.info_ativo(ticker)
    if info["mercado"] != "B3":
        return info["simbolo_provedor"]
    return ticker + ".SA"


def validar_ticker(ticker: str) -> bool:
    """Confirma no yfinance se o ticker existe e tem histórico recente."""
    try:
        symbol = _para_symbol_yf(ticker)
        hist = yf.Ticker(symbol).history(period="5d", timeout=_TIMEOUT_YF)
        return not hist.empty
    except Exception:
        return False


def _fast_info_com_retry(symbol: str) -> dict:
    """fast_info com 2 tentativas: primeiro simulando um Chrome de
    verdade via curl_cffi, depois a sessao padrao do yfinance - MESMA
    tecnica (e mesmo motivo) de _tk_info_com_retry abaixo e de
    data/mercado.py:_yf_download_com_retry. Yahoo Finance bloqueia bem
    mais requisicoes vindas de IP de datacenter (Streamlit Cloud) que
    parecem um script generico do que as que parecem um navegador
    comum - sem isso, uma tentativa isolada bloqueada fazia a cotacao
    de QUALQUER ticker monitorado pelo RADAR DE QUEDAS falhar junto (o
    proprio data/radar_quedas.py:processar_monitoramento ja' comenta
    esse risco - "um provedor de cotacao bloqueado... TODOS os tickers
    caem... fica indistinguivel de 'nenhuma queda'" - mas a correcao
    aplicada em 2026-10-13 foi so' de observabilidade/instrumentacao,
    nunca desta resiliencia real; achado #2 da auditoria 2026-12-01,
    docs/auditoria-mercado-macro-setores-radar-20261201.md).

    fast_info e' propriedade (sem parametro de timeout exposto) - ver
    comentario de _TIMEOUT_YF no topo do arquivo - entao cada tentativa
    roda dentro de _com_timeout_propriedade (mesmo cap de tempo de
    parede usado no resto do arquivo), exatamente como a chamada unica
    de antes. "Sucesso" aqui e' deliberadamente so' "lastPrice nao veio
    None" (mesmo criterio frouxo de _tk_info_com_retry - "if info:") -
    NAO valida se o preco e' positivo/finito: essa validacao continua
    so' em obter_cotacao (unica responsavel pela regra de "nunca
    inventar preco"), pra nao duplicar logica de negocio aqui dentro.

    Propaga a ULTIMA excecao se as 2 tentativas lancarem (ou retorna {}
    sem excecao se as 2 vierem sem lastPrice) - quem chama
    (obter_cotacao) decide como registrar o erro em SAUDE DOS DADOS,
    exatamente como ja fazia antes desta funcao existir (instrumentacao
    INALTERADA, so' ganhou uma 2a chance de sucesso antes de desistir)."""
    ultima_excecao = None
    for sessao in (cffi_requests.Session(impersonate="chrome"), None):
        try:
            def _ler(s=sessao):
                fi_bruto = yf.Ticker(symbol, session=s).fast_info
                return {
                    "lastPrice": fi_bruto.get("lastPrice"),
                    "previousClose": fi_bruto.get("previousClose"),
                    "dayHigh": fi_bruto.get("dayHigh"),
                    "dayLow": fi_bruto.get("dayLow"),
                    "lastVolume": fi_bruto.get("lastVolume"),
                    "yearHigh": fi_bruto.get("yearHigh"),
                    "yearLow": fi_bruto.get("yearLow"),
                }

            fi = _com_timeout_propriedade(_ler, "yfinance (fast_info)")
            if fi.get("lastPrice") is not None:
                return fi
        except Exception as e:
            ultima_excecao = e
            continue
    if ultima_excecao is not None:
        raise ultima_excecao
    return {}


@st.cache_data(ttl=30, show_spinner=False)
def obter_cotacao(ticker: str) -> dict:
    """Preço atual, variação do dia, mín/máx dia, volume e mín/máx 52 semanas.

    Instrumentado pro painel SAUDE DOS DADOS como "MERCADO (cotação
    individual)" (auditoria 2026-10-22) - achado real: este modulo tinha
    ZERO chamadas a registrar_tentativa, mesmo sendo usado por quase toda
    a UI (pagina do ticker, Radar de Quedas, Morning Call, Copiloto) e já
    documentado como ponto de falha silenciosa em jobs/radar_quedas.py
    ("provedor de cotação bloqueado... TODOS os tickers caem... fica
    indistinguível de 'nenhuma queda'"). Nome DIFERENTE de "MERCADO"
    (data/mercado.py:_baixar_lote, cotação EM LOTE) - caminho de código
    diferente, pode falhar isolado (mesmo motivo de "NEWS (watchlist)"
    vs "NEWS (ticker único)"). So' registra em CACHE MISS (dentro do
    corpo da função, nunca a cada chamada) - mesmo padrão de data/
    mercado.py/data/earnings/cvm_dre.py. Sem persistencia propria (so'
    cache em memoria) - persistencia_ok fica no default (True).

    Ganhou retry via _fast_info_com_retry (achado #2, auditoria
    2026-12-01) - antes usava yf.Ticker(symbol).fast_info direto, sem
    nenhuma chance de 2a tentativa com curl_cffi/impersonate="chrome",
    assimetria real com _baixar_lote/_tk_info_com_retry (que já tinham
    essa correção desde a MISSÃO CRÍTICA — COLETORES, 2026-10-13)."""
    symbol = _para_symbol_yf(ticker)
    try:
        fi = _fast_info_com_retry(symbol)
        preco = _numero_finito(fi.get("lastPrice"))
        fechamento_anterior = _numero_finito(fi.get("previousClose"))
        if preco is None or preco <= 0 or fechamento_anterior is None or fechamento_anterior <= 0:
            raise ValueError("cotação atual/fechamento anterior ausente ou inválido")

        variacao = preco - fechamento_anterior
        variacao_pct = (variacao / fechamento_anterior) * 100
        if not math.isfinite(variacao) or not math.isfinite(variacao_pct):
            raise ValueError("variação inválida retornada pelo yfinance")

        # O provedor pode devolver zero, NaN ou infinito em campos auxiliares.
        # Esses valores não são métricas de mercado válidas: a UI deve mostrar
        # ausência de dado, não um número enganoso.
        maxima_dia = _numero_finito_positivo(fi.get("dayHigh"))
        minima_dia = _numero_finito_positivo(fi.get("dayLow"))
        volume = _numero_finito_positivo(fi.get("lastVolume"))

        registrar_tentativa("MERCADO (cotação individual)", "yfinance (fast_info, por ticker)",
                             execucao_ok=True, categoria="Cotacoes")
        return {
            "ticker": ticker,
            "preco": preco,
            "fechamento_anterior": fechamento_anterior,
            "cotacao_em": datetime.now(timezone.utc).isoformat(),
            "tipo_cotacao": TIPO_COTACAO_ATRASADA,
            "variacao": variacao,
            "variacao_pct": variacao_pct,
            "maxima_dia": maxima_dia,
            "minima_dia": minima_dia,
            "volume": volume,
            "maxima_52s": _numero_finito_positivo(fi.get("yearHigh")),
            "minima_52s": _numero_finito_positivo(fi.get("yearLow")),
            "erro": None,
        }
    except Exception as e:
        registrar_tentativa("MERCADO (cotação individual)", "yfinance (fast_info, por ticker)",
                             execucao_ok=False, erro=str(e)[:300], categoria="Cotacoes")
        return {"ticker": ticker, "erro": str(e)}


@st.cache_data(ttl=300, show_spinner=False)
def obter_data_ultimo_pregao(ticker: str):
    """Data (date) do ultimo pregao em que o ticker NEGOCIOU, segundo o
    proprio Yahoo - a barra diaria mais recente de history(period="5d").
    Durante o pregao e' a data de hoje (barra parcial do dia); num
    feriado/fim de semana e' o ultimo dia util com negocio.

    obter_cotacao() so' devolve "cotacao_em" = hora da CONSULTA (fast_info
    nao expoe timestamp da ultima negociacao) - usar a data do relogio como
    "pregao" fazia um feriado em dia util virar um pregao novo com a mesma
    cotacao do anterior (ver data/radar_quedas.py). None se o provedor
    falhar - quem chama decide o fallback."""
    try:
        hist = yf.Ticker(_para_symbol_yf(ticker)).history(period="5d", timeout=_TIMEOUT_YF)
        if hist is None or hist.empty:
            return None
        return hist.index[-1].date()
    except Exception:
        return None


@st.cache_resource(show_spinner=False)
def _ultima_cotacao_indice_valida() -> dict:
    """nome -> ultimo dict de cotacao de indice/moeda que veio sem erro.
    st.cache_resource = estado compartilhado entre sessoes/reruns no
    mesmo processo do servidor - usado como fallback quando o yfinance
    falhar, pra nunca mostrar "--" na ticker tape se ja tivermos um valor
    valido recente (o yfinance falha bem mais em IP de datacenter, como
    o do Streamlit Cloud, do que localmente - visto na pratica com
    IBOVESPA/DOLAR ficando "--" em producao)."""
    return {}


@st.cache_data(ttl=30, show_spinner=False)
def _sem_barras_de_fim_de_semana(hist):
    """Remove barras diarias datadas de sabado/domingo (no fuso da propria
    barra). Pares de moeda como USDBRL=X recebem cotacoes indicativas no
    fim de semana: sem este filtro, a "variacao do dia" de domingo (ou de
    segunda, contra a barra de domingo) comparava uma cotacao indicativa
    com o fechamento de sexta. Indices/futuros nao tem essas barras, entao
    nada muda pra eles."""
    try:
        if hist is None or hist.empty or not hasattr(hist.index, "dayofweek"):
            return hist
        return hist[hist.index.dayofweek < 5]
    except Exception:
        return hist


def _ultimo_negocio_iso(ticker_obj, barra) -> str | None:
    """regularMarketTime (epoch) do history_metadata, em ISO no fuso da
    barra, quando cai no MESMO dia da barra usada - nunca outro dia."""
    try:
        bruto = (ticker_obj.history_metadata or {}).get("regularMarketTime")
        if bruto is None:
            return None
        # o yfinance ja' entrega como Timestamp no fuso da bolsa
        # (utils.format_history_metadata); epoch cru so' em versoes antigas
        if isinstance(bruto, (int, float)):
            momento = pd.Timestamp(int(bruto), unit="s", tz="UTC")
        else:
            momento = pd.Timestamp(bruto)
            if momento.tzinfo is None:
                momento = momento.tz_localize("UTC")
        momento = momento.tz_convert(barra.tz)
        if momento.date() != barra.date():
            return None
        return momento.isoformat()
    except Exception:
        return None


@st.cache_data(ttl=30, show_spinner=False)
def obter_cotacao_indice(nome: str, symbol: str) -> dict:
    """
    Cotacao de indice/moeda pra ticker tape (ex: Ibovespa, dolar). Usa
    history() em vez de info()/fast_info: fast_info nao da um
    previousClose confiavel pra pares de moeda (mercado 24/5, sem
    fechamento diario bem definido - testado, previousClose vinha igual
    ao preco atual); info() e' uma chamada mais pesada e mais sujeita a
    falhar/ser limitada pelo Yahoo Finance em IP de datacenter - history()
    e' o mesmo caminho ja usado (e confiavel) pro grafico de precos.

    Se essa chamada falhar, cai pro ultimo valor que deu certo
    (_ultima_cotacao_indice_valida) em vez de mostrar erro/"--" - so
    retorna erro se NUNCA tiver conseguido buscar esse indice ainda.

    @st.cache_data(ttl=30) (achado real, auditoria de performance
    2026-10-23): faltava aqui, mesmo TTL do fast_info de obter_cotacao()
    3 linhas acima. Essa funcao e' chamada pela fita do header (_ticker_
    tape, TODA pagina, a cada run_every) E por VISAO GERAL/MACRO/MERCADO
    pros mesmos indices (IBOVESPA/DOLAR/EURO) - sem cache, cada rerun
    batia no Yahoo 1x por chamador pro MESMO indice, no MESMO segundo
    (confirmado via profiling: 6 chamadas de rede reais pra so' 3 indices
    distintos num unico rerun). ui/macro_tab.py:_cotacao_cambio ja
    trabalhava esse problema com um cache local propio (ver comentario
    la) - o bug real era so' faltar aqui, na fonte, pros outros 2
    chamadores (app.py/ui/visao_geral.py/ui/mercado_tab.py).
    """
    cache = _ultima_cotacao_indice_valida()
    try:
        ticker_obj = yf.Ticker(symbol)
        hist = _sem_barras_de_fim_de_semana(ticker_obj.history(period="5d", timeout=_TIMEOUT_YF))
        if len(hist) < 2:
            raise ValueError("histórico insuficiente retornado pelo yfinance")
        preco = _numero_finito(hist["Close"].iloc[-1])
        fechamento_anterior = _numero_finito(hist["Close"].iloc[-2])
        if preco is None or preco <= 0 or fechamento_anterior is None or fechamento_anterior <= 0:
            raise ValueError("cotação/fechamento anterior do índice ausente ou inválido")
        variacao = preco - fechamento_anterior
        variacao_pct = (variacao / fechamento_anterior) * 100
        if not math.isfinite(variacao) or not math.isfinite(variacao_pct):
            raise ValueError("variação do índice inválida")
        resultado = {
            "nome": nome,
            "preco": preco,
            "variacao": variacao,
            "variacao_pct": variacao_pct,
            "erro": None,
            # Momento em que este dado de mercado aparece no historico da fonte.
            "_barra_em": hist.index[-1].isoformat() if hasattr(hist.index[-1], "isoformat") else str(hist.index[-1]),
            # Horario do ultimo negocio informado pela fonte (a barra
            # diaria vem sempre a meia-noite do fuso da bolsa) - so'
            # quando cai no mesmo dia da barra usada; None se ausente.
            "_negocio_em": _ultimo_negocio_iso(ticker_obj, hist.index[-1]),
            # Horario da coleta real; nunca renovado quando o valor e reutilizado.
            "_coletado_em": datetime.now(timezone.utc).isoformat(),
        }
        cache[nome] = resultado
        return resultado
    except Exception as e:
        if nome in cache:
            # Sinaliza explicitamente que a cotacao exibida nao veio desta tentativa.
            return {**cache[nome], "_fallback_cache": True}
        return {"nome": nome, "erro": str(e)}


def rotulo_cotacao_em_cache(cotacao: dict) -> str | None:
    """Rótulo curto quando obter_cotacao_indice devolveu o ÚLTIMO valor
    válido (fonte falhou agora) em vez de uma cotação desta tentativa -
    None quando a cotação é desta tentativa. A idade conta a partir da
    coleta válida (_coletado_em), nunca da tentativa que falhou. Fonte
    única do critério: letreiro, VISÃO GERAL, MERCADO, MACRO e o e-mail do
    Morning Call usam esta função (antes só a VISÃO GERAL sinalizava, e o
    letreiro mostrava o valor antigo colorido como se fosse de agora)."""
    if not cotacao.get("_fallback_cache"):
        return None
    coletado_em = cotacao.get("_coletado_em")
    if not coletado_em:
        return "VALOR EM CACHE"
    try:
        instante = datetime.fromisoformat(coletado_em)
        if instante.tzinfo is None:
            instante = instante.replace(tzinfo=timezone.utc)
        minutos = max(0, int((datetime.now(timezone.utc) - instante.astimezone(timezone.utc)).total_seconds() // 60))
        if minutos < 1:
            return "EM CACHE • <1 MIN"
        if minutos < 60:
            return f"EM CACHE • {minutos} MIN"
        horas, resto = divmod(minutos, 60)
        idade = f"EM CACHE • {horas}H {resto:02d}MIN"
        barra_em = cotacao.get("_barra_em")
        if barra_em:
            try:
                idade += f" • BARRA {datetime.fromisoformat(barra_em).strftime('%d/%m')}"
            except (TypeError, ValueError, OverflowError):
                pass
        return idade
    except (TypeError, ValueError, OverflowError):
        return "VALOR EM CACHE"


def _dividend_yield_12m(ticker_obj, preco_atual: float):
    """DY = soma dos dividendos/JCP pagos nos ultimos 12 meses / preco atual.
    Calculado a partir do historico de dividendos (mais confiavel pra B3 do
    que o campo 'dividendYield' do yfinance, que em alguns papeis destoa
    do que realmente foi pago). None se nao houver historico ou preco."""
    try:
        # dividends e' propriedade (sem parametro de timeout exposto) -
        # mesma observacao de fast_info acima. Lida dentro de
        # _com_timeout_propriedade (cap de tempo de parede explicito).
        divs = _com_timeout_propriedade(lambda: ticker_obj.dividends, "yfinance (dividends)")
        if divs.empty or not preco_atual:
            return None
        limite = pd.Timestamp.now(tz=divs.index.tz) - pd.Timedelta(days=365)
        soma_12m = divs[divs.index >= limite].sum()
        if soma_12m <= 0:
            return None
        return (soma_12m / preco_atual) * 100
    except Exception:
        return None


# indice de referencia pro calculo de beta, por mercado do ativo (ver
# config.info_ativo) - FASE 3 (auditoria 2026-10-09): beta sempre
# comparava contra o Ibovespa, inclusive pra ativos fora da B3 (achado
# real, nao hipotetico - um NVDA/AAPL/MSFT fica sem sentido comparado
# ao Ibovespa). B3 continua ^BVSP, sem mudanca de comportamento.
_BENCHMARK_POR_MERCADO = {"B3": "^BVSP", "NASDAQ": "^GSPC", "NYSE": "^GSPC"}


@st.cache_data(ttl=3600, show_spinner=False)
def _historico_semanal_indice(simbolo_indice: str):
    """Fechamentos semanais de um indice de referencia, 2 anos - base pro
    calculo local de beta (_calcular_beta). Cacheado por indice (nao so'
    '_ibov' fixo): varios tickers do MESMO mercado reusam o mesmo
    historico dentro do TTL, em vez de cada um buscar de novo."""
    try:
        hist = yf.Ticker(simbolo_indice).history(period="2y", interval="1wk", timeout=_TIMEOUT_YF)["Close"]
        return hist if not hist.empty else None
    except Exception:
        return None


@st.cache_data(ttl=3600, show_spinner=False)
def _calcular_beta(ticker: str) -> float | None:
    """Beta calculado localmente: cov(retornos semanais do ticker,
    retornos semanais do indice de referencia do MERCADO do ativo -
    Ibovespa pra B3, S&P 500 pra NASDAQ/NYSE) / var(retornos semanais do
    indice), 2 anos de historico. O campo 'beta' do yfinance costuma vir
    mal calculado pra acoes da B3 (referencia de mercado errada, periodo
    curto etc - ver BACKLOG.md) - por isso recalculado aqui em vez de
    usar info['beta']. None se nao houver historico suficiente."""
    symbol = _para_symbol_yf(ticker)
    mercado = config.info_ativo(ticker)["mercado"]
    indice = _BENCHMARK_POR_MERCADO.get(mercado, "^BVSP")
    try:
        hist_ticker = yf.Ticker(symbol).history(period="2y", interval="1wk", timeout=_TIMEOUT_YF)["Close"]
    except Exception:
        return None
    hist_indice = _historico_semanal_indice(indice)
    if hist_indice is None or len(hist_ticker) < 20 or len(hist_indice) < 20:
        return None
    ret_ticker = hist_ticker.pct_change().dropna()
    ret_indice = hist_indice.pct_change().dropna()
    df = pd.DataFrame({"ticker": ret_ticker, "indice": ret_indice}).dropna()
    if len(df) < 20:
        return None
    variancia_indice = df["indice"].var()
    if not variancia_indice:
        return None
    return float(df["ticker"].cov(df["indice"]) / variancia_indice)


@st.cache_resource(show_spinner=False)
def _ultimo_indicadores_valido() -> dict:
    """ticker -> ultimo dict de obter_indicadores() que veio com pelo
    menos um campo preenchido (inclui "_coletado_em", timestamp ISO UTC
    de quando a coleta foi bem-sucedida de verdade - ver obter_indicadores,
    2026-10-06). Mesmo mecanismo de fallback ja usado na ticker tape (ver
    _ultima_cotacao_indice_valida) - Yahoo Finance bloqueia/rate-limita
    tk.info bem mais em IP de datacenter (Streamlit Cloud) do que
    localmente (achado real, 2026-09-25: todos os indicadores voltavam
    None em producao mas funcionavam no sandbox de dev). Sem isso, um
    bloqueio temporario derruba os indicadores pra "-" mesmo tendo um
    valor real recente guardado. O timestamp existe pra UI poder avisar
    quando o valor exibido nao e' da coleta de agora, e sim reaproveitado
    de uma tentativa anterior - sem isso um dado de dias atras podia
    parecer tao atual quanto um calculado agora mesmo."""
    return {}


_TABELA_INDICADORES_FALLBACK = "indicadores_fallback"


def _ler_fallback_persistido(ticker: str) -> dict | None:
    """Último indicadores válido persistido (sql/indicadores_fallback.sql)
    - achado real (incidente 2026-10-23): o fallback em memória
    (_ultimo_indicadores_valido, @st.cache_resource) zera a cada
    restart do processo (Streamlit Community Cloud reinicia o
    container a cada push pra main), então um bloqueio do Yahoo
    (.info) bem depois de um deploy deixa TODOS os tickers sem nenhum
    valor-base pra cair de volta, mesmo tendo funcionado minutos antes.
    Esta leitura só acontece quando a coleta de agora E o fallback em
    memória já falharam - nunca no caminho feliz. None (banco
    indisponível ou nunca persistido) é tratado pelo chamador como
    'sem fallback nenhum', nunca lança excecao."""
    cliente = obter_cliente()
    if cliente is None:
        return None
    try:
        resp = (
            cliente.table(_TABELA_INDICADORES_FALLBACK).select("dados,coletado_em")
            .eq("ticker", ticker).limit(1).execute()
        )
        if not resp.data:
            return None
        linha = resp.data[0]
        dados = dict(linha["dados"] or {})
        dados["_coletado_em"] = linha["coletado_em"]
        return dados
    except Exception as exc:
        print(f"[prices] fallback persistido de indicadores indisponível pra {ticker}: {exc!r}")
        return None


def _salvar_fallback_persistido(ticker: str, resultado: dict) -> None:
    """Melhor esforço - nunca bloqueia nem quebra obter_indicadores por
    falha de rede/banco (mesmo espírito de qualquer registrar_* deste
    projeto). Só chamado numa coleta REALMENTE bem-sucedida (ver
    obter_indicadores) - nunca persiste um resultado todo None."""
    cliente = obter_cliente()
    if cliente is None:
        return
    try:
        dados = {k: v for k, v in resultado.items() if k not in ("beta", "_coletado_em")}
        cliente.table(_TABELA_INDICADORES_FALLBACK).upsert({
            "ticker": ticker, "dados": dados, "coletado_em": resultado["_coletado_em"],
        }).execute()
    except Exception as exc:
        print(f"[prices] falha ao persistir fallback de indicadores pra {ticker}: {exc!r}")


# nome/fonte do coletor em SAUDE DOS DADOS (data/saude_dados.py:
# REGISTRO_COLETORES) - EQUITY (Fundamentos) nunca tinha nenhuma linha
# ali antes (achado real, incidente 2026-10-23: P/L/P/VP/DY em branco
# simultaneamente pra toda a watchlist, sem NENHUM jeito de confirmar
# em producao se foi excecao de rede, bloqueio do Yahoo retornando
# vazio sem excecao, ou outra causa - zero instrumentacao existia pra
# esse caminho). Constantes aqui (nao direto nas strings abaixo) pra
# nao haver risco de o nome usado em registrar_tentativa divergir do
# nome cadastrado no REGISTRO_COLETORES.
_NOME_COLETOR_FUNDAMENTOS = "EQUITY (Fundamentos)"
_FONTE_COLETOR_FUNDAMENTOS = "yfinance (tk.info - P/L, P/VP, DY, ROE, margens, dívida líquida)"

# Lock SO' pra serializar as chamadas de registrar_tentativa daqui (achado
# real, revisao independente da PR de paralelizacao de obter_indicadores,
# 2026-11-27): data/coletores_status.py:registrar_tentativa faz um
# read-modify-write NAO atomico (SELECT da linha existente -> soma em
# Python -> UPSERT) - sempre seguro enquanto cada tentativa de
# obter_indicadores rodava em sequencia (nunca 2 chamadas pro MESMO
# `nome`="EQUITY (Fundamentos)" ao mesmo tempo), mas a paralelizacao via
# ThreadPoolExecutor em app.py/_painel_comparativo_watchlist,
# ui/secoes.py/_tabela_watchlist_comparativa e
# data/radar.py/comparaveis_setor agora chama obter_indicadores (logo,
# _tk_info_com_retry, logo, este registrar_tentativa) de VARIAS threads
# ao mesmo tempo pro MESMO `nome` - sem este lock, 2+ threads leem a
# MESMA linha "existente" e cada UPSERT sobrescreve o anterior ("lost
# update"), subcontando total_tentativas/total_sucessos/total_tempo_s em
# SAUDE DOS DADOS pra esse coletor. O lock protege SO' a instrumentacao
# (SELECT+soma+UPSERT, poucos ms) - a chamada de rede real (tk.info, que
# pode levar segundos) continua FORA do lock, entao o ganho de
# paralelismo da fetch em si nao e' perdido. Nao muda
# data/coletores_status.py (correcao fica so' no lado de quem chama
# concorrentemente, conforme CLAUDE.md regra 8 - SAUDE DOS DADOS/seus
# coletores continuam frente separada).
_LOCK_REGISTRAR_TENTATIVA_FUNDAMENTOS = threading.Lock()


def _tk_info_com_retry(symbol: str) -> dict:
    """tk.info com 2 tentativas: primeiro simulando um Chrome de verdade
    via curl_cffi (mesma tecnica ja usada pra contornar bloqueio na
    Genial - ver data/research/genial.py), depois a sessao padrao do
    yfinance. Yahoo Finance bloqueia bem mais requisicoes vindas de IP de
    datacenter (Cloud) que fingem ser um script generico do que as que
    parecem um navegador comum. Retorna {} se as duas falharem - nunca
    lanca excecao (comportamento de retorno inalterado - so' ganhou
    instrumentacao pro SAUDE DOS DADOS, ver constantes acima).

    Instrumentacao (incidente 2026-10-23) distingue 2 causas BEM
    diferentes de "sem dado", que antes ficavam indistinguiveis de fora
    (so' um {} igual nos dois casos):
    - EXCECAO real em ambas as tentativas (timeout/conexao/DNS/SSL/etc)
      -> registra com o texto da ultima excecao, que o classificador de
      data/saude_dados.py:_TERMOS_INDISPONIBILIDADE ja' sabe reconhecer
      (vira FONTE_INDISPONIVEL quando o texto bate, FALHA_EXECUCAO
      generico quando nao bate - decisao de classificacao fica la', nao
      aqui).
    - NENHUMA excecao, mas tk.info respondeu vazio (dict falsy) nas 2 -
      sinal mais provavel de bloqueio/rate-limit silencioso do Yahoo pro
      IP do servidor (ja documentado em _ultimo_indicadores_valido
      abaixo) - mensagem PROPRIA, deliberadamente sem as palavras-chave
      de _TERMOS_INDISPONIBILIDADE (nao e' uma excecao de rede local,
      nao deve ser confundido com uma) - vira FALHA_EXECUCAO generico,
      nunca "sucesso".
    Se uma tentativa teve retorno vazio sem excecao e a OUTRA lancou
    excecao, o vazio-sem-excecao conta (e' o sinal mais forte: prova que
    o servidor respondeu, so' nao devolveu dado).

    Nunca registra falha so' porque um CAMPO individual (ex: DY) esta'
    ausente dentro de um info valido - isso e' decidido em
    obter_indicadores() a partir do dict retornado aqui, nao aqui
    (um info não-vazio sempre conta como sucesso, mesmo faltando campos)."""
    ultima_excecao = None
    teve_retorno_vazio_sem_excecao = False
    for sessao in (cffi_requests.Session(impersonate="chrome"), None):
        try:
            # .info e' propriedade (sem parametro de timeout exposto) -
            # mesma observacao de fast_info/dividends acima. Lida dentro
            # de _com_timeout_propriedade (cap de tempo de parede
            # explicito) - sem isso, uma rede degradada pode travar o
            # render por ate' o default interno da lib (~30s) SEM AVISO.
            info = _com_timeout_propriedade(
                lambda s=sessao: yf.Ticker(symbol, session=s).info,
                "yfinance (tk.info)",
            )
            if info:
                # lock so' em volta da instrumentacao (ver
                # _LOCK_REGISTRAR_TENTATIVA_FUNDAMENTOS acima) - a chamada
                # de rede (yf.Ticker(...).info, acima) ja terminou antes
                # de chegar aqui, entao o lock nunca serializa a parte
                # lenta/concorrente de verdade.
                with _LOCK_REGISTRAR_TENTATIVA_FUNDAMENTOS:
                    registrar_tentativa(_NOME_COLETOR_FUNDAMENTOS, _FONTE_COLETOR_FUNDAMENTOS,
                                         execucao_ok=True, categoria="Fundamentos")
                return info
            teve_retorno_vazio_sem_excecao = True
        except Exception as e:
            ultima_excecao = e
            continue
    if teve_retorno_vazio_sem_excecao:
        with _LOCK_REGISTRAR_TENTATIVA_FUNDAMENTOS:
            registrar_tentativa(
                _NOME_COLETOR_FUNDAMENTOS, _FONTE_COLETOR_FUNDAMENTOS, execucao_ok=False, categoria="Fundamentos",
                erro="tk.info respondeu sem excecao mas vazio (retorno sem indicadores) - possivel "
                     "bloqueio/rate-limit do Yahoo pro IP do servidor, nao confirmado como erro de rede local",
            )
    elif ultima_excecao is not None:
        # str(e)[:300] (nao repr, nao sem limite): mesmo padrao ja usado
        # em data/macro.py pra registrar_tentativa - trunca qualquer
        # texto de excecao verboso e evita log gigante; endpoint publico
        # do Yahoo usado aqui nao leva token/cookie/credencial nenhuma,
        # mas o truncamento fica por seguranca/consistencia mesmo assim.
        with _LOCK_REGISTRAR_TENTATIVA_FUNDAMENTOS:
            registrar_tentativa(
                _NOME_COLETOR_FUNDAMENTOS, _FONTE_COLETOR_FUNDAMENTOS, execucao_ok=False, categoria="Fundamentos",
                erro=f"excecao ao consultar tk.info (2 tentativas): {str(ultima_excecao)[:300]}",
            )
    return {}


# fundamentos (P/L, P/VP, valor de mercado) mudam pouco intra-dia - TTL
# bem mais longo que uma cotacao (30s) ou ate' o beta (1h), reduz quantas
# vezes bate no Yahoo (que e' onde o bloqueio de IP de datacenter
# acontece) sem perder precisao de verdade
_TTL_INDICADORES = 12 * 60 * 60  # 12h


def _pct_ou_none(valor):
    """Converte fracao (0.30274) pra pontos percentuais (30.274). Trata
    exatamente 0.0 como ausencia de dado, nao como "margem zero": achado
    real testando bancos (ITUB4) - o yfinance retorna 0.0 (nao None) pra
    'ebitdaMargins'/margens baseadas em custo de produtos vendidos, que
    nao fazem sentido pro modelo contabil de banco (sem COGS/EBITDA
    tradicional) - mostrar '0,00%' seria enganoso (parece margem zero de
    verdade, quando na real o dado nao existe pra esse tipo de empresa)."""
    if valor is None or valor == 0.0:
        return None
    return valor * 100


def _setor_financeiro(ticker: str) -> bool:
    """True se o ticker for banco/seguradora - MESMO guard de
    data/earnings/reviewer.py:SETORES_PLANO_CONTAS_INCOMPATIVEL,
    reaproveitado aqui de propósito (nunca um guard paralelo, pedido
    explícito da missão 2026-12-04/auditoria docs/auditoria-indicadores-
    fundamentalistas-20261203.md). Esse setor usa plano de contas
    regulatório próprio (COSIF), sem o conceito de EBIT/EBITDA/margem
    bruta/capital de giro tradicional - confirmado também ausente no
    tk.info E no tk.income_stmt/balance_sheet do yfinance pra ITUB4
    (testado com rede real, mesma auditoria): 'grossMargins'/'ebitda'
    vêm 0.0/None em tk.info, e 'EBIT'/'Gross Profit' nem existem como
    linha no income_stmt. Usado por qualquer indicador NOVO desta
    missão que toque essa família de contas (margem bruta, EV/EBIT,
    cobertura de juros) - nunca pelos indicadores que já existiam antes
    (esses já tratam a ausência via _pct_ou_none/None natural do
    yfinance, sem precisar deste guard explícito)."""
    return config.IBOVESPA_SETORES.get(ticker.upper()) in SETORES_PLANO_CONTAS_INCOMPATIVEL


def _p_fcf(valor_mercado, fluxo_caixa_livre):
    """P/FCF = valor de mercado / fluxo de caixa livre. None se faltar
    qualquer entrada ou se o FCF for <= 0 - mesmo motivo de _ev_ebitda
    (data/radar.py) e divida_liquida_ebitda (abaixo): com FCF negativo o
    múltiplo saída negativo PARECE "barato", quando o problema real é a
    empresa estar queimando caixa - leitura invertida e perigosa, nunca
    calculada por aproximação."""
    if valor_mercado is None or not fluxo_caixa_livre or fluxo_caixa_livre <= 0:
        return None
    return valor_mercado / fluxo_caixa_livre


def _fracao_para_pct(valor):
    """Converte fracao (0.324) pra pontos percentuais (32.4), igual
    _pct_ou_none, mas SEM tratar 0.0 como ausencia - usado pras taxas de
    crescimento (receita_yoy_pct/lucro_yoy_pct), onde "variacao zero" ou
    "praticamente zero" (-0.0, visto de verdade em BBSE3) e' um ponto de
    dado real, nao a mesma situacao de margem==0.0 em banco (que nao tem
    o conceito contabil de EBITDA/COGS, caso que _pct_ou_none trata)."""
    if valor is None:
        return None
    return valor * 100


@st.cache_data(ttl=_TTL_INDICADORES, show_spinner=False)
def obter_indicadores(ticker: str) -> dict:
    """Indicadores fundamentalistas via yfinance. Campos ausentes viram
    None (a interface mostra '-' em vez de inventar) - EXCETO se houver
    um valor valido guardado de uma coleta anterior bem-sucedida
    (_ultimo_indicadores_valido), caso em que ele e' usado como fallback
    em vez de "-" (mais util que apagar um dado real por causa de um
    bloqueio temporario do Yahoo).

    ROIC fica de fora de proposito: testado contra dado real (PETR4,
    VALE3, ITUB4, MELI34) e o tk.info do yfinance nao tem nenhum campo
    equivalente (so' returnOnEquity/returnOnAssets) - calcular na mao
    exigiria montar capital investido + taxa efetiva de imposto a partir
    de outros relatorios (balanco/DRE), o que vira estimativa, nao dado
    reportado - decidido nao aproximar (mesmo principio de nunca inventar
    dado ja aplicado em toda fonte do projeto)."""
    symbol = _para_symbol_yf(ticker)
    info = _tk_info_com_retry(symbol)
    preco_atual = info.get("currentPrice") or info.get("regularMarketPrice")

    total_debt = info.get("totalDebt")
    total_cash = info.get("totalCash")
    divida_liquida = total_debt - total_cash if total_debt is not None and total_cash is not None else None
    ebitda = info.get("ebitda")

    resultado = {
        "valor_mercado": info.get("marketCap"),
        "moeda_fonte": info.get("financialCurrency") or info.get("currency"),
        "pl": info.get("trailingPE"),
        "pvp": info.get("priceToBook"),
        "dividend_yield": _dividend_yield_12m(yf.Ticker(symbol), preco_atual) if info else None,
        "beta": _calcular_beta(ticker),
        "roe": _pct_ou_none(info.get("returnOnEquity")),
        "margem_liquida": _pct_ou_none(info.get("profitMargins")),
        "margem_operacional": _pct_ou_none(info.get("operatingMargins")),
        "margem_ebitda": _pct_ou_none(info.get("ebitdaMargins")),
        "divida_liquida": divida_liquida,
        # EBITDA <= 0 (ou ausente) -> None, nunca a razão: o mesmo princípio
        # de _ev_ebitda em data/radar.py - com EBITDA negativo, divida/ebitda
        # fica negativo e PARECE "dívida baixa" (sinal bom) quando o problema
        # real é a empresa ter EBITDA negativo (sinal muito mais grave) -
        # leitura invertida e perigosa achada na auditoria 2026-11-23.
        "divida_liquida_ebitda": (
            divida_liquida / ebitda
            if divida_liquida is not None and ebitda is not None and ebitda > 0
            else None
        ),
        # exposto a partir de 2026-10-30 (evolução da Conclusão de Investimento) - já era
        # buscado internamente só pra calcular divida_liquida_ebitda; expor a chave permite
        # EV/EBITDA em data/radar.py:linha_valuation sem nova chamada ao yfinance.
        "ebitda": ebitda,
        # fluxo_caixa_livre (2026-10-30, gap do pedido de redesign "ANÁLISES >
        # Fluxo de caixa" - antes nao existia NENHUM campo de caixa): ja vem no
        # mesmo tk.info ja' buscado acima, zero requisicao nova. Validado contra
        # PETR4 real neste sandbox (freeCashflow ~R$94,2bi, ordem de grandeza
        # plausivel pra uma empresa desse porte) antes de confiar no campo.
        "fluxo_caixa_livre": info.get("freeCashflow"),
        # receita_yoy_pct / lucro_yoy_pct (2026-11-30, item 2 do backlog de
        # lacunas da Visao 360 - docs/lacunas-visao-360-20261126.md): expondo
        # revenueGrowth/earningsGrowth do MESMO tk.info ja buscado acima,
        # zero requisicao nova - mesmo dedup de fluxo_caixa_livre/ebitda.
        # Validado contra rede real (nao mock) em PETR4/VALE3/WEGE3/BBSE3/
        # MELI34 (BDR)/CASH3/AAPL (2026-11-30): valores sempre presentes e
        # em ordem de grandeza plausivel - EXCETO um achado real que muda
        # a conversao: diferente de roe/margem_liquida/margem_ebitda, NAO
        # usamos _pct_ou_none aqui, porque BBSE3 retornou earningsGrowth =
        # -0.0 (ponto real de "lucro essencialmente estavel", nao ausencia
        # de dado) - _pct_ou_none trataria isso como None e apagaria um
        # valor que a fonte de fato reportou. CASH3 retornou earningsGrowth
        # = 7.077 (707,7%): nao e' erro, e' o efeito real de taxa de
        # crescimento sobre uma base de lucro muito pequena no periodo
        # anterior (empresa pequena saindo de lucro quase zero) - limitacao
        # conhecida de "crescimento %" como metrica pra bases pequenas,
        # documentada aqui em vez de filtrada/capada sem criterio.
        "receita_yoy_pct": _fracao_para_pct(info.get("revenueGrowth")),
        "lucro_yoy_pct": _fracao_para_pct(info.get("earningsGrowth")),
        # payout_ratio (2026-11-29, premissas automaticas de valuation -
        # ver data/coordenador_central/premissas_automaticas.py): dividendos
        # pagos / lucro liquido (TTM), ja' no mesmo tk.info buscado acima,
        # zero requisicao nova - mesmo dedup de fluxo_caixa_livre/ebitda
        # acima. Fracao decimal (0.3339 = 33,39%), nunca em pontos
        # percentuais (diferente de _pct_ou_none): usado direto em
        # ROE x (1 - payout) sem conversao adicional. 0.0 e' um payout real
        # (empresa nao distribui nada), nao tratado como ausencia - ao
        # contrario de margens baseadas em COGS/EBITDA, payout zero e' um
        # estado normal e frequente (empresas em fase de crescimento).
        "payout_ratio": info.get("payoutRatio"),
        # roa / margem_bruta / divida_bruta / liquidez_corrente / p_fcf
        # (2026-12-04, Fase 3 da missão "indicadores fundamentalistas" -
        # ver docs/auditoria-indicadores-fundamentalistas-20261203.md,
        # classificados "trivial": só matemática ou exposição de campo
        # já lido no MESMO tk.info buscado acima, zero requisição nova).
        #
        # roa: returnOnAssets já vem no mesmo tk.info - mesmo critério de
        # _pct_ou_none já usado em roe/margens (0.0 tratado como
        # ausência, não "ROA zero" - mesmo motivo documentado ali).
        "roa": _pct_ou_none(info.get("returnOnAssets")),
        # margem_bruta: grossMargins já vem no mesmo tk.info. Guard de
        # setor financeiro aplicado EXPLICITAMENTE (ver _setor_financeiro
        # acima) além do _pct_ou_none - bancos/seguradoras não têm o
        # conceito contábil de COGS/margem bruta (confirmado ITUB4 =
        # 0.0, já cairia em None por _pct_ou_none mesmo sem este guard,
        # mas o guard explícito documenta a causa raiz real - plano de
        # contas incompatível - em vez de depender de uma coincidência
        # numérica do provedor continuar sempre devolvendo 0.0).
        "margem_bruta": None if _setor_financeiro(ticker) else _pct_ou_none(info.get("grossMargins")),
        # divida_bruta: totalDebt já é lido 2 linhas acima só pra calcular
        # divida_liquida - exposto aqui como valor absoluto próprio
        # (mesmo dedup de divida_liquida/ebitda/fluxo_caixa_livre já
        # aplicado nesta função).
        "divida_bruta": total_debt,
        # liquidez_corrente: currentRatio já vem no mesmo tk.info, já é
        # uma RAZÃO (não fração 0-1 como roe/margens) - exposto direto,
        # sem conversão. None natural pra banco (ITUB4 testado: None,
        # sem conceito de ativo/passivo circulante tradicional).
        "liquidez_corrente": info.get("currentRatio"),
        # p_fcf: valor_mercado e freeCashflow já são lidos acima (valor_
        # mercado/fluxo_caixa_livre, dedup de sempre) - só falta a razão.
        "p_fcf": _p_fcf(info.get("marketCap"), info.get("freeCashflow")),
    }

    cache_fallback = _ultimo_indicadores_valido()
    algum_campo_valido = any(v is not None for k, v in resultado.items() if k != "beta")
    if algum_campo_valido:
        # timestamp da coleta bem-sucedida (2026-10-06, dados stale):
        # guardado junto no fallback pra UI saber, quando este valor for
        # reaproveitado numa falha futura, ha' quanto tempo ele e'
        # realmente de verdade - nunca mostrado como se fosse de agora
        resultado["_coletado_em"] = datetime.now(timezone.utc).isoformat()
        cache_fallback[ticker] = resultado
        _salvar_fallback_persistido(ticker, resultado)
        return resultado

    anterior = cache_fallback.get(ticker) or _ler_fallback_persistido(ticker)
    if anterior:
        # comeca do schema ATUAL (resultado, todos os campos de hoje
        # presentes, so' com valor None) e so' sobrescreve com o que
        # 'anterior' realmente tiver - ao contrario de comecar do
        # 'anterior' e completar por cima, isso garante que a resposta
        # sempre tem TODAS as chaves do schema atual, mesmo se 'anterior'
        # foi gravado por uma versao mais antiga do codigo (com menos
        # campos). Bug real (2026-09-25): _ultimo_indicadores_valido() e'
        # st.cache_resource, sobrevive entre deploys no mesmo processo do
        # Streamlit Cloud - um cache antigo (de antes da ETAPA 4 adicionar
        # roe/margens/divida_liquida) causava KeyError('roe') na UI
        # quando a coleta do momento falhava e caia nesse fallback.
        # beta e' recalculado sempre (cache proprio de 1h, nao depende
        # do tk.info) - so os campos vindos do tk.info usam o fallback.
        mesclado = {**resultado, **anterior}
        mesclado["beta"] = resultado["beta"]
        # "_coletado_em" vem de 'anterior' (resultado de hoje nao tem essa
        # chave, ja que a coleta de agora nao teve nenhum campo valido) -
        # propagado naturalmente pelo merge acima, mantido explicito aqui
        # so' pra documentar: e' a data da ULTIMA coleta que funcionou de
        # verdade, nunca "agora"
        return mesclado
    return resultado


# ---------------------------------------------------------------------
# FUNDAMENTOS ANUAIS (2026-12-04, Fase 3 da missão "indicadores
# fundamentalistas" - docs/auditoria-indicadores-fundamentalistas-
# 20261203.md, itens classificados "médio esforço"): EV/EBIT, cobertura
# de juros, giro de ativos, FCO puro e CAGR de receita de 3 anos.
#
# Via tk.income_stmt/balance_sheet/cashflow (ANUAL) - NUNCA usados por
# este módulo antes desta missão (confirmado por grep na auditoria).
# Profundidade REAL testada contra PETR4/WEGE3/ITUB4 (rede real,
# 2026-12-03 e revalidado nesta missão): 5 colunas anuais, mas a coluna
# mais antiga vem sem 'Total Revenue' (NaN) nos 3 tickers - ou seja, só
# 4 exercícios anuais são de fato utilizáveis. Suficiente pra CAGR de 3
# anos (exige 4 pontos: atual + 3 anos atrás), NUNCA rotulado como mais
# profundidade do que isso (ver 'anos_disponiveis_receita' no retorno,
# usado pela UI pra mostrar o intervalo real, nunca um texto genérico
# tipo "5-10 anos").
#
# Função SEPARADA de obter_indicadores() de propósito (não misturada no
# mesmo tk.info): é uma chamada de rede DIFERENTE (3 propriedades novas
# do yfinance, não tk.info) e mais pesada - mantê-la isolada permite
# cache/retry/instrumentação próprios e, mais importante, permite a UI
# chamá-la SÓ sob demanda (Visão 360 de 1 ticker), nunca dentro de
# data/radar.py:linha_valuation (que é chamada em LOOP pra cada ticker
# da watchlist/Valuation Radar/Comitê noturno - adicionar 3 chamadas de
# rede novas ali multiplicaria o custo por N tickers, mesmo risco de
# bloqueio do Yahoo já documentado em comparaveis_setor, que por isso
# também só carrega sob demanda).
# ---------------------------------------------------------------------

_NOME_COLETOR_FUNDAMENTOS_ANUAIS = "EQUITY (Fundamentos anuais)"
_FONTE_COLETOR_FUNDAMENTOS_ANUAIS = (
    "yfinance (tk.income_stmt/balance_sheet/cashflow - EV/EBIT, cobertura de "
    "juros, giro de ativos, FCO, CAGR receita 3 anos)"
)
_LOCK_REGISTRAR_TENTATIVA_FUNDAMENTOS_ANUAIS = threading.Lock()


def _linha_anual(df, nome_linha: str, indice: int = 0):
    """Valor de uma linha do DataFrame anual do yfinance (income_stmt/
    balance_sheet/cashflow) na coluna `indice` (0 = exercício mais
    recente - a lib já devolve em ordem decrescente de data nesta
    versão, confirmado contra PETR4/WEGE3/ITUB4). None se a linha não
    existir pra este ticker (ex: 'EBIT'/'Gross Profit' ausentes pra
    bancos - ver _setor_financeiro) ou a coluna pedida não existir/não
    for finita (ex: a coluna mais antiga de 'Total Revenue' vem NaN nos
    3 tickers testados) - nunca estimado."""
    if df is None or df.empty or nome_linha not in df.index:
        return None
    try:
        return _numero_finito(df.loc[nome_linha].iloc[indice])
    except (IndexError, KeyError):
        return None


# _NOMES_ALTERNATIVOS / _linha_anual_qualquer / _nome_linha_presente
# (2026-12-10, achado ALTO da auditoria de 2026-12-10,
# docs/auditoria-visao360-ui-design-refresh-20261210.md item 1;
# GENERALIZADO em 2026-12-11, achado 3/item 13 da auditoria
# docs/auditoria-valuation-institucional-setores-qualidade-20261211.md):
# o yfinance renomeou a linha de receita total do income_stmt de "Total
# Revenue" pra "Operating Revenue" em algum momento entre 2026-12-04
# (quando giro_ativos/cagr_receita_3a_pct foram implementados e
# validados com rede real) e 2026-12-10 - confirmado de novo agora com
# rede real pra 8 tickers (PETR4, WEGE3, ITUB4, VALE3, AAPL, BPAC11,
# MSFT, AAPL34 - BDR): NENHUM tem mais "Total Revenue" no índice,
# TODOS têm "Operating Revenue". Sem fallback, total_revenue era
# SEMPRE None - giro_ativos e cagr_receita_3a_pct nunca calculavam,
# pra nenhum ticker, desde o lançamento.
#
# Fallback por lista de nomes (não substituição 1:1) - mesmo princípio
# de "nunca confiar em nome de campo externo sem fallback" já usado em
# obter_indicadores/obter_perfil_institucional: tenta cada nome em
# ordem, nunca remove um nome antigo da lista (se o provedor reverter
# de novo, ou algum ticker ainda usar o nome antigo, o fallback
# continua funcionando sem precisar de outro fix).
#
# A auditoria de 2026-12-11 apontou que esse padrão só protegia a
# receita - EBIT/Interest Expense/Total Assets/Operating Cash Flow (e,
# numa segunda função, Net Income/Cash Dividends Paid) continuavam
# usando _linha_anual() com nome fixo, sem fallback. Reinvestigado com
# rede real agora (MESMOS 8 tickers acima) pra cada um dos 6 campos:
#
#   - "EBIT": nome ainda estável nos 6 não-financeiros testados
#     (PETR4/WEGE3/VALE3/AAPL/MSFT/AAPL34); ausente em ITUB4/BPAC11
#     (bancos) por falta de EBIT tradicional no plano de contas, não
#     por rename - guard de setor já trata isso. "Operating Income" NÃO
#     é equivalente (confirmado: VALE3 tem EBIT=6.694bi vs Operating
#     Income=11.343bi - conceitos contábeis diferentes) - nunca tratado
#     como fallback.
#   - "Interest Expense": nome ainda estável nos 8 tickers (NaN em
#     AAPL/AAPL34, ausência real de reporte, não rename). "Interest
#     Expense Non Operating" confirmado EQUIVALENTE (valores idênticos
#     linha a linha em PETR4/WEGE3; mesmo NaN em AAPL) - adicionado como
#     fallback.
#   - "Total Assets": nome ainda estável nos 8 tickers; nenhum nome
#     alternativo equivalente encontrado no índice de balance_sheet -
#     lista com um único nome.
#   - "Operating Cash Flow": nome ainda estável nos 8 tickers. "Cash
#     Flow From Continuing Operating Activities" confirmado EQUIVALENTE
#     (valores idênticos em PETR4/ITUB4/VALE3/AAPL/MSFT, onde ambos
#     presentes) - adicionado como fallback.
#   - "Net Income": nome ainda estável nos 8 tickers. "Net Income
#     Common Stockholders" confirmado EQUIVALENTE (valor idêntico nos 8
#     tickers testados) - adicionado como fallback.
#   - "Cash Dividends Paid": nome ainda estável nos 8 tickers. "Common
#     Stock Dividend Paid" confirmado EQUIVALENTE (valor idêntico nos
#     5/8 tickers onde ambos presentes: WEGE3/BPAC11/AAPL/MSFT/AAPL34) -
#     adicionado como fallback.
#
# Nenhum dos 6 campos estava de fato quebrado hoje (diferente do caso
# da receita, que já tinha virado None pra todos) - esta mudança é
# puramente defensiva, mesma lógica do fix #432: se o yfinance renomear
# qualquer uma dessas linhas no futuro, o fallback já cobre o nome
# alternativo confirmado, sem exigir outro fix de emergência.
_NOMES_ALTERNATIVOS = {
    "receita": ("Operating Revenue", "Total Revenue"),
    "ebit": ("EBIT",),
    "interest_expense": ("Interest Expense", "Interest Expense Non Operating"),
    "total_assets": ("Total Assets",),
    "fco": ("Operating Cash Flow", "Cash Flow From Continuing Operating Activities"),
    "net_income": ("Net Income", "Net Income Common Stockholders"),
    "dividendos_pagos": ("Cash Dividends Paid", "Common Stock Dividend Paid"),
    # depreciacao_amortizacao/capex/variacao_capital_giro/tax_provision/
    # pretax_income (2026-12-11, missão "integração DCF operacional" -
    # data/coordenador_central/premissas_operacional.py): MESMAS 5 linhas
    # anuais (income_stmt/cashflow) confirmadas presentes com rede real
    # pra PETR4/WEGE3/RADL3 (2026, nesta sessão) - usadas pra derivar os
    # 5 vetores históricos do DCF operacional (receita/EBIT/D&A/CAPEX/
    # capital de giro). "Capital Expenditure" e "Change In Working
    # Capital" vêm com o SINAL de impacto no caixa (CAPEX sempre
    # negativo = saída; ΔWC negativo quando o capital de giro consome
    # caixa) - normalizados pra magnitude/convenção de consumo de caixa
    # só em obter_historico_financeiro_anual, nunca aqui (esta lista é
    # só de nomes, não de sinal). Um único nome por campo nesta versão -
    # nenhum alternativo equivalente confirmado ainda (mesma ressalva de
    # "total_assets" acima: lista cresce se o provedor renomear no
    # futuro, mesmo padrão defensivo do resto do dicionário).
    "depreciacao_amortizacao": ("Depreciation And Amortization",),
    "capex": ("Capital Expenditure",),
    "variacao_capital_giro": ("Change In Working Capital",),
    "tax_provision": ("Tax Provision",),
    "pretax_income": ("Pretax Income",),
}

# Alias mantido por compatibilidade com comentários que já citavam este
# nome antes da generalização - mesmo conteúdo de
# _NOMES_ALTERNATIVOS["receita"].
_NOMES_RECEITA_ANUAL = _NOMES_ALTERNATIVOS["receita"]


def _linha_anual_qualquer(df, nomes_linha, indice: int = 0):
    """Como _linha_anual, mas tenta uma lista de nomes possíveis em
    ordem até achar o primeiro presente no índice do DataFrame -
    robustez contra renomeação de linha pelo provedor (ver comentário
    acima de _NOMES_ALTERNATIVOS). Genérica: usada por qualquer um dos
    campos de _NOMES_ALTERNATIVOS (receita, ebit, interest_expense,
    total_assets, fco, net_income, dividendos_pagos), não só receita."""
    if df is None or df.empty:
        return None
    for nome in nomes_linha:
        if nome in df.index:
            return _linha_anual(df, nome, indice=indice)
    return None


def _nome_linha_presente(df, nomes_linha):
    """Primeiro nome de `nomes_linha` presente no índice de `df`, ou
    None se nenhum estiver presente (fonte indisponível ou provedor
    renomeou de novo pra um nome ainda não coberto pela lista)."""
    if df is None or df.empty:
        return None
    for nome in nomes_linha:
        if nome in df.index:
            return nome
    return None


@st.cache_data(ttl=_TTL_INDICADORES, show_spinner=False)
def _fundamentos_anuais_com_retry(symbol: str) -> dict:
    """income_stmt/balance_sheet/cashflow (anual) com 2 tentativas - MESMA
    técnica de _tk_info_com_retry (curl_cffi/impersonate='chrome' primeiro,
    sessão padrão depois). As 3 propriedades são buscadas juntas por
    tentativa (mesma sessão) e contam como UM coletor só em SAÚDE DOS
    DADOS (nome próprio, diferente de 'EQUITY (Fundamentos)' - chamada de
    rede diferente, pode falhar isolada). 'Sucesso' = pelo menos 1 dos 3
    DataFrames veio não-vazio (mesmo critério frouxo de _tk_info_com_retry
    - cada campo individual ausente é decidido por quem usa o retorno,
    não aqui). Nunca lança excecao - retorna os 3 como None se as 2
    tentativas falharem.

    CACHEADA por symbol (@st.cache_data, mesmo TTL de _TTL_INDICADORES) -
    achado real de revisão independente da PR #413 (2026-12-07):
    obter_fundamentos_avancados e obter_payout_calculado chamavam esta
    função de forma independente, cada uma com seu próprio
    @st.cache_data por cima (namespaces de cache diferentes por serem
    funções Python diferentes), então no MESMO render (ex: visao_360_tab
    chama obter_fundamentos_avancados e depois, via
    montar_premissas_pvp_gordon -> _payout_real, obter_payout_calculado)
    a chamada de rede real ao Yahoo pro MESMO ticker acontecia 2x -
    dobrando a exposição a rate-limit exatamente pros tickers (BPAC11 e
    similares) que esta PR existe pra ajudar. Cacheando aqui, as duas
    funções de cima compartilham a MESMA entrada de cache por symbol -
    cada uma mantém seu formato de retorno próprio, só a busca de rede de
    baixo nível passa a ser única por (symbol, janela de TTL)."""
    ultima_excecao = None
    teve_retorno_vazio_sem_excecao = False
    for sessao in (cffi_requests.Session(impersonate="chrome"), None):
        try:
            def _ler(s=sessao):
                tk = yf.Ticker(symbol, session=s)
                return {
                    "income_stmt": tk.income_stmt,
                    "balance_sheet": tk.balance_sheet,
                    "cashflow": tk.cashflow,
                }

            dfs = _com_timeout_propriedade(
                _ler, "yfinance (income_stmt/balance_sheet/cashflow)",
            )
            algum_preenchido = any(df is not None and not df.empty for df in dfs.values())
            if algum_preenchido:
                with _LOCK_REGISTRAR_TENTATIVA_FUNDAMENTOS_ANUAIS:
                    registrar_tentativa(_NOME_COLETOR_FUNDAMENTOS_ANUAIS, _FONTE_COLETOR_FUNDAMENTOS_ANUAIS,
                                         execucao_ok=True, categoria="Fundamentos")
                return dfs
            teve_retorno_vazio_sem_excecao = True
        except Exception as e:
            ultima_excecao = e
            continue
    if teve_retorno_vazio_sem_excecao:
        with _LOCK_REGISTRAR_TENTATIVA_FUNDAMENTOS_ANUAIS:
            registrar_tentativa(
                _NOME_COLETOR_FUNDAMENTOS_ANUAIS, _FONTE_COLETOR_FUNDAMENTOS_ANUAIS, execucao_ok=False,
                categoria="Fundamentos",
                erro="income_stmt/balance_sheet/cashflow responderam sem excecao mas vazios (possivel "
                     "bloqueio/rate-limit do Yahoo pro IP do servidor, nao confirmado como erro de rede local)",
            )
    elif ultima_excecao is not None:
        with _LOCK_REGISTRAR_TENTATIVA_FUNDAMENTOS_ANUAIS:
            registrar_tentativa(
                _NOME_COLETOR_FUNDAMENTOS_ANUAIS, _FONTE_COLETOR_FUNDAMENTOS_ANUAIS, execucao_ok=False,
                categoria="Fundamentos",
                erro=f"excecao ao consultar income_stmt/balance_sheet/cashflow (2 tentativas): {str(ultima_excecao)[:300]}",
            )
    return {"income_stmt": None, "balance_sheet": None, "cashflow": None}


@st.cache_data(ttl=_TTL_INDICADORES, show_spinner=False)
def obter_fundamentos_avancados(ticker: str) -> dict:
    """EV/EBIT, cobertura de juros (EBIT/despesa financeira), giro de
    ativos (receita/ativos totais), FCO puro (fluxo de caixa operacional
    do ano fiscal mais recente, SEM nenhum ajuste - diferente do FCO
    YTD/trimestral da CVM em data/earnings/reviewer.py) e CAGR de
    receita de 3 anos - ver bloco de comentários acima pro porquê desta
    função ser separada de obter_indicadores().

    EV/EBIT e cobertura de juros tocam EBIT - herdam o MESMO guard de
    setor financeiro de data/earnings/reviewer.py:
    SETORES_PLANO_CONTAS_INCOMPATIVEL (via _setor_financeiro) - bancos/
    seguradoras usam plano de contas COSIF, sem o conceito de EBIT
    tradicional (confirmado também ausente no income_stmt do yfinance
    pra ITUB4, testado com rede real). Giro de ativos e FCO NÃO tocam
    essa família de contas (receita/ativos totais/caixa operacional
    existem pra qualquer setor, inclusive bancos) - sem guard adicional,
    ausência vira None naturalmente só quando a fonte não tiver a linha.

    Campos ausentes viram None (nunca estimados) - mesma convenção de
    obter_indicadores. Usa o MESMO valor_mercado/divida_liquida já
    calculados por obter_indicadores (cache próprio de 12h, zero
    requisição nova) pra montar o EV do EV/EBIT.

    Todas as 5 linhas lidas de income_stmt/balance_sheet/cashflow (EBIT,
    Interest Expense, receita, Total Assets, Operating Cash Flow) usam
    fallback por lista de nomes (_NOMES_ALTERNATIVOS/_linha_anual_qualquer -
    ver bloco de comentários acima), não mais só a receita - achado 3 da
    auditoria de 2026-12-11. O retorno inclui '_nomes_linha_usados' com o
    nome real usado por campo (None quando a linha não existia pra este
    ticker), pra rastreabilidade."""
    symbol = _para_symbol_yf(ticker)
    dfs = _fundamentos_anuais_com_retry(symbol)
    income, balance, cashflow = dfs.get("income_stmt"), dfs.get("balance_sheet"), dfs.get("cashflow")

    financeiro = _setor_financeiro(ticker)
    nome_ebit = None if financeiro else _nome_linha_presente(income, _NOMES_ALTERNATIVOS["ebit"])
    ebit = None if financeiro else _linha_anual_qualquer(income, _NOMES_ALTERNATIVOS["ebit"])
    nome_interest_expense = None if financeiro else _nome_linha_presente(income, _NOMES_ALTERNATIVOS["interest_expense"])
    interest_expense = None if financeiro else _linha_anual_qualquer(income, _NOMES_ALTERNATIVOS["interest_expense"])
    total_revenue = _linha_anual_qualquer(income, _NOMES_ALTERNATIVOS["receita"])
    nome_total_assets = _nome_linha_presente(balance, _NOMES_ALTERNATIVOS["total_assets"])
    total_assets = _linha_anual_qualquer(balance, _NOMES_ALTERNATIVOS["total_assets"])
    nome_fco = _nome_linha_presente(cashflow, _NOMES_ALTERNATIVOS["fco"])
    fco = _linha_anual_qualquer(cashflow, _NOMES_ALTERNATIVOS["fco"])

    ind = obter_indicadores(ticker)
    valor_mercado = ind.get("valor_mercado")
    divida_liquida = ind.get("divida_liquida")

    # EV/EBIT = (valor de mercado + dívida líquida) / EBIT - mesmo
    # princípio de _ev_ebitda (data/radar.py): EBIT <= 0 nunca gera
    # múltiplo (pareceria "barato" no caso mais grave).
    ev_ebit = None
    if (
        ebit is not None and ebit > 0
        and valor_mercado is not None and divida_liquida is not None
    ):
        ev_ebit = (valor_mercado + divida_liquida) / ebit

    # Cobertura de juros = EBIT / despesa financeira (valor absoluto -
    # 'Interest Expense' do yfinance vem como magnitude positiva da
    # despesa, testado contra PETR4/WEGE3; abs() aqui é defensivo, não
    # inverte sinal nenhum na prática).
    cobertura_juros = None
    if ebit is not None and interest_expense:
        despesa_abs = abs(interest_expense)
        if despesa_abs > 0:
            cobertura_juros = ebit / despesa_abs

    giro_ativos = None
    if total_revenue is not None and total_assets is not None and total_assets > 0:
        giro_ativos = total_revenue / total_assets

    # CAGR de receita de 3 anos: coluna 0 (exercício mais recente) vs.
    # coluna 3 (3 exercícios atrás) - AMBAS confirmadas não-nulas pra
    # PETR4/WEGE3/ITUB4/VALE3/AAPL/BPAC11/MSFT/AAPL34 (BDR), reconfirmado
    # em 2026-12-10 via "Operating Revenue" (ver _NOMES_RECEITA_ANUAL -
    # "Total Revenue" não existe mais no índice pra nenhum deles; só a
    # coluna mais antiga, a 5ª, vem NaN). 'anos_disponiveis_receita'
    # guarda os anos REAIS com receita válida, pra UI nunca afirmar mais
    # profundidade do que isso.
    anos_disponiveis, cagr_receita_3a_pct = [], None
    nome_receita = _nome_linha_presente(income, _NOMES_ALTERNATIVOS["receita"])
    if income is not None and not income.empty and nome_receita is not None:
        serie_receita = income.loc[nome_receita]
        anos_disponiveis = [
            coluna.year for coluna, valor in zip(serie_receita.index, serie_receita)
            if _numero_finito(valor) is not None
        ]
        receita_atual = _linha_anual(income, nome_receita, indice=0)
        receita_3a_atras = _linha_anual(income, nome_receita, indice=3) if len(serie_receita) > 3 else None
        if receita_atual is not None and receita_3a_atras is not None and receita_3a_atras > 0:
            cagr_receita_3a_pct = ((receita_atual / receita_3a_atras) ** (1 / 3) - 1) * 100

    return {
        "ev_ebit": ev_ebit,
        "cobertura_juros": cobertura_juros,
        "giro_ativos": giro_ativos,
        "fco": fco,
        "cagr_receita_3a_pct": cagr_receita_3a_pct,
        "anos_disponiveis_receita": anos_disponiveis,
        # interest_expense (2026-12-15, Fase 3/M1 - WACC completo via Kd
        # implícito, ver data/coordenador_central/premissas_operacional.py:
        # _kd_implicito): despesa financeira BRUTA (valor cru da linha
        # 'Interest Expense'/'Interest Expense Non Operating', já lida
        # acima só pra calcular cobertura_juros) - exposta aqui como
        # campo próprio pela primeira vez (antes só alimentava a razão
        # EBIT/despesa; nenhum consumidor existente é afetado, campo
        # aditivo). Sinal cru da fonte (pode vir negativo) - quem usa
        # pra Kd aplica abs(), mesma convenção já usada por
        # cobertura_juros 2 linhas acima. None quando a linha não existe
        # pra este ticker ou o setor é financeiro (mesmo guard).
        "interest_expense": interest_expense,
        "_coletado_em": datetime.now(timezone.utc).isoformat(),
        # Rastreabilidade (achado 3/item 13 da auditoria de 2026-12-11):
        # qual nome de linha de _NOMES_ALTERNATIVOS foi de fato usado
        # pra cada campo - None quando a linha não existe pra este
        # ticker (guard de setor ou fonte sem o dado), nunca confundido
        # com "usou o nome alternativo". Campo novo, aditivo - não
        # altera nenhuma chave já existente no retorno.
        "_nomes_linha_usados": {
            "ebit": nome_ebit,
            "interest_expense": nome_interest_expense,
            "receita": nome_receita,
            "total_assets": nome_total_assets,
            "fco": nome_fco,
        },
    }


# obter_payout_calculado (2026-12-07, achado real de auditoria da Visão
# 360 pra BPAC11): `obter_indicadores` só expõe 'payout_ratio' =
# info.get('payoutRatio') - pra BPAC11 (confirmado com rede real: tk.info
# não reporta payoutRatio pra este ticker) isso bloqueia o DCF/P/VP
# Gordon automático em premissas_automaticas.py (payout entra em
# 'faltantes'), e o Comitê cai pro fallback mecânico de P/L setorial
# (preco_alvo_modelo = PL_SETORIAL) mesmo sendo banco/P/VP Gordon o
# método correto pro setor.
#
# Fallback REAL (nunca aproximação inventada): payout = |dividendos
# pagos| / lucro líquido, ambos do MESMO ano fiscal (índice 0, mais
# recente) de income_stmt/cashflow - reaproveita EXATAMENTE
# _fundamentos_anuais_com_retry (mesmo coletor/telemetria de Saúde dos
# Dados de obter_fundamentos_avancados, nenhum coletor novo) e
# _linha_anual já definidos acima. Testado com rede real 2026-12-07:
# BPAC11 (Cash Dividends Paid/Net Income existem, payout ≈ 25,2% -
# resultado plausível pra um banco) e, como controle, PETR4/WEGE3 (onde
# o caminho primário via tk.info JÁ FUNCIONA e por isso esta função nunca
# chega a ser chamada - gate em payout_ratio is None, ver
# premissas_automaticas.py).
#
# Só retorna valor quando Net Income > 0 (payout sobre lucro
# negativo/zero não tem leitura real - nunca estimado, mesmo princípio
# de 'nunca presumir' do resto do módulo).
@st.cache_data(ttl=_TTL_INDICADORES, show_spinner=False)
def obter_payout_calculado(ticker: str) -> dict:
    """Payout real calculado via income_stmt (Net Income) / cashflow
    (Cash Dividends Paid), ano fiscal mais recente - fallback REAL pra
    quando tk.info não reporta 'payoutRatio' (ver bloco de comentário
    acima pro racional completo e a evidência de rede real).

    Retorna {'payout_ratio_calculado', 'disponivel', 'fonte'/'motivo',
    'ano_fiscal', 'nomes_linha_usados'}. Nunca deve ser preferido sobre
    payout_ratio (tk.info) quando este já existir - é estritamente um
    fallback, decisão de quem chama (ver premissas_automaticas.py).

    Net Income e Cash Dividends Paid usam fallback por lista de nomes
    (_NOMES_ALTERNATIVOS/_linha_anual_qualquer, achado 3 da auditoria de
    2026-12-11) - 'nomes_linha_usados' no retorno rastreia qual nome
    real foi usado por campo."""
    symbol = _para_symbol_yf(ticker)
    dfs = _fundamentos_anuais_com_retry(symbol)
    income, cashflow = dfs.get("income_stmt"), dfs.get("cashflow")
    nome_net_income = _nome_linha_presente(income, _NOMES_ALTERNATIVOS["net_income"])
    net_income = _linha_anual_qualquer(income, _NOMES_ALTERNATIVOS["net_income"])
    nome_dividendos_pagos = _nome_linha_presente(cashflow, _NOMES_ALTERNATIVOS["dividendos_pagos"])
    dividendos_pagos = _linha_anual_qualquer(cashflow, _NOMES_ALTERNATIVOS["dividendos_pagos"])
    nomes_linha_usados = {"net_income": nome_net_income, "dividendos_pagos": nome_dividendos_pagos}
    ano_fiscal = None
    if income is not None and not income.empty:
        try:
            ano_fiscal = income.columns[0].year
        except (IndexError, AttributeError):
            ano_fiscal = None
    if net_income is None or dividendos_pagos is None or net_income <= 0:
        motivo = (
            "Net Income e/ou Cash Dividends Paid (ou nomes alternativos equivalentes - ver "
            "_NOMES_ALTERNATIVOS) indisponíveis em income_stmt/cashflow, ou lucro líquido do ano "
            "fiscal mais recente <= 0 (payout não tem leitura real nesse caso)."
        )
        return {
            "payout_ratio_calculado": None, "disponivel": False, "motivo": motivo, "ano_fiscal": ano_fiscal,
            "nomes_linha_usados": nomes_linha_usados,
        }
    payout = abs(dividendos_pagos) / net_income
    return {
        "payout_ratio_calculado": payout,
        "disponivel": True,
        "fonte": (
            f"yfinance — income_stmt ({nome_net_income}) / cashflow ({nome_dividendos_pagos}), "
            f"ano fiscal {ano_fiscal or 'mais recente'} — fallback real usado porque tk.info "
            "não reportou payoutRatio."
        ),
        "ano_fiscal": ano_fiscal,
        "nomes_linha_usados": nomes_linha_usados,
    }


# obter_historico_financeiro_anual (2026-12-11, missão "integração DCF
# operacional" - docs/auditoria-valuation-institucional-nucleo-dcf-wacc-
# 20261211.md, achado 2 da seção 3: o motor de projeção real de
# demonstrações já existe (data/coordenador_central/dcf_operacional.py)
# mas nunca foi alimentado automaticamente). Esta função é a fonte de
# HISTÓRICO REAL que data/coordenador_central/premissas_operacional.py
# usa pra derivar os 5 vetores anuais do motor (crescimento de receita,
# margem EBIT, D&A/receita, CAPEX/receita, capital de giro incremental/
# receita) - zero taxa genérica fixa, zero premissa inventada.
#
# Reaproveita EXATAMENTE _fundamentos_anuais_com_retry (MESMO coletor/
# cache/telemetria já usado por obter_fundamentos_avancados/
# obter_payout_calculado acima) - zero chamada de rede nova, zero
# coletor novo em Saúde dos Dados. Alinha cada linha por ANO (coluna do
# DataFrame), não por posição - achado real nesta sessão: income_stmt e
# cashflow podem ter números de colunas diferentes pro mesmo ticker
# (ex.: CSNA3, 2026-12-11: income_stmt com 4 colunas, cashflow com 5,
# a 5ª vazia) - comparar por índice posicional misturaria exercícios
# fiscais diferentes entre as duas demonstrações.
#
# Profundidade REAL testada com rede real nesta sessão (PETR4/WEGE3/
# RADL3/CSNA3, 2026-12-11): 4 exercícios anuais utilizáveis pra todas
# as linhas em PETR4/WEGE3/RADL3 (mesma profundidade já documentada pra
# CAGR de receita em obter_fundamentos_avancados); CSNA3 tem os 4 anos
# de receita/EBIT/CAPEX/ΔWC mas NENHUM 'Depreciation And Amortization'
# (linha ausente pra este ticker, não erro de rede) - usado nesta missão
# como o caso real de "histórico incompleto" (ver PR).
def _serie_anual_por_ano(df, nomes_linha) -> dict:
    """{ano: valor} pra a primeira linha de `nomes_linha` presente no
    índice de `df` - ignora colunas sem ano (não deveria ocorrer no
    yfinance, defensivo) e valores não finitos. {} se `df` vazio/None ou
    nenhum nome presente."""
    if df is None or df.empty:
        return {}
    for nome in nomes_linha:
        if nome not in df.index:
            continue
        serie = {}
        for coluna, valor in df.loc[nome].items():
            ano = getattr(coluna, "year", None)
            if ano is None:
                continue
            numero = _numero_finito(valor)
            if numero is not None:
                serie[int(ano)] = numero
        return serie
    return {}


@st.cache_data(ttl=_TTL_INDICADORES, show_spinner=False)
def obter_historico_financeiro_anual(ticker: str) -> dict:
    """Histórico anual REAL (yfinance income_stmt/cashflow) de receita,
    EBIT, depreciação/amortização, CAPEX, variação de capital de giro,
    provisão de imposto e lucro antes de impostos - insumo de
    data/coordenador_central/premissas_operacional.py pra derivar os 5
    vetores do DCF operacional (ver bloco de comentário acima).

    CAPEX normalizado pra MAGNITUDE positiva (yfinance reporta como
    saída de caixa, valor negativo - ver docstring de cvm_dfc.py pro
    mesmo cuidado de sinal numa fonte diferente). 'variacao_capital_
    giro_consumo' é o INVERSO do sinal bruto do yfinance: 'Change In
    Working Capital' vem como impacto no caixa (negativo = capital de
    giro consumiu caixa) - invertido aqui pra "consumo positivo",
    mesma convenção de `capital_giro_sobre_receita_incremental` em
    data/coordenador_central/dcf_operacional.py (delta_cg positivo =
    consumo de caixa, subtraído do FCF).

    Retorna {'disponivel', 'motivo' (None se deu certo), 'anos' (mais
    recente primeiro), 'receita', 'ebit', 'depreciacao_amortizacao',
    'capex', 'variacao_capital_giro_consumo', 'tax_provision',
    'pretax_income', 'net_income', 'interest_expense', 'fco' (listas
    alinhadas por posição com 'anos' - None onde a linha/ano específico
    não existir, NUNCA interpolado nem estimado), 'fonte'}.

    'net_income'/'interest_expense'/'fco' (Fase 3, M2 - framework de red
    flags, 2026-12-15, missão "red flags/sensibilidade estendida"): MESMAS
    3 linhas que obter_fundamentos_avancados já lê de income_stmt/cashflow
    pra expor só o valor do ano fiscal mais recente (_NOMES_ALTERNATIVOS
    ["net_income"/"interest_expense"/"fco"]) - aqui expostas como SÉRIE
    histórica completa (mesma técnica de _serie_anual_por_ano já usada
    pras outras 7 linhas acima), pra dar aos red flags de qualidade
    contábil (data/coordenador_central/qualidade_contabil.py) o
    suficiente pra comparar "lucro vs. caixa operacional gerado" e
    "cobertura de juros" ano a ano, não só no último exercício. Zero
    coletor novo, zero chamada de rede nova - mesmos DataFrames já
    buscados acima nesta função.

    EBIT usa o MESMO guard de setor financeiro de obter_fundamentos_
    avancados (_setor_financeiro) - bancos/seguradoras não têm EBIT
    tradicional no plano de contas COSIF; `disponivel=False` direto
    pra esses setores (quem decide o método de valuation por setor é
    data/coordenador_central/valuation_setorial.py, não esta função -
    mas sem EBIT não há como montar nenhum vetor aqui, então bloquear
    cedo evita 5 "ausências" individuais pelo mesmo motivo)."""
    ticker_norm = (ticker or "").strip().upper()
    if _setor_financeiro(ticker_norm):
        return {
            "disponivel": False,
            "motivo": "Instituição financeira/seguradora (plano de contas COSIF) não tem EBIT "
                      "tradicional - histórico anual de demonstrações não se aplica.",
            "anos": [], "fonte": None,
        }
    symbol = _para_symbol_yf(ticker_norm)
    dfs = _fundamentos_anuais_com_retry(symbol)
    income, cashflow = dfs.get("income_stmt"), dfs.get("cashflow")
    if (income is None or income.empty) and (cashflow is None or cashflow.empty):
        return {
            "disponivel": False,
            "motivo": "income_stmt/cashflow (yfinance, anual) indisponíveis para este ticker nesta checagem.",
            "anos": [], "fonte": None,
        }

    receita_por_ano = _serie_anual_por_ano(income, _NOMES_ALTERNATIVOS["receita"])
    if not receita_por_ano:
        return {
            "disponivel": False,
            "motivo": "Receita anual (Operating Revenue/Total Revenue) indisponível em income_stmt para este ticker.",
            "anos": [], "fonte": None,
        }
    ebit_por_ano = _serie_anual_por_ano(income, _NOMES_ALTERNATIVOS["ebit"])
    da_por_ano = _serie_anual_por_ano(cashflow, _NOMES_ALTERNATIVOS["depreciacao_amortizacao"])
    capex_bruto_por_ano = _serie_anual_por_ano(cashflow, _NOMES_ALTERNATIVOS["capex"])
    wc_bruto_por_ano = _serie_anual_por_ano(cashflow, _NOMES_ALTERNATIVOS["variacao_capital_giro"])
    tax_provision_por_ano = _serie_anual_por_ano(income, _NOMES_ALTERNATIVOS["tax_provision"])
    pretax_income_por_ano = _serie_anual_por_ano(income, _NOMES_ALTERNATIVOS["pretax_income"])
    # net_income/interest_expense/fco (Fase 3, M2) - mesmo guard de setor
    # financeiro de EBIT/interest_expense já aplicado acima (função já
    # retorna cedo pra bancos/seguradoras antes de chegar aqui); net_income
    # e fco não dependem desse guard (existem pra qualquer setor), mas são
    # lidos aqui mesmo assim pra manter as 3 séries alinhadas ao mesmo
    # conjunto de 'anos' das demais.
    net_income_por_ano = _serie_anual_por_ano(income, _NOMES_ALTERNATIVOS["net_income"])
    interest_expense_por_ano = _serie_anual_por_ano(income, _NOMES_ALTERNATIVOS["interest_expense"])
    fco_por_ano = _serie_anual_por_ano(cashflow, _NOMES_ALTERNATIVOS["fco"])

    anos = sorted(receita_por_ano.keys(), reverse=True)
    capex_por_ano = {ano: abs(valor) for ano, valor in capex_bruto_por_ano.items()}
    consumo_cg_por_ano = {ano: -valor for ano, valor in wc_bruto_por_ano.items()}

    return {
        "disponivel": True,
        "motivo": None,
        "anos": anos,
        "receita": [receita_por_ano.get(a) for a in anos],
        "ebit": [ebit_por_ano.get(a) for a in anos],
        "depreciacao_amortizacao": [da_por_ano.get(a) for a in anos],
        "capex": [capex_por_ano.get(a) for a in anos],
        "variacao_capital_giro_consumo": [consumo_cg_por_ano.get(a) for a in anos],
        "tax_provision": [tax_provision_por_ano.get(a) for a in anos],
        "pretax_income": [pretax_income_por_ano.get(a) for a in anos],
        "net_income": [net_income_por_ano.get(a) for a in anos],
        "interest_expense": [interest_expense_por_ano.get(a) for a in anos],
        "fco": [fco_por_ano.get(a) for a in anos],
        "fonte": "yfinance (income_stmt/cashflow, anual) — mesma coleta de obter_fundamentos_avancados",
    }


# descricao institucional muda raramente (setor/negocio da empresa, nao
# um indicador de mercado) - TTL bem mais longo que _TTL_INDICADORES,
# reduz ainda mais quanto bate no Yahoo pro mesmo tk.info
_TTL_PERFIL_INSTITUCIONAL = 24 * 60 * 60  # 24h


def _conselho_executivo_yf(info: dict) -> list:
    """Nomes/cargos REAIS do board executivo (yfinance `companyOfficers`)
    - confirmado contra rede real (PETR4/WEGE3/ITUB4, auditoria
    2026-12-03) que nome/cargo vêm corretos, mas remuneração
    (`exercisedValue`/`unexercisedValue`/`totalPay`) vem SEMPRE ZERADA
    para tickers brasileiros (placeholder do schema da lib, não dado
    real) - por isso só nome/cargo são repassados aqui, nunca os campos
    de remuneração (mostrar R$ 0 fixo como se fosse dado real violaria a
    regra de nunca inventar/fabricar informação)."""
    oficiais = []
    for item in info.get("companyOfficers") or []:
        nome = (item or {}).get("name")
        if not nome:
            continue
        oficiais.append({"nome": nome, "cargo": (item or {}).get("title")})
    return oficiais


@st.cache_data(ttl=_TTL_PERFIL_INSTITUCIONAL, show_spinner=False)
def obter_perfil_institucional(ticker: str) -> dict:
    """Descricao institucional da empresa via yfinance (mesmo tk.info ja'
    usado em obter_indicadores, reaproveitando _tk_info_com_retry - zero
    requisicao nova de rede alem da que obter_indicadores ja faria, so'
    com TTL proprio mais longo). Usado pela camada de Perfil de Empresa
    (ver data/empresa_perfil.py, missao 2026-11-12/13) pra responder "o
    que a empresa faz"/"onde atua"/"produtos e segmentos" com uma fonte
    REAL (o proprio resumo que a empresa registra publicamente, nao um
    texto generico inventado).

    Campos ausentes viram None (nunca inventados) - 'disponivel'=False
    so' quando o tk.info em si veio vazio (Yahoo bloqueado/sem dado
    nenhum pro ticker), nunca quando so' 1 campo individual falta (ex:
    funcionarios ausente pra uma empresa estrangeira/BDR) - mesmo
    principio de obter_indicadores.

    'concentracao_acionaria'/'conselho_executivo' (2026-12-07, Fase 2 da
    reformulação do Perfil da Empresa - ver docs/auditoria-perfil-
    empresa-reformulacao-20261203.md, bloco C "qualidade da gestão"):
    `heldPercentInsiders`/`heldPercentInstitutions`/`companyOfficers` já
    vinham no MESMO tk.info acima, zero requisição nova - confirmados
    reais contra rede (PETR4/WEGE3/ITUB4), só nunca eram repassados.
    0.0 é tratado como percentual real (ex.: zero concentração de
    insider), não como ausência - mesma convenção de _fracao_para_pct
    (diferente de margem/EBITDA, onde 0.0 costuma ser ausência de
    conceito contábil)."""
    symbol = _para_symbol_yf(ticker)
    info = _tk_info_com_retry(symbol)
    if not info:
        return {
            "disponivel": False, "resumo_negocio": None, "setor": None, "industria": None,
            "pais": None, "website": None, "funcionarios": None, "fonte": None, "consultado_em": None,
            "concentracao_acionaria": {"insiders_pct": None, "institucionais_pct": None},
            "conselho_executivo": [],
        }
    return {
        "disponivel": True,
        "resumo_negocio": info.get("longBusinessSummary"),
        "setor": info.get("sector"),
        "industria": info.get("industry"),
        "pais": info.get("country"),
        "website": info.get("website"),
        "funcionarios": info.get("fullTimeEmployees"),
        "fonte": "yfinance (tk.info - mesmo dado que a empresa registra publicamente)",
        "consultado_em": datetime.now(timezone.utc).isoformat(),
        "concentracao_acionaria": {
            "insiders_pct": _fracao_para_pct(info.get("heldPercentInsiders")),
            "institucionais_pct": _fracao_para_pct(info.get("heldPercentInstitutions")),
        },
        "conselho_executivo": _conselho_executivo_yf(info),
    }


def testar_conexao_indicadores(ticker: str = "PETR4") -> tuple:
    """So' testa se tk.info retorna dado de verdade pra um ticker
    conhecido - usado pelo painel DIAGNOSTICO DE FONTES. Retorna
    (ok, detalhe)."""
    symbol = _para_symbol_yf(ticker)
    info = _tk_info_com_retry(symbol)
    if not info or info.get("trailingPE") is None:
        return False, f"tk.info vazio ou sem trailingPE pra {ticker} (Yahoo pode estar bloqueando/limitando este IP)"
    return True, f"OK (P/L de {ticker} = {info['trailingPE']:.2f})"


_JANELAS_RETORNO_DIAS = {"1D": 1, "1S": 7, "1M": 30, "3M": 91, "6M": 182, "12M": 365}


@st.cache_data(ttl=300, show_spinner=False)
def _precos_base_retornos(ticker: str) -> dict:
    """Preco de fechamento de referencia em cada janela (1D/1S/.../ANO=YTD),
    pra calcular retorno percentual contra o preco atual de fora (fast_info,
    o mesmo do painel PRECOS). Cacheavel porque so depende de historico
    (estavel dentro do TTL); o preco atual muda a cada 30s e fica de fora
    de proposito, senao o cache nunca acertaria. None na janela sem
    historico suficiente."""
    symbol = _para_symbol_yf(ticker)
    try:
        df = yf.Ticker(symbol).history(period="2y", interval="1d", timeout=_TIMEOUT_YF)
        if df.empty:
            return {}
        df = df.reset_index()
        col_data = "Date" if "Date" in df.columns else "Datetime"
        df = df.rename(columns={col_data: "Data"})
        df = _descartar_linhas_invalidas(df)
        if df.empty:
            return {}
    except Exception:
        return {}

    data_atual = df.iloc[-1]["Data"]

    bases = {}
    for rotulo, dias in _JANELAS_RETORNO_DIAS.items():
        alvo = data_atual - pd.Timedelta(days=dias)
        anteriores = df[df["Data"] <= alvo]
        bases[rotulo] = float(anteriores.iloc[-1]["Close"]) if not anteriores.empty else None

    inicio_ano = df[df["Data"].dt.year == data_atual.year]
    bases["ANO"] = float(inicio_ano.iloc[0]["Close"]) if not inicio_ano.empty else None

    return bases


def calcular_retornos(ticker: str, preco_atual: float) -> dict:
    """Retorno percentual em varias janelas (1D/1S/1M/3M/6M/12M/ANO=YTD),
    sempre contra o mesmo preco_atual usado no painel PRECOS (fast_info) -
    garante que 1D bate com a VARIACAO DIA e as demais janelas partem do
    mesmo ponto, nao do fechamento historico de ontem."""
    bases = _precos_base_retornos(ticker)
    if not bases or not preco_atual:
        return {}
    return {
        rotulo: ((preco_atual - base) / base) * 100 if base else None
        for rotulo, base in bases.items()
    }


def _limpar_sufixo_juridico(nome: str) -> str:
    """Remove S.A./S/A/Participacoes do final, repetindo ate nao sobrar nenhum."""
    anterior = None
    while anterior != nome:
        anterior = nome
        nome = _SUFIXO_JURIDICO.sub("", nome).strip()
    return nome


def _limpar_nome_curto(nome: str) -> str:
    """Remove sufixo de classe de acao/segmento e ajusta capitalizacao (shortName)."""
    nome = _SUFIXO_CLASSE_ACAO.sub("", nome).strip()
    return nome.title()


@st.cache_data(ttl=86400, show_spinner=False)
def obter_nome_yf(ticker: str) -> str:
    """
    Nome da empresa via yfinance (fallback pra quando nao esta no config.TICKER_NOME,
    que fica so pras excecoes onde isso aqui nao da conta). longName e' a fonte
    principal (ja vem bem capitalizado, so tira o sufixo juridico do final);
    shortName limpo entra so se o longName nao existir.
    """
    symbol = _para_symbol_yf(ticker)
    try:
        # .info e' propriedade (sem parametro de timeout exposto) -
        # mesma observacao de fast_info/dividends acima
        info = yf.Ticker(symbol).info
    except Exception:
        return ""

    nome_longo = (info.get("longName") or "").strip()
    if nome_longo:
        return _limpar_sufixo_juridico(nome_longo)

    nome_curto = (info.get("shortName") or "").strip()
    if nome_curto:
        return _limpar_nome_curto(nome_curto)

    return ""


def _descartar_linhas_invalidas(df):
    """Remove candles com Open/High/Low/Close <= 0 ou NaN - o yfinance as
    vezes publica o pregao do dia assim antes de fechar/consolidar (visto
    no SMFT3: O/H/L=0 com Close ainda valido). Nunca mostrar 0 como cotacao."""
    colunas = ["Open", "High", "Low", "Close"]
    valido = (df[colunas] > 0).all(axis=1) & df[colunas].notna().all(axis=1)
    return df[valido].reset_index(drop=True)


def calcular_medias_moveis(df):
    """Adiciona colunas MM20, MM50 e MM200 (média móvel simples do fechamento)."""
    df = df.copy()
    df["MM20"] = df["Close"].rolling(window=20).mean()
    df["MM50"] = df["Close"].rolling(window=50).mean()
    df["MM200"] = df["Close"].rolling(window=200).mean()
    return df


@st.cache_data(ttl=300, show_spinner=False)
def obter_historico(ticker: str, periodo_label: str):
    """
    Histórico OHLCV + médias móveis para o período escolhido (ex: '1M', '1A').
    Busca um período maior (buffer) pra ter dados suficientes pra calcular
    MM20/50/200 mesmo no inicio da janela exibida, e só depois recorta pro
    período pedido. None se falhar - inclusive se periodo_label nao for um
    dos rotulos diarios/semanais oficiais de PERIODOS_GRAFICO (ex: um rotulo
    intradiario como "1D"/"1S", que usam obter_historico_intraday(), ou um
    valor persistido antigo/invalido) - ultima camada de seguranca pra nunca
    propagar KeyError pra UI, sem inventar periodo nenhum.
    """
    if periodo_label not in PERIODOS_GRAFICO:
        return None
    symbol = _para_symbol_yf(ticker)
    period_exibicao, interval = PERIODOS_GRAFICO[periodo_label]
    period_buffer, _ = PERIODOS_BUFFER[periodo_label]
    try:
        df = yf.Ticker(symbol).history(period=period_buffer, interval=interval, timeout=_TIMEOUT_YF)
        if df.empty:
            return None
        df = df.reset_index()
        # yfinance nomeia a coluna de data como 'Date' (diario) ou 'Datetime' (intraday)
        col_data = "Date" if "Date" in df.columns else "Datetime"
        df = df.rename(columns={col_data: "Data"})
        df = _descartar_linhas_invalidas(df)
        if df.empty:
            return None

        df = calcular_medias_moveis(df)

        dias = _DIAS_EXIBICAO.get(period_exibicao, 186)
        corte = df["Data"].max() - pd.Timedelta(days=dias)
        df = df[df["Data"] >= corte].reset_index(drop=True)

        return df
    except Exception:
        return None


_PERIODOS_INTRADIARIOS_YF = {
    "1D": ("5d", "5m"),   # busca 5 pregoes e filtra so o mais recente - funciona
    "1S": ("5d", "30m"),  # tambem com mercado fechado (fim de semana/feriado)
}


@st.cache_data(ttl=90, show_spinner=False)
def obter_historico_intraday(ticker: str, periodo_label: str):
    """
    Historico intradiario (candles de 5min pro '1D', 30min pro '1S') +
    medias moveis. Se o mercado estiver fechado, '1D' mostra o ultimo
    pregao completo disponivel (filtra pela data mais recente que tiver
    dado, em vez de depender do periodo 'ultimo dia' do yfinance, que se
    comporta de forma inconsistente fora do horario de pregao). None se
    a fonte nao tiver intradiario pro ticker (comum em alguns papeis).
    """
    symbol = _para_symbol_yf(ticker)
    period, interval = _PERIODOS_INTRADIARIOS_YF[periodo_label]
    try:
        df = yf.Ticker(symbol).history(period=period, interval=interval, timeout=_TIMEOUT_YF)
        if df.empty:
            return None
        df = df.reset_index()
        col_data = "Date" if "Date" in df.columns else "Datetime"
        df = df.rename(columns={col_data: "Data"})
        df = _descartar_linhas_invalidas(df)
        if df.empty:
            return None

        if periodo_label == "1D":
            ultimo_dia = df["Data"].dt.date.max()
            df = df[df["Data"].dt.date == ultimo_dia].reset_index(drop=True)

        df = calcular_medias_moveis(df)
        return df
    except Exception:
        return None


def dias_sem_pregao(df):
    """Dias uteis dentro do periodo do df que nao tem pregao (feriados), pra
    remover do eixo X do grafico via rangebreaks."""
    datas = df["Data"]
    if datas.dt.tz is not None:
        datas = datas.dt.tz_localize(None)
    datas = datas.dt.normalize()
    dias_uteis = pd.bdate_range(datas.min(), datas.max())
    faltando = dias_uteis.difference(pd.DatetimeIndex(datas.unique()))
    return list(faltando)

# -*- coding: utf-8 -*-
"""Documentos oficiais da CVM (fato relevante, comunicado ao mercado,
aviso aos acionistas/proventos, calendario de eventos corporativos) via
dados abertos da CVM - fase CVM.

--- Fonte escolhida e por que -----------------------------------------

dados.cvm.gov.br (arquivos IPE/FCA em CSV, formato documentado) em vez
de scraping direto do RAD/ENET (rad.cvm.gov.br/ENET/frmConsultaExternaCVM.aspx).

RAD/ENET e' o sistema onde as companhias protocolam de verdade (teria
defasagem zero, e' a fonte primaria), mas e' uma pagina ASP.NET WebForms
classica: consulta por __VIEWSTATE/postback, sem endpoint JSON publico.
Da' pra automatizar, mas e' fragil (quebra a cada mudanca de layout da
CVM) e complexo pra manter sozinho. dados.cvm.gov.br publica os MESMOS
registros extraidos desses protocolos, em CSV estavel (mesmo link de
download direto pro documento original no proprio RAD) - resolve o
essencial ("documento oficial + link") sem o risco de scraping de
formulario.

--- Defasagem real (testado nesta sessao, 23/09/2026) ------------------

A CVM declara periodicidade "Semanal" pro dataset IPE (pagina do
dataset em dados.cvm.gov.br/dataset/cia_aberta-doc-ipe). Na pratica, o
arquivo do ano corrente e' atualizado quase todo dia util: testando ao
vivo, a "ultima atualizacao" e as linhas mais recentes do CSV eram de
2-3 dias atras. Ou seja: pior caso contratual ~7 dias, caso tipico
observado ~1-3 dias. E' bem mais lento que "imediato" (a propria
exigencia legal pra Fato Relevante, Instrucao CVM 358), mas aceitavel
pra um terminal pessoal que ja assume cotacao com atraso de ~15min
(yfinance) - a interface deixa isso explicito, mesmo padrao do aviso de
atraso da cotacao em app.py.

Se um dia a defasagem incomodar, o proximo passo seria portar isso pro
COLETOR LOCAL (fora do Streamlit Cloud) com scraping do RAD/ENET de
verdade - fica pra depois, nao e' o escopo desta fase.

--- Dados usados --------------------------------------------------------

- CAD (cadastro de companhias): tem CNPJ e Codigo_CVM, mas NAO tem o
  codigo de negociacao da B3 (ticker) - e' registro na CVM, nao na bolsa.
- FCA (Formulario Cadastral), sub-arquivo "valor_mobiliario": tem
  Codigo_Negociacao (ex: 'PETR4') ligado ao CNPJ_Companhia - essa e' a
  fonte real do mapa ticker->CNPJ (usar CAD pra isso nao funcionaria).
- IPE (Informe Periodico e Eventual): um registro por documento
  protocolado, com Categoria/Tipo/Especie/Assunto/Data_Entrega/
  Link_Download. Categoria bate quase literalmente com o que foi pedido:
  'Fato Relevante', 'Comunicado ao Mercado', 'Aviso aos Acionistas',
  'Relatorio Proventos' e ate 'Calendario de Eventos Corporativos' ja
  existem como categorias oficiais da CVM - ver _CATEGORIAS_RELEVANTES.
"""

import io
import logging
import re
import unicodedata
import zipfile
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import streamlit as st

from data.coletores_status import registrar_tentativa
from data.research import store

_TZ_SP = ZoneInfo("America/Sao_Paulo")
_HEADERS = {"User-Agent": "PregaoApp/0.1 (uso pessoal, nao comercial; contato via github)"}
_TIMEOUT = 30

_URL_FCA = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/FCA/DADOS/fca_cia_aberta_{ano}.zip"
_URL_IPE = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_{ano}.zip"

_TTL_MAPA_TICKER = 24 * 60 * 60  # 24h - cadastro de valores mobiliarios muda raramente
_TTL_DOCUMENTOS = 6 * 60 * 60    # 6h - fonte atualiza ~1x/dia util, nao ha ganho em checar mais que isso

# Correcoes conhecidas ao mapa ticker->CNPJ do FCA (ver _mapa_ticker_cnpj):
# pra estas empresas, a propria CIA ABERTA preencheu "Codigo_Negociacao" no
# Formulario Cadastral da CVM com um codigo legado/placeholder, NAO o
# ticker real negociado na B3 - confirmado baixando o FCA real (ano 2026)
# e cruzando CNPJ_Companhia por Nome_Empresarial (24/11/2026):
#   - CSNA3 (CIA SIDERURGICA NACIONAL): FCA traz "4030" (codigo numerico
#     legado pre-padronizacao) em vez de "CSNA3" - achado real da auditoria
#     Fase 2/Comite (23/11/2026): obter_cnpj('CSNA3') retornava None,
#     quebrando o Earnings Reviewer (data/earnings/reviewer.py) e qualquer
#     calendario/evento pra esse ticker liquido do Ibovespa.
#   - BPAC11 (BCO BTG PACTUAL S.A., valor mobiliario "Units"): FCA traz
#     "000000" (placeholder).
#   - CMIN3 (CSN MINERACAO S.A.): FCA traz "25585" (codigo numerico legado)
#     em vez de "CMIN3".
# Varredura cruzando config.IBOVESPA_SETORES contra o mapa tambem achou
# JBSS32 e MBRF3 faltando, mas esses sao casos mais complexos (JBS virou
# JBS N.V., sediada na Holanda, sem Codigo_Negociacao algum no FCA; MBRF3
# e' o ticker pos-fusao Marfrig+BRF, sem CNPJ legado inequivoco no FCA) -
# registrados como achado pendente, fora do escopo desta correcao pontual.
_CORRECOES_TICKER_CNPJ = {
    "CSNA3": "33.042.730/0001-04",
    "BPAC11": "30.306.294/0001-45",
    "CMIN3": "08.902.291/0001-15",
}

RETENCAO_DIAS = 5  # feed "vivo" (cvm_documentos) - nao guarda historico, ver apagar_documentos_antigos

# Categoria oficial da CVM (coluna 'Categoria' do IPE) -> codigo interno
# usado na interface. So essas entram no feed - o IPE tem dezenas de
# outras categorias (Assembleia, Demonstracoes Financeiras, Estatuto
# Social, politicas internas etc.) fora do escopo desta fase.
_CATEGORIAS_RELEVANTES = {
    "Fato Relevante": "FATO_RELEVANTE",
    "Comunicado ao Mercado": "COMUNICADO",
    "Aviso aos Acionistas": "PROVENTOS",
    "Relatório Proventos": "PROVENTOS",
    "Calendário de Eventos Corporativos": "CALENDARIO",
    "Dados Econômico-Financeiros": "RESULTADOS",
}

# a categoria "Dados Economico-Financeiros" e' bem mais ampla que so'
# resultado trimestral/anual (tem relatorio de agente fiduciario,
# relatorio de agencia de rating, laudo de avaliacao etc. - confirmado
# checando os valores reais da coluna "Tipo" no CSV de 2026) - so' esses
# "Tipo" especificos contam como resultado financeiro de verdade pro
# painel RESULTADOS; o resto da categoria fica de fora
_TIPOS_RESULTADOS = {
    "Demonstrações Financeiras Intermediárias",
    "Demonstrações Financeiras Anuais Completas",
    "Demonstrações Financeiras Adicionais",
    "Press-release",
}

TIPO_LABEL = {
    "FATO_RELEVANTE": "FATO RELEVANTE",
    "COMUNICADO": "COMUNICADO",
    "PROVENTOS": "PROVENTOS",
    "CALENDARIO": "CALENDÁRIO",
    "RESULTADOS": "RESULTADOS",
}

# so esses tipos "confirmam" noticia (ver documento_confirmador) - aviso
# de proventos/calendario nao tem o formato de "confirmar um fato" que
# uma noticia relataria
_TIPOS_CONFIRMADORES = {"FATO_RELEVANTE", "COMUNICADO"}


def _sem_acento(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def _tokenizar(texto: str) -> set:
    palavras = re.findall(r"[a-z0-9]+", _sem_acento(texto))
    return {p for p in palavras if len(p) >= 3}


def _baixar_csv_do_zip(url: str, nome_no_zip: str):
    """Baixa um zip de dados abertos da CVM e le o CSV de dentro (';' +
    latin1, padrao desses arquivos). None se a fonte falhar ou o arquivo
    nao existir (ex: ano ainda sem FCA publicado) - nunca inventa dado."""
    try:
        r = requests.get(url, headers=_HEADERS, timeout=_TIMEOUT)
        r.raise_for_status()
        z = zipfile.ZipFile(io.BytesIO(r.content))
        with z.open(nome_no_zip) as f:
            return pd.read_csv(f, sep=";", encoding="latin1")
    except Exception:
        return None


@st.cache_resource(show_spinner=False)
def _ultimo_mapa_ticker_valido() -> dict:
    """Ultimo {ticker: cnpj} que o FCA retornou com sucesso (mesmo padrao
    de data/ibovespa.py:_ultima_composicao_valida) - st.cache_resource =
    sem TTL, sobrevive entre reruns/chamadas no mesmo processo do
    servidor. Existe pra corrigir um bug real (achado em auditoria,
    missao coletores 2026-10-13): sem isso, uma falha TRANSITORIA do FCA
    bem no momento em que o @st.cache_data(ttl=24h) de _mapa_ticker_cnpj
    expira ficava "trancada" - a funcao retornava {} e o cache_data
    guardava esse {} pelas MESMAS 24h de uma resposta boa, derrubando
    obter_cnpj/obter_documentos_cvm (CVM tab e CALENDARIO) pra TODO
    ticker por ate 24h mesmo que a CVM voltasse a responder minutos
    depois - mesma classe de bug ja corrigida em MERCADO/B3 (9d765e9)."""
    return {}


@st.cache_data(ttl=_TTL_MAPA_TICKER, show_spinner="carregando cadastro de tickers da CVM…")
def _mapa_ticker_cnpj() -> dict:
    """{ticker: cnpj}, construido a partir do FCA (Formulario Cadastral)
    - unica fonte da CVM que liga o codigo de negociacao da B3 ao CNPJ.
    Tenta o ano corrente; se vier vazio (ex: dias de janeiro antes da
    empresa refazer o FCA do ano novo), cai pro ano anterior. Se os dois
    anos falharem, reaproveita o ultimo mapa valido desta sessao do
    servidor (ver _ultimo_mapa_ticker_valido) em vez de {} - so' retorna
    {} se NUNCA tiver conseguido buscar nenhum mapa real ainda."""
    cache = _ultimo_mapa_ticker_valido()
    ano = datetime.now(_TZ_SP).year
    erros_anos = []
    for tentativa in (ano, ano - 1):
        try:
            df = _baixar_csv_do_zip(
                _URL_FCA.format(ano=tentativa),
                f"fca_cia_aberta_valor_mobiliario_{tentativa}.csv",
            )
            if df is None or df.empty:
                erros_anos.append(f"{tentativa}: download vazio/falhou")
                continue
            obrigatorias = {"Codigo_Negociacao", "CNPJ_Companhia"}
            ausentes = obrigatorias - set(df.columns)
            if ausentes:
                erros_anos.append(f"{tentativa}: colunas ausentes {', '.join(sorted(ausentes))}")
                continue
            df = df.dropna(subset=["Codigo_Negociacao", "CNPJ_Companhia"])
            if df.empty:
                erros_anos.append(f"{tentativa}: sem tickers/CNPJ validos")
                continue
            mapa = dict(zip(df["Codigo_Negociacao"].astype(str).str.strip(),
                            df["CNPJ_Companhia"].astype(str).str.strip()))
            mapa = {ticker: cnpj for ticker, cnpj in mapa.items() if ticker and cnpj}
            # Aplicadas DEPOIS do FCA (nao antes): mesmo que a CVM corrija o
            # Codigo_Negociacao dessas empresas num dump futuro, o valor
            # correto e' o mesmo CNPJ - sobrescrever nunca piora o mapa.
            mapa.update(_CORRECOES_TICKER_CNPJ)
            if not mapa:
                erros_anos.append(f"{tentativa}: mapa ticker-CNPJ vazio")
                continue
            # Uma resposta malformada de um ano nao pode abortar a tentativa
            # com o ano anterior: validamos o esquema antes de acessar colunas.
            registrar_tentativa("CVM (FCA)", "dados.cvm.gov.br (FCA)", execucao_ok=True,
                                 registros_novos=len(mapa), categoria="CVM",
                                 parcial=bool(erros_anos),
                                 erro="; ".join(erros_anos)[:300] if erros_anos else None)
            cache.clear()
            cache.update(mapa)
            return mapa
        except Exception as e:
            erros_anos.append(f"{tentativa}: {str(e)[:100]}")
            continue
    registrar_tentativa("CVM (FCA)", "dados.cvm.gov.br (FCA)", execucao_ok=False,
                         erro=("FCA sem resposta valida; " + "; ".join(erros_anos))[:300],
                         categoria="CVM")
    return dict(cache)


def testar_conexao() -> tuple:
    """So' testa se o IPE do ano corrente baixa e tem linhas - usado pelo
    painel DIAGNOSTICO DE FONTES. Retorna (ok, detalhe).

    Chama _baixar_csv_do_zip DIRETO (nao _ipe_ano): desde que _ipe_ano
    passou a reaproveitar o ultimo IPE valido numa falha (ver
    _ultimo_ipe_valido_por_ano, fix de cache "preso"), ele nao e' mais
    confiavel pra medir a conexao AGORA - uma falha real ficaria mascarada
    pelo dado antigo (o diagnostico mostraria "OK" com a fonte fora do
    ar). Esta funcao existe especificamente pra testar a conexao de
    verdade, entao precisa do caminho sem fallback/cache."""
    ano = datetime.now(_TZ_SP).year
    df = _baixar_csv_do_zip(_URL_IPE.format(ano=ano), f"ipe_cia_aberta_{ano}.csv")
    if df is None or df.empty:
        return False, "download do IPE falhou ou veio vazio"
    return True, f"OK ({len(df)} linhas no IPE de {ano})"


def obter_cnpj(ticker: str):
    """CNPJ do ticker (ver _mapa_ticker_cnpj), ou None se nao encontrado
    (ticker novo demais, BDR, ou fora do cadastro de valores mobiliarios)."""
    return _mapa_ticker_cnpj().get(ticker.upper())


_TICKER_B3_VALIDO = re.compile(r"^(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}$")


def tickers_com_cnpj_cvm() -> set:
    """Todo ticker (acao/unit) com CNPJ mapeado no cadastro FCA da CVM
    (_mapa_ticker_cnpj acima, mesmo cache de 24h e mesma resiliencia -
    zero requisicao nova) - e' o universo REAL de valores mobiliarios
    registrados na CVM, nao so' o Ibovespa (achado real, auditoria
    2026-10-23: 509 linhas brutas no FCA hoje, contra 84 de
    config.IBOVESPA_SETORES).

    Filtra formato de ticker B3 (4 caracteres alfanumericos + 1-2 digitos
    no final, com pelo menos 1 letra) porque o dump do FCA tem linhas
    malformadas confirmadas ("NAO HA" no lugar do codigo de negociacao,
    codigos puramente numericos como "0"/"00000") - sem o filtro, isso
    entraria no universo de coleta como ticker fantasma. O codigo-base
    PRECISA aceitar digito (nao so' letra): achado real ao validar esta
    reforma - "B3SA3" (ticker real da propria B3) tem um digito dentro
    do codigo-base ("B3SA"), um regex exigindo 4 LETRAS puras excluiria
    um ticker real do Ibovespa; a checagem "pelo menos 1 letra" continua
    descartando codigo puramente numerico (nunca um ticker de verdade)."""
    return {t for t in (str(k).strip().upper() for k in _mapa_ticker_cnpj()) if _TICKER_B3_VALIDO.match(t)}


@st.cache_resource(show_spinner=False)
def _ultimo_ipe_valido_por_ano() -> dict:
    """{ano: DataFrame} - ultimo IPE que baixou com sucesso, por ano (ver
    _ultimo_mapa_ticker_valido acima - mesma tecnica/motivo). Existe pra
    corrigir um bug real (achado em auditoria, missao coletores
    2026-10-13): sem isso, uma falha TRANSITORIA do IPE bem no momento
    em que o @st.cache_data(ttl=6h) de _ipe_ano expira ficava "trancada"
    - a funcao retornava None e o cache_data guardava esse None pelas
    MESMAS 6h de uma resposta boa, fazendo a aba CVM e o CALENDARIO
    ficarem sem NENHUM documento daquele ano por ate 6h mesmo que a CVM
    voltasse a responder minutos depois - mesma classe de bug ja
    corrigida em MERCADO/B3 (9d765e9)."""
    return {}


@st.cache_data(ttl=_TTL_DOCUMENTOS, show_spinner="consultando documentos da CVM…")
def _ipe_ano(ano: int):
    """DataFrame bruto do IPE de um ano inteiro (~30-40 mil linhas, todas
    as companhias), so' com as colunas usadas. Cacheado por ano - baixado
    uma vez e reaproveitado pra qualquer ticker (filtrar em memoria e'
    muito mais barato que uma requisicao por empresa). Se a fonte falhar,
    reaproveita o ultimo IPE valido desta sessao do servidor PRO MESMO
    ANO (ver _ultimo_ipe_valido_por_ano) em vez de None - so' retorna
    None se NUNCA tiver conseguido baixar o IPE desse ano ainda."""
    cache = _ultimo_ipe_valido_por_ano()
    df = _baixar_csv_do_zip(_URL_IPE.format(ano=ano), f"ipe_cia_aberta_{ano}.csv")
    if df is None:
        # registro de SAUDE DOS DADOS (ver data/saude_dados.py) - so'
        # numa execucao real (cache miss); execucao_ok=False mesmo
        # quando um IPE antigo (stale) e' devolvido pra quem chama -
        # a TENTATIVA falhou de verdade, so' amortecemos o impacto pro
        # usuario, nunca escondemos a falha do painel de saude
        registrar_tentativa("CVM", "dados.cvm.gov.br (IPE)", execucao_ok=False,
                             erro=f"download/parse do zip IPE {ano} falhou", categoria="CVM")
        return cache.get(ano)
    colunas = [
        "CNPJ_Companhia", "Categoria", "Tipo", "Especie", "Assunto",
        "Data_Referencia", "Data_Entrega", "Link_Download",
    ]
    obrigatorias = {"CNPJ_Companhia", "Categoria"}
    ausentes = obrigatorias - set(df.columns)
    if ausentes:
        registrar_tentativa("CVM", "dados.cvm.gov.br (IPE)", execucao_ok=False,
                             erro=f"IPE {ano} sem colunas obrigatorias: {', '.join(sorted(ausentes))}",
                             categoria="CVM")
        return cache.get(ano)
    # Colunas opcionais podem variar entre dumps; criamos-nas vazias para
    # manter o contrato consumido pelos filtros sem derrubar a coleta toda.
    for coluna in colunas:
        if coluna not in df.columns:
            df[coluna] = None
    df = df[colunas]
    registrar_tentativa("CVM", "dados.cvm.gov.br (IPE)", execucao_ok=True,
                         registros_novos=len(df), categoria="CVM")
    cache[ano] = df
    return df


def _parse_data(valor):
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    try:
        return datetime.strptime(str(valor)[:10], "%Y-%m-%d").replace(tzinfo=_TZ_SP)
    except Exception:
        return None


def _limpar_texto(valor):
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    # o Assunto as vezes concatena varios itens separados por '||'
    # (visto na pratica, ex: reapresentacoes com mais de um motivo)
    texto = str(valor).replace("||", " · ").strip()
    return texto or None


def _documentos_brutos(cnpj: str):
    """Linhas do IPE (ano corrente + anterior, pra nao perder documentos
    de dezembro na virada do ano) do CNPJ dado, ja filtradas pelas
    categorias relevantes. None se as duas tentativas de fonte falharem;
    [] se pelo menos uma respondeu mas nao achou nada pro CNPJ."""
    ano = datetime.now(_TZ_SP).year
    partes = []
    alguma_ok = False

    for tentativa in (ano, ano - 1):
        df = _ipe_ano(tentativa)
        if df is None:
            continue

        # Sem as colunas essenciais, nao e possivel filtrar com seguranca.
        if not {"CNPJ_Companhia", "Categoria"}.issubset(df.columns):
            continue

        alguma_ok = True
        sub = df[
            (df["CNPJ_Companhia"] == cnpj)
            & df["Categoria"].isin(_CATEGORIAS_RELEVANTES)
        ]

        # Dentro de "Dados Economico-Financeiros", filtra apenas tipos
        # que sao resultados financeiros de verdade.
        eh_resultados = sub["Categoria"] == "Dados Econômico-Financeiros"

        # Algumas respostas/testes nao trazem a coluna Tipo.
        # Nesse caso, exclui resultados sem classificacao para nao
        # incluir documentos financeiros indevidos.
        if "Tipo" in sub.columns:
            sub = sub[
                ~eh_resultados | sub["Tipo"].isin(_TIPOS_RESULTADOS)
            ]
        else:
            sub = sub[~eh_resultados]

        if not sub.empty:
            partes.append(sub)

    if not alguma_ok:
        return None
    if not partes:
        return []

    return pd.concat(partes, ignore_index=True).to_dict("records")

@st.cache_data(ttl=_TTL_DOCUMENTOS, show_spinner="consultando documentos da CVM…")
def obter_documentos_cvm(ticker: str):
    """Documentos oficiais recentes (fato relevante, comunicado ao
    mercado, proventos, calendario) de um ticker. None se a fonte
    falhar; [] se respondeu mas o ticker nao tem CNPJ mapeado ou nao ha
    documento algum. Cada item: {ticker, tipo, tipo_label,
    categoria_original, assunto, data (isoformat), data_referencia,
    link, destaque (bool - True so' pra Fato Relevante)}."""
    cnpj = obter_cnpj(ticker)
    if not cnpj:
        return []
    brutos = _documentos_brutos(cnpj)
    if brutos is None:
        return None

    resultado = []
    for linha in brutos:
        data_entrega = _parse_data(linha.get("Data_Entrega"))
        if data_entrega is None:
            continue
        tipo = _CATEGORIAS_RELEVANTES[linha["Categoria"]]
        resultado.append({
            "ticker": ticker,
            "tipo": tipo,
            "tipo_label": TIPO_LABEL[tipo],
            "categoria_original": linha["Categoria"],
            "assunto": _limpar_texto(linha.get("Assunto")) or _limpar_texto(linha.get("Tipo")) or linha["Categoria"],
            "data": data_entrega.isoformat(),
            # _limpar_texto ja' filtra NaN (campo vazio no CSV da CVM virando
            # float('nan') via pandas) - sem isso, "nan" aparecia literalmente
            # na UI (ex: CALENDARIO -> HISTORICO "(ref. nan)"), porque
            # bool(float('nan')) e' True em Python (achado real, 2026-10-08).
            "data_referencia": _limpar_texto(linha.get("Data_Referencia")),
            "link": linha["Link_Download"],
            "destaque": tipo == "FATO_RELEVANTE",
        })
    resultado.sort(key=lambda d: d["data"], reverse=True)
    return resultado


@st.cache_data(ttl=_TTL_DOCUMENTOS, show_spinner="consultando documentos da CVM…")
def obter_documentos_watchlist(tickers: list) -> tuple:
    """Agrega obter_documentos_cvm de varios tickers. Retorna (documentos,
    falhas). Ao final de uma coleta com sucesso, grava no Supabase (ver
    salvar_documentos) - efeito colateral deliberado aqui (e' o ponto
    natural em que a watchlist inteira acabou de ser coletada de verdade,
    sem gravar 1x por ticker isolado toda vez que o painel da EQUITY for
    aberto). NAO chama apagar_documentos_antigos aqui: agora que
    documentos CVM ficam na mesma tabela research_itens (ver comentario
    em salvar_documentos), a limpeza ja' e' feita pelo mecanismo
    throttled de data/research/__init__.py:coletar_pendentes (1x/hora) -
    chamar de novo aqui bateria no banco a cada render da EQUITY, sem
    gate nenhum.

    @st.cache_data (bug real corrigido, 2026-10-08): a aba CVM roda
    dentro de @st.fragment (ui/cvm_tab.py) - cada clique em filtro/pill/
    busca/paginação reexecutava esta função inteira, incluindo o upsert
    em research_itens, OUTRA VEZ, mesmo sem nenhum documento novo.
    Cachear (mesmo TTL de _ipe_ano/obter_documentos_cvm - a fonte real
    não muda mais rápido que isso) faz o efeito colateral de gravação
    acontecer só quando a coleta de fato roda de novo, não a cada
    interação de UI."""
    todos = []
    falhas = []
    for ticker in tickers:
        try:
            docs = obter_documentos_cvm(ticker)
            if docs is None:
                falhas.append(ticker)
                continue
            todos.extend(docs)
        except Exception:
            # Uma resposta malformada ou excecao inesperada por ativo nao
            # pode interromper a coleta dos demais tickers da watchlist.
            falhas.append(ticker)
            logging.exception("Falha inesperada ao coletar documentos CVM para %s", ticker)
    todos.sort(key=lambda d: d["data"], reverse=True)
    persistencia_ok = True
    falha_versionamento = None
    if todos:
        persistencia_ok, falha_versionamento = salvar_documentos(todos)
    execucao_ok = len(falhas) < len(tickers)
    # `falha_versionamento` (quando existe) e' uma coleta COMPLETA cujo
    # histórico de versões não pôde ser arquivado - entra como `parcial`
    # com o motivo real, na linha do PRÓPRIO CVM. Antes desta correção o
    # CVM nunca lia esse sinal: ele ficava num estado de módulo de
    # store.py e era consumido pela próxima casa de research que
    # rodasse no mesmo processo, que reportava a falha do CVM como se
    # fosse dela (bug real achado na revisão da PR #367).
    erro_falhas = (
        (f"falha em {len(falhas)}/{len(tickers)} ticker(s): " + ", ".join(falhas[:10]))
        if falhas else (None if persistencia_ok else "falha ao persistir documentos CVM")
    )
    erro = " | ".join(parte for parte in (erro_falhas, falha_versionamento) if parte) or None
    registrar_tentativa(
        "CVM (watchlist)", "dados.cvm.gov.br (IPE/FCA - documentos por ticker)",
        execucao_ok=execucao_ok,
        persistencia_ok=persistencia_ok if execucao_ok else None,
        registros_novos=len(todos),
        erro=erro,
        parcial=(bool(falhas) or bool(falha_versionamento)) and execucao_ok,
        categoria="CVM",
    )
    return todos, falhas


def documento_confirmador(ticker: str, titulo: str, data_iso: str):
    """Pro selo CONFIRMADA das noticias (data/news.py chama isso): procura
    um Fato Relevante ou Comunicado ao Mercado do mesmo ticker, com
    assunto parecido com o titulo da noticia (sobreposicao de palavras,
    mesmo principio do agrupamento de noticias - sem IA, deterministico)
    e distancia de ate 2 dias da data da noticia. Retorna
    {tipo_label, assunto, data, link} do melhor documento encontrado, ou
    None se nao achar nada (fonte fora do ar tambem retorna None aqui -
    "nao confirmado" e' o padrao seguro, nunca inventar confirmacao)."""
    docs = obter_documentos_cvm(ticker)
    if not docs:
        return None
    try:
        data_noticia = datetime.fromisoformat(data_iso)
    except Exception:
        return None

    tokens_noticia = _tokenizar(titulo)
    if not tokens_noticia:
        return None

    melhor = None
    for doc in docs:
        if doc["tipo"] not in _TIPOS_CONFIRMADORES:
            continue
        try:
            data_doc = datetime.fromisoformat(doc["data"])
        except Exception:
            continue
        if abs((data_noticia.date() - data_doc.date()).days) > 2:
            continue
        tokens_doc = _tokenizar(doc["assunto"])
        if not tokens_doc:
            continue
        sobreposicao = len(tokens_noticia & tokens_doc) / min(len(tokens_noticia), len(tokens_doc))
        if sobreposicao >= 0.4 and (melhor is None or sobreposicao > melhor[0]):
            melhor = (sobreposicao, doc)

    if melhor is None:
        return None
    _, doc = melhor
    return {"tipo_label": doc["tipo_label"], "assunto": doc["assunto"], "data": doc["data"], "link": doc["link"]}


# --- Persistencia no Supabase ---------------------------------------------
# Reusa a tabela research_itens (ver data/research/store.py, sql/research.sql)
# em vez de criar uma tabela cvm_documentos nova - decisao explicita (nao
# criar tabela nova no Supabase pra esta fase). O schema de research_itens
# ja cobre tudo que um documento CVM precisa (link/titulo/data/tipo/
# tickers/resumo), so' "casa" vira o marcador fixo "CVM" pra distinguir
# desses itens dos relatorios de research de verdade.
_CASA_CVM = "CVM"


def salvar_documentos(documentos: list) -> tuple[bool, str | None]:
    """Converte pro formato de data/research/store.salvar_itens (upsert
    em lote por link, mesmo mecanismo dos outros coletores de research).
    Devolve `(persistencia_ok, falha_versionamento)`, repassando os 2
    valores de store.salvar_itens - `falha_versionamento` e' None no caso
    normal e, quando nao e', descreve uma falha TOTAL do versionamento
    pra obter_documentos_watchlist registrar na PROPRIA linha de Saude
    dos Dados do CVM ("CVM (watchlist)"). Esse 2o valor existe por causa
    de um bug real achado na revisao da PR #367: o CVM usa o mesmo
    store.salvar_itens das casas de research, e a falha de versionamento
    de uma coleta do CVM era atribuida a' casa de research seguinte.

    Agrupa por 'link' ANTES de montar os itens (bug real corrigido,
    auditoria 2026-10-10): quando a watchlist tem 2+ tickers do mesmo
    emissor (ex: PETR3+PETR4, ou uma unit e sua classe subjacente -
    comum na B3), obter_documentos_watchlist chama obter_documentos_cvm
    uma vez por ticker e os dois retornam o MESMO Fato Relevante/
    Comunicado (mesmo link, mesmo CNPJ), so' com 'ticker' diferente cada
    vez. Sem agrupar aqui, cada ticker virava um item SEPARADO com
    tickers=[d['ticker']] (lista de 1); store.salvar_itens deduplica por
    link mantendo so' a ULTIMA ocorrencia (upsert on_conflict='link'),
    entao o ticker que viesse primeiro na lista era silenciosamente
    sobrescrito - a linha persistida ficava com so' 1 dos 2 tickers
    legitimamente associados ao documento."""
    if not documentos:
        return True, None
    por_link = {}
    for d in documentos:
        item = por_link.setdefault(d["link"], {
            "link": d["link"], "casa": _CASA_CVM, "titulo": d["assunto"],
            "data": d["data"][:10] if d.get("data") else "",
            "autor": "", "tipo": d["tipo"], "tickers": [],
        })
        if d["ticker"] not in item["tickers"]:
            item["tickers"].append(d["ticker"])
    return store.salvar_itens(list(por_link.values()))


def apagar_documentos_antigos(dias: int = RETENCAO_DIAS) -> int:
    """Retencao dos documentos CVM salvos - delega pro mesmo mecanismo
    generico de data/research/store.apagar_itens_antigos (opera sobre
    TODA research_itens, nao so' CVM, mas o criterio - 'data'/'coletado_em'
    velhos - e' o mesmo que faria sentido aqui; nao vale duplicar a
    logica so' pra filtrar por casa)."""
    return store.apagar_itens_antigos(dias)


# --- Resumo por IA (Groq, sob demanda) ------------------------------------

_MODELO_GROQ_CVM = "openai/gpt-oss-20b"
_TTL_RESUMO = 24 * 60 * 60  # 24h em memoria (st.cache_data), mesmo padrao de data/news.py

_PROMPT_SISTEMA_CVM = (
    "Voce resume documentos oficiais da CVM (fatos relevantes, comunicados "
    "ao mercado, avisos aos acionistas) em portugues, em no maximo 4 linhas "
    "curtas, SEMPRE com suas proprias palavras - nunca copie frases literais "
    "do documento. Va direto ao fato ou comunicado, sem introducoes como "
    "'a empresa comunica que'. O texto foi extraido automaticamente de um "
    "PDF e pode ter formatacao quebrada - ignore ruido de layout. Se nao "
    "houver conteudo suficiente pra resumir, responda exatamente: SEM_CONTEUDO"
)


def _extrair_texto_pdf(conteudo: bytes):
    try:
        import pypdf
    except ImportError:
        return None
    try:
        leitor = pypdf.PdfReader(io.BytesIO(conteudo))
        paginas = [p.extract_text() or "" for p in leitor.pages[:10]]
        texto = "\n".join(paginas).strip()
        return texto or None
    except Exception:
        return None


def _baixar_texto_documento(link: str) -> tuple:
    """Baixa o documento (PDF na pratica - confirmado testando o
    Link_Download real do IPE, apesar do Content-Type as vezes vir
    'text/html') e extrai o texto. Retorna (texto, motivo_falha)."""
    try:
        r = requests.get(link, headers=_HEADERS, timeout=_TIMEOUT)
        r.raise_for_status()
    except Exception as e:
        return None, f"erro ao baixar: {e}"
    texto = _extrair_texto_pdf(r.content)
    if not texto or len(texto) < 200:
        return None, "conteúdo muito curto (PDF protegido/escaneado ou formato inesperado)"
    return texto, None


def _resumir_com_groq(texto: str, assunto: str) -> tuple:
    try:
        chave = st.secrets["groq"]["api_key"]
    except Exception:
        return None, "GROQ_API_KEY não configurada em st.secrets"

    texto_truncado = texto[:8000]
    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {chave}", "Content-Type": "application/json"},
            json={
                "model": _MODELO_GROQ_CVM,
                "messages": [
                    {"role": "system", "content": _PROMPT_SISTEMA_CVM},
                    {"role": "user", "content": f"Assunto: {assunto}\n\nTexto do documento:\n{texto_truncado}"},
                ],
                "temperature": 0.2,
                "max_tokens": 400,
                "reasoning_effort": "low",
            },
            timeout=30,
        )
        if r.status_code == 429:
            return None, "cota"
        r.raise_for_status()
        resumo = r.json()["choices"][0]["message"]["content"].strip()
        if resumo == "SEM_CONTEUDO":
            return None, "conteúdo insuficiente pra resumir"
        return resumo, None
    except Exception as e:
        return None, str(e)


@st.cache_data(ttl=_TTL_RESUMO, show_spinner=False)
def obter_resumo_documento(link: str, assunto: str) -> dict:
    """Resumo de um documento CVM - baixa+extrai+resume via Groq, sempre
    em palavras proprias. Sob demanda (chamado so' quando o usuario abre
    o card), nunca automatico. Retorna {resumo, motivo_indisponivel};
    resumo=None se qualquer etapa falhar - nunca inventa conteudo."""
    texto, motivo = _baixar_texto_documento(link)
    if texto is None:
        return {"resumo": None, "motivo_indisponivel": motivo}
    resumo, motivo_groq = _resumir_com_groq(texto, assunto)
    if resumo is None:
        return {"resumo": None, "motivo_indisponivel": motivo_groq}
    return {"resumo": resumo, "motivo_indisponivel": None}

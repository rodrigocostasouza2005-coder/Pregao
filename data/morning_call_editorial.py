# -*- coding: utf-8 -*-
"""Camada de preparação editorial do Morning Call em PDF.

Monta uma estrutura de dados pura (dict), sem nenhum import de biblioteca
de PDF/gráfico - jobs/morning_call_pdf.py (camada de apresentação,
ReportLab) consome o dict devolvido por montar_edicao() e nunca chama
provedor nenhum diretamente. Separação exigida pela missão: dados !=
layout, cada camada testável sem a outra (sem rede em teste de nenhuma
das duas).

Reaproveita os MESMOS provedores que jobs/morning_call.py já usa
(data/prices.py, data/macro.py, data/news.py, data/eventos.py) - nunca
reconsulta nem reformula um número/fato com regra própria diferente da
do e-mail em texto simples (mesma fonte única de verdade).

Separação fato/comentário: o jornal publica só FATO com fonte (cotação,
indicador, matéria com veículo e link; o texto vem do bloco RESUMO do
resumo já cacheado, nunca da LEITURA DE MERCADO do modelo). ACOMPANHAR
marca evento futuro da agenda. As 3 "interpretações" genéricas fixas que
saíam em toda edição foram retiradas (eram iguais todo dia - enchimento,
não informação).
"""
import re
import unicodedata
from datetime import date, datetime, time, timedelta, timezone
from time import monotonic
from zoneinfo import ZoneInfo

import pandas as pd

import config
from data.earnings.editorial import montar_chamadas_editoriais, notas_earnings_do_dia
from data.eventos import (
    STATUS_CONFIRMADO, STATUS_ESTIMADO, STATUS_LABEL, STATUS_PRAZO_CVM,
    calcular_calendario_cacheado,
)
from data.macro import (
    motivo_indisponivel, obter_cdi, obter_focus_ipca, obter_focus_selic, obter_selic_meta,
    obter_selic_meta_copom,
)
from data.ia_cache import obter_resumos_news_por_link
from data.news import (
    obter_resumo_grupo, obter_resumos_prontos, obter_top_mercado, obter_top_mercado_internacional,
    ordenar_fontes_para_resumo, separar_secoes_resumo,
    traduzir_manchetes_pdf,
    traduzir_paragrafos_pdf,
)
from data.news import eh_fonte_confiavel, parece_ingles
from data.prices import obter_cotacao_indice, obter_historico
from data.radar_setorial import montar_radar
from data.market_makers import inteligencia_mercado

TZ_SP = ZoneInfo("America/Sao_Paulo")

# Horário previsto da edição: 06h30 BRT (missão "Frente 1" 2026-11-12 -
# Rodrigo precisa ler o Morning Call ANTES da abertura da B3, não às 15h
# como vinha chegando por atraso do agendador do GitHub Actions - ver
# .github/workflows/radar-morning-call.yml e MANUAL.md, "Disparo externo
# dos agendamentos"). Tolerância até 07:30 (mesmo espaçamento proporcional
# do horário anterior: 08h03 principal + reservas, tolerância até 09:30 -
# só a ÚLTIMA reserva cruzava o limite). FONTE ÚNICA deste valor: antes
# havia 3 cópias hardcoded (jobs/morning_call.py, jobs/morning_call_pdf.py,
# ui/morning_call_tab.py) que podiam divergir silenciosamente - agora as
# duas primeiras importam daqui; ui/morning_call_tab.py é mantida (fora do
# escopo desta missão) e deve ser atualizada para importar daqui também.
_LIMITE_HORARIO_PREVISTO = time(7, 30)
# Disparo AGENDADO (cron) que chega depois do fechamento da B3 não envia -
# ver jobs/morning_call.py:_CORTE_ENVIO_AGENDADO (não mudou nesta missão).
_CORTE_ENVIO_AGENDADO = time(17, 0)

# Início da janela legítima de disparo AGENDADO (missão "corte consciente
# de data", 2026-12-11 - ver docs/diagnostico-morningcall-cron-20261211.md,
# seções 3 e 8/alternativa 2). Bug real observado em produção (run
# 48704129521, madrugada de 10->11/12): o corte original só olhava
# `agora.time() >= _CORTE_ENVIO_AGENDADO` (17h) - um lote de reservas
# atrasadas que cruza a meia-noite BRT chega com `agora.time()` tipo
# "00:13", que é MENOR que 17h, então o corte (corretamente pensado pra
# "atrasado dentro do mesmo dia") deixava passar um envio que na verdade
# estava 17h+ atrasado, só porque o relógio "zerou" ao virar o dia civil.
#
# Os 8 crons de Morning Call (.github/workflows/radar-morning-call.yml)
# disparam TODOS entre 06:03 e 07:47 BRT (09:03-10:47 UTC) - não existe,
# nem é esperado existir, nenhum disparo agendado legítimo fora dessa
# janela estreita da manhã. GitHub Actions `schedule` pode atrasar um
# disparo, nunca antecipá-lo (confirmado na documentação oficial, citada
# na seção 2 do diagnóstico) - logo um disparo AGENDADO que chega ANTES
# de 05:00 BRT só pode ser uma entrega atrasada que já cruzou a virada do
# dia civil (nunca uma execução legítima "adiantada"). 05:00 dá ~1h de
# margem de segurança antes do cron mais cedo (06:03), suficiente pra
# absorver qualquer jitter do agendador sem arriscar bloquear um disparo
# real.
#
# LIMITAÇÃO CONHECIDA (documentar honestamente, não escondido): esta é
# uma heurística de JANELA, não uma verificação real de "qual era a data
# nominal do slot" - o workflow não passa `github.event.schedule` (nem
# nenhum timestamp nominal) pro processo Python hoje (confirmado lendo
# jobs/morning_call.py e .github/workflows/radar-morning-call.yml: só o
# step de diagnóstico, separado, recebe isso, e só pra log). Um atraso
# HIPOTÉTICO ainda maior - grande o suficiente pra pousar dentro da
# janela 05:00-07:47 BRT do dia CIVIL SEGUINTE (ex: 30h+ de atraso) -
# pareceria "um disparo legítimo da manhã" e não seria pego por esta
# correção. Isso é um risco residual aceito nesta missão: não há como
# diferenciar esse caso do caso legítimo sem o GitHub passar o slot
# nominal real pro script (plumbing nova, fora do escopo desta correção
# pequena e local - ver alternativa 3 do diagnóstico pra solução mais
# robusta/definitiva).
_JANELA_MANHA_INICIO_ENVIO_AGENDADO = time(5, 0)

TAG_FATO = "FATO"
TAG_ACOMPANHAR = "ACOMPANHAR"

# Prioridade dos cards de earnings (CVM) na editoria Empresas e Setores
# do PDF (ver _editoria em jobs/morning_call_pdf.py, que ordena por
# fonte_confiavel e depois por importancia) - valor alto e fixo porque é
# fato primário já calculado pelo Earnings Reviewer (não precisa do
# ranking por numero-de-fontes/recencia que data/news.py usa pra
# noticia agregada; ver _cards_earnings_hoje).
#
# LIMITAÇÃO CONHECIDA (achado de revisão independente da PR #398,
# 2026-12-03): isto NÃO garante que o card de earnings sempre abra a
# editoria no PDF. data/news.py:_calcular_importancia soma
# n_fontes * 15 (SEM teto) + até 25 de recência + até 20 de veículo
# confiável + até 20 de tema de mercado - só os 3 últimos componentes
# têm teto (65 no total); o termo de numero-de-fontes é ilimitado, e
# uma notícia de empresa bem coberta (4+ veículos, ex: Reuters/Valor/
# InfoMoney/Estadão) já soma 60+ só nisso, facilmente superando
# qualquer valor fixo que se escolha aqui. Não existe "teto prático"
# seguro: subir este número pra 95+ daria uma falsa sensação de
# garantia (o projeto não fabrica garantia que não pode cumprir). A
# única forma de garantir earnings sempre no topo seria dar a ele um
# critério de ordenação PRÓPRIO (uma tier acima de "importância",
# fora da escala 0-100 compartilhada com notícias) em
# jobs/morning_call_pdf.py:_editoria - mudança que afeta o sort de
# TODAS as editorias (Brasil/Mundo/Empresas), não só a de earnings,
# e que não foi feita aqui por ser fora do escopo (achado de baixa
# severidade: a ordem pode variar, mas nenhum dado fica errado). A
# garantia "earnings aparece antes de notícias" do corpo da PR #398
# vale só pro E-MAIL (que respeita ordem de lista); no PDF, a ordem
# real é a de _editoria (fonte_confiavel, importancia).
_IMPORTANCIA_EARNINGS_CVM = 80

_NOTA_STATUS_EVENTO = {
    STATUS_PRAZO_CVM: "prazo MÁXIMO regulatório da CVM (Instrução CVM 480/2009) — não é data anunciada pela empresa.",
    STATUS_CONFIRMADO: "data CONFIRMADA pela própria empresa/fonte oficial.",
    STATUS_ESTIMADO: "data ESTIMADA por fonte externa — ainda não confirmada pela empresa.",
}

LIMITACOES_PADRAO = (
    "Fontes gratuitas podem ter atraso e indisponibilidade; esta edição "
    "não garante cotação em tempo real.",
    "Não foram incluídos preços ou fatos que não puderam ser confirmados "
    "nesta execução.",
    "A agenda lista eventos previstos, não resultados já divulgados.",
    "Conteúdo informativo, não constitui recomendação de investimento.",
)

FONTES_PADRAO = (
    "Cotações: Yahoo Finance (yfinance) — dados podem ter atraso conforme o provedor.",
    "Indicadores macro: Banco Central do Brasil (Selic/CDI) e Boletim Focus (BCB).",
    "Agenda de resultados: CVM (Instrução CVM 480/2009) — ver nota de confiabilidade em cada evento.",
    "Notícias: Google News (agregador); veículo original e link em cada manchete.",
)


def _fmt_num(valor, casas=2):
    try:
        return f"{float(valor):,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return "indisponível"


def brt_label(iso_str):
    """Converte um ISO 8601 com fuso (de hist.index[-1].isoformat(), que
    vem no fuso LOCAL DA FONTE/bolsa - ex: Nova York pra futuros dos EUA,
    São Paulo pro Ibovespa) pra um rótulo SEMPRE em horário de Brasília,
    explícito ('horário de Brasília') - causa real do sintoma relatado
    ("barras de datas e fusos diferentes", relatório de 17/10/2026): cada
    índice aparecia com o horário/fuso CRU da própria fonte, nunca
    convertido pra um fuso comum, então duas linhas lado a lado pareciam
    inconsistentes mesmo as duas estando corretas na sua própria fonte.

    Usa datetime.fromisoformat (nunca aritmética manual de offset) +
    .astimezone(TZ_SP) - única forma correta de converter um ISO com
    offset/zoneinfo próprio pra outro fuso (ver ZoneInfo, nunca
    timedelta fixo: alguns fusos de origem observam horário de verão,
    BRT não desde 2019 - um deslocamento fixo erraria o resultado em
    parte do ano)."""
    if not iso_str:
        return "indisponível"
    try:
        momento = datetime.fromisoformat(iso_str)
        if momento.tzinfo is None:
            return str(iso_str)
        return momento.astimezone(TZ_SP).strftime("%d/%m %H:%M") + " (horário de Brasília)"
    except (TypeError, ValueError):
        return str(iso_str)


def _referencia_cotacao(cot):
    """Rótulo de referência de uma cotação + data da sessão (date).

    Causa dos horários '16/10 00:00', '16/10 01:00' e '17/10 20:00' na
    edição de 18/10/2026: _barra_em é o índice da barra DIÁRIA do Yahoo,
    que fica sempre à meia-noite no fuso da bolsa (São Paulo, Nova York,
    Londres no câmbio) - convertida para Brasília virava um 'horário' que
    não é de negócio nenhum. Agora: com o horário do último negócio da
    fonte (regularMarketTime, mesmo dia da barra) mostra esse horário em
    Brasília; sem ele, só 'fech. dd/mm' da sessão - nunca um horário
    inventado. A data da sessão é a do fuso da própria bolsa."""
    sessao = None
    try:
        barra = datetime.fromisoformat(cot.get("_barra_em"))
        sessao = barra.date()
    except (TypeError, ValueError):
        barra = None
    negocio = cot.get("_negocio_em")
    if negocio:
        rotulo = brt_label(negocio)
    elif sessao:
        rotulo = f"fech. {sessao.strftime('%d/%m')}"
    else:
        rotulo = None
    if rotulo and cot.get("_fallback_cache"):
        rotulo += " (cache)"
    return rotulo, sessao


def _indicador(nome, ticker):
    """Mesma leitura 1x de data/prices.py:obter_cotacao_indice usada pelo
    e-mail em texto simples - nunca um valor novo/recalculado aqui."""
    cot = obter_cotacao_indice(nome, ticker)
    if not isinstance(cot, dict) or cot.get("erro"):
        erro = cot.get("erro", "sem dado") if isinstance(cot, dict) else "sem dado"
        return {"nome": nome, "preco": None, "variacao_pct": None, "barra_fmt": None, "sessao": None,
                "erro": erro}
    rotulo, sessao = _referencia_cotacao(cot)
    return {
        "nome": nome,
        "preco": cot.get("preco"),
        "variacao_pct": cot.get("variacao_pct"),
        "barra_fmt": rotulo,
        "sessao": sessao,
        "erro": None,
    }


_DIAS_SEMANA = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira",
                "sábado", "domingo")


def nota_sessao(indicadores, agora):
    """Aviso quando as cotações vêm de uma sessão anterior ao dia da
    edição (fim de semana, feriado, antes da abertura): a 'variação' é a
    da última sessão, não a de hoje. None quando todas são de hoje."""
    sessoes = [i.get("sessao") for i in indicadores if i.get("sessao")]
    if not sessoes:
        return None
    ultima = max(sessoes)
    if ultima >= agora.date():
        return None
    texto = (f"Cotações e variações referem-se à última sessão disponível "
             f"({_DIAS_SEMANA[ultima.weekday()]}, {ultima.strftime('%d/%m')}), "
             f"comparada com a sessão anterior")
    if agora.weekday() >= 5:
        texto += "; não há pregão no fim de semana"
    return texto + "."


def _serie_fechamento(ticker, periodo_label="1M"):
    """Série (data, close) pro mini-gráfico de página - None/lista vazia
    em qualquer falha (ticker sem histórico, fonte fora do ar) nunca
    propaga exceção pra quem monta a edição; jobs/morning_call_pdf.py
    trata lista vazia como "gráfico indisponível", nunca inventa ponto."""
    try:
        df = obter_historico(ticker, periodo_label)
        if df is None or df.empty:
            return []
        pontos = df[["Data", "Close"]].dropna()
        return [(row["Data"], float(row["Close"])) for _, row in pontos.iterrows()]
    except Exception:
        return []


def _data_br(valor):
    try:
        return pd.Timestamp(valor).strftime("%d/%m/%Y")
    except Exception:
        return None


def _linha_macro(indicador, valor, unidade, referencia, detalhe=None, erro=None):
    """Contrato de uma linha da tabela macro do PDF - valor numérico +
    unidade + referência já legíveis; nunca nome de coluna do DataFrame."""
    return {"indicador": indicador, "valor": valor, "unidade": unidade,
            "referencia": referencia or "—", "detalhe": detalhe, "erro": erro}


def _taxa_plausivel(valor):
    """float da taxa anual (%) só se for número finito entre 0 e 100 -
    qualquer outra coisa (texto, NaN, negativo, absurdo) é tratada como
    dado inválido, nunca publicada como valor."""
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return None
    if v != v or not (0 < v < 100):
        return None
    return v


_NOME_STATUS_SGS = {"selic": "MACRO (BCB - Selic)", "cdi": "MACRO (BCB - CDI)"}


def ultima_coleta_valida(chave):
    """'dd/mm/aaaa hh:mm' do último sucesso registrado no painel de saúde
    dos dados (data/coletores_status.py, somente leitura) - é o momento em
    que alguma execução do Pregão (app ou job) conseguiu ler a série. O
    VALOR daquela leitura não é guardado, então nunca é exibido. None se
    não houver registro ou o banco estiver fora do ar."""
    try:
        from data.coletores_status import obter_status
        status = obter_status(_NOME_STATUS_SGS[chave]) or {}
        bruto = status.get("ultimo_sucesso_em")
        if not bruto:
            return None
        return datetime.fromisoformat(str(bruto).replace("Z", "+00:00")).astimezone(TZ_SP).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return None


_DETALHE_TECNICO = re.compile(
    r"https?://|host=|port=|\bport\b|Error\b|Exception|Traceback|timed? ?out|Caused by|Max retries|"
    r"\burl\b|Connection|Errno|status_code|HTTP \d{3}", re.IGNORECASE)


def _motivo_publico_macro(motivo):
    """Versão do motivo de indisponibilidade que pode ir para o leitor:
    cada trecho ('; ') com cara de exceção vira uma frase neutra, nomeando
    só a fonte (edição real: "histórico do Copom (bcb.gov.br):
    HTTPSConnectionPool(host='www.bcb.gov.br', port=443): Max retries..."
    impresso no e-mail)."""
    publicos = []
    for trecho in str(motivo or "").split("; "):
        if not trecho:
            continue
        if _DETALHE_TECNICO.search(trecho):
            fonte = trecho.split(":", 1)[0] if ":" in trecho else ""
            fonte = fonte if fonte and not _DETALHE_TECNICO.search(fonte) else "a fonte oficial"
            trecho = f"{fonte} não respondeu nesta execução"
        if trecho not in publicos:
            publicos.append(trecho)
    return "; ".join(publicos) or "fonte oficial sem dado nesta execução"


def _macro_rows(agora=None, provedores=None):
    """Linhas da tabela macro do PDF, normalizadas.

    Causa dos defeitos da edição de 18/10/2026 (auditoria): (1) as linhas
    eram montadas com o nome cru das colunas ("mediana pct: 3,79; media
    pct...; numero respondentes...") e o renderer procurava chaves que não
    existem nos dados reais ("valor"/"mediana"), caindo nesse texto bruto;
    (2) o Focus usava dado.iloc[-1], a ÚLTIMA linha da tabela por ano - o
    ano corrente + 2 (2028), não o ano corrente. Agora: Selic meta e CDI
    anualizado com a data da leitura; Focus IPCA e Selic para o ano
    corrente e o seguinte, com a data do boletim; sem dado -> 'indisponível'
    com o motivo (nunca um valor estimado)."""
    agora = agora or datetime.now(TZ_SP)
    provedores = provedores or {}
    selic_fn = provedores.get("selic", obter_selic_meta)
    cdi_fn = provedores.get("cdi", obter_cdi)
    focus_ipca_fn = provedores.get("focus_ipca", obter_focus_ipca)
    focus_selic_fn = provedores.get("focus_selic", obter_focus_selic)
    linhas = []

    copom_fn = provedores.get("selic_copom", obter_selic_meta_copom)

    def _selic_pelo_copom():
        """Plano B oficial da meta Selic (histórico do Copom, bcb.gov.br)."""
        try:
            meta = copom_fn()
        except Exception:
            meta = None
        if not meta or _taxa_plausivel(meta.get("valor")) is None:
            return None
        reuniao = f"{meta['reuniao']}ª reunião do Copom, " if meta.get("reuniao") else "Copom, "
        return _linha_macro("Selic meta", float(meta["valor"]), "% a.a.",
                            f"vigente desde {_data_br(meta.get('vigente_desde'))}",
                            detalhe=f"fonte: {reuniao}histórico oficial em bcb.gov.br (SGS indisponível)")

    def _serie(nome, fn, coluna, chave_motivo):
        try:
            dado = fn()
        except Exception as exc:
            dado = None
            motivo = str(exc)[:200]
        else:
            motivo = None
        if isinstance(dado, pd.DataFrame) and not dado.empty and coluna in dado.columns:
            validos = dado.dropna(subset=[coluna])
            if not validos.empty:
                ultimo = validos.iloc[-1]
                valor = _taxa_plausivel(ultimo[coluna])
                if valor is not None:
                    linhas.append(_linha_macro(nome, valor, "% a.a.", _data_br(ultimo.get("data"))))
                    return
                motivo = motivo or f"valor recebido fora da faixa de uma taxa anual ({ultimo[coluna]!r})"
        if chave_motivo == "selic":
            linha_copom = _selic_pelo_copom()
            if linha_copom:
                linhas.append(linha_copom)
                return
        motivo = motivo or motivo_indisponivel(chave_motivo) or "Banco Central (SGS) sem dado nesta execução"
        if chave_motivo == "selic" and motivo_indisponivel("selic_copom"):
            motivo += f"; {motivo_indisponivel('selic_copom')}"
        # o motivo vai impresso no PDF e no e-mail do assinante: detalhe
        # técnico (exceção, host, porta) só no log do job
        print(f"[morning_call] {nome} indisponível: {motivo}")
        motivo = _motivo_publico_macro(motivo)
        ultima = ultima_coleta_valida(chave_motivo)
        if ultima:
            motivo += f"; última coleta válida registrada em {ultima} (horário de Brasília)"
        linhas.append(_linha_macro(nome, None, "% a.a.", None, erro=motivo))

    _serie("Selic meta", selic_fn, "selic_meta_pct", "selic")
    _serie("CDI", cdi_fn, "cdi_anualizado_pct", "cdi")

    for nome, fn in (("Focus IPCA", focus_ipca_fn), ("Focus Selic", focus_selic_fn)):
        try:
            dado = fn()
        except Exception:
            dado = None
        anos = (agora.year, agora.year + 1)
        if not isinstance(dado, pd.DataFrame) or dado.empty or "ano_referencia" not in dado.columns:
            linhas.append(_linha_macro(f"{nome} {anos[0]}", None, "%", None,
                                       erro="Boletim Focus sem dado nesta execução"))
            continue
        for ano in anos:
            sel = dado[dado["ano_referencia"].astype(int) == ano]
            if sel.empty or pd.isna(sel.iloc[0].get("mediana_pct")):
                linhas.append(_linha_macro(f"{nome} {ano}", None, "%", None,
                                           erro=f"Focus sem projeção para {ano}"))
                continue
            r = sel.iloc[0]
            resp = r.get("numero_respondentes")
            detalhe = f"{int(resp)} respondentes" if pd.notna(resp) else None
            boletim = _data_br(r.get("data_calculo"))
            linhas.append(_linha_macro(f"{nome} {ano}", float(r["mediana_pct"]), "%",
                                       f"boletim {boletim}" if boletim else None, detalhe=detalhe))
    return linhas


def _coletar_noticias():
    """Coleta as notícias das editorias: pool Brasil (obter_top_mercado)
    e pool internacional (obter_top_mercado_internacional), cada um com o
    próprio ranking. BR com ticker reconhecido -> empresas; BR sem ticker
    -> Brasil; INT -> Mundo.

    Causa da editoria Mundo vazia na edição de 18/10/2026: a coleta usava
    obter_top_mercado_tudo(), que junta os dois pools e corta o TOTAL nas
    20 mais importantes - naquele dia as 20 eram todas do pool Brasil
    (821 itens contra 110), e o internacional sumia inteiro. As funções
    usadas aqui são as mesmas do app (abas BRASIL/INTERNACIONAL do TOP
    MERCADO), sem nenhuma alteração no pipeline de notícias.

    erro != None distingue "a coleta falhou" de "funcionou mas não achou
    nada" (listas vazias). Um pool falhar sozinho não derruba o outro:
    o erro vem por região."""
    erros = {}
    pools = {}
    for regiao, fn in (("BR", obter_top_mercado), ("INT", obter_top_mercado_internacional)):
        try:
            itens = fn()
        except Exception as exc:
            # o texto de erros[] vai impresso no PDF pro leitor - detalhe
            # técnico (exceção, host, URL) fica só no log do job
            print(f"[morning_call] coleta de notícias {regiao} falhou: {type(exc).__name__}: {exc}")
            erros[regiao] = "coleta do Google News falhou nesta execução"
            itens = None
        if itens is None and regiao not in erros:
            erros[regiao] = "coleta do Google News falhou nesta execução"
        pools[regiao] = itens if isinstance(itens, list) else []
    brasil, empresas, exterior = [], [], []
    for item in pools["BR"] + pools["INT"]:
        regiao = editoria_por_assunto(item.get("titulo"), item.get("regiao") or
                                      ("INT" if item in pools["INT"] else "BR"))
        if regiao == "INT":
            exterior.append({**item, "regiao": "INT"})
        elif e_noticia_de_empresa(item.get("titulo")):
            empresas.append({**item, "regiao": "BR"})
        else:
            brasil.append({**item, "regiao": "BR"})
    return erros, brasil, empresas, exterior


# --- Editoria pelo ASSUNTO, não pela coleta (portado do PR #81) -------
# Edições de 18 e 19/10/2026: tudo do pool Google News Brasil caía em
# "Brasil", inclusive "Déficit orçamentário dos EUA se aproxima de US$ 2
# trilhões" e "Bitcoin... após Warsh, do Fed" (o próprio pool BR busca o
# tema "Fed"). Título com marcador estrangeiro e SEM marcador brasileiro
# vai pra Mundo; com marcador brasileiro vindo do pool internacional vai
# pra Brasil; sem marcador nenhum, fica na editoria da coleta.
# ("irã" fica de fora de propósito: sem acento vira "ira", que é o verbo
# "irá" - "Dólar irá subir" iria pra Mundo.)
_MARCADORES_EXTERIOR = (
    "eua", "estados unidos", "americano", "americana", "americanos", "fed", "federal reserve", "trump",
    "wall street", "treasury", "treasuries", "casa branca", "powell", "warsh", "china", "chines", "chinesa",
    "pequim", "europa", "europeu", "europeia", "bce", "zona do euro", "japao", "reino unido", "alemanha",
    "nasdaq", "s&p 500", "dow jones", "russia", "ucrania", "israel", "argentina", "milei",
)
_MARCADORES_BRASIL = (
    "brasil", "brasileiro", "brasileira", "brasileiros", "brasileiras", "ibovespa", "b3", "copom", "selic",
    "ipca", "lula", "haddad", "galipolo", "tesouro direto", "bndes", "petrobras", "real", "reais", "r$",
    "brazil", "brazilian", "sao paulo", "brasilia", "stf", "congresso", "camara", "senado", "inss",
)
_TICKER_NO_TITULO = re.compile(r"\b[A-Z]{4}(?:3|4|5|6|11|32|33|34)\b")


def _tem_marcador(texto, marcadores):
    return any(re.search(rf"(?<![a-z0-9]){re.escape(m)}(?![a-z0-9])", texto) for m in marcadores)


def editoria_por_assunto(titulo, regiao_coleta):
    """'BR' ou 'INT' pelo assunto do título; sem marcador, a da coleta."""
    texto = _sem_acento(titulo).lower()
    exterior = _tem_marcador(texto, _MARCADORES_EXTERIOR)
    brasil = _tem_marcador(texto, _MARCADORES_BRASIL) or bool(_TICKER_NO_TITULO.search(str(titulo or "")))
    if exterior and not brasil:
        return "INT"
    if brasil and not exterior and regiao_coleta == "INT":
        return "BR"
    return regiao_coleta


# --- Empresas: só com a empresa no PRÓPRIO título (PR #81) -------------
# "Plano econômico de Flávio pode garantir equilíbrio fiscal..." caía em
# Empresas porque os tickers vêm de TODOS os títulos do grupo de notícias
# (data/news.py:_processar_pool). Vale só o título publicado: ticker
# escrito nele ou nome de empresa acompanhada (config.NOMES_ATIVOS_BUSCA).
# Resumo de pregão que só cita a empresa ("Ibovespa reage com
# Petrobras...") continua em Brasil.
_INICIO_RESUMO_DE_PREGAO = re.compile(r"^\s*(ibovespa|bolsa|b3|d[oó]lar|mercado|mercados|juros|tesouro direto)\b",
                                      re.IGNORECASE)
_NOMES_GENERICOS_DEMAIS = {"B3"}  # a bolsa, não a empresa B3SA3, na maioria dos títulos


def _nomes_de_empresas():
    nomes = set()
    for nome in getattr(config, "NOMES_ATIVOS_BUSCA", {}).values():
        base = re.sub(r"\s*\(.*?\)\s*", " ", str(nome)).strip()
        if base and base not in _NOMES_GENERICOS_DEMAIS:
            nomes.add(base)
    return sorted(nomes, key=len, reverse=True)


_NOMES_EMPRESAS = _nomes_de_empresas()


def _nome_para_tickers():
    """Nome base (mesma normalização de _nomes_de_empresas) -> lista de
    tickers que esse nome representa (uma empresa pode ter mais de uma
    classe de ação, ex. PETR3/PETR4) - usado só pra achar QUAIS ativos
    a edição já está citando, sem nenhuma consulta nova."""
    mapa = {}
    for ticker, nome in getattr(config, "NOMES_ATIVOS_BUSCA", {}).items():
        base = re.sub(r"\s*\(.*?\)\s*", " ", str(nome)).strip()
        if base and base not in _NOMES_GENERICOS_DEMAIS:
            mapa.setdefault(base, []).append(ticker)
    return mapa


_NOME_PARA_TICKERS = _nome_para_tickers()


def tickers_mencionados(itens) -> tuple:
    """Tickers (sem duplicata, ordem de primeira aparição) já citados
    explicitamente nos títulos de `itens` (ticker no título ou nome da
    empresa) - base pro MARKET MAKERS saber quais ativos da edição de
    hoje tem catalisador/risco/mudança de tese pra mostrar, sem
    reconsultar nem adivinhar nada que a edição não tenha citado."""
    vistos = []
    for item in itens or []:
        titulo = str(item.get("titulo") or "")
        for match in _TICKER_NO_TITULO.findall(titulo):
            if match not in vistos:
                vistos.append(match)
        for nome, tickers in _NOME_PARA_TICKERS.items():
            if re.search(rf"(?<![\w-]){re.escape(nome)}(?![\w-])(?! a pena)(?! [a-zà-ú]+(?:ar|er|ir)\b)", titulo):
                for ticker in tickers:
                    if ticker not in vistos:
                        vistos.append(ticker)
    return tuple(vistos)


def e_noticia_de_empresa(titulo):
    titulo = str(titulo or "")
    if _INICIO_RESUMO_DE_PREGAO.match(titulo):
        return False
    if _TICKER_NO_TITULO.search(titulo):
        return True
    # nome com maiúscula, palavra inteira; "Vale a pena"/"Vale + infinitivo" não é a Vale
    return any(re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])(?! a pena)(?! [a-zà-ú]+(?:ar|er|ir)\b)", titulo)
               for n in _NOMES_EMPRESAS)


# Itens de serviço que o pool de "negócios" do Google News às vezes traz
# e que não são notícia de mercado (achado real: "Resultado da Quina" no
# topo da edição de 18/10/2026). Filtro editorial do PDF, por título.
_TERMOS_FORA_DE_PAUTA = ("quina", "mega-sena", "mega sena", "lotofacil", "lotomania", "loteria",
                         "dupla sena", "timemania", "dia de sorte", "+milionaria", "horoscopo",
                         # anúncio de passagem ("... a partir de R$ 351 ida e volta"), visto na
                         # editoria Brasil da edição real de 18/10/2026
                         "ida e volta")


# Colunas de aconselhamento pessoal do feed do MarketWatch ("I'm 64 with
# two sons...", "I'm 63 and diagnosed with lymphoma...") apareceram na
# editoria Mundo da edição real de 18/10/2026: carta de leitor em 1ª
# pessoa, não notícia de mercado.
_CARTA_DE_LEITOR = re.compile(r"^(i['\u2019]m|i am|my|we['\u2019]re|should i)\b", re.IGNORECASE)


# Mesma carta de leitor aberta por uma citação: "‘Some people did
# everything right’: I lost my home..." (Mundo, 18/10/2026) escapava.
_CARTA_COM_CITACAO = re.compile(r"^[\"'‘’“”].{3,}?[\"'‘’“”]\s*:\s*(i\b|i['’]m\b|my\b|we\b)", re.IGNORECASE)

# Serviço de finanças pessoais ("Tesouro Selic, Tesouro Reserva ou CDB:
# qual rende mais R$ 10 mil...") - útil no app, não é fato de mercado.
_SERVICO_FINANCAS_PESSOAIS = ("qual rende mais", "quanto rende", "onde investir", "vale a pena investir",
                              "quanto eu teria", "como investir", "how much should i", "should i ")

# Manchete opinativa (edição enviada em 19/10/2026: "O Estelionato
# Eleitoral e a Irresponsabilidade Fiscal do Governo Lula" abriu a capa).
# Adjetivação de juízo ou rótulo de seção de opinião = opinião, não fato.
# Lista curta e de alto sinal: notícia política factual não é afetada.
_TERMOS_OPINIAO = (
    "estelionato", "irresponsabilidade", "irresponsavel", "vergonha", "vergonhoso", "vergonhosa", "vexame",
    "farsa", "desgoverno", "descalabro", "hipocrisia", "covardia", "delirio", "insanidade",
)
_ROTULO_OPINIAO = re.compile(r"^\s*(opiniao|artigo|editorial|coluna|cronica|op-ed|opinion|column)\s*[:|\-–—]",
                             re.IGNORECASE)


def e_opiniao(titulo):
    texto = _sem_acento(titulo).lower()
    return bool(_ROTULO_OPINIAO.match(texto)) or _tem_marcador(texto, _TERMOS_OPINIAO)


def _fora_de_pauta(titulo):
    texto = _sem_acento(titulo).lower()
    titulo_limpo = str(titulo or "").strip()
    if _CARTA_DE_LEITOR.match(titulo_limpo) or _CARTA_COM_CITACAO.match(titulo_limpo):
        return True
    if e_opiniao(titulo):
        return True
    if any(t in texto for t in _SERVICO_FINANCAS_PESSOAIS):
        return True
    return any(re.search(rf"(?<![a-z]){re.escape(t)}(?![a-z])", texto) for t in _TERMOS_FORA_DE_PAUTA)


# --- Piso de relevância financeira, pelo ASSUNTO (PR #81) --------------
# "Certidão Única de Débitos" (serviço replicado por vários veículos) e
# "Lula desafia Flávio... sigilos bancário, telefônico e fiscal" entraram
# na edição de 19/10 - relevância nunca pela quantidade de veículos.
_TERMOS_FINANCEIROS = (
    "acao", "acoes", "bolsa", "bolsas", "ibovespa", "mercado", "mercados", "dolar", "cambio", "juros", "selic",
    "copom", "inflacao", "ipca", "igp", "pib", "fiscal", "deficit", "superavit", "divida", "tesouro", "imposto",
    "tributaria", "arrecadacao", "orcamento", "petroleo", "brent", "minerio", "commodities", "commodity", "ouro",
    "bitcoin", "cripto", "lucro", "prejuizo", "receita", "balanco", "resultado", "resultados", "dividendos",
    "dividendo", "trimestre", "investidores", "investimento", "credito", "banco central", "bancos", "fed", "economia",
    "economico", "economica", "emprego", "desemprego", "salario", "tarifa", "tarifas", "exportacao",
    "exportacoes", "importacao", "safra", "ipo", "aquisicao", "fusao", "privatizacao", "valor de mercado",
    "preco", "precos", "titulos", "debentures", "rating", "recessao", "eleicao", "eleicoes", "pesquisa",
    "regulacao", "regulamentacao", "regulador", "reguladora", "cvm", "cade", "aneel", "anatel", "anp", "ans",
    "tributo", "tributos", "tributacao", "icms", "imposto de renda", "reforma tributaria", "emprestimo",
    "emprestimos", "financiamento", "inadimplencia", "endividamento", "caged", "pnad", "producao industrial",
    "varejo", "fmi", "banco mundial", "bce", "opep", "empresa", "empresas", "companhia", "estatal", "estatais",
    "stock", "stocks", "shares", "market", "markets", "investors", "earnings", "revenue", "profit", "guidance",
    "inflation", "rates", "rate", "yields", "bond", "bonds", "treasury", "dollar", "oil", "gold", "economy",
    "economic", "recession", "gdp", "jobs", "payrolls", "tariff", "tariffs", "deal", "merger", "acquisition",
    "ipo", "bank", "banks", "central bank", "deficit", "debt", "crypto", "bitcoin", "s&p", "nasdaq", "dow",
    "wall street", "trade", "prices", "price", "sales", "layoffs", "valuation", "funding",
    "imf", "world bank", "ecb", "opec", "budget", "tax", "taxes", "credit", "loans", "lending", "regulators",
    "regulation", "antitrust", "company", "companies",
)
# Formato de serviço/tutorial: só fica com tema de impacto de mercado
# ("Saiba como fica o IR com a reforma tributária" entra; "Saiba como
# emitir a certidão" sai).
_FORMATO_SERVICO = re.compile(
    r"^(saiba|veja|entenda|confira|aprenda|descubra)\s+(como|onde|quando|quem|qual|quais)\b"
    r"|^como\s+(emitir|tirar|fazer|consultar|solicitar|pedir|baixar|acessar|renovar|agendar|cadastrar|obter"
    r"|regularizar|declarar|sacar|receber)\b"
    r"|\bpasso\s+a\s+passo\b|\btutorial\b|^how\s+to\b")
_TERMOS_IMPACTO_MERCADO = (
    "ibovespa", "bolsa", "acoes", "mercado", "mercados", "dolar", "cambio", "juros", "selic", "copom", "inflacao",
    "ipca", "pib", "fiscal", "deficit", "reforma tributaria", "lucro", "prejuizo", "balanco", "resultado",
    "resultados", "dividendos", "dividendo", "fed", "banco central", "regulacao", "cvm",
    "stocks", "markets", "earnings", "inflation", "rates", "tariffs",
)
_SEM_SENTIDO_ECONOMICO = re.compile(
    r"\bsigilos?\s+(?:(?:bancarios?|fisca(?:l|is)|telefonicos?|telematicos?)(?:\s*,\s*|\s+e\s+)?)+"
    r"|\bnotas?\s+fisca(?:l|is)\b")


def tem_relevancia_financeira(item):
    """Termo de mercado/economia, "%", ticker da B3 ou empresa acompanhada
    no título. Formato de serviço/tutorial precisa de tema de impacto."""
    titulo = item.get("titulo") or ""
    texto = _SEM_SENTIDO_ECONOMICO.sub(" ", _sem_acento(titulo).lower()).strip()
    empresa = bool(_TICKER_NO_TITULO.search(titulo)) or e_noticia_de_empresa(titulo)
    if _FORMATO_SERVICO.search(texto):
        return empresa or _tem_marcador(texto, _TERMOS_IMPACTO_MERCADO)
    return empresa or "%" in texto or _tem_marcador(texto, _TERMOS_FINANCEIROS)


def _sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFKD", str(texto or "")) if not unicodedata.combining(c))


def inicio_janela_noticias(agora):
    """06:00 (Brasília) do dia útil anterior ao da edição. Segunda-feira
    -> sexta 06:00 (cobre o fim de semana); domingo -> sexta 06:00."""
    dia = agora.date() - timedelta(days=1)
    while dia.weekday() >= 5:
        dia -= timedelta(days=1)
    return datetime.combine(dia, time(6, 0), tzinfo=TZ_SP)


def _data_item(item):
    try:
        momento = datetime.fromisoformat(str(item.get("data")))
    except (TypeError, ValueError):
        return None
    return momento if momento.tzinfo else momento.replace(tzinfo=TZ_SP)


_PERCENTUAL = re.compile(r"\d+(?:[.,]\d+)?\s?%")
_PALAVRAS_VAZIAS = {"de", "da", "do", "das", "dos", "e", "em", "com", "a", "o", "as", "os", "no", "na",
                    "nos", "nas", "por", "para", "que", "hoje", "fecha", "sobe", "cai", "alta", "queda",
                    "the", "of", "to", "in", "and", "on", "for"}


def _assinatura(titulo):
    texto = _sem_acento(titulo).lower()
    pcts = {p.replace(" ", "").replace(".", ",") for p in _PERCENTUAL.findall(texto)}
    palavras = {w for w in re.findall(r"[a-z]{4,}", texto) if w not in _PALAVRAS_VAZIAS}
    return pcts, palavras


def _mesmo_fato(a, b):
    """Duas manchetes sobre o mesmo número do mesmo assunto ('IBOVESPA
    fecha hoje com alta de 0,54%' x 'Ibovespa sobe 0,54% ...') - o
    agrupador do pipeline de notícias deixou as duas em grupos separados
    na edição de 18/10/2026. Regra estrita de propósito: mesmo percentual
    E ao menos uma palavra de conteúdo em comum."""
    pa, wa = _assinatura(a.get("titulo"))
    pb, wb = _assinatura(b.get("titulo"))
    return bool(pa & pb) and bool(wa & wb)


def filtrar_noticias(itens, agora, exigir_relevancia=False):
    """Seleção editorial do PDF (não altera o pipeline de notícias):
    descarta itens fora da janela da edição (publicados antes de 06:00 do
    dia útil anterior, ou com data no futuro), itens fora de pauta
    (loterias) e duplicatas do mesmo fato (fica o de maior importância).
    Item sem data é descartado - não dá pra afirmar que é recente."""
    inicio = inicio_janela_noticias(agora)
    limite_futuro = agora + timedelta(hours=1)
    candidatos = []
    for item in itens or []:
        momento = _data_item(item)
        if momento is None or momento < inicio or momento > limite_futuro:
            continue
        if _fora_de_pauta(item.get("titulo")):
            continue
        if exigir_relevancia and not tem_relevancia_financeira(item):
            continue
        candidatos.append(item)
    candidatos.sort(key=lambda i: i.get("importancia") or 0, reverse=True)
    escolhidos = []
    for item in candidatos:
        if any(_mesmo_fato(item, e) for e in escolhidos):
            continue
        escolhidos.append(item)
    return escolhidos


def _com_fonte_preferida(item):
    """Mesma notícia, apresentada pelo veículo confiável do grupo: título,
    veículo e link DESSE veículo (fontes[i] e titulos[i] andam juntos em
    data/news.py:_agrupar). Causa real (edição de 22/10): "veiculos" é a
    lista em ordem ALFABÉTICA, e o PDF mostrava o primeiro - "Acia
    Araçatuba" abria a capa numa notícia que o grupo também tinha de
    veículo confiável. Sem veículo confiável no grupo, nada muda."""
    fontes = item.get("fontes") or []
    titulos = item.get("titulos") or []
    if not fontes or len(titulos) != len(fontes):
        return item
    if eh_fonte_confiavel(fontes[0].get("veiculo") or ""):
        i = 0
    else:
        i = next((n for n, f in enumerate(fontes) if eh_fonte_confiavel(f.get("veiculo") or "")), None)
        if i is None:
            return item
    veiculo = fontes[i].get("veiculo")
    outros = [v for v in item.get("veiculos") or [] if v != veiculo]
    return {**item, "titulo": titulos[i] or item.get("titulo"), "veiculos": [veiculo] + outros,
            "link_exibicao": fontes[i].get("link") or item.get("link")}


def _tem_fonte_confiavel(item):
    """O grupo da notícia tem ao menos um veículo da lista de fontes
    confiáveis do projeto (data/news.py, mesmo critério do selo)."""
    veiculos = item.get("veiculos") or [item.get("veiculo")]
    return any(eh_fonte_confiavel(v) for v in veiculos if v)


def _ordem_editorial(item):
    """Fonte confiável antes, depois importância. Edição real de 22/10: a
    capa abria com uma nota da associação comercial de Araçatuba e o
    Brasil trazia "Balada In" e blogs pessoais, por importância pura."""
    return (bool(item.get("fonte_confiavel", _tem_fonte_confiavel(item))), item.get("importancia") or 0)


def _item_fato(item, pronto=None):
    """Manchete -> {titulo, link, veiculo, tag=FATO, ...} - veículo
    atribuído explicitamente (nunca um fato sem fonte visível no PDF).

    `pronto` = resultado JÁ CACHEADO do resumo desse grupo (ver
    _resumos_cacheados) - "corpo" recebe só os parágrafos do bloco RESUMO
    (separar_secoes_resumo); a LEITURA DE MERCADO (interpretação do
    modelo) fica de fora do jornal de propósito: o PDF publica fato com
    fonte, não opinião gerada. Sem resumo cacheado, corpo=[] e o renderer
    publica só a manchete com a fonte (nunca inventa texto)."""
    veiculos = item.get("veiculos") or []
    pronto = pronto or {}
    corpo = []
    if pronto.get("resumo"):
        try:
            corpo, _leitura = separar_secoes_resumo(pronto["resumo"])
        except Exception:
            corpo = []
    return {
        "titulo": str(item.get("titulo") or "").strip(),
        "link": str(item.get("link_exibicao") or item.get("link") or "").strip() or None,
        "veiculo": veiculos[0] if veiculos else None,
        "fonte_confiavel": _tem_fonte_confiavel(item),
        "tag": TAG_FATO,
        "importancia": item.get("importancia") or 0,
        "data": item.get("data"),
        "tickers": list(item.get("tickers") or []),
        "corpo": corpo,
        "imagem": pronto.get("imagem"),
        "link_original": pronto.get("link_original"),
    }


def _resumos_cacheados(itens):
    """{link_do_grupo: resultado} dos resumos JÁ cacheados - uma única
    leitura em lote (obter_resumos_prontos nunca gera resumo nem chama IA).
    Falha de leitura -> {} (a edição sai só com manchetes, nunca quebra)."""
    grupos = [{"titulo": i.get("titulo"), "fontes": i.get("fontes") or [], "link": i.get("link")}
              for i in itens if i.get("link")]
    if not grupos:
        return {}
    try:
        return obter_resumos_prontos(grupos) or {}
    except Exception:
        return {}


# Geração própria do job (camada 3 de _resumos_para_edicao): limite de
# tempo e de quantidade - o job inteiro tem timeout de 12 min no workflow
# e a cota do Groq é compartilhada com o app e o research.
_ORCAMENTO_GERAR_RESUMOS_S = 150
_MAX_RESUMOS_GERADOS_EDICAO = 12


def _com_texto(resultado):
    return bool((resultado or {}).get("resumo"))


def _mesclar(atual, novo):
    """Resultado com texto, preservando a foto já validada do registro
    atual quando o novo não traz uma."""
    mesclado = dict(novo)
    if not mesclado.get("imagem") and (atual or {}).get("imagem"):
        mesclado["imagem"] = atual["imagem"]
        mesclado["imagem_status"] = atual.get("imagem_status")
    return mesclado


def _resumos_para_edicao(itens, agora):
    """Texto das matérias da edição em 3 camadas, sempre a partir do
    texto-fonte (nunca inventa):

    1. chave exata do grupo (_resumos_cacheados);
    2. resumo concluído cuja URL principal é uma das fontes do grupo,
       gerado dentro da janela da edição (ia_cache.obter_resumos_news_por_link) -
       a chave exata muda quando o grupo ganha/perde uma fonte entre a
       coleta e o envio;
    3. com GROQ_API_KEY disponível, gera o que ainda faltar, por ordem de
       importância, com orçamento de tempo/quantidade (mesma
       obter_resumo_grupo e mesmo cache do app).

    Achado real (21/10/2026, run 39630028404): "brasil=8 (0 com texto);
    empresas=2 (0 com texto); exterior=8 (0 com texto)" - a edição saiu só
    com manchetes. Retorna (prontos, stats) - stats vai pro log da edição."""
    stats = {"exata": 0, "por_url": 0, "gerados": 0, "sem_texto": 0, "sem_ia": None,
             "orcamento_esgotado": False}
    prontos = dict(_resumos_cacheados(itens))
    com_link = [i for i in itens if i.get("link")]
    stats["exata"] = sum(1 for i in com_link if _com_texto(prontos.get(i["link"])))

    faltando = [i for i in com_link if not _com_texto(prontos.get(i["link"]))]
    fontes_por_item = {}
    for item in faltando:
        try:
            fontes_por_item[item["link"]] = ordenar_fontes_para_resumo(item.get("fontes") or [])
        except Exception:
            fontes_por_item[item["link"]] = ()
    if faltando:
        desde = inicio_janela_noticias(agora).astimezone(timezone.utc).isoformat()
        links = [link for fontes in fontes_por_item.values() for _, link in fontes]
        try:
            por_url = obter_resumos_news_por_link(links, desde) or {}
        except Exception:
            por_url = {}
        for item in faltando:
            achado = next((por_url[l] for _, l in fontes_por_item[item["link"]] if l in por_url), None)
            if achado:
                prontos[item["link"]] = _mesclar(prontos.get(item["link"]), achado)
                stats["por_url"] += 1

    faltando = [i for i in faltando if not _com_texto(prontos.get(i["link"]))]
    if faltando:
        api_key, _modelo = config.obter_credenciais_groq()
        if not api_key:
            stats["sem_ia"] = "GROQ_API_KEY ausente"
        else:
            limite = monotonic() + _ORCAMENTO_GERAR_RESUMOS_S
            ordem = sorted(faltando, key=lambda i: i.get("importancia") or 0, reverse=True)
            for item in ordem[:_MAX_RESUMOS_GERADOS_EDICAO]:
                if monotonic() > limite:
                    stats["orcamento_esgotado"] = True
                    break
                fontes = fontes_por_item.get(item["link"]) or ()
                if not fontes:
                    continue
                try:
                    titulos = tuple(item.get("titulos") or [item.get("titulo") or ""])
                    resultado = obter_resumo_grupo(item.get("titulo") or "", fontes, titulos)
                except Exception:
                    continue
                if _com_texto(resultado):
                    prontos[item["link"]] = _mesclar(prontos.get(item["link"]), resultado)
                    stats["gerados"] += 1
    stats["sem_texto"] = sum(1 for i in com_link if not _com_texto(prontos.get(i["link"])))
    return prontos, stats


def selecionar_manchete(fatos, n_chamadas=5):
    """(manchete, chamadas) da capa - a manchete é a matéria de MAIOR
    importância editorial (data/news.py:_calcular_importancia: veículos,
    recência, termos de mercado) entre as que têm texto publicável;
    nunca a que tem mais texto ou foto. Sem nenhuma matéria com texto, a
    de maior importância vira manchete só com título. Sem nenhuma
    notícia -> (None, []): a capa não inventa manchete."""
    ordenados = sorted(fatos, key=_ordem_editorial, reverse=True)
    if not ordenados:
        return None, []
    com_texto = [f for f in ordenados if f.get("corpo")]
    manchete = com_texto[0] if com_texto else ordenados[0]
    chamadas = [f for f in ordenados if f is not manchete][:n_chamadas]
    return manchete, chamadas


def _linha_evento(evento):
    status = evento.get("status")
    rotulo_status = STATUS_LABEL.get(status, status or "status desconhecido")
    nota_status = _NOTA_STATUS_EVENTO.get(status, "nível de confiabilidade da data não identificado.")
    empresa = evento.get("empresa") or evento.get("ticker") or "Empresa não identificada"
    return {
        "empresa": empresa,
        "ticker": evento.get("ticker") or "?",
        "tipo_evento": evento.get("tipo_evento") or "EVENTO",
        "data": evento.get("data"),
        "periodo": evento.get("periodo") or "",
        "horario": evento.get("horario") or "sem horário divulgado",
        "status_rotulo": rotulo_status,
        "status_nota": nota_status,
        "tag": TAG_ACOMPANHAR,
    }


_DIAS_AGENDA_PROXIMOS = 7


def _agenda_proximos(agora):
    """Resultados dos próximos dias com data CONFIRMADA (RI/CVM) ou
    ESTIMADA (notícia confiável) - nunca o prazo regulatório da CVM, que
    não é data anunciada. None se o calendário falhar."""
    try:
        tickers = list(config.IBOVESPA_SETORES.keys())
        eventos = calcular_calendario_cacheado(tickers, hoje=agora.date())
    except Exception:
        return None
    hoje = agora.date()
    limite = hoje + timedelta(days=_DIAS_AGENDA_PROXIMOS)
    proximos = [e for e in eventos if isinstance(e.get("data"), date) and hoje < e["data"] <= limite
                and e.get("status") in ("CONFIRMADO", "ESTIMADO")]
    proximos.sort(key=lambda e: (e["data"], e.get("ticker") or ""))
    return [_linha_evento(e) for e in proximos]


def _agenda_hoje(agora):
    try:
        tickers = list(config.IBOVESPA_SETORES.keys())
        eventos = calcular_calendario_cacheado(tickers, hoje=agora.date())
        eventos_hoje = [e for e in eventos if e.get("data") == agora.date()]
        eventos_hoje.sort(key=lambda e: (e.get("horario") or "99:99", e.get("ticker") or ""))
        return [_linha_evento(e) for e in eventos_hoje]
    except Exception:
        return None


def _noticias_do_setor(setor):
    """Notícias candidatas de um setor: uma busca dedicada no Google News
    com a consulta do catálogo (últimos 3 dias) mais o ranking geral do
    Brasil (obter_top_mercado, já cacheado). A busca dedicada usa as
    funções de leitura do coletor (data/news.py: _buscar_feed_de_url e
    _processar_pool - mesmo parse, agrupamento e data), sem alterá-lo: é
    uma requisição por setor, contra ~10 de obter_top_mercado(setor), que
    recoleta o pool inteiro a cada chamada. None só se as duas falharem."""
    from urllib.parse import quote

    from data import news as coletor
    from data.radar_setorial import CATALOGO

    url = coletor._RSS_URL.format(termo=quote(f"{CATALOGO[setor]['consulta']} when:3d"))
    feed = coletor._buscar_feed_de_url(url)
    dedicadas = [] if feed is None else coletor._processar_pool(
        {e.get("link"): (e, None) for e in feed}, "TODOS", "BR")
    gerais = obter_top_mercado()
    if feed is None and gerais is None:
        return None
    return dedicadas + list(gerais or [])


def _radar_setorial(agora):
    """Radar setorial (data/radar_setorial.py) com as notícias do coletor
    filtrado por setor (mesma função da aba TOP MERCADO do app) e as
    mesmas regras editoriais desta edição: janela, fora de pauta,
    duplicata. Falha geral -> None (a seção diz que não saiu)."""
    try:
        return montar_radar(
            agora, buscar=_noticias_do_setor, inicio=inicio_janela_noticias(agora),
            confiavel=eh_fonte_confiavel, mesmo_fato=_mesmo_fato, fora_de_pauta=_fora_de_pauta,
        )
    except Exception as exc:
        print(f"[morning_call] radar setorial indisponível: {exc!r}")
        return None


def _cards_earnings_hoje(agora):
    """Cards do Earnings Reviewer (CVM - receita/lucro/variação, nunca
    número inventado) pra editoria "Empresas e setores" do PDF - mesma
    fonte/escopo ("hoje", não 24-48h) do e-mail (ver
    jobs/morning_call.py:_bullets_earnings_hoje e
    data/earnings/editorial.py:notas_earnings_do_dia, que documenta a
    decisão de escopo). Convertidos pro MESMO formato de card que
    jobs/morning_call_pdf.py já renderiza (ver _item_fato acima) - tag
    FATO (é fato, não notícia de terceiro, mas o mesmo princípio de
    "publica fato com fonte" se aplica), fonte_confiavel=True (CVM é
    fonte oficial). `corpo` é só o resumo factual (nunca a
    [INTERPRETAÇÃO] do reviewer.py - mesmo princípio de "jornal publica
    fato, não opinião gerada" já documentado em _item_fato).

    Decisão de escopo CONSERVADORA: estes cards entram só em
    edicao["empresas"]["cards"] - nunca em todos_fatos/capa/radar/market
    makers (ver montar_edicao) - earnings não compete por manchete de
    capa nesta integração; isso fica para uma decisão editorial futura,
    não implementada aqui.

    "data" é sempre None (não um date puro): a CVM não informa horário
    de publicação, só a data - ver comentário no campo "data" abaixo.

    LIMITAÇÃO CONHECIDA: "earnings antes de notícias" é garantido pela
    ORDEM DE INSERÇÃO desta lista (+ noticias_empresas em montar_edicao)
    só no E-MAIL. No PDF, jobs/morning_call_pdf.py:_editoria reordena
    por (fonte_confiavel, importancia) e ignora ordem de inserção - ver
    o comentário completo em _IMPORTANCIA_EARNINGS_CVM acima sobre por
    que não dá pra garantir isso só subindo esse número.

    [] sem nenhum earnings hoje (caso normal) - nunca quebra a edição."""
    try:
        notas = notas_earnings_do_dia(list(config.IBOVESPA_SETORES.keys()), agora.date())
    except Exception as exc:
        print(f"[morning_call_editorial] earnings do dia indisponíveis: {type(exc).__name__}: {exc}")
        return []
    return [
        {
            "titulo": chamada["titulo"],
            "link": chamada.get("link"),
            "veiculo": chamada.get("fonte_nome") or "CVM",
            "fonte_confiavel": True,
            "tag": TAG_FATO,
            "importancia": _IMPORTANCIA_EARNINGS_CVM,
            # None, nunca agora.date(): a CVM não informa horário de
            # publicação do resultado, só a data do fato. Um date puro
            # virava datetime.fromisoformat(...) = meia-noite dentro de
            # jobs/morning_call_pdf.py:_momento_publicacao, que então
            # imprimia "0h00" ao lado do veículo CVM no PDF - um horário
            # FABRICADO que não existe no dado real (achado de revisão
            # independente da PR #398, 2026-12-03). _momento_publicacao
            # já trata None/vazio como "" (sem bloco de horário), então
            # isto resolve sem card perder a informação real que tem: a
            # data (via título/resumo) e o veículo CVM continuam visíveis.
            "data": None,
            "tickers": [chamada["ticker"]],
            "corpo": [chamada["resumo"]],
            "imagem": None,
            "link_original": None,
        }
        for chamada in montar_chamadas_editoriais(notas)
    ]


def montar_edicao(agora=None):
    """Monta a edição completa do Morning Call em PDF - um dict puro
    (capa/brasil/exterior/empresas/fontes/limitações), sem nenhuma
    dependência de ReportLab/Pillow. Cada seção degrada graciosamente
    (lista vazia/None + motivo) em vez de lançar exceção - mesmo espírito
    de jobs/morning_call.py: falha de UMA fonte nunca derruba a edição
    inteira nem é omitida em silêncio."""
    agora = agora or datetime.now(TZ_SP)

    ibov = _indicador("Ibovespa", "^BVSP")
    dolar = _indicador("Dólar (USD/BRL)", "USDBRL=X")
    sp500 = _indicador("S&P 500 futuro", "ES=F")
    nasdaq = _indicador("Nasdaq futuro", "NQ=F")
    ouro = _indicador("Ouro", "GC=F")
    petroleo = _indicador("Petróleo Brent", "BZ=F")

    # Uma única coleta de notícias - as 3 seções e a capa precisam ver
    # EXATAMENTE o mesmo conjunto de itens.
    erros_noticias, brasil_bruto, empresas_bruto, exterior_bruto = _coletar_noticias()
    # filtro editorial (janela, fora de pauta, duplicatas) no pool Brasil
    # inteiro antes de separar Brasil/Empresas, pra dedupe valer entre as duas
    br_ok = {id(i) for i in filtrar_noticias((brasil_bruto or []) + (empresas_bruto or []), agora,
                                             exigir_relevancia=True)}
    brasil_bruto = [i for i in brasil_bruto or [] if id(i) in br_ok]
    empresas_bruto = [i for i in empresas_bruto or [] if id(i) in br_ok]
    exterior_bruto = filtrar_noticias(exterior_bruto or [], agora, exigir_relevancia=True)
    erro_br = erros_noticias.get("BR")
    erro_int = erros_noticias.get("INT")
    # Limite de extensão da edição (o PDF cresce com o conteúdo, mas não
    # sem limite): as N mais importantes de cada editoria.
    def _top(itens, limite):
        return sorted(itens, key=_ordem_editorial, reverse=True)[:limite]

    brasil_sel = [_com_fonte_preferida(i) for i in _top(brasil_bruto, 8)]
    exterior_sel = [_com_fonte_preferida(i) for i in _top(exterior_bruto, 8)]
    empresas_sel = [_com_fonte_preferida(i) for i in _top(empresas_bruto, 6)]
    selecionadas = brasil_sel + exterior_sel + empresas_sel
    prontos, texto_stats = _resumos_para_edicao(selecionadas, agora)
    # As sínteses cacheadas já são geradas em português; traduzimos em uma
    # única chamada as manchetes internacionais em inglês, inclusive quando
    # a fonte está em paywall e só há título + link. Se a IA falhar, mantém
    # o original e o link clicável — nunca inventa uma tradução.
    try:
        titulos_pt = traduzir_manchetes_pdf(selecionadas) or {}
    except Exception:
        titulos_pt = {}

    def _fatos(itens):
        fatos = []
        for item in itens:
            titulo_original = str(item.get("titulo") or "").strip()
            traduzido = titulos_pt.get(item.get("link"))
            item_pdf = {**item, "titulo": traduzido or titulo_original}
            fato = _item_fato(item_pdf, prontos.get(item.get("link")))
            if traduzido:
                fato["titulo_original"] = titulo_original
            elif parece_ingles(titulo_original):
                # o PDF avisa que a manchete ficou no idioma original
                fato["sem_traducao"] = True
            fatos.append(fato)
        return fatos

    noticias_brasil = _fatos(brasil_sel)
    noticias_exterior_fatos = _fatos(exterior_sel)
    noticias_empresas = _fatos(empresas_sel)

    # Tradução de segurança para resumos antigos que tenham ficado em inglês
    # no cache. O texto original só é substituído quando há tradução válida.
    por_link = {f.get("link"): f for f in noticias_brasil + noticias_exterior_fatos + noticias_empresas}
    paragrafos = [
        {"link": fato["link"], "indice": idx, "texto": paragrafo}
        for fato in por_link.values() if fato.get("link")
        for idx, paragrafo in enumerate(fato.get("corpo") or [])
    ]
    try:
        paragrafos_pt = traduzir_paragrafos_pdf(paragrafos) or {}
    except Exception:
        paragrafos_pt = {}
    for fato in por_link.values():
        link = fato.get("link")
        if not link:
            continue
        fato["corpo"] = [
            paragrafos_pt.get((link, idx), paragrafo)
            for idx, paragrafo in enumerate(fato.get("corpo") or [])
        ]
    todos_fatos = noticias_brasil + noticias_empresas + noticias_exterior_fatos
    manchete, chamadas = selecionar_manchete(todos_fatos)

    # MARKET MAKERS (data/market_makers.py): catalisador/mudança de
    # tese/risco pros ativos que a PRÓPRIA edição já está citando hoje
    # (brasil + empresas) - nenhuma consulta nova de notícia, só
    # contextualiza o que o Morning Call já selecionou. Fonte
    # indisponível -> seção degrada (ver data/market_makers.py), nunca
    # derruba o resto da edição.
    tickers_do_dia = tickers_mencionados(brasil_sel + empresas_sel)
    try:
        mm = inteligencia_mercado(tickers_do_dia) if tickers_do_dia else None
    except Exception as exc:
        print(f"[morning_call] inteligência de mercado (Market Makers) indisponível: {exc!r}")
        mm = None

    edicao = {
        "agora": agora,
        "capa": {
            "indicadores": [ibov, dolar],
            "destaques": sorted(todos_fatos, key=_ordem_editorial, reverse=True)[:3],
            "manchete": manchete,
            "chamadas": chamadas,
        },
        "brasil": {
            "indicadores": [ibov, dolar] + _macro_rows(agora),
            "historico_ibov": _serie_fechamento("^BVSP", "1M"),
            "noticias": noticias_brasil or None,
            "noticias_erro": erro_br,
        },
        "exterior": {
            "indicadores": [sp500, nasdaq, ouro, petroleo],
            "historico_petroleo": _serie_fechamento("BZ=F", "1M"),
            "noticias": noticias_exterior_fatos or None,
            "noticias_erro": erro_int,
        },
        "empresas": {
            # Earnings (CVM) primeiro - fato primário já calculado pelo
            # Earnings Reviewer, independente da coleta de notícias (ver
            # _cards_earnings_hoje); não entra em todos_fatos/capa (escopo
            # conservador documentado lá).
            "cards": _cards_earnings_hoje(agora) + noticias_empresas,
            "agenda": _agenda_hoje(agora),
            "agenda_proximos": _agenda_proximos(agora),
            "noticias_erro": erro_br,
        },
        "radar": _radar_setorial(agora),
        "market_makers": mm,
        "mercados_nota": nota_sessao([ibov, dolar, sp500, nasdaq, ouro, petroleo], agora),
        "janela_noticias": inicio_janela_noticias(agora),
        "limitacoes": LIMITACOES_PADRAO,
        "texto_stats": texto_stats,
        "fontes": FONTES_PADRAO,
    }
    return edicao

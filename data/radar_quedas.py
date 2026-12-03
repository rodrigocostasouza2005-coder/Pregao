# -*- coding: utf-8 -*-
"""Radar persistente de quedas em carteiras recomendadas.

Fontes estruturadas habilitadas: Itaú Investimentos (Top 5), Genial Analisa
e Safra Corretora. Itaú Investimentos não é rotulado como Itaú BBA Research:
são produtos editoriais distintos. Cada casa é tratada de forma INDEPENDENTE
em processar_monitoramento(): uma fonte bloqueada nunca invalida nem
desativa as recomendações vigentes de outra fonte que respondeu
normalmente. Outras casas só entram quando houver coletor de carteiras
públicas acessível e dados de validade confiáveis.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import streamlit as st

from data.mercado import obter_cotacoes_lote
from data.prices import obter_data_ultimo_pregao
from data.research.genial_carteiras import coletar_carteiras as _coletar_genial
from data.research.itau_carteiras import coletar_carteiras as _coletar_itau
from data.research.safra_carteiras import coletar_carteiras as _coletar_safra
from data.research.safra_carteiras import motivo_ultima_falha as _motivo_falha_safra
from data.supabase_client import obter_cliente

TZ_SP = ZoneInfo("America/Sao_Paulo")
LIMIAR_VARIACAO = -4.0
# Carteiras aqui sao produtos MENSAIS (Genial/Safra) - uma linha "vigente"
# cuja ultima confirmacao real (verificado_em) passou desse limite quer
# dizer que a fonte ficou fora do ar por tempo demais pra continuar
# confiando nela como "carteira atual" (ver listar_carteiras). Folga de
# ~10 dias alem do ciclo mensal de 30/31 dias pra nao expirar por um
# fim de semana prolongado ou alguns dias de bloqueio pontual da fonte.
IDADE_MAXIMA_CARTEIRA_DIAS = 40
# Limite BEM mais curto que IDADE_MAXIMA_CARTEIRA_DIAS - so' pra rotular
# "atualizada" vs "desatualizada" na UI (ver resumo_fontes_vigentes). O
# cron roda a cada 15min em dia de pregao (.github/workflows/radar-
# morning-call.yml) e salvar_carteiras() bate verificado_em em TODA
# confirmacao bem-sucedida, mesmo sem mudanca de composicao - uma casa
# saudavel nunca deveria ficar mais que um fim de semana (~65h entre a
# ultima execucao de sexta e a primeira de segunda) sem confirmar. 72h
# cobre um fim de semana normal + folga, sem marcar falso-desatualizada
# toda segunda de manha antes do primeiro cron do dia.
IDADE_FRESCA_HORAS = 72
CASA_GENIAL = "Genial Analisa"
CASA_SAFRA = "Safra Corretora"
CASA_ITAU = "Itaú Investimentos"
# Casas com coletor de carteira configurado (ordem de exibicao na UI). Uma
# casa daqui sem carteira vigente aparece como INDISPONIVEL - nunca some
# da tela, pra cobertura parcial nao parecer cobertura completa.
CASAS_MONITORADAS = (CASA_ITAU, CASA_SAFRA, CASA_GENIAL)
# So' pra UI destacar "chegando perto do gatilho" - nao gera alerta nem
# e-mail (a regra de alerta continua LIMIAR_VARIACAO, estrita).
LIMIAR_ATENCAO = -2.5

# Getter de "causa real da ultima falha" por casa (achado real, auditoria
# SAUDE DOS DADOS 2026-11-18: "Safra Corretora (carteiras)" ficou "fonte
# indisponivel" 20 dias seguidos - QUALQUER falha (robots.txt, rede, HTTP
# != 200, PDF do mes nao publicado, parsing rejeitado, excecao nao
# prevista) colapsava pro mesmo texto generico em processar_monitoramento
# abaixo, e a causa real so' ia pro print() de log, nunca pro campo `erro`
# persistido via registrar_tentativa - ver data/research/safra_carteiras.
# py:motivo_ultima_falha). So' a Safra tem um getter aqui de proposito
# (escopo desta correcao e' so' o coletor que ficou 20 dias quebrado sem
# diagnostico - Genial/Itau continuam com o status generico de antes,
# nenhum comportamento delas muda); outra casa pode ganhar o mesmo getter
# no futuro, sem precisar mudar a logica abaixo, so' adicionar a entrada.
_MOTIVO_FALHA_POR_CASA = {
    CASA_SAFRA: _motivo_falha_safra,
}


def calcular_queda(preco_atual, fechamento_anterior):
    """Retorna variação percentual válida; None para valores inválidos."""
    try:
        atual, anterior = float(preco_atual), float(fechamento_anterior)
    except (TypeError, ValueError):
        return None
    if atual <= 0 or anterior <= 0:
        return None
    variacao = round((atual / anterior - 1) * 100, 8)
    return variacao if variacao == variacao and abs(variacao) != float("inf") else None


def deve_alertar(variacao_pct):
    """Regra estrita: -4,00% não alerta; -4,01% alerta."""
    try:
        return float(variacao_pct) < LIMIAR_VARIACAO
    except (TypeError, ValueError):
        return False


def normalizar_ticker(valor):
    ticker = str(valor or "").strip().upper()
    return ticker if ticker and len(ticker) <= 12 else ""


def coletar_carteiras_genial():
    """Coleta somente carteiras mensais oficiais e validadas da Genial."""
    return _coletar_genial()


def coletar_carteiras_safra():
    """Coleta a carteira mensal pública "Top 10 Ações" da Safra Corretora."""
    return _coletar_safra()


def coletar_carteiras_itau():
    """Coleta a carteira pública Top 5 do Itaú Investimentos."""
    return _coletar_itau()


def salvar_carteiras(casa, itens):
    """Upsert ESCOPADO a uma única casa - uma falha ou ausência de outra
    casa nunca desativa as recomendações vigentes desta (ver
    processar_monitoramento, que chama isto por fonte).

    Correção real (auditoria SAÚDE DOS DADOS 2026-10-26: Safra obteve 10
    recomendações, gravação reportada como falha, zero registros novos no
    Radar): a versão anterior fazia 1 upsert + 1 update "desativa tudo da
    casa" + N updates sequenciais (1 por ticker/carteira) só pra reativar
    o que a própria coleta tinha confirmado - qualquer exceção nesse
    último loop (rede, timeout) abortava a função DEPOIS que o upsert já
    tinha gravado os dados, deixando-os persistidos mas com vigente=False
    (invisíveis em listar_carteiras, que filtra vigente=True) e reportando
    "falha ao persistir" mesmo com os 10 registros no banco. Agora o
    upsert já grava vigente=True e verificado_em=agora pra cada item
    confirmado NUM ÚNICO comando (idempotente - mesma chave, mesmo
    on_conflict de antes); a desativação do que ficou de fora usa esse
    MESMO timestamp como corte (verificado_em < agora), sem precisar
    reconstruir chave composta nem depender de N chamadas que podem falhar
    no meio. Se só a etapa de desativação falhar, os dados novos e válidos
    já estão persistidos e vigentes - não é razão para reportar a coleta
    como perdida (ver segundo try/except abaixo).

    Dedup por (ticker, carteira) antes do upsert: um lote com a MESMA
    chave de conflito repetida 2x faz o Postgres rejeitar o INSERT inteiro
    ("ON CONFLICT DO UPDATE command cannot affect row a second time"),
    mesmo que as outras linhas do lote sejam válidas - risco real se a
    mesma composição aparecer 2x na fonte (ex: tabela repetida em mais de
    1 página do PDF da Safra). Mantém a ÚLTIMA ocorrência: sem informação
    adicional pra preferir uma sobre a outra.

    Retorna (persistiu: bool, erro: str | None, aviso_desativacao: str | None):
    `erro` é o texto REAL da exceção do UPSERT (quando houver), não um
    rótulo genérico, pra quem registra a tentativa (jobs/radar_quedas.py)
    e o painel SAÚDE DOS DADOS conseguirem mostrar a causa raiz de verdade
    (tabela, permissão, conflito de chave, conexão) em vez de só "falha ao
    persistir".

    `aviso_desativacao` (achado real, revisão independente 2026-10-27):
    antes, uma falha SÓ na etapa de desativação (ver try/except abaixo)
    virava `return True, None` silencioso - os itens novos e válidos estão
    persistidos de verdade, mas qualquer recomendação que SAIU da carteira
    deste mês (ex: trocada por outra) continuaria `vigente=True` pra
    sempre se essa desativação seguir falhando, sem NENHUM sinal no painel
    (a tentativa aparecia como sucesso pleno). Agora `persistiu=True` com
    `aviso_desativacao` preenchido deixa quem chama (processar_monitoramento)
    reportar isso como execução PARCIAL, nunca como sucesso silencioso nem
    como falha de persistência (os dados novos estão corretos - só a
    limpeza do que ficou de fora que não foi confirmada)."""
    cliente = obter_cliente()
    if cliente is None:
        return False, "Supabase indisponível (sem cliente).", None
    if not itens:
        return True, None, None

    agora = datetime.now(timezone.utc).isoformat()
    por_chave = {}
    for item in itens:
        por_chave[(item["ticker"], item["carteira"])] = {
            **item, "casa": casa, "vigente": True,
            "verificado_em": agora, "status_coleta": "COLETADO",
        }
    itens_confirmados = list(por_chave.values())

    try:
        cliente.table("radar_carteiras_recomendadas").upsert(
            itens_confirmados, on_conflict="casa,ticker,carteira"
        ).execute()
    except Exception as exc:
        erro = f"upsert de {len(itens_confirmados)} recomendação(ões): {exc!r}"
        print(f"[radar_quedas] falha ao persistir carteiras ({casa}): {erro}")
        return False, erro, None

    try:
        cliente.table("radar_carteiras_recomendadas").update(
            {"vigente": False}
        ).eq("casa", casa).lt("verificado_em", agora).execute()
    except Exception as exc:
        aviso = f"desativação de recomendações antigas falhou: {exc!r}"
        print(f"[radar_quedas] carteiras ({casa}) persistidas, mas {aviso}")
        return True, None, aviso
    return True, None, None


def _carteira_expirada(linha, agora=None):
    """True se `verificado_em` da linha passou de IDADE_MAXIMA_CARTEIRA_DIAS
    - a fonte confirmou essa recomendação pela última vez há tempo demais
    pra continuar tratando como carteira atual (ver constante acima).
    Campo ausente/malformado -> False (fail open, mesmo espírito do resto
    do projeto: nunca trava por um dado opcional malformado)."""
    agora = agora or datetime.now(timezone.utc)
    verificado = linha.get("verificado_em")
    if not verificado:
        return False
    try:
        quando = datetime.fromisoformat(str(verificado).replace("Z", "+00:00"))
        return (agora - quando) > timedelta(days=IDADE_MAXIMA_CARTEIRA_DIAS)
    except (ValueError, TypeError):
        # TypeError (achado varredura 2026-10-27): verificado_em sem
        # timezone faz a subtracao acima levantar "can't subtract
        # offset-naive and offset-aware datetimes" - antes ficava fora
        # do try/except e propagava pra fora de listar_carteiras() (list
        # comprehension chamando isto por linha), derrubando a listagem
        # INTEIRA por 1 linha malformada. Mesmo fail-open do ValueError.
        return False


@st.cache_data(ttl=60, show_spinner=False)
def listar_carteiras():
    """Recomendações vigentes (todas as casas), excluindo as EXPIRADAS
    (ver _carteira_expirada) - uma carteira mensal cuja fonte parou de
    confirmar há tempo demais não é apresentada como atual, mesmo que a
    flag `vigente` no banco ainda esteja True (ela só vira False quando a
    PRÓPRIA fonte confirma uma mudança - ver salvar_carteiras).

    @st.cache_data ttl=60 (auditoria de performance, missão noturna
    2026-11-12, Agente A): SEM cache, cada render de RADAR › Carteiras
    Recomendadas disparava 3 round-trips idênticos ao Supabase na MESMA
    execução do script (_bloco_cobertura -> resumo_fontes_vigentes ->
    listar_carteiras; _bloco_carteiras_detalhadas chamando listar_carteiras
    de novo DIRETO; e resumo_fontes_vigentes de novo, que chama
    listar_carteiras uma 3ª vez) - e de novo em TODO rerun do fragment
    (@st.fragment), inclusive ao só digitar num filtro. Mesmo TTL já usado
    por alertas_periodo/painel_monitorados neste mesmo módulo (dado que já
    tolera até 60s de atraso nessas duas funções); nenhum chamador depende
    de leitura imediatamente após escrita (salvar_carteiras roda só no job
    agendado, nunca na mesma request que lê)."""
    cliente = obter_cliente()
    if cliente is None:
        return None
    try:
        resp = (cliente.table("radar_carteiras_recomendadas").select("*")
                .eq("vigente", True).order("casa").execute())
        linhas = resp.data or []
    except Exception as exc:
        print(f"[radar_quedas] falha ao ler carteiras: {exc!r}")
        return None
    agora = datetime.now(timezone.utc)
    return [linha for linha in linhas if not _carteira_expirada(linha, agora)]


def avaliar_ticker(ticker, cotacao, recomendacoes, agora=None):
    """Gera um evento candidato se preço e fechamento anterior forem válidos."""
    agora = agora or datetime.now(TZ_SP)
    if not isinstance(cotacao, dict) or cotacao.get("erro"):
        return None
    preco = cotacao.get("preco")
    anterior = cotacao.get("fechamento_anterior")
    if anterior is None:
        # O provedor existente expõe previousClose internamente, mas o retorno
        # padrão não o publica. Não substituímos por preço estimado.
        return None
    variacao = calcular_queda(preco, anterior)
    if variacao is None or not deve_alertar(variacao):
        return None
    relacionados = [r for r in recomendacoes if normalizar_ticker(r.get("ticker")) == ticker]
    if not relacionados:
        return None
    # "pregao" = data da ultima negociacao segundo o provedor (ver
    # processar_monitoramento/obter_data_ultimo_pregao), nao a data do
    # relogio: num feriado em dia util o Yahoo devolve a cotacao do pregao
    # anterior, e usar a data de hoje criava um evento "novo" duplicado.
    pregao = cotacao.get("pregao") or agora.date()
    return {
        "ticker": ticker, "empresa": next((r.get("empresa") for r in relacionados if r.get("empresa")), ""),
        "preco_atual": float(preco), "fechamento_anterior": float(anterior),
        "variacao_pct": variacao, "cotacao_em": cotacao.get("cotacao_em") or agora.isoformat(),
        "tipo_cotacao": cotacao.get("tipo_cotacao") or "ATRASADA/PROVEDOR GRATUITO",
        "pregao": pregao.isoformat(),
        "casas": sorted({r.get("casa", "") for r in relacionados if r.get("casa")}),
        "carteiras": sorted({r.get("carteira", "") for r in relacionados if r.get("carteira")}),
        "fontes": sorted({r.get("fonte_url", "") for r in relacionados if r.get("fonte_url")}),
        "status": "PENDENTE_ENVIO",
    }


def _mesma_cotacao(anterior, alerta, tolerancia=1e-6):
    """True se preco_atual/fechamento_anterior do alerta novo baterem com o
    ULTIMO alerta persistido desse ticker (qualquer pregao). O calendario
    de pregoes da B3 nao esta' modelado aqui (cron roda todo dia util,
    sem excluir feriado) - num feriado o yfinance devolve a MESMA cotacao
    do ultimo pregao real (sem negocio novo), e o pregao calculado (data
    de hoje) muda mesmo sem evento de mercado novo. Sem esta checagem,
    isso duplicaria o e-mail do mesmo evento de queda sob uma chave
    (ticker, pregao) nova."""
    try:
        return (
            abs(float(anterior.get("preco_atual")) - float(alerta.get("preco_atual"))) < tolerancia
            and abs(float(anterior.get("fechamento_anterior")) - float(alerta.get("fechamento_anterior"))) < tolerancia
        )
    except (TypeError, ValueError):
        return False


def registrar_alerta(alerta):
    """Idempotência no banco por ticker + pregão; não duplica entre carteiras.

    Tambem nao duplica quando a cotacao do pregao novo e' IDENTICA ao
    ultimo alerta ja' persistido desse ticker (ver _mesma_cotacao) - sinal
    de que nao houve negociacao nova (feriado em dia util, por exemplo),
    nao um evento de queda novo."""
    cliente = obter_cliente()
    if cliente is None:
        return False, None
    try:
        existente = (cliente.table("radar_alertas_queda").select("id")
                     .eq("ticker", alerta["ticker"]).eq("pregao", alerta["pregao"])
                     .limit(1).execute())
        if existente.data:
            return True, None
        ultimo = (cliente.table("radar_alertas_queda").select("preco_atual,fechamento_anterior")
                  .eq("ticker", alerta["ticker"]).order("pregao", desc=True).limit(1).execute())
        if ultimo.data and _mesma_cotacao(ultimo.data[0], alerta):
            print(
                f"[radar_quedas] cotação de {alerta['ticker']} idêntica ao último alerta "
                f"já registrado (pregão {alerta['pregao']}); sem negociação nova detectada "
                "(provável feriado) - não duplica envio"
            )
            return True, None
        resp = cliente.table("radar_alertas_queda").insert(alerta).execute()
        return bool(resp.data), (resp.data[0].get("id") if resp.data else None)
    except Exception as exc:
        print(f"[radar_quedas] falha ao registrar alerta: {exc!r}")
        return False, None


def processar_monitoramento():
    """Atualiza cada fonte de carteira de forma INDEPENDENTE e avalia as
    recomendações vigentes resultantes. Envio fica no worker.

    coleta_ok=True se PELO MENOS UMA fonte persistiu uma composição
    válida nesta execução (ver `status_fontes` no retorno pro detalhe por
    casa) - uma fonte bloqueada/vazia/com falha de persistência NUNCA
    impede a avaliação das recomendações de outra fonte que respondeu
    normalmente, nem desativa as recomendações vigentes da própria fonte
    que falhou agora (permanecem vigentes até ELA MESMA confirmar uma
    mudança real numa execução futura - mesmo motivo de salvar_carteiras
    só desativar/reativar pela própria casa). Só retorna coleta_ok=False
    (monitoramento totalmente suspenso) quando TODAS as fontes
    configuradas falharem/forem rejeitadas nesta execução."""
    status_fontes = {}
    pelo_menos_uma_ok = False
    for casa, coletor in ((CASA_GENIAL, coletar_carteiras_genial), (CASA_SAFRA, coletar_carteiras_safra), (CASA_ITAU, coletar_carteiras_itau)):
        snapshot = coletor()
        if snapshot is None:
            # Enriquece com a causa REAL quando a casa expoe um getter
            # (ver _MOTIVO_FALHA_POR_CASA) - nunca muda o bucket "fonte
            # indisponível" em si (prefixo preservado, classificado do
            # mesmo jeito em data/saude_dados.py:_TERMOS_INDISPONIBILIDADE
            # e em jobs/radar_quedas.py:_registrar_tentativas_por_casa),
            # so' deixa de ser um texto generico sem diagnostico.
            obter_motivo = _MOTIVO_FALHA_POR_CASA.get(casa)
            detalhe = obter_motivo() if obter_motivo else None
            status_fontes[casa] = f"fonte indisponível: {detalhe}" if detalhe else "fonte indisponível"
            continue
        # Uma resposta vazia pode indicar mudança no HTML/PDF ou coleta
        # parcial. Não desativa a última carteira válida DESTA casa até
        # confirmar que a fonte entregou uma composição real; isso evita
        # transformar falha de parsing em "zero ativos".
        if not snapshot:
            status_fontes[casa] = "snapshot vazio, rejeitado (carteira anterior preservada)"
            continue
        persistiu, erro_persistencia, aviso_desativacao = salvar_carteiras(casa, snapshot)
        if not persistiu:
            status_fontes[casa] = f"falha ao persistir ({erro_persistencia}; carteira anterior preservada)"
            continue
        status_fontes[casa] = f"ok ({len(snapshot)} recomendações)"
        if aviso_desativacao:
            # Os itens novos e válidos JÁ estão persistidos (ver
            # salvar_carteiras) - isto é PARCIAL, nunca falha de
            # persistência nem sucesso silencioso: só a limpeza do que
            # saiu da carteira deste mês não foi confirmada ainda (ver
            # jobs/radar_quedas.py:_registrar_tentativas_por_casa).
            status_fontes[casa] += f"; aviso: {aviso_desativacao}"
        pelo_menos_uma_ok = True

    resumo_fontes = "; ".join(f"{casa}: {status}" for casa, status in status_fontes.items())
    if not pelo_menos_uma_ok:
        return {
            "coleta_ok": False, "alertas_novos": [],
            "erro": f"Todas as fontes de recomendações indisponíveis ou rejeitadas nesta execução. {resumo_fontes}",
            "fontes": status_fontes,
        }
    recomendacoes = listar_carteiras()
    if recomendacoes is None:
        return {"coleta_ok": True, "alertas_novos": [], "erro": f"Supabase indisponível para leitura. {resumo_fontes}", "fontes": status_fontes}
    tickers = sorted({normalizar_ticker(r.get("ticker")) for r in recomendacoes} - {""})
    novos = []
    falhas_cotacao = 0
    falhas_persistencia_alertas = 0
    # obter_cotacoes_lote (N+1 corrigido, achado #3 da auditoria
    # 2026-12-01): 1 UNICA requisicao em lote pra todos os tickers
    # monitorados, em vez de 1 obter_cotacao (yf.Ticker().fast_info) POR
    # TICKER em sequencia - mesmo mecanismo ja usado em VISAO GERAL/
    # ticker tape/RADAR (data/mercado.py:obter_cotacoes_lote). Ticker que
    # o lote nao trouxe degrada com erro SO' pra ele (ver
    # data/mercado.py:obter_cotacoes_lote), nunca derruba os outros -
    # mesmo comportamento de falha isolada que o loop anterior tinha.
    cotacoes = obter_cotacoes_lote(tuple(tickers))
    for ticker in tickers:
        cotacao = cotacoes.get(ticker, {"erro": "sem dado"})
        if isinstance(cotacao, dict) and not cotacao.get("erro"):
            pregao = obter_data_ultimo_pregao(ticker)
            if pregao is not None:
                cotacao = {**cotacao, "pregao": pregao}
        else:
            # Sem isto, um provedor de cotação bloqueado (ex: IP de
            # datacenter do runner, diferente do IP onde o app roda - já
            # documentado pra yfinance em data/prices.py) faz TODOS os
            # tickers caírem em avaliar_ticker()->None silenciosamente: a
            # execução reporta coleta_ok=True e "nenhuma queda" fica
            # indistinguível de "não conseguimos nem checar". Ver
            # jobs/radar_quedas.py, que propaga este dado pro painel
            # SAÚDE DOS DADOS via `erro`/`parcial`.
            falhas_cotacao += 1
        alerta = avaliar_ticker(ticker, cotacao, recomendacoes)
        if alerta:
            ok, alerta_id = registrar_alerta(alerta)
            if ok and alerta_id is not None:
                alerta["id"] = alerta_id
                novos.append(alerta)
            elif not ok:
                # Achado real (auditoria 2026-10-30): registrar_alerta()
                # nunca lança excecao (degrada pra False, None), mas até
                # aqui essa falha (insert rejeitado - conflito, schema,
                # RLS, timeout) era descartada em silêncio - uma queda
                # real detectada podia nunca ser persistida nem aparecer
                # pro usuário, sem NENHUM sinal no painel SAÚDE DOS
                # DADOS (coleta_ok continuava True, erro continuava
                # None). Ver jobs/radar_quedas.py:executar(), que agora
                # usa este contador pra decidir persistencia_ok do
                # registro "RADAR DE QUEDAS" - não mais o resultado do
                # ENVIO de e-mail, que é um problema completamente
                # diferente (dado já tinha sido persistido com sucesso).
                falhas_persistencia_alertas += 1
    mensagens = []
    if any(not status.startswith("ok") for status in status_fontes.values()):
        mensagens.append(f"Execução parcial: {resumo_fontes}")
    if falhas_cotacao:
        mensagens.append(
            f"Cotação indisponível para {falhas_cotacao}/{len(tickers)} ticker(s) monitorado(s) "
            "(provedor de cotação - ver data/mercado.py:obter_cotacoes_lote)"
        )
    if falhas_persistencia_alertas:
        mensagens.append(
            f"Falha ao persistir {falhas_persistencia_alertas} alerta(s) de queda detectado(s) "
            "(ver data/radar_quedas.py:registrar_alerta)"
        )
    return {
        "coleta_ok": True, "alertas_novos": novos, "total_tickers": len(tickers),
        "fontes": status_fontes, "cotacoes_falhas": falhas_cotacao,
        "alertas_falha_persistencia": falhas_persistencia_alertas,
        "erro": ("; ".join(mensagens) if mensagens else None),
    }


@st.cache_data(ttl=60, show_spinner=False)
def alertas_periodo(dias=7):
    """Alertas com pregao nos ultimos `dias` dias corridos (hoje incluso),
    mais recente primeiro - filtrado NO BANCO (substitui o antigo
    alertas_recentes(limite=100), cujo corte fixo podia esconder alertas
    antigos dentro do periodo pedido). None se o Supabase estiver indisponivel."""
    cliente = obter_cliente()
    if cliente is None:
        return None
    desde = (datetime.now(TZ_SP).date() - timedelta(days=max(int(dias), 1) - 1)).isoformat()
    try:
        resp = (cliente.table("radar_alertas_queda").select("*")
                .gte("pregao", desde)
                .order("pregao", desc=True).order("variacao_pct").limit(1000).execute())
        return resp.data or []
    except Exception as exc:
        print(f"[radar_quedas] falha ao ler alertas: {exc!r}")
        return None


def classificar_variacao(variacao_pct):
    """Estado de um ativo monitorado pra UI: ALERTA (regra estrita do
    monitor, deve_alertar), ATENCAO (<= LIMIAR_ATENCAO, ainda sem alerta),
    NORMAL, ou SEM_COTACAO (variacao None)."""
    if variacao_pct is None:
        return "SEM_COTACAO"
    if deve_alertar(variacao_pct):
        return "ALERTA"
    if variacao_pct <= LIMIAR_ATENCAO:
        return "ATENCAO"
    return "NORMAL"


def linhas_monitorados(recomendacoes, cotacoes):
    """Uma linha por TICKER monitorado (consolida casas/carteiras), com a
    variacao do dia calculada pela MESMA regra do monitor (calcular_queda
    sobre preco/fechamento anterior). Pura (sem rede) - recomendacoes vem
    de listar_carteiras(), cotacoes de obter_cotacoes_lote() (dict
    ticker -> cotacao, mesmo formato que obter_cotacao() por ticker
    devolvia antes da migração pro lote - achado #3, auditoria 2026-12-01).
    Ordenada da maior queda pra maior alta; sem cotacao vai pro fim."""
    por_ticker = {}
    for r in recomendacoes or []:
        ticker = normalizar_ticker(r.get("ticker"))
        if not ticker:
            continue
        linha = por_ticker.setdefault(ticker, {"ticker": ticker, "empresa": "", "casas": set(), "carteiras": set()})
        linha["empresa"] = linha["empresa"] or (r.get("empresa") or "")
        if r.get("casa"):
            linha["casas"].add(r["casa"])
        if r.get("carteira"):
            linha["carteiras"].add(r["carteira"])
    linhas = []
    for ticker, linha in por_ticker.items():
        cot = cotacoes.get(ticker) if isinstance(cotacoes, dict) else None
        valida = isinstance(cot, dict) and not cot.get("erro")
        preco = cot.get("preco") if valida else None
        anterior = cot.get("fechamento_anterior") if valida else None
        variacao = calcular_queda(preco, anterior) if valida else None
        linhas.append({
            "ticker": ticker, "empresa": linha["empresa"],
            "casas": sorted(linha["casas"]), "carteiras": sorted(linha["carteiras"]),
            "preco": preco if variacao is not None else None,
            "fechamento_anterior": anterior if variacao is not None else None,
            "variacao_pct": variacao,
            "distancia_gatilho_pp": (variacao - LIMIAR_VARIACAO) if variacao is not None else None,
            "estado": classificar_variacao(variacao),
        })
    linhas.sort(key=lambda l: (l["variacao_pct"] is None, l["variacao_pct"] if l["variacao_pct"] is not None else 0))
    return linhas


@st.cache_data(ttl=60, show_spinner=False)
def painel_monitorados():
    """linhas_monitorados() sobre as carteiras vigentes + cotacao atual de
    cada ticker, via UMA UNICA requisicao em lote (obter_cotacoes_lote -
    N+1 corrigido, achado #3 da auditoria 2026-12-01; antes era 1
    obter_cotacao por ticker em sequencia, mesmo padrao ja corrigido em
    VISAO GERAL/ticker tape em 2026-10-08). None se o Supabase estiver
    indisponivel; [] se nenhuma carteira vigente."""
    recomendacoes = listar_carteiras()
    if recomendacoes is None:
        return None
    tickers = sorted({normalizar_ticker(r.get("ticker")) for r in recomendacoes} - {""})
    cotacoes = obter_cotacoes_lote(tuple(tickers))
    return linhas_monitorados(recomendacoes, cotacoes)


def _desatualizada(verificado_em, agora=None):
    """True se `verificado_em` passou de IDADE_FRESCA_HORAS - distinto de
    _carteira_expirada (IDADE_MAXIMA_CARTEIRA_DIAS): uma linha pode estar
    "vigente" (ainda aparece em listar_carteiras, dentro do prazo de
    expiracao) mas com a ultima confirmacao velha o bastante pra avisar o
    usuario, sem ainda justificar remover a carteira da lista. Mesmo
    fail-open de _carteira_expirada: campo ausente/malformado -> False."""
    agora = agora or datetime.now(timezone.utc)
    if not verificado_em:
        return False
    try:
        quando = datetime.fromisoformat(str(verificado_em).replace("Z", "+00:00"))
        return (agora - quando) > timedelta(hours=IDADE_FRESCA_HORAS)
    except (ValueError, TypeError):
        return False


def resumo_fontes_vigentes():
    """Resumo por casa (CASA_GENIAL/CASA_SAFRA) das carteiras VIGENTES e
    NAO EXPIRADAS (reaproveita listar_carteiras, sem nenhuma chamada de
    rede nova) - pra UI responder 'quais fontes estao atualizadas agora'
    sem precisar abrir SAUDE DOS DADOS. Cada casa presente carrega
    "desatualizada" (ver _desatualizada/IDADE_FRESCA_HORAS) pra UI
    distinguir "atualizada" de "vigente mas sem confirmacao recente" -
    sem isso, uma carteira confirmada ha' 39 dias (ainda dentro de
    IDADE_MAXIMA_CARTEIRA_DIAS=40, ainda listada) apareceria como
    "atualizada" igual a uma confirmada ha' 1 hora. Uma casa AUSENTE do
    resultado significa que ela nao tem nenhuma recomendacao vigente e
    nao-expirada agora (bloqueada na ultima coleta, nunca coletada, ou
    expirada por IDADE_MAXIMA_CARTEIRA_DIAS) - UI decide o rotulo "sem
    dados"/"indisponivel", esta funcao so' agrega o fato. None se o
    Supabase estiver indisponivel pra leitura (mesmo contrato de
    listar_carteiras)."""
    linhas = listar_carteiras()
    if linhas is None:
        return None
    por_casa = {}
    for linha in linhas:
        casa = linha.get("casa") or "—"
        info = por_casa.setdefault(casa, {"ativos": set(), "verificado_em": None, "carteiras": set(), "data_publicacao": None})
        if linha.get("ticker"):
            info["ativos"].add(linha["ticker"])
        if linha.get("carteira"):
            info["carteiras"].add(linha["carteira"])
        publicacao = linha.get("data_publicacao")
        if publicacao and (info["data_publicacao"] is None or str(publicacao) > str(info["data_publicacao"])):
            info["data_publicacao"] = publicacao
        verificado = linha.get("verificado_em")
        if verificado and (info["verificado_em"] is None or str(verificado) > str(info["verificado_em"])):
            info["verificado_em"] = verificado
    return {
        casa: {
            "ativos": len(info["ativos"]),
            "verificado_em": info["verificado_em"],
            "desatualizada": _desatualizada(info["verificado_em"]),
            "carteiras": sorted(info["carteiras"]),
            "data_publicacao": info["data_publicacao"],
        }
        for casa, info in por_casa.items()
    }

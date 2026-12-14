# -*- coding: utf-8 -*-
"""SAUDE DOS DADOS - painel de monitoramento dos coletores do PREGAO.

Isolado de proposito (nao importa nada de data/research/genial.py,
data/eventos.py, data/eventos_coleta.py nem coletor_local.py alem das
funcoes de LEITURA ja existentes e publicas) - essa aba nao escreve
nada nesses modulos, so' le o que eles ja expoem.

Dois tipos de coletor:

- INSTRUMENTADO: registra cada tentativa via
  `data.coletores_status.registrar_tentativa` (NEWS, MERCADO, MACRO,
  CVM - auditoria 2026-10-09; Genial Analisa/XP Investimentos/
  Genial (Lives)/CALENDARIO - auditoria 2026-10-10, direto no ponto
  real de coleta em `data/research/__init__.py:coletar_casa` e
  `coletor_local.py`, ja que esses 4 so' rodam de verdade na maquina
  local do Rodrigo via `coletor_local.py`, nunca neste sandbox).
  Classificacao usa execucao_ok/persistencia_ok/erro reais da
  tentativa mais recente.
- HIBRIDO (os 4 acima, ate' o Rodrigo rodar o `coletor_local.py`
  atualizado pela 1a vez): como `coletores_status` comeca vazio pra
  eles, cai pro mesmo leitor SOMENTE_LEITURA de antes (so' a idade do
  ULTIMO DADO persistido) em vez de mostrar NUNCA_EXECUTADO e esconder
  dado antigo real que ja existe - ver `_leitor_hibrido`. Assim que
  existir pelo menos 1 tentativa real registrada, usa ela sempre (nunca
  volta pro fallback).

Nenhum dos dois finge saber mais do que realmente sabe: HIBRIDO nunca
afirma execucao_ok/persistencia_ok reais enquanto so' tem o fallback
(ver `_status_somente_leitura`), so' INSTRUMENTADO com tentativa real
registrada classifica por execucao_ok/persistencia_ok de verdade.

Nunca inventa estado "verde" por ausencia de evidencia - ver
`classificar_estado` abaixo, o caso sem dado nenhum sempre cai em
NUNCA_EXECUTADO/NAO_COMPROVADO.

Falso-positivo corrigido (investigacao 2026-11-19): coletores "sob
demanda" de verdade - sem NENHUM job/cron autonomo alimentando-os, nem
mesmo o `coletor_local.py` local do Rodrigo (ver
`_COLETORES_SOB_DEMANDA_SEM_CRON` abaixo pra lista exata e a evidencia de
codigo por tras de cada um) - estavam virando DADOS_DESATUALIZADOS so'
por ninguem ter aberto a tela que os aciona nas ultimas horas (12-13h de
silencio a noite/fim de semana e' o comportamento ESPERADO desses
coletores, nunca falha). `classificar_estado` agora recebe
`sem_cron_autonomo` - so' pra esse grupo, idade do ultimo sucesso sozinha
deixa de significar "desatualizado" e vira AGUARDANDO_USO (estado
neutro, nunca vira achado em data/market_researcher.py). Continua
reportando falha de verdade (FALHA_EXECUCAO/FONTE_INDISPONIVEL) quando
existe uma tentativa recente registrada que falhou - nunca esconde
problema real, so' deixa de inventar um a partir do silencio esperado.
Coletores com cron regular (MACRO, CVM/CVM (FCA)/CVM (watchlist),
MERCADO (cotação individual), RADAR DE QUEDAS, etc. - confirmados
alimentados por jobs/*.py ou coletor_local.py mesmo com frequencia_esperada
dizendo "sob demanda") continuam usando idade_maxima_horas normalmente,
sem nenhuma mudanca de comportamento.
"""

from datetime import datetime, timezone

from data import coletores_status

_TERMOS_INDISPONIBILIDADE = (
    "timeout", "timed out", "conexao", "conexão", "connection",
    "bloquead", "403", "waf", "dns", "ssl", "indispon", "unreachable",
)

# (codigo, rotulo-base) - o rotulo final em obter_painel_saude() inclui
# detalhe especifico (erro real, horas de atraso, etc.)
ESTADOS = {
    "SUCESSO_COM_NOVIDADE": "Coleta OK - dados novos",
    "SUCESSO_SEM_NOVIDADE": "Coleta OK - sem novidades",
    "PARCIAL": "Coleta parcial",
    "FALHA_EXECUCAO": "Falha de execucao",
    "FALHA_PERSISTENCIA": "Falha de persistencia",
    "DADOS_DESATUALIZADOS": "Dados desatualizados",
    "FONTE_INDISPONIVEL": "Fonte indisponivel",
    "NAO_COMPROVADO": "Nao comprovado",
    "NUNCA_EXECUTADO": "Nunca executado",
    "AGUARDANDO_USO": "Aguardando uso (sob demanda, sem alarme)",
}

# estados que a UI pinta como alerta (amarelo/vermelho) vs neutro/ok
_ESTADOS_ALERTA = {
    "FALHA_EXECUCAO", "FALHA_PERSISTENCIA", "FONTE_INDISPONIVEL",
    "DADOS_DESATUALIZADOS", "PARCIAL",
}
_ESTADOS_DESCONHECIDO = {"NAO_COMPROVADO", "NUNCA_EXECUTADO"}
# "AGUARDANDO_USO" (silencio esperado de coletor sob demanda sem cron
# autonomo - ver _COLETORES_SOB_DEMANDA_SEM_CRON/classificar_estado
# abaixo) fica de proposito FORA dos dois conjuntos acima: nao e' alerta
# (silencio por falta de uso nao e' falha) nem "desconhecido" (ha' sim
# evidencia de um sucesso real passado, so' nao recente - diferente de
# NAO_COMPROVADO/NUNCA_EXECUTADO, que nao tem evidencia nenhuma). Por nao
# entrar em nenhum dos dois, nunca vira "achado" em
# data/market_researcher.py:achados_qualidade_coletores (que so' inclui
# item com alerta=True OU desconhecido=True) - mesmo tratamento dos
# estados SUCESSO_*.


def _idade_horas(timestamp_iso: str) -> float:
    ts = datetime.fromisoformat(timestamp_iso)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - ts).total_seconds() / 3600


def classificar_estado(
    status: dict | None,
    idade_maxima_horas: float | None = None,
    sem_cron_autonomo: bool = False,
) -> tuple:
    """Classifica UM coletor num dos estados de ESTADOS, a partir do
    registro de tentativa (dict com execucao_ok/persistencia_ok/parcial/
    registros_novos/ultimo_erro/ultimo_sucesso_em) - mesmo schema tanto
    pra tentativa instrumentada real quanto pra status sintetico
    SOMENTE_LEITURA (ver `_status_somente_leitura`). Retorna
    (codigo, rotulo_detalhado). Funcao pura - testavel sem rede/banco.

    `sem_cron_autonomo` (default False, nao muda nenhum comportamento
    existente): True so' pros coletores confirmados sem NENHUM job/cron
    alimentando-os (ver _COLETORES_SOB_DEMANDA_SEM_CRON) - nesse caso,
    "ultimo sucesso antigo" deixa de virar DADOS_DESATUALIZADOS (silencio
    por falta de uso e' esperado, nao e' sinal de problema) e passa a
    AGUARDANDO_USO (estado neutro). Falha de verdade continua reportada
    normalmente (FALHA_EXECUCAO/FONTE_INDISPONIVEL/FALHA_PERSISTENCIA) -
    esses 3 checks rodam ANTES deste, baseados na tentativa mais recente
    de verdade, nao na idade do ultimo sucesso."""
    if status is None:
        return "NUNCA_EXECUTADO", ESTADOS["NUNCA_EXECUTADO"] + " (sem evidencia nenhuma)"

    ultimo_sucesso_em = status.get("ultimo_sucesso_em")
    execucao_ok = status.get("execucao_ok")
    persistencia_ok = status.get("persistencia_ok", True)
    parcial = status.get("parcial", False)
    registros_novos = status.get("registros_novos")
    erro = (status.get("ultimo_erro") or "")

    if ultimo_sucesso_em is None:
        if execucao_ok is False and erro:
            return "NAO_COMPROVADO", f"{ESTADOS['NAO_COMPROVADO']} (nenhum sucesso ainda; ultimo erro: {erro})"
        return "NAO_COMPROVADO", ESTADOS["NAO_COMPROVADO"] + " (nenhum sucesso confirmado ainda)"

    try:
        idade_h = _idade_horas(ultimo_sucesso_em)
    except (TypeError, ValueError, OverflowError):
        # Um timestamp corrompido no registro nao pode derrubar a aba
        # inteira nem ser interpretado como coleta recente/saudavel.
        return (
            "NAO_COMPROVADO",
            ESTADOS["NAO_COMPROVADO"] + " (timestamp do ultimo sucesso invalido)",
        )
    desatualizado = idade_maxima_horas is not None and idade_h > idade_maxima_horas

    if execucao_ok is False:
        erro_lower = erro.lower()
        if any(termo in erro_lower for termo in _TERMOS_INDISPONIBILIDADE):
            return "FONTE_INDISPONIVEL", f"{ESTADOS['FONTE_INDISPONIVEL']}: {erro or 'sem detalhe'}"
        return "FALHA_EXECUCAO", f"{ESTADOS['FALHA_EXECUCAO']}: {erro or 'sem detalhe'}"

    if persistencia_ok is False:
        return "FALHA_PERSISTENCIA", ESTADOS["FALHA_PERSISTENCIA"] + " (coleta OK, gravacao falhou)"

    if desatualizado:
        if sem_cron_autonomo:
            return (
                "AGUARDANDO_USO",
                f"{ESTADOS['AGUARDANDO_USO']} (ultimo sucesso ha {idade_h:.0f}h - "
                "coletor sob demanda, sem uso recente nao e' falha)",
            )
        return "DADOS_DESATUALIZADOS", f"{ESTADOS['DADOS_DESATUALIZADOS']} (ultimo sucesso ha {idade_h:.0f}h)"

    if parcial:
        detalhe = f": {erro}" if erro else " (algumas fontes/itens nao confirmados)"
        return "PARCIAL", ESTADOS["PARCIAL"] + detalhe

    if registros_novos:
        return "SUCESSO_COM_NOVIDADE", f"{ESTADOS['SUCESSO_COM_NOVIDADE']} ({registros_novos})"

    return "SUCESSO_SEM_NOVIDADE", ESTADOS["SUCESSO_SEM_NOVIDADE"]


def _status_somente_leitura(ultimo_dado_em) -> dict | None:
    """Sintetiza um status minimo a partir so' do timestamp do ULTIMO
    DADO persistido (sem info de tentativa) - usado pelos coletores que
    ainda nao instrumentam tentativa (ver docstring do modulo). Nunca
    afirma execucao_ok/persistencia_ok reais - so' usa o que e'
    realmente sabido (que em algum momento um dado bom foi salvo)."""
    if ultimo_dado_em is None:
        return None
    if hasattr(ultimo_dado_em, "isoformat"):
        ultimo_dado_em = ultimo_dado_em.isoformat()
    return {
        "execucao_ok": None,
        "persistencia_ok": True,
        "parcial": False,
        "registros_novos": None,
        "ultimo_erro": None,
        "ultimo_sucesso_em": ultimo_dado_em,
    }


def _leitor_research(casa: str):
    def _ler():
        from data.research.store import ultima_coleta_em
        return _status_somente_leitura(ultima_coleta_em(casa))
    return _ler


def _leitor_calendario():
    def _ler():
        from data.eventos import obter_snapshot_calendario
        snap = obter_snapshot_calendario()
        if not snap:
            return None
        return _status_somente_leitura(snap.get("atualizado_em"))
    return _ler


def _leitor_hibrido(nome: str, leitor_fallback):
    """Tentativa real registrada (`coletores_status`) quando existir;
    cai pro `leitor_fallback` (SOMENTE_LEITURA, so' idade do ultimo dado
    persistido) enquanto nenhuma tentativa real ainda foi gravada - evita
    que virar INSTRUMENTADO esconda dado antigo real que ja existia antes
    da 1a execucao do coletor com o registro novo (ver docstring do
    modulo)."""
    def _ler():
        status = coletores_status.obter_status(nome)
        if status is not None:
            return status
        return leitor_fallback()
    return _ler


# Coletores com frequencia_esperada "sob demanda" (REGISTRO_COLETORES
# abaixo) confirmados SEM NENHUM job/cron autonomo alimentando-os - nem
# jobs/*.py (GitHub Actions, roda sempre, independente da maquina do
# Rodrigo), nem coletor_local.py (Agendador de Tarefas LOCAL, so' roda
# com a maquina do Rodrigo ligada, seg-sex 07-20h). Investigacao
# 2026-11-19 (grep de `from data.X import` em todo jobs/*.py e
# coletor_local.py, um por um):
#
# - "NEWS" (Google News BR+INTL agregado, data/news.py:obter_top_mercado_
#   tudo): so' chamado por ui/visao_geral.py (filtro "TODOS"paginado) -
#   coletor_local.py pre-gera resumos chamando obter_top_mercado/
#   obter_top_mercado_internacional SEPARADOS (ver data/news.py:
#   _coletar_pendentes_pregerar), nunca o agregado "tudo". Por isso
#   "NEWS (Brasil)"/"NEWS (Internacional)" ficam DE FORA desta lista -
#   tem cron real via coletor_local.py E jobs/morning_call.py (GitHub
#   Actions, diario 07h BRT), que importam essas 2 funcoes direto.
# - "NEWS (watchlist)" (data/news.py:obter_noticias_watchlist): so'
#   ui/news_tab.py (tela de watchlist, acao do usuario) -
#   coletor_local.py nunca importa essa funcao.
# - "NEWS (ticker único)" (data/news.py:obter_noticias(ticker) chamado
#   DIRETO, fora do agregador): ui/research_tab.py/ui/calendario_tab.py/
#   ui/news_tab.py (ticker unico) E coletor_local.py (via
#   pregerar_resumos_news, mas so' quando a maquina do Rodrigo esta'
#   ligada E dentro do horario comercial seg-sex 07-20h - nunca garantido
#   como um job em GitHub Actions). Mesmo tratamento conservador de
#   "NEWS (watchlist)": silencio fora desse horario (toda noite, todo
#   fim de semana) e' esperado, nunca falha.
# - "MERCADO" (cotacoes em lote, data/mercado.py:obter_cotacoes_lote):
#   so' ui/visao_geral.py e data/radar.py (ambos sob acao do usuario) -
#   nenhum jobs/*.py ou coletor_local.py importa essa funcao. Diferente
#   de "MERCADO (cotação individual)" (alimentado a cada 15min por
#   jobs/radar_quedas.py via obter_cotacao por ticker monitorado) - esse
#   fica DE FORA desta lista, idade fixa continua fazendo sentido.
# - "MERCADO (Globais)" (indices globais via yfinance, data/mercado.py:
#   _baixar_lote_bruto): so' ui/mercado_tab.py/ui/visao_geral.py -
#   jobs/radar_quedas.py usa uma FONTE DIFERENTE pro mesmo tipo de dado
#   (data/macro.py:obter_cenario_global, linha separada "MACRO (Cenário
#   Global)" no registro abaixo, que por isso tambem fica de fora).
# - "CVM (DRE trimestral)"/"CVM (Fluxo de Caixa trimestral)"/"CVM
#   (Balanco trimestral)"/"SEC EDGAR (XBRL)"/"EARNINGS REVIEWER
#   (persistencia)": so' rodam quando um usuario abre uma nota de
#   resultado (earnings review) - nenhum jobs/*.py ou coletor_local.py
#   importa data/earnings/cvm_dre.py, data/earnings/cvm_dfc.py,
#   data/earnings/cvm_balanco.py, data/earnings/sec_xbrl.py nem
#   data/earnings/reviewer.py.
# - "EQUITY (Fundamentos)" (data/prices.py:obter_indicadores, tk.info):
#   so' ui/analises_tab.py (aba Fundamentos) - nenhum jobs/*.py ou
#   coletor_local.py chama obter_indicadores.
# - "EQUITY (Fundamentos anuais)" (data/prices.py:
#   _fundamentos_anuais_com_retry/obter_fundamentos_avancados/
#   obter_payout_calculado - income_stmt/balance_sheet/cashflow anual):
#   so' ui/visao_360_tab.py (aba Valuation/Visao 360) e
#   jobs/export_excel.py (exportacao manual, `python -m
#   jobs.export_excel`, sem workflow/cron associado - confirmado por grep
#   em .github/workflows) chamam essas 3 funcoes; o fallback de payout
#   usado por data/coordenador_central/premissas_automaticas.py:
#   _payout_real tambem passa por aqui, mas so' sob acao do usuario
#   (Comite rodando pra 1 ticker), nunca um job autonomo.
# - "MACRO (BCB - Selic Copom)" (data/macro.py:obter_selic_meta_copom,
#   historico oficial de reunioes em www.bcb.gov.br): e' o PLANO B da meta
#   Selic, e so' roda quando o plano A ja' falhou. jobs/morning_call.py
#   passa a funcao como provedor, mas data/morning_call_editorial.py so'
#   chama _selic_pelo_copom() quando a serie do SGS (plano A, linha
#   "MACRO (BCB - Selic)") vem vazia/implausivel - numa semana em que o
#   SGS funciona, o cron diario NUNCA toca nesta fonte. Fora disso, so'
#   ui/macro_tab.py:_copom_vigente (usuario abrindo a aba MACRO).
#   Silencio aqui e' o estado NORMAL e saudavel (significa "o SGS esta'
#   de pe'"), nunca dado desatualizado - mesma classe de falso-positivo
#   da investigacao 2026-11-19. Falha de verdade (tentativa com
#   execucao_ok=False) continua reportada normalmente.
#
# Os demais coletores com frequencia_esperada "sob demanda" (MACRO (BCB/
# Selic/CDI/Focus IPCA/Focus Selic/ANBIMA/Cenário Global), CVM/CVM (FCA)/
# CVM (watchlist), MERCADO (cotação individual), B3 (composição
# Ibovespa)) TEM alimentacao autonoma real confirmada (jobs/morning_call.py
# ou jobs/radar_quedas.py em GitHub Actions, ou coletor_local.py) mesmo
# com o texto "sob demanda" no campo - continuam usando idade_maxima_horas
# normalmente, SEM NENHUMA MUDANCA de comportamento (ver classificar_estado).
_COLETORES_SOB_DEMANDA_SEM_CRON = frozenset({
    "NEWS",
    "NEWS (watchlist)",
    "NEWS (ticker único)",
    "MERCADO",
    "MERCADO (Globais)",
    "CVM (DRE trimestral)",
    "CVM (Fluxo de Caixa trimestral)",
    "CVM (Balanco trimestral)",
    "SEC EDGAR (XBRL)",
    "EARNINGS REVIEWER (persistencia)",
    "EQUITY (Fundamentos)",
    "EQUITY (Fundamentos anuais)",
    "MACRO (BCB - Selic Copom)",
})


# Registro dos coletores conhecidos (auditoria 2026-10-09). `idade_maxima_horas`
# e' a folga acima da frequencia esperada antes de marcar DADOS_DESATUALIZADOS
# (nao e' a frequencia em si - um coletor de 30min que atrasa 1h nao e'
# necessariamente "desatualizado", mas atrasar 24h+ sim). Para os
# coletores em `_COLETORES_SOB_DEMANDA_SEM_CRON` acima, esse mesmo campo
# deixa de significar "desatualizado" sozinho - vira AGUARDANDO_USO (ver
# classificar_estado/obter_painel_saude); falha de verdade (tentativa
# recente com execucao_ok=False) continua reportada normalmente, so' o
# silencio puro (sem nenhuma tentativa nova) deixa de virar alarme.
REGISTRO_COLETORES = [
    {
        "nome": "NEWS", "fonte": "Google News + extracao (InfoMoney/Money Times/trafilatura)",
        "categoria": "Noticias", "frequencia_esperada": "sob demanda (cache 20min)",
        "idade_maxima_horas": 6, "instrumentado": True,
    },
    {
        "nome": "NEWS (Brasil)", "fonte": "Google News Brasil (RSS de negócios + temas)",
        "categoria": "Noticias", "frequencia_esperada": "sob demanda (cache 20min)",
        "idade_maxima_horas": 6, "instrumentado": True,
    },
    {
        "nome": "NEWS (Internacional)", "fonte": "Google News EUA + CNBC/MarketWatch/Yahoo Finance",
        "categoria": "Noticias", "frequencia_esperada": "sob demanda (cache 20min)",
        "idade_maxima_horas": 6, "instrumentado": True,
    },
    {
        # linha separada (achado real, auditoria missao coletores
        # 2026-10-13): "NEWS" (acima) so' media' obter_top_mercado_tudo -
        # a busca POR TICKER (obter_noticias_watchlist, o que a aba
        # NOTICIAS de verdade usa) e' outro caminho de codigo/fonte, podia
        # quebrar isolado sem aparecer aqui. Ver data/news.py:
        # obter_noticias_watchlist.
        "nome": "NEWS (watchlist)", "fonte": "Google News (busca por ticker)",
        "categoria": "Noticias", "frequencia_esperada": "sob demanda (cache 20min)",
        "idade_maxima_horas": 6, "instrumentado": True,
    },
    {
        # linha nova (BACKLOG.md "NEWS - obter_noticias fora da watchlist
        # agregada sem instrumentacao de SAUDE DOS DADOS"): data/news.py:
        # obter_noticias(ticker) e' chamado DIRETO (sem passar por
        # obter_noticias_watchlist) por ui/research_tab.py, ui/
        # calendario_tab.py e a visao de ticker unico de ui/news_tab.py -
        # se quebrasse isolado bem no momento em que so' esses 3
        # consumidores estao ativos, SAUDE DOS DADOS nao captava. Nome
        # separado de "NEWS (watchlist)" de proposito, mesmo os dois
        # chamando literalmente a mesma funcao (ver docstring de
        # obter_noticias em data/news.py) - evita que o upsert de um
        # caminho sobrescreva o status do outro.
        "nome": "NEWS (ticker único)", "fonte": "Google News (busca por ticker)",
        "categoria": "Noticias", "frequencia_esperada": "sob demanda (cache 20min)",
        "idade_maxima_horas": 6, "instrumentado": True,
    },
    {
        # linha nova (auditoria 2026-11-26, continuacao da missao Selic
        # Copom/PR #369): coletor_local.py:main ja' chamava
        # registrar_tentativa("NEWS (resumos)", ...) desde a reformulacao
        # editorial do Market News (PR #29), mas a entrada nunca existia
        # neste inventario - mesmo gap de classe (tentativa gravada,
        # painel nunca mostrava a linha) do Selic Copom, so' mais antigo.
        # Pre-gera os resumos de IA (Groq) + extracao de materia pra NEWS
        # (Brasil/Internacional) ANTES de qualquer usuario abrir a aba -
        # caminho de codigo DIFERENTE de "NEWS (Brasil)"/"NEWS
        # (Internacional)" acima (que medem o agregado obter_top_mercado*
        # chamado pela UI, nao a pre-geracao): pode falhar isolado (ex:
        # GROQ_API_KEY ausente so' quebra o resumo, nao a materia) sem
        # aparecer em nenhuma das 2 linhas de NEWS existentes. Tem cron
        # real (coletor_local.py, tanto o Agendador de Tarefas local
        # seg-sex 07-20h quanto .github/workflows/coletores-nuvem.yml, o
        # mesmo script na nuvem a cada ~30min seg-sex 07-20h BRT) - por
        # isso NAO entra em _COLETORES_SOB_DEMANDA_SEM_CRON, mesmo padrao
        # de "CALENDARIO"/casas de Research abaixo. Sem "leitor" dedicado
        # de proposito: a chamada a registrar_tentativa ja' existe ha'
        # muito tempo (PR #29), entao coletores_status ja' tem historico
        # real - nao e' o caso HIBRIDO das casas de Research (que
        # precisavam de fallback pra dado persistido antes da
        # instrumentacao existir).
        "nome": "NEWS (resumos)", "fonte": "Groq + extração de matéria",
        "categoria": "Noticias", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 48, "instrumentado": True,
    },
    {
        "nome": "MERCADO", "fonte": "yfinance (cotacoes em lote)",
        "categoria": "Cotacoes", "frequencia_esperada": "sob demanda (cache 90s)",
        "idade_maxima_horas": 2, "instrumentado": True,
    },
    {
        # linha nova (auditoria 2026-10-22): data/prices.py:obter_cotacao
        # (cotacao de 1 ticker por vez, via fast_info) tinha ZERO chamadas
        # a registrar_tentativa, mesmo sendo o caminho usado pela pagina
        # do ticker, Radar de Quedas (1x por ticker monitorado) e Morning
        # Call - ja' documentado como ponto de falha silenciosa no proprio
        # comentario de data/radar_quedas.py:processar_monitoramento
        # ("provedor de cotacao bloqueado faz TODOS os tickers carem
        # silenciosamente"). Nome diferente de "MERCADO" (lote, acima) -
        # caminho de codigo diferente, pode falhar isolado.
        "nome": "MERCADO (cotação individual)", "fonte": "yfinance (fast_info, por ticker)",
        "categoria": "Cotacoes", "frequencia_esperada": "sob demanda (cache 30s)",
        "idade_maxima_horas": 2, "instrumentado": True,
    },
    {
        # linha nova (achado real, auditoria missao coletores 2026-10-13,
        # continuacao): data/ibovespa.py:obter_composicao_oficial nunca
        # chamava registrar_tentativa - alimenta obter_panorama_ibovespa/
        # altas-baixas/mais-negociados/setorial/treemap (data/mercado.py)
        # e _nome_empresa do CALENDARIO, mas nao tinha NENHUMA
        # representacao neste painel (nem falha, nem "nunca executado" -
        # a linha simplesmente nao existia). idade_maxima_horas bem maior
        # que o cache (24h, so' muda em rebalanceamento quadrimestral da
        # B3): atraso curto nao e' sinal real de problema.
        "nome": "B3 (composição Ibovespa)", "fonte": "sistemaswebb3-listados.b3.com.br",
        "categoria": "Cotacoes", "frequencia_esperada": "sob demanda (cache 24h)",
        "idade_maxima_horas": 48, "instrumentado": True,
    },
    {
        # linha nova (achado real, auditoria missao coletores 2026-10-13,
        # continuacao): data/mercado.py:_baixar_lote_bruto (indices
        # globais) nunca chamava registrar_tentativa - nenhuma linha
        # representava essa fonte neste painel.
        "nome": "MERCADO (Globais)", "fonte": "yfinance (índices globais)",
        "categoria": "Cotacoes", "frequencia_esperada": "sob demanda (cache 90s)",
        "idade_maxima_horas": 2, "instrumentado": True,
    },
    {
        # fonte atualizada (continuacao 2026-10-13): representa so' o
        # IPCA agora - Selic/CDI/Focus ganharam linha propria abaixo
        # (gap de escopo ja catalogado em BACKLOG.md, resolvido nesta
        # sessao). Nome da linha ("MACRO (BCB)") mantido inalterado de
        # proposito, pra nao perder o historico ja registrado em
        # producao sob esse nome.
        "nome": "MACRO (BCB)", "fonte": "Banco Central (SGS - IPCA)",
        "categoria": "Macro", "frequencia_esperada": "sob demanda (cache 4h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        "nome": "MACRO (BCB - Selic)", "fonte": "Banco Central (SGS)",
        "categoria": "Macro", "frequencia_esperada": "sob demanda (cache 4h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        # Linha nova (auditoria completa 2026-11-26): data/macro.py:
        # obter_selic_meta_copom passou a chamar registrar_tentativa, mas
        # sem esta entrada o coletor continuava 100% invisivel no painel -
        # obter_painel_saude() itera ESTE registro, nunca a tabela
        # coletores_status (mesma classe de gap do achado 2026-10-22 com
        # BTG/Monte Bravo, ver test_17 em tests/test_saude_dados.py).
        #
        # Linha SEPARADA de "MACRO (BCB - Selic)" de proposito: e' a mesma
        # informacao (meta Selic) por uma fonte DIFERENTE (www.bcb.gov.br,
        # historico de reunioes do Copom, vs api.bcb.gov.br/SGS) e
        # registrar_tentativa faz upsert por `nome` - nome igual faria uma
        # sobrescrever o status da outra. Como e' o plano B acionado
        # justamente quando o SGS cai, ela importa mais exatamente no
        # momento em que a outra linha esta' vermelha.
        #
        # Esta' em _COLETORES_SOB_DEMANDA_SEM_CRON (ver justificativa la'):
        # silencio e' o estado normal (o cron diario so' a aciona se o SGS
        # falhar), entao nao pode virar DADOS_DESATUALIZADOS sozinho.
        "nome": "MACRO (BCB - Selic Copom)", "fonte": "Banco Central (histórico Copom)",
        "categoria": "Macro", "frequencia_esperada": "sob demanda (plano B do SGS)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        "nome": "MACRO (BCB - CDI)", "fonte": "Banco Central (SGS)",
        "categoria": "Macro", "frequencia_esperada": "sob demanda (cache 4h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        "nome": "MACRO (BCB - Focus IPCA)", "fonte": "Banco Central (Olinda/Expectativas)",
        "categoria": "Macro", "frequencia_esperada": "sob demanda (cache 4h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        "nome": "MACRO (BCB - Focus Selic)", "fonte": "Banco Central (Olinda/Expectativas)",
        "categoria": "Macro", "frequencia_esperada": "sob demanda (cache 4h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        # linha nova (achado real, auditoria missao coletores 2026-10-13,
        # continuacao): data/macro.py:obter_cenario_global (ouro/
        # petroleo/minerio/Treasuries/VIX, mesmo _baixar_lote_bruto de
        # MERCADO (Globais) acima, symbols diferentes) nunca chamava
        # registrar_tentativa.
        "nome": "MACRO (Cenário Global)", "fonte": "yfinance (ouro/petróleo/minério/Treasuries/VIX)",
        "categoria": "Macro", "frequencia_esperada": "sob demanda (cache 90s)",
        "idade_maxima_horas": 2, "instrumentado": True,
    },
    {
        "nome": "MACRO (ANBIMA)", "fonte": "ANBIMA (ETTJ - curva pre)",
        "categoria": "Macro", "frequencia_esperada": "sob demanda (cache 6h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        "nome": "CVM", "fonte": "dados.cvm.gov.br (IPE)",
        "categoria": "CVM", "frequencia_esperada": "sob demanda (cache 6h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        # linha separada (achado real, auditoria missao coletores
        # 2026-10-13): o FCA (mapa ticker->CNPJ, usado por obter_cnpj/
        # obter_documentos_cvm) nunca chamava registrar_tentativa - so' o
        # IPE (acima) chamava. Se o FCA quebrasse isolado (ex: CVM
        # renomeia a coluna Codigo_Negociacao), obter_cnpj passava a
        # devolver None pra TODO ticker (CVM tab e CALENDARIO sem
        # nenhum documento) enquanto este painel continuava mostrando
        # "CVM: Coleta OK" - ver data/cvm.py:_mapa_ticker_cnpj.
        "nome": "CVM (FCA)", "fonte": "dados.cvm.gov.br (FCA - mapa ticker->CNPJ)",
        "categoria": "CVM", "frequencia_esperada": "sob demanda (cache 24h)",
        "idade_maxima_horas": 48, "instrumentado": True,
    },
    {
        # Coleta agregada da watchlist CVM usada na aba CVM/EQUITY; distingue
        # falha da fonte por ticker e falha de persistência dos documentos.
        "nome": "CVM (watchlist)", "fonte": "dados.cvm.gov.br (IPE/FCA - documentos por ticker)",
        "categoria": "CVM", "frequencia_esperada": "sob demanda (cache 6h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        "nome": "Genial Analisa", "fonte": "analisa.genialinvestimentos.com.br",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 48, "instrumentado": True,
        "leitor": _leitor_hibrido("Genial Analisa", _leitor_research("Genial Analisa")),
    },
    {
        "nome": "XP Investimentos", "fonte": "conteudos.xpi.com.br (WP REST)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 48, "instrumentado": True,
        "leitor": _leitor_hibrido("XP Investimentos", _leitor_research("XP Investimentos")),
    },
    {
        "nome": "Genial (Lives)", "fonte": "YouTube RSS (canal Genial Analisa)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 72, "instrumentado": True,
        "leitor": _leitor_hibrido("Genial (Lives)", _leitor_research("Genial (Lives)")),
    },
    {
        # linha nova (auditoria 2026-10-22): "BTG Pactual Research" e' casa
        # ativa_por_padrao=True em data/research/__init__.py:CASAS (coleta de
        # verdade, registro em research_itens com casa="BTG Pactual Research" -
        # ver data/research/btg.py:_NOME_CASA) mas nao constava neste painel -
        # ficava sem nenhuma representacao (nem OK nem falha).
        "nome": "BTG Pactual Research", "fonte": "content.btgpactual.com (API de research, filtrado por tier publico)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 48, "instrumentado": True,
        "leitor": _leitor_hibrido("BTG Pactual Research", _leitor_research("BTG Pactual Research")),
    },
    {
        # linha nova (auditoria 2026-10-22): mesmo gap do BTG acima - "Monte
        # Bravo" tambem ativa_por_padrao=True (ver data/research/montebravo.py:
        # _NOME_CASA) e tambem nao constava neste painel.
        "nome": "Monte Bravo", "fonte": "montebravo.com.br (feed RSS do blog, seção de análise)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 48, "instrumentado": True,
        "leitor": _leitor_hibrido("Monte Bravo", _leitor_research("Monte Bravo")),
    },
    {
        # linha nova (24/10/2026): mesmo gap do BTG/Monte Bravo acima -
        # "Nord Research" tambem ativa_por_padrao=True (ver data/research/
        # nord.py:_NOME_CASA). idade_maxima_horas mais alta que as outras
        # casas (120h = 5 dias): sem feed RSS, so' publica posts de
        # resultado quando ha' temporada de balanco - semanas sem nenhum
        # resultado novo sao normais, nao e' sinal de coletor quebrado.
        "nome": "Nord Research", "fonte": "nordinvestimentos.com.br (sitemap do blog, posts de resultado por ticker)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 120, "instrumentado": True,
        "leitor": _leitor_hibrido("Nord Research", _leitor_research("Nord Research")),
    },
    {
        # linha nova (11/11/2026): "J.P. Morgan Global Research" e' casa
        # ativa_por_padrao=True em data/research/__init__.py:CASAS (coleta
        # de verdade, registro em research_itens com casa="J.P. Morgan
        # Global Research" - ver data/research/jpmorgan.py:_NOME_CASA) -
        # mesmo gap do BTG/Monte Bravo/Nord acima se essa linha nao
        # existisse. idade_maxima_horas mais alta (120h = 5 dias): a
        # secao publica observada na sondagem real publica em cadencia
        # irregular (dias sem nenhum item novo sao normais, nao e' sinal
        # de coletor quebrado).
        "nome": "J.P. Morgan Global Research", "fonte": "jpmorgan.com/insights/global-research (conteudo publico)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 120, "instrumentado": True,
        "leitor": _leitor_hibrido("J.P. Morgan Global Research", _leitor_research("J.P. Morgan Global Research")),
    },
    {
        # linha nova (11/11/2026): mesmo gap acima pra "BofA Institute"
        # (ver data/research/bankofamerica.py:_NOME_CASA).
        "nome": "BofA Institute", "fonte": "institute.bankofamerica.com (secao Economic Insights)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 96, "instrumentado": True,
        "leitor": _leitor_hibrido("BofA Institute", _leitor_research("BofA Institute")),
    },
    {
        # linha nova (11/11/2026): mesmo gap acima pra "Morgan Stanley
        # Insights" (ver data/research/morgan_stanley.py:_NOME_CASA).
        "nome": "Morgan Stanley Insights", "fonte": "morganstanley.com/insights/articles (conteudo publico)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 96, "instrumentado": True,
        "leitor": _leitor_hibrido("Morgan Stanley Insights", _leitor_research("Morgan Stanley Insights")),
    },
    {
        # linha nova (11/11/2026): mesmo gap acima pra "Citi Global
        # Insights" (ver data/research/citi.py:_NOME_CASA).
        # idade_maxima_horas mais baixa que as outras casas novas: cadencia
        # observada na sondagem real foi bem mais alta (varios itens/dia).
        "nome": "Citi Global Insights", "fonte": "citigroup.com/global/insights (conteudo publico)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 48, "instrumentado": True,
        "leitor": _leitor_hibrido("Citi Global Insights", _leitor_research("Citi Global Insights")),
    },
    {
        # linha nova (12/11/2026, missao Agente B): mesmo gap acima pra
        # "Goldman Sachs Insights" (ver data/research/goldman_sachs.py:
        # _NOME_CASA).
        "nome": "Goldman Sachs Insights", "fonte": "goldmansachs.com/insights/articles (conteudo publico)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 96, "instrumentado": True,
        "leitor": _leitor_hibrido("Goldman Sachs Insights", _leitor_research("Goldman Sachs Insights")),
    },
    {
        # linha nova (12/11/2026, missao Agente B): mesmo gap acima pra
        # "Jefferies Insights" (ver data/research/jefferies.py:_NOME_CASA).
        "nome": "Jefferies Insights", "fonte": "jefferies.com/insights (conteudo publico)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 96, "instrumentado": True,
        "leitor": _leitor_hibrido("Jefferies Insights", _leitor_research("Jefferies Insights")),
    },
    {
        # linha nova (12/11/2026, missao Agente B): mesmo gap acima pra
        # "Deutsche Bank Research Institute" (ver data/research/
        # dbresearch.py:_NOME_CASA). idade_maxima_horas mais baixa: a
        # pagina-indice de Macro observada na sondagem real tem cadencia
        # diaria (varios itens/dia).
        "nome": "Deutsche Bank Research Institute", "fonte": "dbresearch.com/PROD/IE-PROD (secao Macro, conteudo publico)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 48, "instrumentado": True,
        "leitor": _leitor_hibrido("Deutsche Bank Research Institute", _leitor_research("Deutsche Bank Research Institute")),
    },
    {
        # linha nova (12/11/2026, missao Agente B): "Levante Ideias de
        # Investimentos" e' casa INDEPENDENTE (nao banco global) - mesmo
        # gap do Nord/Monte Bravo acima se essa linha nao existisse (ver
        # data/research/levante.py:_NOME_CASA). idade_maxima_horas igual
        # ao Nord (120h = 5 dias): cadencia observada na amostra real e'
        # irregular (varios itens em dias de resultado/evento corporativo,
        # dias sem nenhum item novo sao normais).
        "nome": "Levante Ideias de Investimentos", "fonte": "levanteideias.com.br (feed RSS, itens com ticker B3 ou categoria de research)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 120, "instrumentado": True,
        "leitor": _leitor_hibrido("Levante Ideias de Investimentos", _leitor_research("Levante Ideias de Investimentos")),
    },
    {
        # linha nova (04/12/2026, missao "Fase 2 - cobertura de research"):
        # "UBS CIO Insights" e' casa ativa_por_padrao=True em
        # data/research/__init__.py:CASAS (coleta de verdade, registro em
        # research_itens com casa="UBS CIO Insights" - ver
        # data/research/ubs_insights.py:_NOME_CASA) - mesmo gap do
        # JPMorgan/BofA/Morgan Stanley/Citi acima se essa linha nao
        # existisse. idade_maxima_horas igual ao BofA/Morgan Stanley (96h):
        # e' um boletim DIARIO ("Chief Investment Office House View"), mas
        # so publica em dia util (gap real observado entre
        # latest-27112026 e latest-30112026, sexta pra segunda) - 96h
        # cobre esse fim de semana sem falso alarme.
        "nome": "UBS CIO Insights", "fonte": "ubs.com/global/en/wealthmanagement/insights/chief-investment-office/house-view/daily (conteudo publico)",
        "categoria": "Research", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 96, "instrumentado": True,
        "leitor": _leitor_hibrido("UBS CIO Insights", _leitor_research("UBS CIO Insights")),
    },
    {
        # linha nova (auditoria 2026-11-26, continuacao da missao Selic
        # Copom/PR #369): data/x_radar/__init__.py:executar_ciclo ja'
        # chama registrar_tentativa("X Radar (Inteligência Social)", ...)
        # em 3 pontos (sem credencial/sucesso/excecao, ver PR #202) desde
        # 2026-10-30, mas a entrada nunca existia neste inventario - mesmo
        # gap de classe do Selic Copom. Diferente das casas de Research
        # HIBRIDAS acima: nao tinha NENHUM dado persistido antes desta
        # instrumentacao (feature nasceu ja' instrumentada), entao sem
        # "leitor" dedicado mesmo (direto de coletores_status, como CVM
        # (DRE trimestral)/SEC EDGAR acima). Tem cron real e INCONDICIONAL
        # (jobs/coordenador.py:_rodar_radar_x, chamado pelo mesmo
        # .github/workflows/coletores-nuvem.yml a cada ~30min seg-sex
        # 07-20h BRT, step com `if: always()`) - roda mesmo sem
        # X_BEARER_TOKEN configurado (registra tentativa com
        # execucao_ok=True e motivo exato "api.x.com (desligado)" nesse
        # caso, nunca tenta rede) - por isso NAO entra em
        # _COLETORES_SOB_DEMANDA_SEM_CRON: o silencio nunca deveria passar
        # de ~30min mesmo com o conector desligado por falta de credencial
        # (custo de API nao aprovado, ver docs/x-radar-inteligencia-
        # social-20261030.md).
        "nome": "X Radar (Inteligência Social)", "fonte": "api.x.com (busca recente, filtrada por universo/contas monitoradas)",
        "categoria": "Research", "frequencia_esperada": ".github/workflows/coletores-nuvem.yml, ~30min (seg-sex 07-20h BRT)",
        "idade_maxima_horas": 48, "instrumentado": True,
    },
    {
        "nome": "CALENDARIO", "fonte": "RI das empresas + NEWS + prazo CVM",
        "categoria": "Calendario", "frequencia_esperada": "coletor_local.py, ~30min (seg-sex 07-20h)",
        "idade_maxima_horas": 48, "instrumentado": True,
        "leitor": _leitor_hibrido("CALENDARIO", _leitor_calendario()),
    },
    {
        # linha nova (Modulo 2 - Earnings Reviewer, 2026-10-22):
        # data/earnings/cvm_dre.py ja' chama registrar_tentativa - essa
        # linha so' expõe isso no painel (mesmo padrao das demais fontes
        # instrumentadas, nao hibridas: sem coletor_local envolvido, roda
        # sob demanda quando alguem abre uma nota de resultado BR).
        "nome": "CVM (DRE trimestral)", "fonte": "dados.cvm.gov.br (ITR - DRE consolidada)",
        "categoria": "Earnings", "frequencia_esperada": "sob demanda (cache 6h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        # linha nova (auditoria coletores/saude-dados 2026-12-01, Fase A):
        # data/earnings/cvm_dfc.py ja' chama registrar_tentativa("CVM
        # (Fluxo de Caixa trimestral)", ...) desde a feature de
        # 2026-11-02 (commit 731cf1b, Balanco Patrimonial e Fluxo de
        # Caixa da CVM - ROIC/divida liquida/EBITDA/FCO/FCF/CAPEX/
        # dividendos), mas essa entrada nunca foi adicionada aqui - mesmo
        # gap de classe do Selic Copom/NEWS (resumos)/X Radar acima: dado
        # real gravado em coletores_status, zero representacao no
        # painel. So' consumido por data/earnings/reviewer.py (mesmo
        # padrao de "CVM (DRE trimestral)" abaixo) - nenhum jobs/*.py ou
        # coletor_local.py importa este modulo.
        "nome": "CVM (Fluxo de Caixa trimestral)", "fonte": "dados.cvm.gov.br (ITR - DFC consolidado)",
        "categoria": "Earnings", "frequencia_esperada": "sob demanda (cache 6h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        # linha nova (auditoria coletores/saude-dados 2026-12-01, Fase A):
        # mesmo gap acima pra data/earnings/cvm_balanco.py, que ja' chama
        # registrar_tentativa("CVM (Balanco trimestral)", ...) desde a
        # mesma feature de 2026-11-02. So' consumido por
        # data/earnings/reviewer.py, mesmo padrao de "CVM (DRE
        # trimestral)"/"CVM (Fluxo de Caixa trimestral)" acima.
        "nome": "CVM (Balanco trimestral)", "fonte": "dados.cvm.gov.br (ITR - BPA/BPP consolidado)",
        "categoria": "Earnings", "frequencia_esperada": "sob demanda (cache 6h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        "nome": "SEC EDGAR (XBRL)", "fonte": "data.sec.gov (companyconcept, us-gaap)",
        "categoria": "Earnings", "frequencia_esperada": "sob demanda (cache 6h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        # linha nova (achado real, auditoria geral de coletores 2026-10-30):
        # data/earnings/reviewer.py:salvar_versao persistia em
        # earnings_reviews sem NENHUM registrar_tentativa - a tabela em
        # si nem existia no Supabase ainda (migracao sql/earnings_reviews.sql
        # nunca tinha sido rodada), e essa falha ficava completamente
        # invisivel no painel de saude. Instrumentado agora; continua
        # sob demanda (mesmo padrao de CVM DRE/SEC EDGAR acima - decisao
        # deliberada, nao agendado no coletor_local.py).
        "nome": "EARNINGS REVIEWER (persistencia)", "fonte": "earnings_reviews (Supabase)",
        "categoria": "Earnings", "frequencia_esperada": "sob demanda (quando uma nota e' gerada)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        # linha nova (auditoria 2026-10-15): jobs/radar_quedas.py (GitHub
        # Actions, a cada 15min em pregao) nunca chamava registrar_tentativa -
        # a tabela radar_alertas_queda so' registra ALERTAS de queda, nao a
        # tentativa de execucao - uma rodada sem queda >4% (sucesso legitimo)
        # nao deixava rastro nenhum neste painel.
        "nome": "RADAR DE QUEDAS", "fonte": "Carteiras recomendadas (Genial + Safra) + cotacoes",
        "categoria": "Radar", "frequencia_esperada": ".github/workflows/radar-morning-call.yml, 15min (seg-sex, pregao)",
        "idade_maxima_horas": 1, "instrumentado": True,
    },
    {
        # linha nova (auditoria 2026-10-22): "RADAR DE QUEDAS" acima e'
        # AGREGADO das 2 casas - uma falha isolada de 1 delas (ex: Genial
        # carteiras fora do ar, Safra OK) ficava indistinguivel de "tudo
        # OK" pra quem olha so' essa linha. jobs/radar_quedas.py:
        # _registrar_tentativas_por_casa ja' grava status por casa
        # separado (dado que processar_monitoramento() ja' calculava mas
        # nao chegava ao painel). Nome com sufixo "(carteiras)" de
        # proposito - NUNCA "Genial Analisa" sozinho, que e' outra fonte
        # (research da Genial, nao carteira recomendada) e colidiria no
        # upsert por nome.
        "nome": "Genial Analisa (carteiras)", "fonte": "analisa.genialinvestimentos.com.br (carteiras recomendadas)",
        "categoria": "Radar", "frequencia_esperada": ".github/workflows/radar-morning-call.yml, 15min (seg-sex, pregao)",
        "idade_maxima_horas": 1, "instrumentado": True,
    },
    {
        "nome": "Safra Corretora (carteiras)", "fonte": "safra.com.br (carteiras recomendadas, HTML + PDF mensal)",
        "categoria": "Radar", "frequencia_esperada": ".github/workflows/radar-morning-call.yml, 15min (seg-sex, pregao)",
        "idade_maxima_horas": 1, "instrumentado": True,
    },
    {
        # linha nova (auditoria 2026-11-02, validação pós-merge da PR
        # #223): o coletor Itaú Top 5 (data/research/itau_carteiras.py)
        # já existia e funciona de verdade (confirmado com execução real
        # contra o espelho hub-conteudo.cloud.itau.com.br, 5 itens reais
        # da carteira de outubro/2026), mas nunca tinha entrada aqui -
        # jobs/radar_quedas.py:_NOME_PAINEL_POR_CASA não mapeava "Itaú
        # Investimentos", então o status real do coletor nunca chegava a
        # `registrar_tentativa` (corrigido junto nesta mesma auditoria).
        "nome": "Itaú Investimentos (carteiras)", "fonte": "hub-conteudo.cloud.itau.com.br (carteira Top 5 mensal)",
        "categoria": "Radar", "frequencia_esperada": ".github/workflows/radar-morning-call.yml, 15min (seg-sex, pregao)",
        "idade_maxima_horas": 1, "instrumentado": True,
    },
    {
        # linha nova (auditoria 2026-10-15): mesmo gap do RADAR - jobs/
        # morning_call.py tinha sua propria tabela (morning_call_execucoes)
        # mas nunca aparecia no painel central.
        "nome": "MORNING CALL", "fonte": "Macro+Mercado+NEWS agregados, e-mail (Resend/SMTP)",
        "categoria": "Morning Call", "frequencia_esperada": ".github/workflows/radar-morning-call.yml, diario 07h BRT (seg-sex)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        # linha nova (incidente 2026-10-23): P/L, P/VP e DY apareceram em
        # branco simultaneamente em TODA a watchlist (ANALISES > Empresas
        # > Fundamentos e o comparativo da watchlist, que chamam a MESMA
        # data/prices.py:obter_indicadores) - investigacao confirmou que
        # esse caminho nunca tinha nenhuma linha aqui, nem instrumentacao
        # nenhuma (nem coletor_local.py, nem registrar_tentativa) - zero
        # jeito de confirmar em producao se foi excecao de rede, Yahoo
        # respondendo vazio sem excecao (bloqueio/rate-limit), ou outra
        # causa. Instrumentado agora em data/prices.py:_tk_info_com_retry
        # (func auxiliar de obter_indicadores) - ver docstring la' pra
        # como as 2 causas ficam diferenciadas no erro registrado.
        # idade_maxima_horas=30 (mesma folga x2.5 do TTL de 12h ja usada
        # pros outros coletores "sob demanda" acima, ex: CVM DRE/SEC XBRL).
        "nome": "EQUITY (Fundamentos)", "fonte": "yfinance (tk.info - P/L, P/VP, DY, ROE, margens, dívida líquida)",
        "categoria": "Fundamentos", "frequencia_esperada": "sob demanda (cache 12h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
    {
        # Achado NOVO da auditoria de 2026-12-11 (achado 3/item 14,
        # docs/auditoria-valuation-institucional-setores-qualidade-
        # 20261211.md): data/prices.py:_fundamentos_anuais_com_retry JA'
        # chama registrar_tentativa(_NOME_COLETOR_FUNDAMENTOS_ANUAIS =
        # "EQUITY (Fundamentos anuais)", ...) desde 2026-12-04 - so'
        # faltava esta entrada em REGISTRO_COLETORES, a 8a recorrencia do
        # mesmo padrao de bug ja visto em CVM (Fluxo de Caixa/Balanco
        # trimestral) (docs/auditoria-coletores-saude-dados-20261201.md).
        # Sem esta entrada, o coletor que alimenta EBIT/Interest Expense/
        # receita/Total Assets/FCO (via obter_fundamentos_avancados) e
        # Net Income/Cash Dividends Paid (via obter_payout_calculado,
        # fallback real de payout do Valuation - ver
        # data/coordenador_central/premissas_automaticas.py:_payout_real)
        # ficava INVISIVEL nesta aba - nem "OK" nem "falhou", mesmo ja
        # registrando tentativa de verdade.
        # idade_maxima_horas=30: mesma folga x2.5 do TTL de 12h
        # (_TTL_INDICADORES) ja' usada por "EQUITY (Fundamentos)" acima e
        # por CVM DRE/SEC XBRL - nao e' a frequencia em si, so' o limite
        # antes de "dados desatualizados" (ver _COLETORES_SOB_DEMANDA_
        # SEM_CRON acima: coletor sem cron proprio, silencio sem uso
        # recente vira AGUARDANDO_USO, nunca alarme falso).
        "nome": "EQUITY (Fundamentos anuais)",
        "fonte": "yfinance (tk.income_stmt/balance_sheet/cashflow - EV/EBIT, cobertura de juros, "
                  "giro de ativos, FCO, CAGR receita 3 anos, payout real)",
        "categoria": "Fundamentos", "frequencia_esperada": "sob demanda (cache 12h)",
        "idade_maxima_horas": 30, "instrumentado": True,
    },
]


def diagnostico_infraestrutura() -> bool | str | None:
    """Repassa `coletores_status.tabela_disponivel()` pro uso da UI (ver
    ui/saude_dados_tab.py) - checagem de infraestrutura, separada de
    `obter_painel_saude()` de proposito: quando ela da' qualquer coisa
    diferente de True, TODOS os coletores sem fallback hibrido abaixo
    aparecem NUNCA_EXECUTADO/NAO_COMPROVADO ao mesmo tempo - nao porque
    pararam de rodar, mas porque o proprio registro de tentativas esta'
    inacessivel. Sem este diagnostico, as causas (coletor realmente
    nunca rodou vs. infraestrutura de status quebrada - e, dentro desse
    2o caso, tabela ausente vs. credencial/conexao ruim vs. outro motivo,
    ver tabela_disponivel) ficam indistinguiveis pra quem le' o painel."""
    return coletores_status.tabela_disponivel()


def obter_painel_saude() -> list:
    """Monta o painel completo: pra cada coletor do REGISTRO_COLETORES,
    busca o status (instrumentado -> tabela coletores_status; somente-
    leitura -> leitor dedicado) e classifica. Nunca lanca excecao -
    qualquer falha de leitura individual vira NAO_COMPROVADO pra aquele
    coletor, sem derrubar o painel inteiro.

    N+1 real corrigido (auditoria de performance 2026-10-24): antes,
    cada um dos coletores SEM leitor dedicado (24 de 30 em
    REGISTRO_COLETORES) chamava coletores_status.obter_status(nome)
    individualmente - 24 round-trips sequenciais ao Supabase por
    carregamento desta aba, mesma classe de problema já corrigida em
    outros pontos do app (obter_cotacoes_lote, paralelização de
    data/market_makers.py:_riscos). obter_todos_status() já existia
    como alternativa em lote (1 única consulta, mesmo schema de linha
    por nome) e não era usada aqui - agora é chamada 1x antes do loop.

    Falso-positivo corrigido (investigacao 2026-11-19): coletor em
    `_COLETORES_SOB_DEMANDA_SEM_CRON` passa `sem_cron_autonomo=True` pra
    classificar_estado - silencio puro (sem tentativa nova) deixa de
    virar DADOS_DESATUALIZADOS pra esse grupo (ver docstring da constante
    e de classificar_estado)."""
    todos_status = coletores_status.obter_todos_status()
    painel = []
    for c in REGISTRO_COLETORES:
        try:
            status = c["leitor"]() if "leitor" in c else todos_status.get(c["nome"])
        except Exception:
            status = None
        sem_cron_autonomo = c["nome"] in _COLETORES_SOB_DEMANDA_SEM_CRON
        codigo, rotulo = classificar_estado(status, c.get("idade_maxima_horas"), sem_cron_autonomo=sem_cron_autonomo)
        painel.append({
            "nome": c["nome"], "fonte": c["fonte"], "categoria": c["categoria"],
            "frequencia_esperada": c["frequencia_esperada"],
            "instrumentado": c["instrumentado"],
            "codigo_estado": codigo, "rotulo_estado": rotulo,
            "status_bruto": status,
            "alerta": codigo in _ESTADOS_ALERTA,
            "desconhecido": codigo in _ESTADOS_DESCONHECIDO,
        })
    return painel


_CAMPOS_OBRIGATORIOS_COLETOR = (
    "nome", "fonte", "categoria", "frequencia_esperada", "instrumentado",
)
_COLETORES_CRITICOS = {
    "NEWS", "NEWS (Brasil)", "NEWS (Internacional)", "NEWS (watchlist)", "NEWS (ticker único)",
    "MERCADO", "MACRO (BCB)", "CVM", "CVM (FCA)", "CVM (watchlist)", "CALENDARIO",
}


# --- Consumo efetivo (presenca nos consumidores) ---------------------
# Modulo 1 (auditoria 2026-10-22): obter_painel_saude() acima so' mede
# COLETA e PERSISTENCIA - nunca se o dado persistido chegou a ser USADO
# por um consumidor real. Uma secao do Morning Call pode "existir" (titulo
# presente - jobs/morning_call.py:gerar_preview ja valida isso) e ainda
# sair vazia (so' a frase de fallback, ex. "Nenhuma manchete macro do
# Brasil nesta coleta.") mesmo com coleta OK e itens novos persistidos.
# Esta secao NUNCA declara o coletor quebrado por isso - pode ser filtro
# editorial legitimo (relevancia/dedup/limite, ver
# data/morning_call_editorial.py:filtrar_noticias) - so' torna a
# divergencia visivel pra quem olha o painel decidir.
_SEM_VALOR = object()  # sentinela pra distinguir "edicao nao passada" (busca
# a real) de "edicao=None passado explicitamente" (ex: teste simulando banco
# indisponivel) em obter_painel_consumo() abaixo.

ESTADOS_CONSUMO = {
    "CONSUMO_COM_ITENS": "Usado na última edição",
    "CONSUMO_SEM_ITENS": "Ausente na última edição (filtro editorial pode ser legítimo - ver seção)",
    "CONSUMO_DESCONHECIDO": "Sem edição recente do Morning Call para conferir",
}

# Fonte (mesmo nome de REGISTRO_COLETORES) -> secoes de
# jobs.morning_call.SECOES_OBRIGATORIAS onde ela deveria aparecer.
SECOES_POR_FONTE_CONSUMO = {
    "NEWS (Brasil)": ("2. BRASIL",),
    "NEWS (Internacional)": ("3. EXTERIOR",),
    "NEWS (watchlist)": ("5. EMPRESAS E SETORES",),
}


def _ultima_edicao_morning_call():
    from data.morning_call_historico import listar_edicoes
    try:
        edicoes = listar_edicoes()
    except Exception:
        return None
    if not edicoes:
        return None
    return next((e for e in edicoes if e.get("conteudo")), None)


def obter_painel_consumo(edicao=_SEM_VALOR) -> list:
    """Painel COMPLEMENTAR a obter_painel_saude(): pra cada fonte com
    secao conhecida no Morning Call (SECOES_POR_FONTE_CONSUMO), conta
    quantos itens com link apareceram na ULTIMA edicao publicada
    (jobs/morning_call.py:contar_itens_por_secao). `edicao` e'
    injetavel pra teste puro (dict com "conteudo"/"data" ou None); por
    padrao busca a edicao real via _ultima_edicao_morning_call(). Nunca
    lanca excecao - qualquer falha individual cai em CONSUMO_DESCONHECIDO,
    nunca finge sucesso nem derruba o painel inteiro (mesmo espirito de
    obter_painel_saude)."""
    from jobs.morning_call import contar_itens_por_secao

    if edicao is _SEM_VALOR:
        edicao = _ultima_edicao_morning_call()

    painel = []
    for fonte, secoes in SECOES_POR_FONTE_CONSUMO.items():
        if not edicao or not edicao.get("conteudo"):
            painel.append({
                "fonte": fonte, "secoes": secoes, "itens": None,
                "data_edicao": None, "codigo_estado": "CONSUMO_DESCONHECIDO",
                "rotulo_estado": ESTADOS_CONSUMO["CONSUMO_DESCONHECIDO"],
            })
            continue
        try:
            contagem = contar_itens_por_secao(edicao["conteudo"])
        except Exception:
            contagem = {}
        total = sum(contagem.get(secao, 0) for secao in secoes)
        codigo = "CONSUMO_COM_ITENS" if total else "CONSUMO_SEM_ITENS"
        rotulo = ESTADOS_CONSUMO[codigo]
        if total:
            rotulo = f"{rotulo} ({total} iten(s))"
        painel.append({
            "fonte": fonte, "secoes": secoes, "itens": total,
            "data_edicao": edicao.get("data"), "codigo_estado": codigo,
            "rotulo_estado": rotulo,
        })
    return painel


# --- Qualidade de campo do coletor "EQUITY (Fundamentos anuais)" -----
# Achado 2/3 da secao 2.1.2 (docs/auditoria-valuation-institucional-
# setores-qualidade-20261211.md, achados 13/14): o estado OK/FALHA de
# "EQUITY (Fundamentos anuais)" acima so' sabe dizer se a CHAMADA DE REDE
# funcionou (income_stmt/balance_sheet/cashflow responderam) - nao se um
# CAMPO especifico (EBIT, Interest Expense, receita, Total Assets, FCO,
# Net Income, Cash Dividends Paid - os 7 de data/prices.py:
# _NOMES_ALTERNATIVOS) veio ausente pra um ticker, ou se teve que usar um
# NOME DE LINHA ALTERNATIVO (PR #445) em vez do primario - nenhuma das
# duas coisas e' "falha de coleta" (rede respondeu, dado real foi lido),
# mas as duas SAO informacao real de confiabilidade/limitacao de
# Valuation que nao aparecia em lugar nenhum desta aba. Resumo agregado
# SOB DEMANDA (nunca automatico no carregamento normal da aba - mesmo
# principio ja documentado em data/prices.py:obter_fundamentos_avancados
# de nunca chamar yfinance sem acao explicita do usuario): so' roda
# quando ui/saude_dados_tab.py chama resumo_qualidade_fundamentos_anuais()
# a partir de um clique, reaproveitando o MESMO cache de 12h
# (@st.cache_data) que Visao 360/Excel ja usam - zero chamada de rede
# nova alem da que ja aconteceria se o usuario abrisse a Visao 360 desses
# tickers. Nao recria nenhum sistema paralelo de saude: continua lendo
# so' o que data/prices.py ja calcula e expoe (_nomes_linha_usados/
# nomes_linha_usados), nunca reimplementa a logica de fallback aqui.
_CAMPOS_FUNDAMENTOS_ANUAIS = (
    "ebit", "interest_expense", "receita", "total_assets", "fco",
    "net_income", "dividendos_pagos",
)

_ROTULOS_CAMPOS_FUNDAMENTOS_ANUAIS = {
    "ebit": "EBIT", "interest_expense": "Interest Expense", "receita": "Receita (Total/Operating Revenue)",
    "total_assets": "Total Assets", "fco": "FCO (Operating Cash Flow)", "net_income": "Net Income",
    "dividendos_pagos": "Cash Dividends Paid",
}


def _tickers_monitorados_fundamentos_anuais(limite: int = 12) -> list | None:
    """Tickers 'monitorados' pra fins deste resumo: a uniao REAL das
    watchlists de todos os usuarios (data.user_prefs.
    uniao_watchlists_todos_usuarios) - o MESMO universo que
    jobs/comite_noturno.py ja usa pra decidir quais tickers o Comite de
    Valuation analisa de verdade (nao uma lista inventada so' pra esta
    tela). None (nao []) se Supabase estiver indisponivel - mesma
    distincao ja' usada por uniao_watchlists_todos_usuarios, repassada
    sem mudanca pra quem chama nunca confundir "sem watchlist cadastrada"
    com "nao deu pra saber agora". `limite` so' corta a amostra (ordem
    alfabetica, deterministica) pra um clique nao disparar uma rodada de
    rede sem limite - nao afeta nenhum outro consumidor da uniao."""
    from data.user_prefs import uniao_watchlists_todos_usuarios
    tickers = uniao_watchlists_todos_usuarios()
    if tickers is None:
        return None
    return sorted(tickers)[:limite]


def resumo_qualidade_fundamentos_anuais(tickers: list | None = None) -> dict:
    """Resumo AGREGADO e REAL (nunca estimado) de quao completos os 7
    campos de data/prices.py:obter_fundamentos_avancados/
    obter_payout_calculado vieram pros tickers realmente monitorados (ver
    _tickers_monitorados_fundamentos_anuais). `tickers` e' injetavel pra
    teste puro; por padrao usa _tickers_monitorados_fundamentos_anuais().

    Moeda (pedido do Rodrigo, item 'moeda/unidade'): so' REPORTA
    indicadores.moeda_fonte (data/prices.py:obter_indicadores, ja
    calculado) por ticker testado - nunca recalcula nem normaliza nada
    aqui; serve so' pra confirmar visualmente se os tickers testados
    compartilham a mesma moeda de fonte ou nao.

    Retorna {"tickers_testados": [...], "tickers_sem_universo": bool
    (True so' quando uniao_watchlists_todos_usuarios() = None, Supabase
    fora do ar), "tickers_sem_nenhum_dado": [...] (todos os 7 campos
    ausentes - rede provavelmente falhou pra este ticker especifico),
    "por_campo": {campo: {"ausente": int, "nome_alternativo": int,
    "primario": int}}, "moedas": {ticker: moeda_fonte ou None}}.

    Nunca lanca excecao - falha ao consultar 1 ticker so' marca aquele
    ticker com os 7 campos ausentes, nunca derruba o resumo inteiro
    (mesmo espirito de obter_painel_saude)."""
    from data import prices

    if tickers is None:
        tickers = _tickers_monitorados_fundamentos_anuais()
    por_campo = {
        campo: {"ausente": 0, "nome_alternativo": 0, "primario": 0}
        for campo in _CAMPOS_FUNDAMENTOS_ANUAIS
    }
    if tickers is None:
        return {
            "tickers_testados": [], "tickers_sem_universo": True,
            "tickers_sem_nenhum_dado": [], "por_campo": por_campo, "moedas": {},
        }

    moedas = {}
    tickers_sem_nenhum_dado = []
    for ticker in tickers:
        nomes_usados = {}
        try:
            avancados = prices.obter_fundamentos_avancados(ticker) or {}
            nomes_usados.update(avancados.get("_nomes_linha_usados") or {})
        except Exception:
            pass
        try:
            payout = prices.obter_payout_calculado(ticker) or {}
            nomes_usados.update(payout.get("nomes_linha_usados") or {})
        except Exception:
            pass
        try:
            ind = prices.obter_indicadores(ticker) or {}
            moedas[ticker] = ind.get("moeda_fonte")
        except Exception:
            moedas[ticker] = None

        if all(nomes_usados.get(campo) is None for campo in _CAMPOS_FUNDAMENTOS_ANUAIS):
            tickers_sem_nenhum_dado.append(ticker)

        for campo in _CAMPOS_FUNDAMENTOS_ANUAIS:
            nome_usado = nomes_usados.get(campo)
            if nome_usado is None:
                por_campo[campo]["ausente"] += 1
                continue
            primeiro_nome = (prices._NOMES_ALTERNATIVOS.get(campo) or (None,))[0]
            if nome_usado == primeiro_nome:
                por_campo[campo]["primario"] += 1
            else:
                por_campo[campo]["nome_alternativo"] += 1

    return {
        "tickers_testados": tickers, "tickers_sem_universo": False,
        "tickers_sem_nenhum_dado": tickers_sem_nenhum_dado,
        "por_campo": por_campo, "moedas": moedas,
    }


def auditar_registro_coletores(registro=None) -> list:
    """Retorna problemas estruturais no inventario, sem rede ou banco."""
    itens = REGISTRO_COLETORES if registro is None else registro
    problemas = []
    nomes = {}
    for indice, item in enumerate(itens):
        if not isinstance(item, dict):
            problemas.append({"codigo": "ITEM_INVALIDO", "coletor": f"#{indice + 1}", "detalhe": "Entrada nao e dicionario."})
            continue
        nome = item.get("nome")
        identificador = str(nome).strip() if nome is not None else f"#{indice + 1}"
        faltantes = [campo for campo in _CAMPOS_OBRIGATORIOS_COLETOR if campo not in item or item[campo] is None or (isinstance(item[campo], str) and not item[campo].strip())]
        if faltantes:
            problemas.append({"codigo": "METADADO_AUSENTE", "coletor": identificador, "detalhe": "Campos ausentes/vazios: " + ", ".join(faltantes)})
        if nome is not None:
            chave = str(nome).strip().casefold()
            if chave in nomes:
                problemas.append({"codigo": "NOME_DUPLICADO", "coletor": identificador, "detalhe": f"Nome tambem aparece na entrada #{nomes[chave] + 1}."})
            else:
                nomes[chave] = indice
        idade = item.get("idade_maxima_horas")
        if not isinstance(idade, (int, float)) or isinstance(idade, bool) or idade <= 0:
            problemas.append({"codigo": "IDADE_MAXIMA_INVALIDA", "coletor": identificador, "detalhe": "idade_maxima_horas deve ser numero positivo."})
        if "instrumentado" in item and not isinstance(item["instrumentado"], bool):
            problemas.append({"codigo": "INSTRUMENTACAO_INVALIDA", "coletor": identificador, "detalhe": "instrumentado deve ser booleano."})
    presentes = {str(item.get("nome", "")).strip() for item in itens if isinstance(item, dict)}
    for nome in sorted(_COLETORES_CRITICOS - presentes):
        problemas.append({"codigo": "COLETOR_CRITICO_AUSENTE", "coletor": nome, "detalhe": "Coletor critico esperado nao consta no inventario."})
    return problemas

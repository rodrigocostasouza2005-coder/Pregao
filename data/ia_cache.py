# -*- coding: utf-8 -*-
"""Cache GLOBAL (todos os usuarios, nunca por sessao/usuario) de resumos
de IA no Supabase (tabela resumos_ia_cache, ver sql/ia_cache.sql) - um
resumo gerado por qualquer usuario fica disponivel pra todos os outros
pro MESMO documento, evitando chamadas duplicadas ao Groq.

Usado tanto por data/research/resumir.py:obter_resumo quanto por
data/news.py:obter_resumo_grupo - cada um so' passa uma CHAVE que
identifica o documento especifico (ver chave_research/chave_news -
nunca so' o ticker) e uma funcao gerar_fn (SEM ARGUMENTOS, closure) que
e' o fluxo de IA de hoje, sem NENHUMA mudanca de prompt/modelo/
fallback - este modulo nunca interpreta o CONTEUDO do resumo, so'
decide SE chama gerar_fn() ou devolve algo ja' cacheado.

Protecao contra 2 geracoes simultaneas do MESMO documento: a PRIMEIRA
requisicao a chegar reserva a geracao (INSERT puro - nao upsert - que
falha se outra requisicao ja' reservou, via PRIMARY KEY de
chave_documento); quem perde a corrida espera um pouco (poll curto,
~10s) a geracao concorrente terminar antes de desistir e gerar por
conta propria. Uma reserva "gerando" que nunca termina (processo
reiniciado/crash no meio) e' tratada como abandonada apos
_ABANDONO_SEGUNDOS e liberada - nunca bloqueia pra sempre.

NUNCA quebra o fluxo de resumo: qualquer falha do Supabase em qualquer
etapa (indisponivel, tabela ausente, erro de rede) degrada pro
comportamento de sempre - chama gerar_fn() direto, exatamente como
antes desta feature existir."""

import hashlib
import time
from datetime import datetime, timezone

from data.supabase_client import obter_cliente

_TABELA = "resumos_ia_cache"
_ESPERA_TENTATIVAS = 10
_ESPERA_INTERVALO_S = 1.0
_LOTE_IN = 100  # chaves por SELECT ... IN(...) em obter_varios
_ABANDONO_SEGUNDOS = 120  # reserva 'gerando' mais velha que isso e' tratada como processo morto

# Estados de tabela_disponivel() - mesmo padrao de data/coletores_status.py
# (achado real 2026-10-13: tabela ausente e credencial/RLS invalida
# degradavam pro MESMO False/None antes, escondendo qual das duas causas
# era a real). Aplicado aqui em 2026-10-15 depois de confirmar em produção
# (via leitura direta, read-only) que resumos_ia_cache nao existe no
# Supabase - sql/ia_cache.sql nunca foi rodado la', apesar da tabela ser
# usada desde 2026-10-05. Sem este diagnostico, o pre-processamento em
# lote (ver data/news.py:pregerar_resumos_news) queimava cota real do
# Groq em TODA execucao do coletor (a cada 30min) sem conseguir cachear
# nada - cada resumo gerado era descartado em silencio (_salvar_resultado
# falhava, mas gerar_fn() ja' tinha sido chamado de verdade).
TABELA_AUSENTE = "TABELA_AUSENTE"
TABELA_CREDENCIAL_OU_CONEXAO = "CREDENCIAL_OU_CONEXAO"
TABELA_ERRO_DESCONHECIDO = "ERRO_DESCONHECIDO"

_SINAIS_TABELA_AUSENTE = ("pgrst205", "could not find the table", "schema cache")
_SINAIS_CREDENCIAL_OU_CONEXAO = (
    "401", "403", "pgrst301", "pgrst302", "jwt", "api key", "apikey",
    "unauthorized", "authentication", "permission denied", "42501",
    "invalid_grant", "invalid signature",
    # RLS (mesmo achado de data/coletores_status.py, auditoria 2026-10-15
    # do secret SUPABASE_SECRET_KEY errado em producao): o texto REAL do
    # Postgres pra violacao de RLS e' "new row violates row-level security
    # policy" - nem sempre vem com "42501" no texto que chega aqui. Sem
    # este sinal, essa falha caia em ERRO_DESCONHECIDO, escondendo que a
    # causa real e' credencial/permissao, nao tabela ausente nem erro
    # aleatorio.
    "row-level security", "row level security", " rls ",
    "timeout", "timed out", "conexao", "conexão", "connection", "dns",
    "ssl", "unreachable", "econnrefused", "name or service not known",
    "waf", "bloquead",
)


def _texto_erro(erro: Exception) -> str:
    partes = [str(erro), repr(erro)]
    for atributo in ("code", "message", "details", "hint"):
        valor = getattr(erro, atributo, None)
        if valor:
            partes.append(str(valor))
    return " ".join(partes).lower()


def _classificar_erro_tabela(erro: Exception) -> str:
    texto = _texto_erro(erro)
    if any(s in texto for s in _SINAIS_TABELA_AUSENTE):
        return TABELA_AUSENTE
    if any(s in texto for s in _SINAIS_CREDENCIAL_OU_CONEXAO):
        return TABELA_CREDENCIAL_OU_CONEXAO
    return TABELA_ERRO_DESCONHECIDO


def tabela_disponivel() -> bool | str | None:
    """Diagnostico (nunca usado pelo fluxo normal de obter_resumo_com_cache/
    obter_varios, que continuam degradando com seguranca independente
    disso - so' serve pra pregerar_resumos_news decidir se vale a pena
    gastar cota de IA, e pro SAUDE DOS DADOS mostrar a causa real em vez
    de 'Supabase indisponível' genérico).

    Retorna True (tabela responde), TABELA_AUSENTE (rodar sql/ia_cache.sql),
    TABELA_CREDENCIAL_OU_CONEXAO (chave/RLS/rede), TABELA_ERRO_DESCONHECIDO
    (outro erro real, sem causa identificável pelo texto) ou None (Supabase
    sem cliente configurado)."""
    cliente = obter_cliente()
    if cliente is None:
        return None
    try:
        cliente.table(_TABELA).select("chave_documento").limit(1).execute()
        return True
    except Exception as e:
        causa = _classificar_erro_tabela(e)
        print(f"[ia_cache] tabela_disponivel() falhou ({causa}): {e!r}")
        return causa


def chave_research(link: str) -> str:
    """Chave de cache pro resumo de UM relatorio/live especifico do
    Research - o link em si ja e' um identificador unico do documento
    (mesma chave que research_itens usa pelo link), so' normalizado pra
    um hash de tamanho fixo."""
    return hashlib.sha256(f"research:{link}".encode("utf-8")).hexdigest()


#  v2 (2026-10-09, modal editorial NEWS - FASE C): formato do resumo mudou
# de 4 campos fixos (O QUE ACONTECEU/NÚMEROS/IMPACTO/PRÓXIMOS PASSOS) pra
# blocos RESUMO/LEITURA DE MERCADO (ver data/news.py:_PROMPT_SISTEMA_RESUMO)
# - sem bump de versao, todo resumo JA' cacheado pelo formato antigo
# continuaria sendo servido pro modal novo pra sempre (esta tabela nao tem
# TTL, so' expira se o CONJUNTO de fontes do grupo mudar), quebrando o
# parser novo (_separar_secoes_resumo). O prefixo forca cache MISS pra todo
# resumo gerado antes desta mudanca - reprocessado uma vez, na primeira
# visita ao grupo depois do deploy, nunca de novo depois disso.
#
# v3 (2026-10-15, reformulacao editorial completa do Market News): o
# FORMATO (RESUMO:/LEITURA DE MERCADO:) continua igual, mas o CONTEUDO
# esperado mudou bastante - prompt reescrito com os 4 angulos de
# prioridade (o que aconteceu/contexto/impacto potencial/o que acompanhar,
# sem forcar todos), lista explicita de frases proibidas e o gate
# _resumo_e_generico (ver data/news.py). Resumo v2 ja' cacheado pode ter
# sido aceito sob a regra antiga (mais permissiva) mesmo sendo generico -
# bump de versao forca reprocessamento 1x por grupo, mesmo motivo do bump
# v1->v2 acima.
#
# v4 (2026-10-17, ABA 5 - auditoria do pipeline de noticias/IA): achado
# real em producao - manchete "IBOVESPA fecha hoje com alta de 0,54%" com
# RESUMO cacheado afirmando queda e atribuindo o movimento a pesquisas
# eleitorais/Fed/petroleo sem base no texto/manchetes de origem. Nenhum
# gate ate' aqui verificava contradicao de direcao/percentual entre
# titulo e resumo, nem causalidade sem evidencia (ver
# data/news.py:_validar_consistencia, novo gate aplicado nos 3 caminhos
# de geracao). Resumo v3 ja' cacheado pode ter passado pelas regras
# antigas (sem esse gate) mesmo sendo contraditorio - bump de versao forca
# reprocessamento 1x por grupo, mesmo padrao do v1->v2 e v2->v3 acima.
# Nenhuma linha e' apagada da tabela: o grupo so' deixa de bater na chave
# antiga (nunca mais servida) e gera uma linha nova na proxima visita,
# igual a qualquer mudanca no conjunto de fontes de um grupo.
#
# v5 (2026-10-19, redesign editorial do card de NEWS - pedido do Rodrigo:
# resumo "visualmente ruim" e sem analise suficientemente util). O
# CONTEUDO esperado ganhou um bloco novo opcional (POR QUE IMPORTA -
# relevancia economica/financeira do fato, ver
# data/news.py:_PROMPT_SISTEMA_RESUMO) e o bloco LEITURA DE MERCADO
# (exibido na UI como "Impacto potencial") ganhou regra explicita pra
# nunca dizer "beneficiada"/"prejudicada" sem explicar o mecanismo causal,
# e pra admitir incerteza quando o efeito sobre um ativo/setor especifico
# nao for claro. Resumo v4 ja' cacheado nunca teve chance de gerar esses
# blocos (prompt antigo nem pedia) - bump de versao forca reprocessamento
# 1x por grupo, mesmo padrao v1->v2->v3->v4 acima; nenhuma linha e'
# apagada da tabela.
#
# v6 (missao noturna 2026-11-12/13, frente NOTICIAS - auditoria apontou
# que o resumo nao distinguia explicitamente FATO de DECLARACAO (fala
# atribuida a uma pessoa/empresa especifica) de ESTIMATIVA (projecao de
# um analista/banco especifico), e que o bloco LEITURA DE MERCADO
# discutia impacto em prosa livre sem nomear a DIRECAO (positivo/
# negativo/neutro/misto) nem o HORIZONTE (curto vs medio/longo prazo)
# quando a propria fonte sustentava isso. Prompt reforcado (ver
# data/news.py:_PROMPT_SISTEMA_RESUMO/_PROMPT_SISTEMA_RESUMO_MANCHETES)
# pra exigir essa classificacao SO quando a fonte sustentar - nunca
# inventada. Resumo v5 ja' cacheado nunca teve essa instrucao - bump de
# versao forca reprocessamento 1x por grupo; nenhuma linha e' apagada.
_VERSAO_CHAVE_NEWS = "v6"


def chave_news(titulo: str, links: tuple) -> str:
    """Chave de cache pro resumo de um GRUPO de noticias do NEWS - como
    um grupo nao tem uma unica URL canonica (varias fontes sobre o
    mesmo fato), a chave e' o titulo do grupo + o CONJUNTO de links das
    fontes (ordenado - independente da ordem de tentativa de fetch, que
    e' por prioridade anti-paywall, nao por identidade), hasheado.
    Qualquer mudanca no conjunto de fontes (uma materia nova entrou no
    grupo) gera uma chave NOVA de proposito - trata como um documento
    diferente em vez de arriscar devolver um resumo que nao viu a fonte
    nova. Prefixo de versao (_VERSAO_CHAVE_NEWS) pra invalidar cache
    quando o FORMATO do resumo muda (ver comentario acima)."""
    identidade = _VERSAO_CHAVE_NEWS + "|" + titulo.strip().lower() + "|" + "|".join(sorted(links))
    return hashlib.sha256(identidade.encode("utf-8")).hexdigest()


def _agora_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _buscar_linha(cliente, chave: str) -> dict | None:
    try:
        resp = cliente.table(_TABELA).select("*").eq("chave_documento", chave).limit(1).execute()
        return resp.data[0] if resp.data else None
    except Exception as e:
        # so' print (nunca lanca - quem chama degrada pro gerar_fn() direto),
        # mas com contexto suficiente pra distinguir "sem linha ainda" (None
        # sem excecao) de uma falha real de leitura - achado na auditoria de
        # infra 2026-11-11: antes, os dois casos eram indistinguiveis no log.
        print(f"[ia_cache] _buscar_linha({chave[:12]}...) falhou: {e!r}")
        return None


def _linha_abandonada(linha: dict) -> bool:
    try:
        criado = datetime.fromisoformat(str(linha["criado_em"]).replace("Z", "+00:00"))
    except (KeyError, ValueError, TypeError):
        return False
    if criado.tzinfo is None:
        criado = criado.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - criado).total_seconds() > _ABANDONO_SEGUNDOS


def _reservar_geracao(cliente, chave: str, link_principal: str, origem: str) -> bool:
    """INSERT puro (nunca upsert) - True so' se EU criei a linha agora
    (nenhuma linha existia ainda pra essa chave). O UNIQUE/PRIMARY KEY
    de chave_documento garante que so' uma reserva vence mesmo com 2
    requisicoes concorrentes de verdade (threads/processos diferentes).
    False se ja' existir linha OU o insert falhar por qualquer motivo
    (Supabase fora do ar, tabela ausente etc) - os dois casos tratados
    do mesmo jeito por quem chama (obter_resumo_com_cache): nunca
    presume que venceu a corrida so' porque o insert nao levantou
    excecao explicita de duplicidade."""
    try:
        cliente.table(_TABELA).insert({
            "chave_documento": chave, "origem": origem, "link_principal": link_principal,
            "status": "gerando", "criado_em": _agora_iso(), "atualizado_em": _agora_iso(),
        }).execute()
        return True
    except Exception as e:
        # achado real 2026-10-15: antes desta linha, uma falha de escrita
        # aqui era 100% invisivel - gerar_fn() roda (gasta cota de IA de
        # verdade) mas o resultado nunca e' cacheado, sem NENHUM rastro no
        # log pra saber o motivo (diferente de tabela_disponivel() acima,
        # que ja imprimia). So' print, nunca propaga - mantem o
        # comportamento de sempre (degrada pro gerar_fn() direto).
        print(f"[ia_cache] _reservar_geracao({chave[:12]}...) falhou: {e!r}")
        return False


def _salvar_resultado(cliente, chave: str, resultado: dict, modelo: str):
    try:
        cliente.table(_TABELA).update({
            "resultado": resultado, "modelo": modelo, "status": "concluido", "atualizado_em": _agora_iso(),
        }).eq("chave_documento", chave).execute()
    except Exception as e:
        # resumo ja' foi gerado e retornado pra quem pediu - so' o cache
        # que nao gravou, sem problema pro usuario que pediu; mas sem log
        # nenhum isso ficava indistinguivel de "gravou normalmente" pra
        # quem olhasse os logs do coletor depois (mesmo achado real de
        # _reservar_geracao acima).
        print(f"[ia_cache] _salvar_resultado({chave[:12]}...) falhou: {e!r}")


def _liberar_reserva(cliente, chave: str):
    """Geracao que eu reservei falhou (resumo=None) OU a reserva estava
    abandonada (processo anterior nunca terminou) - apaga a linha em
    vez de deixar 'gerando' presa pra sempre, senao toda tentativa
    futura pro mesmo documento ficaria esperando uma geracao que nunca
    vai terminar."""
    try:
        cliente.table(_TABELA).delete().eq("chave_documento", chave).execute()
    except Exception as e:
        # best-effort de proposito (nunca lanca - a reserva que ficaria presa
        # e' so' uma linha de cache, nao dado real do usuario), mas achado na
        # auditoria de infra 2026-11-11: sem log nenhum aqui, uma reserva
        # 'gerando' que falha ao ser liberada fica presa em silencio ate'
        # _ABANDONO_SEGUNDOS expirar, sem nenhum rastro de que a tentativa de
        # liberar aconteceu e falhou.
        print(f"[ia_cache] _liberar_reserva({chave[:12]}...) falhou ao apagar a reserva: {e!r}")


def _esperar_geracao_concorrente(cliente, chave: str) -> dict | None:
    """Poll curto (ate _ESPERA_TENTATIVAS x _ESPERA_INTERVALO_S, ~10s)
    esperando a geracao QUE OUTRA REQUISICAO reservou terminar - usado
    so' quando EU perdi a corrida de _reservar_geracao. Retorna o
    resultado cacheado se terminou dentro da janela, None se continuar
    'gerando' ou a linha desaparecer (reserva liberada por falha/
    abandono) - quem chama cai pro fluxo atual (gera por conta propria)
    nesses casos, nunca fica bloqueado pra sempre."""
    for _ in range(_ESPERA_TENTATIVAS):
        time.sleep(_ESPERA_INTERVALO_S)
        linha = _buscar_linha(cliente, chave)
        if linha is None:
            return None
        if linha.get("status") == "concluido" and linha.get("resultado"):
            return linha["resultado"]
    return None


def obter_varios(chaves: list) -> dict:
    """Leitura em LOTE (1 unica query, SEM reservar nem gerar nada) dos
    resumos JA CONCLUIDOS pras chaves dadas - usada pelo feed editorial
    do NEWS (fase 3) pra mostrar resumo/imagem de itens ja cacheados por
    QUALQUER usuario anterior sem bater 1x no Supabase por card (N+1):
    so' 1 SELECT com IN(...) pra todas as chaves visiveis na tela.

    Retorna {chave: resultado} so' das chaves com status='concluido' e
    'resultado' presente; chave ausente no retorno = ainda nao cacheada
    (quem chama trata como "sem resumo ainda", nunca como erro). Lista
    vazia ou Supabase fora do ar -> {} (nunca lanca excecao, nunca
    bloqueia o feed principal)."""
    if not chaves:
        return {}
    cliente = obter_cliente()
    if cliente is None:
        return {}
    unicas = list(dict.fromkeys(chaves))
    encontrados = {}
    # lotes de _LOTE_IN chaves (2026-10-19): o feed lê 2 chaves por card
    # (resumo + imagem) e o VER MAIS chega a 150 cards - um IN(...) único
    # com 300 hashes de 64 chars passa de ~20KB de URL no GET do PostgREST.
    # Até _LOTE_IN chaves (o caso normal) continua sendo 1 query só.
    for inicio in range(0, len(unicas), _LOTE_IN):
        try:
            resp = (
                cliente.table(_TABELA)
                .select("chave_documento,resultado,status")
                .in_("chave_documento", unicas[inicio:inicio + _LOTE_IN])
                .eq("status", "concluido")
                .execute()
            )
        except Exception as e:
            # lote perdido = esses cards só ficam sem resumo/foto nesta
            # renderização (nunca derruba o feed); fica no log pra diagnóstico
            print(f"[ia_cache] obter_varios: lote {inicio // _LOTE_IN + 1} falhou ({type(e).__name__})")
            continue
        encontrados.update({
            linha["chave_documento"]: linha["resultado"]
            for linha in (resp.data or [])
            if linha.get("resultado")
        })
    return encontrados


def obter_mais_recente_concluido(origem: str) -> dict | None:
    """Última linha CONCLUÍDA de uma `origem` (ex: síntese de mercado),
    em QUALQUER chave/bucket - usado quando a geração da rodada atual
    falha e quem chama precisa de uma análise anterior como fallback
    (nunca apresentada como atual, ver data/sintese_mercado.py). Difere
    de obter_resumo_com_cache (que só lê UMA chave exata): aqui a busca
    é por origem, ordenada pela mais recente, porque o fallback é
    "a última que funcionou", não "a desta hora específica". None se
    não houver nenhuma linha concluída dessa origem ainda ou o Supabase
    estiver fora do ar - nunca lança excecao."""
    cliente = obter_cliente()
    if cliente is None:
        return None
    try:
        resp = (
            cliente.table(_TABELA).select("resultado,criado_em,modelo")
            .eq("origem", origem).eq("status", "concluido")
            .order("criado_em", desc=True).limit(1).execute()
        )
        return resp.data[0] if resp.data else None
    except Exception as e:
        print(f"[ia_cache] obter_mais_recente_concluido({origem!r}) falhou: {e!r}")
        return None


def estatisticas_modelos() -> list | None:
    """Agregado por (origem, modelo): total de resumos cacheados, quantos
    `status='concluido'`, e o `atualizado_em` mais recente - leitura
    read-only sobre o que já está persistido, pra telas de observabilidade
    (ver ui/central_inteligencias_tab.py, missão noturna 2026-11-12) que
    precisam mostrar QUAL modelo de IA gerou cada tipo de resumo sem
    expor nenhum conteúdo/credencial. `modelo` vazio/None agrupa como
    "—" (resumo salvo antes do campo `modelo` existir, ou geração de
    imagem via salvar_registro_imagem, que sempre grava modelo=""). None
    só quando o Supabase está indisponível (mesmo contrato das demais
    funções deste módulo); [] quando a tabela está vazia."""
    cliente = obter_cliente()
    if cliente is None:
        return None
    try:
        resp = cliente.table(_TABELA).select("origem,modelo,status,atualizado_em").execute()
        linhas = resp.data or []
    except Exception as e:
        print(f"[ia_cache] estatisticas_modelos falhou: {e!r}")
        return None

    agregados = {}
    for linha in linhas:
        chave = (linha.get("origem") or "—", linha.get("modelo") or "—")
        info = agregados.setdefault(chave, {"total": 0, "concluidos": 0, "ultimo_atualizado_em": None})
        info["total"] += 1
        if linha.get("status") == "concluido":
            info["concluidos"] += 1
        atualizado = linha.get("atualizado_em")
        if atualizado and (info["ultimo_atualizado_em"] is None or str(atualizado) > str(info["ultimo_atualizado_em"])):
            info["ultimo_atualizado_em"] = atualizado

    return sorted(
        (
            {"origem": origem, "modelo": modelo, **info}
            for (origem, modelo), info in agregados.items()
        ),
        key=lambda d: (d["origem"], d["modelo"]),
    )


def obter_resumos_news_por_link(links: list, desde_iso: str) -> dict:
    """Leitura em LOTE (sem reservar nem gerar) dos resumos de NEWS ja'
    concluidos cuja URL principal (link_principal = a materia de onde o
    texto saiu) esta' em `links`, atualizados a partir de `desde_iso`.

    Existe porque chave_news muda quando o CONJUNTO de fontes de um grupo
    muda (de proposito, ver chave_news): o Morning Call coleta as noticias
    de novo na hora do envio e o mesmo fato costuma ganhar ou perder uma
    fonte desde que o resumo foi gerado - a chave exata falhava e a edicao
    saia so' com manchetes. Casar pela URL da materia e' identidade do
    documento-fonte, nao semelhanca de titulo. A janela (`desde_iso`)
    evita reaproveitar texto antigo de uma URL republicada.

    Retorna {link_principal: resultado} (o mais recente por link);
    Supabase fora do ar -> {} (nunca lanca)."""
    unicos = [l for l in dict.fromkeys(links) if l]
    if not unicos:
        return {}
    cliente = obter_cliente()
    if cliente is None:
        return {}
    encontrados = {}
    for inicio in range(0, len(unicos), _LOTE_IN):
        try:
            resp = (
                cliente.table(_TABELA)
                .select("link_principal,resultado,atualizado_em")
                .in_("link_principal", unicos[inicio:inicio + _LOTE_IN])
                .eq("origem", "news")
                .eq("status", "concluido")
                .gte("atualizado_em", desde_iso)
                .order("atualizado_em", desc=True)
                .execute()
            )
        except Exception as e:
            print(f"[ia_cache] obter_resumos_news_por_link: lote {inicio // _LOTE_IN + 1} falhou ({type(e).__name__})")
            continue
        for linha in resp.data or []:
            resultado = linha.get("resultado") or {}
            link = linha.get("link_principal")
            if link and resultado.get("resumo") and link not in encontrados:
                encontrados[link] = resultado
    return encontrados


def obter_resumo_com_cache(chave: str, link_principal: str, origem: str, gerar_fn) -> dict:
    """Ponto de entrada unico (Research e News): verifica cache -> se
    nao houver, tenta reservar a geracao -> se perder a corrida, espera
    um pouco a geracao concorrente -> se nada disso resolver, gera
    normalmente (gerar_fn - EXATAMENTE o fluxo de IA de hoje, sem
    mudanca de prompt/modelo/fallback). Falha do Supabase em QUALQUER
    etapa cai direto pro fluxo atual (gerar_fn()), nunca quebra o
    resumo. So' persiste no cache quando gerar_fn() retornar resumo!=
    None (falha de IA/extracao nunca fica "cacheada" como se fosse
    definitiva - pode funcionar numa proxima tentativa)."""
    cliente = obter_cliente()
    if cliente is None:
        # achado real 2026-10-15 (continuacao): este bypass e' silencioso
        # de proposito (ver docstring), mas descobrir SE ele esta' sendo
        # tomado (cliente None aqui, mesmo quando outros modulos no MESMO
        # processo conseguem um cliente valido) e' exatamente o que falta
        # pra entender por que pregerar_resumos_news gera resumos de
        # verdade (cota de IA gasta) sem persistir nenhum. So' print.
        print(f"[ia_cache] obter_resumo_com_cache({chave[:12]}...): obter_cliente() retornou None - caindo pro gerar_fn() direto, sem cache")
        return gerar_fn()

    linha = _buscar_linha(cliente, chave)

    if linha is not None and linha.get("status") == "gerando" and _linha_abandonada(linha):
        _liberar_reserva(cliente, chave)
        linha = None

    if linha is not None and linha.get("status") == "concluido" and linha.get("resultado"):
        return linha["resultado"]

    if linha is None:
        if _reservar_geracao(cliente, chave, link_principal, origem):
            resultado = gerar_fn()
            if resultado.get("resumo"):
                _salvar_resultado(cliente, chave, resultado, resultado.get("modelo") or "")
            else:
                _liberar_reserva(cliente, chave)
            return resultado
        # reserva falhou - confirma se foi corrida real (linha apareceu) ou falha do banco
        linha = _buscar_linha(cliente, chave)
        if linha is None:
            return gerar_fn()

    if linha.get("status") == "concluido" and linha.get("resultado"):
        return linha["resultado"]

    resultado_concorrente = _esperar_geracao_concorrente(cliente, chave)
    if resultado_concorrente is not None:
        return resultado_concorrente
    return gerar_fn()


# --- Registro de IMAGEM do grupo de NEWS (2026-10-19) ---------------------
# Causa raiz das fotos ausentes no feed: a imagem só chegava ao cache
# DENTRO do resultado de um resumo bem-sucedido (obter_resumo_com_cache só
# grava resumo real, de propósito - falha de IA nunca vira definitiva). Sem
# GROQ_API_KEY no coletor (achado de 2026-10-18), com cota esgotada ou com
# matéria sem texto extraível (paywall/JS), a og:image já encontrada na
# página era descartada junto com o resumo e nunca aparecia no card.
# A imagem passa a ter um registro PRÓPRIO na mesma tabela (sem schema
# novo): chave derivada da chave do resumo, origem 'news_imagem', status
# 'concluido' e resultado = {imagem, imagem_status, verificada_em...}.
# Nunca toca na linha do resumo (que continua seguindo as regras de
# sempre) e é lido na MESMA query em lote de obter_varios.
ORIGEM_IMAGEM_NEWS = "news_imagem"


def chave_imagem_news(chave_resumo: str) -> str:
    """Chave do registro de imagem de um grupo - derivada da chave do
    resumo (mesma identidade de grupo: título + conjunto de fontes)."""
    return hashlib.sha256(f"news_imagem:{chave_resumo}".encode("utf-8")).hexdigest()


def salvar_registro_imagem(chave_img: str, link_principal: str, registro: dict) -> bool:
    """Upsert idempotente (mesma chave -> mesma linha, nunca duplica) do
    registro de imagem de um grupo. Falha do Supabase -> False com log
    (nunca lança - a notícia e a coleta seguem sem a foto)."""
    cliente = obter_cliente()
    if cliente is None:
        return False
    try:
        cliente.table(_TABELA).upsert({
            "chave_documento": chave_img, "origem": ORIGEM_IMAGEM_NEWS, "link_principal": link_principal,
            "status": "concluido", "resultado": registro, "modelo": "",
            "atualizado_em": _agora_iso(),
        }, on_conflict="chave_documento").execute()
        return True
    except Exception as e:
        print(f"[ia_cache] salvar_registro_imagem({chave_img[:12]}...) falhou: {type(e).__name__}")
        return False


# --- Estagio POS-NARRATIVO do resumo de RESEARCH (2026-12-17) --------------
# Causa raiz confirmada (investigacao desta missao, continuacao de
# docs/auditoria-fase3-integrada-m3-research-premissas-vazio-20261216.md):
# data/research/resumir.py:obter_resumo cacheava as 4 chamadas Groq de UMA
# geracao (resumo narrativo, dados estruturados preco-alvo/recomendacao,
# extracao de premissas/projecoes/riscos, gate de verificacao de citacoes)
# como uma SO' unidade, so' nesta chave_research. obter_resumo_com_cache
# (acima) so' olha o campo de topo 'resumo' pra decidir se persiste como
# 'concluido' - se o resumo narrativo tinha sucesso mas QUALQUER chamada
# POSTERIOR batia em cota, a linha inteira virava 'concluido' aqui, e
# _gerar_resumo (o UNICO lugar que de fato re-tenta) nunca era re-invocado
# pra esse link: as etapas posteriores ficavam vazias PRA SEMPRE, mesmo
# com research_premissas (ver data/research/store.py:_linha_vazia_por_cota,
# PR #459) ja' marcando o link como pendente de nova tentativa - aquela
# correcao nunca tinha chance de rodar, porque nada re-chamava
# _gerar_resumo.
#
# Mesmo padrao ja' usado acima pra chave_imagem_news/ORIGEM_IMAGEM_NEWS: um
# SEGUNDO registro, na MESMA tabela, pra um estagio INDEPENDENTE do mesmo
# documento - chave derivada da chave do resumo (mesma identidade de
# documento), status proprio. Nunca toca na linha da etapa 1 (resumo
# narrativo, que continua seguindo exatamente as regras de sempre via
# obter_resumo_com_cache) - uma falha de cota nas etapas posteriores nunca
# mais bloqueia nem derruba o resumo narrativo ja' bem sucedido, e uma
# proxima tentativa reprocessa SO' as etapas posteriores (nunca re-chama a
# IA pro resumo narrativo, ja' cacheado) - ver
# data/research/resumir.py:obter_resumo/_gerar_pos_narrativa.
ORIGEM_RESEARCH_POS_NARRATIVA = "research_pos_narrativa"


def chave_research_pos_narrativa(link: str) -> str:
    """Chave do registro do estagio POS-NARRATIVO (dados estruturados
    preco-alvo/recomendacao + extracao de premissas/projecoes/riscos +
    gate de verificacao de citacoes) de UM relatorio/live de Research -
    derivada de chave_research(link) (mesma identidade de documento),
    mesmo padrao de chave_imagem_news (derivada da chave do resumo)."""
    return hashlib.sha256(f"research_pos_narrativa:{chave_research(link)}".encode("utf-8")).hexdigest()

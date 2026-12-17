# -*- coding: utf-8 -*-
"""Persistencia dos itens de research no Supabase (tabela research_itens,
ver sql/research.sql). So metadados do relatorio + resumo por IA com
palavras proprias sao gravados - nunca o texto completo do relatorio
original."""

from datetime import datetime, timedelta, timezone

from data.supabase_client import obter_cliente

TTL_RECOLETA_MIN = 30
RETENCAO_DIAS = 5

# Tamanho do lote na consulta das versoes atuais feita por
# _versionar_antes_do_upsert. Bug real (auditoria 2026-11-26): o
# `select(...).in_("link", links)` era montado com TODOS os links do lote
# de uma vez e o PostgREST recebe o filtro `in` na QUERY STRING - numa
# coleta grande (CVM, ~700 documentos numa rodada; links de 100+
# caracteres cada) a URL estourava antes de sair da maquina
# (httpx.InvalidURL: "query too long", ou "JSON could not be generated"),
# a excecao caia no except de melhor-esforco e NENHUMA versao anterior era
# arquivada - silenciosamente, so' com um print no console. Dividir em
# lotes mantem cada URL curta; 150 links por consulta deixa a query
# string na casa de ~20 KB no pior caso realista, bem abaixo de qualquer
# limite de cliente/servidor.
_LOTE_CONSULTA_VERSIONAMENTO = 150

def _linha_para_item(linha: dict) -> dict:
    """Converte uma linha do banco pro mesmo formato que os coletores
    (data/research/genial.py etc.) retornam, mais resumo/modelo_resumo
    quando ja tiverem sido gerados."""
    return {
        "casa": linha["casa"], "titulo": linha["titulo"], "data": linha.get("data") or "",
        "autor": linha.get("autor") or "", "tipo": linha["tipo"],
        "tickers": linha.get("tickers") or [], "link": linha["link"],
        "resumo": linha.get("resumo"), "modelo_resumo": linha.get("modelo_resumo"),
        "preco_alvo": linha.get("preco_alvo"), "recomendacao": linha.get("recomendacao"),
        "coletado_em": linha.get("coletado_em"),
        # fase 3 (feed editorial NEWS+RESEARCH): timestamp completo de
        # publicacao, hoje so' preenchido pelas lives da Genial (ver
        # data/research/genial_lives.py) - None pras demais casas/linhas
        # coletadas antes dessa coluna existir (coluna pode nem existir
        # ainda no banco - .get() cobre os dois casos sem quebrar).
        "publicado_em": linha.get("publicado_em"),
    }


def listar_itens(casas: list) -> list | None:
    """Itens salvos das casas dadas (nomes, ex: 'Genial Analisa'), mais
    recentes primeiro. None se o banco estiver fora do ar."""
    if not casas:
        return []
    cliente = obter_cliente()
    if cliente is None:
        return None
    try:
        resp = (
            cliente.table("research_itens")
            .select("*")
            .in_("casa", casas)
            .order("data", desc=True)
            .execute()
        )
        return [_linha_para_item(r) for r in resp.data]
    except Exception as exc:
        print(f"[research.store] listar_itens({casas!r}) falhou: {exc!r}")
        return None


def listar_itens_historico(tickers: list) -> list | None:
    """Versoes ANTERIORES de itens de research arquivadas em
    research_itens_historico (ver _versionar_antes_do_upsert acima) que
    mencionam qualquer um dos `tickers` dados - mais recente primeiro
    (substituido_em). Diferente de listar_itens: aqui 'historico'
    significa 'versao SUBSTITUIDA do mesmo link' (titulo/data/
    recomendacao/preco_alvo mudaram numa recoleta), nao um snapshot
    periodico agendado (isso e' research_recomendacoes_historico, ver
    data/research/historico.py) - sao 2 tabelas/conceitos diferentes.

    Usado pela area de cobertura de research por ticker (ver
    data/research/comparador.py:cobertura_por_ticker) pra mostrar, por
    casa, QUANDO a recomendacao/preco-alvo dela mudou no passado - nunca
    inventa uma mudanca, so' le o que ja foi arquivado de verdade.

    None SO' quando o banco esta' fora do ar (distinto de [], que cobre
    tanto 'nenhuma versao arquivada pra esses tickers' quanto 'a tabela
    research_itens_historico ainda nao existe neste banco' - migracao
    sql/research_itens_historico.sql, ver docstring de salvar_itens -
    as duas sao degradacao CONHECIDA/documentada, nunca confundida com
    banco fora do ar)."""
    if not tickers:
        return []
    cliente = obter_cliente()
    if cliente is None:
        return None
    try:
        resp = (
            cliente.table("research_itens_historico")
            .select("*")
            .overlaps("tickers", tickers)
            .order("substituido_em", desc=True)
            .execute()
        )
        return resp.data
    except Exception as exc:
        if _erro_e_tabela_ausente(exc):
            print(
                f"[research.store] listar_itens_historico(tickers={tickers!r}): tabela "
                "research_itens_historico ainda nao existe neste banco (rode sql/"
                f"research_itens_historico.sql) - degradando pra [] : {exc!r}"
            )
            return []
        print(f"[research.store] listar_itens_historico(tickers={tickers!r}) falhou: {exc!r}")
        return None


def ultima_coleta_em(casa: str) -> datetime | None:
    """Timestamp da coleta mais recente salva pra uma casa. None se nao
    houver nenhum item salvo ou o banco estiver fora do ar."""
    cliente = obter_cliente()
    if cliente is None:
        return None
    try:
        resp = (
            cliente.table("research_itens")
            .select("coletado_em")
            .eq("casa", casa)
            .order("coletado_em", desc=True)
            .limit(1)
            .execute()
        )
        if not resp.data:
            return None
        return datetime.fromisoformat(resp.data[0]["coletado_em"])
    except Exception as exc:
        print(f"[research.store] ultima_coleta_em({casa!r}) falhou: {exc!r}")
        return None


def precisa_recoletar(casa: str, minutos: int = TTL_RECOLETA_MIN) -> bool:
    """True se a casa nunca foi coletada ou a ultima coleta salva tem mais
    de `minutos`. Se o banco estiver fora do ar (ultima_coleta_em -> None
    de forma indistinguivel de 'nunca coletado'), tambem retorna True -
    quem chama decide o que fazer se a coleta/gravacao falhar de novo."""
    ultima = ultima_coleta_em(casa)
    if ultima is None:
        return True
    return (datetime.now(timezone.utc) - ultima) > timedelta(minutes=minutos)


# Colunas ADITIVAS do contrato ampliado (auditoria de arquitetura
# 2026-11-12 - ver data/research/base.py, topo do modulo, pra que' serve
# cada uma) - podem nao existir ainda no banco de quem esta rodando (ver
# sql/research_itens_contrato_padrao.sql, PROPOSTO mas nunca aplicado por
# este agente). 'publicado_em' (fase 3) e' a mais antiga do grupo, mesmo
# padrao defensivo desde entao: so' entram no payload quando pelo menos 1
# item do LOTE realmente tiver o campo, e se o UPSERT falhar por causa
# delas, salvar_itens tenta de novo SEM elas antes de desistir - nunca
# quebra a coleta de TODAS as casas so' porque uma coluna nova ainda nao
# existe no banco de quem esta rodando.
_CAMPOS_AMPLIADOS_CONTRATO = (
    "publicado_em", "empresa", "setor", "preco_referencia", "horizonte",
    "texto_integral_disponivel",
)

# Campos que, se DIFERENTES do que ja' esta' salvo pro mesmo link,
# caracterizam uma "nova versao" do relatorio (ex: fonte corrigiu o
# titulo, ou repetiu o mesmo link com data de republicacao diferente) -
# usado so' por _arquivar_versao_anterior (ver docstring la'). Nao inclui
# 'autor'/'tickers' de proposito: variam menos e mudanca isolada neles
# tende a ser normalizacao de parsing, nao uma nova versao de conteudo.
_CAMPOS_VERSAO = ("titulo", "data")

# Sinais de texto que distinguem "tabela ainda nao existe" (migracao
# sql/research_itens_historico.sql proposta mas nao aplicada neste banco -
# caso CONHECIDO/documentado, degrada de proposito pra 'sem historico',
# nunca escala pra Saude dos Dados) de qualquer OUTRA falha real no
# INSERT (ex: payload invalido, conexao, RLS) - essa sim precisa virar
# sinal de verdade pra quem chama, nao so' um print perdido no console.
# Mesmo vocabulario/padrao ja usado em data/coletores_status.py,
# data/ia_cache.py e data/posicoes.py pra esse exato tipo de erro
# (postgrest-py/supabase-py nao garantem uma classe de excecao estavel
# por tipo de erro - so' o texto do corpo JSON e' consistente).
_SINAIS_TABELA_AUSENTE = ("pgrst205", "could not find the table", "schema cache")


def _texto_erro(erro: Exception) -> str:
    """Concatena toda informacao textual disponivel na excecao (str/repr
    e os atributos .code/.message/.details/.hint quando existirem, caso
    de postgrest.exceptions.APIError) num unico texto em lowercase - mesma
    funcao (duplicada de proposito, ver comentario de _SINAIS_TABELA_AUSENTE)
    usada em data/coletores_status.py."""
    partes = [str(erro), repr(erro)]
    for atributo in ("code", "message", "details", "hint"):
        valor = getattr(erro, atributo, None)
        if valor:
            partes.append(str(valor))
    return " ".join(partes).lower()


def _erro_e_tabela_ausente(erro: Exception) -> bool:
    return any(sinal in _texto_erro(erro) for sinal in _SINAIS_TABELA_AUSENTE)


def contar_duplicados(itens: list) -> int:
    """Quantos itens de `itens` tem um link JA' visto antes na MESMA
    lista (len(itens) - numero de links UNICOS) - metrica pura (ver
    data/research/__init__.py:coletar_casa), nunca usada pra decisao de
    persistencia (salvar_itens abaixo faz o dedup de verdade, por conta
    propria). Item sem 'link' e' ignorado (nunca lanca KeyError so' pra
    contar). [] -> 0."""
    if not itens:
        return 0
    links = [it.get("link") for it in itens if it.get("link")]
    return len(links) - len(set(links))


def salvar_itens(itens: list) -> tuple[bool, str | None]:
    """Upsert em lote por link. Devolve
    `(persistencia_ok, falha_versionamento)`.

    `falha_versionamento` e' None no caso normal e, quando nao e',
    descreve uma falha TOTAL do versionamento (ver
    _versionar_antes_do_upsert) - texto pronto pra quem chama repassar ao
    SEU registrar_tentativa. Vai no RETORNO de proposito, nunca num
    estado de modulo: a versao anterior desta correcao guardava a falha
    numa global consumida depois (store.consumir_falha_versionamento) e
    isso tinha 2 defeitos reais, achados na revisao independente da PR
    #367 - (1) quem nao consumisse (data/cvm.py) deixava o residuo pra
    tras e a PROXIMA casa de research reportava a falha do CVM como se
    fosse dela, atribuicao errada na SAUDE DOS DADOS; (2) o servidor
    Streamlit roda varias sessoes em threads do MESMO processo, que
    compartilham a global - duas coletas concorrentes (ex: aba CVM numa
    sessao e aba RESEARCH em outra) podiam sobrescrever/zerar o
    resultado uma da outra antes do consumo. Com a informacao no retorno,
    cada chamada carrega so' o proprio resultado e nao existe ordem de
    chamadas nem estado compartilhado pra dar errado.

    So envia as colunas de metadado (nunca
    resumo/modelo_resumo) - o upsert do PostgREST so mexe nas colunas
    presentes no payload, entao resumos ja salvos de uma coleta anterior
    nao sao apagados quando o item e' recoletado.

    Deduplica por link antes de enviar (mantem a ultima ocorrencia) - um
    upsert com o mesmo link repetido dentro do MESMO lote falha inteiro
    no Postgres ("ON CONFLICT DO UPDATE command cannot affect row a
    second time"); pode acontecer se a fonte listar o mesmo relatorio em
    mais de uma categoria (confirmado em teste com a XP).

    Colunas ADITIVAS do contrato ampliado (ver _CAMPOS_AMPLIADOS_CONTRATO)
    so' vao no payload quando pelo menos 1 item do lote tiver o campo - e
    se o UPSERT falhar por causa delas (Supabase do usuario ainda sem
    rodar a migracao proposta), tenta de novo SEM elas antes de desistir:
    nunca quebra a coleta de TODAS as casas so' porque uma coluna nova
    ainda nao existe no banco de quem esta rodando.

    Versionamento (auditoria de arquitetura 2026-11-12): ANTES do upsert,
    arquiva em research_itens_historico (tabela PROPOSTA, melhor esforco -
    ver _versionar_antes_do_upsert abaixo) a linha anterior de todo link
    cujo titulo/data vai mudar nesta coleta - uma nova versao de
    relatorio nunca mais sobrescreve a anterior em silencio total, mesmo
    antes da migracao ser aplicada (degrada pra 'sem historico', nunca
    pra 'upsert falhou')."""
    cliente = obter_cliente()
    if cliente is None:
        return False, None
    if not itens:
        return True, None
    itens = list({it["link"]: it for it in itens}.values())
    agora = datetime.now(timezone.utc).isoformat()

    falha_versionamento = _versionar_antes_do_upsert(cliente, itens)

    campos_presentes = [
        campo for campo in _CAMPOS_AMPLIADOS_CONTRATO
        if any(it.get(campo) not in (None, "") for it in itens)
    ]
    linhas = [
        {
            "link": it["link"], "casa": it["casa"], "titulo": it["titulo"],
            "data": it.get("data") or None, "autor": it.get("autor") or None,
            "tipo": it["tipo"], "tickers": it.get("tickers") or [],
            "coletado_em": agora,
            **{campo: it.get(campo) for campo in campos_presentes},
        }
        for it in itens
    ]
    try:
        cliente.table("research_itens").upsert(linhas, on_conflict="link").execute()
        return True, falha_versionamento
    except Exception as exc:
        if not campos_presentes:
            print(f"[research.store] salvar_itens falhou ({len(linhas)} linha(s)): {exc!r}")
            return False, falha_versionamento
        print(
            f"[research.store] salvar_itens falhou com {campos_presentes!r} presente(s) "
            f"({len(linhas)} linha(s)): {exc!r} - tentando de novo sem essas colunas"
        )
        linhas_legado = [{k: v for k, v in linha.items() if k not in campos_presentes} for linha in linhas]
        try:
            cliente.table("research_itens").upsert(linhas_legado, on_conflict="link").execute()
            return True, falha_versionamento
        except Exception as exc2:
            print(f"[research.store] salvar_itens falhou mesmo sem {campos_presentes!r}: {exc2!r}")
            return False, falha_versionamento


def _ler_versoes_atuais(cliente, links: list) -> tuple[list, int, int]:
    """Linhas atuais de research_itens pros `links` dados, consultadas em
    lotes de _LOTE_CONSULTA_VERSIONAMENTO (ver o comentario da constante:
    um unico `in_` com todos os links estourava a URL em coleta grande).

    Devolve (linhas, lotes_com_falha, total_de_lotes). Um lote que falha
    nunca derruba os outros - versionar as versoes anteriores que DERAM
    pra ler e' melhor que nao versionar nenhuma; o chamador usa a
    contagem pra saber se a falha foi total (ai' sim ela e' devolvida pra
    quem chamou, ver _versionar_antes_do_upsert/salvar_itens)."""
    linhas = []
    lotes_com_falha = 0
    total_lotes = 0
    for inicio in range(0, len(links), _LOTE_CONSULTA_VERSIONAMENTO):
        fatia = links[inicio:inicio + _LOTE_CONSULTA_VERSIONAMENTO]
        total_lotes += 1
        try:
            resp = cliente.table("research_itens").select("*").in_("link", fatia).execute()
            linhas.extend(resp.data or [])
        except Exception as exc:
            lotes_com_falha += 1
            print(
                f"[research.store] versionamento: leitura das versoes atuais falhou no lote "
                f"{total_lotes} ({len(fatia)} link(s)) (ignorado): {exc!r}"
            )
    return linhas, lotes_com_falha, total_lotes


def _versionar_antes_do_upsert(cliente, itens: list) -> str | None:
    """Implementacao real de _arquivar_versao_anterior (ver docstring de
    salvar_itens) - funcao separada (nao inline) pra poder ser testada
    isolada, mockando so' `cliente`. Melhor esforco SEMPRE: qualquer
    excecao (leitura OU escrita) nunca propaga - quem chama (salvar_itens)
    sempre segue pro upsert principal.

    Devolve None quando o versionamento foi normal (consultou e, se havia
    versao anterior pra arquivar, arquivou com sucesso - inclusive quando
    so' ALGUNS lotes de leitura falharam) ou quando a tabela de destino
    simplesmente ainda nao existe neste banco (caso CONHECIDO/documentado,
    ver sql/research_itens_historico.sql - degrada pra 'sem historico' de
    proposito, sem virar ruido repetido em Saude dos Dados). Devolve a
    descricao da falha (nao None) nos 2 casos REAIS: TODOS os lotes de
    leitura falharam, ou o INSERT falhou por qualquer motivo que nao seja
    'tabela ausente' (achado da auditoria 2026-12-01: antes desta correcao,
    falha de insert SEMPRE caia num print generico, nunca chegava a
    distinguir um motivo do outro nem a subir pelo retorno). Esse texto
    sobe pelo retorno de salvar_itens ate' quem tem o contexto pra
    registrar (nunca por estado de modulo - ver a docstring de salvar_itens
    pros 2 bugs que isso causava)."""
    links = [it["link"] for it in itens if it.get("link")]
    if not links:
        return None
    existentes, lotes_com_falha, total_lotes = _ler_versoes_atuais(cliente, links)
    falha = None
    if lotes_com_falha and lotes_com_falha == total_lotes:
        falha = (
            f"VERSIONAMENTO: consulta das versoes atuais falhou em {lotes_com_falha}/"
            f"{total_lotes} lote(s) de ate' {_LOTE_CONSULTA_VERSIONAMENTO} links "
            f"({len(links)} links no total) - nenhuma versao anterior foi arquivada "
            "nesta coleta (upsert principal nao foi afetado)"
        )
    if not existentes:
        return falha
    por_link_novo = {it["link"]: it for it in itens}
    agora = datetime.now(timezone.utc).isoformat()
    linhas_historico = []
    for anterior in existentes:
        novo = por_link_novo.get(anterior["link"])
        if novo is None:
            continue
        mudou = any((anterior.get(c) or None) != (novo.get(c) or None) for c in _CAMPOS_VERSAO)
        if not mudou:
            continue
        linhas_historico.append({
            "link": anterior["link"], "casa": anterior.get("casa"), "titulo": anterior.get("titulo"),
            "data": anterior.get("data"), "autor": anterior.get("autor"), "tipo": anterior.get("tipo"),
            "tickers": anterior.get("tickers") or [], "resumo": anterior.get("resumo"),
            "modelo_resumo": anterior.get("modelo_resumo"), "preco_alvo": anterior.get("preco_alvo"),
            "recomendacao": anterior.get("recomendacao"), "coletado_em": anterior.get("coletado_em"),
            "substituido_em": agora,
        })
    if not linhas_historico:
        return falha
    try:
        cliente.table("research_itens_historico").insert(linhas_historico).execute()
        print(f"[research.store] versionamento: {len(linhas_historico)} versao(oes) anterior(es) arquivada(s)")
    except Exception as exc:
        if _erro_e_tabela_ausente(exc):
            # Caso CONHECIDO/documentado (ver sql/research_itens_historico.sql
            # e docs/auditoria-research-news-20261201.md secao 2.1): a
            # migracao ainda nao foi aplicada neste banco especifico.
            # Versionamento e' aditivo/melhor-esforco por design - degrada
            # pra 'sem historico' sem bloquear o upsert principal, e SEM
            # escalar pra Saude dos Dados (seria o mesmo motivo repetido em
            # toda coleta, ruido puro, ate' a migracao ser aplicada) - mas
            # ainda assim fica um rastro real no log, nao so' um print
            # generico.
            print(
                "[research.store] versionamento: tabela research_itens_historico "
                f"ainda nao existe neste banco (rode sql/research_itens_historico.sql) - "
                f"{len(linhas_historico)} versao(oes) perdida(s) nesta coleta, ignorado: {exc!r}"
            )
        else:
            # Falha REAL (nao e' so' migracao pendente) - desde que a
            # tabela ja exista, isso nunca deveria acontecer no caminho
            # normal; nao pode mais morrer so' num print (achado da
            # auditoria 2026-12-01: por anos a unica causa possivel aqui
            # foi "tabela ausente", escondendo que o except nunca
            # distinguia um motivo do outro). Sobe pelo retorno, mesmo
            # mecanismo ja usado pra falha de LEITURA acima - quem chama
            # (data/research/__init__.py:coletar_casa) repassa pra
            # registrar_tentativa(parcial=True, erro=...).
            falha_insercao = (
                f"VERSIONAMENTO: insert em research_itens_historico falhou "
                f"({len(linhas_historico)} versao(oes) nao arquivada(s)) - {exc!r}"
            )
            print(f"[research.store] versionamento: {falha_insercao}")
            falha = falha or falha_insercao
    return falha


# Nord (data/research/nord.py) não tem RSS - descoberta é via sitemap/
# lastmod, com latência real de semanas a meses entre a publicação do
# post ('data') e o momento em que o coletor o encontra (confirmado com
# coleta real em 2026-11-02: 8 itens recém-coletados com 'data' 80-90
# dias atrás - cadência trimestral de resultado, não uma falha). Bug
# real encontrado na mesma auditoria: a regra de 'data velha' abaixo
# apagava esses itens na limpeza seguinte à própria coleta que os
# inseriu - o coletor reportava "8 itens, persistência OK" mas
# `research_itens` nunca tinha o registro correspondente por mais de
# ~1h. Pras demais casas (RSS, descoberta próxima da publicação) essa
# regra nunca pega item recém-coletado de verdade; pra Nord, SEMPRE
# pegaria - por isso essa casa é excluída da deleção por 'data velha',
# retendo pelos 5 dias de `coletado_em` normais (mesmo tempo de vida que
# as demais casas têm na prática).
_CASAS_RETENCAO_SO_POR_COLETA = {"Nord Research"}


def apagar_itens_antigos(dias: int = RETENCAO_DIAS) -> int:
    """Apaga da tabela research_itens os itens cuja DATA DE PUBLICACAO
    ('data') OU cujo COLETADO_EM tenham mais de `dias` dias - research e'
    conteudo perecivel, nao guarda historico longo. E' OR (nao AND)
    porque cobrem casos diferentes: 'data' velha pega um relatorio antigo
    que a fonte continua listando (coletado_em fica sempre fresco a cada
    recoleta, nunca dispararia sozinho pras casas com descoberta proxima
    da publicacao); 'coletado_em' velho pega um item que sumiu da fonte e
    parou de ser recoletado (poderia nao ter 'data' valida pra comparar).
    Casas em `_CASAS_RETENCAO_SO_POR_COLETA` (ver comentario acima) ficam
    de fora da deleção por 'data velha' - só saem pela regra de
    'coletado_em'. Rodado em duas chamadas separadas (nao um OR so' do
    PostgREST) pra nao arriscar apagar item com 'data' vazia so' por
    causa da comparacao textual. Retorna quantas linhas foram removidas
    ao todo, ou -1 se o banco estiver fora do ar."""
    cliente = obter_cliente()
    if cliente is None:
        return -1
    limite = datetime.now(timezone.utc) - timedelta(days=dias)
    limite_data = limite.strftime("%Y-%m-%d")
    limite_coletado = limite.isoformat()
    total = 0
    try:
        query = cliente.table("research_itens").delete().neq("data", "").lt("data", limite_data)
        for casa in _CASAS_RETENCAO_SO_POR_COLETA:
            query = query.neq("casa", casa)
        resp = query.execute()
        total += len(resp.data)
    except Exception as exc:
        print(f"[research.store] apagar_itens_antigos (filtro 'data' < {limite_data!r}) falhou: {exc!r}")
        return -1
    try:
        resp = cliente.table("research_itens").delete().lt("coletado_em", limite_coletado).execute()
        total += len(resp.data)
    except Exception as exc:
        print(f"[research.store] apagar_itens_antigos (filtro 'coletado_em' < {limite_coletado!r}) falhou: {exc!r}")
        return -1
    return total


# Tamanho de pagina pras consultas de lote abaixo (mesma defesa de
# _LOTE_CONSULTA_VERSIONAMENTO/_ler_versoes_atuais - uma unica pagina
# bastaria hoje, mas nenhuma das duas tabelas tem limite de crescimento
# garantido, e paginar desde o inicio evita reescrita quando passarem de
# alguns milhares de linhas).
_TAMANHO_PAGINA_LOTE = 1000


def listar_itens_por_tipo(tipo: str) -> list | None:
    """Itens de research_itens com `tipo` exato (ex: "ACOES"), paginado em
    lotes de _TAMANHO_PAGINA_LOTE - usado por jobs/research_premissas_lote.py
    pra selecionar candidatos a extracao de premissas em lote (ver
    data/research/resumir.py:_gerar_resumo/store.salvar_premissas, que so'
    roda pra tipo="ACOES" ou "LIVE"). So' os campos minimos necessarios
    pra selecionar e chamar obter_resumo (link/casa/titulo/tipo/tickers/
    data) - nunca o '*' completo, que incluiria resumo/preco_alvo/etc sem
    necessidade. None se o banco estiver fora do ar."""
    cliente = obter_cliente()
    if cliente is None:
        return None
    itens = []
    inicio = 0
    try:
        while True:
            resp = (
                cliente.table("research_itens")
                .select("link,casa,titulo,tipo,tickers,data")
                .eq("tipo", tipo)
                .range(inicio, inicio + _TAMANHO_PAGINA_LOTE - 1)
                .execute()
            )
            linhas = resp.data or []
            itens.extend(linhas)
            if len(linhas) < _TAMANHO_PAGINA_LOTE:
                break
            inicio += _TAMANHO_PAGINA_LOTE
    except Exception as exc:
        print(f"[research.store] listar_itens_por_tipo({tipo!r}) falhou: {exc!r}")
        return None
    return itens


# Texto literal (duplicado de proposito - mesmo padrao ja' usado neste
# arquivo pra _SINAIS_TABELA_AUSENTE, ver comentario la' em cima pro
# racional de duplicar em vez de importar) gravado em
# projecoes['_gate'][item]['motivo'] por data/research/resumir.py:
# verificar_e_filtrar_premissas quando a 4a chamada Groq da geracao (gate
# de citacao/verificacao, Fase 3/M3) falha nos 2 modelos (cota ou erro
# tecnico) - NUNCA quando uma afirmacao foi rejeitada por conteudo real
# (citacao fabricada, numero/periodo/indicador errado). resumir.py grava
# esse texto SEM acentos (confirmado lendo o f-string: "verificacao",
# "indisponivel", "geracao") - comparacao abaixo tambem sem acentos, de
# proposito, nunca abre mao de bater exatamente o texto real gravado.
_MARCADOR_GATE_INDISPONIVEL_POR_COTA = "verificacao por ia indisponivel"


def _linha_vazia_por_cota(linha: dict) -> bool:
    """True SO' se uma linha de research_premissas (1) nao tem NENHUM
    conteudo util (premissas/projecoes/riscos todos vazios, ignorando a
    chave reservada 'projecoes._gate' - ver resumir.py:_gerar_resumo) E
    (2) o gate de verificacao (projecoes['_gate']) de fato rodou E (3)
    TODA afirmacao submetida ao gate foi rejeitada pelo motivo exato de
    falha TEMPORARIA de verificacao por IA (cota/indisponibilidade),
    nunca por uma rejeicao de conteudo real.

    Achado real da auditoria de 2026-12-16 (ver docs/auditoria-fase3-
    integrada-m3-research-premissas-vazio-20261216.md secao 3): quando a
    4a chamada Groq (gate M3) bate em cota, a linha ainda e' persistida
    (tipo_documento/casa/titulo/etc nao dependem do gate) mas com
    premissas=[]/projecoes={}/riscos=[] - e como
    listar_links_premissas_existentes (abaixo) so' olhava "link existe
    ou nao", essa linha ficava marcada como concluida PRA SEMPRE, mesmo
    a cota se renovando no dia seguinte.

    Retorna False (nunca reabre) em qualquer ambiguidade: linha com
    conteudo real (mesmo parcial); linha vazia mas sem nenhum '_gate'
    (gate nunca rodou - ex: ACOES so' com preco_alvo/recomendacao, ou
    LIVE sem premissas/projecoes/riscos pra verificar; nao ha' sinal
    confiavel aqui pra saber se foi cota ou 'documento nao tinha nada
    pra extrair', e inventar esse criterio sem base no codigo real nao
    e' o pedido); ou linha vazia com '_gate' onde PELO MENOS UMA
    afirmacao foi rejeitada por motivo que NAO e' cota (citacao
    fabricada, numero/indicador/periodo errado) - essa rejeicao e' real
    e nunca deve ser reprocessada indefinidamente so' na esperanca de um
    resultado diferente pro MESMO texto-fonte."""
    projecoes = linha.get("projecoes") or {}
    projecoes_sem_gate = {k: v for k, v in projecoes.items() if k != "_gate"}
    tem_conteudo = bool(linha.get("premissas")) or bool(projecoes_sem_gate) or bool(linha.get("riscos"))
    if tem_conteudo:
        return False
    gate = projecoes.get("_gate")
    if not isinstance(gate, dict):
        return False
    entradas = list(gate.get("premissas") or [])
    entradas.extend((gate.get("projecoes") or {}).values())
    entradas.extend(gate.get("riscos") or [])
    if not entradas:
        return False
    return all(
        isinstance(e, dict) and _MARCADOR_GATE_INDISPONIVEL_POR_COTA in (e.get("motivo") or "").lower()
        for e in entradas
    )


def listar_links_premissas_existentes() -> set | None:
    """Conjunto de todo `link` ja' presente em research_premissas
    (biblioteca PERMANENTE, nunca apagada - ver salvar_premissas) COM
    conteudo que deve ser tratado como CONCLUIDO - usado por
    jobs/research_premissas_lote.py pra descobrir, por diferenca em
    memoria (PostgREST/Supabase nao expoe join arbitrario entre tabelas
    sem view/RPC dedicada), quais itens de research_itens AINDA precisam
    de extracao de premissas (ou precisam de uma NOVA tentativa - ver
    _linha_vazia_por_cota acima).

    Correcao de 2026-12-17 (ver docs/auditoria-fase3-integrada-m3-
    research-premissas-vazio-20261216.md secao 3): uma linha esvaziada
    pela 4a chamada Groq (gate de verificacao) batendo em cota NUNCA
    entra neste conjunto - fica de fora de proposito, pra
    _selecionar_pendentes (jobs/research_premissas_lote.py) tratar o
    link como AINDA pendente e tentar de novo na proxima execucao, em
    vez de ficar marcado como concluido pra sempre com conteudo vazio.
    Qualquer outra linha (conteudo real, ou vazia sem '_gate', ou vazia
    com rejeicao real de conteudo) continua neste conjunto exatamente
    como antes desta correcao.

    Paginado pelo mesmo motivo de listar_itens_por_tipo - tabela pequena
    hoje (2 linhas em producao, confirmado 2026-12-16), mas cresce
    ~10-15 linhas/dia pra sempre (nunca e' limpa) e nao deve exigir
    reescrita quando passar de alguns milhares. None se o banco estiver
    fora do ar."""
    cliente = obter_cliente()
    if cliente is None:
        return None
    todas_as_linhas = []
    inicio = 0
    try:
        while True:
            resp = (
                cliente.table("research_premissas")
                .select("link,premissas,projecoes,riscos")
                .range(inicio, inicio + _TAMANHO_PAGINA_LOTE - 1)
                .execute()
            )
            pagina = resp.data or []
            todas_as_linhas.extend(pagina)
            if len(pagina) < _TAMANHO_PAGINA_LOTE:
                break
            inicio += _TAMANHO_PAGINA_LOTE
    except Exception as exc:
        print(f"[research.store] listar_links_premissas_existentes() falhou: {exc!r}")
        return None
    return {
        linha["link"] for linha in todas_as_linhas
        if linha.get("link") and not _linha_vazia_por_cota(linha)
    }


def salvar_premissas(
    link: str, casa: str, titulo: str, tickers: list, data_publicacao,
    tipo_documento, premissas: list, projecoes: dict,
    recomendacao, preco_alvo, modelo, riscos: list = None,
) -> bool:
    """Upsert por link na tabela PERMANENTE research_premissas (ver
    sql/research_premissas.sql) - diferente de salvar_resumo (research_itens,
    apagada em 5 dias por apagar_itens_antigos), esta tabela nunca e'
    limpa: guarda so' a ESTRUTURA extraida por IA (tipo de documento,
    premissas da tese, projecoes citadas, riscos apontados) + metadado
    minimo (casa/titulo/tickers/data) pra o documento continuar
    identificavel mesmo depois que a linha original de research_itens
    tiver sido apagada. Nunca o texto completo do relatorio. True se
    salvou, False se o banco estiver fora do ar ou a escrita falhar.

    'riscos' (coluna aditiva nova, ver sql/research_premissas_riscos.sql)
    so' vai no payload quando informado - e se o UPSERT falhar por causa
    dela (Supabase do usuario ainda sem rodar essa migracao), tenta de
    novo SEM essa coluna antes de desistir: mesmo padrao ja usado em
    salvar_itens pra 'publicado_em' - nunca quebra premissas/projecoes/
    recomendacao so' porque uma coluna nova ainda nao existe no banco de
    quem esta rodando."""
    cliente = obter_cliente()
    if cliente is None:
        return False
    linha = {
        "link": link, "casa": casa, "titulo": titulo,
        "tickers": tickers or [], "data_publicacao": data_publicacao or None,
        "tipo_documento": tipo_documento, "premissas": premissas or [],
        "projecoes": projecoes or {}, "recomendacao": recomendacao,
        "preco_alvo": preco_alvo, "modelo_extracao": modelo,
    }
    if riscos is not None:
        linha["riscos"] = riscos
    try:
        cliente.table("research_premissas").upsert(linha, on_conflict="link").execute()
        return True
    except Exception as exc:
        if riscos is None:
            print(f"[research.store] salvar_premissas({link!r}) falhou: {exc!r}")
            return False
        print(
            f"[research.store] salvar_premissas({link!r}) falhou com 'riscos' presente: "
            f"{exc!r} - tentando de novo sem essa coluna"
        )
        try:
            cliente.table("research_premissas").upsert(
                {k: v for k, v in linha.items() if k != "riscos"}, on_conflict="link",
            ).execute()
            return True
        except Exception as exc2:
            print(f"[research.store] salvar_premissas({link!r}) falhou mesmo sem 'riscos': {exc2!r}")
            return False


def listar_premissas(tickers: list = None, casa=None) -> list | None:
    """Le a biblioteca PERMANENTE de premissas/projecoes (research_premissas)
    - diferente de listar_itens, nunca filtra por data/retencao (essa
    tabela nao perece). tickers filtra por qualquer overlap com a coluna
    tickers (array); casa filtra por casa - aceita `str` (1 casa exata,
    comportamento original, retrocompativel) OU `list[str]` (qualquer
    uma das casas da lista, via IN) OU None (todas). Mais recente
    primeiro (extraido_em). None se o banco estiver fora do ar - mesma
    convencao de listar_itens (distinguir de lista vazia)."""
    cliente = obter_cliente()
    if cliente is None:
        return None
    try:
        consulta = cliente.table("research_premissas").select("*")
        if tickers:
            consulta = consulta.overlaps("tickers", tickers)
        if isinstance(casa, (list, tuple, set)):
            if casa:
                consulta = consulta.in_("casa", list(casa))
        elif casa:
            consulta = consulta.eq("casa", casa)
        resp = consulta.order("extraido_em", desc=True).execute()
        return resp.data
    except Exception as exc:
        print(f"[research.store] listar_premissas(tickers={tickers!r}, casa={casa!r}) falhou: {exc!r}")
        return None


def salvar_resumo(link: str, resumo: str, modelo: str, preco_alvo: float = None, recomendacao: str = None) -> bool:
    """Grava o resumo (palavras proprias, nunca o texto original) de um
    item ja existente, mais preco_alvo/recomendacao quando extraidos
    (ver data/research/resumir.py:_extrair_dados_estruturados) - None
    grava None mesmo (nao omite a coluna), pra um resumo regerado sem
    preco-alvo identificado limpar um valor antigo que porventura exista.
    True se salvou."""
    cliente = obter_cliente()
    if cliente is None:
        return False
    try:
        cliente.table("research_itens").update(
            {"resumo": resumo, "modelo_resumo": modelo, "preco_alvo": preco_alvo, "recomendacao": recomendacao}
        ).eq("link", link).execute()
        return True
    except Exception as exc:
        print(f"[research.store] salvar_resumo({link!r}) falhou: {exc!r}")
        return False

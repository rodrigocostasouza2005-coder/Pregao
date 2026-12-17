# -*- coding: utf-8 -*-
"""Job incremental que fecha o gargalo real documentado em
docs/investigacao-viabilidade-extracao-lote-20261207.md e reconfirmado em
docs/auditoria-valuation-institucional-multiplos-research-20261211.md
(item 6): a extracao de premissas/projecoes por IA (data/research/
resumir.py:_gerar_resumo, so' tipo=="ACOES") hoje SO roda como efeito
colateral de alguem abrir o resumo de um item especifico na UI - grep
confirma que `obter_resumo` (unico caminho publico que chama
`_gerar_resumo`) so' e' chamado em 3 lugares, todos em
ui/research_tab.py (_abrir_resumo_live e _linha_relatorio, 2x) - nunca em
lote, nunca proativamente. Por isso `research_premissas` esta' em 0
linhas em producao hoje (confirmado via Supabase real, 2026-12-11).

Este job NAO duplica a extracao - chama exatamente
data.research.resumir.obter_resumo (mesma funcao/prompt/gate
anti-alucinacao/cache global que a UI ja' usa, inclusive o mesmo
`_chamar_groq_com_fallback` que ja' trata 429/cota graciosamente, ver
resumir.py:_chamar_groq). Este modulo so' decide PROATIVAMENTE quais
itens processar e quantos por execucao - nenhuma logica de prompt,
extracao ou persistencia e' reimplementada aqui.

Selecao: itens de research_itens com tipo=="ACOES" que AINDA nao tem
linha correspondente em research_premissas (join por link feito em
memoria - ver store.listar_itens_por_tipo/listar_links_premissas_existentes),
priorizados por estarem ou nao no universo de tickers que o
Comite/Valuation ja' cobre (config.IBOVESPA_SETORES - mesmo universo
usado por data/radar.py:comparaveis_setor e jobs/comite_noturno.py).
Dentro de cada grupo (coberto/nao coberto), mais recente primeiro.

Teto por execucao (ver TETO_ITENS_POR_EXECUCAO_PADRAO abaixo): a
investigacao mediu o limite real do tier gratuito da Groq em ~12-23
itens tipo=ACOES/dia, travado pelo TPD (tokens/dia), nao pelo RPD
(requisicoes/dia) - 200.000 TPD / ~8.600-15.900 tokens/item (NA EPOCA
dessa medicao, 3 chamadas Groq por item: resumo narrativo + dados
estruturados + premissas/projecoes, ver resumir.py:resumir_com_groq).

ATUALIZACAO (Fase 3, modulo M3, 2026-12-14): quando o item tem pelo
menos 1 premissa/projecao/risco extraido, resumir.py:_gerar_resumo agora
faz uma 4a chamada Groq (gate de citacao+verificacao determinista contra
alucinacao, ver resumir.py:verificar_e_filtrar_premissas e
data/research/qualidade_premissas.py) ANTES de gravar em
research_premissas - sem isso, premissas/projecoes/riscos eram gravados
sem NENHUMA checagem propria contra o texto-fonte (gap real confirmado
nesta missao). Isso consome MAIS tokens/item do que a medicao original
(~8.600-15.900) considerou - o TETO_ITENS_POR_EXECUCAO_PADRAO (12) NAO
foi remedido/alterado nesta missao (fora do escopo autorizado: "nao mude
horario/teto/concorrencia") - e' um risco residual documentado, nao
corrigido: o numero real de itens/dia cabivel no TPD pode ter caido um
pouco por causa da chamada extra. Se research_premissas_novas cair
visivelmente abaixo do historico depois desta mudanca, essa e' a causa
mais provavel a investigar primeiro (remedir TPD/item e, so' entao,
ajustar o teto - decisao de produto, nao deste PR). Usamos 12 (ponta
conservadora da faixa 10-15 pedida) porque esta MESMA chave Groq ja' e'
compartilhada com pregerar_resumos_news (data/news.py, ate' 25/execucao,
varias vezes por dia) e com a sintese de IA do Comite Noturno (ate' 20
tickers/noite) - mesmo risco de cota compartilhada ja' documentado na
investigacao (secao 8). O horario deste job (ver .github/workflows/
research-premissas-lote.yml) e' de madrugada, fora da janela de
coletores-nuvem.yml (seg-sex 07h-20h11 BRT) e de comite-noturno.yml
(19h45-20h49 BRT), pra minimizar a chance real de concorrencia pela
mesma cota diaria.

Nunca tenta "pegar tudo de uma vez" (lote unico provado inviavel pela
investigacao, secao 7 - bateria no TPD nos primeiros ~12-23 itens e
nunca terminaria) - sempre um recorte pequeno, sempre incremental,
executado 1x por dia. `research_premissas` vai crescer como amostra
parcial e continua, nunca como backfill completo do estoque de
research_itens (premissa de produto aceita, nao um bug deste job)."""
import os
import time

import config
from data.research import CASAS
from data.research import store
from data.research.resumir import obter_resumo

_TIPO_ELEGIVEL = "ACOES"
TETO_ITENS_POR_EXECUCAO_PADRAO = 12

# Espacamento padrao ENTRE itens (nao entre as 3 chamadas internas de UM
# item) - achado real desta missao (ver comentario no loop de executar()):
# sem pausa, itens em sequencia imediata batem em 429 por TPM bem antes do
# teto diario (TPD) real ser alcancado. 25s e' conservador (TPM e' por
# MINUTO, nao precisa dos 60s completos) mas deixa folga depois de uma
# chamada grande (~7.360 tokens pra um documento no limite de 12.000
# chars). O workflow (ver .github/workflows/research-premissas-lote.yml)
# tem timeout de 20min - 12 itens x (3 chamadas + 25s de pausa) cabe
# folgado nesse orcamento.
ESPACAMENTO_ENTRE_ITENS_S_PADRAO = 25

# casa -> funcao (link)->(texto, motivo_falha) - mesmo mapeamento que
# ui/research_tab.py:_EXTRATOR_POR_CASA usa pra chamar obter_resumo
# (algumas casas, ex: XP, precisam de extrator proprio por paywall -
# usar sempre o generico aqui processaria menos itens dessas casas sem
# necessidade, nunca gastaria cota de IA a mais: o extrator roda ANTES
# de qualquer chamada Groq).
_EXTRATOR_POR_CASA = {c["nome"]: c["extrator_texto"] for c in CASAS}


def _teto_itens_por_execucao() -> int:
    """Teto de itens tipo=ACOES processados por execucao deste job -
    variavel de ambiente RESEARCH_PREMISSAS_LOTE_TETO primeiro (GitHub
    Actions), st.secrets["research"]["premissas_lote_teto"] como
    fallback, TETO_ITENS_POR_EXECUCAO_PADRAO (12) quando nada configurado
    ou o valor configurado for invalido - mesmo padrao de
    config.limite_sinteses_ia_comite_por_noite()."""
    valor_env = os.getenv("RESEARCH_PREMISSAS_LOTE_TETO", "").strip()
    if valor_env:
        try:
            return max(1, int(valor_env))
        except ValueError:
            pass
    try:
        import streamlit as st
        valor_secrets = st.secrets.get("research", {}).get("premissas_lote_teto")
        if valor_secrets is not None:
            return max(1, int(valor_secrets))
    except Exception:
        pass
    return TETO_ITENS_POR_EXECUCAO_PADRAO


def _espacamento_entre_itens_s() -> int:
    """Segundos de pausa ENTRE itens (ver ESPACAMENTO_ENTRE_ITENS_S_PADRAO) -
    variavel de ambiente RESEARCH_PREMISSAS_LOTE_ESPACAMENTO_S primeiro,
    st.secrets["research"]["premissas_lote_espacamento_s"] como fallback,
    0 aceito explicitamente (permite desligar a pausa, ex: em teste com
    mock) - mesmo padrao de _teto_itens_por_execucao."""
    valor_env = os.getenv("RESEARCH_PREMISSAS_LOTE_ESPACAMENTO_S", "").strip()
    if valor_env:
        try:
            return max(0, int(valor_env))
        except ValueError:
            pass
    try:
        import streamlit as st
        valor_secrets = st.secrets.get("research", {}).get("premissas_lote_espacamento_s")
        if valor_secrets is not None:
            return max(0, int(valor_secrets))
    except Exception:
        pass
    return ESPACAMENTO_ENTRE_ITENS_S_PADRAO


def _ticker_no_universo_coberto(tickers: list | None) -> bool:
    """True se QUALQUER ticker do item estiver no universo que o
    Comite/Valuation ja' cobre (config.IBOVESPA_SETORES) - usado so' pra
    PRIORIZAR a ordem de processamento (ver _selecionar_pendentes), nunca
    pra excluir um item (um item fora do universo so' fica depois na
    fila, nunca e' descartado)."""
    universo = config.IBOVESPA_SETORES
    return any(t in universo for t in (tickers or []))


def _selecionar_pendentes(teto: int) -> tuple[list | None, dict]:
    """Candidatos tipo=ACOES sem research_premissas ainda (ou cuja linha
    existente foi esvaziada por falha TEMPORARIA de cota no gate de
    verificacao - ver store.listar_links_premissas_existentes/
    store._linha_vazia_por_cota, correcao de 2026-12-17 pro gap medido em
    docs/auditoria-fase3-integrada-m3-research-premissas-vazio-
    20261216.md secao 3), ordenados (cobertos pelo universo primeiro,
    mais recente primeiro dentro de cada grupo) e cortados no `teto`.
    `links_com_premissas` abaixo ja' vem filtrado por store (nunca inclui
    link esvaziado por cota) - esta funcao so' consome o conjunto, nao
    reimplementa a distincao rica/vazia. Retorna (selecionados, stats);
    selecionados=None se o Supabase estiver fora do ar em qualquer uma
    das 2 consultas (quem chama cancela a execucao nesse caso, nunca
    processa um subconjunto parcial sem saber o universo real)."""
    stats = {"candidatos_acoes": 0, "com_premissas_ja": 0, "pendentes_total": 0}
    itens = store.listar_itens_por_tipo(_TIPO_ELEGIVEL)
    if itens is None:
        return None, stats
    stats["candidatos_acoes"] = len(itens)

    links_com_premissas = store.listar_links_premissas_existentes()
    if links_com_premissas is None:
        return None, stats
    stats["com_premissas_ja"] = len(links_com_premissas)

    pendentes = [it for it in itens if it.get("link") not in links_com_premissas]
    stats["pendentes_total"] = len(pendentes)

    cobertos = sorted(
        (it for it in pendentes if _ticker_no_universo_coberto(it.get("tickers"))),
        key=lambda it: it.get("data") or "", reverse=True,
    )
    outros = sorted(
        (it for it in pendentes if not _ticker_no_universo_coberto(it.get("tickers"))),
        key=lambda it: it.get("data") or "", reverse=True,
    )
    return (cobertos + outros)[:teto], stats


def executar(teto: int = None) -> dict:
    """Processa ate' `teto` itens tipo=ACOES sem research_premissas ainda,
    chamando obter_resumo (mesma extracao sob-demanda ja' existente) pra
    cada um - nunca lanca excecao (cada item isolado em try/except, mesmo
    padrao de data/news.py:pregerar_resumos_news). Retorna stats pra
    log/telemetria:
    {"teto", "groq_configurado", "candidatos_acoes", "com_premissas_ja",
     "pendentes_total", "selecionados", "processados", "premissas_novas",
     "falhas", "motivos_falha" (dict motivo->contagem), "duracao_ms",
     "erro" (so' quando a execucao foi cancelada, ex: Supabase fora do
     ar)}."""
    teto = _teto_itens_por_execucao() if teto is None else max(1, int(teto))
    inicio = time.monotonic()
    stats = {
        "teto": teto, "selecionados": 0, "processados": 0, "premissas_novas": 0,
        "falhas": 0, "motivos_falha": {},
    }

    # Mesma checagem de pregerar_resumos_news: sem GROQ_API_KEY nao ha'
    # nada a fazer (nunca gera "0 processados, 0 falhas" como se tivesse
    # tentado e nao achado candidato - o motivo real e' credencial
    # ausente, fica explicito no stats/log).
    api_key, _ = config.obter_credenciais_groq()
    stats["groq_configurado"] = bool(api_key)
    if not api_key:
        print("[research_premissas_lote] GROQ_API_KEY ausente neste ambiente - execução cancelada.")
        stats["erro"] = "sem_credencial"
        return stats

    selecionados, stats_selecao = _selecionar_pendentes(teto)
    stats.update(stats_selecao)
    if selecionados is None:
        print("[research_premissas_lote] Supabase indisponível na seleção de pendentes - execução cancelada.")
        stats["erro"] = "supabase_indisponivel"
        return stats
    stats["selecionados"] = len(selecionados)

    print(
        f"[research_premissas_lote] candidatos_acoes={stats['candidatos_acoes']} "
        f"com_premissas_ja={stats['com_premissas_ja']} pendentes_total={stats['pendentes_total']} "
        f"selecionados={stats['selecionados']} teto={teto}"
    )

    links_selecionados = {it["link"] for it in selecionados if it.get("link")}

    for posicao, item in enumerate(selecionados):
        if posicao > 0:
            # Espacamento ENTRE itens (nao entre as 3 chamadas internas de
            # UM item, que resumir_com_groq ja' dispara em sequencia sem
            # pausa) - achado real desta missao (validacao com Groq real,
            # 2026-12-11): itens processados em sequencia imediata batem
            # em 429 por TPM (8.000 tokens/minuto, ver investigacao secao 5)
            # mesmo bem abaixo do teto DIARIO (TPD) - uma unica chamada de
            # resumo narrativo (~7.360 tokens pra um documento no limite
            # de 12.000 chars) ja' consome quase toda a janela do minuto.
            # ESPACAMENTO_ENTRE_ITENS_S da' tempo da janela de TPM girar
            # antes do proximo item - nao reduz o teto diario real (TPD
            # continua sendo o limite), so' evita desperdicar itens do
            # TETO_ITENS_POR_EXECUCAO_PADRAO em 429 evitavel. Nunca dorme
            # em teste (ver _ESPACAMENTO_ENTRE_ITENS_S_TESTE/monkeypatch).
            time.sleep(_espacamento_entre_itens_s())
        link = item.get("link")
        extrator = _EXTRATOR_POR_CASA.get(item.get("casa"))
        try:
            resultado = obter_resumo(
                link, item.get("titulo") or "", extrator_texto=extrator,
                casa=item.get("casa") or "", tipo=item.get("tipo") or "",
                tickers=item.get("tickers"), data_publicacao=item.get("data"),
            )
            stats["processados"] += 1
            if not resultado.get("resumo"):
                motivo = resultado.get("motivo_indisponivel") or "desconhecido"
                stats["falhas"] += 1
                stats["motivos_falha"][motivo] = stats["motivos_falha"].get(motivo, 0) + 1
                print(f"[research_premissas_lote] link={link!r} sem resumo: {motivo!r}")
        except Exception as exc:
            stats["processados"] += 1
            stats["falhas"] += 1
            stats["motivos_falha"]["excecao"] = stats["motivos_falha"].get("excecao", 0) + 1
            print(f"[research_premissas_lote] link={link!r} falhou com excecao: {exc!r}")

    # Confirma quantas premissas NOVAS de fato entraram em
    # research_premissas (nao presume pelo retorno de obter_resumo, que
    # nao informa se salvar_premissas rodou - ver docstring de
    # _gerar_resumo: so' grava quando encontra ALGUM campo real, e so'
    # pra tipo ACOES/LIVE). None (nao 0) quando a confirmacao em si falhar,
    # pra nunca reportar "0 premissas novas" como se fosse um fato
    # confirmado quando na verdade a consulta de confirmação falhou.
    links_com_premissas_depois = store.listar_links_premissas_existentes()
    if links_com_premissas_depois is not None:
        stats["premissas_novas"] = len(links_selecionados & links_com_premissas_depois)
    else:
        stats["premissas_novas"] = None
        print("[research_premissas_lote] aviso: não foi possível confirmar quantas premissas novas foram gravadas.")

    stats["duracao_ms"] = int((time.monotonic() - inicio) * 1000)
    print(
        f"[research_premissas_lote] processados={stats['processados']} "
        f"premissas_novas={stats['premissas_novas']} falhas={stats['falhas']} "
        f"motivos_falha={stats['motivos_falha']} duracao_ms={stats['duracao_ms']}"
    )
    return stats


if __name__ == "__main__":
    resultado = executar()
    raise SystemExit(1 if resultado.get("erro") else 0)

# -*- coding: utf-8 -*-
"""Histórico consultável de "debate" do Comitê (Fase E, pedido do
Rodrigo, docs/auditoria-valuation-autonomo-cenarios-20261130.md, seções
1.8/2.7/4). Puramente leitura: nenhuma coluna/tabela nova, nenhum motor
de cálculo novo - só agregação em Python sobre dado que
sql/coordenador_central.sql já grava (coordenador_analises.resultado,
jsonb) a cada análise concluída.

Dois sinais que hoje só vivem dentro do payload de UMA análise, sem
nenhuma consulta que olhe pra trás no tempo:

1. Bear Case Analyst (Fase D, data/coordenador_central/pareceres.py:
   _parecer_bear_case) - `recomendacao == "CASO CONTRÁRIO MONTADO"`
   quando ele teve pontos contrários e/ou cenário pessimista reais pra
   reaproveitar; `"INSUFICIENTE"` quando não teve nada pra montar o
   caso contrário (nunca fabrica argumento). Só conta como "parecer de
   Bear Case presente" quando o id "bear_case" existe na lista de
   analistas - análises de antes da Fase D (ea5ff72, 2026-11-30) nunca
   tiveram esse especialista, e contá-las como "sem material" seria
   enganoso (o especialista não existia ainda, não é que ele rodou e
   não achou nada).
2. Divergência entre os próprios especialistas do Comitê
   (data/coordenador_central/consolidacao.py:
   _divergencia_entre_analistas_comite, chave
   `divergencias.entre_analistas_comite`) - já existe desde a PR #372,
   antes da Fase D.

Reaproveita data/coordenador_central/persistencia.py:
listar_analises_por_ticker (já existente, já paginado/ordenado por
`iniciado_em desc`) - esta função NUNCA escreve, nunca chama o
Supabase diretamente, e nunca duplica a leitura paginada que
persistencia.py já resolveu."""

import streamlit as st

from data.coordenador_central.persistencia import listar_analises_por_ticker

# Mesma string literal gravada por pareceres.py:_parecer_bear_case
# (linha "recomendacao": "CASO CONTRÁRIO MONTADO") - não há constante
# exportada lá pra reaproveitar (ver IDS_ANALISTAS_COMITE, que é só a
# lista de ids, não de recomendações); duplicar a string aqui é mais
# seguro do que importar um literal solto de dentro de uma função
# privada de outro módulo.
_BEAR_CASE_RECOMENDACAO_COM_MATERIAL = "CASO CONTRÁRIO MONTADO"

# Mínimo de análises passadas com o sinal calculado antes de qualquer
# conclusão ser exibida - documentado aqui de propósito (pedido
# explícito do Rodrigo: nunca uma conclusão com N=1 ou N=0). Abaixo
# disso, "suficiente" vem False e a UI mostra ausência clara em vez de
# uma proporção que pareceria um padrão real com amostra de 1-2.
N_MINIMO_ANALISES_BEAR_CASE = 3
N_MINIMO_ANALISES_DIVERGENCIA = 3

# Teto de análises passadas consideradas por chamada - mesmo espírito
# do limite já usado por ui/visao_360_tab.py:_carregar_comite
# (listar_analises_por_ticker(ticker, limite=12)); histórico de debate
# é um indicador de padrão recente, não uma auditoria completa de todo
# o histórico do ticker.
LIMITE_PADRAO_ANALISES = 20


@st.cache_data(ttl=90, show_spinner=False)
def historico_debate_ticker(ticker: str, limite: int = LIMITE_PADRAO_ANALISES) -> dict | None:
    """Agregação de leitura sobre as últimas `limite` análises de
    `ticker` em coordenador_analises - zero escrita, zero coluna/tabela
    nova.

    Cacheada (`@st.cache_data(ttl=90, show_spinner=False)`, mesmo TTL
    usado por ui/visao_360_tab.py:_carregar_comite/_contexto_cacheado) -
    achado de revisão independente na PR #381 (Fase E): tanto
    _render_historico_bear_case quanto _render_historico_divergencia
    (ui/coordenador_tab.py) chamam esta função pro MESMO ticker dentro
    da mesma execução de render_consolidado, e cada chamada já computa
    internamente os dois sinais (bear_case e divergencia_comite) mesmo
    que o call site só use um - sem cache, a mesma consulta ao Supabase
    (listar_analises_por_ticker, até LIMITE_PADRAO_ANALISES linhas) era
    disparada redundantemente 2-4x por render (2x no Comitê, 2x na
    Visão 360, que reaproveita os mesmos renderizadores). O cache
    resolve por identidade de argumentos (ticker, limite) - mesmo
    ticker dentro do TTL de 90s devolve o dicionário já calculado, sem
    round-trip novo ao Supabase.

    Contrato de retorno (mesmo princípio de None-distinto-de-vazio que
    todo o resto de persistencia.py já usa):
    - None: a consulta ao Supabase falhou (indisponível) - não dá pra
      saber se há histórico ou não. Nunca confundir com "ticker nunca
      analisado".
    - dict: a consulta funcionou, mesmo que devolva 0 análises (ticker
      nunca analisado pelo Comitê) - nesse caso os blocos abaixo vêm
      com `n_analises_com_*=0` e `suficiente=False`.

    Dict devolvido:
    {
        "ticker": "PETR4",
        "n_analises_lidas": 12,       # linhas lidas de coordenador_analises (até `limite`)
        "n_resultados_validos": 10,   # dessas, quantas tinham `resultado` consolidado (jsonb não nulo)
        "bear_case": {
            "n_analises_com_parecer": 7,   # quantas dessas 10 já tinham o Bear Case Analyst (Fase D)
            "n_com_material": 4,           # recomendacao == "CASO CONTRÁRIO MONTADO"
            "n_sem_material": 3,           # recomendacao == "INSUFICIENTE" (sem contras/cenário pessimista pra reaproveitar)
            "suficiente": True,            # n_analises_com_parecer >= N_MINIMO_ANALISES_BEAR_CASE
            "minimo_necessario": 3,
        },
        "divergencia_comite": {
            "n_analises_com_calculo": 9,   # quantas tinham divergencias.entre_analistas_comite != None
            "n_divergente": 3,
            "n_convergente": 6,
            "suficiente": True,
            "minimo_necessario": 3,
        },
    }

    Nunca lança - mesma convenção de todo este pacote."""
    ticker = (ticker or "").strip().upper()
    if not ticker:
        return None

    try:
        analises = listar_analises_por_ticker(ticker, limite=limite)
    except Exception as exc:
        print(f"[coordenador_central] historico_debate_ticker falhou para {ticker}: {exc!r}")
        return None
    if analises is None:
        return None

    bear_com_material = 0
    bear_sem_material = 0
    divergente = 0
    convergente = 0
    n_resultados_validos = 0

    for linha in analises:
        resultado = (linha or {}).get("resultado")
        if not isinstance(resultado, dict):
            # EM_ANDAMENTO (sem resultado ainda) ou fallback mínimo de
            # persistencia.py:concluir_analise (UPDATE completo falhou,
            # resultado nunca foi salvo nesta linha) - não há nada pra
            # agregar aqui, e isso é distinto de "sem divergência"/"sem
            # material", nunca contado como 0 nos dois sinais.
            continue
        n_resultados_validos += 1

        analistas = ((resultado.get("pareceres_analistas") or {}).get("analistas")) or []
        bear_case = next((a for a in analistas if isinstance(a, dict) and a.get("id") == "bear_case"), None)
        if bear_case is not None:
            if bear_case.get("recomendacao") == _BEAR_CASE_RECOMENDACAO_COM_MATERIAL:
                bear_com_material += 1
            else:
                bear_sem_material += 1

        divergencia = (resultado.get("divergencias") or {}).get("entre_analistas_comite")
        if divergencia is not None:
            if divergencia.get("divergente"):
                divergente += 1
            else:
                convergente += 1

    n_bear_case = bear_com_material + bear_sem_material
    n_divergencia = divergente + convergente

    return {
        "ticker": ticker,
        "n_analises_lidas": len(analises),
        "n_resultados_validos": n_resultados_validos,
        "bear_case": {
            "n_analises_com_parecer": n_bear_case,
            "n_com_material": bear_com_material,
            "n_sem_material": bear_sem_material,
            "suficiente": n_bear_case >= N_MINIMO_ANALISES_BEAR_CASE,
            "minimo_necessario": N_MINIMO_ANALISES_BEAR_CASE,
        },
        "divergencia_comite": {
            "n_analises_com_calculo": n_divergencia,
            "n_divergente": divergente,
            "n_convergente": convergente,
            "suficiente": n_divergencia >= N_MINIMO_ANALISES_DIVERGENCIA,
            "minimo_necessario": N_MINIMO_ANALISES_DIVERGENCIA,
        },
    }

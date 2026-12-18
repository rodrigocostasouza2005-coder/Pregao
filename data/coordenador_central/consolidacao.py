# -*- coding: utf-8 -*-
"""Consolidação determinística dos resultados de especialistas (ver
executor.py) nas 7 seções pedidas pelo Rodrigo. ZERO chamada de IA nova
aqui - é composição/agregação sobre o que os especialistas já devolveram
(cada um, por sua vez, pode ou não ter usado IA internamente - isso já é
responsabilidade dele, não deste módulo).

Reaproveita a normalização de recomendação já existente em
data/research/comparador.py (_normalizar_recomendacao) pra comparar
recomendação entre especialistas diferentes - nunca duplica essa lógica.

Rótulos de tipo de evidência (FATO/CALCULO_INTERNO/ESTIMATIVA_TERCEIRO/
HIPOTESE_ANALISTA/DADO_INSUFICIENTE) são os MESMOS já usados em
data/radar.py - importados, nunca reinventados com nomes novos."""

from datetime import datetime, timezone
from math import isfinite

from data.radar import TIPO_CALCULO, TIPO_FATO, TIPO_INSUFICIENTE
from data.research.comparador import _normalizar_recomendacao
from data.coordenador_central.pareceres import montar_pareceres, montar_sinal_comite
from data.coordenador_central.valuation_setorial import METODO_PVP_GORDON

# Origem possível de `sinal_comite["preco_alvo_modelo"]` - o campo aceita
# dois métodos MUITO diferentes em força (um DCF real contra uma regra de
# três sobre o P/L mediano do setor) e, sem este marcador, nenhum
# consumidor consegue distingui-los. Ver o bloco que os atribui em
# `consolidar`.
ORIGEM_ALVO_DCF = "DCF"
ORIGEM_ALVO_PL_SETORIAL = "PL_SETORIAL"

CONFIANCA_ALTA = "ALTA"
CONFIANCA_MEDIA = "MEDIA"
CONFIANCA_BAIXA = "BAIXA"
CONFIANCA_INSUFICIENTE = "INSUFICIENTE"

# Rótulo de EXIBIÇÃO pro usuário final - os TIPO_* importados acima são
# constantes internas em CAIXA_COM_UNDERSCORE (ex: "CALCULO_INTERNO"),
# nunca pensadas pra aparecer cruas na tela. Mesmo texto já usado em
# ui/analises_tab.py:_ROTULO_EVIDENCIA (não importado de lá de propósito -
# data/ não deve depender de ui/; mantido em sincronia manualmente, são só
# 3 strings). Achado real na validação visual (2026-11-01): a conclusão
# do Coordenador mostrava "[CALCULO_INTERNO]" cru em vez de "[CÁLCULO
# INTERNO]" - inconsistente com o resto do app.
_ROTULO_EXIBICAO = {
    TIPO_FATO: "FATO",
    TIPO_CALCULO: "CÁLCULO INTERNO",
    TIPO_INSUFICIENTE: "DADO INSUFICIENTE",
}


def _rotulo(tipo: str) -> str:
    return _ROTULO_EXIBICAO.get(tipo, tipo)


def _numero(valor):
    """Normaliza um valor numerico finito; ausencia/invalidez vira None."""
    if valor is None or isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if isfinite(numero) else None


# ============================================================
# 1. Resumo executivo
# ============================================================

def _resumo_executivo(resultados: dict, ticker: str = None) -> str:
    acionados = {id_: r for id_, r in resultados.items() if not r.get("pulado")}
    disponiveis = sorted(id_ for id_, r in acionados.items() if r.get("disponivel"))
    indisponiveis = sorted(id_ for id_, r in acionados.items() if not r.get("disponivel"))

    partes = [f"Análise consolidada para {ticker}." if ticker else "Análise consolidada."]
    partes.append(f"{len(disponiveis)} de {len(acionados)} especialista(s) acionado(s) responderam com dado disponível.")
    if indisponiveis:
        partes.append(f"Indisponível nesta rodada: {', '.join(indisponiveis)}.")
    return " ".join(partes)


# ============================================================
# 2. Visão por especialista (tudo, exceto erro_tecnico - nunca exposto)
# ============================================================

def _visao_especialistas(resultados: dict) -> dict:
    return {
        id_: {k: v for k, v in r.items() if k != "erro_tecnico"}
        for id_, r in resultados.items()
    }


# ============================================================
# 3. Evidências consolidadas
# ============================================================

def _evidencias(resultados: dict) -> list:
    evidencias = []
    for especialista_id, r in sorted(resultados.items()):
        for e in (r.get("evidencias") or []):
            evidencias.append({**e, "especialista": especialista_id})
    return evidencias


# ============================================================
# 4. Divergências - duas checagens independentes, nunca misturadas:
#
# 4a. cross_comparador_memoria: cross-check entre comparador e
# memoria_research (MESMO tipo de dado - recomendação/preço-alvo por
# casa - vindo de DUAS fontes externas diferentes) - reaproveita a
# normalização de recomendação de data/research/comparador.py, nunca
# duplicada aqui.
#
# 4b. entre_analistas_comite: os PRÓPRIOS especialistas do Comitê
# (market_researcher/earnings_reviewer/valuation_comparables) podem
# chegar a recomendações opostas a partir dos MESMOS dados - isso nunca
# era exposto antes (cada parecer era só lido isoladamente na UI); essa
# checagem é puramente aritmética sobre o que montar_pareceres já
# calculou (nenhum novo dado, nenhuma IA), nunca decide qual
# especialista está certo, só torna a discordância visível e alimenta
# _confianca (ver abaixo) - um Comitê que discorda internamente não
# deveria soar "ALTA confiança" só porque todos responderam com dado.
# ============================================================

def _divergencia_cross_comparador_memoria(resultados: dict) -> dict | None:
    comparador = resultados.get("comparador") or {}
    memoria = resultados.get("memoria_research") or {}
    dados_comparador = comparador.get("dados") or {}
    dados_memoria = memoria.get("dados") or {}

    tabela = dados_comparador.get("tabela_comparativa") or []
    publicacoes_memoria = dados_memoria.get("resultados") or []
    if not tabela or not publicacoes_memoria:
        return None

    # mais recente primeiro por casa (buscar() já ordena por data desc
    # dentro do mesmo nível de origem) - guarda só a 1a (mais recente) por casa.
    por_casa_memoria = {}
    for pub in publicacoes_memoria:
        casa = pub.get("casa")
        if casa and casa not in por_casa_memoria:
            por_casa_memoria[casa] = pub

    divergencias = []
    for linha in tabela:
        casa = linha["casa"]
        pub = por_casa_memoria.get(casa)
        if not pub:
            continue

        categoria_comparador = linha.get("recomendacao_categoria")
        categoria_memoria = _normalizar_recomendacao(pub.get("recomendacao"))
        if categoria_comparador and categoria_memoria and categoria_comparador != categoria_memoria:
            divergencias.append({
                "casa": casa, "tipo": "qualitativa", "campo": "recomendacao",
                "comparador": linha.get("recomendacao_original"), "memoria_research": pub.get("recomendacao"),
            })

        preco_comparador, preco_memoria = linha.get("preco_alvo"), pub.get("preco_alvo")
        if (
            isinstance(preco_comparador, (int, float)) and not isinstance(preco_comparador, bool)
            and isinstance(preco_memoria, (int, float)) and not isinstance(preco_memoria, bool)
            and preco_comparador != preco_memoria
        ):
            divergencias.append({
                "casa": casa, "tipo": "numerica", "campo": "preco_alvo",
                "comparador": preco_comparador, "memoria_research": preco_memoria,
            })

    return {"n_casas_comparadas": len(tabela), "divergencias": divergencias}


def _divergencias(resultados: dict) -> dict:
    return {"cross_comparador_memoria": _divergencia_cross_comparador_memoria(resultados)}


# Recomendações numa escala comparável de direção (comprar/vender/neutro).
# Analistas fora dessa escala (ex: model_builder="MODELADO",
# valuation_reviewer="APROVADO"/"COM RESSALVAS") respondem perguntas
# diferentes (modelou? a revisão passou?) e nunca entram nesta checagem -
# comparar maçãs com laranjas produziria falso positivo de divergência.
#
# bear_case (Fase D, docs/auditoria-valuation-autonomo-cenarios-
# 20261130.md, pareceres.py:_parecer_bear_case) também fica DE FORA
# por desenho, não por acidente: "CASO CONTRÁRIO MONTADO"/"INSUFICIENTE"
# nunca batem com este conjunto. Ele é desenhado pra divergir SEMPRE
# (seu papel declarado é atacar a tese vencedora) - contá-lo aqui
# rebaixaria confiança por desenho, não por achado real, toda vez que
# ele tiver dado pra opinar. Teste de regressão:
# tests/test_coordenador_central_consolidacao.py:
# test_bear_case_nunca_entra_na_divergencia_entre_analistas.
_RECOMENDACOES_COMPARAVEIS = {"COMPRA", "VENDA", "NEUTRO"}


def _divergencia_entre_analistas_comite(pareceres: dict) -> dict | None:
    """Compara a recomendação dos especialistas do Comitê entre si (não
    contra fonte externa). None quando há menos de 2 analistas com
    recomendação na escala comparável - não há o que comparar. Nunca
    aponta quem está certo; só expõe a discordância com atribuição."""
    analistas = (pareceres or {}).get("analistas") or []
    comparaveis = [a for a in analistas if a.get("recomendacao") in _RECOMENDACOES_COMPARAVEIS]
    if len(comparaveis) < 2:
        return None

    categorias = {a["id"]: a["recomendacao"] for a in comparaveis}
    distintas = sorted(set(categorias.values()))
    divergente = len(distintas) > 1
    atribuicao = "; ".join(f"{id_}={rec}" for id_, rec in sorted(categorias.items()))
    resumo = (
        f"{len(comparaveis)} especialista(s) com recomendação comparável DIVERGEM entre si ({atribuicao})."
        if divergente else
        f"{len(comparaveis)} especialista(s) com recomendação comparável concordam em {distintas[0]} ({atribuicao})."
    )
    return {
        "n_analistas_comparados": len(comparaveis),
        "categorias": categorias,
        "divergente": divergente,
        "resumo": resumo,
    }


# ============================================================
# 5. Pontos de atenção - determinístico, nunca interpretação
# ============================================================

def _pontos_atencao(resultados: dict, divergencia_comite: dict | None = None) -> list:
    avisos = []
    for especialista_id, r in sorted(resultados.items()):
        if r.get("pulado"):
            avisos.append(f"{especialista_id}: não acionado ({r.get('resumo') or 'decisão do fluxo'}).")
        elif not r.get("disponivel"):
            avisos.append(f"{especialista_id}: indisponível ({r.get('motivo_indisponivel') or 'motivo não especificado'}).")
        elif not r.get("evidencias"):
            avisos.append(f"{especialista_id}: respondeu sem evidência/dado concreto nesta rodada.")

    dados_comparador = (resultados.get("comparador") or {}).get("dados") or {}
    dispersao = dados_comparador.get("dispersao_precos_alvo")
    if dispersao and dispersao.get("amostra_insuficiente"):
        avisos.append(f"comparador: {dispersao.get('resumo')}")

    if divergencia_comite and divergencia_comite.get("divergente"):
        avisos.append(f"comitê: {divergencia_comite['resumo']}")

    return avisos


# ============================================================
# 6. Conclusão - síntese curta e determinística, cada afirmação
# rotulada (FATO/CALCULO_INTERNO/DADO_INSUFICIENTE - ver data/radar.py).
# Nunca força uma conclusão quando os dados não permitem.
# ============================================================

def _conclusao(
    resultados: dict,
    divergencia_cross: dict | None,
    confianca: dict,
    divergencia_comite: dict | None = None,
) -> list:
    acionados = [r for r in resultados.values() if not r.get("pulado")]
    n_total = len(acionados)
    n_disponiveis = sum(1 for r in acionados if r.get("disponivel"))

    if n_disponiveis == 0:
        return [f"[{_rotulo(TIPO_INSUFICIENTE)}] Nenhum especialista acionado retornou dado disponível - não há base para qualquer conclusão."]

    linhas = [f"[{_rotulo(TIPO_FATO)}] {n_disponiveis} de {n_total} especialista(s) acionado(s) retornaram dado disponível."]

    if divergencia_cross and divergencia_cross.get("divergencias"):
        linhas.append(
            f"[{_rotulo(TIPO_FATO)}] Divergência identificada entre o comparador de casas e a memória de research em "
            f"{len(divergencia_cross['divergencias'])} ponto(s) (ver seção 'divergencias') - este módulo não "
            "infere qual fonte está correta."
        )

    if divergencia_comite and divergencia_comite.get("divergente"):
        linhas.append(
            f"[{_rotulo(TIPO_FATO)}] Os próprios especialistas do Comitê divergem entre si "
            f"({divergencia_comite['resumo']}) - ver 'divergencias.entre_analistas_comite'; este módulo não "
            "decide qual especialista está certo."
        )

    if confianca["categoria"] == CONFIANCA_INSUFICIENTE:
        linhas.append(f"[{_rotulo(TIPO_INSUFICIENTE)}] Evidência insuficiente para uma conclusão de investimento - ver 'pontos_atencao'.")
    else:
        linhas.append(
            f"[{_rotulo(TIPO_CALCULO)}] Confiança da consolidação classificada como {confianca['categoria']} com base na "
            "proporção de especialistas acionados que trouxeram evidência real (ver 'confianca')."
        )
    return linhas


# ============================================================
# 7. Confiança - categórico, NUNCA número de probabilidade sem
# calibração (proibido explicitamente pelo Rodrigo).
#
# Volume de evidência (quantos especialistas responderam com dado) e
# consenso de leitura (os especialistas concordam na direção) são
# perguntas DIFERENTES - antes só a primeira entrava na conta, então um
# Comitê onde todos responderam mas discordam entre si (ex:
# market_researcher=COMPRA, valuation_comparables=VENDA) podia soar
# "ALTA confiança" só por volume de resposta. Discordância real nunca
# some do cálculo agora: rebaixa ALTA para MEDIA explicitamente (nunca
# vira número, nunca decide quem está certo - só impede uma leitura de
# confiança que o próprio Comitê contradiz).
# ============================================================

def _confianca(resultados: dict, divergencia_comite: dict | None = None) -> dict:
    acionados = [r for r in resultados.values() if not r.get("pulado")]
    n_total = len(acionados)
    if n_total == 0:
        return {"categoria": CONFIANCA_INSUFICIENTE, "justificativa": "Nenhum especialista foi acionado nesta rodada."}

    n_com_evidencia = sum(1 for r in acionados if r.get("disponivel") and r.get("evidencias"))
    proporcao = n_com_evidencia / n_total

    if n_com_evidencia >= 2 and proporcao >= 0.75:
        categoria = CONFIANCA_ALTA
    elif proporcao >= 0.5:
        categoria = CONFIANCA_MEDIA
    elif n_com_evidencia >= 1:
        categoria = CONFIANCA_BAIXA
    else:
        categoria = CONFIANCA_INSUFICIENTE

    justificativa = f"{n_com_evidencia} de {n_total} especialista(s) acionado(s) trouxeram evidência real (não só resposta vazia)."

    if divergencia_comite and divergencia_comite.get("divergente") and categoria == CONFIANCA_ALTA:
        categoria = CONFIANCA_MEDIA
        justificativa += (
            " Rebaixada de ALTA para MEDIA: os próprios especialistas do Comitê divergem entre si "
            "(ver 'divergencias.entre_analistas_comite') - volume de evidência não substitui consenso de leitura."
        )

    return {"categoria": categoria, "justificativa": justificativa}


# Dimensões que data/research/sinal.py:calcular_sinal_comite sabe pontuar.
# Rótulo de exibição por chave interna - FONTE ÚNICA (a tela precisa poder
# dizer quais dimensões NÃO entraram no score, e pra isso precisa da lista
# completa, não só das que entraram). Nenhuma dimensão nova é inventada
# aqui: são exatamente as 7 que `dimensoes.add(...)` usa lá.
# A chave é o literal EXATO do campo "grupo" que _adicionar() grava em cada
# critério lá (ex.: "Geração de caixa"); o valor é o rótulo de exibição com
# o indicador que sustenta a dimensão. Casar pelo literal do grupo (e não
# por semelhança de texto) é o que mantém a lista de "não avaliadas"
# correta se um rótulo de exibição mudar.
#
# Este mapa DUPLICA, por natureza, os literais de `grupo` de
# data/research/sinal.py:calcular_sinal_comite - uma dimensão nova lá que
# não entre aqui sumiria silenciosamente de "dimensões não avaliadas",
# dando ao usuário a impressão de cobertura total (achado da revisão
# independente da PR #372). Importar de lá não resolve: `sinal.py` emite
# os literais inline, sem constante exportável, e extraí-los mudaria um
# módulo de decisão fora do escopo desta missão. O invariante (todo grupo
# emitido por sinal.py existe aqui) é testado em
# tests/test_coordenador_central_consolidacao.py.
_DIMENSOES_SCORE = {
    "Rentabilidade": "Rentabilidade (ROE)",
    "Margem": "Margem líquida",
    "Alavancagem": "Alavancagem (dívida líquida/EBITDA)",
    "Geração de caixa": "Geração de caixa (fluxo de caixa livre)",
    "Crescimento": "Crescimento de receita (série trimestral da CVM)",
    "Valuation relativo": "Valuation relativo (P/L contra a mediana do setor)",
    "Research independente": "Research independente (casas monitoradas)",
}


# Ordem de RIGOR das 4 categorias, da mais exigente pra menos. As duas
# confianças do consolidado usam critérios diferentes mas a MESMA escala
# de 4 rótulos, então são ordenáveis entre si. Explicitar a ordem é o que
# permite a tela AFIRMAR qual das duas é a mais rigorosa em vez de supor
# (achado da revisão independente da PR #372: a UI dizia "a exibida acima
# é a mais exigente das duas" sem que nada no código tivesse comparado as
# duas - afirmação que podia ser simplesmente falsa).
_RIGOR_CONFIANCA = {CONFIANCA_INSUFICIENTE: 0, CONFIANCA_BAIXA: 1, CONFIANCA_MEDIA: 2, CONFIANCA_ALTA: 3}


def _categoria_mais_exigente(*categorias):
    """A categoria de menor rigor entre as informadas (a mais exigente
    como leitura: é a que impõe mais cautela). Categoria desconhecida ou
    ausente é ignorada - nunca vira a resposta por acidente. None quando
    nenhuma das informadas é reconhecida."""
    conhecidas = [
        str(c).strip().upper() for c in categorias
        if c is not None and str(c).strip().upper() in _RIGOR_CONFIANCA
    ]
    if not conhecidas:
        return None
    return min(conhecidas, key=lambda c: _RIGOR_CONFIANCA[c])


def _qualificar_confianca(confianca: dict, sinal_comite: dict) -> dict:
    """Enriquece a confiança da consolidação com o que a tela precisa pra
    ser HONESTA sobre a convicção - sem tocar na categoria calculada.

    Resolve 2 achados reais da auditoria de integridade de 2026-11-28
    (evidência: análise persistida de BBSE3 de 2026-11-28T04:18):

    1. DUAS CONFIANÇAS DIVERGENTES COM O MESMO NOME no mesmo payload.
       `confianca["categoria"]` (esta seção: proporção de especialistas que
       trouxeram evidência real) devolvia BAIXA, enquanto
       `sinal_comite["confianca"]` (data/research/sinal.py: número de
       dimensões quantitativas avaliadas) devolvia MEDIA - para a MESMA
       análise. São perguntas diferentes e as duas respostas estão certas
       no seu próprio critério, mas o nome idêntico fazia consumidores
       diferentes lerem confianças diferentes sem saber: a Visão 360 lê
       `confianca["categoria"]` (BAIXA) e data/carteira_recomendada.py:310
       lê `sinal.get("confianca")` (MEDIA). Nenhuma das duas fórmulas muda
       aqui (é critério de produto, não bug): as duas passam a aparecer
       lado a lado, cada uma com o que mede, e a divergência fica marcada.

    2. VALUATION AUSENTE NÃO LIMITAVA A CONVICÇÃO (item 8 do pedido:
       "se valuation não estiver calculado, isso deve limitar
       explicitamente a convicção"). A categoria continua sendo a que a
       fórmula calculou - mas `limitacoes` passa a listar, de forma
       estruturada, o que a análise NÃO conseguiu sustentar. É o que
       permite à tela mostrar o limite de convicção sem que este módulo
       decida um rebaixamento de categoria que é decisão de produto.
    """
    categoria = confianca.get("categoria")
    categoria_score = str(sinal_comite.get("confianca") or "").upper() or None
    limitacoes = []
    # A limitação existe pra capturar "nenhum MODELO de valor rodou" - e o
    # fallback mecânico por P/L setorial não é um modelo de valor: é uma
    # regra de três sobre o múltiplo mediano dos pares, que herda o próprio
    # preço de mercado como insumo. Checar só `preco_alvo_modelo is None`
    # (comportamento até 2026-11-29) suprimia o aviso EXATAMENTE no caso
    # que ele foi criado pra cobrir - achado da 2a revisão independente da
    # PR #372, mesma raiz da ambiguidade de origem descrita em `consolidar`.
    origem_alvo = sinal_comite.get("origem_preco_alvo_modelo")
    if sinal_comite.get("preco_alvo_modelo") is None:
        limitacoes.append(
            "Nenhum preço justo próprio foi estimado nesta análise - a recomendação se apoia só em "
            "indicadores e não em uma medida de valor contra preço."
        )
    elif origem_alvo == ORIGEM_ALVO_PL_SETORIAL:
        limitacoes.append(
            "Nenhum modelo de valor próprio (DCF) rodou nesta análise - o preço justo exibido é uma "
            "estimativa por múltiplo relativo, que parte do preço de mercado atual e não o questiona."
        )
    if sinal_comite.get("preco_alvo_consenso") is None:
        limitacoes.append("Sem preço-alvo de consenso das casas para comparar com a leitura do Comitê.")
    grupos_avaliados = {
        str(c.get("grupo") or "") for c in (sinal_comite.get("criterios") or [])
    }
    nao_avaliadas = [
        rotulo for grupo, rotulo in _DIMENSOES_SCORE.items() if grupo not in grupos_avaliados
    ]
    return {
        **confianca,
        "categoria_score_quantitativo": categoria_score,
        "o_que_cada_confianca_mede": {
            "categoria": "proporção de especialistas acionados que trouxeram evidência real",
            "categoria_score_quantitativo": "número de dimensões quantitativas independentes que o score conseguiu avaliar",
        },
        "divergem_entre_si": bool(categoria and categoria_score and categoria != categoria_score),
        # Qual das duas de fato impõe mais cautela, comparada na escala
        # real (ver _RIGOR_CONFIANCA) - a tela usa este campo em vez de
        # afirmar por conta própria qual é a mais exigente.
        "categoria_mais_exigente": _categoria_mais_exigente(categoria, categoria_score),
        "limitacoes": limitacoes,
        "dimensoes_nao_avaliadas": nao_avaliadas,
    }


# ============================================================
# 8. Por que NÃO existe preço justo nesta análise
#
# Campo pedido na revisão estrutural de 2026-11-28: a tela mostrava
# "PREÇO JUSTO · DCF: não calculado" sem nunca dizer O QUE FALTA, embora
# os 3 caminhos de preço justo já reportem o motivo real, cada um no seu
# canto do payload. Esta função só COLETA esses motivos já existentes (um
# por caminho) - não classifica, não interpreta, não inventa motivo
# nenhum. Caminho que não deixou motivo rastreável não ganha frase: a
# lista vem menor, nunca preenchida com texto genérico.
# ============================================================

def _motivo_sem_preco_justo(analista_modelo: dict, analista_valuation: dict, resultados: dict) -> dict:
    """Motivos estruturados (1 por caminho de preço justo) de por que
    nenhum valor justo foi estimado nesta análise.

    Os 3 caminhos e de onde cada motivo JÁ vinha:
    - DCF do Model Builder: `campos_faltantes`/`tese` do parecer
      (data/coordenador_central/dcf.py recusa inventar WACC/crescimento).
    - Múltiplo relativo (P/L setorial): `comparativo_setorial.motivo`
      (data/radar.py:comparaveis_setor - ex.: "menos de 3 pares do setor
      com dado válido", que é o caso estrutural de BBSE3: o setor
      "Seguros" tem 3 papéis no universo, logo 2 pares, abaixo do mínimo).
    - Consenso das casas: contagem real de casas com preço-alvo publicado.
    """
    motivos = []
    faltantes = [str(c) for c in (analista_modelo.get("campos_faltantes") or []) if c]
    if faltantes:
        motivos.append({
            "caminho": "DCF (Model Builder)", "campos_faltantes": faltantes,
            "motivo": str(analista_modelo.get("tese") or "DCF indisponível."),
        })
    elif not _numero(analista_modelo.get("preco_alvo")):
        motivos.append({
            "caminho": "DCF (Model Builder)", "campos_faltantes": [],
            "motivo": str(analista_modelo.get("tese") or "DCF indisponível."),
        })

    setorial = ((resultados.get("analise_ticker") or {}).get("dados") or {}).get("comparativo_setorial") or {}
    if analista_valuation.get("preco_alvo_pl_setorial") is None and setorial.get("motivo"):
        motivos.append({
            "caminho": "Múltiplo relativo (P/L do setor)", "campos_faltantes": [],
            "motivo": str(setorial["motivo"]),
            "setor": setorial.get("setor"), "pares_considerados": setorial.get("pares_considerados"),
        })

    n_casas = (analista_valuation.get("n_casas_com_preco_alvo")
               if analista_valuation.get("n_casas_com_preco_alvo") is not None else 0)
    if analista_valuation.get("preco_alvo_consenso_research") is None:
        motivos.append({
            "caminho": "Consenso das casas de research", "campos_faltantes": [],
            "motivo": (
                "nenhuma casa monitorada publicou preço-alvo para este ativo"
                if not n_casas else
                f"apenas {n_casas} casa(s) com preço-alvo publicado - a mediana exige pelo menos 2"
            ),
            "n_casas_com_preco_alvo": n_casas,
        })
    return {"motivos": motivos, "n_caminhos_bloqueados": len(motivos)}


# ============================================================
# API pública
# ============================================================

def consolidar(resultados: dict, ticker: str = None) -> dict:
    """Consolida os resultados (dict especialista_id -> resultado padrão
    de executor.py) nas 7 seções pedidas + o `ticker` da análise (chave
    de conveniência pro cabeçalho da UI - ver ui/coordenador_tab.py,
    achado real 2026-11-11: o ticker só existia dentro de
    pareceres_analistas, a análise consolidada nunca identificava a
    empresa no próprio topo). Sempre devolve essas 8 chaves, mesmo quando
    `resultados` está vazio (todas as seções degradam pra um estado
    explícito de "sem dado", nunca omitidas)."""
    divergencia_cross = _divergencia_cross_comparador_memoria(resultados)
    pareceres = montar_pareceres(resultados, ticker=ticker)
    divergencia_comite = _divergencia_entre_analistas_comite(pareceres)
    confianca = _confianca(resultados, divergencia_comite)
    sinal_comite = montar_sinal_comite(resultados)
    analista_valuation = next(
        (a for a in pareceres.get("analistas", []) if a.get("id") == "valuation_comparables"), {}
    )
    analista_modelo = next(
        (a for a in pareceres.get("analistas", []) if a.get("id") == "model_builder"), {}
    )
    alvo_consenso = pareceres.get("preco_alvo_consenso") or {}
    cenario_base_modelo = (analista_modelo.get("cenarios") or {}).get("base") or {}
    # O DCF do Model Builder tem prioridade. Sem DCF, preserva-se no
    # campo legado a estimativa mecânica por P/L setorial do parecer de
    # valuation, sempre acompanhada do rótulo que impede tratá-la como DCF.
    #
    # `preco_alvo_modelo` é AMBÍGUO por natureza: o mesmo campo carrega um
    # preço justo de DCF real OU a estimativa mecânica por P/L setorial, e
    # até 2026-11-29 nada no payload dizia qual dos dois. Essa ambiguidade
    # foi a raiz de 3 defeitos distintos encontrados na 2a revisão
    # independente da PR #372:
    #   - o Resumo da Visão 360 mostrava o MESMO número duas vezes, uma
    #     atribuída a "Model Builder"/"DCF vs. cotação" e outra, correta,
    #     como "P/L setorial" - 1 proxy fraco parecendo 2 métodos
    #     independentes convergindo;
    #   - `_qualificar_confianca` suprimia a limitação "nenhum preço justo
    #     próprio foi estimado" justamente quando o DCF NÃO rodou;
    #   - a seção de Cenários (e os campos faltantes do DCF) sumia quando
    #     o fallback preenchia o campo, escondendo do analista QUAIS
    #     premissas destravariam o DCF real.
    # A correção é expor a ORIGEM junto do valor, uma vez, aqui - em vez de
    # cada consumidor tentar reconstruí-la (e errar de um jeito diferente).
    alvo_modelo = cenario_base_modelo.get("preco_alvo")
    upside_modelo = cenario_base_modelo.get("upside_pct")
    metodo_modelo = analista_modelo.get("preco_alvo_rotulo")
    origem_modelo = ORIGEM_ALVO_DCF if alvo_modelo is not None else None
    if alvo_modelo is None:
        alvo_modelo = analista_valuation.get("preco_alvo")
        upside_modelo = analista_valuation.get("upside_pct")
        metodo_modelo = analista_valuation.get("preco_alvo_rotulo")
        if alvo_modelo is not None:
            # `_parecer_valuation` também calcula um DCF próprio quando
            # recebe premissas explícitas; só é fallback mecânico quando
            # esse DCF NÃO ficou disponível (ver pareceres.py).
            origem_modelo = (
                ORIGEM_ALVO_DCF if (analista_valuation.get("dcf") or {}).get("disponivel")
                else ORIGEM_ALVO_PL_SETORIAL
            )
    sinal_comite["preco_alvo_modelo"] = (
        alvo_modelo if alvo_modelo is not None else analista_modelo.get("preco_alvo")
    )
    sinal_comite["origem_preco_alvo_modelo"] = (
        origem_modelo if sinal_comite["preco_alvo_modelo"] is not None else None
    )
    fundamentos_sinal = ((resultados.get("analise_ticker") or {}).get("dados") or {}).get("fundamentos") or {}
    sinal_comite["moeda_preco_alvo_modelo"] = fundamentos_sinal.get("moeda") or "R$"
    sinal_comite["upside_modelo_pct"] = _numero(upside_modelo if upside_modelo is not None else analista_modelo.get("upside_pct"))
    # BUG CORRIGIDO (auditoria de integridade analítica 2026-11-28, achado
    # com dado REAL de produção de BBSE3): `metodo_preco_alvo_modelo` vinha
    # SEMPRE preenchido, inclusive quando NENHUM preço justo foi calculado -
    # os dois `preco_alvo_rotulo` de data/coordenador_central/pareceres.py
    # são strings LITERAIS fixas no dict do analista ("Preço-alvo do
    # cenário-base calculado pelo Model Builder." e "Estimativa mecânica por
    # P/L setorial; DCF indisponível..."), não dependem de o preço existir.
    # Resultado medido em BBSE3 (análise de 2026-11-28T04:18): preco_alvo_
    # modelo=None, preco_alvo_pl_setorial=None e, ainda assim, metodo_preco_
    # alvo_modelo="Estimativa mecânica por P/L setorial..." - um rótulo de
    # método descrevendo um preço que não existe. Um rótulo de metodologia
    # sem o número correspondente é pior que a ausência: sugere que o cálculo
    # foi feito. Agora o rótulo só existe junto do preço, e a AUSÊNCIA ganha
    # um campo próprio e estruturado (`motivo_preco_alvo_modelo`) com o
    # motivo REAL que os especialistas já reportaram - é o que a tela precisa
    # pra dizer "o que falta pro valuation" em vez de só "não calculado".
    tem_alvo_modelo = sinal_comite["preco_alvo_modelo"] is not None
    sinal_comite["metodo_preco_alvo_modelo"] = metodo_modelo if tem_alvo_modelo else None
    # O motivo passa a ser calculado SEMPRE que o DCF real não rodou -
    # não só quando nenhum preço existe. "O fallback por P/L preencheu o
    # campo" e "quais premissas destravariam o DCF" são informações
    # COMPLEMENTARES, não mutuamente exclusivas: suprimir a segunda porque
    # a primeira aconteceu tirava do analista justamente a lista de inputs
    # que faltam (WACC, crescimento...) - achado da 2a revisão
    # independente da PR #372. Só quando o DCF de fato rodou é que não há
    # bloqueio nenhum a reportar.
    sinal_comite["motivo_preco_alvo_modelo"] = (
        None if origem_modelo == ORIGEM_ALVO_DCF
        else _motivo_sem_preco_justo(analista_modelo, analista_valuation, resultados)
    )
    sinal_comite["preco_alvo_pl_setorial"] = analista_valuation.get("preco_alvo_pl_setorial")
    sinal_comite["upside_pl_setorial_pct"] = analista_valuation.get("upside_pl_setorial_pct")
    sinal_comite["preco_alvo_consenso"] = alvo_consenso.get("mediana")
    sinal_comite["upside_consenso_pct"] = alvo_consenso.get("upside_pct")
    # Preço atual + data de referência da cotação (data/radar.py:linha_valuation)
    # - campo pedido explicitamente pro cabeçalho da análise (ui/coordenador_tab.py);
    # já existia em fundamentos_sinal, só nunca tinha sido propagado pro
    # consolidado (achado real, auditoria 2026-11-11).
    sinal_comite["preco_atual"] = _numero(fundamentos_sinal.get("preco"))
    sinal_comite["preco_atual_consultado_em"] = fundamentos_sinal.get("consultado_em")
    # Campos pedidos na auditoria noturna 2026-11-12 (Rodrigo: recomendação
    # final precisa trazer data da análise e horizonte explícitos, não só
    # implícitos em texto corrido) - nenhum dado novo inventado, só
    # expostos como campos estruturados dentro de sinal_comite (nunca no
    # nível raiz do consolidado, pra não alterar o contrato das 8 seções
    # já fixado em testes - ver test_coordenador_central_consolidacao.py).
    # data_analise = quando ESTA consolidação rodou (não é a data dos
    # dados em si, que varia por fonte e já aparece em cada evidência/
    # parecer individualmente - ex.: preco_atual_consultado_em acima).
    sinal_comite["data_analise"] = datetime.now(timezone.utc).isoformat()
    # metodo_valuation_modelo (2026-11-29, premissas automáticas sempre
    # presentes): DCF_FCFF/PVP_GORDON/None - ui/coordenador_tab.py usa
    # este campo pra rotular corretamente o "Alvo — Model Builder (...)"
    # no cabeçalho da análise (achado real, validação visual com BBSE3:
    # o rótulo ficava fixo em "(DCF)" mesmo quando o preço vinha do P/VP
    # justificado de Gordon).
    sinal_comite["metodo_valuation_modelo"] = (
        analista_modelo.get("metodo_valuation") if tem_alvo_modelo else None
    )
    # horizonte_dcf só é preenchido quando o Model Builder de fato calculou
    # (cenario_base_modelo não vazio) - None nunca é confundido com "5
    # anos" quando o DCF foi pulado/indisponível (ver fluxos.py:
    # analisar_ticker, model_builder só roda com premissas_dcf explícitas).
    # 2026-11-29 (premissas automáticas sempre presentes, modelo setorial):
    # "5 anos de fluxo de caixa explícito" só descreve o DCF de FCFF - pra
    # instituição financeira/seguradora (P/VP justificado de Gordon, ver
    # data/coordenador_central/valuation_setorial.py), não há projeção
    # explícita nenhuma (é um múltiplo de perpetuidade direto), então o
    # texto precisa descrever o método real usado, não assumir DCF sempre.
    sinal_comite["horizonte_dcf"] = (
        (
            "P/VP justificado por rentabilidade (perpetuidade - Gordon), sem projeção explícita de anos"
            if analista_modelo.get("metodo_valuation") == METODO_PVP_GORDON
            else "5 anos de fluxo de caixa explícito + valor terminal (Gordon Growth)"
        )
        if cenario_base_modelo else None
    )
    # Os 3 preços de referência num ÚNICO campo estruturado, cada um já com
    # o seu potencial - pedido explícito desta missão ("mover qualquer
    # cálculo de upside/potencial que hoje é feito na camada de UI pra a
    # camada de consolidação, expondo como campo do resultado, não
    # recalculado na tela").
    #
    # O que isto corrige (achado real): ui/visao_360_tab.py:
    # _render_potencial_referencias recalculava o potencial do P/L setorial
    # e do consenso com `linha_valuation["preco"]` - a cotação de AGORA -
    # enquanto `upside_pl_setorial_pct`/`upside_consenso_pct` já existiam
    # calculados contra `preco_atual`, a cotação da DATA DA ANÁLISE. Dois
    # potenciais diferentes para o mesmo preço-alvo na mesma tela, com
    # data-base diferente e sem nada dizendo isso ao usuário. Agora existe
    # UMA fonte: o potencial sempre acompanha o preço de referência contra
    # o qual foi medido (`preco_base`/`preco_base_em`), e nenhuma camada de
    # UI precisa dividir dois números para descobrir isso.
    # `duplica` marca a referência cujo número é o MESMO de outra linha
    # desta lista (ver a ambiguidade de origem no topo de `consolidar`):
    # sem DCF, "modelo" recebe exatamente o valor de "pl_setorial". Quem
    # exibe precisa saber disso pra não mostrar 1 proxy fraco duas vezes,
    # como se fossem 2 métodos independentes chegando ao mesmo preço.
    duplica_pl = origem_modelo == ORIGEM_ALVO_PL_SETORIAL
    sinal_comite["precos_referencia"] = [
        {
            "chave": "modelo",
            "rotulo": ("Preço justo (mesma estimativa por P/L setorial abaixo)" if duplica_pl
                       else "Preço justo (modelo próprio)"),
            "preco_alvo": sinal_comite["preco_alvo_modelo"],
            "upside_pct": sinal_comite["upside_modelo_pct"],
            "metodo": sinal_comite["metodo_preco_alvo_modelo"],
            "origem": ("mesma estimativa mecânica por P/L setorial, repetida aqui" if duplica_pl
                       else "modelo interno do PREGÃO"),
            "duplica": "pl_setorial" if duplica_pl else None,
        },
        {
            "chave": "pl_setorial", "rotulo": "Referência por múltiplo relativo (P/L do setor)",
            "preco_alvo": sinal_comite["preco_alvo_pl_setorial"],
            "upside_pct": _numero(sinal_comite["upside_pl_setorial_pct"]),
            "metodo": ("Cotação × P/L mediano do setor ÷ P/L atual (lucro por ação implícito constante)"
                       if sinal_comite["preco_alvo_pl_setorial"] is not None else None),
            "origem": "cálculo interno sobre múltiplo de pares",
            "duplica": None,
        },
        {
            "chave": "consenso", "rotulo": "Consenso das casas de research",
            "preco_alvo": sinal_comite["preco_alvo_consenso"],
            "upside_pct": _numero(sinal_comite["upside_consenso_pct"]),
            "metodo": ("Mediana dos preços-alvo publicados pelas casas monitoradas"
                       if sinal_comite["preco_alvo_consenso"] is not None else None),
            "origem": "estimativa de terceiro",
            "duplica": None,
        },
    ]
    for referencia in sinal_comite["precos_referencia"]:
        referencia["preco_base"] = sinal_comite["preco_atual"]
        referencia["preco_base_em"] = sinal_comite["preco_atual_consultado_em"]
    return {
        "ticker": ticker,
        "resumo_executivo": _resumo_executivo(resultados, ticker),
        "visao_especialistas": _visao_especialistas(resultados),
        "evidencias": _evidencias(resultados),
        "divergencias": {
            "cross_comparador_memoria": divergencia_cross,
            "entre_analistas_comite": divergencia_comite,
        },
        "pontos_atencao": _pontos_atencao(resultados, divergencia_comite),
        "conclusao": _conclusao(resultados, divergencia_cross, confianca, divergencia_comite),
        "confianca": _qualificar_confianca(confianca, sinal_comite),
        "pareceres_analistas": pareceres,
        "sinal_comite": sinal_comite,
    }


# ============================================================
# Resumo executivo DETALHADO (missão "Visão 360 - expor dados ocultos",
# 2026-12-18, item 5 do pedido do Rodrigo). `_resumo_executivo` acima
# continua EXATAMENTE como estava (contrato e testes já fixados,
# consumida por ui/visao_360_tab.py e jobs/export_excel.py) - só conta
# "N de M especialista(s) acionado(s) responderam com dado disponível",
# nunca uma síntese de tese/riscos/qualidade/avaliação.
#
# POR QUE É UMA FUNÇÃO SEPARADA, CHAMADA DE FORA DE `consolidar()`
# -------------------------------------------------------------------
# `consolidar()` roda ANTES de `data/coordenador_central/fluxos.py:
# _anexar_dcf_operacional`/`_anexar_contexto_setorial` (que só existem
# depois que `consolidar()` já devolveu `consolidado`) - então
# `_resumo_executivo` (chamada DENTRO de `consolidar()`) nunca teve
# acesso ao DCF operacional, aos red flags de qualidade contábil nem ao
# reverse DCF. Em vez de reestruturar a ordem de `fluxos.analisar_ticker`
# (fora de escopo desta missão - "não faça refatoração arquitetural
# ampla"), esta função recebe o `consolidado` JÁ COMPLETO (depois de
# todas as camadas aditivas) e só LÊ o que já está nele - mesmo padrão
# aditivo de `_anexar_dcf_operacional`/`_anexar_contexto_setorial`, só
# que do lado de consolidacao.py: quem chama (fluxos.py) grava o
# resultado em `consolidado['resumo_executivo_detalhado']`.
#
# 100% DETERMINÍSTICO - ZERO CHAMADA DE IA NOVA (decisão explícita do
# pedido, "não precisa e idealmente não deve"): todo campo abaixo é
# leitura/formatação de números e textos que outros módulos já
# calcularam (sinal_comite, confianca, pareceres_analistas, dcf_
# operacional, alertas_qualidade, reverse_dcf) - nenhuma frase nova é
# "gerada", só montada a partir de template + dado real. Quando dois
# motores de preço-alvo divergem de verdade (caso real documentado:
# RADL3, R$1,61 no motor operacional vs R$8,17 no agregado - ver
# docs/fase2-confiabilidade-valuation-relatorio-final-20261214.md),
# `divergencias_entre_modelos` relata os DOIS números lado a lado,
# nunca escolhe um nem calcula uma média - ver `_divergencia_modelos`.
# ============================================================

# Divergência percentual acima da qual os dois motores de preço-alvo
# (agregado × operacional) deixam de ser "leituras próximas o bastante
# pra não precisar de destaque" e passam a ser citadas explicitamente no
# resumo. 30% é a ordem de grandeza do caso real documentado (RADL3:
# R$1,61 vs R$8,17 = -80%) - longe de qualquer ruído de arredondamento
# entre dois modelos com premissas genuinamente diferentes (Ke puro
# sobre FCFE líquido de dívida zerada x WACC completo sobre FCFF com
# dívida real, ver docstring de data/coordenador_central/
# premissas_operacional.py). Abaixo deste limiar os dois números ainda
# aparecem no resumo (nunca escondidos), só sem o rótulo de alerta.
_LIMIAR_DIVERGENCIA_MODELOS_PCT = 30.0


def _divergencia_modelos(sinal_comite: dict, dcf_operacional: dict) -> dict:
    """Compara, lado a lado, o preço-alvo do motor AGREGADO (só quando
    `origem_preco_alvo_modelo == ORIGEM_ALVO_DCF` - nunca o fallback
    mecânico de P/L setorial, que não é um 2º modelo de valor) com o do
    motor OPERACIONAL (`dcf_operacional['preco_alvo']`, quando
    disponível). NUNCA escolhe um dos dois nem calcula uma média -
    `disponivel=False` cobre tanto "só um motor calculou" quanto "nenhum
    calculou", sempre com o motivo real de cada lado preservado."""
    alvo_agregado = sinal_comite.get("preco_alvo_modelo")
    tem_dcf_agregado = (
        sinal_comite.get("origem_preco_alvo_modelo") == ORIGEM_ALVO_DCF
        and isinstance(alvo_agregado, (int, float)) and not isinstance(alvo_agregado, bool)
    )
    alvo_operacional = dcf_operacional.get("preco_alvo") if dcf_operacional.get("disponivel") else None
    tem_operacional = isinstance(alvo_operacional, (int, float)) and not isinstance(alvo_operacional, bool)

    if not (tem_dcf_agregado and tem_operacional):
        motivo = (
            "comparação exige os DOIS motores calculados nesta análise - "
            + ("motor agregado (DCF) " + ("disponível" if tem_dcf_agregado else "indisponível nesta análise") + "; ")
            + ("motor operacional " + ("disponível" if tem_operacional else
               (dcf_operacional.get("motivo") or "indisponível nesta análise")))
        )
        return {
            "disponivel": False, "motivo": motivo,
            "preco_alvo_motor_agregado": alvo_agregado if tem_dcf_agregado else None,
            "preco_alvo_motor_operacional": alvo_operacional,
        }

    divergencia_pct = (alvo_operacional / alvo_agregado - 1) * 100 if alvo_agregado else None
    relevante = divergencia_pct is not None and abs(divergencia_pct) >= _LIMIAR_DIVERGENCIA_MODELOS_PCT
    if relevante:
        texto = (
            f"Os dois motores de preço-alvo DIVERGEM significativamente para este ticker: "
            f"motor agregado (DCF, FCFE líquido de dívida) = {alvo_agregado:,.2f}; motor operacional "
            f"(DCF bottom-up, FCFF com dívida real) = {alvo_operacional:,.2f} "
            f"({divergencia_pct:+.1f}% um em relação ao outro). Este módulo NÃO escolhe qual está certo - "
            "ver a seção de valuation/DCF operacional para as premissas de cada motor."
        )
    else:
        texto = (
            f"Os dois motores de preço-alvo (agregado = {alvo_agregado:,.2f}; operacional = "
            f"{alvo_operacional:,.2f}) convergem dentro de uma faixa que este módulo não trata como "
            f"divergência relevante ({divergencia_pct:+.1f}%, abaixo do limiar de "
            f"{_LIMIAR_DIVERGENCIA_MODELOS_PCT:.0f}%)."
        )
    return {
        "disponivel": True, "divergente": relevante, "texto": texto,
        "preco_alvo_motor_agregado": alvo_agregado, "preco_alvo_motor_operacional": alvo_operacional,
        "divergencia_pct": divergencia_pct, "limiar_divergencia_relevante_pct": _LIMIAR_DIVERGENCIA_MODELOS_PCT,
    }


def _tese_central(sinal_comite: dict, confianca: dict) -> str:
    recomendacao = str(sinal_comite.get("sinal") or "INSUFICIENTE")
    categoria_confianca = str(confianca.get("categoria") or "INSUFICIENTE")
    alvo = sinal_comite.get("preco_alvo_modelo")
    moeda = sinal_comite.get("moeda_preco_alvo_modelo") or "R$"
    upside = sinal_comite.get("upside_modelo_pct")
    partes = [f"Recomendação do Comitê: {recomendacao} (confiança {categoria_confianca})."]
    if isinstance(alvo, (int, float)) and not isinstance(alvo, bool):
        partes.append(f"Preço justo de referência: {moeda} {alvo:,.2f}.")
        if isinstance(upside, (int, float)) and not isinstance(upside, bool):
            partes.append(f"Potencial sobre a cotação atual: {upside:+.1f}%.")
    else:
        partes.append("Nenhum preço justo de modelo próprio foi calculado nesta análise.")
    return " ".join(partes)


def _fatores_positivos_e_riscos(sinal_comite: dict, pontos_atencao: list, alertas_qualidade: list) -> tuple:
    """Fatores a favor/contra, SÓ leitura do que `sinal_comite['criterios']`
    (pontuação ±1 por dimensão, já calculada por data/research/sinal.py)
    e `pontos_atencao`/`alertas_qualidade` (já calculados) trazem - nenhum
    critério de qualidade novo é inventado aqui."""
    criterios = [c for c in (sinal_comite.get("criterios") or []) if isinstance(c, dict)]
    positivos = [
        f"{c.get('grupo') or '—'}: {c.get('justificativa') or ''}".strip(": ")
        for c in criterios if isinstance(c.get("pontos"), int) and c["pontos"] > 0
    ]
    riscos = [
        f"{c.get('grupo') or '—'}: {c.get('justificativa') or ''}".strip(": ")
        for c in criterios if isinstance(c.get("pontos"), int) and c["pontos"] < 0
    ]
    riscos += [str(p) for p in (pontos_atencao or [])]
    riscos += [str(a.get("mensagem")) for a in (alertas_qualidade or []) if isinstance(a, dict) and a.get("mensagem")]
    return positivos, riscos


def _qualidade_financeira_operacional(alertas_qualidade: list) -> dict:
    """Síntese dos red flags de qualidade contábil JÁ calculados (data/
    coordenador_central/qualidade_contabil.py) - NUNCA uma recomendação
    de compra/venda (exigência explícita do Rodrigo, reafirmada aqui
    porque este resumo é o texto mais visível da Visão 360)."""
    alertas = [a for a in (alertas_qualidade or []) if isinstance(a, dict)]
    if not alertas:
        texto = "Nenhum red flag de qualidade contábil disparado nesta análise (ou histórico insuficiente para avaliar)."
    else:
        tipos = ", ".join(str(a.get("tipo")) for a in alertas)
        texto = (
            f"{len(alertas)} alerta(s) de qualidade de dado/contábil disparado(s) ({tipos}) - são sinais "
            "informativos sobre a qualidade do lucro/caixa/investimento, NUNCA uma recomendação de compra "
            "ou venda; ver a seção de qualidade contábil para a leitura completa de cada um."
        )
    return {"n_alertas": len(alertas), "alertas": alertas, "texto": texto}


def _premissas_mais_influentes(pareceres: dict, dcf_operacional: dict) -> list:
    """Lista as premissas que mais pesam no valuation, uma por motor -
    SÓ reaproveita texto/campo já montado em outro lugar (`fonte_
    premissas` do Model Builder e do motor operacional) - nenhuma
    premissa nova é citada aqui."""
    premissas_citadas = []
    model_builder = next(
        (a for a in (pareceres.get("analistas") or []) if a.get("id") == "model_builder"), {}
    )
    premissas_agregado = model_builder.get("premissas") or {}
    if premissas_agregado.get("wacc") is not None or premissas_agregado.get("g_terminal") is not None:
        premissas_citadas.append(
            "Motor agregado (DCF): WACC/Ke = "
            + (f"{premissas_agregado['wacc']:.2%}" if isinstance(premissas_agregado.get("wacc"), (int, float)) else "—")
            + ", crescimento perpétuo (g) = "
            + (f"{premissas_agregado['g_terminal']:.2%}" if isinstance(premissas_agregado.get("g_terminal"), (int, float)) else "—")
            + ". Fonte: " + str((model_builder.get("fontes") or ["não informada"])[0])
        )
    premissas_op = dcf_operacional.get("premissas") or {}
    if dcf_operacional.get("disponivel") and premissas_op:
        premissas_citadas.append(
            "Motor operacional (DCF bottom-up): " + str(dcf_operacional.get("fonte_premissas") or "fonte não informada")
        )
    return premissas_citadas


def montar_resumo_executivo_detalhado(consolidado: dict) -> dict:
    """Síntese real da análise (item 5 da missão "Visão 360 - expor
    dados ocultos", 2026-12-18) - complementa (nunca substitui)
    `consolidado['resumo_executivo']` (contagem de cobertura, ver acima).
    Chamada de FORA desta função (`data/coordenador_central/fluxos.py:
    analisar_ticker`, depois de todas as camadas aditivas já anexadas) -
    ver o bloco de comentário logo acima pro racional completo de por
    que não vive dentro de `consolidar()`.

    100% determinístico: nenhuma chamada de IA nova, só leitura/
    formatação de campos já calculados por outros módulos. Quando os
    dois motores de preço-alvo divergem de verdade, os DOIS números
    aparecem lado a lado (`divergencias_entre_modelos`) - nunca um
    escolhido silenciosamente, nunca uma média fabricada."""
    sinal = consolidado.get("sinal_comite") or {}
    confianca = consolidado.get("confianca") or {}
    pareceres = consolidado.get("pareceres_analistas") or {}
    dcf_operacional = consolidado.get("dcf_operacional") or {}
    alertas_qualidade = dcf_operacional.get("alertas_qualidade") or []
    pontos_atencao = consolidado.get("pontos_atencao") or []

    positivos, riscos = _fatores_positivos_e_riscos(sinal, pontos_atencao, alertas_qualidade)
    margem_seguranca_operacional = dcf_operacional.get("margem_seguranca_pct") if dcf_operacional.get("disponivel") else None

    return {
        "ticker": consolidado.get("ticker"),
        "tese_central": _tese_central(sinal, confianca),
        "fatores_positivos": positivos,
        "riscos": riscos,
        "qualidade_financeira_operacional": _qualidade_financeira_operacional(alertas_qualidade),
        "avaliacao_intrinseca": {
            "preco_atual": sinal.get("preco_atual"),
            "moeda": sinal.get("moeda_preco_alvo_modelo"),
            "preco_alvo_modelo": sinal.get("preco_alvo_modelo"),
            "origem_preco_alvo_modelo": sinal.get("origem_preco_alvo_modelo"),
            "upside_modelo_pct": sinal.get("upside_modelo_pct"),
            "preco_alvo_pl_setorial": sinal.get("preco_alvo_pl_setorial"),
            "preco_alvo_consenso": sinal.get("preco_alvo_consenso"),
            "preco_alvo_motor_operacional": dcf_operacional.get("preco_alvo") if dcf_operacional.get("disponivel") else None,
            "margem_seguranca_motor_operacional_pct": margem_seguranca_operacional,
        },
        "divergencias_entre_modelos": _divergencia_modelos(sinal, dcf_operacional),
        "premissas_mais_influentes": _premissas_mais_influentes(pareceres, dcf_operacional),
        "nota_metodologica": (
            "Síntese determinística, montada a partir dos dados já calculados nesta análise (pareceres, "
            "score, DCFs, red flags) - nenhuma chamada de IA nova. Quando faltar dado ou houver "
            "divergência real entre os motores de valuation, isso é dito explicitamente acima, nunca "
            "escondido nem resolvido com uma média ou uma escolha silenciosa."
        ),
    }

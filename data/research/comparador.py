# -*- coding: utf-8 -*-
"""Agente Comparador de Casas de Research (Fase D, 2026-10-30, pedido
do Rodrigo) - le a biblioteca PERMANENTE de premissas/projecoes
(research_premissas, ver sql/research_premissas.sql e
data/research/store.py:listar_premissas) e monta uma comparacao
estruturada entre casas de research pra UM ticker: estado atual por
casa, dispersao de preco-alvo, divergencias (numerica/qualitativa/
premissas), evolucao historica e um relatorio determinístico com
rastreabilidade obrigatoria.

Nenhuma chamada de IA nesta integracao: tudo aqui e calculo puro sobre
dado JA estruturado por outra pipeline (resumir.py, feita por outro
agente); confirmar isso e' inclusive um teste obrigatorio
(tests/test_research_comparador.py:test_modulo_nao_importa_nada_de_ia).

============================================================
API PUBLICA (pensada pra ser chamada por UI - ui/analises_tab.py - e,
numa 3a etapa feita por outra pessoa, por jobs/coordenador.py):
    comparar_ticker(ticker: str) -> dict
    montar_relatorio_comparativo(ticker: str) -> dict
    CATEGORIA_OTIMISTA / CATEGORIA_NEUTRO / CATEGORIA_CAUTELOSO /
    CATEGORIA_NAO_CLASSIFICADO (constantes de categoria, uteis pra UI
    colorir/rotular sem duplicar o dicionario de mapeamento)

INTERNAS (prefixo `_`, podem mudar de assinatura sem aviso - nao
importar fora deste modulo):
    tudo mais abaixo.
============================================================

GAPS FECHADOS (2026-11-01, pedido do Rodrigo) - ver _riscos_por_casa/
_indicadores_fundamentalistas:
- "riscos" (POR CASA): research_premissas.riscos (coluna aditiva, ver
  sql/research_premissas_riscos.sql) - extraido pela mesma pipeline de
  premissas/projecoes (data/research/resumir.py:
  _extrair_premissas_projecoes), nunca o texto do relatorio inteiro.
  disponivel=False so' quando NENHUMA casa monitorada tem risco extraido
  na publicacao mais recente (ou a coluna ainda nao existe no banco do
  usuario) - nunca confundido com "a tese nao tem risco".
- ROE: FATO real da empresa (yfinance, mesma fonte/cache do resto do
  app - data/radar.py:linha_valuation), nao e' uma projecao de casa.
- ROIC: atualizado em 2026-11-02 (validacao da Fase 2 de Balanco/Fluxo
  de Caixa, pedido do Rodrigo) - yfinance continua sem reportar o
  indicador, mas agora existe um calculo REAL via CVM (Balanco+DFC+DRE,
  data/earnings/reviewer.py:_roic_pct), exposto por
  data/market_researcher.py:historico_fundamentos (mesma funcao que
  ANALISES > Empresas ja usa). Este modulo so' CONSOME esse resultado
  (ultimo trimestre + tendencia), nunca reimplementa a formula - banco/
  seguradora e empresa internacional continuam indisponiveis, com o
  motivo real de cada caso (guard de plano de contas / calendario fiscal
  nao detectado), nunca um texto generico "yfinance nao reporta".
- riscos_mercado: alertas deterministicos (P/L negativo, margem
  negativa, divida/EBITDA alta) da EMPRESA, zero IA, mesmo mecanismo ja
  usado no Valuation Radar/Market Makers - complementa (nunca substitui)
  os riscos por casa acima.

PREMISSA DE MOEDA (documentada aqui, nunca implicita): todo `preco_alvo`
usado por este modulo e tratado como BRL - o universo de tickers do
PREGAO nesta funcao e' B3 (acoes locais), sem ADR/BDR cross-currency.
Nao ha conversao de cambio nem deteccao de moeda por ticker. Se um dia
este comparador precisar cobrir um ticker com preco-alvo em outra moeda,
isso exige tratamento explicito ANTES de comparar precos entre casas
(nunca comparar numeros de moedas diferentes como se fossem o mesmo
dado) - hoje e' um gap assumido e documentado, nao resolvido.
"""

import statistics
from datetime import datetime

from data.market_researcher import cobertura_cruzada_casas, historico_fundamentos
from data.prices import obter_cotacao
from data.radar import linha_valuation
from data.research import CASAS, historico
from data.research.store import listar_itens_historico, listar_premissas

# ============================================================
# Normalizacao de recomendacao (heuristica PEQUENA e EXPLICITA, NUNCA um
# classificador de IA) - `recomendacao` em research_premissas e' texto
# LIVRE por casa (cada uma escreve do seu jeito). Este dicionario cobre
# so' os termos mais comuns observados nas casas hoje monitoradas
# (Genial/XP/BTG/Monte Bravo/Nord) + termos internacionais genericos de
# equity research (OUTPERFORM/OVERWEIGHT/HOLD/UNDERPERFORM etc, usados
# por sell-side em ingles). Qualquer texto que nao bata EXATAMENTE
# (apos strip+upper) com uma chave aqui vira CATEGORIA_NAO_CLASSIFICADO -
# nunca chuta uma categoria por semelhanca/sinonimo nao listado.
#
# Extensivel: pra cobrir um termo novo de verdade visto numa casa nova,
# adicione a chave aqui (maiuscula, texto exato da casa) - nunca inferida
# em tempo de execucao.
# ============================================================
CATEGORIA_OTIMISTA = "OTIMISTA"
CATEGORIA_NEUTRO = "NEUTRO"
CATEGORIA_CAUTELOSO = "CAUTELOSO"
CATEGORIA_NAO_CLASSIFICADO = "NAO_CLASSIFICADO"

_CATEGORIAS_RECOMENDACAO = {CATEGORIA_OTIMISTA, CATEGORIA_NEUTRO, CATEGORIA_CAUTELOSO}

_MAPA_RECOMENDACAO = {
    # OTIMISTA
    "COMPRA": CATEGORIA_OTIMISTA,
    "COMPRAR": CATEGORIA_OTIMISTA,
    "OUTPERFORM": CATEGORIA_OTIMISTA,
    "OVERWEIGHT": CATEGORIA_OTIMISTA,
    "STRONG BUY": CATEGORIA_OTIMISTA,
    "BUY": CATEGORIA_OTIMISTA,
    "ADICIONAR": CATEGORIA_OTIMISTA,
    # NEUTRO
    "MANTER": CATEGORIA_NEUTRO,
    "NEUTRO": CATEGORIA_NEUTRO,
    "NEUTRAL": CATEGORIA_NEUTRO,
    "MARKET PERFORM": CATEGORIA_NEUTRO,
    "HOLD": CATEGORIA_NEUTRO,
    "EQUAL WEIGHT": CATEGORIA_NEUTRO,
    "EQUALWEIGHT": CATEGORIA_NEUTRO,
    # CAUTELOSO
    "VENDA": CATEGORIA_CAUTELOSO,
    "VENDER": CATEGORIA_CAUTELOSO,
    "UNDERPERFORM": CATEGORIA_CAUTELOSO,
    "UNDERWEIGHT": CATEGORIA_CAUTELOSO,
    "REDUCE": CATEGORIA_CAUTELOSO,
    "SELL": CATEGORIA_CAUTELOSO,
    "REDUZIR": CATEGORIA_CAUTELOSO,
}


def _normalizar_recomendacao(texto):
    """None quando a casa simplesmente nao informou recomendacao (campo
    ausente - diferente de ter informado algo nao reconhecido).
    CATEGORIA_NAO_CLASSIFICADO quando ha texto mas ele nao bate com o
    dicionario (heuristica limitada de proposito - nunca chuta)."""
    if not texto:
        return None
    chave = str(texto).strip().upper()
    if not chave:
        return None
    return _MAPA_RECOMENDACAO.get(chave, CATEGORIA_NAO_CLASSIFICADO)


# ============================================================
# Regra de comparabilidade (item 7 do pedido) - NUNCA comparar valores
# de natureza diferente (ex: preco_alvo numerico vs projecoes.receita
# texto livre) mesmo que estejam "no mesmo lugar" do dict. Cada campo
# so e' comparavel com ele mesmo entre casas distintas.
# ============================================================
CAMPO_PRECO_ALVO = "preco_alvo"
CAMPO_RECOMENDACAO = "recomendacao"
CAMPO_DATA_PUBLICACAO = "data_publicacao"
CAMPO_PROJECAO_RECEITA = "projecoes.receita"
CAMPO_PROJECAO_EBITDA_MARGEM = "projecoes.ebitda_margem"
CAMPO_PROJECAO_LUCRO = "projecoes.lucro"

_CAMPOS_COMPARAVEIS = {
    CAMPO_PRECO_ALVO, CAMPO_RECOMENDACAO, CAMPO_DATA_PUBLICACAO,
    CAMPO_PROJECAO_RECEITA, CAMPO_PROJECAO_EBITDA_MARGEM, CAMPO_PROJECAO_LUCRO,
}


def _comparavel(campo_a: str, campo_b: str) -> bool:
    """True so' quando os dois campos sao EXATAMENTE o mesmo campo
    conhecido (preco_alvo com preco_alvo, projecoes.receita com
    projecoes.receita etc) - nunca compara campos de natureza
    diferente (ex: preco_alvo com projecoes.receita), e nunca confunde
    `data_publicacao` (metadado de QUANDO a casa publicou) com qualquer
    periodo projetado mencionado DENTRO do texto livre de `projecoes`
    (ex: "crescimento de 12% a.a. nos proximos 3 anos" - esse texto
    nunca e parseado pra um ano especifico, e preservado como a casa
    escreveu). Campo desconhecido (fora de _CAMPOS_COMPARAVEIS) nunca e
    comparavel com nada, por seguranca."""
    if campo_a not in _CAMPOS_COMPARAVEIS or campo_b not in _CAMPOS_COMPARAVEIS:
        return False
    return campo_a == campo_b


# ============================================================
# Agrupamento por casa + identificacao do estado "atual"
# ============================================================

def _chave_recencia(publicacao: dict) -> datetime:
    """Data pra ordenar publicacoes da mais recente pra mais antiga:
    data_publicacao (texto 'YYYY-MM-DD') quando presente e nao vazia,
    com fallback pra extraido_em (timestamptz) - NUNCA inventa uma data
    quando as duas faltam (cai pra datetime.min, fica como a mais
    antiga possivel, nunca "ganha" a posicao de mais recente por
    acidente)."""
    bruto = publicacao.get(CAMPO_DATA_PUBLICACAO) or publicacao.get("extraido_em")
    if not bruto:
        return datetime.min
    texto = str(bruto).strip()
    if not texto:
        return datetime.min
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        pass
    try:
        return datetime.strptime(texto[:10], "%Y-%m-%d")
    except ValueError:
        return datetime.min


def _agrupar_por_casa(publicacoes: list) -> dict:
    """{casa: {"atual": publicacao_mais_recente, "todas": [todas as
    publicacoes da casa, mais recente primeiro]}} - preserva TODAS as
    publicacoes (nao so' a mais recente) pra seção de evolucao
    historica/rastreabilidade, mesmo que o "estado atual" exibido na
    tabela comparativa use so' a mais recente."""
    por_casa = {}
    for publicacao in publicacoes:
        por_casa.setdefault(publicacao["casa"], []).append(publicacao)
    agrupado = {}
    for casa, pubs in por_casa.items():
        ordenadas = sorted(pubs, key=_chave_recencia, reverse=True)
        agrupado[casa] = {"atual": ordenadas[0], "todas": ordenadas}
    return agrupado


# ============================================================
# Dispersao de precos-alvo - NUNCA trata ausencia (None) como zero;
# uma casa sem preco_alvo e EXCLUIDA do calculo, nunca conta como 0
# (contar como 0 distorceria media/min/max pra baixo de forma enganosa).
# ============================================================

def _dispersao_precos_alvo(estado_atual_por_casa: dict) -> dict:
    """min/max/media/mediana SO' entre casas com preco_alvo NUMERICO
    (int/float, nunca bool - bool e subclasse de int em Python) no
    estado mais recente. LIMIAR documentado e testavel: menos de 2
    casas com preco_alvo numerico = `amostra_insuficiente` (min/max/
    media/mediana so' informam algo sobre DISPERSAO com pelo menos 2
    pontos - com 1 valor so' nao ha dispersao pra medir, com 0 nao ha
    nada pra calcular). O campo `resumo` sempre deixa explicito
    QUANTAS casas sustentam o numero (ex: "calculado com 2 de 3 casas"),
    nunca silencia a exclusao de quem nao tinha o dado."""
    n_total = len(estado_atual_por_casa)
    validos = {
        casa: info["atual"].get(CAMPO_PRECO_ALVO)
        for casa, info in estado_atual_por_casa.items()
        if isinstance(info["atual"].get(CAMPO_PRECO_ALVO), (int, float))
        and not isinstance(info["atual"].get(CAMPO_PRECO_ALVO), bool)
    }
    n_validos = len(validos)
    amostra_insuficiente = n_validos < 2

    base = {
        "moeda": "BRL",  # ver nota de moeda no docstring do modulo/comparar_ticker
        "n_casas_total": n_total,
        "n_casas_com_preco_alvo": n_validos,
        "amostra_insuficiente": amostra_insuficiente,
        "precos_por_casa": validos,
    }
    if n_validos == 0:
        base.update({
            "minimo": None, "maximo": None, "media": None, "mediana": None,
            "resumo": f"nenhuma casa com preco-alvo numerico (0 de {n_total} casa(s) cobrindo o ticker).",
        })
        return base
    if amostra_insuficiente:  # exatamente 1
        valor = next(iter(validos.values()))
        base.update({
            "minimo": valor, "maximo": valor, "media": valor, "mediana": valor,
            "resumo": f"apenas 1 de {n_total} casa(s) com preco-alvo numerico - dispersao nao e significativa com 1 dado so'.",
        })
        return base
    valores = list(validos.values())
    base.update({
        "minimo": min(valores), "maximo": max(valores),
        "media": statistics.mean(valores), "mediana": statistics.median(valores),
        "resumo": f"calculado com {n_validos} de {n_total} casa(s) cobrindo o ticker.",
    })
    return base


# ============================================================
# Divergencias: NUMERICA (preco-alvo) e QUALITATIVA (categoria de
# recomendacao) sao coisas DIFERENTES - nunca confundidas uma com a
# outra no retorno.
# ============================================================

_LIMIAR_DIVERGENCIA_MIN_CASAS = 2  # mesmo limiar usado na dispersao numerica


def _casa_mais_otimista_cautelosa(estado_atual_por_casa: dict):
    """(casa_mais_otimista, casa_mais_cautelosa, criterio_usado).
    Criterio documentado (resolve ambiguidade explicitamente, nunca
    escondida): preco-alvo NUMERICO tem prioridade quando >=2 casas o
    tem (mais objetivo, direto em R$) - so' cai pra categoria
    qualitativa (OTIMISTA > NEUTRO > CAUTELOSO) quando menos de 2 casas
    tem preco-alvo numerico. Empate e' resolvido pela ordem alfabetica
    da casa (determinismo), nunca arbitrario - por isso as duas
    estruturas sao montadas com `sorted()` antes do max()/min()."""
    com_preco = {
        casa: info["atual"].get(CAMPO_PRECO_ALVO)
        for casa, info in sorted(estado_atual_por_casa.items())
        if isinstance(info["atual"].get(CAMPO_PRECO_ALVO), (int, float))
        and not isinstance(info["atual"].get(CAMPO_PRECO_ALVO), bool)
    }
    if len(com_preco) >= 2:
        mais_otimista = max(com_preco, key=com_preco.get)
        mais_cautelosa = min(com_preco, key=com_preco.get)
        return mais_otimista, mais_cautelosa, (
            "preco_alvo (maior/menor preco-alvo numerico entre as casas com esse dado - BRL)"
        )

    ordem_categoria = {CATEGORIA_CAUTELOSO: 0, CATEGORIA_NEUTRO: 1, CATEGORIA_OTIMISTA: 2}
    com_categoria = {
        casa: ordem_categoria[info["categoria"]]
        for casa, info in sorted(estado_atual_por_casa.items())
        if info.get("categoria") in ordem_categoria
    }
    if len(com_categoria) >= 2:
        mais_otimista = max(com_categoria, key=com_categoria.get)
        mais_cautelosa = min(com_categoria, key=com_categoria.get)
        return mais_otimista, mais_cautelosa, (
            "categoria_recomendacao (OTIMISTA > NEUTRO > CAUTELOSO - menos de 2 casas tinham "
            "preco-alvo numerico suficiente pra decidir por esse criterio)"
        )
    return None, None, "dado insuficiente (menos de 2 casas com preco-alvo numerico OU categoria de recomendacao classificada)"


def _divergencia_recomendacao(estado_atual_por_casa: dict, dispersao: dict) -> dict:
    """Divergencia NUMERICA (precos-alvo distantes entre si) e
    QUALITATIVA (categorias de recomendacao diferentes) - calculadas
    de forma independente, cada uma com seu proprio `amostra_insuficiente`
    e contagem de quantas casas sustentam aquela conclusao especifica."""
    n_total = len(estado_atual_por_casa)

    numerica = (not dispersao["amostra_insuficiente"]) and (dispersao["maximo"] != dispersao["minimo"])

    categorias_validas = {
        casa: info["categoria"]
        for casa, info in estado_atual_por_casa.items()
        if info.get("categoria") in _CATEGORIAS_RECOMENDACAO
    }
    n_com_categoria = len(categorias_validas)
    amostra_insuficiente_qualitativa = n_com_categoria < _LIMIAR_DIVERGENCIA_MIN_CASAS
    qualitativa = (not amostra_insuficiente_qualitativa) and len(set(categorias_validas.values())) > 1

    mais_otimista, mais_cautelosa, criterio = _casa_mais_otimista_cautelosa(estado_atual_por_casa)

    return {
        "n_casas_total": n_total,
        "numerica": numerica,
        "n_casas_com_preco_alvo": dispersao["n_casas_com_preco_alvo"],
        "qualitativa": qualitativa,
        "n_casas_com_categoria_classificada": n_com_categoria,
        "amostra_insuficiente_qualitativa": amostra_insuficiente_qualitativa,
        "casa_mais_otimista": mais_otimista,
        "casa_mais_cautelosa": mais_cautelosa,
        "criterio_otimismo": criterio,
    }


def _divergencia_premissas(estado_atual_por_casa: dict) -> dict:
    """Premissas (texto livre, 1 frase cada, do estado mais recente de
    cada casa) que aparecem em ALGUMAS casas e nao em outras pro mesmo
    ticker - so' reporta o FATO (presente aqui/ausente la'), nunca
    infere PORQUE elas divergem. LIMIAR documentado: menos de 2 casas
    com pelo menos 1 premissa extraida = `amostra_insuficiente` (nao ha
    base pra comparar premissa entre casas com 0 ou 1 fonte)."""
    n_total = len(estado_atual_por_casa)
    por_casa = {
        casa: set(info["atual"].get("premissas") or [])
        for casa, info in estado_atual_por_casa.items()
    }
    n_com_premissas = sum(1 for conjunto in por_casa.values() if conjunto)
    todas_premissas = set()
    for conjunto in por_casa.values():
        todas_premissas |= conjunto

    divergentes = []
    for premissa in sorted(todas_premissas):
        presentes = sorted(casa for casa, conjunto in por_casa.items() if premissa in conjunto)
        ausentes = sorted(casa for casa in por_casa if casa not in presentes)
        if ausentes:  # aparece em algumas casas, nao em todas - e' a divergencia
            divergentes.append({
                "premissa": premissa,
                "casas_que_mencionam": presentes,
                "casas_que_nao_mencionam": ausentes,
            })

    return {
        "n_casas_total": n_total,
        "n_casas_com_premissas_extraidas": n_com_premissas,
        "amostra_insuficiente": n_com_premissas < 2,
        "premissas_divergentes": divergentes,
    }


# ============================================================
# Evolucao historica/revisoes recentes - REUTILIZA data/research/
# historico.py (nunca reimplementa deteccao de mudanca do zero).
# "preco-alvo ATUAL" (mais recente) e "preco-alvo HISTORICO" (qualquer
# snapshot/publicacao anterior) sao rotulos SEPARADOS no retorno, nunca
# misturados.
# ============================================================

def _evolucao_historica(ticker: str, agrupado: dict) -> dict:
    """Por casa: estado ATUAL (mais recente) + duas fontes de HISTORICO,
    nunca confundidas com o atual:
    - `publicacoes_historicas`: as demais publicacoes da MESMA casa pro
      mesmo ticker ja persistidas em research_premissas (qualquer casa -
      e' a biblioteca permanente de relatorios reais, com link/titulo).
    - `historico_estruturado`: snapshots de MUDANCA real de
      recomendacao/preco-alvo (data/research/historico.py:
      historico_ticker) - hoje so' tem dado de verdade pra casas que
      alimentam research_recomendacoes_historico (so' Genial Analisa na
      pratica, ver docstring de historico.py); outras casas voltam lista
      vazia com `historico_estruturado_disponivel=False` (nao e' erro,
      e' so' ausencia real dessa fonte especifica pra essa casa)."""
    evolucao = {}
    for casa, info in agrupado.items():
        atual = info["atual"]
        anteriores = info["todas"][1:]

        # Achado real (auditoria de continuação, 2026-11-23): as duas
        # exceções abaixo degradavam em silêncio pra lista vazia -
        # indistinguível de "casa sem histórico estruturado" (ausência
        # real, documentada na docstring acima). Uma falha de verdade
        # (ex: Supabase fora do ar) virava a mesma saída, sem rastro.
        # Loga a causa (mesmo padrão de data/research/store.py) sem
        # mudar o fallback - histórico continua opcional por design.
        try:
            snapshots = historico.historico_ticker(casa, ticker, limite=10)
        except Exception as exc:
            print(f"[comparador] _evolucao_historica: historico_ticker({casa!r}, {ticker!r}) falhou: {exc!r}")
            snapshots = []
        try:
            mudancas_hoje_casa = historico.mudancas_hoje(casa)
        except Exception as exc:
            print(f"[comparador] _evolucao_historica: mudancas_hoje({casa!r}) falhou: {exc!r}")
            mudancas_hoje_casa = []
        mudou_hoje = any(m.get("ticker") == ticker for m in mudancas_hoje_casa)

        evolucao[casa] = {
            "preco_alvo_atual": atual.get(CAMPO_PRECO_ALVO),
            "recomendacao_atual": atual.get(CAMPO_RECOMENDACAO),
            "data_publicacao_atual": atual.get(CAMPO_DATA_PUBLICACAO),
            "publicacoes_historicas": [
                {
                    "data_publicacao": pub.get(CAMPO_DATA_PUBLICACAO),
                    "titulo": pub.get("titulo"),
                    "link": pub.get("link"),
                    "recomendacao": pub.get(CAMPO_RECOMENDACAO),
                    "preco_alvo": pub.get(CAMPO_PRECO_ALVO),
                    "riscos": pub.get("riscos") or [],
                }
                for pub in anteriores
            ],
            "historico_estruturado_disponivel": bool(snapshots),
            "historico_estruturado": [
                {
                    "recomendacao": s.get(CAMPO_RECOMENDACAO),
                    "preco_alvo": s.get(CAMPO_PRECO_ALVO),
                    "capturado_em": s.get("capturado_em"),
                }
                for s in snapshots
            ],
            "mudou_recomendacao_ou_alvo_hoje": mudou_hoje,
        }
    return evolucao


# ============================================================
# Riscos (POR CASA, coluna aditiva research_premissas.riscos - ver
# sql/research_premissas_riscos.sql e data/research/resumir.py:
# _extrair_premissas_projecoes) + indicadores fundamentalistas da
# EMPRESA (ROE real/ROIC honestamente indisponivel/riscos de mercado
# deterministicos - fechamento do gap, 2026-11-01, pedido do Rodrigo).
# ============================================================

_MOTIVO_ROIC_SEM_DADO_CVM = (
    "ROIC indisponível para este ticker nesta checagem: Balanço Patrimonial/"
    "Fluxo de Caixa/DRE da CVM não cobrem os dados necessários (alíquota "
    "efetiva real do trimestre + capital investido) - ver seção Lacunas de "
    "informação em ANÁLISES > Empresas pro motivo exato deste ticker."
)


def _roic_mais_recente(ticker: str) -> tuple:
    """(valor_pct, disponivel, motivo, tendencia) - reaproveita
    data/market_researcher.py:historico_fundamentos (MESMA função que
    ANALISES > Empresas já usa pra Conclusão de Investimento, ver
    data/earnings/reviewer.py:_roic_pct) - NUNCA reimplementa a fórmula
    de ROIC aqui. Atualizado em 2026-11-02 (validação da Fase 2 de
    Balanço/Fluxo de Caixa) - antes disso o yfinance realmente não tinha
    o indicador e não havia fonte alternativa; agora a CVM tem (só
    Brasil - banco/seguradora e internacional continuam indisponíveis,
    com o motivo REAL de cada caso, nunca um texto genérico fixo)."""
    try:
        historico = historico_fundamentos(ticker)
    except Exception as exc:
        return None, False, f"consulta de histórico fundamentalista falhou: {exc!r}", None
    if not historico.get("disponivel"):
        return None, False, historico.get("motivo") or _MOTIVO_ROIC_SEM_DADO_CVM, None
    bfc = (historico.get("ultima_nota") or {}).get("balanco_fluxo_caixa") or {}
    roic = bfc.get("roic_pct")
    tendencia = historico.get("roic_pct", {}).get("tendencia")
    if roic is None:
        return None, False, _MOTIVO_ROIC_SEM_DADO_CVM, None
    return roic, True, None, tendencia


def _roic_serie_historica(ticker: str) -> dict:
    """Série histórica trimestral REAL de ROIC (CVM) - hoje só o ponto
    mais recente chegava a este módulo (ver _roic_mais_recente); a série
    completa já existe em data/market_researcher.py:historico_fundamentos
    (mesma fonte, mesma função) e nunca era repassada (achado da
    auditoria 2026-12-03, bloco C "alocação de capital histórica" -
    ROIC sustentado/crescente é o proxy quantitativo padrão de boa
    alocação de capital; ainda é um proxy, não "o que a diretoria
    decidiu fazer com o capital" em texto).

    Chama historico_fundamentos de novo (além da chamada já feita dentro
    de _roic_mais_recente) - custo real é baixo: as consultas à CVM por
    trimestre (Balanço/DFC/DRE) já são cacheadas em
    data/earnings/cvm_*.py, então a segunda chamada reaproveita esse
    cache em vez de bater na CVM de novo (mesmo raciocínio de "mesmo
    tk.info, zero requisição nova" já usado em obter_perfil_institucional).
    Trimestre sem balanço/fluxo de caixa disponível é omitido da série
    (nunca interpolado, mesmo princípio de serie_historica_br) - por
    isso 'trimestres_com_dre_disponivel' (todos os trimestres com DRE)
    pode ser maior que len(serie) (só os que também tinham ROIC
    calculável)."""
    try:
        historico = historico_fundamentos(ticker)
    except Exception as exc:
        return {
            "disponivel": False,
            "motivo": f"consulta de série histórica de ROIC falhou: {exc!r}",
            "serie": [], "tendencia": None, "trimestres_com_dre_disponivel": 0,
        }
    if not historico.get("disponivel"):
        return {
            "disponivel": False,
            "motivo": historico.get("motivo") or _MOTIVO_ROIC_SEM_DADO_CVM,
            "serie": [], "tendencia": None, "trimestres_com_dre_disponivel": 0,
        }
    roic_info = historico.get("roic_pct") or {}
    serie = [v for v in (roic_info.get("serie") or []) if v is not None]
    return {
        "disponivel": bool(serie),
        "motivo": None if serie else _MOTIVO_ROIC_SEM_DADO_CVM,
        "serie": serie,
        "tendencia": roic_info.get("tendencia") if serie else None,
        "trimestres_com_dre_disponivel": len(historico.get("periodos") or []),
    }


def _indicadores_fundamentalistas(ticker: str) -> dict:
    """Indicadores da EMPRESA (nao e' de uma casa especifica - diferente
    de `projecoes` por casa, que vem do relatorio de cada uma). ROE e'
    FATO real (yfinance, mesma fonte/cache ja usado no resto do app -
    ver data/radar.py:linha_valuation), riscos_mercado sao alertas
    deterministicos de qualidade (P/L negativo, margem negativa, divida/
    EBITDA alta - zero IA, mesmo mecanismo do Valuation Radar/Market
    Makers). ROIC agora e' CALCULO INTERNO real via CVM quando
    disponivel (ver _roic_mais_recente) - indisponivel so' quando a
    propria fonte (banco/seguradora, internacional, ou dado insuficiente
    no trimestre) nao permite, nunca estimado. Nunca lanca excecao: se a
    consulta real falhar, volta tudo vazio com disponivel=False."""
    try:
        linha = linha_valuation(ticker)
    except Exception as exc:
        return {
            "disponivel": False, "motivo": f"consulta de indicadores fundamentalistas falhou: {exc!r}",
            "roe": None, "roic": None, "roic_disponivel": False, "roic_motivo": _MOTIVO_ROIC_SEM_DADO_CVM,
            "roic_tendencia": None, "roic_serie": _roic_serie_historica(ticker), "riscos_mercado": [],
            "fonte": None, "consultado_em": None,
        }
    roic, roic_disponivel, roic_motivo, roic_tendencia = _roic_mais_recente(ticker)
    return {
        "disponivel": True,
        "roe": linha.get("roe"),
        "roic": roic,
        "roic_disponivel": roic_disponivel,
        "roic_motivo": roic_motivo,
        "roic_tendencia": roic_tendencia,
        # roic_serie (2026-12-07, bloco C do Perfil da Empresa): série
        # completa (ver _roic_serie_historica acima), não só o ponto mais
        # recente - proxy de alocação de capital ao longo do tempo.
        "roic_serie": _roic_serie_historica(ticker),
        "riscos_mercado": linha.get("alerta_qualidade") or [],
        "fonte": "yfinance (ROE - data/prices.py:obter_indicadores) + CVM (ROIC, quando disponível - "
                 "data/earnings/reviewer.py, via data/market_researcher.py:historico_fundamentos)",
        "consultado_em": linha.get("consultado_em"),
    }


def _riscos_por_casa(agrupado: dict) -> dict:
    """Riscos extraidos POR CASA, a partir da publicacao mais recente de
    cada uma (mesmo "estado atual" das demais secoes). NUNCA inventa:
    ausencia de riscos numa casa so' significa que o relatorio mais
    recente dela nao tinha risco explicito identificavel pela extracao -
    nunca que a tese nao tenha risco nenhum. `.get("riscos")` (nao acesso
    direto) tambem cobre o caso do banco do usuario ainda nao ter a
    coluna (migration sql/research_premissas_riscos.sql pendente) -
    listar_premissas so' nao traz a chave, nunca quebra."""
    por_casa = {}
    for casa, info in agrupado.items():
        atual = info["atual"]
        riscos = atual.get("riscos") or []
        if riscos:
            por_casa[casa] = {
                "riscos": riscos,
                "data_publicacao": atual.get(CAMPO_DATA_PUBLICACAO),
                "link": atual.get("link"),
            }
    n_total = len(agrupado)
    n_com_riscos = len(por_casa)
    return {
        "disponivel": n_com_riscos > 0,
        "n_casas_total": n_total,
        "n_casas_com_riscos_extraidos": n_com_riscos,
        "por_casa": por_casa,
        # `motivo` é texto de TELA (chega ao usuário via data/empresa_perfil.py
        # -> ui/coordenador_tab.py:_render_pergunta_perfil -> st.caption) e o
        # detalhe de infraestrutura saiu dele na auditoria de integridade de
        # 2026-11-28: a versão anterior terminava em "...ou que a coluna
        # 'riscos' ainda nao exista no banco (migration sql/
        # research_premissas_riscos.sql pendente)" - nome de coluna, nome de
        # arquivo SQL e estado de migration exibidos na Visão 360 de qualquer
        # ticker sem cobertura de research (reproduzido com BBSE3). A regra do
        # projeto é explícita: mensagem técnica (exceção, SQL, nome de coluna)
        # nunca vai pra tela. O detalhe não foi PERDIDO - virou `motivo_tecnico`,
        # que nenhuma camada de UI lê e que continua disponível pra diagnóstico.
        "motivo": None if n_com_riscos > 0 else (
            "nenhuma das publicações monitoradas deste ativo traz risco explícito extraído"
        ),
        "motivo_tecnico": None if n_com_riscos > 0 else (
            "risco pode não estar detalhado no relatorio original, ou a coluna 'riscos' pode ainda "
            "nao existir no banco (migration sql/research_premissas_riscos.sql pendente) - nunca inventado."
        ),
    }


# ============================================================
# API PUBLICA
# ============================================================

def comparar_ticker(ticker: str) -> dict:
    """Comparacao estruturada entre casas de research pra UM ticker,
    lendo so' a biblioteca PERMANENTE (research_premissas) - nunca
    lanca excecao: banco fora do ar e falta de publicacao sao estados
    explicitos no retorno, nunca um erro propagado pra quem chama.

    PREMISSA DE MOEDA (ver tambem docstring do modulo): todo preco_alvo
    aqui e' tratado como BRL (universo B3, sem ADR/BDR cross-currency
    nesta funcao) - nenhuma conversao de cambio e feita.

    Retornos possiveis:
    - {"disponivel": False, "motivo": "banco indisponivel"} - Supabase
      fora do ar (listar_premissas devolveu None).
    - {"disponivel": True, "ticker": ..., "casas": [], "motivo": ...} -
      banco respondeu, zero publicacao estruturada pra esse ticker.
    - dict completo (ver chaves abaixo) quando ha' pelo menos 1
      publicacao de pelo menos 1 casa."""
    ticker = (ticker or "").strip().upper()
    publicacoes = listar_premissas(tickers=[ticker])
    if publicacoes is None:
        return {"disponivel": False, "motivo": "banco indisponivel"}
    if not publicacoes:
        return {
            "disponivel": True, "ticker": ticker, "casas": [],
            # Texto de TELA: "biblioteca permanente de research" e' jargao
            # interno do projeto (nome do subsistema), nao um termo que diga
            # algo ao investidor - trocado na auditoria de integridade de
            # 2026-11-28, junto com a acentuacao que faltava.
            "motivo": "nenhuma casa de análise monitorada publicou relatório estruturado sobre este ativo",
            # indicadores_fundamentalistas e' da EMPRESA (yfinance), nao
            # depende de nenhuma casa cobrir o ticker - sempre tentado.
            # riscos (por casa) fica honestamente vazio sem publicacao.
            "riscos": _riscos_por_casa({}),
            "indicadores_adicionais": _indicadores_fundamentalistas(ticker),
        }

    agrupado = _agrupar_por_casa(publicacoes)
    estado_atual_por_casa = {
        casa: {
            "atual": info["atual"],
            "categoria": _normalizar_recomendacao(info["atual"].get(CAMPO_RECOMENDACAO)),
        }
        for casa, info in agrupado.items()
    }

    dispersao = _dispersao_precos_alvo(estado_atual_por_casa)
    divergencia_recomendacao = _divergencia_recomendacao(estado_atual_por_casa, dispersao)
    divergencia_premissas = _divergencia_premissas(estado_atual_por_casa)
    evolucao_historica = _evolucao_historica(ticker, agrupado)

    try:
        cobertura_cruzada = cobertura_cruzada_casas(ticker)
    except Exception:
        # cobertura_cruzada_casas ja se protege internamente - este
        # try/except e' so' defesa em profundidade (mesmo padrao de
        # data/market_researcher.py), nunca deve disparar na pratica.
        cobertura_cruzada = None

    return {
        "disponivel": True,
        "ticker": ticker,
        "casas": sorted(agrupado.keys()),
        "estado_atual_por_casa": estado_atual_por_casa,
        "publicacoes_por_casa": {casa: info["todas"] for casa, info in agrupado.items()},
        "dispersao_precos_alvo": dispersao,
        "divergencia_recomendacao": divergencia_recomendacao,
        "divergencia_premissas": divergencia_premissas,
        "evolucao_historica": evolucao_historica,
        "cobertura_cruzada": cobertura_cruzada,
        "riscos": _riscos_por_casa(agrupado),
        "indicadores_adicionais": _indicadores_fundamentalistas(ticker),
    }


def _tabela_comparativa(estado_atual_por_casa: dict) -> list:
    """Uma linha por casa (estado mais recente) - None explicito (nunca
    omitido) onde a casa nao informou aquele campo."""
    linhas = []
    for casa in sorted(estado_atual_por_casa):
        atual = estado_atual_por_casa[casa]["atual"]
        projecoes = atual.get("projecoes") or {}
        linhas.append({
            "casa": casa,
            "data_publicacao": atual.get(CAMPO_DATA_PUBLICACAO),
            "tipo_documento": atual.get("tipo_documento"),
            "recomendacao_original": atual.get(CAMPO_RECOMENDACAO),
            "recomendacao_categoria": estado_atual_por_casa[casa]["categoria"],
            "preco_alvo": atual.get(CAMPO_PRECO_ALVO),
            "projecao_receita": projecoes.get("receita"),
            "projecao_ebitda_margem": projecoes.get("ebitda_margem"),
            "projecao_lucro": projecoes.get("lucro"),
            "titulo": atual.get("titulo"),
            "link": atual.get("link"),
        })
    return linhas


_LIMIAR_CONSENSO_MIN_CASAS = 2


def _consenso(estado_atual_por_casa: dict) -> dict:
    """Categoria de recomendacao mais comum entre o estado atual das
    casas + contagem por categoria (inclui SEM_RECOMENDACAO quando a
    casa nao informou nada, e NAO_CLASSIFICADO quando informou algo
    fora do dicionario - nenhuma das duas conta como "classificada").
    LIMIAR documentado: menos de 2 casas com recomendacao CLASSIFICADA
    (OTIMISTA/NEUTRO/CAUTELOSO) = `amostra_insuficiente` (nao faz
    sentido falar em "consenso" com 0 ou 1 dado classificavel). Empate
    entre categorias com a mesma contagem maxima = sem categoria mais
    comum (nunca escolhe uma arbitrariamente)."""
    n_total = len(estado_atual_por_casa)
    contagem = {}
    for info in estado_atual_por_casa.values():
        categoria = info["categoria"] or "SEM_RECOMENDACAO"
        contagem[categoria] = contagem.get(categoria, 0) + 1

    n_classificadas = sum(n for categoria, n in contagem.items() if categoria in _CATEGORIAS_RECOMENDACAO)
    amostra_insuficiente = n_classificadas < _LIMIAR_CONSENSO_MIN_CASAS

    categoria_mais_comum = None
    empate = False
    if contagem:
        maximo = max(contagem.values())
        candidatos = sorted(categoria for categoria, n in contagem.items() if n == maximo)
        if len(candidatos) == 1:
            categoria_mais_comum = candidatos[0]
        else:
            empate = True

    if amostra_insuficiente:
        # Com 0 ou 1 casa classificada nao ha "vencedor" possivel - o
        # valor isolado nunca pode ganhar por falta de concorrencia.
        # categoria_mais_comum SEMPRE None quando a amostra e insuficiente,
        # independente de ter havido empate ou nao.
        categoria_mais_comum = None

    return {
        "n_casas_total": n_total,
        "n_casas_com_recomendacao_classificada": n_classificadas,
        "amostra_insuficiente": amostra_insuficiente,
        "categoria_mais_comum": categoria_mais_comum,
        "contagem_por_categoria": contagem,
        "empate": empate,
    }


def _resumo_executivo(ticker: str, estado_atual_por_casa: dict, dispersao: dict, consenso: dict) -> str:
    """Texto determinístico por template/f-string - NUNCA gerado por
    chamada de IA (ver docstring do modulo)."""
    n = len(estado_atual_por_casa)
    partes = [f"{n} casa(s) de research cobrem {ticker} na biblioteca permanente."]
    if not dispersao["amostra_insuficiente"]:
        partes.append(
            f"Preco-alvo entre R$ {dispersao['minimo']:.2f} e R$ {dispersao['maximo']:.2f} "
            f"(media R$ {dispersao['media']:.2f}; {dispersao['resumo']})"
        )
    else:
        partes.append(f"Dispersao de preco-alvo: {dispersao['resumo']}")
    if consenso["categoria_mais_comum"]:
        partes.append(
            f"Consenso: {consenso['categoria_mais_comum']} "
            f"({consenso['contagem_por_categoria'][consenso['categoria_mais_comum']]} de "
            f"{consenso['n_casas_com_recomendacao_classificada']} casa(s) com recomendacao classificada)."
        )
    elif consenso["amostra_insuficiente"]:
        partes.append(
            f"Sem consenso calculavel: so' {consenso['n_casas_com_recomendacao_classificada']} de {n} "
            "casa(s) tem recomendacao classificada (minimo de 2 exigido)."
        )
    else:
        partes.append("Sem consenso claro (empate entre categorias de recomendacao).")
    return " ".join(partes)


def _fontes_evidencias(agrupado_publicacoes_por_casa: dict) -> list:
    """Uma entrada por publicacao REAL usada em qualquer secao do
    relatorio (tabela comparativa usa a mais recente de cada casa;
    revisoes_recentes usa as demais) - deduplicada por link. Toda
    conclusao do relatorio remonta a pelo menos 1 entrada aqui."""
    fontes = []
    vistos = set()
    for casa in sorted(agrupado_publicacoes_por_casa):
        for publicacao in agrupado_publicacoes_por_casa[casa]:
            link = publicacao.get("link")
            if link in vistos:
                continue
            vistos.add(link)
            fontes.append({
                "casa": casa, "link": link,
                "data_publicacao": publicacao.get(CAMPO_DATA_PUBLICACAO),
                "titulo": publicacao.get("titulo"),
            })
    return fontes


def _pontos_atencao(comparacao: dict) -> list:
    """Lista DETERMINISTICA de avisos (nunca interpretacao/opiniao) -
    cobertura ausente, dados faltantes por casa, amostra insuficiente
    em qualquer secao agregada."""
    avisos = []
    cobertura_cruzada = comparacao.get("cobertura_cruzada")
    if cobertura_cruzada and cobertura_cruzada.get("sem_cobertura"):
        avisos.append(
            f"Sem cobertura recente (janela de {cobertura_cruzada.get('janela_dias', 30)} dias) de: "
            f"{', '.join(cobertura_cruzada['sem_cobertura'])}."
        )

    for casa, info in sorted(comparacao["estado_atual_por_casa"].items()):
        atual = info["atual"]
        if atual.get(CAMPO_PRECO_ALVO) is None:
            avisos.append(f"{casa}: sem preco-alvo numerico na publicacao mais recente.")
        if info["categoria"] == CATEGORIA_NAO_CLASSIFICADO:
            avisos.append(
                f"{casa}: recomendacao '{atual.get(CAMPO_RECOMENDACAO)}' nao reconhecida pelo mapeador "
                "(NAO_CLASSIFICADO)."
            )

    dispersao = comparacao["dispersao_precos_alvo"]
    if dispersao["amostra_insuficiente"]:
        avisos.append(f"Dispersao de preco-alvo: {dispersao['resumo']}")

    consenso = comparacao.get("_consenso_para_pontos_atencao")
    if consenso and consenso["amostra_insuficiente"]:
        avisos.append(
            f"Consenso de recomendacao: amostra insuficiente ({consenso['n_casas_com_recomendacao_classificada']} "
            f"de {consenso['n_casas_total']} casa(s) com recomendacao classificada; minimo de 2 exigido)."
        )

    divergencia = comparacao["divergencia_recomendacao"]
    if divergencia["amostra_insuficiente_qualitativa"]:
        avisos.append(
            f"Divergencia qualitativa: amostra insuficiente ({divergencia['n_casas_com_categoria_classificada']} "
            f"de {divergencia['n_casas_total']} casa(s) com categoria classificada; minimo de 2 exigido)."
        )

    divergencia_premissas = comparacao["divergencia_premissas"]
    if divergencia_premissas["amostra_insuficiente"]:
        avisos.append(
            f"Divergencia de premissas: amostra insuficiente ({divergencia_premissas['n_casas_com_premissas_extraidas']} "
            f"de {divergencia_premissas['n_casas_total']} casa(s) com premissas extraidas; minimo de 2 exigido)."
        )

    return avisos


def montar_relatorio_comparativo(ticker: str) -> dict:
    """Relatorio estruturado (dado puro, NUNCA texto narrativo gerado
    por IA) organizado nas 9 secoes pedidas - chama comparar_ticker e
    so' reorganiza/formata o que ja' foi calculado la', sem nenhuma
    consulta ou calculo novo fora do que esta documentado abaixo
    (resumo_executivo/consenso/tabela/pontos_atencao/fontes sao
    puramente derivados do dict de comparar_ticker)."""
    ticker_normalizado = (ticker or "").strip().upper()
    comparacao = comparar_ticker(ticker_normalizado)

    if not comparacao.get("disponivel"):
        return {
            "disponivel": False, "ticker": ticker_normalizado,
            "motivo": comparacao.get("motivo") or "indisponivel",
        }

    if not comparacao.get("casas"):
        motivo = comparacao.get("motivo") or "sem publicacoes estruturadas"
        return {
            "disponivel": True, "ticker": comparacao["ticker"],
            # `motivo` (vindo de comparar_ticker) JÁ é a frase completa e
            # voltada ao usuário desde a limpeza de 2026-11-28. Concatená-la
            # com uma frase fixa quase idêntica dizia a mesma coisa 2x - e a
            # metade fixa ainda reintroduzia o jargão "biblioteca permanente
            # de research" que tinha acabado de sair da outra. Agora o
            # resumo é o motivo, com o ticker nomeado.
            "resumo_executivo": f"{comparacao['ticker']}: {motivo}.",
            "consenso": {
                "n_casas_total": 0, "n_casas_com_recomendacao_classificada": 0,
                "amostra_insuficiente": True, "categoria_mais_comum": None,
                "contagem_por_categoria": {}, "empate": False,
            },
            "tabela_comparativa": [],
            "dispersao_precos_alvo": {
                "moeda": "BRL", "n_casas_total": 0, "n_casas_com_preco_alvo": 0,
                "amostra_insuficiente": True, "precos_por_casa": {},
                "minimo": None, "maximo": None, "media": None, "mediana": None,
                "resumo": motivo,
            },
            "divergencias_premissas": {
                "recomendacao": {
                    "n_casas_total": 0, "numerica": False, "n_casas_com_preco_alvo": 0,
                    "qualitativa": False, "n_casas_com_categoria_classificada": 0,
                    "amostra_insuficiente_qualitativa": True, "casa_mais_otimista": None,
                    "casa_mais_cautelosa": None,
                    "criterio_otimismo": "dado insuficiente (nenhuma casa cobre o ticker)",
                },
                "premissas": {
                    "n_casas_total": 0, "n_casas_com_premissas_extraidas": 0,
                    "amostra_insuficiente": True, "premissas_divergentes": [],
                },
            },
            "revisoes_recentes": {},
            "riscos": comparacao["riscos"],
            "indicadores_adicionais": comparacao["indicadores_adicionais"],
            "pontos_atencao": [motivo],
            "fontes_evidencias": [],
        }

    estado_atual_por_casa = comparacao["estado_atual_por_casa"]
    tabela = _tabela_comparativa(estado_atual_por_casa)
    consenso = _consenso(estado_atual_por_casa)
    resumo = _resumo_executivo(comparacao["ticker"], estado_atual_por_casa, comparacao["dispersao_precos_alvo"], consenso)

    # usado so' por _pontos_atencao (chave privada, nunca exposta no
    # retorno final) - evita recalcular _consenso duas vezes.
    comparacao["_consenso_para_pontos_atencao"] = consenso
    pontos_atencao = _pontos_atencao(comparacao)
    del comparacao["_consenso_para_pontos_atencao"]

    fontes = _fontes_evidencias(comparacao["publicacoes_por_casa"])

    return {
        "disponivel": True,
        "ticker": comparacao["ticker"],
        "resumo_executivo": resumo,
        "consenso": consenso,
        "tabela_comparativa": tabela,
        "dispersao_precos_alvo": comparacao["dispersao_precos_alvo"],
        "divergencias_premissas": {
            "recomendacao": comparacao["divergencia_recomendacao"],
            "premissas": comparacao["divergencia_premissas"],
        },
        "revisoes_recentes": comparacao["evolucao_historica"],
        "riscos": comparacao["riscos"],
        "indicadores_adicionais": comparacao["indicadores_adicionais"],
        "pontos_atencao": pontos_atencao,
        "fontes_evidencias": fontes,
    }


# ============================================================
# Cobertura de research por ticker (missao "cobertura de research",
# 2026-12-04, pedido explicito do Rodrigo) - cruza o universo MONITORADO
# (CASAS, ver data/research/__init__.py) com o estado estruturado mais
# recente de cada casa (montar_relatorio_comparativo, acima - ZERO
# calculo/consulta novo duplicado, so' reorganiza + agrega 2 coisas que
# faltavam: potencial implicito e historico de versoes).
#
# Separacao em 4 grupos (pedido explicito, NUNCA misturados):
# - cobertura_existente: casas com publicacao estruturada deste ticker
#   (pode incluir casa hoje disponivel=False em CASAS - ver
#   `atualmente_monitorada` em cada item: research_premissas e'
#   PERMANENTE, dado real de quando a casa cobria o ativo nao desaparece
#   so' porque o projeto parou de tentar coletar essa casa depois).
# - cobertura_monitorada_sem_publicacao: casas disponivel=True SEM
#   nenhuma publicacao deste ticker - NUNCA tratado como neutro/
#   negativo, so' "sem dado ainda".
# - cobertura_indisponivel: casas disponivel=False em CASAS (bloqueio
#   tecnico confirmado, ver motivo_indisponivel de cada uma) - sempre a
#   MESMA lista, independente do ticker (nao e' especifico do ativo).
# - consenso: a MESMA instancia calculada por montar_relatorio_comparativo
#   (_consenso, limiar de 2 casas com recomendacao classificada) - nunca
#   recalculada aqui.
# ============================================================

def _potencial_implicito_pct(preco_alvo, preco_atual) -> tuple[float | None, str | None]:
    """(potencial_pct, motivo_indisponivel) - upside/downside do
    preco-alvo da casa vs a cotacao ATUAL (data.prices.obter_cotacao,
    mesma fonte/cache do resto do app). SEMPRE um CALCULO INTERNO do
    PREGAO (nenhuma casa monitorada expõe esse numero pronto em
    research_premissas) - nunca confundido com um dado reportado pela
    propria casa. None explicito (nunca 0, nunca omitido) quando falta
    preco-alvo numerico OU cotacao atual."""
    if not isinstance(preco_alvo, (int, float)) or isinstance(preco_alvo, bool):
        return None, "casa não publicou preço-alvo numérico"
    if not preco_atual:
        return None, "cotação atual indisponível pra calcular potencial"
    return (preco_alvo - preco_atual) / preco_atual * 100, None


def _historico_recomendacoes_por_casa(ticker: str) -> dict:
    """{casa: [versoes anteriores, mais recente primeiro]} a partir de
    research_itens_historico (ver data/research/store.py:
    listar_itens_historico) -[] por casa sem nenhuma versao arquivada;
    {} inteiro (toda casa cai no fallback [] de .get() de quem chama)
    quando o banco esta fora do ar OU a tabela ainda nao existe (as 2
    situacoes - ver docstring de listar_itens_historico - degradam pra
    'sem historico', nunca pra excecao)."""
    linhas = listar_itens_historico([ticker])
    por_casa: dict = {}
    for linha in linhas or []:
        casa = linha.get("casa")
        if not casa:
            continue
        por_casa.setdefault(casa, []).append({
            "titulo": linha.get("titulo"),
            "data": linha.get("data"),
            "recomendacao": linha.get("recomendacao"),
            "preco_alvo": linha.get("preco_alvo"),
            "substituido_em": linha.get("substituido_em"),
        })
    return por_casa


def cobertura_por_ticker(ticker: str) -> dict:
    """Visao completa de cobertura de research pra 1 ticker - pensada pra
    UI > Visão 360 > Research (ver ui/visao_360_tab.py:_render_research)
    mostrar, pro MESMO ativo: quem cobre de verdade, quem o projeto
    monitora mas ainda não tem publicação, e quem está fora do alcance
    por bloqueio técnico confirmado - nunca misturados na mesma lista.

    Nunca lança excecao: todo estado de indisponibilidade (banco fora do
    ar, cotação indisponível, tabela de histórico ausente) é explícito no
    retorno, igual ao resto deste módulo.

    Retorno (chaves sempre presentes):
    - disponivel: False só quando o banco de research_premissas está
      fora do ar (comparar_ticker/montar_relatorio_comparativo não
      respondeu) - nesse caso só `cobertura_indisponivel`/`n_monitoradas`
      (metadado puro de CASAS, não depende do banco) são confiáveis.
    - n_monitoradas: quantas casas o projeto tenta coletar hoje
      (CASAS com disponivel=True), independente deste ticker.
    - cobertura_existente: 1 entrada por casa com publicação estruturada
      deste ticker - casa, fonte, recomendação (original + categoria
      normalizada), preço-alvo, potencial_pct (CÁLCULO INTERNO, ver
      _potencial_implicito_pct), data de publicação, título, link pra
      fonte original, histórico de versões anteriores (research_itens_
      historico) e `atualmente_monitorada` (False quando a casa que
      publicou isso já não está mais em coleta ativa - CASAS pode ter
      mudado desde a publicação; dado preservado, nunca escondido).
    - cobertura_monitorada_sem_publicacao: casas disponivel=True sem
      nenhuma publicação deste ticker - casa + fonte.
    - cobertura_indisponivel: casas disponivel=False em CASAS - casa,
      fonte, motivo_indisponivel (mesma lista pra qualquer ticker).
    - consenso: dict de _consenso (mesmo critério/limiar de
      montar_relatorio_comparativo) - None só quando disponivel=False.
    - dispersao_precos_alvo / divergencia_recomendacao / fontes_evidencias:
      PASSTHROUGH direto de montar_relatorio_comparativo (zero cálculo
      novo) - só pra UI ter uma única fonte pra toda a seção de research
      por ticker, sem precisar chamar os 2 agregadores separadamente.
      None/[] quando disponivel=False."""
    ticker = (ticker or "").strip().upper()

    casas_indisponiveis = sorted(
        (c for c in CASAS if not c.get("disponivel")), key=lambda c: c["nome"],
    )
    casas_monitoradas = sorted(
        (c for c in CASAS if c.get("disponivel")), key=lambda c: c["nome"],
    )
    cobertura_indisponivel = [
        {"casa": c["nome"], "fonte": c.get("fonte"), "motivo_indisponivel": c.get("motivo_indisponivel")}
        for c in casas_indisponiveis
    ]
    n_monitoradas = len(casas_monitoradas)

    relatorio = montar_relatorio_comparativo(ticker)
    if not relatorio.get("disponivel"):
        return {
            "disponivel": False,
            "ticker": ticker,
            "motivo": relatorio.get("motivo") or "banco de research indisponível nesta checagem.",
            "n_monitoradas": n_monitoradas,
            "cobertura_existente": [],
            "cobertura_monitorada_sem_publicacao": [],
            "cobertura_indisponivel": cobertura_indisponivel,
            "consenso": None,
            "dispersao_precos_alvo": None,
            "divergencia_recomendacao": None,
            "fontes_evidencias": [],
        }

    nomes_monitorados = {c["nome"] for c in casas_monitoradas}
    casas_por_nome = {c["nome"]: c for c in CASAS}
    casas_com_publicacao = {linha["casa"] for linha in relatorio["tabela_comparativa"]}

    cot = obter_cotacao(ticker)
    preco_atual = cot.get("preco") if not cot.get("erro") else None
    historico_por_casa = _historico_recomendacoes_por_casa(ticker)

    cobertura_existente = []
    for linha in sorted(relatorio["tabela_comparativa"], key=lambda l: l["casa"]):
        potencial_pct, potencial_motivo = _potencial_implicito_pct(linha.get("preco_alvo"), preco_atual)
        casa_registrada = casas_por_nome.get(linha["casa"])
        cobertura_existente.append({
            "casa": linha["casa"],
            "fonte": casa_registrada.get("fonte") if casa_registrada else None,
            "atualmente_monitorada": linha["casa"] in nomes_monitorados,
            "recomendacao": linha.get("recomendacao_original"),
            "categoria_recomendacao": linha.get("recomendacao_categoria"),
            "preco_alvo": linha.get("preco_alvo"),
            "potencial_pct": potencial_pct,
            "potencial_pct_motivo_indisponivel": potencial_motivo,
            "data_publicacao": linha.get("data_publicacao"),
            "titulo": linha.get("titulo"),
            "link": linha.get("link"),
            "historico_recomendacoes": historico_por_casa.get(linha["casa"], []),
        })

    cobertura_monitorada_sem_publicacao = [
        {"casa": c["nome"], "fonte": c.get("fonte")}
        for c in casas_monitoradas if c["nome"] not in casas_com_publicacao
    ]

    return {
        "disponivel": True,
        "ticker": ticker,
        "n_monitoradas": n_monitoradas,
        "cobertura_existente": cobertura_existente,
        "cobertura_monitorada_sem_publicacao": cobertura_monitorada_sem_publicacao,
        "cobertura_indisponivel": cobertura_indisponivel,
        "consenso": relatorio["consenso"],
        # Passthrough de montar_relatorio_comparativo (ZERO calculo novo
        # aqui) - deixa a UI (ui/visao_360_tab.py) migrar pra usar so'
        # este retorno como fonte unica da secao de research por ticker,
        # sem precisar chamar os 2 agregadores separadamente nem duplicar
        # a leitura (cache de UI, ver _comparativo_casas_cacheado, ja
        # evita a chamada de rede/banco em duplicidade dentro do mesmo
        # render - isto aqui e' so' pra nao duplicar TAMBEM as chaves do
        # dict que a UI precisa).
        "dispersao_precos_alvo": relatorio["dispersao_precos_alvo"],
        "divergencia_recomendacao": relatorio["divergencias_premissas"]["recomendacao"],
        "fontes_evidencias": relatorio["fontes_evidencias"],
        "potencial_pct_metodologia": (
            "CÁLCULO INTERNO do PREGAO: (preço-alvo da casa - cotação atual) / cotação atual * 100 "
            "- nunca um número reportado pela própria casa de research."
        ),
    }

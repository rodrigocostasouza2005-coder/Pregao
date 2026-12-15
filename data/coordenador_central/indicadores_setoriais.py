# -*- coding: utf-8 -*-
"""Contexto setorial ADITIVO (Fase 3, M6 - "aprofundar setores PARCIAIS:
Commodities, Varejo, Tecnologia", 2026-12-15) para o resultado do Comitê
(data/coordenador_central/fluxos.py:analisar_ticker -> consolidado
["contexto_setorial"]).

POR QUE ESTE MÓDULO EXISTE
---------------------------
Auditoria de cobertura setorial apontou 3 setores com cobertura
estrutural (nenhum coletor dedicado, só o DCF genérico + o teto de `g`
de `valuation_setorial.py`) mas com dado REAL já coletado hoje que nunca
foi exposto com uma leitura setorial - sem precisar de nenhuma fonte
externa nova nem coletor novo:

  COMMODITIES (Mineração/Siderurgia, Petróleo e Gás, Agro e Alimentos,
  Papel e Celulose - mesmos 4 subsetores de
  valuation_setorial.e_commodity): o teto de `g` (`_g_teto_macro`) já
  existe pra crescimento perpétuo; faltava contexto pra qualificar SE o
  ano-base usado pelo DCF está num pico de ciclo de margem favorável -
  margem EBITDA histórica (receita/EBIT/D&A anuais já lidos por
  data/prices.py:obter_historico_financeiro_anual pro DCF operacional,
  nunca combinados em margem EBITDA por ano) e a tendência do ROIC
  trimestral (data/earnings/reviewer.py:serie_historica_br, já
  calculado dentro do fluxo do Comitê via
  data/market_researcher.py:historico_fundamentos - fundamentos_
  historicos, ZERO chamada de rede nova, só nunca repassado além do
  último ponto).

  VAREJO: modelo de negócio intensivo em giro, não margem - giro de
  ativos (data/prices.py:obter_fundamentos_avancados, já coletado desde
  a PR #432) nunca aparecia ao lado do ROIC histórico/resultado do DCF
  com um rótulo que explicasse a relevância pro setor.

  TECNOLOGIA: CAGR de receita de 3 anos (mesma obter_fundamentos_
  avancados, já coletado desde a PR #432) é o indicador mais relevante
  pra growth. Confirmado nesta missão que já está bem exposto na Visão
  360 (categoria "Crescimento", ui/visao_360_tab.py, com o intervalo
  real de anos no rótulo) - por isso este módulo ainda calcula/expõe o
  valor (consistência/testabilidade do contrato, qualquer consumidor
  futuro), mas a camada de UI desta missão NÃO duplica uma segunda
  tile idêntica pra este setor (decisão documentada, ver PR).

O QUE NÃO É FEITO AQUI (lacunas reais, sem fonte nova)
-------------------------------------------------------
  COMMODITIES: não existe (e esta missão não cria) uma série de PREÇO
  DE CICLO da commodity (ex.: preço LME do minério de ferro, Brent) pra
  normalizar margem/crescimento pelo ciclo de matéria-prima de verdade -
  mesma lacuna já documentada em valuation_setorial.py (decisão de
  2026-11-30, sem fonte paga nova). A comparação feita aqui
  (`situacao_vs_media_historica`) é só contra a MÉDIA dos exercícios
  anuais que a própria fonte (yfinance) devolve - um proxy honesto, não
  um ciclo de commodity de verdade.
  VAREJO: Same Store Sales (vendas mesmas lojas) real não existe em
  NENHUMA fonte do projeto - não é uma coleta faltante trivial, é um
  dado operacional por loja que nem yfinance nem a CVM publicam. Nenhuma
  proxy é inventada no lugar.
  TECNOLOGIA: métricas de unit economics SaaS/tech (ARR, churn, NPS,
  CAC/LTV) não são coletadas pelo projeto - CAGR de receita é o melhor
  proxy de crescimento disponível hoje, não um substituto dessas
  métricas.

CONTRATO
--------
`montar_contexto_setorial(ticker, *setores, fundamentos_historicos=None)`
devolve sempre:
  {'aplica': bool, 'setor_contexto': 'COMMODITY'|'VAREJO'|'TECNOLOGIA'|None,
   'indicadores': {...}, 'lacunas_documentadas': [str, ...]}

`aplica=False` quando nenhum dos 3 setores desta missão corresponde a
`*setores` (Utilities/Imobiliário/Seguradoras e qualquer outro setor
ficam fora de propósito, não bloqueados por engano - essa classificação
nunca decide método de valuation nem crescimento perpétuo, é SÓ
contexto exibido; `metodo_adequado`/`classificacao_g` em
valuation_setorial.py continuam a única fonte de verdade pra isso).

Nenhuma chamada de rede NOVA: `obter_historico_financeiro_anual`/
`obter_fundamentos_avancados` reaproveitam o MESMO cache (@st.cache_data
por symbol) que data/coordenador_central/premissas_operacional.py já
aciona em `_anexar_dcf_operacional` (fluxos.py) pra QUALQUER ticker
não-financeiro antes deste módulo rodar na mesma análise - por isso
chamá-los aqui de novo é, na prática, uma leitura de cache, não uma
requisição Yahoo adicional. `fundamentos_historicos` é passado pronto
pelo chamador (já é `dados_analise['fundamentos_historicos']`, produzido
por market_researcher.analise_ticker dentro do MESMO fluxo) - este
módulo nunca chama `serie_historica_br` diretamente."""
from __future__ import annotations

from math import isfinite

from data import prices
from data.coordenador_central.valuation_setorial import e_commodity

# Setores growth-prone desta missão - casados por substring normalizada,
# mesmo padrão de valuation_setorial.py (_sem_acento). Deliberadamente
# SEPARADOS (não "varejo e tecnologia juntos") porque cada um usa um
# indicador diferente (giro de ativos x CAGR de receita) - ver docstring
# do módulo. Saúde fica fora desta missão (não pedida pelo escopo de M6).
_TERMOS_VAREJO = ("varejo",)
_TERMOS_TECNOLOGIA = ("tecnologia",)

SETOR_COMMODITY = "COMMODITY"
SETOR_VAREJO = "VAREJO"
SETOR_TECNOLOGIA = "TECNOLOGIA"

# Limiar (p.p.) pra classificar a margem EBITDA do ano mais recente
# contra a média dos exercícios anteriores disponíveis - escolha
# documentada (não calibrada estatisticamente), mesma ordem de grandeza
# dos demais limiares de "tendência" já usados no projeto (ver
# data/earnings/reviewer.py:_LIMIAR_TENDENCIA_PP). NUNCA um gatilho de
# bloqueio - só decide qual rótulo de contexto aparece. Público (sem
# "_") porque a camada de UI (ui/visao_360_tab.py) cita o mesmo número
# no texto explicativo - nunca duplicar o valor em 2 lugares.
LIMIAR_MARGEM_VS_MEDIA_PP = 2.0


def _num(valor):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    valor = float(valor)
    return valor if isfinite(valor) else None


def _sem_acento(texto: str) -> str:
    import unicodedata
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in texto if not unicodedata.combining(c)).lower()


def _setor_corresponde(termos, *setores) -> bool:
    for setor in setores:
        texto = _sem_acento(setor)
        if texto and any(termo in texto for termo in termos):
            return True
    return False


def e_varejo(*setores) -> bool:
    return _setor_corresponde(_TERMOS_VAREJO, *setores)


def e_tecnologia(*setores) -> bool:
    return _setor_corresponde(_TERMOS_TECNOLOGIA, *setores)


def _margem_ebitda_historica(historico: dict | None) -> dict:
    """Margem EBITDA por exercício anual (EBITDA = EBIT + D&A, ambos já
    lidos de income_stmt/cashflow por
    data/prices.py:obter_historico_financeiro_anual - mesmo histórico
    usado pelo DCF operacional) - NUNCA calculada antes desta missão.
    `situacao_vs_media_historica` compara o exercício mais recente
    contra a MÉDIA dos exercícios anteriores disponíveis (ver
    LIMIAR_MARGEM_VS_MEDIA_PP) - proxy honesto de "pico de margem",
    NUNCA um ciclo de commodity de verdade (ver docstring do módulo)."""
    historico = historico or {}
    if not historico.get("disponivel"):
        return {
            "disponivel": False,
            "motivo": historico.get("motivo") or "Histórico financeiro anual (yfinance) indisponível nesta checagem.",
            "anos": [], "serie_pct": [], "atual_pct": None, "media_historica_pct": None,
            "situacao_vs_media_historica": None,
        }
    anos = historico.get("anos") or []
    receitas = historico.get("receita") or []
    ebits = historico.get("ebit") or []
    das = historico.get("depreciacao_amortizacao") or []
    pontos = []  # [(ano, margem_pct)], ordem de `anos` = mais recente primeiro
    for ano, receita, ebit, da in zip(anos, receitas, ebits, das):
        receita_n, ebit_n, da_n = _num(receita), _num(ebit), _num(da)
        if receita_n is None or receita_n <= 0 or ebit_n is None or da_n is None:
            continue
        pontos.append((ano, ((ebit_n + da_n) / receita_n) * 100))
    if not pontos:
        return {
            "disponivel": False,
            "motivo": "EBIT, depreciação/amortização ou receita anual indisponível nos exercícios "
                      "retornados pela fonte para calcular margem EBITDA histórica.",
            "anos": [], "serie_pct": [], "atual_pct": None, "media_historica_pct": None,
            "situacao_vs_media_historica": None,
        }
    atual_pct = pontos[0][1]
    anteriores_pct = [m for _, m in pontos[1:]]
    media_historica_pct = sum(anteriores_pct) / len(anteriores_pct) if anteriores_pct else None
    situacao = None
    if media_historica_pct is not None:
        delta = atual_pct - media_historica_pct
        if delta >= LIMIAR_MARGEM_VS_MEDIA_PP:
            situacao = "ACIMA_DA_MEDIA_HISTORICA"
        elif delta <= -LIMIAR_MARGEM_VS_MEDIA_PP:
            situacao = "ABAIXO_DA_MEDIA_HISTORICA"
        else:
            situacao = "PROXIMA_DA_MEDIA_HISTORICA"
    return {
        "disponivel": True, "motivo": None,
        "anos": [a for a, _ in pontos],
        "serie_pct": [round(m, 2) for _, m in pontos],
        "atual_pct": atual_pct,
        "media_historica_pct": media_historica_pct,
        "situacao_vs_media_historica": situacao,
    }


def _roic_historico_contexto(fundamentos_historicos: dict | None) -> dict:
    """Repassa `roic_pct` (série trimestral não anualizada + tendência)
    de `fundamentos_historicos` (já calculado por
    data/earnings/reviewer.py:serie_historica_br dentro do MESMO fluxo
    do Comitê, via market_researcher.analise_ticker - ZERO chamada de
    rede nova, ver docstring do módulo) - nunca recalculado aqui."""
    historico = fundamentos_historicos or {}
    if not historico.get("disponivel"):
        return {
            "disponivel": False,
            "motivo": historico.get("motivo") or "Série histórica trimestral (CVM) indisponível para este ticker nesta consulta.",
            "serie_pct": [], "tendencia": None,
        }
    roic = historico.get("roic_pct") or {}
    serie = [v for v in (roic.get("serie") or []) if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if not serie:
        return {
            "disponivel": False,
            "motivo": "ROIC trimestral não reportado pela CVM nos períodos consultados nesta janela.",
            "serie_pct": [], "tendencia": None,
        }
    return {"disponivel": True, "motivo": None, "serie_pct": serie, "tendencia": roic.get("tendencia")}


_LACUNA_COMMODITY = (
    "Normalização de margem/crescimento pelo CICLO de preço da matéria-prima (ex.: preço do minério "
    "de ferro, Brent) não é calculada - o PREGÃO não tem (e esta missão não cria) uma fonte de preço "
    "de ciclo normalizado (mesma decisão documentada em valuation_setorial.py, 2026-11-30, sem fonte "
    "paga nova). A comparação acima é contra a média dos exercícios anuais que a própria fonte "
    "reporta - um proxy honesto, não um ciclo de commodity de verdade."
)
_LACUNA_VAREJO = (
    "Same Store Sales (vendas mesmas lojas) real não existe em nenhuma fonte do projeto - não é uma "
    "coleta faltante trivial: é um dado operacional por loja que nem yfinance nem a CVM publicam "
    "publicamente. Nenhuma proxy é inventada no lugar."
)
_LACUNA_TECNOLOGIA = (
    "Métricas de unit economics de SaaS/tecnologia (ARR, churn, NPS, CAC/LTV) não são coletadas pelo "
    "projeto. CAGR de receita de 3 anos é o melhor proxy de crescimento disponível hoje - já exposto "
    "na Visão 360 (categoria Crescimento) - mas não substitui essas métricas."
)


def montar_contexto_setorial(ticker: str, *setores, fundamentos_historicos: dict | None = None) -> dict:
    """Despachante: classifica o(s) rótulo(s) de setor informados em um
    dos 3 setores desta missão (COMMODITY/VAREJO/TECNOLOGIA) e monta o
    dict de indicadores relevantes - sempre ADITIVO, nunca altera
    método/premissa de valuation (ver docstring do módulo).

    `ticker` é usado só pra acionar `obter_historico_financeiro_anual`/
    `obter_fundamentos_avancados` (cache hit na prática, ver docstring).
    `fundamentos_historicos` é o dict já produzido por
    market_researcher.analise_ticker (`dados_analise['fundamentos_
    historicos']`) - None quando o chamador não tiver isso à mão (nunca
    buscado aqui dentro)."""
    ticker = (ticker or "").strip().upper()
    base = {"aplica": False, "setor_contexto": None, "indicadores": {}, "lacunas_documentadas": []}
    if not ticker:
        return base

    if e_commodity(*setores):
        historico = prices.obter_historico_financeiro_anual(ticker)
        margem_info = _margem_ebitda_historica(historico)
        roic_info = _roic_historico_contexto(fundamentos_historicos)
        return {
            "aplica": True,
            "setor_contexto": SETOR_COMMODITY,
            "indicadores": {
                "margem_ebitda_historica": margem_info,
                "roic_historico": roic_info,
            },
            "lacunas_documentadas": [_LACUNA_COMMODITY],
        }

    if e_varejo(*setores):
        fund_avancados = prices.obter_fundamentos_avancados(ticker)
        roic_info = _roic_historico_contexto(fundamentos_historicos)
        return {
            "aplica": True,
            "setor_contexto": SETOR_VAREJO,
            "indicadores": {
                "giro_ativos": _num(fund_avancados.get("giro_ativos")),
                "roic_historico": roic_info,
            },
            "lacunas_documentadas": [_LACUNA_VAREJO],
        }

    if e_tecnologia(*setores):
        fund_avancados = prices.obter_fundamentos_avancados(ticker)
        return {
            "aplica": True,
            "setor_contexto": SETOR_TECNOLOGIA,
            "indicadores": {
                "cagr_receita_3a_pct": _num(fund_avancados.get("cagr_receita_3a_pct")),
                "anos_disponiveis_receita": fund_avancados.get("anos_disponiveis_receita") or [],
            },
            "lacunas_documentadas": [_LACUNA_TECNOLOGIA],
        }

    return base

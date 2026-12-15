# -*- coding: utf-8 -*-
"""Framework de red flags de qualidade contábil (Fase 3, módulo M2,
2026-12-15, missão "red flags/sensibilidade estendida").

POR QUE ESTE MÓDULO EXISTE
--------------------------
O DCF operacional (data/coordenador_central/dcf_operacional.py) já tem
2 guards reais que BLOQUEIAM o cálculo quando o resultado perde
significado econômico:

1. `premissas_operacional.py` (`ebitda_fundamentos > receita_base`):
   EBITDA reportado maior que a receita do histórico é contabilmente
   impossível - inconsistência de ESCALA do dado (caso real: PETR4).
2. `dcf_operacional.py` (`patrimonio <= 0`): valor de patrimônio
   negativo não existe economicamente (responsabilidade limitada dos
   acionistas) - caso real: RAIL3 (ver docs/investigacao-capex-
   estrutural-rail3-20261214.md).

Os dois são BLOQUEIOS porque violam uma identidade contábil/econômica
real - não são "qualidade ruim", são resultados matematicamente sem
sentido. Este módulo generaliza o MESMO padrão de leitura de dado real
(zero taxa/limiar inventado sem fonte) para sinais que são real e
genuinamente mais fracos: nunca tornam o resultado numérico sem
sentido, só sugerem que o lucro/a folga de caixa/o nível de
investimento merece um olhar mais cético. Por isso TODO achado aqui
vira um ALERTA informativo (`alertas_qualidade`), nunca um bloqueio
novo - o pedido explícito desta missão é não criar nenhum terceiro
bloqueio.

REGRA DE ALERTA VS. BLOQUEIO (reafirmada, não um critério novo)
-----------------------------------------------------------------
Só bloqueia quando o resultado matemático perde significado econômico
sob uma identidade contábil real (os 2 casos acima). Qualquer outro
achado - por mais forte que o padrão histórico pareça - é um alerta que
ACOMPANHA o resultado sem impedi-lo. Os 3 red flags abaixo nunca setam
`disponivel=False` em nenhum motor; eles só populam uma lista anexada
ao resultado já calculado.

OS 3 RED FLAGS IMPLEMENTADOS (dado já coletado hoje, zero coletor novo)
-------------------------------------------------------------------------
1. `divergencia_lucro_caixa`: Net Income consistentemente MAIOR que o
   FCO (Operating Cash Flow) ao longo de vários exercícios reais
   (data/prices.py:obter_historico_financeiro_anual, campos
   'net_income'/'fco' - adicionados nesta mesma missão, mesmas 2 linhas
   que obter_fundamentos_avancados já lia pro ano mais recente, agora
   expostas como série). Lucro contábil sistematicamente acima da
   geração de caixa operacional é um sinal clássico de qualidade de
   lucro questionável (accruals altos, reconhecimento de receita
   agressivo, etc. - não dá pra saber qual, só que a dissociação é
   real e recorrente, não 1 ano atípico).
2. `cobertura_juros_deteriorando`: a série de cobertura de juros (EBIT
   / |Interest Expense|, mesmo cálculo de obter_fundamentos_avancados,
   recalculado aqui ano a ano a partir de 'ebit'/'interest_expense' do
   histórico) caindo CONSISTENTEMENTE ano a ano E abaixo de 1,5x no
   exercício mais recente. Limiar citado, não inventado: A. Damodaran
   (NYU Stern, tabela pública "Ratings, Interest Coverage Ratios and
   Default Spreads", atualizada periodicamente em
   pages.stern.nyu.edu/~adamodar/ - reproduzida em "Investment
   Valuation") mapeia cobertura de juros a rating sintético; a faixa
   abaixo de ~1,5x cai em B-/CCC (grau especulativo, risco de solvência
   elevado) nas tabelas publicadas pra empresas não-financeiras - 1,5x
   é o limite superior dessa faixa de risco elevado, não um número
   escolhido sem referência.
3. `capex_estrutural_alto`: CAPEX/receita subindo CONSISTENTEMENTE
   (estritamente, ano a ano, sem nenhum recuo) ao longo de toda a
   janela histórica disponível, sem nenhum sinal de desaceleração -
   MESMO padrão medido na investigação real do RAIL3 (#451: CAPEX/
   receita 27,6%→33,7%→39,4%→44,0% nos 4 exercícios 2022-2025, alta
   monotônica) - naquela investigação ficou provado que esse padrão
   SOZINHO não justifica bloqueio (RAIL3 só bloqueia pelo guard de
   patrimônio negativo, que é uma consequência mecânica diferente,
   combinando CAPEX alto + dívida real + Ke alto - ver seção 7 do
   documento). Aqui vira só alerta informativo, sempre.

O QUE FICOU DE FORA (lacuna de coleta, não escolha de escopo)
-----------------------------------------------------------------
Recebíveis/estoque vs. receita (CVM trimestral): data/earnings/
reviewer.py (fonte de dado estruturado trimestral da CVM usada no
projeto) NÃO extrai nenhuma conta de contas a receber nem estoque hoje
- confirmado por busca no módulo nesta missão (zero ocorrência de
"recebív*"/"estoque"/"inventory"/"receivable"). Implementar esse red
flag exigiria um coletor NOVO (nova conta do plano de contas CVM, nunca
testada contra dado real) - fora do que esta missão autorizou ("dado já
coletado hoje"). Documentado aqui como lacuna de coleta, não
implementado.

ONDE É EXPOSTO
---------------
`calcular_alertas_qualidade(ticker, historico=None)` é chamada por
data/coordenador_central/fluxos.py:_anexar_dcf_operacional e anexada
como `consolidado['dcf_operacional']['alertas_qualidade']` - sempre uma
lista (vazia quando não há achado ou quando o histórico não está
disponível), nunca interrompe o cálculo do DCF em si."""
from __future__ import annotations

from data import prices
from data.coordenador_central.premissas_automaticas import _num

# Limiar de cobertura de juros (ver docstring do módulo pra fonte: A.
# Damodaran, tabela pública "Ratings, Interest Coverage Ratios and
# Default Spreads") - abaixo disso, cobertura cai na faixa de rating
# sintético B-/CCC (grau especulativo, risco de solvência elevado).
LIMIAR_COBERTURA_JUROS_RISCO = 1.5

# Mínimo de pares/pontos reais exigido antes de chamar qualquer padrão
# de "consistente" - 2 pontos nunca comprovam tendência (podem ser 1
# ano atípico comparado a outro); 3 é o menor número que distingue
# "tendência" de "comparação entre 2 anos".
MINIMO_PONTOS_TENDENCIA = 3

TIPO_ALERTA_LUCRO_CAIXA = "divergencia_lucro_caixa"
TIPO_ALERTA_COBERTURA_JUROS = "cobertura_juros_deteriorando"
TIPO_ALERTA_CAPEX_ESTRUTURAL = "capex_estrutural_alto"


def _alerta(tipo: str, mensagem: str, evidencia: dict) -> dict:
    return {
        "tipo": tipo,
        "severidade": "alerta",  # nunca "bloqueio" - ver docstring do módulo
        "mensagem": mensagem,
        "evidencia": evidencia,
    }


def _pares_validos(serie_a: list, serie_b: list) -> list:
    """[(a, b), ...] só nas posições onde AMBAS as séries têm número
    finito - mesmo alinhamento posicional de 'anos' usado no resto do
    projeto (data/coordenador_central/premissas_operacional.py)."""
    pares = []
    for a, b in zip(serie_a or [], serie_b or []):
        na, nb = _num(a), _num(b)
        if na is not None and nb is not None:
            pares.append((na, nb))
    return pares


def _alerta_divergencia_lucro_caixa(historico: dict) -> dict | None:
    """Net Income consistentemente MAIOR que o FCO ao longo de vários
    exercícios reais - ver item 1 da docstring do módulo. 'anos' do
    histórico vem do mais recente pro mais antigo; a ordem cronológica
    não importa aqui (ao contrário dos red flags de tendência abaixo) -
    o critério é "na maioria dos exercícios disponíveis", não uma
    direção no tempo."""
    anos = historico.get("anos") or []
    pares = list(zip(anos, historico.get("net_income") or [], historico.get("fco") or []))
    pares_validos = [(ano, _num(ni), _num(fco)) for ano, ni, fco in pares]
    pares_validos = [(ano, ni, fco) for ano, ni, fco in pares_validos if ni is not None and fco is not None]
    if len(pares_validos) < MINIMO_PONTOS_TENDENCIA:
        return None
    anos_lucro_maior = [ano for ano, ni, fco in pares_validos if ni > fco]
    if len(anos_lucro_maior) != len(pares_validos):
        return None  # só alerta quando TODOS os exercícios disponíveis mostram o padrão
    return _alerta(
        TIPO_ALERTA_LUCRO_CAIXA,
        f"Lucro líquido maior que o caixa operacional gerado (FCO) em todos os "
        f"{len(pares_validos)} exercícios anuais disponíveis ({', '.join(str(a) for a, _, _ in pares_validos)}) "
        "- qualidade do lucro questionável (accruals altos ou reconhecimento de receita que ainda não virou "
        "caixa); não indica, por si só, erro de modelo ou fraude - só que o lucro contábil está "
        "sistematicamente à frente do caixa real gerado.",
        {
            "anos": [a for a, _, _ in pares_validos],
            "net_income": [ni for _, ni, _ in pares_validos],
            "fco": [fco for _, _, fco in pares_validos],
            "fonte": "yfinance income_stmt (Net Income) / cashflow (Operating Cash Flow) - "
                     "data/prices.py:obter_historico_financeiro_anual",
        },
    )


def _alerta_cobertura_juros_deteriorando(historico: dict) -> dict | None:
    """Cobertura de juros (EBIT / |Interest Expense|) caindo
    consistentemente ano a ano E abaixo do limiar de risco - ver item 2
    da docstring do módulo. Precisa de ordem CRONOLÓGICA (mais antigo
    primeiro) pra avaliar "caindo ano a ano" - 'anos'/'ebit'/
    'interest_expense' do histórico vêm do mais recente primeiro, então
    invertidos aqui."""
    anos = historico.get("anos") or []
    ebit = historico.get("ebit") or []
    interest = historico.get("interest_expense") or []
    pontos = []
    for ano, e, i in zip(anos, ebit, interest):
        e_num, i_num = _num(e), _num(i)
        if e_num is None or i_num is None:
            continue
        despesa_abs = abs(i_num)
        if despesa_abs <= 0:
            continue
        pontos.append((ano, e_num / despesa_abs))
    if len(pontos) < MINIMO_PONTOS_TENDENCIA:
        return None
    pontos.sort(key=lambda par: par[0])  # cronológico (mais antigo primeiro)
    coberturas = [c for _, c in pontos]
    caindo_consistente = all(coberturas[i + 1] < coberturas[i] for i in range(len(coberturas) - 1))
    cobertura_atual = coberturas[-1]
    if not caindo_consistente or cobertura_atual >= LIMIAR_COBERTURA_JUROS_RISCO:
        return None
    return _alerta(
        TIPO_ALERTA_COBERTURA_JUROS,
        f"Cobertura de juros (EBIT ÷ despesa financeira) caiu de forma consistente em todos os "
        f"{len(pontos)} exercícios anuais disponíveis ({pontos[0][1]:.2f}x em {pontos[0][0]} → "
        f"{cobertura_atual:.2f}x em {pontos[-1][0]}), terminando abaixo de {LIMIAR_COBERTURA_JUROS_RISCO:.1f}x - "
        "faixa de risco de solvência elevado (rating sintético B-/CCC, tabela pública de A. Damodaran, "
        "NYU Stern, 'Ratings, Interest Coverage Ratios and Default Spreads').",
        {
            "anos": [a for a, _ in pontos],
            "cobertura_juros": [round(c, 4) for _, c in pontos],
            "limiar_risco": LIMIAR_COBERTURA_JUROS_RISCO,
            "fonte": "yfinance income_stmt (EBIT / Interest Expense) - "
                     "data/prices.py:obter_historico_financeiro_anual",
        },
    )


def _alerta_capex_estrutural_alto(historico: dict) -> dict | None:
    """CAPEX/receita subindo estritamente ano a ano, sem nenhum recuo,
    em toda a janela histórica disponível - ver item 3 da docstring do
    módulo (mesmo padrão medido no RAIL3/#451, nunca bloqueante)."""
    anos = historico.get("anos") or []
    receita = historico.get("receita") or []
    capex = historico.get("capex") or []
    pontos = []
    for ano, r, c in zip(anos, receita, capex):
        r_num, c_num = _num(r), _num(c)
        if r_num is None or c_num is None or r_num <= 0:
            continue
        pontos.append((ano, c_num / r_num))
    if len(pontos) < MINIMO_PONTOS_TENDENCIA:
        return None
    pontos.sort(key=lambda par: par[0])  # cronológico (mais antigo primeiro)
    razoes = [razao for _, razao in pontos]
    subindo_estrito = all(razoes[i + 1] > razoes[i] for i in range(len(razoes) - 1))
    if not subindo_estrito:
        return None
    return _alerta(
        TIPO_ALERTA_CAPEX_ESTRUTURAL,
        f"CAPEX/receita subiu em todos os {len(pontos)} exercícios anuais disponíveis "
        f"({razoes[0]:.1%} em {pontos[0][0]} → {razoes[-1]:.1%} em {pontos[-1][0]}), sem nenhum sinal real de "
        "desaceleração no período coberto - mesmo padrão documentado para RAIL3 "
        "(docs/investigacao-capex-estrutural-rail3-20261214.md); isso, sozinho, não torna o DCF inválido "
        "(FCF pode continuar positivo - ver guard de patrimônio negativo em dcf_operacional.py pro critério "
        "que de fato bloqueia), só indica um nível de investimento crescente que vale acompanhar.",
        {
            "anos": [a for a, _ in pontos],
            "capex_sobre_receita": [round(r, 4) for _, r in pontos],
            "fonte": "yfinance income_stmt (receita) / cashflow (CAPEX) - "
                     "data/prices.py:obter_historico_financeiro_anual",
        },
    )


def calcular_alertas_qualidade(ticker: str, historico: dict | None = None) -> dict:
    """Roda os 3 red flags acima pra `ticker` e devolve
    {'disponivel', 'motivo' (quando disponivel=False), 'alertas' (lista,
    sempre presente, vazia quando nenhum padrão disparou), 'historico_
    anos_usados'}. Nunca bloqueia nada - 'disponivel' aqui só descreve
    se o histórico necessário existia pra sequer tentar os cálculos
    (não é um bloqueio econômico, é uma checagem de insumo, mesma
    convenção do resto do projeto). Nunca lança exceção: qualquer falha
    de rede/dado vira 'disponivel': False com motivo explícito (mesmo
    padrão de robustez de fluxos.py).

    `historico` (opcional): já aceita o dict pronto de
    data/prices.py:obter_historico_financeiro_anual, pra quem chama
    reaproveitar uma busca já feita (ex.: fluxos.py, que já roda
    montar_premissas_dcf_operacional pro mesmo ticker) - zero chamada de
    rede nova quando fornecido."""
    ticker = (ticker or "").strip().upper()
    try:
        if historico is None:
            historico = prices.obter_historico_financeiro_anual(ticker)
    except Exception as exc:
        return {
            "disponivel": False,
            "motivo": f"falha inesperada ao buscar histórico financeiro anual: {exc!r}",
            "alertas": [],
            "historico_anos_usados": [],
        }

    if not isinstance(historico, dict) or not historico.get("disponivel"):
        return {
            "disponivel": False,
            "motivo": (historico or {}).get("motivo") or "histórico financeiro anual indisponível.",
            "alertas": [],
            "historico_anos_usados": [],
        }

    try:
        alertas = [
            a for a in (
                _alerta_divergencia_lucro_caixa(historico),
                _alerta_cobertura_juros_deteriorando(historico),
                _alerta_capex_estrutural_alto(historico),
            )
            if a is not None
        ]
    except Exception as exc:
        return {
            "disponivel": False,
            "motivo": f"falha inesperada ao calcular red flags de qualidade contábil: {exc!r}",
            "alertas": [],
            "historico_anos_usados": historico.get("anos") or [],
        }

    return {
        "disponivel": True,
        "alertas": alertas,
        "historico_anos_usados": historico.get("anos") or [],
    }

# -*- coding: utf-8 -*-
"""Seleção de método de valuation por estrutura de capital + modelo de
múltiplo justo para instituições financeiras e seguradoras.

POR QUE ESTE MÓDULO EXISTE
--------------------------
Achado da revisão estrutural de 2026-11-28, reproduzido com dado real de
BBSE3 (BB Seguridade, holding de seguros): o único motor de valuation
próprio do PREGÃO é um DCF de FCFF líquido de dívida
(data/coordenador_central/dcf.py) e a tela o oferecia para QUALQUER
empresa, inclusive uma seguradora - onde ele é estruturalmente
inadequado, não só impreciso:

1. "Dívida líquida" não é alavancagem operacional numa instituição
   financeira: captação/provisões técnicas são INSUMO da operação, não
   financiamento de ativo produtivo. Subtrair dívida líquida do valor da
   firma pressupõe uma separação entre capital operacional e financeiro
   que não existe nesse setor. Em BBSE3 a dívida líquida reportada é
   NEGATIVA (-R$ 4,57 bi, medido em 2026-11-28), então o DCF genérico a
   somaria ao equity como se fosse caixa excedente livre.
2. "Fluxo de caixa livre" de banco/seguradora não tem o significado de
   FCFF (não há capex industrial nem capital de giro no sentido usual); o
   que sobra para o acionista é limitado por capital regulatório
   (Solvência II/Susep, Basileia), não por reinvestimento operacional.

O método aceito no mercado para esse caso é múltiplo justo derivado de
rentabilidade - o P/VP justificado de Gordon:

    P/VP justo = (ROE - g) / (Ke - g)
    preço justo = P/VP justo × VPA

que é a mesma identidade do modelo de Gordon aplicada a um banco
(dividendo = lucro × payout, payout = 1 - g/ROE), e por isso só exige
ROE, crescimento perpétuo, custo de capital próprio e valor patrimonial
por ação - nunca FCFF nem dívida líquida.

O QUE ESTE MÓDULO NÃO FAZ
-------------------------
Não escolhe Ke nem g. Mesmo contrato de dcf.py: só calcula com premissas
EXPLÍCITAS e rastreáveis, devolvendo `disponivel=False` com os campos
faltantes nomeados quando elas não vierem. O PREGÃO nunca assume taxa de
desconto nem crescimento perpétuo - nem aqui, nem no DCF.

Também não é um segundo motor do DCF: para empresa não-financeira este
módulo só RECOMENDA o método (ver `metodo_adequado`) e deixa o cálculo
com o motor único de sempre.

CLASSIFICAÇÃO DO CRESCIMENTO PERPÉTUO (g) PRA COMMODITY E GROWTH
-----------------------------------------------------------------
Missão "metodologia dedicada pra commodity/growth" (2026-11-30), achado
real da auditoria (docs/auditoria-valuation-autonomo-cenarios-
20261130.md): o crescimento sustentável automático
(data/coordenador_central/premissas_automaticas.py:_g_sustentavel,
g = ROE × (1 − payout), travado pelo teto macro) bloqueia o DCF com
`g negativo` sempre que o payout do ano-base consome mais do que o ROE
sustenta - achado real em 2 classes de empresa, não hipotético:

- VALE3 (commodity, mineração/siderurgia): payout real de 508,2%
  (2026-11-30) - efeito real de distribuição de caixa acumulado num ano
  de ciclo favorável, não um erro de dado. O payout histórico de uma
  cíclica não é um sinal de crescimento perpétuo (o ROE/payout de
  commodity oscila com o preço da matéria-prima, não com a maturidade
  do negócio); o ideal seria normalizar o crescimento pelo CICLO de
  preço da commodity, mas o PREGÃO não tem (e esta missão não cria) uma
  fonte de preço de ciclo normalizado - ver docs/auditoria-valuation-
  autonomo-cenarios-20261130.md, seção 5, aviso sobre fonte paga nova.
- MGLU3 (varejo, growth-like): payout real de 23% (2026-11-30) é BAIXO
  (reinvestimento, não maturidade), mas o ROE do período também está
  marginal/negativo (empresa em reestruturação) - o modelo correto
  seria unit economics/trajetória até geração de caixa (CAC/LTV), dado
  que o projeto não coleta hoje (fora de escopo, ver docstring de
  premissas_automaticas.py).

DECISÃO (documentada, não uma estimativa inventada): nos dois casos, a
alternativa mais simples e honesta - sem fonte nova nem estimativa de
ciclo/unit economics fabricada - é usar o MESMO teto macro que já trava
o crescimento sustentável de qualquer empresa (Focus IPCA + crescimento
real conservador, config.CRESCIMENTO_REAL_TETO_PADRAO) DIRETO como
g_base, só quando o ROE × (1 − payout) sair negativo (nunca quando ele
já é válido - "não refazer o que já funciona": o `min(g_roe, teto)`
existente já trava o g em caso de ROE alto/acelerado, então uma
commodity/growth com payout normal e ROE positivo continua usando o
ROE real, sem mudança de comportamento).

Classificação (ver `metodo_adequado`, que devolve `classificacao_g`):
  CLASSIFICACAO_G_ROE_SUSTENTAVEL (padrão, qualquer setor): ROE × (1 −
    payout), travado pelo teto - comportamento da PR #373, inalterado.
  CLASSIFICACAO_G_TETO_MACRO_COMMODITY: setor de commodity cíclica
    (mineração/siderurgia, petróleo e gás, agro e alimentos, papel e
    celulose - ver `_TERMOS_COMMODITY`) - SEMPRE elegível ao teto macro
    quando o ROE × (1 − payout) sair negativo, independente de payout.
  CLASSIFICACAO_G_TETO_MACRO_GROWTH: setor growth-prone (varejo,
    tecnologia, saúde - ver `_TERMOS_GROWTH_SETOR`) E payout real desta
    consulta abaixo de `config.PAYOUT_MAXIMO_GROWTH` (30%, "baixo ou
    negativo" nos dados reais já coletados) - elegível ao teto macro
    quando o ROE × (1 − payout) sair negativo. Critério objetivo
    testado contra dado real (2026-11-30): o exemplo original ("setor
    growth combinado com crescimento de receita ALTO e payout baixo")
    foi checado contra MGLU3 real e NÃO se sustentou - receita_yoy_pct
    de MGLU3 nesta consulta é -0,9% (achatada, não "alta"), enquanto o
    payout (22,95%) é claramente baixo. Exigir receita alta deixaria de
    cobrir exatamente o caso real que esta missão precisa resolver;
    por isso o critério usado é setor growth-prone + payout real baixo/
    negativo (sinal direto de reinvestimento, sempre presente quando o
    DCF chega a esta decisão - payout é campo obrigatório do DCF). O
    requisito de payout BAIXO (não só "setor growth") evita aplicar o
    teto macro a uma empresa madura do mesmo setor com payout normal e
    ROE só pontualmente negativo - nesse caso o bloqueio real continua
    de pé (sinal de que o ROE negativo é um achado a reportar, não uma
    característica estrutural do negócio).
"""
from __future__ import annotations

from math import isfinite

import config

# Setores (rótulo de config.IBOVESPA_SETORES / yfinance) em que o DCF de
# FCFF líquido de dívida é estruturalmente inadequado - ver docstring.
# Casado por substring normalizada, porque a mesma empresa aparece como
# "Seguros" (universo interno) e "Insurance - Diversified"/"Financial
# Services" (yfinance), e nenhum dos dois é canônico.
_TERMOS_FINANCEIRO = (
    "banco", "bancos", "seguro", "seguros", "seguridade", "previdencia",
    "insurance", "bank", "financial services", "capital markets",
    "asset management", "resseguro",
)

# Setores (rótulo de config.IBOVESPA_SETORES / yfinance) de commodity
# cíclica - preço/margem/ROE oscilam com o ciclo da matéria-prima, não
# com a maturidade do negócio (ver docstring do módulo). Casado por
# substring normalizada, mesmo padrão de `_TERMOS_FINANCEIRO`. Prioriza
# os rótulos curados de config.IBOVESPA_SETORES (é o que o despacho
# automático real - data/coordenador_central/fluxos.py - sempre passa);
# os termos em inglês (yfinance sector/industry) cobrem só os casos
# INEQUÍVOCOS (confirmado com dado real 2026-11-30: VALE3 -> "Other
# Industrial Metals & Mining", GGBR4 -> "Steel", PETR4 -> "Oil & Gas
# Integrated", SUZB3 -> "Paper & Paper Products") - de propósito SEM
# categorias amplas/ambíguas (ex.: "Packaged Foods", que cobre marca
# de consumo não-cíclica também), pra não classificar commodity por
# acidente fora do universo curado.
_TERMOS_COMMODITY = (
    "mineracao e siderurgia", "mineracao", "siderurgia",
    "metals & mining", "metals and mining", "steel", "iron ore",
    "petroleo e gas", "petroleo", "oil & gas", "oil and gas",
    "agro e alimentos",
    "papel e celulose", "paper & paper products", "paper and paper products",
)

# Setores em que payout baixo/negativo é um sinal real de reinvestimento
# (growth), não de dificuldade financeira - ver docstring do módulo.
# Só os 3 rótulos curados pedidos pela missão (varejo/tecnologia/saúde) -
# deliberadamente NÃO expandido pra rótulos yfinance aqui: o despacho
# automático real só passa o rótulo curado de config.IBOVESPA_SETORES
# (ver premissas_automaticas.py:montar_premissas_dcf), e qualquer
# rótulo yfinance "growth-ish" (ex.: "Consumer Cyclical") é amplo
# demais pra decidir isso sem revisão - risco de falso positivo maior
# que o benefício.
_TERMOS_GROWTH_SETOR = ("varejo", "tecnologia", "saude")

METODO_DCF_FCFF = "DCF_FCFF"
METODO_PVP_GORDON = "PVP_GORDON"

# `classificacao_g` (devolvido por `metodo_adequado`) - qual crescimento
# perpétuo usar dentro do DCF de FCFF quando ROE × (1 − payout) sair
# negativo. Ver docstring do módulo pro racional completo.
CLASSIFICACAO_G_ROE_SUSTENTAVEL = "ROE_SUSTENTAVEL"
CLASSIFICACAO_G_TETO_MACRO_COMMODITY = "TETO_MACRO_COMMODITY"
CLASSIFICACAO_G_TETO_MACRO_GROWTH = "TETO_MACRO_GROWTH"

_DESCRICAO_METODO = {
    METODO_DCF_FCFF: (
        "DCF de fluxo de caixa livre da firma (5 anos + valor terminal por Gordon Growth), "
        "líquido de dívida"
    ),
    METODO_PVP_GORDON: (
        "P/VP justificado por rentabilidade — (ROE − g) ÷ (Ke − g), aplicado ao valor "
        "patrimonial por ação"
    ),
}


def _num(valor):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    valor = float(valor)
    return valor if isfinite(valor) else None


def _sem_acento(texto: str) -> str:
    import unicodedata
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in texto if not unicodedata.combining(c)).lower()


def e_instituicao_financeira(*setores) -> bool:
    """True quando QUALQUER um dos rótulos de setor informados indica
    banco/seguradora. Aceita vários porque as fontes discordam entre si
    (universo interno x yfinance) e basta uma identificar o setor."""
    for setor in setores:
        texto = _sem_acento(setor)
        if texto and any(termo in texto for termo in _TERMOS_FINANCEIRO):
            return True
    return False


def e_commodity(*setores) -> bool:
    """True quando QUALQUER rótulo de setor informado indica commodity
    cíclica (mineração/siderurgia, petróleo e gás, agro e alimentos,
    papel e celulose) - ver `_TERMOS_COMMODITY` e docstring do módulo."""
    for setor in setores:
        texto = _sem_acento(setor)
        if texto and any(termo in texto for termo in _TERMOS_COMMODITY):
            return True
    return False


def _setor_growth_elegivel(*setores) -> bool:
    """True quando QUALQUER rótulo de setor informado é growth-prone
    (varejo, tecnologia, saúde) - ver `_TERMOS_GROWTH_SETOR` e docstring
    do módulo. Sozinho NÃO basta pra classificar growth (ver
    `metodo_adequado`, que também exige payout real baixo/negativo)."""
    for setor in setores:
        texto = _sem_acento(setor)
        if texto and any(termo in texto for termo in _TERMOS_GROWTH_SETOR):
            return True
    return False


def metodo_adequado(*setores, payout=None) -> dict:
    """Qual método de valuation próprio se aplica a esta empresa, e por quê.

    Função de CLASSIFICAÇÃO, não de cálculo: devolve sempre um método (o
    DCF de FCFF é o padrão do projeto) e a justificativa da escolha -
    pedido explícito do item 7 ("selecionar método aplicável e explicar a
    escolha", "não obrigar DCF pra toda empresa").

    `payout` (opcional, fração decimal real já coletada - NUNCA uma
    estimativa) só afeta `classificacao_g` (qual crescimento perpétuo
    usar dentro do DCF de FCFF quando ROE × (1 − payout) sair negativo -
    ver docstring do módulo); nunca muda `metodo`/`dcf_fcff_aplicavel`
    (banco/seguradora continua decidido só pelo setor, como antes desta
    missão)."""
    if e_instituicao_financeira(*setores):
        return {
            "metodo": METODO_PVP_GORDON,
            "descricao": _DESCRICAO_METODO[METODO_PVP_GORDON],
            "justificativa": (
                "Instituição financeira/seguradora: dívida líquida é insumo da operação (captação, "
                "provisões técnicas), não financiamento de ativo produtivo, e o fluxo de caixa livre "
                "não tem o significado de FCFF. Um DCF líquido de dívida somaria a dívida líquida "
                "negativa ao valor do acionista como se fosse caixa excedente. O múltiplo justificado "
                "por rentabilidade não depende de nenhuma das duas grandezas."
            ),
            "premissas_necessarias": ["ROE", "crescimento perpétuo (g)", "custo de capital próprio (Ke)",
                                      "valor patrimonial por ação (VPA)"],
            "dcf_fcff_aplicavel": False,
            # g_sustentavel do P/VP Gordon é um motor próprio
            # (valuation_setorial.calcular_pvp_justo_gordon), fora do
            # escopo da classificação commodity/growth - nunca None por
            # omissão, explícito que esta classificação não se aplica.
            "classificacao_g": None,
            "justificativa_g": None,
        }
    resultado = {
        "metodo": METODO_DCF_FCFF,
        "descricao": _DESCRICAO_METODO[METODO_DCF_FCFF],
        "justificativa": (
            "Empresa não-financeira: o fluxo de caixa livre e a dívida líquida têm o significado "
            "operacional usual, então o DCF de FCFF líquido de dívida é aplicável."
        ),
        "premissas_necessarias": ["FCF anual", "crescimento do FCF", "WACC", "crescimento perpétuo (g)",
                                  "dívida líquida", "número de ações"],
        "dcf_fcff_aplicavel": True,
    }
    payout_num = payout if isinstance(payout, (int, float)) and not isinstance(payout, bool) else None
    if e_commodity(*setores):
        resultado["classificacao_g"] = CLASSIFICACAO_G_TETO_MACRO_COMMODITY
        resultado["justificativa_g"] = (
            "Setor de commodity cíclica (mineração/siderurgia, petróleo e gás, papel e celulose ou "
            "agro e alimentos): payout histórico reflete política de distribuição de caixa de uma "
            "empresa cíclica (ex.: VALE3 com payout de 508% num ano de distribuição acima do lucro), "
            "não uma taxa de crescimento perpétuo. O PREGÃO não tem série de preço de ciclo da "
            "commodity pra normalizar o crescimento (decisão documentada, sem fonte paga nova) - "
            "quando ROE × (1 − payout) sai negativo, o teto macro (Focus IPCA + crescimento real "
            "conservador) é usado direto no lugar, em vez de bloquear o DCF."
        )
    elif _setor_growth_elegivel(*setores) and payout_num is not None and payout_num < config.PAYOUT_MAXIMO_GROWTH:
        resultado["classificacao_g"] = CLASSIFICACAO_G_TETO_MACRO_GROWTH
        resultado["justificativa_g"] = (
            f"Setor growth-prone (varejo, tecnologia ou saúde) com payout real desta consulta "
            f"({payout_num:.1%}) abaixo de {config.PAYOUT_MAXIMO_GROWTH:.0%} - evidência real de "
            "reinvestimento, não de dificuldade financeira. O PREGÃO não modela unit economics/"
            "trajetória de hypergrowth (CAC/LTV, dado que o projeto não coleta hoje) - quando "
            "ROE × (1 − payout) sai negativo (ROE do período não sustenta crescimento), o teto "
            "macro é usado direto no lugar do ROE da fase atual, em vez de bloquear o DCF."
        )
    else:
        resultado["classificacao_g"] = CLASSIFICACAO_G_ROE_SUSTENTAVEL
        resultado["justificativa_g"] = None
    return resultado


# Limiar (pontos percentuais) de Ke − g acima do qual `calcular_pvp_justo_
# gordon` acrescenta um AVISO (texto, nunca bloqueio - ver `texto_aviso_
# ke_gap_alto` abaixo) de que o "potencial" resultante reflete o patamar
# atual de juro real brasileiro, não necessariamente uma visão de que a
# empresa está cara. Opção 2 de docs/auditoria-pvp-gordon-bancos-
# 20261207.md ("reforçar transparência, sem mudar nenhum número") - este
# limiar NUNCA entra em pvp_justo/preco_alvo/upside_pct, só decide se o
# texto aparece.
#
# Calibração ORIGINAL (dado real, 2026-12-07, pré-PR #425): gap Ke−g
# medido para todo o universo de bancos/seguradoras cobertos pelo PREGÃO
# com ROE/payout disponíveis nesta consulta:
#   BPAC11 20,6 p.p. · BBSE3 15,1 · ITUB4 17,6 · BBDC4 18,9 · SANB11 14,9 ·
#   PSSA3 13,8 · CXSE3 13,7 · B3SA3 21,7 · ITSA4 16,2 · ABCB4 17,4 ·
#   BRSR6 17,8 · BMGB4 15,9 · PINE4 19,3
# Faixa real: 13,7 p.p. a 21,7 p.p. - 15,0 p.p. foi escolhido porque
# deixava de fora só os 3 casos genuinamente mais baixos (CXSE3, PSSA3,
# SANB11), capturando a maioria real da distribuição sem disparar sempre.
#
# RECALIBRAÇÃO (dado real, 2026-12-10, pós-PR #425 - achado C2 de
# docs/auditoria-valuation-integridade-20261210.md, item CRÍTICO):
# a PR #425 normalizou a Rf do CAPM automático (de "curva ANBIMA à
# vista" pra "Rf normalizada" = IPCA Focus × taxa real neutra do BC),
# baixando a Rf ~3,94 p.p. pra TODO o universo (medido hoje, mesma data/
# hora da recalibração: Rf normalizada 10,5818% vs. Rf ANBIMA à vista
# 14,5236%, delta = 3,9418 p.p.). Como Ke = Rf + beta×ERP, essa queda é
# ADITIVA e INDEPENDENTE do beta de cada papel - o gap Ke−g de qualquer
# ticker caiu pelo MESMO valor (~3,9 p.p.), confirmado comparando os
# gaps de hoje com os mesmos tickers da calibração original (ex.: BPAC11
# 20,6→16,7, ITUB4 17,6→13,7 - delta ≈3,9 p.p. em ambos, dentro do erro
# de arredondamento). O limiar fixo de 15,0 p.p. NÃO foi recalibrado
# junto - RADL3 (13,1 p.p. hoje) e TOTS3 (13,1 p.p. hoje), que cruzariam
# o limiar antigo pra NEUTRO, hoje ficam ABAIXO dele e saem como
# VENDA/COMPRA de confiança plena sem aviso, mesmo com o mesmo tipo de
# tensão estrutural (Ke alto/g conservador) de antes - efeito colateral
# não intencional da mudança de Rf, não uma mudança de fundamento real.
#
# Dado real medido hoje (2026-12-10, pipeline completo - `data/radar.py:
# linha_valuation` -> `premissas_automaticas.montar_premissas_automaticas`,
# rede real), amostra de 26 tickers com Ke/g calculados (13 bancos/
# seguradoras via P/VP Gordon + 13 não-financeiras via DCF, cobrindo
# varejo/tecnologia/commodities/utilities/consumo - WEGE3/EQTL3 excluídos
# por REJEICAO_MODELO, g_roe negativo; BBAS3 excluído por ROE ausente no
# yfinance, gap de dado conhecido):
#   SUZB3 2,0 · VALE3 6,5 · PETR4 8,0 · CXSE3 9,8 · PSSA3 9,9 · CPFE3 10,6 ·
#   SANB11 11,0 · BBSE3 11,2 · HYPE3 11,3 · GGBR4 11,7 · BMGB4 12,1 ·
#   RAIL3 12,1 · ITSA4 12,3 · RADL3 13,1 · TOTS3 13,1 · ABCB4 13,5 ·
#   ITUB4 13,7 · BRSR6 13,9 · BBDC4 14,9 · PINE4 15,4 · CSNA3 16,2 ·
#   BPAC11 16,7 · B3SA3 17,8 · LREN3 17,9 · RENT3 18,8 · MGLU3 25,3
# (mediana 12,7; faixa 2,0-25,3 p.p.).
#
# Novo limiar: 11,0 p.p. = 15,0 (limiar original) − 3,94 p.p. (delta de
# Rf medido hoje) - preserva a MESMA seletividade relativa da calibração
# original (mesmo raciocínio: excluir só os casos genuinamente mais
# baixos da distribuição, nunca disparar sempre) contra a distribuição
# ATUAL, não a de 2026-12-07: com 11,0 p.p., ficam de fora SUZB3, VALE3,
# PETR4, CXSE3, PSSA3, CPFE3 (6 de 26 = 23%, quase a mesma proporção dos
# 3 de 13 = 23% excluídos pela calibração original) - não é um número
# escolhido à revelia, é a mesma régua original deslocada pelo mesmo
# efeito macro que moveu toda a distribuição. RADL3 e TOTS3 (13,1 p.p.
# ambos) voltam a ficar acima do limiar e recuperam o aviso/rebaixamento
# pra NEUTRO (achado C2 corrigido). Validado também que a decisão não é
# sensível ao arredondamento: 11,0 < 13,08/13,13 (RADL3/TOTS3) com margem
# de >2 p.p., não é um corte raspando o valor exato de nenhum dos dois.
LIMIAR_KE_GAP_G_PP = 11.0


def texto_aviso_ke_gap_alto(ke, g, limiar_pp: float = LIMIAR_KE_GAP_G_PP) -> str | None:
    """Texto do aviso de transparência quando Ke está muito acima do `g`
    usado no P/VP Gordon (ver LIMIAR_KE_GAP_G_PP acima pra calibração).
    None quando o gap não excede o limiar, ou quando `ke`/`g` não são
    números - nunca um aviso fabricado sem os dois valores reais que
    alimentaram o cálculo.

    NUNCA recalcula nem ajusta pvp_justo/preco_alvo/upside_pct - é só o
    texto a exibir ao lado do resultado já calculado por
    `calcular_pvp_justo_gordon`."""
    ke_num, g_num = _num(ke), _num(g)
    if ke_num is None or g_num is None:
        return None
    gap_pp = (ke_num - g_num) * 100
    if gap_pp <= limiar_pp:
        return None
    return (
        f"Custo de capital próprio (Ke, {ke_num:.1%} a.a.) está {gap_pp:.1f} p.p. acima do "
        f"crescimento perpétuo usado (g, {g_num:.1%} a.a.) — bem acima do limiar de referência de "
        f"{limiar_pp:.0f} p.p. Isso é uma característica do método sob o patamar atual de juro real "
        "brasileiro (Ke via CAPM usa a taxa livre de risco à vista, hoje elevada, contra um "
        "crescimento perpétuo travado por um teto macro bem mais conservador) — o mesmo padrão "
        "aparece em praticamente qualquer banco ou seguradora avaliado pelo PREGÃO neste regime de "
        "juros, não é um defeito de cálculo nem um sinal específico deste papel. Não interprete o "
        "'potencial' resultante como um veredito de que a empresa está cara."
    )


def calcular_pvp_justo_gordon(premissas: dict | None, preco_atual=None) -> dict:
    """Preço justo por ação de banco/seguradora via P/VP justificado.

    Contrato de entrada (percentuais em DECIMAL, como em dcf.py):
      roe: retorno sobre patrimônio líquido sustentável (ex.: 0.697)
      ke: custo de capital próprio (premissa explícita do analista)
      g: crescimento perpétuo do lucro (premissa explícita do analista)
      vpa: valor patrimonial por ação (na moeda da cotação)
      fonte_premissas / data_base / moeda: rastreabilidade

    Guardas (nenhuma estimativa de substituição é inventada):
      - Ke > g e Ke > 0, senão o múltiplo explode/inverte de sinal;
      - g >= 0 (decrescimento perpétuo não é modelado aqui);
      - VPA > 0 (patrimônio líquido negativo invalida o múltiplo);
      - ROE > g, senão o P/VP justo sairia abaixo de zero - o que é um
        resultado REAL (empresa destrói valor), reportado como motivo
        explícito em vez de um preço negativo na tela.
    """
    p = premissas if isinstance(premissas, dict) else {}
    base = {
        "metodo": METODO_PVP_GORDON,
        "descricao": _DESCRICAO_METODO[METODO_PVP_GORDON],
        "fonte_premissas": p.get("fonte_premissas"),
        "data_base": p.get("data_base"),
        "moeda": p.get("moeda") or "moeda da cotação",
    }
    # Mesmo padrão de dcf.py: quando quem montou as premissas (ex.:
    # data/coordenador_central/premissas_automaticas.py) já identificou um
    # motivo REAL e específico pra não calcular (ex.: beta/curva de juros/
    # Focus IPCA indisponível), esse motivo chega aqui pronto - este motor
    # nunca inventa um "campos_faltantes" genérico por cima de um motivo
    # mais específico que já existia antes mesmo de montar roe/ke/g/vpa.
    if p.get("motivo_bloqueio"):
        return {**base, "disponivel": False, "campos_faltantes": [], "motivo": str(p["motivo_bloqueio"])}
    obrigatorias = ("roe", "ke", "g", "vpa")
    valores = {chave: _num(p.get(chave)) for chave in obrigatorias}
    faltantes = [chave for chave, valor in valores.items() if valor is None]
    if faltantes:
        return {
            **base, "disponivel": False, "campos_faltantes": faltantes,
            "motivo": "Premissas insuficientes; nenhuma taxa foi estimada automaticamente.",
        }

    roe, ke, g, vpa = valores["roe"], valores["ke"], valores["g"], valores["vpa"]
    if vpa <= 0:
        motivo = "Valor patrimonial por ação precisa ser positivo (patrimônio líquido negativo invalida o múltiplo)."
    elif ke <= 0 or g < 0 or ke <= g:
        motivo = "Custo de capital próprio precisa ser positivo e maior que o crescimento perpétuo."
    elif roe <= g:
        motivo = (
            "ROE sustentável precisa ser maior que o crescimento perpétuo - caso contrário a empresa "
            "cresce destruindo valor e o múltiplo justo seria negativo."
        )
    else:
        motivo = None
    if motivo:
        return {**base, "disponivel": False, "campos_faltantes": [], "motivo": motivo}

    pvp_justo = (roe - g) / (ke - g)
    preco_justo = pvp_justo * vpa
    atual = _num(preco_atual)
    upside = (preco_justo / atual - 1) * 100 if atual is not None and atual > 0 else None
    # Transparência (2026-12-07, Opção 2 da auditoria P/VP Gordon bancos -
    # ver LIMIAR_KE_GAP_G_PP/texto_aviso_ke_gap_alto acima): NUNCA entra em
    # pvp_justo/preco_justo/upside acima, já calculados - só nomeia
    # explicitamente quando o gap Ke−g é grande o bastante pra merecer um
    # aviso de contexto (regime de juros, não defeito do papel).
    aviso_ke_gap_texto = texto_aviso_ke_gap_alto(ke, g)
    return {
        **base, "disponivel": True, "campos_faltantes": [],
        "premissas": {"roe": roe, "ke": ke, "g": g, "vpa": vpa},
        "pvp_justo": pvp_justo,
        "preco_alvo": preco_justo,
        "upside_pct": upside,
        "preco_atual": atual,
        "payout_implicito": 1 - (g / roe),
        "ke_gap_g_pp": (ke - g) * 100,
        "aviso_ke_gap_alto": aviso_ke_gap_texto is not None,
        "aviso_ke_gap_texto": aviso_ke_gap_texto,
        "observacao": (
            "Múltiplo justo muito sensível a Ke e g; o payout implícito (1 − g/ROE) precisa ser "
            "compatível com o capital regulatório exigido da companhia."
        ),
    }


def vpa_implicito(preco, pvp):
    """Valor patrimonial por ação a partir da cotação e do P/VP já
    reportados (data/radar.py:linha_valuation) - a fonte não publica VPA
    direto, e é melhor derivá-lo da identidade exata (VPA = preço ÷ P/VP)
    do que pedir ao usuário um número que o terminal já tem. None quando
    qualquer um dos dois lados falta ou não é positivo."""
    preco_num, pvp_num = _num(preco), _num(pvp)
    if preco_num is None or pvp_num is None or preco_num <= 0 or pvp_num <= 0:
        return None
    return preco_num / pvp_num

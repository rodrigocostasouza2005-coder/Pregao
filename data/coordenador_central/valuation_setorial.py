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
"""
from __future__ import annotations

from math import isfinite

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

METODO_DCF_FCFF = "DCF_FCFF"
METODO_PVP_GORDON = "PVP_GORDON"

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


def metodo_adequado(*setores) -> dict:
    """Qual método de valuation próprio se aplica a esta empresa, e por quê.

    Função de CLASSIFICAÇÃO, não de cálculo: devolve sempre um método (o
    DCF de FCFF é o padrão do projeto) e a justificativa da escolha -
    pedido explícito do item 7 ("selecionar método aplicável e explicar a
    escolha", "não obrigar DCF pra toda empresa")."""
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
        }
    return {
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
    return {
        **base, "disponivel": True, "campos_faltantes": [],
        "premissas": {"roe": roe, "ke": ke, "g": g, "vpa": vpa},
        "pvp_justo": pvp_justo,
        "preco_alvo": preco_justo,
        "upside_pct": upside,
        "preco_atual": atual,
        "payout_implicito": 1 - (g / roe),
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

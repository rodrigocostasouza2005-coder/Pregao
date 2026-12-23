# -*- coding: utf-8 -*-
"""Premissas automáticas de valuation (CAPM + crescimento sustentável) -
pra QUE o DCF (data/coordenador_central/dcf.py) e o modelo setorial
Gordon P/VP (data/coordenador_central/valuation_setorial.py) sempre
tenham premissas, sem nenhum número digitado por um analista.

POR QUE ESTE MÓDULO EXISTE
--------------------------
Os dois motores de valuation do PREGÃO recusam-se, de propósito, a
inventar WACC/Ke/g - exigem premissas EXPLÍCITAS (ver docstring de
dcf.py e de valuation_setorial.py). Até esta missão (2026-11-29), a
única fonte dessas premissas era o analista digitando na tela
(ui/coordenador_tab.py) - o job noturno (jobs/comite_noturno.py) NUNCA
passava `premissas_dcf`, então toda análise persistida (`sinal_comite`)
ficava sem preço-alvo próprio. Este módulo monta as mesmas premissas
100% a partir de dado real já coletado + duas constantes do projeto
(config.ERP_BRASIL, config.CRESCIMENTO_REAL_TETO_PADRAO), aprovadas 1x
por Rodrigo - nunca um número ad-hoc por ticker.

MÉTODO (decidido por Rodrigo, não escolhido por este agente)
--------------------------------------------------------------
1. Rf (taxa livre de risco): NORMALIZADA, não a curva ANBIMA à vista
   (mudança de 2026-12-09, decisão explícita do Rodrigo - ver
   docs/auditoria-pvp-gordon-bancos-20261207.md e a PR desta missão).
   Até 2026-12-09, Rf era o vértice de 5 anos (1260 dias úteis) da curva
   prefixada ANBIMA À VISTA (data/macro.py:obter_curva_pre) - um número
   que reflete o ciclo de juros de HOJE (inclusive aperto monetário
   temporário, ~14,6% a.a. em 2026-12-09) usado como taxa de desconto de
   um modelo de PERPETUIDADE (o MESMO Ke desconta os 5 anos explícitos
   do DCF E o valor terminal - e o P/VP Gordon é 100% perpetuidade, sem
   período explícito nenhum). Isso é inconsistente por desenho: trata o
   patamar cíclico de hoje como válido pra sempre, produzindo Ke
   estruturalmente entre 20-28% pra qualquer banco testado (gap de
   15-21 p.p. contra o teto de crescimento perpétuo ~6,9%) mesmo quando
   todo o resto do modelo (beta, ROE, teto macro) está correto.
   Investigada e DESCARTADA a opção de suavizar com uma média histórica
   de vários anos da própria curva ANBIMA: o endpoint (obter_curva_pre)
   só mantém ~1 semana de histórico "rolante", sem parâmetro pra pedir
   mais - não havia dado real pra calcular essa média.
   Usada em vez disso: Rf normalizada = (1 + IPCA Focus esperado) ×
   (1 + config.TAXA_REAL_NEUTRA_BCB) − 1 - mesma convenção de Fisher já
   usada pro teto macro de crescimento (item 6 abaixo), com a taxa de
   juros real neutra que o PRÓPRIO Banco Central do Brasil declara no
   cenário de referência do seu Relatório de Política Monetária (RPM) -
   ver docstring de config.py:TAXA_REAL_NEUTRA_BCB pra fonte/calibração
   completas. A curva ANBIMA à vista (_rf_5anos) continua calculada só
   como DIAGNÓSTICO/contexto (nunca mais bloqueia nem alimenta o Ke) -
   ver _rf_normalizada/contexto_macro. UMA ÚNICA Rf/Ke (não duas) é usada
   pros 5 anos explícitos e pra perpetuidade do DCF - decisão documentada
   na PR desta missão (simplicidade/padrão de mercado, e porque o P/VP
   Gordon não tem período explícito pra justificar uma segunda taxa).
2. Beta: já calculado localmente por data/prices.py:_calcular_beta
   (cov/var de retornos semanais vs. índice, 2 anos) - não recriado aqui,
   só lido do dict de fundamentos (`fundamentos["beta"]`).
3. ERP: config.ERP_BRASIL - CONSTANTE fixa (Damodaran, ver docstring de
   config.py), nunca recalculada por ticker.
4. Ke (custo de capital próprio) = Rf + beta × ERP_BRASIL (CAPM).
5. WACC completo (Kd/peso E-D) - **investigado e descartado nesta
   versão**: Kd real exigiria despesa financeira isolada (conta CVM
   "3.06 - Resultado Financeiro"), e data/earnings/cvm_dre.py:CONTAS_DRE
   NÃO mapeia essa conta (só mapeia 3.01/3.02/3.03/3.05/3.07/3.08/3.11) -
   confirmado lendo o módulo antes de decidir, não suposto. Calcular Kd
   inventando um spread de crédito violaria o princípio do projeto de
   nunca estimar o que não foi medido. DECISÃO (documentada, testada,
   não um número inventado silenciosamente): este módulo usa **Ke puro**
   como taxa de desconto (`wacc` no contrato de dcf.py recebe o valor de
   Ke) e trata `fcf_base` como proxy de FCFE (fluxo já líquido do serviço
   da dívida) - por isso `divida_liquida` é fixada em 0.0 (nunca
   subtraída de novo, pra não contar o efeito da dívida duas vezes). Essa
   é a adaptação "FCFE em vez de FCFF" prevista como alternativa
   explícita pra quando Kd real não está disponível. `metodo_wacc` no
   retorno sinaliza exatamente essa escolha ("KE_PURO_FCFE_APROXIMADO"),
   nunca escondida dentro de um "WACC" que pareceria completo.

   ATUALIZAÇÃO (2026-12-15, Fase 3/M1): um Kd IMPLÍCITO (despesa
   financeira yfinance ÷ dívida bruta yfinance, nunca um spread de
   crédito inventado) passou a compor um WACC completo, mas SÓ no motor
   OPERACIONAL (data/coordenador_central/premissas_operacional.py -
   ver docstring de lá pro racional/fórmula/limitação completos) -
   DELIBERADAMENTE NÃO aqui. Este módulo (motor agregado) zera
   `divida_liquida` por desenho (item 5 acima: `fcf_base` é tratado
   como proxy de FCFE, fluxo já pós-serviço da dívida) - ponderar um
   WACC completo (que pressupõe dívida real no denominador da estrutura
   de capital) sobre um fluxo que finge dívida zero no numerador seria
   metodologicamente inconsistente (a dívida contaria em sentidos
   opostos nos dois lados da conta). Ke puro continua a taxa de desconto
   correta aqui - não é uma limitação esquecida, é a combinação
   coerente com `divida_liquida = 0.0` desta função.
6. g_terminal / cenários de crescimento do FCF: crescimento sustentável
   por fundamento - g_roe = ROE × (1 − payout), ambos reportados
   (yfinance via data/prices.py:obter_indicadores -> payout_ratio/roe,
   nunca derivados por aproximação). Travado por um teto macro real:
   Focus IPCA (data/macro.py:obter_focus_ipca, ano seguinte ao corrente -
   expectativa plenamente prospectiva, não um ano quase decorrido) mais
   um crescimento real conservador (config.CRESCIMENTO_REAL_TETO_PADRAO,
   escolha documentada, não calculada), compostos:
   teto = (1+IPCA_esperado) × (1+crescimento_real) − 1.
   g_base = min(g_roe, teto) - nunca o teto sozinho quando o ROE
   sustentar menos que ele, nunca o ROE sozinho quando ele estourar o
   teto. Cenários otimista/pessimista = g_base ± config.BANDA_CENARIOS_G_PP
   (1 p.p., escolha documentada). g_roe negativo (payout consumindo mais
   que o lucro sustenta) bloqueia com motivo explícito - nunca um
   crescimento perpétuo negativo.

Nenhuma das duas funções públicas abaixo (`montar_premissas_dcf`,
`montar_premissas_pvp_gordon`) ou o despachante (`montar_premissas_
automaticas`) chama rede diretamente num ticker - toda a parte
ticker-específica vem do dict `fundamentos` já coletado (ver
data/radar.py:linha_valuation, que é o que `fundamentos.py`/fluxos.py já
passam adiante). Só as 2 séries macro (curva pré, Focus IPCA) são
buscadas aqui, e são as MESMAS funções cacheadas de data/macro.py que o
resto do terminal já usa (TTL próprio, nenhuma chamada de rede nova por
ticker na mesma rodada)."""
from __future__ import annotations

from datetime import datetime
from math import isfinite

import config
from data import macro, prices
from data.coordenador_central.valuation_setorial import (
    CLASSIFICACAO_G_TETO_MACRO_COMMODITY,
    CLASSIFICACAO_G_TETO_MACRO_GROWTH,
    METODO_DCF_FCFF,
    METODO_PVP_GORDON,
    metodo_adequado,
    vpa_implicito,
)

# Horizonte da projeção explícita do DCF (5 anos) em dias úteis - mesma
# convenção de 252 dias úteis/ano usada no resto do projeto.
_HORIZONTE_DIAS_UTEIS_5A = 252 * 5

_ALIASES_MOEDA = {
    "BRL": "BRL", "REAL": "BRL", "REAIS": "BRL", "R$": "BRL",
    "USD": "USD", "US$": "USD", "DOLAR": "USD", "DÓLAR": "USD",
}

# `tipo_bloqueio` (2026-11-30, correção do efeito colateral da missão
# "premissas automáticas sempre presentes" sobre a taxa de CONCLUIDA do
# Comitê Noturno - ver data/coordenador_central/fluxos.py:analisar_ticker)
# distingue os 2 motivos MUITO diferentes por trás de `motivo_bloqueio`:
#
# DADO_AUSENTE: o motor nunca teve o que precisava pra calcular - um
# insumo real está None (beta/ROE/payout/FCF/preço/valor de mercado/
# moeda compatível) ou uma fonte externa falhou (curva ANBIMA, Focus
# IPCA) - inclusive falhas transitórias (ex.: "Invalid Crumb" do
# yfinance). Equivalente, pra quem consome este módulo, ao caminho
# "nenhuma premissa foi pedida" de antes desta missão (2026-11-29): não
# é uma falha do MODELO, é a ausência do insumo - fluxos.py trata esse
# caso como não acionado pro gate de status (CONCLUIDA/PARCIAL), mesmo
# padrão de qualquer especialista "pulado" por decisão do fluxo.
#
# REJEICAO_MODELO: TODOS os insumos reais necessários estavam presentes
# e foram usados, mas o resultado DERIVADO deles não passa a checagem de
# viabilidade do próprio modelo (Ke automático ≤ g automático, ou ROE
# sustentável líquido do payout saindo negativo). Isso é raro com dado
# real coerente, mas quando acontece é um achado real sobre a empresa
# (ex.: payout consumindo mais lucro do que o ROE sustenta) - não deve
# ser tratado como "não acionado": fluxos.py deixa contar normalmente
# contra o status, mesmo padrão de qualquer outra indisponibilidade real
# (ex.: WACC manual ≤ g manual em dcf.py:calcular_dcf).
TIPO_BLOQUEIO_DADO_AUSENTE = "DADO_AUSENTE"
TIPO_BLOQUEIO_REJEICAO_MODELO = "REJEICAO_MODELO"


def _num(valor):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    valor = float(valor)
    return valor if isfinite(valor) else None


def _moeda_normalizada(valor):
    return _ALIASES_MOEDA.get(str(valor or "").strip().upper())


def _moeda_compativel(moeda_cotacao, moeda_fonte):
    a, b = _moeda_normalizada(moeda_cotacao), _moeda_normalizada(moeda_fonte)
    return bool(a and b and a == b)


def _payout_real(ticker: str, fundamentos: dict) -> dict:
    """payout_ratio (tk.info) primeiro; só quando vier None, tenta o
    fallback REAL de data/prices.py:obter_payout_calculado (dividendos
    pagos ÷ lucro líquido, income_stmt/cashflow - ver docstring lá pro
    racional e a evidência de rede real com BPAC11/PETR4/WEGE3,
    2026-12-07). Nunca substitui payout_ratio quando ele já existe -
    zero custo de rede extra pro caso comum (maioria dos tickers já tem
    payoutRatio via tk.info).

    Retorna {'payout', 'fonte'} - 'fonte' é None quando usou o caminho
    primário (nada a dizer, já é o padrão do resto do módulo) e um texto
    explícito quando usou o fallback, pra `fonte_premissas` NUNCA
    apresentar o número calculado como se fosse o mesmo campo direto do
    yfinance."""
    payout = _num(fundamentos.get("payout_ratio"))
    if payout is not None:
        return {"payout": payout, "fonte": None}
    try:
        calculado = prices.obter_payout_calculado(ticker)
    except Exception:
        return {"payout": None, "fonte": None}
    if not calculado.get("disponivel"):
        return {"payout": None, "fonte": None}
    return {"payout": calculado.get("payout_ratio_calculado"), "fonte": calculado.get("fonte")}


def _bloqueado(motivo: str, moeda=None, data_base=None, tipo: str = TIPO_BLOQUEIO_DADO_AUSENTE,
                classificacao_g=None) -> dict:
    return {
        "motivo_bloqueio": motivo,
        "tipo_bloqueio": tipo,
        "fonte_premissas": None,
        "data_base": str(data_base or ""),
        "moeda": moeda,
        # classificacao_g (missão "metodologia dedicada pra commodity/
        # growth", 2026-11-30): None quando o bloqueio aconteceu ANTES da
        # classificação setorial rodar (ex.: dado ausente) - nunca um
        # valor inventado; explícito (chave sempre presente) quando a
        # classificação já era conhecida e mesmo assim bloqueou (ex.:
        # setor sem elegibilidade ao teto macro, ver montar_premissas_dcf).
        "classificacao_g": classificacao_g,
    }


def _rf_5anos() -> dict:
    """Rf À VISTA: vértice da curva prefixada ANBIMA mais próximo de 5
    anos (1260 dias úteis). Interpola linearmente entre os 2 vértices
    mais próximos quando 1260 não existir exatamente; usa o vértice
    extremo quando 1260 cair fora do range publicado (a curva da ANBIMA
    tem poucos vértices padronizados - ver docstring de
    data/macro.py:obter_curva_pre). Retorna sempre
    {'valor' (decimal) ou None, 'vertice_dias_uteis', 'data_referencia',
    'motivo' (None quando deu certo)}.

    DESDE 2026-12-09 (missão "normalizar Rf de perpetuidade"): este
    número NÃO alimenta mais o Ke automático (ver _rf_normalizada abaixo)
    - fica só como DIAGNÓSTICO/contexto (contexto_macro, Macro Analyst em
    pareceres.py:_parecer_macro, _diagnostico de montar_premissas_dcf/
    montar_premissas_pvp_gordon) pra mostrar o ciclo de juros atual ao
    lado da Rf normalizada usada de fato. Por isso NUNCA bloqueia mais
    montar_premissas_dcf/montar_premissas_pvp_gordon quando a ANBIMA
    falha (só _rf_normalizada/_ipca_prospectivo bloqueiam) - efeito
    colateral positivo: o Ke automático ficou menos dependente de uma
    fonte externa a mais."""
    df = macro.obter_curva_pre()
    if df is None or df.empty:
        return {"valor": None, "vertice_dias_uteis": None, "data_referencia": None,
                "motivo": "Curva de juros prefixada (ANBIMA) indisponível nesta checagem."}
    df = df.sort_values("dias_uteis").reset_index(drop=True)
    alvo = _HORIZONTE_DIAS_UTEIS_5A
    exato = df[df["dias_uteis"] == alvo]
    if not exato.empty:
        linha = exato.iloc[0]
        return {
            "valor": float(linha["taxa_aa_pct"]) / 100, "vertice_dias_uteis": alvo,
            "data_referencia": str(linha["data_referencia"]), "motivo": None,
        }
    menores = df[df["dias_uteis"] < alvo]
    maiores = df[df["dias_uteis"] > alvo]
    if menores.empty or maiores.empty:
        linha = df.iloc[0] if menores.empty else df.iloc[-1]
        return {
            "valor": float(linha["taxa_aa_pct"]) / 100, "vertice_dias_uteis": int(linha["dias_uteis"]),
            "data_referencia": str(linha["data_referencia"]) + " (vértice mais próximo disponível, fora do range da curva)",
            "motivo": None,
        }
    v0, v1 = menores.iloc[-1], maiores.iloc[0]
    peso = (alvo - float(v0["dias_uteis"])) / (float(v1["dias_uteis"]) - float(v0["dias_uteis"]))
    taxa_pct = float(v0["taxa_aa_pct"]) + peso * (float(v1["taxa_aa_pct"]) - float(v0["taxa_aa_pct"]))
    return {
        "valor": taxa_pct / 100, "vertice_dias_uteis": alvo,
        "data_referencia": f"interpolado entre {int(v0['dias_uteis'])} e {int(v1['dias_uteis'])} dias úteis ({v0['data_referencia']})",
        "motivo": None,
    }


def _ipca_prospectivo() -> dict:
    """Expectativa de mercado (Focus/BC) de IPCA pro PRÓXIMO ano-calendário
    completo (ano corrente + 1) - nunca o ano corrente, que já está quase
    decorrido na maior parte do tempo e deixaria de ser uma expectativa
    prospectiva. Cai pro menor ano_referencia disponível se o próximo ano
    não vier na resposta. Retorna {'valor' (decimal) ou None,
    'ano_referencia', 'motivo' (None quando deu certo)}."""
    df = macro.obter_focus_ipca()
    if df is None or df.empty:
        return {"valor": None, "ano_referencia": None,
                "motivo": "Expectativa Focus de IPCA (Banco Central) indisponível nesta checagem."}
    ano_alvo = datetime.now().year + 1
    linha_alvo = df[df["ano_referencia"] == ano_alvo]
    linha = linha_alvo.iloc[0] if not linha_alvo.empty else df.sort_values("ano_referencia").iloc[0]
    return {"valor": float(linha["mediana_pct"]) / 100, "ano_referencia": int(linha["ano_referencia"]), "motivo": None}


def _rf_normalizada(ipca_decimal) -> dict:
    """Rf NORMALIZADA (nominal) - a Rf que alimenta o Ke automático desde
    2026-12-09 (ver docstring do módulo, item 1, e config.py:
    TAXA_REAL_NEUTRA_BCB pra fonte/calibração completas). Fisher:
    (1 + IPCA Focus esperado) × (1 + TAXA_REAL_NEUTRA_BCB) − 1 - MESMA
    convenção já usada por _g_teto_macro pro crescimento perpétuo, troca
    só o "crescimento real conservador" (CRESCIMENTO_REAL_TETO_PADRAO,
    escolha do projeto) pela taxa de juros real neutra que o PRÓPRIO
    Banco Central do Brasil declara no cenário de referência do seu
    Relatório de Política Monetária. Reaproveita o MESMO ipca_decimal já
    buscado por _ipca_prospectivo() - zero fonte de dado nova, zero
    chamada de rede extra.

    Retorna {'valor' (decimal) ou None, 'motivo' (None quando deu
    certo)} - só falha quando ipca_decimal é None (IPCA Focus
    indisponível); nunca depende da curva ANBIMA à vista (_rf_5anos)."""
    if ipca_decimal is None:
        return {"valor": None,
                "motivo": "Expectativa Focus de IPCA indisponível para normalizar a Rf de perpetuidade."}
    return {"valor": (1 + ipca_decimal) * (1 + config.TAXA_REAL_NEUTRA_BCB) - 1, "motivo": None}


def _ke_capm(beta, rf):
    if beta is None or rf is None:
        return None
    return rf + beta * config.ERP_BRASIL


def _g_sustentavel(roe_pct, payout, ipca_decimal) -> dict:
    """g_base = min(ROE sustentável, teto macro). Ver docstring do módulo
    pro racional completo. Retorna {'g_base', 'teto', 'g_roe', 'motivo'
    (None quando deu certo)}."""
    if roe_pct is None or payout is None or ipca_decimal is None:
        return {"g_base": None, "teto": None, "g_roe": None,
                "motivo": "ROE, payout (payoutRatio) ou expectativa Focus de IPCA indisponível para "
                          "estimar crescimento sustentável."}
    roe = roe_pct / 100
    teto = (1 + ipca_decimal) * (1 + config.CRESCIMENTO_REAL_TETO_PADRAO) - 1
    g_roe = roe * (1 - payout)
    if g_roe < 0:
        return {
            "g_base": None, "teto": teto, "g_roe": g_roe,
            "motivo": (
                f"ROE sustentável (ROE × (1 − payout)) saiu negativo ({g_roe:.2%}): payout reportado "
                f"({payout:.1%}) consome mais lucro do que o ROE atual sustenta sem reduzir patrimônio; "
                "nenhum crescimento perpétuo negativo é estimado por este módulo."
            ),
        }
    return {"g_base": min(g_roe, teto), "teto": teto, "g_roe": g_roe, "motivo": None}


def _g_teto_macro(ipca_decimal) -> dict:
    """g_base = teto macro DIRETO (Focus IPCA + crescimento real
    conservador), sem nenhuma dependência de ROE/payout - usado só
    quando `_g_sustentavel` saiu negativo E a classificação setorial
    (data/coordenador_central/valuation_setorial.py:metodo_adequado)
    já decidiu que ROE × (1 − payout) não é um sinal confiável pra esta
    empresa (commodity cíclica ou growth/reinvestimento com payout real
    baixo - ver docstring de valuation_setorial.py). Retorna
    {'g_base', 'teto', 'motivo' (None quando deu certo)} - mesmo
    formato de `_g_sustentavel` pra quem chama tratar os dois iguais."""
    if ipca_decimal is None:
        return {"g_base": None, "teto": None,
                "motivo": "Expectativa Focus de IPCA indisponível para estimar o teto macro de crescimento perpétuo."}
    teto = (1 + ipca_decimal) * (1 + config.CRESCIMENTO_REAL_TETO_PADRAO) - 1
    return {"g_base": teto, "teto": teto, "motivo": None}


def texto_g_limitado_por_teto_macro(g_roe, teto) -> str | None:
    """Nota de transparência (2026-12-07, Opção 2 de docs/auditoria-pvp-
    gordon-bancos-20261207.md item 8 - "reforçar transparência sem mudar
    nenhum número"): None quando o teto NÃO está limitando `g` (ROE ×
    (1 − payout) já é o valor usado, ou algum dos dois é indisponível);
    caso contrário, o texto explicando que o crescimento perpétuo usado
    não é o ROE do último ano, e sim o teto macro, mais prudente.

    Só texto - nunca um número recalculado aqui (g_base continua sendo
    `min(g_roe, teto)`, exatamente como antes desta missão)."""
    if g_roe is None or teto is None or g_roe <= teto:
        return None
    return (
        f"Crescimento (g) limitado pelo teto macro ({teto:.2%} a.a.) — o ROE do último ano "
        f"sugeriria {g_roe:.2%} a.a. de crescimento sustentável, mas o modelo usa o teto por "
        "prudência (crescimento sustentado pelo desempenho de um único ano não é tratado como "
        "crescimento perpétuo)."
    )


def _fonte_capm_e_g(rf_info, ipca_info, extra: str, rf_vista_info=None) -> str:
    """rf_info aqui é a Rf NORMALIZADA (a que de fato alimenta o Ke desde
    2026-12-09 - ver docstring do módulo). rf_vista_info (opcional) é a
    curva ANBIMA à vista (_rf_5anos) - citada só como contexto quando
    disponível, nunca como a Rf usada no cálculo."""
    vista_txt = (
        f" (curva ANBIMA à vista hoje: {rf_vista_info['valor']:.2%} a.a., vértice "
        f"{rf_vista_info['vertice_dias_uteis']} dias úteis — contexto, não usada no Ke)"
        if rf_vista_info and rf_vista_info.get("valor") is not None else ""
    )
    return (
        f"Automático — Ke via CAPM (Rf: NORMALIZADA = (1 + IPCA Focus {ipca_info['ano_referencia']}) × "
        f"(1 + {config.TAXA_REAL_NEUTRA_BCB:.2%} taxa de juros real neutra, {config.TAXA_REAL_NEUTRA_BCB_FONTE}, "
        f"{config.TAXA_REAL_NEUTRA_BCB_DATA_BASE}) − 1 = {rf_info['valor']:.2%}{vista_txt}; Beta: PREGÃO "
        "(covariância/variância de retornos semanais vs. índice de referência, 2 anos — "
        f"data/prices.py:_calcular_beta); ERP: {config.ERP_BRASIL_FONTE}, {config.ERP_BRASIL_DATA_BASE}); "
        "g sustentável automático = mín(ROE × (1 − payout), Focus IPCA "
        f"{ipca_info['ano_referencia']} + {config.CRESCIMENTO_REAL_TETO_PADRAO:.1%} real) — "
        "ROE/payout/IPCA: yfinance e Focus/Banco Central. " + extra
    )


def montar_premissas_dcf(ticker: str, fundamentos: dict | None) -> dict:
    """Monta o dict `premissas_dcf` (contrato de dcf.py:calcular_dcf) 100%
    a partir de dado real + config.ERP_BRASIL/CRESCIMENTO_REAL_TETO_PADRAO.
    WACC = Ke puro (ver item 5 da docstring do módulo); divida_liquida
    fixada em 0.0 (mesma decisão). `motivo_bloqueio` real e específico
    quando qualquer entrada necessária faltar - nunca aparenta ter
    calculado o que não calculou."""
    ticker = (ticker or "").strip().upper()
    fundamentos = fundamentos or {}
    moeda = fundamentos.get("moeda")
    consultado_em = fundamentos.get("consultado_em")

    beta = _num(fundamentos.get("beta"))
    roe_pct = _num(fundamentos.get("roe"))
    payout_info = _payout_real(ticker, fundamentos)
    payout = payout_info["payout"]
    fonte_payout = payout_info["fonte"]
    fcf_base = _num(fundamentos.get("fluxo_caixa_livre"))
    preco = _num(fundamentos.get("preco"))
    valor_mercado = _num(fundamentos.get("valor_mercado"))
    moeda_compativel = _moeda_compativel(moeda, fundamentos.get("moeda_fonte"))

    faltantes = []
    if beta is None:
        faltantes.append("beta")
    if roe_pct is None:
        faltantes.append("ROE")
    if payout is None:
        faltantes.append("payout (payoutRatio, com fallback real de dividendos ÷ lucro líquido também indisponível)")
    if fcf_base is None:
        faltantes.append("FCF (fluxo de caixa livre)")
    if preco is None or valor_mercado is None:
        faltantes.append("ações implícitas (valor de mercado ÷ cotação)")
    elif not moeda_compativel:
        faltantes.append("moeda compatível entre cotação e fundamentos")

    ipca_info = _ipca_prospectivo()
    if ipca_info["motivo"]:
        return _bloqueado(ipca_info["motivo"], moeda, consultado_em)
    # rf_vista_info (curva ANBIMA à vista) é só DIAGNÓSTICO/contexto desde
    # 2026-12-09 - nunca bloqueia mais e nunca alimenta o Ke (ver
    # docstring de _rf_5anos/_rf_normalizada). rf_info abaixo é a Rf
    # NORMALIZADA, a que de fato entra no CAPM.
    rf_vista_info = _rf_5anos()
    rf_info = _rf_normalizada(ipca_info["valor"])
    if rf_info["motivo"]:
        return _bloqueado(rf_info["motivo"], moeda, consultado_em)
    if faltantes:
        return _bloqueado(
            "Dado(s) real(is) indisponível(is) para montar premissas automáticas do DCF: "
            + ", ".join(faltantes) + ".",
            moeda, consultado_em,
        )

    ke = _ke_capm(beta, rf_info["valor"])
    # Classificação setorial do CRESCIMENTO (missão "metodologia dedicada
    # pra commodity/growth", 2026-11-30) - reconstrói os MESMOS setores
    # que o despachante (montar_premissas_automaticas) já usou pra
    # decidir DCF x P/VP Gordon (fundamentos["setor"] + o rótulo curado
    # por ticker), agora só pra decidir qual crescimento usar DENTRO do
    # DCF de FCFF quando ROE × (1 − payout) sair negativo - ver docstring
    # de valuation_setorial.py pro racional completo. Nunca muda o motor
    # (continua sendo o mesmo calcular_dcf de sempre).
    classificacao = metodo_adequado(fundamentos.get("setor"), config.IBOVESPA_SETORES.get(ticker), payout=payout)
    classificacao_g = classificacao.get("classificacao_g")
    # g_roe negativo e ke<=g_base abaixo são REJEICAO_MODELO (não
    # DADO_AUSENTE): beta/ROE/payout JÁ estão presentes e foram usados -
    # o que falha é a checagem de viabilidade do modelo sobre o valor
    # DERIVADO deles, não a ausência de um insumo real (ver docstring de
    # TIPO_BLOQUEIO_REJEICAO_MODELO acima).
    g_info = _g_sustentavel(roe_pct, payout, ipca_info["valor"])
    g_roe_rejeitado_para_teto = False
    if g_info["motivo"] and classificacao_g in (
        CLASSIFICACAO_G_TETO_MACRO_COMMODITY, CLASSIFICACAO_G_TETO_MACRO_GROWTH,
    ):
        # Setor commodity cíclica ou growth-prone com payout real baixo:
        # ROE × (1 − payout) não é um sinal confiável (ver docstring de
        # valuation_setorial.py) - usa o teto macro DIRETO em vez de
        # bloquear. g_roe negativo original fica guardado em
        # _diagnostico (nunca escondido), e `fonte_premissas` nomeia a
        # troca explicitamente.
        teto_info = _g_teto_macro(ipca_info["valor"])
        if teto_info["motivo"]:
            return _bloqueado(teto_info["motivo"], moeda, consultado_em, classificacao_g=classificacao_g)
        g_info = {"g_base": teto_info["g_base"], "teto": teto_info["teto"], "g_roe": g_info["g_roe"], "motivo": None}
        g_roe_rejeitado_para_teto = True
    if g_info["motivo"]:
        return _bloqueado(g_info["motivo"], moeda, consultado_em, tipo=TIPO_BLOQUEIO_REJEICAO_MODELO,
                           classificacao_g=classificacao_g)
    g_base = g_info["g_base"]
    if ke is None or ke <= g_base:
        return _bloqueado(
            "Custo de capital próprio automático (CAPM) não é maior que o crescimento perpétuo "
            "sustentável automático; DCF não é calculado com essa combinação (ver dcf.py).",
            moeda, consultado_em, tipo=TIPO_BLOQUEIO_REJEICAO_MODELO, classificacao_g=classificacao_g,
        )

    acoes = valor_mercado / preco if preco and preco > 0 else None
    banda = config.BANDA_CENARIOS_G_PP
    fonte_extra = (
        "WACC = Ke puro (dívida líquida não subtraída; fluxo tratado como proxy de FCFE) porque "
        "despesa financeira isolada (conta CVM 3.06, Resultado Financeiro) não está disponível na "
        "integração atual de DRE (data/earnings/cvm_dre.py) para calcular um custo de dívida real "
        "sem inventar spread de crédito — ver docstring de premissas_automaticas.py."
    )
    if g_roe_rejeitado_para_teto:
        fonte_extra += (
            f" Crescimento perpétuo: ROE × (1 − payout) saiu negativo ({g_info['g_roe']:.2%}) — "
            + str(classificacao.get("justificativa_g") or "") +
            " g_base usado = teto macro direto (ver valuation_setorial.py)."
        )
    if fonte_payout:
        fonte_extra += f" Payout: {fonte_payout}"
    return {
        "fcf_base": fcf_base,
        "wacc": ke,
        "g_terminal": g_base,
        "divida_liquida": 0.0,
        "acoes": acoes,
        "crescimento_fcf_otimista": g_base + banda,
        "crescimento_fcf_base": g_base,
        "crescimento_fcf_pessimista": max(g_base - banda, -0.99),
        "moeda": moeda,
        "origem_divida_liquida": "Automático — zero por decisão metodológica (ver fonte_premissas)",
        "fonte_divida_liquida": None,
        "fonte_premissas": _fonte_capm_e_g(rf_info, ipca_info, fonte_extra, rf_vista_info),
        "data_base": str(consultado_em or ""),
        "motivo_bloqueio": None,
        "tipo_bloqueio": None,
        "metodo_wacc": "KE_PURO_FCFE_APROXIMADO",
        "classificacao_g": classificacao_g,
        "g_roe_rejeitado_para_teto_macro": g_roe_rejeitado_para_teto,
        "fonte_payout_fallback": fonte_payout,
        "_diagnostico": {
            "beta": beta, "rf": rf_info["valor"], "erp": config.ERP_BRASIL, "ke": ke,
            "roe": roe_pct / 100, "payout": payout, "g_roe": g_info["g_roe"], "g_teto": g_info["teto"],
            "classificacao_g": classificacao_g, "g_roe_rejeitado_para_teto_macro": g_roe_rejeitado_para_teto,
            # receita_yoy_pct: só diagnóstico (ver data/radar.py:
            # linha_valuation) - NÃO entra na classificação commodity/
            # growth, ver docstring de valuation_setorial.py.
            "receita_yoy_pct": _num(fundamentos.get("receita_yoy_pct")),
            "ipca_ano_referencia": ipca_info["ano_referencia"],
            # rf_vista_anbima/rf_vista_vertice_dias_uteis (2026-12-09,
            # missão "normalizar Rf de perpetuidade"): curva ANBIMA à
            # vista, só DIAGNÓSTICO - "rf"/"ke" acima já são os valores
            # NORMALIZADOS de fato usados no CAPM (ver _rf_normalizada).
            "rf_vista_anbima": rf_vista_info.get("valor"),
            "rf_vista_vertice_dias_uteis": rf_vista_info.get("vertice_dias_uteis"),
        },
    }


def montar_premissas_pvp_gordon(ticker: str, fundamentos: dict | None) -> dict:
    """Monta o dict de premissas do modelo setorial (contrato de
    valuation_setorial.py:calcular_pvp_justo_gordon) 100% a partir de
    dado real + config.ERP_BRASIL/CRESCIMENTO_REAL_TETO_PADRAO. Mesmo Ke
    (CAPM) e mesmo g sustentável do DCF automático - só a fórmula de
    preço muda (P/VP justificado, não FCFF/FCFE)."""
    ticker = (ticker or "").strip().upper()
    fundamentos = fundamentos or {}
    moeda = fundamentos.get("moeda")
    consultado_em = fundamentos.get("consultado_em")

    beta = _num(fundamentos.get("beta"))
    roe_pct = _num(fundamentos.get("roe"))
    payout_info = _payout_real(ticker, fundamentos)
    payout = payout_info["payout"]
    fonte_payout = payout_info["fonte"]
    vpa = vpa_implicito(fundamentos.get("preco"), fundamentos.get("pvp"))

    faltantes = []
    if beta is None:
        faltantes.append("beta")
    if roe_pct is None:
        faltantes.append("ROE")
    if payout is None:
        faltantes.append("payout (payoutRatio, com fallback real de dividendos ÷ lucro líquido também indisponível)")
    if vpa is None:
        faltantes.append("valor patrimonial por ação (cotação ÷ P/VP)")

    ipca_info = _ipca_prospectivo()
    if ipca_info["motivo"]:
        return _bloqueado(ipca_info["motivo"], moeda, consultado_em)
    # rf_vista_info (curva ANBIMA à vista) é só DIAGNÓSTICO/contexto desde
    # 2026-12-09 - nunca bloqueia mais e nunca alimenta o Ke (ver
    # docstring de _rf_5anos/_rf_normalizada). rf_info abaixo é a Rf
    # NORMALIZADA, a que de fato entra no CAPM.
    rf_vista_info = _rf_5anos()
    rf_info = _rf_normalizada(ipca_info["valor"])
    if rf_info["motivo"]:
        return _bloqueado(rf_info["motivo"], moeda, consultado_em)
    if faltantes:
        return _bloqueado(
            "Dado(s) real(is) indisponível(is) para montar premissas automáticas do P/VP justificado: "
            + ", ".join(faltantes) + ".",
            moeda, consultado_em,
        )

    ke = _ke_capm(beta, rf_info["valor"])
    # g_roe negativo é REJEICAO_MODELO, mesmo racional da nota em
    # montar_premissas_dcf acima: beta/ROE/payout já estão presentes, é a
    # checagem de viabilidade sobre o valor DERIVADO deles que falha.
    g_info = _g_sustentavel(roe_pct, payout, ipca_info["valor"])
    if g_info["motivo"]:
        return _bloqueado(g_info["motivo"], moeda, consultado_em, tipo=TIPO_BLOQUEIO_REJEICAO_MODELO)
    g_base = g_info["g_base"]
    # Transparência (2026-12-07, Opção 2 da auditoria P/VP Gordon bancos -
    # ver texto_g_limitado_por_teto_macro acima): NUNCA muda g_base (já
    # era min(g_roe, teto) desde a PR #373), só nomeia explicitamente
    # quando é o teto - não o ROE × (1 − payout) do ano - quem está
    # definindo o crescimento perpétuo usado no P/VP Gordon.
    g_limitado_por_teto_macro = g_info["g_roe"] is not None and g_info["teto"] is not None \
        and g_info["g_roe"] > g_info["teto"]
    texto_g_limitado = texto_g_limitado_por_teto_macro(g_info["g_roe"], g_info["teto"])

    fonte_extra_pvp = "VPA = cotação ÷ P/VP (yfinance)."
    if fonte_payout:
        fonte_extra_pvp += f" Payout: {fonte_payout}"
    return {
        "roe": roe_pct / 100,
        "ke": ke,
        "g": g_base,
        "vpa": vpa,
        "moeda": moeda,
        "fonte_premissas": _fonte_capm_e_g(rf_info, ipca_info, fonte_extra_pvp, rf_vista_info),
        "data_base": str(consultado_em or ""),
        "tipo_bloqueio": None,
        "motivo_bloqueio": None,
        "_metodo": METODO_PVP_GORDON,
        "fonte_payout_fallback": fonte_payout,
        "g_limitado_por_teto_macro": g_limitado_por_teto_macro,
        "texto_g_limitado_por_teto_macro": texto_g_limitado,
        "_diagnostico": {
            "beta": beta, "rf": rf_info["valor"], "erp": config.ERP_BRASIL, "ke": ke,
            "payout": payout, "g_roe": g_info["g_roe"], "g_teto": g_info["teto"],
            "ipca_ano_referencia": ipca_info["ano_referencia"],
            # rf_vista_anbima/rf_vista_vertice_dias_uteis: ver mesma nota
            # em montar_premissas_dcf acima (curva ANBIMA à vista, só
            # diagnóstico, não alimenta "rf"/"ke" acima).
            "rf_vista_anbima": rf_vista_info.get("valor"),
            "rf_vista_vertice_dias_uteis": rf_vista_info.get("vertice_dias_uteis"),
        },
    }


_ROTULO_KE_NAO_WACC = "Ke (CAPM) - não é WACC completo (falta Kd real, ver docstring deste módulo)"


def roic_vs_ke(roic_ttm_pct, beta, roic_ttm_motivo=None) -> dict:
    """Compara ROIC em base TTM (data/earnings/reviewer.py:
    serie_historica_br, chave 'roic_ttm_pct' - soma do NOPAT dos últimos
    4 trimestres civis CONSECUTIVOS / capital investido do trimestre
    mais recente dessa janela) contra Ke (CAPM, sempre anual) do MESMO
    ticker - 2026-12-04, Fase 3 da missão "indicadores fundamentalistas"
    (docs/auditoria-indicadores-fundamentalistas-20261203.md, item 31:
    "ambos os números já existem em módulos distintos, falta só
    comparar"). Reaproveita contexto_macro/_ke_capm (MESMA fórmula/
    constantes já usadas pelo DCF automático acima) - zero fórmula nova
    pro Ke, zero fonte de dado nova.

    CORREÇÃO 2026-12-22 (achado F3 CONFIRMED da auditoria 2026-12-22,
    Crítico): até aqui, este parâmetro recebia o ROIC TRIMESTRAL ISOLADO
    (não anualizado) e subtraía direto do Ke anual - bases temporais
    incompatíveis (ROIC trimestral isolado é estruturalmente ~1/4 do
    equivalente anual), o que classificava quase qualquer empresa
    saudável como "destruidora de valor". Agora o parâmetro é o ROIC já
    em base TTM (ver serie_historica_br) - mesma base anual do Ke. Não
    anualizamos por aproximação simples (x4): somar o NOPAT real dos 4
    trimestres já absorve sazonalidade (ex: varejo com Q4 forte) sem
    precisar de ajuste sazonal; multiplicar um trimestre isolado por 4
    não absorveria. Quando não há 4 trimestres consecutivos com dado
    completo (empresa recém-listada, trimestre indisponível no meio), a
    comparação é SUSPENSA (roic_ttm_motivo explica o porquê) - nunca
    aproximada.

    RESSALVA OBRIGATÓRIA (documentada também na auditoria): Ke aqui NÃO
    é WACC completo - falta Kd real (despesa financeira isolada via CVM
    conta '3.06 - Resultado Financeiro', não mapeada em
    data/earnings/cvm_dre.py:CONTAS_DRE, ver docstring deste módulo no
    topo do arquivo). 'rotulo_ke' sempre acompanha o número pra nunca
    deixar a UI apresentar isso como "ROIC vs WACC".

    Retorna {'roic_pct', 'ke_pct', 'diferenca_pp', 'rotulo_ke', 'motivo'}
    - 'motivo' é None quando os dois números existem; caso contrário
    explica qual dos dois está ausente (ROIC TTM da CVM - incluindo o
    caso de TTM suspenso por falta de janela consecutiva, repassado via
    `roic_ttm_motivo` - ou Ke, que por sua vez depende de beta e da Rf
    normalizada, ver _rf_normalizada; desde 2026-12-09 não depende mais
    da curva ANBIMA à vista)."""
    ke_info = contexto_macro(beta)
    ke_decimal = ke_info.get("ke_ticker")
    roic_num = _num(roic_ttm_pct)
    if roic_num is None or ke_decimal is None:
        partes_ausentes = []
        if roic_num is None:
            partes_ausentes.append(
                f"ROIC TTM (CVM): {roic_ttm_motivo}" if roic_ttm_motivo
                else "ROIC TTM (CVM)"
            )
        if ke_decimal is None:
            partes_ausentes.append("Ke/CAPM (beta ou expectativa Focus de IPCA indisponível)")
        return {
            "roic_pct": roic_num, "ke_pct": None, "diferenca_pp": None,
            "rotulo_ke": _ROTULO_KE_NAO_WACC,
            "motivo": f"Indisponível: {' e '.join(partes_ausentes)}.",
        }
    ke_pct = ke_decimal * 100
    return {
        "roic_pct": roic_num, "ke_pct": ke_pct, "diferenca_pp": roic_num - ke_pct,
        "rotulo_ke": _ROTULO_KE_NAO_WACC, "motivo": None,
    }


def contexto_macro(beta=None) -> dict:
    """Contexto macro CRU (Rf/IPCA/teto) pra quem precisa de um PARECER
    PRÓPRIO sobre esses insumos (Fase F, docs/auditoria-valuation-
    autonomo-cenarios-20261130.md: dar ao Rf/IPCA já consumidos GOLEADOS
    aqui dentro uma tese formal e citável, em vez de só números escondidos
    dentro das premissas de CAPM). Reaproveita EXATAMENTE
    _rf_5anos()/_ipca_prospectivo()/_g_teto_macro() já usados por
    montar_premissas_dcf/montar_premissas_pvp_gordon acima - zero motor
    de previsão macro novo, zero fonte de dado nova (mesmas 2 funções
    cacheadas de data/macro.py, mesmo TTL, nenhuma chamada de rede extra
    por ticker na mesma rodada do Comitê).

    `beta` (opcional) é o beta JÁ coletado do ticker em análise
    (`fundamentos["beta"]`, ver montar_premissas_dcf) - usado só pra
    contextualizar o Ke resultante PARA ESTE ticker com a MESMA fórmula
    (_ke_capm) e a MESMA constante (config.ERP_BRASIL) já usadas acima;
    nenhuma fórmula nova. None quando o chamador não tem/não quer passar
    beta (o contexto macro em si - rf/ipca/teto - não depende de ticker
    nenhum, é o MESMO pra qualquer empresa consultada no mesmo instante).

    Retorna {'rf', 'rf_normalizada', 'ipca', 'erp', 'erp_fonte',
    'crescimento_real_teto', 'teto_crescimento_perpetuo', 'beta_ticker',
    'ke_ticker'} - 'rf' é a curva ANBIMA à vista (_rf_5anos, só contexto
    desde 2026-12-09 - ver docstring da função); 'rf_normalizada' é a Rf
    que DE FATO alimenta 'ke_ticker' (mesma usada por montar_premissas_
    dcf/montar_premissas_pvp_gordon - ver _rf_normalizada). 'rf'/'ipca'/
    'rf_normalizada' são os dicts crus de _rf_5anos()/_ipca_prospectivo()/
    _rf_normalizada() (com 'motivo' quando a fonte falhou), nunca
    resumidos/arredondados aqui."""
    rf_info = _rf_5anos()
    ipca_info = _ipca_prospectivo()
    rf_normalizada_info = _rf_normalizada(ipca_info.get("valor"))
    teto_info = _g_teto_macro(ipca_info.get("valor")) if ipca_info.get("valor") is not None else {"teto": None}
    beta_num = _num(beta)
    ke_ticker = (
        _ke_capm(beta_num, rf_normalizada_info.get("valor"))
        if beta_num is not None and rf_normalizada_info.get("valor") is not None else None
    )
    return {
        "rf": rf_info,
        "rf_normalizada": rf_normalizada_info,
        "ipca": ipca_info,
        "erp": config.ERP_BRASIL,
        "erp_fonte": config.ERP_BRASIL_FONTE,
        "crescimento_real_teto": config.CRESCIMENTO_REAL_TETO_PADRAO,
        "teto_crescimento_perpetuo": teto_info.get("teto"),
        "beta_ticker": beta_num,
        "ke_ticker": ke_ticker,
    }


def montar_premissas_automaticas(ticker: str, fundamentos: dict | None, *setores) -> dict:
    """Despachante: decide DCF vs. P/VP Gordon (mesma classificação de
    valuation_setorial.metodo_adequado, por setor) e monta as premissas
    100% automáticas pro método escolhido.

    Retorna {'metodo', 'descricao', 'premissas'} - `premissas` já é o
    dict pronto pra alimentar `data.coordenador_central.modelagem.
    modelar_empresa` (via `premissas_dcf=...`): pra P/VP Gordon, a chave
    reservada `_metodo` dentro de `premissas` sinaliza qual motor usar."""
    escolha = metodo_adequado(*setores)
    if escolha["metodo"] == METODO_PVP_GORDON:
        premissas = montar_premissas_pvp_gordon(ticker, fundamentos)
    else:
        premissas = montar_premissas_dcf(ticker, fundamentos)
    return {"metodo": escolha["metodo"], "descricao": escolha["descricao"], "premissas": premissas}

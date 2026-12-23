# -*- coding: utf-8 -*-
"""Pareceres dos analistas do Comitê Central.

Cada parecer deriva exclusivamente de dados estruturados já coletados pelos
especialistas. Preço-alvo de research é sempre atribuído à casa que publicou;
o consenso nunca é apresentado como target próprio do Pregão. Ausência de
dados permanece explícita.
"""

from statistics import median

import config
from data.research.sinal import calcular_sinal_comite
from data.coordenador_central.dcf import calcular_dcf
from data.coordenador_central import premissas_automaticas
from data.coordenador_central.valuation_setorial import texto_aviso_ke_gap_alto

# Universo COMPLETO de ids de analista que montar_pareceres() pode
# produzir em 'pareceres_analistas.analistas' (ver cada "id": "..."
# literal abaixo) - exportado pra quem precisa validar se um id
# mencionado em texto livre é um analista REAL do Comitê, mesmo que não
# tenha entrado no payload de UMA análise específica (ver
# data/coordenador_central/sintese_ia.py:_IDS_ESPECIALISTAS_CONHECIDOS,
# achado da auditoria de continuação 2026-11-23 - diferente dos ids de
# ESPECIALISTA de data/coordenador_central/registro.py, que são os
# nomes das FONTES de dado, não dos analistas do parecer final).
#
# "bear_case" (Fase D, docs/auditoria-valuation-autonomo-cenarios-
# 20261130.md) é adicionado aqui e só aqui - NÃO existe entrada
# correspondente em registro.py:REGISTRO. Decisão deliberada, não
# omissão: todo Especialista de registro.py é uma fonte de dado
# independente, chamável isolada por executor.py com só os kwargs do
# fluxo (ver executor.py/fluxos.py) - o Bear Case não busca dado
# nenhum, só reaproveita os CONTRAS e o cenário pessimista que os
# outros analistas do Comitê já produziram dentro desta mesma função
# (_parecer_bear_case, abaixo), que só existem DEPOIS que
# market_researcher/earnings_reviewer/valuation_comparables/model_
# builder/valuation_reviewer já rodaram. Registrá-lo em registro.py
# forçaria ou (a) duplicar a lógica de "o que é desfavorável" fora
# deste módulo (recalculando o que os outros já calcularam - proibido
# pelo desenho deste especialista), ou (b) uma 2a ordem de execução
# fora do padrão "todos em paralelo com os mesmos kwargs" que
# executor.executar_varios modela hoje - infraestrutura paralela nova,
# o que a Fase D explicitamente proíbe (seção 5 do documento). Ver
# revisão independente desta PR antes de mudar esta decisão.
#
# "macro_analyst" (Fase F, mesmo documento) também é adicionado aqui e só
# aqui - também NÃO existe entrada correspondente em registro.py:REGISTRO,
# mas por um motivo DIFERENTE do Bear Case (ver nota equivalente em
# registro.py): aqui não há limitação estrutural de ordem de execução -
# Rf (curva ANBIMA) e IPCA (Focus/BC) já estão disponíveis ANTES de
# qualquer outro especialista do Comitê rodar (são os MESMOS 2 dados que
# premissas_automaticas.py já busca pra montar o CAPM/teto de
# crescimento). A razão de NÃO registrar é outra: todo especialista de
# registro.py conta pra `consolidacao._confianca` (proporção de
# especialistas acionados com evidência real) - e Rf/IPCA são TICKER-
# INVARIANTES (a mesma curva ANBIMA e o mesmo Focus de IPCA valem pra
# QUALQUER ticker consultado no mesmo instante, ao contrário de beta/ROE/
# FCF/payout, que podem faltar por ticker e por isso são sinal real de
# evidência sobre AQUELA empresa). Registrá-lo infla a proporção de
# evidência em TODA análise, de TODO ticker, sempre que a ANBIMA/Focus
# estiverem de pé - inflando `_confianca` por desenho (disponibilidade de
# um dado macro genérico), não por achado real sobre a qualidade dos
# dados DESTA empresa. Ver teste de regressão em
# tests/test_coordenador_central_consolidacao.py:
# test_macro_analyst_nunca_entra_na_divergencia_entre_analistas_comite.
IDS_ANALISTAS_COMITE = (
    "market_researcher", "earnings_reviewer", "valuation_comparables",
    "macro_analyst", "model_builder", "valuation_reviewer", "bear_case",
)


def _numero(valor):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    return float(valor)


def _variacao(metricas, chave):
    return _numero((metricas.get(chave) or {}).get("yoy_variacao_pct"))


# ============================================================
# Fix B (2026-12-08, docs/auditoria-fallback-pl-setorial-20261208.md,
# achado do BPAC11): blindagem LOCAL do fallback mecânico de P/L
# setorial (_parecer_valuation, alvo_proprio abaixo) contra um `pl`
# (P/L trailing do yfinance) corrompido na fonte.
#
# Identidade contábil exata (não aproximação): P/VP = P/L × ROE, porque
# P/VP = Preço/VPA = (Preço/EPS) × (EPS/VPA) = P/L × ROE (ROE =
# Lucro/Patrimônio = EPS/VPA). O PREGÃO já busca `pvp` (priceToBook) e
# `roe` (returnOnEquity) de forma independente do `pl` (trailingPE) no
# mesmo fundamentos/obter_indicadores - então a identidade serve de
# checagem cruzada sem nenhuma chamada de rede nova.
#
# LIMIAR_PVP_IMPLICITO_DESVIO_REL calibrado com dado real em 2026-12-08
# (rede real, yfinance, desvio_rel = |pl*roe - pvp| / pvp):
#   ITUB4 3,0% · ABCB4 2,7% · WEGE3 4,6% · LREN3 4,8% · BMGB4 6,0% ·
#   BRSR6 7,8% · RADL3 9,2% · TOTS3 9,2% · PINE4 8,9% · BBDC4 11,0%
#   (10 tickers saudáveis testados, nenhum passou de 11%) · SANB11 70,9%
#   (o maior desvio saudável medido - unit com estrutura societária
#   combinada, mas ainda assim claramente separado do caso corrompido) ·
#   BPAC11 88,5x de P/L: 564,4% (caso real corrompido, ver item 5 da
#   auditoria - trailingEps do yfinance ~10x inconsistente com o próprio
#   netIncomeToCommon/sharesOutstanding e forwardEps do MESMO provedor).
#   200% (2,0x) fica entre os dois, longe de ambas as pontas: ~2,8x
#   acima do maior desvio saudável (SANB11) e ~2,8x abaixo do caso
#   corrompido (BPAC11) - simétrico em escala logarítmica.
#
# NUNCA usado em nenhum outro lugar do sistema - o `pl` cru exibido em
# qualquer outro indicador/tela continua o valor cru do yfinance, sem
# alteração. Só desativa o uso de `pl` DENTRO deste fallback específico.
LIMIAR_PVP_IMPLICITO_DESVIO_REL = 2.0


def _pl_suspeito_por_pvp_roe(pl, roe_pct, pvp, limiar: float = LIMIAR_PVP_IMPLICITO_DESVIO_REL):
    """(suspeito: bool, pvp_implicito, desvio_rel) comparando o `pl`
    (P/L trailing) contra `pvp` (P/VP) e `roe_pct` (ROE em pontos
    percentuais, mesma convenção de fundamentos.get("roe")) da MESMA
    ação, pela identidade P/VP = P/L × ROE. (False, None, None) quando
    falta algum dos 3 números - nunca inventa suspeita sem dado real."""
    if pl is None or pl <= 0 or roe_pct is None or pvp is None or pvp <= 0:
        return False, None, None
    pvp_implicito = pl * (roe_pct / 100.0)
    desvio_rel = abs(pvp_implicito - pvp) / pvp
    return desvio_rel > limiar, pvp_implicito, desvio_rel


def _montar_tese(vies, positivos, negativos, fatos):
    if vies == "POSITIVO":
        abertura = "Leitura construtiva: "
    elif vies == "NEGATIVO":
        abertura = "Leitura cautelosa: "
    elif vies == "MISTO":
        abertura = "Leitura equilibrada, com sinais conflitantes: "
    else:
        return "Dados disponíveis não permitem formar uma tese consistente nesta rodada."
    base = "; ".join(positivos[:3] if vies == "POSITIVO" else negativos[:3] if vies == "NEGATIVO" else fatos[:3])
    texto = abertura + (base or "há fatos observáveis, mas sem direção predominante.")
    if positivos and negativos:
        texto += " O contraponto relevante é: " + "; ".join(negativos[:2] if vies == "POSITIVO" else positivos[:2]) + "."
    return texto


def _adicionar_direcao(lista, nome, valor, unidade="%"):
    if valor is None:
        return
    if valor > 0:
        lista.append(f"{nome}: {valor:+.1f}{unidade} na comparação anual.")
    elif valor < 0:
        lista.append(f"{nome}: {valor:+.1f}{unidade} na comparação anual.")


def _parecer_market(dados):
    fundamentos = dados.get("fundamentos") or {}
    historico = dados.get("fundamentos_historicos") or {}
    setorial = dados.get("comparativo_setorial") or {}
    positivos, negativos, fatos = [], [], []

    roe = _numero(fundamentos.get("roe"))
    margem = _numero(fundamentos.get("margem_liquida"))
    divida = _numero(fundamentos.get("divida_liquida_ebitda"))
    fcf = _numero(fundamentos.get("fluxo_caixa_livre"))
    preco = _numero(fundamentos.get("preco"))
    # roa/margem_bruta/divida_bruta/liquidez_corrente/p_fcf (2026-12-04,
    # Fase 3 da missão "indicadores fundamentalistas" -
    # docs/auditoria-indicadores-fundamentalistas-20261203.md): só
    # expostos na tabela de indicadores brutos abaixo (ver `indicadores`),
    # SEM entrar na tese/pros/contras em prosa - esta missão é sobre
    # expor o dado estruturado, não ampliar a heurística textual do
    # Market Researcher (fora de escopo desta rodada).
    roa = _numero(fundamentos.get("roa"))
    margem_bruta = _numero(fundamentos.get("margem_bruta"))
    divida_bruta = _numero(fundamentos.get("divida_bruta"))
    liquidez_corrente = _numero(fundamentos.get("liquidez_corrente"))
    p_fcf = _numero(fundamentos.get("p_fcf"))

    if roe is not None:
        fatos.append(f"ROE de {roe:.1f}%.")
        (positivos if roe > 0 else negativos).append(
            f"ROE positivo de {roe:.1f}%." if roe > 0 else f"ROE negativo de {roe:.1f}%."
        )
    if margem is not None:
        fatos.append(f"Margem líquida de {margem:.1f}%.")
        (positivos if margem > 0 else negativos).append(
            f"Margem líquida positiva de {margem:.1f}%." if margem > 0 else f"Margem líquida negativa de {margem:.1f}%."
        )
    if divida is not None:
        fatos.append(f"Dívida líquida/EBITDA de {divida:.2f}x.")
        if divida <= 1:
            positivos.append(f"Alavancagem baixa: {divida:.2f}x dívida líquida/EBITDA.")
        elif divida > 3:
            negativos.append(f"Alavancagem elevada: {divida:.2f}x dívida líquida/EBITDA.")
    if fcf is not None:
        fatos.append("Fluxo de caixa livre positivo." if fcf > 0 else "Fluxo de caixa livre negativo." if fcf < 0 else "Fluxo de caixa livre nulo.")
        (positivos if fcf > 0 else negativos if fcf < 0 else fatos).append(
            "Geração de caixa livre positiva." if fcf > 0 else "Consumo de caixa livre." if fcf < 0 else "FCF sem saldo positivo ou negativo."
        )
    roic_serie = ((historico.get("roic_pct") or {}).get("serie") or [])
    roic_validos = [_numero(x) for x in roic_serie]
    roic_validos = [x for x in roic_validos if x is not None]
    if roic_validos:
        roic = roic_validos[-1]
        fatos.append(f"ROIC trimestral não anualizado de {roic:.1f}%.")
        (positivos if roic > 0 else negativos if roic < 0 else fatos).append(
            f"ROIC trimestral positivo de {roic:.1f}% (não anualizado)." if roic > 0
            else f"ROIC trimestral negativo de {roic:.1f}% (não anualizado)." if roic < 0
            else "ROIC trimestral nulo (não anualizado)."
        )

    receita = ((historico.get("receita_liquida") or {}).get("yoy_pct_serie") or [])
    receita_validada = [_numero(x) for x in receita]
    receita_validada = [x for x in receita_validada if x is not None]
    if receita_validada:
        ultimo = receita_validada[-1]
        fatos.append(f"Receita líquida cresceu {ultimo:+.1f}% YoY no último trimestre disponível.")
        (positivos if ultimo > 0 else negativos if ultimo < 0 else fatos).append(
            f"Receita líquida em {ultimo:+.1f}% YoY."
        )

    # ebitda_ytd/fcf_ytd (crescimento, YTD YoY) e conversao_ebitda_caixa_pct
    # (nível, FCO/EBITDA) - 2026-12-04, Fase 3 da missão "indicadores
    # fundamentalistas": os 3 já são calculados por
    # data/earnings/reviewer.py:serie_historica_br (mesma fonte `historico`
    # já lida acima pra ROIC/receita), só nunca tinham sido repassados
    # pra este agregador - igual ao gap real confirmado na auditoria
    # (docs/auditoria-indicadores-fundamentalistas-20261203.md, itens 17/
    # 21/30: "não exposto no agregador"). Só na tabela de indicadores
    # brutos abaixo, sem entrar na tese/pros/contras (mesmo motivo de
    # roa/margem_bruta acima).
    ebitda_ytd_validos = [x for x in (_numero(v) for v in ((historico.get("ebitda_ytd") or {}).get("yoy_pct_serie") or [])) if x is not None]
    ebitda_ytd_yoy_ultimo = ebitda_ytd_validos[-1] if ebitda_ytd_validos else None
    fcf_ytd_validos = [x for x in (_numero(v) for v in ((historico.get("fcf_ytd") or {}).get("yoy_pct_serie") or [])) if x is not None]
    fcf_ytd_yoy_ultimo = fcf_ytd_validos[-1] if fcf_ytd_validos else None
    conversao_validos = [x for x in (_numero(v) for v in ((historico.get("conversao_ebitda_caixa_pct") or {}).get("serie") or [])) if x is not None]
    conversao_ebitda_caixa_ultimo = conversao_validos[-1] if conversao_validos else None

    pl = _numero(fundamentos.get("pl"))
    pl_setor = _numero(setorial.get("pl_mediana"))
    if pl is not None and pl > 0 and pl_setor is not None and pl_setor > 0:
        rel = pl / pl_setor
        fatos.append(f"P/L de {pl:.1f}x contra mediana setorial de {pl_setor:.1f}x.")
        if rel <= 0.8:
            positivos.append(f"P/L {rel:.2f}x a mediana dos pares (desconto relativo).")
        elif rel >= 1.4:
            negativos.append(f"P/L {rel:.2f}x a mediana dos pares (prêmio relativo).")

    riscos = dados.get("riscos_indicadores") or []
    for risco in riscos:
        if isinstance(risco, str) and risco.strip():
            negativos.append(risco.strip())
    catalisadores = dados.get("catalisadores") or []
    for item in catalisadores:
        if isinstance(item, dict):
            label = item.get("categoria") or item.get("titulo")
            if label:
                fatos.append(f"Catalisador identificado: {label}.")

    if len(positivos) + len(negativos) < 2:
        vies = "SEM BASE SUFICIENTE"
    elif len(positivos) > len(negativos):
        vies = "POSITIVO"
    elif len(negativos) > len(positivos):
        vies = "NEGATIVO"
    else:
        vies = "MISTO"

    recomendacao = {"POSITIVO": "COMPRA", "NEGATIVO": "VENDA", "MISTO": "NEUTRO"}.get(vies, "INSUFICIENTE")
    # Indicadores financeiros estruturados (ROE/margem/dívida/FCF/P-L/ROIC) -
    # os MESMOS números já usados nas sentenças de pros/contras/fatos acima,
    # só expostos também como tabela (antes só existiam como texto corrido
    # dentro da tese, sem 1 ponto único pra consultar o indicador bruto).
    roic_ultimo = roic_validos[-1] if roic_validos else None
    receita_yoy_ultimo = receita_validada[-1] if receita_validada else None
    # roic_ttm_pct (2026-12-22, correção ROIC vs Ke - achado F3 da
    # auditoria 2026-12-22): já vem pronto de
    # data/earnings/reviewer.py:serie_historica_br (TTM real, 4
    # trimestres consecutivos, ver docstring lá) - repassado aqui só
    # pra chegar até `roic_vs_ke` (chamado na Visão 360/Excel), nunca
    # recalculado. `roic_trimestral_pct`/`roic_ultimo` acima continuam
    # intocados - nível trimestral isolado, usado só como ponto de
    # tendência, nunca mais em comparação com Ke.
    roic_ttm_info = historico.get("roic_ttm_pct") or {}
    roic_ttm_pct = roic_ttm_info.get("valor")
    roic_ttm_motivo = roic_ttm_info.get("motivo")
    _valores_indicadores = (
        roe, margem, divida, fcf, pl, pl_setor, roic_ultimo, receita_yoy_ultimo,
        roa, margem_bruta, divida_bruta, liquidez_corrente, p_fcf,
        ebitda_ytd_yoy_ultimo, fcf_ytd_yoy_ultimo, conversao_ebitda_caixa_ultimo,
        roic_ttm_pct,
    )
    indicadores = {
        "moeda": fundamentos.get("moeda") or "R$",
        "roe_pct": roe,
        "margem_liquida_pct": margem,
        "divida_liquida_ebitda_x": divida,
        "fluxo_caixa_livre": fcf,
        "pl_x": pl,
        "pl_mediana_setor_x": pl_setor,
        "roic_trimestral_pct": roic_ultimo,
        "receita_liquida_yoy_pct": receita_yoy_ultimo,
        # 2026-12-04, Fase 3 da missão "indicadores fundamentalistas" -
        # ver comentários acima (não entram na tese/pros/contras em prosa).
        "roa_pct": roa,
        "margem_bruta_pct": margem_bruta,
        "divida_bruta": divida_bruta,
        "liquidez_corrente_x": liquidez_corrente,
        "p_fcf_x": p_fcf,
        "ebitda_ytd_yoy_pct": ebitda_ytd_yoy_ultimo,
        "fcf_ytd_yoy_pct": fcf_ytd_yoy_ultimo,
        "conversao_ebitda_caixa_pct": conversao_ebitda_caixa_ultimo,
        "roic_ttm_pct": roic_ttm_pct,
        "roic_ttm_motivo": roic_ttm_motivo,
    } if any(v is not None for v in _valores_indicadores) else {}
    return {
        "id": "market_researcher", "nome": "Market Researcher — Analista de Empresas",
        "recomendacao": recomendacao,
        "especialidade": "Fundamentos, qualidade do negócio, crescimento e riscos",
        "metodo": "Síntese heurística dos sinais observáveis; compara fatores positivos e negativos, sem gerar fatos por IA.",
        "vies": vies,
        "tese": _montar_tese(vies, positivos, negativos, fatos),
        "pros": positivos, "contras": negativos,
        "preco_alvo": None, "preco_alvo_rotulo": "Não calculado por este analista nesta versão.",
        "preco_atual": preco,
        "indicadores": indicadores,
        "fontes": ["Market Researcher", "Valuation Radar", "Earnings Reviewer/CVM"],
    }


# Identidade do Earnings Reviewer - FONTE ÚNICA pros 2 caminhos (com e sem
# nota de resultados). Antes cada caminho repetia nome/especialidade como
# string literal e os dois DIVERGIAM: "Earnings Reviewer — Analista de
# Resultados" quando indisponível contra "Analista de Resultados" quando
# disponível (achado real, auditoria de integridade 2026-11-28). O MESMO
# especialista aparecia com 2 nomes diferentes na lista lateral da Visão 360
# e no histórico do Comitê, dependendo apenas de a CVM ter respondido -
# parecia um sexto especialista.
_NOME_EARNINGS = "Analista de Resultados"
_ESPECIALIDADE_EARNINGS = "DRE, balanço, fluxo de caixa e evolução trimestral"


def _parecer_earnings(nota):
    if not nota.get("disponivel"):
        # Mesmas CHAVES do caminho disponível (abaixo), nunca um subconjunto.
        # Achado real da mesma auditoria: aqui faltavam "recomendacao",
        # "metodo", "fontes" e "limitacoes". A ausência de "recomendacao"
        # (não um "INSUFICIENTE" explícito) chegava como None na UI, que
        # então mostrava o selo padrão sem nenhum rótulo - e, pior,
        # `_cobertura_comite` só acertava a contagem por acidente, via o
        # `or "INSUFICIENTE"` do lado dela. Agora o estado "sem base pra
        # opinar" é afirmado por este módulo, não inferido por quem lê.
        return {
            "id": "earnings_reviewer", "nome": _NOME_EARNINGS,
            "recomendacao": "INSUFICIENTE",
            "especialidade": _ESPECIALIDADE_EARNINGS,
            "metodo": "Compara variações YoY de receita, EBIT, lucro, margem bruta e ROIC quando disponíveis.",
            "vies": "SEM BASE SUFICIENTE",
            "tese": nota.get("motivo") or "Nota de resultados indisponível.",
            "pros": [], "contras": [], "preco_alvo": None,
            "preco_alvo_rotulo": "Não faz parte do escopo do Earnings Reviewer.",
            "periodo": nota.get("periodo_label"),
            "fontes": nota.get("fontes") or [],
            "limitacoes": nota.get("limitacoes") or [],
        }
    metricas = nota.get("metricas") or {}
    positivos, negativos, fatos = [], [], []
    for chave, rotulo in (
        ("receita_liquida", "Receita líquida"),
        ("ebit", "EBIT"),
        ("lucro_liquido_consolidado", "Lucro líquido"),
    ):
        valor = _variacao(metricas, chave)
        if valor is not None:
            fatos.append(f"{rotulo}: {valor:+.1f}% YoY.")
            (positivos if valor > 0 else negativos if valor < 0 else fatos).append(
                f"{rotulo} avançou {valor:+.1f}% YoY." if valor > 0 else f"{rotulo} recuou {valor:+.1f}% YoY." if valor < 0 else f"{rotulo} estável na comparação anual."
            )
    margem = _numero(nota.get("margem_bruta_pct"))
    margem_ant = _numero(nota.get("margem_bruta_yoy_anterior_pct"))
    if margem is not None and margem_ant is not None:
        delta = margem - margem_ant
        fatos.append(f"Margem bruta em {margem:.1f}% ({delta:+.1f} p.p. YoY).")
        (positivos if delta > 0 else negativos if delta < 0 else fatos).append(
            f"Margem bruta expandiu {delta:+.1f} p.p." if delta > 0 else f"Margem bruta contraiu {delta:+.1f} p.p." if delta < 0 else "Margem bruta estável."
        )
    bfc = nota.get("balanco_fluxo_caixa") or {}
    roic = _numero(bfc.get("roic_pct"))
    if roic is not None:
        fatos.append(f"ROIC trimestral não anualizado de {roic:.1f}%.")
        if roic > 0:
            positivos.append(f"ROIC trimestral positivo de {roic:.1f}% (não anualizado).")
        elif roic < 0:
            negativos.append(f"ROIC trimestral negativo de {roic:.1f}% (não anualizado).")
    if len(positivos) + len(negativos) < 2:
        vies = "SEM BASE SUFICIENTE"
    elif len(positivos) > len(negativos):
        vies = "POSITIVO"
    elif len(negativos) > len(positivos):
        vies = "NEGATIVO"
    else:
        vies = "MISTO"
    recomendacao = {"POSITIVO": "COMPRA", "NEGATIVO": "VENDA", "MISTO": "NEUTRO"}.get(vies, "INSUFICIENTE")
    return {
        "id": "earnings_reviewer", "nome": _NOME_EARNINGS,
        "recomendacao": recomendacao,
        "especialidade": _ESPECIALIDADE_EARNINGS,
        "metodo": "Compara variações YoY de receita, EBIT, lucro, margem bruta e ROIC quando disponíveis.",
        "vies": vies,
        "tese": f"Resultado {nota.get('periodo_label') or 'mais recente'} — " + _montar_tese(vies, positivos, negativos, fatos),
        "pros": positivos, "contras": negativos, "preco_alvo": None,
        "preco_alvo_rotulo": "Não faz parte do escopo do Earnings Reviewer.",
        "periodo": nota.get("periodo_label"),
        "fontes": nota.get("fontes") or [],
        "limitacoes": nota.get("limitacoes") or [],
    }


def _parecer_valuation(dados, comparador, research=None):
    fundamentos = dados.get("fundamentos") or {}
    setorial = dados.get("comparativo_setorial") or {}
    research = research or []
    alvos_externos = [_numero(item.get("preco_alvo")) for item in research]
    alvos_externos = [x for x in alvos_externos if x is not None and x > 0]
    mediana_research = median(alvos_externos) if len(alvos_externos) >= 2 else None
    minimo = min(alvos_externos) if alvos_externos else None
    maximo = max(alvos_externos) if alvos_externos else None
    dispersao = {"n_casas_com_preco_alvo": len(alvos_externos)}
    preco = _numero(fundamentos.get("preco"))
    moeda = fundamentos.get("moeda") or "R$"
    pl = _numero(fundamentos.get("pl"))
    pl_setor = _numero(setorial.get("pl_mediana"))
    roe = _numero(fundamentos.get("roe"))
    roe_setor = _numero(setorial.get("roe_mediana"))
    pvp_proprio = _numero(fundamentos.get("pvp"))
    premissas_dcf = dados.get("premissas_dcf") or fundamentos.get("premissas_dcf")
    dcf = calcular_dcf(premissas_dcf, preco_atual=preco)
    dcf_base = ((dcf.get("cenarios") or {}).get("base") or {}) if dcf.get("disponivel") else {}
    alvo_dcf = _numero(dcf_base.get("preco_alvo"))
    upside_dcf = _numero(dcf_base.get("upside_pct"))
    # Guard de patrimônio negativo (ver calcular_dcf) bloqueia POR CENÁRIO -
    # `dcf["disponivel"]` pode ficar True (premissas suficientes) com o
    # cenário-base especificamente bloqueado (`dcf_base["disponivel"]`
    # False). Distinguir isso de "premissas insuficientes" importa porque é
    # um sinal real sobre a empresa (dívida líquida excede o valor da
    # firma no cenário-base), não uma lacuna de dado - não quero que o
    # fallback por P/L setorial abaixo (correto como NÚMERO, não há outro
    # preço-alvo disponível) apague essa informação do parecer.
    dcf_bloqueado_patrimonio_negativo = bool(dcf.get("disponivel")) and not dcf_base.get("disponivel", True)

    # Fix B (2026-12-08, ver _pl_suspeito_por_pvp_roe acima e docs/
    # auditoria-fallback-pl-setorial-20261208.md item 5, achado real do
    # BPAC11): antes de usar `pl` no fallback mecânico abaixo, valida
    # contra P/VP e ROE da própria ação pela identidade contábil P/VP =
    # P/L × ROE. Só desativa `pl` DENTRO deste fallback - `pl` continua
    # exibido cru (sem alteração) em qualquer outro lugar do sistema.
    pl_suspeito, pvp_implicito_pl, desvio_pl_pvp_roe = _pl_suspeito_por_pvp_roe(pl, roe, pvp_proprio)

    # Estimativa relativa simples: mantém o lucro por ação implícito
    # constante e aplica a mediana setorial de P/L. Não é DCF nem target
    # de research; só existe com preço, P/L positivo e amostra setorial,
    # e com o `pl` validado contra P/VP/ROE (Fix B, `not pl_suspeito`).
    alvo_proprio = (preco * pl_setor / pl) if (
        preco is not None and preco > 0 and pl is not None and pl > 0
        and pl_setor is not None and pl_setor > 0 and not pl_suspeito
    ) else None
    upside_proprio = ((alvo_proprio / preco) - 1) * 100 if alvo_proprio is not None else None
    upside_research = ((mediana_research / preco) - 1) * 100 if (
        mediana_research is not None and preco is not None and preco > 0
    ) else None

    pros, contras, limitacoes = [], [], []
    if dcf_bloqueado_patrimonio_negativo:
        texto_patrimonio_negativo = (
            "DCF (cenário-base) não produziu preço-alvo: " + str(dcf_base.get("motivo") or "")
        )
        contras.append(texto_patrimonio_negativo)
        limitacoes.append(texto_patrimonio_negativo)
    if pl_suspeito:
        pl_implicito_por_pvp_roe = (pvp_proprio / (roe / 100.0)) if roe else None
        trecho_pl_implicito = (
            f"o P/L implícito seria ~{pl_implicito_por_pvp_roe:.1f}x"
            if pl_implicito_por_pvp_roe is not None
            else f"o P/VP implícito pelo P/L informado seria ~{pvp_implicito_pl:.1f}x"
        )
        texto_pl_suspeito = (
            f"P/L informado pela fonte ({pl:.1f}x) foi descartado deste fallback mecânico: é "
            f"internamente inconsistente com o P/VP ({pvp_proprio:.2f}x) e o ROE ({roe:.1f}%) da "
            f"própria ação — pela identidade contábil P/VP = P/L × ROE, {trecho_pl_implicito} "
            f"(desvio de {desvio_pl_pvp_roe * 100:.0f}% frente ao P/VP informado, acima do limiar de "
            f"referência de {LIMIAR_PVP_IMPLICITO_DESVIO_REL * 100:.0f}%). Estimativa por P/L setorial "
            "indisponível para este ticker; o P/L cru continua mostrado normalmente em outros "
            "indicadores, sem alteração - esta é uma blindagem local só deste fallback específico."
        )
        limitacoes.append(texto_pl_suspeito)
        contras.append(texto_pl_suspeito)
    # Fix A (2026-12-08, docs/auditoria-fallback-pl-setorial-20261208.md
    # itens 1/3/7/8): o fallback mecânico abaixo só roda quando o DCF
    # automático não produz alvo_dcf (ver alvo_principal mais abaixo) e,
    # por desenho, nunca pondera por ROE/qualidade - só preço, P/L
    # próprio e P/L mediano do setor. Confirmado com dado real (auditoria
    # acima): PINE4 (ROE 41,98%, o maior do grupo testado) ganha COMPRA
    # só porque seu P/L está baixo; ITUB4/WEGE3 (ROE bom/excelente, não
    # bancos no caso de WEGE3) levam VENDA pelo motivo espelhado. Quando
    # ROE próprio e ROE mediano do setor (novo roe_mediana, ver
    # data/radar.py:comparaveis_setor) estão disponíveis E contradizem a
    # leitura do P/L (prêmio com ROE >= mediana, ou desconto com ROE <=
    # mediana), o prêmio/desconto é plausivelmente qualidade/fundamento,
    # não sobrepreço/pechincha (possível value trap) - rebaixa só a
    # CONFIANÇA do rótulo. NUNCA recalcula alvo_proprio/upside_proprio/
    # preco_alvo/upside_pct - os mesmos números de sempre.
    pl_setorial_decide = alvo_dcf is None
    roe_contradiz_pl_setorial = (
        pl_setorial_decide and upside_proprio is not None
        and roe is not None and roe_setor is not None
        and ((upside_proprio <= -10 and roe >= roe_setor) or (upside_proprio >= 10 and roe <= roe_setor))
    )
    if upside_proprio is not None:
        if upside_proprio >= 10:
            vies = "DESCONTO RELATIVO"
            pros.append(f"Preço implícito pelo P/L mediano do setor sugere potencial de {upside_proprio:+.1f}%.")
        elif upside_proprio <= -10:
            vies = "PRÊMIO RELATIVO"
            contras.append(f"Preço implícito pelo P/L mediano do setor sugere risco de ajuste de {upside_proprio:+.1f}%.")
        else:
            vies = "PRÓXIMO À MEDIANA SETORIAL"
            pros.append("Múltiplo próximo à mediana setorial, sem desconto ou prêmio expressivo.")
        if roe_contradiz_pl_setorial:
            if upside_proprio <= -10:
                vies = "PRÊMIO RELATIVO COM ROE ACIMA DO SETOR — BAIXA CONFIABILIDADE"
                contras.append(
                    f"ROE próprio ({roe:.1f}%) é maior ou igual ao ROE mediano do setor ({roe_setor:.1f}%) - "
                    "o prêmio de P/L apontado acima pode refletir qualidade/rentabilidade real, não "
                    "sobrepreço; esta estimativa mecânica por P/L setorial nunca pondera por ROE, baixa "
                    "confiabilidade do rótulo de recomendação derivado dela."
                )
            else:
                vies = "DESCONTO RELATIVO COM ROE ABAIXO DO SETOR — BAIXA CONFIABILIDADE"
                contras.append(
                    f"ROE próprio ({roe:.1f}%) é menor ou igual ao ROE mediano do setor ({roe_setor:.1f}%) - "
                    "o desconto de P/L apontado acima pode refletir fundamento mais fraco (possível "
                    "value trap), não pechincha; esta estimativa mecânica por P/L setorial nunca pondera "
                    "por ROE, baixa confiabilidade do rótulo de recomendação derivado dela."
                )
    else:
        vies = "VALUATION INSUFICIENTE"
    if upside_research is not None:
        (pros if upside_research > 0 else contras if upside_research < 0 else pros).append(
            f"Mediana dos alvos publicados implica potencial de {upside_research:+.1f}%."
        )
    if minimo is not None and maximo is not None:
        fatos = [f"Faixa dos preços-alvo externos: R$ {minimo:.2f} a R$ {maximo:.2f}."]
    else:
        fatos = ["Faixa de preços-alvo externos indisponível."]
    if pl_suspeito:
        trecho_multiplos = (
            f"Preço atual {moeda} {preco:.2f}; P/L da fonte ({pl:.1f}x) descartado da comparação "
            "setorial por inconsistência com P/VP/ROE da própria ação (ver limitações). "
        )
    elif preco is not None and pl is not None and pl_setor is not None:
        trecho_multiplos = f"Preço atual {moeda} {preco:.2f}; P/L {pl:.1f}x versus mediana setorial {pl_setor:.1f}x. "
    else:
        trecho_multiplos = "Múltiplos insuficientes para comparação setorial. "
    tese = trecho_multiplos + " ".join(fatos)
    # Quando há premissas DCF completas, o cenário-base passa a ser o
    # preço-alvo principal. O múltiplo setorial permanece como referência
    # comparável, nunca misturado ao DCF.
    alvo_principal = alvo_dcf if alvo_dcf is not None else alvo_proprio
    upside_principal = upside_dcf if upside_dcf is not None else upside_proprio
    # Gap Ke-g estruturalmente alto (2026-12-08, ver docs/auditoria-pvp-
    # gordon-bancos-20261207.md): o motor automático de premissas (data/
    # coordenador_central/premissas_automaticas.py:montar_premissas_dcf)
    # usa Ke puro (CAPM com Rf à vista, hoje historicamente elevada) como
    # `wacc` e um crescimento perpétuo travado por teto macro bem mais
    # conservador como `g_terminal` - PRA QUALQUER setor, não só bancos/
    # seguradoras (que usam o motor P/VP Gordon, com o mesmo Ke/g, mas
    # nunca chegam a este `calcular_dcf` porque o contrato de chaves é
    # outro - ver `dcf.get("disponivel")` abaixo, que fica False pra
    # premissas de P/VP Gordon). Quando o gap Ke-g excede o limiar já
    # calibrado com dado real (valuation_setorial.LIMIAR_KE_GAP_G_PP), o
    # upside do DCF é matematicamente correto mas estruturalmente frágil
    # sob o juro real atual - NUNCA se recalcula preco_alvo/upside_pct
    # aqui (ver auditoria), só se impede que esse número vire um rótulo
    # COMPRA/VENDA de confiança plena.
    dcf_premissas = dcf.get("premissas") or {}
    aviso_ke_gap_dcf = (
        texto_aviso_ke_gap_alto(dcf_premissas.get("wacc"), dcf_premissas.get("g_terminal"))
        if dcf.get("disponivel") else None
    )
    dcf_gap_ke_g_alto = aviso_ke_gap_dcf is not None and alvo_dcf is not None
    if alvo_dcf is not None:
        cenarios_dcf = dcf.get("cenarios") or {}
        alvos_dcf = [
            _numero((cenarios_dcf.get(chave) or {}).get("preco_alvo"))
            for chave in ("pessimista", "base", "otimista")
        ]
        alvos_dcf = [valor for valor in alvos_dcf if valor is not None]
        if alvos_dcf:
            moeda_dcf = dcf.get("moeda") or "moeda da cotação"
            tese += (
                f" DCF de cinco anos: cenário-base {moeda_dcf} {alvo_dcf:.2f}; "
                f"faixa de cenários {moeda_dcf} {min(alvos_dcf):.2f} a {moeda_dcf} {max(alvos_dcf):.2f} por ação."
            )
        if dcf_gap_ke_g_alto:
            # Número inalterado (preco_alvo/upside_pct acima já vêm prontos
            # de calcular_dcf) - só o rótulo e a leitura mudam: o upside do
            # DCF não é tratado como sinal de valor intrínseco acima/abaixo
            # do preço quando Ke está estruturalmente muito acima do g
            # usado (ver aviso_ke_gap_dcf acima).
            vies = "POTENCIAL DO DCF COM BAIXA CONFIABILIDADE (GAP Ke-g ALTO)"
            contras.append(
                f"DCF no cenário-base indica upside de {upside_dcf:+.1f}%, mas " + aviso_ke_gap_dcf
            )
        elif upside_dcf >= 10:
            vies = "VALOR INTRÍNSECO ACIMA DO PREÇO"
            pros.append(f"DCF no cenário-base indica potencial de {upside_dcf:+.1f}%.")
        elif upside_dcf <= -10:
            vies = "VALOR INTRÍNSECO ABAIXO DO PREÇO"
            contras.append(f"DCF no cenário-base indica risco de queda de {upside_dcf:+.1f}%.")
        else:
            vies = "PRÓXIMO AO VALOR INTRÍNSECO"
            pros.append("Preço próximo ao valor intrínseco estimado no cenário-base.")
    recomendacao = ("COMPRA" if upside_principal is not None and upside_principal >= 10
                    else "VENDA" if upside_principal is not None and upside_principal <= -10
                    else "NEUTRO" if upside_principal is not None else "INSUFICIENTE")
    # Mesma salvaguarda: upside_principal É upside_dcf aqui (upside_dcf só
    # é None quando o DCF não ficou disponível, caso em que dcf_gap_ke_g_
    # alto também é False) - nunca deixa o upside estruturalmente frágil
    # virar COMPRA/VENDA de confiança plena; cai pra NEUTRO, igual a um
    # upside sem assimetria suficiente.
    if dcf_gap_ke_g_alto and recomendacao in ("COMPRA", "VENDA"):
        recomendacao = "NEUTRO"
    # Fix A (ver roe_contradiz_pl_setorial acima): quando o fallback por
    # P/L setorial é quem decide (alvo_dcf is None, logo upside_principal
    # É upside_proprio aqui) e o ROE contradiz a direção do P/L, a mesma
    # salvaguarda de dcf_gap_ke_g_alto se aplica - cai pra NEUTRO em vez
    # de COMPRA/VENDA de confiança plena. Nunca recalcula preco_alvo/
    # upside_pct.
    if roe_contradiz_pl_setorial and recomendacao in ("COMPRA", "VENDA"):
        recomendacao = "NEUTRO"
    # Chave aqui é `alvo_dcf is not None`, não `dcf.get("disponivel")`: o
    # guard de patrimônio negativo (ver calcular_dcf) pode deixar
    # `dcf["disponivel"]` True com o cenário-base especificamente
    # bloqueado (alvo_dcf None) - usar o flag errado faria este texto
    # alegar "DCF... como alvo principal" quando `alvo_principal` abaixo na
    # verdade já caiu pro fallback de P/L setorial.
    if alvo_dcf is not None:
        metodo = (
            "DCF de 5 anos + Gordon Growth; cenário-base como alvo principal. "
            "WACC, crescimento, FCF, dívida e ações vêm das premissas identificadas."
        )
    elif dcf_bloqueado_patrimonio_negativo:
        metodo = (
            "Preço atual × P/L mediano setorial ÷ P/L atual; DCF (cenário-base) bloqueado por patrimônio "
            "líquido negativo projetado (dívida líquida excede o valor da firma) - não é falta de premissas."
        )
    else:
        metodo = "Preço atual × P/L mediano setorial ÷ P/L atual; DCF não calculado por falta de premissas explícitas."
    return {
        "id": "valuation_comparables", "nome": "Valuation por Múltiplos e Research",
        "recomendacao": recomendacao,
        "especialidade": "DCF, múltiplos, comparáveis e preço-alvo",
        "moeda": moeda,
        "metodo": metodo,
        "vies": vies, "tese": tese,
        "pros": pros, "contras": contras,
        "preco_alvo": alvo_principal,
        # O rótulo descreve o método que produziu `preco_alvo` - e só
        # existe quando existe preço. A versão anterior escolhia entre
        # dois textos olhando APENAS `alvo_dcf`, então, quando nem o DCF
        # nem a estimativa por P/L setorial existiam (alvo_principal=None,
        # caso real de BBSE3: sem premissas de DCF e com o setor "Seguros"
        # abaixo do mínimo de pares), ainda assim afirmava "Estimativa
        # mecânica por P/L setorial..." - um método para um preço
        # inexistente. A PR #372 corrigira só a CÓPIA derivada disso em
        # consolidacao.py (`sinal_comite["metodo_preco_alvo_modelo"]`),
        # deixando a FONTE errada para qualquer consumidor que leia
        # `pareceres_analistas` direto (achado da revisão independente).
        "preco_alvo_rotulo": (
            "DCF: valor presente de 5 anos de FCF + valor terminal por Gordon Growth; ver cenários e premissas."
            if alvo_dcf is not None else
            (
                "Estimativa mecânica por P/L setorial; DCF (cenário-base) bloqueado por patrimônio líquido "
                "negativo projetado, não por falta de premissas - ver motivo em 'contras'. Não é alvo de research."
                if dcf_bloqueado_patrimonio_negativo else
                "Estimativa mecânica por P/L setorial; DCF indisponível até receber premissas completas. Não é alvo de research."
            )
            if alvo_proprio is not None else None
        ),
        "preco_alvo_pl_setorial": alvo_proprio,
        "upside_pl_setorial_pct": upside_proprio,
        "preco_atual": preco, "upside_pct": upside_principal,
        "dcf": dcf,
        "preco_alvo_consenso_research": mediana_research,
        "upside_consenso_research_pct": upside_research,
        "faixa_precos_alvo_research": {"minimo": minimo, "maximo": maximo},
        "n_casas_com_preco_alvo": dispersao.get("n_casas_com_preco_alvo"),
        # limitacoes (Fix B, 2026-12-08): texto explícito quando o `pl`
        # foi descartado deste fallback por inconsistência com P/VP/ROE -
        # lista vazia no caso comum (nunca fabrica limitação sem motivo
        # real). Mesma chave já usada por outro parecer (ver _parecer_*
        # acima) pra "limitacoes" declaradas por nota metodológica.
        "limitacoes": limitacoes,
    }


# ============================================================
# Macro Analyst (Fase F, docs/auditoria-valuation-autonomo-cenarios-
# 20261130.md) - dá ao Rf (curva prefixada ANBIMA) e ao IPCA (Focus/BC)
# já consumidos GOLEADOS dentro de premissas_automaticas.py um parecer
# formal com tese própria, citável e rastreável - em vez de só números
# escondidos dentro das premissas de CAPM/teto de crescimento. NUNCA cria
# um motor de previsão macro novo: reaproveita 100% os MESMOS números já
# calculados por premissas_automaticas.contexto_macro() (mesmas funções
# cacheadas _rf_5anos/_ipca_prospectivo/_g_teto_macro/_ke_capm já usadas
# por montar_premissas_dcf/montar_premissas_pvp_gordon). Decisão explícita
# da Fase F: "valor marginal sobre o que já existe é mais de
# transparência/apresentação do que de cálculo novo" - mesmo espírito do
# Bear Case (Fase D): reaproveita dado já calculado, não cria fonte nova.
#
# `recomendacao` nunca é COMPRA/VENDA/NEUTRO (a escala comparável de
# consolidacao.py:_RECOMENDACOES_COMPARAVEIS) - de propósito: este
# analista fala do CONTEXTO macro (custo de capital de mercado como um
# todo), não da empresa específica em análise; ele não tem - e nunca
# deveria ter - uma opinião de compra/venda sobre o ticker. Contá-lo na
# divergência compararia maçãs com laranjas, mesmo risco já documentado
# pra model_builder ("MODELADO")/valuation_reviewer ("APROVADO"/"COM
# RESSALVAS")/bear_case ("CASO CONTRÁRIO MONTADO"). Ver IDS_ANALISTAS_
# COMITE acima pro motivo de NÃO estar em registro.py:REGISTRO (motivo
# diferente do Bear Case: aqui é sobre não contaminar `_confianca` com
# dado ticker-invariante, não sobre ordem de execução). Coberto por teste
# de regressão em tests/test_coordenador_central_consolidacao.py.
# ============================================================

def _parecer_macro(fundamentos: dict, ticker: str = None) -> dict:
    """Monta o parecer do Macro Analyst a partir do contexto macro cru
    (`premissas_automaticas.contexto_macro`) - Rf à vista (vértice de 5
    anos da curva prefixada ANBIMA, só contexto desde 2026-12-09), Rf
    NORMALIZADA (a que de fato alimenta o Ke automático - ver docstring
    de premissas_automaticas.py item 1 e config.py:TAXA_REAL_NEUTRA_BCB),
    IPCA prospectivo (Focus/BC) e o teto de crescimento perpétuo derivado
    deles. `beta` do ticker em análise (quando disponível) só
    contextualiza o Ke resultante PARA ESTA empresa, com a MESMA fórmula/
    constante já usada pelo CAPM automático - nunca um cálculo novo."""
    beta = _numero(fundamentos.get("beta"))
    contexto = premissas_automaticas.contexto_macro(beta=beta)
    rf = contexto.get("rf") or {}
    rf_normalizada = contexto.get("rf_normalizada") or {}
    ipca = contexto.get("ipca") or {}
    rf_valor = rf.get("valor")
    rf_normalizada_valor = rf_normalizada.get("valor")
    ipca_valor = ipca.get("valor")
    erp = contexto.get("erp")
    teto = contexto.get("teto_crescimento_perpetuo")
    ke_ticker = contexto.get("ke_ticker")
    beta_ticker = contexto.get("beta_ticker")

    metodo = (
        "Lê a curva prefixada ANBIMA (vértice de 5 anos, só contexto) e a expectativa Focus/BC de IPCA "
        "já usadas pelas premissas automáticas de CAPM (data/coordenador_central/premissas_automaticas.py); "
        "o Ke automático usa a Rf NORMALIZADA (IPCA Focus + taxa de juros real neutra do Banco Central, "
        "ver config.py:TAXA_REAL_NEUTRA_BCB), não a curva ANBIMA à vista. Nunca projeta cenário macro "
        "próprio nem recalcula com fonte diferente."
    )
    rotulo_sem_preco = "Não calcula preço-alvo; fala de contexto macro (custo de capital de mercado), não da empresa."

    if rf_valor is None and ipca_valor is None:
        motivo = rf.get("motivo") or ipca.get("motivo") or (
            "Curva de juros prefixada (ANBIMA) e expectativa Focus de IPCA indisponíveis nesta checagem."
        )
        return {
            "id": "macro_analyst", "nome": "Macro Analyst",
            "recomendacao": "INSUFICIENTE",
            "especialidade": "Curva de juros (Rf) e expectativa de inflação (IPCA) - contexto macro do custo de capital",
            "metodo": metodo,
            "vies": "SEM BASE SUFICIENTE",
            "tese": motivo,
            "pros": [], "contras": [],
            "preco_alvo": None, "preco_alvo_rotulo": rotulo_sem_preco,
            "indicadores": {},
            "fontes": [],
        }

    partes = []
    if rf_valor is not None:
        partes.append(
            f"A curva prefixada ANBIMA precifica hoje uma taxa livre de risco (Rf) à vista de {rf_valor:.2%} a.a. "
            f"no vértice de {rf.get('vertice_dias_uteis')} dias úteis ({rf.get('data_referencia')}) - "
            "isso é o ciclo de juros ATUAL do Brasil, mas NÃO é a taxa usada no Ke automático deste "
            "Comitê (ver abaixo), porque tratar o patamar cíclico de hoje como válido pra sempre "
            "distorceria qualquer modelo de perpetuidade."
        )
    else:
        partes.append(f"Rf à vista (ANBIMA) indisponível nesta checagem: {rf.get('motivo')}")
    if ipca_valor is not None:
        partes.append(
            f"A expectativa Focus/BC de IPCA para {ipca.get('ano_referencia')} é de {ipca_valor:.2%}."
        )
    else:
        partes.append(f"IPCA prospectivo indisponível nesta checagem: {ipca.get('motivo')}")
    if teto is not None:
        partes.append(
            f"Compondo IPCA esperado com um crescimento real conservador de {config.CRESCIMENTO_REAL_TETO_PADRAO:.1%}, "
            f"o teto de crescimento perpétuo real que trava qualquer DCF deste Comitê hoje é {teto:.2%} a.a. - "
            "nenhum modelo deste Comitê projeta perpetuidade acima disso."
        )
    if rf_normalizada_valor is not None:
        partes.append(
            f"Para não tratar o ciclo de juros atual como permanente, o Ke automático deste Comitê desconta "
            f"com uma Rf NORMALIZADA de {rf_normalizada_valor:.2%} a.a. — IPCA Focus esperado composto com a "
            f"taxa de juros real neutra de {config.TAXA_REAL_NEUTRA_BCB:.2%} a.a. que o próprio "
            f"{config.TAXA_REAL_NEUTRA_BCB_FONTE} usa ({config.TAXA_REAL_NEUTRA_BCB_DATA_BASE}) - "
            "esta é a Rf que de fato entra no CAPM, não a curva ANBIMA à vista citada acima."
        )
    if rf_normalizada_valor is not None and erp is not None:
        partes.append(
            f"Com o ERP Brasil fixo em {erp:.2%} ({config.ERP_BRASIL_FONTE}), uma empresa de beta 1,0 teria hoje "
            f"um custo de capital próprio (Ke) de {(rf_normalizada_valor + erp):.2%} pelo CAPM."
        )
    if ke_ticker is not None and beta_ticker is not None:
        rotulo_ticker = ticker if ticker else "este ticker"
        partes.append(
            f"Para {rotulo_ticker} especificamente (beta de {beta_ticker:.2f}), isso implica um Ke "
            f"automático de {ke_ticker:.2%} - o MESMO número usado pelo Model Builder quando o DCF/P-VP automático "
            "roda para este ticker, nunca recalculado aqui com uma fórmula diferente."
        )

    # "indicadores" fica vazio de propósito (igual ao branch INSUFICIENTE
    # acima) - achado real de revisão independente (PR #382): este campo
    # só é lido por ui/coordenador_tab.py:_render_indicadores_financeiros,
    # que conhece apenas as 8 chaves fixas de _ROTULOS_INDICADORES (ROE,
    # margem líquida, dívida líquida/EBITDA, FCF, P/L, P/L setorial, ROIC,
    # receita YoY - todas específicas de uma EMPRESA). Rf/IPCA/ERP/teto/Ke
    # são indicadores de MERCADO, chaves diferentes (rf_5anos_pct,
    # ipca_focus_pct, erp_pct, teto_crescimento_perpetuo_pct, beta_ticker,
    # ke_ticker_pct) que _ROTULOS_INDICADORES não reconhece - populá-las
    # aqui fazia a tabela renderizar as 8 linhas fixas todas como "—"
    # exatamente quando HÁ dado real disponível (visualmente enganoso).
    # Esses números já aparecem em prosa na tese acima; a tese do Macro
    # Analyst é 100% textual, não precisa de uma segunda tabela estruturada
    # que hoje não sabe exibi-los corretamente.
    return {
        "id": "macro_analyst", "nome": "Macro Analyst",
        "recomendacao": "CONTEXTO MACRO",
        "especialidade": "Curva de juros (Rf) e expectativa de inflação (IPCA) - contexto macro do custo de capital",
        "metodo": metodo,
        "vies": "CONTEXTO MACRO",
        "tese": " ".join(partes),
        "pros": [], "contras": [],
        "preco_alvo": None, "preco_alvo_rotulo": rotulo_sem_preco,
        "indicadores": {},
        "fontes": ["Curva prefixada ANBIMA (contexto)", "Focus/Banco Central (IPCA)",
                   "Banco Central do Brasil — Relatório de Política Monetária (taxa de juros real neutra)"],
    }


# ============================================================
# Bear Case Analyst (Fase D, docs/auditoria-valuation-autonomo-
# cenarios-20261130.md) - especialista adversarial: papel declarado é
# montar o caso contrário MAIS FORTE contra a recomendação vencedora do
# Comitê. NUNCA recalcula preço nem inventa indicador - só reaproveita
# o que os demais analistas desta mesma rodada já calcularam (contras
# publicados + cenário pessimista do Model Builder). 100% determinístico,
# zero chamada de IA nesta versão (ponto de partida explícito da Fase D;
# uma versão com IA real opt-in, seguindo o padrão de sintese_ia.py mas
# com um prompt que EXPLICITAMENTE pede pra argumentar contra, é escopo
# futuro, não desta PR).
# ============================================================

def _coletar_pontos_contrarios(analistas: list) -> list:
    """Reaproveita os pontos CONTRÁRIOS que cada analista já publicou em
    `contras` (nunca recalcula indicador nenhum) - 1 entrada por
    analista+ponto, com atribuição nominal explícita, pra o Bear Case
    poder citar a origem exata de cada ponto que usa contra a tese.
    model_builder nunca tem `contras` no próprio dict (ver docstring de
    ui/coordenador_tab.py:_render_parecer_analista) - `.get` com default
    vazio cobre isso sem tratamento especial."""
    coletados = []
    for analista in analistas:
        id_ = analista.get("id")
        for ponto in analista.get("contras") or []:
            texto = str(ponto).strip()
            if texto:
                coletados.append({"especialista": id_, "ponto": texto})
    return coletados


def _parecer_bear_case(analistas: list, modelo: dict, preco_atual, moeda_padrao: str) -> dict:
    """Monta o parecer do Bear Case Analyst a partir de:
    1. Os pontos contrários já levantados por market_researcher/
       earnings_reviewer/valuation_comparables/valuation_reviewer nesta
       MESMA rodada (ver _coletar_pontos_contrarios) - dado real já
       calculado, nunca uma leitura nova.
    2. O cenário PESSIMISTA do Model Builder (DCF de FCFF ou P/VP
       Gordon, qualquer que tenha rodado) - preço-alvo e upside já
       calculados por modelagem.py, citados aqui só como "o que precisa
       ser verdade para o bear case vencer" (nunca recalculados).

    `recomendacao` nunca é COMPRA/VENDA/NEUTRO (a escala comparável de
    consolidacao.py:_RECOMENDACOES_COMPARAVEIS) - de propósito: este
    analista é desenhado pra divergir sempre (é o papel dele), então
    contá-lo em _divergencia_entre_analistas_comite contaminaria a
    divergência (e, por tabela, _confianca) por DESENHO, não por achado
    real. Mesma convenção que já isola model_builder ("MODELADO") e
    valuation_reviewer ("APROVADO"/"COM RESSALVAS") dessa checagem -
    coberto por teste de regressão em
    tests/test_coordenador_central_consolidacao.py."""
    contrarios = _coletar_pontos_contrarios(analistas)
    cenarios_modelo = modelo.get("cenarios") or {}
    pessimista = cenarios_modelo.get("pessimista") or {}
    preco_pessimista = _numero(pessimista.get("preco_alvo"))
    upside_pessimista = _numero(pessimista.get("upside_pct"))
    moeda_modelo = modelo.get("moeda") or moeda_padrao or "R$"

    cenario_pessimista_ref = None
    if preco_pessimista is not None:
        cenario_pessimista_ref = {
            "preco_alvo": preco_pessimista, "upside_pct": upside_pessimista,
            "metodo_valuation": modelo.get("metodo_valuation"), "moeda": moeda_modelo,
        }

    metodo = (
        "Reaproveita só pontos contrários e o cenário pessimista já calculados pelos demais especialistas "
        "desta análise - nunca recalcula preço-alvo nem cria indicador novo. Determinístico, zero IA nesta versão."
    )
    rotulo_sem_preco = "Não calcula preço-alvo; usa só números já calculados pelos demais especialistas."

    if not contrarios and cenario_pessimista_ref is None:
        return {
            "id": "bear_case", "nome": "Bear Case Analyst",
            "recomendacao": "INSUFICIENTE",
            "especialidade": "Caso contrário (adversarial) à recomendação vencedora do Comitê",
            "metodo": metodo,
            "vies": "SEM BASE PARA CASO CONTRÁRIO",
            "tese": ("Nenhum ponto contrário e nenhum cenário pessimista foi calculado pelos demais "
                     "especialistas nesta rodada - não há base para montar um caso contrário sem recalcular "
                     "nada, e este analista nunca recalcula."),
            "pros": [], "contras": [],
            "preco_alvo": None, "preco_alvo_rotulo": rotulo_sem_preco,
            "preco_atual": preco_atual,
            "cenario_pessimista_referencia": None,
            "fontes": [],
        }

    pontos_texto = [f"{c['especialista']}: {c['ponto']}" for c in contrarios]
    partes_tese = [
        "Caso contrário (bear case) montado exclusivamente com dado e cenário já calculados pelos demais "
        "especialistas desta análise - este parecer nunca recalcula preço-alvo nem cria indicador novo."
    ]
    if pontos_texto:
        resto = len(pontos_texto) - 5
        partes_tese.append(
            f"{len(pontos_texto)} ponto(s) contrário(s) já levantado(s) pelo Comitê pesam contra a tese: "
            + "; ".join(pontos_texto[:5])
            + (f" (+{resto} outro(s))." if resto > 0 else ".")
        )
    if cenario_pessimista_ref is not None:
        partes_tese.append(
            f"No cenário pessimista do modelo, o preço justo cairia para {moeda_modelo} {preco_pessimista:.2f}"
            + (f" (upside de {upside_pessimista:+.1f}%)" if upside_pessimista is not None else "")
            + " - já calculado pelo Model Builder, nunca recalculado aqui."
        )
    partes_tese.append(
        "Para o bear case vencer, os pontos acima precisam se confirmar e/ou o cenário pessimista do modelo "
        "precisar se concretizar; este parecer não estima a probabilidade disso, só reúne o que já pesa contra."
    )

    fontes = sorted({c["especialista"] for c in contrarios if c.get("especialista")})
    if cenario_pessimista_ref is not None and "model_builder" not in fontes:
        fontes.append("model_builder")

    return {
        "id": "bear_case", "nome": "Bear Case Analyst",
        "recomendacao": "CASO CONTRÁRIO MONTADO",
        "especialidade": "Caso contrário (adversarial) à recomendação vencedora do Comitê",
        "metodo": metodo,
        "vies": "ADVERSARIAL POR DESENHO",
        "tese": " ".join(partes_tese),
        "pros": [], "contras": pontos_texto,
        "preco_alvo": None, "preco_alvo_rotulo": rotulo_sem_preco,
        "preco_atual": preco_atual,
        "cenario_pessimista_referencia": cenario_pessimista_ref,
        "fontes": fontes,
    }


def _pareceres_research(comparador, memoria, preco_atual):
    por_casa = {}
    for pub in memoria.get("resultados") or []:
        casa = pub.get("casa")
        if casa and casa not in por_casa:
            por_casa[casa] = pub

    saida = []
    linhas = comparador.get("tabela_comparativa") or []
    casas_vistas = set()
    for linha in linhas:
        casa = linha.get("casa")
        if not casa or "GENIAL" in str(casa).upper() or "XP" in str(casa).upper():
            continue
        casas_vistas.add(casa)
        pub = por_casa.get(casa) or {}
        alvo = _numero(linha.get("preco_alvo"))
        if alvo is None:
            alvo = _numero(pub.get("preco_alvo"))
        upside = ((alvo / preco_atual) - 1) * 100 if alvo is not None and preco_atual is not None and preco_atual > 0 else None
        categoria = str(linha.get("recomendacao_categoria") or "").upper()
        recomendacao = {
            "OTIMISTA": "COMPRA", "NEUTRO": "NEUTRO", "CAUTELOSO": "VENDA",
        }.get(categoria, linha.get("recomendacao_original") or pub.get("recomendacao") or "SEM RECOMENDAÇÃO")
        premissas = pub.get("premissas") or []
        riscos = pub.get("riscos") or []
        projecoes = pub.get("projecoes") or {
            "receita": linha.get("projecao_receita"),
            "margem_ebitda": linha.get("projecao_ebitda_margem"),
            "lucro": linha.get("projecao_lucro"),
        }
        saida.append({
            "casa": casa, "recomendacao": recomendacao,
            "preco_alvo": alvo, "upside_pct": upside,
            "data_publicacao": linha.get("data_publicacao") or pub.get("data_publicacao"),
            "titulo": linha.get("titulo") or pub.get("titulo"),
            "link": linha.get("link") or pub.get("link"),
            "tese": premissas,
            "pros": [], "contras": riscos,
            "projecoes": projecoes,
        })

    # A memória permanente pode ter uma casa que ainda não apareceu na
    # tabela resumida do comparador; preserva a publicação com atribuição.
    for casa, pub in por_casa.items():
        if casa in casas_vistas or not casa or "GENIAL" in str(casa).upper() or "XP" in str(casa).upper():
            continue
        alvo = _numero(pub.get("preco_alvo"))
        upside = ((alvo / preco_atual) - 1) * 100 if alvo is not None and preco_atual is not None and preco_atual > 0 else None
        saida.append({
            "casa": casa, "recomendacao": pub.get("recomendacao") or "SEM RECOMENDAÇÃO",
            "preco_alvo": alvo, "upside_pct": upside,
            "data_publicacao": pub.get("data_publicacao"), "titulo": pub.get("titulo"),
            "link": pub.get("link"), "tese": pub.get("premissas") or [],
            "pros": [], "contras": pub.get("riscos") or [],
            "projecoes": pub.get("projecoes") or {},
        })
    return saida


def montar_pareceres(resultados, ticker=None):
    """Monta pareceres independentes e um resumo de preço-alvo, sem
    fabricar target quando nenhuma fonte publicou valor numérico."""
    resultados = resultados or {}
    analise = (resultados.get("analise_ticker") or {}).get("dados") or {}
    earnings = (resultados.get("resultados_corporativos") or {}).get("dados") or {}
    comparador = (resultados.get("comparador") or {}).get("dados") or {}
    fundamentos = analise.get("fundamentos") or {}
    preco = _numero(fundamentos.get("preco"))

    memoria = (resultados.get("memoria_research") or {}).get("dados") or {}
    research = _pareceres_research(comparador, memoria, preco)
    analistas = [
        _parecer_market(analise),
        _parecer_earnings(earnings),
        _parecer_valuation(analise, comparador, research),
        # Macro Analyst (Fase F) - depende só de Rf/IPCA já disponíveis
        # ANTES de qualquer outro especialista rodar (ver docstring de
        # _parecer_macro); roda aqui, não precisa esperar model_builder.
        _parecer_macro(fundamentos, ticker),
    ]
    modelo = (resultados.get("model_builder") or {}).get("dados") or {}
    revisao = (resultados.get("valuation_reviewer") or {}).get("dados") or {}
    cenarios = modelo.get("cenarios") or {}
    cenario_base_modelo = cenarios.get("base") or {}
    alvo_base = _numero(cenario_base_modelo.get("preco_alvo"))
    analistas.append({
        "id": "model_builder", "nome": "Model Builder",
        "especialidade": "Projeção financeira e valuation em três cenários",
        "recomendacao": "MODELADO" if modelo.get("disponivel") else "INSUFICIENTE",
        "vies": "MODELO DISPONÍVEL" if modelo.get("disponivel") else "SEM PREMISSAS SUFICIENTES",
        "tese": modelo.get("motivo") or modelo.get("metodo") or "Modelo de valuation indisponível.",
        # Mesma regra do parecer de valuation acima: rótulo de método só
        # existe junto do preço que ele descreve (revisão da PR #372).
        "preco_alvo": alvo_base,
        "preco_alvo_rotulo": (
            "Preço-alvo do cenário-base calculado pelo Model Builder." if alvo_base is not None else None
        ),
        # metodo_valuation (2026-11-29, premissas automáticas): DCF_FCFF ou
        # PVP_GORDON (ver data/coordenador_central/valuation_setorial.py) -
        # a UI (ui/coordenador_tab.py) usa este campo pra escolher o layout
        # certo (FCF/WACC do DCF x ROE/Ke/VPA do P/VP Gordon), sem adivinhar
        # pelo formato das premissas.
        "metodo_valuation": modelo.get("metodo_valuation"),
        "cenarios": cenarios, "premissas": modelo.get("premissas") or {},
        "sensibilidade": modelo.get("sensibilidade"),
        # Valor esperado ponderado por cenário (Fase B, heurística fixa
        # 25/50/25 de config.PROBABILIDADES_CENARIOS_DCF - ver
        # modelagem.py:_valor_esperado_ponderado). None quando `cenarios`
        # não tiver os 3 preços-alvo (ex.: DCF bloqueado).
        "valor_esperado": modelo.get("valor_esperado"),
        "moeda": modelo.get("moeda"), "data_base": modelo.get("data_base"),
        "campos_faltantes": modelo.get("campos_faltantes") or [],
        "fontes": [modelo.get("fonte_premissas")] if modelo.get("fonte_premissas") else [],
    })
    # Revisão independente: reaproveita os MESMOS cenários/premissas do DCF
    # do Model Builder (é o que está sendo auditado - nunca um 2o cálculo
    # com premissas próprias) e expõe os achados/limitações reais da
    # auditoria (revisar_valuation, data/coordenador_central/modelagem.py)
    # como pontos favoráveis/contrários do parecer - antes (achado real,
    # auditoria 2026-11-11) esses achados existiam no pipeline mas eram
    # descartados: _render_parecer_valuation_reviewer sempre lia
    # analista["dcf"], uma chave que esta função nunca preenchia, então a
    # aba sempre mostrava "DCF indisponível" mesmo quando o Model Builder
    # tinha um DCF completo e a revisão tinha achados reais de qualidade.
    revisao_disponivel = bool(revisao.get("disponivel")) and bool(modelo.get("disponivel"))
    achados = revisao.get("achados") or []
    limitacoes = revisao.get("limitacoes") or []
    aprovado = bool(revisao.get("aprovado"))
    upside_base_modelo = _numero(cenario_base_modelo.get("upside_pct"))
    if revisao_disponivel:
        tese_revisor = (
            "Revisão concluída: nenhuma inconsistência encontrada nos cenários do Model Builder."
            if aprovado else
            f"Revisão concluída com {len(achados)} achado(s) de auditoria - ver pontos contrários."
        )
    else:
        tese_revisor = revisao.get("motivo") or "Revisão indisponível."
    analistas.append({
        "id": "valuation_reviewer", "nome": "Valuation Reviewer",
        "especialidade": "Revisão independente de cenários, premissas e sensibilidade",
        "metodo": "Reexecuta a auditoria sobre o valuation já calculado pelo Model Builder: confere a ordem "
                  "pessimista ≤ base ≤ otimista, a rastreabilidade das premissas (fonte/data-base) e, pro DCF "
                  "de FCFF, a disponibilidade da matriz de sensibilidade - nunca recalcula com premissas próprias.",
        "recomendacao": "APROVADO" if revisao_disponivel and aprovado else "COM RESSALVAS" if revisao_disponivel else "INSUFICIENTE",
        "vies": "APROVADO" if revisao_disponivel and aprovado else "REVISÃO COM RESSALVAS" if revisao_disponivel else "REVISÃO INDISPONÍVEL",
        "tese": tese_revisor,
        "metodo_valuation": modelo.get("metodo_valuation"),
        "pros": ["Nenhuma inconsistência encontrada na revisão independente."] if revisao_disponivel and not achados else [],
        "contras": [f"{a.get('tipo')}: {a.get('descricao')}" for a in achados if isinstance(a, dict)],
        "preco_alvo": alvo_base,
        "preco_alvo_rotulo": (
            "Mesmo preço-alvo do cenário-base do Model Builder, sob revisão independente - não é um novo cálculo."
            if alvo_base is not None else None
        ),
        "preco_atual": preco, "upside_pct": upside_base_modelo,
        "moeda": modelo.get("moeda"),
        "achados": achados, "limitacoes": limitacoes,
        # "dcf" (nome legado, mantido - lido por
        # ui/coordenador_tab.py:_render_parecer_valuation_reviewer): guarda
        # o valuation do Model Builder sob revisão, seja DCF de FCFF ou
        # P/VP Gordon (ver metodo_valuation dentro dele).
        "dcf": (
            {
                "disponivel": True,
                "moeda": modelo.get("moeda"),
                "metodo_valuation": modelo.get("metodo_valuation"),
                "fonte_premissas": modelo.get("fonte_premissas"),
                "data_base": modelo.get("data_base"),
                "cenarios": cenarios,
                "premissas": modelo.get("premissas") or {},
            } if revisao_disponivel else {
                "disponivel": False,
                "campos_faltantes": modelo.get("campos_faltantes") or [],
                "motivo": revisao.get("motivo") or modelo.get("motivo") or "Valuation do Model Builder indisponível para revisão.",
            }
        ),
    })
    # Bear Case roda por último, DEPOIS de todos os demais analistas já
    # estarem na lista - ele só reaproveita o que eles já publicaram
    # (ver docstring de _parecer_bear_case), nunca os antecede.
    analistas.append(_parecer_bear_case(analistas, modelo, preco, fundamentos.get("moeda") or "R$"))
    alvos = [_numero(item.get("preco_alvo")) for item in research]
    alvos = [x for x in alvos if x is not None and x > 0]
    mediana = median(alvos) if len(alvos) >= 2 else None
    minimo = min(alvos) if alvos else None
    maximo = max(alvos) if alvos else None
    return {
        "ticker": ticker,
        "analistas": analistas,
        "casas_research": research,
        "preco_alvo_consenso": {
            "mediana": mediana,
            "minimo": minimo,
            "maximo": maximo,
            "n_casas": len(alvos),
            "preco_atual": preco,
            "upside_pct": (((mediana / preco) - 1) * 100
                           if mediana is not None and preco is not None and preco > 0 else None),
            "rotulo": "Consenso de preços-alvo publicados; não é estimativa proprietária.",
        },
    }


def montar_sinal_comite(resultados):
    analise = (resultados.get("analise_ticker") or {}).get("dados") or {}
    return calcular_sinal_comite(analise)

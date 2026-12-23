# -*- coding: utf-8 -*-
"""DCF enxuto e auditável para o Model Builder.

O motor não escolhe WACC, crescimento ou premissas por conta própria.
Só calcula quando recebe premissas explícitas e rastreáveis do pipeline.
"""
from __future__ import annotations

from math import isfinite

from data.coordenador_central.premissas_automaticas import TIPO_BLOQUEIO_REJEICAO_MODELO


CENARIOS = {
    "otimista": "OTIMISTA",
    "base": "BASE",
    "pessimista": "PESSIMISTA",
}


def _num(valor):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    valor = float(valor)
    return valor if isfinite(valor) else None


def calcular_dcf(premissas: dict | None, preco_atual=None) -> dict:
    """Calcula valor justo por ação em 3 cenários.

    Contrato de entrada (valores na moeda do ativo, percentuais em decimal):
      fcf_base: FCF anual TTM reportado pela fonte (não anualizar novamente)
      crescimento_fcf_{otimista,base,pessimista}: crescimento anual
      wacc: custo médio ponderado de capital
      g_terminal: crescimento perpétuo
      divida_liquida: dívida líquida (caixa líquido pode ser negativo)
      acoes: ações implícitas (valor de mercado / cotação)
      fonte_premissas: fonte/documento que suporta as premissas
      data_base: data de referência dos dados

    Projeção explícita de 5 anos; Gordon Growth no valor terminal.
    """
    p = premissas if isinstance(premissas, dict) else {}
    if p.get("motivo_bloqueio"):
        return {
            "disponivel": False, "metodo": "DCF de 5 anos + Gordon Growth",
            "motivo": str(p["motivo_bloqueio"]), "campos_faltantes": [],
            "fonte_premissas": p.get("fonte_premissas"),
            "data_base": p.get("data_base"), "cenarios": {},
        }
    obrigatorias = (
        "fcf_base", "wacc", "g_terminal", "divida_liquida", "acoes",
        "crescimento_fcf_otimista", "crescimento_fcf_base",
        "crescimento_fcf_pessimista",
    )
    valores = {chave: _num(p.get(chave)) for chave in obrigatorias}
    faltantes = [chave for chave, valor in valores.items() if valor is None]
    fonte = p.get("fonte_premissas")
    data_base = p.get("data_base")
    if faltantes:
        return {
            "disponivel": False, "metodo": "DCF de 5 anos + Gordon Growth",
            "motivo": "Premissas insuficientes; nenhuma estimativa foi inventada.",
            "campos_faltantes": faltantes, "fonte_premissas": fonte,
            "data_base": data_base, "cenarios": {},
        }

    fcf = valores["fcf_base"]
    wacc = valores["wacc"]
    g = valores["g_terminal"]
    divida = valores["divida_liquida"]
    acoes = valores["acoes"]
    if fcf <= 0 or acoes <= 0:
        motivo = "FCF normalizado e número de ações precisam ser positivos."
    elif wacc <= 0 or g < 0 or wacc <= g:
        motivo = "WACC precisa ser positivo e maior que o crescimento perpétuo."
    elif any(valores[f"crescimento_fcf_{c}"] <= -1 for c in CENARIOS):
        motivo = "Crescimento anual do FCF precisa ser maior que -100%."
    else:
        motivo = None
    if motivo:
        return {
            "disponivel": False, "metodo": "DCF de 5 anos + Gordon Growth",
            "motivo": motivo, "campos_faltantes": [],
            "fonte_premissas": fonte, "data_base": data_base, "cenarios": {},
        }

    cenarios = {}
    for chave, rotulo in CENARIOS.items():
        crescimento = valores[f"crescimento_fcf_{chave}"]
        pv_fluxos = 0.0
        fcf_projetado = fcf
        projecao = []
        for ano in range(1, 6):
            fcf_projetado *= 1 + crescimento
            valor_presente = fcf_projetado / ((1 + wacc) ** ano)
            pv_fluxos += valor_presente
            projecao.append({
                "ano": ano, "fcf_projetado": fcf_projetado,
                "valor_presente": valor_presente,
            })
        fcf_terminal = fcf_projetado * (1 + g)
        valor_terminal = fcf_terminal / (wacc - g)
        vp_terminal = valor_terminal / ((1 + wacc) ** 5)
        valor_empresa = pv_fluxos + vp_terminal
        valor_patrimonio = valor_empresa - divida

        campos_comuns = {
            "rotulo": rotulo, "crescimento_fcf": crescimento,
            "wacc": wacc, "g_terminal": g,
            "valor_presente_fluxos": pv_fluxos,
            "valor_terminal": valor_terminal,
            "valor_presente_terminal": vp_terminal,
            "valor_empresa": valor_empresa,
            "divida_liquida": divida,
            "valor_patrimonio": valor_patrimonio,
            "acoes": acoes, "projecao": projecao,
        }
        if valor_patrimonio <= 0:
            # Guard de patrimônio negativo (mesmo racional do RAIL3 em
            # dcf_operacional.py:calcular_dcf_operacional - responsabilidade
            # limitada dos acionistas nunca permite valor de patrimônio
            # negativo; um DCF que chega lá está reportando um artefato de
            # modelo, não um preço). Replicado aqui POR CENÁRIO (não uma vez
            # só, como no motor operacional) porque calcular_dcf produz três
            # cenários independentes (otimista/base/pessimista) - cada um
            # com sua própria dívida líquida subtraída do mesmo valor da
            # firma, então cada um pode cruzar pra patrimônio negativo em
            # pontos diferentes (tipicamente o pessimista primeiro).
            motivo = (
                f"DCF ({rotulo.lower()}) projeta valor da firma de R$ {valor_empresa:,.2f} — menor que a "
                f"dívida líquida informada (R$ {divida:,.2f}). Resultaria em valor de patrimônio negativo "
                f"(R$ {valor_patrimonio:,.2f}), que não existe economicamente (responsabilidade limitada "
                "dos acionistas). Preço-alvo não calculado neste cenário em vez de apresentar um valor "
                "estruturalmente negativo sem significado econômico."
            )
            cenarios[chave] = {
                **campos_comuns, "disponivel": False, "motivo": motivo,
                "tipo_bloqueio": TIPO_BLOQUEIO_REJEICAO_MODELO,
                "preco_alvo": None, "upside_pct": None,
            }
            continue
        valor_por_acao = valor_patrimonio / acoes
        upside = (
            (valor_por_acao / float(preco_atual) - 1) * 100
            if _num(preco_atual) is not None and float(preco_atual) > 0 else None
        )
        cenarios[chave] = {
            **campos_comuns, "disponivel": True, "motivo": None, "tipo_bloqueio": None,
            "preco_alvo": valor_por_acao, "upside_pct": upside,
        }

    return {
        "disponivel": True, "metodo": "DCF de 5 anos + Gordon Growth",
        "moeda": p.get("moeda") or "moeda da cotação", "unidade_fcf": "mesma unidade monetária do valor de mercado e do FCF",
        "fonte_premissas": fonte, "data_base": data_base,
        "premissas": {
            **valores,
            "origem_divida_liquida": p.get("origem_divida_liquida"),
            "fonte_divida_liquida": p.get("fonte_divida_liquida"),
        },
        "cenarios": cenarios,
        "observacao": "DCF sensível às premissas; confira WACC, crescimento, dívida líquida e ações antes de usar.",
    }


def calcular_sensibilidade_dcf(
    premissas: dict | None,
    preco_atual=None,
    passos_wacc=(-0.02, -0.01, 0.0, 0.01, 0.02),
    passos_crescimento=(-0.02, -0.01, 0.0, 0.01, 0.02),
) -> dict:
    """Matriz 5x5 do preço-alvo-base sob variações de WACC e crescimento.

    As variações são pontos percentuais em decimal (ex.: 0.01 = 1 p.p.).
    Mantém FCF, dívida, ações e crescimento terminal constantes. Não
    substitui premissas nem altera o DCF principal.
    """
    if not isinstance(premissas, dict):
        return {"disponivel": False, "motivo": "Premissas DCF ausentes.", "linhas": []}
    original = calcular_dcf(premissas, preco_atual=preco_atual)
    if not original.get("disponivel"):
        return {"disponivel": False, "motivo": original.get("motivo"), "linhas": []}

    wacc_base = _num(premissas.get("wacc"))
    crescimento_base = _num(premissas.get("crescimento_fcf_base"))
    if wacc_base is None or crescimento_base is None:
        return {"disponivel": False, "motivo": "WACC ou crescimento-base ausente.", "linhas": []}

    linhas = []
    for delta_wacc in passos_wacc:
        wacc = wacc_base + float(delta_wacc)
        celulas = []
        for delta_crescimento in passos_crescimento:
            crescimento = crescimento_base + float(delta_crescimento)
            variacao = dict(premissas)
            variacao["wacc"] = wacc
            variacao["crescimento_fcf_base"] = crescimento
            calculo = calcular_dcf(variacao, preco_atual=preco_atual)
            base_cenario = ((calculo.get("cenarios") or {}).get("base") or {})
            # Disponibilidade da CÉLULA depende de dois guards independentes:
            # o de `calcular_dcf` como um todo (premissas insuficientes) e o
            # de patrimônio negativo do próprio cenário "base" nesta variação
            # específica de WACC/crescimento (ver guard em `calcular_dcf`
            # acima) - sem o segundo, uma célula bloqueada reportaria
            # `disponivel=True` com `preco_alvo=None`, que os consumidores
            # (Excel, Visão 360) tratam como ausência silenciosa de dado, não
            # como o resultado explícito que o guard pretende comunicar.
            disponivel_celula = bool(calculo.get("disponivel")) and bool(base_cenario.get("disponivel", True))
            celulas.append({
                "delta_crescimento": float(delta_crescimento),
                "crescimento_fcf": crescimento,
                "preco_alvo": base_cenario.get("preco_alvo"),
                "upside_pct": base_cenario.get("upside_pct"),
                "disponivel": disponivel_celula,
                "motivo": calculo.get("motivo") or (None if disponivel_celula else base_cenario.get("motivo")),
            })
        linhas.append({
            "delta_wacc": float(delta_wacc),
            "wacc": wacc,
            "celulas": celulas,
        })
    return {
        "disponivel": True,
        "metodo": "Sensibilidade do cenário-base",
        "linhas": linhas,
        "passos_crescimento": [float(x) for x in passos_crescimento],
        "passos_wacc": [float(x) for x in passos_wacc],
        "observacao": "Varia uma premissa por vez em cada eixo; mantém FCF inicial, dívida líquida, ações e crescimento terminal constantes.",
    }


# ============================================================================
# Reverse DCF sobre o motor agregado (Fase 3, módulo M4, 2026-12-15) -
# "que crescimento perpétuo o MERCADO já embute no preço de hoje?", em
# vez de "que preço o modelo embute dado um g premissa?" (pergunta
# inversa de `calcular_dcf` acima). MESMO motor (`calcular_dcf`), MESMO
# contrato de premissas - a única coisa que muda é que `g_terminal` deixa
# de ser um insumo fixo e passa a ser a incógnita resolvida por bisseção
# pra que o preço-alvo do cenário escolhido bata com `preco_mercado`
# (preço de mercado REAL/cotação de hoje, nunca um preço-alvo do próprio
# modelo). FCF base, WACC/Ke, dívida líquida, ações e o crescimento
# explícito dos 5 anos (crescimento_fcf_otimista/base/pessimista)
# continuam EXATAMENTE os valores reais recebidos - nenhum deles é
# tocado pelo reverse.
#
# DOMÍNIO DE BUSCA - g_terminal ESTRITAMENTE NÃO-NEGATIVO E ABAIXO DO
# WACC: o guard que já existe em `calcular_dcf` ("wacc <= 0 or g < 0 or
# wacc <= g") não aceita crescimento perpétuo negativo pra NINGUÉM (nem
# premissa manual digitada por um analista, nem o reverse) - não é uma
# restrição nova criada por este módulo, é o mesmo guard de sempre. Por
# isso a bisseção busca em [0, WACC) - nunca fora desse intervalo. Como
# o preço-alvo diverge para +infinito quando g -> WACC (Gordon Growth:
# valor_terminal = fcf_terminal / (wacc - g)), SEMPRE existe uma solução
# dentro do domínio pra qualquer preço de mercado maior ou igual ao
# preço-alvo calculado em g=0; quando o preço de mercado é MENOR que
# isso, o crescimento implícito seria negativo - fora do domínio aceito
# por este motor - e a função retorna "sem solução" de forma explícita
# (`disponivel=False`), nunca forçando um g negativo pra fingir que
# bateu.
# ============================================================================

def _preco_alvo_em_g(premissas: dict, g: float, cenario: str, preco_atual=None) -> dict:
    """Recalcula o preço-alvo do `cenario` pedido com `g_terminal`
    substituído por `g` - todo o resto das premissas intocado. Composição
    pura sobre `calcular_dcf` (dict copiado + override + recálculo real,
    nunca interpolação), mesmo padrão de `calcular_sensibilidade_dcf`
    acima."""
    variacao = dict(premissas)
    variacao["g_terminal"] = g
    resultado = calcular_dcf(variacao, preco_atual=preco_atual)
    if not resultado.get("disponivel"):
        return {
            "disponivel": False, "motivo": resultado.get("motivo"),
            "campos_faltantes": resultado.get("campos_faltantes"), "preco_alvo": None,
        }
    cenario_dict = (resultado.get("cenarios") or {}).get(cenario) or {}
    # Guard de patrimônio negativo é POR CENÁRIO (ver `calcular_dcf`) - pode
    # bloquear este `cenario` mesmo com `resultado["disponivel"]` True (as
    # premissas em si eram suficientes). Sem este check, `preco_alvo` viria
    # `None` com `disponivel=True` pro chamador, que faz aritmética direta
    # sobre ele (bisseção em `resolver_crescimento_implicito`) - quebraria.
    if not cenario_dict.get("disponivel", True):
        return {
            "disponivel": False, "motivo": cenario_dict.get("motivo"),
            "campos_faltantes": [], "preco_alvo": None,
        }
    return {"disponivel": True, "motivo": None, "preco_alvo": cenario_dict.get("preco_alvo")}


def resolver_crescimento_implicito(
    premissas: dict | None,
    preco_mercado,
    cenario: str = "base",
    tolerancia_relativa: float = 1e-6,
    max_iteracoes: int = 200,
) -> dict:
    """Reverse DCF: qual `g_terminal` faz o preço-alvo do `cenario`
    (default "base") bater com `preco_mercado` (preço de mercado REAL
    de hoje - nunca um preço-alvo do próprio modelo)? Todas as demais
    premissas (FCF base, WACC/Ke, dívida líquida, ações, crescimento
    explícito dos 5 anos) permanecem EXATAMENTE as recebidas - ver
    docstring da seção acima pro racional completo e o domínio de busca
    ([0, WACC)).

    Nunca lança exceção e nunca força um g fora do domínio: qualquer
    indisponibilidade (premissas insuficientes, motor já bloqueado antes
    do reverse, guard de patrimônio negativo bloqueando g baixo, ou preço
    de mercado implicando g fora do que sobra do domínio) volta como
    `disponivel=False` com `motivo` explícito - resultado VÁLIDO do
    reverse, não um erro de bisseção. Quando o guard de patrimônio
    negativo de `calcular_dcf` bloqueia g=0%, o domínio efetivo de busca
    passa a ser [piso, WACC) em vez de [0, WACC) - `piso` é achado por
    bisseção sobre a disponibilidade (não sobre o preço), nunca sobre g=0
    presumido disponível sem checar.

    Retorna, quando `disponivel=True`: `g_terminal_implicito`, o
    preço-alvo recalculado com esse g (`preco_alvo_round_trip` - prova de
    que a bisseção convergiu: deve bater com `preco_mercado` dentro da
    tolerância) e `iteracoes`."""
    p = premissas if isinstance(premissas, dict) else {}
    metodo = "Reverse DCF (bisseção sobre g_terminal) — motor agregado"
    preco_num = _num(preco_mercado)
    base_retorno = {
        "disponivel": False, "metodo": metodo, "cenario": cenario,
        "g_terminal_implicito": None, "preco_mercado": preco_num,
        "preco_alvo_round_trip": None, "diferenca_round_trip_pct": None,
        "iteracoes": 0, "wacc": None,
    }
    if p.get("motivo_bloqueio"):
        return {**base_retorno, "motivo": "motor agregado já bloqueado antes do reverse: " + str(p["motivo_bloqueio"])}
    if preco_num is None or preco_num <= 0:
        return {**base_retorno, "motivo": "preço de mercado ausente ou não positivo."}
    wacc = _num(p.get("wacc"))
    if wacc is None or wacc <= 0:
        return {**base_retorno, "motivo": "WACC/Ke ausente ou não positivo; reverse não calcula sem a taxa de desconto."}
    base_retorno["wacc"] = wacc

    teto_dominio = wacc - max(wacc * 1e-9, 1e-12)
    probe_lo = _preco_alvo_em_g(p, 0.0, cenario, preco_atual=preco_num)
    piso_dominio = 0.0
    if not probe_lo["disponivel"]:
        # Duas causas possíveis, e só uma delas é "independente de
        # g_terminal": (a) premissas insuficientes (faltam campos) -
        # bloqueia em QUALQUER g, inclusive no teto do domínio; (b) o guard
        # de patrimônio negativo (ver `calcular_dcf`) - bloqueia só pra g
        # BAIXO, porque valor_empresa(g) é monótono crescente em g (Gordon
        # Growth: valor_terminal = fcf_terminal/(wacc-g) cresce com g), e
        # existe g mais alto dentro do domínio onde o patrimônio deixa de
        # ser negativo. Confirma qual caso é checando o teto do domínio: se
        # falhar lá também, é (a) - motivo verdadeiramente g-independente.
        probe_teto_inicial = _preco_alvo_em_g(p, teto_dominio, cenario, preco_atual=preco_num)
        if not probe_teto_inicial["disponivel"]:
            return {
                **base_retorno,
                "motivo": (
                    "motor agregado indisponível em todo o domínio [0, WACC) - mesmo no teto do intervalo "
                    f"de g_terminal aceito ({teto_dominio:.2%}): " + str(probe_teto_inicial.get("motivo"))
                ),
                "campos_faltantes": probe_lo.get("campos_faltantes") or probe_teto_inicial.get("campos_faltantes"),
            }
        # Bisseção sobre o booleano "disponível" (não sobre preço) pra achar
        # a fronteira onde o guard de patrimônio negativo deixa de bloquear
        # - mesmo padrão de `fronteira_lo` em dcf_operacional.py:
        # resolver_margem_ebit_implicita (lá sobre delta de margem EBIT,
        # aqui sobre g_terminal; ambos monótonos, cruzam a fronteira
        # exatamente uma vez).
        lo_fronteira, hi_fronteira = 0.0, teto_dominio
        for _ in range(max_iteracoes):
            if (hi_fronteira - lo_fronteira) < 1e-12:
                break
            meio_fronteira = (lo_fronteira + hi_fronteira) / 2
            if _preco_alvo_em_g(p, meio_fronteira, cenario, preco_atual=preco_num)["disponivel"]:
                hi_fronteira = meio_fronteira
            else:
                lo_fronteira = meio_fronteira
        piso_dominio = hi_fronteira
        probe_lo = _preco_alvo_em_g(p, piso_dominio, cenario, preco_atual=preco_num)
        if not probe_lo["disponivel"]:
            return {
                **base_retorno,
                "motivo": (
                    "guard de patrimônio negativo bloqueia o motor agregado em praticamente todo o domínio "
                    "[0, WACC) numericamente alcançável - a busca pela fronteira disponível/bloqueada não "
                    "convergiu pra um ponto utilizável."
                ),
                "tipo_resultado": "SEM_SOLUCAO_GUARD_PATRIMONIO_NEGATIVO",
            }
    preco_em_piso = probe_lo["preco_alvo"]
    if preco_num < preco_em_piso * (1 - tolerancia_relativa):
        if piso_dominio == 0.0:
            motivo = (
                f"preço de mercado (R$ {preco_num:,.2f}) é menor que o preço-alvo deste motor mesmo com "
                f"g_terminal=0% (R$ {preco_em_piso:,.2f}) - o crescimento perpétuo implícito seria negativo, "
                "fora do domínio aceito por calcular_dcf (mesmo guard que bloqueia g negativo pra qualquer "
                "premissa manual). Sem solução dentro do domínio válido - não é um erro da bisseção."
            )
            tipo_resultado = "SEM_SOLUCAO_G_IMPLICITO_NEGATIVO"
        else:
            motivo = (
                f"preço de mercado (R$ {preco_num:,.2f}) é menor que o preço-alvo mínimo alcançável dentro do "
                f"domínio disponível (R$ {preco_em_piso:,.2f}, no piso de g_terminal={piso_dominio:.2%} - abaixo "
                "disso o guard de patrimônio negativo bloqueia o cálculo, ver `calcular_dcf`). Sem solução "
                "dentro do domínio válido - não é um erro da bisseção."
            )
            tipo_resultado = "SEM_SOLUCAO_ABAIXO_DO_PISO_DISPONIVEL"
        return {
            **base_retorno, "motivo": motivo, "tipo_resultado": tipo_resultado,
            "preco_alvo_em_g_zero": preco_em_piso if piso_dominio == 0.0 else None,
            "piso_dominio_g": piso_dominio,
        }
    if abs(preco_num - preco_em_piso) <= tolerancia_relativa * preco_num:
        return {
            **base_retorno, "disponivel": True, "motivo": None,
            "g_terminal_implicito": piso_dominio, "preco_alvo_round_trip": preco_em_piso,
            "diferenca_round_trip_pct": (preco_em_piso / preco_num - 1) * 100,
            "dominio_busca": {"minimo": piso_dominio, "maximo_teorico": wacc},
        }

    lo, hi = piso_dominio, teto_dominio
    probe_hi = _preco_alvo_em_g(p, hi, cenario, preco_atual=preco_num)
    if not probe_hi["disponivel"] or probe_hi["preco_alvo"] <= preco_num:
        return {
            **base_retorno,
            "motivo": (
                "preço de mercado exigiria g_terminal numericamente indistinguível do WACC (instável - "
                "o valor terminal de Gordon Growth diverge quando g -> WACC) - sem solução estável dentro "
                "do domínio ]0, WACC[."
            ),
            "tipo_resultado": "SEM_SOLUCAO_LIMITE_NUMERICO",
        }

    iteracoes = 0
    mid = lo
    while iteracoes < max_iteracoes:
        mid = (lo + hi) / 2
        probe_mid = _preco_alvo_em_g(p, mid, cenario, preco_atual=preco_num)
        if not probe_mid["disponivel"]:
            hi = mid
            iteracoes += 1
            continue
        diferenca = probe_mid["preco_alvo"] - preco_num
        if abs(diferenca) <= tolerancia_relativa * preco_num or (hi - lo) < 1e-13:
            break
        if diferenca > 0:
            hi = mid
        else:
            lo = mid
        iteracoes += 1

    final = _preco_alvo_em_g(p, mid, cenario, preco_atual=preco_num)
    preco_round_trip = final.get("preco_alvo")
    diferenca_pct = (preco_round_trip / preco_num - 1) * 100 if preco_round_trip is not None else None
    return {
        **base_retorno, "disponivel": True, "motivo": None,
        "g_terminal_implicito": mid,
        "preco_alvo_round_trip": preco_round_trip,
        "diferenca_round_trip_pct": diferenca_pct,
        "iteracoes": iteracoes,
        "dominio_busca": {"minimo": piso_dominio, "maximo_teorico": wacc, "maximo_usado_na_busca": hi},
        "observacao": (
            f"g_terminal_implicito resolvido por bisseção dentro de [{piso_dominio:.2%}, WACC) - crescimento "
            "perpétuo negativo está fora do domínio aceito por este motor (mesmo guard de calcular_dcf), nunca "
            "forçado; quando o piso é maior que 0%, é porque o guard de patrimônio negativo bloqueava g_terminal "
            "mais baixo (ver `piso_dominio_g` nos resultados de indisponibilidade acima). 'preco_alvo_round_trip' "
            "recalcula o preço-alvo com o g encontrado - deve bater com 'preco_mercado' dentro da tolerância, "
            "prova de que a bisseção convergiu corretamente."
        ),
    }

# -*- coding: utf-8 -*-
"""Alimentador automático do DCF operacional (data/coordenador_central/
dcf_operacional.py:calcular_dcf_operacional) - missão "integração DCF
operacional" (2026-12-11, Fase 2.2, ver docs/auditoria-valuation-
institucional-nucleo-dcf-wacc-20261211.md, achado 2 da seção 3).

POR QUE ESTE MÓDULO EXISTE
--------------------------
O PREGÃO já tem DOIS motores de DCF: o agregado (data/coordenador_
central/dcf.py, projeta 1 linha de FCF já líquido) e o operacional
(dcf_operacional.py, projeta receita → EBIT → NOPAT → FCF a partir de
5 vetores anuais explícitos - projeção real de demonstrações). Até esta
missão, o operacional só era alimentado por um formulário manual
(ui/dcf_operacional.py) - nunca pelo pipeline automático (Comitê
Noturno, Visão 360, fluxos.analisar_ticker). Este módulo monta as
mesmas 11 premissas (6 escalares + 5 vetores de 5 anos) 100% a partir
de dado real já coletado - nunca um número inventado, nunca uma taxa
genérica fixa.

O QUE É REAPROVEITADO (nunca recalculado aqui)
-----------------------------------------------
1. `wacc` (na prática, Ke puro - ver docstring de premissas_automaticas.
   py) e `g_terminal`: lidos DIRETO do dict `premissas_dcf` que
   `premissas_automaticas.montar_premissas_dcf` já calculou pro motor
   agregado (CAPM com Rf normalizada, beta, ERP_BRASIL; crescimento
   sustentável ROE×(1−payout) com teto macro) - MESMA fonte, garantindo
   que os dois motores nunca divirjam por terem Ke/g calculados duas
   vezes de formas sutilmente diferentes (pedido 2.2.4: consistência
   entre os dois motores). Zero chamada nova a data.macro/CAPM aqui.
2. `acoes`: lido de `premissas_dcf["acoes"]` (valor de mercado ÷
   cotação, já calculado por montar_premissas_dcf) - nunca recalculado.

O QUE É DELIBERADAMENTE DIFERENTE do motor agregado (decisão
documentada, não um bug de "esquecer de reaproveitar")
--------------------------------------------------------
`divida_liquida`: o motor agregado (dcf.py, via montar_premissas_dcf)
fixa 0.0 porque trata `fcf_base` (FCF já líquido do yfinance) como
proxy de FCFE (fluxo já pós-serviço da dívida) - ver docstring de
premissas_automaticas.py, item 5. O motor OPERACIONAL constrói o FCF
de baixo pra cima via NOPAT = EBIT×(1−imposto) - isto é FCFF genuíno
(fluxo PRÉ-financiamento, nunca subtrai juros), então zerar a dívida
aqui estaria errado: inflaria o valor do patrimônio ignorando o
endividamento real. Por isso este módulo usa a dívida líquida REAL
(`fundamentos["divida_liquida"]`, MESMA fonte que data/prices.py já
calcula - total_debt − total_cash do yfinance, nunca recalculada, só
lida de onde já existia) em vez do 0.0 do motor agregado. Esta é a
causa estrutural mais provável de uma eventual divergência entre os
dois preços-alvo pra empresas alavancadas (ver `divergencia_vs_motor_
agregado_pct` em data/coordenador_central/fluxos.py) - documentada
aqui, não escondida.

LIMITAÇÃO HERDADA (não nova, não escondida): descontar um fluxo FCFF a
Ke (em vez de um WACC completo com Kd real) é a mesma aproximação já
documentada e aceita pelo motor agregado (`metodo_wacc =
"KE_PURO_FCFE_APROXIMADO"`) - causa raiz é a mesma de sempre (conta CVM
"3.06 - Resultado Financeiro" não mapeada, ver premissas_automaticas.
py). Aplicar a MESMA Ke a um FCFF com dívida real subtraída, em vez de
um FCFE com dívida zerada, troca uma aproximação por outra - nenhuma
das duas é um WACC completo, e nenhuma inventa Kd. `metodo_wacc` no
retorno é rotulado "KE_SOBRE_FCFF_DIVIDA_REAL" (nunca aparenta ser WACC
completo).

OS 5 VETORES - REGRA DE DERIVAÇÃO (histórico real, nunca taxa genérica)
------------------------------------------------------------------------
Fonte: data/prices.py:obter_historico_financeiro_anual (yfinance
income_stmt/cashflow anual - MESMA coleta já usada por obter_
fundamentos_avancados/obter_payout_calculado, zero coletor novo).
Profundidade real confirmada nesta sessão (PETR4/WEGE3/RADL3/CSNA3,
2026-12-11): 4 exercícios anuais utilizáveis (3-4 anos, conforme
pedido).

- `crescimento_receita` (FADE linear de múltiplos estágios, pedido
  2.2.3): taxa_inicial = MEDIANA dos crescimentos YoY reais de receita
  disponíveis (robusta a 1 ano atípico, ao contrário da taxa do último
  ano isolado) - o vetor de 5 anos interpola LINEARMENTE de taxa_inicial
  (ano 1) até g_terminal (ano 5): vetor[i] = taxa_inicial + (g_terminal
  − taxa_inicial) × i/4. Justificativa: é a forma mais simples de fade
  multi-estágio (Damodaran/prática de mercado - convergência gradual pro
  crescimento perpétuo, nunca um salto abrupto no ano 6 como o motor
  agregado faz) - qualquer curva mais sofisticada (ex.: exponencial)
  exigiria uma premissa extra sobre a FORMA da convergência que nenhum
  dado real sustenta; linear é a única forma sem parâmetro livre
  adicional.
- `margem_ebit`: CONSTANTE na mediana histórica das margens EBIT reais
  (EBIT ÷ receita, ano a ano). Decisão: constante, não convergente -
  diferente do crescimento de receita (que tem uma âncora real pra
  convergir, g_terminal), não há nenhuma "margem terminal" real
  equivalente no projeto hoje; inventar uma margem normalizada
  diferente da mediana histórica violaria a regra de nunca estimar o
  que não foi medido. Mediana (não média) por ser robusta a 1 ano
  atípico (ex.: PETR4 2024 com EBIT comprimido).
- `da_sobre_receita` / `capex_sobre_receita`: CONSTANTE na mediana
  histórica real (D&A÷receita / CAPEX÷receita) - mesmo racional da
  margem EBIT (sem âncora real pra convergência, mediana evita
  sobre-ajustar ao ano mais recente).
- `capital_giro_sobre_receita_incremental`: CONSTANTE na mediana das
  razões reais ΔWC_consumo(t) ÷ ΔReceita(t) (t sobre os anos em que
  AMBOS existem e ΔReceita(t) ≠ 0) - `disponivel=False` com motivo
  explícito quando não houver nenhum par válido (nunca um número
  inventado pra completar o vetor, regra inegociável do Rodrigo).

Alíquota de impostos efetiva (`aliquota_impostos`, escalar - não é um
dos 5 vetores, mas também histórico real): MEDIANA de (Tax Provision ÷
Pretax Income) só nos anos com Pretax Income > 0 (alíquota efetiva
sobre prejuízo não tem leitura real - mesmo princípio de obter_payout_
calculado, que só aceita Net Income > 0).

WACC COMPLETO VIA KD IMPLÍCITO (2026-12-15, Fase 3, módulo M1)
----------------------------------------------------------------
A limitação herdada acima (Ke puro, sem Kd real, porque a conta CVM
"3.06 - Resultado Financeiro" não está mapeada em data/earnings/
cvm_dre.py) agora tem uma saída PARCIAL só pra este motor operacional:
um Kd IMPLÍCITO, nunca um spread de crédito inventado -

    Kd_implícito = despesa financeira (yfinance "Interest Expense"/
    "Interest Expense Non Operating", 1 exercício anual, data/prices.py:
    obter_fundamentos_avancados) ÷ dívida bruta (yfinance "totalDebt",
    data/prices.py:obter_indicadores -> fundamentos['divida_bruta'])

e depois compõe o WACC completo:

    WACC = (E/(E+D)) × Ke + (D/(E+D)) × Kd_implícito × (1 − alíquota)

com E = valor de mercado (`fundamentos['valor_mercado']`), D = dívida
BRUTA (não a líquida - WACC pondera capital de terceiros levantado, não
o caixa líquido da empresa) e alíquota = a MESMA alíquota efetiva real
já derivada do histórico (`vetores['aliquota_impostos']`, ver função
`_construir_vetores_operacionais` acima - zero número novo).

POR QUE SÓ AQUI (motor operacional), NUNCA no motor agregado (dcf.py,
via premissas_automaticas.montar_premissas_dcf): o motor agregado trata
`fcf_base` como proxy de FCFE e por isso ZERA `divida_liquida` por
desenho (ver item 5 da docstring de premissas_automaticas.py) - ponderar
um WACC completo (que pressupõe uma estrutura de capital real, com
dívida de verdade no denominador) sobre um fluxo que finge dívida zero
seria inconsistente: o numerador (fluxo pós-dívida) e o denominador do
desconto (estrutura de capital com dívida) contariam a dívida em
sentidos opostos. O motor OPERACIONAL, ao contrário, já subtrai a
dívida líquida real pra chegar no patrimônio (`dcf_operacional.py`,
`patrimonio = valor_empresa - divida_liquida`) - ali, descontar o FCFF
(fluxo PRÉ-financiamento) a um WACC completo (não só Ke) é o par
metodologicamente coerente, e por isso é o único lugar onde o WACC
completo é aplicado nesta missão. Decisão documentada, não esquecimento.

QUANDO KD NÃO ESTÁ DISPONÍVEL/CONFIÁVEL (nunca bloqueia, nunca inventa):
ausência de despesa financeira ou dívida bruta, dívida bruta ≈ 0 (ou
negativa/None), despesa financeira implícita ≤ 0, Kd implícito maior ou
igual ao Ke (guarda de plausibilidade, achado real com ABEV3 - ver
`_compor_wacc`), ou valor de mercado ausente - em qualquer um desses
casos `wacc = ke` (Ke puro, EXATAMENTE o comportamento desta missão
antes de 2026-12-15) e `metodo_wacc` continua "KE_SOBRE_FCFF_DIVIDA_
REAL". Dívida bruta ≈ 0 é o CASO TRIVIAL correto (WACC = Ke quando D ≈
0 não é uma aproximação, é a própria fórmula do WACC com peso de dívida
zero) - nunca tratado como motivo de bloqueio.

LIMITAÇÃO DO KD IMPLÍCITO (documentada, nunca escondida, por isso o
rótulo nunca é só "WACC" nu): "Interest Expense" do yfinance é de 1
único exercício anual (sem suavização plurianual) e pode incluir juros
de arrendamento mercantil (IFRS16) e/ou variação cambial sobre dívida
em moeda estrangeira que o yfinance não segrega da despesa financeira
"pura" - por isso o custo de dívida resultante é uma APROXIMAÇÃO, não
o Kd contratual real de cada linha de dívida da empresa. `metodo_wacc`
é rotulado "WACC_KD_IMPLICITO_YFINANCE" quando este caminho é usado -
nunca "WACC" sozinho, pra nenhuma tela/export confundir com um WACC de
mercado (ex.: consenso de research) ou com uma estrutura-alvo de
capital negociada. Ver `_kd_implicito`/`_compor_wacc` abaixo pra
implementação exata."""
from __future__ import annotations

from math import isfinite

import config
from data import prices
from data.coordenador_central.dcf import resolver_crescimento_implicito
from data.coordenador_central.dcf_operacional import resolver_margem_ebit_implicita
from data.coordenador_central.premissas_automaticas import (
    TIPO_BLOQUEIO_DADO_AUSENTE,
    _bloqueado,
    _moeda_compativel,
    _num,
    montar_premissas_dcf,
)
from data.coordenador_central.valuation_setorial import metodo_adequado
from data.research.store import listar_premissas


def _mediana(valores: list) -> float | None:
    """Mediana de uma lista já filtrada (sem None) - None se vazia.
    Usada em vez de média em todo este módulo por ser robusta a 1 ano
    atípico no histórico real (ver docstring do módulo)."""
    vs = sorted(v for v in valores if isinstance(v, (int, float)) and not isinstance(v, bool) and isfinite(v))
    n = len(vs)
    if n == 0:
        return None
    meio = n // 2
    if n % 2 == 1:
        return vs[meio]
    return (vs[meio - 1] + vs[meio]) / 2


def _kd_implicito(interest_expense, divida_bruta) -> dict:
    """Kd implícito = despesa financeira (yfinance "Interest Expense"/
    "Interest Expense Non Operating", 1 exercício anual - data/prices.py:
    obter_fundamentos_avancados) ÷ dívida bruta (yfinance "totalDebt" -
    data/prices.py:obter_indicadores) - ver docstring do módulo pro
    racional/limitação completos. Nunca divide por zero, nunca inventa:
    retorna {'kd': None, 'motivo': ...} (nunca 0.0) sempre que qualquer
    insumo faltar, a dívida bruta não for positiva (caso trivial - sem
    dívida real pra ratear custo nenhum) ou a despesa financeira
    implícita sair ≤ 0 (sinal econômico sem leitura de custo de dívida -
    ex.: receita financeira líquida positiva na linha, não uma despesa).

    `interest_expense` é o valor CRU da fonte (pode vir negativo,
    convenção comum de linha de despesa em income_stmt) - abs() aplicado
    aqui, mesma convenção já usada por obter_fundamentos_avancados:
    cobertura_juros."""
    if interest_expense is None or divida_bruta is None:
        return {
            "kd": None,
            "motivo": (
                "despesa financeira (yfinance Interest Expense) ou dívida bruta (yfinance "
                "totalDebt) indisponível para calcular o Kd implícito."
            ),
        }
    if divida_bruta <= 0:
        return {
            "kd": None,
            "motivo": (
                "dívida bruta não positiva - caso trivial (sem dívida real), WACC = Ke sem viés, "
                "não uma indisponibilidade de dado."
            ),
        }
    kd = abs(interest_expense) / divida_bruta
    if kd <= 0:
        return {
            "kd": None,
            "motivo": "despesa financeira implícita não positiva - Kd implícito sem leitura econômica real.",
        }
    return {"kd": kd, "motivo": None}


def _compor_wacc(ke, kd_info: dict, divida_bruta, valor_mercado, aliquota_impostos) -> dict:
    """WACC = (E/(E+D)) × Ke + (D/(E+D)) × Kd_implícito × (1 − alíquota)
    - ver docstring do módulo pro racional completo (por que só este
    motor, nunca o agregado). Cai pro Ke puro - SEM VIÉS, nunca uma
    aproximação pior - sempre que Kd implícito, dívida bruta (E/D > 0)
    ou valor de mercado não estiverem disponíveis/confiáveis; dívida
    bruta ≈ 0 é o CASO TRIVIAL correto (não um motivo de indisponibilidade
    de dado - é a própria fórmula do WACC com peso de dívida zero).

    GUARDA DE PLAUSIBILIDADE (achado real desta missão, 2026-12-15,
    testando ABEV3 com rede real: divida_bruta pequena ~R$2,7bi fez
    Kd_implícito sair 100,2% a.a. - claramente um artefato da base de
    dívida pequena/despesa financeira não puramente de dívida
    [hedge/derivativo, variação cambial], não um custo de dívida real).
    Kd implícito ≥ Ke não tem leitura econômica plausível em NENHUMA
    estrutura de capital real (dívida é sênior/colateralizada - custa
    estruturalmente MENOS que capital próprio, nunca mais) - usado como
    guarda matemática, não só teórica: sem ela, um Kd inflado por ruído
    de 1 ano poderia empurrar o WACC ponderado ACIMA do Ke mesmo com
    peso de dívida pequeno, o que seria um bug de sinal (WACC nunca pode
    superar Ke - dívida é sempre a fonte de capital mais barata).
    Kd ≥ Ke vira 'Kd indisponível' (cai pro Ke puro), nunca um WACC
    inflado por um número que o próprio projeto já sabe ser implausível.

    Retorna {'wacc', 'metodo_wacc', 'peso_divida', 'peso_patrimonio',
    'kd_usado', 'motivo_kd_indisponivel'} - 'metodo_wacc' nomeia
    explicitamente qual dos dois caminhos foi usado (nunca rotula Ke
    puro como se fosse "WACC_KD_IMPLICITO...")."""
    kd = kd_info.get("kd")
    e = valor_mercado
    d = divida_bruta
    tem_estrutura_capital = e is not None and e > 0 and d is not None and d > 0
    motivo_kd_implausivel = None
    if kd is not None and ke is not None and kd >= ke:
        motivo_kd_implausivel = (
            f"Kd implícito ({kd:.2%} a.a.) maior ou igual ao Ke ({ke:.2%} a.a.) não é economicamente "
            "plausível (dívida é estruturalmente menos arriscada que capital próprio, nunca mais cara "
            "em estrutura de capital real) - indica despesa financeira/dívida bruta distorcida (base de "
            "dívida pequena, hedge/derivativo ou variação cambial não segregados pelo yfinance em 1 "
            "exercício anual). WACC completo não aplicado com este Kd - cai pro Ke puro."
        )
        kd = None
    if kd is None or aliquota_impostos is None or not tem_estrutura_capital:
        motivo = motivo_kd_implausivel or kd_info.get("motivo")
        if motivo is None and (e is None or e <= 0):
            motivo = "valor de mercado (E) indisponível ou não positivo para ponderar a estrutura de capital."
        if motivo is None and aliquota_impostos is None:
            motivo = "alíquota efetiva de impostos indisponível para aplicar o benefício fiscal da dívida."
        return {
            "wacc": ke,
            "metodo_wacc": "KE_SOBRE_FCFF_DIVIDA_REAL",
            "peso_divida": 0.0 if (d is None or d <= 0) else None,
            "peso_patrimonio": 1.0 if (d is None or d <= 0) else None,
            "kd_usado": kd,
            "motivo_kd_indisponivel": motivo,
        }
    peso_e = e / (e + d)
    peso_d = d / (e + d)
    wacc = peso_e * ke + peso_d * kd * (1 - aliquota_impostos)
    return {
        "wacc": wacc,
        "metodo_wacc": "WACC_KD_IMPLICITO_YFINANCE",
        "peso_divida": peso_d,
        "peso_patrimonio": peso_e,
        "kd_usado": kd,
        "motivo_kd_indisponivel": None,
    }


def _construir_vetores_operacionais(historico: dict, g_terminal: float) -> dict:
    """Deriva os 5 vetores + a alíquota efetiva a partir do histórico
    REAL de data/prices.py:obter_historico_financeiro_anual (ver
    docstring do módulo pra regra de cada vetor). Retorna
    {'motivo' (None se deu certo), 'crescimento_receita', 'margem_ebit',
    'da_sobre_receita', 'capex_sobre_receita',
    'capital_giro_sobre_receita_incremental', 'aliquota_impostos',
    '_diagnostico'} - 'motivo' aponta exatamente qual vetor faltou,
    nunca um "insuficiente" genérico."""
    receita = historico.get("receita") or []
    ebit = historico.get("ebit") or []
    da = historico.get("depreciacao_amortizacao") or []
    capex = historico.get("capex") or []
    consumo_cg = historico.get("variacao_capital_giro_consumo") or []
    tax_provision = historico.get("tax_provision") or []
    pretax_income = historico.get("pretax_income") or []

    n = len(receita)
    if n < 2:
        return {"motivo": "Histórico com menos de 2 exercícios anuais de receita (yfinance) - "
                           "impossível calcular nenhum crescimento histórico real."}

    crescimentos_yoy = []
    for i in range(n - 1):
        r0, r1 = receita[i], receita[i + 1]
        if r0 is not None and r1 is not None and r1 > 0:
            crescimentos_yoy.append(r0 / r1 - 1)
    taxa_inicial = _mediana(crescimentos_yoy)
    if taxa_inicial is None:
        return {"motivo": "Nenhum crescimento YoY de receita calculável no histórico real disponível "
                           "(receita anual ausente ou não-positiva nos períodos comparáveis)."}

    margens = [e / r for e, r in zip(ebit, receita) if e is not None and r not in (None, 0)]
    margem_mediana = _mediana(margens)
    if margem_mediana is None:
        return {"motivo": "EBIT histórico indisponível (yfinance income_stmt) para esta empresa - "
                           "sem EBIT real não há como montar o vetor de margem EBIT."}

    das = [d / r for d, r in zip(da, receita) if d is not None and r not in (None, 0)]
    da_mediana = _mediana(das)
    if da_mediana is None:
        return {"motivo": "Depreciação/amortização histórica indisponível no fluxo de caixa (yfinance "
                           "cashflow) para esta empresa - linha ausente, não falha de rede."}

    capexs = [c / r for c, r in zip(capex, receita) if c is not None and r not in (None, 0)]
    capex_mediana = _mediana(capexs)
    if capex_mediana is None:
        return {"motivo": "CAPEX histórico indisponível no fluxo de caixa (yfinance cashflow) para "
                           "esta empresa."}

    razoes_cg = []
    for i in range(n - 1):
        consumo, r0, r1 = consumo_cg[i], receita[i], receita[i + 1]
        if consumo is not None and r0 is not None and r1 is not None and (r0 - r1) != 0:
            razoes_cg.append(consumo / (r0 - r1))
    cg_mediana = _mediana(razoes_cg)
    if cg_mediana is None:
        return {"motivo": "Variação de capital de giro histórica insuficiente (ΔWC/ΔReceita indisponível "
                           "ou receita sem variação ano a ano nos períodos comparáveis) - nenhum número "
                           "é inventado para completar este vetor."}

    aliquotas = []
    for tp, pt in zip(tax_provision, pretax_income):
        if tp is not None and pt is not None and pt > 0:
            taxa = tp / pt
            if 0 <= taxa < 1:
                aliquotas.append(taxa)
    aliquota_mediana = _mediana(aliquotas)
    if aliquota_mediana is None:
        return {"motivo": "Alíquota efetiva de impostos indisponível - nenhum exercício recente com "
                           "lucro antes de impostos positivo e alíquota efetiva real entre 0% e 100%."}

    crescimento_receita = [taxa_inicial + (g_terminal - taxa_inicial) * (i / 4) for i in range(5)]

    return {
        "motivo": None,
        "crescimento_receita": crescimento_receita,
        "margem_ebit": [margem_mediana] * 5,
        "da_sobre_receita": [da_mediana] * 5,
        "capex_sobre_receita": [capex_mediana] * 5,
        "capital_giro_sobre_receita_incremental": [cg_mediana] * 5,
        "aliquota_impostos": aliquota_mediana,
        "_diagnostico": {
            "taxa_inicial_crescimento": taxa_inicial,
            "crescimentos_yoy_historicos": crescimentos_yoy,
            "margem_ebit_mediana": margem_mediana,
            "margens_historicas": margens,
            "da_sobre_receita_mediana": da_mediana,
            "da_sobre_receita_historicas": das,
            "capex_sobre_receita_mediana": capex_mediana,
            "capex_sobre_receita_historicas": capexs,
            "capital_giro_incremental_mediana": cg_mediana,
            "capital_giro_incremental_historicas": razoes_cg,
            "aliquota_efetiva_mediana": aliquota_mediana,
            "aliquotas_historicas_anos_com_lucro": aliquotas,
        },
    }


def montar_premissas_dcf_operacional(ticker: str, fundamentos: dict | None, premissas_dcf: dict | None = None) -> dict:
    """Monta o dict de premissas (contrato de dcf_operacional.py:
    calcular_dcf_operacional) 100% a partir de dado real - ver docstring
    do módulo pro racional completo de cada campo.

    `premissas_dcf` (opcional): o dict JÁ construído por premissas_
    automaticas.montar_premissas_dcf pro MESMO ticker/fundamentos - quem
    chama (ex.: fluxos.py, que já roda montar_premissas_dcf antes) deve
    sempre passá-lo pra evitar recalcular Ke/g/CAPM uma segunda vez
    (zero chamada de rede extra a data.macro). Quando omitido, esta
    função calcula por conta própria (uso standalone/testes) - nunca
    recalcula a FÓRMULA do CAPM, só chama a mesma função.

    `motivo_bloqueio`/`tipo_bloqueio` reais e específicos quando
    qualquer insumo necessário faltar - nunca presume."""
    ticker = (ticker or "").strip().upper()
    fundamentos = fundamentos or {}
    moeda = fundamentos.get("moeda")
    consultado_em = fundamentos.get("consultado_em")

    if premissas_dcf is None:
        premissas_dcf = montar_premissas_dcf(ticker, fundamentos)

    if not isinstance(premissas_dcf, dict) or premissas_dcf.get("motivo_bloqueio"):
        motivo_base = (premissas_dcf or {}).get("motivo_bloqueio") or "premissas do motor agregado indisponíveis."
        return _bloqueado(
            "DCF operacional reaproveita o MESMO Ke/g do motor agregado (consistência entre os dois "
            "motores) - e esse cálculo está bloqueado: " + str(motivo_base),
            moeda, consultado_em,
            tipo=(premissas_dcf or {}).get("tipo_bloqueio") or TIPO_BLOQUEIO_DADO_AUSENTE,
            classificacao_g=(premissas_dcf or {}).get("classificacao_g"),
        )

    classificacao = metodo_adequado(
        fundamentos.get("setor"),
        config.IBOVESPA_SETORES.get(ticker),
        payout=_num(fundamentos.get("payout_ratio")),
    )
    if not classificacao.get("dcf_fcff_aplicavel"):
        return _bloqueado(
            "DCF operacional (projeção bottom-up por EBIT) não se aplica a instituições financeiras/"
            "seguradoras (plano de contas COSIF, sem EBIT tradicional) - mesma classificação setorial "
            "de data/coordenador_central/valuation_setorial.py:metodo_adequado usada pelo motor agregado.",
            moeda, consultado_em, classificacao_g=premissas_dcf.get("classificacao_g"),
        )

    ke = _num(premissas_dcf.get("wacc"))
    g_terminal = _num(premissas_dcf.get("g_terminal"))
    if ke is None or g_terminal is None:
        return _bloqueado(
            "Ke/g automático do motor agregado ausente no dict reaproveitado; DCF operacional não "
            "recalcula CAPM por conta própria.",
            moeda, consultado_em, classificacao_g=premissas_dcf.get("classificacao_g"),
        )

    acoes = _num(premissas_dcf.get("acoes"))
    if acoes is None:
        preco = _num(fundamentos.get("preco"))
        valor_mercado = _num(fundamentos.get("valor_mercado"))
        if preco and preco > 0 and valor_mercado is not None and _moeda_compativel(moeda, fundamentos.get("moeda_fonte")):
            acoes = valor_mercado / preco
    if acoes is None or acoes <= 0:
        return _bloqueado(
            "Ações implícitas (valor de mercado ÷ cotação) indisponíveis.",
            moeda, consultado_em, classificacao_g=premissas_dcf.get("classificacao_g"),
        )

    # Dívida líquida REAL (não zerada) - ver docstring do módulo pro
    # porquê de ser deliberadamente diferente do motor agregado aqui.
    divida_liquida = _num(fundamentos.get("divida_liquida"))
    if divida_liquida is None:
        return _bloqueado(
            "Dívida líquida real (yfinance: dívida total − caixa, data/prices.py) indisponível - o "
            "motor operacional constrói FCFF (fluxo pré-financiamento), diferente do motor agregado "
            "(que trata o FCF como proxy de FCFE e zera a dívida); sem dívida líquida real não dá pra "
            "ir de valor da firma a valor do patrimônio sem presumir zero.",
            moeda, consultado_em, classificacao_g=premissas_dcf.get("classificacao_g"),
        )

    historico = prices.obter_historico_financeiro_anual(ticker)
    if not historico.get("disponivel"):
        return _bloqueado(
            "Histórico financeiro anual (yfinance income_stmt/cashflow) indisponível: "
            + str(historico.get("motivo") or "motivo não especificado pela fonte."),
            moeda, consultado_em, classificacao_g=premissas_dcf.get("classificacao_g"),
        )

    vetores = _construir_vetores_operacionais(historico, g_terminal)
    if vetores.get("motivo"):
        return _bloqueado(vetores["motivo"], moeda, consultado_em, classificacao_g=premissas_dcf.get("classificacao_g"))

    receita_base = historico["receita"][0]
    if receita_base is None or receita_base <= 0:
        return _bloqueado(
            "Receita-base (exercício anual mais recente) ausente ou não-positiva.",
            moeda, consultado_em, classificacao_g=premissas_dcf.get("classificacao_g"),
        )

    # Guarda de consistência (achado real desta missão, 2026-12-11/14,
    # testando PETR4 com rede real): o income_stmt anual do yfinance
    # pra PETR4.SA reporta 'Operating Revenue' ~R$89,2bi (2025) - 36%
    # abaixo até do PRÓPRIO EBITDA já reportado por tk.info pro mesmo
    # ticker (~R$269,6bi, via obter_indicadores/fundamentos['ebitda']) -
    # contabilmente IMPOSSÍVEL (EBITDA nunca excede a receita; a conta
    # bate internamente dentro do próprio income_stmt - Receita − Custo
    # = Lucro Bruto confere - então não é erro de rótulo de 1 linha, é
    # a demonstração anual inteira vindo numa escala menor do que a
    # real pra este ticker, bug/latência de dado confirmado do lado do
    # yfinance, não deste código). Sem este guard, receita_base errado
    # produziria um preço-alvo fabricado a partir de dado estruturalmente
    # inconsistente (ex.: PETR4 saiu NEGATIVO, -R$7,15, só por causa
    # disso) - bloqueia em vez de apresentar um número fundamentado em
    # dado que o próprio projeto já sabe estar errado. Checagem só
    # dispara quando EBITDA de fundamentos existir (nunca um motivo
    # novo de bloqueio pra quem já teria aliquota_impostos/vetores
    # indisponíveis por outro motivo antes de chegar aqui).
    ebitda_fundamentos = _num(fundamentos.get("ebitda"))
    if ebitda_fundamentos is not None and ebitda_fundamentos > receita_base:
        return _bloqueado(
            f"Receita anual extraída do histórico (yfinance income_stmt, R$ {receita_base:,.0f}) é menor "
            f"que o EBITDA já reportado para este ticker (R$ {ebitda_fundamentos:,.0f}) - contabilmente "
            "impossível (EBITDA nunca excede a receita). Indica inconsistência de escala nos dados "
            "estruturais anuais do yfinance para este ticker específico (confirmado real para PETR4 "
            "nesta missão, 2026-12-11/14) - bloqueado em vez de calcular um preço-alvo a partir de dado "
            "que o próprio projeto já sabe estar inconsistente.",
            moeda, consultado_em, classificacao_g=premissas_dcf.get("classificacao_g"),
        )

    # WACC completo via Kd implícito (2026-12-15, Fase 3/M1) - ver
    # docstring do módulo pro racional completo. divida_bruta (não a
    # líquida - WACC pondera capital de terceiros levantado) e
    # valor_mercado já vêm de fundamentos (mesmo dict de sempre, zero
    # requisição nova pra eles); interest_expense exige UMA chamada
    # nova (cacheada, mesma TTL de obter_indicadores) a
    # obter_fundamentos_avancados - falha/exceção nunca bloqueia o
    # cálculo, só deixa Kd indisponível e cai pro Ke puro de sempre.
    divida_bruta = _num(fundamentos.get("divida_bruta"))
    valor_mercado = _num(fundamentos.get("valor_mercado"))
    interest_expense = None
    if divida_bruta is not None and divida_bruta > 0:
        try:
            avancados = prices.obter_fundamentos_avancados(ticker)
        except Exception:
            avancados = {}
        interest_expense = _num((avancados or {}).get("interest_expense"))
    kd_info = _kd_implicito(interest_expense, divida_bruta)
    wacc_info = _compor_wacc(ke, kd_info, divida_bruta, valor_mercado, vetores["aliquota_impostos"])

    fonte_premissas = (
        "Automático — Ke/g_terminal reaproveitados do motor agregado (" + str(premissas_dcf.get("fonte_premissas") or "") + "); "
        f"receita/EBIT/D&A/CAPEX/capital de giro: histórico real de {len(historico['anos'])} exercícios "
        f"anuais ({historico['anos'][-1]}-{historico['anos'][0]}, yfinance income_stmt/cashflow) — "
        f"crescimento de receita em FADE linear da taxa histórica recente (mediana YoY = "
        f"{vetores['_diagnostico']['taxa_inicial_crescimento']:.2%}) até o g_terminal reaproveitado "
        f"({g_terminal:.2%}) ao longo de 5 anos; margem EBIT/D&A/CAPEX/capital de giro incremental "
        "constantes na mediana histórica real (ver data/coordenador_central/premissas_operacional.py "
        "pela regra completa de cada vetor); alíquota de impostos efetiva: mediana real (Tax Provision "
        "÷ Pretax Income, só anos com lucro antes de impostos positivo). Dívida líquida: REAL "
        "(yfinance, dívida total − caixa) — diferente do motor agregado, que zera a dívida por tratar "
        "o fluxo como proxy de FCFE; aqui o fluxo é FCFF genuíno (NOPAT-based). Taxa de desconto: "
        + (
            f"WACC completo (Kd implícito = despesa financeira yfinance ÷ dívida bruta yfinance = "
            f"{wacc_info['kd_usado']:.2%} a.a.; peso dívida/patrimônio = "
            f"{wacc_info['peso_divida']:.1%}/{wacc_info['peso_patrimonio']:.1%}; benefício fiscal pela "
            f"mesma alíquota efetiva do histórico real) — APROXIMAÇÃO (Kd de 1 exercício anual, pode "
            "incluir IFRS16/variação cambial não segregados pelo yfinance; ver metodo_wacc/docstring "
            "deste módulo)."
            if wacc_info["metodo_wacc"] == "WACC_KD_IMPLICITO_YFINANCE"
            else f"Ke puro (Kd implícito indisponível: {wacc_info['motivo_kd_indisponivel']})."
        )
    )

    return {
        "receita_base": receita_base,
        "aliquota_impostos": vetores["aliquota_impostos"],
        "wacc": wacc_info["wacc"],
        "ke_puro": ke,
        "g_terminal": g_terminal,
        "divida_liquida": divida_liquida,
        "acoes": acoes,
        "crescimento_receita": vetores["crescimento_receita"],
        "margem_ebit": vetores["margem_ebit"],
        "da_sobre_receita": vetores["da_sobre_receita"],
        "capex_sobre_receita": vetores["capex_sobre_receita"],
        "capital_giro_sobre_receita_incremental": vetores["capital_giro_sobre_receita_incremental"],
        "moeda": moeda,
        "fonte_premissas": fonte_premissas,
        "data_base": premissas_dcf.get("data_base") or str(consultado_em or ""),
        "motivo_bloqueio": None,
        "tipo_bloqueio": None,
        "metodo_wacc": wacc_info["metodo_wacc"],
        "classificacao_g": premissas_dcf.get("classificacao_g"),
        "historico_anos_usados": historico["anos"],
        # Diagnóstico do Kd/WACC (Fase 3/M1, 2026-12-15) - aditivo, nunca
        # substitui nada de _diagnostico já existente (vetores operacionais).
        "kd_implicito": wacc_info["kd_usado"],
        "divida_bruta_usada_wacc": divida_bruta,
        "peso_divida_wacc": wacc_info["peso_divida"],
        "peso_patrimonio_wacc": wacc_info["peso_patrimonio"],
        "motivo_kd_indisponivel": wacc_info["motivo_kd_indisponivel"],
        "_diagnostico": vetores["_diagnostico"],
    }


# ============================================================
# Research -> SUGESTÃO (nunca insumo) pro DCF operacional (2026-12-14,
# Fase 2 - missão "confiabilidade do Valuation", parte A/2.3.5 do pedido
# original do Rodrigo).
#
# REGRA INEGOCIÁVEL (repetida aqui de propósito, é a razão de este
# módulo existir em vez de simplesmente ligar research_premissas direto
# em montar_premissas_dcf_operacional): o fluxo correto é Pesquisa ->
# Evidências -> Premissas SUGERIDAS -> Validação (humana) -> Modelo
# determinístico -> Valuation. A IA (que já rodou, em data/research/
# resumir.py, pra extrair `research_premissas` a partir do texto livre
# de cada relatório) NUNCA alimenta o cálculo do DCF diretamente - ela
# só vira um DADO A MAIS pra exibir ao lado do que o modelo já calculou
# sozinho a partir de histórico real. Esta função NÃO MODIFICA nenhum
# vetor/escalar de `montar_premissas_dcf_operacional` - ela só LÊ o
# resultado já pronto (passado como argumento, nunca recalculado aqui)
# e o que já está em research_premissas, e devolve os dois lado a lado,
# rotulados de forma que nunca se confundam.
# ============================================================

def _dado_historico_observado(premissas_dcf_operacional: dict | None) -> dict:
    """Extrai, do dict JÁ produzido por `montar_premissas_dcf_operacional`
    (nunca recalculado aqui), os pontos do vetor derivado de histórico
    real que fazem sentido comparar com o texto livre do research
    (crescimento de receita do ano 1 da projeção e margem EBIT mediana -
    os dois "escalares" mais próximos do que uma casa de research
    costuma mencionar em texto). `disponivel=False` com motivo explícito
    quando o DCF operacional está bloqueado ou não foi fornecido - nunca
    finge ter um vetor que não existe."""
    if not isinstance(premissas_dcf_operacional, dict):
        return {
            "disponivel": False,
            "motivo": "premissas do DCF operacional não foram fornecidas a esta comparação.",
        }
    if premissas_dcf_operacional.get("motivo_bloqueio"):
        return {
            "disponivel": False,
            "motivo": "DCF operacional bloqueado para este ticker - " + str(premissas_dcf_operacional["motivo_bloqueio"]),
        }
    crescimento_vetor = premissas_dcf_operacional.get("crescimento_receita") or []
    margem_vetor = premissas_dcf_operacional.get("margem_ebit") or []
    return {
        "disponivel": True,
        "crescimento_receita_ano1_pct": crescimento_vetor[0] if crescimento_vetor else None,
        "crescimento_receita_vetor_5anos_pct": crescimento_vetor,
        "g_terminal_pct": premissas_dcf_operacional.get("g_terminal"),
        "margem_ebit_mediana_pct": margem_vetor[0] if margem_vetor else None,
        "historico_anos_usados": premissas_dcf_operacional.get("historico_anos_usados"),
        "fonte": (
            "histórico real (yfinance income_stmt/cashflow, mediana/fade - ver docstring de "
            "data/coordenador_central/premissas_operacional.py) - NUNCA um número de research."
        ),
    }


# Gate de fidelidade de premissas/projeções (Fase 3, módulo M3,
# 2026-12-14, ver data/research/resumir.py:verificar_e_filtrar_premissas
# e data/research/qualidade_premissas.py) - cada publicação gravada em
# research_premissas DEPOIS desta missão carrega, dentro da própria
# coluna jsonb `projecoes` (sob a chave reservada "_gate" - nenhuma
# coluna/tabela nova foi criada), o veredito por item (VERIFICADA/
# PARCIALMENTE_SUSTENTADA/NAO_SUSTENTADA/CONTRADITORIA) que o gate deu
# pra cada premissa/projeção/risco extraído. Regra do Rodrigo: só
# VERIFICADA entra automaticamente nesta comparação - PARCIALMENTE_
# SUSTENTADA fica pendente de revisão humana (nunca tratada como
# confirmada por este consumidor automático); linha SEM metadado de gate
# (gravada antes desta migração de comportamento existir, ou por algum
# caminho que não passou pelo gate) é tratada como status DESCONHECIDO -
# conservador de propósito, nunca assume VERIFICADA por omissão.
_STATUS_AUTOMATICO = "VERIFICADA"


def _valor_verificado(valor_bruto, gate_entrada) -> object | None:
    """Repassa `valor_bruto` pra exibição automática SÓ quando o gate
    classificou aquele campo específico como VERIFICADA - None (omitido,
    nunca um valor não confirmado) em qualquer outro caso (PARCIALMENTE_
    SUSTENTADA, rejeitado, ou sem metadado de gate nenhum)."""
    if not isinstance(gate_entrada, dict):
        return None
    if gate_entrada.get("status") != _STATUS_AUTOMATICO:
        return None
    return valor_bruto


def _estimativas_externas_identificadas(linhas_research: list) -> list:
    """Uma entrada por publicação já estruturada em research_premissas
    pro ticker (texto livre extraído por IA de cada relatório, ver
    data/research/resumir.py) - só REORGANIZA o que já está salvo, zero
    cálculo/inferência nova. Cada campo aqui é o que a CASA mencionou no
    relatório dela, nunca um número do modelo.

    Desde a Fase 3/M3 (2026-12-14), cada campo (projeções e premissas) só
    aparece aqui se o gate de verificação (ver comentário de
    _STATUS_AUTOMATICO acima) classificou aquele item ESPECÍFICO como
    VERIFICADA - um item PARCIALMENTE_SUSTENTADO continua salvo em
    research_premissas (pra revisão humana futura, ver gate_detalhe), mas
    nunca aparece nesta lista automática."""
    estimativas = []
    for linha in linhas_research or []:
        projecoes = linha.get("projecoes") or {}
        gate = projecoes.get("_gate") or {}
        gate_projecoes = gate.get("projecoes") or {}
        # premissas (text[]) não carregam o gate inline (são só string) -
        # o detalhe por item fica em gate["premissas"], casado pelo TEXTO
        # (mesma string que está na lista 'premissas' da linha - único elo
        # disponível sem precisar de uma coluna nova/estruturada).
        gate_premissas_por_texto = {e.get("texto"): e for e in (gate.get("premissas") or [])}
        premissas_verificadas = [
            p for p in (linha.get("premissas") or [])
            if gate_premissas_por_texto.get(p, {}).get("status") == _STATUS_AUTOMATICO
        ]
        estimativas.append({
            "casa": linha.get("casa"),
            "data_publicacao": linha.get("data_publicacao"),
            "crescimento_ou_receita_mencionado": _valor_verificado(projecoes.get("receita"), gate_projecoes.get("receita")),
            "margem_ebitda_mencionada": _valor_verificado(projecoes.get("ebitda_margem"), gate_projecoes.get("ebitda_margem")),
            "lucro_mencionado": _valor_verificado(projecoes.get("lucro"), gate_projecoes.get("lucro")),
            "premissas_texto": premissas_verificadas,
            "recomendacao": linha.get("recomendacao"),
            "link": linha.get("link"),
        })
    return estimativas


def comparar_premissas_research_vs_modelo(ticker: str, premissas_dcf_operacional: dict | None = None) -> dict:
    """Compara, SÓ PRA EXIBIÇÃO (nunca altera nenhum número do DCF), o
    que o research mencionou sobre crescimento/margem/lucro pro ticker
    (`research_premissas`, extraído por IA de relatórios reais - ver
    data/research/resumir.py) com o que `montar_premissas_dcf_
    operacional` já derivou do histórico real (yfinance). As duas
    fontes são rotuladas de forma explícita e nunca uma é dita "melhor"
    que a outra:
    - `dado_historico_observado`: o vetor/escalar que O MODELO já
      calculou a partir de demonstrações financeiras reais.
    - `estimativa_externa_identificada`: o que uma casa de research
      mencionou em texto livre (pode ter 0, 1 ou várias publicações).

    `disponivel` refere-se EXCLUSIVAMENTE a research_premissas ter (ou
    não) alguma linha pro ticker - é a regra inegociável desta função:
    research_premissas está quase vazia hoje (esperado), então o caso
    mais comum É `disponivel=False` com motivo explícito ("nenhuma
    publicação com premissas extraídas pra este ticker ainda"), NUNCA
    inventando uma "ausência" como se fosse um dado real coletado.
    `dado_historico_observado` pode estar presente mesmo com
    `disponivel=False` (o modelo pode ter rodado mesmo sem cobertura de
    research) - os dois são independentes.

    Nunca lança exceção: falha de banco (research_premissas fora do ar)
    é um estado explícito no retorno, mesmo padrão do resto do projeto
    (ver data/research/comparador.py)."""
    ticker = (ticker or "").strip().upper()
    historico_observado = _dado_historico_observado(premissas_dcf_operacional)

    try:
        linhas = listar_premissas(tickers=[ticker])
    except Exception as exc:
        return {
            "disponivel": False,
            "ticker": ticker,
            "motivo": f"consulta a research_premissas falhou de forma inesperada: {exc!r}",
            "dado_historico_observado": historico_observado,
            "estimativa_externa_identificada": [],
        }

    if linhas is None:
        return {
            "disponivel": False,
            "ticker": ticker,
            "motivo": "banco de research (research_premissas) indisponível nesta checagem.",
            "dado_historico_observado": historico_observado,
            "estimativa_externa_identificada": [],
        }

    if not linhas:
        return {
            "disponivel": False,
            "ticker": ticker,
            "motivo": (
                "nenhuma publicação de research com premissas/projeções extraídas por IA pra este "
                "ticker ainda (research_premissas sem linhas pra este ativo - biblioteca ainda está "
                "quase vazia no geral, isso é esperado nesta fase, não um erro)."
            ),
            "dado_historico_observado": historico_observado,
            "estimativa_externa_identificada": [],
        }

    estimativas = _estimativas_externas_identificadas(linhas)
    return {
        "disponivel": True,
        "ticker": ticker,
        "n_publicacoes_com_premissas": len(estimativas),
        "dado_historico_observado": historico_observado,
        "estimativa_externa_identificada": estimativas,
        "nota_metodologica": (
            "Comparação lado a lado apenas, pra eventual exibição na UI - nenhum valor aqui "
            "substitui ou alimenta o cálculo do DCF operacional (regra do Rodrigo: a IA nunca "
            "modifica diretamente o resultado matemático; research vira SUGESTÃO a ser validada por "
            "humano, nunca insumo automático). 'dado_historico_observado' é o que o modelo mediu do "
            "histórico real da empresa; 'estimativa_externa_identificada' é o que casas de research "
            "mencionaram em texto - naturezas diferentes, nenhuma rotulada como mais correta."
        ),
    }


# ============================================================================
# 3ª fonte: premissa implícita de MERCADO (Fase 3, módulo M4, 2026-12-15 -
# reverse DCF). `comparar_premissas_research_vs_modelo` acima já
# contrasta 2 fontes ("o que o modelo mediu do histórico real" x "o que
# research mencionou em texto"); esta função IRMÃ (não uma modificação
# da função acima - reaproveitada sem alterar seu contrato, chamada
# existente, nem o teste existente) acrescenta uma 3ª, sem hierarquia
# entre as três: "o que o PREÇO DE MERCADO de hoje já embute", resolvido
# por bisseção nos dois motores de DCF (data/coordenador_central/
# dcf.py:resolver_crescimento_implicito no motor agregado -> crescimento
# perpétuo implícito; data/coordenador_central/
# dcf_operacional.py:resolver_margem_ebit_implicita no motor operacional
# -> margem EBIT implícita).
#
# POR QUE FUNÇÃO IRMÃ, NÃO EXTENSÃO DA FUNÇÃO ACIMA: `comparar_premissas_
# research_vs_modelo` já tem contrato e testes próprios (ver
# tests/test_premissas_operacional.py) e é chamada direto por
# data/coordenador_central/fluxos.py:_anexar_comparacao_research_dcf -
# mudar o retorno dela adicionaria uma chave nova sem quebrar nada hoje,
# mas arriscaria regressão em qualquer consumidor futuro que faça
# asserção estrita de chaves. Seguindo o MESMO padrão já usado neste
# módulo (calcular_cenarios_dcf_operacional/calcular_sensibilidade_dcf_
# operacional são funções irmãs sobre calcular_dcf_operacional, nunca
# parâmetros novos na função original) - esta função REAPROVEITA
# comparar_premissas_research_vs_modelo por dentro (zero duplicação de
# lógica de research) e só acrescenta a 3ª chave por cima.
#
# POR QUE O REVERSE NUNCA MEXE EM g_terminal/crescimento_receita DO
# MOTOR OPERACIONAL: `montar_premissas_dcf_operacional` (acima, item 1
# da docstring do módulo) REAPROVEITA o MESMO g_terminal já resolvido
# pelo motor agregado - nunca recalcula CAPM/crescimento por conta
# própria. Se o reverse operacional também resolvesse um g_terminal/
# crescimento implícito PRÓPRIO (em vez de margem EBIT), o "crescimento
# implícito de mercado" apurado pelos DOIS motores colidiria: duas
# respostas potencialmente diferentes pra mesma pergunta ("que
# crescimento perpétuo o mercado embute?"), quando na real arquitetura
# do projeto só existe UM g_terminal por ticker (o do motor agregado,
# reaproveitado). Por isso o reverse operacional resolve margem EBIT -
# um parâmetro que só existe no motor operacional, sem equivalente no
# agregado - e os dois resultados são complementares, não concorrentes.
# ============================================================================

def comparar_premissas_tres_fontes(
    ticker: str,
    premissas_dcf_operacional: dict | None = None,
    premissas_dcf_agregado: dict | None = None,
    preco_atual=None,
) -> dict:
    """Estende `comparar_premissas_research_vs_modelo` (reaproveitada
    por dentro, sem alterar seu contrato) com uma 3ª fonte,
    `premissa_implicita_mercado` - o crescimento perpétuo implícito
    (motor agregado, via `data.coordenador_central.dcf.
    resolver_crescimento_implicito`) e a margem EBIT implícita (motor
    operacional, via `data.coordenador_central.dcf_operacional.
    resolver_margem_ebit_implicita`) que fariam o preço-alvo de cada
    motor bater com `preco_atual` (preço de mercado REAL de hoje -
    NUNCA um preço-alvo do próprio modelo).

    3 rótulos SEM hierarquia (nenhuma fonte é "melhor" que outra - ver
    `rotulos` no retorno):
      - `dado_historico_observado`  -> "Modelo calcula (histórico real)"
      - `premissa_implicita_mercado` -> "Mercado implica (preço atual)"
      - `estimativa_externa_identificada` -> "Research sugere (texto IA)"

    `premissas_dcf_agregado` (opcional): o dict de premissas JÁ
    construído por `premissas_automaticas.montar_premissas_dcf` (ou
    `montar_premissas_automaticas`) pro MESMO ticker - necessário só
    pro reverse do motor AGREGADO; quando ausente ou bloqueado
    (`motivo_bloqueio`, ex.: banco/seguradora - nunca passa pelo motor
    DCF_FCFF, ver valuation_setorial.py:metodo_adequado), o lado
    agregado da premissa implícita de mercado vem `disponivel=False`
    com motivo explícito, sem tentar bisseção nenhuma.

    `premissas_dcf_operacional` segue a MESMA regra pro lado operacional
    (reaproveitado também por `comparar_premissas_research_vs_modelo`
    pra `dado_historico_observado` - já vem bloqueado/`None` pra banco/
    seguradora, ver `montar_premissas_dcf_operacional`).

    Nunca lança exceção: qualquer falha inesperada num dos dois reverses
    vira `disponivel=False` com motivo, nunca derruba a comparação
    inteira (mesmo padrão de robustez do resto deste módulo)."""
    comparacao = comparar_premissas_research_vs_modelo(ticker, premissas_dcf_operacional)
    preco_num = _num(preco_atual)

    crescimento_implicito = None
    margem_implicita = None
    if preco_num is None or preco_num <= 0:
        motivo_sem_preco = "preço de mercado atual ausente ou não positivo - premissa implícita de mercado não calculada."
        crescimento_implicito = {"disponivel": False, "motivo": motivo_sem_preco}
        margem_implicita = {"disponivel": False, "motivo": motivo_sem_preco}
    else:
        if not isinstance(premissas_dcf_agregado, dict):
            crescimento_implicito = {
                "disponivel": False,
                "motivo": "premissas do motor agregado (dcf.py) não foram fornecidas a esta comparação.",
            }
        elif premissas_dcf_agregado.get("motivo_bloqueio"):
            crescimento_implicito = {
                "disponivel": False,
                "motivo": "motor agregado bloqueado para este ticker (ex.: banco/seguradora, fora do DCF_FCFF) - " + str(premissas_dcf_agregado["motivo_bloqueio"]),
            }
        else:
            try:
                crescimento_implicito = resolver_crescimento_implicito(premissas_dcf_agregado, preco_num)
            except Exception as exc:
                crescimento_implicito = {"disponivel": False, "motivo": f"reverse do motor agregado falhou de forma inesperada: {exc!r}"}

        if not isinstance(premissas_dcf_operacional, dict):
            margem_implicita = {
                "disponivel": False,
                "motivo": "premissas do motor operacional (dcf_operacional.py) não foram fornecidas a esta comparação.",
            }
        elif premissas_dcf_operacional.get("motivo_bloqueio"):
            margem_implicita = {
                "disponivel": False,
                "motivo": "motor operacional bloqueado para este ticker (ex.: banco/seguradora, fora do FCFF bottom-up) - " + str(premissas_dcf_operacional["motivo_bloqueio"]),
            }
        else:
            try:
                margem_implicita = resolver_margem_ebit_implicita(premissas_dcf_operacional, preco_num)
            except Exception as exc:
                margem_implicita = {"disponivel": False, "motivo": f"reverse do motor operacional falhou de forma inesperada: {exc!r}"}

    premissa_implicita_mercado = {
        "disponivel": bool((crescimento_implicito or {}).get("disponivel") or (margem_implicita or {}).get("disponivel")),
        "preco_mercado_usado": preco_num,
        "crescimento_terminal_implicito_motor_agregado": crescimento_implicito,
        "margem_ebit_implicita_motor_operacional": margem_implicita,
        "fonte": (
            "bisseção sobre os motores de DCF já existentes (data/coordenador_central/dcf.py e "
            "dcf_operacional.py), achando o parâmetro que faz o preço-alvo do modelo bater com o preço de "
            "mercado REAL de hoje - NUNCA um número de research nem uma re-estimativa do histórico."
        ),
    }

    resultado = dict(comparacao)
    resultado["premissa_implicita_mercado"] = premissa_implicita_mercado
    resultado["rotulos"] = {
        "dado_historico_observado": "Modelo calcula (histórico real)",
        "premissa_implicita_mercado": "Mercado implica (preço atual)",
        "estimativa_externa_identificada": "Research sugere (texto IA)",
    }
    resultado["nota_metodologica"] = (
        str(comparacao.get("nota_metodologica") or "")
        + " 'premissa_implicita_mercado' (3ª fonte, Fase 3/M4) é o parâmetro que faria o preço-alvo do "
        "modelo bater com o preço de mercado de hoje - resolvido por bisseção, nunca um valor digitado ou "
        "presumido. As 3 fontes respondem perguntas DIFERENTES (o que o histórico real sustenta, o que o "
        "mercado já precifica, o que casas de research mencionam em texto) - nenhuma é rotulada como mais "
        "correta que as outras duas; 'sem solução' num dos dois motores (guard matemático - ex.: "
        "crescimento perpétuo implícito negativo no agregado, ou patrimônio nunca positivo dentro do "
        "intervalo plausível de margem no operacional) é um resultado VÁLIDO, não um erro."
    )
    return resultado

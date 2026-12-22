# -*- coding: utf-8 -*-
"""Fluxos de alto nível do Coordenador Central - o que a UI (ver
ui/coordenador_tab.py) chama. Cada fluxo grava 1 linha de execução
ANTES de rodar qualquer especialista e ATUALIZA ao final (nunca grava só
no fim - se o processo cair no meio, fica rastro de que começou, ver
data/coordenador_central/persistencia.py).

Fluxo A - analisar_ticker: visão agregada de 1 ticker.
Fluxo B - comparar_casas: comparação entre casas de research + as
publicações originais que sustentam cada posição.
Fluxo C - identificar_catalisadores: eventos que podem mover o papel.

Encadeamento real (Fluxo B): só aciona memoria_research se o comparador
já indicou que existe pelo menos 1 casa cobrindo o ticker - sem isso,
memoria_research(ticker=X) sempre devolveria zero resultado (mesma
fonte de dado do comparador) e só gastaria uma chamada sem benefício."""

import time

import config
from data import market_researcher
from data.coordenador_central import consolidacao, executor, persistencia, premissas_automaticas
from data.coordenador_central import indicadores_setoriais
from data.coordenador_central import premissas_operacional as premissas_operacional_automatico
from data.coordenador_central import qualidade_contabil
from data.coordenador_central import sintese_ia as sintese_ia_comite
from data.coordenador_central.dcf import resolver_crescimento_implicito
from data.coordenador_central.dcf_operacional import calcular_dcf_operacional, resolver_margem_ebit_implicita

# Achado real (auditoria híbrida 2026-11-13, teste ponta a ponta com
# PETR4 sem mock de rede): o timeout PADRÃO do executor (30s, ver
# executor.py:_TIMEOUT_PADRAO_SEG) é curto demais pra 2 dos 6
# especialistas deste grupo em cache frio - analise_ticker (via
# market_researcher.historico_fundamentos -> earnings_reviewer.
# serie_historica_br) e resultados_corporativos (via earnings_reviewer.
# montar_nota_br) baixam o ZIP consolidado ITR/DFP/DFC da CVM (todas as
# companhias de 1 ano, não só o ticker pedido) quando o ano ainda não
# está no cache de @st.cache_data do processo - medido em 138,7s
# ISOLADO (sem concorrência) nesta auditoria, bem acima de 30s; a
# soma sequencial dos 5 sub-blocos de analise_ticker (linha_valuation +
# contexto_ticker + cobertura_cruzada_casas + historico_fundamentos +
# comparaveis_setor) isolada ficou perto de 176s, e rodando em
# PARALELO com resultados_corporativos/comparador de verdade (mesma
# rodada do executor, contenção real de CPU no parsing do ZIP/CSV da
# CVM via pandas) excedeu 180s numa 2a medição - a contenção entre
# threads de Python num parse pesado de CSV (GIL) é real, não só
# espera de rede. Com o timeout padrão (ou mesmo um teto justo com a
# pior medição isolada), analise_ticker e resultados_corporativos
# timeoutam quase sempre em cache frio (ex: 1a execução do dia, ou
# primeiro ticker de um ano fiscal ainda não baixado na rodada do
# Comitê Noturno) - não é falha real da fonte, é o timeout cortando
# uma chamada que terminaria com sucesso. 240s dá margem sobre a pior
# medição (176s isolado + contenção real observada) sem comprometer o
# orçamento da rodada noturna (até 20 tickers sequenciais, 120min de
# limite no workflow - ver .github/workflows/comite-noturno.yml).
# Os outros 4 especialistas deste grupo (comparador/memoria_research/
# noticias/catalisadores) retornam em segundos quando NÃO há
# contenção de CPU concorrente (medido isoladamente: <14s cada) - dar
# a eles o mesmo teto maior não os atrasa (o teto só importa pra quem
# de fato demora ou for afetado pela contenção), só evita que um
# especialista lento-mas-saudável seja classificado como indisponível.
# Teto por GRUPO (não por especialista individual) porque todos rodam
# em paralelo no mesmo ThreadPoolExecutor (ver executor.
# executar_varios) - o teto mais alto nunca soma tempo de espera
# quando todos respondem rápido.
#
# Limitação residual, documentada (não escondida): mesmo com 240s,
# contenção de CPU real entre threads concorrentes (parsing pesado de
# CSV da CVM) pode em tese ainda empurrar analise_ticker/comparador
# além do teto num ambiente com CPU muito restrita - este ajuste
# resolve o caso medido (timeout cortando uma chamada que terminaria
# com sucesso em cache frio comum), não garante sucesso sob qualquer
# contenção de CPU extrema do host.
_TIMEOUT_GRUPO_PRINCIPAL_SEG = 240


def _especialista_pulado(especialista_id: str, motivo: str) -> dict:
    """Resultado no mesmo formato de executor.py, mas sem rodar nada -
    usado quando um fluxo decide, com base no resultado de outro
    especialista, que não vale a pena acionar este (ver comparar_casas)."""
    return {
        "id": especialista_id, "execucao_id": None, "disponivel": True,
        "resumo": motivo, "evidencias": [], "motivo_indisponivel": None,
        "duracao_ms": 0, "erro_tecnico": None, "dados": None, "pulado": True,
    }


def _registrar_execucoes(analise_id: str, resultados: dict) -> bool:
    """Persiste apenas especialistas realmente acionados; itens pulados não
    entram na taxa de sucesso. False sinaliza perda de telemetria."""
    persistidos = True
    for especialista_id, resultado in resultados.items():
        if resultado.get("pulado"):
            continue
        ok = persistencia.registrar_execucao_especialista(analise_id, especialista_id, resultado)
        persistidos = bool(ok) and persistidos
    return persistidos


def _status_fluxo(resultados: dict, telemetria_ok: bool) -> str:
    """CONCLUIDA somente quando pelo menos um especialista foi acionado,
    todos responderam e a telemetria foi persistida; ausência de execução
    real ou indisponibilidade documentada vira PARCIAL."""
    acionados = [r for r in resultados.values() if not r.get("pulado")]
    todos_disponiveis = bool(acionados) and all(bool(r.get("disponivel")) for r in acionados)
    return "CONCLUIDA" if todos_disponiveis and telemetria_ok else "PARCIAL"


def _concluir_com_erro(analise_id: str, exc: Exception, duracao_ms: int = None) -> None:
    persistencia.concluir_analise(analise_id, "ERRO", None, erro=repr(exc), duracao_ms=duracao_ms)


def _concluir_fluxo(analise_id: str, consolidado: dict, resultados: dict, telemetria_ok: bool, duracao_ms: int) -> None:
    """Finaliza o fluxo e não anuncia CONCLUIDA se a gravação do resultado falhar."""
    status = _status_fluxo(resultados, telemetria_ok)
    consolidado["status_execucao"] = status
    persistida = persistencia.concluir_analise(analise_id, status, consolidado, duracao_ms=duracao_ms)
    consolidado["persistencia_analise_ok"] = bool(persistida)
    if not persistida:
        consolidado["status_execucao"] = "PARCIAL"


def _moeda_normalizada(valor) -> str | None:
    """Normaliza apenas aliases inequívocos; moeda desconhecida não é presumida."""
    texto = str(valor or "").strip().upper()
    aliases = {
        "BRL": "BRL", "REAL": "BRL", "REAIS": "BRL", "R$": "BRL",
        "USD": "USD", "US$": "USD", "DOLAR": "USD", "DÓLAR": "USD",
    }
    return aliases.get(texto)


def _anexar_premissas_dcf(resultados: dict, premissas_usuario: dict | None, ticker: str = "") -> None:
    """Combina taxas manuais com dados observados e dívida líquida reportada
    - OU, quando nenhuma premissa manual foi informada, monta premissas
    100% automáticas (ver abaixo). FCF e valor de mercado/cotação vêm dos
    fundamentos do yfinance. Para dívida líquida, prioriza o balanço
    consolidado da CVM (valores já convertidos pelo Earnings Reviewer para
    reais absolutos) quando a moeda reportada coincide com a moeda da
    cotação. Só usa EBITDA × alavancagem do yfinance como fallback
    explícito quando a moeda também está confirmada. Nunca mistura moedas
    nem trata FCF YTD como TTM.

    `premissas_usuario is None` (2026-11-29, premissas automáticas sempre
    presentes): nenhum analista digitou nada - caminho real de
    jobs/comite_noturno.py (nunca passa premissas_dcf) e da UI quando o
    analista não marca "Calcular DCF". Antes desta missão, isso deixava
    `dados["premissas_dcf"]` ausente e model_builder era marcado "pulado"
    (ver analisar_ticker) - toda análise persistida ficava sem preço-alvo
    próprio. Agora monta as premissas automaticamente (CAPM + crescimento
    sustentável, ver data/coordenador_central/premissas_automaticas.py),
    escolhendo DCF de FCFF ou P/VP Gordon pelo setor (mesma classificação
    de valuation_setorial.metodo_adequado) - nunca um número ad-hoc por
    ticker, e `motivo_bloqueio` real quando o dado necessário faltar (com
    `tipo_bloqueio` distinguindo dado ausente de rejeição do modelo - ver
    analisar_ticker, que usa esse campo pro gate de status)."""
    analise = resultados.get("analise_ticker") or {}
    dados = analise.get("dados") or {}
    fundamentos = dados.get("fundamentos") or {}

    if premissas_usuario is None:
        automatico = premissas_automaticas.montar_premissas_automaticas(
            ticker, fundamentos, fundamentos.get("setor"), config.IBOVESPA_SETORES.get((ticker or "").upper()),
        )
        dados["premissas_dcf"] = automatico["premissas"]
        analise["dados"] = dados
        resultados["analise_ticker"] = analise
        return
    fcf = fundamentos.get("fluxo_caixa_livre")
    ebitda = fundamentos.get("ebitda")
    alavancagem = fundamentos.get("divida_liquida_ebitda")
    preco = fundamentos.get("preco")
    valor_mercado = fundamentos.get("valor_mercado")
    moeda_cotacao = fundamentos.get("moeda")
    moeda_fonte = fundamentos.get("moeda_fonte")
    moeda_base = _moeda_normalizada(moeda_cotacao)
    moeda_fundamentos = _moeda_normalizada(moeda_fonte)
    moeda_yfinance_compativel = bool(moeda_base and moeda_fundamentos and moeda_base == moeda_fundamentos)

    resultado_earnings = resultados.get("resultados_corporativos") or {}
    nota_earnings = resultado_earnings.get("dados") or {}
    bfc = nota_earnings.get("balanco_fluxo_caixa") or {}
    moeda_cvm = _moeda_normalizada(nota_earnings.get("moeda"))
    divida_cvm = bfc.get("divida_liquida_atual")
    cvm_compativel = bool(moeda_base and moeda_cvm and moeda_base == moeda_cvm)

    try:
        divida_liquida = None
        origem_divida = None
        fonte_divida = None
        if cvm_compativel and isinstance(divida_cvm, (int, float)) and not isinstance(divida_cvm, bool):
            divida_liquida = float(divida_cvm)
            origem_divida = "CVM — balanço patrimonial consolidado"
            fonte_divida = (
                f"CVM ITR {nota_earnings.get('periodo_label') or nota_earnings.get('dt_referencia') or 'período não informado'}"
            )
        elif moeda_yfinance_compativel and ebitda is not None and alavancagem is not None:
            divida_liquida = float(ebitda) * float(alavancagem)
            origem_divida = "Estimativa — EBITDA × dívida líquida/EBITDA"
            fonte_divida = "yfinance — fundamentos e indicador de alavancagem"
        acoes = (
            float(valor_mercado) / float(preco)
            if moeda_yfinance_compativel and valor_mercado is not None
            and preco is not None and float(preco) > 0 else None
        )
        campos = {
            "fcf_base": fcf if moeda_yfinance_compativel else None,
            "crescimento_fcf_otimista": float(premissas_usuario["crescimento_fcf_otimista"]) / 100,
            "crescimento_fcf_base": float(premissas_usuario["crescimento_fcf_base"]) / 100,
            "crescimento_fcf_pessimista": float(premissas_usuario["crescimento_fcf_pessimista"]) / 100,
            "wacc": float(premissas_usuario["wacc"]) / 100,
            "g_terminal": float(premissas_usuario["g_terminal"]) / 100,
            "divida_liquida": divida_liquida,
            "acoes": acoes,
            "moeda": moeda_cotacao,
            "origem_divida_liquida": origem_divida,
            "fonte_divida_liquida": fonte_divida,
            "motivo_bloqueio": None if moeda_yfinance_compativel else (
                f"Moeda de origem dos fundamentos ({moeda_fonte or 'não informada'}) não foi confirmada "
                f"como igual à moeda da cotação ({moeda_cotacao or 'não informada'}); conversão não é presumida."
            ),
            "fonte_premissas": (
                "FCF, valor de mercado, cotação e moeda: yfinance; "
                f"dívida líquida: {'estimativa — ' if origem_divida == 'Estimativa — EBITDA × dívida líquida/EBITDA' else ''}{fonte_divida or 'indisponível por falta de dado/moeda compatível'}; "
                "taxas de crescimento e WACC: premissas manuais do usuário."
            ),
            "data_base": str(
                nota_earnings.get("dt_referencia")
                if origem_divida == "CVM — balanço patrimonial consolidado"
                else fundamentos.get("consultado_em") or ""
            ),
        }
    except (KeyError, TypeError, ValueError, OverflowError):
        return
    dados["premissas_dcf"] = campos
    analise["dados"] = dados
    resultados["analise_ticker"] = analise


def _anexar_sintese_ia(consolidado: dict, ticker: str) -> None:
    """Camada híbrida OPT-IN (missão "PREGÃO 2.1", 2026-11-13) - chamada
    de IA real (Groq) só quando `sintese_ia=True` é explicitamente
    pedido (ver analisar_ticker). Anexa 2 chaves novas e ADITIVAS ao
    consolidado (nunca substitui nem recalcula nada que já exista nele -
    consolidacao.consolidar() continua 100% determinístico):

    - 'sintese_qualitativa_research_ia': o que as casas de research
      monitoradas estão dizendo sobre o ticker (data/market_researcher.py:
      sintese_qualitativa_research) - lê research_itens/research_premissas
      JÁ coletados, nunca uma fonte nova.
    - 'sintese_divergencia_comite_ia': o porquê da convergência/
      divergência entre os especialistas do próprio Comitê (data/
      coordenador_central/sintese_ia.py:sintetizar_leitura_comite) - lê
      os pareceres/números JÁ calculados por este módulo, nunca os
      recalcula.

    Qualquer falha (Groq indisponível, Supabase fora do ar, exceção
    inesperada) nunca derruba o fluxo - vira {'disponivel': False,
    'motivo': ...} explícito, exatamente como as demais seções do
    consolidado quando uma fonte falha."""
    try:
        consolidado["sintese_qualitativa_research_ia"] = market_researcher.sintese_qualitativa_research(ticker)
    except Exception as exc:
        print(f"[fluxos] _anexar_sintese_ia: sintese_qualitativa_research falhou: {exc!r}")
        consolidado["sintese_qualitativa_research_ia"] = {"disponivel": False, "motivo": f"falha inesperada: {exc!r}"}
    try:
        consolidado["sintese_divergencia_comite_ia"] = sintese_ia_comite.sintetizar_leitura_comite(consolidado)
    except Exception as exc:
        print(f"[fluxos] _anexar_sintese_ia: sintetizar_leitura_comite falhou: {exc!r}")
        consolidado["sintese_divergencia_comite_ia"] = {"disponivel": False, "motivo": f"falha inesperada: {exc!r}"}


def _anexar_dcf_operacional(consolidado: dict, resultados: dict, ticker: str) -> None:
    """Camada ADITIVA (2026-12-11/14, missão "integração DCF operacional"
    - docs/auditoria-valuation-institucional-nucleo-dcf-wacc-20261211.md,
    achado 2 da seção 3): roda o motor de projeção REAL de demonstrações
    (data/coordenador_central/dcf_operacional.py:calcular_dcf_
    operacional) alimentado automaticamente (ver data/coordenador_
    central/premissas_operacional.py) em CIMA do que já foi calculado -
    NUNCA substitui model_builder/valuation_reviewer (que continuam
    rodando o motor agregado de sempre, dcf.py), só acrescenta a chave
    'dcf_operacional' ao consolidado, com o preço-alvo do motor
    operacional e a divergência percentual contra o preço-alvo-base do
    motor agregado já calculado (pedido 2.2.4: tornar visível/explicável
    quando os dois motores discordam pra um ticker real - UI dedicada
    fica pra depois, mas o DADO já passa a existir em todo
    analisar_ticker).

    Reaproveita o `premissas_dcf` JÁ montado por `_anexar_premissas_dcf`
    acima (mesma Ke/g, zero segunda chamada a data.macro/CAPM - ver
    docstring de premissas_operacional.py) - só busca histórico anual
    real NOVO (yfinance income_stmt/cashflow, via data/prices.py:
    obter_historico_financeiro_anual, cacheada) pra derivar os 5 vetores.
    Isso é UMA chamada de rede adicional por ticker nesta função (não
    existia antes desta missão) - mais leve que o ZIP da CVM (comentário
    acima sobre _TIMEOUT_GRUPO_PRINCIPAL_SEG), mas ainda assim uma
    chamada nova; qualquer falha/timeout vira 'disponivel': False aqui
    dentro (try/except), nunca propaga nem derruba o resto do fluxo -
    mesmo padrão de robustez de _anexar_sintese_ia acima.

    `metodo_adequado` já filtra instituições financeiras/seguradoras
    (sem EBIT tradicional) dentro de premissas_operacional.py - essas
    sempre voltam bloqueadas aqui (disponivel=False, motivo explícito),
    nunca uma exceção."""
    try:
        analise = resultados.get("analise_ticker") or {}
        dados_analise = analise.get("dados") or {}
        fundamentos = dados_analise.get("fundamentos") or {}
        premissas_dcf = dados_analise.get("premissas_dcf")
        premissas_op = premissas_operacional_automatico.montar_premissas_dcf_operacional(
            ticker, fundamentos, premissas_dcf,
        )
        # Achado real desta validação (Fase 2, 2026-12-14, bateria com
        # ITUB4): quando premissas_op vem BLOQUEADO (ex: banco/seguradora,
        # guard de inconsistência de receita vs EBITDA, histórico
        # insuficiente), o dict só tem 'motivo_bloqueio' - nenhum dos
        # ESCALARES/VETORES que calcular_dcf_operacional exige. Chamar
        # calcular_dcf_operacional direto nesse caso SEMPRE devolvia o
        # texto genérico "Premissas operacionais insuficientes; nenhuma
        # taxa foi presumida." (ver data/coordenador_central/
        # dcf_operacional.py:ESCALARES/VETORES) em vez do motivo REAL e
        # específico que premissas_operacional.py já tinha calculado -
        # violava a regra do projeto de bloqueio sempre vir com motivo
        # claro (nunca um texto genérico escondendo a causa real).
        # Curto-circuita aqui: motivo_bloqueio já é definitivo, zero
        # chamada a calcular_dcf_operacional quando ele existe.
        if premissas_op.get("motivo_bloqueio"):
            resultado = {
                "disponivel": False,
                "metodo": "DCF operacional de 5 anos + Gordon Growth",
                "motivo": premissas_op["motivo_bloqueio"],
                "tipo_bloqueio": premissas_op.get("tipo_bloqueio"),
                "campos_faltantes": [],
                "projecao": [],
            }
        else:
            resultado = calcular_dcf_operacional(premissas_op, preco_atual=fundamentos.get("preco"))

        preco_alvo_agregado = (
            (((resultados.get("model_builder") or {}).get("dados") or {}).get("cenarios") or {})
            .get("base", {})
            .get("preco_alvo")
        )
        divergencia_pct = None
        if (
            resultado.get("disponivel")
            and isinstance(preco_alvo_agregado, (int, float)) and not isinstance(preco_alvo_agregado, bool)
            and preco_alvo_agregado
        ):
            divergencia_pct = (resultado["preco_alvo"] / preco_alvo_agregado - 1) * 100
        resultado["preco_alvo_motor_agregado"] = preco_alvo_agregado
        resultado["divergencia_vs_motor_agregado_pct"] = divergencia_pct
        resultado["alertas_qualidade"] = _alertas_qualidade_contabil(ticker)
        consolidado["dcf_operacional"] = resultado
        consolidado["reverse_dcf"] = _reverse_dcf(premissas_dcf, premissas_op, fundamentos.get("preco"))
        _anexar_comparacao_research_dcf(consolidado, premissas_op, ticker)
    except Exception as exc:
        print(f"[fluxos] _anexar_dcf_operacional: falha inesperada: {exc!r}")
        consolidado["dcf_operacional"] = {"disponivel": False, "motivo": f"falha inesperada: {exc!r}"}
        motivo_reverse = f"motor operacional falhou antes do reverse DCF: {exc!r}"
        consolidado["reverse_dcf"] = {
            "preco_mercado_usado": None,
            "crescimento_terminal_implicito_motor_agregado": {"disponivel": False, "motivo": motivo_reverse},
            "margem_ebit_implicita_motor_operacional": {"disponivel": False, "motivo": motivo_reverse},
            "fonte": None,
        }


def _reverse_dcf(premissas_dcf: dict | None, premissas_op: dict | None, preco_atual) -> dict:
    """Camada ADITIVA (Reverse DCF, missão "Visão 360 - expor dados
    ocultos", 2026-12-18): que crescimento perpétuo (motor agregado) e
    que margem EBIT (motor operacional) o MERCADO já embute no preço de
    hoje? As duas funções que resolvem isso (data/coordenador_central/
    dcf.py:resolver_crescimento_implicito, data/coordenador_central/
    dcf_operacional.py:resolver_margem_ebit_implicita) já existiam
    prontas, testadas e documentadas (Fase 3/M4, 2026-12-15) - só eram
    chamadas dentro de premissas_operacional.comparar_premissas_
    tres_fontes e em teste, nunca no pipeline automático/UI (achado da
    auditoria que originou esta missão).

    Reaproveita `premissas_dcf`/`premissas_op` JÁ calculados nesta MESMA
    análise (zero chamada de rede nova) - chama diretamente as duas
    funções de reverse em vez de `comparar_premissas_tres_fontes`
    (que também existe pronta) de propósito: aquela função reaproveita
    `comparar_premissas_research_vs_modelo` por dentro, o que bateria de
    novo em research_premissas/Supabase NA MESMA análise (já consultado
    uma vez por `_anexar_comparacao_research_dcf` abaixo) só pra extrair
    a 3a fonte - esta função evita essa 2a consulta.

    'Sem solução' dentro do intervalo plausível (ambas as funções já
    retornam isso como resultado VÁLIDO, documentado, nunca um erro) é
    simplesmente repassado como veio - esta função nunca reinterpreta
    nem esconde esse caso. Protegida por try/except em cada lado,
    independentemente - um motor falhar não derruba a leitura do outro
    (mesmo padrão de robustez do resto deste módulo)."""
    if isinstance(premissas_dcf, dict):
        try:
            agregado = resolver_crescimento_implicito(premissas_dcf, preco_atual)
        except Exception as exc:
            agregado = {"disponivel": False, "motivo": f"falha inesperada no reverse do motor agregado: {exc!r}"}
    else:
        agregado = {"disponivel": False, "motivo": "premissas do motor agregado não disponíveis para esta análise."}

    if isinstance(premissas_op, dict):
        try:
            operacional = resolver_margem_ebit_implicita(premissas_op, preco_atual)
        except Exception as exc:
            operacional = {"disponivel": False, "motivo": f"falha inesperada no reverse do motor operacional: {exc!r}"}
    else:
        operacional = {"disponivel": False, "motivo": "premissas do motor operacional não disponíveis para esta análise."}

    return {
        "preco_mercado_usado": preco_atual,
        "crescimento_terminal_implicito_motor_agregado": agregado,
        "margem_ebit_implicita_motor_operacional": operacional,
        "fonte": (
            "Bisseção sobre os motores de DCF já existentes (data/coordenador_central/dcf.py e "
            "dcf_operacional.py), achando o parâmetro que faz o preço-alvo de cada modelo bater com o "
            "preço de mercado REAL de hoje - nunca uma re-estimativa do histórico nem um número digitado."
        ),
    }


def _alertas_qualidade_contabil(ticker: str) -> list:
    """Camada ADITIVA (Fase 3, módulo M2, 2026-12-15 - framework de red
    flags de qualidade contábil, ver data/coordenador_central/
    qualidade_contabil.py): roda os 3 red flags reais (divergência
    lucro×caixa, cobertura de juros deteriorando, CAPEX estrutural alto)
    e devolve só a LISTA de alertas (nunca o dict inteiro de
    diagnóstico) - pensado pra ser anexado direto a
    `resultado['alertas_qualidade']`, sempre uma lista (vazia quando
    nenhum padrão disparou ou quando o histórico necessário não está
    disponível). `calcular_alertas_qualidade` já busca `obter_
    historico_financeiro_anual` por conta própria (cacheada por
    data/prices.py, mesmo TTL de _TTL_INDICADORES) - zero chamada de
    rede garantidamente nova além da que `_anexar_dcf_operacional` já
    fez acima pra montar `premissas_op` (mesmo ticker, mesmo cache).
    Nunca lança exceção nem propaga pra `_anexar_dcf_operacional` - os
    red flags são informativos, uma falha aqui nunca deve derrubar o
    resultado do DCF em si."""
    try:
        resultado = qualidade_contabil.calcular_alertas_qualidade(ticker)
        return resultado.get("alertas") or []
    except Exception as exc:
        print(f"[fluxos] _alertas_qualidade_contabil: falha inesperada: {exc!r}")
        return []


def _anexar_comparacao_research_dcf(consolidado: dict, premissas_op: dict, ticker: str) -> None:
    """Camada ADITIVA (2026-12-14, Fase 2 - parte A da missão
    "confiabilidade do Valuation", seção 2.3.5 do pedido original):
    acrescenta `consolidado['research_vs_dcf_operacional']` com a
    comparação lado a lado (ver data/coordenador_central/premissas_
    operacional.py:comparar_premissas_research_vs_modelo) entre o que o
    research mencionou (research_premissas, texto livre extraído por IA)
    e o que o DCF operacional já derivou do histórico real - NUNCA
    altera `premissas_op`/`resultado` (dict já usado acima pra calcular
    o DCF), só EXIBE a comparação. `disponivel=False` (research_premissas
    sem linha pro ticker) é o caso mais comum hoje, não um erro. Protegida
    (try/except) pra nunca derrubar _anexar_dcf_operacional - mesmo
    padrão de robustez do resto deste módulo."""
    try:
        consolidado["research_vs_dcf_operacional"] = (
            premissas_operacional_automatico.comparar_premissas_research_vs_modelo(ticker, premissas_op)
        )
    except Exception as exc:
        print(f"[fluxos] _anexar_comparacao_research_dcf: falha inesperada: {exc!r}")
        consolidado["research_vs_dcf_operacional"] = {"disponivel": False, "motivo": f"falha inesperada: {exc!r}"}


def _anexar_contexto_setorial(consolidado: dict, resultados: dict, ticker: str) -> None:
    """Camada ADITIVA (Fase 3, M6 - "aprofundar setores PARCIAIS:
    Commodities, Varejo, Tecnologia", 2026-12-15): acrescenta
    `consolidado['contexto_setorial']` com indicadores relevantes pra
    esses 3 setores (ver data/coordenador_central/indicadores_
    setoriais.py pro racional completo e as lacunas documentadas) -
    NUNCA altera método de valuation, premissa ou preço-alvo já
    calculado; `aplica=False` pra qualquer outro setor (inclusive
    Utilities/Imobiliário/Seguradoras, fora de escopo desta missão).

    ZERO chamada de rede nova: `fundamentos_historicos` já foi calculado
    por market_researcher.analise_ticker dentro do MESMO `resultados`
    (analise_ticker, especialista que já rodou antes desta função);
    `obter_historico_financeiro_anual`/`obter_fundamentos_avancados`
    (chamados dentro de indicadores_setoriais.py) reaproveitam o MESMO
    cache por symbol que `_anexar_dcf_operacional` já acionou acima pra
    qualquer ticker não-financeiro, na mesma análise.

    Protegida por try/except - mesmo padrão de robustez de
    _anexar_dcf_operacional/_anexar_comparacao_research_dcf acima: uma
    falha aqui nunca derruba o resto do consolidado."""
    try:
        dados_analise = (resultados.get("analise_ticker") or {}).get("dados") or {}
        fundamentos = dados_analise.get("fundamentos") or {}
        fundamentos_historicos = dados_analise.get("fundamentos_historicos")
        consolidado["contexto_setorial"] = indicadores_setoriais.montar_contexto_setorial(
            ticker, fundamentos.get("setor"), config.IBOVESPA_SETORES.get((ticker or "").upper()),
            fundamentos_historicos=fundamentos_historicos,
        )
    except Exception as exc:
        print(f"[fluxos] _anexar_contexto_setorial: falha inesperada: {exc!r}")
        consolidado["contexto_setorial"] = {
            "aplica": False, "setor_contexto": None, "indicadores": {},
            "lacunas_documentadas": [], "motivo": f"falha inesperada: {exc!r}",
        }


def analisar_ticker(ticker: str, premissas_dcf: dict | None = None, sintese_ia: bool = False) -> dict:
    """Fluxo A: fundamentos/catalisadores/cobertura (analise_ticker) +
    comparação entre casas (comparador) + publicações originais
    (memoria_research) + notícias + catalisadores de calendário - tudo
    em paralelo via executor.executar_varios.
    premissas_dcf é opcional e nunca recebe defaults silenciosos.

    sintese_ia=True (opt-in, default False - nenhum chamador existente
    muda de comportamento) aciona a camada híbrida real de IA (ver
    _anexar_sintese_ia) depois que o consolidado determinístico já está
    pronto - quem decide gastar essa chamada é explicitamente quem
    invoca este fluxo, nunca um padrão silencioso.

    DCF operacional automático (2026-12-11/14, ver _anexar_dcf_
    operacional): sempre roda (não é opt-in) depois do consolidado
    pronto, só adiciona consolidado['dcf_operacional'] - model_builder/
    valuation_reviewer continuam sendo o motor agregado oficial (dcf.py),
    nunca substituídos.

    Contexto setorial (Fase 3, M6, 2026-12-15, ver _anexar_contexto_
    setorial): também sempre roda, só adiciona consolidado
    ['contexto_setorial'] - indicadores adicionais pra Commodities/
    Varejo/Tecnologia, zero chamada de rede nova, nunca altera preço-
    alvo/premissa já calculados."""
    ticker = (ticker or "").strip().upper()
    analise_id = persistencia.iniciar_analise(f"Analisar {ticker}", "analise_ticker", ticker)
    inicio = time.monotonic()
    try:
        resultados = executor.executar_varios(
            ["analise_ticker", "comparador", "memoria_research", "noticias", "catalisadores", "resultados_corporativos"],
            ticker=ticker, timeout_seg=_TIMEOUT_GRUPO_PRINCIPAL_SEG,
        )
        _anexar_premissas_dcf(resultados, premissas_dcf, ticker=ticker)
        dados_analise = (resultados.get('analise_ticker') or {}).get('dados') or {}
        fundamentos = dados_analise.get('fundamentos') or {}
        premissas_modelo = dados_analise.get('premissas_dcf')
        # 2026-11-29 (premissas automáticas sempre presentes) quebrou o
        # gate de status: model_builder/valuation_reviewer passaram a
        # SEMPRE contar contra CONCLUIDA/PARCIAL, mesmo quando o motor
        # automático nunca teve dado real pra calcular (beta/ROE/payout/
        # curva ANBIMA/Focus IPCA indisponíveis - inclusive falhas
        # transitórias de fonte, ex.: "Invalid Crumb" do yfinance).
        # CORRIGIDO 2026-11-30 (achado real comparando execuções de
        # produção 27-28/11 contra 30/11, ver PR): o denominador de
        # "especialistas acionados" subiu de 6 pra 8 e a taxa de CONCLUIDA
        # despencou porque ESTE bloqueio por dado ausente passou a contar
        # como qualquer outra indisponibilidade real.
        #
        # A distinção certa não é "premissas_dcf is None" (comportamento
        # pré-#373, cego a qualquer premissa automática) nem "sempre conta"
        # (comportamento pós-#373, cego à diferença entre dado ausente e
        # modelo rejeitado) - é o `tipo_bloqueio` que data/coordenador_
        # central/premissas_automaticas.py já calcula:
        #   - TIPO_BLOQUEIO_DADO_AUSENTE: motor nunca teve o insumo real -
        #     tratado como "não acionado" pro gate de status (mesmo padrão
        #     de "ninguém pediu DCF" de antes da PR #373) - mas o
        #     resultado REAL (disponivel/motivo_indisponivel/dados) não é
        #     trocado por um resultado de skip: só a flag "pulado" é
        #     adicionada, então a tela continua mostrando o motivo
        #     verdadeiro (ver consolidacao.py:_visao_especialistas).
        #   - TIPO_BLOQUEIO_REJEICAO_MODELO ou sucesso (None): os insumos
        #     reais estavam presentes - conta normalmente, igual a
        #     qualquer outro especialista (ex.: WACC manual ≤ g manual em
        #     dcf.py, que nunca foi "pulado").
        # Só vale pro caminho automático (premissas_dcf=None NESTA chamada)
        # - quando o chamador passa premissas manuais, mesmo incompletas/
        # bloqueadas, model_builder/valuation_reviewer sempre contam (ver
        # test_analisar_ticker_nao_pula_model_builder_quando_premissas_fornecidas).
        bloqueado_por_dado_ausente = (
            premissas_dcf is None
            and isinstance(premissas_modelo, dict)
            and premissas_modelo.get("tipo_bloqueio") == premissas_automaticas.TIPO_BLOQUEIO_DADO_AUSENTE
        )
        resultado_model_builder = executor.executar_especialista('model_builder', ticker=ticker, premissas_dcf=premissas_modelo, preco_atual=fundamentos.get('preco'))
        resultado_valor = executor.executar_especialista('valuation_reviewer', ticker=ticker, model_builder=resultado_model_builder.get('dados') or {})
        if bloqueado_por_dado_ausente:
            resultado_model_builder['pulado'] = True
            resultado_valor['pulado'] = True
        resultados['model_builder'] = resultado_model_builder
        resultados['valuation_reviewer'] = resultado_valor
        telemetria_ok = _registrar_execucoes(analise_id, resultados)
        consolidado = consolidacao.consolidar(resultados, ticker=ticker)
        _anexar_dcf_operacional(consolidado, resultados, ticker)
        _anexar_contexto_setorial(consolidado, resultados, ticker)
        try:
            consolidado["resumo_executivo_detalhado"] = consolidacao.montar_resumo_executivo_detalhado(consolidado)
        except Exception as exc:
            print(f"[fluxos] montar_resumo_executivo_detalhado: falha inesperada: {exc!r}")
            consolidado["resumo_executivo_detalhado"] = {"disponivel": False, "motivo": f"falha inesperada: {exc!r}"}
        if sintese_ia:
            _anexar_sintese_ia(consolidado, ticker)
        duracao_ms = int((time.monotonic() - inicio) * 1000)
        _concluir_fluxo(analise_id, consolidado, resultados, telemetria_ok, duracao_ms)
        consolidado["_analise_id"] = analise_id
        consolidado["_duracao_ms"] = duracao_ms
        return consolidado
    except Exception as exc:
        _concluir_com_erro(analise_id, exc, int((time.monotonic() - inicio) * 1000))
        raise


def comparar_casas(ticker: str, casas: list = None) -> dict:
    """Fluxo B: comparador primeiro; memoria_research só é acionado se o
    comparador encontrou cobertura real (ver docstring do módulo -
    encadeamento). `casas` filtra memoria_research por 1, várias ou
    nenhuma casa (2026-11-01: embeddings.buscar/store.listar_premissas
    agora aceitam lista - gap antigo "só filtra com exatamente 1 casa"
    fechado, repassa `casas` inteira direto)."""
    ticker = (ticker or "").strip().upper()
    analise_id = persistencia.iniciar_analise(f"Comparar casas sobre {ticker}", "comparar_casas", ticker)
    inicio = time.monotonic()
    try:
        resultado_comparador = executor.executar_especialista("comparador", ticker=ticker)
        resultados = {"comparador": resultado_comparador}

        dados_comparador = resultado_comparador.get("dados") or {}
        # O contrato público de montar_relatorio_comparativo expõe as casas
        # em tabela_comparativa (não em "casas"). O fallback legado mantém
        # compatibilidade com extratores antigos.
        casas_encontradas = dados_comparador.get("casas") or [
            linha.get("casa") for linha in (dados_comparador.get("tabela_comparativa") or [])
            if linha.get("casa")
        ]
        if casas_encontradas:
            casa_filtro = list(casas) if casas else None
            resultados["memoria_research"] = executor.executar_especialista(
                "memoria_research", ticker=ticker, casa=casa_filtro,
            )
        else:
            resultados["memoria_research"] = _especialista_pulado(
                "memoria_research",
                "Não acionado: o comparador não encontrou nenhuma casa cobrindo este ticker na biblioteca "
                "permanente de research - buscar as publicações originais não traria nenhum resultado novo.",
            )

        telemetria_ok = _registrar_execucoes(analise_id, resultados)
        consolidado = consolidacao.consolidar(resultados, ticker=ticker)
        duracao_ms = int((time.monotonic() - inicio) * 1000)
        _concluir_fluxo(analise_id, consolidado, resultados, telemetria_ok, duracao_ms)
        consolidado["_analise_id"] = analise_id
        consolidado["_duracao_ms"] = duracao_ms
        return consolidado
    except Exception as exc:
        _concluir_com_erro(analise_id, exc, int((time.monotonic() - inicio) * 1000))
        raise


def identificar_catalisadores(ticker: str) -> dict:
    """Fluxo C: catalisadores de calendário/proventos + notícias +
    próximo resultado esperado + publicações da memória de research que
    mencionem o ticker - tudo em paralelo."""
    ticker = (ticker or "").strip().upper()
    analise_id = persistencia.iniciar_analise(f"Identificar catalisadores de {ticker}", "catalisadores", ticker)
    inicio = time.monotonic()
    try:
        resultados = executor.executar_varios(
            ["catalisadores", "noticias", "calendario", "memoria_research"], ticker=ticker,
        )
        telemetria_ok = _registrar_execucoes(analise_id, resultados)
        consolidado = consolidacao.consolidar(resultados, ticker=ticker)
        duracao_ms = int((time.monotonic() - inicio) * 1000)
        _concluir_fluxo(analise_id, consolidado, resultados, telemetria_ok, duracao_ms)
        consolidado["_analise_id"] = analise_id
        consolidado["_duracao_ms"] = duracao_ms
        return consolidado
    except Exception as exc:
        _concluir_com_erro(analise_id, exc, int((time.monotonic() - inicio) * 1000))
        raise

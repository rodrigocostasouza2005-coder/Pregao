# -*- coding: utf-8 -*-
"""Fluxos de alto nível (data/coordenador_central/fluxos.py) - Fluxo A/
B/C. Cada teste mocka executor e persistencia (zero rede/Supabase/IA
real) e confirma: (1) a análise é registrada ANTES e DEPOIS de rodar os
especialistas, (2) o encadeamento real do Fluxo B (comparar_casas só
aciona memoria_research quando o comparador achou cobertura)."""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.coordenador_central import fluxos


def _resultado(especialista_id, disponivel=True, dados=None, evidencias=None):
    return {
        "id": especialista_id, "execucao_id": "x", "disponivel": disponivel,
        "resumo": "ok", "evidencias": evidencias or [], "motivo_indisponivel": None,
        "duracao_ms": 10, "erro_tecnico": None, "dados": dados,
    }


@pytest.fixture
def persistencia_mockada():
    with patch.object(fluxos.persistencia, "iniciar_analise", return_value="analise-fake-1") as mock_iniciar, \
         patch.object(fluxos.persistencia, "concluir_analise") as mock_concluir, \
         patch.object(fluxos.persistencia, "registrar_execucao_especialista") as mock_registrar:
        yield {"iniciar": mock_iniciar, "concluir": mock_concluir, "registrar": mock_registrar}


@pytest.fixture(autouse=True)
def _premissas_automaticas_mockadas():
    """fluxos.py (2026-11-29, premissas automáticas sempre presentes)
    chama data.coordenador_central.premissas_automaticas em TODA análise
    sem premissas_dcf manuais - esse módulo bate em rede real (ANBIMA/
    Focus, via data.macro) pra montar Ke/g automático. Este arquivo
    testa SÓ a orquestração de fluxos.py (mesma fronteira de mock
    declarada no docstring do módulo: zero rede real), não o motor de
    premissas automáticas em si (ver test_premissas_automaticas.py) -
    mocka aqui pra nenhum teste deste arquivo depender de rede.
    Autouse: sem efeito nos testes que passam premissas_dcf explicitamente
    (esse caminho nunca chama premissas_automaticas, ver
    fluxos._anexar_premissas_dcf).

    `tipo_bloqueio=DADO_AUSENTE` (2026-11-30, correção do efeito colateral
    da PR #373 sobre a taxa de CONCLUIDA): este mock representa o motor
    automático bloqueado por dado real ausente (o caso comum - beta/ROE/
    payout/curva ANBIMA/Focus IPCA indisponíveis), não uma rejeição do
    modelo com dado presente (ver test_premissas_automaticas.py pros 2
    casos tratados separadamente). fluxos.analisar_ticker usa esse campo
    pra marcar model_builder/valuation_reviewer como "pulado" (não conta
    pro gate de status) - ver os testes abaixo que esperam CONCLUIDA.

    Macro Analyst (Fase F) - consolidacao.consolidar() (chamado por
    analisar_ticker, linhas 337/385/408) roda montar_pareceres(), que
    SEMPRE chama premissas_automaticas.contexto_macro() (ver
    pareceres.py:_parecer_macro) independentemente de premissas_dcf ter
    sido passada manualmente ou não - mocka-se aqui também, nenhum teste
    deste arquivo bate em rede real por causa do Macro Analyst."""
    bloqueado = {
        "motivo_bloqueio": "premissas automáticas mockadas neste teste (ver _premissas_automaticas_mockadas)",
        "tipo_bloqueio": fluxos.premissas_automaticas.TIPO_BLOQUEIO_DADO_AUSENTE,
        "fonte_premissas": None, "data_base": "",
    }
    contexto_macro_mock = {
        "rf": {"valor": None, "vertice_dias_uteis": None, "data_referencia": None,
               "motivo": "contexto macro mockado neste teste (ver _premissas_automaticas_mockadas)"},
        "ipca": {"valor": None, "ano_referencia": None,
                 "motivo": "contexto macro mockado neste teste (ver _premissas_automaticas_mockadas)"},
        "erp": None, "erp_fonte": None, "crescimento_real_teto": None,
        "teto_crescimento_perpetuo": None, "beta_ticker": None, "ke_ticker": None,
    }
    with patch.object(
        fluxos.premissas_automaticas, "montar_premissas_automaticas",
        return_value={"metodo": "DCF_FCFF", "descricao": "mock", "premissas": bloqueado},
    ) as mock_auto, patch.object(
        fluxos.premissas_automaticas, "contexto_macro", return_value=contexto_macro_mock,
    ):
        yield mock_auto


@pytest.fixture(autouse=True)
def _research_vs_dcf_mockado():
    """comparar_premissas_research_vs_modelo (Fase 2, parte A, 2026-12-14)
    bate em research_premissas (Supabase) via data/research/store.py:
    listar_premissas - mockado por padrão (autouse) pra manter a mesma
    garantia de 'zero rede/Supabase real' já documentada no topo deste
    arquivo. Testes dedicados à integração (ver seção "Research vs DCF
    operacional" abaixo) sobrescrevem este mock quando precisam verificar
    o comportamento real da função."""
    with patch.object(
        fluxos.premissas_operacional_automatico, "comparar_premissas_research_vs_modelo",
        return_value={
            "disponivel": False, "ticker": None,
            "motivo": "mock padrão de teste (ver _research_vs_dcf_mockado) - nenhuma chamada real a research_premissas",
            "dado_historico_observado": {"disponivel": False, "motivo": "mock padrão de teste"},
            "estimativa_externa_identificada": [],
        },
    ) as mock_comparacao:
        yield mock_comparacao


def test_analisar_ticker_registra_inicio_antes_de_rodar_especialistas(persistencia_mockada):
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"),
        "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"),
        "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"),
    }) as mock_varios:
        consolidado = fluxos.analisar_ticker("petr4")

    persistencia_mockada["iniciar"].assert_called_once()
    assert persistencia_mockada["iniciar"].call_args[0][2] == "PETR4"
    persistencia_mockada["concluir"].assert_called_once()
    assert persistencia_mockada["concluir"].call_args[0][0] == "analise-fake-1"
    # 2026-11-29 (premissas automáticas sempre presentes): sem premissas_dcf
    # manuais, model_builder/valuation_reviewer SEMPRE tentam premissas
    # automáticas (ver fixture _premissas_automaticas_mockadas). 2026-11-30
    # (correção do efeito colateral sobre o gate de status): a fixture
    # bloqueia por DADO_AUSENTE (dado real faltando, não rejeição do
    # modelo) - esse caso volta a não contar contra CONCLUIDA, mesmo
    # padrão de "ninguém pediu DCF" de antes da PR #373. Todos os outros
    # 5 especialistas estão disponíveis -> CONCLUIDA.
    assert persistencia_mockada["concluir"].call_args[0][1] == "CONCLUIDA"
    mock_varios.assert_called_once()
    assert mock_varios.call_args[0][0] == ["analise_ticker", "comparador", "memoria_research", "noticias", "catalisadores", "resultados_corporativos"]
    assert mock_varios.call_args[1]["ticker"] == "PETR4"
    assert "_analise_id" in consolidado and "_duracao_ms" in consolidado
    assert "model_builder" in consolidado["visao_especialistas"]
    assert "valuation_reviewer" in consolidado["visao_especialistas"]


def test_analisar_ticker_usa_timeout_maior_pro_grupo_principal(persistencia_mockada):
    """Achado real (auditoria híbrida 2026-11-13, teste e2e com PETR4 sem
    mock de rede): analise_ticker (via historico_fundamentos) e
    resultados_corporativos baixam o ZIP consolidado ITR/DFP/DFC da CVM
    em cache frio - medido em 138,7s isolado, bem acima do timeout
    padrão do executor (30s, ver executor.py:_TIMEOUT_PADRAO_SEG). Sem
    um timeout_seg explícito maior pra este grupo, os dois especialistas
    timeoutam quase sempre na 1a execução do dia - não é falha real da
    fonte, é o timeout cortando uma chamada que terminaria com sucesso.
    Esta regressão trava o teto explícito (ver fluxos.py:
    _TIMEOUT_GRUPO_PRINCIPAL_SEG) pra ele nunca voltar a cair
    silenciosamente pro default de 30s."""
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"),
        "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"),
        "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"),
        "resultados_corporativos": _resultado("resultados_corporativos"),
    }) as mock_varios:
        fluxos.analisar_ticker("petr4")

    assert mock_varios.call_args[1]["timeout_seg"] == fluxos._TIMEOUT_GRUPO_PRINCIPAL_SEG
    assert fluxos._TIMEOUT_GRUPO_PRINCIPAL_SEG >= 200  # margem real sobre os ~176s medidos (isolado) + contenção observada


def test_analisar_ticker_pula_model_builder_e_reviewer_quando_premissas_bloqueadas_por_dado_ausente(persistencia_mockada):
    """Caminho real de jobs/comite_noturno.py (nunca passa premissas_dcf
    manuais) e da UI quando o analista não sobrescreve nada em
    ui/coordenador_tab.py:render_analisar.

    2026-11-29 (premissas automáticas sempre presentes) quebrou o gate de
    status: model_builder/valuation_reviewer passaram a SEMPRE contar
    contra CONCLUIDA/PARCIAL, mesmo quando o motor automático nunca teve
    dado real pra calcular. 2026-11-30 (correção, achado real comparando
    execuções de produção): quando o bloqueio é por DADO_AUSENTE (ver
    fixture _premissas_automaticas_mockadas), model_builder/
    valuation_reviewer voltam a ser marcados "pulado" - mesmo padrão de
    "ninguém pediu DCF" de antes da PR #373 - e não contam contra a
    conclusão. O resultado REAL (disponivel=False, motivo_indisponivel)
    continua intacto no payload - só a flag "pulado" é adicionada, pra
    não contar pro gate de status, sem esconder nada da tela (ver
    data/coordenador_central/consolidacao.py:_visao_especialistas)."""
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"),
        "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"),
        "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"),
        "resultados_corporativos": _resultado("resultados_corporativos"),
    }):
        consolidado = fluxos.analisar_ticker("PETR4")

    visao = consolidado["visao_especialistas"]
    assert visao["model_builder"]["pulado"] is True
    assert visao["model_builder"]["disponivel"] is False
    assert visao["model_builder"]["motivo_indisponivel"]  # motivo real, não escondido
    assert visao["valuation_reviewer"]["pulado"] is True
    assert visao["valuation_reviewer"]["disponivel"] is False
    assert consolidado["status_execucao"] == "CONCLUIDA"


def test_analisar_ticker_nao_pula_model_builder_quando_premissas_fornecidas(persistencia_mockada):
    """Quando o chamador passa premissas_dcf explicitamente (mesmo que
    incompletas/bloqueadas), o resultado real de model_builder/
    valuation_reviewer SEMPRE conta pro status do fluxo - a flag "pulado"
    (ver 2026-11-30, correção do gate de status) só se aplica ao caminho
    AUTOMÁTICO (premissas_dcf=None nesta chamada) bloqueado por dado
    ausente; premissas manuais, mesmo bloqueadas, nunca viram "pulado"
    (ver teste test_analisar_ticker_pula_model_builder_e_reviewer_quando_
    premissas_bloqueadas_por_dado_ausente, caminho automático)."""
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"),
        "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"),
        "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"),
        "resultados_corporativos": _resultado("resultados_corporativos"),
    }):
        consolidado = fluxos.analisar_ticker("PETR4", premissas_dcf=_PREMISSAS_DCF_TESTE)

    visao = consolidado["visao_especialistas"]
    assert "pulado" not in visao["model_builder"]
    assert "pulado" not in visao["valuation_reviewer"]
    # fundamentos vazios (analise_ticker mockado sem dados) -> fcf_base/
    # acoes ficam None -> DCF segue indisponível, mas por falta de dado
    # real, não por skip - PARCIAL continua correto aqui.
    assert consolidado["status_execucao"] == "PARCIAL"


def test_analisar_ticker_nao_pula_model_builder_quando_rejeicao_de_modelo_automatica(
    persistencia_mockada, _premissas_automaticas_mockadas,
):
    """Caso 3 do fix de 2026-11-30: o motor automático RODOU com todo
    insumo real presente, mas a checagem de viabilidade do próprio
    modelo rejeitou (ex.: Ke automático ≤ g automático - ver
    test_premissas_automaticas.py:
    test_montar_premissas_dcf_rejeicao_modelo_quando_ke_automatico_nao_supera_g).
    Isso é diferente de "dado ausente" e PRECISA continuar contando
    contra a conclusão do fluxo - "quase nunca deveria acontecer com
    dado real coerente" (ver PR), mas quando acontece é um achado real,
    não um motivo pra reduzir silenciosamente o denominador de
    especialistas acionados."""
    _premissas_automaticas_mockadas.return_value = {
        "metodo": "DCF_FCFF", "descricao": "mock",
        "premissas": {
            "motivo_bloqueio": "Custo de capital próprio automático (CAPM) não é maior que o crescimento perpétuo sustentável automático.",
            "tipo_bloqueio": fluxos.premissas_automaticas.TIPO_BLOQUEIO_REJEICAO_MODELO,
            "fonte_premissas": None, "data_base": "",
        },
    }
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"),
        "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"),
        "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"),
        "resultados_corporativos": _resultado("resultados_corporativos"),
    }):
        consolidado = fluxos.analisar_ticker("PETR4")

    visao = consolidado["visao_especialistas"]
    assert "pulado" not in visao["model_builder"]
    assert visao["model_builder"]["disponivel"] is False
    assert "pulado" not in visao["valuation_reviewer"]
    # Os outros 5 especialistas estão disponíveis, mas model_builder/
    # valuation_reviewer agora contam de verdade (não "pulados") e
    # falharam de verdade -> PARCIAL, nunca CONCLUIDA.
    assert consolidado["status_execucao"] == "PARCIAL"


def test_analisar_ticker_marca_parcial_quando_especialista_indisponivel(persistencia_mockada):
    resultados = {
        "analise_ticker": _resultado("analise_ticker", disponivel=True),
        "comparador": _resultado("comparador", disponivel=False),
    }
    with patch.object(fluxos.executor, "executar_varios", return_value=resultados):
        consolidado = fluxos.analisar_ticker("PETR4")

    assert consolidado["status_execucao"] == "PARCIAL"
    chamada = persistencia_mockada["concluir"].call_args
    assert chamada.args[1] == "PARCIAL"
    assert chamada.kwargs["duracao_ms"] >= 0


def test_status_fluxo_nao_conclui_quando_nenhum_especialista_foi_acionado():
    assert fluxos._status_fluxo({}, telemetria_ok=True) == "PARCIAL"
    assert fluxos._status_fluxo(
        {"memoria_research": {**_resultado("memoria_research"), "pulado": True}},
        telemetria_ok=True,
    ) == "PARCIAL"


def test_registro_nao_contabiliza_especialista_pulado():
    with patch.object(fluxos.persistencia, "registrar_execucao_especialista", return_value=True) as registrar:
        ok = fluxos._registrar_execucoes("a", {
            "comparador": _resultado("comparador"),
            "memoria_research": {**_resultado("memoria_research"), "pulado": True},
        })
    assert ok is True
    registrar.assert_called_once_with("a", "comparador", registrar.call_args.args[2])


def test_analisar_ticker_registra_erro_e_relanca_quando_executor_falha(persistencia_mockada):
    with patch.object(fluxos.executor, "executar_varios", side_effect=RuntimeError("falha geral")):
        with pytest.raises(RuntimeError):
            fluxos.analisar_ticker("PETR4")
    persistencia_mockada["concluir"].assert_called_once()
    assert persistencia_mockada["concluir"].call_args[0][1] == "ERRO"


def test_comparar_casas_encadeamento_pula_memoria_quando_sem_cobertura(persistencia_mockada):
    """Decisão real baseada no resultado do comparador: 0 casas
    encontradas -> memoria_research NUNCA é acionado."""
    with patch.object(fluxos.executor, "executar_especialista") as mock_individual:
        mock_individual.return_value = _resultado("comparador", dados={"tabela_comparativa": []})
        consolidado = fluxos.comparar_casas("WEGE3")

    mock_individual.assert_called_once_with("comparador", ticker="WEGE3")
    assert consolidado["visao_especialistas"]["memoria_research"]["pulado"] is True
    assert consolidado["visao_especialistas"]["memoria_research"]["disponivel"] is True


def test_comparar_casas_encadeamento_aciona_memoria_quando_ha_cobertura(persistencia_mockada):
    chamadas = []

    def _fake_executar(especialista_id, **kwargs):
        chamadas.append((especialista_id, kwargs))
        if especialista_id == "comparador":
            return _resultado("comparador", dados={"tabela_comparativa": [{"casa": "BTG Pactual"}]})
        return _resultado("memoria_research", dados={"resultados": []})

    with patch.object(fluxos.executor, "executar_especialista", side_effect=_fake_executar):
        fluxos.comparar_casas("WEGE3")

    ids_chamados = [c[0] for c in chamadas]
    assert ids_chamados == ["comparador", "memoria_research"]


def test_comparar_casas_filtra_memoria_por_casa_unica():
    """casas=["Genial"] (1 casa) repassa como LISTA pra memoria_research -
    embeddings.buscar/store.listar_premissas aceitam lista desde
    2026-11-01 (gap antigo de "só filtra com exatamente 1 casa" fechado),
    nunca mais desempacotado pra string solta."""
    with patch.object(fluxos.persistencia, "iniciar_analise", return_value="a"), \
         patch.object(fluxos.persistencia, "concluir_analise"), \
         patch.object(fluxos.persistencia, "registrar_execucao_especialista"), \
         patch.object(fluxos.executor, "executar_especialista") as mock_individual:
        mock_individual.side_effect = lambda especialista_id, **kw: (
            _resultado("comparador", dados={"tabela_comparativa": [{"casa": "BTG Pactual"}]}) if especialista_id == "comparador"
            else _resultado("memoria_research", dados={"resultados": []})
        )
        fluxos.comparar_casas("WEGE3", casas=["Genial"])

    chamada_memoria = [c for c in mock_individual.call_args_list if c.args[0] == "memoria_research"][0]
    assert chamada_memoria.kwargs.get("casa") == ["Genial"]


def test_comparar_casas_filtra_memoria_por_varias_casas():
    """Gap fechado (2026-11-01): mais de 1 casa agora filtra memoria_research
    de verdade, em vez de cair pra None/sem filtro."""
    with patch.object(fluxos.persistencia, "iniciar_analise", return_value="a"), \
         patch.object(fluxos.persistencia, "concluir_analise"), \
         patch.object(fluxos.persistencia, "registrar_execucao_especialista"), \
         patch.object(fluxos.executor, "executar_especialista") as mock_individual:
        mock_individual.side_effect = lambda especialista_id, **kw: (
            _resultado("comparador", dados={"tabela_comparativa": [{"casa": "BTG Pactual"}, {"casa": "Monte Bravo"}, {"casa": "Nord"}]}) if especialista_id == "comparador"
            else _resultado("memoria_research", dados={"resultados": []})
        )
        fluxos.comparar_casas("WEGE3", casas=["Genial", "XP"])

    chamada_memoria = [c for c in mock_individual.call_args_list if c.args[0] == "memoria_research"][0]
    assert chamada_memoria.kwargs.get("casa") == ["Genial", "XP"]


def test_comparar_casas_sem_filtro_de_casas_repassa_none():
    """casas=None (padrao) - nenhum filtro de casa pro memoria_research,
    comportamento original preservado."""
    with patch.object(fluxos.persistencia, "iniciar_analise", return_value="a"), \
         patch.object(fluxos.persistencia, "concluir_analise"), \
         patch.object(fluxos.persistencia, "registrar_execucao_especialista"), \
         patch.object(fluxos.executor, "executar_especialista") as mock_individual:
        mock_individual.side_effect = lambda especialista_id, **kw: (
            _resultado("comparador", dados={"casas": ["Genial"]}) if especialista_id == "comparador"
            else _resultado("memoria_research", dados={"resultados": []})
        )
        fluxos.comparar_casas("WEGE3")

    chamada_memoria = [c for c in mock_individual.call_args_list if c.args[0] == "memoria_research"][0]
    assert chamada_memoria.kwargs.get("casa") is None


def test_identificar_catalisadores_aciona_os_4_especialistas_em_paralelo(persistencia_mockada):
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "catalisadores": _resultado("catalisadores"),
        "noticias": _resultado("noticias"),
        "calendario": _resultado("calendario"),
        "memoria_research": _resultado("memoria_research"),
    }) as mock_varios:
        consolidado = fluxos.identificar_catalisadores("WEGE3")

    assert mock_varios.call_args[0][0] == ["catalisadores", "noticias", "calendario", "memoria_research"]
    assert set(consolidado["visao_especialistas"].keys()) == {"catalisadores", "noticias", "calendario", "memoria_research"}




def test_comparar_casas_registra_duracao_quando_fluxo_gera_erro(persistencia_mockada):
    with patch.object(fluxos.executor, "executar_especialista", side_effect=RuntimeError("falha comparador")):
        with pytest.raises(RuntimeError):
            fluxos.comparar_casas("WEGE3")

    chamada = persistencia_mockada["concluir"].call_args
    assert chamada.args[1] == "ERRO"
    assert chamada.kwargs["duracao_ms"] >= 0


def test_catalisadores_marca_parcial_quando_especialista_falha(persistencia_mockada):
    resultados = {
        "catalisadores": _resultado("catalisadores", disponivel=True),
        "noticias": _resultado("noticias", disponivel=False),
        "calendario": _resultado("calendario", disponivel=True),
        "memoria_research": _resultado("memoria_research", disponivel=True),
    }
    with patch.object(fluxos.executor, "executar_varios", return_value=resultados):
        consolidado = fluxos.identificar_catalisadores("WEGE3")

    assert consolidado["status_execucao"] == "PARCIAL"
    chamada = persistencia_mockada["concluir"].call_args
    assert chamada.args[1] == "PARCIAL"
    assert chamada.kwargs["duracao_ms"] >= 0


def test_catalisadores_marca_parcial_quando_telemetria_nao_persiste(persistencia_mockada):
    resultados = {
        "catalisadores": _resultado("catalisadores"),
        "noticias": _resultado("noticias"),
    }
    with patch.object(fluxos.executor, "executar_varios", return_value=resultados), \
         patch.object(fluxos.persistencia, "registrar_execucao_especialista", return_value=False):
        consolidado = fluxos.identificar_catalisadores("WEGE3")

    assert consolidado["status_execucao"] == "PARCIAL"
    chamada = persistencia_mockada["concluir"].call_args
    assert chamada.args[1] == "PARCIAL"
    assert chamada.kwargs["duracao_ms"] >= 0


def test_comparar_casas_marca_parcial_quando_telemetria_falha(persistencia_mockada):
    resultado = _resultado("comparador", dados={"tabela_comparativa": []})
    with patch.object(fluxos.executor, "executar_especialista", return_value=resultado), \
         patch.object(fluxos.persistencia, "registrar_execucao_especialista", return_value=False):
        consolidado = fluxos.comparar_casas("WEGE3")

    assert consolidado["status_execucao"] == "PARCIAL"
    chamada = persistencia_mockada["concluir"].call_args
    assert chamada.args[1] == "PARCIAL"
    assert chamada.kwargs["duracao_ms"] >= 0


def _dados_dcf_base():
    return {
        "analise_ticker": {
            "dados": {
                "fundamentos": {
                    "fluxo_caixa_livre": 1_000_000.0,
                    "ebitda": 500_000.0,
                    "divida_liquida_ebitda": 2.0,
                    "preco": 20.0,
                    "valor_mercado": 10_000_000.0,
                    "moeda": "BRL",
                    "moeda_fonte": "BRL",
                    "consultado_em": "2026-11-04",
                }
            }
        },
        "resultados_corporativos": {
            "dados": {
                "disponivel": True,
                "moeda": "REAL",
                "periodo_label": "2T2026",
                "dt_referencia": "2026-06-30",
                "balanco_fluxo_caixa": {"divida_liquida_atual": 1_250_000.0},
            }
        },
    }


_PREMISSAS_DCF_TESTE = {
    "crescimento_fcf_otimista": 12,
    "crescimento_fcf_base": 8,
    "crescimento_fcf_pessimista": 2,
    "wacc": 12,
    "g_terminal": 4,
}


def test_dcf_prioriza_divida_liquida_reportada_no_balanco_cvm():
    resultados = _dados_dcf_base()
    fluxos._anexar_premissas_dcf(resultados, _PREMISSAS_DCF_TESTE)
    p = resultados["analise_ticker"]["dados"]["premissas_dcf"]
    assert p["divida_liquida"] == pytest.approx(1_250_000.0)
    assert p["origem_divida_liquida"] == "CVM — balanço patrimonial consolidado"
    assert p["fonte_divida_liquida"] == "CVM ITR 2T2026"
    assert p["data_base"] == "2026-06-30"
    assert p["fcf_base"] == pytest.approx(1_000_000.0)
    assert p["acoes"] == pytest.approx(500_000.0)
    assert "CVM ITR 2T2026" in p["fonte_premissas"]


def test_dcf_nao_mistura_divida_cvm_quando_moeda_nao_compativel():
    resultados = _dados_dcf_base()
    resultados["resultados_corporativos"]["dados"]["moeda"] = "USD"
    fluxos._anexar_premissas_dcf(resultados, _PREMISSAS_DCF_TESTE)
    p = resultados["analise_ticker"]["dados"]["premissas_dcf"]
    # Fallback de alavancagem só é permitido porque yfinance confirma BRL/BRL.
    assert p["divida_liquida"] == pytest.approx(1_000_000.0)
    assert p["origem_divida_liquida"] == "Estimativa — EBITDA × dívida líquida/EBITDA"
    assert "CVM" not in p["fonte_divida_liquida"]


def test_dcf_fallback_de_divida_yfinance_fica_identificado_quando_cvm_ausente():
    resultados = _dados_dcf_base()
    resultados["resultados_corporativos"]["dados"]["balanco_fluxo_caixa"]["divida_liquida_atual"] = None
    fluxos._anexar_premissas_dcf(resultados, _PREMISSAS_DCF_TESTE)
    p = resultados["analise_ticker"]["dados"]["premissas_dcf"]
    assert p["divida_liquida"] == pytest.approx(1_000_000.0)
    assert p["origem_divida_liquida"] == "Estimativa — EBITDA × dívida líquida/EBITDA"
    assert "estimativa" in p["fonte_premissas"].lower()


def test_dcf_bloqueia_moeda_desconhecida_sem_tentar_converter():
    resultados = _dados_dcf_base()
    resultados["analise_ticker"]["dados"]["fundamentos"]["moeda_fonte"] = "XXX"
    fluxos._anexar_premissas_dcf(resultados, _PREMISSAS_DCF_TESTE)
    p = resultados["analise_ticker"]["dados"]["premissas_dcf"]
    assert p["fcf_base"] is None
    assert p["acoes"] is None
    assert p["motivo_bloqueio"] is not None


def test_finalizacao_marca_parcial_quando_resultado_final_nao_persiste():
    consolidado = {}
    resultados = {"analise_ticker": _resultado("analise_ticker", disponivel=True)}
    with patch.object(fluxos.persistencia, "concluir_analise", return_value=False) as concluir:
        fluxos._concluir_fluxo("a", consolidado, resultados, telemetria_ok=True, duracao_ms=12)
    concluir.assert_called_once()
    assert consolidado["persistencia_analise_ok"] is False
    assert consolidado["status_execucao"] == "PARCIAL"


# ============================================================
# Camada híbrida OPT-IN (sintese_ia, missão "PREGÃO 2.1", 2026-11-13) -
# default False preserva o comportamento de sempre (zero IA real nos
# testes acima, exatamente como a docstring do módulo documenta);
# True aciona as 2 sínteses novas e as anexa ADITIVAMENTE ao
# consolidado, sem tocar em nenhuma chave já existente.
# ============================================================

def test_sintese_ia_default_false_nunca_chama_as_sinteses_novas(persistencia_mockada):
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"),
    }), \
         patch.object(fluxos.market_researcher, "sintese_qualitativa_research") as mr_mock, \
         patch.object(fluxos.sintese_ia_comite, "sintetizar_leitura_comite") as si_mock:
        consolidado = fluxos.analisar_ticker("PETR4")
    mr_mock.assert_not_called()
    si_mock.assert_not_called()
    assert "sintese_qualitativa_research_ia" not in consolidado
    assert "sintese_divergencia_comite_ia" not in consolidado


def test_sintese_ia_true_aciona_as_2_sinteses_e_anexa_ao_consolidado(persistencia_mockada):
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"),
    }), \
         patch.object(fluxos.market_researcher, "sintese_qualitativa_research",
                      return_value={"disponivel": True, "sintese": "fake"}) as mr_mock, \
         patch.object(fluxos.sintese_ia_comite, "sintetizar_leitura_comite",
                      return_value={"disponivel": True, "leitura": "fake"}) as si_mock:
        consolidado = fluxos.analisar_ticker("PETR4", sintese_ia=True)
    mr_mock.assert_called_once_with("PETR4")
    si_mock.assert_called_once_with(consolidado)
    assert consolidado["sintese_qualitativa_research_ia"] == {"disponivel": True, "sintese": "fake"}
    assert consolidado["sintese_divergencia_comite_ia"] == {"disponivel": True, "leitura": "fake"}


def test_sintese_ia_falha_inesperada_nunca_derruba_o_fluxo(persistencia_mockada):
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"),
    }), \
         patch.object(fluxos.market_researcher, "sintese_qualitativa_research", side_effect=RuntimeError("boom")), \
         patch.object(fluxos.sintese_ia_comite, "sintetizar_leitura_comite", side_effect=RuntimeError("boom")):
        consolidado = fluxos.analisar_ticker("PETR4", sintese_ia=True)
    assert consolidado["sintese_qualitativa_research_ia"]["disponivel"] is False
    assert consolidado["sintese_divergencia_comite_ia"]["disponivel"] is False
    assert consolidado["status_execucao"] in {"CONCLUIDA", "PARCIAL"}  # fluxo concluiu normalmente, nunca lançou


# ============================================================
# DCF operacional automático (2026-12-11/14, missão "integração DCF
# operacional") - camada ADITIVA: nunca substitui model_builder/
# valuation_reviewer (motor agregado, dcf.py), só acrescenta
# consolidado['dcf_operacional'] com o resultado do motor operacional +
# a divergência percentual contra o preço-alvo-base do motor agregado
# já calculado (pedido 2.2.4).
# ============================================================

def test_analisar_ticker_anexa_dcf_operacional_com_divergencia_vs_motor_agregado(persistencia_mockada):
    dados_model_builder = {"cenarios": {"base": {"preco_alvo": 100.0}}}
    resultado_operacional_fake = {"disponivel": True, "preco_alvo": 120.0}
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"), "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.executor, "executar_especialista") as mock_especialista, \
         patch.object(fluxos.premissas_operacional_automatico, "montar_premissas_dcf_operacional",
                       return_value={"motivo_bloqueio": None}) as mock_premissas_op, \
         patch.object(fluxos, "calcular_dcf_operacional", return_value=dict(resultado_operacional_fake)) as mock_calculo:
        mock_especialista.side_effect = lambda especialista_id, **kwargs: (
            _resultado("model_builder", dados=dados_model_builder) if especialista_id == "model_builder"
            else _resultado("valuation_reviewer", dados={})
        )
        consolidado = fluxos.analisar_ticker("PETR4")

    mock_premissas_op.assert_called_once()
    mock_calculo.assert_called_once()
    assert consolidado["dcf_operacional"]["disponivel"] is True
    assert consolidado["dcf_operacional"]["preco_alvo"] == 120.0
    assert consolidado["dcf_operacional"]["preco_alvo_motor_agregado"] == 100.0
    assert consolidado["dcf_operacional"]["divergencia_vs_motor_agregado_pct"] == pytest.approx(20.0)


def test_analisar_ticker_dcf_operacional_sem_preco_alvo_agregado_fica_sem_divergencia(persistencia_mockada):
    resultado_operacional_fake = {"disponivel": True, "preco_alvo": 55.0}
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"), "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.premissas_operacional_automatico, "montar_premissas_dcf_operacional",
                       return_value={"motivo_bloqueio": None}), \
         patch.object(fluxos, "calcular_dcf_operacional", return_value=dict(resultado_operacional_fake)):
        consolidado = fluxos.analisar_ticker("PETR4")

    # model_builder (não mockado neste teste) roda o caminho real com
    # premissas automáticas bloqueadas (ver fixture autouse) - sem
    # preco_alvo agregado, a divergência fica None (nunca um número
    # inventado pra comparar com algo que não existe).
    assert consolidado["dcf_operacional"]["disponivel"] is True
    assert consolidado["dcf_operacional"]["preco_alvo_motor_agregado"] is None
    assert consolidado["dcf_operacional"]["divergencia_vs_motor_agregado_pct"] is None


def test_analisar_ticker_dcf_operacional_falha_inesperada_nunca_derruba_o_fluxo(persistencia_mockada):
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"), "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.premissas_operacional_automatico, "montar_premissas_dcf_operacional",
                       side_effect=RuntimeError("boom")):
        consolidado = fluxos.analisar_ticker("PETR4")

    assert consolidado["dcf_operacional"]["disponivel"] is False
    assert "boom" in consolidado["dcf_operacional"]["motivo"]
    assert consolidado["status_execucao"] in {"CONCLUIDA", "PARCIAL"}  # nunca lançou


def test_analisar_ticker_dcf_operacional_bloqueado_fica_disponivel_false_com_motivo(persistencia_mockada):
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"), "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.premissas_operacional_automatico, "montar_premissas_dcf_operacional",
                       return_value={"motivo_bloqueio": "sem histórico real suficiente (mock).",
                                      "tipo_bloqueio": "DADO_AUSENTE"}):
        consolidado = fluxos.analisar_ticker("PETR4")

    assert consolidado["dcf_operacional"]["disponivel"] is False
    # Achado real da bateria de validação da Fase 2 (2026-12-14, ITUB4):
    # antes desta correção, calcular_dcf_operacional era chamado mesmo
    # com premissas_op bloqueado (sem nenhum escalar/vetor) e sempre
    # devolvia o texto GENÉRICO "Premissas operacionais insuficientes;
    # nenhuma taxa foi presumida." - escondendo o motivo REAL e
    # específico (ex: "não se aplica a instituições financeiras...").
    # O motivo exibido agora precisa ser o motivo_bloqueio ESPECÍFICO,
    # nunca o texto genérico de contrato de calcular_dcf_operacional.
    assert consolidado["dcf_operacional"]["motivo"] == "sem histórico real suficiente (mock)."
    assert consolidado["dcf_operacional"]["tipo_bloqueio"] == "DADO_AUSENTE"


# ============================================================
# Research vs DCF operacional (Fase 2, parte A, 2026-12-14, pedido
# 2.3.5) - camada ADITIVA sobre a camada ADITIVA acima: acrescenta
# consolidado['research_vs_dcf_operacional'] com a comparação (SÓ
# EXIBIÇÃO, nunca altera 'dcf_operacional'/'premissas_op') entre
# research_premissas e o vetor que o modelo já derivou - ver
# data/coordenador_central/premissas_operacional.py:
# comparar_premissas_research_vs_modelo.
# ============================================================

def test_analisar_ticker_anexa_research_vs_dcf_operacional(persistencia_mockada, _research_vs_dcf_mockado):
    comparacao_fake = {
        "disponivel": True, "ticker": "PETR4", "n_publicacoes_com_premissas": 1,
        "dado_historico_observado": {"disponivel": True, "crescimento_receita_ano1_pct": 0.05},
        "estimativa_externa_identificada": [{"casa": "Genial Analisa", "crescimento_ou_receita_mencionado": "8% a.a."}],
    }
    _research_vs_dcf_mockado.return_value = comparacao_fake
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"), "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.premissas_operacional_automatico, "montar_premissas_dcf_operacional",
                       return_value={"motivo_bloqueio": None}), \
         patch.object(fluxos, "calcular_dcf_operacional", return_value={"disponivel": True, "preco_alvo": 10.0}):
        consolidado = fluxos.analisar_ticker("PETR4")

    assert consolidado["research_vs_dcf_operacional"] == comparacao_fake
    # nunca altera o dcf_operacional já calculado - são duas chaves
    # independentes no consolidado.
    assert consolidado["dcf_operacional"]["preco_alvo"] == 10.0


def test_analisar_ticker_research_vs_dcf_disponivel_false_e_caso_comum_sem_erro(persistencia_mockada):
    """research_premissas está quase vazia hoje - disponivel=False é o
    caso ESPERADO (mock autouse já simula isso), nunca um erro no fluxo."""
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"), "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.premissas_operacional_automatico, "montar_premissas_dcf_operacional",
                       return_value={"motivo_bloqueio": None}), \
         patch.object(fluxos, "calcular_dcf_operacional", return_value={"disponivel": True, "preco_alvo": 10.0}):
        consolidado = fluxos.analisar_ticker("PETR4")

    assert consolidado["research_vs_dcf_operacional"]["disponivel"] is False
    assert consolidado["status_execucao"] in {"CONCLUIDA", "PARCIAL"}


def test_analisar_ticker_research_vs_dcf_falha_inesperada_nunca_derruba_o_fluxo(persistencia_mockada, _research_vs_dcf_mockado):
    _research_vs_dcf_mockado.side_effect = RuntimeError("boom research")
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"), "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.premissas_operacional_automatico, "montar_premissas_dcf_operacional",
                       return_value={"motivo_bloqueio": None}), \
         patch.object(fluxos, "calcular_dcf_operacional", return_value={"disponivel": True, "preco_alvo": 10.0}):
        consolidado = fluxos.analisar_ticker("PETR4")

    assert consolidado["research_vs_dcf_operacional"]["disponivel"] is False
    assert "boom research" in consolidado["research_vs_dcf_operacional"]["motivo"]
    # dcf_operacional (calculado ANTES, na mesma função) continua intacto -
    # a falha da comparação de research nunca derruba o que já foi anexado.
    assert consolidado["dcf_operacional"]["preco_alvo"] == 10.0
    assert consolidado["status_execucao"] in {"CONCLUIDA", "PARCIAL"}


# ============================================================
# Reverse DCF (missão "Visão 360 - expor dados ocultos", 2026-12-18,
# item 1 do pedido) - camada ADITIVA: `dcf.resolver_crescimento_
# implicito` e `dcf_operacional.resolver_margem_ebit_implicita` já
# existiam prontas/testadas (Fase 3/M4), só nunca eram chamadas no
# pipeline automático. `_reverse_dcf` reaproveita premissas_dcf/
# premissas_op JÁ calculados nesta mesma análise - zero chamada de rede
# nova, zero 2a consulta a research_premissas.
# ============================================================

def test_analisar_ticker_anexa_reverse_dcf_disponivel_nos_dois_motores(persistencia_mockada):
    """Reverse real (sem mockar os resolvers): premissas completas e
    coerentes nos dois motores devem convergir (preco_alvo_round_trip
    bate com o preço de mercado usado)."""
    premissas_op_fake = {
        "motivo_bloqueio": None, "receita_base": 1000.0, "aliquota_impostos": 0.3,
        "wacc": 0.12, "g_terminal": 0.03, "divida_liquida": 200.0, "acoes": 100.0,
        "crescimento_receita": [0.05] * 5, "margem_ebit": [0.2] * 5,
        "da_sobre_receita": [0.05] * 5, "capex_sobre_receita": [0.06] * 5,
        "capital_giro_sobre_receita_incremental": [0.1] * 5,
    }
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker", dados={"fundamentos": {"preco": 12.0}}),
        "comparador": _resultado("comparador"), "memoria_research": _resultado("memoria_research"),
        "noticias": _resultado("noticias"), "catalisadores": _resultado("catalisadores"),
        "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.premissas_operacional_automatico, "montar_premissas_dcf_operacional",
                       return_value=dict(premissas_op_fake)), \
         patch.object(fluxos, "calcular_dcf_operacional", return_value={"disponivel": True, "preco_alvo": 10.0}):
        consolidado = fluxos.analisar_ticker("PETR4")

    reverse = consolidado["reverse_dcf"]
    assert reverse["preco_mercado_usado"] == 12.0
    # motor agregado: premissas automáticas estão bloqueadas nesta sessão
    # de teste (fixture autouse _premissas_automaticas_mockadas) - reverse
    # correto é "indisponível", nunca um número inventado.
    assert reverse["crescimento_terminal_implicito_motor_agregado"]["disponivel"] is False
    # motor operacional: premissas completas e plausíveis (preço de
    # mercado dentro do range ±20pp padrão) - reverse deve convergir.
    operacional = reverse["margem_ebit_implicita_motor_operacional"]
    assert operacional["disponivel"] is True
    assert operacional["preco_alvo_round_trip"] == pytest.approx(12.0, rel=1e-4)


def test_analisar_ticker_reverse_dcf_sem_premissas_fica_indisponivel_com_motivo(persistencia_mockada):
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"), "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.premissas_operacional_automatico, "montar_premissas_dcf_operacional",
                       return_value={"motivo_bloqueio": "banco/seguradora (mock).", "tipo_bloqueio": "REJEICAO_MODELO"}), \
         patch.object(fluxos, "calcular_dcf_operacional", return_value={"disponivel": False, "motivo": "bloqueado"}):
        consolidado = fluxos.analisar_ticker("PETR4")

    reverse = consolidado["reverse_dcf"]
    assert reverse["crescimento_terminal_implicito_motor_agregado"]["disponivel"] is False
    assert reverse["margem_ebit_implicita_motor_operacional"]["disponivel"] is False
    assert reverse["margem_ebit_implicita_motor_operacional"]["motivo"]


def test_analisar_ticker_reverse_dcf_falha_inesperada_nunca_derruba_o_fluxo(persistencia_mockada):
    """Se o motor operacional falha ANTES do reverse (exceção dentro de
    _anexar_dcf_operacional), reverse_dcf ainda existe com o mesmo
    formato (os dois motores), nunca uma chave ausente."""
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"), "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.premissas_operacional_automatico, "montar_premissas_dcf_operacional",
                       side_effect=RuntimeError("boom")):
        consolidado = fluxos.analisar_ticker("PETR4")

    reverse = consolidado["reverse_dcf"]
    assert reverse["crescimento_terminal_implicito_motor_agregado"]["disponivel"] is False
    assert reverse["margem_ebit_implicita_motor_operacional"]["disponivel"] is False
    assert consolidado["status_execucao"] in {"CONCLUIDA", "PARCIAL"}  # nunca lançou


def test_analisar_ticker_reverse_dcf_resolver_lancando_excecao_isola_cada_lado(persistencia_mockada):
    """Um resolver falhando não impede o outro de responder - cada lado
    é protegido por try/except independente."""
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"), "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.premissas_operacional_automatico, "montar_premissas_dcf_operacional",
                       return_value={"motivo_bloqueio": None}), \
         patch.object(fluxos, "calcular_dcf_operacional", return_value={"disponivel": True, "preco_alvo": 10.0}), \
         patch.object(fluxos, "resolver_margem_ebit_implicita", side_effect=RuntimeError("boom margem")):
        consolidado = fluxos.analisar_ticker("PETR4")

    reverse = consolidado["reverse_dcf"]
    assert reverse["margem_ebit_implicita_motor_operacional"]["disponivel"] is False
    assert "boom margem" in reverse["margem_ebit_implicita_motor_operacional"]["motivo"]
    # o outro lado (motor agregado) segue seu próprio caminho normal,
    # sem ser afetado pela exceção do lado operacional.
    assert "disponivel" in reverse["crescimento_terminal_implicito_motor_agregado"]


# ============================================================
# Resumo executivo DETALHADO (missão "Visão 360 - expor dados ocultos",
# 2026-12-18, item 5 do pedido) - consolidado['resumo_executivo_
# detalhado'], montado DEPOIS de todas as camadas aditivas (dcf_
# operacional, contexto_setorial) já terem sido anexadas.
# ============================================================

def test_analisar_ticker_anexa_resumo_executivo_detalhado(persistencia_mockada):
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"), "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.premissas_operacional_automatico, "montar_premissas_dcf_operacional",
                       return_value={"motivo_bloqueio": None}), \
         patch.object(fluxos, "calcular_dcf_operacional", return_value={"disponivel": True, "preco_alvo": 10.0}):
        consolidado = fluxos.analisar_ticker("PETR4")

    detalhado = consolidado["resumo_executivo_detalhado"]
    assert detalhado["ticker"] == "PETR4"
    assert "tese_central" in detalhado
    assert "divergencias_entre_modelos" in detalhado
    assert "nota_metodologica" in detalhado


def test_analisar_ticker_resumo_executivo_detalhado_falha_inesperada_nunca_derruba_o_fluxo(persistencia_mockada):
    with patch.object(fluxos.executor, "executar_varios", return_value={
        "analise_ticker": _resultado("analise_ticker"), "comparador": _resultado("comparador"),
        "memoria_research": _resultado("memoria_research"), "noticias": _resultado("noticias"),
        "catalisadores": _resultado("catalisadores"), "resultados_corporativos": _resultado("resultados_corporativos"),
    }), \
         patch.object(fluxos.consolidacao, "montar_resumo_executivo_detalhado", side_effect=RuntimeError("boom resumo")):
        consolidado = fluxos.analisar_ticker("PETR4")

    assert consolidado["resumo_executivo_detalhado"]["disponivel"] is False
    assert "boom resumo" in consolidado["resumo_executivo_detalhado"]["motivo"]
    assert consolidado["status_execucao"] in {"CONCLUIDA", "PARCIAL"}

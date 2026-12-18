# -*- coding: utf-8 -*-
"""Consolidação determinística (data/coordenador_central/consolidacao.py)
- 7 seções sempre presentes, divergência numérica vs qualitativa entre
comparador/memoria_research, confiança categórica (nunca número de
probabilidade), pontos de atenção honestos. Zero rede/Supabase/IA -
tudo em dicts já estruturados (mesmo formato que executor.py produz).

Macro Analyst (Fase F) roda DENTRO de montar_pareceres() em TODA chamada
de consolidacao.consolidar() (ver pareceres.py:_parecer_macro) e lê Rf/
IPCA via data/coordenador_central/premissas_automaticas.py:contexto_macro
- que por sua vez chama data/macro.py:obter_curva_pre/obter_focus_ipca.
Pra manter o invariante "zero rede" deste arquivo (documentado acima, já
valia antes da Fase F), um fixture autouse mocka essas 2 funções com os
MESMOS valores fixos (fake, mas plausíveis - mesma convenção de
tests/test_premissas_automaticas.py:_CURVA_PRE_FAKE/_FOCUS_IPCA_FAKE) em
todo teste deste arquivo, mesmo nos que nunca mencionam macro_analyst."""
import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.coordenador_central import consolidacao
from data.coordenador_central import pareceres as pareceres_mod
from data.coordenador_central import premissas_automaticas as _pa

_CURVA_PRE_FAKE = pd.DataFrame({
    "dias_uteis": [21, 252, 1260, 2520],
    "taxa_aa_pct": [13.75, 13.59, 14.21, 14.37],
    "data_referencia": ["2026-11-27"] * 4,
})

_FOCUS_IPCA_FAKE = pd.DataFrame({
    "ano_referencia": [2026, 2027, 2028],
    "mediana_pct": [5.15, 5.12, 4.00],
})


@pytest.fixture(autouse=True)
def _macro_mockado():
    with patch.object(_pa.macro, "obter_curva_pre", return_value=_CURVA_PRE_FAKE), \
         patch.object(_pa.macro, "obter_focus_ipca", return_value=_FOCUS_IPCA_FAKE):
        yield


_SECOES_OBRIGATORIAS = {
    "ticker", "resumo_executivo", "visao_especialistas", "evidencias",
    "divergencias", "pontos_atencao", "conclusao", "confianca", "pareceres_analistas", "sinal_comite",
}


def _resultado(especialista_id, disponivel=True, resumo="ok", evidencias=None, motivo=None, dados=None):
    return {
        "id": especialista_id, "execucao_id": "x", "disponivel": disponivel, "resumo": resumo,
        "evidencias": evidencias or [], "motivo_indisponivel": motivo, "duracao_ms": 10,
        "erro_tecnico": None, "dados": dados,
    }


def test_consolidar_dict_vazio_ainda_tem_as_8_secoes():
    consolidado = consolidacao.consolidar({}, ticker="PETR4")
    assert set(consolidado.keys()) == _SECOES_OBRIGATORIAS
    assert consolidado["confianca"]["categoria"] == consolidacao.CONFIANCA_INSUFICIENTE
    assert consolidado["ticker"] == "PETR4"


def test_consolidar_com_resultados_tem_as_8_secoes():
    resultados = {
        "comparador": _resultado("comparador", evidencias=[{"fonte": "Genial", "data": "2026-10-01", "link": "l", "titulo": "t"}]),
        "noticias": _resultado("noticias", disponivel=False, resumo=None, motivo="fonte indisponível"),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    assert set(consolidado.keys()) == _SECOES_OBRIGATORIAS
    assert "PETR4" in consolidado["resumo_executivo"]
    assert "comparador" in consolidado["visao_especialistas"]
    assert len(consolidado["evidencias"]) == 1
    assert consolidado["evidencias"][0]["especialista"] == "comparador"


def test_erro_tecnico_nunca_aparece_na_visao_especialistas():
    resultados = {"x": {**_resultado("x"), "erro_tecnico": "detalhe tecnico sensivel"}}
    consolidado = consolidacao.consolidar(resultados)
    assert "erro_tecnico" not in consolidado["visao_especialistas"]["x"]


def test_pontos_atencao_lista_especialistas_indisponiveis():
    resultados = {"noticias": _resultado("noticias", disponivel=False, resumo=None, motivo="fonte indisponível")}
    consolidado = consolidacao.consolidar(resultados)
    assert any("noticias" in p and "indisponível" in p for p in consolidado["pontos_atencao"])


def test_pontos_atencao_especialista_pulado_por_encadeamento():
    resultados = {"memoria_research": {**_resultado("memoria_research", resumo="não acionado"), "pulado": True}}
    consolidado = consolidacao.consolidar(resultados)
    assert any("não acionado" in p for p in consolidado["pontos_atencao"])


def test_confianca_alta_com_maioria_de_especialistas_com_evidencia():
    resultados = {
        "a": _resultado("a", evidencias=[{"fonte": "x"}]),
        "b": _resultado("b", evidencias=[{"fonte": "y"}]),
        "c": _resultado("c", evidencias=[{"fonte": "z"}]),
    }
    consolidado = consolidacao.consolidar(resultados)
    assert consolidado["confianca"]["categoria"] == consolidacao.CONFIANCA_ALTA
    # nunca um número de probabilidade na justificativa
    assert "%" not in consolidado["confianca"]["justificativa"]


def test_confianca_insuficiente_quando_nenhum_especialista_tem_evidencia():
    resultados = {"a": _resultado("a", evidencias=[]), "b": _resultado("b", disponivel=False, resumo=None, motivo="indisponível")}
    consolidado = consolidacao.consolidar(resultados)
    assert consolidado["confianca"]["categoria"] == consolidacao.CONFIANCA_INSUFICIENTE


def test_conclusao_rotula_cada_linha_com_tipo_evidencia():
    resultados = {"a": _resultado("a", evidencias=[{"fonte": "x"}]), "b": _resultado("b", evidencias=[{"fonte": "y"}])}
    consolidado = consolidacao.consolidar(resultados)
    assert all(linha.startswith("[") for linha in consolidado["conclusao"])


def test_conclusao_nao_forca_conclusao_quando_dados_insuficientes():
    consolidado = consolidacao.consolidar({})
    assert any("DADO_INSUFICIENTE" in linha or "INSUFICIENTE" in linha for linha in consolidado["conclusao"])


# ============================================================
# Divergência cross-especialista: comparador vs memoria_research
# ============================================================

_TABELA_COMPARADOR = [
    {"casa": "Genial", "recomendacao_original": "COMPRA", "recomendacao_categoria": "OTIMISTA", "preco_alvo": 40.0},
    {"casa": "XP", "recomendacao_original": "VENDA", "recomendacao_categoria": "CAUTELOSO", "preco_alvo": 20.0},
]


def test_divergencia_qualitativa_entre_comparador_e_memoria():
    resultados = {
        "comparador": _resultado("comparador", dados={"tabela_comparativa": _TABELA_COMPARADOR}),
        "memoria_research": _resultado("memoria_research", dados={"resultados": [
            {"casa": "Genial", "recomendacao": "VENDA", "preco_alvo": 40.0},
        ]}),
    }
    consolidado = consolidacao.consolidar(resultados)
    cross = consolidado["divergencias"]["cross_comparador_memoria"]
    assert cross is not None
    divergentes = [d for d in cross["divergencias"] if d["casa"] == "Genial"]
    assert any(d["tipo"] == "qualitativa" for d in divergentes)


def test_divergencia_numerica_entre_comparador_e_memoria():
    resultados = {
        "comparador": _resultado("comparador", dados={"tabela_comparativa": _TABELA_COMPARADOR}),
        "memoria_research": _resultado("memoria_research", dados={"resultados": [
            {"casa": "XP", "recomendacao": "VENDA", "preco_alvo": 25.0},
        ]}),
    }
    consolidado = consolidacao.consolidar(resultados)
    cross = consolidado["divergencias"]["cross_comparador_memoria"]
    divergentes = [d for d in cross["divergencias"] if d["casa"] == "XP"]
    assert any(d["tipo"] == "numerica" and d["campo"] == "preco_alvo" for d in divergentes)


def test_sem_divergencia_quando_dados_concordam():
    resultados = {
        "comparador": _resultado("comparador", dados={"tabela_comparativa": _TABELA_COMPARADOR}),
        "memoria_research": _resultado("memoria_research", dados={"resultados": [
            {"casa": "Genial", "recomendacao": "COMPRA", "preco_alvo": 40.0},
            {"casa": "XP", "recomendacao": "VENDA", "preco_alvo": 20.0},
        ]}),
    }
    consolidado = consolidacao.consolidar(resultados)
    cross = consolidado["divergencias"]["cross_comparador_memoria"]
    assert cross["divergencias"] == []


def test_conclusao_usa_rotulo_de_exibicao_nunca_a_constante_crua():
    """Achado real na validação visual (2026-11-01): a conclusão mostrava
    "[CALCULO_INTERNO]" cru (constante interna de data/radar.py) em vez
    de "CÁLCULO INTERNO" (mesmo rótulo já usado em ui/analises_tab.py) -
    nenhuma constante TIPO_* (com underscore) pode vazar pro texto final."""
    resultados = {"noticias": _resultado("noticias", disponivel=True, evidencias=[{"fonte": "x"}])}
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    texto_conclusao = " ".join(consolidado["conclusao"])
    assert "CALCULO_INTERNO" not in texto_conclusao
    assert "DADO_INSUFICIENTE" not in texto_conclusao
    assert "CÁLCULO INTERNO" in texto_conclusao or "FATO" in texto_conclusao


def test_divergencia_none_quando_falta_um_dos_dois_especialistas():
    resultados = {"comparador": _resultado("comparador", dados={"tabela_comparativa": _TABELA_COMPARADOR})}
    consolidado = consolidacao.consolidar(resultados)
    assert consolidado["divergencias"]["cross_comparador_memoria"] is None


def test_consolidar_monta_pareceres_e_research_com_preco_alvo_atribuido():
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": {"preco": 20.0, "roe": 15.0, "margem_liquida": 12.0,
                            "divida_liquida_ebitda": 1.0, "fluxo_caixa_livre": 100.0, "pl": 12.0},
            "fundamentos_historicos": {"disponivel": True,
                "receita_liquida": {"yoy_pct_serie": [8.0, 12.0]},
                "roic_pct": {"serie": [3.5]}},
            "comparativo_setorial": {"pl_mediana": 18.0},
            "cobertura_research": {"cobertura": []},
        }),
        "comparador": _resultado("comparador", dados={
            "dispersao_precos_alvo": {"mediana": 25.0, "minimo": 22.0, "maximo": 28.0,
                                      "n_casas_com_preco_alvo": 2},
            "tabela_comparativa": [
                {"casa": "BTG Pactual", "recomendacao_categoria": "OTIMISTA",
                 "preco_alvo": 25.0, "data_publicacao": "2026-10-20",
                 "titulo": "Relatório teste", "link": "https://example.com/research"},
                {"casa": "XP Investimentos", "recomendacao_categoria": "CAUTELOSO",
                 "preco_alvo": 18.0},
                {"casa": "Genial Analisa", "recomendacao_categoria": "CAUTELOSO",
                 "preco_alvo": 10.0},
            ],
        }),
        "memoria_research": _resultado("memoria_research", dados={"resultados": [
            {"casa": "BTG Pactual", "preco_alvo": 25.0, "premissas": ["ganho de market share"],
             "riscos": ["câmbio volátil"], "projecoes": {"receita": "12% a.a."},
             "titulo": "Iniciação de cobertura", "link": "https://example.com/btg"},
            {"casa": "Monte Bravo", "preco_alvo": 27.5, "premissas": ["expansão de capacidade"],
             "riscos": ["execução do capex"], "projecoes": {"receita": "10% a.a."},
             "titulo": "Atualização", "link": "https://example.com/mb"},
        ]}),
        "resultados_corporativos": _resultado("resultados_corporativos", dados={
            "disponivel": True, "periodo_label": "3T2026",
            "metricas": {
                "receita_liquida": {"yoy_variacao_pct": 12.0},
                "ebit": {"yoy_variacao_pct": -3.0},
                "lucro_liquido_consolidado": {"yoy_variacao_pct": 8.0},
            },
            "margem_bruta_pct": 25.0, "margem_bruta_yoy_anterior_pct": 23.0,
            "balanco_fluxo_caixa": {"roic_pct": 4.0}, "fontes": [], "limitacoes": [],
        }),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    pareceres = consolidado["pareceres_analistas"]
    # 5 analistas "clássicos" + macro_analyst (Fase F) + bear_case
    # (Fase D) - os 2 últimos sempre presentes, mesmo quando sem dado
    # real pra opinar (ver testes dedicados abaixo/mais abaixo).
    assert len(pareceres["analistas"]) == 7
    ids_pareceres = {item["id"] for item in pareceres["analistas"]}
    assert {"model_builder", "valuation_reviewer", "valuation_comparables"} <= ids_pareceres
    assert pareceres["preco_alvo_consenso"]["mediana"] == 26.25
    assert pareceres["preco_alvo_consenso"]["upside_pct"] == 31.25
    assert [c["casa"] for c in pareceres["casas_research"]] == ["BTG Pactual", "Monte Bravo"]
    assert pareceres["casas_research"][0]["tese"] == ["ganho de market share"]
    assert pareceres["casas_research"][0]["contras"] == ["câmbio volátil"]
    assert pareceres["casas_research"][0]["preco_alvo"] == 25.0
    assert pareceres["analistas"][2]["preco_alvo"] == 30.0
    assert pareceres["analistas"][2]["upside_pct"] == 50.0
    assert pareceres["analistas"][2]["preco_alvo_rotulo"].startswith("Estimativa mecânica")
    assert [x["recomendacao"] for x in pareceres["analistas"][:3]] == ["COMPRA", "COMPRA", "COMPRA"]
    assert next(x for x in pareceres["analistas"] if x["id"] == "model_builder")["recomendacao"] == "INSUFICIENTE"
    assert next(x for x in pareceres["analistas"] if x["id"] == "valuation_reviewer")["recomendacao"] == "INSUFICIENTE"
    assert "Leitura construtiva" in pareceres["analistas"][0]["tese"]
    assert "Leitura construtiva" in pareceres["analistas"][1]["tese"]
    assert any("ROIC trimestral positivo" in x for x in pareceres["analistas"][0]["pros"])
    assert consolidado["sinal_comite"]["sinal"] in {"COMPRA", "VENDA", "NEUTRO", "INSUFICIENTE"}
    assert consolidado["sinal_comite"]["preco_alvo_modelo"] == 30.0
    assert consolidado["sinal_comite"]["preco_alvo_consenso"] == 26.25


def test_consolidar_sem_research_nao_inventa_preco_alvo():
    consolidado = consolidacao.consolidar({})
    pareceres = consolidado["pareceres_analistas"]
    assert pareceres["preco_alvo_consenso"]["mediana"] is None
    assert all(a["preco_alvo"] is None for a in pareceres["analistas"])
    assert pareceres["casas_research"] == []


def test_especialista_pulado_nao_reduz_confianca_nem_conta_como_acionado():
    resultados = {
        "comparador": _resultado("comparador", evidencias=[{"fonte": "casa"}]),
        "noticias": _resultado("noticias", disponivel=False, resumo=None, motivo="fonte indisponível"),
        "memoria_research": {**_resultado("memoria_research", resumo="não necessário"), "pulado": True},
    }
    consolidado = consolidacao.consolidar(resultados, ticker="WEGE3")
    assert consolidado["confianca"]["categoria"] == consolidacao.CONFIANCA_MEDIA
    assert "1 de 2 especialista(s) acionado(s)" in consolidado["resumo_executivo"]
    assert any("1 de 2 especialista(s) acionado(s)" in linha for linha in consolidado["conclusao"])


def test_especialista_pulado_sozinho_nao_cria_confianca():
    resultados = {
        "memoria_research": {**_resultado("memoria_research", resumo="não necessário"), "pulado": True},
    }
    consolidado = consolidacao.consolidar(resultados)
    assert consolidado["confianca"]["categoria"] == consolidacao.CONFIANCA_INSUFICIENTE
    assert "0 especialista(s) acionado(s)" in consolidado["resumo_executivo"]


def test_model_builder_e_valuation_reviewer_aparecem_com_pareceres_distintos():
    resultados = {
        "model_builder": _resultado("model_builder", dados={
            "disponivel": True, "metodo": "DCF de 5 anos",
            "fonte_premissas": "CVM + premissas manuais",
            "cenarios": {"pessimista": {"preco_alvo": 20.0}, "base": {"preco_alvo": 30.0}, "otimista": {"preco_alvo": 40.0}},
            "sensibilidade": {"disponivel": True, "linhas": []},
        }),
        "valuation_reviewer": _resultado("valuation_reviewer", dados={
            "disponivel": True, "aprovado": True,
            "precos_alvo_revisados": {"pessimista": 20.0, "base": 30.0, "otimista": 40.0},
            "achados": [], "limitacoes": [],
        }),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    pareceres = consolidado["pareceres_analistas"]["analistas"]
    por_id = {item["id"]: item for item in pareceres}
    assert "model_builder" in por_id
    assert "valuation_reviewer" in por_id
    assert por_id["model_builder"]["cenarios"]["base"]["preco_alvo"] == 30.0
    assert por_id["valuation_reviewer"]["recomendacao"] == "APROVADO"


def test_model_builder_propaga_valor_esperado_ate_o_consolidado():
    """Fase B (docs/auditoria-valuation-autonomo-cenarios-20261130.md):
    o valor esperado ponderado calculado em modelagem.py precisa chegar
    intacto até o parecer do Model Builder dentro do consolidado - é daí
    que ui/visao_360_tab.py o lê (`_analista(consolidado,
    "model_builder").get("valor_esperado")`)."""
    resultados = {
        "model_builder": _resultado("model_builder", dados={
            "disponivel": True, "metodo": "DCF de 5 anos",
            "fonte_premissas": "CVM + premissas manuais",
            "cenarios": {"pessimista": {"preco_alvo": 20.0}, "base": {"preco_alvo": 30.0}, "otimista": {"preco_alvo": 40.0}},
            "sensibilidade": {"disponivel": True, "linhas": []},
            "valor_esperado": {
                "valor": 30.0, "probabilidades": {"pessimista": 0.25, "base": 0.5, "otimista": 0.25},
                "heuristica": True, "metodo": "Média ponderada heurística 25/50/25...",
            },
        }),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    por_id = {item["id"]: item for item in consolidado["pareceres_analistas"]["analistas"]}
    assert por_id["model_builder"]["valor_esperado"]["valor"] == 30.0
    assert por_id["model_builder"]["valor_esperado"]["heuristica"] is True


def test_model_builder_sem_valor_esperado_quando_dcf_bloqueado():
    """cenarios={} (DCF bloqueado, ex. BPAC11) - valor_esperado chega
    como None no parecer consolidado, nunca um número fabricado."""
    resultados = {
        "model_builder": _resultado("model_builder", dados={
            "disponivel": False, "motivo": "payout ausente", "cenarios": {},
            "sensibilidade": None, "valor_esperado": None,
        }),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="BPAC11")
    por_id = {item["id"]: item for item in consolidado["pareceres_analistas"]["analistas"]}
    assert por_id["model_builder"]["valor_esperado"] is None


def test_valuation_reviewer_expoe_dcf_e_achados_reais_para_a_ui():
    """Achado real (auditoria 2026-11-11): ui/coordenador_tab.py:
    _render_parecer_valuation_reviewer sempre lê analista["dcf"], mas
    montar_pareceres nunca preenchia essa chave para o parecer do
    Valuation Reviewer - a aba sempre caía no ramo "DCF indisponível",
    mesmo quando o Model Builder tinha DCF completo, e os achados reais
    da auditoria (revisar_valuation) eram descartados sem nunca aparecer
    na UI. Este teste fixa o contrato: dcf.cenarios/premissas reaproveitam
    o Model Builder, e achados de auditoria viram pontos contrários."""
    resultados = {
        "model_builder": _resultado("model_builder", dados={
            "disponivel": True, "metodo": "DCF de 5 anos",
            "fonte_premissas": "CVM + premissas manuais", "data_base": "2026-09-30",
            "moeda": "R$",
            "cenarios": {
                "pessimista": {"preco_alvo": 20.0, "upside_pct": -20.0},
                "base": {"preco_alvo": 30.0, "upside_pct": 20.0},
                "otimista": {"preco_alvo": 40.0, "upside_pct": 60.0},
            },
            "premissas": {"wacc": 0.12, "g_terminal": 0.03},
            "sensibilidade": {"disponivel": True, "linhas": []},
        }),
        "valuation_reviewer": _resultado("valuation_reviewer", dados={
            "disponivel": True, "aprovado": False,
            "precos_alvo_revisados": {"pessimista": 20.0, "base": 30.0, "otimista": 40.0},
            "achados": [{"tipo": "RASTREABILIDADE", "descricao": "Data-base do modelo não identificada."}],
            "limitacoes": ["Revisão determinística; não substitui validação humana."],
        }),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    reviewer = next(a for a in consolidado["pareceres_analistas"]["analistas"] if a["id"] == "valuation_reviewer")
    assert reviewer["recomendacao"] == "COM RESSALVAS"
    assert reviewer["dcf"]["disponivel"] is True
    assert reviewer["dcf"]["cenarios"]["base"]["preco_alvo"] == 30.0
    assert reviewer["dcf"]["premissas"]["wacc"] == 0.12
    assert reviewer["upside_pct"] == 20.0
    assert any("RASTREABILIDADE" in c for c in reviewer["contras"])
    assert reviewer["limitacoes"] == ["Revisão determinística; não substitui validação humana."]


def test_valuation_reviewer_sem_model_builder_disponivel_declara_dcf_indisponivel():
    resultados = {
        "valuation_reviewer": _resultado("valuation_reviewer", dados={
            "disponivel": False, "motivo": "Model Builder não entregou um DCF válido; revisão independente bloqueada.",
            "achados": [], "limitacoes": [],
        }),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    reviewer = next(a for a in consolidado["pareceres_analistas"]["analistas"] if a["id"] == "valuation_reviewer")
    assert reviewer["recomendacao"] == "INSUFICIENTE"
    assert reviewer["dcf"]["disponivel"] is False


def test_sinal_comite_usa_preco_alvo_e_upside_do_model_builder():
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "ticker": "PETR4", "fundamentos": {"preco": 25.0, "moeda": "BRL"},
        }),
        "model_builder": _resultado("model_builder", dados={
            "disponivel": True,
            "cenarios": {
                "pessimista": {"preco_alvo": 20.0, "upside_pct": -20.0},
                "base": {"preco_alvo": 30.0, "upside_pct": 20.0},
                "otimista": {"preco_alvo": 40.0, "upside_pct": 60.0},
            },
        }),
        "valuation_reviewer": _resultado("valuation_reviewer", dados={
            "disponivel": True, "aprovado": True,
            "precos_alvo_revisados": {"pessimista": 20.0, "base": 30.0, "otimista": 40.0},
            "achados": [], "limitacoes": [],
        }),
    }
    sinal = consolidacao.consolidar(resultados, ticker="PETR4")["sinal_comite"]
    assert sinal["preco_alvo_modelo"] == 30.0
    assert sinal["upside_modelo_pct"] == 20.0
    assert sinal["horizonte_dcf"] == "5 anos de fluxo de caixa explícito + valor terminal (Gordon Growth)"


def test_horizonte_dcf_descreve_pvp_gordon_para_instituicao_financeira():
    """2026-11-29 (premissas automáticas sempre presentes, modelo
    setorial): "5 anos de fluxo de caixa explícito" descreve só o DCF de
    FCFF - pra banco/seguradora (P/VP justificado de Gordon, ver
    data/coordenador_central/valuation_setorial.py), não há projeção
    explícita de anos nenhuma; o texto precisa refletir o método real
    usado (metodo_valuation do parecer do model_builder), não presumir
    DCF sempre que há cenário-base."""
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "ticker": "BBSE3", "fundamentos": {"preco": 37.34, "moeda": "BRL"},
        }),
        "model_builder": _resultado("model_builder", dados={
            "disponivel": True, "metodo_valuation": "PVP_GORDON",
            "cenarios": {
                "pessimista": {"preco_alvo": 30.0, "upside_pct": -19.7},
                "base": {"preco_alvo": 32.0, "upside_pct": -14.3},
                "otimista": {"preco_alvo": 34.0, "upside_pct": -9.0},
            },
        }),
        "valuation_reviewer": _resultado("valuation_reviewer", dados={
            "disponivel": True, "aprovado": True,
            "precos_alvo_revisados": {"pessimista": 30.0, "base": 32.0, "otimista": 34.0},
            "achados": [], "limitacoes": [],
        }),
    }
    sinal = consolidacao.consolidar(resultados, ticker="BBSE3")["sinal_comite"]
    assert sinal["preco_alvo_modelo"] == 32.0
    assert "Gordon" in sinal["horizonte_dcf"]
    assert "5 anos" not in sinal["horizonte_dcf"]
    assert sinal["metodo_valuation_modelo"] == "PVP_GORDON"


def test_sinal_comite_expoe_preco_atual_e_data_de_referencia():
    """Achado real (auditoria 2026-11-11): o cabeçalho da análise
    (ui/coordenador_tab.py:_render_cabecalho_decisao) não mostrava o
    preço atual nem a data de referência da cotação em lugar nenhum,
    apesar do dado já existir em fundamentos (data/radar.py:linha_valuation).
    sinal_comite agora propaga os dois - consolidacao.py nunca recalcula
    preço, só repassa o que já veio de analise_ticker."""
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": {"preco": 36.9, "moeda": "R$", "consultado_em": "2026-11-11T14:00:00-03:00"},
        }),
    }
    sinal = consolidacao.consolidar(resultados, ticker="PETR4")["sinal_comite"]
    assert sinal["preco_atual"] == 36.9
    assert sinal["preco_atual_consultado_em"] == "2026-11-11T14:00:00-03:00"


def test_sinal_comite_sem_fundamentos_declara_preco_atual_ausente():
    sinal = consolidacao.consolidar({}, ticker="PETR4")["sinal_comite"]
    assert sinal["preco_atual"] is None
    assert sinal["preco_atual_consultado_em"] is None


# ============================================================
# Divergência entre os PRÓPRIOS pareceres do Comitê - diferente da
# cross_comparador_memoria (que compara 2 fontes EXTERNAS sobre a
# mesma casa). Aqui o conflito é entre os especialistas internos
# (market_researcher/earnings_reviewer/valuation_comparables) a
# partir dos MESMOS dados de entrada.
# ============================================================

# Fundamentos desenhados pra produzir um conflito real: indicadores
# operacionais fortes (ROE/margem/dívida/FCF positivos) levam o Market
# Researcher a COMPRA, mas o P/L muito acima da mediana setorial (30x
# vs 10x) leva o Valuation por Múltiplos a VENDA - mesmo ticket, duas
# leituras opostas.
_FUNDAMENTOS_DIVERGENTES = {
    "preco": 20.0, "roe": 25.0, "margem_liquida": 20.0,
    "divida_liquida_ebitda": 0.5, "fluxo_caixa_livre": 500.0, "pl": 30.0,
}
_SETORIAL_DIVERGENTE = {"pl_mediana": 10.0}

# Mesmos indicadores, mas com P/L alinhado ao setor (múltiplo barato
# relativo) - Market Researcher e Valuation concordam em COMPRA.
_FUNDAMENTOS_CONCORDANTES = {
    "preco": 20.0, "roe": 25.0, "margem_liquida": 20.0,
    "divida_liquida_ebitda": 0.5, "fluxo_caixa_livre": 500.0, "pl": 10.0,
}
_SETORIAL_CONCORDANTE = {"pl_mediana": 18.0}


def test_divergencia_entre_analistas_do_comite_quando_recomendacoes_comparaveis_discordam():
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_DIVERGENTES,
            "comparativo_setorial": _SETORIAL_DIVERGENTE,
        }),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    pareceres = {a["id"]: a.get("recomendacao") for a in consolidado["pareceres_analistas"]["analistas"]}
    assert pareceres["market_researcher"] == "COMPRA"
    assert pareceres["valuation_comparables"] == "VENDA"

    divergencia = consolidado["divergencias"]["entre_analistas_comite"]
    assert divergencia is not None
    assert divergencia["divergente"] is True
    assert divergencia["categorias"]["market_researcher"] == "COMPRA"
    assert divergencia["categorias"]["valuation_comparables"] == "VENDA"
    assert any("comitê" in p and "DIVERGEM" in p for p in consolidado["pontos_atencao"])
    assert any("divergem entre si" in linha for linha in consolidado["conclusao"])


def test_sem_divergencia_entre_analistas_do_comite_quando_recomendacoes_concordam():
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_CONCORDANTES,
            "comparativo_setorial": _SETORIAL_CONCORDANTE,
        }),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    divergencia = consolidado["divergencias"]["entre_analistas_comite"]
    assert divergencia is not None
    assert divergencia["divergente"] is False
    assert not any("comitê" in p and "DIVERGEM" in p for p in consolidado["pontos_atencao"])
    assert not any("divergem entre si" in linha for linha in consolidado["conclusao"])


def test_divergencia_entre_analistas_do_comite_none_quando_menos_de_dois_comparaveis():
    # Sem nenhum dado de entrada, market_researcher e valuation_comparables
    # caem em "SEM BASE SUFICIENTE"/"VALUATION INSUFICIENTE" (recomendacao
    # INSUFICIENTE, fora da escala comparável) e earnings_reviewer nem
    # chega a ter a chave "recomendacao" (nota indisponível) - 0 analistas
    # comparáveis, nunca "concordam por falta de dado".
    consolidado = consolidacao.consolidar({}, ticker="PETR4")
    assert consolidado["divergencias"]["entre_analistas_comite"] is None


def test_confianca_rebaixada_de_alta_para_media_quando_comite_diverge():
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_DIVERGENTES,
            "comparativo_setorial": _SETORIAL_DIVERGENTE,
        }),
        "comparador": _resultado("comparador", evidencias=[{"fonte": "x"}]),
        "memoria_research": _resultado("memoria_research", evidencias=[{"fonte": "y"}]),
        "noticias": _resultado("noticias", evidencias=[{"fonte": "z"}]),
    }
    # Confirma a premissa do teste: sem o rebaixamento por divergência,
    # este cenário (3 de 4 acionados com evidência real) classificaria ALTA.
    confianca_sem_divergencia = consolidacao._confianca(resultados, divergencia_comite=None)
    assert confianca_sem_divergencia["categoria"] == consolidacao.CONFIANCA_ALTA

    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    assert consolidado["divergencias"]["entre_analistas_comite"]["divergente"] is True
    assert consolidado["confianca"]["categoria"] == consolidacao.CONFIANCA_MEDIA
    assert "Rebaixada de ALTA para MEDIA" in consolidado["confianca"]["justificativa"]
    assert "%" not in consolidado["confianca"]["justificativa"]


def test_confianca_nao_rebaixa_quando_comite_concorda_mesmo_com_muita_evidencia():
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_CONCORDANTES,
            "comparativo_setorial": _SETORIAL_CONCORDANTE,
        }),
        "comparador": _resultado("comparador", evidencias=[{"fonte": "x"}]),
        "memoria_research": _resultado("memoria_research", evidencias=[{"fonte": "y"}]),
        "noticias": _resultado("noticias", evidencias=[{"fonte": "z"}]),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    assert consolidado["divergencias"]["entre_analistas_comite"]["divergente"] is False
    assert consolidado["confianca"]["categoria"] == consolidacao.CONFIANCA_ALTA
    assert "Rebaixada" not in consolidado["confianca"]["justificativa"]


def test_model_builder_e_valuation_reviewer_nunca_entram_na_divergencia_entre_analistas():
    """model_builder (MODELADO/INSUFICIENTE) e valuation_reviewer (APROVADO/
    COM RESSALVAS/INSUFICIENTE) respondem perguntas diferentes de
    market_researcher/earnings_reviewer/valuation_comparables (COMPRA/
    VENDA/NEUTRO) - nunca podem ser contados como "divergência de
    recomendação" só por estarem fora dessa escala."""
    resultados = {
        "model_builder": _resultado("model_builder", dados={
            "disponivel": True, "metodo": "DCF de 5 anos",
            "fonte_premissas": "CVM + premissas manuais",
            "cenarios": {"pessimista": {"preco_alvo": 20.0}, "base": {"preco_alvo": 30.0}, "otimista": {"preco_alvo": 40.0}},
            "sensibilidade": {"disponivel": True, "linhas": []},
        }),
        "valuation_reviewer": _resultado("valuation_reviewer", dados={
            "disponivel": True, "aprovado": True,
            "precos_alvo_revisados": {"pessimista": 20.0, "base": 30.0, "otimista": 40.0},
            "achados": [], "limitacoes": [],
        }),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    assert consolidado["divergencias"]["entre_analistas_comite"] is None


# ============================================================
# INTEGRIDADE ANALÍTICA (revisão estrutural 2026-11-28)
#
# Os testes abaixo nasceram de achados REPRODUZIDOS com a análise de
# BBSE3 realmente persistida em produção (execução de 2026-11-28T04:18):
# recomendação COMPRA (score +5) sem nenhum preço justo, mas com rótulo
# de método preenchido; duas confianças divergentes com o mesmo nome no
# mesmo payload; potencial recalculado na tela com outra data-base.
# ============================================================

# Perfil real de BBSE3 na data do achado: rentabilidade/margem/caixa
# excelentes e NENHUMA base de valuation (o setor "Seguros" tem 3 papéis
# no universo, logo 2 pares - abaixo do mínimo de 3 exigido por
# data/radar.py:comparaveis_setor).
_FUNDAMENTOS_SEM_VALUATION = {
    "preco": 37.34, "roe": 69.74, "margem_liquida": 88.22,
    "divida_liquida_ebitda": -0.45, "fluxo_caixa_livre": 5702759936.0,
    "pl": 7.87, "moeda": "BRL",
}
_SETORIAL_INSUFICIENTE = {
    "setor": "Seguros", "pares_considerados": 2, "insuficiente": True,
    "pl_mediana": None, "motivo": "menos de 3 pares do setor com dado válido",
}


def test_rotulo_de_metodo_nunca_existe_sem_preco_justo_correspondente():
    """`metodo_preco_alvo_modelo` descrevia um método para um preço que
    não existia (achado real em BBSE3: preco_alvo_modelo=None com
    metodo="Estimativa mecânica por P/L setorial..."). Rótulo de
    metodologia sem o número é pior que a ausência - sugere que o cálculo
    foi feito. A ausência passa a ter motivo estruturado próprio."""
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_SEM_VALUATION,
            "comparativo_setorial": _SETORIAL_INSUFICIENTE,
        }),
    }
    sinal = consolidacao.consolidar(resultados, ticker="BBSE3")["sinal_comite"]
    assert sinal["preco_alvo_modelo"] is None
    assert sinal["metodo_preco_alvo_modelo"] is None, "método não pode existir sem preço justo"

    motivo = sinal["motivo_preco_alvo_modelo"]
    assert motivo["n_caminhos_bloqueados"] >= 2
    por_caminho = {m["caminho"]: m for m in motivo["motivos"]}
    assert "Múltiplo relativo (P/L do setor)" in por_caminho
    assert "Consenso das casas de research" in por_caminho
    # o motivo REAL que a fonte reportou, nunca um texto genérico
    assert "menos de 3 pares" in por_caminho["Múltiplo relativo (P/L do setor)"]["motivo"]
    assert por_caminho["Múltiplo relativo (P/L do setor)"]["pares_considerados"] == 2


def test_metodo_do_preco_justo_sobrevive_quando_o_preco_existe():
    """Contraprova: com DCF calculado, o rótulo de método continua
    presente e nenhum motivo de ausência é inventado."""
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={"fundamentos": _FUNDAMENTOS_CONCORDANTES}),
        "model_builder": _resultado("model_builder", dados={
            "disponivel": True, "metodo": "DCF de 5 anos",
            "fonte_premissas": "premissas manuais", "data_base": "2026-11-28",
            "cenarios": {"base": {"preco_alvo": 30.0, "upside_pct": 50.0}},
            "sensibilidade": {"disponivel": True, "linhas": []},
        }),
    }
    sinal = consolidacao.consolidar(resultados, ticker="PETR4")["sinal_comite"]
    assert sinal["preco_alvo_modelo"] == 30.0
    assert "Model Builder" in sinal["metodo_preco_alvo_modelo"]
    assert sinal["motivo_preco_alvo_modelo"] is None


def test_as_duas_confiancas_aparecem_separadas_com_o_que_cada_uma_mede():
    """Achado real: `confianca["categoria"]` (proporção de especialistas
    com evidência) devolvia BAIXA enquanto `sinal_comite["confianca"]`
    (dimensões do score) devolvia MEDIA para a MESMA análise de BBSE3 -
    duas respostas corretas em critérios diferentes, com o mesmo nome,
    lidas por consumidores diferentes sem saber (a Visão 360 lê a
    primeira; data/carteira_recomendada.py lê a segunda). Nenhuma das
    duas fórmulas muda aqui - as duas passam a aparecer dizendo o que
    medem, e a divergência fica marcada."""
    resultados = {
        "analise_ticker": _resultado("analise_ticker", evidencias=[], dados={
            "fundamentos": _FUNDAMENTOS_SEM_VALUATION,
            "comparativo_setorial": _SETORIAL_INSUFICIENTE,
        }),
        "comparador": _resultado("comparador", evidencias=[]),
        "noticias": _resultado("noticias", evidencias=[{"fonte": "n"}]),
    }
    confianca = consolidacao.consolidar(resultados, ticker="BBSE3")["confianca"]

    assert confianca["categoria"] == consolidacao.CONFIANCA_BAIXA
    assert set(confianca["o_que_cada_confianca_mede"]) == {"categoria", "categoria_score_quantitativo"}
    assert confianca["categoria_score_quantitativo"] is not None
    assert confianca["divergem_entre_si"] == (
        confianca["categoria"] != confianca["categoria_score_quantitativo"]
    )

    # Item 8 do pedido: valuation ausente precisa LIMITAR a convicção de
    # forma explícita - sem este módulo decidir rebaixar a categoria por
    # conta própria (isso é critério de produto, não bug).
    assert any("preço justo" in x for x in confianca["limitacoes"])
    assert "Valuation relativo (P/L contra a mediana do setor)" in confianca["dimensoes_nao_avaliadas"]
    assert "Rentabilidade (ROE)" not in confianca["dimensoes_nao_avaliadas"]


def test_potencial_de_cada_referencia_vem_junto_do_preco_base_que_o_originou():
    """Pedido explícito desta missão: o potencial deixa de ser
    recalculado na camada de UI. `precos_referencia` traz os 3 caminhos
    de preço justo já com upside E com o preço-base contra o qual foi
    medido - a tela não precisa dividir dois números nem escolher qual
    cotação usar (o que produzia dois potenciais diferentes, de
    data-base diferente, pro mesmo preço-alvo)."""
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": {**_FUNDAMENTOS_CONCORDANTES, "consultado_em": "2026-11-28T01:18:44-03:00"},
            "comparativo_setorial": _SETORIAL_CONCORDANTE,
        }),
    }
    sinal = consolidacao.consolidar(resultados, ticker="PETR4")["sinal_comite"]
    referencias = {r["chave"]: r for r in sinal["precos_referencia"]}
    assert set(referencias) == {"modelo", "pl_setorial", "consenso"}

    pl_setorial = referencias["pl_setorial"]
    assert pl_setorial["preco_alvo"] is not None
    assert pl_setorial["upside_pct"] == sinal["upside_pl_setorial_pct"]
    assert pl_setorial["preco_base"] == sinal["preco_atual"]
    assert pl_setorial["preco_base_em"] == "2026-11-28T01:18:44-03:00"
    assert pl_setorial["origem"] == "cálculo interno sobre múltiplo de pares"

    # Referência sem preço nunca ganha rótulo de método (mesma regra do
    # preço justo do modelo).
    assert referencias["consenso"]["preco_alvo"] is None
    assert referencias["consenso"]["metodo"] is None


def test_earnings_reviewer_tem_a_mesma_identidade_e_as_mesmas_chaves_nos_dois_caminhos():
    """O MESMO especialista aparecia com 2 nomes diferentes dependendo
    apenas de a CVM ter respondido (achado real em BBSE3, onde o Earnings
    Reviewer é indisponível por design - seguradora usa plano de contas
    COSIF): "Earnings Reviewer — Analista de Resultados" sem nota contra
    "Analista de Resultados" com nota. Na lista lateral de especialistas
    da Visão 360 e no histórico do Comitê isso parecia um sexto
    especialista. O caminho indisponível também omitia a chave
    "recomendacao" (chegava como None na UI) em vez de afirmar
    INSUFICIENTE."""
    motivo_cosif = ("instituição financeira/seguradora (Seguros) usa plano de contas regulatório "
                    "próprio (COSIF) - dado não calculado para evitar rótulo incorreto")
    indisponivel = {
        "analise_ticker": _resultado("analise_ticker", dados={"fundamentos": _FUNDAMENTOS_SEM_VALUATION}),
        "resultados_corporativos": _resultado(
            "resultados_corporativos", disponivel=False,
            dados={"disponivel": False, "motivo": motivo_cosif},
        ),
    }
    disponivel = {
        "analise_ticker": _resultado("analise_ticker", dados={"fundamentos": _FUNDAMENTOS_CONCORDANTES}),
        "resultados_corporativos": _resultado("resultados_corporativos", dados={
            "disponivel": True, "periodo_label": "3T26",
            "metricas": {
                "receita_liquida": {"yoy_variacao_pct": 12.0},
                "lucro_liquido_consolidado": {"yoy_variacao_pct": 8.0},
            },
        }),
    }

    def earnings(resultados, ticker):
        analistas = consolidacao.consolidar(resultados, ticker=ticker)["pareceres_analistas"]["analistas"]
        return next(a for a in analistas if a["id"] == "earnings_reviewer")

    sem_nota = earnings(indisponivel, "BBSE3")
    com_nota = earnings(disponivel, "PETR4")

    assert sem_nota["nome"] == com_nota["nome"], "mesmo especialista nunca pode ter 2 nomes"
    assert sem_nota["especialidade"] == com_nota["especialidade"]
    # contrato de chaves idêntico - nunca um subconjunto quando falta dado
    assert set(com_nota) - set(sem_nota) == set()
    # "sem base pra opinar" é AFIRMADO, não inferido por quem lê
    assert sem_nota["recomendacao"] == "INSUFICIENTE"
    assert "COSIF" in sem_nota["tese"]
    # e segue contando corretamente como especialista sem parecer
    assert com_nota["recomendacao"] in ("COMPRA", "VENDA", "NEUTRO")


# ============================================================
# REVISÃO INDEPENDENTE DA PR #372
# ============================================================

def test_rotulo_de_metodo_e_anulado_na_FONTE_nao_so_na_copia():
    """Achado 4: a PR #372 anulou só a cópia derivada em consolidacao.py
    (`sinal_comite["metodo_preco_alvo_modelo"]`), deixando a FONTE errada
    em `pareceres_analistas` - qualquer consumidor que leia o parecer
    direto reproduzia o bug. Agora o rótulo some na origem, nos 3
    analistas que publicam preço-alvo."""
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_SEM_VALUATION,
            "comparativo_setorial": _SETORIAL_INSUFICIENTE,
        }),
    }
    analistas = {
        a["id"]: a for a in
        consolidacao.consolidar(resultados, ticker="BBSE3")["pareceres_analistas"]["analistas"]
    }
    for id_analista in ("valuation_comparables", "model_builder", "valuation_reviewer"):
        parecer = analistas[id_analista]
        assert parecer.get("preco_alvo") is None, id_analista
        assert parecer.get("preco_alvo_rotulo") is None, (
            f"{id_analista}: rótulo de método sem preço correspondente"
        )


def test_rotulo_do_parecer_de_valuation_sobrevive_com_estimativa_por_pl_setorial():
    """Contraprova do achado 4: quando a estimativa mecânica por P/L
    setorial EXISTE (sem DCF), o rótulo que a descreve continua lá."""
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_CONCORDANTES,
            "comparativo_setorial": _SETORIAL_CONCORDANTE,
        }),
    }
    valuation = next(
        a for a in consolidacao.consolidar(resultados, ticker="PETR4")["pareceres_analistas"]["analistas"]
        if a["id"] == "valuation_comparables"
    )
    assert valuation["preco_alvo"] is not None
    assert "P/L setorial" in valuation["preco_alvo_rotulo"]


def test_categoria_mais_exigente_e_calculada_de_verdade_nao_suposta():
    """Achado 6: a UI afirmava que a confiança exibida era "a mais
    exigente das duas" sem que nada no código tivesse comparado as duas
    escalas. Agora a consolidação ordena de fato."""
    assert consolidacao._categoria_mais_exigente("ALTA", "BAIXA") == "BAIXA"
    assert consolidacao._categoria_mais_exigente("BAIXA", "ALTA") == "BAIXA"
    assert consolidacao._categoria_mais_exigente("MEDIA", "INSUFICIENTE") == "INSUFICIENTE"
    assert consolidacao._categoria_mais_exigente("ALTA", "ALTA") == "ALTA"
    # categoria desconhecida/ausente nunca vira a resposta por acidente
    assert consolidacao._categoria_mais_exigente("ALTA", None) == "ALTA"
    assert consolidacao._categoria_mais_exigente("ALTA", "QUALQUER-COISA") == "ALTA"
    assert consolidacao._categoria_mais_exigente(None, None) is None


def test_consolidado_expoe_a_mais_exigente_entre_as_duas_confiancas():
    resultados = {
        "analise_ticker": _resultado("analise_ticker", evidencias=[], dados={
            "fundamentos": _FUNDAMENTOS_SEM_VALUATION,
            "comparativo_setorial": _SETORIAL_INSUFICIENTE,
        }),
        "comparador": _resultado("comparador", evidencias=[]),
        "noticias": _resultado("noticias", evidencias=[{"fonte": "n"}]),
    }
    confianca = consolidacao.consolidar(resultados, ticker="BBSE3")["confianca"]
    esperada = consolidacao._categoria_mais_exigente(
        confianca["categoria"], confianca["categoria_score_quantitativo"]
    )
    assert confianca["categoria_mais_exigente"] == esperada
    # é de fato a mais cautelosa das duas, na escala real
    rigor = consolidacao._RIGOR_CONFIANCA
    assert rigor[confianca["categoria_mais_exigente"]] <= rigor[confianca["categoria"]]


def test_toda_dimensao_que_o_score_emite_tem_rotulo_no_mapa_de_exibicao():
    """Achado 10: `_DIMENSOES_SCORE` duplica os literais de `grupo` de
    data/research/sinal.py. Uma dimensão nova lá que não entre aqui
    sumiria silenciosamente de "dimensões não avaliadas", dando ao
    usuário a impressão de cobertura total. Este teste cobre todas as 7
    dimensões de uma vez, com dado que as ativa."""
    from data.research.sinal import calcular_sinal_comite

    analise_completa = {
        "fundamentos": {"preco": 20.0, "roe": 25.0, "margem_liquida": 20.0,
                        "divida_liquida_ebitda": 0.5, "fluxo_caixa_livre": 500.0, "pl": 10.0},
        "fundamentos_historicos": {"receita_liquida": {"yoy_pct_serie": [12.0]}, "disponivel": True},
        "comparativo_setorial": {"pl_mediana": 18.0},
        "cobertura_research": {"cobertura": [
            {"casa": "Casa A", "recomendacao": "COMPRA"},
            {"casa": "Casa B", "recomendacao": "COMPRA"},
        ]},
    }
    sinal = calcular_sinal_comite(analise_completa)
    grupos = {c["grupo"] for c in sinal["criterios"]}
    assert len(grupos) == 7, f"esperava as 7 dimensões ativadas, veio {sorted(grupos)}"
    faltando = grupos - set(consolidacao._DIMENSOES_SCORE)
    assert not faltando, f"dimensões sem rótulo em _DIMENSOES_SCORE: {sorted(faltando)}"
    # e, com tudo avaliado, nada aparece como "não avaliada"
    confianca = consolidacao._qualificar_confianca({"categoria": "ALTA"}, sinal)
    assert confianca["dimensoes_nao_avaliadas"] == []


# ============================================================
# 2a REVISÃO INDEPENDENTE DA PR #372 - origem ambígua de
# `preco_alvo_modelo` (raiz comum dos achados 1, 2 e 4)
# ============================================================

def _resultados_so_fallback_pl():
    """Sem premissas de DCF, mas COM mediana setorial - o caso em que a
    estimativa mecânica por P/L setorial preenche `preco_alvo_modelo`."""
    return {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_CONCORDANTES,
            "comparativo_setorial": _SETORIAL_CONCORDANTE,
        }),
        # Fiel ao pipeline real (fluxos.py:analisar_ticker SEMPRE aciona o
        # model_builder): sem premissas explícitas ele volta indisponível
        # NOMEANDO o campo que falta - é essa lista que o analista precisa
        # ver pra saber o que destravaria o DCF.
        "model_builder": _resultado("model_builder", dados={
            "disponivel": False, "cenarios": {}, "campos_faltantes": ["premissas_dcf"],
            "motivo": "Premissas DCF explícitas não fornecidas; Model Builder não estima taxas automaticamente.",
        }),
    }


def test_origem_do_preco_alvo_distingue_dcf_real_de_fallback_mecanico():
    """`preco_alvo_modelo` carrega DOIS métodos muito diferentes em força
    (DCF real x regra de três sobre o P/L mediano) e, até 2026-11-29,
    nada no payload dizia qual - raiz de 3 defeitos distintos na 2a
    revisão independente."""
    sinal_fallback = consolidacao.consolidar(_resultados_so_fallback_pl(), ticker="PETR4")["sinal_comite"]
    assert sinal_fallback["preco_alvo_modelo"] is not None
    assert sinal_fallback["origem_preco_alvo_modelo"] == consolidacao.ORIGEM_ALVO_PL_SETORIAL
    # é literalmente o MESMO número do campo de P/L setorial
    assert sinal_fallback["preco_alvo_modelo"] == sinal_fallback["preco_alvo_pl_setorial"]

    com_dcf = {
        "analise_ticker": _resultado("analise_ticker", dados={"fundamentos": _FUNDAMENTOS_CONCORDANTES}),
        "model_builder": _resultado("model_builder", dados={
            "disponivel": True, "metodo": "DCF de 5 anos",
            "fonte_premissas": "premissas manuais", "data_base": "2026-11-29",
            "cenarios": {"base": {"preco_alvo": 30.0, "upside_pct": 50.0}},
            "sensibilidade": {"disponivel": True, "linhas": []},
        }),
    }
    sinal_dcf = consolidacao.consolidar(com_dcf, ticker="PETR4")["sinal_comite"]
    assert sinal_dcf["origem_preco_alvo_modelo"] == consolidacao.ORIGEM_ALVO_DCF

    # e sem preço nenhum, a origem é None (nunca um rótulo órfão)
    sem_preco = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_SEM_VALUATION,
            "comparativo_setorial": _SETORIAL_INSUFICIENTE,
        }),
    }
    assert consolidacao.consolidar(sem_preco, ticker="BBSE3")["sinal_comite"]["origem_preco_alvo_modelo"] is None


def test_limitacao_de_conviccao_nao_e_suprimida_pelo_fallback_de_pl():
    """Achado 2: `_qualificar_confianca` checava só `preco_alvo_modelo is
    None`, então o fallback mecânico SUPRIMIA o aviso exatamente no caso
    que ele foi criado pra capturar (nenhum DCF rodou)."""
    confianca = consolidacao.consolidar(_resultados_so_fallback_pl(), ticker="PETR4")["confianca"]
    assert any("Nenhum modelo de valor próprio (DCF) rodou" in x for x in confianca["limitacoes"]), (
        "preço vindo só do múltiplo relativo não pode passar como modelo de valor"
    )
    # e a limitação some quando um DCF real roda
    com_dcf = {
        "analise_ticker": _resultado("analise_ticker", dados={"fundamentos": _FUNDAMENTOS_CONCORDANTES}),
        "model_builder": _resultado("model_builder", dados={
            "disponivel": True, "fonte_premissas": "premissas manuais", "data_base": "2026-11-29",
            "cenarios": {"base": {"preco_alvo": 30.0, "upside_pct": 50.0}},
            "sensibilidade": {"disponivel": True, "linhas": []},
        }),
    }
    limitacoes_dcf = consolidacao.consolidar(com_dcf, ticker="PETR4")["confianca"]["limitacoes"]
    assert not any("DCF) rodou" in x for x in limitacoes_dcf)
    assert not any("Nenhum preço justo próprio" in x for x in limitacoes_dcf)


def test_campos_faltantes_do_dcf_continuam_visiveis_com_fallback_preenchido():
    """Achado 4: `motivo_preco_alvo_modelo` só era populado quando NENHUM
    preço existia, então o fallback por P/L escondia do analista QUAIS
    premissas destravariam o DCF real - informações complementares, não
    mutuamente exclusivas."""
    sinal = consolidacao.consolidar(_resultados_so_fallback_pl(), ticker="PETR4")["sinal_comite"]
    motivo = sinal["motivo_preco_alvo_modelo"]
    assert motivo is not None, "o bloqueio do DCF precisa continuar reportado"
    caminhos = {m["caminho"] for m in motivo["motivos"]}
    assert "DCF (Model Builder)" in caminhos
    dcf = next(m for m in motivo["motivos"] if m["caminho"] == "DCF (Model Builder)")
    assert "premissas_dcf" in dcf["campos_faltantes"]
    # o caminho que FUNCIONOU não aparece como bloqueado
    assert "Múltiplo relativo (P/L do setor)" not in caminhos


# ============================================================
# Bear Case Analyst (Fase D, docs/auditoria-valuation-autonomo-
# cenarios-20261130.md) - especialista adversarial: nunca recalcula
# preço, só reaproveita contras + cenário pessimista já calculados
# pelos demais analistas. NUNCA pode entrar em
# _divergencia_entre_analistas_comite/_confianca - ele é desenhado pra
# divergir sempre, contaria como achado real de divergência sem ser um.
# ============================================================

# Mesmo perfil de VALE3/MGLU3 na auditoria original (seção 3.4/3.5 do
# documento): alavancagem elevada, margem negativa, caixa consumido -
# várias contras reais do Market Researcher, sem nenhum DCF (model_
# builder indisponível, igual ao bloqueio real por payout extremo).
_FUNDAMENTOS_MUITOS_CONTRAS = {
    "preco": 12.0, "roe": 8.0, "margem_liquida": -4.0,
    "divida_liquida_ebitda": 4.5, "fluxo_caixa_livre": -50.0, "pl": 9.0,
}


def test_bear_case_aparece_no_payload_consolidado():
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_DIVERGENTES,
            "comparativo_setorial": _SETORIAL_DIVERGENTE,
        }),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    analistas = {a["id"]: a for a in consolidado["pareceres_analistas"]["analistas"]}
    assert "bear_case" in analistas
    bear = analistas["bear_case"]
    assert bear["nome"] == "Bear Case Analyst"
    # nunca recalcula preço-alvo próprio
    assert bear["preco_alvo"] is None
    # reaproveita, com atribuição, o contra real já levantado pelo
    # Valuation (P/L muito acima da mediana setorial => prêmio relativo)
    assert bear["contras"], "Bear Case deveria ter achado ao menos 1 contra real neste cenário"
    assert any(p.startswith("valuation_comparables:") for p in bear["contras"])
    assert "valuation_comparables" in bear["fontes"]


def test_bear_case_nunca_entra_na_divergencia_entre_analistas():
    """Quando todo o resto do Comitê concorda (fundamentos só com boas
    notícias - nenhum analista levanta contra, nenhum DCF roda), o Bear
    Case fica sem material e devolve INSUFICIENTE - mas mesmo que
    tivesse achado algo (ver teste dedicado de agregação de contras
    acima), sua recomendação nunca está na escala comparável de
    propósito, então nunca pode aparecer em
    'divergencias.entre_analistas_comite' nem rebaixar a confiança."""
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_CONCORDANTES,
            "comparativo_setorial": _SETORIAL_CONCORDANTE,
        }),
        "comparador": _resultado("comparador", evidencias=[{"fonte": "x"}]),
        "memoria_research": _resultado("memoria_research", evidencias=[{"fonte": "y"}]),
        "noticias": _resultado("noticias", evidencias=[{"fonte": "z"}]),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    analistas = {a["id"]: a for a in consolidado["pareceres_analistas"]["analistas"]}
    bear = analistas["bear_case"]
    # confirma a premissa: Market/Valuation concordam em COMPRA, Bear Case
    # não é COMPRA/VENDA/NEUTRO (não entra na escala comparável).
    assert analistas["market_researcher"]["recomendacao"] == "COMPRA"
    assert analistas["valuation_comparables"]["recomendacao"] == "COMPRA"
    assert bear["recomendacao"] not in consolidacao._RECOMENDACOES_COMPARAVEIS

    divergencia = consolidado["divergencias"]["entre_analistas_comite"]
    assert divergencia is not None
    assert divergencia["divergente"] is False
    assert "bear_case" not in divergencia["categorias"]
    # confiança alta (3/4 acionados com evidência) NÃO é rebaixada só
    # pela presença do Bear Case - mesma asserção de
    # test_confianca_nao_rebaixa_quando_comite_concorda_mesmo_com_muita_evidencia,
    # repetida aqui com o Bear Case no payload de propósito.
    assert consolidado["confianca"]["categoria"] == consolidacao.CONFIANCA_ALTA
    assert "Rebaixada" not in consolidado["confianca"]["justificativa"]


def test_bear_case_insuficiente_quando_nao_ha_ponto_contrario_nem_cenario_pessimista():
    """Sem nenhum dado de entrada (equivalente a dict vazio), nenhum
    analista tem contra real e model_builder não roda - o Bear Case
    afirma INSUFICIENTE (mesma convenção dos demais), nunca inventa um
    ponto contrário pra preencher o parecer."""
    consolidado = consolidacao.consolidar({}, ticker="PETR4")
    bear = next(a for a in consolidado["pareceres_analistas"]["analistas"] if a["id"] == "bear_case")
    assert bear["recomendacao"] == "INSUFICIENTE"
    assert bear["contras"] == []
    assert bear["cenario_pessimista_referencia"] is None
    assert bear["preco_alvo"] is None
    # INSUFICIENTE também está fora da escala comparável - reforça o
    # teste de 0-comparáveis já existente mais acima.
    assert bear["recomendacao"] not in consolidacao._RECOMENDACOES_COMPARAVEIS


def test_bear_case_usa_cenario_pessimista_do_model_builder_sem_recalcular():
    """Quando o Model Builder tem DCF/P-VP Gordon completo, o Bear Case
    cita o cenário PESSIMISTA já calculado - mesmos números, nunca um
    2o cálculo de preço-alvo."""
    resultados = {
        "model_builder": _resultado("model_builder", dados={
            "disponivel": True, "metodo_valuation": "DCF_FCFF", "moeda": "R$",
            "cenarios": {
                "pessimista": {"preco_alvo": 20.0, "upside_pct": -20.0},
                "base": {"preco_alvo": 30.0, "upside_pct": 20.0},
                "otimista": {"preco_alvo": 40.0, "upside_pct": 60.0},
            },
        }),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    bear = next(a for a in consolidado["pareceres_analistas"]["analistas"] if a["id"] == "bear_case")
    assert bear["cenario_pessimista_referencia"]["preco_alvo"] == 20.0
    assert bear["cenario_pessimista_referencia"]["upside_pct"] == -20.0
    assert bear["cenario_pessimista_referencia"]["metodo_valuation"] == "DCF_FCFF"
    assert bear["preco_alvo"] is None, "Bear Case nunca publica preço-alvo próprio"
    assert "R$ 20.00" in bear["tese"]
    assert "model_builder" in bear["fontes"]
    assert bear["recomendacao"] == "CASO CONTRÁRIO MONTADO"


def test_bear_case_agrega_varios_contras_reais_perfil_vale3_mglu3():
    """Perfil equivalente ao achado real da auditoria original (VALE3/
    MGLU3: alavancagem elevada, margem negativa, caixa consumido, sem
    DCF por bloqueio metodológico) - o Bear Case deve agregar MÚLTIPLOS
    contras reais já levantados pelo Market Researcher, com atribuição,
    sem recalcular nenhum deles."""
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_MUITOS_CONTRAS,
        }),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="VALE3")
    analistas = {a["id"]: a for a in consolidado["pareceres_analistas"]["analistas"]}
    assert analistas["market_researcher"]["recomendacao"] == "VENDA"
    bear = analistas["bear_case"]
    assert len(bear["contras"]) >= 2
    assert all(p.startswith("market_researcher:") for p in bear["contras"])
    assert bear["cenario_pessimista_referencia"] is None, "sem model_builder nesta rodada, nenhuma referência inventada"
    assert bear["recomendacao"] == "CASO CONTRÁRIO MONTADO"
    assert bear["recomendacao"] not in consolidacao._RECOMENDACOES_COMPARAVEIS


# ============================================================
# Macro Analyst (Fase F, docs/auditoria-valuation-autonomo-cenarios-
# 20261130.md) - dá a Rf (curva prefixada ANBIMA)/IPCA (Focus/BC) um
# parecer formal com tese própria. NUNCA tem recomendação de COMPRA/
# VENDA/NEUTRO (fala de contexto macro, não da empresa) - por isso nunca
# pode entrar em _divergencia_entre_analistas_comite/_confianca, mesmo
# padrão do Bear Case (mas por motivo DIFERENTE - ver docstring de
# pareceres.py:IDS_ANALISTAS_COMITE e registro.py).
# ============================================================

def test_macro_analyst_aparece_no_payload_consolidado_com_tese_rf_ipca():
    """Com Rf/IPCA disponíveis (mockados pelo fixture _macro_mockado
    deste arquivo, dado real capturado - ver tests/test_premissas_
    automaticas.py:_CURVA_PRE_FAKE/_FOCUS_IPCA_FAKE), o Macro Analyst
    monta uma tese citando os 2 números - nunca um motor de previsão
    novo, só o que premissas_automaticas.py já calcula internamente."""
    consolidado = consolidacao.consolidar({}, ticker="PETR4")
    analistas = {a["id"]: a for a in consolidado["pareceres_analistas"]["analistas"]}
    assert "macro_analyst" in analistas
    macro = analistas["macro_analyst"]
    assert macro["nome"] == "Macro Analyst"
    assert macro["recomendacao"] == "CONTEXTO MACRO"
    # Rf = vértice de 1260 dias úteis da curva fake = 14.21% a.a.
    assert "14.21%" in macro["tese"]
    # IPCA Focus do ano seguinte (2027 na fixture fake) = 5.12%.
    assert "5.12%" in macro["tese"]
    assert macro["preco_alvo"] is None, "Macro Analyst nunca publica preço-alvo próprio"
    # "indicadores" fica vazio de propósito (achado real de revisão
    # independente, PR #382 - ver docstring de pareceres.py:_parecer_macro
    # e test_macro_analyst_indicadores_nunca_usa_chaves_de_rotulos_
    # indicadores_financeiros abaixo): Rf/IPCA/ERP/teto/Ke já aparecem em
    # prosa na tese (asserções acima), não numa 2ª tabela estruturada.
    assert macro["indicadores"] == {}


def test_macro_analyst_usa_beta_do_ticker_pra_contextualizar_ke_sem_recalcular_formula():
    """Quando o ticker em análise tem beta real (fundamentos), o parecer
    cita o Ke resultante PARA ESTE ticker - mesma fórmula/constante do
    CAPM automático (_ke_capm/config.ERP_BRASIL), nunca uma fórmula
    nova."""
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={"fundamentos": {"beta": 0.6067, "preco": 42.14}}),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    macro = next(a for a in consolidado["pareceres_analistas"]["analistas"] if a["id"] == "macro_analyst")
    # Beta/Ke do ticker aparecem na TESE (texto), não em "indicadores" -
    # ver test_macro_analyst_aparece_no_payload_consolidado_com_tese_rf_ipca.
    assert "0.61" in macro["tese"] or "0,61" in macro["tese"]
    assert macro["indicadores"] == {}
    assert "PETR4" in macro["tese"]


def test_macro_analyst_insuficiente_quando_rf_e_ipca_indisponiveis():
    with patch.object(_pa.macro, "obter_curva_pre", return_value=None), \
         patch.object(_pa.macro, "obter_focus_ipca", return_value=None):
        consolidado = consolidacao.consolidar({}, ticker="PETR4")
    macro = next(a for a in consolidado["pareceres_analistas"]["analistas"] if a["id"] == "macro_analyst")
    assert macro["recomendacao"] == "INSUFICIENTE"
    assert macro["preco_alvo"] is None
    assert macro["recomendacao"] not in consolidacao._RECOMENDACOES_COMPARAVEIS
    assert macro["indicadores"] == {}


def test_macro_analyst_indicadores_nunca_usa_chaves_que_rotulos_indicadores_financeiros_nao_reconhece():
    """Teste de regressão (revisão independente da PR #382, Fase F): o
    Macro Analyst chegou a popular "indicadores" com chaves próprias
    (rf_5anos_pct/ipca_focus_pct/erp_pct/teto_crescimento_perpetuo_pct/
    beta_ticker/ke_ticker_pct) que ui/coordenador_tab.py:
    _ROTULOS_INDICADORES NÃO reconhece (ele só sabe desenhar as 8 chaves
    de um analista de EMPRESA - roe_pct/margem_liquida_pct/etc., ver
    pareceres.py:_parecer_market). Isso fazia _render_indicadores_
    financeiros desenhar as 8 linhas fixas todas como "—" na aba do
    Macro Analyst, justo quando HÁ dado real disponível (visualmente
    enganoso, contradiz a transparência que é o objetivo da Fase F).

    Com Rf/IPCA disponíveis E beta do ticker disponível (os 2 cenários
    que antes populavam "indicadores" com as chaves erradas), o parecer
    real do Macro Analyst deve ter "indicadores" vazio - qualquer chave
    futura que apareça aqui também deve estar em _ROTULOS_INDICADORES,
    senão o mesmo bug visual se repete."""
    from ui.coordenador_tab import _ROTULOS_INDICADORES

    chaves_reconhecidas = {chave for chave, _rotulo in _ROTULOS_INDICADORES}

    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={"fundamentos": {"beta": 0.6067, "preco": 42.14}}),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    macro = next(a for a in consolidado["pareceres_analistas"]["analistas"] if a["id"] == "macro_analyst")

    assert macro["recomendacao"] == "CONTEXTO MACRO", "este teste precisa do branch com dado real, não INSUFICIENTE"
    assert set(macro["indicadores"].keys()) <= chaves_reconhecidas
    assert macro["indicadores"] == {}


def test_macro_analyst_nunca_entra_na_divergencia_entre_analistas_comite():
    """Mesma garantia do Bear Case, por um motivo diferente (ver
    docstring de pareceres.py:IDS_ANALISTAS_COMITE): o Macro Analyst não
    opina sobre a empresa, só sobre o contexto macro - nunca deveria
    rebaixar/alterar a divergência ou a confiança calculada entre os
    especialistas que de fato opinam sobre o ticker."""
    resultados = {
        "analise_ticker": _resultado("analise_ticker", dados={
            "fundamentos": _FUNDAMENTOS_CONCORDANTES,
            "comparativo_setorial": _SETORIAL_CONCORDANTE,
        }),
        "comparador": _resultado("comparador", evidencias=[{"fonte": "x"}]),
        "memoria_research": _resultado("memoria_research", evidencias=[{"fonte": "y"}]),
        "noticias": _resultado("noticias", evidencias=[{"fonte": "z"}]),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    analistas = {a["id"]: a for a in consolidado["pareceres_analistas"]["analistas"]}
    macro = analistas["macro_analyst"]
    assert macro["recomendacao"] not in consolidacao._RECOMENDACOES_COMPARAVEIS

    divergencia = consolidado["divergencias"]["entre_analistas_comite"]
    assert divergencia is not None
    assert divergencia["divergente"] is False
    assert "macro_analyst" not in divergencia["categorias"]
    # Confiança não é afetada pela presença do Macro Analyst (ele nunca
    # está em registro.py:REGISTRO, então nem entra em
    # resultados.values() - ver _confianca). Mesma asserção de
    # test_bear_case_nunca_entra_na_divergencia_entre_analistas, repetida
    # aqui com o Macro Analyst no payload de propósito.
    assert consolidado["confianca"]["categoria"] == consolidacao.CONFIANCA_ALTA
    assert "Rebaixada" not in consolidado["confianca"]["justificativa"]


def test_macro_analyst_nao_conta_para_proporcao_de_evidencia_da_confianca():
    """Reforça o motivo documentado em registro.py: Macro Analyst NÃO
    está em REGISTRO, então mesmo com Rf/IPCA sempre disponíveis (dado
    ticker-invariante), ele não aparece em `resultados` e não pode
    inflar `_confianca` - a proporção de evidência continua calculada só
    sobre os especialistas REGISTRO-based acionados."""
    resultados = {
        "noticias": _resultado("noticias", evidencias=[{"fonte": "z"}]),
    }
    consolidado = consolidacao.consolidar(resultados, ticker="PETR4")
    # 1 especialista acionado (noticias), com evidência -> proporção 1/1.
    # Se o Macro Analyst contasse, a proporção mudaria (ex.: 2/2 - ainda
    # ALTA, mas por um motivo errado) ou o total simplesmente seria
    # diferente de 1 - confirma que não é contado em nenhum dos 2 lados.
    assert "1 de 1" in consolidado["confianca"]["justificativa"]


def test_referencia_duplicada_e_marcada_para_nao_virar_dois_metodos():
    """Achado 1 (lado do dado): sem DCF, a referência "modelo" recebe o
    MESMO número da "pl_setorial". Quem exibe precisa saber disso pra não
    mostrar 1 proxy fraco 2x, como se fossem 2 métodos convergindo."""
    sinal = consolidacao.consolidar(_resultados_so_fallback_pl(), ticker="PETR4")["sinal_comite"]
    referencias = {r["chave"]: r for r in sinal["precos_referencia"]}
    assert referencias["modelo"]["duplica"] == "pl_setorial"
    assert referencias["modelo"]["preco_alvo"] == referencias["pl_setorial"]["preco_alvo"]
    assert "P/L setorial" in referencias["modelo"]["rotulo"]
    assert referencias["pl_setorial"]["duplica"] is None
    assert referencias["consenso"]["duplica"] is None


# ============================================================
# _parecer_market - indicadores novos (2026-12-04, Fase 3 da missão
# "indicadores fundamentalistas" - docs/auditoria-indicadores-
# fundamentalistas-20261203.md): roa/margem_bruta/divida_bruta/
# liquidez_corrente/p_fcf (triviais, já lidos por obter_indicadores em
# data/prices.py) e ebitda_ytd_yoy_pct/fcf_ytd_yoy_pct/
# conversao_ebitda_caixa_pct (já calculados por
# data/earnings/reviewer.py:serie_historica_br, achado real da
# auditoria: "não exposto no agregador", itens 17/21/30) - todos SÓ na
# tabela de indicadores brutos, nunca entram na tese/pros/contras em
# prosa (fora de escopo desta rodada). Teste direto de _parecer_market
# (função privada, mesmo padrão de outros módulos deste repo que testam
# funções privadas diretamente, ex: radar_mod._ev_ebitda).
# ============================================================

def test_parecer_market_expoe_indicadores_triviais_novos_na_tabela():
    dados = {
        "fundamentos": {
            "preco": 20.0, "roe": 15.0, "margem_liquida": 12.0,
            "divida_liquida_ebitda": 1.0, "fluxo_caixa_livre": 100.0, "pl": 12.0,
            "roa": 11.068, "margem_bruta": 52.088, "divida_bruta": 362.5,
            "liquidez_corrente": 0.898, "p_fcf": 4.9,
        },
        "fundamentos_historicos": {"disponivel": True},
        "comparativo_setorial": {},
    }
    parecer = pareceres_mod._parecer_market(dados)
    ind = parecer["indicadores"]
    assert ind["roa_pct"] == 11.068
    assert ind["margem_bruta_pct"] == 52.088
    assert ind["divida_bruta"] == 362.5
    assert ind["liquidez_corrente_x"] == 0.898
    assert ind["p_fcf_x"] == 4.9
    # não entram na tese textual (pros/contras), só na tabela estruturada
    assert not any("ROA" in p for p in parecer["pros"] + parecer["contras"])


# ============================================================
# Resumo executivo DETALHADO (missão "Visão 360 - expor dados ocultos",
# 2026-12-18, item 5) - montar_resumo_executivo_detalhado(consolidado),
# chamada de FORA de consolidar() (ver docstring da função pro racional
# completo: precisa do consolidado JÁ COMPLETO, com dcf_operacional/
# contexto_setorial já anexados por fluxos.py). 100% determinístico -
# zero rede/IA, só leitura/formatação de campos já calculados.
# ============================================================

def _consolidado_fake(sinal_extra=None, dcf_operacional=None, confianca=None, pontos_atencao=None,
                       pareceres_extra=None):
    sinal = {
        "sinal": "COMPRA", "preco_atual": 10.0, "moeda_preco_alvo_modelo": "R$",
        "preco_alvo_modelo": 12.0, "origem_preco_alvo_modelo": consolidacao.ORIGEM_ALVO_DCF,
        "upside_modelo_pct": 20.0, "preco_alvo_pl_setorial": 11.0, "preco_alvo_consenso": 13.0,
        "criterios": [
            {"grupo": "Rentabilidade", "pontos": 1, "justificativa": "ROE acima da mediana do setor."},
            {"grupo": "Alavancagem", "pontos": -1, "justificativa": "dívida líquida/EBITDA elevada."},
        ],
    }
    sinal.update(sinal_extra or {})
    return {
        "ticker": "PETR4",
        "sinal_comite": sinal,
        "confianca": confianca or {"categoria": "ALTA"},
        "pareceres_analistas": {
            "analistas": [{
                "id": "model_builder",
                "premissas": {"wacc": 0.12, "g_terminal": 0.03},
                "fontes": ["CAPM automático (mock)"],
            }],
            **(pareceres_extra or {}),
        },
        "dcf_operacional": dcf_operacional if dcf_operacional is not None else {"disponivel": False, "motivo": "mock"},
        "pontos_atencao": pontos_atencao or [],
    }


def test_resumo_detalhado_tese_central_cita_recomendacao_confianca_e_preco_alvo():
    detalhado = consolidacao.montar_resumo_executivo_detalhado(_consolidado_fake())
    assert detalhado["ticker"] == "PETR4"
    assert "COMPRA" in detalhado["tese_central"]
    assert "ALTA" in detalhado["tese_central"]
    assert "12" in detalhado["tese_central"]


def test_resumo_detalhado_separa_fatores_positivos_de_riscos_pelos_criterios_do_score():
    detalhado = consolidacao.montar_resumo_executivo_detalhado(_consolidado_fake())
    assert any("Rentabilidade" in p for p in detalhado["fatores_positivos"])
    assert any("Alavancagem" in r for r in detalhado["riscos"])
    # risco de score nunca aparece como fator positivo e vice-versa
    assert not any("Alavancagem" in p for p in detalhado["fatores_positivos"])
    assert not any("Rentabilidade" in r for r in detalhado["riscos"])


def test_resumo_detalhado_pontos_de_atencao_e_alertas_qualidade_entram_nos_riscos():
    dcf_op = {
        "disponivel": True, "preco_alvo": 9.0, "margem_seguranca_pct": -11.1,
        "alertas_qualidade": [{"tipo": "capex_estrutural_alto", "mensagem": "CAPEX/receita subindo (mock)."}],
    }
    detalhado = consolidacao.montar_resumo_executivo_detalhado(
        _consolidado_fake(dcf_operacional=dcf_op, pontos_atencao=["comitê: divergência interna (mock)."])
    )
    assert any("CAPEX/receita subindo" in r for r in detalhado["riscos"])
    assert any("divergência interna" in r for r in detalhado["riscos"])


def test_resumo_detalhado_qualidade_financeira_nunca_vira_recomendacao_de_compra_venda():
    dcf_op = {
        "disponivel": True, "preco_alvo": 9.0,
        "alertas_qualidade": [{"tipo": "divergencia_lucro_caixa", "mensagem": "lucro > caixa (mock)."}],
    }
    detalhado = consolidacao.montar_resumo_executivo_detalhado(_consolidado_fake(dcf_operacional=dcf_op))
    qualidade = detalhado["qualidade_financeira_operacional"]
    assert qualidade["n_alertas"] == 1
    texto = qualidade["texto"].upper()
    assert "NUNCA UMA RECOMENDAÇÃO DE COMPRA" in texto or "NUNCA UMA RECOMENDAÇÃO DE COMPRA OU VENDA" in texto
    assert "COMPRA" not in texto.replace("NUNCA UMA RECOMENDAÇÃO DE COMPRA OU VENDA", "")


def test_resumo_detalhado_qualidade_financeira_sem_alertas_e_explicita():
    detalhado = consolidacao.montar_resumo_executivo_detalhado(_consolidado_fake())
    qualidade = detalhado["qualidade_financeira_operacional"]
    assert qualidade["n_alertas"] == 0
    assert "Nenhum red flag" in qualidade["texto"]


def test_resumo_detalhado_avaliacao_intrinseca_traz_margem_de_seguranca_do_motor_operacional():
    dcf_op = {"disponivel": True, "preco_alvo": 9.0, "margem_seguranca_pct": -11.1, "alertas_qualidade": []}
    detalhado = consolidacao.montar_resumo_executivo_detalhado(_consolidado_fake(dcf_operacional=dcf_op))
    avaliacao = detalhado["avaliacao_intrinseca"]
    assert avaliacao["preco_alvo_motor_operacional"] == 9.0
    assert avaliacao["margem_seguranca_motor_operacional_pct"] == -11.1
    assert avaliacao["preco_alvo_modelo"] == 12.0
    assert avaliacao["preco_alvo_pl_setorial"] == 11.0
    assert avaliacao["preco_alvo_consenso"] == 13.0


def test_resumo_detalhado_margem_seguranca_ausente_quando_motor_operacional_indisponivel():
    detalhado = consolidacao.montar_resumo_executivo_detalhado(_consolidado_fake())
    assert detalhado["avaliacao_intrinseca"]["preco_alvo_motor_operacional"] is None
    assert detalhado["avaliacao_intrinseca"]["margem_seguranca_motor_operacional_pct"] is None


def test_resumo_detalhado_divergencia_real_entre_motores_nunca_escolhe_nem_tira_media():
    """Caso real documentado (RADL3): R$1,61 no motor operacional vs
    R$8,17 no agregado. O resumo deve citar os DOIS números, marcar como
    divergência relevante, e NUNCA produzir um 3º número (média)."""
    sinal_extra = {"preco_alvo_modelo": 8.17, "origem_preco_alvo_modelo": consolidacao.ORIGEM_ALVO_DCF}
    dcf_op = {"disponivel": True, "preco_alvo": 1.61, "alertas_qualidade": []}
    detalhado = consolidacao.montar_resumo_executivo_detalhado(
        _consolidado_fake(sinal_extra=sinal_extra, dcf_operacional=dcf_op)
    )
    divergencia = detalhado["divergencias_entre_modelos"]
    assert divergencia["disponivel"] is True
    assert divergencia["divergente"] is True
    assert divergencia["preco_alvo_motor_agregado"] == 8.17
    assert divergencia["preco_alvo_motor_operacional"] == 1.61
    assert "8.17" in divergencia["texto"] or "8,17" in divergencia["texto"]
    assert "1.61" in divergencia["texto"] or "1,61" in divergencia["texto"]
    # nunca inventa uma média como se fosse um 3º preço-alvo
    media_fabricada = (8.17 + 1.61) / 2
    assert "preco_alvo_medio" not in divergencia
    assert not any(
        isinstance(v, float) and v == pytest.approx(media_fabricada) for v in divergencia.values()
    )


def test_resumo_detalhado_convergencia_dentro_do_limiar_nao_marca_como_divergente():
    sinal_extra = {"preco_alvo_modelo": 10.0, "origem_preco_alvo_modelo": consolidacao.ORIGEM_ALVO_DCF}
    dcf_op = {"disponivel": True, "preco_alvo": 10.5, "alertas_qualidade": []}
    detalhado = consolidacao.montar_resumo_executivo_detalhado(
        _consolidado_fake(sinal_extra=sinal_extra, dcf_operacional=dcf_op)
    )
    assert detalhado["divergencias_entre_modelos"]["divergente"] is False


def test_resumo_detalhado_divergencia_indisponivel_quando_falta_um_dos_motores():
    detalhado = consolidacao.montar_resumo_executivo_detalhado(_consolidado_fake())  # dcf_operacional indisponível
    divergencia = detalhado["divergencias_entre_modelos"]
    assert divergencia["disponivel"] is False
    assert divergencia["motivo"]


def test_resumo_detalhado_divergencia_ignora_fallback_pl_setorial_como_se_fosse_dcf():
    """origem_preco_alvo_modelo == PL_SETORIAL nunca é tratado como um 2º
    modelo de valor DCF - comparação exige um DCF agregado real."""
    sinal_extra = {"preco_alvo_modelo": 11.0, "origem_preco_alvo_modelo": "PL_SETORIAL"}
    dcf_op = {"disponivel": True, "preco_alvo": 1.61, "alertas_qualidade": []}
    detalhado = consolidacao.montar_resumo_executivo_detalhado(
        _consolidado_fake(sinal_extra=sinal_extra, dcf_operacional=dcf_op)
    )
    assert detalhado["divergencias_entre_modelos"]["disponivel"] is False


def test_resumo_detalhado_premissas_mais_influentes_cita_os_dois_motores():
    dcf_op = {
        "disponivel": True, "preco_alvo": 9.0, "alertas_qualidade": [],
        "premissas": {"wacc": 0.11}, "fonte_premissas": "histórico real (mock)",
    }
    detalhado = consolidacao.montar_resumo_executivo_detalhado(_consolidado_fake(dcf_operacional=dcf_op))
    premissas = " | ".join(detalhado["premissas_mais_influentes"])
    assert "Motor agregado" in premissas
    assert "Motor operacional" in premissas
    assert "histórico real (mock)" in premissas


def test_resumo_detalhado_nota_metodologica_sempre_presente():
    detalhado = consolidacao.montar_resumo_executivo_detalhado(_consolidado_fake())
    assert "determinístic" in detalhado["nota_metodologica"]


def test_parecer_market_expoe_crescimento_ebitda_fcf_e_conversao_caixa():
    dados = {
        "fundamentos": {"preco": 20.0, "roe": 15.0},
        "fundamentos_historicos": {
            "disponivel": True,
            "ebitda_ytd": {"yoy_pct_serie": [5.0, 8.0, 12.0]},
            "fcf_ytd": {"yoy_pct_serie": [-2.0, 3.0]},
            "conversao_ebitda_caixa_pct": {"serie": [50.0, 57.2]},
        },
        "comparativo_setorial": {},
    }
    parecer = pareceres_mod._parecer_market(dados)
    ind = parecer["indicadores"]
    # sempre o ÚLTIMO valor válido da série, mesma convenção de
    # roic_trimestral_pct/receita_liquida_yoy_pct já existentes.
    assert ind["ebitda_ytd_yoy_pct"] == 12.0
    assert ind["fcf_ytd_yoy_pct"] == 3.0
    assert ind["conversao_ebitda_caixa_pct"] == 57.2


def test_parecer_market_indicadores_novos_ausentes_viram_none_sem_quebrar():
    dados = {"fundamentos": {"roe": 15.0}, "fundamentos_historicos": {}, "comparativo_setorial": {}}
    parecer = pareceres_mod._parecer_market(dados)
    ind = parecer["indicadores"]
    assert ind["roa_pct"] is None
    assert ind["margem_bruta_pct"] is None
    assert ind["divida_bruta"] is None
    assert ind["liquidez_corrente_x"] is None
    assert ind["p_fcf_x"] is None
    assert ind["ebitda_ytd_yoy_pct"] is None
    assert ind["fcf_ytd_yoy_pct"] is None
    assert ind["conversao_ebitda_caixa_pct"] is None

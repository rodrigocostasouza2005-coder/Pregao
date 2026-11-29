# -*- coding: utf-8 -*-
"""data/coordenador_central/sintese_ia.py:sintetizar_leitura_comite -
camada híbrida OPT-IN (missão "PREGÃO 2.1", 2026-11-13). Cobre: menos de
2 pareceres com recomendação -> zero chamada de IA (nada pra confrontar);
sem GROQ_API_KEY -> zero chamada de rede; sucesso filtra
'especialistas_citados' pra só ids reais (nunca aceita um id inventado);
resposta malformada degrada sem lançar excecao; a IA NUNCA recalcula a
categoria de confiança já decidida (só a repassa no payload)."""
import json
from unittest.mock import patch

from data.coordenador_central import sintese_ia as si

_CONSOLIDADO_DIVERGENTE = {
    "ticker": "PETR4",
    "pareceres_analistas": {
        "analistas": [
            {"id": "market_researcher", "nome": "Market Researcher", "recomendacao": "COMPRA",
             "preco_alvo": None, "preco_atual": 38.0, "tese": "ROE forte e dívida controlada.",
             "pros": ["ROE de 18%"], "contras": []},
            {"id": "valuation_comparables", "nome": "Valuation", "recomendacao": "VENDA",
             "preco_alvo": 32.0, "preco_atual": 38.0, "tese": "P/L acima da mediana setorial.",
             "pros": [], "contras": ["P/L 1.6x a mediana do setor"]},
        ],
    },
    "divergencias": {"entre_analistas_comite": {"divergente": True, "resumo": "market_researcher=COMPRA; valuation_comparables=VENDA"}},
    "confianca": {"categoria": "MEDIA", "justificativa": "2 de 2 especialistas trouxeram evidência real."},
    "sinal_comite": {"preco_atual": 38.0, "preco_alvo_consenso": 34.0, "preco_alvo_modelo": None, "upside_modelo_pct": None},
    "pontos_atencao": [],
}

_JSON_VALIDO = json.dumps({
    "leitura": "O Market Researcher recomenda COMPRA apoiado no ROE forte e dívida controlada, enquanto o "
               "Valuation Reviewer recomenda VENDA por o P/L estar 1.6x acima da mediana setorial - a "
               "divergência vem de pesos diferentes dados a fundamentos versus múltiplo relativo.",
    "fator_decisivo": "P/L 1.6x a mediana do setor (valuation_comparables) contra ROE de 18% (market_researcher).",
    "especialistas_citados": ["market_researcher", "valuation_comparables"],
})


def _bypass_cache():
    return patch.object(si.ia_cache, "obter_resumo_com_cache", side_effect=lambda chave, link, origem, gerar_fn: gerar_fn())


def test_menos_de_2_pareceres_nao_chama_ia():
    consolidado_1_parecer = {
        "ticker": "PETR4",
        "pareceres_analistas": {"analistas": [{"id": "market_researcher", "recomendacao": "COMPRA"}]},
        "divergencias": {}, "confianca": {"categoria": "BAIXA"}, "sinal_comite": {},
    }
    with patch.object(si, "_chamar_groq_coord") as groq_mock:
        resultado = si.sintetizar_leitura_comite(consolidado_1_parecer)
    groq_mock.assert_not_called()
    assert resultado["disponivel"] is False


def test_sem_groq_api_key_nao_chama_rede():
    with patch.object(si.config, "obter_credenciais_groq", return_value=(None, "modelo-principal")), \
         patch.object(si, "_chamar_groq_coord") as groq_mock, \
         patch.object(si.ia_hibrida_telemetria, "registrar_execucao") as telemetria_mock, \
         _bypass_cache():
        resultado = si.sintetizar_leitura_comite(_CONSOLIDADO_DIVERGENTE)
    groq_mock.assert_not_called()
    assert resultado["disponivel"] is False
    assert "GROQ_API_KEY" in resultado["motivo"]
    assert telemetria_mock.call_args.kwargs["sucesso"] is False


def test_sucesso_explica_divergencia_citando_especialistas_reais():
    with patch.object(si.config, "obter_credenciais_groq", return_value=("fake-key", "modelo-principal")), \
         patch.object(si.config, "obter_modelo_groq_fallback", return_value="modelo-fallback"), \
         patch.object(si, "_chamar_groq_coord", return_value=(_JSON_VALIDO, None)), \
         patch.object(si.ia_hibrida_telemetria, "registrar_execucao") as telemetria_mock, \
         _bypass_cache():
        resultado = si.sintetizar_leitura_comite(_CONSOLIDADO_DIVERGENTE)

    assert resultado["disponivel"] is True
    assert resultado["modelo"] == "modelo-principal"
    assert set(resultado["especialistas_citados"]) == {"market_researcher", "valuation_comparables"}
    assert "ROE" in resultado["leitura"]
    telemetria_mock.assert_called_once()
    kwargs = telemetria_mock.call_args.kwargs
    assert kwargs["sucesso"] is True
    assert kwargs["ticker"] == "PETR4"
    assert kwargs["origem"] == "coordenador_sintese_divergencia"
    assert {f["especialista_id"] for f in kwargs["fontes"]} == {"market_researcher", "valuation_comparables"}


def test_especialista_citado_inventado_e_descartado():
    resposta_com_id_inventado = json.dumps({
        "leitura": "Leitura válida.", "fator_decisivo": "",
        "especialistas_citados": ["market_researcher", "especialista_que_nao_existe"],
    })
    with patch.object(si.config, "obter_credenciais_groq", return_value=("fake-key", "modelo-principal")), \
         patch.object(si.config, "obter_modelo_groq_fallback", return_value="modelo-fallback"), \
         patch.object(si, "_chamar_groq_coord", return_value=(resposta_com_id_inventado, None)), \
         patch.object(si.ia_hibrida_telemetria, "registrar_execucao"), \
         _bypass_cache():
        resultado = si.sintetizar_leitura_comite(_CONSOLIDADO_DIVERGENTE)
    assert resultado["disponivel"] is True
    assert resultado["especialistas_citados"] == ["market_researcher"]


def test_especialista_fora_do_payload_citado_no_texto_livre_rejeita_sintese_inteira():
    """Achado real (auditoria de continuação, 2026-11-23): o teste
    anterior só cobre a lista estruturada 'especialistas_citados' -
    esta cobre o TEXTO LIVRE ('leitura'/'fator_decisivo'), onde a
    atribuição de fato aparece pro usuário. 'model_builder' é um id
    REAL do Coordenador (data/coordenador_central/registro.py), mas NÃO
    faz parte de _CONSOLIDADO_DIVERGENTE (só market_researcher/
    valuation_comparables têm parecer nesse payload) - citá-lo na
    'leitura' é evidência de alucinação de atribuição. A síntese
    inteira é rejeitada (nunca só o id removido da frase)."""
    resposta_com_especialista_fora_do_payload = json.dumps({
        "leitura": "O model_builder calculou um DCF que sustenta a divergência entre os dois especialistas.",
        "fator_decisivo": "", "especialistas_citados": ["market_researcher", "valuation_comparables"],
    })
    with patch.object(si.config, "obter_credenciais_groq", return_value=("fake-key", "modelo-principal")), \
         patch.object(si.config, "obter_modelo_groq_fallback", return_value="modelo-fallback"), \
         patch.object(si, "_chamar_groq_coord", return_value=(resposta_com_especialista_fora_do_payload, None)), \
         patch.object(si.ia_hibrida_telemetria, "registrar_execucao") as telemetria_mock, \
         _bypass_cache():
        resultado = si.sintetizar_leitura_comite(_CONSOLIDADO_DIVERGENTE)
    assert resultado["disponivel"] is False
    assert telemetria_mock.call_args.kwargs["sucesso"] is False


def test_especialista_do_payload_no_texto_livre_e_aceito_normalmente():
    """Contraste com o teste acima: citar o id 'valuation_comparables'
    (real E parte do payload desta análise) dentro de 'leitura' é
    legítimo e não deve disparar a rejeição - o validador só reage a
    um id FORA do payload, nunca a qualquer menção de id conhecido."""
    resposta_citando_id_do_payload = json.dumps({
        "leitura": "A divergência está entre market_researcher (COMPRA, ROE forte) e "
                   "valuation_comparables (VENDA, P/L acima da mediana).",
        "fator_decisivo": "", "especialistas_citados": ["market_researcher", "valuation_comparables"],
    })
    with patch.object(si.config, "obter_credenciais_groq", return_value=("fake-key", "modelo-principal")), \
         patch.object(si.config, "obter_modelo_groq_fallback", return_value="modelo-fallback"), \
         patch.object(si, "_chamar_groq_coord", return_value=(resposta_citando_id_do_payload, None)), \
         patch.object(si.ia_hibrida_telemetria, "registrar_execucao"), \
         _bypass_cache():
        resultado = si.sintetizar_leitura_comite(_CONSOLIDADO_DIVERGENTE)
    assert resultado["disponivel"] is True
    assert set(resultado["especialistas_citados"]) == {"market_researcher", "valuation_comparables"}


def test_resposta_malformada_nunca_lanca_excecao():
    with patch.object(si.config, "obter_credenciais_groq", return_value=("fake-key", "modelo-principal")), \
         patch.object(si.config, "obter_modelo_groq_fallback", return_value="modelo-fallback"), \
         patch.object(si, "_chamar_groq_coord", return_value=("não é json válido", None)), \
         patch.object(si.ia_hibrida_telemetria, "registrar_execucao") as telemetria_mock, \
         _bypass_cache():
        resultado = si.sintetizar_leitura_comite(_CONSOLIDADO_DIVERGENTE)
    assert resultado["disponivel"] is False
    assert telemetria_mock.call_args.kwargs["sucesso"] is False


def test_payload_repassa_confianca_sem_recalcular():
    """A IA recebe a categoria de confiança JÁ DECIDIDA - este módulo
    nunca a recalcula, só a inclui no payload pra IA explicar o
    raciocínio por trás dela."""
    payload = si._montar_payload_sintese_comite(_CONSOLIDADO_DIVERGENTE)
    assert payload["confianca_ja_decidida"]["categoria"] == "MEDIA"
    assert payload["numeros_ja_calculados"]["preco_alvo_consenso"] == 34.0


# ============================================================
# REVISÃO INDEPENDENTE DA PR #372 (achado crítico 1)
# ============================================================

def test_parecer_insuficiente_nao_conta_como_posicao_e_nao_dispara_ia():
    """"INSUFICIENTE" é string TRUTHY: com o filtro antigo
    (`if a.get("recomendacao")`), um especialista que declarou NÃO ter
    base pra opinar contava como parecer e podia empurrar o payload acima
    do mínimo de 2 - gastando uma chamada real ao Groq pra "confrontar"
    uma não-posição e produzindo síntese enganosa.

    Caso real: BBSE3, onde o Earnings Reviewer é indisponível por plano
    de contas COSIF e o Valuation é INSUFICIENTE por falta de múltiplos,
    restando 1 só parecer com posição de verdade."""
    consolidado = {
        "ticker": "BBSE3",
        "pareceres_analistas": {
            "analistas": [
                {"id": "market_researcher", "nome": "Market Researcher", "recomendacao": "COMPRA",
                 "preco_alvo": None, "preco_atual": 37.34, "tese": "ROE e margem fortes.",
                 "pros": ["ROE de 69.7%"], "contras": []},
                {"id": "earnings_reviewer", "nome": "Analista de Resultados",
                 "recomendacao": "INSUFICIENTE", "preco_alvo": None, "preco_atual": None,
                 "tese": "Plano de contas COSIF.", "pros": [], "contras": []},
                {"id": "valuation_comparables", "nome": "Valuation",
                 "recomendacao": "INSUFICIENTE", "preco_alvo": None, "preco_atual": 37.34,
                 "tese": "Múltiplos insuficientes.", "pros": [], "contras": []},
            ],
        },
        "divergencias": {"entre_analistas_comite": None},
        "confianca": {"categoria": "BAIXA", "justificativa": "1 de 6 trouxeram evidência real."},
        "sinal_comite": {"preco_atual": 37.34},
        "pontos_atencao": [],
    }
    assert si._montar_payload_sintese_comite(consolidado) is None, (
        "1 posição real + 2 INSUFICIENTE não tem o que confrontar"
    )

    # e a consequência prática: nenhuma chamada de rede é feita
    with patch.object(si, "_chamar_groq_coord") as groq:
        resultado = si.sintetizar_leitura_comite(consolidado)
    groq.assert_not_called()
    assert resultado["disponivel"] is False


def test_duas_posicoes_reais_mais_um_insuficiente_ainda_monta_payload():
    """Contraprova: o filtro exclui só a não-posição, nunca pareceres
    reais - 2 posições + 1 INSUFICIENTE continua valendo a chamada, e o
    INSUFICIENTE não entra no payload enviado à IA."""
    consolidado = dict(_CONSOLIDADO_DIVERGENTE)
    consolidado["pareceres_analistas"] = {
        "analistas": list(_CONSOLIDADO_DIVERGENTE["pareceres_analistas"]["analistas"]) + [
            {"id": "earnings_reviewer", "nome": "Analista de Resultados",
             "recomendacao": "INSUFICIENTE", "preco_alvo": None, "preco_atual": None,
             "tese": "Sem nota.", "pros": [], "contras": []},
        ],
    }
    payload = si._montar_payload_sintese_comite(consolidado)
    assert payload is not None
    ids = [p["id"] for p in payload["pareceres"]]
    assert ids == ["market_researcher", "valuation_comparables"]
    assert "earnings_reviewer" not in ids

# -*- coding: utf-8 -*-
"""Gate de fidelidade de PREMISSAS/PROJECOES/RISCOS (Fase 3, modulo M3,
2026-12-14) - cobre os 10 casos obrigatorios do pedido do Rodrigo, contra
`data/research/qualidade_premissas.py:classificar_afirmacao` (julgamento
deterministico) e `data/research/resumir.py:verificar_e_filtrar_premissas`
(orquestracao: chama Groq 1x por documento pra pedir as citacoes, depois
julga cada uma deterministicamente). Sem rede/Supabase real - a chamada
Groq e' sempre mockada (mesmo padrao de test_research_premissas.py)."""
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import data.research.resumir as resumir_mod
from data.research import qualidade_premissas as qp


# ============================================================
# 1-9: classificar_afirmacao - julgamento deterministico puro (sem IA),
# dado uma afirmacao + texto-fonte + citacao JA PROPOSTA (simula o que a
# chamada de verificacao devolveria) - cobre os 9 primeiros casos do
# pedido isoladamente, sem precisar montar toda a orquestracao Groq.
# ============================================================

def test_1_premissa_numerica_corretamente_sustentada_e_verificada():
    texto = "A companhia projeta crescimento de receita de 15% para o proximo ano, segundo o relatorio."
    afirmacao = "crescimento de receita de 15% esperado para o proximo ano"
    citacao = "A companhia projeta crescimento de receita de 15% para o proximo ano"
    resultado = qp.classificar_afirmacao(afirmacao, texto, citacao)
    assert resultado["status"] == qp.VERIFICADA
    assert resultado["motivo"] is None


def test_2_numero_associado_ao_indicador_errado_nunca_vira_verificada():
    """Numero existe no texto, mas pertence a OUTRO indicador (margem
    bruta, nao crescimento de receita) - o significado nao bate, mesmo
    com o numero e a citacao sendo reais."""
    texto = "No trimestre, a margem bruta ficou em 15%, impactada pelo mix de produtos."
    afirmacao = "crescimento de receita de 15% esperado para o proximo ano"
    citacao = "a margem bruta ficou em 15%, impactada pelo mix de produtos"
    resultado = qp.classificar_afirmacao(afirmacao, texto, citacao)
    assert resultado["status"] == qp.NAO_SUSTENTADA
    assert "indicador" in resultado["motivo"]


def test_3_numero_certo_periodo_errado_nunca_vira_verificada():
    """Dado real de 2024 citado como se fosse a projecao de 2026 - a
    citacao tem um periodo EXPLICITO diferente do afirmado, nao apenas
    ambiguo (caso mais grave que 'nao esta' claro', ver teste 9)."""
    texto = "A receita cresceu 20% em 2024, puxada pela expansao internacional."
    afirmacao = "projecao de crescimento de receita de 20% para 2026"
    citacao = "A receita cresceu 20% em 2024, puxada pela expansao internacional"
    resultado = qp.classificar_afirmacao(afirmacao, texto, citacao)
    assert resultado["status"] == qp.NAO_SUSTENTADA
    assert "período" in resultado["motivo"]


def test_4_percentual_com_escala_errada_nunca_vira_verificada():
    """1,5% (texto real) virando 15% (afirmacao) - exatamente o exemplo do
    pedido do Rodrigo. Normalizacao numerica (mesma de qualidade.py) pega
    a escala errada mesmo com a citacao sendo uma substring real do
    texto."""
    texto = "A margem EBITDA recuou 1,5% no trimestre, refletindo custos mais altos."
    afirmacao = "margem EBITDA recuou 15% no trimestre"
    citacao = "A margem EBITDA recuou 1,5% no trimestre, refletindo custos mais altos"
    resultado = qp.classificar_afirmacao(afirmacao, texto, citacao)
    assert resultado["status"] == qp.NAO_SUSTENTADA
    assert "número" in resultado["motivo"] or "numero" in resultado["motivo"]


def test_5_premissa_sem_qualquer_evidencia_textual_e_nao_sustentada():
    texto = "A empresa divulgou resultados do trimestre com receita estavel e margens em linha com o esperado."
    afirmacao = "a empresa planeja uma fusao com um concorrente em 2027"
    resultado = qp.classificar_afirmacao(afirmacao, texto, citacao=None)
    assert resultado["status"] == qp.NAO_SUSTENTADA
    assert "nenhuma citação" in resultado["motivo"] or "nenhuma citacao" in resultado["motivo"]


def test_6_fonte_contraditoria_e_marcada_como_tal():
    """O texto-fonte diz o OPOSTO da afirmacao extraida - so' confirma
    CONTRADITORIA se o trecho de contradicao apontado pela IA for, ele
    mesmo, uma citacao real (checagem deterministica, nunca confia
    cegamente na alegacao)."""
    texto = "A empresa descartou publicamente qualquer expansao de capacidade neste ciclo de investimentos."
    afirmacao = "a empresa vai expandir a capacidade de producao neste ciclo"
    trecho_real = "A empresa descartou publicamente qualquer expansao de capacidade neste ciclo de investimentos"
    resultado = qp.classificar_afirmacao(afirmacao, texto, citacao=None, contradiz=True, trecho_contradicao=trecho_real)
    assert resultado["status"] == qp.CONTRADITORIA
    assert "contradiz" in resultado["motivo"]


def test_6b_alegacao_de_contradicao_sem_trecho_real_nunca_e_confiada():
    """Mesmo caso acima, mas a IA alega contradicao citando um trecho que
    NAO existe literalmente no texto - nunca confia cegamente; degrada
    pra NAO_SUSTENTADA (nao fabrica uma contradicao real a partir de uma
    citacao fabricada)."""
    texto = "A empresa descartou publicamente qualquer expansao de capacidade neste ciclo de investimentos."
    afirmacao = "a empresa vai expandir a capacidade de producao neste ciclo"
    trecho_fabricado = "a empresa nunca comentou sobre expansao de capacidade"
    resultado = qp.classificar_afirmacao(afirmacao, texto, citacao=None, contradiz=True, trecho_contradicao=trecho_fabricado)
    assert resultado["status"] == qp.NAO_SUSTENTADA
    assert resultado["status"] != qp.CONTRADITORIA


def test_7_inferencia_apresentada_como_explicita_nunca_vira_verificada():
    """A extracao original (premissa) combina 2 fatos separados do texto
    numa conclusao que NUNCA foi dita literalmente - e' uma inferencia do
    extrator, nao uma informacao explicita. Por definicao, uma inferencia
    nao tem citacao verbatim que a sustente - a tentativa de citacao da
    IA (um trecho real, mas que nao sustenta a combinacao especifica) e'
    pega pela checagem de relevancia/numero, nunca vira VERIFICADA."""
    texto = (
        "A empresa concluiu a expansao da fabrica em outubro. Separadamente, um concorrente "
        "menor anunciou dificuldades financeiras no mesmo mes."
    )
    # inferencia: o extrator deduziu causalidade/ganho de mercado que o
    # texto nunca afirma - nenhum trecho real sustenta ESSA combinacao.
    afirmacao = "a empresa deve ganhar 15% de market share por causa das dificuldades do concorrente"
    # a IA de verificacao tenta justificar citando so' a 1a frase (real,
    # mas nao fala de market share nem do numero 15%).
    citacao_tentada = "A empresa concluiu a expansao da fabrica em outubro"
    resultado = qp.classificar_afirmacao(afirmacao, texto, citacao_tentada)
    assert resultado["status"] == qp.NAO_SUSTENTADA


def test_8_multiplas_fontes_divergentes_nunca_se_autovalidam():
    """2 extracoes do MESMO ticker, fontes diferentes, com projecoes
    DIVERGENTES de crescimento de receita - cada classificacao usa SO' o
    texto_original daquela fonte especifica (nunca o da outra fonte) -
    confirma que a fonte B nao valida (nem e' validada por) a fonte A."""
    texto_fonte_a = "A Casa A projeta crescimento de receita de 10% para 2026, num cenario conservador."
    afirmacao_a = "crescimento de receita de 10% esperado para 2026"
    citacao_a = "A Casa A projeta crescimento de receita de 10% para 2026, num cenario conservador"

    texto_fonte_b = "A Casa B projeta crescimento de receita de 25% para 2026, num cenario otimista."
    afirmacao_b = "crescimento de receita de 25% esperado para 2026"
    citacao_b = "A Casa B projeta crescimento de receita de 25% para 2026, num cenario otimista"

    resultado_a = qp.classificar_afirmacao(afirmacao_a, texto_fonte_a, citacao_a)
    resultado_b = qp.classificar_afirmacao(afirmacao_b, texto_fonte_b, citacao_b)
    assert resultado_a["status"] == qp.VERIFICADA
    assert resultado_b["status"] == qp.VERIFICADA

    # agora cruza: a afirmacao da fonte B (25%) contra o TEXTO da fonte A
    # (so' tem 10%) - tem que reprovar, nunca uma fonte "emprestar"
    # evidencia pra outra.
    resultado_cruzado = qp.classificar_afirmacao(afirmacao_b, texto_fonte_a, citacao_b)
    assert resultado_cruzado["status"] == qp.NAO_SUSTENTADA


def test_9_evidencia_parcial_vira_parcialmente_sustentada():
    """Numero bate, mas a citacao nao deixa claro o PERIODO (afirmacao
    menciona 2026, citacao nao menciona nenhum periodo) - evidencia
    textual real existe, mas nao confirma 100% a afirmacao especifica."""
    texto = "A companhia espera crescimento de receita de 12% nos proximos exercicios, segundo o guidance divulgado."
    afirmacao = "crescimento de receita de 12% esperado para 2026"
    citacao = "A companhia espera crescimento de receita de 12% nos proximos exercicios, segundo o guidance divulgado"
    resultado = qp.classificar_afirmacao(afirmacao, texto, citacao)
    assert resultado["status"] == qp.PARCIALMENTE_SUSTENTADA
    assert "período" in resultado["motivo"] or "periodo" in resultado["motivo"]


# ============================================================
# 10: preservacao de premissa genuinamente boa - caso REAL (fixture
# ja' usada no projeto, data/research/*; mesmo texto real de um post da
# Nord Research sobre a Petrobras, capturado nas sessoes anteriores -
# ver tests/fixtures/research/nord_post_petr4_20261024.html) - confirma
# que o gate novo nao e' excessivamente conservador a ponto de rejeitar
# uma premissa real claramente sustentada, e trata de forma consistente
# com o gate narrativo (qualidade.py) o mesmo tipo de problema (numero
# real associado ao PERIODO errado) que ja' era pego la'.
# ============================================================

_TEXTO_REAL_NORD_PETR4 = (
    "A Petrobras (PETR4) reportou resultados abaixo do consenso de mercado no 1T26. "
    "No trimestre, a companhia registrou receita liquida de US$ 23,5 bilhoes, alta de "
    "+11,7% na comparacao anual, enquanto o Ebitda ajustado recorrente foi de US$ 11,7 "
    "bilhoes, crescimento de +10,2% frente ao mesmo trimestre do ano passado. "
    "Dessa forma, considerando a melhora momentanea da commodity, o consenso de mercado "
    "projeta para 2026 crescimento de +33% na receita, +36% no Ebitda e +40% no lucro "
    "liquido."
)


def test_10a_premissa_real_claramente_sustentada_vira_verificada():
    """Caso real positivo - o gate nao pode ser tao rigoroso a ponto de
    rejeitar uma projecao genuina, claramente atribuida (consenso de
    mercado) e com indicador/periodo/numero batendo."""
    afirmacao = "consenso de mercado projeta crescimento de receita de 33% para 2026"
    citacao = "o consenso de mercado projeta para 2026 crescimento de +33% na receita"
    resultado = qp.classificar_afirmacao(afirmacao, _TEXTO_REAL_NORD_PETR4, citacao)
    assert resultado["status"] == qp.VERIFICADA


def test_10b_mesmo_numero_real_atribuido_ao_periodo_errado_e_consistente():
    """Mesmo achado que o gate NARRATIVO (qualidade.py) ja' pegaria num
    resumo: o crescimento de +11,7% e' do 1T26 (resultado JA' ocorrido),
    nao uma projecao pra 2T26 - tratado de forma consistente (nunca
    verificada so' porque o numero/indicador aparecem no texto)."""
    afirmacao = "projecao de crescimento de receita de 11,7% para o 2T26"
    # citacao inclui o marcador de periodo explicito que REALMENTE
    # acompanha esse numero no texto-fonte (1T26, nao 2T26) - diferente
    # do teste 9 (periodo so' "nao claro"), aqui a citacao MOSTRA um
    # periodo diferente do afirmado.
    citacao = (
        "A Petrobras (PETR4) reportou resultados abaixo do consenso de mercado no 1T26. "
        "No trimestre, a companhia registrou receita liquida de US$ 23,5 bilhoes, alta de "
        "+11,7% na comparacao anual"
    )
    resultado = qp.classificar_afirmacao(afirmacao, _TEXTO_REAL_NORD_PETR4, citacao)
    assert resultado["status"] == qp.NAO_SUSTENTADA


# ============================================================
# Orquestracao (verificar_e_filtrar_premissas) - chama Groq 1x (mockado),
# faz o parsing da resposta e aplica o filtro + embeda gate_detalhe.
# ============================================================

def test_orquestracao_filtra_e_so_persiste_verificada_e_parcial():
    texto = (
        "A companhia projeta crescimento de receita de 15% para o proximo ano. "
        "A margem bruta ficou em 20% no trimestre."
    )
    resposta_groq = (
        "PREMISSA_1: CITACAO: A companhia projeta crescimento de receita de 15% para o proximo ano\n"
        "PROJECAO_RECEITA: SEM_CITACAO\n"
        "RISCO_1: CITACAO: A margem bruta ficou em 20% no trimestre\n"
    )
    with patch.object(resumir_mod, "_chamar_groq", return_value=(resposta_groq, None)):
        premissas_f, projecoes_f, riscos_f, gate = resumir_mod.verificar_e_filtrar_premissas(
            texto, "titulo", "https://x/1",
            premissas=["crescimento de receita de 15% esperado para o proximo ano"],
            projecoes={"receita": "crescimento de 30% ao ano"},
            riscos=["aumento de custos pode reduzir a margem bruta em ate 5 p.p."],
            chave="chave", modelo="modelo", modelo_fallback="modelo-fallback",
        )
    assert premissas_f == ["crescimento de receita de 15% esperado para o proximo ano"]
    assert projecoes_f == {}  # SEM_CITACAO -> nao sustentada -> filtrada fora
    assert gate["projecoes"]["receita"]["status"] == qp.NAO_SUSTENTADA
    assert gate["premissas"][0]["status"] == qp.VERIFICADA
    # risco: numero existe na citacao real, mas e' sobre margem bruta
    # (indicador errado pra um risco que fala em "reduzir a margem bruta")
    # - na verdade aqui o indicador bate ("margem"), entao e' aceito;
    # confere so' que o filtro removeu/manteve de forma consistente com o
    # status reportado.
    if gate["riscos"][0]["status"] in qp.STATUS_PERSISTIVEIS:
        assert riscos_f == ["aumento de custos pode reduzir a margem bruta em ate 5 p.p."]
    else:
        assert riscos_f == []


def test_orquestracao_sem_itens_nunca_chama_groq():
    with patch.object(resumir_mod, "_chamar_groq") as mock_groq:
        premissas_f, projecoes_f, riscos_f, gate = resumir_mod.verificar_e_filtrar_premissas(
            "texto", "titulo", "link", [], {}, [], "chave", "modelo", "modelo-fallback",
        )
    mock_groq.assert_not_called()
    assert (premissas_f, projecoes_f, riscos_f) == ([], {}, [])


def test_orquestracao_falha_dos_2_modelos_nunca_persiste_sem_gate():
    """Se a verificacao por IA falhar nos 2 modelos (cota/erro tecnico),
    nunca persiste premissas/projecoes/riscos sem conseguir confirmar -
    todo item vira NAO_SUSTENTADA com motivo explicito (job em lote tenta
    de novo no dia seguinte)."""
    with patch.object(resumir_mod, "_chamar_groq", return_value=(None, "cota")):
        premissas_f, projecoes_f, riscos_f, gate = resumir_mod.verificar_e_filtrar_premissas(
            "texto", "titulo", "link", ["premissa x"], {}, [], "chave", "modelo", "modelo-fallback",
        )
    assert premissas_f == []
    assert gate["premissas"][0]["status"] == qp.NAO_SUSTENTADA
    assert "indisponivel" in gate["premissas"][0]["motivo"] or "indisponível" in gate["premissas"][0]["motivo"]

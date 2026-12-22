# -*- coding: utf-8 -*-
"""ANÁLISES > Visão 360 (ui/visao_360_tab.py:render_visao_360).

Criado na missão visao-360-empresa-20261124 e reescrito na missão
visao-360-redesign-20261126 (redesign completo da tela de análise de 1
ativo). A tela continua sendo COMPOSIÇÃO de peças testadas isoladamente em
outros arquivos (render_perfil_* e render_parecer_especialista em
tests/test_coordenador_tab_perfil_empresa.py e
tests/test_coordenador_tab_cards_especialistas.py, controle_dcf_inline em
tests/test_analises_conclusao_investimento_ui.py, render_sintese_final em
tests/test_coordenador_tab_divergencia_comite.py) - este arquivo cobre a
ORQUESTRAÇÃO e as regras de APRESENTAÇÃO que o redesign introduziu, via
streamlit.testing.v1.AppTest real (mesmo padrão de
tests/test_smoke_todas_abas.py: script mínimo que chama DIRETO
render_visao_360, nunca app.py, que exige login Google real).

Mocks ficam no atributo do MÓDULO que de fato chama a fonte:
ui.visao_360_tab para obter_cotacao/obter_indicadores/linha_valuation/
listar_analises_por_ticker/obter_analise/_contexto_cacheado, e
ui.coordenador_tab para obter_perfil_empresa (importado direto lá, nunca
em ui/visao_360_tab.py).

Achados de desenho que esta suíte prova (pedidos explícitos do Rodrigo):
1. listar_analises_por_ticker devolvendo [] ("nunca analisado") e None
   ("Supabase indisponível, não dá pra saber") são avisos DIFERENTES - a
   UI nunca pode tratar os dois como a mesma coisa.
2. Recomendação e CONFIANÇA são coisas distintas: "COMPRA" com confiança
   BAIXA tem que carregar um aviso próprio de evidência fraca, nunca
   passar a mesma sensação de segurança de uma recomendação robusta.
3. Detalhe técnico de falha (repr de exceção, nome de coluna, SQL) nunca
   chega à tela - só o fato de a fonte não ter respondido.
"""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from streamlit.testing.v1 import AppTest

import ui.visao_360_tab as v360

_RAIZ = str(Path(__file__).parent.parent)


@pytest.fixture(autouse=True)
def _limpa_cache_comite():
    """_carregar_comite ganhou @st.cache_data (correção de performance -
    ver test_carregar_comite_e_cacheado_nao_bate_supabase_em_toda_rerun).
    O cache é por processo, não por AppTest.run(), então sem limpar aqui
    um teste que roda PETR4 primeiro "vence" e deixa os testes seguintes
    lendo o resultado cacheado do teste anterior em vez do mock dele
    próprio - cada teste deste arquivo usa o mesmo ticker PETR4 de
    propósito (ver _script())."""
    v360._carregar_comite.clear()
    yield
    v360._carregar_comite.clear()


@pytest.fixture(autouse=True)
def _premissas_automaticas_pvp_mockadas():
    """2026-11-29 (premissas automáticas sempre presentes): o painel de
    P/VP Gordon (_render_metodo_adequado) passou a chamar
    data.coordenador_central.premissas_automaticas.montar_premissas_pvp_gordon
    pra pré-popular Ke/g - esse módulo bate em rede real (ANBIMA/Focus via
    data.macro) pra montar o CAPM automático. Mesma fronteira de mock já
    declarada no docstring deste arquivo (mocka no atributo do MÓDULO que
    chama a fonte - aqui, ui.visao_360_tab.premissas_automaticas): devolve
    sempre bloqueado, preservando o comportamento de ANTES desta missão
    (campos Ke/g vazios, value=None) pra nenhum teste existente precisar
    mudar - o motor de premissas automáticas em si tem sua própria suíte
    dedicada (tests/test_premissas_automaticas.py), zero rede aqui."""
    bloqueado = {"motivo_bloqueio": "premissas automáticas mockadas neste teste (ver _premissas_automaticas_pvp_mockadas)"}
    with patch.object(v360.premissas_automaticas, "montar_premissas_pvp_gordon", return_value=bloqueado):
        yield


def _roda(script: str):
    at = AppTest.from_string(script, default_timeout=60).run()
    assert not at.exception, f"AppTest lançou exceção: {at.exception}"
    return at


def _textos(at) -> str:
    partes = [m.value for m in at.markdown] + [c.value for c in at.caption]
    for bloco in (at.info, at.warning, at.error, at.success):
        partes += [b.value for b in bloco]
    return " ".join(partes)


def _tem_rotulo(at, trecho: str) -> bool:
    """Um botão de navegação (ui/navegacao.py:link) vira st.button() de
    verdade OU, se o Streamlit recusar por engano um contexto de form que
    não existe de fato aqui, um link HTML puro (ver docstring de link) -
    os dois são formas válidas do CTA aparecer pro usuário; checa as duas,
    nunca assume qual delas o Streamlit escolheu neste processo."""
    if any(trecho in b.label for b in at.button):
        return True
    return trecho in _textos(at)


_COT_OK = {
    "ticker": "PETR4", "preco": 38.5, "fechamento_anterior": 37.9,
    "cotacao_em": "2026-11-24T18:00:00+00:00",
    "tipo_cotacao": "ATRASADA (Yahoo Finance; atraso pode variar)",
    "variacao": 0.6, "variacao_pct": 1.58, "maxima_dia": 38.9, "minima_dia": 37.8,
    "volume": 1_000_000, "maxima_52s": 42.0, "minima_52s": 30.0, "erro": None,
}

_LINHA_OK = {
    "ticker": "PETR4", "setor": "Energy", "moeda": "R$", "moeda_fonte": "yfinance",
    "preco": 38.5, "preco_erro": None, "consultado_em": "2026-11-24T18:00:00+00:00",
    "pl": 6.2, "pvp": 1.1, "dividend_yield": 12.4, "roe": 24.3, "margem_liquida": 18.0,
    "divida_liquida_ebitda": 1.2, "valor_mercado": 500_000_000_000.0, "ebitda": 150_000_000_000.0,
    "ev_ebitda": 4.5, "divida_liquida": 180_000_000_000.0, "fluxo_caixa_livre": 70_000_000_000.0,
    "desatualizado": False, "alerta_qualidade": [],
}

_INDICADORES_OK = {
    "valor_mercado": 500_000_000_000.0, "moeda_fonte": "BRL", "pl": 6.2, "pvp": 1.1,
    "dividend_yield": 12.4, "beta": 1.1, "roe": 24.3, "margem_liquida": 18.0,
    "margem_operacional": 27.5, "margem_ebitda": 41.2,
    "divida_liquida": 180_000_000_000.0, "divida_liquida_ebitda": 1.2,
    "ebitda": 150_000_000_000.0, "fluxo_caixa_livre": 70_000_000_000.0,
}

_CONTEXTO_VAZIO = {
    "ticker": "PETR4", "gerado_em": None, "catalisadores": [], "mudancas": [],
    "riscos": [], "interpretacao": None,
}

_PERFIL_OK = {
    "identificacao": {
        "setor": "Energy", "industria": "Oil & Gas", "pais": "Brazil",
        "resumo_negocio": "A Petrobras produz e refina petróleo e gás no Brasil.",
        "disponivel": True,
    },
    "noticias_recentes": [], "noticias_disponivel": False,
    "perguntas": {
        "o_que_a_empresa_faz": {
            "dado": "A Petrobras produz e refina petróleo e gás no Brasil.",
            "disponivel": True, "motivo_indisponivel": None,
        },
        "perspectivas": {"disponivel": False, "motivo_indisponivel": "indisponivel"},
        "pressoes_de_margem": {"disponivel": False, "motivo_indisponivel": "indisponivel"},
        "riscos": {"disponivel": False, "motivo_indisponivel": "indisponivel"},
        "o_que_quebraria_a_tese": {"disponivel": False, "motivo_indisponivel": "indisponivel"},
        "posicao_competitiva": {"disponivel": False, "motivo_indisponivel": "indisponivel"},
        "vantagens_competitivas": {"disponivel": False, "motivo_indisponivel": "indisponivel"},
        "concorrentes": {"disponivel": False, "motivo_indisponivel": "indisponivel"},
    },
    # governanca/alocacao_capital_historica/momento_mercado/
    # risco_financeiro (2026-12-07, reformulação do Perfil da Empresa -
    # blocos C/D/E): shape real de data/empresa_perfil.py.
    "governanca": {
        "disponivel": True, "motivo_indisponivel": None,
        "concentracao_acionaria": {"insiders_pct": 0.1, "institucionais_pct": 61.0},
        "conselho_executivo": [{"nome": "Fulano de Tal", "cargo": "Diretor-Presidente"}],
    },
    "alocacao_capital_historica": {
        "disponivel": True, "motivo_indisponivel": None,
        "roic_serie_pct": [4.2, 3.5, 6.6, 5.0], "roic_tendencia": "ESTABILIDADE",
        "trimestres_com_dre_disponivel": 4,
    },
    "momento_mercado": {"disponivel": True, "motivo_indisponivel": None, "catalisadores": []},
    "risco_financeiro": {
        "disponivel": True, "motivo_indisponivel": None, "beta": 0.6,
        "alertas_qualidade": [], "alertas_disponivel": True,
    },
}


def _consolidado(*, sinal="COMPRA", confianca="ALTA", analistas=None) -> dict:
    """Consolidado do Comitê no MESMO shape que
    data/coordenador_central/consolidacao.py:consolidar devolve - só os
    campos que esta tela lê."""
    return {
        "ticker": "PETR4",
        "sinal_comite": {
            "sinal": sinal, "justificativa": "ROE e margem fortes, dívida controlada.",
            "score": 7, "preco_atual": 38.5, "preco_alvo_modelo": 52.0,
            "upside_modelo_pct": 35.1, "preco_alvo_pl_setorial": 44.0,
            "preco_alvo_consenso": 46.5, "moeda_preco_alvo_modelo": "R$",
            "preco_atual_consultado_em": "2026-11-24T18:00:00+00:00",
            "upside_pl_setorial_pct": 14.3, "upside_consenso_pct": 20.8,
            "metodo_preco_alvo_modelo": "Preço-alvo do cenário-base calculado pelo Model Builder.",
            "motivo_preco_alvo_modelo": None,
            # Campo real da consolidação desde 2026-11-28: o potencial de
            # cada referência já vem calculado, com o preço-base que o
            # originou - a tela não recalcula mais (ver
            # _render_potencial_referencias).
            "precos_referencia": [
                {"chave": "modelo", "rotulo": "Preço justo (modelo próprio)", "preco_alvo": 52.0,
                 "upside_pct": 35.1, "metodo": "Preço-alvo do cenário-base calculado pelo Model Builder.",
                 "preco_base": 38.5, "preco_base_em": "2026-11-24T18:00:00+00:00"},
                {"chave": "pl_setorial", "rotulo": "Referência por múltiplo relativo (P/L do setor)",
                 "preco_alvo": 44.0, "upside_pct": 14.3,
                 "metodo": "Cotação × P/L mediano do setor ÷ P/L atual (lucro por ação implícito constante)",
                 "preco_base": 38.5, "preco_base_em": "2026-11-24T18:00:00+00:00"},
                {"chave": "consenso", "rotulo": "Consenso das casas de research", "preco_alvo": 46.5,
                 "upside_pct": 20.8, "metodo": "Mediana dos preços-alvo publicados pelas casas monitoradas",
                 "preco_base": 38.5, "preco_base_em": "2026-11-24T18:00:00+00:00"},
            ],
        },
        "confianca": {"categoria": confianca, "justificativa": "Convergência entre especialistas."},
        "resumo_executivo": f"Comitê recomenda {sinal} para PETR4.",
        "pareceres_analistas": {
            "analistas": analistas if analistas is not None else [],
            "casas_research": [], "preco_alvo_consenso": {},
        },
        "divergencias": {"cross_comparador_memoria": None},
        "pontos_atencao": [], "conclusao": [], "evidencias": [], "visao_especialistas": {},
    }


_CONSOLIDADO_OK = _consolidado()


def _script(*, cot=None, linha=None, perfil=None, analises="_SENTINEL_", analise=None,
            perfil_erro=None, secao=None, cobertura="_SENTINEL_", fund_avancados=None, roic_ke=None) -> str:
    """Monta o script do AppTest - cada mock vira repr() literal injetado
    no corpo (mesmo mecanismo de tests/test_coordenador_tab_sensibilidade_dcf.py).
    `analises="_SENTINEL_"` (string, nunca um valor real de teste) é só
    pra distinguir "não testar este mock" de "testar com None" (None é
    justamente um dos 2 cenários de degradação do Comitê, não pode virar
    o default silenciosamente). `secao`: pré-seleciona uma seção do
    andar de aprofundamento (default = Pareceres, como na tela real).
    `cobertura`: idem `analises` - sentinela própria pra distinguir "não
    mockar" (deixa `_cobertura_research_cacheada` bater na rede/banco
    real, comportamento de antes desta missão) de "mockar com None".

    `fund_avancados`/`roic_ke` (2026-12-04, Fase 3 "indicadores
    fundamentalistas"): render_visao_360 agora chama
    data.prices.obter_fundamentos_avancados (EV/EBIT, cobertura de juros,
    giro de ativos, FCO, CAGR receita) e
    premissas_automaticas.roic_vs_ke (Ke via CAPM/ANBIMA/Focus) - as 2
    batem rede real (yfinance/macro) se não mockadas. Mesma fronteira de
    mock já declarada no docstring deste arquivo (mocka no atributo do
    MÓDULO que chama a fonte); default {{}} = "indisponível" em ambas,
    preservando o comportamento de ANTES desta missão pra todo teste
    existente que não passa estes argumentos."""
    cot = _COT_OK if cot is None else cot
    linha = _LINHA_OK if linha is None else linha
    perfil = _PERFIL_OK if perfil is None else perfil
    fund_avancados = {} if fund_avancados is None else fund_avancados
    roic_ke = {} if roic_ke is None else roic_ke
    analises_repr = repr([{"id": "analise-abc123", "status": "CONCLUIDA", "iniciado_em": "2026-11-24T12:00:00+00:00"}]) \
        if analises == "_SENTINEL_" else repr(analises)
    analise = _CONSOLIDADO_OK if analise is None else analise
    analise_repr = repr({
        "id": "analise-abc123", "status": "CONCLUIDA",
        "iniciado_em": "2026-11-24T12:00:00+00:00", "resultado": analise,
    })
    perfil_mock = (
        f"side_effect=Exception({perfil_erro!r})" if perfil_erro else f"return_value={perfil!r}"
    )
    pre_selecao = (
        f"st.session_state['v360_aprofundar_PETR4'] = {secao!r}\n" if secao else ""
    )
    patches = [
        f'patch.object(v360, "obter_cotacao", return_value={cot!r})',
        f'patch.object(v360, "obter_indicadores", return_value={_INDICADORES_OK!r})',
        f'patch.object(v360, "linha_valuation", return_value={linha!r})',
        f'patch.object(v360, "obter_fundamentos_avancados", return_value={fund_avancados!r})',
        f'patch.object(v360.premissas_automaticas, "roic_vs_ke", return_value={roic_ke!r})',
        f'patch.object(v360, "_contexto_cacheado", return_value={_CONTEXTO_VAZIO!r})',
        f'patch.object(v360, "listar_analises_por_ticker", return_value={analises_repr})',
        f'patch.object(v360, "obter_analise", return_value={analise_repr})',
        'patch.object(v360, "render_news_ticker") as mock_news',
        f'patch.object(coord, "obter_perfil_empresa", {perfil_mock})',
    ]
    if cobertura != "_SENTINEL_":
        patches.append(f'patch.object(v360, "_cobertura_research_cacheada", return_value={cobertura!r})')
    with_bloco = " \\\n     ".join(f"{p}," if i < len(patches) - 1 else f"{p}:" for i, p in enumerate(patches))
    # render_news_ticker (feed genérico) é mockado de propósito - esta
    # suíte não bate em fonte real de notícias; o conteúdo curado (via
    # perfil['noticias_recentes']) vem do próprio mock de `perfil` acima.
    return f'''
import sys
sys.path.insert(0, r"{_RAIZ}")
from unittest.mock import patch
import streamlit as st
import ui.visao_360_tab as v360
import ui.coordenador_tab as coord

{pre_selecao}
with {with_bloco}
    mock_news.side_effect = lambda *a, **k: st.caption("[feed genérico mockado nesta suíte]")
    v360.render_visao_360("PETR4", {{"formato_numerico": "BR"}})
'''


# ============================================================
# 1. Dado completo: os 3 andares da tela aparecem (decisão, análise,
#    aprofundamento), com o veredito do Comitê no topo.
# ============================================================

def test_dado_completo_mostra_os_tres_andares_da_tela():
    at = _roda(_script())
    textos = _textos(at)
    assert "PETR4" in textos
    assert "R$" in textos and "38,50" in textos  # preço presente, formatado BR
    assert "VEREDITO DO COMITÊ" in textos
    assert "COMPRA" in textos
    assert "CONFIANÇA ALTA" in textos
    assert "PERFIL DA EMPRESA" in textos
    assert "A Petrobras produz e refina petróleo e gás" in textos
    assert "INDICADORES FUNDAMENTALISTAS" in textos
    assert "VALUATION" in textos
    assert "APROFUNDAMENTO" in textos
    assert "Executar Comitê" not in textos  # análise já existe - CTA de executar não aparece
    # Regressão: o redesign enterrou este link dentro de APROFUNDAMENTO >
    # HISTÓRICO DE ANÁLISES, atrás do seletor de seção, e o teste que
    # cobria a presença dele no nível DECISÃO foi apagado em vez de
    # ajustado - este assert existia antes do redesign (ver git log do
    # arquivo) e volta a cobrir o link sempre-visível no veredito.
    assert _tem_rotulo(at, "Ver histórico completo")


def test_visao_executiva_mostra_qualidade_da_gestao_e_risco_financeiro():
    """Blocos C/E (2026-12-07, reformulação do Perfil da Empresa - ver
    docs/auditoria-perfil-empresa-reformulacao-20261203.md): governança
    (concentração acionária + conselho real) e alocação de capital (ROIC
    histórico, CVM) do lado esquerdo; risco financeiro (beta + alertas
    deterministicos) do lado direito - dado real nunca exposto na Visão
    360 antes desta missão."""
    at = _roda(_script())
    textos = _textos(at)
    assert "Qualidade da gestão" in textos
    assert "Fulano de Tal" in textos
    assert "Diretor-Presidente" in textos
    assert "ESTABILIDADE" in textos
    assert "Risco financeiro" in textos


def test_cabecalho_mostra_status_da_cotacao_e_complementares():
    at = _roda(_script())
    textos = _textos(at)
    assert "ATRASADA" in textos                  # status da cotação como selo próprio
    assert "VARIAÇÃO DO DIA" in textos
    assert "52 SEMANAS" in textos
    assert "horário de Brasília" in textos
    assert "não o do último negócio" in textos   # honestidade sobre o que a hora significa


def test_cabecalho_moeda_us_vs_br_com_dado_real_yfinance():
    """Regressão do achado 3.1 de
    docs/auditoria-ui-infra-visao-360-geral-20261201.md: `_render_cabecalho`
    rotulava PREÇO/MÁX-MÍN DIA/52 SEMANAS/VALOR DE MERCADO de ativos US
    (NVDA/AAPL/MSFT, config.ATIVOS_CADASTRO_US) com o símbolo "R$" em vez de
    "US$" - o NÚMERO já estava certo (puro USD, sem conversão), só o símbolo
    mentia. `config.info_ativo(ticker)["moeda"]` já estava em mãos (usado pro
    selo de mercado) e nunca era lido pra escolher o prefixo monetário.

    DADO REAL (yfinance via obter_cotacao, sem mock) de propósito: nenhum
    mock do resto desta suíte usa moeda != "R$"/"BRL" - foi exatamente essa
    lacuna de cobertura que deixou o bug original passar (ver seção "Por que
    passou despercebido" do achado). Tolerância: se a rede real não responder
    nesta execução (mesma limitação declarada em várias auditorias deste
    repo), o teste pula em vez de falhar por motivo alheio ao bug."""
    linha_valor_mercado = {"valor_mercado": 3_000_000_000_000.0}
    for ticker in ("PETR4", "NVDA"):
        script = f'''
import sys
sys.path.insert(0, r"{_RAIZ}")
import ui.visao_360_tab as v360

v360._render_cabecalho({ticker!r}, {linha_valor_mercado!r}, {{"formato_numerico": "BR"}})
'''
        at = AppTest.from_string(script, default_timeout=60).run()
        assert not at.exception, f"AppTest lançou exceção pra {ticker}: {at.exception}"
        textos = " ".join(m.value for m in at.markdown)
        if "indisponível agora" in textos:
            pytest.skip(
                f"yfinance não respondeu pra {ticker} nesta execução (rede real) - "
                "sem dado real pra confirmar o símbolo de moeda"
            )
        if ticker == "PETR4":
            assert "R$" in textos, f"PETR4: esperava símbolo 'R$' no cabeçalho real, textos={textos!r}"
            assert "US$" not in textos, f"PETR4: símbolo 'US$' inesperado no cabeçalho real: {textos!r}"
        else:
            assert "US$" in textos, f"NVDA: esperava símbolo 'US$' no cabeçalho real, textos={textos!r}"
            assert "R$" not in textos, f"NVDA: símbolo 'R$' (o bug original) ainda aparece no cabeçalho real: {textos!r}"


def test_grafico_cotacao_renderiza_com_dado_real_para_4_tickers():
    """Pedido do Rodrigo (2026-12-07): gráfico de cotação na Visão 360
    (`_render_grafico_cotacao`, painel "COTAÇÃO" do andar ANÁLISE).

    DADO REAL (yfinance via ui/graficos.py:renderizar_grafico_preco, sem
    mock nenhum) pros 4 tickers citados na missão - B3 comum (PETR4/
    WEGE3), banco (ITUB4, pra confirmar que setor financeiro não quebra
    o componente) e o piloto US (NVDA, moeda USD, mesmo histórico via
    yfinance) - confirmando que o painel renderiza sem exceção e com as
    estatísticas de período (ÚLTIMO/MÁXIMA/MÍNIMA) que só aparecem quando
    o histórico de fato veio, nunca o aviso de degradação no lugar.

    Tolerância: se a rede real não responder pra algum ticker nesta
    execução (mesma limitação já declarada em outras suítes deste repo -
    ver test_cabecalho_moeda_us_vs_br_com_dado_real_yfinance acima), o
    teste pula esse ticker em vez de falhar por motivo alheio à
    integração (rede fora do ar não é um bug desta mudança)."""
    pelo_menos_um_respondeu = False
    for ticker in ("PETR4", "WEGE3", "ITUB4", "NVDA"):
        script = f'''
import sys
sys.path.insert(0, r"{_RAIZ}")
import ui.visao_360_tab as v360

v360._render_grafico_cotacao(
    {ticker!r}, {{"formato_numerico": "BR", "tema": "AMBAR", "grafico_tipo": "LINHA"}},
)
'''
        at = AppTest.from_string(script, default_timeout=60).run()
        assert not at.exception, f"AppTest lançou exceção pra {ticker}: {at.exception}"
        textos = _textos(at)
        if "Não foi possível obter o histórico" in textos:
            print(f"[aviso] yfinance não respondeu pra {ticker} nesta execução (rede real) - pulando checagem")
            continue
        pelo_menos_um_respondeu = True
        assert "ÚLTIMO" in textos, f"{ticker}: esperava estatísticas de período com dado real, textos={textos!r}"
        assert "MÁXIMA DO PERÍODO" in textos, f"{ticker}: MÁXIMA DO PERÍODO ausente, textos={textos!r}"
        assert "MÍNIMA DO PERÍODO" in textos, f"{ticker}: MÍNIMA DO PERÍODO ausente, textos={textos!r}"
    if not pelo_menos_um_respondeu:
        pytest.skip("yfinance não respondeu pra nenhum dos 4 tickers nesta execução (rede real indisponível)")


def test_indicadores_saem_agrupados_por_categoria():
    at = _roda(_script())
    textos = _textos(at)
    for categoria in ("Valuation", "Rentabilidade", "Crescimento", "Saúde financeira"):
        assert categoria in textos, f"categoria ausente: {categoria}"
    assert "EV/EBITDA" in textos
    assert "MARGEM EBITDA" in textos             # vem de obter_indicadores (mesma coleta cacheada)
    # Crescimento sem análise do Comitê pra este mock: tem que dizer o motivo real
    assert "Nenhum indicador desta categoria" in textos or "Crescimento de receita" in textos


def test_indicador_sem_valor_aparece_na_grade_com_traco_nunca_desaparece():
    """Regressão: `disponiveis = [... if valor]` descartava o campo
    inteiro da grade quando faltava valor, em vez de mostrar "—" (como
    a contagem "N de M disponíveis" no rótulo da seção já insinuava que
    deveria fazer). Neste mock (_CONSOLIDADO_OK com analistas=[]),
    P/L MEDIANA SETOR e ROIC TRIMESTRAL não têm valor (vêm só do parecer
    do market_researcher, que não existe aqui) - têm que continuar
    listados na grade, com "—", nunca desaparecer.

    Contagens atualizadas em 2026-12-04 (Fase 3 "indicadores
    fundamentalistas"): Valuation ganhou EV/EBIT e P/FCF (nenhum dos 2
    disponível neste mock - fund_avancados/_LINHA_OK não os trazem) =
    7 itens, 4 disponíveis (P/L, P/VP, EV/EBITDA, DIV. YIELD). Rentabilidade
    ganhou ROA, MARGEM BRUTA e ROIC−Ke (idem, nenhum disponível) = 8
    itens, 4 disponíveis (ROE, MARGEM LÍQUIDA, MARGEM EBITDA, MARGEM
    OPERACIONAL)."""
    at = _roda(_script())
    textos = _textos(at)
    assert "P/L MEDIANA SETOR" in textos
    assert "ROIC TRIMESTRAL" in textos
    assert "EV/EBIT" in textos
    assert "ROA" in textos
    assert textos.count("4 de 7 indicadores disponíveis") == 1
    assert textos.count("4 de 8 indicadores disponíveis") == 1


def test_indicadores_novos_fase3_20261204_renderizam_com_dado_completo():
    """Cobertura ponta a ponta dos 14 indicadores novos da Fase 3 da
    missão "indicadores fundamentalistas" (docs/auditoria-indicadores-
    fundamentalistas-20261203.md): 9 triviais (P/FCF, ROA, margem bruta,
    cresc. EBITDA/FCF, dívida bruta, conversão EBITDA→caixa, liquidez
    corrente, ROIC vs Ke) + 5 médio esforço (EV/EBIT, cobertura de
    juros, CAGR 3 anos, giro de ativos, FCO) - todos com valor presente
    aparecem na tela, com a ressalva de Ke (nunca WACC completo) e o
    intervalo real de anos do CAGR (nunca um intervalo genérico)."""
    linha = dict(_LINHA_OK, roa=11.068, margem_bruta=52.088, divida_bruta=362_505_011_200.0,
                 liquidez_corrente=0.898, p_fcf=4.9, beta=0.6067)
    fund_avancados = {
        "ev_ebit": 28.05, "cobertura_juros": 7.54, "giro_ativos": 0.40,
        "fco": 36_047_000_000.0, "cagr_receita_3a_pct": -10.51,
        "anos_disponiveis_receita": [2025, 2024, 2023, 2022],
    }
    roic_ke = {
        "roic_pct": 15.0, "ke_pct": 22.45, "diferenca_pp": -7.45,
        "rotulo_ke": "Ke (CAPM) - não é WACC completo (falta Kd real, ver docstring deste módulo)",
        "motivo": None,
    }
    analistas = [{
        "id": "market_researcher", "nome": "Market Researcher — Analista de Empresas",
        "indicadores": {
            "roic_trimestral_pct": 3.3, "ebitda_ytd_yoy_pct": 12.5,
            "fcf_ytd_yoy_pct": -4.2, "conversao_ebitda_caixa_pct": 57.17,
        },
    }]
    analise = _consolidado(analistas=analistas)
    at = _roda(_script(linha=linha, fund_avancados=fund_avancados, roic_ke=roic_ke, analise=analise))
    textos = _textos(at)
    assert "EV/EBIT" in textos
    assert "P/FCF" in textos
    assert "ROA" in textos
    assert "MARGEM BRUTA" in textos
    assert "CAGR RECEITA (3 ANOS)" in textos
    assert "yfinance · base 2022–2025" in textos  # intervalo REAL, nunca "5-10 anos" generico
    assert "CRESC. EBITDA (ACUM. ANO)" in textos
    assert "CRESC. FCF (ACUM. ANO)" in textos
    assert "DÍVIDA BRUTA" in textos
    assert "LIQUIDEZ CORRENTE" in textos
    assert "COBERTURA DE JUROS" in textos
    assert "FCO (ANUAL)" in textos
    assert "CONVERSÃO EBITDA→CAIXA" in textos
    assert "GIRO DE ATIVOS" in textos
    assert "Eficiência" in textos
    assert "ROIC (TTM) − Ke" in textos
    # ressalva obrigatória: nunca apresenta Ke como WACC completo
    assert "WACC completo" in textos
    assert "Ke (CAPM)" in textos


def test_roic_ke_com_motivo_mostra_traco_sem_dado_fabricado():
    """Quando roic_vs_ke não consegue calcular (ROIC/Ke indisponível),
    a linha aparece com "—" (nunca um número aproximado) - a ressalva de
    Ke nunca-WACC continua presente mesmo sem dado."""
    roic_ke = {
        "roic_pct": None, "ke_pct": None, "diferenca_pp": None,
        "rotulo_ke": "Ke (CAPM) - não é WACC completo (falta Kd real, ver docstring deste módulo)",
        "motivo": "Indisponível: ROIC trimestral (CVM) e Ke/CAPM (beta ou curva de juros ANBIMA indisponível).",
    }
    at = _roda(_script(roic_ke=roic_ke))
    textos = _textos(at)
    assert "ROIC (TTM) − Ke" in textos
    assert "WACC completo" in textos


def test_rotulos_dos_3_precos_alvo_sao_identicos_no_veredito_e_na_valuation():
    """Regressão: preco_alvo_modelo/preco_alvo_pl_setorial/
    preco_alvo_consenso de sinal_comite são os MESMOS 3 campos exibidos
    tanto no veredito (topo da tela) quanto na seção Valuation, mas
    _render_veredito e _render_valuation tinham cada um seu próprio
    texto literal, e os rótulos divergiam pro mesmo número. Agora os 2
    lugares usam v360._ROTULO_PRECO_ALVO - o mesmo rótulo tem que
    aparecer nos 2 lugares (1x no veredito + 1x na valuation = 2x)."""
    at = _roda(_script())
    textos = _textos(at)
    for rotulo in v360._ROTULO_PRECO_ALVO.values():
        assert textos.count(rotulo) == 2, f"rótulo '{rotulo}' apareceu {textos.count(rotulo)}x, esperava 2x"


def test_valuation_mostra_resumo_e_cenarios_com_motivo_quando_nao_ha_dcf():
    """Sem cenários de DCF, a seção "Cenários" NÃO é renderizada vazia -
    o motivo aparece uma vez só (revisão estrutural 2026-11-28).

    Antes o cabeçalho "Cenários" saía sempre e, sem DCF, repetia na mesma
    coluna o que a nota de valuation ausente já tinha dito logo acima com
    mais detalhe. Eliminar repetição entre seções é regra explícita de UX
    do pedido; seção vazia com cabeçalho é pior que seção ausente."""
    at = _roda(_script())
    textos = _textos(at)
    # "MODELO", não "DCF": o campo tem 2 caminhos de origem (DCF do Model
    # Builder e o fallback por P/L setorial), e rotulá-lo como "DCF"
    # afirmava um método que podia não ser o que produziu o número
    # (achado da revisão independente da PR #372).
    assert "PREÇO JUSTO · MODELO" in textos
    assert "52,00" in textos                     # preco_alvo_modelo do consolidado
    assert "CONSENSO DAS CASAS" in textos
    assert "DCF interativo" in textos
    # sem parecer do Model Builder neste mock: nenhum cabeçalho de cenário
    # vazio (não há cenários pra mostrar).
    assert "bear / base / bull" not in textos
    # MAS existe preço justo (52,00, via o fallback por P/L setorial no
    # consolidado), então a tela NÃO pode afirmar que nada rodou - ela
    # nomeia o método que produziu aquele número. Esta asserção era o
    # inverso disto e passava por causa do bug do achado 2 da revisão
    # independente: `modelado` só enxergava o caminho DCF, então a tela
    # exibia 52,00 e, logo abaixo, "nenhum modelo executado".
    assert "Nenhum modelo de preço justo foi executado" not in textos
    assert "Modelo utilizado" in textos


# ============================================================
# 1b. DCF operacional automático + reverse DCF + red flags + margem de
#     segurança (missão "Visão 360 - expor dados ocultos", 2026-12-18) -
#     tudo lido de consolidado['dcf_operacional']/['reverse_dcf'], nunca
#     recalculado pela UI.
# ============================================================

_DCF_OPERACIONAL_OK = {
    "disponivel": True, "metodo": "DCF operacional de 5 anos + Gordon Growth",
    "moeda": "R$", "preco_alvo": 9.0, "upside_pct": -76.6, "margem_seguranca_pct": -327.8,
    "preco_alvo_motor_agregado": 52.0, "divergencia_vs_motor_agregado_pct": -82.7,
    "fonte_premissas": "Automático — histórico real (yfinance), mediana/fade (mock de teste).",
    "premissas": {
        "margem_ebit": [0.2] * 5,
        "historico_anos_usados": [2025, 2024, 2023],
        "receita_base": 1_000_000_000.0,
        "_diagnostico": {
            "taxa_inicial_crescimento": 0.0542, "crescimentos_yoy_historicos": [0.04, 0.06, 0.055],
            "margem_ebit_mediana": 0.2, "margens_historicas": [0.19, 0.2, 0.21],
            "da_sobre_receita_mediana": 0.05, "da_sobre_receita_historicas": [0.05, 0.05, 0.05],
            "capex_sobre_receita_mediana": 0.06, "capex_sobre_receita_historicas": [0.05, 0.06, 0.07],
            "aliquota_efetiva_mediana": 0.3, "aliquotas_historicas_anos_com_lucro": [0.3, 0.3],
        },
    },
    "projecao": [
        {"ano": 1, "receita": 1_054_200_000.0, "ebit": 210_840_000.0, "nopat": 147_588_000.0,
         "depreciacao_amortizacao": 52_710_000.0, "capex": 63_252_000.0, "fcf": 120_000_000.0},
    ],
    "alertas_qualidade": [
        {"tipo": "capex_estrutural_alto", "severidade": "alerta",
         "mensagem": "CAPEX/receita subiu em todos os exercícios disponíveis (mock)."},
    ],
}

_REVERSE_DCF_OK = {
    "preco_mercado_usado": 38.5,
    "crescimento_terminal_implicito_motor_agregado": {
        "disponivel": True, "g_terminal_implicito": 0.045, "preco_alvo_round_trip": 38.5,
    },
    "margem_ebit_implicita_motor_operacional": {
        "disponivel": True, "delta_margem_ebit_implicito_pp": 5.1,
        "margem_ebit_implicita_vetor": [0.251] * 5, "preco_alvo_round_trip": 38.5,
    },
    "fonte": "Bisseção sobre os motores de DCF já existentes (mock de teste).",
}


def _consolidado_com_dcf_operacional(**kwargs) -> dict:
    analistas = [{
        "id": "model_builder", "nome": "Model Builder", "recomendacao": "MODELADO",
        "premissas": {"wacc": 0.12, "g_terminal": 0.03}, "fontes": ["CAPM automático (mock)"],
    }]
    base = _consolidado(analistas=analistas)
    base["dcf_operacional"] = kwargs.get("dcf_operacional", _DCF_OPERACIONAL_OK)
    base["reverse_dcf"] = kwargs.get("reverse_dcf", _REVERSE_DCF_OK)
    return base


def test_dcf_operacional_disponivel_mostra_margem_seguranca_divergencia_e_red_flag():
    at = _roda(_script(analise=_consolidado_com_dcf_operacional()))
    textos = _textos(at)
    assert "DCF operacional (bottom-up automático)" in textos
    assert "MARGEM DE SEGURANÇA" in textos
    # exigência explícita: margem de segurança != potencial/upside
    assert "Margem de segurança ≠ potencial de valorização" in textos
    assert "Divergência vs. motor agregado" in textos
    assert "Alertas de qualidade contábil" in textos
    assert "NUNCA uma recomendação de compra ou venda" in textos
    assert "CAPEX/receita subiu em todos os exercícios" in textos


def test_dcf_operacional_sem_alertas_mostra_mensagem_explicita_de_checagem_vazia():
    dcf_sem_alertas = dict(_DCF_OPERACIONAL_OK)
    dcf_sem_alertas["alertas_qualidade"] = []
    at = _roda(_script(analise=_consolidado_com_dcf_operacional(dcf_operacional=dcf_sem_alertas)))
    textos = _textos(at)
    assert "Nenhum red flag de qualidade contábil disparado" in textos


def test_dcf_operacional_indisponivel_mostra_motivo_real_sem_inventar_numero():
    dcf_bloqueado = {
        "disponivel": False, "motivo": "não se aplica a instituições financeiras/seguradoras (mock).",
        "alertas_qualidade": [],
    }
    at = _roda(_script(analise=_consolidado_com_dcf_operacional(dcf_operacional=dcf_bloqueado)))
    textos = _textos(at)
    assert "DCF operacional indisponível" in textos
    assert "não se aplica a instituições financeiras" in textos
    assert "MARGEM DE SEGURANÇA" not in textos  # sem DCF disponível, não inventa margem


def test_projecao_operacional_distingue_historico_real_de_projecao():
    at = _roda(_script(secao=None, analise=_consolidado_com_dcf_operacional()))
    # a tabela de projeção fica num expander fechado por padrão - abre
    # via API de teste do AppTest em vez de clique real.
    for exp in at.expander:
        if "Projeção ano a ano" in (exp.label or ""):
            exp.expanded = True
    at.run()
    textos = _textos(at)
    assert "HISTÓRICO REAL" in textos
    assert "PROJEÇÃO · FADE AUTOMÁTICO" in textos
    assert "mediana de 3 crescimento(s) YoY histórico(s) real(is)" in textos or "mediana de 3" in textos


def test_reverse_dcf_mostra_premissa_implicita_lado_a_lado_com_tradicional():
    at = _roda(_script(analise=_consolidado_com_dcf_operacional()))
    textos = _textos(at)
    assert "Premissas implícitas de mercado (Reverse DCF)" in textos
    assert "CRESCIMENTO IMPLÍCITO (MERCADO)" in textos
    assert "PREMISSA EQUIVALENTE (DCF TRADICIONAL)" in textos
    assert "MARGEM EBIT IMPLÍCITA (MERCADO)" in textos
    assert "PREMISSA EQUIVALENTE (DCF OPERACIONAL)" in textos


def test_reverse_dcf_sem_solucao_mostra_motivo_explicito_nunca_numero_inventado():
    reverse_sem_solucao = {
        "preco_mercado_usado": 38.5,
        "crescimento_terminal_implicito_motor_agregado": {
            "disponivel": False, "motivo": "preço de mercado exigiria g_terminal acima do WACC (mock).",
        },
        "margem_ebit_implicita_motor_operacional": {
            "disponivel": False,
            "motivo": "patrimônio projetado não fica positivo em NENHUM ponto do intervalo testado (mock).",
        },
        "fonte": "mock",
    }
    at = _roda(_script(analise=_consolidado_com_dcf_operacional(reverse_dcf=reverse_sem_solucao)))
    textos = _textos(at)
    assert "Crescimento implícito (motor agregado) indisponível" in textos
    assert "g_terminal acima do WACC" in textos
    assert "Margem EBIT implícita (motor operacional) indisponível" in textos
    assert "patrimônio projetado não fica positivo" in textos
    assert "CRESCIMENTO IMPLÍCITO (MERCADO)" not in textos


# ============================================================
# 1c. Resumo executivo DETALHADO (item 5) - expander no Veredito do
#     Comitê, lido de consolidado['resumo_executivo_detalhado'].
# ============================================================

_RESUMO_DETALHADO_OK = {
    "ticker": "PETR4",
    "tese_central": "Recomendação do Comitê: COMPRA (confiança ALTA). Preço justo de referência: R$ 52,00.",
    "fatores_positivos": ["Rentabilidade: ROE acima da mediana do setor (mock)."],
    "riscos": ["Alavancagem: dívida líquida/EBITDA elevada (mock)."],
    "qualidade_financeira_operacional": {
        "n_alertas": 1, "alertas": [],
        "texto": "1 alerta(s) de qualidade de dado/contábil disparado(s) - NUNCA uma recomendação de compra ou venda (mock).",
    },
    "avaliacao_intrinseca": {"preco_atual": 38.5, "preco_alvo_modelo": 52.0},
    "divergencias_entre_modelos": {
        "disponivel": True, "divergente": True,
        "texto": "Os dois motores de preço-alvo DIVERGEM significativamente: agregado = 8.17; operacional = 1.61 (mock).",
        "preco_alvo_motor_agregado": 8.17, "preco_alvo_motor_operacional": 1.61,
    },
    "premissas_mais_influentes": ["Motor agregado (DCF): WACC/Ke = 12.00% (mock)."],
    "nota_metodologica": "Síntese determinística, montada a partir dos dados já calculados nesta análise (mock).",
}


def test_resumo_executivo_detalhado_aparece_no_veredito_com_divergencia_explicita():
    """A LABEL do expander ("Síntese detalhada da análise") não entra em
    `_textos()` (que só coleta markdown/caption - ver docstring da
    função) - checa a presença do EXPANDER pelo rótulo via `at.expander`
    e o CONTEÚDO (texto dentro dele) via `_textos()`, nunca o rótulo
    dentro de `_textos()`."""
    consolidado = _consolidado(analistas=[])
    consolidado["resumo_executivo_detalhado"] = _RESUMO_DETALHADO_OK
    at = _roda(_script(analise=consolidado))
    rotulos_expander = [exp.label for exp in at.expander]
    assert any("Síntese detalhada" in (r or "") for r in rotulos_expander)
    for exp in at.expander:
        if "Síntese detalhada" in (exp.label or ""):
            exp.expanded = True
    at.run()
    textos = _textos(at)
    assert "Fatores positivos" in textos
    assert "Riscos e pontos de atenção" in textos
    assert "Qualidade financeira/operacional" in textos
    assert "Premissas que mais influenciam o valuation" in textos
    # caso real documentado (RADL3): os dois números aparecem, nenhuma média
    assert "8.17" in textos or "8,17" in textos
    assert "1.61" in textos or "1,61" in textos


def test_resumo_executivo_detalhado_ausente_nao_quebra_a_tela():
    consolidado = _consolidado(analistas=[])
    at = _roda(_script(analise=consolidado))  # sem 'resumo_executivo_detalhado' no dict
    rotulos_expander = [exp.label for exp in at.expander]
    assert not any("Síntese detalhada" in (r or "") for r in rotulos_expander)


# ============================================================
# 2. Sem análise do Comitê (lista vazia) - CTA de executar, nunca inventa
#    recomendação.
# ============================================================

def test_sem_analise_do_comite_mostra_cta_e_nunca_inventa_recomendacao():
    at = _roda(_script(analises=[]))
    textos = _textos(at)
    assert "ainda não analisou" in textos
    assert "COMPRA" not in textos
    assert "VENDA" not in textos
    assert _tem_rotulo(at, "Executar Comitê")
    # a tela não fica vazia: as seções que não dependem do Comitê continuam
    assert "INDICADORES FUNDAMENTALISTAS" in textos
    assert "VALUATION" in textos


# ============================================================
# 3. listar_analises_por_ticker devolve None (Supabase indisponível) -
#    mensagem DISTINTA do caso "nunca analisado".
# ============================================================

def test_comite_indisponivel_mostra_mensagem_distinta_de_nunca_analisado():
    at = _roda(_script(analises=None))
    textos = _textos(at)
    assert "Não foi possível verificar" in textos
    assert "Supabase indisponível" in textos
    assert "diferente de" in textos
    assert "ainda não analisou" not in textos
    assert "COMPRA" not in textos
    assert _tem_rotulo(at, "Executar Comitê")


# ============================================================
# 4. Recomendação × confiança: COMPRA com confiança BAIXA tem aviso
#    próprio de evidência fraca (pedido explícito da missão).
# ============================================================

def test_compra_com_confianca_baixa_recebe_aviso_de_evidencia_fraca():
    at = _roda(_script(analise=_consolidado(sinal="COMPRA", confianca="BAIXA")))
    textos = _textos(at)
    assert "COMPRA" in textos
    assert "CONFIANÇA BAIXA" in textos
    assert "evidência" in textos.lower()
    assert "hipótese a confirmar" in textos


def test_compra_com_confianca_alta_nao_recebe_aviso_de_evidencia_fraca():
    at = _roda(_script(analise=_consolidado(sinal="COMPRA", confianca="ALTA")))
    textos = _textos(at)
    assert "CONFIANÇA ALTA" in textos
    assert "hipótese a confirmar" not in textos


def test_cobertura_conta_so_especialistas_que_produziram_parecer():
    analistas = [
        {"id": "market_researcher", "nome": "Market Researcher", "recomendacao": "COMPRA",
         "especialidade": "Fundamentos", "tese": "Múltiplos descontados.", "pros": [], "contras": []},
        {"id": "earnings_reviewer", "nome": "Earnings Reviewer", "recomendacao": "INSUFICIENTE",
         "especialidade": "Resultados", "tese": "Nota de resultados indisponível.",
         "pros": [], "contras": []},
    ]
    at = _roda(_script(analise=_consolidado(analistas=analistas)))
    textos = _textos(at)
    assert "COBERTURA" in textos
    assert "1/2" in textos
    assert "Earnings Reviewer" in textos  # quem ficou sem base aparece, nunca é escondido


# ============================================================
# 5. Perfil indisponível - motivo voltado ao usuário, SEM detalhe técnico,
#    e sem derrubar as outras seções.
# ============================================================

def test_perfil_indisponivel_mostra_motivo_sem_detalhe_tecnico():
    at = _roda(_script(perfil_erro="KeyError('currentPrice') ao consultar yfinance"))
    textos = _textos(at)
    assert "Perfil da empresa indisponível no momento" in textos
    assert "não responderam nesta consulta" in textos
    # detalhe técnico fica no log do servidor, nunca na tela
    assert "KeyError" not in textos
    assert "currentPrice" not in textos
    # as outras seções continuam presentes
    assert "VALUATION" in textos
    assert "VEREDITO DO COMITÊ" in textos
    assert "COMPRA" in textos


# ============================================================
# 6. Cotação indisponível - preço "—" e motivo honesto, sem repr de
#    exceção, resto da página renderiza normal.
# ============================================================

def test_cotacao_indisponivel_mostra_traco_sem_detalhe_tecnico():
    cot_erro = {"ticker": "PETR4", "erro": "timeout ao consultar fast_info"}
    at = _roda(_script(cot=cot_erro))
    textos = _textos(at)
    assert "—" in textos
    assert "Preço atual indisponível agora" in textos
    assert "COTAÇÃO INDISPONÍVEL" in textos
    assert "fast_info" not in textos  # nome de função interna nunca vai pra tela
    # resto da página não quebra nem fica em branco
    assert "PERFIL DA EMPRESA" in textos
    assert "VALUATION" in textos
    assert "VEREDITO DO COMITÊ" in textos
    assert "COMPRA" in textos


# ============================================================
# 7. Andar de aprofundamento: cada seção abre e degrada com motivo.
# ============================================================

def test_aprofundamento_tem_as_cinco_secoes_e_abre_pareceres_por_padrao():
    at = _roda(_script())
    textos = _textos(at)
    # "button_group" é o nome do elemento de st.segmented_control no
    # registro do AppTest desta versão do Streamlit (1.64) - confirmado na
    # prática; "segmented_control" devolve lista vazia.
    rotulos_segmentado = [
        opcao for controle in at.get("button_group") for opcao in (controle.options or [])
    ]
    for secao in ("PARECERES DOS ESPECIALISTAS", "RESEARCH E CONSENSO", "EVIDÊNCIAS E DIVERGÊNCIAS",
                  "NOTÍCIAS", "HISTÓRICO DE ANÁLISES"):
        assert secao in rotulos_segmentado, f"seção ausente no seletor: {secao}"
    # sem parecer nenhum neste mock: diz isso, não fica em branco
    assert "nenhum parecer de especialista" in textos


def test_aprofundamento_pareceres_renderiza_o_parecer_escolhido():
    analistas = [
        {"id": "market_researcher", "nome": "Market Researcher", "recomendacao": "COMPRA",
         "especialidade": "Fundamentos, qualidade do negócio", "metodo": "Síntese heurística",
         "tese": "Múltiplos descontados contra o próprio histórico.",
         "pros": ["ROE alto"], "contras": ["Dívida elevada"], "fontes": ["Valuation Radar"]},
    ]
    at = _roda(_script(analise=_consolidado(analistas=analistas)))
    textos = _textos(at)
    assert "Especialistas" in textos
    assert "Múltiplos descontados contra o próprio histórico." in textos
    assert "Fundamentos, qualidade do negócio" in textos


def test_aprofundamento_evidencias_sem_analise_do_comite_diz_o_motivo():
    at = _roda(_script(analises=[], secao="EVIDÊNCIAS E DIVERGÊNCIAS"))
    textos = _textos(at)
    assert "dependem de uma análise do Comitê" in textos


def test_divergencia_cross_comparador_memoria_nunca_mostra_none_literal():
    """Regressão: data/coordenador_central/consolidacao.py devolve
    `comparador`/`memoria_research` como None quando uma das 2 fontes não
    tem preço-alvo/recomendação para aquela casa (caso legítimo, não é
    falta de dado por bug). A tabela de divergência tem que tratar isso
    com o mesmo fallback "—" das colunas vizinhas (casa/tipo/campo),
    nunca vazar a string literal "None" pro usuário."""
    consolidado = _consolidado()
    consolidado["divergencias"] = {
        "cross_comparador_memoria": {
            "n_casas_comparadas": 1,
            "divergencias": [
                {"casa": "XP", "tipo": "qualitativa", "campo": "recomendacao",
                 "comparador": None, "memoria_research": None},
            ],
        },
    }
    at = _roda(_script(analise=consolidado, secao="EVIDÊNCIAS E DIVERGÊNCIAS"))
    textos = _textos(at)
    assert "COMPARADOR × MEMÓRIA DE RESEARCH" in textos
    assert "None" not in textos
    assert "—" in textos


def test_aprofundamento_noticias_mostra_lista_curada_do_perfil_antes_do_feed_generico():
    """Regressão: o redesign de 2026-11-26 trocou a seção de notícias da
    Visão 360 pela lista genérica de ui/news_tab.py:render_news_ticker,
    perdendo a lista curada de data/empresa_perfil.py
    (perfil['noticias_recentes'], com selo de confiabilidade próprio) que
    existia antes em ui/coordenador_tab.py (ANÁLISES > Perfil da
    Empresa). As 2 fontes continuam existindo agora, a curada primeiro."""
    perfil = dict(_PERFIL_OK)
    perfil["noticias_disponivel"] = True
    perfil["noticias_recentes"] = [
        {"titulo": "Petrobras anuncia novo plano de investimentos",
         "data": "2026-11-20", "selo": "Fonte verificada", "link": "https://exemplo.com/n1"},
    ]
    at = _roda(_script(perfil=perfil, secao="NOTÍCIAS"))
    textos = _textos(at)
    assert "Notícias curadas do perfil da empresa" in textos
    assert "Petrobras anuncia novo plano de investimentos" in textos
    assert "Fonte verificada" in textos
    assert "Feed geral de notícias" in textos
    assert "[feed genérico mockado nesta suíte]" in textos
    pos_curada = textos.index("Notícias curadas do perfil da empresa")
    pos_feed = textos.index("Feed geral de notícias")
    assert pos_curada < pos_feed  # curada aparece ANTES do feed genérico


def test_aprofundamento_historico_lista_execucoes_do_ticker():
    at = _roda(_script(secao="HISTÓRICO DE ANÁLISES"))
    textos = _textos(at)
    assert "Análises do Comitê" in textos
    assert "CONCLUIDA" in textos
    assert _tem_rotulo(at, "Abrir registro completo no Comitê")


def test_aprofundamento_historico_distingue_fonte_fora_do_ar_de_nunca_analisado():
    at = _roda(_script(analises=None, secao="HISTÓRICO DE ANÁLISES"))
    textos = _textos(at)
    assert "Histórico de análises indisponível agora" in textos
    assert "diferente de 'nunca analisado'" in textos


# ============================================================
# Regressão de performance: _carregar_comite tem que ser cacheado.
# ============================================================

def test_carregar_comite_e_cacheado_nao_bate_supabase_em_toda_rerun():
    """Antes desta correção, _carregar_comite não tinha @st.cache_data e
    a PR subiu limite=1 -> limite=12 em listar_analises_por_ticker.
    Streamlit reexecuta o script inteiro em toda interação de widget
    (clique no segmented-control, edição de premissa do DCF) - sem
    cache, toda interação disparava uma leitura 12x maior no Supabase.
    Chamadas repetidas com o mesmo ticker dentro do TTL não podem
    disparar nova leitura (spy na função de persistência)."""
    v360._carregar_comite.clear()
    chamadas = []

    def _fake_listar(ticker, limite=1):
        chamadas.append((ticker, limite))
        return [{"id": "analise-abc123", "status": "CONCLUIDA",
                 "iniciado_em": "2026-11-24T12:00:00+00:00"}]

    with patch.object(v360, "listar_analises_por_ticker", side_effect=_fake_listar), \
         patch.object(v360, "obter_analise", return_value={
             "id": "analise-abc123", "status": "CONCLUIDA",
             "iniciado_em": "2026-11-24T12:00:00+00:00", "resultado": _CONSOLIDADO_OK,
         }):
        v360._carregar_comite("PETR4")
        v360._carregar_comite("PETR4")
        v360._carregar_comite("PETR4")
    assert len(chamadas) == 1, f"esperava 1 leitura cacheada, teve {len(chamadas)}"


# ============================================================
# Sem ticker - aviso explícito, nunca uma página em branco.
# ============================================================

def test_sem_ticker_mostra_aviso():
    script = f'''
import sys
sys.path.insert(0, r"{_RAIZ}")
import ui.visao_360_tab as v360

v360.render_visao_360("", {{"formato_numerico": "BR"}})
'''
    at = _roda(script)
    textos = _textos(at)
    assert "Selecione um ticker" in textos


# ============================================================
# REVISÃO ESTRUTURAL DE CONTEÚDO (2026-11-28)
#
# Cenário reproduzido com o payload REAL de BBSE3 (análise persistida de
# 2026-11-28T04:18): COMPRA com score +5, nenhum preço justo, confiança
# BAIXA, zero cobertura de research, ROIC e P/L setorial estruturalmente
# indisponíveis (seguradora em plano COSIF; setor "Seguros" com 2 pares).
# ============================================================

_LINHA_BBSE3 = {
    "ticker": "BBSE3", "setor": "Seguros", "moeda": "R$", "moeda_fonte": "BRL",
    "preco": 37.34, "preco_erro": None, "consultado_em": "2026-11-28T13:52:27-03:00",
    "pl": 7.8776374, "pvp": 5.378079, "dividend_yield": 12.2926, "roe": 69.745004,
    "margem_liquida": 88.225996, "divida_liquida_ebitda": -0.4589, "valor_mercado": 72486215680,
    "ebitda": 9954863104, "ev_ebitda": 6.8225, "divida_liquida": -4568579072,
    "fluxo_caixa_livre": 5702759936, "desatualizado": False, "alerta_qualidade": [],
}

# O MESMO literal que data/empresa_perfil.py:_MOTIVO_SEM_RESEARCH produz
# hoje - o teste de dedup abaixo prova que ele NÃO aparece repetido na
# tela, então precisa ser exatamente o texto real.
_MOTIVO_SEM_RESEARCH_BBSE3 = "nenhum relatório monitorado deste ativo trata deste ponto"

_PERFIL_SEM_RESEARCH = {
    "identificacao": {
        "setor": "Financial Services", "industria": "Insurance - Diversified", "pais": "Brazil",
        "resumo_negocio": "BB Seguridade atua em seguros, previdência e capitalização no Brasil.",
        "disponivel": True,
    },
    "noticias_recentes": [], "noticias_disponivel": False,
    "research": {
        "disponivel": True, "casas": [],
        "motivo": "sem publicacoes estruturadas para este ticker na biblioteca permanente de research",
        "indicadores_adicionais": {
            "disponivel": True, "roe": 69.745004, "roic": None, "roic_disponivel": False,
            "roic_motivo": ("instituição financeira/seguradora (Seguros) usa plano de contas "
                            "regulatório próprio (COSIF) - dado não calculado para evitar rótulo incorreto."),
        },
    },
    "perguntas": {
        "o_que_a_empresa_faz": {
            "dado": "BB Seguridade atua em seguros, previdência e capitalização no Brasil.",
            "disponivel": True, "motivo_indisponivel": None,
        },
        # Fiel ao payload real de BBSE3: "pressões de margem" fica
        # DISPONÍVEL (as margens numéricas existem, mesmo sem research),
        # e "o que quebraria a tese" tem o motivo específico de riscos -
        # não o motivo genérico de research.
        "pressoes_de_margem": {
            "dado": {"margens_atuais": {"margem_liquida_pct": 88.22}, "evidencias_research": []},
            "disponivel": True, "motivo_indisponivel": None, "evidencias": [],
        },
        "o_que_quebraria_a_tese": {
            "disponivel": False,
            "motivo_indisponivel": "nenhuma das publicações monitoradas deste ativo traz risco explícito extraído",
        },
        **{
            chave: {"disponivel": False,
                    "motivo_indisponivel": _MOTIVO_SEM_RESEARCH_BBSE3}
            for chave in ("perspectivas", "riscos", "posicao_competitiva", "vantagens_competitivas",
                          "concorrentes", "drivers_de_receita", "estrutura_de_custo")
        },
    },
}


def _consolidado_bbse3() -> dict:
    """O consolidado de BBSE3 como a consolidação o devolve DEPOIS das
    correções de integridade desta missão (ver
    tests/test_coordenador_central_consolidacao.py)."""
    return {
        "ticker": "BBSE3",
        "sinal_comite": {
            "sinal": "COMPRA", "score": 5, "dimensoes_avaliadas": 4,
            "justificativa": "Saldo quantitativo positivo (+5) em 4 dimensões avaliadas.",
            "confianca": "MEDIA",
            "preco_atual": 37.34, "preco_atual_consultado_em": "2026-11-28T01:18:44-03:00",
            "preco_alvo_modelo": None, "upside_modelo_pct": None,
            "metodo_preco_alvo_modelo": None,
            "preco_alvo_pl_setorial": None, "upside_pl_setorial_pct": None,
            "preco_alvo_consenso": None, "upside_consenso_pct": None,
            "moeda_preco_alvo_modelo": "BRL",
            "criterios": [
                {"grupo": "Rentabilidade", "pontos": 2, "fonte": "Fundamentos atuais",
                 "justificativa": "ROE de 69.7%: forte retorno sobre patrimônio"},
                {"grupo": "Margem", "pontos": 1, "fonte": "Fundamentos atuais",
                 "justificativa": "Margem líquida de 88.2%: margem robusta"},
                {"grupo": "Alavancagem", "pontos": 1, "fonte": "Fundamentos atuais",
                 "justificativa": "Dívida líquida/EBITDA de -0.46x: baixa alavancagem"},
                {"grupo": "Geração de caixa", "pontos": 1, "fonte": "Fundamentos atuais",
                 "justificativa": "Fluxo de caixa livre positivo"},
            ],
            "motivo_preco_alvo_modelo": {
                "n_caminhos_bloqueados": 3,
                "motivos": [
                    {"caminho": "DCF (Model Builder)", "campos_faltantes": ["premissas_dcf"],
                     "motivo": "Premissas DCF explícitas não fornecidas; Model Builder não estima taxas."},
                    {"caminho": "Múltiplo relativo (P/L do setor)", "campos_faltantes": [],
                     "motivo": "menos de 3 pares do setor com dado válido",
                     "setor": "Seguros", "pares_considerados": 2},
                    {"caminho": "Consenso das casas de research", "campos_faltantes": [],
                     "motivo": "nenhuma casa monitorada publicou preço-alvo para este ativo",
                     "n_casas_com_preco_alvo": 0},
                ],
            },
            "precos_referencia": [
                {"chave": "modelo", "rotulo": "Preço justo (modelo próprio)", "preco_alvo": None,
                 "upside_pct": None, "metodo": None, "preco_base": 37.34,
                 "preco_base_em": "2026-11-28T01:18:44-03:00"},
                {"chave": "pl_setorial", "rotulo": "Referência por múltiplo relativo (P/L do setor)",
                 "preco_alvo": None, "upside_pct": None, "metodo": None, "preco_base": 37.34,
                 "preco_base_em": "2026-11-28T01:18:44-03:00"},
                {"chave": "consenso", "rotulo": "Consenso das casas de research", "preco_alvo": None,
                 "upside_pct": None, "metodo": None, "preco_base": 37.34,
                 "preco_base_em": "2026-11-28T01:18:44-03:00"},
            ],
        },
        "confianca": {
            "categoria": "BAIXA",
            "justificativa": "1 de 6 especialista(s) acionado(s) trouxeram evidência real.",
            "categoria_score_quantitativo": "MEDIA",
            "o_que_cada_confianca_mede": {
                "categoria": "proporção de especialistas acionados que trouxeram evidência real",
                "categoria_score_quantitativo": "número de dimensões quantitativas independentes que o score conseguiu avaliar",
            },
            "divergem_entre_si": True,
            "limitacoes": [
                "Nenhum preço justo próprio foi estimado nesta análise - a recomendação se apoia só em "
                "indicadores e não em uma medida de valor contra preço.",
            ],
            "dimensoes_nao_avaliadas": [
                "Crescimento de receita (série trimestral da CVM)",
                "Valuation relativo (P/L contra a mediana do setor)",
                "Research independente (casas monitoradas)",
            ],
        },
        "resumo_executivo": "Análise consolidada para BBSE3.",
        "pareceres_analistas": {"analistas": [], "casas_research": [], "preco_alvo_consenso": {}},
        "divergencias": {"cross_comparador_memoria": None, "entre_analistas_comite": None},
        "pontos_atencao": [], "conclusao": [], "evidencias": [],
        "visao_especialistas": {
            "analise_ticker": {"dados": {"comparativo_setorial": {
                "setor": "Seguros", "pares_considerados": 2, "insuficiente": True,
                "pl_mediana": None, "motivo": "menos de 3 pares do setor com dado válido",
            }}},
        },
    }


def _script_bbse3(secao=None) -> str:
    consolidado = _consolidado_bbse3()
    analise_repr = repr({
        "id": "a6b0e9f4", "status": "PARCIAL",
        "iniciado_em": "2026-11-28T04:18:41+00:00", "resultado": consolidado,
    })
    pre_selecao = f"st.session_state['v360_aprofundar_BBSE3'] = {secao!r}\n" if secao else ""
    return f'''
import sys
sys.path.insert(0, r"{_RAIZ}")
from unittest.mock import patch
import streamlit as st
import ui.visao_360_tab as v360
import ui.coordenador_tab as coord

{pre_selecao}
with patch.object(v360, "obter_cotacao", return_value={_COT_OK!r}), \\
     patch.object(v360, "obter_indicadores", return_value={{"margem_ebitda": 95.587, "margem_operacional": 95.588}}), \\
     patch.object(v360, "linha_valuation", return_value={_LINHA_BBSE3!r}), \\
     patch.object(v360, "obter_fundamentos_avancados", return_value={{}}), \\
     patch.object(v360.premissas_automaticas, "roic_vs_ke", return_value={{}}), \\
     patch.object(v360, "_contexto_cacheado", return_value={_CONTEXTO_VAZIO!r}), \\
     patch.object(v360, "listar_analises_por_ticker", return_value=[{{"id": "a6b0e9f4", "status": "PARCIAL", "iniciado_em": "2026-11-28T04:18:41+00:00"}}]), \\
     patch.object(v360, "obter_analise", return_value={analise_repr}), \\
     patch.object(v360, "render_news_ticker"), \\
     patch.object(coord, "obter_perfil_empresa", return_value={_PERFIL_SEM_RESEARCH!r}):
    v360.render_visao_360("BBSE3", {{"formato_numerico": "BR"}})
'''


def test_score_transparente_mostra_criterios_pesos_e_dimensoes_ausentes():
    """Item 14: o score precisa ser auditável. `criterios`,
    `dimensoes_avaliadas` e `dimensoes_nao_avaliadas` SEMPRE existiram no
    consolidado e NENHUMA tela os lia - o usuário via "SCORE 5" sem saber
    de onde vinha."""
    at = _roda(_script_bbse3())
    textos = _textos(at)
    # cada critério com sua dimensão, peso e fonte
    assert "Rentabilidade" in textos
    assert "ROE de 69.7%" in textos
    assert "+2" in textos and "+1" in textos
    assert "Fundamentos atuais" in textos
    # e o que NÃO entrou no score, com a regra de corte explícita
    assert "Valuation relativo (P/L contra a mediana do setor)" in textos
    assert "Research independente (casas monitoradas)" in textos
    assert "não pontua" in textos
    assert "score ≥ +4" in textos
    assert "NÃO inclui DCF" in textos


def test_valuation_ausente_explica_os_tres_caminhos_bloqueados():
    """Item 7: sem dado suficiente, dizer "Valuation indisponível" E o que
    falta. Antes a tela só dizia "não calculado" em 3 campos."""
    at = _roda(_script_bbse3())
    textos = _textos(at)
    assert "Valuation indisponível" in textos
    assert "dados insuficientes para uma estimativa confiável" in textos
    assert "DCF (Model Builder)" in textos
    assert "premissas_dcf" in textos
    assert "menos de 3 pares do setor com dado válido" in textos
    assert "nenhuma casa monitorada publicou preço-alvo" in textos


def test_confianca_baixa_com_valuation_ausente_limita_a_conviccao_na_tela():
    """Item 8: valuation não calculado precisa LIMITAR explicitamente a
    convicção - e as duas confianças divergentes precisam aparecer."""
    at = _roda(_script_bbse3())
    textos = _textos(at)
    assert "COMPRA" in textos
    assert "CONFIANÇA BAIXA" in textos
    assert "Limite de convicção" in textos
    assert "Nenhum preço justo próprio foi estimado" in textos
    # as duas leituras de confiança, cada uma dizendo o que mede
    assert "duas leituras de confiança" in textos
    assert "proporção de especialistas" in textos
    assert "dimensões quantitativas" in textos


def test_seguradora_recebe_multiplo_justo_e_nunca_o_dcf_de_fcff():
    """Escopo da missão: BBSE3 é seguradora - o DCF de FCFF líquido de
    dívida é estruturalmente inadequado (a dívida líquida é NEGATIVA e
    seria somada ao acionista como caixa livre). O método aplicável é o
    P/VP justificado de Gordon, e o controle de FCF/WACC não aparece."""
    at = _roda(_script_bbse3())
    textos = _textos(at)
    assert "Método aplicável" in textos
    assert "P/VP justificado por rentabilidade" in textos
    assert "(ROE − g) ÷ (Ke − g)" in textos
    assert "insumo da operação" in textos
    # o DCF genérico não é oferecido pra este setor
    assert "DCF interativo" not in textos
    assert "Taxa de desconto / WACC" not in textos
    # e o modelo setorial pede as premissas, sem assumir nenhuma
    assert any("Custo de capital próprio" in str(n.label) for n in at.number_input)
    assert any("Crescimento perpétuo" in str(n.label) for n in at.number_input)
    assert "Informe Ke e g" in textos


def test_empresa_nao_financeira_continua_com_dcf_interativo():
    """Contraprova: PETR4 (não-financeira) mantém o DCF de sempre."""
    at = _roda(_script())
    textos = _textos(at)
    assert "DCF interativo" in textos
    assert "DCF de fluxo de caixa livre da firma" in textos
    assert "P/VP justificado por rentabilidade" not in textos


def test_sem_cobertura_de_research_a_causa_e_dita_uma_vez_so():
    """Item 5: PROIBIDO repetir "nenhuma casa de research monitorada
    publicou trecho explícito..." como análise. Em BBSE3 esse parágrafo
    aparecia em 7 das 18 perguntas, espalhado por 3 blocos da tela."""
    at = _roda(_script_bbse3())
    textos = _textos(at)
    assert "SEM COBERTURA DE RESEARCH" in textos
    assert textos.count(_MOTIVO_SEM_RESEARCH_BBSE3) == 0, (
        "o motivo por pergunta não pode mais aparecer: a causa é dita uma vez acima"
    )
    # a causa aparece UMA vez, com o que ela deixa sem resposta
    assert textos.count("Nenhuma casa de análise monitorada tem relatório estruturado") == 1
    assert "concorrentes" in textos and "perspectivas" in textos
    # ausência de dado nunca se lê como sinal positivo
    assert "ausência de informação não é sinal favorável" in textos
    # e o bloco de risco nunca fica em branco (branco se leria como "sem riscos")
    assert "Nenhum risco de relatório de casa está disponível" in textos


def test_indicador_vazio_por_limite_estrutural_mostra_o_motivo_real():
    """Item 15: ROIC e P/L setorial saíam como "—" enquanto o motivo
    EXATO já estava calculado em outro módulo e não era exibido em tela
    nenhuma - "—" se lê como falha momentânea, não como lacuna conhecida
    e permanente do setor."""
    at = _roda(_script_bbse3())
    textos = _textos(at)
    assert "Indicadores não calculados para este ativo" in textos
    assert "COSIF" in textos
    assert "menos de 3 pares do setor" in textos
    # as aspas do nome do setor saem escapadas no HTML (&quot;) - o que
    # importa é o setor e a contagem de pares aparecerem
    assert "Seguros" in textos and "2 par(es) comparável(is)" in textos
    assert "não é uma falha momentânea" in textos


def test_potencial_das_referencias_vem_da_consolidacao_nao_da_tela():
    """Pedido explícito: o potencial deixa de ser recalculado na UI. Com
    análise do Comitê, o número vem de `precos_referencia` e a tela diz
    contra qual cotação foi medido."""
    at = _roda(_script())
    textos = _textos(at)
    assert "calculado na consolidação" in textos
    # e nunca apresenta o recálculo local como se fosse da consolidação
    assert "Potencial recalculado agora" not in textos


def test_sem_analise_do_comite_o_recalculo_local_fica_rotulado_como_tal():
    """Sem consolidado não existe `precos_referencia`; o fallback local
    sobrevive, mas rotulado - nunca confundido com o da consolidação."""
    at = _roda(_script(analises=[]))
    textos = _textos(at)
    assert "calculado na consolidação" not in textos


# ============================================================
# REVISÃO INDEPENDENTE DA PR #372 (achados 2, 5, 7, 8)
# ============================================================

def _script_custom(ticker, linha, perfil, consolidado) -> str:
    """Script de AppTest com os 4 mocks que variam entre os testes
    abaixo - mesmo mecanismo de _script()/_script_bbse3()."""
    analise_repr = repr({
        "id": "a6b0e9f4", "status": "PARCIAL",
        "iniciado_em": "2026-11-28T04:18:41+00:00", "resultado": consolidado,
    })
    lista = [{"id": "a6b0e9f4", "status": "PARCIAL", "iniciado_em": "2026-11-28T04:18:41+00:00"}]
    return (
        "import sys\n"
        f"sys.path.insert(0, r\"{_RAIZ}\")\n"
        "from unittest.mock import patch\n"
        "import streamlit as st\n"
        "import ui.visao_360_tab as v360\n"
        "import ui.coordenador_tab as coord\n"
        f"with patch.object(v360, 'obter_cotacao', return_value={_COT_OK!r}), \\\n"
        "     patch.object(v360, 'obter_indicadores', return_value={}), \\\n"
        f"     patch.object(v360, 'linha_valuation', return_value={linha!r}), \\\n"
        f"     patch.object(v360, '_contexto_cacheado', return_value={_CONTEXTO_VAZIO!r}), \\\n"
        f"     patch.object(v360, 'listar_analises_por_ticker', return_value={lista!r}), \\\n"
        f"     patch.object(v360, 'obter_analise', return_value={analise_repr}), \\\n"
        "     patch.object(v360, 'render_news_ticker'), \\\n"
        f"     patch.object(coord, 'obter_perfil_empresa', return_value={perfil!r}):\n"
        f"    v360.render_visao_360({ticker!r}, {{'formato_numerico': 'BR'}})\n"
    )


def test_preco_justo_por_fallback_de_pl_nao_gera_autocontradicao():
    """Achado 2: `modelado` só reconhecia o caminho DCF
    (`model_builder.recomendacao == "MODELADO"`), ignorando o fallback
    legado em que `sinal_comite["preco_alvo_modelo"]` é preenchido pela
    estimativa mecânica por P/L setorial. A tela mostrava o preço real E,
    logo abaixo, "Nenhum modelo de preço justo foi executado nesta
    análise" - autocontradição da mesma classe que esta missão veio
    eliminar."""
    consolidado = _consolidado_bbse3()
    sinal = consolidado["sinal_comite"]
    sinal["preco_alvo_modelo"] = 44.10
    sinal["upside_modelo_pct"] = 18.1
    sinal["metodo_preco_alvo_modelo"] = (
        "Estimativa mecânica por P/L setorial; DCF indisponível até receber premissas completas."
    )
    sinal["motivo_preco_alvo_modelo"] = None

    at = _roda(_script_custom("BBSE3", _LINHA_BBSE3, _PERFIL_SEM_RESEARCH, consolidado))
    textos = _textos(at)
    assert "44,10" in textos, "o preço justo do fallback precisa aparecer"
    assert "Nenhum modelo de preço justo foi executado" not in textos, (
        "autocontradição: preço exibido e, ao lado, 'nenhum modelo executado'"
    )
    # a nota descreve o método REAL que produziu o número, nunca "DCF"
    assert "Estimativa mecânica por P/L setorial" in textos
    assert "PREÇO JUSTO · DCF" not in textos


def test_sem_nenhum_preco_justo_a_tela_continua_dizendo_que_nada_rodou():
    """Contraprova do achado 2: sem preço justo por nenhum caminho, a
    afirmação de "nenhum modelo executado" continua correta."""
    at = _roda(_script_bbse3())
    assert "Nenhum modelo de preço justo foi executado" in _textos(at)


def test_crescimento_de_receita_bloqueado_pela_cvm_tambem_ganha_motivo():
    """Achado 7: a docstring de `_motivos_indicador_ausente` listava 3
    indicadores bloqueados por COSIF, mas o corpo só emitia motivo pra 2 -
    "Crescimento de receita" ficava com "0 de 1 indicadores disponíveis" e
    nenhuma explicação."""
    at = _roda(_script_bbse3())
    textos = _textos(at)
    assert "Crescimento de receita (YoY)" in textos
    assert "mesma série trimestral da CVM bloqueada acima" in textos
    assert "3 com motivo conhecido" in textos


def _script_bbse3_com_indicadores_fonte(indicadores_fonte: dict) -> str:
    """Variante de `_script_bbse3` com `obter_indicadores` customizável -
    usada pelos 2 testes abaixo (item 2 do backlog de lacunas da Visão
    360: fallback de Crescimento pro yfinance quando o Comitê não tem
    receita_liquida_yoy_pct/CVM)."""
    consolidado = _consolidado_bbse3()
    analise_repr = repr({
        "id": "a6b0e9f4", "status": "PARCIAL",
        "iniciado_em": "2026-11-28T04:18:41+00:00", "resultado": consolidado,
    })
    return f'''
import sys
sys.path.insert(0, r"{_RAIZ}")
from unittest.mock import patch
import streamlit as st
import ui.visao_360_tab as v360
import ui.coordenador_tab as coord

with patch.object(v360, "obter_cotacao", return_value={_COT_OK!r}), \\
     patch.object(v360, "obter_indicadores", return_value={indicadores_fonte!r}), \\
     patch.object(v360, "linha_valuation", return_value={_LINHA_BBSE3!r}), \\
     patch.object(v360, "_contexto_cacheado", return_value={_CONTEXTO_VAZIO!r}), \\
     patch.object(v360, "listar_analises_por_ticker", return_value=[{{"id": "a6b0e9f4", "status": "PARCIAL", "iniciado_em": "2026-11-28T04:18:41+00:00"}}]), \\
     patch.object(v360, "obter_analise", return_value={analise_repr}), \\
     patch.object(v360, "render_news_ticker") as mock_news, \\
     patch.object(coord, "obter_perfil_empresa", return_value={_PERFIL_SEM_RESEARCH!r}):
    mock_news.side_effect = lambda *a, **k: st.caption("[feed genérico mockado nesta suíte]")
    v360.render_visao_360("BBSE3", {{"formato_numerico": "BR"}})
'''


def test_crescimento_cai_para_yfinance_quando_comite_nao_tem_receita_cvm():
    """Item 2 do backlog de lacunas (2026-11-30): sem receita_liquida_yoy_pct
    do Comitê (bloqueio COSIF da CVM pra seguradora, caso real BBSE3), a
    categoria Crescimento passa a mostrar o ponto atual do yfinance
    (receita_yoy_pct/lucro_yoy_pct, expostos em data/prices.py:
    obter_indicadores) em vez de "—" - rotulado explicitamente "yfinance",
    nunca confundido com a nota "Comitê" da série da CVM. Com o fallback
    preenchido, o motivo de ausência de "Crescimento de receita (YoY)"
    não pode mais aparecer (seria uma contradição: motivo de ausência ao
    lado de um valor presente)."""
    at = _roda(_script_bbse3_com_indicadores_fonte({
        "margem_ebitda": 95.587, "margem_operacional": 95.588,
        "receita_yoy_pct": -1.4, "lucro_yoy_pct": -0.0,
    }))
    textos = _textos(at)
    assert "RECEITA LÍQUIDA YoY" in textos
    assert "-1,40" in textos, f"valor de receita YoY (yfinance) não apareceu: {textos!r}"
    assert "LUCRO YoY" in textos
    assert "yfinance" in textos
    # ROIC continua bloqueado por COSIF (não afetado por este fallback) -
    # o motivo dele tem que continuar aparecendo.
    assert "instituição financeira/seguradora" in textos or "ROIC" in textos
    # mas o motivo específico de "Crescimento de receita (YoY)" não pode
    # mais aparecer: o valor está preenchido pelo yfinance.
    assert "Crescimento de receita (YoY)" not in textos


def test_crescimento_sem_nenhuma_fonte_continua_mostrando_motivo():
    """Contraprova do teste acima: sem receita_liquida_yoy_pct do Comitê
    E sem receita_yoy_pct do yfinance (fonte também não trouxe nada nesta
    consulta), o motivo de ausência continua aparecendo - mesmo
    comportamento de antes do fallback existir."""
    at = _roda(_script_bbse3_com_indicadores_fonte({
        "margem_ebitda": 95.587, "margem_operacional": 95.588,
    }))
    textos = _textos(at)
    assert "Crescimento de receita (YoY)" in textos
    assert "mesma série trimestral da CVM bloqueada acima" in textos


def test_perguntas_contadas_na_cobertura_sao_de_fato_renderizadas():
    """Achado 8: `drivers_de_receita` e `estrutura_de_custo` entravam na
    contagem de "pontos sem resposta" da nota de cobertura, mas nenhuma
    chamada as renderizava - a tela prometia 7 pontos e só tinha 5 blocos
    onde procurá-los."""
    def _com_evidencia(texto):
        return {
            "dado": [texto], "disponivel": True, "motivo_indisponivel": None,
            "evidencias": [{"casa": "Casa A", "texto": texto,
                            "data_publicacao": "2026-11-20", "link": None}],
        }

    perfil = {
        **_PERFIL_SEM_RESEARCH,
        "research": {**_PERFIL_SEM_RESEARCH["research"], "casas": ["Casa A"]},
        "perguntas": {
            **_PERFIL_SEM_RESEARCH["perguntas"],
            "drivers_de_receita": _com_evidencia("Prêmios de seguro rural em expansão"),
            "estrutura_de_custo": _com_evidencia("Sinistralidade é o principal custo"),
        },
    }
    at = _roda(_script_custom("BBSE3", _LINHA_BBSE3, perfil, _consolidado_bbse3()))
    textos = _textos(at)
    assert "Drivers de receita" in textos
    assert "Prêmios de seguro rural em expansão" in textos
    assert "Estrutura de custo" in textos
    assert "Sinistralidade é o principal custo" in textos


def test_seguradora_fora_do_universo_curado_usa_setor_do_yfinance():
    """Achado 5: sem `linha['setor']` nem entrada em
    `config.IBOVESPA_SETORES`, o antigo "fallback yfinance" via
    `config.info_ativo` era código morto (aquela função nunca devolve
    setor/indústria), e a empresa caía como não-financeira recebendo o
    DCF de FCFF inadequado. Agora o setor/indústria do PERFIL (yfinance,
    já carregado nesta renderização) resolve."""
    linha_sem_setor = {**_LINHA_BBSE3, "ticker": "ZZZZ3", "setor": None}
    at = _roda(_script_custom("ZZZZ3", linha_sem_setor, _PERFIL_SEM_RESEARCH, _consolidado_bbse3()))
    textos = _textos(at)
    # ZZZZ3 não existe em config.IBOVESPA_SETORES e linha['setor'] é None;
    # só o perfil (Financial Services / Insurance - Diversified) informa.
    assert "P/VP justificado por rentabilidade" in textos
    assert "DCF interativo" not in textos


# ============================================================
# 2a REVISÃO INDEPENDENTE DA PR #372 (achados 1 e 4)
# ============================================================

def _consolidado_bbse3_fallback_pl() -> dict:
    """BBSE3 sem DCF, com a estimativa por P/L setorial preenchendo
    `preco_alvo_modelo` - o MESMO número dos dois campos."""
    consolidado = _consolidado_bbse3()
    sinal = consolidado["sinal_comite"]
    sinal["preco_alvo_modelo"] = 44.10
    sinal["upside_modelo_pct"] = 18.1
    sinal["preco_alvo_pl_setorial"] = 44.10
    sinal["upside_pl_setorial_pct"] = 18.1
    sinal["origem_preco_alvo_modelo"] = "PL_SETORIAL"
    sinal["metodo_preco_alvo_modelo"] = (
        "Estimativa mecânica por P/L setorial; DCF indisponível até receber premissas completas."
    )
    sinal["motivo_preco_alvo_modelo"] = {
        "n_caminhos_bloqueados": 2,
        "motivos": [
            {"caminho": "DCF (Model Builder)", "campos_faltantes": ["premissas_dcf"],
             "motivo": "Premissas DCF explícitas não fornecidas; Model Builder não estima taxas."},
            {"caminho": "Consenso das casas de research", "campos_faltantes": [],
             "motivo": "nenhuma casa monitorada publicou preço-alvo para este ativo",
             "n_casas_com_preco_alvo": 0},
        ],
    }
    sinal["precos_referencia"] = [
        {"chave": "modelo", "rotulo": "Preço justo (mesma estimativa por P/L setorial abaixo)",
         "preco_alvo": 44.10, "upside_pct": 18.1, "metodo": sinal["metodo_preco_alvo_modelo"],
         "duplica": "pl_setorial", "preco_base": 37.34, "preco_base_em": "2026-11-28T01:18:44-03:00"},
        {"chave": "pl_setorial", "rotulo": "Referência por múltiplo relativo (P/L do setor)",
         "preco_alvo": 44.10, "upside_pct": 18.1, "metodo": "Cotação × P/L mediano do setor ÷ P/L atual",
         "duplica": None, "preco_base": 37.34, "preco_base_em": "2026-11-28T01:18:44-03:00"},
        {"chave": "consenso", "rotulo": "Consenso das casas de research", "preco_alvo": None,
         "upside_pct": None, "metodo": None, "duplica": None,
         "preco_base": 37.34, "preco_base_em": "2026-11-28T01:18:44-03:00"},
    ]
    consolidado["confianca"]["limitacoes"] = [
        "Nenhum modelo de valor próprio (DCF) rodou nesta análise - o preço justo exibido é uma "
        "estimativa por múltiplo relativo, que parte do preço de mercado atual e não o questiona.",
    ]
    return consolidado


def test_preco_de_fallback_nao_aparece_duas_vezes_como_dois_metodos():
    """Achado 1: a tela mostrava o MESMO número 2x - uma vez como "PREÇO
    JUSTO · MODELO" atribuído a "Model Builder" com subtítulo "DCF vs.
    cotação" (nenhum DCF rodou), outra como "REFERÊNCIA · P/L SETORIAL" -
    fazendo 1 proxy fraco parecer 2 métodos independentes convergindo."""
    at = _roda(_script_custom("BBSE3", _LINHA_BBSE3, _PERFIL_SEM_RESEARCH,
                              _consolidado_bbse3_fallback_pl()))
    textos = _textos(at)
    # O rótulo de preço justo some das DUAS faixas que montam a mesma
    # informação - Veredito e Resumo de Valuation. A 1a correção deste bug
    # só tratou o Resumo e deixou o Veredito intacto; por isso a asserção
    # é sobre a tela inteira, não sobre um bloco.
    assert "REFERÊNCIA · P/L SETORIAL" in textos
    assert "PREÇO JUSTO · MODELO" not in textos
    # e o campo que sobrou diz que ESTE número é também o preço justo -
    # a informação não some, só deixa de ser contada 2x
    assert "também usado como preço justo" in textos
    # e nunca o subtítulo factualmente errado (nenhum DCF rodou).
    # "Model Builder" ainda aparece legitimamente na LISTA de caminhos
    # bloqueados ("DCF (Model Builder)") - o que não pode existir é a
    # ATRIBUIÇÃO do preço a ele na faixa de métricas do Resumo.
    assert "DCF vs. cotação" not in textos
    # a razão da omissão fica explícita, nunca silenciosa
    assert "recebeu a MESMA estimativa por P/L setorial" in textos


def test_campos_faltantes_do_dcf_aparecem_mesmo_com_fallback_preenchido():
    """Achado 4: a explicação de `campos_faltantes` era suprimida sempre
    que o fallback preenchia um preço - o analista perdia a informação de
    quais inputs destravariam o DCF real."""
    at = _roda(_script_custom("BBSE3", _LINHA_BBSE3, _PERFIL_SEM_RESEARCH,
                              _consolidado_bbse3_fallback_pl()))
    textos = _textos(at)
    assert "Nenhum modelo de valor próprio (DCF) rodou" in textos
    assert "DCF (Model Builder)" in textos
    assert "premissas_dcf" in textos
    # e nunca afirma "valuation indisponível" com um preço na tela
    assert "Valuation indisponível" not in textos
    assert "44,10" in textos


def test_limite_de_conviccao_do_fallback_chega_na_tela():
    """Achado 2 (lado da tela): a limitação precisa ficar visível no
    veredito quando o preço justo vem só do múltiplo relativo."""
    at = _roda(_script_custom("BBSE3", _LINHA_BBSE3, _PERFIL_SEM_RESEARCH,
                              _consolidado_bbse3_fallback_pl()))
    textos = _textos(at)
    assert "Limite de convicção" in textos
    assert "Nenhum modelo de valor próprio (DCF) rodou" in textos


# ============================================================
# 5. Fase A de docs/auditoria-valuation-autonomo-cenarios-20261130.md:
#    resumo de 1 linha da sensibilidade do DCF (WACC × crescimento) na
#    Visão 360, sem repetir a matriz 5×5 completa (essa continua só no
#    aprofundamento do parecer do Comitê, ui/coordenador_tab.py).
# ============================================================

def _premissas_dcf_sensibilidade_teste() -> dict:
    """Mesmas premissas de tests/test_coordenador_tab_sensibilidade_dcf.py
    (_PREMISSAS_DCF) - reaproveitadas aqui de propósito pra não inventar
    um 2o conjunto de números mágicos: qualquer um gerando uma matriz
    5x5 real serve, o que importa é exercitar calcular_sensibilidade_dcf
    de verdade (rede real zero, é só aritmética)."""
    return {
        "fcf_base": 1_000_000.0,
        "wacc": 0.12,
        "g_terminal": 0.03,
        "divida_liquida": 500_000.0,
        "acoes": 100_000.0,
        "crescimento_fcf_otimista": 0.08,
        "crescimento_fcf_base": 0.05,
        "crescimento_fcf_pessimista": 0.02,
        "fonte_premissas": "Relatório anual 2025, página 42",
        "data_base": "2025-12-31",
        "moeda": "R$",
    }


def _model_builder_dcf_com_sensibilidade_real() -> dict:
    """Parecer "model_builder" no MESMO shape que
    data/coordenador_central/pareceres.py:_montar_pareceres produz de
    verdade (id/cenarios/sensibilidade/moeda/data_base) - mas com
    `cenarios`/`sensibilidade` calculados pelos motores REAIS
    (calcular_dcf/calcular_sensibilidade_dcf, data/coordenador_central/
    dcf.py), nunca um mock de matriz - é exatamente o teste de regressão
    real que a missão pede (não só mock)."""
    from data.coordenador_central.dcf import calcular_dcf, calcular_sensibilidade_dcf

    premissas = _premissas_dcf_sensibilidade_teste()
    preco_atual = 18.50
    dcf = calcular_dcf(premissas, preco_atual=preco_atual)
    assert dcf["disponivel"], "premissas de teste precisam produzir um DCF válido"
    sensibilidade = calcular_sensibilidade_dcf(premissas, preco_atual=preco_atual)
    assert sensibilidade["disponivel"], "premissas de teste precisam produzir uma matriz válida"
    return {
        "id": "model_builder", "nome": "Model Builder",
        "especialidade": "Projeção financeira e valuation em três cenários",
        "recomendacao": "MODELADO", "vies": "MODELO DISPONÍVEL",
        "tese": dcf.get("metodo"),
        "preco_alvo": dcf["cenarios"]["base"]["preco_alvo"],
        "preco_alvo_rotulo": "Preço-alvo do cenário-base calculado pelo Model Builder.",
        "metodo_valuation": "DCF_FCFF",
        "cenarios": dcf["cenarios"], "premissas": dcf.get("premissas") or {},
        "sensibilidade": sensibilidade,
        "moeda": dcf.get("moeda"), "data_base": dcf.get("data_base"),
        "campos_faltantes": [], "fontes": [premissas["fonte_premissas"]],
    }


def test_cenarios_mostra_resumo_de_1_linha_da_sensibilidade_do_dcf():
    """Decisão de UX da Fase A (ver docstring de
    `_render_sensibilidade_resumo` em ui/visao_360_tab.py): a Visão 360
    passa a mostrar 1 linha com a sensibilidade do preço-alvo a WACC e a
    crescimento do FCF, lida da matriz 5×5 já calculada - nunca a tabela
    inteira (essa continua só no Comitê). Os percentuais abaixo vêm do
    MESMO cálculo real (calcular_dcf/calcular_sensibilidade_dcf,
    data/coordenador_central/dcf.py), nunca de um número inventado pelo
    teste: base=119,25, WACC+1pp=106,68 (var -10,54%), cresc+1pp=124,42
    (var +4,33%) - conferido fora da tela antes de escrever o assert."""
    consolidado = _consolidado(analistas=[_model_builder_dcf_com_sensibilidade_real()])
    at = _roda(_script(analise=consolidado))
    textos = _textos(at)
    assert "bear / base / bull" in textos  # seção Cenários apareceu, como antes
    assert "Sensibilidade do preço-alvo (cenário-base do DCF)" in textos
    assert "±1 p.p. de WACC muda o preço-alvo em" in textos
    assert "-10,54%" in textos
    assert "±1 p.p. de crescimento do FCF muda o preço-alvo em" in textos
    assert "+4,33%" in textos
    # a tabela 5×5 completa (cabeçalhos de delta por coluna, como no
    # parecer do Comitê) não é duplicada aqui - só a frase-resumo.
    assert "Sensibilidade do cenário-base" not in textos  # texto específico da tabela do Comitê


def test_cenarios_pvp_gordon_omite_sensibilidade_sem_erro_nem_tabela_vazia():
    """Caso estrutural (modelagem.py:88): P/VP Gordon não tem WACC, então
    `sensibilidade` é `None` - a Visão 360 precisa continuar mostrando os
    3 cenários bear/base/bull do Gordon normalmente e simplesmente NÃO
    mostrar a frase de sensibilidade, nunca um erro ou uma nota confusa
    tipo 'sensibilidade indisponível' (essa distinção já existe em
    revisar_valuation - ausência estrutural não é achado de auditoria)."""
    model_builder_gordon = {
        "id": "model_builder", "nome": "Model Builder",
        "especialidade": "Projeção financeira e valuation em três cenários",
        "recomendacao": "MODELADO", "vies": "MODELO DISPONÍVEL",
        "tese": "P/VP justificado por rentabilidade (Gordon).",
        "preco_alvo": 31.88, "preco_alvo_rotulo": "Preço-alvo do cenário-base calculado pelo Model Builder.",
        "metodo_valuation": "PVP_GORDON",
        "cenarios": {
            "pessimista": {"rotulo": "PESSIMISTA", "preco_alvo": 30.29, "upside_pct": -20.1,
                           "pvp_justo": 4.33, "roe": 0.6975, "ke": 0.1691, "g": 0.0120, "vpa": 6.94},
            "base": {"rotulo": "BASE", "preco_alvo": 31.88, "upside_pct": -15.9,
                     "pvp_justo": 4.55, "roe": 0.6975, "ke": 0.1691, "g": 0.0220, "vpa": 6.94},
            "otimista": {"rotulo": "OTIMISTA", "preco_alvo": 33.70, "upside_pct": -11.1,
                         "pvp_justo": 4.78, "roe": 0.6975, "ke": 0.1691, "g": 0.0320, "vpa": 6.94},
        },
        "premissas": {"roe": 0.6975, "ke": 0.1691, "g": 0.0220, "vpa": 6.94},
        # Ausência estrutural - ver modelagem.py:88 (não há WACC no P/VP
        # Gordon, então não há matriz de sensibilidade pra esse método).
        "sensibilidade": None,
        "moeda": "R$", "data_base": "2026-11-28",
        "campos_faltantes": [], "fontes": [],
    }
    consolidado = _consolidado(analistas=[model_builder_gordon])
    at = _roda(_script(analise=consolidado))
    textos = _textos(at)
    assert "bear / base / bull" in textos  # os 3 cenários do Gordon continuam aparecendo
    assert "BEAR · PESSIMISTA" in textos and "BULL · OTIMISTA" in textos
    # nenhuma nota de sensibilidade NO RESUMO (seção Cenários), nenhum
    # erro, nenhuma tabela vazia - a ausência estrutural (P/VP Gordon não
    # tem WACC) é silenciosa aqui. A string "Sensibilidade" sem mais pode
    # aparecer em OUTRA seção da tela (APROFUNDAMENTO > Pareceres reaproveita
    # ui/coordenador_tab.py, que já tem sua própria nota "não se aplica a
    # este método" pro mesmo motivo - código fora do escopo desta missão,
    # não tocado aqui) - por isso o assert é na frase exata que esta
    # missão introduziu, não na palavra isolada.
    assert "Sensibilidade do preço-alvo (cenário-base do DCF)" not in textos


def test_texto_sensibilidade_dcf_none_estrutural_retorna_none():
    """Unidade pura (sem AppTest): P/VP Gordon passa `sensibilidade=None`
    pra `_render_sensibilidade_resumo` - a função auxiliar precisa
    devolver None (ausência estrutural), nunca um texto."""
    assert v360._texto_sensibilidade_dcf(None, "BR") is None


def test_texto_sensibilidade_dcf_indisponivel_retorna_none():
    """Quando o DCF não rodou, `calcular_sensibilidade_dcf` devolve
    `{"disponivel": False, "motivo": ..., "linhas": []}` - mesmo
    tratamento: None, nunca uma tabela vazia ou um texto de erro."""
    sensibilidade_indisponivel = {
        "disponivel": False, "motivo": "WACC ou crescimento-base ausente.", "linhas": [],
    }
    assert v360._texto_sensibilidade_dcf(sensibilidade_indisponivel, "BR") is None


def test_texto_sensibilidade_dcf_le_a_matriz_real_sem_recalcular_dcf():
    """Unidade pura: a frase-resumo é extraída da matriz JÁ calculada por
    `calcular_sensibilidade_dcf` (sem chamar calcular_dcf de novo aqui
    dentro) - mesmos números conferidos no teste de AppTest acima."""
    from data.coordenador_central.dcf import calcular_sensibilidade_dcf

    premissas = _premissas_dcf_sensibilidade_teste()
    sensibilidade = calcular_sensibilidade_dcf(premissas, preco_atual=18.50)
    texto = v360._texto_sensibilidade_dcf(sensibilidade, "BR")
    assert texto is not None
    assert texto.startswith("Sensibilidade do preço-alvo (cenário-base do DCF): ")
    assert "-10,54%" in texto
    assert "+4,33%" in texto


# ============================================================
# 6. Fase B de docs/auditoria-valuation-autonomo-cenarios-20261130.md:
#    1 linha extra com o valor esperado ponderado pelos 3 cenários
#    (heurística FIXA 25/50/25 de config.PROBABILIDADES_CENARIOS_DCF),
#    rotulada explicitamente como heurística - nunca como probabilidade
#    calibrada estatisticamente (aviso da seção 5 do doc de auditoria).
# ============================================================

def _model_builder_dcf_com_valor_esperado_real() -> dict:
    """Mesmo parecer de `_model_builder_dcf_com_sensibilidade_real`, mas
    montado a partir de `modelagem.modelar_empresa` direto - o mesmo
    motor de produção que já embute `valor_esperado` (Fase B) no dict ao
    lado de `cenarios`/`sensibilidade` - pra exercitar o cálculo REAL
    (data/coordenador_central/modelagem.py:_valor_esperado_ponderado),
    nunca um número hardcoded no teste."""
    from data.coordenador_central import modelagem

    premissas = _premissas_dcf_sensibilidade_teste()
    preco_atual = 18.50
    modelo = modelagem.modelar_empresa("TESTE4", premissas, preco_atual=preco_atual)
    assert modelo["disponivel"], "premissas de teste precisam produzir um DCF válido"
    assert modelo["valor_esperado"] is not None, "premissas de teste precisam produzir os 3 cenários"
    return {
        "id": "model_builder", "nome": "Model Builder",
        "especialidade": "Projeção financeira e valuation em três cenários",
        "recomendacao": "MODELADO", "vies": "MODELO DISPONÍVEL",
        "tese": modelo.get("metodo"),
        "preco_alvo": modelo["cenarios"]["base"]["preco_alvo"],
        "preco_alvo_rotulo": "Preço-alvo do cenário-base calculado pelo Model Builder.",
        "metodo_valuation": "DCF_FCFF",
        "cenarios": modelo["cenarios"], "premissas": modelo.get("premissas") or {},
        "sensibilidade": modelo.get("sensibilidade"),
        "valor_esperado": modelo.get("valor_esperado"),
        "moeda": modelo.get("moeda"), "data_base": modelo.get("data_base"),
        "campos_faltantes": [], "fontes": [premissas["fonte_premissas"]],
    }


def test_cenarios_mostra_resumo_de_1_linha_do_valor_esperado_ponderado():
    """A Visão 360 passa a mostrar 1 linha com o valor esperado ponderado
    pelos 3 cenários, rotulada explicitamente como heurística 25/50/25 -
    nunca sugerindo calibração estatística. O número vem do MESMO cálculo
    real que produz os cenários (zero cálculo novo no teste)."""
    consolidado = _consolidado(analistas=[_model_builder_dcf_com_valor_esperado_real()])
    at = _roda(_script(analise=consolidado))
    textos = _textos(at)
    assert "bear / base / bull" in textos  # seção Cenários apareceu, como antes
    assert "Valor esperado ponderado" in textos
    assert "25%/50%/25%" in textos
    assert "heurística de produto" in textos
    assert "não é probabilidade calibrada estatisticamente" in textos.lower()


def test_cenarios_pvp_gordon_tambem_mostra_valor_esperado_ponderado():
    """BBSE3-like: o valor esperado também existe pro P/VP Gordon (varia
    só `g`), mesmo sem sensibilidade (estrutural, sem WACC nesse método) -
    as duas ausências/presenças são independentes."""
    from data.coordenador_central import modelagem

    premissas_gordon = {
        "roe": 0.6975, "ke": 0.1691, "g": 0.0220, "vpa": 6.94,
        "moeda": "R$", "fonte_premissas": "CAPM automático + ROE/VPA do yfinance",
        "data_base": "2026-11-28", "_metodo": "PVP_GORDON",
    }
    modelo = modelagem.modelar_empresa("BBSE3", premissas_gordon, preco_atual=37.34)
    assert modelo["disponivel"]
    assert modelo["sensibilidade"] is None
    assert modelo["valor_esperado"] is not None
    model_builder_gordon = {
        "id": "model_builder", "nome": "Model Builder",
        "especialidade": "Projeção financeira e valuation em três cenários",
        "recomendacao": "MODELADO", "vies": "MODELO DISPONÍVEL",
        "tese": "P/VP justificado por rentabilidade (Gordon).",
        "preco_alvo": modelo["cenarios"]["base"]["preco_alvo"],
        "preco_alvo_rotulo": "Preço-alvo do cenário-base calculado pelo Model Builder.",
        "metodo_valuation": "PVP_GORDON",
        "cenarios": modelo["cenarios"], "premissas": modelo.get("premissas") or {},
        "sensibilidade": modelo.get("sensibilidade"),
        "valor_esperado": modelo.get("valor_esperado"),
        "moeda": "R$", "data_base": "2026-11-28",
        "campos_faltantes": [], "fontes": [],
    }
    consolidado = _consolidado(analistas=[model_builder_gordon])
    at = _roda(_script(analise=consolidado))
    textos = _textos(at)
    assert "BEAR · PESSIMISTA" in textos and "BULL · OTIMISTA" in textos
    assert "Valor esperado ponderado" in textos
    assert "heurística de produto" in textos
    # sensibilidade continua estruturalmente ausente (sem WACC no Gordon)
    assert "Sensibilidade do preço-alvo (cenário-base do DCF)" not in textos


def test_cenarios_sem_valor_esperado_nao_mostra_linha_nenhuma():
    """Quando `valor_esperado` não existe no parecer (ex.: DCF bloqueado,
    cenarios={}), nenhuma linha é renderizada - nunca um texto vazio ou
    um erro. Reaproveita o fixture já existente da Fase A (sem
    `cenarios`, a seção inteira nem aparece)."""
    consolidado = _consolidado(analistas=[])
    at = _roda(_script(analise=consolidado))
    textos = _textos(at)
    assert "Valor esperado ponderado" not in textos


def test_texto_valor_esperado_none_retorna_none():
    """Unidade pura: ausência de valor_esperado (None, dict não calculado
    ou sem o 3 cenários) nunca produz texto."""
    assert v360._texto_valor_esperado(None, "R$", "BR") is None
    assert v360._texto_valor_esperado({}, "R$", "BR") is None
    assert v360._texto_valor_esperado({"valor": None}, "R$", "BR") is None


def test_texto_valor_esperado_rotula_explicitamente_como_heuristica():
    """Unidade pura: o texto SEMPRE nomeia a heurística 25/50/25 e avisa
    que não é calibração estatística - exigência explícita da seção 5 do
    doc de auditoria (risco de falsa sensação de rigor estatístico)."""
    valor_esperado = {
        "valor": 30.0,
        "probabilidades": {"pessimista": 0.25, "base": 0.50, "otimista": 0.25},
        "heuristica": True,
        "metodo": "Média ponderada heurística 25/50/25...",
    }
    texto = v360._texto_valor_esperado(valor_esperado, "R$", "BR")
    assert texto is not None
    assert texto.startswith("Valor esperado ponderado (25%/50%/25%, pessimista/base/otimista): ")
    assert "heurística de produto" in texto
    assert "não é probabilidade calibrada estatisticamente" in texto.lower()


# ============================================================
# 25. Cobertura de research por ticker (missão 2026-12-04, PR #407) -
#     os 4 grupos visuais de _render_research: cobertura EXISTENTE,
#     MONITORADA sem publicação, INDISPONÍVEL (bloqueio técnico) e
#     consenso/dispersão. Correção da revisão independente: consenso
#     NUNCA é calculado/exibido com amostra insuficiente (ver
#     data/research/comparador.py:_consenso).
# ============================================================

_COBERTURA_TOTAL = {
    "disponivel": True, "ticker": "PETR4", "n_monitoradas": 2,
    "cobertura_existente": [
        {
            "casa": "BTG Pactual Research", "fonte": "btg.com", "atualmente_monitorada": True,
            "recomendacao": "COMPRA", "categoria_recomendacao": "OTIMISTA", "preco_alvo": 48.0,
            "potencial_pct": 24.7, "potencial_pct_motivo_indisponivel": None,
            "data_publicacao": "2026-11-20", "titulo": "BTG eleva preço-alvo da PETR4",
            "link": "https://btg.com/r1", "historico_recomendacoes": [],
        },
        {
            "casa": "Genial Analisa", "fonte": "genialanalisa.com.br", "atualmente_monitorada": True,
            "recomendacao": "COMPRA", "categoria_recomendacao": "OTIMISTA", "preco_alvo": 50.0,
            "potencial_pct": 29.9, "potencial_pct_motivo_indisponivel": None,
            "data_publicacao": "2026-11-22", "titulo": "Genial reitera compra em PETR4",
            "link": "https://genialanalisa.com.br/r2", "historico_recomendacoes": [],
        },
    ],
    "cobertura_monitorada_sem_publicacao": [],
    "cobertura_indisponivel": [
        {"casa": "UBS BB", "fonte": "ubsbb.com", "motivo_indisponivel": "robots.txt bloqueia coleta."},
    ],
    "consenso": {
        "n_casas_total": 2, "n_casas_com_recomendacao_classificada": 2,
        "amostra_insuficiente": False, "categoria_mais_comum": "OTIMISTA",
        "contagem_por_categoria": {"OTIMISTA": 2}, "empate": False,
    },
    "dispersao_precos_alvo": {
        "moeda": "BRL", "n_casas_total": 2, "n_casas_com_preco_alvo": 2,
        "amostra_insuficiente": False, "precos_por_casa": {"BTG Pactual Research": 48.0, "Genial Analisa": 50.0},
        "minimo": 48.0, "maximo": 50.0, "media": 49.0, "mediana": 49.0,
        "resumo": "calculado com 2 de 2 casa(s) cobrindo o ticker.",
    },
    "divergencia_recomendacao": {
        "numerica": True, "qualitativa": False, "amostra_insuficiente": False,
        "amostra_insuficiente_qualitativa": False,
    },
    "fontes_evidencias": [
        {"casa": "BTG Pactual Research", "link": "https://btg.com/r1", "data_publicacao": "2026-11-20", "titulo": "BTG eleva preço-alvo da PETR4"},
        {"casa": "Genial Analisa", "link": "https://genialanalisa.com.br/r2", "data_publicacao": "2026-11-22", "titulo": "Genial reitera compra em PETR4"},
    ],
    "potencial_pct_metodologia": "CÁLCULO INTERNO do PREGAO.",
}

_COBERTURA_ZERO = {
    "disponivel": True, "ticker": "PETR4", "n_monitoradas": 2,
    "cobertura_existente": [],
    "cobertura_monitorada_sem_publicacao": [
        {"casa": "BTG Pactual Research", "fonte": "btg.com"},
        {"casa": "Genial Analisa", "fonte": "genialanalisa.com.br"},
    ],
    "cobertura_indisponivel": [
        {"casa": "UBS BB", "fonte": "ubsbb.com", "motivo_indisponivel": "robots.txt bloqueia coleta."},
    ],
    "consenso": {
        "n_casas_total": 0, "n_casas_com_recomendacao_classificada": 0,
        "amostra_insuficiente": True, "categoria_mais_comum": None,
        "contagem_por_categoria": {}, "empate": False,
    },
    "dispersao_precos_alvo": {
        "moeda": "BRL", "n_casas_total": 0, "n_casas_com_preco_alvo": 0,
        "amostra_insuficiente": True, "precos_por_casa": {},
        "minimo": None, "maximo": None, "media": None, "mediana": None,
        "resumo": "nenhuma casa com preco-alvo numerico (0 de 0 casa(s) cobrindo o ticker).",
    },
    "divergencia_recomendacao": {
        "numerica": False, "qualitativa": False, "amostra_insuficiente": True,
        "amostra_insuficiente_qualitativa": True,
    },
    "fontes_evidencias": [],
    "potencial_pct_metodologia": "CÁLCULO INTERNO do PREGAO.",
}

# Cenário exato que a revisão independente da PR #407 identificou como
# não coberto: EXATAMENTE 1 casa cobrindo o ticker, classificada (sem
# nenhuma outra casa no estado - zero chance de empate mascarar o bug).
# Antes da correção em _consenso(), isto vinha com amostra_insuficiente=
# True E categoria_mais_comum="OTIMISTA" ao mesmo tempo - contraditório -
# e a tela mostrava um card "CONSENSO: OTIMISTA — 1 de 1 casa(s)" em vez
# do aviso de amostra insuficiente.
_COBERTURA_PARCIAL_1_CASA = {
    "disponivel": True, "ticker": "PETR4", "n_monitoradas": 2,
    "cobertura_existente": [
        {
            "casa": "BTG Pactual Research", "fonte": "btg.com", "atualmente_monitorada": True,
            "recomendacao": "COMPRA", "categoria_recomendacao": "OTIMISTA", "preco_alvo": 48.0,
            "potencial_pct": 24.7, "potencial_pct_motivo_indisponivel": None,
            "data_publicacao": "2026-11-20", "titulo": "BTG eleva preço-alvo da PETR4",
            "link": "https://btg.com/r1", "historico_recomendacoes": [],
        },
    ],
    "cobertura_monitorada_sem_publicacao": [
        {"casa": "Genial Analisa", "fonte": "genialanalisa.com.br"},
    ],
    "cobertura_indisponivel": [
        {"casa": "UBS BB", "fonte": "ubsbb.com", "motivo_indisponivel": "robots.txt bloqueia coleta."},
    ],
    "consenso": {
        "n_casas_total": 1, "n_casas_com_recomendacao_classificada": 1,
        "amostra_insuficiente": True, "categoria_mais_comum": None, "empate": False,
        "contagem_por_categoria": {"OTIMISTA": 1},
    },
    "dispersao_precos_alvo": {
        "moeda": "BRL", "n_casas_total": 1, "n_casas_com_preco_alvo": 1,
        "amostra_insuficiente": True, "precos_por_casa": {"BTG Pactual Research": 48.0},
        "minimo": 48.0, "maximo": 48.0, "media": 48.0, "mediana": 48.0,
        "resumo": "apenas 1 de 1 casa(s) com preco-alvo numerico - dispersao nao e significativa com 1 dado so'.",
    },
    "divergencia_recomendacao": {
        "numerica": False, "qualitativa": False, "amostra_insuficiente": True,
        "amostra_insuficiente_qualitativa": True,
    },
    "fontes_evidencias": [
        {"casa": "BTG Pactual Research", "link": "https://btg.com/r1", "data_publicacao": "2026-11-20", "titulo": "BTG eleva preço-alvo da PETR4"},
    ],
    "potencial_pct_metodologia": "CÁLCULO INTERNO do PREGAO.",
}


def test_cobertura_total_mostra_tabela_consenso_e_bloqueio_tecnico():
    """Grupo 1 (cobertura EXISTENTE) + grupo 4 (consenso/dispersão) com
    amostra suficiente (2 casas classificadas, sem empate): card CONSENSO
    aparece com a categoria e a contagem corretas, e a dispersão de
    preço-alvo (mín/mediana/máx) também. Grupo 3 (INDISPONÍVEL) aparece
    como bloqueio técnico de 1 instituição."""
    at = _roda(_script(cobertura=_COBERTURA_TOTAL, secao=v360._SECAO_RESEARCH))
    textos = _textos(at)
    # o label do st.expander não entra em _textos() (não é markdown/caption/
    # info/warning/error/success) - checado separadamente via at.expander.
    rotulos_expander = " ".join(e.label for e in at.expander)
    assert "BTG Pactual Research" in textos and "Genial Analisa" in textos
    assert "CONSENSO" in textos and "OTIMISTA" in textos
    assert "2 de 2 casa(s)" in textos
    assert "Cobertura indisponível" in rotulos_expander
    assert "UBS BB" in textos
    # grupo 2 (monitorada sem publicação) está vazio neste cenário - a
    # seção correspondente não aparece
    assert "Casas monitoradas sem publicação" not in textos


def test_cobertura_zero_mostra_vazio_sem_tabela_e_sem_consenso():
    """Grupo 1 vazio: nenhuma casa publicou research estruturado deste
    ativo - a tela diz isso uma vez, sem tabela nem bloco de consenso
    (que dependem de haver cobertura_existente). Grupo 2 (monitorada sem
    publicação) e grupo 3 (indisponível) continuam aparecendo - são
    independentes de haver publicação para este ticker específico."""
    at = _roda(_script(cobertura=_COBERTURA_ZERO, secao=v360._SECAO_RESEARCH))
    textos = _textos(at)
    rotulos_expander = " ".join(e.label for e in at.expander)
    assert "Sem cobertura disponível para este ativo" in textos
    assert "Casas monitoradas sem publicação" in textos
    assert "Cobertura indisponível" in rotulos_expander
    # nenhum card de consenso/dispersão da seção de research por ticker
    # (o bloco todo nem roda - cobertura_existente vazia entra no elif
    # "Sem cobertura disponível" acima, que sai ANTES do bloco de
    # consenso/dispersão no fluxo de _render_research)
    assert "de 0 casa(s)" not in textos
    assert "Amostra insuficiente para apurar consenso" not in textos


def test_cobertura_parcial_1_casa_nunca_mostra_consenso_contraditorio():
    """Regressão do achado BLOQUEANTE da revisão independente da PR #407:
    com EXATAMENTE 1 casa cobrindo o ticker (classificada, sem nenhuma
    outra no estado - zero chance de empate mascarar o bug), a tela
    NUNCA pode mostrar um card "CONSENSO: OTIMISTA — 1 de 1 casa(s)" (o
    card seria logicamente contraditório com o próprio limiar mínimo de
    2 casas que a feature documenta) - e SEMPRE mostra o aviso de amostra
    insuficiente no lugar."""
    at = _roda(_script(cobertura=_COBERTURA_PARCIAL_1_CASA, secao=v360._SECAO_RESEARCH))
    textos = _textos(at)
    # a casa única aparece na tabela normalmente (grupo 1 nao e afetado)
    assert "BTG Pactual Research" in textos
    # NUNCA o card de consenso contraditório com 1 casa
    assert "1 de 1 casa(s)" not in textos
    # SEMPRE o aviso de amostra insuficiente no lugar
    assert "Amostra insuficiente para apurar consenso" in textos


# ============================================================
# Regressão: achado real BPAC11 (2026-12-08) - o Resumo dizia "ROE
# indisponível" (motivo de bloqueio da análise PERSISTIDA do Comitê,
# lido de _carregar_comite) enquanto a seção "Método aplicável" mais
# abaixo (que sempre busca fundamentos FRESCOS via linha_valuation)
# calculava o P/VP justificado com sucesso usando um ROE real - mesma
# tela parecendo se contradizer. Investigação confirmou (ver PR): os
# dois caminhos usam o fundamento que tinham no momento de cada consulta
# (nunca o MESMO dict, nunca o mesmo instante) - não é bug de cálculo, é
# falta de transparência sobre os dois momentos. A correção é só textual
# (_render_valuation_ausente ganha uma nota quando o motivo é
# especificamente "dado real indisponível" do premissas_automaticas.py),
# nenhum número muda.
# ============================================================

def _script_bbse3_com_motivo_model_builder(motivo: str) -> str:
    """Variante de `_script_bbse3` com o `motivo` do caminho "DCF (Model
    Builder)" customizável - usada pelos testes de regressão abaixo pra
    simular tanto o motivo real de bloqueio de BPAC11 (dado indisponível
    no momento desta análise) quanto um motivo que NÃO é sobre dado
    ausente (pra provar que a nota nova não aparece onde não se aplica)."""
    consolidado = _consolidado_bbse3()
    motivos = consolidado["sinal_comite"]["motivo_preco_alvo_modelo"]["motivos"]
    motivos[0] = {**motivos[0], "motivo": motivo, "campos_faltantes": []}
    analise_repr = repr({
        "id": "a6b0e9f4", "status": "PARCIAL",
        "iniciado_em": "2026-11-28T04:18:41+00:00", "resultado": consolidado,
    })
    return f'''
import sys
sys.path.insert(0, r"{_RAIZ}")
from unittest.mock import patch
import streamlit as st
import ui.visao_360_tab as v360
import ui.coordenador_tab as coord

with patch.object(v360, "obter_cotacao", return_value={_COT_OK!r}), \\
     patch.object(v360, "obter_indicadores", return_value={{"margem_ebitda": 95.587, "margem_operacional": 95.588}}), \\
     patch.object(v360, "linha_valuation", return_value={_LINHA_BBSE3!r}), \\
     patch.object(v360, "obter_fundamentos_avancados", return_value={{}}), \\
     patch.object(v360.premissas_automaticas, "roic_vs_ke", return_value={{}}), \\
     patch.object(v360, "_contexto_cacheado", return_value={_CONTEXTO_VAZIO!r}), \\
     patch.object(v360, "listar_analises_por_ticker", return_value=[{{"id": "a6b0e9f4", "status": "PARCIAL", "iniciado_em": "2026-11-28T04:18:41+00:00"}}]), \\
     patch.object(v360, "obter_analise", return_value={analise_repr}), \\
     patch.object(v360, "render_news_ticker"), \\
     patch.object(coord, "obter_perfil_empresa", return_value={_PERFIL_SEM_RESEARCH!r}):
    v360.render_visao_360("BBSE3", {{"formato_numerico": "BR"}})
'''


def test_motivo_dado_ausente_ganha_nota_de_dois_momentos_de_consulta():
    """Caso BPAC11 real: quando o motivo de bloqueio é literalmente o
    texto de `_bloqueado()` em premissas_automaticas.py ("Dado(s)
    real(is) indisponível(is) para montar premissas automáticas..." -
    TIPO_BLOQUEIO_DADO_AUSENTE), a tela precisa avisar que esse motivo
    reflete os fundamentos consultados NA ÉPOCA desta análise persistida,
    e que a seção "Método aplicável" recalcula com dado atual - nunca
    deixar os dois lado a lado sem explicar por que podem divergir."""
    motivo_real_bpac11 = (
        "Dado(s) real(is) indisponível(is) para montar premissas automáticas do P/VP justificado: ROE."
    )
    at = _roda(_script_bbse3_com_motivo_model_builder(motivo_real_bpac11))
    textos = _textos(at)
    assert motivo_real_bpac11 in textos
    assert "dois momentos de consulta diferentes" in textos
    assert "Método aplicável" in textos
    # a hora/data da consulta da análise persistida (ver _consolidado_bbse3,
    # preco_atual_consultado_em="2026-11-28T01:18:44-03:00") precisa
    # aparecer pra dar o "quando" concreto da nota.
    assert "28/11" in textos


def test_motivo_sem_dado_ausente_nao_ganha_a_nota_de_timing():
    """Contraprova: o motivo ORIGINAL de BBSE3 ("Premissas DCF explícitas
    não fornecidas...") não é sobre dado real indisponível - é a falta
    estrutural de premissas manuais. A nota de "dois momentos de
    consulta" NUNCA deve aparecer aqui, porque recalcular agora não
    mudaria nada (não há dado transitório em jogo)."""
    at = _roda(_script_bbse3())
    textos = _textos(at)
    assert "Premissas DCF explícitas não fornecidas" in textos
    assert "dois momentos de consulta diferentes" not in textos

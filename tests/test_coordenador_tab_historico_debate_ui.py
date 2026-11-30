# -*- coding: utf-8 -*-
"""Fase E (pedido do Rodrigo, docs/auditoria-valuation-autonomo-cenarios-
20261130.md) - exposição mínima na UI do histórico consultável de
debate (data/coordenador_central/historico_debate.py):
ui/coordenador_tab.py:_render_historico_bear_case/_render_historico_divergencia.

Mesmo padrão de captura de tests/test_coordenador_tab_divergencia_comite.py
e tests/test_coordenador_tab_cards_especialistas.py: patch.object(tab.st,
...) - nenhuma chamada real ao Supabase (historico_debate_ticker é
sempre mockado aqui; o teste de agregação de verdade mora em
tests/test_historico_debate.py)."""
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import ui.coordenador_tab as tab


def _capturar_caption(fn, *args, **kwargs):
    captions = []
    with patch.object(tab.st, "caption", side_effect=lambda *a, **k: captions.append(str(a[0]) if a else "")):
        fn(*args, **kwargs)
    return captions


# ============================================================
# _render_historico_bear_case
# ============================================================

def test_sem_ticker_nao_renderiza_nada():
    with patch.object(tab, "historico_debate_ticker") as mock_hist:
        captions = _capturar_caption(tab._render_historico_bear_case, None)
    assert captions == []
    mock_hist.assert_not_called()


def test_historico_indisponivel_none_nao_renderiza_nada():
    with patch.object(tab, "historico_debate_ticker", return_value=None):
        captions = _capturar_caption(tab._render_historico_bear_case, "PETR4")
    assert captions == []


def test_historico_insuficiente_mostra_ausencia_explicita_sem_fracao():
    historico = {
        "bear_case": {
            "n_analises_com_parecer": 1, "n_com_material": 1, "n_sem_material": 0,
            "suficiente": False, "minimo_necessario": 3,
        },
    }
    with patch.object(tab, "historico_debate_ticker", return_value=historico):
        captions = _capturar_caption(tab._render_historico_bear_case, "PETR4")
    assert len(captions) == 1
    assert "ainda não há base suficiente" in captions[0]
    assert "1 análise" in captions[0]
    assert "mínimo de 3" in captions[0]
    # nunca uma proporção "N de M" fabricada nesse caminho - é o caminho de
    # ausência explícita, não de proporção (a mensagem de proporção real só
    # existe no caminho `suficiente=True`, testado separadamente abaixo).
    assert "1 de 1" not in captions[0]


def test_historico_suficiente_mostra_proporcao_real():
    historico = {
        "bear_case": {
            "n_analises_com_parecer": 10, "n_com_material": 4, "n_sem_material": 6,
            "suficiente": True, "minimo_necessario": 3,
        },
    }
    with patch.object(tab, "historico_debate_ticker", return_value=historico):
        captions = _capturar_caption(tab._render_historico_bear_case, "PETR4")
    assert len(captions) == 1
    assert "4 de 10" in captions[0]


def test_excecao_na_consulta_nao_derruba_a_tela():
    with patch.object(tab, "historico_debate_ticker", side_effect=RuntimeError("boom")):
        captions = _capturar_caption(tab._render_historico_bear_case, "PETR4")
    assert captions == []


# ============================================================
# _render_historico_divergencia
# ============================================================

def test_divergencia_sem_ticker_nao_renderiza_nada():
    with patch.object(tab, "historico_debate_ticker") as mock_hist:
        captions = _capturar_caption(tab._render_historico_divergencia, None)
    assert captions == []
    mock_hist.assert_not_called()


def test_divergencia_historico_insuficiente():
    historico = {
        "divergencia_comite": {
            "n_analises_com_calculo": 2, "n_divergente": 1, "n_convergente": 1,
            "suficiente": False, "minimo_necessario": 3,
        },
    }
    with patch.object(tab, "historico_debate_ticker", return_value=historico):
        captions = _capturar_caption(tab._render_historico_divergencia, "PETR4")
    assert len(captions) == 1
    assert "ainda não há base suficiente" in captions[0]


def test_divergencia_historico_suficiente_mostra_proporcao():
    historico = {
        "divergencia_comite": {
            "n_analises_com_calculo": 8, "n_divergente": 3, "n_convergente": 5,
            "suficiente": True, "minimo_necessario": 3,
        },
    }
    with patch.object(tab, "historico_debate_ticker", return_value=historico):
        captions = _capturar_caption(tab._render_historico_divergencia, "PETR4")
    assert len(captions) == 1
    assert "3 de 8" in captions[0]


# ============================================================
# Integração: render_consolidado só chama o histórico do Bear Case na
# aba do Bear Case, nunca nas dos outros especialistas - e
# _render_divergencia_comite recebe o ticker certo vindo do consolidado.
# ============================================================

def test_render_consolidado_aciona_historico_bear_case_so_na_aba_dele():
    analistas = [
        {"id": "market_researcher", "nome": "Market Researcher", "recomendacao": "COMPRA"},
        {"id": "bear_case", "nome": "Bear Case Analyst", "recomendacao": "INSUFICIENTE"},
    ]
    consolidado = {
        "ticker": "PETR4",
        "pareceres_analistas": {"analistas": analistas},
        "sinal_comite": {}, "confianca": {}, "divergencias": {}, "conclusao": [], "pontos_atencao": [],
        "evidencias": [], "visao_especialistas": {},
    }

    class _FakeTab:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    with patch.object(tab, "_render_cabecalho_decisao"), \
         patch.object(tab.st, "markdown"), \
         patch.object(tab.st, "tabs", return_value=[_FakeTab(), _FakeTab()]), \
         patch.object(tab, "_render_parecer_analista") as mock_parecer, \
         patch.object(tab, "_render_historico_bear_case") as mock_hist_bear, \
         patch.object(tab, "_render_sintese_final"), \
         patch.object(tab, "divisor"), patch.object(tab, "subtitulo"):
        tab.render_consolidado(consolidado)

    assert mock_parecer.call_count == 2
    mock_hist_bear.assert_called_once_with("PETR4")


def test_render_sintese_final_passa_ticker_do_consolidado_pra_divergencia():
    consolidado = {
        "ticker": "VALE3",
        "conclusao": [], "pontos_atencao": [], "evidencias": [], "visao_especialistas": {},
        "divergencias": {
            "entre_analistas_comite": {
                "n_analistas_comparados": 2, "categorias": {}, "divergente": True, "resumo": "r",
            },
        },
    }
    with patch.object(tab, "_render_divergencia_comite") as mock_div, \
         patch.object(tab, "subtitulo"):
        tab._render_sintese_final(consolidado)
    mock_div.assert_called_once()
    args = mock_div.call_args.args
    assert args[1] == "VALE3"

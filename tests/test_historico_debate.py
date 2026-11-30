# -*- coding: utf-8 -*-
"""Fase E (pedido do Rodrigo, docs/auditoria-valuation-autonomo-cenarios-
20261130.md, seções 1.8/2.7/4) - histórico consultável de debate do
Comitê: data/coordenador_central/historico_debate.py.

Puramente leitura/agregação sobre coordenador_analises.resultado (jsonb) -
nenhuma coluna/tabela nova, nenhum motor de cálculo novo. Este teste
nunca toca o Supabase de verdade: patch.object em
historico_debate.listar_analises_por_ticker (mesma referência importada
pelo módulo), devolvendo linhas no formato real de
persistencia.listar_analises_por_ticker (select("*") sobre
coordenador_analises) - cada "resultado" no formato real que
data/coordenador_central/consolidacao.py:consolidar() devolve (ver
pareceres.py:_parecer_bear_case e consolidacao.py:
_divergencia_entre_analistas_comite, confirmados lendo o código antes
de escrever este teste)."""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.coordenador_central import historico_debate as hd


@pytest.fixture(autouse=True)
def _limpa_cache_historico_debate():
    """historico_debate_ticker ganhou `@st.cache_data(ttl=90,
    show_spinner=False)` na revisão da PR #381 (Fase E) - achado real:
    _render_historico_bear_case e _render_historico_divergencia
    (ui/coordenador_tab.py) chamavam a função 2-4x por render pro MESMO
    ticker, cada chamada disparando uma consulta redundante ao
    Supabase. Sem limpar o cache entre testes (mesmo padrão de
    tests/test_cvm.py:_limpar_cache_fca_ipe e
    tests/test_earnings_editorial.py:_limpa_cache), os muitos testes
    abaixo que chamam hd.historico_debate_ticker("PETR4") com mocks
    DIFERENTES por teste colidiriam no mesmo cache key (ticker, limite)
    e um teste veria o resultado cacheado do teste anterior."""
    hd.historico_debate_ticker.clear()
    yield
    hd.historico_debate_ticker.clear()


def _linha(resultado, iniciado_em="2026-11-01T00:00:00Z", status="CONCLUIDA"):
    return {
        "id": "x", "ticker": "PETR4", "status": status,
        "iniciado_em": iniciado_em, "resultado": resultado,
    }


def _resultado(bear_case_recomendacao=None, divergente=None, sem_bear_case=False):
    """Monta um `resultado` consolidado minimalista, só com os 2 campos
    que historico_debate.py de fato lê (pareceres_analistas.analistas e
    divergencias.entre_analistas_comite) - formato real confirmado em
    data/coordenador_central/pareceres.py:montar_pareceres e
    consolidacao.py:consolidar."""
    analistas = []
    if not sem_bear_case:
        analistas.append({"id": "bear_case", "nome": "Bear Case Analyst", "recomendacao": bear_case_recomendacao})
    divergencia = None
    if divergente is not None:
        divergencia = {
            "n_analistas_comparados": 2, "categorias": {}, "divergente": divergente,
            "resumo": "resumo real",
        }
    return {
        "ticker": "PETR4",
        "pareceres_analistas": {"analistas": analistas},
        "divergencias": {"entre_analistas_comite": divergencia},
    }


def _patched(valor_retorno=None, side_effect=None):
    if side_effect is not None:
        return patch.object(hd, "listar_analises_por_ticker", side_effect=side_effect)
    return patch.object(hd, "listar_analises_por_ticker", return_value=valor_retorno)


# ============================================================
# Contrato None vs. [] (mesma convenção de persistencia.py)
# ============================================================

def test_ticker_vazio_devolve_none_sem_consultar():
    with patch.object(hd, "listar_analises_por_ticker") as mock_listar:
        assert hd.historico_debate_ticker("") is None
        assert hd.historico_debate_ticker(None) is None
    mock_listar.assert_not_called()


def test_supabase_indisponivel_devolve_none():
    with _patched(None):
        assert hd.historico_debate_ticker("PETR4") is None


def test_ticker_nunca_analisado_devolve_dict_com_zeros_e_insuficiente():
    with _patched([]):
        historico = hd.historico_debate_ticker("PETR4")
    assert historico is not None
    assert historico["n_analises_lidas"] == 0
    assert historico["n_resultados_validos"] == 0
    assert historico["bear_case"]["n_analises_com_parecer"] == 0
    assert historico["bear_case"]["suficiente"] is False
    assert historico["divergencia_comite"]["n_analises_com_calculo"] == 0
    assert historico["divergencia_comite"]["suficiente"] is False


def test_listar_falha_com_excecao_devolve_none_nunca_lanca():
    with _patched(side_effect=RuntimeError("timeout")):
        assert hd.historico_debate_ticker("PETR4") is None


# ============================================================
# Linhas sem resultado consolidado (EM_ANDAMENTO / fallback mínimo de
# concluir_analise) - nunca contam em nenhum dos 2 sinais.
# ============================================================

def test_linha_sem_resultado_e_ignorada_nao_conta_como_zero():
    linhas = [
        _linha(None, status="EM_ANDAMENTO"),
        _linha(_resultado(bear_case_recomendacao="CASO CONTRÁRIO MONTADO", divergente=False)),
        _linha(_resultado(bear_case_recomendacao="INSUFICIENTE", divergente=False)),
        _linha(_resultado(bear_case_recomendacao="INSUFICIENTE", divergente=False)),
    ]
    with _patched(linhas):
        historico = hd.historico_debate_ticker("PETR4")
    assert historico["n_analises_lidas"] == 4
    assert historico["n_resultados_validos"] == 3
    assert historico["bear_case"]["n_analises_com_parecer"] == 3


# ============================================================
# Histórico insuficiente (< N_MINIMO_ANALISES_BEAR_CASE/DIVERGENCIA) -
# nunca uma conclusão fabricada com amostra de 1-2.
# ============================================================

def test_historico_insuficiente_bear_case_com_2_analises_marca_nao_suficiente():
    assert hd.N_MINIMO_ANALISES_BEAR_CASE >= 3  # documentação do contrato - nunca baixa pra <3 sem decisão explícita
    linhas = [
        _linha(_resultado(bear_case_recomendacao="CASO CONTRÁRIO MONTADO", divergente=True)),
        _linha(_resultado(bear_case_recomendacao="INSUFICIENTE", divergente=True)),
    ]
    with _patched(linhas):
        historico = hd.historico_debate_ticker("PETR4")
    assert historico["bear_case"]["n_analises_com_parecer"] == 2
    assert historico["bear_case"]["suficiente"] is False
    assert historico["bear_case"]["minimo_necessario"] == hd.N_MINIMO_ANALISES_BEAR_CASE
    assert historico["divergencia_comite"]["suficiente"] is False


# ============================================================
# Histórico suficiente: conta material/sem material e
# divergente/convergente corretamente.
# ============================================================

def test_historico_suficiente_conta_bear_case_e_divergencia_corretamente():
    linhas = [
        _linha(_resultado(bear_case_recomendacao="CASO CONTRÁRIO MONTADO", divergente=True)),
        _linha(_resultado(bear_case_recomendacao="CASO CONTRÁRIO MONTADO", divergente=False)),
        _linha(_resultado(bear_case_recomendacao="INSUFICIENTE", divergente=True)),
        _linha(_resultado(bear_case_recomendacao="INSUFICIENTE", divergente=False)),
    ]
    with _patched(linhas):
        historico = hd.historico_debate_ticker("PETR4")
    bear = historico["bear_case"]
    assert bear["n_analises_com_parecer"] == 4
    assert bear["n_com_material"] == 2
    assert bear["n_sem_material"] == 2
    assert bear["suficiente"] is True

    div = historico["divergencia_comite"]
    assert div["n_analises_com_calculo"] == 4
    assert div["n_divergente"] == 2
    assert div["n_convergente"] == 2
    assert div["suficiente"] is True


# ============================================================
# Análises de antes da Fase D (sem o especialista Bear Case no payload) -
# nunca contam como "sem material"; só reduzem o denominador do Bear
# Case, nunca o de divergência (que já existia desde a PR #372).
# ============================================================

def test_analise_anterior_a_fase_d_sem_bear_case_nao_conta_como_sem_material():
    linhas = [
        _linha(_resultado(sem_bear_case=True, divergente=True)),  # pré-Fase D: sem bear_case, com divergência
        _linha(_resultado(bear_case_recomendacao="CASO CONTRÁRIO MONTADO", divergente=False)),
        _linha(_resultado(bear_case_recomendacao="CASO CONTRÁRIO MONTADO", divergente=False)),
        _linha(_resultado(bear_case_recomendacao="CASO CONTRÁRIO MONTADO", divergente=False)),
    ]
    with _patched(linhas):
        historico = hd.historico_debate_ticker("PETR4")
    bear = historico["bear_case"]
    # só as 3 análises que de fato tinham o Bear Case Analyst entram no denominador
    assert bear["n_analises_com_parecer"] == 3
    assert bear["n_com_material"] == 3
    assert bear["n_sem_material"] == 0

    div = historico["divergencia_comite"]
    # as 4 análises têm divergência calculada (inclusive a pré-Fase D)
    assert div["n_analises_com_calculo"] == 4
    assert div["n_divergente"] == 1
    assert div["n_convergente"] == 3


def test_resultado_sem_divergencia_calculada_none_nao_conta_em_nenhum_lado():
    """`entre_analistas_comite` é None quando < 2 especialistas
    comparáveis (ver consolidacao.py) - precisa continuar None aqui
    também, nunca "convergente" por omissão."""
    linhas = [_linha(_resultado(bear_case_recomendacao="INSUFICIENTE", divergente=None))]
    with _patched(linhas):
        historico = hd.historico_debate_ticker("PETR4")
    assert historico["divergencia_comite"]["n_analises_com_calculo"] == 0
    assert historico["divergencia_comite"]["n_divergente"] == 0
    assert historico["divergencia_comite"]["n_convergente"] == 0


def test_ticker_normalizado_para_maiusculo_antes_de_consultar():
    with _patched([]) as mocked:
        hd.historico_debate_ticker("petr4  ")
    assert mocked.call_args.args[0] == "PETR4" or mocked.call_args.kwargs.get("ticker") == "PETR4"


# ============================================================
# Cache (achado da revisão independente da PR #381 - Fase E): sem
# `@st.cache_data`, _render_historico_bear_case e
# _render_historico_divergencia (ui/coordenador_tab.py) disparavam 2-4
# consultas reais ao Supabase por render pro MESMO ticker, mesmo cada
# uma já computando os dois sinais internamente. Teste de regressão:
# 2 chamadas consecutivas com o mesmo ticker (mesmo dentro da mesma
# janela do TTL de 90s) resultam em 1 única chamada real a
# listar_analises_por_ticker.
# ============================================================

def test_chamadas_consecutivas_mesmo_ticker_batem_1_vez_no_supabase():
    linhas = [_linha(_resultado(bear_case_recomendacao="CASO CONTRÁRIO MONTADO", divergente=True))]
    with _patched(linhas) as mocked:
        primeiro = hd.historico_debate_ticker("PETR4")
        segundo = hd.historico_debate_ticker("PETR4")
        terceiro = hd.historico_debate_ticker("PETR4")
    assert mocked.call_count == 1  # só a 1a chamada bateu no Supabase - as outras vieram do cache
    assert primeiro == segundo == terceiro


def test_cache_e_por_ticker_tickers_diferentes_cada_um_bate_no_supabase():
    linhas_petr4 = [_linha(_resultado(bear_case_recomendacao="CASO CONTRÁRIO MONTADO", divergente=True))]
    with patch.object(hd, "listar_analises_por_ticker", side_effect=lambda ticker, limite=20: linhas_petr4 if ticker == "PETR4" else []) as mocked:
        hd.historico_debate_ticker("PETR4")
        hd.historico_debate_ticker("VALE3")
        hd.historico_debate_ticker("PETR4")  # repetido - não deve bater no Supabase de novo
    assert mocked.call_count == 2  # 1 por ticker distinto, nunca 1 por chamada


def test_cache_tem_ttl_configurado_em_90s_mesmo_padrao_do_resto_do_arquivo():
    """Não re-testa o mecanismo interno do Streamlit (já testado pelo
    próprio framework) - só documenta/trava o TTL escolhido, pro mesmo
    padrão de ui/visao_360_tab.py:_carregar_comite/_contexto_cacheado
    não divergir silenciosamente numa mudança futura."""
    assert hd.historico_debate_ticker._info.ttl == 90

# -*- coding: utf-8 -*-
"""Testes de jobs/research_premissas_lote.py - job incremental que chama
a extracao de premissas (data/research/resumir.py:obter_resumo) ja'
existente em lote, sob um teto pequeno/configuravel, priorizando o
universo de tickers que o Comite/Valuation ja' cobre
(config.IBOVESPA_SETORES). Mocka store/obter_resumo/config, nunca faz
chamada de rede/Supabase/Groq real."""
import os
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import jobs.research_premissas_lote as job


_UNIVERSO_TESTE = {"PETR4": "Petróleo e Gás", "VALE3": "Mineração e Siderurgia"}


# ============================================================
# _ticker_no_universo_coberto
# ============================================================

def test_ticker_no_universo_coberto_true_quando_qualquer_ticker_bate():
    with patch.object(job.config, "IBOVESPA_SETORES", _UNIVERSO_TESTE):
        assert job._ticker_no_universo_coberto(["XPTO3", "PETR4"]) is True


def test_ticker_no_universo_coberto_false_sem_nenhum_ticker_no_universo():
    with patch.object(job.config, "IBOVESPA_SETORES", _UNIVERSO_TESTE):
        assert job._ticker_no_universo_coberto(["XPTO3"]) is False


def test_ticker_no_universo_coberto_false_com_tickers_vazio_ou_none():
    with patch.object(job.config, "IBOVESPA_SETORES", _UNIVERSO_TESTE):
        assert job._ticker_no_universo_coberto([]) is False
        assert job._ticker_no_universo_coberto(None) is False


# ============================================================
# _teto_itens_por_execucao
# ============================================================

def test_teto_usa_padrao_sem_nenhuma_configuracao():
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("RESEARCH_PREMISSAS_LOTE_TETO", None)
        assert job._teto_itens_por_execucao() == job.TETO_ITENS_POR_EXECUCAO_PADRAO


def test_teto_le_variavel_de_ambiente():
    with patch.dict(os.environ, {"RESEARCH_PREMISSAS_LOTE_TETO": "7"}):
        assert job._teto_itens_por_execucao() == 7


def test_teto_valor_invalido_na_env_cai_pro_padrao():
    with patch.dict(os.environ, {"RESEARCH_PREMISSAS_LOTE_TETO": "abc"}):
        assert job._teto_itens_por_execucao() == job.TETO_ITENS_POR_EXECUCAO_PADRAO


# ============================================================
# _selecionar_pendentes
# ============================================================

def _item(link, tickers=None, data="2026-12-01", casa="Nord Research"):
    return {"link": link, "casa": casa, "titulo": f"titulo {link}", "tipo": "ACOES",
            "tickers": tickers or [], "data": data}


def test_selecionar_pendentes_devolve_none_se_itens_por_tipo_falhar():
    with patch.object(job.store, "listar_itens_por_tipo", return_value=None), \
         patch.object(job.store, "listar_links_premissas_existentes", return_value=set()):
        selecionados, stats = job._selecionar_pendentes(10)
    assert selecionados is None


def test_selecionar_pendentes_devolve_none_se_links_existentes_falhar():
    with patch.object(job.store, "listar_itens_por_tipo", return_value=[_item("https://x/1")]), \
         patch.object(job.store, "listar_links_premissas_existentes", return_value=None):
        selecionados, stats = job._selecionar_pendentes(10)
    assert selecionados is None


def test_selecionar_pendentes_exclui_links_ja_com_premissas():
    itens = [_item("https://x/1"), _item("https://x/2")]
    with patch.object(job.store, "listar_itens_por_tipo", return_value=itens), \
         patch.object(job.store, "listar_links_premissas_existentes", return_value={"https://x/1"}):
        selecionados, stats = job._selecionar_pendentes(10)
    assert [it["link"] for it in selecionados] == ["https://x/2"]
    assert stats["candidatos_acoes"] == 2
    assert stats["com_premissas_ja"] == 1
    assert stats["pendentes_total"] == 1


# ------------------------------------------------------------
# Regressao 2026-12-17 (auditoria m3-research-premissas-vazio secao 3):
# _selecionar_pendentes so' CONSOME o conjunto devolvido por
# store.listar_links_premissas_existentes - a distincao "linha rica" vs
# "linha esvaziada por cota" vive em store.py (ver
# tests/test_research_store_premissas_lote.py pro detalhe da logica).
# Os testes abaixo confirmam que o JOB reage corretamente aos 2 formatos
# desse conjunto (com e sem o link esvaziado por cota incluso), sem
# reimplementar nem contornar a distincao.
# ------------------------------------------------------------

def test_selecionar_pendentes_trata_link_com_linha_rica_como_feito():
    # (a) link com linha rica/verificada: store ja' devolve esse link
    # DENTRO do conjunto "existentes" (porque _linha_vazia_por_cota ->
    # False pra conteudo real) - o job precisa continuar excluindo,
    # nunca reprocessar um link ja' verificado de verdade.
    itens = [_item("https://x/rica"), _item("https://x/pendente")]
    with patch.object(job.store, "listar_itens_por_tipo", return_value=itens), \
         patch.object(job.store, "listar_links_premissas_existentes", return_value={"https://x/rica"}):
        selecionados, stats = job._selecionar_pendentes(10)
    assert [it["link"] for it in selecionados] == ["https://x/pendente"]
    assert stats["com_premissas_ja"] == 1


def test_selecionar_pendentes_volta_a_selecionar_link_esvaziado_por_cota():
    # (b) link com linha esvaziada por cota: store (apos a correcao) NAO
    # inclui mais esse link no conjunto "existentes" - o job precisa
    # voltar a selecionar esse link pra reprocessamento, como se
    # nenhuma linha existisse ainda pra ele.
    itens = [_item("https://x/vazia-por-cota"), _item("https://x/ja-rica")]
    with patch.object(job.store, "listar_itens_por_tipo", return_value=itens), \
         patch.object(job.store, "listar_links_premissas_existentes", return_value={"https://x/ja-rica"}):
        selecionados, stats = job._selecionar_pendentes(10)
    assert [it["link"] for it in selecionados] == ["https://x/vazia-por-cota"]
    assert stats["pendentes_total"] == 1


def test_selecionar_pendentes_prioriza_universo_coberto_depois_mais_recente():
    itens = [
        _item("https://x/fora-novo", tickers=["XPTO3"], data="2026-12-10"),
        _item("https://x/coberto-antigo", tickers=["PETR4"], data="2026-11-01"),
        _item("https://x/coberto-novo", tickers=["VALE3"], data="2026-12-05"),
        _item("https://x/fora-antigo", tickers=["XPTO3"], data="2026-01-01"),
    ]
    with patch.object(job.config, "IBOVESPA_SETORES", _UNIVERSO_TESTE), \
         patch.object(job.store, "listar_itens_por_tipo", return_value=itens), \
         patch.object(job.store, "listar_links_premissas_existentes", return_value=set()):
        selecionados, _ = job._selecionar_pendentes(10)
    assert [it["link"] for it in selecionados] == [
        "https://x/coberto-novo", "https://x/coberto-antigo",
        "https://x/fora-novo", "https://x/fora-antigo",
    ]


def test_selecionar_pendentes_respeita_o_teto():
    itens = [_item(f"https://x/{i}") for i in range(5)]
    with patch.object(job.store, "listar_itens_por_tipo", return_value=itens), \
         patch.object(job.store, "listar_links_premissas_existentes", return_value=set()):
        selecionados, _ = job._selecionar_pendentes(2)
    assert len(selecionados) == 2


# ============================================================
# executar
# ============================================================

def test_executar_sem_groq_api_key_cancela_sem_selecionar_nem_chamar_obter_resumo():
    with patch.object(job.config, "obter_credenciais_groq", return_value=(None, "modelo")), \
         patch.object(job, "_selecionar_pendentes") as mock_selecionar, \
         patch.object(job, "obter_resumo") as mock_obter_resumo:
        resultado = job.executar(teto=5)
    assert resultado["erro"] == "sem_credencial"
    assert resultado["groq_configurado"] is False
    mock_selecionar.assert_not_called()
    mock_obter_resumo.assert_not_called()


def test_executar_supabase_indisponivel_na_selecao_cancela():
    with patch.object(job.config, "obter_credenciais_groq", return_value=("chave", "modelo")), \
         patch.object(job, "_selecionar_pendentes", return_value=(None, {"candidatos_acoes": 0, "com_premissas_ja": 0, "pendentes_total": 0})), \
         patch.object(job, "obter_resumo") as mock_obter_resumo:
        resultado = job.executar(teto=5)
    assert resultado["erro"] == "supabase_indisponivel"
    mock_obter_resumo.assert_not_called()


def test_executar_fluxo_feliz_conta_processados_premissas_novas_e_falhas():
    itens = [_item("https://x/1"), _item("https://x/2"), _item("https://x/3")]
    resultados_obter_resumo = [
        {"resumo": "resumo 1", "motivo_indisponivel": None},
        {"resumo": None, "motivo_indisponivel": "cota"},
        {"resumo": "resumo 3", "motivo_indisponivel": None},
    ]
    # 1a chamada (dentro de _selecionar_pendentes, via patch direto abaixo
    # não passa por store de verdade); 2a chamada (confirmação pós-
    # processamento) devolve os links 1 e 3 como novos em research_premissas
    # (o item 2 falhou, nunca gerou premissa).
    with patch.object(job.config, "obter_credenciais_groq", return_value=("chave", "modelo")), \
         patch.object(job, "_selecionar_pendentes", return_value=(itens, {"candidatos_acoes": 3, "com_premissas_ja": 0, "pendentes_total": 3})), \
         patch.object(job, "obter_resumo", side_effect=resultados_obter_resumo) as mock_obter_resumo, \
         patch.object(job.store, "listar_links_premissas_existentes", return_value={"https://x/1", "https://x/3"}), \
         patch.object(job.time, "sleep") as mock_sleep:
        resultado = job.executar(teto=5)
    assert resultado["processados"] == 3
    assert resultado["falhas"] == 1
    assert resultado["motivos_falha"] == {"cota": 1}
    assert resultado["premissas_novas"] == 2
    assert mock_obter_resumo.call_count == 3
    # pausa SO' entre itens (nunca antes do primeiro) - 3 itens => 2 pausas
    assert mock_sleep.call_count == 2


def test_executar_excecao_em_um_item_nao_aborta_os_demais():
    itens = [_item("https://x/1"), _item("https://x/2")]
    with patch.object(job.config, "obter_credenciais_groq", return_value=("chave", "modelo")), \
         patch.object(job, "_selecionar_pendentes", return_value=(itens, {"candidatos_acoes": 2, "com_premissas_ja": 0, "pendentes_total": 2})), \
         patch.object(job, "obter_resumo", side_effect=[Exception("boom"), {"resumo": "ok", "motivo_indisponivel": None}]), \
         patch.object(job.store, "listar_links_premissas_existentes", return_value={"https://x/2"}), \
         patch.object(job.time, "sleep"):
        resultado = job.executar(teto=5)
    assert resultado["processados"] == 2
    assert resultado["falhas"] == 1
    assert resultado["motivos_falha"] == {"excecao": 1}
    assert resultado["premissas_novas"] == 1


def test_espacamento_usa_padrao_sem_nenhuma_configuracao():
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("RESEARCH_PREMISSAS_LOTE_ESPACAMENTO_S", None)
        assert job._espacamento_entre_itens_s() == job.ESPACAMENTO_ENTRE_ITENS_S_PADRAO


def test_espacamento_le_variavel_de_ambiente_incluindo_zero():
    with patch.dict(os.environ, {"RESEARCH_PREMISSAS_LOTE_ESPACAMENTO_S": "0"}):
        assert job._espacamento_entre_itens_s() == 0
    with patch.dict(os.environ, {"RESEARCH_PREMISSAS_LOTE_ESPACAMENTO_S": "5"}):
        assert job._espacamento_entre_itens_s() == 5


def test_executar_confirmacao_pos_processamento_falha_premissas_novas_e_none():
    itens = [_item("https://x/1")]
    with patch.object(job.config, "obter_credenciais_groq", return_value=("chave", "modelo")), \
         patch.object(job, "_selecionar_pendentes", return_value=(itens, {"candidatos_acoes": 1, "com_premissas_ja": 0, "pendentes_total": 1})), \
         patch.object(job, "obter_resumo", return_value={"resumo": "ok", "motivo_indisponivel": None}), \
         patch.object(job.store, "listar_links_premissas_existentes", return_value=None):
        resultado = job.executar(teto=5)
    assert resultado["premissas_novas"] is None
    assert "erro" not in resultado


def test_executar_usa_extrator_especifico_da_casa_quando_existe():
    extrator_falso = lambda link: ("texto", None)
    item = _item("https://x/xp", casa="XP Investimentos")
    with patch.object(job, "_EXTRATOR_POR_CASA", {"XP Investimentos": extrator_falso}), \
         patch.object(job.config, "obter_credenciais_groq", return_value=("chave", "modelo")), \
         patch.object(job, "_selecionar_pendentes", return_value=([item], {"candidatos_acoes": 1, "com_premissas_ja": 0, "pendentes_total": 1})), \
         patch.object(job, "obter_resumo", return_value={"resumo": "ok", "motivo_indisponivel": None}) as mock_obter_resumo, \
         patch.object(job.store, "listar_links_premissas_existentes", return_value={"https://x/xp"}):
        job.executar(teto=5)
    kwargs = mock_obter_resumo.call_args.kwargs
    assert kwargs["extrator_texto"] is extrator_falso

# -*- coding: utf-8 -*-
"""Testes de data/research/store.py:listar_itens_por_tipo e
listar_links_premissas_existentes - consultas novas usadas por
jobs/research_premissas_lote.py pra selecionar candidatos a extracao de
premissas em lote (join por link feito em memoria, ver docstring das
duas funcoes). Mocka obter_cliente, nunca faz chamada de rede/banco
real."""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import data.research.store as store_mod


class _Resposta:
    def __init__(self, data):
        self.data = data


# ============================================================
# listar_itens_por_tipo
# ============================================================

def test_listar_itens_por_tipo_banco_indisponivel_devolve_none():
    with patch.object(store_mod, "obter_cliente", return_value=None):
        assert store_mod.listar_itens_por_tipo("ACOES") is None


def test_listar_itens_por_tipo_filtra_por_tipo_exato():
    linhas = [{"link": "https://x/1", "casa": "Nord Research", "titulo": "t1",
               "tipo": "ACOES", "tickers": ["WEGE3"], "data": "2026-12-01"}]
    cliente = MagicMock()
    consulta = cliente.table.return_value.select.return_value.eq.return_value.range.return_value
    consulta.execute.return_value = _Resposta(linhas)
    with patch.object(store_mod, "obter_cliente", return_value=cliente):
        resultado = store_mod.listar_itens_por_tipo("ACOES")
    assert resultado == linhas
    cliente.table.assert_called_with("research_itens")
    cliente.table.return_value.select.return_value.eq.assert_called_with("tipo", "ACOES")


def test_listar_itens_por_tipo_pagina_ate_a_ultima_pagina_incompleta():
    pagina_cheia = [{"link": f"https://x/{i}", "casa": "X", "titulo": "t",
                      "tipo": "ACOES", "tickers": [], "data": "2026-12-01"}
                     for i in range(store_mod._TAMANHO_PAGINA_LOTE)]
    pagina_final = [{"link": "https://x/ultimo", "casa": "X", "titulo": "t",
                      "tipo": "ACOES", "tickers": [], "data": "2026-12-01"}]
    cliente = MagicMock()
    consulta = cliente.table.return_value.select.return_value.eq.return_value.range.return_value
    consulta.execute.side_effect = [_Resposta(pagina_cheia), _Resposta(pagina_final)]
    with patch.object(store_mod, "obter_cliente", return_value=cliente):
        resultado = store_mod.listar_itens_por_tipo("ACOES")
    assert len(resultado) == store_mod._TAMANHO_PAGINA_LOTE + 1
    assert consulta.execute.call_count == 2


def test_listar_itens_por_tipo_excecao_devolve_none():
    cliente = MagicMock()
    consulta = cliente.table.return_value.select.return_value.eq.return_value.range.return_value
    consulta.execute.side_effect = Exception("falha de rede")
    with patch.object(store_mod, "obter_cliente", return_value=cliente):
        assert store_mod.listar_itens_por_tipo("ACOES") is None


# ============================================================
# listar_links_premissas_existentes
# ============================================================

def test_listar_links_premissas_existentes_banco_indisponivel_devolve_none():
    with patch.object(store_mod, "obter_cliente", return_value=None):
        assert store_mod.listar_links_premissas_existentes() is None


def test_listar_links_premissas_existentes_devolve_set_de_links():
    linhas = [{"link": "https://x/1"}, {"link": "https://x/2"}, {"link": "https://x/1"}]
    cliente = MagicMock()
    consulta = cliente.table.return_value.select.return_value.range.return_value
    consulta.execute.return_value = _Resposta(linhas)
    with patch.object(store_mod, "obter_cliente", return_value=cliente):
        resultado = store_mod.listar_links_premissas_existentes()
    assert resultado == {"https://x/1", "https://x/2"}
    cliente.table.assert_called_with("research_premissas")


def test_listar_links_premissas_existentes_vazio_devolve_set_vazio():
    cliente = MagicMock()
    consulta = cliente.table.return_value.select.return_value.range.return_value
    consulta.execute.return_value = _Resposta([])
    with patch.object(store_mod, "obter_cliente", return_value=cliente):
        assert store_mod.listar_links_premissas_existentes() == set()


def test_listar_links_premissas_existentes_excecao_devolve_none():
    cliente = MagicMock()
    consulta = cliente.table.return_value.select.return_value.range.return_value
    consulta.execute.side_effect = Exception("falha de rede")
    with patch.object(store_mod, "obter_cliente", return_value=cliente):
        assert store_mod.listar_links_premissas_existentes() is None


def test_listar_links_premissas_existentes_consulta_colunas_de_conteudo():
    """Correcao 2026-12-17 (auditoria m3-research-premissas-vazio): a
    consulta agora precisa trazer premissas/projecoes/riscos (nao so'
    'link') pra poder distinguir linha rica de linha esvaziada por
    cota - ver _linha_vazia_por_cota."""
    cliente = MagicMock()
    consulta = cliente.table.return_value.select.return_value.range.return_value
    consulta.execute.return_value = _Resposta([])
    with patch.object(store_mod, "obter_cliente", return_value=cliente):
        store_mod.listar_links_premissas_existentes()
    cliente.table.return_value.select.assert_called_with("link,premissas,projecoes,riscos")


# ============================================================
# _linha_vazia_por_cota / listar_links_premissas_existentes -
# distincao rica vs esvaziada por cota (auditoria 2026-12-16, correcao
# 2026-12-17: ver docs/auditoria-fase3-integrada-m3-research-premissas-
# vazio-20261216.md secao 3 - uma linha esvaziada pelo gate de
# verificacao batendo em cota nunca pode ficar marcada como "concluida"
# pra sempre).
# ============================================================

_MOTIVO_COTA = "verificacao por IA indisponivel nesta geracao (cota) - nunca persiste sem gate"


def _linha(link, premissas=None, projecoes=None, riscos=None):
    return {"link": link, "premissas": premissas or [], "projecoes": projecoes or {}, "riscos": riscos or []}


def test_linha_vazia_por_cota_false_quando_ha_conteudo_real_em_premissas():
    # (a) link com linha RICA (pelo menos 1 premissa verificada de
    # verdade) - nunca tratado como vazio, mesmo que o '_gate' exista e
    # tenha outras entradas rejeitadas por cota ao lado da verificada.
    linha = _linha(
        "https://x/rica", premissas=["expansao de capacidade conclui em 2027"],
        projecoes={"_gate": {
            "premissas": [{"texto": "expansao de capacidade conclui em 2027", "status": "VERIFICADA", "motivo": None, "citacao": "..."}],
            "projecoes": {}, "riscos": [],
        }},
    )
    assert store_mod._linha_vazia_por_cota(linha) is False


def test_linha_vazia_por_cota_false_quando_ha_conteudo_real_em_projecoes_ou_riscos():
    assert store_mod._linha_vazia_por_cota(_linha("https://x/p", projecoes={"receita": "cresce 10% em 2026"})) is False
    assert store_mod._linha_vazia_por_cota(_linha("https://x/r", riscos=["alta de insumos pode comprimir margem"])) is False


def test_linha_vazia_por_cota_true_quando_gate_rejeitou_tudo_por_cota():
    # (b) link com linha esvaziada por cota - TODAS as afirmacoes
    # submetidas ao gate foram rejeitadas pelo motivo exato de falha
    # temporaria de verificacao (nao por conteudo real) - deve voltar a
    # ser tratado como pendente.
    linha = _linha(
        "https://x/vazia-cota",
        projecoes={"_gate": {
            "premissas": [{"texto": "p1", "status": "NAO_SUSTENTADA", "motivo": _MOTIVO_COTA, "citacao": None}],
            "projecoes": {"receita": {"texto": "proj1", "status": "NAO_SUSTENTADA", "motivo": _MOTIVO_COTA, "citacao": None}},
            "riscos": [{"texto": "r1", "status": "NAO_SUSTENTADA", "motivo": _MOTIVO_COTA, "citacao": None}],
        }},
    )
    assert store_mod._linha_vazia_por_cota(linha) is True


def test_linha_vazia_por_cota_false_quando_gate_nunca_rodou():
    # (c) comportamento existente preservado: linha sem nenhuma
    # premissa/projecao/risco extraido (ex: ACOES so' com preco_alvo/
    # recomendacao, ou LIVE sem estrutura) nunca teve '_gate' - sem
    # sinal confiavel de cota, continua tratada como concluida, igual a
    # antes desta correcao.
    assert store_mod._linha_vazia_por_cota(_linha("https://x/sem-gate")) is False


def test_linha_vazia_por_cota_false_quando_pelo_menos_uma_rejeicao_e_de_conteudo_real():
    # rejeicao REAL (citacao fabricada) ao lado de uma rejeicao por cota -
    # nunca reabre so' porque PARTE do motivo foi cota; uma rejeicao de
    # conteudo genuina já encontrada não pode virar reprocessamento
    # infinito.
    linha = _linha(
        "https://x/mista",
        projecoes={"_gate": {
            "premissas": [
                {"texto": "p1", "status": "NAO_SUSTENTADA", "motivo": _MOTIVO_COTA, "citacao": None},
                {
                    "texto": "p2", "status": "NAO_SUSTENTADA", "citacao": None,
                    "motivo": 'a citação apontada pela verificação por IA não existe literalmente no texto-fonte (citação fabricada)',
                },
            ],
            "projecoes": {}, "riscos": [],
        }},
    )
    assert store_mod._linha_vazia_por_cota(linha) is False


def test_listar_links_premissas_existentes_exclui_link_esvaziado_por_cota():
    linhas = [
        _linha("https://x/rica", premissas=["p real"]),
        _linha("https://x/vazia-cota", projecoes={"_gate": {
            "premissas": [{"texto": "p1", "status": "NAO_SUSTENTADA", "motivo": _MOTIVO_COTA, "citacao": None}],
            "projecoes": {}, "riscos": [],
        }}),
    ]
    cliente = MagicMock()
    consulta = cliente.table.return_value.select.return_value.range.return_value
    consulta.execute.return_value = _Resposta(linhas)
    with patch.object(store_mod, "obter_cliente", return_value=cliente):
        resultado = store_mod.listar_links_premissas_existentes()
    assert resultado == {"https://x/rica"}

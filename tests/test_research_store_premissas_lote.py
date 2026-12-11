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

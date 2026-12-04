# -*- coding: utf-8 -*-
"""Testes de data/research/store.py:listar_itens_historico - le a tabela
research_itens_historico (versoes anteriores de itens de research
arquivadas por _versionar_antes_do_upsert, ver sql/research_itens_
historico.sql). Mocka obter_cliente, nunca faz chamada de rede/banco
real."""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import data.research.store as store_mod


class _Resposta:
    def __init__(self, data):
        self.data = data


def _cliente_com_resposta(linhas: list):
    cliente = MagicMock()
    consulta = cliente.table.return_value.select.return_value.overlaps.return_value.order.return_value
    consulta.execute.return_value = _Resposta(linhas)
    return cliente


def test_tickers_vazio_devolve_lista_vazia_sem_consultar_banco():
    with patch.object(store_mod, "obter_cliente") as mock_obter:
        assert store_mod.listar_itens_historico([]) == []
    mock_obter.assert_not_called()


def test_banco_indisponivel_devolve_none():
    with patch.object(store_mod, "obter_cliente", return_value=None):
        assert store_mod.listar_itens_historico(["WEGE3"]) is None


def test_consulta_real_com_overlaps_e_order_por_substituido_em_desc():
    linhas = [
        {"link": "https://x/1", "casa": "Nord Research", "titulo": "t1", "data": "2026-11-01",
         "recomendacao": "COMPRA", "preco_alvo": 50.0, "substituido_em": "2026-11-20T10:00:00Z",
         "tickers": ["WEGE3"]},
    ]
    cliente = _cliente_com_resposta(linhas)
    with patch.object(store_mod, "obter_cliente", return_value=cliente):
        resultado = store_mod.listar_itens_historico(["WEGE3"])
    assert resultado == linhas
    cliente.table.assert_called_with("research_itens_historico")
    cliente.table.return_value.select.return_value.overlaps.assert_called_with("tickers", ["WEGE3"])


def test_sem_nenhuma_versao_arquivada_devolve_lista_vazia():
    cliente = _cliente_com_resposta([])
    with patch.object(store_mod, "obter_cliente", return_value=cliente):
        assert store_mod.listar_itens_historico(["WEGE3"]) == []


def test_tabela_ausente_degrada_pra_lista_vazia_nunca_none():
    cliente = MagicMock()
    consulta = cliente.table.return_value.select.return_value.overlaps.return_value.order.return_value
    consulta.execute.side_effect = Exception(
        "Could not find the table 'public.research_itens_historico' in the schema cache (PGRST205)"
    )
    with patch.object(store_mod, "obter_cliente", return_value=cliente):
        assert store_mod.listar_itens_historico(["WEGE3"]) == []


def test_falha_real_diferente_de_tabela_ausente_devolve_none():
    cliente = MagicMock()
    consulta = cliente.table.return_value.select.return_value.overlaps.return_value.order.return_value
    consulta.execute.side_effect = Exception("connection refused")
    with patch.object(store_mod, "obter_cliente", return_value=cliente):
        assert store_mod.listar_itens_historico(["WEGE3"]) is None

# -*- coding: utf-8 -*-
"""Teste de que data/research/__init__.py:coletar_casa passa as metricas
reais (tempo_s/publicacoes_encontradas/documentos_extraidos/duplicidades,
auditoria de arquitetura Agente A 2026-11-12) pra registrar_tentativa -
complementa tests/test_research_instrumentacao.py (que cobre
execucao_ok/persistencia_ok/registros_novos, intocado aqui). Mocka
obter_relatorios/store.salvar_itens/registrar_tentativa, nunca faz
chamada de rede nem toca Supabase de verdade.

Uso: python -m pytest tests/test_research_coletar_casa_metricas.py"""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import data.research as research_mod


def _casa_fake(nome="Casa Fake", fonte="fonte-fake.com", itens=None, falha=False):
    return {
        "id": "fake", "nome": nome, "fonte": fonte,
        "obter_relatorios": lambda: (None if falha else (itens or [])),
    }


def test_sucesso_passa_tempo_s_e_publicacoes_encontradas():
    itens = [{"link": "https://x/1"}, {"link": "https://x/2"}]
    casa = _casa_fake(itens=itens)
    with patch.object(research_mod, "registrar_tentativa") as mock_reg, \
         patch.object(research_mod.store, "salvar_itens", return_value=(True, None)):
        research_mod.coletar_casa(casa)
    _, kwargs = mock_reg.call_args
    assert kwargs.get("tempo_s") is not None and kwargs["tempo_s"] >= 0
    assert kwargs.get("publicacoes_encontradas") == 2


def test_sucesso_com_persistencia_ok_conta_documentos_extraidos():
    itens = [{"link": "https://x/1"}]
    casa = _casa_fake(itens=itens)
    with patch.object(research_mod, "registrar_tentativa") as mock_reg, \
         patch.object(research_mod.store, "salvar_itens", return_value=(True, None)):
        research_mod.coletar_casa(casa)
    _, kwargs = mock_reg.call_args
    assert kwargs.get("documentos_extraidos") == 1


def test_persistencia_falha_documentos_extraidos_e_zero():
    """So' conta como 'extraido' o que foi IDENTIFICADO + persistido de
    verdade - achar a publicacao mas falhar ao salvar nunca conta como
    documento extraido (nivel de completude real, nao so' 'a fonte
    respondeu')."""
    itens = [{"link": "https://x/1"}, {"link": "https://x/2"}]
    casa = _casa_fake(itens=itens)
    with patch.object(research_mod, "registrar_tentativa") as mock_reg, \
         patch.object(research_mod.store, "salvar_itens", return_value=(False, None)):
        research_mod.coletar_casa(casa)
    _, kwargs = mock_reg.call_args
    assert kwargs.get("publicacoes_encontradas") == 2
    assert kwargs.get("documentos_extraidos") == 0


def test_duplicidade_dentro_do_lote_e_contada_e_reportada():
    itens = [
        {"link": "https://x/dup"}, {"link": "https://x/unico"}, {"link": "https://x/dup"},
    ]
    casa = _casa_fake(itens=itens)
    with patch.object(research_mod, "registrar_tentativa") as mock_reg, \
         patch.object(research_mod.store, "salvar_itens", return_value=(True, None)):
        research_mod.coletar_casa(casa)
    _, kwargs = mock_reg.call_args
    assert kwargs.get("duplicidades") == 1


def test_falha_na_fonte_passa_zeros_nas_metricas_de_volume():
    casa = _casa_fake(falha=True)
    with patch.object(research_mod, "registrar_tentativa") as mock_reg, \
         patch.object(research_mod.store, "salvar_itens") as mock_salvar:
        research_mod.coletar_casa(casa)
    mock_salvar.assert_not_called()
    _, kwargs = mock_reg.call_args
    assert kwargs.get("publicacoes_encontradas") == 0
    assert kwargs.get("documentos_extraidos") == 0
    assert kwargs.get("duplicidades") == 0
    assert kwargs.get("tempo_s") is not None


# ============================================================
# Falha TOTAL de versionamento (2o item do retorno de store.salvar_itens,
# auditoria 2026-11-26): antes ela morria num print no console e nunca
# chegava a registrar_tentativa. Agora entra como coleta `parcial` com o
# motivo real - a coleta em si continua sucesso (o upsert principal
# funcionou), so' deixa de ser reportada como 100% completa.
#
# O motivo vem no RETORNO da chamada, nunca de estado de modulo (revisao
# da PR #367): coletar_casa usa so' o que ESTA chamada devolveu, entao
# uma casa nunca reporta a falha de outra nem do CVM.
# ============================================================

def test_sem_falha_de_versionamento_nunca_marca_coleta_como_parcial():
    casa = _casa_fake(itens=[{"link": "https://x/1"}])
    with patch.object(research_mod, "registrar_tentativa") as mock_reg, \
         patch.object(research_mod.store, "salvar_itens", return_value=(True, None)):
        research_mod.coletar_casa(casa)
    _, kwargs = mock_reg.call_args
    assert kwargs.get("parcial") is False
    assert kwargs.get("erro") is None


def test_falha_total_de_versionamento_chega_a_registrar_tentativa():
    casa = _casa_fake(itens=[{"link": "https://x/1"}])
    motivo = "VERSIONAMENTO: consulta das versoes atuais falhou em 5/5 lote(s)"
    with patch.object(research_mod, "registrar_tentativa") as mock_reg, \
         patch.object(research_mod.store, "salvar_itens", return_value=(True, motivo)):
        qtd, ok = research_mod.coletar_casa(casa)
    # a coleta em si nao e' rebaixada: os itens foram encontrados e salvos
    assert (qtd, ok) == (1, True)
    _, kwargs = mock_reg.call_args
    assert kwargs.get("execucao_ok") is True
    assert kwargs.get("persistencia_ok") is True
    assert kwargs.get("parcial") is True
    assert kwargs.get("erro") == motivo


def test_falha_de_versionamento_de_uma_casa_nunca_vaza_pra_casa_seguinte():
    """Bug real achado na revisao da PR #367 (versao com estado global):
    a falha de uma coleta ficava guardada no modulo e a casa SEGUINTE a
    consumia como se fosse erro proprio. Com o motivo vindo no retorno,
    cada coleta so' reporta o que a propria chamada devolveu."""
    retornos = iter([(True, "VERSIONAMENTO: falhou na casa A"), (True, None)])
    registros = []

    def _registrar(*_a, **kwargs):
        registros.append(kwargs)

    with patch.object(research_mod, "registrar_tentativa", side_effect=_registrar), \
         patch.object(research_mod.store, "salvar_itens", side_effect=lambda _itens: next(retornos)):
        research_mod.coletar_casa(_casa_fake(nome="Casa A", itens=[{"link": "https://a/1"}]))
        research_mod.coletar_casa(_casa_fake(nome="Casa B", itens=[{"link": "https://b/1"}]))

    assert registros[0]["parcial"] is True
    assert registros[0]["erro"] == "VERSIONAMENTO: falhou na casa A"
    # Casa B teve coleta e versionamento normais - nada herdado da casa A.
    assert registros[1]["parcial"] is False
    assert registros[1]["erro"] is None


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))

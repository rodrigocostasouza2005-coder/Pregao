# -*- coding: utf-8 -*-
"""Teste de regressao do achado ALTO #2 em
docs/auditoria-research-news-refresh-20261210.md: o indicador "ultima
coleta" da aba RESEARCH (ultimas_coletas_formatadas, chamado por
ui/research_tab.py) lia so' store.ultima_coleta_em (research_itens) -
quando a retencao (RETENCAO_DIAS=5 em data/research/store.py) apaga
todos os itens de uma casa bloqueada ha' mais de 5 dias (ex: BTG Pactual
Research, bloqueio Akamai desde 2026-12-01), a funcao mostrava "nunca",
texto indistinguivel do caso real "essa casa nunca coletou nada".

Mocka store.ultima_coleta_em e data.research.__init__.obter_status
(coletores_status) - nunca faz chamada de rede nem toca Supabase de
verdade. Usa a lista real CASAS (so' le casa["id"]/casa["nome"]/
casa["disponivel"], nunca modifica).

Uso: python -m pytest tests/test_research_ultimas_coletas_formatadas.py"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import data.research as research_mod

_BTG_NOME = "BTG Pactual Research"
_BTG_ID = "btg"


def _casas_ativas_com_btg():
    casas_ativas = [c["id"] for c in research_mod.CASAS if c["ativa_por_padrao"]]
    assert _BTG_ID in casas_ativas, "fixture desta suite pressupoe BTG ativa_por_padrao=True"
    return casas_ativas


def test_casa_bloqueada_com_sucesso_historico_nao_mostra_nunca():
    """BTG: research_itens vazio (retencao ja apagou), mas
    coletores_status tem um ultimo_sucesso_em real -> deve mostrar esse
    timestamp, nunca "nunca"."""
    casas_ativas = _casas_ativas_com_btg()
    sucesso_passado = (datetime.now(timezone.utc) - timedelta(days=9)).isoformat()

    def _ultima_coleta_em(casa_nome):
        return None  # research_itens vazio pra TODAS as casas neste teste

    def _obter_status(casa_nome):
        if casa_nome == _BTG_NOME:
            return {"ultimo_sucesso_em": sucesso_passado, "execucao_ok": False}
        return None

    with patch.object(research_mod.store, "ultima_coleta_em", side_effect=_ultima_coleta_em), \
         patch.object(research_mod, "obter_status", side_effect=_obter_status):
        texto = research_mod.ultimas_coletas_formatadas(casas_ativas)

    assert f"{_BTG_NOME}: nunca" not in texto
    assert "ult. sucesso" in texto
    partes_btg = [p for p in texto.split(" · ") if p.startswith(_BTG_NOME)]
    assert len(partes_btg) == 1
    assert "ult. sucesso" in partes_btg[0]


def test_casa_realmente_nunca_coletada_continua_mostrando_nunca():
    """Casa sem nenhum sucesso em research_itens NEM em coletores_status
    (de verdade nunca coletou) continua "nunca" - comportamento
    inalterado pro caso real que o texto "nunca" deve cobrir."""
    casas_ativas = _casas_ativas_com_btg()

    with patch.object(research_mod.store, "ultima_coleta_em", return_value=None), \
         patch.object(research_mod, "obter_status", return_value=None):
        texto = research_mod.ultimas_coletas_formatadas(casas_ativas)

    assert f"{_BTG_NOME}: nunca" in texto


def test_casa_saudavel_com_item_recente_nao_regride():
    """Casa saudavel (ex: UBS) com item recente em research_itens deve
    continuar mostrando o formato normal dd/mm hh:mm, sem passar pelo
    fallback de coletores_status (ultima_coleta_em ja' resolveu)."""
    casas_ativas = _casas_ativas_com_btg()
    agora = datetime.now(timezone.utc)

    def _ultima_coleta_em(casa_nome):
        return agora  # toda casa ativa+disponivel tem item recente

    with patch.object(research_mod.store, "ultima_coleta_em", side_effect=_ultima_coleta_em), \
         patch.object(research_mod, "obter_status") as mock_status:
        texto = research_mod.ultimas_coletas_formatadas(casas_ativas)

    mock_status.assert_not_called()
    assert "nunca" not in texto
    assert "ult. sucesso" not in texto
    assert f"{_BTG_NOME}:" in texto


def test_timestamp_invalido_em_coletores_status_degrada_pra_nunca_sem_excecao():
    """ultimo_sucesso_em com formato invalido (defesa, mesmo padrao ja'
    usado por _bloqueio_conhecido_em_cooldown) nunca propaga excecao -
    degrada pra "nunca" em vez de quebrar o indicador inteiro."""
    casas_ativas = _casas_ativas_com_btg()

    def _obter_status(casa_nome):
        if casa_nome == _BTG_NOME:
            return {"ultimo_sucesso_em": "nao-e-uma-data", "execucao_ok": False}
        return None

    with patch.object(research_mod.store, "ultima_coleta_em", return_value=None), \
         patch.object(research_mod, "obter_status", side_effect=_obter_status):
        texto = research_mod.ultimas_coletas_formatadas(casas_ativas)

    assert f"{_BTG_NOME}: nunca" in texto

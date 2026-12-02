# -*- coding: utf-8 -*-
"""data/carteira_recomendada.py (módulo novo, missão "Frente 4"
2026-11-12/13): construção da carteira recomendada a partir das análises
REAIS do Comitê de Investimentos (coordenador_analises, consumido via
provedor injetado - nunca rede/Supabase real em teste) e persistência
opcional (tabelas propostas em sql/carteira_recomendada.sql, ainda não
aplicadas - funções degradam para None/False sem lançar).

Testes abaixo acrescentados na validação de ponta a ponta da PR #304
(2026-11-13, worktree feat/validacao-carteira-recomendada-20261113):
confirmado contra o Supabase REAL de produção que a migration de
sql/carteira_recomendada.sql nunca foi aplicada (PGRST205 nas 3 tabelas) -
por isso os testes de persistência/histórico/acompanhamento abaixo usam
um cliente Supabase fake EM MEMÓRIA (não um mock de chamada isolada) pra
provar o comportamento de imutabilidade por data que só poderá ser
confirmado contra produção depois da migration ser aplicada (ver SQL
revisado em anexo ao relatório da missão - NÃO aplicado)."""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import data.carteira_recomendada as cr


def _linha(ticker, sinal="COMPRA", score=6, confianca="ALTA", preco_atual=100.0,
           preco_alvo_consenso=120.0, preco_alvo_modelo=None, preco_alvo_pl_setorial=None,
           contrarios=None, resumo="Tese resumida.", iniciado_em="2026-11-12T03:00:00+00:00",
           status="CONCLUIDA", analise_id="id-1", confianca_evidencia=None):
    return {
        "id": analise_id,
        "ticker": ticker,
        "status": status,
        "iniciado_em": iniciado_em,
        "resultado": {
            "resumo_executivo": resumo,
            # SEGUNDA confianca do consolidado (consolidacao.py:_confianca),
            # baseada em EVIDENCIA de especialista - distinta da de
            # sinal_comite abaixo. None = analise antiga, gravada antes de o
            # campo existir.
            "confianca": ({"categoria": confianca_evidencia} if confianca_evidencia else {}),
            "sinal_comite": {
                "sinal": sinal,
                "score": score,
                "confianca": confianca,
                "justificativa": f"Sinal {sinal} com score {score}.",
                "favoraveis": ["ROE forte"],
                "contrarios": contrarios or [],
                "preco_atual": preco_atual,
                "preco_atual_consultado_em": "2026-11-12T18:00:00+00:00",
                "preco_alvo_consenso": preco_alvo_consenso,
                "preco_alvo_modelo": preco_alvo_modelo,
                "metodo_preco_alvo_modelo": "DCF" if preco_alvo_modelo else None,
                "preco_alvo_pl_setorial": preco_alvo_pl_setorial,
            },
        },
    }


def _provedor(linhas):
    return lambda limite: linhas


# ---------------------------------------------------------------------
# _analises_concluidas_recentes / _extrair_sinal
# ---------------------------------------------------------------------

def test_analises_concluidas_recentes_ignora_nao_concluidas_e_deduplica_por_ticker():
    linhas = [
        _linha("PETR4", iniciado_em="2026-11-10T03:00:00+00:00", analise_id="antiga"),
        _linha("PETR4", iniciado_em="2026-11-12T03:00:00+00:00", analise_id="nova"),
        _linha("VALE3", status="EM_ANDAMENTO"),
        _linha("ITUB4", status="ERRO"),
    ]
    resultado = cr._analises_concluidas_recentes(500, _provedor(linhas))
    tickers = {r["ticker"] for r in resultado}
    assert tickers == {"PETR4"}
    assert [r for r in resultado if r["ticker"] == "PETR4"][0]["id"] == "nova"


def test_analises_concluidas_recentes_none_quando_supabase_indisponivel():
    assert cr._analises_concluidas_recentes(500, lambda limite: None) is None


def test_extrair_sinal_none_sem_sinal_comite():
    assert cr._extrair_sinal({"ticker": "PETR4", "resultado": {}}) is None
    assert cr._extrair_sinal({"ticker": "PETR4", "resultado": {"sinal_comite": {}}}) is None


def test_extrair_sinal_le_campos_do_sinal_comite():
    sinal = cr._extrair_sinal(_linha("PETR4", preco_alvo_pl_setorial=130.0))
    assert sinal["ticker"] == "PETR4"
    assert sinal["sinal"] == "COMPRA"
    assert sinal["preco_atual"] == 100.0
    assert sinal["preco_alvo_consenso"] == 120.0
    assert sinal["preco_alvo_pl_setorial"] == 130.0


def test_extrair_sinal_graceful_quando_sinal_comite_sem_campos_de_preco():
    """Regressao/documentacao (achado real 2026-11-16, auditoria CARTEIRA
    RECOMENDADA, caso EMBJ3): a analise CONCLUIDA mais recente de um
    ticker pode ter sinal_comite com "sinal"/"score"/"confianca"
    preenchidos mas SEM nenhum campo de preco (preco_atual/
    preco_alvo_consenso/preco_alvo_modelo ausentes, nao None) - ex: linha
    persistida antes da propagacao de preco pro sinal_comite
    (data/coordenador_central/consolidacao.py, achado real 2026-11-11) ou
    ticker cujo Model Builder nunca recebeu premissas de DCF (gap
    conhecido e documentado, nao bug - ver data/coordenador_central/
    fluxos.py:analisar_ticker). _extrair_sinal nunca lanca exececao nesse
    caso - o item ainda entra na carteira pelo sinal/score/confianca, so'
    com os campos de preco em None (consumido graciosamente por
    _preco_alvo_e_metodo/_cenarios e exibido como "-" na UI, nunca
    inventado)."""
    linha_sem_preco = {
        "id": "id-embj3", "ticker": "EMBJ3", "status": "CONCLUIDA",
        "iniciado_em": "2026-10-01T03:00:00+00:00",
        "resultado": {
            "resumo_executivo": "Tese resumida.",
            "sinal_comite": {
                "sinal": "COMPRA", "score": 6, "confianca": "ALTA",
                "justificativa": "Sinal COMPRA com score 6.",
                "favoraveis": ["ROE forte"], "contrarios": [],
                # preco_atual/preco_alvo_consenso/preco_alvo_modelo/
                # preco_alvo_pl_setorial propositalmente ausentes.
            },
        },
    }
    sinal = cr._extrair_sinal(linha_sem_preco)
    assert sinal is not None
    assert sinal["ticker"] == "EMBJ3"
    assert sinal["sinal"] == "COMPRA"
    assert sinal["confianca"] == "ALTA"
    assert sinal["preco_atual"] is None
    assert sinal["preco_alvo_consenso"] is None
    assert sinal["preco_alvo_modelo"] is None
    preco_alvo, metodo = cr._preco_alvo_e_metodo(sinal)
    assert preco_alvo is None and metodo is None
    assert cr._cenarios(sinal.get("preco_atual"), preco_alvo, sinal.get("preco_alvo_pl_setorial")) is None


# ---------------------------------------------------------------------
# cenários / critério de saída
# ---------------------------------------------------------------------

def test_cenarios_conservador_base_otimista_sem_inventar_numero():
    cenarios = cr._cenarios(preco_atual=100.0, preco_alvo=120.0, preco_alvo_pl_setorial=130.0)
    assert cenarios["base"]["preco"] == 120.0
    assert cenarios["base"]["retorno_pct"] == 20.0
    assert cenarios["conservador"]["preco"] == 110.0  # ponto médio 100->120
    assert cenarios["conservador"]["retorno_pct"] == 10.0
    assert cenarios["otimista"]["preco"] == 130.0  # P/L setorial mais otimista que o consenso
    assert "nunca é retorno garantido" in cenarios["aviso"]


def test_cenarios_otimista_cai_para_preco_alvo_quando_pl_setorial_nao_e_maior():
    cenarios = cr._cenarios(preco_atual=100.0, preco_alvo=120.0, preco_alvo_pl_setorial=105.0)
    assert cenarios["otimista"]["preco"] == 120.0


def test_cenarios_none_sem_preco_atual_ou_preco_alvo():
    assert cr._cenarios(None, 120.0, None) is None
    assert cr._cenarios(100.0, None, None) is None


def test_criterio_saida_destaca_confianca_baixa():
    saida_normal = cr._criterio_saida({"confianca": "ALTA"})
    saida_baixa = cr._criterio_saida({"confianca": "BAIXA"})
    assert "BAIXA" in saida_baixa and "prioritária" in saida_baixa
    assert "BAIXA" not in saida_normal


# ---------------------------------------------------------------------
# montar_carteira_recomendada - fluxo completo com providers injetados
# ---------------------------------------------------------------------

_AGORA = datetime(2026, 11, 13, 9, 0, tzinfo=timezone.utc)


def _setores_fake(mapa):
    def _classificar(ticker):
        return mapa.get(ticker)
    return _classificar


def test_carteira_filtra_so_compra_e_confianca_suficiente():
    linhas = [
        _linha("PETR4", sinal="COMPRA", confianca="ALTA", score=8),
        _linha("VALE3", sinal="VENDA", confianca="ALTA", score=-8),
        _linha("ITUB4", sinal="COMPRA", confianca="INSUFICIENTE", score=5),
        _linha("BBAS3", sinal="NEUTRO", confianca="MÉDIA", score=0),
    ]
    with patch("data.research.classificacao.classificar_setor", _setores_fake({"PETR4": "Petróleo"})):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas),
            incluir_liquidez=False, incluir_macro=False,
        )
    tickers = [i["ticker"] for i in carteira["itens"]]
    assert tickers == ["PETR4"]
    assert carteira["universo_elegivel"] == 1
    assert carteira["universo_consultado"] == 4


def test_carteira_respeita_limite_por_setor():
    linhas = [_linha(t, sinal="COMPRA", confianca="ALTA", score=10 - i)
              for i, t in enumerate(["AAAA4", "BBBB4", "CCCC4", "DDDD4"])]
    setores = {"AAAA4": "Bancos", "BBBB4": "Bancos", "CCCC4": "Bancos", "DDDD4": "Varejo"}
    with patch("data.research.classificacao.classificar_setor", _setores_fake(setores)):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas), maximo_por_setor=2,
            incluir_liquidez=False, incluir_macro=False,
        )
    tickers = [i["ticker"] for i in carteira["itens"]]
    # AAAA4/BBBB4 (Bancos, score mais alto) entram; CCCC4 (3o Banco) fica
    # de fora pelo teto de setor; DDDD4 (Varejo) entra.
    assert tickers == ["AAAA4", "BBBB4", "DDDD4"]
    assert carteira["resumo"]["diversificacao_setorial"]["Bancos"] <= carteira["resumo"]["concentracao_maxima_pct"] * 2 + 0.01


def test_carteira_respeita_peso_maximo_por_ativo():
    linhas = [_linha(t, sinal="COMPRA", confianca="ALTA", score=10) for t in ["A4", "B4"]]
    with patch("data.research.classificacao.classificar_setor", _setores_fake({})):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas), peso_maximo_pct=30.0,
            incluir_liquidez=False, incluir_macro=False,
        )
    assert all(i["peso_pct"] == 30.0 for i in carteira["itens"])
    assert carteira["resumo"]["peso_total_pct"] == 60.0  # soma fica abaixo de 100% por causa do teto


def test_carteira_campos_pedidos_pela_missao_presentes_em_cada_item():
    linhas = [_linha("PETR4", sinal="COMPRA", confianca="ALTA", score=7)]
    with patch("data.research.classificacao.classificar_setor", _setores_fake({"PETR4": "Petróleo"})):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas),
            incluir_liquidez=False, incluir_macro=False,
        )
    item = carteira["itens"][0]
    for campo in ("peso_pct", "justificativa", "preco_referencia", "preco_alvo", "tese",
                  "riscos", "criterio_saida", "data_revisao", "historico_alteracao"):
        assert campo in item
    assert item["data_revisao"] == "2026-12-13"
    assert item["historico_alteracao"] == []
    assert item["cenarios"]["aviso"]


def test_carteira_vazia_quando_nenhum_elegivel_nao_e_erro():
    linhas = [_linha("PETR4", sinal="VENDA")]
    carteira = cr.montar_carteira_recomendada(
        agora=_AGORA, provedor_analises=_provedor(linhas),
        incluir_liquidez=False, incluir_macro=False,
    )
    assert carteira["itens"] == []
    assert any("Nenhum ativo com sinal COMPRA" in a for a in carteira["avisos"])


def test_carteira_supabase_indisponivel_nunca_finge_sucesso():
    carteira = cr.montar_carteira_recomendada(
        agora=_AGORA, provedor_analises=lambda limite: None,
        incluir_liquidez=False, incluir_macro=False,
    )
    assert carteira["itens"] == []
    assert carteira["universo_consultado"] is None
    assert any("indisponível" in a for a in carteira["avisos"])


def test_liquidez_best_effort_nunca_derruba_a_carteira():
    linhas = [_linha("PETR4", sinal="COMPRA", confianca="ALTA")]

    def _cotacao_falha(ticker):
        raise ConnectionError("sem rede")

    with patch("data.research.classificacao.classificar_setor", _setores_fake({})):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas),
            provedor_cotacao=_cotacao_falha, incluir_liquidez=True, incluir_macro=False,
        )
    assert carteira["itens"][0]["liquidez"] is None


def test_liquidez_usa_provedor_injetado():
    linhas = [_linha("PETR4", sinal="COMPRA", confianca="ALTA")]
    cotacao = {"volume": 42, "cotacao_em": "2026-11-13T13:00:00+00:00"}
    with patch("data.research.classificacao.classificar_setor", _setores_fake({})):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas),
            provedor_cotacao=lambda ticker: cotacao, incluir_liquidez=True, incluir_macro=False,
        )
    assert carteira["itens"][0]["liquidez"]["volume"] == 42


def test_incluir_liquidez_false_nunca_chama_o_provedor_de_cotacao():
    linhas = [_linha("PETR4", sinal="COMPRA", confianca="ALTA")]

    def _nunca_deveria_ser_chamado(ticker):
        raise AssertionError("provedor_cotacao chamado com incluir_liquidez=False")

    with patch("data.research.classificacao.classificar_setor", _setores_fake({})):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas),
            provedor_cotacao=_nunca_deveria_ser_chamado, incluir_liquidez=False, incluir_macro=False,
        )
    assert carteira["itens"][0]["liquidez"] is None


# ---------------------------------------------------------------------
# persistência (tabelas propostas, não aplicadas) - degrada sem lançar
# ---------------------------------------------------------------------

def test_persistencia_degrada_sem_lancar_quando_supabase_indisponivel():
    with patch("data.carteira_recomendada._cliente_ou_none", return_value=None):
        assert cr.salvar_carteira([{"ticker": "PETR4"}]) is False
        assert cr.obter_ultima_carteira_persistida() is None
        assert cr.registrar_revisao("PETR4", "peso_pct", 10, 12, "rebalanceamento") is False
        assert cr.listar_historico_alteracoes("PETR4") is None
        assert cr.registrar_acompanhamento("2026-11-13", [{"ticker": "PETR4"}]) is False
        assert cr.obter_acompanhamento("PETR4") is None


def test_salvar_carteira_upsert_por_ticker_nunca_delete_em_massa():
    chamadas = []

    class _TabelaFake:
        def upsert(self, payload, on_conflict=None):
            chamadas.append((payload, on_conflict))
            return self

        def execute(self):
            return None

    class _ClienteFake:
        def table(self, nome):
            assert nome == cr.TABELA_ITENS
            return _TabelaFake()

    with patch("data.carteira_recomendada._cliente_ou_none", return_value=_ClienteFake()):
        ok = cr.salvar_carteira([{"ticker": "PETR4", "peso_pct": 10.0}], agora=_AGORA)
    assert ok is True
    assert len(chamadas) == 1
    assert chamadas[0][1] == "ticker"  # upsert pelo próprio ticker, nunca delete-all antes


def test_registrar_acompanhamento_usa_upsert_por_ticker_e_data_nunca_insert_simples():
    chamadas = []

    class _TabelaFake:
        def upsert(self, payload, on_conflict=None):
            chamadas.append((payload, on_conflict))
            return self

        def execute(self):
            return None

    class _ClienteFake:
        def table(self, nome):
            assert nome == cr.TABELA_ACOMPANHAMENTO
            return _TabelaFake()

    with patch("data.carteira_recomendada._cliente_ou_none", return_value=_ClienteFake()):
        ok = cr.registrar_acompanhamento("2026-11-13", [{"ticker": "PETR4", "peso_pct": 10.0,
                                                           "preco_referencia": 100.0,
                                                           "preco_atual": 110.0, "retorno_pct": 10.0}])
    assert ok is True
    assert len(chamadas) == 1
    # idempotente: reexecução no mesmo dia sobrescreve a checagem em vez de
    # lançar erro de unicidade (chave composta, nunca só o ticker).
    assert chamadas[0][1] == "ticker,data_referencia"


# ---------------------------------------------------------------------
# comparar_carteira_persistida_com_atual - fecha o ciclo: snapshot
# persistido (recomendação de X dias atrás) x preço ATUAL, com
# persistência automática em carteira_recomendada_acompanhamento.
# ---------------------------------------------------------------------

def test_comparar_none_quando_tabela_de_itens_ausente_ou_supabase_indisponivel():
    with patch("data.carteira_recomendada.obter_ultima_carteira_persistida", return_value=None):
        assert cr.comparar_carteira_persistida_com_atual() is None


def test_comparar_lista_vazia_quando_nunca_houve_snapshot_salvo():
    with patch("data.carteira_recomendada.obter_ultima_carteira_persistida", return_value=[]):
        assert cr.comparar_carteira_persistida_com_atual() == []


def test_comparar_calcula_retorno_pct_a_partir_do_snapshot_e_da_cotacao_atual():
    snapshot = [{"ticker": "PETR4", "peso_pct": 10.0, "preco_referencia": 100.0}]
    with patch("data.carteira_recomendada.obter_ultima_carteira_persistida", return_value=snapshot), \
         patch("data.carteira_recomendada.registrar_acompanhamento", return_value=True) as mock_registrar:
        resultado = cr.comparar_carteira_persistida_com_atual(
            data_referencia="2026-11-20",
            provedor_cotacao=lambda ticker: {"preco": 115.0},
        )
    assert resultado == [{
        "ticker": "PETR4", "peso_pct": 10.0, "preco_referencia": 100.0,
        "preco_atual": 115.0, "retorno_pct": 15.0, "data_referencia": "2026-11-20",
    }]
    mock_registrar.assert_called_once_with("2026-11-20", resultado)


def test_comparar_cotacao_indisponivel_entra_com_none_sem_derrubar_os_demais():
    snapshot = [
        {"ticker": "PETR4", "peso_pct": 10.0, "preco_referencia": 100.0},
        {"ticker": "VALE3", "peso_pct": 10.0, "preco_referencia": 60.0},
    ]

    def _cotacao(ticker):
        if ticker == "PETR4":
            raise ConnectionError("sem rede")
        return {"preco": 66.0}

    with patch("data.carteira_recomendada.obter_ultima_carteira_persistida", return_value=snapshot), \
         patch("data.carteira_recomendada.registrar_acompanhamento", return_value=True):
        resultado = cr.comparar_carteira_persistida_com_atual(
            data_referencia="2026-11-20", provedor_cotacao=_cotacao,
        )
    petr4, vale3 = resultado
    assert petr4["preco_atual"] is None and petr4["retorno_pct"] is None
    assert vale3["preco_atual"] == 66.0 and vale3["retorno_pct"] == 10.0


def test_comparar_persistir_false_nunca_chama_registrar_acompanhamento():
    snapshot = [{"ticker": "PETR4", "peso_pct": 10.0, "preco_referencia": 100.0}]
    with patch("data.carteira_recomendada.obter_ultima_carteira_persistida", return_value=snapshot), \
         patch("data.carteira_recomendada.registrar_acompanhamento") as mock_registrar:
        cr.comparar_carteira_persistida_com_atual(
            data_referencia="2026-11-20", provedor_cotacao=lambda t: {"preco": 110.0},
            persistir=False,
        )
    mock_registrar.assert_not_called()


def test_comparar_integra_fim_a_fim_com_tabela_de_acompanhamento_fake():
    """Fluxo completo: snapshot persistido + cotação atual -> comparação
    calculada -> gravada em carteira_recomendada_acompanhamento via upsert
    (ticker, data_referencia) - exatamente o ciclo "persistir histórico,
    acompanhar recomendações e comparar resultados" pedido pela missão,
    validado com mock de tabela (migration ainda não aplicada)."""
    gravados = []

    class _TabelaItens:
        def select(self, _):
            return self

        def order(self, *a, **k):
            return self

        def execute(self):
            class _Resp:
                data = [{"ticker": "PETR4", "peso_pct": 10.0, "preco_referencia": 100.0}]
            return _Resp()

    class _TabelaAcompanhamento:
        def upsert(self, payload, on_conflict=None):
            gravados.append((payload, on_conflict))
            return self

        def execute(self):
            return None

    class _ClienteFake:
        def table(self, nome):
            if nome == cr.TABELA_ITENS:
                return _TabelaItens()
            if nome == cr.TABELA_ACOMPANHAMENTO:
                return _TabelaAcompanhamento()
            raise AssertionError(f"tabela inesperada: {nome}")

    with patch("data.carteira_recomendada._cliente_ou_none", return_value=_ClienteFake()):
        resultado = cr.comparar_carteira_persistida_com_atual(
            data_referencia="2026-11-20", provedor_cotacao=lambda t: {"preco": 120.0},
        )
    assert resultado[0]["retorno_pct"] == 20.0
    assert len(gravados) == 1
    assert gravados[0][0][0]["ticker"] == "PETR4"
    assert gravados[0][0][0]["retorno_pct"] == 20.0
    assert gravados[0][1] == "ticker,data_referencia"


# ---------------------------------------------------------------------
# Validação ponta-a-ponta da missão (2026-11-13) - imutabilidade de
# snapshot, exclusão de ativo sem dado confiável e cenario_macro real.
#
# Cliente Supabase FAKE EM MEMÓRIA (não um mock de 1 chamada isolada):
# simula o upsert/insert/select/eq/order real do Postgres o suficiente
# pra provar que uma chave já existente é SUBSTITUÍDA (upsert) e uma
# chave nova nunca apaga as demais - mesma semântica das tabelas
# propostas em sql/carteira_recomendada.sql. Necessário porque, nesta
# validação, confirmamos contra o Supabase REAL de produção que essas 3
# tabelas NUNCA foram criadas (PGRST205: "Could not find the table") -
# a migration ficou só proposta (ver sql/carteira_recomendada.sql e o
# relatório da missão). Enquanto ela não for aplicada E APROVADA pelo
# Rodrigo, este é o único jeito de testar a imutabilidade do histórico
# com algo que se comporta como o Postgres real.
# ---------------------------------------------------------------------

class _TabelaMemoria:
    def __init__(self, chave):
        self._chave = tuple(chave)
        self._linhas = {}
        self._seq = 0

    def _chave_de(self, linha):
        return tuple(linha.get(c) for c in self._chave)

    def upsert(self, payload, on_conflict=None):
        linhas = payload if isinstance(payload, list) else [payload]
        for linha in linhas:
            self._linhas[self._chave_de(linha)] = dict(linha)
        return self

    def insert(self, payload):
        linhas = payload if isinstance(payload, list) else [payload]
        for linha in linhas:
            self._seq += 1
            self._linhas[("__historico__", self._seq)] = dict(linha)
        return self

    def select(self, *_a, **_k):
        self._consulta = list(self._linhas.values())
        return self

    def eq(self, campo, valor):
        self._consulta = [l for l in self._consulta if l.get(campo) == valor]
        return self

    def order(self, *_a, **_k):
        return self

    def limit(self, n):
        self._consulta = self._consulta[:n]
        return self

    def delete(self):
        self._modo_delete = True
        self._filtro_delete = None
        return self

    def in_(self, campo, valores):
        # só tem sentido depois de delete() (ou select(), não usado aqui) -
        # nunca aceito sem um delete() pendente, pra não mascarar um
        # delete-em-massa acidental em nenhum teste que use este fake.
        assert getattr(self, "_modo_delete", False), (
            "in_() chamado sem delete() pendente - uso inesperado neste fake"
        )
        self._filtro_delete = (campo, set(valores))
        return self

    def execute(self):
        if getattr(self, "_modo_delete", False):
            campo, valores = self._filtro_delete or (None, None)
            assert valores is not None, (
                "delete() executado SEM filtro (.in_()/.eq()) antes - "
                "nunca permitido (regra do projeto: nunca deletar em massa "
                "tabela compartilhada)"
            )
            chaves_remover = [k for k, l in self._linhas.items() if l.get(campo) in valores]
            for k in chaves_remover:
                del self._linhas[k]
            self._modo_delete = False
            self._filtro_delete = None
            return None
        class _Resp:
            pass
        resp = _Resp()
        resp.data = list(getattr(self, "_consulta", list(self._linhas.values())))
        return resp


class _ClienteMemoria:
    _CHAVES = {
        "carteira_recomendada_itens": ("ticker",),
        "carteira_recomendada_acompanhamento": ("ticker", "data_referencia"),
    }

    def __init__(self):
        self._tabelas = {}

    def table(self, nome):
        if nome not in self._tabelas:
            self._tabelas[nome] = _TabelaMemoria(self._CHAVES.get(nome, ("id",)))
        return self._tabelas[nome]


def test_snapshot_vigente_e_sobrescrito_a_cada_rodada_nunca_preserva_valor_antigo():
    """carteira_recomendada_itens é documentado como o snapshot VIGENTE
    (1 linha por ticker, upsert por ticker) - NUNCA um histórico por
    data. Prova concreta pedida na missão: gera 1 snapshot (peso 10%),
    simula uma rodada posterior com peso diferente (15%) pro MESMO
    ticker, e confirma que o valor antigo não existe mais em nenhum
    lugar acessível por obter_ultima_carteira_persistida - achado real:
    quem precisar do estado da carteira EM CADA DATA (não só o vigente)
    depende de registrar_revisao, que hoje não é chamado por nenhum
    caller automático (ver relatório da missão)."""
    cliente = _ClienteMemoria()
    with patch("data.carteira_recomendada._cliente_ou_none", return_value=cliente):
        ok1 = cr.salvar_carteira(
            [{"ticker": "PETR4", "peso_pct": 10.0, "preco_referencia": 40.0}], agora=_AGORA)
        snapshot_rodada_1 = cr.obter_ultima_carteira_persistida()

        ok2 = cr.salvar_carteira(
            [{"ticker": "PETR4", "peso_pct": 15.0, "preco_referencia": 45.0}],
            agora=_AGORA + timedelta(days=1))
        snapshot_rodada_2 = cr.obter_ultima_carteira_persistida()

    assert ok1 is True and ok2 is True
    assert snapshot_rodada_1[0]["peso_pct"] == 10.0
    assert len(snapshot_rodada_2) == 1
    assert snapshot_rodada_2[0]["peso_pct"] == 15.0
    pesos_restantes = [l["peso_pct"] for l in snapshot_rodada_2]
    assert 10.0 not in pesos_restantes  # o valor da rodada 1 foi sobrescrito, não preservado


def test_salvar_carteira_remove_tickers_que_sairam_da_selecao():
    """Teste de regressão do achado #1 da auditoria
    (docs/auditoria-carteira-usuarios-sistema-20261201.md): antes desta
    correção, salvar_carteira só fazia upsert dos itens da rodada nova -
    um ticker que SAÍSSE da seleção (ex.: ITUB4/VALE3 rebaixados pelo
    Comitê) permanecia pra sempre em carteira_recomendada_itens, que é
    documentada como "snapshot vigente". Fluxo: rodada 1 persiste
    A+B+C; rodada 2 persiste só A+D (B e C saíram, D entrou) - confirma
    que o snapshot final tem EXATAMENTE A e D, com os dados da rodada 2
    (não um resquício da rodada 1), e que B/C não existem mais em
    nenhum lugar acessível por obter_ultima_carteira_persistida."""
    cliente = _ClienteMemoria()
    with patch("data.carteira_recomendada._cliente_ou_none", return_value=cliente):
        ok1 = cr.salvar_carteira([
            {"ticker": "AAAA4", "peso_pct": 10.0, "preco_referencia": 10.0},
            {"ticker": "BBBB3", "peso_pct": 10.0, "preco_referencia": 20.0},
            {"ticker": "CCCC3", "peso_pct": 10.0, "preco_referencia": 30.0},
        ], agora=_AGORA)
        snapshot_rodada_1 = cr.obter_ultima_carteira_persistida()

        ok2 = cr.salvar_carteira([
            {"ticker": "AAAA4", "peso_pct": 25.0, "preco_referencia": 12.0},
            {"ticker": "DDDD3", "peso_pct": 25.0, "preco_referencia": 40.0},
        ], agora=_AGORA + timedelta(days=1))
        snapshot_rodada_2 = cr.obter_ultima_carteira_persistida()

    assert ok1 is True and ok2 is True
    assert {l["ticker"] for l in snapshot_rodada_1} == {"AAAA4", "BBBB3", "CCCC3"}

    tickers_finais = {l["ticker"] for l in snapshot_rodada_2}
    assert tickers_finais == {"AAAA4", "DDDD3"}  # BBBB3 e CCCC3 removidos, nunca sobram
    assert "BBBB3" not in tickers_finais and "CCCC3" not in tickers_finais

    por_ticker = {l["ticker"]: l for l in snapshot_rodada_2}
    assert por_ticker["AAAA4"]["peso_pct"] == 25.0  # dado da rodada 2, não resquício da 1
    assert por_ticker["DDDD3"]["preco_referencia"] == 40.0


def test_salvar_carteira_delete_de_tickers_saidos_nunca_roda_sem_filtro():
    """Garante a regra do projeto ("nunca deletar em massa tabela
    compartilhada") no caminho específico de remoção de tickers saídos:
    o fake de tabela abaixo só permite `.execute()` depois de `.delete()`
    SEGUIDO de `.in_()` com uma lista explícita de tickers - qualquer
    tentativa de `delete().execute()` sem filtro antes derruba o teste
    com AssertionError explícito, nunca silenciosamente."""
    linhas = {
        "AAAA4": {"ticker": "AAAA4"},
        "BBBB3": {"ticker": "BBBB3"},
        "CCCC3": {"ticker": "CCCC3"},
    }
    chamadas_delete = []

    class _TabelaFake:
        def __init__(self):
            self._modo = None
            self._filtrado = False
            self._valores = None
            self._campo = None

        def upsert(self, payload, on_conflict=None):
            linhas[payload["ticker"]] = dict(payload)
            return self

        def select(self, *_a, **_k):
            self._modo = "select"
            return self

        def delete(self):
            self._modo = "delete"
            self._filtrado = False
            chamadas_delete.append("delete_chamado")
            return self

        def in_(self, campo, valores):
            assert self._modo == "delete", "in_() chamado fora de um delete() pendente"
            self._filtrado = True
            self._campo, self._valores = campo, set(valores)
            chamadas_delete.append(("in_", campo, tuple(sorted(valores))))
            return self

        def eq(self, campo, valor):
            assert self._modo == "delete", "eq() chamado fora de um delete() pendente"
            self._filtrado = True
            self._campo, self._valores = campo, {valor}
            return self

        def execute(self):
            if self._modo == "delete":
                assert self._filtrado, (
                    "delete() executado SEM filtro (.in_()/.eq()) antes - "
                    "NUNCA permitido (regra do projeto: nunca deletar em "
                    "massa tabela compartilhada)"
                )
                for ticker in list(linhas):
                    if linhas[ticker].get(self._campo) in self._valores:
                        del linhas[ticker]
                return None
            class _Resp:
                pass
            resp = _Resp()
            resp.data = list(linhas.values())
            return resp

    class _ClienteFake:
        def table(self, nome):
            assert nome == cr.TABELA_ITENS
            return _TabelaFake()

    with patch("data.carteira_recomendada._cliente_ou_none", return_value=_ClienteFake()):
        ok = cr.salvar_carteira(
            [{"ticker": "AAAA4", "peso_pct": 25.0, "preco_referencia": 12.0},
             {"ticker": "DDDD3", "peso_pct": 25.0, "preco_referencia": 40.0}],
            agora=_AGORA,
        )

    assert ok is True
    assert set(linhas.keys()) == {"AAAA4", "DDDD3"}  # BBBB3/CCCC3 removidos, com filtro
    # delete sempre seguido de in_() com os tickers EXATOS que saíram, nunca uma lista vazia/ausente
    assert ("delete_chamado" in chamadas_delete)
    filtros_in_ = [c for c in chamadas_delete if isinstance(c, tuple) and c[0] == "in_"]
    assert len(filtros_in_) == 1
    assert filtros_in_[0][1] == "ticker"
    assert filtros_in_[0][2] == ("BBBB3", "CCCC3")


def test_acompanhamento_preserva_checagens_de_datas_diferentes_sem_sobrescrever():
    """carteira_recomendada_acompanhamento É o histórico imutável por
    data (chave única ticker+data_referencia) - ao contrário de
    carteira_recomendada_itens (teste acima). Gera a checagem do dia 13,
    depois simula uma atualização de preço numa data POSTERIOR (dia 20)
    e confirma que a linha do dia 13 permanece intacta - snapshot antigo
    não foi sobrescrito."""
    cliente = _ClienteMemoria()
    snapshot = [{"ticker": "PETR4", "peso_pct": 10.0, "preco_referencia": 40.0}]
    with patch("data.carteira_recomendada.obter_ultima_carteira_persistida", return_value=snapshot), \
         patch("data.carteira_recomendada._cliente_ou_none", return_value=cliente):
        cr.comparar_carteira_persistida_com_atual(
            data_referencia="2026-11-13", provedor_cotacao=lambda t: {"preco": 44.0})
        cr.comparar_carteira_persistida_com_atual(
            data_referencia="2026-11-20", provedor_cotacao=lambda t: {"preco": 50.0})

        historico = cr.obter_acompanhamento("PETR4")

    por_data = {l["data_referencia"]: l for l in historico}
    assert len(por_data) == 2
    assert por_data["2026-11-13"]["preco_atual"] == 44.0  # checagem antiga intacta
    assert por_data["2026-11-20"]["preco_atual"] == 50.0  # checagem nova, linha separada


def test_acompanhamento_mesma_data_e_idempotente_por_design_sobrescreve_so_a_propria_checagem():
    """Contraste deliberado com o teste acima: reexecução na MESMA data
    (retry de job, chamada manual 2x no mesmo dia) sobrescreve só a
    checagem daquele dia - por design (docstring de
    registrar_acompanhamento), não um bug. Datas diferentes continuam
    imutáveis entre si (teste anterior)."""
    cliente = _ClienteMemoria()
    snapshot = [{"ticker": "PETR4", "peso_pct": 10.0, "preco_referencia": 40.0}]
    with patch("data.carteira_recomendada.obter_ultima_carteira_persistida", return_value=snapshot), \
         patch("data.carteira_recomendada._cliente_ou_none", return_value=cliente):
        cr.comparar_carteira_persistida_com_atual(
            data_referencia="2026-11-13", provedor_cotacao=lambda t: {"preco": 44.0})
        cr.comparar_carteira_persistida_com_atual(
            data_referencia="2026-11-13", provedor_cotacao=lambda t: {"preco": 46.0})

        historico = cr.obter_acompanhamento("PETR4")

    assert len(historico) == 1
    assert historico[0]["preco_atual"] == 46.0  # retry no mesmo dia substitui a checagem do dia


def test_ticker_sem_cobertura_confiavel_insuficiente_nunca_entra_na_carteira():
    """Ativo de baixa liquidez/sem cobertura - análise CONCLUIDA mas o
    Comitê marcou confiança INSUFICIENTE (dado insuficiente pra confiar
    no sinal) - nunca entra na carteira, mesmo com sinal COMPRA e score
    alto. Achado real (consultado nesta validação contra produção,
    2026-11-13): das 53 análises CONCLUIDA vigentes no Supabase real
    hoje, nenhuma tem confiança BAIXA/MEDIA/INSUFICIENTE (todas vieram
    ALTA) - não há exemplo real disponível agora pra validar fim-a-fim
    contra produção; este teste cobre a regra com dado injetado, mesmo
    padrão de testabilidade que o resto do módulo já usa."""
    linhas = [
        _linha("ILIQ4", sinal="COMPRA", confianca="INSUFICIENTE", score=9,
               contrarios=["Baixíssima liquidez - poucos negócios na sessão.",
                           "Cobertura de research insuficiente pra validar o sinal."]),
        _linha("PETR4", sinal="COMPRA", confianca="ALTA", score=7),
    ]
    with patch("data.research.classificacao.classificar_setor", _setores_fake({})):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas),
            incluir_liquidez=False, incluir_macro=False,
        )
    tickers = [i["ticker"] for i in carteira["itens"]]
    assert "ILIQ4" not in tickers
    assert tickers == ["PETR4"]
    assert carteira["universo_consultado"] == 2
    assert carteira["universo_elegivel"] == 1


def test_liquidez_baixa_e_apenas_informativa_nao_exclui_nem_avisa_gap_documentado():
    """Achado da validação (comportamento REAL do código, não suposição):
    liquidez hoje é só informativa (volume mais recente na ficha do
    ativo) - não existe piso de liquidez que exclua ou gere aviso
    específico pra um ativo pouco negociado, mesmo quando o volume é
    baixíssimo. Isto já é um GAP DOCUMENTADO no próprio código
    (_CRITERIOS_EXPLICITOS["liquidez"]: "nunca usado pra excluir um
    ativo nesta primeira versão, sem piso de liquidez definido pelo
    Rodrigo ainda") - este teste apenas confirma que o comportamento
    documentado é o comportamento real, pra não regredir silenciosamente
    se algum dia um piso for adicionado sem atualizar este teste."""
    linhas = [_linha("BAIXALIQ4", sinal="COMPRA", confianca="ALTA", score=7)]
    with patch("data.research.classificacao.classificar_setor", _setores_fake({})):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas),
            provedor_cotacao=lambda t: {"volume": 1, "cotacao_em": "2026-11-13T13:00:00+00:00"},
            incluir_liquidez=True, incluir_macro=False,
        )
    item = carteira["itens"][0]
    assert item["ticker"] == "BAIXALIQ4"  # não foi excluído por volume baixo
    assert item["liquidez"]["volume"] == 1
    assert not any("liquidez" in (a or "").lower() for a in carteira["avisos"])


# ---------------------------------------------------------------------
# cenario_macro - regressão do bug encontrado nesta validação (2026-11-13):
# _contexto_macro() guardava o DataFrame CRU (até ~400 linhas de
# histórico) retornado por obter_selic_meta/obter_cdi/obter_focus_ipca
# em vez do valor mais recente - tornava `resumo` não serializável em
# JSON e inútil como "contexto da rodada". Corrigido reaproveitando
# data/morning_call_editorial.py:_macro_rows (mesma extração que o
# Morning Call já usa).
# ---------------------------------------------------------------------

def test_contexto_macro_usa_macro_rows_e_nunca_guarda_dataframe_cru():
    linha_fake = {"indicador": "Selic meta", "valor": 13.75, "unidade": "% a.a.",
                  "referencia": "13/11/2026", "detalhe": None, "erro": None}
    with patch("data.morning_call_editorial._macro_rows", return_value=[linha_fake]):
        contexto = cr._contexto_macro()
    assert contexto == {"Selic meta": {"valor": 13.75, "unidade": "% a.a.",
                                        "referencia": "13/11/2026", "detalhe": None, "erro": None}}
    import json
    json.dumps(contexto)  # nunca lança - nenhum DataFrame/objeto não serializável


def test_contexto_macro_indisponivel_nunca_derruba_a_carteira():
    with patch("data.morning_call_editorial._macro_rows", side_effect=RuntimeError("SGS indisponível")):
        contexto = cr._contexto_macro()
    assert contexto == {}
    linhas = [_linha("PETR4", sinal="COMPRA", confianca="ALTA")]
    with patch("data.research.classificacao.classificar_setor", _setores_fake({})), \
         patch("data.morning_call_editorial._macro_rows", side_effect=RuntimeError("SGS indisponível")):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas), incluir_liquidez=False, incluir_macro=True,
        )
    assert carteira["itens"]  # carteira montada normalmente mesmo com macro indisponível
    assert carteira["resumo"]["cenario_macro"] == {}


# ---------------------------------------------------------------------
# estado_tese e auxiliares (missão "Radar inteligente e acompanhamento de
# teses", 2026-11-23) - 100% sobre dado já persistido, zero chamada de
# IA/Comitê nova; sem rede/Supabase real (funções de leitura
# injetadas/mockadas, mesmo padrão do resto do arquivo).
# ---------------------------------------------------------------------

def _evento(campo, valor_anterior, valor_novo, registrado_em, ticker="PETR4", motivo="m"):
    return {"ticker": ticker, "campo": campo, "valor_anterior": valor_anterior,
            "valor_novo": valor_novo, "motivo": motivo, "registrado_em": registrado_em}


def _evento_entrada_fake(ticker="PETR4", registrado_em="2026-11-13T10:00:00+00:00",
                          preco_referencia=100.0, tese="Tese original.", sinal_comite="COMPRA",
                          confianca_comite="ALTA"):
    return _evento(
        "entrada_na_carteira", None,
        {"peso_pct": 10.0, "tese": tese, "preco_referencia": preco_referencia,
         "preco_alvo": 120.0, "sinal_comite": sinal_comite, "confianca_comite": confianca_comite,
         "score_comite": 6},
        registrado_em, ticker=ticker, motivo="Ativo incluído na carteira recomendada nesta rodada.",
    )


class TestClassificarEstado:
    def test_historico_none_e_dados_insuficientes(self):
        estado = cr._classificar_estado({"ticker": "PETR4"}, None)
        assert estado["classificacao"] == cr.TESE_DADOS_INSUFICIENTES

    def test_sem_item_e_sem_qualquer_evento_e_dados_insuficientes(self):
        estado = cr._classificar_estado(None, [])
        assert estado["classificacao"] == cr.TESE_DADOS_INSUFICIENTES

    def test_recem_entrada_sem_mudanca_e_preservada(self):
        historico = [_evento_entrada_fake()]
        estado = cr._classificar_estado({"ticker": "PETR4"}, historico)
        assert estado["classificacao"] == cr.TESE_PRESERVADA

    def test_sinal_rebaixado_para_venda_e_invalidada(self):
        historico = [
            _evento_entrada_fake(),
            _evento("sinal_comite", "COMPRA", "VENDA", "2026-11-18T10:00:00+00:00"),
        ]
        estado = cr._classificar_estado({"ticker": "PETR4"}, historico)
        assert estado["classificacao"] == cr.TESE_INVALIDADA

    def test_confianca_caiu_e_enfraquecida(self):
        historico = [
            _evento_entrada_fake(),
            _evento("confianca_comite", "ALTA", "BAIXA", "2026-11-18T10:00:00+00:00"),
        ]
        estado = cr._classificar_estado({"ticker": "PETR4"}, historico)
        assert estado["classificacao"] == cr.TESE_ENFRAQUECIDA

    def test_confianca_subiu_e_fortalecida(self):
        historico = [
            _evento_entrada_fake(confianca_comite="MEDIA"),
            _evento("confianca_comite", "MEDIA", "ALTA", "2026-11-18T10:00:00+00:00"),
        ]
        estado = cr._classificar_estado({"ticker": "PETR4"}, historico)
        assert estado["classificacao"] == cr.TESE_FORTALECIDA

    def test_sinal_tem_prioridade_sobre_confianca(self):
        historico = [
            _evento_entrada_fake(),
            _evento("confianca_comite", "ALTA", "BAIXA", "2026-11-17T10:00:00+00:00"),
            _evento("sinal_comite", "COMPRA", "VENDA", "2026-11-18T10:00:00+00:00"),
        ]
        estado = cr._classificar_estado({"ticker": "PETR4"}, historico)
        assert estado["classificacao"] == cr.TESE_INVALIDADA

    def test_tese_reescrita_sem_mudar_sinal_confianca_e_em_revisao(self):
        historico = [
            _evento_entrada_fake(),
            _evento("tese", "Tese original.", "Tese revista.", "2026-11-18T10:00:00+00:00"),
        ]
        estado = cr._classificar_estado({"ticker": "PETR4"}, historico)
        assert estado["classificacao"] == cr.TESE_EM_REVISAO

    def test_saida_sem_rebaixamento_registrado_e_em_revisao(self):
        historico = [
            _evento_entrada_fake(),
            _evento("saida_da_carteira", {"peso_pct": 10.0}, None, "2026-11-20T10:00:00+00:00"),
        ]
        estado = cr._classificar_estado(None, historico)
        assert estado["classificacao"] == cr.TESE_EM_REVISAO

    def test_saida_apos_rebaixamento_de_sinal_e_invalidada(self):
        historico = [
            _evento_entrada_fake(),
            _evento("sinal_comite", "COMPRA", "VENDA", "2026-11-19T10:00:00+00:00"),
            _evento("saida_da_carteira", {"peso_pct": 10.0}, None, "2026-11-20T10:00:00+00:00"),
        ]
        estado = cr._classificar_estado(None, historico)
        assert estado["classificacao"] == cr.TESE_INVALIDADA

    def test_item_sem_evento_de_entrada_e_dados_insuficientes(self):
        """Ativo presente hoje, mas histórico não tem 'entrada_na_carteira'
        (ex: entrou antes desta missão de histórico existir) - sem
        baseline, nunca assume PRESERVADA por omissão."""
        estado = cr._classificar_estado({"ticker": "PETR4"}, [])
        assert estado["classificacao"] == cr.TESE_DADOS_INSUFICIENTES


class TestPrecoEDataEntrada:
    def test_prioriza_evento_de_entrada_quando_tem_preco(self):
        historico = [_evento_entrada_fake(preco_referencia=87.5, registrado_em="2026-11-13T10:00:00+00:00")]
        preco, data = cr._preco_e_data_entrada(historico, [])
        assert preco == 87.5 and data == "2026-11-13T10:00:00+00:00"

    def test_cai_pro_primeiro_acompanhamento_quando_entrada_sem_preco(self):
        acompanhamento = [
            {"ticker": "PETR4", "data_referencia": "2026-11-20", "preco_referencia": 90.0},
            {"ticker": "PETR4", "data_referencia": "2026-11-13", "preco_referencia": 80.0},
        ]
        preco, data = cr._preco_e_data_entrada([], acompanhamento)
        assert preco == 80.0 and data == "2026-11-13"

    def test_sem_nenhuma_fonte_devolve_none_none(self):
        assert cr._preco_e_data_entrada([], []) == (None, None)


class TestBenchmarkDesde:
    def test_sem_data_entrada_devolve_none(self):
        assert cr._benchmark_desde(None) is None

    def test_pregao_proximo_dentro_da_tolerancia_calcula_retorno(self):
        import pandas as pd

        df = pd.DataFrame({
            "Data": pd.to_datetime(["2026-11-12", "2026-11-13", "2026-11-23"]),
            "Close": [130000.0, 131000.0, 140000.0],
        })

        def _historico_fake(symbol, periodo):
            assert symbol == cr._BENCHMARK_SYMBOL
            return df

        resultado = cr._benchmark_desde("2026-11-13T10:00:00+00:00", provedor_historico=_historico_fake)
        assert resultado is not None
        assert resultado["indice"] == "IBOVESPA"
        assert resultado["preco_entrada"] == 131000.0
        assert resultado["preco_atual"] == 140000.0
        assert resultado["retorno_pct"] == round((140000.0 - 131000.0) / 131000.0 * 100, 2)

    def test_pregao_mais_proximo_fora_da_tolerancia_devolve_none(self):
        import pandas as pd

        df = pd.DataFrame({
            "Data": pd.to_datetime(["2026-09-01", "2026-11-23"]),
            "Close": [100000.0, 140000.0],
        })
        resultado = cr._benchmark_desde("2026-11-13T10:00:00+00:00", provedor_historico=lambda s, p: df)
        assert resultado is None

    def test_provedor_falha_devolve_none_sem_lancar(self):
        def _boom(symbol, periodo):
            raise ConnectionError("sem rede")
        assert cr._benchmark_desde("2026-11-13T10:00:00+00:00", provedor_historico=_boom) is None

    def test_df_vazio_devolve_none(self):
        import pandas as pd
        assert cr._benchmark_desde("2026-11-13T10:00:00+00:00", provedor_historico=lambda s, p: pd.DataFrame()) is None


class TestEstadoTese:
    def test_ticker_nunca_rastreado_devolve_none(self):
        with patch.object(cr, "listar_historico_alteracoes", return_value=[]), \
             patch.object(cr, "obter_acompanhamento", return_value=[]), \
             patch.object(cr, "obter_ultima_carteira_persistida", return_value=[]):
            assert cr.estado_tese("PETR4") is None

    def test_supabase_indisponivel_nunca_vira_nunca_rastreado(self):
        """historico/acompanhamento/itens None (Supabase fora do ar) é bem
        diferente de 'nunca rastreado' - nunca pode degradar pra None."""
        with patch.object(cr, "listar_historico_alteracoes", return_value=None), \
             patch.object(cr, "obter_acompanhamento", return_value=None), \
             patch.object(cr, "obter_ultima_carteira_persistida", return_value=None):
            resultado = cr.estado_tese("PETR4")
        assert resultado is not None
        assert resultado["estado"]["classificacao"] == cr.TESE_DADOS_INSUFICIENTES
        assert resultado["avisos"]

    def test_ativo_na_carteira_com_historico_completo(self):
        historico = [_evento_entrada_fake(preco_referencia=100.0, registrado_em="2026-11-13T10:00:00+00:00")]
        acompanhamento = [
            {"ticker": "PETR4", "data_referencia": "2026-11-13", "preco_referencia": 100.0,
             "preco_atual": 100.0, "retorno_pct": 0.0},
            {"ticker": "PETR4", "data_referencia": "2026-11-20", "preco_referencia": 108.0,
             "preco_atual": 108.0, "retorno_pct": 0.0},
        ]
        item_atual = {
            "ticker": "PETR4", "tese": "Tese atual.", "preco_alvo": 130.0, "riscos": ["Câmbio"],
            "criterio_saida": "Rebaixamento do sinal.", "sinal_comite": "COMPRA",
            "confianca_comite": "ALTA", "score_comite": 7, "preco_referencia": 112.0,
            "justificativa": "Sinal COMPRA do Comitê.",
        }
        with patch.object(cr, "listar_historico_alteracoes", return_value=historico), \
             patch.object(cr, "obter_acompanhamento", return_value=acompanhamento), \
             patch.object(cr, "obter_ultima_carteira_persistida", return_value=[item_atual]), \
             patch.object(cr, "_benchmark_desde", return_value=None):
            resultado = cr.estado_tese("PETR4")
        assert resultado["em_carteira"] is True
        assert resultado["data_entrada"] == "2026-11-13T10:00:00+00:00"
        assert resultado["preco_entrada"] == 100.0
        assert resultado["preco_atual"] == 112.0
        assert resultado["tese_original"] == "Tese original."
        assert resultado["tese_atual"] == "Tese atual."
        assert resultado["estado"]["classificacao"] == cr.TESE_PRESERVADA
        assert resultado["retorno_acumulado_pct"] == round((112.0 - 100.0) / 100.0 * 100, 2)
        assert len(resultado["eventos"]) == 1

    def test_ativo_fora_da_carteira_usa_preco_do_ultimo_acompanhamento(self):
        historico = [
            _evento_entrada_fake(preco_referencia=50.0, registrado_em="2026-11-13T10:00:00+00:00"),
            _evento("saida_da_carteira", {"peso_pct": 10.0}, None, "2026-11-20T10:00:00+00:00"),
        ]
        acompanhamento = [{"ticker": "PETR4", "data_referencia": "2026-11-13",
                            "preco_referencia": 50.0, "preco_atual": 55.0}]
        with patch.object(cr, "listar_historico_alteracoes", return_value=historico), \
             patch.object(cr, "obter_acompanhamento", return_value=acompanhamento), \
             patch.object(cr, "obter_ultima_carteira_persistida", return_value=[]), \
             patch.object(cr, "_benchmark_desde", return_value=None):
            resultado = cr.estado_tese("PETR4")
        assert resultado["em_carteira"] is False
        assert resultado["preco_atual"] == 55.0
        assert resultado["estado"]["classificacao"] == cr.TESE_EM_REVISAO

    def test_retorno_relativo_pct_usa_benchmark_quando_disponivel(self):
        historico = [_evento_entrada_fake(preco_referencia=100.0)]
        item_atual = {"ticker": "PETR4", "preco_referencia": 120.0}
        with patch.object(cr, "listar_historico_alteracoes", return_value=historico), \
             patch.object(cr, "obter_acompanhamento", return_value=[]), \
             patch.object(cr, "obter_ultima_carteira_persistida", return_value=[item_atual]), \
             patch.object(cr, "_benchmark_desde", return_value={"indice": "IBOVESPA", "retorno_pct": 5.0,
                                                                  "preco_entrada": 1.0, "preco_atual": 1.05}):
            resultado = cr.estado_tese("PETR4")
        assert resultado["retorno_acumulado_pct"] == 20.0
        assert resultado["retorno_relativo_pct"] == 15.0

    def test_cotacao_viva_usada_so_quando_mais_nada_disponivel(self):
        historico = [_evento_entrada_fake(preco_referencia=100.0)]
        with patch.object(cr, "listar_historico_alteracoes", return_value=historico), \
             patch.object(cr, "obter_acompanhamento", return_value=[]), \
             patch.object(cr, "obter_ultima_carteira_persistida", return_value=[]), \
             patch.object(cr, "_benchmark_desde", return_value=None):
            resultado = cr.estado_tese("PETR4", provedor_cotacao=lambda t: {"preco": 115.0})
        assert resultado["preco_atual"] == 115.0

    def test_nunca_lanca_quando_cotacao_viva_falha(self):
        historico = [_evento_entrada_fake(preco_referencia=100.0)]
        with patch.object(cr, "listar_historico_alteracoes", return_value=historico), \
             patch.object(cr, "obter_acompanhamento", return_value=[]), \
             patch.object(cr, "obter_ultima_carteira_persistida", return_value=[]), \
             patch.object(cr, "_benchmark_desde", return_value=None):
            def _boom(ticker):
                raise ConnectionError("sem rede")
            resultado = cr.estado_tese("PETR4", provedor_cotacao=_boom)
        assert resultado["preco_atual"] is None

    def test_itens_atuais_injetado_evita_buscar_a_tabela_de_novo(self):
        """UI chamando estado_tese() pra VÁRIOS tickers na mesma
        renderização deve poder passar itens_atuais pré-buscado uma única
        vez (achado de performance - mesmo padrão já corrigido em
        data/radar_quedas.py:listar_carteiras)."""
        historico = [_evento_entrada_fake(preco_referencia=100.0)]
        item_atual = {"ticker": "PETR4", "preco_referencia": 110.0}
        with patch.object(cr, "listar_historico_alteracoes", return_value=historico), \
             patch.object(cr, "obter_acompanhamento", return_value=[]), \
             patch.object(cr, "obter_ultima_carteira_persistida") as obter_itens, \
             patch.object(cr, "_benchmark_desde", return_value=None):
            resultado = cr.estado_tese("PETR4", itens_atuais=[item_atual])
        obter_itens.assert_not_called()
        assert resultado["preco_atual"] == 110.0


# ---------------------------------------------------------------------
# REVISÃO INDEPENDENTE DA PR #372 (achado crítico 3)
# ---------------------------------------------------------------------

def test_confianca_de_evidencia_insuficiente_exclui_da_alocacao_real():
    """Este módulo aloca CAPITAL REAL e só lia `sinal_comite["confianca"]`
    - a confiança que mede cobertura de dimensões do score. Um ticker com
    sinal COMPRA e score positivo, mas cuja confiança de EVIDÊNCIA
    (consolidacao.py:_confianca) é INSUFICIENTE, continuava entrando na
    carteira apesar de a medida mais rigorosa do próprio terminal já ter
    reprovado. Critério adotado: a mais restritiva vence - basta UMA das
    duas ser INSUFICIENTE pra excluir."""
    linhas = [
        _linha("PETR4", sinal="COMPRA", confianca="ALTA", score=9, confianca_evidencia="ALTA"),
        # score "confiante", evidência inexistente -> fora
        _linha("VALE3", sinal="COMPRA", confianca="MEDIA", score=8, confianca_evidencia="INSUFICIENTE"),
    ]
    with patch("data.research.classificacao.classificar_setor",
               _setores_fake({"PETR4": "Petróleo", "VALE3": "Mineração"})):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas),
            incluir_liquidez=False, incluir_macro=False,
        )
    assert [i["ticker"] for i in carteira["itens"]] == ["PETR4"]
    assert carteira["universo_elegivel"] == 1


def test_confianca_de_evidencia_fraca_mas_nao_insuficiente_continua_elegivel():
    """BAIXA não exclui - só INSUFICIENTE. O critério de exclusão não foi
    endurecido além do que já valia pra outra confiança; as duas fórmulas
    seguem intactas."""
    linhas = [_linha("PETR4", sinal="COMPRA", confianca="MEDIA", score=7,
                     confianca_evidencia="BAIXA")]
    with patch("data.research.classificacao.classificar_setor", _setores_fake({"PETR4": "Petróleo"})):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas),
            incluir_liquidez=False, incluir_macro=False,
        )
    assert [i["ticker"] for i in carteira["itens"]] == ["PETR4"]
    # e a ficha do ativo expõe AS DUAS confianças, nunca só uma
    item = carteira["itens"][0]
    assert item["confianca_comite"] == "MEDIA"
    assert item["confianca_evidencia_comite"] == "BAIXA"


def test_analise_antiga_sem_confianca_de_evidencia_nao_e_excluida_por_ausencia():
    """Ausência de dado não é reprovação: análise gravada antes de a
    consolidação expor o campo continua elegível pela regra antiga."""
    linhas = [_linha("PETR4", sinal="COMPRA", confianca="ALTA", score=9, confianca_evidencia=None)]
    with patch("data.research.classificacao.classificar_setor", _setores_fake({"PETR4": "Petróleo"})):
        carteira = cr.montar_carteira_recomendada(
            agora=_AGORA, provedor_analises=_provedor(linhas),
            incluir_liquidez=False, incluir_macro=False,
        )
    assert [i["ticker"] for i in carteira["itens"]] == ["PETR4"]
    assert carteira["itens"][0]["confianca_evidencia_comite"] is None

# -*- coding: utf-8 -*-
"""data/coordenador_central/watchdog_orfas.py - watchdog automático que
fecha análises travadas em EM_ANDAMENTO (docs/auditoria-comite-drift-check-
20261201.md, seção 2.1: nenhum mecanismo de código fazia isso antes desta
missão, 2026-12-02).

Mesmo padrão de tests/test_scripts_encerrar_analises_orfas.py: cliente
Supabase 100% fake local (só o subconjunto de supabase-py usado:
select/eq/lt/order/execute e update/eq/execute), nenhum teste toca produção.
Cobre especificamente os 3 cenários pedidos pela missão: órfã antiga é
fechada; análise realmente em andamento (dentro do timeout) nunca é
tocada; execução sem nenhuma órfã não escreve nada - mais a integração com
jobs/comite_noturno.py (chamado automaticamente, nunca derruba a rodada
principal se falhar) e o alinhamento do limiar com o timeout real do
executor."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.coordenador_central import fluxos, persistencia, watchdog_orfas
from jobs import comite_noturno as job


# ============================================================
# Cliente fake - mesmo subconjunto de supabase-py usado pelo script manual.
# ============================================================

class _Resposta:
    def __init__(self, data):
        self.data = data


class _TabelaFake:
    def __init__(self, cliente, nome):
        self.cliente = cliente
        self.nome = nome
        self._op = None
        self._payload = None
        self._filtros_eq = []
        self._filtros_lt = []
        self._order = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def update(self, payload):
        self._op, self._payload = "update", dict(payload)
        return self

    def eq(self, campo, valor):
        self._filtros_eq.append((campo, valor))
        return self

    def lt(self, campo, valor):
        self._filtros_lt.append((campo, valor))
        return self

    def order(self, campo, desc=False):
        self._order = (campo, desc)
        return self

    def _bate_filtros(self, linha):
        if not all(linha.get(c) == v for c, v in self._filtros_eq):
            return False
        for campo, valor in self._filtros_lt:
            if not (linha.get(campo) is not None and linha.get(campo) < valor):
                return False
        return True

    def execute(self):
        linhas = self.cliente.tabelas.setdefault(self.nome, {})
        if self._op == "update":
            self.cliente.chamadas_update.append(dict(self._payload))
            atualizadas = []
            for linha in linhas.values():
                if all(linha.get(c) == v for c, v in self._filtros_eq):
                    linha.update(self._payload)
                    atualizadas.append(linha)
            return _Resposta(atualizadas)
        if self._op == "select":
            resultado = [l for l in linhas.values() if self._bate_filtros(l)]
            if self._order:
                campo, desc = self._order
                resultado = sorted(resultado, key=lambda l: l.get(campo) or "", reverse=desc)
            return _Resposta(resultado)
        return _Resposta([])


class _ClienteFake:
    def __init__(self):
        self.tabelas = {}
        self.chamadas_update = []

    def table(self, nome):
        return _TabelaFake(self, nome)


def _agora():
    return datetime.now(timezone.utc)


def _linha_analise(id_, ticker, segundos_atras, status="EM_ANDAMENTO"):
    iniciado = (_agora() - timedelta(seconds=segundos_atras)).isoformat()
    return {
        "id": id_, "ticker": ticker, "tipo_fluxo": "analise_ticker",
        "status": status, "iniciado_em": iniciado, "duracao_ms": None, "erro": None,
    }


def _popular(cliente, linhas):
    for linha in linhas:
        cliente.tabelas.setdefault("coordenador_analises", {})[linha["id"]] = dict(linha)


def _patch_persistencia_cliente(cliente):
    return patch.object(persistencia, "obter_cliente", return_value=cliente)


# ============================================================
# Critério: limiar alinhado com o timeout real do executor
# (fluxos._TIMEOUT_GRUPO_PRINCIPAL_SEG), com margem de segurança.
# ============================================================

def test_timeout_watchdog_e_multiplo_do_timeout_do_grupo_principal():
    """Alinhamento pedido pela missão: o limiar automático deve ser
    derivado de fluxos._TIMEOUT_GRUPO_PRINCIPAL_SEG (240s), não um número
    independente escolhido à mão - se o timeout do executor mudar, o
    limiar do watchdog acompanha."""
    assert watchdog_orfas.TIMEOUT_WATCHDOG_ORFAS_SEG == (
        fluxos._TIMEOUT_GRUPO_PRINCIPAL_SEG * watchdog_orfas.MARGEM_MULTIPLICADOR_TIMEOUT
    )
    # Margem de 2-4x: 2-3x era a faixa original da missão (só caminho sem
    # IA real em produção); ampliada pra 4x em 2026-12-03 junto da ativação
    # de SINTESE_IA_COMITE_ATIVA=true (ver docstring do módulo) - ainda sem
    # amostra real de duração com IA, a margem teórica foi alargada em vez
    # de mantida apertada.
    assert 2 <= watchdog_orfas.MARGEM_MULTIPLICADOR_TIMEOUT <= 4
    # Bem acima do pior caso teórico (~420s com síntese IA, ver docstring
    # do módulo) e do pior caso real já observado (~21s, sem IA) - nunca
    # classificaria uma análise genuinamente em andamento como órfã.
    assert watchdog_orfas.TIMEOUT_WATCHDOG_ORFAS_SEG >= 600


# ============================================================
# Cenário 1 (pedido explícito da missão): análise órfã antiga é fechada.
# ============================================================

def test_analise_orfa_antiga_e_fechada_pelo_watchdog():
    cliente = _ClienteFake()
    _popular(cliente, [_linha_analise("travada", "VALE3", segundos_atras=205 * 3600)])
    with _patch_persistencia_cliente(cliente):
        resultado = watchdog_orfas.executar_watchdog(cliente)

    assert resultado == {"disponivel": True, "encontradas": 1, "encerradas": 1, "falhas": 0}
    linha = cliente.tabelas["coordenador_analises"]["travada"]
    assert linha["status"] == "ERRO"
    assert linha["concluido_em"] is not None
    assert "FECHAMENTO_AUTOMATICO_WATCHDOG" in linha["erro"]
    # Nunca inventa resultado - não existe mais o dado real da análise.
    assert linha.get("resultado") is None
    # Registro original preservado - nunca deletado.
    assert linha["id"] == "travada"
    assert linha["ticker"] == "VALE3"


# ============================================================
# Cenário 2 (pedido explícito da missão): análise em andamento de verdade
# (dentro do timeout) NÃO é tocada.
# ============================================================

def test_analise_genuinamente_em_andamento_nunca_e_tocada():
    """Risco central: uma análise iniciada há poucos minutos (bem dentro
    do pior caso real/teórico de execução) nunca deve ser fechada, mesmo
    que o watchdog rode nesse meio-tempo."""
    cliente = _ClienteFake()
    _popular(cliente, [_linha_analise("ativa", "PETR4", segundos_atras=60)])
    with _patch_persistencia_cliente(cliente):
        resultado = watchdog_orfas.executar_watchdog(cliente)

    assert resultado == {"disponivel": True, "encontradas": 0, "encerradas": 0, "falhas": 0}
    assert cliente.chamadas_update == []
    assert cliente.tabelas["coordenador_analises"]["ativa"]["status"] == "EM_ANDAMENTO"


def test_mistura_so_fecha_a_realmente_travada_preserva_a_ativa():
    cliente = _ClienteFake()
    _popular(cliente, [
        _linha_analise("ativa", "PETR4", segundos_atras=30),
        _linha_analise("travada", "VALE3", segundos_atras=205 * 3600),
        _linha_analise("concluida", "ITUB4", segundos_atras=500 * 3600, status="CONCLUIDA"),
    ])
    with _patch_persistencia_cliente(cliente):
        resultado = watchdog_orfas.executar_watchdog(cliente)

    assert resultado["encontradas"] == 1 and resultado["encerradas"] == 1
    assert cliente.tabelas["coordenador_analises"]["ativa"]["status"] == "EM_ANDAMENTO"
    assert cliente.tabelas["coordenador_analises"]["travada"]["status"] == "ERRO"
    # Status final (não-EM_ANDAMENTO) antigo nunca é tocado mesmo sendo mais
    # antigo ainda - o filtro é só sobre status == EM_ANDAMENTO.
    assert cliente.tabelas["coordenador_analises"]["concluida"]["status"] == "CONCLUIDA"


# ============================================================
# Cenário 3 (pedido explícito da missão): sem nenhuma órfã, não faz nada.
# ============================================================

def test_execucao_sem_nenhuma_orfa_nao_escreve_nada():
    cliente = _ClienteFake()
    _popular(cliente, [_linha_analise("ativa", "PETR4", segundos_atras=5)])
    with _patch_persistencia_cliente(cliente):
        resultado = watchdog_orfas.executar_watchdog(cliente)

    assert resultado == {"disponivel": True, "encontradas": 0, "encerradas": 0, "falhas": 0}
    assert cliente.chamadas_update == []


def test_tabela_vazia_nao_escreve_nada():
    cliente = _ClienteFake()
    with _patch_persistencia_cliente(cliente):
        resultado = watchdog_orfas.executar_watchdog(cliente)
    assert resultado == {"disponivel": True, "encontradas": 0, "encerradas": 0, "falhas": 0}
    assert cliente.chamadas_update == []


# ============================================================
# Degradação segura: Supabase indisponível / consulta falha - nunca lança.
# ============================================================

def test_supabase_indisponivel_nao_lanca_e_sinaliza_indisponivel():
    with patch.object(watchdog_orfas, "obter_cliente", return_value=None):
        resultado = watchdog_orfas.executar_watchdog(None)
    assert resultado == {"disponivel": False, "encontradas": 0, "encerradas": 0, "falhas": 0}


def test_falha_na_consulta_nao_lanca_e_sinaliza_indisponivel():
    class _ClienteQuebrado:
        def table(self, _nome):
            raise RuntimeError("timeout de rede simulado")

    resultado = watchdog_orfas.executar_watchdog(_ClienteQuebrado())
    assert resultado == {"disponivel": False, "encontradas": 0, "encerradas": 0, "falhas": 0}


# ============================================================
# Integração com jobs/comite_noturno.py: chamado automaticamente a cada
# rodada, antes de qualquer análise nova; falha isolada não derruba o job.
# ============================================================

def test_comite_noturno_chama_watchdog_orfas_antes_da_rodada():
    cliente = object()  # basta identidade pra conferir call_args
    with patch.object(job, "obter_cliente", return_value=cliente), \
         patch.object(job, "executar_watchdog_orfas",
                       return_value={"disponivel": True, "encontradas": 2, "encerradas": 2, "falhas": 0}) as watchdog_mock, \
         patch.object(job, "uniao_watchlists_todos_usuarios", return_value=set()), \
         patch.object(job, "listar_carteiras", return_value=[]), \
         patch.object(job, "_tickers_com_analise_recente", return_value=set()), \
         patch.object(job, "_iniciar_execucao", return_value=1), \
         patch.object(job, "_concluir_execucao", return_value=True):
        assert job.executar() == 0
    watchdog_mock.assert_called_once_with(cliente)


def test_comite_noturno_continua_a_rodada_mesmo_se_watchdog_orfas_falhar():
    cliente = object()
    with patch.object(job, "obter_cliente", return_value=cliente), \
         patch.object(job, "executar_watchdog_orfas", side_effect=RuntimeError("falha simulada")), \
         patch.object(job, "uniao_watchlists_todos_usuarios", return_value=set()), \
         patch.object(job, "listar_carteiras", return_value=[]), \
         patch.object(job, "_tickers_com_analise_recente", return_value=set()), \
         patch.object(job, "_iniciar_execucao", return_value=1), \
         patch.object(job, "_concluir_execucao", return_value=True):
        assert job.executar() == 0

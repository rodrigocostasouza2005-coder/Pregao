# -*- coding: utf-8 -*-
"""Testes das adicoes de arquitetura em data/research/store.py (auditoria
Agente A, 2026-11-12): contagem de duplicidade (metrica pura),
persistencia das colunas ADITIVAS do contrato ampliado (mesmo padrao
defensivo ja usado pra 'publicado_em', ver tests/test_research_fase3.py)
e o versionamento best-effort pra research_itens_historico (tabela
PROPOSTA, nunca aplicada por este agente - ver sql/research_itens_
historico.sql). Tudo mockado (Supabase fake em memoria), nunca faz
chamada de rede/banco real.

Uso: python -m pytest tests/test_research_store_contrato.py"""
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import data.research.store as store_mod


# ============================================================
# contar_duplicados (metrica pura)
# ============================================================

def test_contar_duplicados_vazio():
    assert store_mod.contar_duplicados([]) == 0


def test_contar_duplicados_sem_nenhum_repetido():
    itens = [{"link": "https://x/1"}, {"link": "https://x/2"}]
    assert store_mod.contar_duplicados(itens) == 0


def test_contar_duplicados_conta_links_repetidos():
    itens = [
        {"link": "https://x/1"}, {"link": "https://x/2"}, {"link": "https://x/1"},
    ]
    assert store_mod.contar_duplicados(itens) == 1


def test_contar_duplicados_ignora_item_sem_link():
    itens = [{"link": "https://x/1"}, {"titulo": "sem link"}, {}]
    assert store_mod.contar_duplicados(itens) == 0


# ============================================================
# Fake de cliente Supabase com select() e upsert() independentes -
# generaliza _cliente_upsert de tests/test_research_fase3.py (que so'
# cobria upsert) pra tambem cobrir o SELECT que _versionar_antes_do_upsert
# faz antes do upsert principal.
# ============================================================

class _ClienteFakeCompleto:
    def __init__(self, linhas_existentes: dict = None, efeitos_upsert: list = None, falhar_insert_historico: bool = False,
                 max_links_por_select: int = None, erro_insert_historico: Exception = None):
        self._linhas = dict(linhas_existentes or {})  # link -> linha (simula research_itens)
        self._efeitos_upsert = list(efeitos_upsert or [None])  # 1 por chamada de upsert().execute()
        self._falhar_insert_historico = falhar_insert_historico
        # Excecao ESPECIFICA pro insert em research_itens_historico (ex:
        # simular PGRST205 "tabela ausente" vs. qualquer outro erro real -
        # ver _erro_e_tabela_ausente em store.py). Quando None e
        # falhar_insert_historico=True, usa a mensagem generica de "tabela
        # nao existe" (comportamento default ja existente antes desta
        # adicao).
        self._erro_insert_historico = erro_insert_historico
        # Simula o limite real de tamanho da URL/query string do PostgREST:
        # um `in_` com mais links que isso estoura, igual ao
        # httpx.InvalidURL("query too long") visto na coleta da CVM.
        self._max_links_por_select = max_links_por_select
        self.upsert_payloads = []
        self.historico_inserts = []
        self.selects_in = []  # 1 entrada por SELECT ... in_("link", [...]) executado
        self._tabela = None

    def table(self, nome):
        self._tabela = nome
        return self

    def select(self, *_a, **_k):
        self._op = "select"
        return self

    def in_(self, campo, valores):
        self._in_campo, self._in_valores = campo, valores
        return self

    def eq(self, *_a, **_k):
        return self

    def order(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def upsert(self, payload, **_k):
        self._op = "upsert"
        self._payload = payload
        return self

    def insert(self, payload, **_k):
        self._op = "insert"
        self._payload = payload
        return self

    def execute(self):
        if self._tabela == "research_itens" and self._op == "select":
            self.selects_in.append(list(self._in_valores))
            if self._max_links_por_select is not None and len(self._in_valores) > self._max_links_por_select:
                raise Exception(
                    f"InvalidURL: query too long ({len(self._in_valores)} links no filtro `in`)"
                )
            linhas = [self._linhas[link] for link in self._in_valores if link in self._linhas]
            return _Resposta(linhas)
        if self._tabela == "research_itens" and self._op == "upsert":
            self.upsert_payloads.append(self._payload)
            efeito = self._efeitos_upsert.pop(0) if self._efeitos_upsert else None
            if efeito is not None:
                raise efeito
            for linha in self._payload:
                self._linhas[linha["link"]] = linha
            return _Resposta(self._payload)
        if self._tabela == "research_itens_historico" and self._op == "insert":
            if self._falhar_insert_historico:
                # Mensagem real do PostgREST pra tabela ausente (PGRST205),
                # mesmo formato usado em data/coletores_status.py/ia_cache.py/
                # posicoes.py - nao a mensagem generica do Postgres puro
                # ("relation ... does not exist"), que e' o que um erro de
                # conexao DIRETA levantaria, nunca o supabase-py real.
                raise self._erro_insert_historico or Exception(
                    "Could not find the table 'public.research_itens_historico' "
                    "in the schema cache (PGRST205)"
                )
            self.historico_inserts.append(self._payload)
            return _Resposta(self._payload)
        return _Resposta([])


class _Resposta:
    def __init__(self, data):
        self.data = data


# ============================================================
# Colunas ADITIVAS do contrato ampliado (empresa/setor/preco_referencia/
# horizonte/texto_integral_disponivel) - mesmo padrao defensivo ja
# comprovado pra 'publicado_em'.
# ============================================================

def test_salvar_itens_inclui_colunas_novas_quando_presentes():
    cliente = _ClienteFakeCompleto()
    itens = [{
        "link": "https://x/1", "casa": "J.P. Morgan Global Research", "titulo": "Nota",
        "data": "2026-11-10", "autor": "", "tipo": "MACRO", "tickers": [],
        "setor": "Global Research", "empresa": None, "preco_referencia": None,
        "horizonte": None, "texto_integral_disponivel": False,
    }]
    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente):
        ok, _falha = store_mod.salvar_itens(itens)
    assert ok is True
    payload = cliente.upsert_payloads[0]
    assert payload[0]["setor"] == "Global Research"
    # texto_integral_disponivel=False e' um valor REAL (nao "ausente") -
    # tem que ir no payload mesmo sendo falsy.
    assert "texto_integral_disponivel" in payload[0]
    assert payload[0]["texto_integral_disponivel"] is False


def test_salvar_itens_sem_nenhum_item_com_campo_novo_nunca_manda_a_coluna():
    cliente = _ClienteFakeCompleto()
    itens = [{
        "link": "https://x/2", "casa": "Nord Research", "titulo": "Resultado",
        "data": "2026-11-10", "autor": "Fabiano Vaz", "tipo": "ACOES", "tickers": ["PETR4"],
    }]
    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente):
        store_mod.salvar_itens(itens)
    payload = cliente.upsert_payloads[0]
    assert "setor" not in payload[0]
    assert "empresa" not in payload[0]
    assert "preco_referencia" not in payload[0]
    assert "horizonte" not in payload[0]
    assert "texto_integral_disponivel" not in payload[0]


def test_salvar_itens_coluna_nova_ausente_no_banco_cai_pro_retry_sem_ela():
    cliente = _ClienteFakeCompleto(
        efeitos_upsert=[Exception("column research_itens.setor does not exist"), None],
    )
    itens = [{
        "link": "https://x/3", "casa": "Citi Global Insights", "titulo": "Nota",
        "data": "2026-11-10", "autor": "", "tipo": "MACRO", "tickers": [], "setor": "Equities",
    }]
    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente):
        ok, _falha = store_mod.salvar_itens(itens)
    assert ok is True
    assert len(cliente.upsert_payloads) == 2
    assert "setor" not in cliente.upsert_payloads[1][0]


# ============================================================
# Versionamento best-effort (research_itens_historico)
# ============================================================

def test_versionamento_arquiva_quando_titulo_muda_pro_mesmo_link():
    cliente = _ClienteFakeCompleto(linhas_existentes={
        "https://x/4": {
            "link": "https://x/4", "casa": "BTG Pactual Research", "titulo": "Versão antiga",
            "data": "2026-11-10", "autor": "", "tipo": "ACOES", "tickers": ["PETR4"],
            "resumo": "resumo salvo antes", "modelo_resumo": "modelo-x",
            "preco_alvo": 40.0, "recomendacao": "COMPRA", "coletado_em": "2026-11-10T09:00:00+00:00",
        },
    })
    itens = [{
        "link": "https://x/4", "casa": "BTG Pactual Research", "titulo": "Versão corrigida",
        "data": "2026-11-10", "autor": "", "tipo": "ACOES", "tickers": ["PETR4"],
    }]
    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente):
        ok, _falha = store_mod.salvar_itens(itens)
    assert ok is True
    assert len(cliente.historico_inserts) == 1
    arquivada = cliente.historico_inserts[0][0]
    assert arquivada["titulo"] == "Versão antiga"
    assert arquivada["resumo"] == "resumo salvo antes"
    assert arquivada["preco_alvo"] == 40.0
    assert arquivada["link"] == "https://x/4"


def test_versionamento_nao_arquiva_quando_titulo_e_data_sao_identicos():
    """Recoleta de rotina (fonte continua listando o mesmo relatorio, sem
    mudar titulo/data) NUNCA gera linha de historico - so' mudanca real
    conta como 'nova versao' (ver _CAMPOS_VERSAO)."""
    cliente = _ClienteFakeCompleto(linhas_existentes={
        "https://x/5": {
            "link": "https://x/5", "casa": "Monte Bravo", "titulo": "Mesmo título",
            "data": "2026-11-10", "autor": "", "tipo": "ACOES", "tickers": ["WEGE3"],
            "coletado_em": "2026-11-10T09:00:00+00:00",
        },
    })
    itens = [{
        "link": "https://x/5", "casa": "Monte Bravo", "titulo": "Mesmo título",
        "data": "2026-11-10", "autor": "", "tipo": "ACOES", "tickers": ["WEGE3"],
    }]
    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente):
        ok, _falha = store_mod.salvar_itens(itens)
    assert ok is True
    assert cliente.historico_inserts == []


def test_versionamento_sem_linha_anterior_nunca_arquiva_nada():
    """Link novo (1a coleta) - nao ha' versao anterior nenhuma pra
    arquivar."""
    cliente = _ClienteFakeCompleto()
    itens = [{
        "link": "https://x/6", "casa": "Morgan Stanley Insights", "titulo": "Nota nova",
        "data": "2026-11-10", "autor": "", "tipo": "MACRO", "tickers": [],
    }]
    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente):
        ok, _falha = store_mod.salvar_itens(itens)
    assert ok is True
    assert cliente.historico_inserts == []


def test_versionamento_tabela_historico_ausente_nunca_bloqueia_o_upsert_principal():
    """Melhor esforco: se research_itens_historico ainda nao existir
    (migracao proposta nao aplicada, erro real PGRST205 do PostgREST),
    salvar_itens continua funcionando normalmente - so' nao arquiva nada,
    e esse caso CONHECIDO (migracao pendente) nao escala pra Saude dos
    Dados (seria ruido repetido em toda coleta, sempre o mesmo motivo) -
    diferente de uma falha de insert por outro motivo real (ver proximo
    teste)."""
    cliente = _ClienteFakeCompleto(
        linhas_existentes={
            "https://x/7": {
                "link": "https://x/7", "casa": "BofA Institute", "titulo": "Versão antiga",
                "data": "2026-11-10", "autor": "", "tipo": "MACRO", "tickers": [],
                "coletado_em": "2026-11-10T09:00:00+00:00",
            },
        },
        falhar_insert_historico=True,
    )
    itens = [{
        "link": "https://x/7", "casa": "BofA Institute", "titulo": "Versão nova",
        "data": "2026-11-10", "autor": "", "tipo": "MACRO", "tickers": [],
    }]
    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente):
        ok, falha = store_mod.salvar_itens(itens)
    assert ok is True  # upsert principal segue funcionando mesmo com o historico indisponivel
    assert len(cliente.upsert_payloads) == 1
    assert cliente.upsert_payloads[0][0]["titulo"] == "Versão nova"
    assert falha is None  # migracao pendente e' caso CONHECIDO, nao escala


def test_versionamento_insert_falha_por_motivo_real_escala_pro_retorno():
    """Achado da auditoria 2026-12-01: antes desta correcao, QUALQUER
    falha no insert em research_itens_historico (nao so' tabela ausente)
    morria num print generico, nunca chegava a registrar_tentativa/Saude
    dos Dados. Com a tabela JA existindo (ou por qualquer outro motivo que
    nao seja 'tabela ausente' - aqui simulado como violacao de RLS), a
    falha tem que subir pelo retorno de salvar_itens, igual a' falha de
    LEITURA (ver test_versionamento_falha_em_todos_os_lotes_e_registrada_
    de_verdade) - e o upsert principal continua intacto."""
    cliente = _ClienteFakeCompleto(
        linhas_existentes={
            "https://x/9": {
                "link": "https://x/9", "casa": "Nord Research", "titulo": "Versão antiga",
                "data": "2026-11-10", "autor": "", "tipo": "ACOES", "tickers": ["WEGE3"],
                "coletado_em": "2026-11-10T09:00:00+00:00",
            },
        },
        falhar_insert_historico=True,
        erro_insert_historico=Exception("new row violates row-level security policy for table \"research_itens_historico\""),
    )
    itens = [{
        "link": "https://x/9", "casa": "Nord Research", "titulo": "Versão corrigida",
        "data": "2026-11-10", "autor": "", "tipo": "ACOES", "tickers": ["WEGE3"],
    }]
    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente):
        ok, falha = store_mod.salvar_itens(itens)
    assert ok is True  # upsert principal nunca e' afetado por isso
    assert len(cliente.upsert_payloads) == 1
    assert cliente.upsert_payloads[0][0]["titulo"] == "Versão corrigida"
    assert falha is not None
    assert "VERSIONAMENTO" in falha
    assert "research_itens_historico" in falha


def test_versionamento_arquiva_de_verdade_quando_tabela_existe_simula_republicacao():
    """Teste de regressao fim-a-fim do cenario real da auditoria: uma casa
    republica o MESMO link com titulo/data revisados (fonte corrigiu o
    relatorio) e, com research_itens_historico existindo (fake sem
    falhar_insert_historico = tabela presente e funcionando), a versao
    ANTERIOR e' arquivada corretamente - mesmos campos da linha antiga,
    inclusive resumo/preco_alvo/recomendacao ja' extraidos por IA antes da
    republicacao, que nunca devem ser perdidos."""
    cliente = _ClienteFakeCompleto(linhas_existentes={
        "https://casa.com/relatorio-petr4": {
            "link": "https://casa.com/relatorio-petr4", "casa": "Genial Analisa",
            "titulo": "PETR4: mantém recomendação de COMPRA", "data": "2026-12-01",
            "autor": "Equipe Genial", "tipo": "ACOES", "tickers": ["PETR4"],
            "resumo": "Resumo gerado por IA antes da republicacao.", "modelo_resumo": "llama-3.1",
            "preco_alvo": 42.5, "recomendacao": "COMPRA", "coletado_em": "2026-12-01T08:00:00+00:00",
        },
    })
    itens = [{
        # mesmo link, titulo E data mudaram (fonte republicou corrigido)
        "link": "https://casa.com/relatorio-petr4", "casa": "Genial Analisa",
        "titulo": "PETR4: eleva preço-alvo após revisão de guidance", "data": "2026-12-02",
        "autor": "Equipe Genial", "tipo": "ACOES", "tickers": ["PETR4"],
    }]
    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente):
        ok, falha = store_mod.salvar_itens(itens)

    assert ok is True
    assert falha is None
    # a versao ANTERIOR foi arquivada integralmente, com o resumo/preco-alvo
    # que ela ja tinha (nunca o texto completo do relatorio original)
    assert len(cliente.historico_inserts) == 1
    arquivada = cliente.historico_inserts[0][0]
    assert arquivada["titulo"] == "PETR4: mantém recomendação de COMPRA"
    assert arquivada["data"] == "2026-12-01"
    assert arquivada["resumo"] == "Resumo gerado por IA antes da republicacao."
    assert arquivada["preco_alvo"] == 42.5
    assert arquivada["recomendacao"] == "COMPRA"
    # research_itens (upsert principal) ja reflete a versao NOVA
    assert cliente.upsert_payloads[0][0]["titulo"] == "PETR4: eleva preço-alvo após revisão de guidance"
    assert cliente.upsert_payloads[0][0]["data"] == "2026-12-02"


def test_versionar_antes_do_upsert_leitura_falha_nunca_propaga():
    """Mesmo melhor-esforco do lado da LEITURA (nao so' da escrita) - se
    o SELECT falhar por qualquer motivo, salvar_itens segue pro upsert
    principal sem versionar nada."""
    cliente = MagicMock()
    cliente.table.return_value.select.return_value.in_.return_value.execute.side_effect = Exception("timeout")
    itens = [{
        "link": "https://x/8", "casa": "X", "titulo": "Y", "data": "2026-11-10",
        "autor": "", "tipo": "MACRO", "tickers": [],
    }]
    # chamada direta (nao via salvar_itens) - isola a funcao, sem depender
    # do upsert() tambem estar mockado corretamente no MagicMock generico.
    # devolve o motivo da falha (nunca lanca, nunca guarda em estado de
    # modulo) - quem chamou decide o que fazer com ele.
    falha = store_mod._versionar_antes_do_upsert(cliente, itens)
    assert falha is not None and "VERSIONAMENTO" in falha


# ============================================================
# Lote grande (auditoria 2026-11-26): o SELECT das versoes atuais era um
# unico `in_("link", links)` com TODOS os links da coleta. Na CVM (~700
# documentos por rodada) a URL estourava (httpx.InvalidURL "query too
# long" / "JSON could not be generated"), a excecao caia no except de
# melhor-esforco e o versionamento NUNCA rodava - sem nada registrado
# alem de um print. Agora a consulta e' fatiada em lotes de
# _LOTE_CONSULTA_VERSIONAMENTO links.
# ============================================================

def _itens_lote(n: int, titulo: str = "Versão nova") -> list:
    return [
        {
            "link": f"https://cvm.gov.br/documento/{i:06d}/ver-documento-com-url-bem-longa",
            "casa": "CVM", "titulo": titulo, "data": "2026-11-26",
            "autor": "", "tipo": "FATO_RELEVANTE", "tickers": [],
        }
        for i in range(n)
    ]


def test_versionamento_fatia_consulta_em_lotes_em_coleta_grande():
    """700 links: o fake recusa qualquer SELECT com mais de 200 links no
    filtro `in` (como o cliente HTTP real recusava a URL). Antes do fix a
    unica consulta estourava e nada era versionado; agora sao 5 lotes de
    ate' 150 e o versionamento funciona de verdade."""
    itens = _itens_lote(700)
    # a versao ANTERIOR de 1 link especifico difere no titulo -> tem que ser arquivada
    link_mudou = itens[500]["link"]
    cliente = _ClienteFakeCompleto(
        linhas_existentes={
            link_mudou: {
                "link": link_mudou, "casa": "CVM", "titulo": "Versão antiga",
                "data": "2026-11-26", "autor": "", "tipo": "FATO_RELEVANTE", "tickers": [],
                "coletado_em": "2026-11-25T09:00:00+00:00",
            },
        },
        max_links_por_select=200,
    )
    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente):
        ok, falha = store_mod.salvar_itens(itens)

    assert ok is True
    assert falha is None  # nenhuma falha a registrar
    assert len(cliente.selects_in) == 5  # ceil(700 / 150)
    assert all(len(fatia) <= store_mod._LOTE_CONSULTA_VERSIONAMENTO for fatia in cliente.selects_in)
    # todos os links consultados, nenhum perdido/duplicado entre lotes
    consultados = [link for fatia in cliente.selects_in for link in fatia]
    assert consultados == [it["link"] for it in itens]
    assert len(cliente.historico_inserts) == 1
    assert cliente.historico_inserts[0][0]["titulo"] == "Versão antiga"


def test_versionamento_lote_grande_nao_registra_falha_quando_funciona():
    """Caminho normal de lote grande sem nenhum limite artificial: 700
    links, 5 lotes, zero falha - a instrumentacao nova nunca marca a
    coleta como parcial sem motivo real."""
    cliente = _ClienteFakeCompleto()
    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente):
        ok, falha = store_mod.salvar_itens(_itens_lote(700))
    assert ok is True
    assert len(cliente.selects_in) == 5
    assert falha is None


def test_versionamento_falha_em_todos_os_lotes_e_registrada_de_verdade():
    """Se fatiar nao resolve (falha em TODOS os lotes), a falha para de
    morrer num print: volta no RETORNO de salvar_itens pra quem chamou
    registrar na Saude dos Dados. O upsert principal continua intacto
    (melhor esforco preservado)."""
    cliente = _ClienteFakeCompleto(max_links_por_select=0)  # todo SELECT falha
    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente):
        ok, falha = store_mod.salvar_itens(_itens_lote(300))

    assert ok is True  # upsert principal nunca e' afetado
    assert falha is not None
    assert "VERSIONAMENTO" in falha
    assert "2/2 lote(s)" in falha


def test_versionamento_falha_parcial_de_lote_nao_derruba_os_outros():
    """1 lote falha, os demais funcionam: as versoes anteriores que DERAM
    pra ler sao arquivadas normalmente e nada e' marcado como falha total
    (a coleta nao vira 'parcial' por um lote isolado)."""
    itens = _itens_lote(300)
    link_mudou = itens[200]["link"]  # cai no 2o lote (indices 150-299)
    cliente = _ClienteFakeCompleto(
        linhas_existentes={
            link_mudou: {
                "link": link_mudou, "casa": "CVM", "titulo": "Versão antiga",
                "data": "2026-11-26", "autor": "", "tipo": "FATO_RELEVANTE", "tickers": [],
                "coletado_em": "2026-11-25T09:00:00+00:00",
            },
        },
    )
    chamadas = {"n": 0}
    execute_original = cliente.execute

    def execute_com_falha_no_primeiro_select():
        if cliente._op == "select" and cliente._tabela == "research_itens":
            chamadas["n"] += 1
            if chamadas["n"] == 1:
                raise Exception("InvalidURL: query too long")
        return execute_original()

    import unittest.mock as mock
    with mock.patch.object(store_mod, "obter_cliente", return_value=cliente), \
            mock.patch.object(cliente, "execute", side_effect=execute_com_falha_no_primeiro_select):
        ok, falha = store_mod.salvar_itens(itens)

    assert ok is True
    assert len(cliente.historico_inserts) == 1  # o 2o lote leu e arquivou
    assert falha is None  # falha parcial != falha total


# ============================================================
# Concorrencia (revisao independente da PR #367): a 1a versao desta
# correcao guardava a falha de versionamento numa GLOBAL de modulo
# (store._ultima_falha_versionamento) pra ser consumida depois. O
# servidor Streamlit roda varias sessoes em threads do MESMO processo,
# compartilhando os globals do modulo - duas coletas concorrentes (ex:
# aba CVM numa sessao e aba RESEARCH em outra) podiam zerar/sobrescrever
# o resultado uma da outra antes do consumo, perdendo ou atribuindo
# errado a falha. Agora o motivo vem no RETORNO da propria chamada, que
# e' estado local de quem chamou - nao existe nada compartilhado pra dar
# errado.
# ============================================================

def test_duas_sessoes_concorrentes_cada_uma_ve_so_a_propria_falha():
    """2 "sessoes" em threads diferentes chamando salvar_itens ao mesmo
    tempo: a sessao A tem TODOS os SELECTs de versionamento falhando
    (falha total) e a sessao B tem todos funcionando. Cada uma tem que
    receber exatamente o proprio resultado, em qualquer intercalacao."""
    import threading
    import unittest.mock as mock

    # 1 cliente fake POR sessao/thread: A tem todo SELECT de versionamento
    # falhando (max_links_por_select=0), B tem todos funcionando. O patch
    # de obter_cliente e' feito UMA vez, na thread principal, e resolve
    # por thread - patchar dentro de cada thread faria uma sobrescrever o
    # patch da outra (artefato do teste, nao do codigo sob teste).
    clientes = {
        "A_falha_total": _ClienteFakeCompleto(max_links_por_select=0),
        "B_tudo_ok": _ClienteFakeCompleto(),
    }
    barreira = threading.Barrier(2)
    resultados = {}

    def _coletar():
        nome = threading.current_thread().name
        # garante que as 2 threads estao dentro de salvar_itens ao mesmo
        # tempo (com a global, uma zerava a falha da outra exatamente aqui)
        barreira.wait(timeout=10)
        resultados[nome] = store_mod.salvar_itens(_itens_lote(200))

    threads = [threading.Thread(target=_coletar, name=nome) for nome in clientes]
    with mock.patch.object(
        store_mod, "obter_cliente",
        side_effect=lambda: clientes[threading.current_thread().name],
    ):
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
            assert not t.is_alive()

    ok_a, falha_a = resultados["A_falha_total"]
    ok_b, falha_b = resultados["B_tudo_ok"]
    assert ok_a is True and ok_b is True  # upsert principal nunca afetado
    assert falha_a is not None and "VERSIONAMENTO" in falha_a  # a sessao A ve a propria falha
    assert falha_b is None  # a sessao B NUNCA herda a falha da sessao A


def test_store_nao_tem_mais_estado_global_de_falha():
    """Trava a correcao arquitetural: nenhum atributo de modulo guardando
    falha de versionamento (nem o consumidor que existia antes) - se
    alguem reintroduzir, este teste quebra."""
    assert not hasattr(store_mod, "_ultima_falha_versionamento")
    assert not hasattr(store_mod, "consumir_falha_versionamento")


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))

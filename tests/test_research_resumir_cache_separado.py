# -*- coding: utf-8 -*-
"""Testes da separacao de cache (correcao de 2026-12-17, investigacao
"IA cache / separar premissas do resumo") entre o RESUMO NARRATIVO (etapa
1) e o ESTAGIO POS-NARRATIVO (dados estruturados preco-alvo/recomendacao +
extracao de premissas/projecoes/riscos + gate de verificacao de citacoes,
etapas 2-4) de data/research/resumir.py:obter_resumo.

Causa raiz que este arquivo cobre (ver docstring de
data/ia_cache.py:chave_research_pos_narrativa e
data/research/resumir.py:_gerar_pos_narrativa): antes desta correcao, as 4
chamadas Groq de UMA geracao eram cacheadas como UMA SO' unidade - se o
resumo narrativo tinha sucesso mas uma chamada POSTERIOR batia em cota, a
linha inteira virava 'concluido' no cache e _gerar_resumo nunca era
chamado de novo pra aquele link: o estagio pos-narrativo ficava vazio PRA
SEMPRE. Agora sao 2 entradas de cache independentes (mesma tabela
resumos_ia_cache, mesmo padrao ja' usado por chave_imagem_news) - uma
retentativa reaproveita o resumo narrativo cacheado (nunca re-chama a IA
pra ele) e reprocessa so' o estagio pos-narrativo.

Mocka Groq (nivel mais baixo, _chamar_groq) e usa um FAKE de cliente
Supabase que simula resumos_ia_cache em memoria (mesma fake de
tests/test_ia_cache.py, duplicada aqui de proposito - ver racional la' em
store.py pra duplicar em vez de importar entre modulos de teste) - ZERO
chamada real a Groq ou Supabase.

Uso: pytest tests/test_research_resumir_cache_separado.py"""
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import data.ia_cache as ia_cache_mod
import data.research.resumir as resumir_mod
from data.research.resumir import obter_resumo


# ============================================================
# Fake de cliente Supabase (mesma logica de tests/test_ia_cache.py:
# _ClienteFake/_TabelaFake, duplicada de proposito) - simula
# resumos_ia_cache em memoria, persistente entre VARIAS chamadas a
# obter_resumo() dentro do MESMO teste (pra validar retentativa de
# verdade, nao so' comportamento de 1 chamada isolada).
# ============================================================

class _TabelaFake:
    def __init__(self, cliente):
        self.cliente = cliente
        self._filtro_chave = None
        self._op = None
        self._payload = None

    def select(self, *_a, **_k):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, campo, valor):
        if campo == "chave_documento":
            self._filtro_chave = valor
        return self

    def limit(self, _n):
        return self

    def execute(self):
        c = self.cliente
        chave = self._filtro_chave
        if self._op == "select":
            linha = c.linhas.get(chave)
            resp = MagicMock()
            resp.data = [linha] if linha else []
            return resp
        if self._op == "insert":
            chave_ins = self._payload["chave_documento"]
            if chave_ins in c.linhas:
                raise Exception("duplicate key value violates unique constraint")
            c.linhas[chave_ins] = dict(self._payload)
            resp = MagicMock()
            resp.data = [dict(self._payload)]
            return resp
        if self._op == "update":
            if chave in c.linhas:
                c.linhas[chave].update(self._payload)
            resp = MagicMock()
            resp.data = []
            return resp
        if self._op == "delete":
            c.linhas.pop(chave, None)
            resp = MagicMock()
            resp.data = []
            return resp
        raise AssertionError(f"operacao nao mockada: {self._op}")


class _ClienteFake:
    def __init__(self):
        self.linhas = {}

    def table(self, nome):
        assert nome == "resumos_ia_cache"
        return _TabelaFake(self)


# ============================================================
# Fixtures comuns
# ============================================================

_LINK = "https://casa.com/relatorio-petr4"
_TITULO = "PETR4 - Atualizacao de cobertura"
_TEXTO_RELATORIO = (
    "A empresa divulgou resultados do trimestre com destaque para a "
    "expansao de margem operacional. A administração projetou "
    "crescimento de receita para os próximos anos, citando ganhos de "
    "eficiência na cadeia produtiva e expansão da base de clientes "
    "corporativos ao longo do período analisado pela equipe de research."
)
_PREMISSA_TEXTO = "crescimento de receita projetado pela administracao"
_CITACAO_REAL = "A administração projetou crescimento de receita para os próximos anos"


def _resposta_premissas(premissa=_PREMISSA_TEXTO, tipo_documento="NAO_IDENTIFICADO"):
    return (
        f"TIPO_DOCUMENTO: {tipo_documento}\n"
        f"PREMISSAS: {premissa}\n"
        "PROJECAO_RECEITA: NAO_IDENTIFICADO\n"
        "PROJECAO_EBITDA_MARGEM: NAO_IDENTIFICADO\n"
        "PROJECAO_LUCRO: NAO_IDENTIFICADO\n"
        "RISCOS: NAO_IDENTIFICADO\n"
    )


def _resposta_dados_estruturados(preco_alvo="NAO_IDENTIFICADO", recomendacao="NAO_IDENTIFICADO"):
    return f"PRECO_ALVO: {preco_alvo}\nRECOMENDACAO: {recomendacao}\n"


@contextmanager
def _contexto_comum():
    """Mocks comuns a quase todos os testes deste arquivo - credenciais
    Groq fixas (nunca reais), fidelidade do resumo sempre aprovada (o
    foco aqui e' o cache, nao o gate de fidelidade narrativa, ja' coberto
    em tests/test_research_resumir_gate.py), extrator de texto fixo."""
    with ExitStack() as pilha:
        pilha.enter_context(patch.object(resumir_mod, "obter_texto_relatorio", return_value=(_TEXTO_RELATORIO, None)))
        pilha.enter_context(patch.object(resumir_mod.config, "obter_credenciais_groq", return_value=("fake-key", "modelo-principal")))
        pilha.enter_context(patch.object(resumir_mod.config, "obter_modelo_groq_fallback", return_value="modelo-fallback"))
        pilha.enter_context(patch.object(resumir_mod.qualidade, "validar_fidelidade", return_value=None))
        yield


def _despachar_groq(sistema_para_resposta: dict):
    """Monta um side_effect de _chamar_groq que despacha pela mensagem de
    SISTEMA (cada chamada do pipeline usa um prompt de sistema diferente
    e fixo - narrativa/_PROMPT_SISTEMA, dados estruturados/
    _PROMPT_DADOS_ESTRUTURADOS, premissas/_PROMPT_PREMISSAS_PROJECOES,
    gate/_PROMPT_VERIFICACAO_CITACOES) - nunca lanca excecao por engano
    pra uma chamada nao prevista (ajuda a pegar bug de teste cedo)."""
    def _fake(chave, modelo, mensagens, max_tokens):
        sistema = mensagens[0]["content"]
        if sistema.startswith(resumir_mod._PROMPT_SISTEMA[:80]):
            return sistema_para_resposta["narrativa"](modelo)
        if sistema == resumir_mod._PROMPT_DADOS_ESTRUTURADOS:
            return sistema_para_resposta["dados_estruturados"](modelo)
        if sistema == resumir_mod._PROMPT_PREMISSAS_PROJECOES:
            return sistema_para_resposta["premissas"](modelo)
        if sistema == resumir_mod._PROMPT_VERIFICACAO_CITACOES:
            return sistema_para_resposta["gate"](modelo)
        raise AssertionError(f"prompt de sistema inesperado: {sistema[:80]!r}")
    return _fake


# ============================================================
# 1 + 2. Falha de cota no GATE (etapa 4) -> narrativa persistida,
# estagio pos-narrativo NAO cacheado; retentativa reaproveita a
# narrativa (mock nao invocado de novo) e reprocessa so' o que faltou.
# ============================================================

def test_1_falha_de_cota_no_gate_persiste_narrativa_mas_nao_pos_narrativa():
    cliente = _ClienteFake()
    chamadas_narrativa = []

    def _narrativa(modelo):
        chamadas_narrativa.append(modelo)
        return "Resumo narrativo da PETR4, gerado com sucesso.", None

    despacho = _despachar_groq({
        "narrativa": _narrativa,
        "dados_estruturados": lambda modelo: (_resposta_dados_estruturados(), None),
        "premissas": lambda modelo: (_resposta_premissas(), None),
        # gate falha TECNICAMENTE nos 2 modelos (cota esgotada) - nunca
        # por rejeicao de conteudo real.
        "gate": lambda modelo: (None, "cota"),
    })

    salvar_resumo_mock = MagicMock(return_value=True)
    salvar_premissas_mock = MagicMock(return_value=True)

    with patch.object(ia_cache_mod, "obter_cliente", return_value=cliente), \
         patch.object(resumir_mod, "_chamar_groq", side_effect=despacho), \
         patch.object(resumir_mod.store, "salvar_resumo", salvar_resumo_mock), \
         patch.object(resumir_mod.store, "salvar_premissas", salvar_premissas_mock), \
         _contexto_comum():
        resultado = obter_resumo(_LINK, _TITULO, casa="X", tipo="ACOES", tickers=["PETR4"])

    assert resultado["resumo"] is not None
    assert chamadas_narrativa == ["modelo-principal"]
    # premissa NAO sustentada por conteudo (gate falhou tecnicamente) ->
    # tem_estrutura_acoes vira False (tipo_documento/preco_alvo/
    # recomendacao tambem NAO_IDENTIFICADO neste cenario) -> nunca
    # persiste linha vazia na biblioteca permanente.
    salvar_premissas_mock.assert_not_called()

    chave_narrativa = ia_cache_mod.chave_research(_LINK)
    chave_pos = ia_cache_mod.chave_research_pos_narrativa(_LINK)
    assert cliente.linhas.get(chave_narrativa, {}).get("status") == "concluido", \
        "etapa 1 (resumo narrativo) tem que ficar cacheada como concluida"
    assert chave_pos not in cliente.linhas, \
        "estagio pos-narrativo NUNCA pode ficar cacheado como concluido quando o gate falhou por cota"


def test_2_retentativa_reaproveita_narrativa_cacheada_e_reprocessa_so_pos_narrativo():
    """Continuacao do teste 1: representa uma 2a chamada a obter_resumo
    (ex: usuario reabre o item, ou o job em lote roda de novo no dia
    seguinte) depois que a cota se renovou - tem que reaproveitar o
    resumo narrativo (mock de narrativa NUNCA mais invocado) e conseguir
    terminar so' o estagio pos-narrativo que tinha ficado pendente."""
    cliente = _ClienteFake()
    despacho_1 = _despachar_groq({
        "narrativa": lambda modelo: ("Resumo narrativo da PETR4.", None),
        "dados_estruturados": lambda modelo: (_resposta_dados_estruturados(), None),
        "premissas": lambda modelo: (_resposta_premissas(), None),
        "gate": lambda modelo: (None, "cota"),
    })

    with patch.object(ia_cache_mod, "obter_cliente", return_value=cliente), \
         patch.object(resumir_mod, "_chamar_groq", side_effect=despacho_1), \
         patch.object(resumir_mod.store, "salvar_resumo"), \
         patch.object(resumir_mod.store, "salvar_premissas"), \
         _contexto_comum():
        resultado_1 = obter_resumo(_LINK, _TITULO, casa="X", tipo="ACOES", tickers=["PETR4"])
    assert resultado_1["resumo"] is not None
    assert resultado_1["preco_alvo"] is None

    # ------------------------------------------------------------
    # 2a chamada - cota renovada: dados estruturados agora encontra um
    # preco-alvo real, e o gate agora CONFIRMA a premissa (citacao real).
    # ------------------------------------------------------------
    chamadas_narrativa_2 = []

    def _narrativa_2(modelo):
        chamadas_narrativa_2.append(modelo)
        return "NUNCA deveria gerar isso de novo - narrativa ja' cacheada.", None

    despacho_2 = _despachar_groq({
        "narrativa": _narrativa_2,
        "dados_estruturados": lambda modelo: (_resposta_dados_estruturados("45.30", "COMPRA"), None),
        "premissas": lambda modelo: (_resposta_premissas(), None),
        "gate": lambda modelo: (f"PREMISSA_1: CITACAO: {_CITACAO_REAL}", None),
    })

    salvar_resumo_mock_2 = MagicMock(return_value=True)
    salvar_premissas_mock_2 = MagicMock(return_value=True)

    with patch.object(ia_cache_mod, "obter_cliente", return_value=cliente), \
         patch.object(resumir_mod, "_chamar_groq", side_effect=despacho_2), \
         patch.object(resumir_mod.store, "salvar_resumo", salvar_resumo_mock_2), \
         patch.object(resumir_mod.store, "salvar_premissas", salvar_premissas_mock_2), \
         _contexto_comum():
        resultado_2 = obter_resumo(_LINK, _TITULO, casa="X", tipo="ACOES", tickers=["PETR4"])

    assert chamadas_narrativa_2 == [], \
        f"a retentativa NUNCA pode re-chamar a IA pro resumo narrativo (chamadas={chamadas_narrativa_2})"
    assert resultado_2["resumo"] == resultado_1["resumo"], "resumo narrativo reaproveitado do cache, sem mudar"
    assert resultado_2["preco_alvo"] == 45.30
    assert resultado_2["recomendacao"] == "COMPRA"

    salvar_resumo_mock_2.assert_called_once()
    assert salvar_resumo_mock_2.call_args.kwargs["preco_alvo"] == 45.30
    salvar_premissas_mock_2.assert_called_once()
    assert salvar_premissas_mock_2.call_args.kwargs["premissas"] == [_PREMISSA_TEXTO]

    chave_pos = ia_cache_mod.chave_research_pos_narrativa(_LINK)
    assert cliente.linhas.get(chave_pos, {}).get("status") == "concluido"


# ============================================================
# 3. Pos-narrativo bem sucedido na 1a tentativa nunca e' reprocessado
# numa chamada seguinte (narrativa E pos-narrativo ambos cacheados).
# ============================================================

def test_3_pos_narrativo_bem_sucedido_na_1a_tentativa_e_reaproveitado():
    cliente = _ClienteFake()

    def _fake_falha_se_chamado(*_a, **_k):
        raise AssertionError("Groq NUNCA deveria ser chamado de novo - tudo ja' esta' cacheado")

    despacho_sucesso = _despachar_groq({
        "narrativa": lambda modelo: ("Resumo narrativo completo da PETR4.", None),
        "dados_estruturados": lambda modelo: (_resposta_dados_estruturados("50.00", "COMPRA"), None),
        "premissas": lambda modelo: (_resposta_premissas(), None),
        "gate": lambda modelo: (f"PREMISSA_1: CITACAO: {_CITACAO_REAL}", None),
    })

    with patch.object(ia_cache_mod, "obter_cliente", return_value=cliente), \
         patch.object(resumir_mod, "_chamar_groq", side_effect=despacho_sucesso), \
         patch.object(resumir_mod.store, "salvar_resumo") as salvar_resumo_mock, \
         patch.object(resumir_mod.store, "salvar_premissas") as salvar_premissas_mock, \
         _contexto_comum():
        resultado_1 = obter_resumo(_LINK, _TITULO, casa="X", tipo="ACOES", tickers=["PETR4"])

    assert resultado_1["resumo"] is not None
    assert resultado_1["preco_alvo"] == 50.00
    # cenario feliz (tudo funciona de 1a) - so' 1 chamada de cada (nenhuma
    # duplicada so' pra preencher o 2o cache, ver _gerar_narrativa/
    # _gerar_pos_fn em obter_resumo).
    salvar_resumo_mock.assert_called_once()
    salvar_premissas_mock.assert_called_once()

    chave_narrativa = ia_cache_mod.chave_research(_LINK)
    chave_pos = ia_cache_mod.chave_research_pos_narrativa(_LINK)
    assert cliente.linhas[chave_narrativa]["status"] == "concluido"
    assert cliente.linhas[chave_pos]["status"] == "concluido"

    # 2a chamada - TUDO ja' cacheado (narrativa e pos-narrativo) - nenhuma
    # chamada de IA de qualquer etapa pode acontecer.
    with patch.object(ia_cache_mod, "obter_cliente", return_value=cliente), \
         patch.object(resumir_mod, "_chamar_groq", side_effect=_fake_falha_se_chamado), \
         patch.object(resumir_mod.store, "salvar_resumo") as salvar_resumo_mock_2, \
         patch.object(resumir_mod.store, "salvar_premissas") as salvar_premissas_mock_2:
        resultado_2 = obter_resumo(_LINK, _TITULO, casa="X", tipo="ACOES", tickers=["PETR4"])

    assert resultado_2["preco_alvo"] == 50.00
    assert resultado_2["recomendacao"] == "COMPRA"
    salvar_resumo_mock_2.assert_not_called()
    salvar_premissas_mock_2.assert_not_called()


# ============================================================
# 4. Dados estruturados: confirmado que sofriam do MESMO problema (ver
# relatorio) - cobertos indiretamente pelos testes acima (preco_alvo so'
# e' exposto quando TODO o estagio pos-narrativo e' bem sucedido; uma
# falha tecnica em QUALQUER chamada do estagio, inclusive so' dados
# estruturados, deixa o estagio inteiro pendente pra retentativa). Este
# teste isola o caso "SO' dados estruturados falha por cota" (premissas
# nem chega a ter nada pra verificar).
# ============================================================

def test_4_falha_de_cota_so_em_dados_estruturados_tambem_fica_pendente_pra_retentativa():
    cliente = _ClienteFake()
    despacho_falha_dados = _despachar_groq({
        "narrativa": lambda modelo: ("Resumo narrativo da PETR4.", None),
        # falha TECNICA nos 2 modelos - nunca "nada identificado".
        "dados_estruturados": lambda modelo: (None, "cota"),
        "premissas": lambda modelo: (_resposta_premissas(premissa="NAO_IDENTIFICADO"), None),
        "gate": lambda modelo: ("SEM_CITACAO", None),  # nunca chamado (sem itens), mas presente por seguranca
    })

    with patch.object(ia_cache_mod, "obter_cliente", return_value=cliente), \
         patch.object(resumir_mod, "_chamar_groq", side_effect=despacho_falha_dados), \
         patch.object(resumir_mod.store, "salvar_resumo"), \
         patch.object(resumir_mod.store, "salvar_premissas") as salvar_premissas_mock, \
         _contexto_comum():
        resultado = obter_resumo(_LINK, _TITULO, casa="X", tipo="ACOES", tickers=["PETR4"])

    assert resultado["resumo"] is not None
    assert resultado["preco_alvo"] is None, \
        "preco_alvo tecnicamente falhou (cota) - nunca reportado como 'nao identificado' definitivo"
    salvar_premissas_mock.assert_not_called()

    chave_pos = ia_cache_mod.chave_research_pos_narrativa(_LINK)
    assert chave_pos not in cliente.linhas, \
        "falha tecnica SO' em dados estruturados tambem deixa o estagio pos-narrativo pendente (nao cacheado)"


# ============================================================
# 5. Cenario feliz completo (as 4 etapas funcionam de primeira) - sem
# regressao no numero de chamadas mock nem no resultado final.
# ============================================================

def test_5_cenario_feliz_completo_sem_chamada_duplicada():
    cliente = _ClienteFake()
    contador_chamadas = {"narrativa": 0, "dados_estruturados": 0, "premissas": 0, "gate": 0}

    def _contar(nome, resposta):
        def _fn(modelo):
            contador_chamadas[nome] += 1
            return resposta
        return _fn

    despacho = _despachar_groq({
        "narrativa": _contar("narrativa", ("Resumo narrativo completo e fiel da PETR4.", None)),
        "dados_estruturados": _contar("dados_estruturados", (_resposta_dados_estruturados("60.00", "COMPRA"), None)),
        "premissas": _contar("premissas", (_resposta_premissas(), None)),
        "gate": _contar("gate", (f"PREMISSA_1: CITACAO: {_CITACAO_REAL}", None)),
    })

    with patch.object(ia_cache_mod, "obter_cliente", return_value=cliente), \
         patch.object(resumir_mod, "_chamar_groq", side_effect=despacho), \
         patch.object(resumir_mod.store, "salvar_resumo"), \
         patch.object(resumir_mod.store, "salvar_premissas"), \
         _contexto_comum():
        resultado = obter_resumo(_LINK, _TITULO, casa="X", tipo="ACOES", tickers=["PETR4"])

    assert resultado["resumo"] is not None
    assert resultado["preco_alvo"] == 60.00
    assert resultado["recomendacao"] == "COMPRA"
    assert resultado["motivo_indisponivel"] is None
    # exatamente 1 chamada de cada - nunca duplicada so' pra alimentar o
    # 2o cache (ver _gerar_narrativa/_gerar_pos_fn em obter_resumo).
    assert contador_chamadas == {"narrativa": 1, "dados_estruturados": 1, "premissas": 1, "gate": 1}, \
        f"(contador_chamadas={contador_chamadas})"


# ============================================================
# 6. Os 3+1 pontos de chamada reais continuam funcionando (smoke test
# chamando obter_resumo do jeito que cada consumidor chama de verdade).
# ============================================================

def test_6a_chamada_no_formato_usado_por_ui_research_tab_linha_relatorio():
    """ui/research_tab.py:_linha_relatorio chama obter_resumo so' com
    extrator_texto/casa/tipo/tickers/data_publicacao, usa resultado["resumo"]
    e resultado["motivo_indisponivel"] - formato real das 2 chamadas em
    _linha_relatorio (linhas 234 e 330 no momento desta correcao)."""
    cliente = _ClienteFake()
    despacho = _despachar_groq({
        "narrativa": lambda modelo: ("Resumo da PETR4 via UI.", None),
        "dados_estruturados": lambda modelo: (_resposta_dados_estruturados(), None),
        "premissas": lambda modelo: (_resposta_premissas(premissa="NAO_IDENTIFICADO"), None),
        "gate": lambda modelo: ("SEM_CITACAO", None),
    })
    with patch.object(ia_cache_mod, "obter_cliente", return_value=cliente), \
         patch.object(resumir_mod, "_chamar_groq", side_effect=despacho), \
         patch.object(resumir_mod.store, "salvar_resumo"), \
         patch.object(resumir_mod.store, "salvar_premissas"), \
         _contexto_comum():
        resultado = obter_resumo(
            _LINK, _TITULO, extrator_texto=None, casa="Genial Analisa", tipo="ACOES",
            tickers=["PETR4"], data_publicacao="2026-12-01",
        )
    assert resultado["resumo"] == "Resumo da PETR4 via UI."
    assert resultado["motivo_indisponivel"] is None


def _nunca_deveria_ser_chamado(mensagem):
    def _fn(modelo):
        raise AssertionError(mensagem)
    return _fn


def test_6b_chamada_no_formato_usado_por_ui_research_tab_abrir_resumo_live():
    """ui/research_tab.py:_abrir_resumo_live (linha 234) - tipo="LIVE",
    sem _TIPOS_COM_DADOS_ESTRUTURADOS: nunca toca no 2o cache, mesmo
    comportamento de sempre."""
    cliente = _ClienteFake()
    despacho = _despachar_groq({
        "narrativa": lambda modelo: ("Resumo da Live Genial.", None),
        "dados_estruturados": _nunca_deveria_ser_chamado("LIVE nunca extrai dados estruturados"),
        "premissas": _nunca_deveria_ser_chamado("LIVE nunca extrai premissas via este caminho"),
        "gate": _nunca_deveria_ser_chamado("LIVE nunca roda o gate"),
    })
    with patch.object(ia_cache_mod, "obter_cliente", return_value=cliente), \
         patch.object(resumir_mod, "_chamar_groq", side_effect=despacho), \
         patch.object(resumir_mod.store, "salvar_resumo"), \
         patch.object(resumir_mod.store, "salvar_premissas") as salvar_premissas_mock, \
         _contexto_comum():
        resultado = obter_resumo(
            "https://youtube.com/watch?v=abc", "Morning Call 01/12", casa="Genial (Lives)", tipo="LIVE",
            tickers=[],
        )
    assert resultado["resumo"] == "Resumo da Live Genial."
    chave_pos = ia_cache_mod.chave_research_pos_narrativa("https://youtube.com/watch?v=abc")
    assert chave_pos not in cliente.linhas, "tipo LIVE nunca cria entrada no 2o cache"


def test_6c_chamada_no_formato_usado_por_jobs_research_premissas_lote():
    """jobs/research_premissas_lote.py:executar (linha 258) - mesma
    assinatura/uso (checa resultado.get('resumo')/resultado.get(
    'motivo_indisponivel'))."""
    cliente = _ClienteFake()
    despacho = _despachar_groq({
        "narrativa": lambda modelo: ("Resumo gerado pelo job em lote.", None),
        "dados_estruturados": lambda modelo: (_resposta_dados_estruturados(), None),
        "premissas": lambda modelo: (_resposta_premissas(premissa="NAO_IDENTIFICADO"), None),
        "gate": lambda modelo: ("SEM_CITACAO", None),
    })
    with patch.object(ia_cache_mod, "obter_cliente", return_value=cliente), \
         patch.object(resumir_mod, "_chamar_groq", side_effect=despacho), \
         patch.object(resumir_mod.store, "salvar_resumo"), \
         patch.object(resumir_mod.store, "salvar_premissas"), \
         _contexto_comum():
        resultado = obter_resumo(
            _LINK, "Titulo do lote", extrator_texto=None,
            casa="Genial Analisa", tipo="ACOES", tickers=["PETR4"], data_publicacao="2026-12-01",
        )
    assert resultado.get("resumo") is not None
    assert resultado.get("motivo_indisponivel") is None


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-v"]))

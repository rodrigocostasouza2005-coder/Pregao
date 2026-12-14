# -*- coding: utf-8 -*-
"""Testes da fase RESEARCH (2026-10-01): extracao estruturada
(preco-alvo/recomendacao) + historico de mudancas. So' cobre a logica
DETERMINISTICA (parsing de resposta, comparacao de snapshot) com Groq e
Supabase mockados - nao faz chamada de API real nem precisa de
.streamlit/secrets.toml, pra poder rodar em qualquer maquina/CI sem
custo nem rate limit.

Os 9 cenarios de VALIDACAO DE CONTEUDO pedidos (documento curto/longo,
com/sem preco-alvo, Morning Call, multiplos tickers etc.) foram
validados com chamadas REAIS a Groq durante o desenvolvimento desta
fase - ver PROGRESSO.md ("FASE RESEARCH") pros resultados completos.
Esse tipo de teste (qualidade de texto gerado por LLM) nao e' o que
este arquivo cobre - aqui e' so' a parte 100% determinstica/sem rede.

Uso: python tests/test_research.py (python do .venv do projeto)."""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import data.research.resumir as resumir_mod
from data.research import genial, historico
from data.research.resumir import (
    _chamar_groq_com_fallback, _extrair_dados_estruturados, obter_resumo, resumir_com_groq,
)

_FALHAS = []


def _checar(nome, condicao, detalhe=""):
    status = "OK" if condicao else "FALHOU"
    print(f"[{status}] {nome} {detalhe}")
    if not condicao:
        _FALHAS.append(nome)
        # 2026-10-10: faz a checagem REALMENTE falhar sob pytest (antes so'
        # imprimia e guardava em _FALHAS, lido so' pelo runner `__main__` -
        # sob pytest toda funcao test_* passava mesmo com condicao=False,
        # a menos que outra linha lancasse excecao por acidente; ver
        # investigacao registrada no relatorio da auditoria 2026-10-10)
        raise AssertionError(f"{nome} {detalhe}".strip())


def _cliente_mock(ultimo_snapshot_data):
    cliente = MagicMock()
    log_inserts = []
    resp = MagicMock()
    resp.data = ultimo_snapshot_data
    cliente.table.return_value.select.return_value.eq.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value = resp

    def _insert(payload):
        log_inserts.append(payload)
        m = MagicMock()
        m.execute.return_value = MagicMock()
        return m

    cliente.table.return_value.insert.side_effect = _insert
    return cliente, log_inserts


# ============================================================
# motivo_falha de resumir_com_groq sem credencial (achado real,
# investigacao de confiabilidade 2026-10-19): a propria docstring da
# funcao promete que motivo_falha e' SEMPRE None/'cota'/'indisponivel'
# (ou agora tambem 'sem_credencial') - NUNCA o texto cru de uma
# excecao/mensagem tecnica, "isso so' vai pro log, nunca pra UI". O
# branch de GROQ_API_KEY ausente quebrava essa promessa, devolvendo a
# string tecnica direto - ui/research_tab.py so' reconhecia "cota"/
# "indisponivel" como avisos st.warning claros, entao a mensagem
# tecnica caia no ramo generico e aparecia literalmente pro usuario
# final (nao expõe o VALOR da credencial, mas e' exatamente o tipo de
# mensagem tecnica que a funcao promete nunca mostrar).
# ============================================================

def test_sem_credencial_groq_devolve_codigo_reconhecido_nao_texto_cru():
    with patch.object(resumir_mod.config, "obter_credenciais_groq", return_value=("", "modelo-x")):
        resumo, motivo, dados = resumir_com_groq("texto de exemplo com conteudo suficiente", "Título")
    _checar("sc-a sem credencial -> resumo None", resumo is None)
    _checar("sc-b motivo e' o codigo reconhecido 'sem_credencial', nunca a string tecnica crua",
            motivo == "sem_credencial", f"(motivo={motivo!r})")
    _checar("sc-c 'GROQ_API_KEY' nunca aparece no motivo devolvido (nao e' pra virar texto de UI)",
            "GROQ_API_KEY" not in (motivo or ""))
    _checar("sc-d dados_estruturados vazio (nunca None), mesmo contrato dos outros motivos", dados == {})


def test_ui_research_mostra_aviso_claro_sem_credencial_nao_mensagem_tecnica():
    """ui/research_tab.py reconhece "sem_credencial" com aviso proprio -
    nao cai mais no st.caption generico que mostraria a mensagem tecnica."""
    import ui.research_tab as research_tab_mod

    rel = {"link": "https://x.com/v", "titulo": "Live X", "casa": "Genial (Lives)", "tipo": "LIVE",
           "data": "2026-10-19", "autor": "Programa X", "tickers": []}
    blocos_warning, blocos_caption = [], []
    with patch.object(research_tab_mod, "obter_resumo",
                       return_value={"resumo": None, "motivo_indisponivel": "sem_credencial"}), \
         patch.object(research_tab_mod.st, "markdown"), \
         patch.object(research_tab_mod.st, "caption", side_effect=lambda t: blocos_caption.append(t)), \
         patch.object(research_tab_mod.st, "warning", side_effect=lambda t: blocos_warning.append(t)), \
         patch.object(research_tab_mod.st, "spinner"):
        research_tab_mod._abrir_resumo_live.__wrapped__(rel, None)
    _checar("ui-a aviso claro de credencial ausente foi mostrado (st.warning, nao caption generico)",
            any("não configurado" in b for b in blocos_warning), f"(blocos={blocos_warning})")
    _checar("ui-b caption generico com motivo cru ('Resumo indisponível (sem_credencial)') NUNCA aparece",
            not any("sem_credencial" in b for b in blocos_caption), f"(blocos={blocos_caption})")


def test_snapshot_genial_desativado_nao_tenta_fonte_externa():
    with patch.object(genial, "obter_recomendacoes") as mock_recomendacoes:
        assert historico.coletar_snapshot_genial() == (0, 0)
    mock_recomendacoes.assert_not_called()


def test_coletar_todas_disponiveis_pula_genial_e_xp_desativados():
    """Genial Analisa e XP continuam disponivel=False (bloqueio
    persistente) - nunca chamam coletar_casa. Genial (Lives) NAO entra
    mais aqui: reativada em 2026-11-13 (ver test_research_casas_status.py
    :: test_genial_lives_reativada_apos_bloqueio_nao_reproduzir) - ver
    teste seguinte pra confirmar que ela agora E' coletada normalmente."""
    import data.research as research_mod
    casas_desativadas = [
        c for c in research_mod.CASAS
        if c["id"] in {"genial", "xp"}
    ]
    with patch.object(research_mod, "CASAS", casas_desativadas), \
         patch.object(research_mod, "coletar_casa") as mock_coletar:
        assert research_mod.coletar_todas_disponiveis() == {}
    mock_coletar.assert_not_called()


def test_coletar_todas_disponiveis_agora_tenta_genial_lives_reativada():
    """Regressao direta da reativacao (ver data/research/__init__.py,
    missao "LIVES GENIAL" 2026-11-13): com disponivel=True, Genial
    (Lives) passa a entrar no loop normal de coletar_todas_disponiveis -
    nunca mais pulada so' por causa da flag estatica (categoria_falha
    continua detectando bloqueio de verdade se ele voltar, mas isso e'
    tratado em tempo de coleta, nao aqui)."""
    import data.research as research_mod
    casas_lives = [c for c in research_mod.CASAS if c["id"] == "genial_lives"]
    with patch.object(research_mod, "CASAS", casas_lives), \
         patch.object(research_mod, "coletar_casa", return_value=(3, True)) as mock_coletar:
        resultado = research_mod.coletar_todas_disponiveis()
    mock_coletar.assert_called_once()
    assert resultado == {"Genial (Lives)": {"coletados": 3, "ok": True, "categoria_falha": None}}

def test_historico_primeiro_snapshot_grava_mas_nao_reporta_mudanca():
    cliente, inserts = _cliente_mock([])
    with patch.object(historico, "obter_cliente", return_value=cliente):
        resultado = historico.registrar_se_mudou("Genial Analisa", "PETR4", "COMPRA", 48.0)
    _checar("primeiro snapshot grava no banco", len(inserts) == 1, f"(inserts={inserts})")
    _checar("primeiro snapshot retorna None (nada pra comparar)", resultado is None)


def test_historico_sem_mudanca_nao_grava():
    anterior = [{"recomendacao": "COMPRA", "preco_alvo": 48.0}]
    cliente, inserts = _cliente_mock(anterior)
    with patch.object(historico, "obter_cliente", return_value=cliente):
        resultado = historico.registrar_se_mudou("Genial Analisa", "PETR4", "COMPRA", 48.0)
    _checar("sem mudanca real nao grava", len(inserts) == 0, f"(inserts={inserts})")
    _checar("sem mudanca real retorna None", resultado is None)


def test_historico_mudanca_preco_alvo_grava_e_retorna_anterior():
    anterior = [{"recomendacao": "COMPRA", "preco_alvo": 48.0}]
    cliente, inserts = _cliente_mock(anterior)
    with patch.object(historico, "obter_cliente", return_value=cliente):
        resultado = historico.registrar_se_mudou("Genial Analisa", "PETR4", "COMPRA", 52.0)
    _checar("mudanca de preco-alvo grava", len(inserts) == 1 and inserts[0]["preco_alvo"] == 52.0, f"(inserts={inserts})")
    _checar("retorna o snapshot ANTERIOR real (48.0, nunca inventado)",
             resultado is not None and resultado["preco_alvo"] == 48.0, f"(resultado={resultado})")


def test_historico_mudanca_recomendacao_grava_e_retorna_anterior():
    anterior = [{"recomendacao": "COMPRA", "preco_alvo": 48.0}]
    cliente, inserts = _cliente_mock(anterior)
    with patch.object(historico, "obter_cliente", return_value=cliente):
        resultado = historico.registrar_se_mudou("Genial Analisa", "PETR4", "MANTER", 48.0)
    _checar("mudanca de recomendacao grava", len(inserts) == 1, f"(inserts={inserts})")
    _checar("retorna a recomendacao anterior (COMPRA)", resultado is not None and resultado["recomendacao"] == "COMPRA")


def test_historico_banco_fora_do_ar_nunca_quebra_nem_finge_mudanca():
    with patch.object(historico, "obter_cliente", return_value=None):
        resultado = historico.registrar_se_mudou("Genial Analisa", "PETR4", "COMPRA", 48.0)
    _checar("banco fora do ar retorna None sem excecao", resultado is None)


def test_historico_mudou_casos_extremos():
    _checar("_mudou: primeiro snapshot (None) = sempre True", historico._mudou(None, "COMPRA", 48.0) is True)
    _checar("_mudou: campos identicos = False",
             historico._mudou({"recomendacao": "COMPRA", "preco_alvo": 48.0}, "COMPRA", 48.0) is False)
    _checar("_mudou: preco None nos dois lados (doc sem preco-alvo) = False, sem falso-positivo",
             historico._mudou({"recomendacao": None, "preco_alvo": None}, None, None) is False)
    _checar("_mudou: None -> valor real = True (passou a ter recomendacao)",
             historico._mudou({"recomendacao": None, "preco_alvo": None}, "COMPRA", None) is True)


def test_genial_ticker_da_url_recomendacao_sobrevive_barra_final():
    """Bug real corrigido (2026-10-08): data/research/genial.py:
    obter_recomendacoes extraia o ticker com `url.rsplit("/", 1)[-1]` -
    uma url terminada em "/" (ex: "/acoes/PETR4/") devolvia "" como
    ticker (string vazia nunca bate com nenhum ticker da watchlist em
    ui/research_tab.py, perdendo silenciosamente a
    recomendacao/preco-alvo real daquele ticker)."""
    _checar("url com barra final -> ticker correto (nao vazio)",
             genial._ticker_da_url_recomendacao("https://analisa.genialinvestimentos.com.br/acoes/PETR4/") == "PETR4")
    _checar("url sem barra final continua funcionando (comportamento de antes, intocado)",
             genial._ticker_da_url_recomendacao("https://analisa.genialinvestimentos.com.br/acoes/PETR4") == "PETR4")


def test_genial_obter_recomendacoes_preserva_preco_alvo_e_recomendacao_por_ticker():
    """Fim-a-fim (_buscar_next_data mockado, sem rede): confere que
    obter_recomendacoes nao so' extrai o ticker certo de uma url com
    barra final, como preserva preco_alvo/recomendacao exatos do item -
    nunca invents nem embaralha entre tickers diferentes da mesma
    secao."""
    next_data = {
        "props": {"pageProps": {"page": {"sections": [
            {
                "type": "CARROSSEL_PRINCIPAIS_RECOMENDACOES_SETOR",
                "content": [
                    {
                        "url": "/acoes/PETR4/", "empresaNome": "Petrobras", "setor": "Petróleo",
                        "recomendacao": "COMPRA", "preco": 48.5, "potencial": 12.3,
                    },
                    {
                        "url": "/acoes/VALE3", "empresaNome": "Vale", "setor": "Mineração",
                        "recomendacao": "MANTER", "preco": 72.0, "potencial": 3.1,
                    },
                ],
            },
        ]}}},
    }
    with patch.object(genial, "_buscar_next_data", return_value=next_data):
        genial.obter_recomendacoes.clear()  # evita cache de st.cache_data entre testes
        recomendacoes = genial.obter_recomendacoes()
    por_ticker = {r["ticker"]: r for r in (recomendacoes or [])}
    _checar("2 recomendacoes retornadas, nenhuma perdida pela barra final",
             len(recomendacoes or []) == 2, f"(recomendacoes={recomendacoes})")
    _checar("PETR4 (url com barra final) presente com os dados certos",
             por_ticker.get("PETR4") == {
                 "ticker": "PETR4", "empresa": "Petrobras", "setor": "Petróleo", "recomendacao": "COMPRA",
                 "preco_alvo": 48.5, "potencial_pct": 12.3,
                 "link": "https://analisa.genialinvestimentos.com.br/acoes/PETR4/",
             }, f"(por_ticker={por_ticker})")
    _checar("VALE3 (url sem barra final) nao foi afetada pela mudanca",
             por_ticker.get("VALE3") == {
                 "ticker": "VALE3", "empresa": "Vale", "setor": "Mineração", "recomendacao": "MANTER",
                 "preco_alvo": 72.0, "potencial_pct": 3.1,
                 "link": "https://analisa.genialinvestimentos.com.br/acoes/VALE3",
             }, f"(por_ticker={por_ticker})")


# ============================================================
# historico.mudancas_hoje / ultimo_snapshot (bug real corrigido,
# 2026-10-09): em producao, Genial tem tentar_coleta_automatica=False
# (bloqueada por WAF no Cloud - ver data/research/__init__.py), entao
# obter_recomendacoes() ao vivo NUNCA roda la' e
# processar_recomendacoes(recomendacoes) sempre recebia [] - o Research
# Radar/'O QUE MUDOU'/watchlist ficavam vazios pra Genial em producao,
# mesmo com coletor_local.py alimentando research_recomendacoes_historico
# de verdade (coletar_snapshot_genial, rodando de uma rede sem bloqueio).
# mudancas_hoje/ultimo_snapshot leem esse historico JA' PERSISTIDO -
# funcionam mesmo quando a Genial esta' inacessivel DESTE processo.
# ============================================================

def test_mudancas_hoje_usa_historico_persistido_sem_live():
    """Nucleo do bug original (2026-10-09): mudancas_hoje precisa
    funcionar usando SO' o que ja' esta' no banco
    (_ultimos_dois_por_ticker, em lote), nunca uma chamada ao vivo a'
    Genial - exatamente o caminho que fica disponivel em producao."""
    historico.mudancas_hoje.clear()
    with patch.object(historico, "_tickers_capturados_hoje", return_value=["PETR4", "VALE3"]), \
         patch.object(historico, "_ultimos_dois_por_ticker", return_value={
             "PETR4": [{"recomendacao": "COMPRA", "preco_alvo": 52.0}, {"recomendacao": "MANTER", "preco_alvo": 48.0}],
             "VALE3": [{"recomendacao": "MANTER", "preco_alvo": 70.0}, {"recomendacao": "MANTER", "preco_alvo": 70.0}],
         }):
        mudancas = historico.mudancas_hoje("Genial Analisa")
    _checar("so' PETR4 (teve diff real) aparece, VALE3 (sem diff) nao", [m["ticker"] for m in mudancas] == ["PETR4"],
            f"(mudancas={mudancas})")
    _checar("de/para do PETR4 refletem os 2 snapshots reais (nunca inventados)",
             mudancas[0]["de"] == {"recomendacao": "MANTER", "preco_alvo": 48.0}
             and mudancas[0]["para"] == {"recomendacao": "COMPRA", "preco_alvo": 52.0}, f"(mudancas={mudancas})")


def test_mudancas_hoje_ticker_com_1_so_snapshot_nao_e_mudanca():
    historico.mudancas_hoje.clear()
    with patch.object(historico, "_tickers_capturados_hoje", return_value=["PETR4"]), \
         patch.object(historico, "_ultimos_dois_por_ticker", return_value={
             "PETR4": [{"recomendacao": "COMPRA", "preco_alvo": 52.0}],
         }):
        mudancas = historico.mudancas_hoje("Genial Analisa")
    _checar("1 snapshot so' (primeiro registro) nunca e' reportado como mudanca", mudancas == [], f"(mudancas={mudancas})")


def test_mudancas_hoje_sem_captura_hoje_retorna_vazio():
    historico.mudancas_hoje.clear()
    with patch.object(historico, "_tickers_capturados_hoje", return_value=[]):
        mudancas = historico.mudancas_hoje("Genial Analisa")
    _checar("nenhum ticker capturado hoje -> [], nunca quebra", mudancas == [])


def test_tickers_capturados_hoje_banco_fora_do_ar_retorna_vazio():
    with patch.object(historico, "obter_cliente", return_value=None):
        tickers = historico._tickers_capturados_hoje("Genial Analisa")
    _checar("Supabase fora do ar -> [] (nunca quebra, nunca finge dado)", tickers == [])


# ============================================================
# N+1 real encontrado na auditoria de infra/persistencia (2026-11-11):
# mudancas_hoje fazia 1 query pra achar os tickers capturados hoje + 1
# query POR TICKER (historico_ticker) pra comparar os 2 ultimos
# snapshots - com M tickers capturados no dia, eram 1+M idas ao
# Supabase. processar_recomendacoes tinha o mesmo padrao (1 SELECT +
# ate' 1 INSERT por item da lista, watchlist inteira). Ambos agora usam
# 1 unica query em lote (via `in_`) pra todos os tickers, independente
# de quantos sejam - estes testes travam isso como contrato: o numero
# de chamadas a cliente.table(...) nao pode crescer com o numero de
# tickers.
# ============================================================

def _cliente_mock_batch(linhas: list):
    """Mock do client Supabase so' pra chamadas em lote (.select().eq()
    .in_().order().execute() e .select().eq().gte().execute()) - usado
    pra confirmar que mudancas_hoje/processar_recomendacoes fazem UMA
    query por tipo de consulta, nao uma por ticker."""
    cliente = MagicMock()
    resp = MagicMock()
    resp.data = linhas
    cliente.table.return_value.select.return_value.eq.return_value.in_.return_value.order.return_value.execute.return_value = resp
    cliente.table.return_value.select.return_value.eq.return_value.gte.return_value.execute.return_value = resp
    return cliente


def test_mudancas_hoje_busca_todos_os_tickers_em_1_unica_query_batch():
    """Red antes da correcao: cliente.table(...) era chamado 1 vez pra
    achar os tickers do dia + 1 vez POR TICKER (5, no caso) = 6 chamadas
    no total. Green depois: sempre 2 chamadas (1 pros tickers do dia, 1
    pros snapshots em lote via `in_`), nao importa quantos tickers."""
    historico.mudancas_hoje.clear()
    tickers_hoje = [f"T{i}4" for i in range(5)]
    linhas = []
    for t in tickers_hoje:
        linhas.append({"ticker": t, "recomendacao": "COMPRA", "preco_alvo": 52.0, "capturado_em": "2026-11-11T12:00:00+00:00"})
        linhas.append({"ticker": t, "recomendacao": "MANTER", "preco_alvo": 48.0, "capturado_em": "2026-11-11T09:00:00+00:00"})
    cliente = _cliente_mock_batch(linhas)

    with patch.object(historico, "_tickers_capturados_hoje", return_value=tickers_hoje), \
         patch.object(historico, "obter_cliente", return_value=cliente):
        mudancas = historico.mudancas_hoje("Genial Analisa")

    _checar("cliente.table foi chamado so' 1 VEZ pro batch de snapshots (nao 1 por ticker)",
            cliente.table.call_count == 1, f"(call_count={cliente.table.call_count})")
    _checar("todos os 5 tickers (COMPRA<-MANTER) reportam mudanca real",
            sorted(m["ticker"] for m in mudancas) == sorted(tickers_hoje), f"(mudancas={mudancas})")


def test_ultimos_dois_por_ticker_agrupa_e_limita_a_2_por_ticker():
    linhas = [
        {"ticker": "PETR4", "recomendacao": "COMPRA", "preco_alvo": 52.0, "capturado_em": "2026-11-11T12:00:00+00:00"},
        {"ticker": "PETR4", "recomendacao": "MANTER", "preco_alvo": 48.0, "capturado_em": "2026-11-11T09:00:00+00:00"},
        {"ticker": "PETR4", "recomendacao": "MANTER", "preco_alvo": 40.0, "capturado_em": "2026-11-10T09:00:00+00:00"},
        {"ticker": "VALE3", "recomendacao": "MANTER", "preco_alvo": 70.0, "capturado_em": "2026-11-11T10:00:00+00:00"},
    ]
    cliente = _cliente_mock_batch(linhas)
    with patch.object(historico, "obter_cliente", return_value=cliente):
        resultado = historico._ultimos_dois_por_ticker("Genial Analisa", ["PETR4", "VALE3"])
    _checar("PETR4 tem so' os 2 mais recentes (3o ignorado)",
            resultado["PETR4"] == linhas[:2], f"(resultado={resultado})")
    _checar("VALE3 tem 1 so' (nao tem 2o pra comparar)", resultado["VALE3"] == [linhas[3]], f"(resultado={resultado})")


def test_processar_recomendacoes_busca_anteriores_em_1_unica_query_batch():
    """Mesmo contrato de N+1 pro outro lado do fluxo (watchlist ao vivo,
    ui/research_tab.py): 1 SELECT em lote pra todos os tickers da lista,
    nao 1 por item."""
    historico.processar_recomendacoes.clear()
    recomendacoes = [
        {"ticker": "PETR4", "recomendacao": "COMPRA", "preco_alvo": 52.0, "potencial_pct": 10.0},
        {"ticker": "VALE3", "recomendacao": "MANTER", "preco_alvo": 70.0, "potencial_pct": 1.0},
    ]
    linhas_anteriores = [
        {"ticker": "PETR4", "recomendacao": "MANTER", "preco_alvo": 48.0, "capturado_em": "2026-11-11T09:00:00+00:00"},
        {"ticker": "VALE3", "recomendacao": "MANTER", "preco_alvo": 70.0, "capturado_em": "2026-11-11T09:00:00+00:00"},
    ]
    cliente = _cliente_mock_batch(linhas_anteriores)
    inserts = []
    cliente.table.return_value.insert.side_effect = lambda payload: (inserts.append(payload), MagicMock())[1]

    with patch.object(historico, "obter_cliente", return_value=cliente):
        mudancas = historico.processar_recomendacoes("Genial Analisa", recomendacoes)

    _checar("cliente.table foi chamado so' 2 vezes no total (1 select em lote + 1 insert em lote, nao por ticker)",
            cliente.table.call_count == 2, f"(call_count={cliente.table.call_count})")
    _checar("so' PETR4 (teve diff real) e' reportado", [m["ticker"] for m in mudancas] == ["PETR4"], f"(mudancas={mudancas})")
    _checar("o INSERT em lote grava so' PETR4 (VALE3 nao mudou, nao precisa gravar de novo)",
            len(inserts) == 1 and [l["ticker"] for l in inserts[0]] == ["PETR4"], f"(inserts={inserts})")


def test_tickers_capturados_hoje_filtra_pela_casa_e_pelo_dia():
    cliente = MagicMock()
    resp = MagicMock()
    resp.data = [{"ticker": "PETR4"}, {"ticker": "VALE3"}, {"ticker": "PETR4"}]  # PETR4 duplicado - precisa dedup
    cliente.table.return_value.select.return_value.eq.return_value.gte.return_value.execute.return_value = resp
    with patch.object(historico, "obter_cliente", return_value=cliente):
        tickers = historico._tickers_capturados_hoje("Genial Analisa")
    _checar("tickers com linha hoje, deduplicados e ordenados", tickers == ["PETR4", "VALE3"], f"(tickers={tickers})")


def _groq_mock(resposta: str):
    """Mock de resumir._chamar_groq pra testar SO' o parsing de
    _extrair_dados_estruturados, sem chamada de rede nenhuma. Mocka no
    nivel mais baixo (_chamar_groq, chamado por dentro de
    _chamar_groq_com_fallback) - o principal responde de primeira, o
    fallback nunca e' acionado nestes testes de parsing."""
    return patch("data.research.resumir._chamar_groq", return_value=(resposta, None))


def test_extracao_estruturada_preco_e_recomendacao_explicitos():
    with _groq_mock("PRECO_ALVO: 48.50\nRECOMENDACAO: COMPRA"):
        preco, rec = _extrair_dados_estruturados("texto qualquer", "titulo", "chave-fake", "modelo-fake", "modelo-fallback-fake")
    _checar("preco-alvo explicito extraido corretamente", preco == 48.50, f"(preco={preco})")
    _checar("recomendacao explicita extraida corretamente", rec == "COMPRA", f"(rec={rec})")


def test_extracao_estruturada_nao_identificado_vira_none():
    with _groq_mock("PRECO_ALVO: NAO_IDENTIFICADO\nRECOMENDACAO: NAO_IDENTIFICADO"):
        preco, rec = _extrair_dados_estruturados("texto qualquer", "titulo", "chave-fake", "modelo-fake", "modelo-fallback-fake")
    _checar("NAO_IDENTIFICADO vira None pro preco (nunca inventa)", preco is None, f"(preco={preco})")
    _checar("NAO_IDENTIFICADO vira None pra recomendacao (nunca inventa)", rec is None, f"(rec={rec})")


def test_extracao_estruturada_falha_de_rede_retorna_none_none():
    # os 2 modelos falham (mesmo _chamar_groq mockado pros dois) - confirma
    # que o fallback de verdade e' tentado (nao so' o principal) e, mesmo
    # assim, nunca inventa dado.
    with patch("data.research.resumir._chamar_groq", return_value=(None, "erro de rede")):
        preco, rec = _extrair_dados_estruturados("texto qualquer", "titulo", "chave-fake", "modelo-fake", "modelo-fallback-fake")
    _checar("falha na chamada nunca inventa dado - preco None", preco is None)
    _checar("falha na chamada nunca inventa dado - recomendacao None", rec is None)


def test_extracao_estruturada_preco_com_formatacao_brl():
    # modelo pode devolver "R$ 48,50" apesar do prompt pedir so' numero -
    # o parsing precisa lidar com isso sem quebrar nem descartar o valor
    with _groq_mock("PRECO_ALVO: R$ 48,50\nRECOMENDACAO: MANTER"):
        preco, rec = _extrair_dados_estruturados("texto", "titulo", "chave-fake", "modelo-fake", "modelo-fallback-fake")
    _checar("preco com formatacao BRL (R$/virgula) ainda e' parseado certo", preco == 48.50, f"(preco={preco})")


def test_extracao_estruturada_usa_fallback_quando_principal_falha():
    """Achado real corrigido (2026-12-14): antes desta correcao,
    _extrair_dados_estruturados chamava _chamar_groq DIRETO, sem
    _chamar_groq_com_fallback - um 429/erro tecnico no modelo principal
    devolvia None/None na hora, mesmo com o modelo fallback (cota
    separada, a Groq limita por MODELO) disponivel. Confirma que o
    fallback e' de fato tentado e usado quando o principal falha."""
    chamadas = []

    def _fake_chamar_groq(chave, modelo, mensagens, max_tokens):
        chamadas.append(modelo)
        if modelo == "modelo-principal-fake":
            return None, "cota"
        return "PRECO_ALVO: 30.00\nRECOMENDACAO: VENDA", None

    with patch("data.research.resumir._chamar_groq", side_effect=_fake_chamar_groq):
        preco, rec = _extrair_dados_estruturados(
            "texto", "titulo", "chave-fake", "modelo-principal-fake", "modelo-fallback-fake",
        )
    _checar("tenta os 2 modelos, nessa ordem", chamadas == ["modelo-principal-fake", "modelo-fallback-fake"], f"(chamadas={chamadas})")
    _checar("extrai do fallback em vez de desistir", preco == 30.0 and rec == "VENDA", f"(preco={preco}, rec={rec})")


# --- resiliencia do pipeline de resumo (2026-10-01): fallback de modelo
# quando o principal esgota cota/rate-limit ou falha por erro tecnico ---

_MSGS = [{"role": "user", "content": "teste"}]


def test_fallback_1_modelo_principal_funciona_sem_tentar_fallback():
    chamadas = []

    def _fake_chamar_groq(chave, modelo, mensagens, max_tokens):
        chamadas.append(modelo)
        return "resumo do principal", None

    with patch.object(resumir_mod, "_chamar_groq", side_effect=_fake_chamar_groq):
        conteudo, motivo, usou_fallback = _chamar_groq_com_fallback(
            "chave", "modelo-principal", "modelo-fallback", _MSGS, 100,
        )
    _checar("1 principal funciona: retorna o conteudo do principal", conteudo == "resumo do principal")
    _checar("1 principal funciona: motivo None", motivo is None)
    _checar("1 principal funciona: NAO tenta o fallback (so' 1 chamada, ao principal)",
             chamadas == ["modelo-principal"], f"(chamadas={chamadas})")


def test_fallback_2_principal_cota_fallback_funciona():
    chamadas = []

    def _fake_chamar_groq(chave, modelo, mensagens, max_tokens):
        chamadas.append(modelo)
        if modelo == "modelo-principal":
            return None, "cota"
        return "resumo do fallback", None

    with patch.object(resumir_mod, "_chamar_groq", side_effect=_fake_chamar_groq):
        conteudo, motivo, usou_fallback = _chamar_groq_com_fallback(
            "chave", "modelo-principal", "modelo-fallback", _MSGS, 100,
        )
    _checar("2 principal com cota: tenta os DOIS modelos, nessa ordem",
             chamadas == ["modelo-principal", "modelo-fallback"], f"(chamadas={chamadas})")
    _checar("2 principal com cota: fallback resolve - retorna o conteudo dele", conteudo == "resumo do fallback")
    _checar("2 principal com cota: motivo None (sucesso, nao precisa avisar nada)", motivo is None)
    _checar("2 principal com cota: usou_fallback=True", usou_fallback is True)


def test_fallback_3_erro_nao_recuperavel_tenta_fallback_mesmo_assim():
    # erro tecnico (nao-429) no principal - fluxo pedido diferencia
    # quota/rate-limit/indisponibilidade (todos tentam fallback), nunca
    # repete INDEFINIDAMENTE (so' 1 tentativa por modelo)
    chamadas = []

    def _fake_chamar_groq(chave, modelo, mensagens, max_tokens):
        chamadas.append(modelo)
        if modelo == "modelo-principal":
            return None, "500 Server Error: Internal Server Error"
        return "resumo do fallback", None

    with patch.object(resumir_mod, "_chamar_groq", side_effect=_fake_chamar_groq):
        conteudo, motivo, usou_fallback = _chamar_groq_com_fallback(
            "chave", "modelo-principal", "modelo-fallback", _MSGS, 100,
        )
    _checar("3 erro tecnico (nao-cota) no principal tambem aciona o fallback", conteudo == "resumo do fallback")
    _checar("3 cada modelo e' tentado so' 1 vez (sem retry em loop)",
             chamadas == ["modelo-principal", "modelo-fallback"], f"(chamadas={chamadas})")


def test_fallback_4_ambos_falham_mensagem_segura_sem_detalhe_tecnico():
    def _fake_chamar_groq(chave, modelo, mensagens, max_tokens):
        if modelo == "modelo-principal":
            return None, "cota"
        return None, "ConnectionError: HTTPSConnectionPool(host='api.groq.com', port=443): stack trace interno aqui"

    with patch.object(resumir_mod, "_chamar_groq", side_effect=_fake_chamar_groq):
        conteudo, motivo, usou_fallback = _chamar_groq_com_fallback(
            "chave", "modelo-principal", "modelo-fallback", _MSGS, 100,
        )
    _checar("4 ambos falham: conteudo None", conteudo is None)
    _checar("4 ambos falham: motivo e' um valor SEGURO (cota/indisponivel), nunca o texto cru da excecao",
             motivo in ("cota", "indisponivel"), f"(motivo={motivo!r})")
    _checar("4 ambos falham: motivo NAO contem detalhe tecnico (stack trace/host/porta)",
             "stack trace" not in str(motivo) and "ConnectionError" not in str(motivo) and "HTTPSConnectionPool" not in str(motivo),
             f"(motivo={motivo!r})")


def test_fallback_5_pular_principal_nao_tenta_modelo_ja_sabido_esgotado():
    chamadas = []

    def _fake_chamar_groq(chave, modelo, mensagens, max_tokens):
        chamadas.append(modelo)
        return "resumo do fallback", None

    with patch.object(resumir_mod, "_chamar_groq", side_effect=_fake_chamar_groq):
        conteudo, motivo, usou_fallback = _chamar_groq_com_fallback(
            "chave", "modelo-principal", "modelo-fallback", _MSGS, 100, pular_principal=True,
        )
    _checar("5 pular_principal=True nunca tenta o modelo principal",
             chamadas == ["modelo-fallback"], f"(chamadas={chamadas})")
    _checar("5 pular_principal=True ainda retorna o resultado do fallback normalmente", conteudo == "resumo do fallback")


def test_fallback_6_resumo_ja_existente_nao_chama_ia_de_novo():
    """Cache (ja' existente no projeto - esse teste so' confirma, nao
    reimplementa): chama ui.research_tab._linha_relatorio DE VERDADE
    (a funcao real da UI, nao uma reimplementacao da condicao) com um
    item que ja' tem resumo salvo - o link (PK de research_itens) ja' e'
    chave suficiente, nao precisa de identificador novo nenhum."""
    import ui.research_tab as research_tab_mod

    rel = {
        "link": "https://exemplo.com/1", "resumo": "resumo ja salvo", "titulo": "Titulo teste",
        "casa": "X", "tipo": "ACOES", "tickers": [], "data": "2026-10-01", "autor": "",
    }
    chamadas_ia = []
    with patch.object(research_tab_mod, "obter_resumo", side_effect=lambda *a, **k: chamadas_ia.append(1)):
        research_tab_mod._linha_relatorio(rel, permitir_resumo_auto=True)
    _checar("6 resumo ja existente: _linha_relatorio (funcao real da UI) nao chama obter_resumo",
             chamadas_ia == [], f"(chamadas_ia={chamadas_ia})")


def test_fallback_7_erro_de_transcript_e_erro_de_ia_tem_motivos_diferentes():
    """Erro de EXTRACAO de texto (obter_texto_relatorio - link bloqueado,
    PDF ilegivel, exige login) precisa continuar DISTINGUIVEL de erro de
    IA (cota/indisponivel) - nunca os dois virarem o mesmo motivo
    generico. obter_resumo nem chega a chamar resumir_com_groq se a
    extracao falhar primeiro."""
    chamadas_ia = []
    with patch.object(resumir_mod, "obter_texto_relatorio", return_value=(None, "conteúdo muito curto (provavelmente exige login)")), \
         patch.object(resumir_mod, "resumir_com_groq", side_effect=lambda *a, **k: chamadas_ia.append(1)), \
         patch.object(resumir_mod.ia_cache, "obter_cliente", return_value=None):
        resultado = obter_resumo("https://exemplo.com/1", "titulo", casa="X", tipo="ACOES")
    _checar("7 erro de extracao NAO chama a IA (nem chega la')", chamadas_ia == [], f"(chamadas_ia={chamadas_ia})")
    _checar("7 motivo de extracao e' distinto dos motivos de IA (cota/indisponivel)",
             resultado["motivo_indisponivel"] not in ("cota", "indisponivel"), f"(motivo={resultado['motivo_indisponivel']!r})")
    _checar("7 motivo de extracao preservado (nao substituido por generico)",
             resultado["motivo_indisponivel"] == "conteúdo muito curto (provavelmente exige login)")


def test_genial_obter_relatorios_item_sem_titulo_nao_derruba_as_outras_secoes():
    # bug real corrigido (auditoria missao coletores 2026-10-13,
    # continuacao): _item_relatorio acessa item["titulo"]/item["link"]
    # direto (sem .get) - 1 item incompleto (ex: rascunho sem titulo no
    # CMS da Genial) lancava KeyError que, antes da correcao, escapava
    # pro try/except UNICO envolvendo as 3 secoes (RELATORIOS/
    # MACROECONOMIA/NEWSLETTER) e descartava TAMBEM as outras 2 secoes
    # que tinham dado valido.
    next_data = {
        "props": {"pageProps": {"page": {"sections": [
            {
                "type": "CARROSSEL_RELATORIOS",
                "content": {"items": [
                    {"titulo": "Relatorio PETR4", "categoria": "Ações", "data": "01/10/2026", "link": "/acoes/PETR4", "analistas": []},
                    {"categoria": "Ações", "data": "02/10/2026", "link": "/acoes/VALE3", "analistas": []},  # sem "titulo" -> KeyError isolado
                ]},
            },
            {
                "type": "MACROECONOMIA",
                "content": {"items": [
                    {"titulo": "Carta Macro", "data": "03/10/2026", "link": "/macro/1", "analistas": []},  # valido, de secao diferente
                ]},
            },
        ]}}},
    }
    with patch.object(genial, "_buscar_next_data", return_value=next_data):
        genial.obter_relatorios.clear()
        relatorios = genial.obter_relatorios()
    tipos = [r["tipo"] for r in (relatorios or [])]
    _checar("item sem titulo (VALE3) e' pulado, nunca derruba a funcao inteira (nao vira None)",
            relatorios is not None, f"(relatorios={relatorios})")
    _checar("item valido da MESMA secao (PETR4/ACOES) sobrevive ao item ruim do lado",
            "ACOES" in tipos, f"(tipos={tipos})")
    _checar("secao MACROECONOMIA (sem nenhum item ruim) sobrevive intacta",
            "MACRO" in tipos, f"(tipos={tipos})")
    _checar("exatamente 2 relatorios validos (PETR4 + Carta Macro), o item ruim nunca aparece",
            len(relatorios or []) == 2, f"(relatorios={relatorios})")


def test_genial_obter_recomendacoes_item_sem_url_nao_derruba_as_outras():
    next_data = {
        "props": {"pageProps": {"page": {"sections": [
            {
                "type": "CARROSSEL_PRINCIPAIS_RECOMENDACOES_SETOR",
                "content": [
                    {"url": "/acoes/PETR4", "empresaNome": "Petrobras", "recomendacao": "COMPRA"},
                    {"empresaNome": "Vale", "recomendacao": "MANTER"},  # sem "url" -> KeyError isolado
                ],
            },
        ]}}},
    }
    with patch.object(genial, "_buscar_next_data", return_value=next_data):
        genial.obter_recomendacoes.clear()
        recomendacoes = genial.obter_recomendacoes()
    _checar("item sem url e' pulado, PETR4 (valido) sobrevive (nunca vira None por causa do item ruim)",
            recomendacoes is not None and len(recomendacoes) == 1 and recomendacoes[0]["ticker"] == "PETR4",
            f"(recomendacoes={recomendacoes})")


def test_genial_obter_swing_trade_item_sem_link_nao_derruba_as_outras():
    next_data = {
        "props": {"pageProps": {"page": {"sections": [
            {
                "type": "SWING_TRADE_E_BANNER",
                "content": [
                    {"ticker": "PETR4", "date": "2026-10-01"},  # sem "link" -> KeyError isolado
                    {"ticker": "VALE3", "date": "2026-10-02", "link": "/swing/vale3"},
                ],
            },
        ]}}},
    }
    with patch.object(genial, "_buscar_next_data", return_value=next_data):
        genial.obter_swing_trade.clear()
        swing = genial.obter_swing_trade()
    _checar("item sem link e' pulado, VALE3 (valido) sobrevive (nunca vira None por causa do item ruim)",
            swing is not None and len(swing) == 1 and swing[0]["ticker"] == "VALE3",
            f"(swing={swing})")


if __name__ == "__main__":
    for nome, fn in list(globals().items()):
        if nome.startswith("test_") and callable(fn):
            try:
                fn()
            except AssertionError:
                pass  # ja' registrado em _FALHAS por _checar

    print()
    if _FALHAS:
        print(f"FALHARAM {len(_FALHAS)}: {_FALHAS}")
        sys.exit(1)
    print("TODOS OS TESTES DE RESEARCH (deterministicos) PASSARAM")

# -*- coding: utf-8 -*-
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from unittest.mock import MagicMock, patch
import pandas as pd
import pytest
import jobs.morning_call as mc

TZ_SP = ZoneInfo("America/Sao_Paulo")


@pytest.fixture(autouse=True)
def _sem_pdf_real(monkeypatch):
    """Nenhum teste deste módulo deve montar o PDF editorial de verdade
    (rede real pra cotação/notícia/agenda via data/morning_call_editorial.py
    + ReportLab) - falha a MONTAGEM DO DADO de propósito (nunca
    mocka _montar_anexo_pdf em si) pra exercitar o próprio caminho de
    degradação real em todo teste deste módulo; os testes da seção
    "ANEXO PDF" abaixo sobrescrevem montar_edicao/gerar_pdf de novo pra
    testar o caminho de sucesso."""
    monkeypatch.setattr(
        mc, "montar_edicao",
        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("PDF desabilitado neste teste - ver fixture _sem_pdf_real")),
    )

@pytest.fixture(autouse=True)
def _sem_copom_real(monkeypatch):
    """Plano B da Selic (histórico do Copom) nunca vai à rede nos testes."""
    monkeypatch.setattr(mc, "obter_selic_meta_copom", lambda: None)


@pytest.fixture(autouse=True)
def _sem_aquecimento_macro_real(monkeypatch):
    """executar() aquece IPCA/ANBIMA incondicionalmente (achado real, auditoria
    SAÚDE DOS DADOS 2026-10-26: sem isto, essas 2 fontes só são chamadas por
    quem abre a aba MACRO - ver jobs/morning_call.py) - nenhum teste deste
    módulo deve bater rede real do BCB/ANBIMA por causa disso."""
    monkeypatch.setattr(mc, "obter_ipca", lambda *_a, **_k: None)
    monkeypatch.setattr(mc, "obter_curva_pre", lambda *_a, **_k: None)


_COT_INDISPONIVEL = lambda nome, ticker: ({"erro": "indisponível"}, f"- {nome}: indisponível")


# ---------------------------------------------------------------------
# ESTRUTURA EDITORIAL (reconciliação PR #38 x main pós-#40, 2026-10-17):
# RESUMO EXECUTIVO / BRASIL / EXTERIOR / AGENDA DE HOJE / EMPRESAS E
# SETORES / TENDÊNCIAS E RISCOS / LIMITAÇÕES / FONTES.
# ---------------------------------------------------------------------

def test_morning_call_independente_sem_news_e_macro():
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[]), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        texto = mc.montar_morning_call(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))
    assert "MORNING CALL" in texto
    for secao in mc.SECOES_OBRIGATORIAS:
        assert secao in texto
    assert "carteira" not in texto.lower()
    assert "alerta" not in texto.lower()


def test_resumo_executivo_reporta_direcao_sem_inventar_numero():
    """RESUMO EXECUTIVO só repete direção/magnitude já calculada - nunca
    um número novo nem uma interpretação (seção 6, marcada
    [INTERPRETAÇÃO], é o único lugar com leitura de cenário)."""
    cot_alta = {"erro": None, "variacao_pct": 1.23}
    cot_queda = {"erro": None, "variacao_pct": -0.55}

    def fake(nome, ticker):
        cot = cot_alta if "Ibovespa" in nome else cot_queda
        return cot, f"- {nome}: linha"

    with patch.object(mc, "_obter_cotacao_fmt", side_effect=fake), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[]), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        texto = mc.montar_morning_call(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))
    assert "Ibovespa: alta de 1,23%" in texto
    assert "Dólar (USD/BRL): queda de 0,55%" in texto


def test_noticias_classificadas_por_regiao_e_ticker_em_secoes_separadas():
    """Reaproveita regiao/tickers já calculados por data/news.py - BR com
    ticker vai pra EMPRESAS E SETORES, BR sem ticker fica em BRASIL, INT
    fica em EXTERIOR. Nenhuma reclassificação própria, nenhum link
    inventado - o link vem direto do item de data/news.py."""
    noticias = [
        {"titulo": "PETR4 anuncia dividendo", "link": "https://x/1", "data": "2026-10-14T06:30:00-03:00", "regiao": "BR", "tickers": ["PETR4"]},
        {"titulo": "Governo anuncia pacote fiscal", "link": "https://x/2", "data": "2026-10-14T06:30:00-03:00", "regiao": "BR", "tickers": []},
        {"titulo": "Fed sinaliza postura sobre juros", "link": "https://x/3", "data": "2026-10-14T06:30:00-03:00", "regiao": "INT", "tickers": []},
    ]
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=noticias), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        texto = mc.montar_morning_call(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))

    secao_brasil = texto.split("2. BRASIL")[1].split("3. EXTERIOR")[0]
    secao_exterior = texto.split("3. EXTERIOR")[1].split("4. AGENDA")[0]
    secao_empresas = texto.split("5. EMPRESAS E SETORES")[1].split("6. TENDÊNCIAS")[0]
    assert "PETR4 anuncia dividendo" in secao_empresas
    assert "https://x/1" in secao_empresas
    assert "PETR4 anuncia dividendo" not in secao_brasil
    assert "Governo anuncia pacote fiscal" in secao_brasil
    assert "Governo anuncia pacote fiscal" not in secao_exterior
    assert "Fed sinaliza postura sobre juros" in secao_exterior
    assert "Fed sinaliza postura sobre juros" not in secao_brasil


def test_empresas_e_setores_some_fatos_relevantes_quando_sem_noticia_com_ticker():
    """Mission: seção sem dado confiável precisa dizer isso
    explicitamente, nunca omitir em silêncio nem inventar conteúdo."""
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[
             {"titulo": "Governo anuncia pacote fiscal", "link": "https://x/2", "data": "2026-10-14T06:30:00-03:00", "regiao": "BR", "tickers": []},
         ]), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        texto = mc.montar_morning_call(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))
    secao_empresas = texto.split("5. EMPRESAS E SETORES")[1].split("6. TENDÊNCIAS")[0]
    assert "sem fatos relevantes confirmados" in secao_empresas


# ---------------------------------------------------------------------
# EARNINGS REVIEWER -> EMPRESAS E SETORES (integração ligada em
# 2026-12-02, ver data/earnings/editorial.py:notas_earnings_do_dia e
# docs/auditoria-morning-call-cvm-calendario-20261201.md achado 2.1).
# Escopo "hoje" (não 24-48h) - decisão documentada na PR.
# ---------------------------------------------------------------------

_NOTA_EARNINGS_FAKE = {
    "disponivel": True, "ticker": "VALE3", "empresa": "VALE S.A.", "pais": "BR",
    "periodo_label": "2T2026", "moeda": "REAL", "escala_moeda": "MILHAO",
    "metricas": {
        "receita_liquida": {"atual": 53_000.0, "yoy_variacao_pct": 10.0, "qoq_variacao_pct": None},
        "lucro_liquido_consolidado": {"atual": 12_000.0, "yoy_variacao_pct": None, "qoq_variacao_pct": None},
    },
    "interpretacoes": [], "fontes": [{"url": "https://cvm.example/doc", "nome": "CVM"}],
}


def test_empresas_e_setores_mostra_earnings_do_dia(monkeypatch):
    """Achado principal da auditoria 20261201 (2.1): número real do
    Earnings Reviewer (receita/lucro) precisa chegar ao texto do e-mail
    quando há earnings publicado hoje."""
    monkeypatch.setattr(mc, "notas_earnings_do_dia", lambda *_a, **_k: [_NOTA_EARNINGS_FAKE])
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[]), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        texto = mc.montar_morning_call(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))
    secao_empresas = texto.split("5. EMPRESAS E SETORES")[1].split("6. TENDÊNCIAS")[0]
    assert "VALE S.A. (VALE3): resultado do 2T2026" in secao_empresas
    assert "R$53,0 bi" in secao_empresas or "R$53.0 bi" in secao_empresas
    assert "https://cvm.example/doc" in secao_empresas
    assert "sem fatos relevantes confirmados" not in secao_empresas


def test_empresas_e_setores_earnings_e_noticia_aparecem_juntos_earnings_primeiro(monkeypatch):
    """Earnings (fato primário, CVM) e notícia com ticker (Google News)
    são fontes independentes - as duas devem aparecer; earnings entra
    primeiro na seção (prioridade editorial)."""
    monkeypatch.setattr(mc, "notas_earnings_do_dia", lambda *_a, **_k: [_NOTA_EARNINGS_FAKE])
    noticias = [{"titulo": "PETR4 anuncia dividendo", "link": "https://x/1",
                 "data": "2026-10-14T06:30:00-03:00", "regiao": "BR", "tickers": ["PETR4"]}]
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=noticias), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        texto = mc.montar_morning_call(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))
    secao_empresas = texto.split("5. EMPRESAS E SETORES")[1].split("6. TENDÊNCIAS")[0]
    assert "VALE S.A." in secao_empresas and "PETR4 anuncia dividendo" in secao_empresas
    assert secao_empresas.index("VALE S.A.") < secao_empresas.index("PETR4 anuncia dividendo")


def test_empresas_e_setores_earnings_falha_cai_no_fallback_sem_quebrar_email(monkeypatch):
    """Mesmo padrão try/except + fallback textual do resto do Morning
    Call - uma falha na busca de earnings do dia nunca pode quebrar o
    e-mail inteiro nem vazar o traceback pro assinante."""
    def _quebra(*_a, **_k):
        raise RuntimeError("CVM fora do ar")

    monkeypatch.setattr(mc, "notas_earnings_do_dia", _quebra)
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[]), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        texto = mc.montar_morning_call(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))
    secao_empresas = texto.split("5. EMPRESAS E SETORES")[1].split("6. TENDÊNCIAS")[0]
    assert "sem fatos relevantes confirmados" in secao_empresas
    assert "RuntimeError" not in texto and "CVM fora do ar" not in texto


def test_empresas_e_setores_chama_earnings_com_universo_curado_e_data_de_hoje(monkeypatch):
    """Mesmo universo (config.IBOVESPA_SETORES) e mesma data (agora.date())
    que _eventos_hoje já usa pra AGENDA DE HOJE - escopo "hoje" documentado
    em data/earnings/editorial.py:notas_earnings_do_dia."""
    chamados = {}

    def _fake(tickers, hoje):
        chamados["tickers"] = set(tickers)
        chamados["hoje"] = hoje
        return []

    monkeypatch.setattr(mc, "notas_earnings_do_dia", _fake)
    agora = datetime(2026, 10, 14, 7, tzinfo=TZ_SP)
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[]), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        mc.montar_morning_call(agora)
    assert chamados["hoje"] == agora.date()
    assert chamados["tickers"] == set(mc.config.IBOVESPA_SETORES.keys())


def test_noticia_duplicada_na_mesma_coleta_nao_repete_na_secao():
    """data/news.py já dedupe/mescla fatos equivalentes antes de devolver
    - montar_morning_call nunca deve reintroduzir duplicata ao
    particionar por seção (cada item aparece exatamente 1x no texto)."""
    noticias = [
        {"titulo": "Fed sinaliza postura sobre juros", "link": "https://x/3", "data": "2026-10-14T06:30:00-03:00", "regiao": "INT", "tickers": []},
    ]
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=noticias), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        texto = mc.montar_morning_call(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))
    assert texto.count("Fed sinaliza postura sobre juros") == 1


def test_noticias_indisponiveis_cai_no_fallback_textual_em_todas_as_secoes():
    """Falha de data/news.py (fonte indisponível) precisa ser dita
    explicitamente em cada seção que dependeria dela, nunca quebrar o
    e-mail inteiro nem inventar manchete."""
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", side_effect=RuntimeError("Google News fora do ar")), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        texto = mc.montar_morning_call(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))
    assert texto.count("Notícias indisponíveis nesta execução") == 3
    for secao in mc.SECOES_OBRIGATORIAS:
        assert secao in texto


def test_html_e_capa_de_jornal_com_manchete_clicavel_e_cta_pro_pdf():
    """montar_morning_call_html não reproduz mais o texto inteiro (isso
    agora só está no PDF anexado, PR #62) - é uma capa curta: manchete
    principal clicável (texto visível = título da notícia, não a URL
    crua) + chamada evidente pro PDF completo."""
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]), \
         patch.object(mc, "_noticias_por_regiao", return_value=[
             {"titulo": "Manchete X", "link": "https://exemplo.com/a", "data": "2026-10-14T06:30:00-03:00", "regiao": "INT", "tickers": []},
         ]):
        texto = mc.montar_morning_call(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))
    corpo_html = mc.montar_morning_call_html(texto)
    assert "<h1" in corpo_html  # masthead PREGÃO, sempre presente
    assert "<script" not in corpo_html
    # link real, clicável, com o TÍTULO como texto visível (não a URL crua
    # - decisão editorial explícita: um jornal nunca mostra link cru numa
    # manchete) - href correto é o que não pode variar.
    assert '<a href="https://exemplo.com/a"' in corpo_html
    assert ">Manchete X</a>" in corpo_html
    # chamada evidente pro PDF em anexo (não um link - é um anexo, não URL)
    assert "EDIÇÃO COMPLETA EM PDF" in corpo_html
    assert "anexad" in corpo_html.lower()


def test_focus_usa_ano_referencia_como_rotulo_sem_formatar_como_dinheiro():
    """Regressao 2026-10-15: Focus IPCA/Selic nao tem coluna 'data' (so
    Selic/CDI tem) - o codigo so conhecia 'data', entao toda linha de
    Focus caia no fallback 'data não informada'[:10] = 'data não i', e
    ano_referencia/numero_respondentes apareciam formatados como
    dinheiro (ex: '2.026,00' em vez de '2026')."""
    focus_ipca = pd.DataFrame({
        "ano_referencia": [2026, 2027],
        "mediana_pct": [5.22, 4.30],
        "media_pct": [5.21, 4.32],
        "numero_respondentes": [144, 144],
        "data_calculo": pd.to_datetime(["2026-10-09", "2026-10-09"]),
    })
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=focus_ipca), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[]), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        texto = mc.montar_morning_call(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))
    assert "data não i" not in texto
    assert "2.026,00" not in texto
    # mesmas linhas normalizadas do PDF: ano no rótulo, data do boletim,
    # valor com unidade - nunca o nome cru das colunas
    assert "Focus IPCA 2026 (boletim 09/10/2026): 5,22% — mediana de 144 respondentes" in texto
    assert "Focus IPCA 2027 (boletim 09/10/2026): 4,30%" in texto
    assert "numero_respondentes" not in texto and "mediana_pct" not in texto and "media_pct" not in texto


# ---------------------------------------------------------------------
# AGENDA DE HOJE (data/eventos.py) - preservada tal como veio do PR #40,
# só renumerada de "3." pra "4." (RESUMO EXECUTIVO/BRASIL/EXTERIOR
# entraram na frente dela na reconciliação editorial).
# ---------------------------------------------------------------------

def _evento_exemplo(**overrides):
    base = {
        "ticker": "PETR4",
        "empresa": "Petrobras",
        "periodo": "3T26",
        "data": date(2026, 10, 14),
        "horario": None,
        "status": mc.STATUS_PRAZO_CVM,
        "fonte": "CVM — prazo regulatório (Instrução CVM 480/2009)",
        "origem_url": None,
        "tipo_evento": "RESULTADO",
        "coletado_em": datetime(2026, 10, 14, 6, tzinfo=timezone.utc),
    }
    base.update(overrides)
    return base


def test_agenda_lista_evento_de_hoje_com_nota_de_prazo_cvm():
    """Evento PRAZO_CVM precisa deixar claro no texto que é um prazo
    MÁXIMO regulatório, não uma data confirmada pela empresa - exigência
    explícita da missão (não confundir o leitor)."""
    agora = datetime(2026, 10, 14, 7, tzinfo=TZ_SP)
    evento_hoje = _evento_exemplo(data=agora.date())
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[]), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[evento_hoje]):
        texto = mc.montar_morning_call(agora)
    assert "4. AGENDA DE HOJE" in texto
    assert "Petrobras" in texto
    assert "PETR4" in texto
    assert "PRAZO CVM" in texto
    assert "NÃO é uma data anunciada pela empresa" in texto


def test_agenda_ignora_evento_de_outro_dia():
    """calcular_calendario_cacheado devolve o PRÓXIMO evento por ticker,
    não necessariamente hoje - a AGENDA DE HOJE só deve listar o que
    realmente cai na data de hoje."""
    agora = datetime(2026, 10, 14, 7, tzinfo=TZ_SP)
    evento_futuro = _evento_exemplo(data=date(2026, 11, 20))
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[]), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[evento_futuro]):
        texto = mc.montar_morning_call(agora)
    assert "Nenhum evento relevante identificado para hoje." in texto
    assert "Petrobras" not in texto


def test_agenda_sem_nenhum_evento_diz_isso_explicitamente():
    agora = datetime(2026, 10, 14, 7, tzinfo=TZ_SP)
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[]), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        texto = mc.montar_morning_call(agora)
    assert "4. AGENDA DE HOJE" in texto
    assert "Nenhum evento relevante identificado para hoje." in texto


def test_agenda_falha_de_leitura_cai_no_fallback_textual_sem_quebrar_email():
    """Mesmo padrão try/except + fallback textual já usado em
    BRASIL/EXTERIOR/EMPRESAS E SETORES - uma falha no calendário nunca
    pode quebrar o e-mail inteiro."""
    agora = datetime(2026, 10, 14, 7, tzinfo=TZ_SP)
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[]), \
         patch.object(mc, "calcular_calendario_cacheado", side_effect=RuntimeError("CVM fora do ar")):
        texto = mc.montar_morning_call(agora)
    assert "4. AGENDA DE HOJE" in texto
    assert "Agenda do dia indisponível nesta execução." in texto
    # a falha não pode ter derrubado as seções seguintes:
    assert "TENDÊNCIAS E RISCOS" in texto
    assert "LIMITAÇÕES" in texto
    assert "FONTES" in texto


def test_montar_morning_call_nao_quebra_numa_segunda_feira_apos_fim_de_semana():
    """Mission: 'Determine corretamente o último pregão encerrado,
    inclusive às segundas-feiras e após feriados' - o conteúdo nunca
    assume 'ontem foi dia útil': cada seção já lê o que o provedor
    devolveu (última barra real/cache real), sem recalcular datas aqui."""
    segunda = datetime(2026, 10, 19, 7, tzinfo=TZ_SP)  # 19/10/2026 é segunda-feira
    assert segunda.weekday() == 0
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[]), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[]):
        texto = mc.montar_morning_call(segunda)
    assert "19/10/2026" in texto
    faltantes = [secao for secao in mc.SECOES_OBRIGATORIAS if secao not in texto]
    assert not faltantes


# ---------------------------------------------------------------------
# MODO DE PREVIEW (sem envio real).
# ---------------------------------------------------------------------

def test_gerar_preview_contem_todas_as_secoes_obrigatorias_sem_enviar_email(monkeypatch):
    enviar_email_mock = MagicMock(side_effect=AssertionError("gerar_preview nunca deve enviar e-mail de verdade"))
    agora = datetime(2026, 10, 14, 7, tzinfo=TZ_SP)
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: ["assinante@exemplo.com"])
    with patch.object(mc, "_obter_cotacao_fmt", side_effect=_COT_INDISPONIVEL), \
         patch.object(mc, "obter_selic_meta", return_value=None), \
         patch.object(mc, "obter_cdi", return_value=None), \
         patch.object(mc, "obter_focus_ipca", return_value=None), \
         patch.object(mc, "obter_focus_selic", return_value=None), \
         patch.object(mc, "_noticias_por_regiao", return_value=[
             {"titulo": "Manchete X", "link": "https://exemplo.com/x", "data": "2026-10-14T06:30:00-03:00", "regiao": "INT", "tickers": []},
         ]), \
         patch.object(mc, "calcular_calendario_cacheado", return_value=[_evento_exemplo(data=agora.date())]), \
         patch.object(mc, "enviar_email", enviar_email_mock):
        preview = mc.gerar_preview(agora)

    enviar_email_mock.assert_not_called()
    assert preview["valido"] is True
    assert preview["secoes_faltantes"] == []
    for secao in mc.SECOES_OBRIGATORIAS:
        assert secao in preview["texto"]
    assert preview["assunto"] == "[PREGÃO] Morning Call — 14/10/2026"
    assert "Manchete X" in preview["texto"]
    assert "https://exemplo.com/x" in preview["texto"]
    assert preview["total_assinantes_ativos"] == 1


def test_gerar_preview_marca_invalido_quando_falta_secao_obrigatoria(monkeypatch):
    agora = datetime(2026, 10, 14, 7, tzinfo=TZ_SP)
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: [])
    with patch.object(mc, "montar_morning_call", return_value="MORNING CALL — texto incompleto sem as seções"):
        preview = mc.gerar_preview(agora)
    assert preview["valido"] is False
    assert "1. RESUMO EXECUTIVO" in preview["secoes_faltantes"]


def test_gerar_preview_total_assinantes_ativos_zero_quando_supabase_indisponivel(monkeypatch):
    """0 assinantes também é o resultado quando o Supabase está fora do
    ar (listar_assinantes_morning_call devolve None) - gerar_preview não
    distingue os 2 casos (documentado), só não pode quebrar/lançar."""
    agora = datetime(2026, 10, 14, 7, tzinfo=TZ_SP)
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: None)
    with patch.object(mc, "montar_morning_call", return_value="texto completo o bastante"):
        preview = mc.gerar_preview(agora)
    assert preview["total_assinantes_ativos"] == 0


# ---------------------------------------------------------------------
# IDEMPOTÊNCIA / DUPLICATA por assinante.
# ---------------------------------------------------------------------

def _cliente_fake_com_resultado(linhas):
    """Fake pra _ja_enviado_hoje: select(...).eq("status",...).eq("destinatario",...).gte(...).limit(...).execute()."""
    resp = MagicMock()
    resp.data = linhas
    cliente = MagicMock()
    (
        cliente.table.return_value.select.return_value.eq.return_value
        .eq.return_value.gte.return_value.limit.return_value.execute.return_value
    ) = resp
    return cliente


def test_ja_enviado_hoje_true_quando_ha_registro_enviado_no_dia_pro_mesmo_destinatario():
    cliente = _cliente_fake_com_resultado([{"id": 1}])
    agora = datetime(2026, 10, 16, 9, tzinfo=TZ_SP)
    assert mc._ja_enviado_hoje(cliente, agora, "assinante@exemplo.com") is True
    cliente.table.assert_called_with("morning_call_execucoes")
    cliente.table.return_value.select.return_value.eq.assert_called_with("status", "ENVIADO")
    cliente.table.return_value.select.return_value.eq.return_value.eq.assert_called_with(
        "destinatario", "assinante@exemplo.com",
    )


def test_ja_enviado_hoje_false_quando_nao_ha_registro():
    cliente = _cliente_fake_com_resultado([])
    agora = datetime(2026, 10, 16, 9, tzinfo=TZ_SP)
    assert mc._ja_enviado_hoje(cliente, agora, "assinante@exemplo.com") is False


def test_ja_enviado_hoje_false_sem_cliente_supabase():
    assert mc._ja_enviado_hoje(None, datetime(2026, 10, 16, 9, tzinfo=TZ_SP), "assinante@exemplo.com") is False


def test_ja_enviado_hoje_false_quando_consulta_lanca_excecao():
    cliente = MagicMock()
    cliente.table.side_effect = RuntimeError("Supabase fora do ar")
    assert mc._ja_enviado_hoje(cliente, datetime(2026, 10, 16, 9, tzinfo=TZ_SP), "assinante@exemplo.com") is False


def test_hash_destinatario_nunca_expoe_o_email_e_e_estavel():
    h1 = mc._hash_destinatario("Assinante@Exemplo.com")
    h2 = mc._hash_destinatario("assinante@exemplo.com")
    assert h1 == h2, "hash deveria ser case-insensitive (mesmo e-mail normalizado)"
    assert "assinante" not in h1 and "exemplo" not in h1
    assert len(h1) == 10


# ---------------------------------------------------------------------
# executar(): self-test de persistência, assinantes (None x [] x lista),
# múltiplos assinantes, falha parcial, dedupe, compatibilidade com
# agendamento/infra do PR #40.
# ---------------------------------------------------------------------

def test_executar_chama_self_test_de_persistencia_antes_de_tudo(monkeypatch):
    chamadas_diagnostico = []
    monkeypatch.setattr(
        mc, "diagnosticar_persistencia",
        lambda: chamadas_diagnostico.append(1) or {"ok": True, "etapa": "OK", "detalhe": ""},
    )
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "texto")
    monkeypatch.setattr(mc, "enviar_email", lambda *_a, **_k: {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "obter_cliente", lambda: None)
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: ["assinante@exemplo.com"])

    mc.executar()

    assert len(chamadas_diagnostico) == 1


def test_executar_aquece_ipca_e_anbima_mesmo_sem_assinante(monkeypatch):
    """Regressão (auditoria SAÚDE DOS DADOS 2026-10-26): "MACRO (BCB)"
    (IPCA) e "MACRO (ANBIMA)" só eram chamados a partir de ui/macro_tab.py
    (sob demanda) - sem nenhum cron tocando essas fontes, diferente de
    Selic/CDI/Focus (aquecidos por este job via _macro_rows). executar()
    precisa chamar os dois SEMPRE, mesmo quando o envio do dia é pulado
    depois (aqui: nenhum assinante ativo)."""
    chamadas_ipca, chamadas_anbima = [], []
    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_ipca", lambda *a, **k: chamadas_ipca.append((a, k)))
    monkeypatch.setattr(mc, "obter_curva_pre", lambda *a, **k: chamadas_anbima.append((a, k)))
    monkeypatch.setattr(mc, "obter_cliente", lambda: object())
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: [])

    mc.executar()

    assert len(chamadas_ipca) == 1
    assert len(chamadas_anbima) == 1


def test_executar_sem_nenhum_assinante_ativo_nao_tenta_enviar(monkeypatch):
    """Lista vazia (não None) = "ninguém se inscreveu ainda" - estado
    normal, não erro: não deve montar texto nem chamar enviar_email."""
    chamadas_envio = []
    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: object())
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: [])
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("não deveria montar texto sem assinante")))
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    chamadas_registro = []
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: chamadas_registro.append((a, k)))

    codigo = mc.executar()

    assert codigo == 0
    assert chamadas_envio == []
    assert chamadas_registro[0][1]["execucao_ok"] is True


def test_executar_com_supabase_indisponivel_nao_mascara_falha_como_sucesso(monkeypatch):
    """None (distinto de []) = não foi possível consultar os assinantes
    (Supabase fora do ar) - precisa ser reportado como FALHA real no
    painel SAÚDE DOS DADOS, nunca como "ninguém assinou" (mascarar uma
    falha de infra como sucesso é o problema identificado na comparação
    com o PR concorrente #42 durante a consolidação, 2026-10-17)."""
    chamadas_envio = []
    chamadas_registro = []
    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: None)
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: None)
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("não deveria montar texto com Supabase indisponível")))
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: chamadas_registro.append((a, k)))

    codigo = mc.executar()

    assert codigo == 1
    assert chamadas_envio == []
    assert chamadas_registro[0][1]["execucao_ok"] is False
    assert chamadas_registro[0][1]["persistencia_ok"] is False
    assert chamadas_registro[0][1]["erro"]


def test_executar_disparo_agendado_tarde_demais_nao_falha_o_job_do_actions(monkeypatch):
    """Achado real (missão Fase 1 infra, 2026-11-23): o GitHub atrasou as
    8 reservas do Morning Call por ~12h e entregou todas de uma vez entre
    18h-19h BRT (depois do corte das 17h) - o pipeline detecta e pula
    corretamente (não manda uma edição velha), mas até aqui devolvia
    código 1, derrubando o job do GitHub Actions como "failure" nas 8
    execuções seguidas (mesma causa, não 8 problemas novos). Continua
    registrado como não-enviado/atrasado no painel (registrar_tentativa
    com execucao_ok=False, lido por data/agendamentos_saude.py), mas não
    deve mais derrubar o job: mesma política já aplicada embaixo em
    executar() pra falha parcial ("só fica vermelho em perda TOTAL")."""
    chamadas_envio = []
    chamadas_registro = []
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: (_ for _ in ()).throw(AssertionError("não deveria nem consultar Supabase - deve pular antes")))
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("não deveria montar texto - disparo tarde demais")))
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: chamadas_registro.append((a, k)))

    agora_tarde = datetime(2026, 11, 23, 19, 7, tzinfo=TZ_SP)
    codigo = mc.executar(agora=agora_tarde)

    assert codigo == 0
    assert chamadas_envio == []
    assert chamadas_registro[0][1]["execucao_ok"] is False
    assert "atrasou" in chamadas_registro[0][1]["erro"]


def test_executar_disparo_agendado_cruzando_meia_noite_e_bloqueado_regressao_corte_consciente_de_data(monkeypatch):
    """Regressão do bug real observado em produção (run 48704129521,
    madrugada de 10->11/12/2026 - ver
    docs/diagnostico-morningcall-cron-20261211.md, seção 3): um lote de
    reservas atrasadas do Morning Call cruzou a meia-noite BRT e chegou
    às 00:13 - o corte ANTIGO só checava `agora.time() >= 17h`, e
    `00:13 < 17h` é verdadeiro, então o guard NÃO bloqueava e um e-mail
    real saiu com dado de madrugada rotulado com a data errada (ocupando
    a vaga de idempotência diária do dia seguinte). Este teste reproduz
    exatamente esse horário (00:13 de um dia qualquer, GITHUB_EVENT_NAME=
    schedule) e confirma que a correção (janela consciente, não só hora
    do relógio) bloqueia - sem isto, o teste falharia tentando montar o
    texto/enviar e-mail (nenhum assinante real deveria ser contactado
    neste horário)."""
    chamadas_envio = []
    chamadas_registro = []
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: (_ for _ in ()).throw(AssertionError("não deveria nem consultar Supabase - deve pular antes")))
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("não deveria montar texto - madrugada, fora da janela real dos crons")))
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: chamadas_registro.append((a, k)))

    agora_madrugada = datetime(2026, 12, 11, 0, 13, 54, tzinfo=TZ_SP)
    codigo = mc.executar(agora=agora_madrugada)

    assert codigo == 0
    assert chamadas_envio == []
    assert chamadas_registro[0][1]["execucao_ok"] is False
    assert "antes das" in chamadas_registro[0][1]["erro"]


@pytest.mark.parametrize("hora_min", [(0, 0), (2, 30), (4, 59)])
def test_executar_disparo_agendado_qualquer_hora_da_madrugada_e_bloqueado(monkeypatch, hora_min):
    """Mesma proteção acima, variando o horário dentro de toda a faixa
    "madrugada" (00:00 a 04:59 BRT) - qualquer um deles só pode ser
    entrega atrasada que já virou o dia civil (nenhum cron real de
    Morning Call dispara antes das 06:03 BRT)."""
    chamadas_envio = []
    chamadas_registro = []
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: (_ for _ in ()).throw(AssertionError("não deveria nem consultar Supabase - deve pular antes")))
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("não deveria montar texto - madrugada")))
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: chamadas_registro.append((a, k)))

    hora, minuto = hora_min
    agora = datetime(2026, 12, 11, hora, minuto, tzinfo=TZ_SP)
    codigo = mc.executar(agora=agora)

    assert codigo == 0
    assert chamadas_envio == []
    assert chamadas_registro[0][1]["execucao_ok"] is False


def test_executar_envia_dentro_da_janela_real_da_manha_as_06h10(monkeypatch):
    """Caso legítimo que NÃO pode regredir com a correção: disparo
    AGENDADO chegando dentro da janela real dos crons (06:03-07:47 BRT,
    ex: 06:10) precisa continuar enviando normalmente - a correção só
    deve bloquear ANTES de 05:00 BRT, nunca dentro da janela da manhã."""
    cliente = _cliente_fake_com_resultado([])
    chamadas_envio = []
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: cliente)
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: ["assinante@exemplo.com"])
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "texto")
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: None)

    agora_manha = datetime(2026, 12, 11, 6, 10, tzinfo=TZ_SP)
    codigo = mc.executar(agora=agora_manha)

    assert codigo == 0
    assert len(chamadas_envio) == 1
    assert chamadas_envio[0][1].get("destinatario") == "assinante@exemplo.com"


@pytest.mark.parametrize("hora_min", [(10, 0), (15, 0)])
def test_executar_envia_atrasado_mas_no_mesmo_dia_civil_com_aviso_de_atraso(monkeypatch, hora_min):
    """Caso legítimo que NÃO pode regredir: disparo AGENDADO atrasado mas
    ainda dentro do mesmo dia civil, antes das 17h (ex: 10h ou 15h BRT) -
    continua enviando normalmente, COM o aviso de atraso no assunto/corpo
    (ver _edicao_atrasada/_assunto/_com_aviso_atraso), sem ser bloqueado
    pelo corte (nem o antigo >=17h, nem a nova janela <05h)."""
    cliente = _cliente_fake_com_resultado([])
    chamadas_envio = []
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: cliente)
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: ["assinante@exemplo.com"])
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "texto")
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: None)

    hora, minuto = hora_min
    agora = datetime(2026, 12, 11, hora, minuto, tzinfo=TZ_SP)
    codigo = mc.executar(agora=agora)

    assert codigo == 0
    assert len(chamadas_envio) == 1
    assunto = chamadas_envio[0][0][0]
    assert "com atraso" in assunto


def test_enviar_teste_nunca_e_bloqueado_pelo_corte_mesmo_de_madrugada(monkeypatch):
    """enviar_teste() é o envio MANUAL (workflow_dispatch/local, usado
    pelo próprio Rodrigo pra validar) - nunca deve ganhar o guard de
    corte agendado, mesmo chamado num horário de madrugada que bloquearia
    um disparo AGENDADO. O guard em executar() só olha
    GITHUB_EVENT_NAME == 'schedule'; enviar_teste() nem chama esse trecho
    de código - este teste prova isso executando de madrugada e
    confirmando que o e-mail de teste sai."""
    chamadas_envio = []
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")  # mesmo assim com NAME=schedule setado
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})

    agora_madrugada = datetime(2026, 12, 11, 0, 13, tzinfo=TZ_SP)
    resultado = mc.enviar_teste("teste@exemplo.com", agora=agora_madrugada)

    assert resultado["ok"] is True
    assert len(chamadas_envio) == 1
    assert chamadas_envio[0][1].get("destinatario") == "teste@exemplo.com"


def test_executar_pula_envio_quando_todos_ja_enviados_hoje_regressao_retry_duplicado(monkeypatch):
    """Regressão: um retry manual (ou "Re-run failed jobs" no GitHub
    Actions) rodando executar() de novo no MESMO dia depois de um
    ENVIADO com sucesso anterior NÃO pode mandar e-mail duplicado pro
    MESMO assinante."""
    cliente = _cliente_fake_com_resultado([{"id": 1}])
    chamadas_envio = []
    chamadas_registro = []

    def _montar_nao_deveria_ser_chamado(*_a, **_k):
        raise AssertionError("não deveria montar o texto quando já foi enviado hoje pra todos")

    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: cliente)
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: ["assinante@exemplo.com"])
    monkeypatch.setattr(mc, "montar_morning_call", _montar_nao_deveria_ser_chamado)
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: chamadas_registro.append((a, k)))

    codigo = mc.executar()

    assert codigo == 0
    assert chamadas_envio == []
    # o insert de uma NOVA linha ENVIADO nunca deve ter sido tentado:
    cliente.table.return_value.insert.assert_not_called()


def test_executar_envia_normalmente_quando_nao_enviado_ainda_hoje(monkeypatch):
    cliente = _cliente_fake_com_resultado([])
    chamadas_envio = []

    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: cliente)
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: ["assinante@exemplo.com"])
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "texto")
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: None)

    codigo = mc.executar()

    assert codigo == 0
    assert len(chamadas_envio) == 1
    assert chamadas_envio[0][1].get("destinatario") == "assinante@exemplo.com"
    cliente.table.return_value.insert.assert_called_once()


def test_executar_envia_versao_html_junto_da_versao_texto(monkeypatch):
    """Mission: 'Produza HTML compatível com clientes de e-mail e uma
    alternativa em texto simples' - enviar_email precisa receber html=
    não vazio, nunca só o texto puro."""
    cliente = _cliente_fake_com_resultado([])
    chamadas_envio = []

    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: cliente)
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: ["assinante@exemplo.com"])
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "1. RESUMO EXECUTIVO\n- Ibovespa: alta de 1%")
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: None)

    mc.executar()

    assert len(chamadas_envio) == 1
    _args, kwargs = chamadas_envio[0]
    assert kwargs.get("html"), "enviar_email foi chamado sem a versão HTML"
    assert "<h1" in kwargs["html"]


def test_executar_envia_pra_varios_assinantes_e_dedupe_ja_vem_da_listagem(monkeypatch):
    """listar_assinantes_morning_call já devolve e-mails deduplicados -
    executar() precisa enviar exatamente 1 vez por e-mail distinto da
    lista, nunca reenviar pro mesmo endereço na mesma execução."""
    cliente = _cliente_fake_com_resultado([])
    chamadas_envio = []

    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: cliente)
    monkeypatch.setattr(
        mc, "listar_assinantes_morning_call",
        lambda *_a, **_k: ["a@exemplo.com", "b@exemplo.com"],
    )
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "texto")
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: None)

    codigo = mc.executar()

    assert codigo == 0
    destinatarios = sorted(k.get("destinatario") for _a, k in chamadas_envio)
    assert destinatarios == ["a@exemplo.com", "b@exemplo.com"]


def test_executar_falha_pra_um_assinante_nao_impede_envio_aos_demais(monkeypatch):
    """Falha de envio pra UM assinante (ex: Resend rejeitou aquele
    endereço) não pode interromper o laço nem impedir que os demais
    recebam. A execução não pode ser relatada como sucesso total no
    painel SAÚDE DOS DADOS (execucao_ok=False, parcial=True), mas o
    código de saída do processo continua 0 - falha parcial isolada não
    deve deixar o job do GitHub Actions vermelho a cada execução (só
    perda TOTAL, zero sucessos, deve)."""
    cliente = _cliente_fake_com_resultado([])
    chamadas_envio = []
    chamadas_registro = []

    def _enviar(_assunto, _texto, html=None, destinatario=None, anexos=None):
        chamadas_envio.append(destinatario)
        if destinatario == "falha@exemplo.com":
            return {"ok": False, "erro": "Resend HTTP 422"}
        return {"ok": True, "erro": None}

    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: cliente)
    monkeypatch.setattr(
        mc, "listar_assinantes_morning_call",
        lambda *_a, **_k: ["falha@exemplo.com", "ok@exemplo.com"],
    )
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "texto")
    monkeypatch.setattr(mc, "enviar_email", _enviar)
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: chamadas_registro.append((a, k)))

    codigo = mc.executar()

    # os DOIS devem ter sido tentados (a falha de um não cancela o outro):
    assert sorted(chamadas_envio) == ["falha@exemplo.com", "ok@exemplo.com"]
    # falha parcial não é sucesso total no painel, mas não derruba o job:
    assert codigo == 0
    assert chamadas_registro[0][1]["execucao_ok"] is False
    assert chamadas_registro[0][1]["parcial"] is True


def test_executar_falha_pra_todos_os_assinantes_retorna_codigo_de_erro(monkeypatch):
    """Perda TOTAL (nenhum assinante elegível recebeu) é o único caso em
    que o processo deve sair com código != 0 - é a situação real que
    merece deixar o job do GitHub Actions vermelho."""
    cliente = _cliente_fake_com_resultado([])

    def _enviar(_assunto, _texto, html=None, destinatario=None, anexos=None):
        return {"ok": False, "erro": "Resend HTTP 500"}

    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: cliente)
    monkeypatch.setattr(
        mc, "listar_assinantes_morning_call",
        lambda *_a, **_k: ["a@exemplo.com", "b@exemplo.com"],
    )
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "texto")
    monkeypatch.setattr(mc, "enviar_email", _enviar)
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: None)

    assert mc.executar() == 1


def test_executar_nunca_loga_email_completo_em_texto_puro(monkeypatch, capsys):
    """Exigência explícita da missão: nunca logar e-mail completo de
    destinatário - só o hash curto/irreversível (_hash_destinatario).
    Esse foi um ponto em que o PR concorrente #42 regredia (logava
    e-mail puro em 3 lugares) e o #41/consolidado não."""
    cliente = _cliente_fake_com_resultado([])
    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: cliente)
    monkeypatch.setattr(
        mc, "listar_assinantes_morning_call",
        lambda *_a, **_k: ["segredo-pessoal@exemplo.com"],
    )
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "texto")
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: None)

    mc.executar()

    saida = capsys.readouterr().out
    assert "segredo-pessoal@exemplo.com" not in saida
    assert mc._hash_destinatario("segredo-pessoal@exemplo.com") in saida


def test_enviar_teste_usa_destinatario_fixo_e_nunca_consulta_assinantes(monkeypatch):
    """Envio administrativo/manual (enviar_teste) é inteiramente
    separado do automático: nunca chama listar_assinantes_morning_call
    nem grava em morning_call_execucoes (não pode contaminar a
    idempotência diária de nenhum assinante real nem contar como envio
    de assinante). Assunto marcado [TESTE]."""
    chamadas_envio = []

    def _assinantes_nao_deveria_ser_chamado(*_a, **_k):
        raise AssertionError("enviar_teste nunca deve consultar a lista de assinantes")

    monkeypatch.setattr(mc, "listar_assinantes_morning_call", _assinantes_nao_deveria_ser_chamado)
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "texto")
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})

    resultado = mc.enviar_teste("admin-teste@exemplo.com")

    assert resultado == {"ok": True, "erro": None}
    assert len(chamadas_envio) == 1
    args, kwargs = chamadas_envio[0]
    assert kwargs.get("destinatario") == "admin-teste@exemplo.com"
    assert "[TESTE]" in args[0]


def test_enviar_teste_sem_destinatario_retorna_erro_sem_enviar(monkeypatch):
    monkeypatch.setattr(mc, "enviar_email", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("não deveria enviar sem destinatário")))
    resultado = mc.enviar_teste("")
    assert resultado["ok"] is False
    assert "obrigat" in resultado["erro"].lower()


def test_main_com_env_de_teste_chama_enviar_teste_nunca_executar(monkeypatch):
    """Compatibilidade com o workflow_dispatch do PR #40
    (.github/workflows/radar-morning-call.yml, input teste_destinatario
    -> env MORNING_CALL_TESTE_PARA): presente, só dispara enviar_teste
    (nunca o envio AGENDADO real aos assinantes)."""
    chamadas = {"teste": [], "executar": []}
    monkeypatch.setattr(mc, "enviar_teste", lambda destinatario: chamadas["teste"].append(destinatario) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "executar", lambda: chamadas["executar"].append(1) or 0)
    monkeypatch.setenv("MORNING_CALL_TESTE_PARA", "ops-teste@exemplo.com")

    codigo = mc._main()

    assert codigo == 0
    assert chamadas["teste"] == ["ops-teste@exemplo.com"]
    assert chamadas["executar"] == []


def test_main_sem_env_de_teste_chama_executar_normal(monkeypatch):
    chamadas = {"teste": [], "executar": []}
    monkeypatch.setattr(mc, "enviar_teste", lambda destinatario: chamadas["teste"].append(destinatario) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "executar", lambda: chamadas["executar"].append(1) or 0)
    monkeypatch.delenv("MORNING_CALL_TESTE_PARA", raising=False)

    codigo = mc._main()

    assert codigo == 0
    assert chamadas["executar"] == [1]
    assert chamadas["teste"] == []


# ---------------------------------------------------------------------
# ANEXO PDF (data/morning_call_editorial.py + jobs/morning_call_pdf.py) -
# montado 1x por execução (nunca por assinante), anexado a TODOS os
# e-mails dessa execução; falha na geração do PDF nunca pode impedir o
# envio do e-mail (degrada pra envio sem anexo).
# ---------------------------------------------------------------------

def test_montar_anexo_pdf_devolve_none_quando_geracao_falha(monkeypatch):
    monkeypatch.setattr(mc, "montar_edicao", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("falha de dado")))
    assert mc._montar_anexo_pdf(datetime(2026, 10, 14, 7, tzinfo=TZ_SP)) is None


def test_montar_anexo_pdf_devolve_dict_com_nome_e_tipo_mime(monkeypatch):
    monkeypatch.setattr(mc, "montar_edicao", lambda *_a, **_k: {"edicao": "fake"})
    monkeypatch.setattr(mc, "gerar_pdf", lambda edicao: b"%PDF-conteudo")
    anexo = mc._montar_anexo_pdf(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))
    assert anexo["conteudo"] == b"%PDF-conteudo"
    assert anexo["tipo_mime"] == "application/pdf"
    assert anexo["nome"] == "pregao-morning-call-2026-10-14.pdf"


def test_executar_anexa_pdf_quando_geracao_da_certo(monkeypatch):
    cliente = _cliente_fake_com_resultado([])
    chamadas_envio = []
    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: cliente)
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: ["assinante@exemplo.com"])
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "texto")
    monkeypatch.setattr(mc, "_montar_anexo_pdf", lambda *_a, **_k: {
        "nome": "pregao-morning-call-2026-10-14.pdf", "conteudo": b"%PDF-x", "tipo_mime": "application/pdf",
    })
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: None)

    mc.executar()

    assert len(chamadas_envio) == 1
    anexos = chamadas_envio[0][1].get("anexos")
    assert anexos == [{"nome": "pregao-morning-call-2026-10-14.pdf", "conteudo": b"%PDF-x", "tipo_mime": "application/pdf"}]


def test_executar_envia_sem_anexo_quando_pdf_falha(monkeypatch):
    """Falha na geração do PDF editorial nunca pode impedir o envio do
    e-mail - degrada pra envio sem anexo (anexos=None)."""
    cliente = _cliente_fake_com_resultado([])
    chamadas_envio = []
    monkeypatch.setattr(mc, "diagnosticar_persistencia", lambda: {"ok": True, "etapa": "OK", "detalhe": ""})
    monkeypatch.setattr(mc, "obter_cliente", lambda: cliente)
    monkeypatch.setattr(mc, "listar_assinantes_morning_call", lambda *_a, **_k: ["assinante@exemplo.com"])
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "texto")
    monkeypatch.setattr(mc, "montar_edicao", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("fonte fora do ar")))
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})
    monkeypatch.setattr(mc, "registrar_tentativa", lambda *a, **k: None)

    codigo = mc.executar()

    assert codigo == 0
    assert len(chamadas_envio) == 1
    assert chamadas_envio[0][1].get("anexos") is None


def test_enviar_teste_anexa_pdf_quando_geracao_da_certo(monkeypatch):
    chamadas_envio = []
    monkeypatch.setattr(mc, "montar_morning_call", lambda *_a, **_k: "texto")
    monkeypatch.setattr(mc, "_montar_anexo_pdf", lambda *_a, **_k: {
        "nome": "pregao-morning-call-2026-10-14.pdf", "conteudo": b"%PDF-x", "tipo_mime": "application/pdf",
    })
    monkeypatch.setattr(mc, "enviar_email", lambda *a, **k: chamadas_envio.append((a, k)) or {"ok": True, "erro": None})

    mc.enviar_teste("admin-teste@exemplo.com")

    anexos = chamadas_envio[0][1].get("anexos")
    assert anexos == [{"nome": "pregao-morning-call-2026-10-14.pdf", "conteudo": b"%PDF-x", "tipo_mime": "application/pdf"}]


def test_montar_morning_call_html_escapa_conteudo_perigoso():
    """Título/manchete de notícia é texto de fonte externa - nunca pode
    injetar HTML/script no e-mail gerado. Precisa ter " — URL" pra ser
    extraída como manchete (ver _extrair_manchetes) - sem isso a linha
    simplesmente não aparece na capa, nunca quebrando a sanitização."""
    texto = (
        "MORNING CALL — 16/10/2026\nPregão\n\n"
        "5. EMPRESAS E SETORES\n- <script>alert(1)</script> & \"aspas\" — https://exemplo.com/x"
    )
    html_gerado = mc.montar_morning_call_html(texto)
    assert "<script>" not in html_gerado
    assert "&lt;script&gt;" in html_gerado


def test_html_nao_vaza_interpretacao_de_tendencias_e_riscos():
    """Regressão achada na própria inspeção visual (2026-10-18): o
    extrator genérico de "- [TAG] resto" (_extrair_chamadas_tag) também
    pegava as 3 linhas "[INTERPRETAÇÃO]" de "6. TENDÊNCIAS E RISCOS A
    ACOMPANHAR" (ver montar_morning_call) - inflava a capa de volta pra
    quase o texto inteiro, contra o pedido explícito de "chamadas
    curtas". _TAGS_FORA_DA_CAPA filtra isso; outras tags no mesmo
    formato (ex: RADAR SETORIAL) continuam aparecendo normalmente."""
    texto = (
        "MORNING CALL — 19/10/2026\nPregão\n\n"
        "1. RESUMO EXECUTIVO\n- Ibovespa: alta de 1%\n\n"
        "6. TENDÊNCIAS E RISCOS A ACOMPANHAR\n"
        "- [INTERPRETAÇÃO] Risco global: acompanhe os futuros.\n"
        "- [INTERPRETAÇÃO] Brasil: observe juros futuros.\n\n"
        "LIMITAÇÕES\n- [RADAR SETORIAL] No PDF anexo: Bancos, Varejo."
    )
    html_gerado = mc.montar_morning_call_html(texto)
    assert "INTERPRETAÇÃO" not in html_gerado
    assert "Risco global" not in html_gerado
    assert "RADAR SETORIAL" in html_gerado
    assert "Bancos, Varejo" in html_gerado


# ---------------------------------------------------------------------
# RADAR SETORIAL - chamada curta no e-mail, só quando está no PDF anexo
# ---------------------------------------------------------------------

def test_anexo_pdf_carrega_nomes_dos_setores_do_radar(monkeypatch):
    monkeypatch.setattr(mc, "montar_edicao", lambda *_a, **_k: {"radar": {"setores": [
        {"nome": "Bancos"}, {"nome": "Varejo"}]}})
    monkeypatch.setattr(mc, "gerar_pdf", lambda edicao: b"%PDF-x")
    anexo = mc._montar_anexo_pdf(datetime(2026, 10, 19, 7, tzinfo=TZ_SP))
    assert anexo["radar_setores"] == ["Bancos", "Varejo"]


def test_chamada_do_radar_entra_antes_de_limitacoes_e_vira_chip_no_html():
    texto = "PREGÃO\nsub\n\n1. RESUMO EXECUTIVO\n- x\n\nLIMITAÇÕES\n- y"
    com = mc._com_chamada_radar(texto, {"radar_setores": ["Bancos", "Varejo", "Saúde", "Saneamento"]})
    assert com.index("[RADAR SETORIAL]") < com.index("LIMITAÇÕES")
    assert "Bancos, Varejo, Saúde, Saneamento" in com
    html = mc.montar_morning_call_html(com)
    assert "RADAR SETORIAL</span>" in html


def test_sem_radar_no_anexo_o_email_nao_anuncia_radar():
    texto = "PREGÃO\nsub\n\nLIMITAÇÕES\n- y"
    assert mc._com_chamada_radar(texto, None) == texto
    assert mc._com_chamada_radar(texto, {"radar_setores": []}) == texto


# ---------------------------------------------------------------------
# Auditoria 18/10/2026 aplicada ao e-mail em texto (mesmas regras do PDF)
# ---------------------------------------------------------------------

def _montar_com(**patches):
    base = dict(_obter_cotacao_fmt=_COT_INDISPONIVEL, obter_selic_meta=None, obter_cdi=None,
                obter_focus_ipca=None, obter_focus_selic=None, calcular_calendario_cacheado=[])
    base.update(patches)
    ctx = []
    for nome, valor in base.items():
        kw = {"side_effect": valor} if callable(valor) and nome == "_obter_cotacao_fmt" else {"return_value": valor}
        ctx.append(patch.object(mc, nome, **kw))
    for c in ctx:
        c.start()
    try:
        return mc.montar_morning_call(datetime(2026, 10, 14, 7, tzinfo=TZ_SP))
    finally:
        for c in ctx:
            c.stop()


def test_email_exterior_nao_some_quando_pool_brasil_domina_o_ranking(monkeypatch):
    brasil = [{"titulo": f"Notícia Brasil {n}", "link": f"https://br/{n}", "tickers": [], "importancia": 90 - n,
               "data": "2026-10-14T06:30:00-03:00"} for n in range(25)]
    mundo = [{"titulo": "Wall Street closes higher", "link": "https://int/1", "tickers": [], "importancia": 1,
              "data": "2026-10-14T06:30:00-03:00"}]
    monkeypatch.setattr(mc, "obter_top_mercado", lambda *_a: brasil)
    monkeypatch.setattr(mc, "obter_top_mercado_internacional", lambda *_a: mundo)
    texto = _montar_com()
    secao_exterior = texto.split("3. EXTERIOR")[1].split("4. AGENDA")[0]
    assert "Wall Street closes higher" in secao_exterior


def test_email_falha_so_do_pool_internacional_e_dita_na_secao(monkeypatch):
    monkeypatch.setattr(mc, "obter_top_mercado", lambda *_a: [
        {"titulo": "Governo anuncia pacote fiscal", "link": "https://x/2", "tickers": [],
         "data": "2026-10-14T06:30:00-03:00"}])
    monkeypatch.setattr(mc, "obter_top_mercado_internacional", lambda *_a: None)
    texto = _montar_com()
    assert "Notícias internacionais indisponíveis nesta execução" in texto.split("3. EXTERIOR")[1]
    assert "Governo anuncia pacote fiscal" in texto.split("2. BRASIL")[1].split("3. EXTERIOR")[0]


def test_email_noticia_antiga_nao_entra(monkeypatch):
    monkeypatch.setattr(mc, "obter_top_mercado", lambda *_a: [
        {"titulo": "Notícia de semana passada", "link": "https://x/9", "tickers": [],
         "data": "2026-10-06T09:00:00-03:00"}])
    monkeypatch.setattr(mc, "obter_top_mercado_internacional", lambda *_a: [])
    assert "Notícia de semana passada" not in _montar_com()


def test_email_linha_de_cotacao_usa_referencia_legivel_e_nota_de_sessao(monkeypatch):
    cot = {"erro": None, "preco": 205430.0, "variacao_pct": 0.54, "_barra_em": "2026-10-16T00:00:00-03:00",
           "_negocio_em": "2026-10-16T17:18:00-03:00"}
    monkeypatch.setattr(mc, "obter_cotacao_indice", lambda *_a: dict(cot))
    monkeypatch.setattr(mc, "_noticias_por_regiao", lambda: [])
    for nome in ("obter_selic_meta", "obter_cdi", "obter_focus_ipca", "obter_focus_selic"):
        monkeypatch.setattr(mc, nome, lambda: None)
    monkeypatch.setattr(mc, "calcular_calendario_cacheado", lambda *_a, **_k: [])
    texto = mc.montar_morning_call(datetime(2026, 10, 18, 12, tzinfo=TZ_SP))  # domingo
    assert "referência: 16/10 17:18 (horário de Brasília)" in texto
    assert "T00:00:00" not in texto
    resumo = texto.split("1. RESUMO EXECUTIVO")[1].split("2. BRASIL")[0]
    assert "última sessão disponível (sexta-feira, 16/10)" in resumo
    assert "não há pregão no fim de semana" in resumo


def test_email_selic_indisponivel_diz_indisponivel_sem_inventar_valor():
    texto = _montar_com(_noticias_por_regiao=[], obter_selic_meta=None)
    assert "- Selic meta: indisponível (" in texto
    assert "selic_meta_pct" not in texto


def test_email_erro_do_bcb_nunca_sai_como_taxa(monkeypatch):
    import data.morning_call_editorial as ed
    monkeypatch.setattr(ed, "motivo_indisponivel", lambda c: "SGS 432: erro informado pelo Banco Central (500 Internal error)")
    monkeypatch.setattr(ed, "ultima_coleta_valida", lambda c: None)
    texto = _montar_com(_noticias_por_regiao=[], obter_selic_meta=None, obter_cdi=None)
    linha = next(l for l in texto.splitlines() if l.startswith("- Selic meta"))
    assert linha.startswith("- Selic meta: indisponível (SGS 432")
    assert "% a.a." not in linha


def test_log_da_edicao_resume_conteudo_sem_dados_sensiveis():
    edicao = {"brasil": {"noticias": [{"corpo": ["x"]}, {"corpo": []}],
                         "indicadores": [{"indicador": "Selic meta", "valor": None},
                                         {"indicador": "Focus IPCA 2026", "valor": 5.2}]},
              "empresas": {"cards": [], "agenda": []}, "exterior": {"noticias": None},
              "radar": {"setores": [{"nome": "Bancos"}]}}
    linha = mc._resumo_edicao(edicao, b"%PDF-invalido")
    assert "brasil=2 (1 com texto)" in linha and "exterior=0 (0 com texto)" in linha
    assert "macro indisponível: Selic meta" in linha
    assert "radar: Bancos" in linha and "agenda: 0 evento(s)" in linha
    assert "@" not in linha


# ---------------------------------------------------------------------
# CONTAGEM POR SEÇÃO (auditoria 2026-10-22, data/saude_dados.py:
# obter_painel_consumo) - gerar_preview já valida que o TÍTULO de cada
# seção existe; contar_itens_por_secao conta o CONTEÚDO real dentro dela
# (uma seção só com a frase de fallback tem 0 itens aqui).
# ---------------------------------------------------------------------

def test_contar_itens_por_secao_conta_manchetes_com_link_de_cada_secao():
    texto = "\n".join([
        "1. RESUMO EXECUTIVO",
        "- Ibovespa: 148.320,50",
        "",
        "2. BRASIL",
        "- Manchete A — https://a.com",
        "- Manchete B — https://b.com",
        "",
        "3. EXTERIOR",
        "- Nenhuma manchete internacional nesta coleta.",
        "",
        "5. EMPRESAS E SETORES",
        "- Manchete C — https://c.com",
    ])
    contagem = mc.contar_itens_por_secao(texto)
    assert contagem["2. BRASIL"] == 2
    assert contagem["3. EXTERIOR"] == 0
    assert contagem["5. EMPRESAS E SETORES"] == 1


def test_contar_itens_por_secao_nao_confunde_linha_de_cotacao_com_manchete():
    texto = "\n".join([
        "2. BRASIL",
        "- Ibovespa: 148.320,50; variação: +0,5%",
        "- Dólar (USD/BRL): 5,10",
    ])
    contagem = mc.contar_itens_por_secao(texto)
    assert contagem["2. BRASIL"] == 0


def test_contar_itens_por_secao_secao_ausente_fica_zero_sem_erro():
    contagem = mc.contar_itens_por_secao("texto sem nenhuma secao conhecida")
    assert contagem["2. BRASIL"] == 0
    assert contagem["3. EXTERIOR"] == 0

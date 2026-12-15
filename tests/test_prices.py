# -*- coding: utf-8 -*-
"""Testes de timeout/falha de fonte (2026-10-05, bloqueador #1 da
auditoria do Terminal V1): data/prices.py e data/mercado.py agora
passam timeout= explicito em toda chamada yfinance que aceita o
parametro (.history()/yf.download()). Testes aqui confirmam que (1) o
timeout e' de fato repassado pra lib (nao so' cosmetico) e (2) quando a
chamada falha/estoura tempo, o comportamento e' EXATAMENTE o mesmo de
antes - cai pro fallback existente quando ha' um, retorna None/erro sem
inventar preco quando nao ha'. Mocka yf.Ticker/yf.download - nao faz
chamada de rede real.

Uso: python tests/test_prices.py (python do .venv do projeto)."""
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import config
import data.mercado as mercado_mod
import data.prices as prices_mod
import ui.graficos as graficos_mod
import ui.visao_geral as visao_geral_mod
from data.prices import (
    _TIMEOUT_YF, _calcular_beta, _historico_semanal_indice, obter_cotacao,
    obter_cotacao_indice, obter_historico, obter_historico_intraday, obter_indicadores,
    obter_perfil_institucional, validar_ticker,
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


class _TickerTimeout:
    """yf.Ticker(...) cujo .history()/.fast_info/.info/.dividends
    sempre estoura timeout - simula o cenario real que o timeout
    explicito existe pra limitar (Yahoo pendurando a conexao)."""
    def __init__(self, *_a, **_k):
        pass

    def history(self, *_a, **kwargs):
        raise TimeoutError("timed out")

    @property
    def fast_info(self):
        raise TimeoutError("timed out")

    @property
    def info(self):
        raise TimeoutError("timed out")

    @property
    def dividends(self):
        raise TimeoutError("timed out")


# ============================================================
# 1. timeout e' REPASSADO pra lib (nao so' existe no papel)
# ============================================================

def test_1_historico_passa_timeout_explicito_pro_yfinance():
    chamada = {}

    class _TickerCapturaKwargs:
        def __init__(self, *_a, **_k):
            pass

        def history(self, *_a, **kwargs):
            chamada.update(kwargs)
            raise TimeoutError("timed out")

    with patch.object(prices_mod.yf, "Ticker", _TickerCapturaKwargs):
        obter_historico("TESTE_TIMEOUT_KW_1", "1M")
    _checar("1a timeout= repassado pra yf.Ticker(...).history()", chamada.get("timeout") == _TIMEOUT_YF,
             f"(kwargs={chamada})")


def test_1b_download_passa_timeout_explicito_pro_yfinance():
    chamada = {}

    def _download_fake(*_a, **kwargs):
        chamada.update(kwargs)
        raise TimeoutError("timed out")

    with patch.object(mercado_mod.yf, "download", side_effect=_download_fake):
        mercado_mod._baixar_lote(("TESTE_TIMEOUT_KW2",))
    _checar("1b timeout= repassado pra yf.download() (_baixar_lote)", chamada.get("timeout") == mercado_mod._TIMEOUT_YF,
             f"(kwargs={chamada})")

    chamada.clear()
    with patch.object(mercado_mod.yf, "download", side_effect=_download_fake):
        mercado_mod._baixar_lote_bruto(("^TESTE_KW3",))
    _checar("1c timeout= repassado pra yf.download() (_baixar_lote_bruto)", chamada.get("timeout") == mercado_mod._TIMEOUT_YF,
             f"(kwargs={chamada})")


# ============================================================
# 2. timeout/excecao nunca propaga, nunca inventa preco
# ============================================================

def test_2_obter_cotacao_timeout_retorna_erro_sem_inventar_preco():
    with patch.object(prices_mod.yf, "Ticker", _TickerTimeout):
        resultado = obter_cotacao("TESTE_TIMEOUT_COTACAO_1")
    _checar("2a timeout nao propaga (sem excecao)", True)
    _checar("2b nenhum preco inventado (campo 'preco' ausente)", "preco" not in resultado)
    _checar("2c motivo do erro presente", resultado.get("erro") not in (None, ""))


def test_3_validar_ticker_timeout_retorna_false_sem_quebrar():
    with patch.object(prices_mod.yf, "Ticker", _TickerTimeout):
        resultado = validar_ticker("TESTE_TIMEOUT_VALIDAR")
    _checar("3 timeout em validar_ticker -> False (nunca assume ticker valido)", resultado is False)


def test_4_historico_semanal_indice_timeout_retorna_none():
    with patch.object(prices_mod.yf, "Ticker", _TickerTimeout):
        resultado = _historico_semanal_indice("^BVSP")
    _checar("4 timeout -> None (nunca inventa historico)", resultado is None)


def test_5_calcular_beta_timeout_retorna_none():
    with patch.object(prices_mod.yf, "Ticker", _TickerTimeout):
        resultado = _calcular_beta("TESTE_TIMEOUT_BETA")
    _checar("5 timeout -> None (nunca inventa beta)", resultado is None)


def test_6_obter_historico_timeout_retorna_none():
    with patch.object(prices_mod.yf, "Ticker", _TickerTimeout):
        resultado = obter_historico("TESTE_TIMEOUT_HIST", "1M")
    _checar("6 timeout -> None (nunca inventa historico/grafico)", resultado is None)


def test_7_obter_historico_intraday_timeout_retorna_none():
    with patch.object(prices_mod.yf, "Ticker", _TickerTimeout):
        resultado = obter_historico_intraday("TESTE_TIMEOUT_INTRADAY", "1D")
    _checar("7 timeout -> None (intraday nunca inventa)", resultado is None)


def test_8_baixar_lote_timeout_retorna_none_sem_quebrar():
    with patch.object(mercado_mod.yf, "download", side_effect=TimeoutError("timed out")):
        resultado = mercado_mod._baixar_lote(("TESTE_TIMEOUT_LOTE",))
    _checar("8 timeout em yf.download (lote) -> None, nunca quebra", resultado is None)


# ============================================================
# 3. fallback EXISTENTE continua funcionando com timeout
# ============================================================

def test_9_cotacao_indice_timeout_cai_pro_ultimo_valor_valido():
    """Prime o cache de ultimo-valor-bom diretamente (mesmo mecanismo que
    uma chamada bem-sucedida anterior gravaria) - testa so' o
    COMPORTAMENTO DE FALLBACK sob timeout, nao a chamada de sucesso em
    si (ja coberta pelo smoke test ao vivo rodado antes deste arquivo
    existir)."""
    nome = "TESTE_TIMEOUT_INDICE_FALLBACK"
    prices_mod._ultima_cotacao_indice_valida()[nome] = {
        "nome": nome, "preco": 105.0, "variacao": 5.0, "variacao_pct": 5.0, "erro": None,
        "_coletado_em": "2026-10-14T15:00:00+00:00",
    }
    with patch.object(prices_mod.yf, "Ticker", _TickerTimeout):
        resultado = obter_cotacao_indice(nome, "^TESTEFB")
    _checar("9a timeout com fallback disponivel -> retorna o ultimo valor valido (nao erro)", resultado.get("erro") is None)
    _checar("9b valor do fallback e' o gravado anteriormente", resultado.get("preco") == 105.0, f"(resultado={resultado})")
    _checar("9c fallback e' explicitamente sinalizado", resultado.get("_fallback_cache") is True)
    _checar("9d timestamp original e' preservado quando existe", resultado.get("_coletado_em") == "2026-10-14T15:00:00+00:00")


def test_10_cotacao_indice_timeout_sem_fallback_retorna_erro():
    with patch.object(prices_mod.yf, "Ticker", _TickerTimeout):
        resultado = obter_cotacao_indice("TESTE_TIMEOUT_INDICE_SEM_FALLBACK", "^TESTESF")
    _checar("10a timeout sem fallback anterior -> erro explicito (nunca inventa)", resultado.get("erro") is not None)
    _checar("10b nenhum campo 'preco' presente", "preco" not in resultado)


def test_11_indicadores_timeout_total_sem_fallback_retorna_campos_none():
    ticker = "TESTE_TIMEOUT_INDICADORES_1"
    with patch.object(prices_mod, "_tk_info_com_retry", return_value={}), \
         patch.object(prices_mod, "_calcular_beta", return_value=None):
        resultado = obter_indicadores(ticker)
    _checar("11a sem info nenhuma -> todos os campos None (nunca inventa)",
             all(v is None for v in resultado.values()))


def test_12_indicadores_timeout_cai_pro_fallback_anterior():
    ticker = "TESTE_TIMEOUT_INDICADORES_2"
    anterior = {
        "valor_mercado": 1000.0, "pl": 10.0, "pvp": 2.0, "dividend_yield": 5.0, "beta": 0.9,
        "roe": 15.0, "margem_liquida": 20.0, "margem_operacional": 18.0, "margem_ebitda": 25.0,
        "divida_liquida": 50.0, "divida_liquida_ebitda": 1.2,
    }
    prices_mod._ultimo_indicadores_valido()[ticker] = anterior

    with patch.object(prices_mod, "_tk_info_com_retry", return_value={}), \
         patch.object(prices_mod, "_calcular_beta", return_value=None):
        resultado = obter_indicadores(ticker)
    _checar("12a timeout total mas com fallback anterior -> reusa os valores antigos (nao vira None)",
             resultado["pl"] == 10.0 and resultado["roe"] == 15.0, f"(resultado={resultado})")


# ============================================================
# DADOS STALE (2026-10-06): obter_indicadores grava "_coletado_em" so'
# quando a coleta de verdade funciona - permite a UI avisar quando um
# valor exibido veio de uma falha anterior (fallback), nao da tentativa
# de agora.
# ============================================================

def test_13_coleta_bem_sucedida_grava_coletado_em():
    ticker = "TESTE_STALE_SUCESSO"
    with patch.object(prices_mod, "_tk_info_com_retry", return_value={"trailingPE": 10.0}), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "_dividend_yield_12m", return_value=None):
        resultado = obter_indicadores(ticker)
    _checar("13a coleta com sucesso grava _coletado_em", "_coletado_em" in resultado)
    _checar("13b _coletado_em e' um timestamp ISO parseavel",
             datetime.fromisoformat(resultado["_coletado_em"]) is not None)


def test_14_fallback_propaga_coletado_em_original_nao_agora():
    ticker = "TESTE_STALE_FALLBACK"
    antigo_iso = "2026-09-01T12:00:00+00:00"
    prices_mod._ultimo_indicadores_valido()[ticker] = {
        "valor_mercado": 1.0, "pl": 1.0, "pvp": None, "dividend_yield": None, "beta": None,
        "roe": None, "margem_liquida": None, "margem_operacional": None, "margem_ebitda": None,
        "divida_liquida": None, "divida_liquida_ebitda": None, "_coletado_em": antigo_iso,
    }
    with patch.object(prices_mod, "_tk_info_com_retry", return_value={}), \
         patch.object(prices_mod, "_calcular_beta", return_value=None):
        resultado = obter_indicadores(ticker)
    _checar("14 fallback carrega o _coletado_em ORIGINAL (nao 'agora') - nunca disfarça dado velho de novo",
             resultado.get("_coletado_em") == antigo_iso, f"(resultado={resultado.get('_coletado_em')})")


def test_15_sem_fallback_nenhum_nao_tem_coletado_em():
    ticker = "TESTE_STALE_SEM_FALLBACK"
    with patch.object(prices_mod, "_tk_info_com_retry", return_value={}), \
         patch.object(prices_mod, "_calcular_beta", return_value=None):
        resultado = obter_indicadores(ticker)
    _checar("15 nunca houve coleta nem fallback -> sem _coletado_em (nada a declarar como 'velho')",
             "_coletado_em" not in resultado)


# ============================================================
# 16. KeyError real de producao (2026-10-08): VISAO GERAL deixava
#     selecionar "1D"/"1S" no mini-grafico do IBOV, que nao sao'
#     rotulos de PERIODOS_GRAFICO (so' os diarios/semanais - "1D"/"1S"
#     sao' intradiarios, outra tabela) -> obter_historico() estourava
#     KeyError sem cair no except (lookup e' ANTES do try). Testes
#     abaixo cobrem: (a) todos os periodos oficialmente suportados por
#     PERIODOS_GRAFICO funcionam; (b) rotulo intradiario/legado/invalido
#     nunca propaga KeyError - obter_historico() so' aceita rotulo
#     oficial, qualquer outro vira None (ultima camada de seguranca,
#     generica - nao' e' so' pro IBOV); (c) o caminho real da VISAO GERAL
#     (ui/visao_geral.py:_painel_ibov_grafico) roteia "1D"/"1S" pra
#     obter_historico_intraday() e os demais pra obter_historico(),
#     igual o grafico de MERCADO em app.py ja' fazia.
# ============================================================

class _TickerHistoricoValido:
    """yf.Ticker(...).history() sempre devolve um DataFrame OHLCV valido
    (> 200 candles, pra MM200 nao ficar vazia) - simula fonte saudavel,
    sem rede."""
    def __init__(self, *_a, **_k):
        pass

    def history(self, *_a, **kwargs):
        n = 260
        idx = pd.date_range("2024-01-01", periods=n, freq="D", name="Date")
        preco = np.linspace(100, 120, n)
        return pd.DataFrame(
            {"Open": preco, "High": preco + 1, "Low": preco - 1, "Close": preco, "Volume": 1000},
            index=idx,
        )


def test_16a_obter_historico_cobre_todos_os_periodos_oficiais_de_periodos_grafico():
    with patch.object(prices_mod.yf, "Ticker", _TickerHistoricoValido):
        for rotulo in config.PERIODOS_GRAFICO:
            resultado = obter_historico(f"TESTE_PERIODO_{rotulo}", rotulo)
            _checar(f"16a '{rotulo}' (oficial de PERIODOS_GRAFICO) nunca quebra e devolve DataFrame",
                    resultado is not None and not resultado.empty, f"(rotulo={rotulo})")


def test_16b_obter_historico_com_rotulo_intradiario_ou_invalido_nunca_propaga_keyerror():
    with patch.object(prices_mod.yf, "Ticker", _TickerHistoricoValido):
        for rotulo in ["1D", "1S", "ROTULO_LEGADO_INEXISTENTE", ""]:
            try:
                resultado = obter_historico("TESTE_ROTULO_INVALIDO", rotulo)
                excecao = None
            except Exception as exc:  # pragma: no cover - e' exatamente o que nao queremos
                resultado, excecao = None, exc
            _checar(f"16b rotulo invalido '{rotulo}' nunca propaga excecao (nunca derruba a UI)",
                    excecao is None, f"(excecao={excecao})")
            _checar(f"16b rotulo invalido '{rotulo}' -> None (nunca inventa periodo)", resultado is None)


class _FakeSessionState(dict):
    pass


class _ColunaFake:
    """Dublê de uma coluna de `st.columns` - só o protocolo de context
    manager, sem renderização nenhuma."""
    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


class _FakeStVisaoGeral:
    """Dublê mínimo de streamlit pra exercitar _painel_grafico_principal
    sem sessão real - so' os metodos que a funcao (e o componente
    compartilhado ui.graficos.renderizar_grafico_preco, que ela chama)
    de fato usam. Precisa ser aplicado tanto em ui.visao_geral quanto em
    ui.graficos (extraído de dentro de visao_geral em 2026-10-30) - ver
    _rodar_painel_grafico_principal."""
    def __init__(self, selecao, ticker="IBOVESPA"):
        self.session_state = _FakeSessionState()
        self._selecao = selecao
        self._ticker = ticker
        self.avisos = []

    def markdown(self, *_a, **_k):
        pass

    def segmented_control(self, *_a, **_k):
        return self._selecao

    def selectbox(self, *_a, **_k):
        return self._ticker

    def columns(self, spec, **_k):
        n = spec if isinstance(spec, int) else len(spec)
        return [_ColunaFake() for _ in range(n)]

    def button(self, *_a, **_k):
        return False

    def checkbox(self, *_a, **_k):
        return False

    def warning(self, msg, **_k):
        self.avisos.append(msg)

    def plotly_chart(self, *_a, **_k):
        pass


def _rodar_painel_grafico_principal(selecao):
    chamadas = {"intraday": None, "diario": None}
    fake_st = _FakeStVisaoGeral(selecao)
    with patch.object(visao_geral_mod, "st", fake_st), \
         patch.object(graficos_mod, "st", fake_st), \
         patch.object(graficos_mod, "obter_historico_intraday",
                      side_effect=lambda t, p: chamadas.__setitem__("intraday", (t, p))), \
         patch.object(graficos_mod, "obter_historico",
                      side_effect=lambda t, p: chamadas.__setitem__("diario", (t, p))):
        visao_geral_mod._painel_grafico_principal(
            {"tema": "AMBAR", "watchlist": [], "formato_numerico": "BR", "grafico_tipo": "LINHA"}
        )
    return chamadas


def test_16c_painel_ibov_grafico_roteia_1d_pra_obter_historico_intraday():
    chamadas = _rodar_painel_grafico_principal("1D")
    _checar("16c selecionar '1D' na VISAO GERAL chama obter_historico_intraday(IBOV, '1D')",
            chamadas["intraday"] == (config.SIMBOLO_IBOVESPA, "1D"), f"(chamadas={chamadas})")
    _checar("16c selecionar '1D' NUNCA chama obter_historico() (o bug real de producao)",
            chamadas["diario"] is None, f"(chamadas={chamadas})")


def test_16d_painel_ibov_grafico_roteia_1s_pra_obter_historico_intraday():
    chamadas = _rodar_painel_grafico_principal("1S")
    _checar("16d selecionar '1S' na VISAO GERAL chama obter_historico_intraday(IBOV, '1S')",
            chamadas["intraday"] == (config.SIMBOLO_IBOVESPA, "1S"), f"(chamadas={chamadas})")
    _checar("16d selecionar '1S' NUNCA chama obter_historico()", chamadas["diario"] is None, f"(chamadas={chamadas})")


def test_16e_painel_ibov_grafico_roteia_periodo_diario_pro_obter_historico():
    chamadas = _rodar_painel_grafico_principal("6M")
    _checar("16e selecionar '6M' na VISAO GERAL chama obter_historico(IBOV, '6M')",
            chamadas["diario"] == (config.SIMBOLO_IBOVESPA, "6M"), f"(chamadas={chamadas})")
    _checar("16e selecionar '6M' NUNCA chama obter_historico_intraday()",
            chamadas["intraday"] is None, f"(chamadas={chamadas})")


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
    print("TODOS OS TESTES DE TIMEOUT/FALLBACK DE PRICES/MERCADO PASSARAM")


def test_17_status_cotacao_indice_sinaliza_idade_do_fallback():
    """A UI deve identificar valor reaproveitado e nunca renovar sua idade."""
    antigo = "2026-10-14T15:00:00+00:00"
    with patch.object(prices_mod, "datetime") as mock_datetime:  # critério vive em data/prices.py
        mock_datetime.now.return_value = datetime.fromisoformat("2026-10-14T17:30:00+00:00")
        mock_datetime.fromisoformat.side_effect = datetime.fromisoformat
        status = visao_geral_mod._status_cotacao_indice({
            "_fallback_cache": True, "_coletado_em": antigo,
            "_barra_em": "2026-10-13T00:00:00-03:00",
        })
    _checar("17a fallback antigo mostra idade em horas", status == "EM CACHE • 2H 30MIN • BARRA 13/10", f"(status={status})")


def test_18_status_cotacao_indice_nao_marca_coleta_atual_como_cache():
    _checar("18a coleta atual nao recebe aviso de cache",
            visao_geral_mod._status_cotacao_indice({"_fallback_cache": False}) is None)
    _checar("18b fallback legado sem timestamp continua explicito",
            visao_geral_mod._status_cotacao_indice({"_fallback_cache": True}) == "VALOR EM CACHE")


def test_19_status_cotacao_indice_mantem_idade_sem_data_da_barra():
    """Fallbacks legados sem timestamp de candle devem continuar legiveis."""
    antigo = "2026-10-14T15:00:00+00:00"
    with patch.object(prices_mod, "datetime") as mock_datetime:  # critério vive em data/prices.py
        mock_datetime.now.return_value = datetime.fromisoformat("2026-10-14T17:30:00+00:00")
        mock_datetime.fromisoformat.side_effect = datetime.fromisoformat
        status = visao_geral_mod._status_cotacao_indice({
            "_fallback_cache": True, "_coletado_em": antigo,
        })
    _checar("19a fallback sem data de barra preserva idade", status == "EM CACHE • 2H 30MIN", f"(status={status})")


def test_cotacao_indice_ignora_barra_de_fim_de_semana_do_cambio():
    """Caso real (USDBRL=X, 18/10/2026): o Yahoo publica barra de domingo
    com cotação indicativa; a variação comparava domingo x sexta e, na
    segunda, seria segunda x domingo. Barras de sábado/domingo saem."""
    import pandas as pd
    indice = pd.DatetimeIndex(["2026-10-15", "2026-10-16", "2026-10-18"], tz="Europe/London")
    hist = pd.DataFrame({"Close": [5.0800, 5.0966, 5.0645]}, index=indice)

    class _TickerFds:
        def __init__(self, *_a, **_k):
            # formato real do yfinance 1.7: Timestamp ja' no fuso da bolsa
            self.history_metadata = {"regularMarketTime": pd.Timestamp("2026-10-16T23:10:00+01:00").tz_convert("Europe/London")}

        def history(self, *_a, **_k):
            return hist

    with patch.object(prices_mod.yf, "Ticker", _TickerFds):
        r = obter_cotacao_indice("TESTE_FDS_USDBRL", "USDBRL=X")
    assert r["preco"] == 5.0966
    assert abs(r["variacao_pct"] - (5.0966 / 5.0800 - 1) * 100) < 1e-9
    assert r["_barra_em"].startswith("2026-10-16")
    assert r["_negocio_em"].startswith("2026-10-16T23:10")


def test_cotacao_indice_horario_de_negocio_de_outro_dia_e_ignorado():
    import pandas as pd
    indice = pd.DatetimeIndex(["2026-10-15", "2026-10-16"], tz="America/New_York")
    hist = pd.DataFrame({"Close": [100.0, 101.0]}, index=indice)

    class _Ticker:
        def __init__(self, *_a, **_k):
            self.history_metadata = {"regularMarketTime": int(pd.Timestamp("2026-10-17T10:00:00-04:00").timestamp())}

        def history(self, *_a, **_k):
            return hist

    with patch.object(prices_mod.yf, "Ticker", _Ticker):
        r = obter_cotacao_indice("TESTE_NEGOCIO_OUTRO_DIA", "ES=F")
    assert r["_negocio_em"] is None
    assert r["variacao_pct"] == 1.0


def test_obter_cotacao_sucesso_registra_tentativa_no_painel_saude():
    """Achado real (auditoria 2026-10-22): data/prices.py:obter_cotacao
    tinha ZERO chamadas a registrar_tentativa, mesmo sendo usado pela
    pagina do ticker/Radar/Morning Call - ficava invisivel no painel
    SAUDE DOS DADOS mesmo com falhas reais."""
    class _TickerValido:
        def __init__(self, *_a, **_k):
            self.fast_info = {"lastPrice": 35.0, "previousClose": 34.0}

    chamadas = []
    with patch.object(prices_mod.yf, "Ticker", _TickerValido), \
         patch.object(prices_mod, "registrar_tentativa", lambda *a, **k: chamadas.append((a, k))):
        obter_cotacao("TESTE_INSTRUMENTACAO_SUCESSO_20261022")

    assert len(chamadas) == 1
    args, kwargs = chamadas[0]
    assert args[0] == "MERCADO (cotação individual)"
    assert kwargs["execucao_ok"] is True


def test_obter_cotacao_falha_registra_tentativa_com_erro():
    class _TickerQuebrado:
        def __init__(self, *_a, **_k):
            raise RuntimeError("yfinance indisponível (timeout)")

    chamadas = []
    with patch.object(prices_mod.yf, "Ticker", _TickerQuebrado), \
         patch.object(prices_mod, "registrar_tentativa", lambda *a, **k: chamadas.append((a, k))):
        resultado = obter_cotacao("TESTE_INSTRUMENTACAO_FALHA_20261022")

    assert resultado.get("erro")
    assert len(chamadas) == 1
    args, kwargs = chamadas[0]
    assert args[0] == "MERCADO (cotação individual)"
    assert kwargs["execucao_ok"] is False
    assert "timeout" in kwargs["erro"]


def test_tk_info_com_retry_registrar_tentativa_nao_e_chamado_concorrentemente():
    """Regressão (revisão independente da PR de paralelização de
    obter_indicadores em app.py/ui/secoes.py/data/radar.py, 2026-11-27):
    data/coletores_status.py:registrar_tentativa faz um read-modify-write
    NÃO atômico (SELECT da linha existente -> soma em Python -> UPSERT) -
    seguro enquanto obter_indicadores rodava em sequência (nunca 2
    chamadas pro MESMO `nome`="EQUITY (Fundamentos)" ao mesmo tempo), mas
    a paralelização via ThreadPoolExecutor agora chama obter_indicadores
    (logo _tk_info_com_retry, logo este registrar_tentativa) de VÁRIAS
    threads ao mesmo tempo pro MESMO nome - sem lock, 2+ threads liam a
    MESMA linha "existente" e cada UPSERT sobrescrevia o anterior ("lost
    update"), subcontando total_tentativas/total_sucessos/total_tempo_s
    em SAÚDE DOS DADOS pra esse coletor.

    Este teste força N threads reais a chamar _tk_info_com_retry ao mesmo
    tempo (tickers diferentes, mas todos caem no MESMO `nome` de
    instrumentação) e confirma que o lock real de produção
    (data/prices.py:_LOCK_REGISTRAR_TENTATIVA_FUNDAMENTOS) nunca deixa 2
    chamadas de registrar_tentativa rodarem simultaneamente - um
    sleep deliberado dentro do fake de registrar_tentativa abre uma
    janela de corrida grande o bastante pra qualquer lock faltando ser
    pego quase sempre (determinístico o bastante pra CI: sem o lock, as
    8 threads terminam o fetch do .info quase juntas e a fake dorme 50ms
    em cada entrada - a chance de nenhuma delas se sobrepor é
    desprezível)."""
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    n_threads = 8
    contador_ativo = {"valor": 0}
    pico_simultaneo = {"valor": 0}
    lock_contador = threading.Lock()

    def registrar_fake(*_a, **_k):
        with lock_contador:
            contador_ativo["valor"] += 1
            pico_simultaneo["valor"] = max(pico_simultaneo["valor"], contador_ativo["valor"])
        time.sleep(0.05)  # janela de corrida deliberada (ver docstring)
        with lock_contador:
            contador_ativo["valor"] -= 1

    class _TickerInfoValido:
        def __init__(self, *_a, **_k):
            pass

        @property
        def info(self):
            return {"trailingPE": 10.0}

    with patch.object(prices_mod.yf, "Ticker", _TickerInfoValido), \
         patch.object(prices_mod, "registrar_tentativa", registrar_fake):
        with ThreadPoolExecutor(max_workers=n_threads) as executor:
            list(executor.map(prices_mod._tk_info_com_retry, [f"TESTE_CONCORRENCIA_{i}.SA" for i in range(n_threads)]))

    assert pico_simultaneo["valor"] == 1, (
        f"registrar_tentativa foi chamado concorrentemente (pico de {pico_simultaneo['valor']} "
        "threads simultâneas) - o lock de serialização da instrumentação não está protegendo "
        "contra o lost update em data/coletores_status.py:registrar_tentativa"
    )


def test_obter_cotacao_rejeita_preco_nan_ou_infinito():
    class _TickerCotacaoInvalida:
        def __init__(self, *_a, **_k):
            self.fast_info = {"lastPrice": float("nan"), "previousClose": 10.0}

    with patch.object(prices_mod.yf, "Ticker", _TickerCotacaoInvalida):
        resultado = obter_cotacao("TESTE_COTACAO_NAN_20261020")
    assert "preco" not in resultado
    assert resultado.get("erro")


def test_obter_cotacao_rejeita_fechamento_anterior_nao_finito():
    class _TickerFechamentoInvalido:
        def __init__(self, *_a, **_k):
            self.fast_info = {"lastPrice": 10.0, "previousClose": float("inf")}

    with patch.object(prices_mod.yf, "Ticker", _TickerFechamentoInvalido):
        resultado = obter_cotacao("TESTE_FECHAMENTO_INF_20261020")
    assert "preco" not in resultado
    assert resultado.get("erro")


def test_obter_cotacao_normaliza_campos_auxiliares_invalidos():
    class _TickerCamposAuxiliares:
        def __init__(self, *_a, **_k):
            self.fast_info = {
                "lastPrice": 11.0, "previousClose": 10.0,
                "dayHigh": float("nan"), "dayLow": 0,
                "lastVolume": float("inf"), "yearHigh": float("nan"),
                "yearLow": float("inf"),
            }

    with patch.object(prices_mod.yf, "Ticker", _TickerCamposAuxiliares):
        resultado = obter_cotacao("TESTE_AUXILIARES_INVALIDOS_20261020")
    assert resultado["preco"] == 11.0
    assert resultado["variacao_pct"] == 10.0
    assert resultado["maxima_dia"] is None
    assert resultado["minima_dia"] is None
    assert resultado["volume"] is None
    assert resultado["maxima_52s"] is None
    assert resultado["minima_52s"] is None


def test_obter_cotacao_indice_rejeita_close_nan_e_infinito():
    import pandas as pd

    def _rodar(close):
        hist = pd.DataFrame(
            {"Close": [100.0, close]},
            index=pd.DatetimeIndex(["2026-10-19", "2026-10-20"], tz="America/Sao_Paulo"),
        )

        class _Ticker:
            history_metadata = {}
            def __init__(self, *_a, **_k):
                pass
            def history(self, *_a, **_k):
                return hist

        with patch.object(prices_mod.yf, "Ticker", _Ticker):
            return obter_cotacao_indice(f"TESTE_INDICE_INVALIDO_{close}", "TESTE=X")

    for valor in (float("nan"), float("inf"), 0.0, -1.0):
        resultado = _rodar(valor)
        assert "preco" not in resultado
        assert resultado.get("erro")


def test_obter_cotacao_indice_rejeita_fechamento_anterior_nao_finito():
    import pandas as pd
    hist = pd.DataFrame(
        {"Close": [float("nan"), 101.0]},
        index=pd.DatetimeIndex(["2026-10-19", "2026-10-20"], tz="America/Sao_Paulo"),
    )

    class _Ticker:
        history_metadata = {}
        def __init__(self, *_a, **_k):
            pass
        def history(self, *_a, **_k):
            return hist

    with patch.object(prices_mod.yf, "Ticker", _Ticker):
        resultado = obter_cotacao_indice("TESTE_FECHAMENTO_NAN", "TESTE=X")
    assert "preco" not in resultado
    assert resultado.get("erro")


def test_obter_cotacao_preserva_preco_quando_campos_auxiliares_ausentes():
    class _TickerSemCamposAuxiliares:
        def __init__(self, *_a, **_k):
            self.fast_info = {"lastPrice": 11.0, "previousClose": 10.0}

    with patch.object(prices_mod.yf, "Ticker", _TickerSemCamposAuxiliares):
        resultado = obter_cotacao("TESTE_SEM_AUXILIARES_20261020")
    assert resultado["preco"] == 11.0
    assert resultado["variacao_pct"] == 10.0
    assert resultado["maxima_dia"] is None
    assert resultado["minima_dia"] is None
    assert resultado["volume"] is None
    assert resultado["maxima_52s"] is None
    assert resultado["minima_52s"] is None


# ============================================================
# REGRESSAO (auditoria de performance, 2026-10-23): obter_cotacao_indice
# nao tinha @st.cache_data proprio - a ticker tape (app.py, TODA pagina,
# a cada run_every) e paineis de MERCADO/VISAO GERAL/MACRO chamavam essa
# funcao pros MESMOS indices (IBOVESPA/DOLAR/EURO) sem compartilhar
# cache nenhum, batendo no Yahoo repetidamente pro mesmo dado dentro da
# mesma janela de 30s. Este teste prova que 2 chamadas com os mesmos
# argumentos, dentro do TTL, resultam em SO' 1 chamada real a
# yf.Ticker(...).history() - nao so' "o decorator existe no codigo".
# ============================================================

def test_obter_cotacao_indice_e_cacheada_entre_chamadas_com_mesmo_argumento():
    chamadas = {"n": 0}
    hist = pd.DataFrame(
        {"Close": [100.0, 102.0]},
        index=pd.DatetimeIndex(["2026-10-21", "2026-10-22"], tz="America/Sao_Paulo"),
    )

    class _TickerContador:
        history_metadata = {}

        def __init__(self, *_a, **_k):
            pass

        def history(self, *_a, **_k):
            chamadas["n"] += 1
            return hist

    obter_cotacao_indice.clear()
    with patch.object(prices_mod.yf, "Ticker", _TickerContador):
        primeira = obter_cotacao_indice("TESTE_CACHE_INDICE_2X", "TESTE_CACHE=X")
        segunda = obter_cotacao_indice("TESTE_CACHE_INDICE_2X", "TESTE_CACHE=X")
    assert chamadas["n"] == 1, f"esperava 1 chamada real (cache compartilhado), teve {chamadas['n']}"
    assert primeira == segunda
    assert primeira.get("erro") is None


# ============================================================
# INSTRUMENTACAO DE SAUDE DOS DADOS pra data/prices.py:_tk_info_com_retry
# (incidente 2026-10-23: P/L, P/VP e DY em branco simultaneamente em
# toda a watchlist, sem NENHUM jeito de confirmar em producao se foi
# excecao de rede, Yahoo respondendo vazio sem excecao, ou outra causa -
# esse caminho nunca registrava nada em data/saude_dados.py). Testes
# aqui cobrem os 4 desfechos possiveis (sucesso, resposta vazia,
# excecao/timeout, mistura) + a garantia de que um CAMPO individual
# ausente (ex: DY) nunca conta como falha, so' a ausencia TOTAL de
# `.info`. Mockam yf.Ticker e registrar_tentativa - nunca tocam rede ou
# Supabase de verdade.
# ============================================================

def _fake_ticker_class(desfechos: list):
    """Classe de yf.Ticker falsa cuja propriedade .info consome 1 item
    de `desfechos` por instanciacao (1 instancia por tentativa de sessao
    em _tk_info_com_retry) - item Exception -> .info lanca; item dict ->
    .info retorna. Instanciacoes alem da lista configurada (ex: o
    yf.Ticker(symbol) extra que obter_indicadores cria pra
    _dividend_yield_12m) recebem {} e .dividends vazio - nunca usadas
    pelos testes abaixo, so' pra nao quebrar por instanciacao a mais.
    Fila fechada sobre a lista (nao e' estado de classe compartilhado
    entre testes)."""
    fila = list(desfechos)

    class _FakeTicker:
        def __init__(self, *_a, **_k):
            self._desfecho = fila.pop(0) if fila else {}

        @property
        def info(self):
            if isinstance(self._desfecho, BaseException):
                raise self._desfecho
            return self._desfecho

        @property
        def dividends(self):
            return pd.Series(dtype=float)

    return _FakeTicker


def test_tk_info_sucesso_na_primeira_tentativa_registra_execucao_ok():
    FakeTicker = _fake_ticker_class([{"trailingPE": 10.0, "priceToBook": 2.0}])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker), \
         patch.object(prices_mod, "registrar_tentativa") as mock_reg:
        info = prices_mod._tk_info_com_retry("PETR4.SA")
    assert info == {"trailingPE": 10.0, "priceToBook": 2.0}
    assert mock_reg.call_count == 1
    assert mock_reg.call_args.args[0] == "EQUITY (Fundamentos)"
    assert mock_reg.call_args.kwargs.get("execucao_ok") is True
    assert mock_reg.call_args.kwargs.get("categoria") == "Fundamentos"


def test_tk_info_resposta_vazia_sem_excecao_e_distinta_de_erro_de_conexao():
    # as 2 tentativas respondem {} SEM lancar nenhuma excecao - cenario
    # mais provavel do incidente real (bloqueio/rate-limit silencioso).
    FakeTicker = _fake_ticker_class([{}, {}])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker), \
         patch.object(prices_mod, "registrar_tentativa") as mock_reg:
        info = prices_mod._tk_info_com_retry("PETR4.SA")
    assert info == {}
    assert mock_reg.call_count == 1
    kwargs = mock_reg.call_args.kwargs
    assert kwargs.get("execucao_ok") is False
    erro = (kwargs.get("erro") or "").lower()
    assert "vazio" in erro or "sem indicadores" in erro
    # nao deve conter nenhuma palavra-chave de erro de CONEXAO (ver
    # data/saude_dados.py:_TERMOS_INDISPONIBILIDADE) - senao o painel
    # classificaria como FONTE_INDISPONIVEL/erro de rede, escondendo que
    # na verdade foi uma resposta vazia sem excecao nenhuma.
    from data.saude_dados import _TERMOS_INDISPONIBILIDADE
    for termo in _TERMOS_INDISPONIBILIDADE:
        assert termo not in erro, f"mensagem de resposta vazia nao deveria conter {termo!r}: {erro!r}"


def test_tk_info_excecao_nas_2_tentativas_registra_falha_com_detalhe():
    FakeTicker = _fake_ticker_class([TimeoutError("conexao estourou o tempo"), ConnectionError("conexao recusada")])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker), \
         patch.object(prices_mod, "registrar_tentativa") as mock_reg:
        info = prices_mod._tk_info_com_retry("PETR4.SA")
    assert info == {}
    assert mock_reg.call_count == 1
    kwargs = mock_reg.call_args.kwargs
    assert kwargs.get("execucao_ok") is False
    erro = (kwargs.get("erro") or "")
    assert "conexao recusada" in erro  # excecao da ULTIMA tentativa
    assert "excecao" in erro.lower()


def test_tk_info_erro_de_excecao_e_truncado_e_nunca_vaza_dado_bruto_enorme():
    excecao_enorme = Exception("X" * 5000)
    FakeTicker = _fake_ticker_class([excecao_enorme, excecao_enorme])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker), \
         patch.object(prices_mod, "registrar_tentativa") as mock_reg:
        prices_mod._tk_info_com_retry("PETR4.SA")
    erro = mock_reg.call_args.kwargs.get("erro") or ""
    assert len(erro) <= 350  # prefixo da mensagem + str(e)[:300], mesmo padrao de data/macro.py


def test_tk_info_mistura_excecao_e_vazio_prioriza_resposta_vazia():
    # 1a tentativa lanca excecao, 2a responde {} sem excecao - o vazio-
    # sem-excecao e' o sinal mais forte (prova que o servidor respondeu),
    # entao deve vencer a mensagem registrada, nao a excecao da 1a.
    FakeTicker = _fake_ticker_class([TimeoutError("timeout na 1a tentativa"), {}])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker), \
         patch.object(prices_mod, "registrar_tentativa") as mock_reg:
        prices_mod._tk_info_com_retry("PETR4.SA")
    erro = (mock_reg.call_args.kwargs.get("erro") or "").lower()
    assert "vazio" in erro or "sem indicadores" in erro
    assert "timeout na 1a tentativa" not in erro


def test_tk_info_campo_individual_ausente_nunca_conta_como_falha():
    # info NAO vazio (tem regularMarketPrice), mas SEM trailingPE/
    # priceToBook/dividendYield nenhum - exatamente o caso que o pedido
    # de instrumentacao avisou pra nao confundir com falha: um indicador
    # individual ausente (DY, por exemplo) e' decidido em
    # obter_indicadores() a partir do dict, nunca aqui.
    FakeTicker = _fake_ticker_class([{"regularMarketPrice": 33.5}])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker), \
         patch.object(prices_mod, "registrar_tentativa") as mock_reg:
        info = prices_mod._tk_info_com_retry("ITSA4.SA")
    assert info == {"regularMarketPrice": 33.5}
    assert mock_reg.call_count == 1
    assert mock_reg.call_args.kwargs.get("execucao_ok") is True


def test_obter_indicadores_registra_1x_por_cache_miss_e_0x_em_cache_hit():
    # garante que a instrumentacao nao fica mais "tagarela" do que o
    # cache ja permite: 2 chamadas pro MESMO ticker dentro do TTL de 12h
    # devem gerar so' 1 escrita em SAUDE DOS DADOS (a 2a e' cache hit do
    # proprio obter_indicadores, nunca chega a chamar _tk_info_com_retry).
    obter_indicadores.clear()
    FakeTicker = _fake_ticker_class([{"trailingPE": 10.0}])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "registrar_tentativa") as mock_reg:
        primeira = obter_indicadores("TESTE_SAUDE_CACHE_HIT")
        segunda = obter_indicadores("TESTE_SAUDE_CACHE_HIT")
    assert primeira == segunda
    assert mock_reg.call_count == 1, f"esperava 1 escrita (so' no cache miss), teve {mock_reg.call_count}"


def test_obter_indicadores_resultado_identico_com_e_sem_instrumentacao_ativa():
    # a instrumentacao nunca deve alterar os VALORES calculados - mesmo
    # dict de entrada, mesma saida, com registrar_tentativa real
    # (sem Supabase configurado neste teste, vira no-op) ou mockado.
    obter_indicadores.clear()
    FakeTicker = _fake_ticker_class([{}])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker), \
         patch.object(prices_mod, "_calcular_beta", return_value=0.9), \
         patch.object(prices_mod, "registrar_tentativa") as mock_reg:
        com_mock = obter_indicadores("TESTE_SAUDE_RESULTADO_A")

    obter_indicadores.clear()
    FakeTicker2 = _fake_ticker_class([{}])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker2), \
         patch.object(prices_mod, "_calcular_beta", return_value=0.9):
        # registrar_tentativa real (sem mock) - sem secrets de Supabase
        # neste ambiente de teste, obter_cliente() retorna None e a
        # funcao degrada pra False sem nenhuma chamada de rede/banco.
        sem_mock = obter_indicadores("TESTE_SAUDE_RESULTADO_B")

    for campo in ("valor_mercado", "pl", "pvp", "dividend_yield", "beta", "roe",
                  "margem_liquida", "margem_operacional", "margem_ebitda",
                  "divida_liquida", "divida_liquida_ebitda"):
        assert com_mock[campo] == sem_mock[campo], f"campo {campo} divergiu com instrumentacao mockada vs real"
    assert mock_reg.called  # confirma que a instrumentacao de fato rodou no primeiro caso


def test_obter_indicadores_fallback_para_ultimo_valor_valido_continua_intacto():
    # regressao direta: a instrumentacao vive dentro de _tk_info_com_retry,
    # ANTES do fallback de _ultimo_indicadores_valido em obter_indicadores -
    # este teste confirma que o mecanismo de fallback (ja' testado em
    # test_12 acima) continua funcionando sem alteracao depois da mudanca.
    ticker = "TESTE_SAUDE_FALLBACK_INTACTO"
    anterior = {
        "valor_mercado": 500.0, "pl": 8.0, "pvp": 1.5, "dividend_yield": 4.0, "beta": 1.1,
        "roe": 12.0, "margem_liquida": 10.0, "margem_operacional": 9.0, "margem_ebitda": 15.0,
        "divida_liquida": 20.0, "divida_liquida_ebitda": 1.0,
    }
    prices_mod._ultimo_indicadores_valido()[ticker] = anterior
    obter_indicadores.clear()
    FakeTicker = _fake_ticker_class([{}, {}])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "registrar_tentativa") as mock_reg:
        resultado = obter_indicadores(ticker)
    assert resultado["pl"] == 8.0 and resultado["roe"] == 12.0
    # a falha (info vazio) FOI registrada em SAUDE DOS DADOS mesmo o
    # usuario tendo recebido um valor util via fallback - a UI nunca
    # mente, mas o painel de saude tambem nunca finge que a coleta DE
    # AGORA funcionou so' porque havia um valor antigo bom.
    assert mock_reg.call_count == 1
    assert mock_reg.call_args.kwargs.get("execucao_ok") is False


# ============================================================
# obter_perfil_institucional (missao noturna 2026-11-12/13, frente
# PERFIL DE EMPRESA): descricao institucional via yfinance, reaproveita
# _tk_info_com_retry (mesma resiliencia/retry de obter_indicadores,
# zero chamada de rede nova) - usado por data/empresa_perfil.py.
# ============================================================

def test_perfil_institucional_sem_info_retorna_indisponivel_sem_inventar():
    obter_perfil_institucional.clear()
    with patch.object(prices_mod, "_tk_info_com_retry", return_value={}):
        resultado = obter_perfil_institucional("TESTE_PERFIL_SEM_INFO")
    assert resultado["disponivel"] is False
    assert all(resultado[campo] is None for campo in
               ("resumo_negocio", "setor", "industria", "pais", "website", "funcionarios"))


def test_perfil_institucional_com_info_real_extrai_campos_corretos():
    obter_perfil_institucional.clear()
    info_fake = {
        "longBusinessSummary": "A Empresa Teste atua na producao e distribuicao de commodities.",
        "sector": "Basic Materials", "industry": "Agricultural Inputs",
        "country": "Brazil", "website": "https://exemplo.com", "fullTimeEmployees": 12345,
    }
    with patch.object(prices_mod, "_tk_info_com_retry", return_value=info_fake):
        resultado = obter_perfil_institucional("TESTE_PERFIL_COM_INFO")
    assert resultado["disponivel"] is True
    assert resultado["resumo_negocio"] == info_fake["longBusinessSummary"]
    assert resultado["setor"] == "Basic Materials"
    assert resultado["industria"] == "Agricultural Inputs"
    assert resultado["pais"] == "Brazil"
    assert resultado["website"] == "https://exemplo.com"
    assert resultado["funcionarios"] == 12345
    assert resultado["fonte"] is not None
    assert datetime.fromisoformat(resultado["consultado_em"]) is not None


def test_perfil_institucional_campo_individual_ausente_vira_none_nao_quebra():
    obter_perfil_institucional.clear()
    # info respondeu (nao vazio) mas sem alguns campos - ticker real sem
    # website cadastrado, por exemplo. disponivel continua True (o
    # tk.info em si funcionou), so' os campos individuais faltantes
    # viram None (nunca inventados).
    with patch.object(prices_mod, "_tk_info_com_retry", return_value={"sector": "Energy"}):
        resultado = obter_perfil_institucional("TESTE_PERFIL_PARCIAL")
    assert resultado["disponivel"] is True
    assert resultado["setor"] == "Energy"
    assert resultado["resumo_negocio"] is None
    assert resultado["website"] is None
    assert resultado["funcionarios"] is None


# ============================================================
# TIMEOUT EXPLICITO PRA PROPRIEDADES DO YFINANCE (2026-11-18) - pendencia
# registrada em docs/continuidade-pregao-20261118-missao-master.md:
# "VALUATION > Parecer" (radar.valuation_radar -> linha_valuation ->
# obter_cotacao/obter_indicadores) bate em fast_info/.info/.dividends,
# que nao aceitam parametro timeout= nativo (ja documentado no topo do
# arquivo) - sem um cap EXPLICITO, uma rede degradada pode travar o
# render pelo tempo interno (nao configuravel) da lib. Testes aqui
# cobrem _com_timeout_propriedade isolada (unidade) + a integracao com
# obter_cotacao/_tk_info_com_retry/_dividend_yield_12m (nunca espera o
# timeout REAL de 15s - sempre com patch.object em
# prices_mod._TIMEOUT_PROPRIEDADE_YF por um valor pequeno, pra manter a
# suite rapida). NAO valida latencia real de yfinance em producao (isso
# exigiria rede real/usuario final de verdade, fora do alcance deste
# sandbox) - so' confirma que o MECANISMO de corte funciona e que o
# motivo devolvido e' literal, nunca generico.
# ============================================================

def test_timeout_propriedade_devolve_resultado_quando_rapido():
    resultado = prices_mod._com_timeout_propriedade(lambda: 42, "teste-rapido", timeout_segundos=1)
    assert resultado == 42


def test_timeout_propriedade_repassa_excecao_da_chamada_sem_esconder():
    def _explode():
        raise ConnectionError("recusada pelo host")

    try:
        prices_mod._com_timeout_propriedade(_explode, "teste-excecao", timeout_segundos=1)
        assert False, "deveria ter propagado a excecao"
    except ConnectionError as e:
        assert "recusada pelo host" in str(e)


def test_timeout_propriedade_estoura_e_motivo_e_literal_nao_generico():
    import time

    def _trava():
        time.sleep(2)
        return "nunca deveria chegar aqui dentro do timeout"

    try:
        prices_mod._com_timeout_propriedade(_trava, "yfinance (fast_info)", timeout_segundos=0.05)
        assert False, "deveria ter estourado o timeout"
    except TimeoutError as e:
        motivo = str(e)
        # motivo LITERAL: identifica a fonte (yfinance/fast_info) e o
        # tempo exato aplicado - nunca um texto vago como "erro" ou "falha".
        assert "yfinance (fast_info)" in motivo
        assert "0.05" in motivo
        assert "timeout" in motivo.lower()


def test_timeout_propriedade_usa_default_do_modulo_quando_nao_especificado():
    # timeout_segundos=None (default de obter_cotacao/_tk_info_com_retry)
    # deve ler _TIMEOUT_PROPRIEDADE_YF NA HORA DA CHAMADA (nao um valor
    # capturado como default do parametro em tempo de definicao) - e' o
    # que permite este teste (e os de integracao abaixo) sobrescrever
    # via patch.object sem reiniciar o processo.
    with patch.object(prices_mod, "_TIMEOUT_PROPRIEDADE_YF", 0.05):
        import time

        try:
            prices_mod._com_timeout_propriedade(lambda: time.sleep(2), "teste-default")
            assert False, "deveria ter estourado com o default sobrescrito"
        except TimeoutError as e:
            assert "0.05" in str(e)


def test_obter_cotacao_trava_na_rede_cai_em_timeout_honesto_nao_pendura_o_render():
    """Simula fast_info que nunca retorna (rede degradada, cenario real
    da pendencia) - com _TIMEOUT_PROPRIEDADE_YF baixo, obter_cotacao
    DEVE devolver erro honesto (motivo literal) rapido, nunca travar
    nem inventar preco."""
    import time

    class _TickerFastInfoTrava:
        def __init__(self, *_a, **_k):
            pass

        @property
        def fast_info(self):
            time.sleep(2)
            return {"lastPrice": 99.0, "previousClose": 98.0}

    obter_cotacao.clear()
    with patch.object(prices_mod, "_TIMEOUT_PROPRIEDADE_YF", 0.05), \
         patch.object(prices_mod.yf, "Ticker", _TickerFastInfoTrava):
        inicio = time.monotonic()
        resultado = obter_cotacao("TESTE_FASTINFO_TRAVA")
        duracao = time.monotonic() - inicio
    assert duracao < 1.5, f"obter_cotacao deveria ter desistido perto de 0.05s, levou {duracao:.2f}s"
    assert "preco" not in resultado
    erro = (resultado.get("erro") or "")
    assert "fast_info" in erro
    assert "0.05" in erro


def test_tk_info_com_retry_timeout_na_propriedade_info_registra_motivo_literal():
    """.info travando (nao so' lancando excecao de imediato) tambem cai
    no mesmo caminho honesto de _tk_info_com_retry - motivo registrado
    em SAUDE DOS DADOS precisa citar o timeout aplicado, nunca um texto
    generico de 'falha' sem explicar o porque."""
    import time

    class _TickerInfoTrava:
        def __init__(self, *_a, **_k):
            pass

        @property
        def info(self):
            time.sleep(2)
            return {"trailingPE": 10.0}

    with patch.object(prices_mod, "_TIMEOUT_PROPRIEDADE_YF", 0.05), \
         patch.object(prices_mod.yf, "Ticker", _TickerInfoTrava), \
         patch.object(prices_mod, "registrar_tentativa") as mock_reg:
        info = prices_mod._tk_info_com_retry("TESTE_INFO_TRAVA.SA")
    assert info == {}
    kwargs = mock_reg.call_args.kwargs
    assert kwargs.get("execucao_ok") is False
    erro = kwargs.get("erro") or ""
    assert "tk.info" in erro
    assert "0.05" in erro
    # "timeout" precisa aparecer pra data/saude_dados.py:_TERMOS_INDISPONIBILIDADE
    # classificar corretamente como fonte indisponivel (nao erro generico)
    assert "timeout" in erro.lower()


def test_dividend_yield_12m_trava_retorna_none_sem_quebrar_obter_indicadores():
    import time

    class _TickerDividendsTrava:
        @property
        def dividends(self):
            time.sleep(2)
            return pd.Series([1.0], index=pd.DatetimeIndex(["2026-01-01"]))

    with patch.object(prices_mod, "_TIMEOUT_PROPRIEDADE_YF", 0.05):
        resultado = prices_mod._dividend_yield_12m(_TickerDividendsTrava(), 10.0)
    assert resultado is None  # _dividend_yield_12m sempre engole excecao -> None (ja existente)


def test_obter_cotacao_fast_info_sucesso_normal_continua_intacto_com_o_wrapper():
    """Garante que envolver fast_info em _com_timeout_propriedade nao
    mudou nenhum campo do caminho de SUCESSO (regressao do comportamento
    pre-existente, nao so' do caminho de timeout)."""
    obter_cotacao.clear()

    class _TickerFastInfoOk:
        def __init__(self, *_a, **_k):
            pass

        @property
        def fast_info(self):
            return {
                "lastPrice": 50.0, "previousClose": 48.0, "dayHigh": 51.0,
                "dayLow": 47.5, "lastVolume": 1000, "yearHigh": 60.0, "yearLow": 40.0,
            }

    with patch.object(prices_mod.yf, "Ticker", _TickerFastInfoOk):
        resultado = obter_cotacao("TESTE_FASTINFO_OK")
    assert resultado["erro"] is None
    assert resultado["preco"] == 50.0
    assert resultado["fechamento_anterior"] == 48.0
    assert resultado["maxima_dia"] == 51.0
    assert resultado["minima_dia"] == 47.5
    assert resultado["volume"] == 1000
    assert resultado["maxima_52s"] == 60.0
    assert resultado["minima_52s"] == 40.0


def test_linha_valuation_cacheada_entre_chamadas_com_mesmo_ticker():
    """radar.valuation_radar/linha_valuation ja' tinha @st.cache_data
    (ttl=90s) antes desta missao - este teste so' confirma (regressao)
    que o cache continua funcionando com o wrapper de timeout adicionado
    em obter_cotacao/obter_indicadores por baixo."""
    import data.radar as radar_mod

    chamadas = {"cotacao": 0, "indicadores": 0}

    def _cotacao_fake(ticker):
        chamadas["cotacao"] += 1
        return {"preco": 10.0, "erro": None}

    def _indicadores_fake(ticker):
        chamadas["indicadores"] += 1
        return {}

    radar_mod.linha_valuation.clear()
    with patch.object(radar_mod, "obter_cotacao", side_effect=_cotacao_fake), \
         patch.object(radar_mod, "obter_indicadores", side_effect=_indicadores_fake):
        primeira = radar_mod.linha_valuation("TESTE_CACHE_VALUATION")
        segunda = radar_mod.linha_valuation("TESTE_CACHE_VALUATION")
    assert primeira == segunda
    assert chamadas["cotacao"] == 1, f"esperava 1 chamada real (cache de linha_valuation), teve {chamadas['cotacao']}"
    assert chamadas["indicadores"] == 1, f"esperava 1 chamada real (cache de linha_valuation), teve {chamadas['indicadores']}"


# ============================================================
# divida_liquida_ebitda com EBITDA <= 0 (achado da auditoria
# 2026-11-23, missao master Fase 3/Valuation): dividir divida_liquida
# por um EBITDA negativo produz uma razao negativa que PARECE "divida
# baixa/negativa" (sinal bom) quando o problema real e' a empresa ter
# EBITDA negativo (sinal muito mais grave) - leitura invertida e
# perigosa. Mesmo guard que ja existia em data/radar.py:_ev_ebitda
# (EBITDA <= 0 -> None) agora tambem em divida_liquida_ebitda.
# ============================================================

def test_divida_liquida_ebitda_com_ebitda_negativo_nao_calcula_razao():
    obter_indicadores.clear()
    info_fake = {"totalDebt": 500.0, "totalCash": 100.0, "ebitda": -50.0}
    with patch.object(prices_mod, "_tk_info_com_retry", return_value=info_fake), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "_dividend_yield_12m", return_value=None):
        resultado = obter_indicadores("TESTE_DL_EBITDA_NEGATIVO")
    assert resultado["divida_liquida"] == 400.0, f"(resultado={resultado})"
    assert resultado["ebitda"] == -50.0
    assert resultado["divida_liquida_ebitda"] is None, (
        "EBITDA negativo nunca pode gerar uma razao divida/EBITDA numerica - "
        f"o numero seria negativo e pareceria 'divida baixa' (resultado={resultado})"
    )


def test_divida_liquida_ebitda_com_ebitda_zero_nao_calcula_razao():
    obter_indicadores.clear()
    info_fake = {"totalDebt": 500.0, "totalCash": 100.0, "ebitda": 0.0}
    with patch.object(prices_mod, "_tk_info_com_retry", return_value=info_fake), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "_dividend_yield_12m", return_value=None):
        resultado = obter_indicadores("TESTE_DL_EBITDA_ZERO")
    assert resultado["divida_liquida_ebitda"] is None, f"(resultado={resultado})"


def test_divida_liquida_ebitda_com_ebitda_positivo_continua_calculando():
    """Contraste com os 2 testes acima: EBITDA positivo precisa continuar
    calculando a razao normalmente (nunca regredir o caminho feliz)."""
    obter_indicadores.clear()
    info_fake = {"totalDebt": 500.0, "totalCash": 100.0, "ebitda": 200.0}
    with patch.object(prices_mod, "_tk_info_com_retry", return_value=info_fake), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "_dividend_yield_12m", return_value=None):
        resultado = obter_indicadores("TESTE_DL_EBITDA_POSITIVO")
    assert resultado["divida_liquida"] == 400.0, f"(resultado={resultado})"
    assert resultado["divida_liquida_ebitda"] == 2.0, f"(resultado={resultado})"


# ============================================================
# receita_yoy_pct / lucro_yoy_pct (2026-11-30, item 2 do backlog de
# lacunas da Visão 360 - docs/lacunas-visao-360-20261126.md): expõe
# revenueGrowth/earningsGrowth do MESMO tk.info já buscado, zero
# requisição nova. Validado contra rede real (não mock) em
# PETR4/VALE3/WEGE3/BBSE3/MELI34 (BDR)/CASH3/AAPL antes de confiar -
# achado real: BBSE3 trouxe earningsGrowth=-0.0 (variação essencialmente
# nula, não ausência de dado) e CASH3 trouxe earningsGrowth=7.077
# (707,7%, efeito real de base de lucro muito pequena no período
# anterior) - os testes abaixo fixam esses 2 comportamentos.
# ============================================================

def test_receita_lucro_yoy_pct_convertidos_de_fracao_para_pontos_percentuais():
    obter_indicadores.clear()
    info_fake = {"revenueGrowth": 0.324, "earningsGrowth": 0.215}
    with patch.object(prices_mod, "_tk_info_com_retry", return_value=info_fake), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "_dividend_yield_12m", return_value=None):
        resultado = obter_indicadores("TESTE_CRESCIMENTO_OK")
    assert resultado["receita_yoy_pct"] == pytest.approx(32.4), f"(resultado={resultado})"
    assert resultado["lucro_yoy_pct"] == pytest.approx(21.5), f"(resultado={resultado})"


def test_lucro_yoy_pct_preserva_variacao_essencialmente_nula_negativa():
    """Achado real com rede real (BBSE3, 2026-11-30): earningsGrowth
    pode vir -0.0 - um ponto de dado real ("lucro praticamente estável"),
    não ausência. Diferente de roe/margem_liquida/margem_ebitda
    (_pct_ou_none), receita_yoy_pct/lucro_yoy_pct NUNCA tratam 0.0 como
    ausência - só None vira None."""
    obter_indicadores.clear()
    info_fake = {"revenueGrowth": -0.014, "earningsGrowth": -0.0}
    with patch.object(prices_mod, "_tk_info_com_retry", return_value=info_fake), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "_dividend_yield_12m", return_value=None):
        resultado = obter_indicadores("TESTE_CRESCIMENTO_QUASE_ZERO")
    assert resultado["receita_yoy_pct"] == pytest.approx(-1.4), f"(resultado={resultado})"
    assert resultado["lucro_yoy_pct"] is not None, (
        "earningsGrowth=-0.0 e' dado real (variacao essencialmente nula), nao pode "
        f"virar None como se a fonte nao tivesse reportado nada (resultado={resultado})"
    )
    assert resultado["lucro_yoy_pct"] == pytest.approx(0.0)


def test_receita_lucro_yoy_pct_ausentes_viram_none():
    obter_indicadores.clear()
    info_fake = {"trailingPE": 10.0}  # sem revenueGrowth/earningsGrowth
    with patch.object(prices_mod, "_tk_info_com_retry", return_value=info_fake), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "_dividend_yield_12m", return_value=None):
        resultado = obter_indicadores("TESTE_CRESCIMENTO_AUSENTE")
    assert resultado["receita_yoy_pct"] is None, f"(resultado={resultado})"
    assert resultado["lucro_yoy_pct"] is None, f"(resultado={resultado})"


def test_lucro_yoy_pct_preserva_variacao_extrema_de_base_pequena():
    """Achado real com rede real (CASH3, 2026-11-30): earningsGrowth=
    7.077 (707,7%) nao e' erro - e' o efeito de uma base de lucro muito
    pequena no periodo anterior. Nao filtrado/capado sem criterio."""
    obter_indicadores.clear()
    info_fake = {"earningsGrowth": 7.077}
    with patch.object(prices_mod, "_tk_info_com_retry", return_value=info_fake), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "_dividend_yield_12m", return_value=None):
        resultado = obter_indicadores("TESTE_CRESCIMENTO_EXTREMO")
    assert resultado["lucro_yoy_pct"] == pytest.approx(707.7), f"(resultado={resultado})"


# ============================================================
# RETRY EM obter_cotacao (fast_info) - achado #2 da auditoria 2026-12-01
# (docs/auditoria-mercado-macro-setores-radar-20261201.md): obter_cotacao
# nunca tinha o mesmo retry via curl_cffi/impersonate="chrome" ja
# aplicado em _baixar_lote (data/mercado.py) e _tk_info_com_retry (acima
# neste arquivo). Testes abaixo cobrem exatamente os mesmos desfechos ja
# testados pros 2 irmaos: 1a tentativa bloqueada/vazia -> 2a tentativa
# OK, e as 2 tentativas falhando -> propaga a excecao (obter_cotacao
# continua tratando e registrando o erro exatamente como antes - ver
# testes de contrato no final desta secao).
# ============================================================

def _fake_fast_info_ticker_class(desfechos: list, chamadas: list | None = None):
    """yf.Ticker falso cuja propriedade fast_info consome 1 item de
    `desfechos` por instanciacao (1 instancia por tentativa de sessao em
    _fast_info_com_retry) - item Exception -> fast_info lanca; item dict
    -> fast_info retorna (mesmo padrao de _fake_ticker_class acima, so'
    que pra fast_info em vez de .info). Se `chamadas` for passado,
    registra o kwarg `session` recebido em cada instanciacao - usado pra
    confirmar que a 1a tentativa usa a sessao curl_cffi/impersonate=
    "chrome" e a 2a usa a sessao padrao (session=None)."""
    fila = list(desfechos)

    class _FakeTicker:
        def __init__(self, *_a, **kwargs):
            if chamadas is not None:
                chamadas.append(kwargs.get("session"))
            self._desfecho = fila.pop(0) if fila else {}

        @property
        def fast_info(self):
            if isinstance(self._desfecho, BaseException):
                raise self._desfecho
            return self._desfecho

    return _FakeTicker


def test_fast_info_com_retry_sucesso_na_primeira_tentativa():
    FakeTicker = _fake_fast_info_ticker_class([{"lastPrice": 35.0, "previousClose": 34.0}])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker):
        fi = prices_mod._fast_info_com_retry("PETR4.SA")
    assert fi["lastPrice"] == 35.0
    assert fi["previousClose"] == 34.0


def test_fast_info_com_retry_primeira_tentativa_vazia_sem_excecao_cai_pra_segunda():
    # 1a tentativa responde sem excecao mas sem lastPrice (sinal mais
    # provavel de bloqueio/rate-limit silencioso, mesmo criterio de
    # _tk_info_com_retry - "if info:") - a 2a tentativa (sessao padrao)
    # deve ser usada e o resultado dela deve prevalecer.
    FakeTicker = _fake_fast_info_ticker_class([{}, {"lastPrice": 22.5, "previousClose": 21.0}])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker):
        fi = prices_mod._fast_info_com_retry("VALE3.SA")
    assert fi["lastPrice"] == 22.5
    assert fi["previousClose"] == 21.0


def test_fast_info_com_retry_primeira_tentativa_bloqueada_por_excecao_cai_pra_segunda():
    FakeTicker = _fake_fast_info_ticker_class(
        [ConnectionError("429 Too Many Requests"), {"lastPrice": 10.0, "previousClose": 9.5}]
    )
    with patch.object(prices_mod.yf, "Ticker", FakeTicker):
        fi = prices_mod._fast_info_com_retry("ITUB4.SA")
    assert fi["lastPrice"] == 10.0
    assert fi["previousClose"] == 9.5


def test_fast_info_com_retry_2_tentativas_falhando_propaga_ultima_excecao():
    FakeTicker = _fake_fast_info_ticker_class(
        [TimeoutError("timeout na 1a tentativa"), ConnectionError("conexao recusada na 2a")]
    )
    with patch.object(prices_mod.yf, "Ticker", FakeTicker):
        with pytest.raises(ConnectionError, match="conexao recusada na 2a"):
            prices_mod._fast_info_com_retry("BPAC11.SA")


def test_fast_info_com_retry_2_tentativas_vazias_sem_excecao_retorna_vazio():
    FakeTicker = _fake_fast_info_ticker_class([{}, {}])
    with patch.object(prices_mod.yf, "Ticker", FakeTicker):
        fi = prices_mod._fast_info_com_retry("WEGE3.SA")
    assert fi == {}


def test_fast_info_com_retry_usa_chrome_impersonate_na_1a_e_default_na_2a():
    chamadas = []
    FakeTicker = _fake_fast_info_ticker_class(
        [{}, {"lastPrice": 1.0, "previousClose": 1.0}], chamadas=chamadas
    )
    with patch.object(prices_mod.yf, "Ticker", FakeTicker):
        prices_mod._fast_info_com_retry("TAEE11.SA")
    assert len(chamadas) == 2
    primeira_sessao, segunda_sessao = chamadas
    assert primeira_sessao is not None
    assert getattr(primeira_sessao, "impersonate", None) == "chrome"
    assert segunda_sessao is None


def test_obter_cotacao_usa_fast_info_com_retry_e_mantem_contrato_de_retorno():
    """Regressao de contrato (CLAUDE.md regra 5/6): obter_cotacao passou
    a chamar _fast_info_com_retry, mas o formato de retorno pros
    consumidores (data/radar_quedas.py, data/radar.py,
    ui/visao_360_tab.py) tem que continuar EXATAMENTE igual - mesmas
    chaves, mesmos valores calculados a partir de lastPrice/
    previousClose."""
    obter_cotacao.clear()
    with patch.object(prices_mod, "_fast_info_com_retry",
                       return_value={"lastPrice": 50.0, "previousClose": 40.0,
                                     "dayHigh": 51.0, "dayLow": 49.0,
                                     "lastVolume": 1000.0, "yearHigh": 60.0, "yearLow": 30.0}):
        resultado = obter_cotacao("TESTE_CONTRATO_FAST_INFO_RETRY")
    assert set(resultado.keys()) == {
        "ticker", "preco", "fechamento_anterior", "cotacao_em", "tipo_cotacao",
        "variacao", "variacao_pct", "maxima_dia", "minima_dia", "volume",
        "maxima_52s", "minima_52s", "erro",
    }
    assert resultado["erro"] is None
    assert resultado["preco"] == 50.0
    assert resultado["fechamento_anterior"] == 40.0
    assert resultado["variacao"] == 10.0
    assert resultado["variacao_pct"] == 25.0


def test_obter_cotacao_quando_fast_info_com_retry_propaga_excecao_retorna_erro_honesto():
    """Mesmo quando as 2 tentativas do retry falham (simulado aqui
    direto na excecao propagada por _fast_info_com_retry), obter_cotacao
    continua devolvendo o erro honesto de sempre - nunca inventa preco,
    nunca propaga a excecao pra quem chamou."""
    obter_cotacao.clear()
    with patch.object(prices_mod, "_fast_info_com_retry",
                       side_effect=ConnectionError("bloqueio Yahoo nas 2 tentativas")):
        resultado = obter_cotacao("TESTE_RETRY_PROPAGA_ERRO")
    assert "preco" not in resultado
    assert "bloqueio Yahoo nas 2 tentativas" in resultado["erro"]


# ============================================================
# Indicadores "trivial" (2026-12-04, Fase 3 da missão "indicadores
# fundamentalistas" - docs/auditoria-indicadores-fundamentalistas-
# 20261203.md): roa/margem_bruta/divida_bruta/liquidez_corrente/p_fcf,
# todos já lidos do MESMO tk.info de obter_indicadores, zero requisição
# nova. Validado com rede real (não mock) contra PETR4/WEGE3/ITUB4 antes
# de escrever estes testes mockados - confirmado: margem_bruta e'
# None pra ITUB4 (guard _setor_financeiro); liquidez_corrente/p_fcf vem
# None pra ITUB4 por ausência natural do campo no tk.info (sem guard
# explícito, bancos não reportam currentRatio/freeCashflow do mesmo
# jeito que não-financeiras).
# ============================================================

def test_setor_financeiro_identifica_bancos_e_seguradoras_mesmo_guard_do_reviewer():
    from data.earnings.reviewer import SETORES_PLANO_CONTAS_INCOMPATIVEL
    assert prices_mod._setor_financeiro("ITUB4") is True
    assert prices_mod._setor_financeiro("itub4") is True  # case-insensitive
    assert prices_mod._setor_financeiro("PETR4") is False
    assert prices_mod._setor_financeiro("WEGE3") is False
    # garante que o guard usado aqui e' LITERALMENTE o mesmo conjunto do
    # reviewer (nunca um guard paralelo com lista propria divergente).
    assert config.IBOVESPA_SETORES.get("ITUB4") in SETORES_PLANO_CONTAS_INCOMPATIVEL


def test_p_fcf_calcula_razao_valor_mercado_sobre_fcf():
    assert prices_mod._p_fcf(1000.0, 200.0) == pytest.approx(5.0)


def test_p_fcf_none_quando_fcf_zero_ou_negativo():
    """Mesmo motivo de divida_liquida_ebitda/_ev_ebitda: FCF <= 0 faria o
    múltiplo parecer "barato" justamente no caso mais grave (empresa
    queimando caixa) - nunca calculado por aproximação."""
    assert prices_mod._p_fcf(1000.0, 0.0) is None
    assert prices_mod._p_fcf(1000.0, -50.0) is None


def test_p_fcf_none_quando_falta_qualquer_entrada():
    assert prices_mod._p_fcf(None, 200.0) is None
    assert prices_mod._p_fcf(1000.0, None) is None


def test_obter_indicadores_expoe_roa_margem_bruta_divida_bruta_liquidez_corrente_p_fcf():
    obter_indicadores.clear()
    info_fake = {
        "returnOnAssets": 0.11068, "grossMargins": 0.52088,
        "totalDebt": 362505011200.0, "totalCash": 100.0,
        "currentRatio": 0.898, "marketCap": 500_000_000_000.0,
        "freeCashflow": 115_579_871_232.0,
    }
    with patch.object(prices_mod, "_tk_info_com_retry", return_value=info_fake), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "_dividend_yield_12m", return_value=None):
        resultado = obter_indicadores("PETR4")
    assert resultado["roa"] == pytest.approx(11.068)
    assert resultado["margem_bruta"] == pytest.approx(52.088)
    assert resultado["divida_bruta"] == 362505011200.0
    assert resultado["liquidez_corrente"] == 0.898
    assert resultado["p_fcf"] == pytest.approx(500_000_000_000.0 / 115_579_871_232.0)


def test_obter_indicadores_margem_bruta_none_para_banco_mesmo_guard_do_reviewer():
    """Achado crítico #1 da auditoria: bancos/seguradoras usam plano de
    contas (COSIF) sem conceito de COGS/margem bruta - ITUB4 confirmado
    com rede real trazendo grossMargins=0.0 no tk.info. O guard explícito
    _setor_financeiro() tem que anular o campo mesmo que a fonte, por
    coincidência, reporte um número."""
    obter_indicadores.clear()
    info_fake = {"grossMargins": 0.0}
    with patch.object(prices_mod, "_tk_info_com_retry", return_value=info_fake), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "_dividend_yield_12m", return_value=None):
        resultado = obter_indicadores("ITUB4")
    assert resultado["margem_bruta"] is None


def test_obter_indicadores_roa_divida_bruta_nao_bloqueados_para_banco():
    """ROA e dívida bruta NÃO entram no guard de setor financeiro -
    conceitos universais (ativo total, dívida bruta) existem pra
    qualquer setor, inclusive bancos (confirmado com rede real: ITUB4
    trouxe returnOnAssets e totalDebt normalmente)."""
    obter_indicadores.clear()
    info_fake = {"returnOnAssets": 0.01545, "totalDebt": 1172952973312.0, "totalCash": 0.0}
    with patch.object(prices_mod, "_tk_info_com_retry", return_value=info_fake), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "_dividend_yield_12m", return_value=None):
        resultado = obter_indicadores("ITUB4")
    assert resultado["roa"] == pytest.approx(1.545)
    assert resultado["divida_bruta"] == 1172952973312.0


def test_obter_indicadores_novos_campos_ausentes_viram_none():
    obter_indicadores.clear()
    info_fake = {"trailingPE": 10.0}
    with patch.object(prices_mod, "_tk_info_com_retry", return_value=info_fake), \
         patch.object(prices_mod, "_calcular_beta", return_value=None), \
         patch.object(prices_mod, "_dividend_yield_12m", return_value=None):
        resultado = obter_indicadores("TESTE_NOVOS_CAMPOS_AUSENTES")
    assert resultado["roa"] is None
    assert resultado["margem_bruta"] is None
    assert resultado["divida_bruta"] is None
    assert resultado["liquidez_corrente"] is None
    assert resultado["p_fcf"] is None


# ============================================================
# obter_fundamentos_avancados (2026-12-04, "médio esforço" - EV/EBIT,
# cobertura de juros, giro de ativos, FCO puro, CAGR de receita de 3
# anos). Via tk.income_stmt/balance_sheet/cashflow (ANUAL), NUNCA usados
# antes desta missão. Validado com rede real contra PETR4/WEGE3/ITUB4:
# 4 colunas anuais utilizáveis (a mais antiga sempre vem sem receita
# total); EV/EBIT e cobertura de juros None pra ITUB4 (guard), giro de
# ativos e FCO normais pra ITUB4 (sem guard - receita/ativos/caixa
# operacional existem pra qualquer setor).
#
# ACHADO ALTO da auditoria de 2026-12-10
# (docs/auditoria-visao360-ui-design-refresh-20261210.md item 1), FIX
# EM 2026-12-10: os mocks abaixo usavam "Total Revenue" - o MESMO nome
# de linha que o código buscava, então os testes validavam que o
# CÓDIGO calculava certo a partir de uma premissa (nome da linha) que
# nunca foi comparada contra a resposta REAL do yfinance. Confirmado
# com rede real agora (8 tickers: PETR4, WEGE3, ITUB4, VALE3, AAPL,
# BPAC11, MSFT, AAPL34 - BDR): "Total Revenue" NÃO EXISTE em nenhum
# deles, "Operating Revenue" existe em TODOS. Os mocks abaixo passaram
# a usar "Operating Revenue" (nome real hoje) - ver também o teste de
# regressão test_obter_fundamentos_avancados_fallback_nome_antigo_total_
# revenue, que mocka "Total Revenue" de propósito pra garantir que o
# fallback continua funcionando se o yfinance reverter o nome ou algum
# ticker específico ainda usar o nome antigo.
# ============================================================

def _dfs_fundamentos_anuais_fake(com_ebit=True, nome_receita="Operating Revenue"):
    colunas = [pd.Timestamp("2025-12-31"), pd.Timestamp("2024-12-31"),
               pd.Timestamp("2023-12-31"), pd.Timestamp("2022-12-31"),
               pd.Timestamp("2021-12-31")]
    linhas_income = {
        nome_receita: [100.0, 90.0, 85.0, 70.0, np.nan],
    }
    if com_ebit:
        linhas_income["EBIT"] = [20.0, 18.0, 16.0, 14.0, np.nan]
        linhas_income["Interest Expense"] = [5.0, 4.0, 3.0, 2.0, np.nan]
    income_stmt = pd.DataFrame(linhas_income, index=colunas).T
    balance_sheet = pd.DataFrame({"Total Assets": [1000.0, 900.0, 850.0, 800.0, np.nan]}, index=colunas).T
    cashflow = pd.DataFrame({"Operating Cash Flow": [30.0, 28.0, 25.0, 20.0, np.nan]}, index=colunas).T
    return {"income_stmt": income_stmt, "balance_sheet": balance_sheet, "cashflow": cashflow}


def test_obter_fundamentos_avancados_calcula_os_5_indicadores_para_nao_financeira():
    prices_mod.obter_fundamentos_avancados.clear()
    obter_indicadores.clear()
    dfs = _dfs_fundamentos_anuais_fake()
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs), \
         patch.object(prices_mod, "obter_indicadores",
                       return_value={"valor_mercado": 1000.0, "divida_liquida": 100.0}):
        resultado = prices_mod.obter_fundamentos_avancados("WEGE3")
    # EV/EBIT = (valor_mercado + divida_liquida) / EBIT = (1000+100)/20
    assert resultado["ev_ebit"] == pytest.approx((1000.0 + 100.0) / 20.0)
    # cobertura de juros = EBIT / despesa financeira = 20/5
    assert resultado["cobertura_juros"] == pytest.approx(4.0)
    # giro de ativos = receita / ativos totais = 100/1000
    assert resultado["giro_ativos"] == pytest.approx(0.1)
    # FCO puro = Operating Cash Flow do exercício mais recente
    assert resultado["fco"] == pytest.approx(30.0)
    # CAGR 3 anos = (receita atual / receita 3 exercicios atras) ** (1/3) - 1
    assert resultado["cagr_receita_3a_pct"] == pytest.approx(((100.0 / 70.0) ** (1 / 3) - 1) * 100)
    # a coluna mais antiga (2021, NaN em Total Revenue) nunca entra como
    # "ano disponivel" - rotulo tem que refletir SO' os anos reais.
    assert resultado["anos_disponiveis_receita"] == [2025, 2024, 2023, 2022]


def test_obter_fundamentos_avancados_guard_bloqueia_ev_ebit_e_cobertura_juros_para_banco():
    """Achado crítico #1 da auditoria: EBIT/despesa financeira não
    existem no plano de contas de bancos/seguradoras (COSIF) -
    confirmado também ausente no income_stmt do yfinance pra ITUB4 com
    rede real. EV/EBIT e cobertura de juros tem que vir None mesmo que o
    DataFrame mockado aqui TIVESSE as linhas (guard por setor, não só
    por ausência de dado)."""
    prices_mod.obter_fundamentos_avancados.clear()
    obter_indicadores.clear()
    dfs = _dfs_fundamentos_anuais_fake(com_ebit=True)  # EBIT presente no df, mas ITUB4 e' banco
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs), \
         patch.object(prices_mod, "obter_indicadores",
                       return_value={"valor_mercado": 1000.0, "divida_liquida": 100.0}):
        resultado = prices_mod.obter_fundamentos_avancados("ITUB4")
    assert resultado["ev_ebit"] is None
    assert resultado["cobertura_juros"] is None


def test_obter_fundamentos_avancados_giro_ativos_e_fco_nao_bloqueados_para_banco():
    """Giro de ativos e FCO NÃO tocam EBIT/EBITDA/margem bruta - receita,
    ativos totais e caixa operacional existem pra qualquer setor,
    inclusive bancos (confirmado com rede real: ITUB4 trouxe giro_ativos
    e fco normalmente, sem guard)."""
    prices_mod.obter_fundamentos_avancados.clear()
    obter_indicadores.clear()
    dfs = _dfs_fundamentos_anuais_fake(com_ebit=False)
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs), \
         patch.object(prices_mod, "obter_indicadores",
                       return_value={"valor_mercado": 1000.0, "divida_liquida": 100.0}):
        resultado = prices_mod.obter_fundamentos_avancados("ITUB4")
    assert resultado["giro_ativos"] == pytest.approx(0.1)
    assert resultado["fco"] == pytest.approx(30.0)
    assert resultado["ev_ebit"] is None
    assert resultado["cobertura_juros"] is None


def test_obter_fundamentos_avancados_ev_ebit_none_quando_ebit_negativo():
    """Mesmo princípio de _ev_ebitda (data/radar.py): EBIT <= 0 nunca
    gera múltiplo - pareceria "barato" justamente no caso mais grave."""
    prices_mod.obter_fundamentos_avancados.clear()
    obter_indicadores.clear()
    colunas = [pd.Timestamp("2025-12-31")]
    income_stmt = pd.DataFrame({"Operating Revenue": [100.0], "EBIT": [-10.0], "Interest Expense": [5.0]}, index=colunas).T
    dfs = {"income_stmt": income_stmt, "balance_sheet": pd.DataFrame(), "cashflow": pd.DataFrame()}
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs), \
         patch.object(prices_mod, "obter_indicadores",
                       return_value={"valor_mercado": 1000.0, "divida_liquida": 100.0}):
        resultado = prices_mod.obter_fundamentos_avancados("WEGE3")
    assert resultado["ev_ebit"] is None


def test_obter_fundamentos_avancados_fallback_nome_antigo_total_revenue():
    """Teste de regressão do achado ALTO (auditoria 2026-12-10): o
    fallback de nome de linha de receita (_NOMES_RECEITA_ANUAL) tem que
    continuar aceitando "Total Revenue" (nome antigo, usado até
    2026-12-04) mesmo que o yfinance hoje só devolva "Operating
    Revenue" - nunca remover o nome antigo da lista, só adicionar o
    novo na frente (robustez contra a PRÓXIMA renomeação do provedor,
    ou contra algum ticker que ainda use o nome antigo). Este teste
    FALHARIA se alguém reintroduzisse uma busca por um nome fixo só
    ("Operating Revenue") sem a lista de fallback."""
    prices_mod.obter_fundamentos_avancados.clear()
    obter_indicadores.clear()
    dfs = _dfs_fundamentos_anuais_fake(nome_receita="Total Revenue")
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs), \
         patch.object(prices_mod, "obter_indicadores",
                       return_value={"valor_mercado": 1000.0, "divida_liquida": 100.0}):
        resultado = prices_mod.obter_fundamentos_avancados("WEGE3")
    assert resultado["giro_ativos"] == pytest.approx(0.1)
    assert resultado["cagr_receita_3a_pct"] == pytest.approx(((100.0 / 70.0) ** (1 / 3) - 1) * 100)
    assert resultado["anos_disponiveis_receita"] == [2025, 2024, 2023, 2022]


def test_obter_fundamentos_avancados_fallback_nome_alternativo_interest_expense():
    """Teste de regressão do achado 3/item 13 da auditoria de
    2026-12-11 (docs/auditoria-valuation-institucional-setores-
    qualidade-20261211.md): "Interest Expense Non Operating" é o nome
    alternativo CONFIRMADO com rede real (PETR4/WEGE3 - valores
    idênticos linha a linha a "Interest Expense") - o fallback tem que
    continuar calculando cobertura_juros mesmo se o yfinance só expuser
    esse nome alternativo (nunca o nome atual). Este teste FALHARIA se
    alguém reintroduzisse uma busca por nome fixo só ("Interest
    Expense") sem a lista de fallback."""
    prices_mod.obter_fundamentos_avancados.clear()
    obter_indicadores.clear()
    colunas = [pd.Timestamp("2025-12-31")]
    income_stmt = pd.DataFrame({
        "Operating Revenue": [100.0], "EBIT": [20.0], "Interest Expense Non Operating": [5.0],
    }, index=colunas).T
    dfs = {"income_stmt": income_stmt, "balance_sheet": pd.DataFrame(), "cashflow": pd.DataFrame()}
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs), \
         patch.object(prices_mod, "obter_indicadores",
                       return_value={"valor_mercado": 1000.0, "divida_liquida": 100.0}):
        resultado = prices_mod.obter_fundamentos_avancados("WEGE3")
    assert resultado["cobertura_juros"] == pytest.approx(4.0)
    assert resultado["_nomes_linha_usados"]["interest_expense"] == "Interest Expense Non Operating"


def test_obter_fundamentos_avancados_fallback_nome_alternativo_fco():
    """Teste de regressão do achado 3/item 13 (mesma auditoria acima):
    "Cash Flow From Continuing Operating Activities" é o nome
    alternativo CONFIRMADO com rede real (PETR4/ITUB4/VALE3/AAPL/MSFT -
    valores idênticos a "Operating Cash Flow" onde ambos presentes) - o
    fallback tem que continuar calculando fco mesmo se o yfinance só
    expuser esse nome alternativo."""
    prices_mod.obter_fundamentos_avancados.clear()
    obter_indicadores.clear()
    colunas = [pd.Timestamp("2025-12-31")]
    income_stmt = pd.DataFrame({"Operating Revenue": [100.0]}, index=colunas).T
    cashflow = pd.DataFrame({"Cash Flow From Continuing Operating Activities": [30.0]}, index=colunas).T
    dfs = {"income_stmt": income_stmt, "balance_sheet": pd.DataFrame(), "cashflow": cashflow}
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs), \
         patch.object(prices_mod, "obter_indicadores",
                       return_value={"valor_mercado": 1000.0, "divida_liquida": 100.0}):
        resultado = prices_mod.obter_fundamentos_avancados("WEGE3")
    assert resultado["fco"] == pytest.approx(30.0)
    assert resultado["_nomes_linha_usados"]["fco"] == "Cash Flow From Continuing Operating Activities"


def test_obter_fundamentos_avancados_nomes_linha_usados_rastreavel():
    """'_nomes_linha_usados' (achado 3/item 13 da auditoria de
    2026-12-11 - rastreabilidade pedida) tem que expor o nome REAL de
    linha usado por campo quando o dado existe (nome primário, nenhum
    fallback necessário nos dados de teste)."""
    prices_mod.obter_fundamentos_avancados.clear()
    obter_indicadores.clear()
    dfs = _dfs_fundamentos_anuais_fake()
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs), \
         patch.object(prices_mod, "obter_indicadores",
                       return_value={"valor_mercado": 1000.0, "divida_liquida": 100.0}):
        resultado = prices_mod.obter_fundamentos_avancados("WEGE3")
    assert resultado["_nomes_linha_usados"] == {
        "ebit": "EBIT",
        "interest_expense": "Interest Expense",
        "receita": "Operating Revenue",
        "total_assets": "Total Assets",
        "fco": "Operating Cash Flow",
    }


def test_obter_fundamentos_avancados_nomes_linha_usados_none_para_banco_guard():
    """Guard de setor financeiro bloqueia ebit/interest_expense pra
    bancos mesmo que a linha exista no DataFrame mockado -
    '_nomes_linha_usados' tem que refletir None pra esses 2 campos
    (consistente com ev_ebit/cobertura_juros também None, ver teste
    test_obter_fundamentos_avancados_guard_bloqueia_ev_ebit_e_cobertura_
    juros_para_banco)."""
    prices_mod.obter_fundamentos_avancados.clear()
    obter_indicadores.clear()
    dfs = _dfs_fundamentos_anuais_fake(com_ebit=True)
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs), \
         patch.object(prices_mod, "obter_indicadores",
                       return_value={"valor_mercado": 1000.0, "divida_liquida": 100.0}):
        resultado = prices_mod.obter_fundamentos_avancados("ITUB4")
    assert resultado["_nomes_linha_usados"]["ebit"] is None
    assert resultado["_nomes_linha_usados"]["interest_expense"] is None


def test_obter_fundamentos_avancados_todos_none_quando_fonte_falha():
    prices_mod.obter_fundamentos_avancados.clear()
    obter_indicadores.clear()
    dfs_vazio = {"income_stmt": None, "balance_sheet": None, "cashflow": None}
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs_vazio), \
         patch.object(prices_mod, "obter_indicadores", return_value={}):
        resultado = prices_mod.obter_fundamentos_avancados("TESTE_FONTE_INDISPONIVEL")
    assert resultado["ev_ebit"] is None
    assert resultado["cobertura_juros"] is None
    assert resultado["giro_ativos"] is None
    assert resultado["fco"] is None
    assert resultado["cagr_receita_3a_pct"] is None
    assert resultado["anos_disponiveis_receita"] == []


# ============================================================
# obter_historico_financeiro_anual (2026-12-11/14, missão "integração
# DCF operacional" - data/coordenador_central/premissas_operacional.py):
# histórico anual REAL (income_stmt/cashflow) de receita/EBIT/D&A/
# CAPEX/variação de capital de giro/alíquota, usado pra derivar os 5
# vetores do DCF operacional automático. Reaproveita EXATAMENTE
# _fundamentos_anuais_com_retry (mesmo mock de cima) - zero coletor
# novo.
# ============================================================

def _dfs_historico_financeiro_fake(colunas_cashflow_extra=False, com_da=True, com_qualidade=False):
    """income_stmt com 4 colunas anuais (2025-2022); cashflow com as
    MESMAS 4 colunas por padrão, ou 5 (uma a mais, vazia) quando
    `colunas_cashflow_extra=True` - reproduz o achado real (CSNA3,
    2026-12-11) de income_stmt e cashflow terem números de colunas
    DIFERENTES pro mesmo ticker, exigindo alinhamento por ANO (não por
    posição).

    `com_qualidade=True` (Fase 3, M2) acrescenta 'Net Income'/'Interest
    Expense' (income_stmt) e 'Operating Cash Flow' (cashflow) - as 3
    linhas novas que obter_historico_financeiro_anual passou a expor
    como série (ver teste dedicado abaixo); False por padrão pra não
    alterar nenhuma fixture já usada pelos testes existentes."""
    colunas_income = [pd.Timestamp("2025-12-31"), pd.Timestamp("2024-12-31"),
                       pd.Timestamp("2023-12-31"), pd.Timestamp("2022-12-31")]
    linhas_income = {
        "Operating Revenue": [100.0, 90.0, 85.0, 80.0],
        "EBIT": [20.0, 15.0, 17.0, 16.0],
        "Tax Provision": [5.0, 4.0, 4.5, 4.2],
        "Pretax Income": [18.0, 13.0, 15.5, 14.5],
    }
    if com_qualidade:
        linhas_income["Net Income"] = [13.0, 9.0, 11.0, 10.3]
        linhas_income["Interest Expense"] = [2.0, 1.8, 1.6, 1.5]
    income_stmt = pd.DataFrame(linhas_income, index=colunas_income).T

    colunas_cashflow = list(colunas_income)
    if colunas_cashflow_extra:
        colunas_cashflow = [pd.Timestamp("2026-12-31")] + colunas_cashflow
    linhas_cashflow = {
        "Capital Expenditure": [-10.0, -9.0, -8.0, -7.0],
        "Change In Working Capital": [-3.0, -2.0, 1.0, -4.0],
    }
    if colunas_cashflow_extra:
        linhas_cashflow = {k: [np.nan] + v for k, v in linhas_cashflow.items()}
    if com_da:
        linhas_cashflow["Depreciation And Amortization"] = (
            ([np.nan] if colunas_cashflow_extra else []) + [4.0, 3.5, 3.2, 3.0]
        )
    if com_qualidade:
        linhas_cashflow["Operating Cash Flow"] = (
            ([np.nan] if colunas_cashflow_extra else []) + [18.0, 14.0, 15.5, 14.8]
        )
    cashflow = pd.DataFrame(linhas_cashflow, index=colunas_cashflow).T
    return {"income_stmt": income_stmt, "balance_sheet": pd.DataFrame(), "cashflow": cashflow}


def test_obter_historico_financeiro_anual_extrai_os_7_campos_alinhados_por_ano():
    prices_mod.obter_historico_financeiro_anual.clear()
    dfs = _dfs_historico_financeiro_fake()
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs):
        resultado = prices_mod.obter_historico_financeiro_anual("WEGE3")
    assert resultado["disponivel"] is True
    assert resultado["anos"] == [2025, 2024, 2023, 2022]
    assert resultado["receita"] == [100.0, 90.0, 85.0, 80.0]
    assert resultado["ebit"] == [20.0, 15.0, 17.0, 16.0]
    assert resultado["depreciacao_amortizacao"] == [4.0, 3.5, 3.2, 3.0]
    # CAPEX normalizado pra magnitude positiva (yfinance reporta negativo).
    assert resultado["capex"] == [10.0, 9.0, 8.0, 7.0]
    # consumo de capital de giro = INVERSO do sinal bruto do yfinance.
    assert resultado["variacao_capital_giro_consumo"] == [3.0, 2.0, -1.0, 4.0]
    assert resultado["tax_provision"] == [5.0, 4.0, 4.5, 4.2]
    assert resultado["pretax_income"] == [18.0, 13.0, 15.5, 14.5]


def test_obter_historico_financeiro_anual_expoe_series_de_net_income_juros_fco():
    """Fase 3, M2 (framework de red flags): net_income/interest_expense/
    fco agora saem como série histórica alinhada a 'anos', não só o valor
    do ano fiscal mais recente (já exposto separadamente por
    obter_fundamentos_avancados) - zero coletor novo, mesmos DataFrames."""
    prices_mod.obter_historico_financeiro_anual.clear()
    dfs = _dfs_historico_financeiro_fake(com_qualidade=True)
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs):
        resultado = prices_mod.obter_historico_financeiro_anual("WEGE3")
    assert resultado["disponivel"] is True
    assert resultado["anos"] == [2025, 2024, 2023, 2022]
    assert resultado["net_income"] == [13.0, 9.0, 11.0, 10.3]
    assert resultado["interest_expense"] == [2.0, 1.8, 1.6, 1.5]
    assert resultado["fco"] == [18.0, 14.0, 15.5, 14.8]


def test_obter_historico_financeiro_anual_net_income_ausente_vira_none():
    """Sem as linhas novas na fixture (com_qualidade=False, padrão), as 3
    séries novas viram None em vez de quebrar o resto do histórico já
    testado acima - mesma convenção de D&A ausente (CSNA3)."""
    prices_mod.obter_historico_financeiro_anual.clear()
    dfs = _dfs_historico_financeiro_fake()
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs):
        resultado = prices_mod.obter_historico_financeiro_anual("WEGE3")
    assert resultado["disponivel"] is True
    assert resultado["net_income"] == [None, None, None, None]
    assert resultado["interest_expense"] == [None, None, None, None]
    assert resultado["fco"] == [None, None, None, None]


def test_obter_historico_financeiro_anual_alinha_por_ano_quando_colunas_divergem():
    """Achado real (CSNA3, 2026-12-11): income_stmt e cashflow podem ter
    números de colunas diferentes pro mesmo ticker - o 5º ano extra (e
    vazio) do cashflow aqui NUNCA pode contaminar o alinhamento dos 4
    anos reais de receita (que vêm só do income_stmt)."""
    prices_mod.obter_historico_financeiro_anual.clear()
    dfs = _dfs_historico_financeiro_fake(colunas_cashflow_extra=True)
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs):
        resultado = prices_mod.obter_historico_financeiro_anual("WEGE3")
    assert resultado["disponivel"] is True
    assert resultado["anos"] == [2025, 2024, 2023, 2022]
    assert resultado["capex"] == [10.0, 9.0, 8.0, 7.0]
    assert resultado["depreciacao_amortizacao"] == [4.0, 3.5, 3.2, 3.0]


def test_obter_historico_financeiro_anual_linha_ausente_vira_none_nunca_interpolada():
    """CSNA3 real (2026-12-11): yfinance não reporta NENHUMA linha de
    D&A pra este ticker - ausência real da fonte, não falha de rede;
    o resto do histórico (receita/EBIT/CAPEX/ΔWC) continua disponível."""
    prices_mod.obter_historico_financeiro_anual.clear()
    dfs = _dfs_historico_financeiro_fake(com_da=False)
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs):
        resultado = prices_mod.obter_historico_financeiro_anual("CSNA3")
    assert resultado["disponivel"] is True
    assert resultado["depreciacao_amortizacao"] == [None, None, None, None]
    assert resultado["receita"] == [100.0, 90.0, 85.0, 80.0]


def test_obter_historico_financeiro_anual_guard_bloqueia_banco_seguradora():
    prices_mod.obter_historico_financeiro_anual.clear()
    dfs = _dfs_historico_financeiro_fake()
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs):
        resultado = prices_mod.obter_historico_financeiro_anual("ITUB4")
    assert resultado["disponivel"] is False
    assert "COSIF" in resultado["motivo"]


def test_obter_historico_financeiro_anual_sem_receita_fica_indisponivel():
    prices_mod.obter_historico_financeiro_anual.clear()
    dfs_vazio = {"income_stmt": None, "balance_sheet": None, "cashflow": None}
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs_vazio):
        resultado = prices_mod.obter_historico_financeiro_anual("TESTE_FONTE_INDISPONIVEL")
    assert resultado["disponivel"] is False
    assert resultado["anos"] == []


# ============================================================
# obter_payout_calculado (2026-12-07, achado real BPAC11): fallback REAL
# (nunca aproximação inventada) pra payout_ratio quando tk.info não
# reporta payoutRatio - dividendos pagos (cashflow) ÷ lucro líquido
# (income_stmt), mesmo ano fiscal. Validado com rede real contra
# BPAC11 (payoutRatio ausente no tk.info, fallback calculou ~25,2%) e,
# como controle, PETR4/WEGE3 (payoutRatio já presente - o fallback
# nunca chega a ser necessário pra eles, ver
# tests/test_premissas_automaticas.py:_payout_real).
# ============================================================

def test_obter_payout_calculado_com_dividendos_e_lucro_presentes():
    prices_mod.obter_payout_calculado.clear()
    colunas = [pd.Timestamp("2025-12-31"), pd.Timestamp("2024-12-31")]
    income_stmt = pd.DataFrame({"Net Income": [15947050000.0, 11789387000.0]}, index=colunas).T
    cashflow = pd.DataFrame({"Cash Dividends Paid": [-4019818000.0, -2995000000.0]}, index=colunas).T
    dfs = {"income_stmt": income_stmt, "balance_sheet": pd.DataFrame(), "cashflow": cashflow}
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs):
        resultado = prices_mod.obter_payout_calculado("BPAC11")
    assert resultado["disponivel"] is True
    assert resultado["payout_ratio_calculado"] == pytest.approx(4019818000.0 / 15947050000.0)
    assert resultado["ano_fiscal"] == 2025
    assert "fallback" in resultado["fonte"].lower()


def test_obter_payout_calculado_none_quando_net_income_ausente():
    prices_mod.obter_payout_calculado.clear()
    colunas = [pd.Timestamp("2025-12-31")]
    cashflow = pd.DataFrame({"Cash Dividends Paid": [-100.0]}, index=colunas).T
    dfs = {"income_stmt": pd.DataFrame(), "balance_sheet": pd.DataFrame(), "cashflow": cashflow}
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs):
        resultado = prices_mod.obter_payout_calculado("TESTE")
    assert resultado["disponivel"] is False
    assert resultado["payout_ratio_calculado"] is None


def test_obter_payout_calculado_none_quando_dividendos_ausentes():
    prices_mod.obter_payout_calculado.clear()
    colunas = [pd.Timestamp("2025-12-31")]
    income_stmt = pd.DataFrame({"Net Income": [1000.0]}, index=colunas).T
    dfs = {"income_stmt": income_stmt, "balance_sheet": pd.DataFrame(), "cashflow": pd.DataFrame()}
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs):
        resultado = prices_mod.obter_payout_calculado("TESTE")
    assert resultado["disponivel"] is False
    assert resultado["payout_ratio_calculado"] is None


def test_obter_payout_calculado_none_quando_lucro_liquido_negativo_ou_zero():
    """Payout sobre lucro negativo/zero nao tem leitura real - nunca estimado
    (mesmo principio de 'nunca presumir' do resto do modulo)."""
    prices_mod.obter_payout_calculado.clear()
    colunas = [pd.Timestamp("2025-12-31")]
    income_stmt = pd.DataFrame({"Net Income": [-500.0]}, index=colunas).T
    cashflow = pd.DataFrame({"Cash Dividends Paid": [-100.0]}, index=colunas).T
    dfs = {"income_stmt": income_stmt, "balance_sheet": pd.DataFrame(), "cashflow": cashflow}
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs):
        resultado = prices_mod.obter_payout_calculado("TESTE")
    assert resultado["disponivel"] is False
    assert resultado["payout_ratio_calculado"] is None


def test_obter_payout_calculado_fallback_nomes_alternativos_net_income_e_dividendos():
    """Teste de regressão do achado 3/item 13 da auditoria de
    2026-12-11: "Net Income Common Stockholders" e "Common Stock
    Dividend Paid" são os nomes alternativos CONFIRMADOS com rede real
    (idênticos a "Net Income"/"Cash Dividends Paid" nos 8 tickers
    testados) - o fallback tem que continuar calculando o payout mesmo
    se o yfinance só expuser esses nomes alternativos."""
    prices_mod.obter_payout_calculado.clear()
    colunas = [pd.Timestamp("2025-12-31")]
    income_stmt = pd.DataFrame({"Net Income Common Stockholders": [15947050000.0]}, index=colunas).T
    cashflow = pd.DataFrame({"Common Stock Dividend Paid": [-4019818000.0]}, index=colunas).T
    dfs = {"income_stmt": income_stmt, "balance_sheet": pd.DataFrame(), "cashflow": cashflow}
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs):
        resultado = prices_mod.obter_payout_calculado("BPAC11")
    assert resultado["disponivel"] is True
    assert resultado["payout_ratio_calculado"] == pytest.approx(4019818000.0 / 15947050000.0)
    assert resultado["nomes_linha_usados"] == {
        "net_income": "Net Income Common Stockholders",
        "dividendos_pagos": "Common Stock Dividend Paid",
    }


def test_obter_payout_calculado_nomes_linha_usados_com_nomes_primarios():
    """'nomes_linha_usados' (rastreabilidade, achado 3/item 13) tem que
    expor os nomes primários quando são eles que existem no DataFrame -
    nenhum fallback necessário."""
    prices_mod.obter_payout_calculado.clear()
    colunas = [pd.Timestamp("2025-12-31")]
    income_stmt = pd.DataFrame({"Net Income": [1000.0]}, index=colunas).T
    cashflow = pd.DataFrame({"Cash Dividends Paid": [-100.0]}, index=colunas).T
    dfs = {"income_stmt": income_stmt, "balance_sheet": pd.DataFrame(), "cashflow": cashflow}
    with patch.object(prices_mod, "_fundamentos_anuais_com_retry", return_value=dfs):
        resultado = prices_mod.obter_payout_calculado("TESTE")
    assert resultado["nomes_linha_usados"] == {"net_income": "Net Income", "dividendos_pagos": "Cash Dividends Paid"}


def test_fundamentos_anuais_com_retry_cache_compartilhado_entre_avancados_e_payout():
    """Teste de regressão - achado real de revisão independente da PR #413
    (2026-12-07): obter_fundamentos_avancados e obter_payout_calculado
    chamavam _fundamentos_anuais_com_retry de forma INDEPENDENTE, cada
    uma com seu próprio @st.cache_data por cima (namespaces de cache
    diferentes, por serem funções Python diferentes) - no MESMO render
    (ex: ui/visao_360_tab.py chama obter_fundamentos_avancados e, logo
    depois, via montar_premissas_pvp_gordon -> _payout_real, chama
    obter_payout_calculado) isso disparava 2 chamadas de rede reais ao
    Yahoo pro MESMO ticker, dobrando a exposição a rate-limit
    EXATAMENTE pros tickers (BPAC11 e similares) que esta PR existe pra
    ajudar.

    Corrigido cacheando _fundamentos_anuais_com_retry diretamente (por
    symbol, @st.cache_data) - as duas funções de cima agora compartilham
    a MESMA entrada de cache. Este teste NÃO mocka _fundamentos_anuais_
    com_retry (como os testes acima fazem) - mocka yf.Ticker, um nível
    abaixo, pra contar quantas vezes a "chamada de rede" de fato
    aconteceria."""
    prices_mod.obter_fundamentos_avancados.clear()
    prices_mod.obter_payout_calculado.clear()
    prices_mod._fundamentos_anuais_com_retry.clear()

    colunas = [pd.Timestamp("2025-12-31"), pd.Timestamp("2024-12-31"),
               pd.Timestamp("2023-12-31"), pd.Timestamp("2022-12-31")]
    income_stmt = pd.DataFrame({
        "Operating Revenue": [100.0, 90.0, 85.0, 70.0],
        "EBIT": [20.0, 18.0, 16.0, 14.0],
        "Interest Expense": [5.0, 4.0, 3.0, 2.0],
        "Net Income": [15947050000.0, 11789387000.0, 10000000000.0, 9000000000.0],
    }, index=colunas).T
    balance_sheet = pd.DataFrame({"Total Assets": [1000.0, 900.0, 850.0, 800.0]}, index=colunas).T
    cashflow = pd.DataFrame({
        "Operating Cash Flow": [30.0, 28.0, 25.0, 20.0],
        "Cash Dividends Paid": [-4019818000.0, -2995000000.0, -2500000000.0, -2000000000.0],
    }, index=colunas).T

    instanciacoes_ticker = []

    class _TickerFakeComContador:
        def __init__(self, symbol, session=None):
            instanciacoes_ticker.append(symbol)

        @property
        def income_stmt(self):
            return income_stmt

        @property
        def balance_sheet(self):
            return balance_sheet

        @property
        def cashflow(self):
            return cashflow

    with patch.object(prices_mod.yf, "Ticker", _TickerFakeComContador), \
         patch.object(prices_mod, "obter_indicadores",
                       return_value={"valor_mercado": 1000.0, "divida_liquida": 100.0}):
        resultado_avancados = prices_mod.obter_fundamentos_avancados("BPAC11")
        resultado_payout = prices_mod.obter_payout_calculado("BPAC11")

    assert len(instanciacoes_ticker) == 1, (
        "_fundamentos_anuais_com_retry deveria compartilhar cache entre "
        "obter_fundamentos_avancados e obter_payout_calculado pro mesmo ticker "
        f"(1 chamada de rede esperada) - yf.Ticker foi instanciado "
        f"{len(instanciacoes_ticker)}x: {instanciacoes_ticker}"
    )
    # as duas funcoes de cima continuam com seu proprio contrato de retorno -
    # so' a busca de rede de baixo nivel passou a ser compartilhada. ev_ebit
    # fica None pra BPAC11 de proposito (guard de setor financeiro, ver
    # _setor_financeiro) - giro_ativos/fco NAO tem esse guard.
    assert resultado_avancados["giro_ativos"] == pytest.approx(0.1)
    assert resultado_avancados["fco"] == pytest.approx(30.0)
    assert resultado_payout["disponivel"] is True

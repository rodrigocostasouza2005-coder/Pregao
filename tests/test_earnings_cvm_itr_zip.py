# -*- coding: utf-8 -*-
"""Testes de data/earnings/cvm_itr_zip.py - regressão do achado ALTO da
auditoria 2026-12-10
(docs/auditoria-earnings-cvm-morningcall-refresh-20261210.md, seção
1.3/1.4): antes desta correção, uma falha transitória de rede na 1a
chamada ficava CACHEADA como `None` por até 6h (_TTL_ZIP) no
@st.cache_data compartilhado entre cvm_balanco.py/cvm_dre.py/
cvm_dfc.py - uma 2a chamada minutos depois, mesmo com a rede já
disponível, nunca tentava de novo. Esta suíte é o teste dedicado que a
auditoria confirmou não existir (seção 1.4) - nenhum teste aqui faz
chamada de rede real (ver tests/ para a suíte real contra a CVM, fora
do pytest)."""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import requests

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.earnings import cvm_itr_zip
from data.research import base as research_base


@pytest.fixture(autouse=True)
def _estado_limpo():
    """Cada teste começa com cache de sucesso vazio e cooldown de falha
    zerado (sem isso, a ordem de execução dos testes mudaria o
    resultado - o cache_resource do cooldown sobrevive entre testes no
    mesmo processo pytest)."""
    cvm_itr_zip._baixar_zip_itr_bruto_sucesso.clear()
    cvm_itr_zip._cooldown_falha_zip.clear()
    yield
    cvm_itr_zip._baixar_zip_itr_bruto_sucesso.clear()
    cvm_itr_zip._cooldown_falha_zip.clear()


def _resp_ok(content=b"zip-bytes-fake"):
    class _R:
        def raise_for_status(self):
            return None
    r = _R()
    r.content = content
    return r


def _resp_http_erro(status=503):
    class _R:
        def raise_for_status(self):
            raise requests.exceptions.HTTPError(f"{status} erro")
    return _R()


# ============================================================
# Caminho de sucesso - preserva o ganho de performance da PR #424
# ============================================================

def test_sucesso_cacheia_bytes_e_nao_bate_na_rede_de_novo():
    """O comportamento que a PR #424 introduziu (zip compartilhado,
    1 download serve BPA/BPP/DRE/DFC-MI/DFC-MD) não pode regredir."""
    with patch.object(cvm_itr_zip.requests, "get", return_value=_resp_ok(b"abc")) as mock_get:
        r1 = cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip")
        r2 = cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip")
    assert r1 == b"abc"
    assert r2 == b"abc"
    assert mock_get.call_count == 1  # 2a chamada reaproveitou o cache de sucesso


def test_urls_diferentes_sao_cacheadas_separadamente():
    with patch.object(cvm_itr_zip.requests, "get") as mock_get:
        mock_get.side_effect = [_resp_ok(b"ano-2025"), _resp_ok(b"ano-2026")]
        r2025 = cvm_itr_zip.baixar_zip_itr_bruto("https://x/2025.zip")
        r2026 = cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip")
    assert r2025 == b"ano-2025"
    assert r2026 == b"ano-2026"
    assert mock_get.call_count == 2


# ============================================================
# Retry absorve blip transitório DENTRO da mesma chamada (1a tentativa
# falha, 2a tentativa - poucos instantes depois, mesma chamada - sucede)
# ============================================================

def test_falha_transitoria_na_1a_tentativa_absorve_e_sucede_na_2a_sem_propagar():
    """requisitar_com_retry (data/research/base.py) tenta de novo antes
    de desistir - uma única falha isolada não deveria nem chegar a
    acionar o cooldown."""
    with patch.object(cvm_itr_zip.requests, "get") as mock_get, \
         patch.object(research_base.time, "sleep", return_value=None) as mock_sleep:
        mock_get.side_effect = [requests.exceptions.ConnectionError("blip"), _resp_ok(b"ok-na-2a")]
        resultado = cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip")
    assert resultado == b"ok-na-2a"
    assert mock_get.call_count == 2
    mock_sleep.assert_called_once()  # esperou entre as 2 tentativas, sem sleep real (mockado)
    # sucesso foi cacheado normalmente - 2a leitura não bate na rede
    with patch.object(cvm_itr_zip.requests, "get") as mock_get2:
        assert cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip") == b"ok-na-2a"
    assert mock_get2.call_count == 0


# ============================================================
# ACHADO REAL corrigido: falha que esgota as tentativas não fica
# presa no cache por 6h - só por um cooldown curto
# ============================================================

def test_falha_persistente_devolve_none_sem_cachear_por_6h():
    """As 2 tentativas de requisitar_com_retry esgotam (rede fora do ar
    de verdade) - baixar_zip_itr_bruto devolve None, igual a antes."""
    with patch.object(cvm_itr_zip.requests, "get", side_effect=requests.exceptions.ConnectionError("fora do ar")), \
         patch.object(research_base.time, "sleep", return_value=None):
        resultado = cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip")
    assert resultado is None


def test_2a_chamada_poucos_segundos_depois_da_falha_fica_em_cooldown_sem_bater_na_rede():
    """Dentro da janela de cooldown (_COOLDOWN_FALHA_ZIP_S), uma 2a
    chamada não tenta a rede de novo - mesmo padrão de
    data/research/__init__.py:_bloqueio_conhecido_em_cooldown (evita
    martelar uma fonte que acabou de confirmar estar fora do ar)."""
    with patch.object(cvm_itr_zip.requests, "get", side_effect=requests.exceptions.ConnectionError("fora do ar")), \
         patch.object(research_base.time, "sleep", return_value=None):
        r1 = cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip")
    assert r1 is None

    with patch.object(cvm_itr_zip.requests, "get") as mock_get:
        r2 = cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip")
    assert r2 is None
    assert mock_get.call_count == 0  # nem tentou - ainda em cooldown


def test_2a_chamada_apos_o_cooldown_expirar_tenta_de_novo_e_pode_suceder():
    """O cenário central do achado ALTO: a 1a chamada falha (rede
    instável), a 2a chamada - poucos minutos depois, NÃO 6h depois -
    deve tentar de novo e pode suceder. Antes desta correção, a 2a
    chamada devolvia o `None` cacheado por até 6h sem nunca tentar a
    rede de novo (ver docs/auditoria-earnings-cvm-morningcall-
    refresh-20261210.md seção 1.3)."""
    with patch.object(cvm_itr_zip.requests, "get", side_effect=requests.exceptions.ConnectionError("blip")), \
         patch.object(research_base.time, "sleep", return_value=None), \
         patch.object(research_base.time, "monotonic", return_value=1_000.0):
        r1 = cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip")
    assert r1 is None

    # "poucos segundos depois" não bastam - cooldown ainda ativo
    with patch.object(cvm_itr_zip.requests, "get") as mock_get_cedo, \
         patch.object(research_base.time, "monotonic", return_value=1_000.0 + 5):
        r_cedo = cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip")
    assert r_cedo is None
    assert mock_get_cedo.call_count == 0

    # depois da janela de cooldown (_COOLDOWN_FALHA_ZIP_S = 10min) - rede já ok
    tempo_depois = 1_000.0 + cvm_itr_zip._COOLDOWN_FALHA_ZIP_S + 1
    with patch.object(cvm_itr_zip.requests, "get", return_value=_resp_ok(b"rede-recuperada")) as mock_get_tarde, \
         patch.object(research_base.time, "monotonic", return_value=tempo_depois):
        r_tarde = cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip")
    assert r_tarde == b"rede-recuperada"
    assert mock_get_tarde.call_count == 1


def test_erro_http_tambem_dispara_cooldown_sem_cachear_6h():
    """raise_for_status (ex: 503 da CVM) é RequestException, mesma
    categoria que ConnectionError/Timeout - também deve acionar
    retry+cooldown, não só exceção de conexão crua."""
    with patch.object(cvm_itr_zip.requests, "get", return_value=_resp_http_erro(503)), \
         patch.object(research_base.time, "sleep", return_value=None):
        resultado = cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip")
    assert resultado is None
    with patch.object(cvm_itr_zip.requests, "get") as mock_get:
        assert cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip") is None
    assert mock_get.call_count == 0  # ainda em cooldown, nao tentou de novo


def test_cooldown_e_por_url_nao_global():
    """Uma falha confirmada no zip de 2026 não deve bloquear o zip de
    2025 (anos diferentes, URLs diferentes) - sem isso, uma falha
    pontual num ano derrubaria o pré-aquecimento de TODOS os anos."""
    with patch.object(cvm_itr_zip.requests, "get", side_effect=requests.exceptions.ConnectionError("x")), \
         patch.object(research_base.time, "sleep", return_value=None):
        assert cvm_itr_zip.baixar_zip_itr_bruto("https://x/2026.zip") is None

    with patch.object(cvm_itr_zip.requests, "get", return_value=_resp_ok(b"2025-ok")) as mock_get:
        assert cvm_itr_zip.baixar_zip_itr_bruto("https://x/2025.zip") == b"2025-ok"
    assert mock_get.call_count == 1


# ============================================================
# pre_aquecer_anos - comportamento preservado (nunca lança, cacheia por
# ano, em paralelo quando há mais de 1 ano)
# ============================================================

def test_pre_aquecer_anos_nunca_lanca_mesmo_com_falha():
    with patch.object(cvm_itr_zip.requests, "get", side_effect=requests.exceptions.ConnectionError("x")), \
         patch.object(research_base.time, "sleep", return_value=None):
        cvm_itr_zip.pre_aquecer_anos({2025, 2026})  # não deve lançar


def test_pre_aquecer_anos_aquece_o_cache_que_baixar_zip_itr_bruto_reaproveita():
    with patch.object(cvm_itr_zip.requests, "get", return_value=_resp_ok(b"ano-unico")) as mock_get:
        cvm_itr_zip.pre_aquecer_anos({2026})
        resultado = cvm_itr_zip.baixar_zip_itr_bruto(cvm_itr_zip._URL_ITR.format(ano=2026))
    assert resultado == b"ano-unico"
    assert mock_get.call_count == 1  # pre_aquecer_anos já tinha baixado


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))

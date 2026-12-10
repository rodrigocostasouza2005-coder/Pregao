# -*- coding: utf-8 -*-
"""Cache COMPARTILHADO do zip anual BRUTO do ITR da CVM, entre
cvm_balanco.py/cvm_dre.py/cvm_dfc.py - os 3 extraem CSVs DIFERENTES
(BPA/BPP, DRE, DFC método direto/indireto) do MESMO arquivo .zip por
ano, mas cada um fazia seu PRÓPRIO requests.get() pra essa mesma URL
(duplicado DE PROPÓSITO entre os 3 até 2026-12-08, pra não acoplar com
data/cvm.py - motivo DIFERENTE do deste módulo, que só compartilha
entre os 3 irmãos de Earnings dentro do mesmo pacote, nunca com
data/cvm.py).

--- Achado real (auditoria de performance de navegação, 2026-12-08/09) ----

Pra 1 ticker, 1 ano, o MESMO zip da CVM (alguns MB, demora segundos pra
baixar) era baixado ATÉ 5 VEZES: uma pelo BPA, uma pelo BPP (ambos em
cvm_balanco.py), uma pela DRE (cvm_dre.py), uma pelo DFC método
indireto e uma pelo método direto (cvm_dfc.py) - nenhum dos 5 downloads
sabia que os outros 4 já tinham baixado o MESMO arquivo. Medido direto
contra a CVM real (profile com cProfile + contagem de requests.get, ver
missão de performance de navegação): ~70-100s só nisso na 1a visita de
ANÁLISES > Empresas / VALUATION / Perfil da Empresa / Comitê / Visão
360 pra um ticker com histórico em 3 anos civis distintos (9-15
downloads do mesmo conteúdo, quando deveriam ser só 3) - caindo pra
~3s na 2a visita (mesmo ticker, mesmo processo) só porque o DataFrame
FINAL de cada demonstrativo já tinha cache próprio (_bpa_itr_ano,
_dre_itr_ano, etc.) - o ZIP em si, a parte mais cara (rede), nunca era
compartilhado entre eles.

Esta função cacheia só os BYTES BRUTOS do zip (por URL = por ano, já
que o ano está embutido na URL) - cada módulo chamador continua tendo
sua PRÓPRIA função `_baixar_csv_do_zip(url, nome_no_zip)` com a MESMA
assinatura/retorno de sempre (DataFrame ou None) e seu próprio
@st.cache_data por demonstrativo (zero mudança de comportamento
externo, zero mudança nos testes que mockam `_baixar_csv_do_zip` -
só a camada de DOWNLOAD deixou de duplicar o mesmo arquivo)."""
from concurrent.futures import ThreadPoolExecutor

import requests
import streamlit as st

_HEADERS = {"User-Agent": "PregaoApp/0.1 (uso pessoal, nao comercial; contato via github)"}
_TIMEOUT = 30
_TTL_ZIP = 6 * 60 * 60  # mesmo TTL que cvm_balanco.py/cvm_dre.py/cvm_dfc.py já usavam pros seus DataFrames
_URL_ITR = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/ITR/DADOS/itr_cia_aberta_{ano}.zip"


@st.cache_data(ttl=_TTL_ZIP, show_spinner="baixando lote anual de demonstrações financeiras da CVM…")
def baixar_zip_itr_bruto(url: str) -> bytes | None:
    """Bytes brutos do zip anual do ITR (CVM), cacheados por URL -
    compartilhado entre cvm_balanco.py/cvm_dre.py/cvm_dfc.py, que só
    trocam o nome do CSV extraído de dentro deste MESMO zip. None se o
    download falhar (fonte fora do ar, timeout, etc.) - cada módulo
    chamador continua decidindo como reportar essa falha (seu próprio
    registrar_tentativa, seu próprio motivo), isso não muda aqui."""
    try:
        r = requests.get(url, headers=_HEADERS, timeout=_TIMEOUT)
        r.raise_for_status()
        return r.content
    except Exception:
        return None


def pre_aquecer_anos(anos) -> None:
    """Dispara o download (cacheado, ver baixar_zip_itr_bruto acima) dos
    anos pedidos EM PARALELO - 2º achado real da mesma auditoria de
    performance de navegação (2026-12-08/09): depois de compartilhar o
    zip entre BPA/BPP/DRE/DFC, o que sobra de lento é só os N anos civis
    DISTINTOS sendo baixados em SEQUÊNCIA dentro do loop por trimestre
    de reviewer.py:serie_historica_br - esses anos (trimestre atual +
    mesmo trimestre do ano anterior, pra YoY) são conhecidos ANTES
    desse loop, então baixá-los em paralelo aqui corta o tempo de N
    downloads sequenciais pro tempo do MAIS LENTO deles - mesma técnica
    já usada em data/radar.py:comparaveis_setor e
    app.py:_painel_comparativo_watchlist (ThreadPoolExecutor pra
    chamadas de rede independentes). Nunca lança: cada download cacheia
    seu próprio erro (None) e quem consome (_bpa_itr_ano/_dre_itr_ano/
    _dfc_itr_ano) continua reportando a falha do jeito de sempre - isto
    aqui só esquenta o cache ANTES, nunca decide sucesso/falha."""
    anos_unicos = sorted({int(a) for a in anos})
    if len(anos_unicos) <= 1:
        for ano in anos_unicos:
            baixar_zip_itr_bruto(_URL_ITR.format(ano=ano))
        return
    with ThreadPoolExecutor(max_workers=len(anos_unicos)) as executor:
        list(executor.map(lambda ano: baixar_zip_itr_bruto(_URL_ITR.format(ano=ano)), anos_unicos))

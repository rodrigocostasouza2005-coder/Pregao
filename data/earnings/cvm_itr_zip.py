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
só a camada de DOWNLOAD deixou de duplicar o mesmo arquivo).

--- Correção real (achado ALTO, auditoria earnings/CVM/morning-call,
20261210, docs/auditoria-earnings-cvm-morningcall-refresh-20261210.md
seção 1.3) -------------------------------------------------------------

Como os 5 pontos de coleta agora compartilham esta ÚNICA chamada de
rede por (URL=ano), uma falha TRANSITÓRIA (timeout, blip) que antes só
afetava 1 dos 5 (cada um tinha sua própria chamada independente) passou
a derrubar os 5 simultaneamente - e pior: o `None` dessa falha ficava
CACHEADO pelo @st.cache_data por até 6h (_TTL_ZIP), porque st.cache_data
não distingue "None é o resultado válido" de "None é uma falha que
merece ser tentada de novo em breve". Mesma lição já aplicada em
data/research/__init__.py (_COOLDOWN_FALHA_S) e em
coletor_local.py/_COOLDOWN_BLOQUEIO_CONHECIDO_S - "sucesso e falha
precisam de caminhos de cache/TTL SEPARADOS, nunca o mesmo" - aqui o
sintoma é o oposto (falha martelando pouco, não martelando demais),
mas a causa raiz (um único TTL tratando os dois casos igual) é a mesma
categoria de bug. Corrigido em 2 camadas:

1. `requisitar_com_retry` (data/research/base.py, já usado por
   coletar_via_sitemap pra sitemaps) tenta a MESMA chamada até 2x com
   backoff curto ANTES de desistir - absorve blips de alguns segundos
   sem nunca propagar falha pra fora, sem custo adicional no caminho de
   sucesso (só acrescenta tentativa quando a 1ª falha).
2. Se as tentativas se esgotarem mesmo assim, quem cacheia
   (`_baixar_zip_itr_bruto_sucesso`, decorada com @st.cache_data) SÓ
   CACHEIA SUCESSO: st.cache_data nunca escreve no cache quando a
   função decorada levanta exceção (confirmado lendo
   streamlit/runtime/caching/cache_utils.py:_handle_cache_miss -
   `_store_computed_value` só é chamado DEPOIS de `func()` retornar sem
   lançar; uma exceção propagada sai direto, sem passar por lá). A
   falha vira só um registro num cooldown CURTO
   (`CooldownPorChave`, mesma classe reaproveitada de
   data/research/base.py), por URL - a PRÓXIMA chamada, minutos depois
   (não 6h depois), tenta a rede de novo."""
from concurrent.futures import ThreadPoolExecutor

import requests
import streamlit as st

from data.research.base import CooldownPorChave, requisitar_com_retry

_HEADERS = {"User-Agent": "PregaoApp/0.1 (uso pessoal, nao comercial; contato via github)"}
_TIMEOUT = 30
_TTL_ZIP = 6 * 60 * 60  # mesmo TTL que cvm_balanco.py/cvm_dre.py/cvm_dfc.py já usavam pros seus DataFrames - so' se aplica ao caminho de SUCESSO (ver correcao 2026-12-10 acima)
_COOLDOWN_FALHA_ZIP_S = 10 * 60  # mesmo valor de _COOLDOWN_FALHA_S em data/research/__init__.py - falha confirmada nao trava o proximo acesso por 6h, so' por 10min
_URL_ITR = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/ITR/DADOS/itr_cia_aberta_{ano}.zip"


@st.cache_resource(show_spinner=False)
def _cooldown_falha_zip() -> CooldownPorChave:
    """st.cache_resource = 1 instância por processo do servidor,
    sobrevive entre reruns/sessões (mesmo padrão de
    data/research/__init__.py:_cooldown_coleta) - precisa ser mutável e
    compartilhada entre chamadas, por isso não pode ser st.cache_data
    (que serializa/copia o valor a cada leitura, perdendo mutações)."""
    return CooldownPorChave(_COOLDOWN_FALHA_ZIP_S)


def _baixar(url: str) -> bytes:
    """Chamada de rede de verdade - propaga exceção (NUNCA devolve
    None), pra `requisitar_com_retry` decidir o retry e pra
    `_baixar_zip_itr_bruto_sucesso` (cache_data) nunca cachear uma
    falha como se fosse um resultado válido."""
    r = requests.get(url, headers=_HEADERS, timeout=_TIMEOUT)
    r.raise_for_status()
    return r.content


@st.cache_data(ttl=_TTL_ZIP, show_spinner="baixando lote anual de demonstrações financeiras da CVM…")
def _baixar_zip_itr_bruto_sucesso(url: str) -> bytes:
    """Só é chamada quando vale a pena tentar a rede de novo (ver
    `baixar_zip_itr_bruto`, que checa o cooldown ANTES de chegar aqui).
    Cacheia SOMENTE o retorno de sucesso - se `requisitar_com_retry`
    esgotar as tentativas e relançar, st.cache_data não escreve nada no
    cache (ver docstring do módulo), então uma falha aqui nunca fica
    presa pelo _TTL_ZIP (6h)."""
    return requisitar_com_retry(
        lambda: _baixar(url), tentativas=2, espera_inicial_s=1.0,
        excecoes=(requests.exceptions.RequestException,),
    )


def baixar_zip_itr_bruto(url: str) -> bytes | None:
    """Bytes brutos do zip anual do ITR (CVM), cacheados por URL -
    compartilhado entre cvm_balanco.py/cvm_dre.py/cvm_dfc.py, que só
    trocam o nome do CSV extraído de dentro deste MESMO zip. None se o
    download falhar (fonte fora do ar, timeout etc. - depois de
    `requisitar_com_retry` esgotar as tentativas) OU se uma falha
    recente (há menos de `_COOLDOWN_FALHA_ZIP_S`) ainda estiver em
    cooldown (evita bater na rede de novo quando a fonte já se mostrou
    fora do ar há poucos minutos). Cada módulo chamador continua
    decidindo como reportar essa falha (seu próprio registrar_tentativa,
    seu próprio motivo) - isso não muda aqui."""
    cooldown = _cooldown_falha_zip()
    if cooldown.em_cooldown(url):
        return None
    try:
        return _baixar_zip_itr_bruto_sucesso(url)
    except Exception:
        cooldown.marcar_tentativa(url)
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

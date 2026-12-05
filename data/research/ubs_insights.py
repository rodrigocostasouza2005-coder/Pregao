# -*- coding: utf-8 -*-
"""Coletor do UBS CIO Insights (conteúdo público, boletim diário "House
View" do Chief Investment Office, publicado em
ubs.com/global/en/wealthmanagement/insights/chief-investment-office/
house-view/daily).

Investigação real (04/12/2026, deste ambiente - rede disponível, missão
"Fase 2 - cobertura de research" após auditoria de 2026-12-03, ver
docs/auditoria-expansao-cobertura-research-20261203.md item 9 - esta
investigação estava marcada como INCOMPLETA desde 12/11/2026, nunca um
veredito final de bloqueio). O research institucional completo da UBS
(sell-side, rating/preço-alvo por ativo, via UBS Neo/portal de research)
é distribuído só a cliente autenticado - NÃO é o que este coletor lê. O
banco também publica, sem login, um boletim diário próprio do "Chief
Investment Office" (confirmado com conteúdo real e atual: "Fundamentals
remain constructive as markets face tests", 30/11/2026, e "AI encryption
warnings reinforce cybersecurity's long-term appeal", 04/12/2026 - mesmo
dia desta investigação) - mais próximo de comentário diário de mercado do
que de cobertura formal de 1 ação. Este coletor NUNCA chama isso de "UBS
Research" por esse motivo (mesma distinção já documentada pros outros
bancos globais - ver docstring de data/research/jpmorgan.py).

O QUE RESOLVEU A INVESTIGAÇÃO ANTERIOR (12/11/2026 - "sitemap multi-país
não analisado por completo no orçamento daquela rodada"): o índice raiz
(https://www.ubs.com/sitemap.xml) lista um <sitemap> por país/idioma (ex:
global/en.sitemap.xml, ch/de.sitemap.xml, br/pt.sitemap.xml - não um
único sitemap gigante) - "global/en.sitemap.xml" (confirmado real, ~4MB,
1478 URLs sob /wealthmanagement/insights/) é o relevante aqui (hub
editorial em inglês, mesmo escopo que os outros bancos globais já
cobertos). Esse sitemap filho NÃO tem nenhuma tag <lastmod> (confirmado:
0 ocorrências no arquivo real baixado nesta investigação) - essa é a raiz
real do "não foi possível confirmar recência" documentado em 12/11/2026,
não um parser com bug. A solução: o boletim diário usa um slug
data-codificado (".../daily/<ano>/latest-DDMMYYYY.html") - a data vem do
PRÓPRIO slug (nunca inventada), cruzada e confirmada com o `dateModified`
real do bloco ld+json (@type Article) de cada página (idêntico nas 2
páginas testadas: slug "latest-04122026" == dateModified "2026-12-04...";
slug "latest-30112026" == dateModified "2026-11-30..."). `datePublished`
do mesmo bloco é sempre `null` nas páginas testadas - por isso a data
final usa `dateModified` (real, só não é necessariamente o instante exato
da publicação original - mesma ressalva já documentada em
data/research/bankofamerica.py), com fallback pro slug só se a página não
trouxer `dateModified` (nenhuma amostra testada caiu nesse caso).

SITEMAP hardcoded direto no filho conhecido (mesmo padrão de
jpmorgan.py/morgan_stanley.py - não resolve o índice raiz a cada chamada,
só usa a URL filha já descoberta e documentada aqui).

robots.txt de www.ubs.com (grupo "User-agent: *") NÃO bloqueia
"/global/en/wealthmanagement/insights/" nem "/global/en.sitemap.xml" - os
Disallow existentes (ex: /*researchacademy, /*investment-bank/
ib-conferences, /*content/dam/ubs) não colidem com esse caminho
(confirmado lendo o robots.txt real nesta investigação).

LIMITAÇÃO conhecida e documentada: 2 dos 485 slugs reais sob o prefixo de
house-view/daily não bateram o padrão DDMMYYYY esperado (ex:
"latest-310826.html", 6 dígitos em vez de 8) - são ignorados (nunca
inventa uma data pra eles), mesmo princípio de
data/research/bankofamerica.py:_candidatos_do_sitemap (sem data real, não
entra)."""

import json
import re
from datetime import date
from urllib.parse import urlparse
from xml.etree import ElementTree as ET

import requests  # noqa: F401 - mantido pra tests/test_research_ubs_insights.py
# poder patchar ubs_mod.requests.get (mesmo objeto global usado por
# base.coletar_via_sitemap/testar_conexao_url).

from .base import coletar_via_sitemap, permitido, testar_conexao_url

SITEMAP_URL = "https://www.ubs.com/global/en.sitemap.xml"
_NOME_CASA = "UBS CIO Insights"
_SITEMAP_TIMEOUT = 25  # sitemap real tem ~4MB, o maior deste modulo
_PAGINA_TIMEOUT = 10
_ORCAMENTO_TOTAL_S = 20
_MAX_ITENS = 8

_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
_CAMINHO_PREFIXO = (
    "/global/en/wealthmanagement/insights/chief-investment-office/house-view/daily/"
)
_SLUG_DATA = re.compile(r"latest-(\d{2})(\d{2})(\d{4})\.html$")
_TICKER = re.compile(r"\b([A-Z]{4}\d{1,2})\b")

_ultimo_motivo_falha = None


def motivo_ultima_falha() -> str | None:
    return _ultimo_motivo_falha


def _data_do_slug(caminho: str) -> str | None:
    """YYYY-MM-DD extraído do nome do arquivo (.../latest-DDMMYYYY.html) -
    None se o slug não bater o padrão esperado (nunca inventa, ver
    docstring do módulo sobre os 2 slugs reais fora do padrão)."""
    m = _SLUG_DATA.search(caminho)
    if not m:
        return None
    d, mo, y = m.groups()
    try:
        return date(int(y), int(mo), int(d)).isoformat()
    except ValueError:
        return None


def _candidatos_do_sitemap(conteudo: bytes) -> list:
    """(data_do_slug, loc) dos boletins diários do CIO House View no
    sitemap, mais recentes primeiro pela data codificada no próprio slug
    (o sitemap real não tem <lastmod>, ver docstring do módulo) - [] se
    nada bater o filtro ou tiver uma data válida no slug (nunca inventa
    candidato)."""
    root = ET.fromstring(conteudo)
    candidatos = []
    for url in root.findall("sm:url", _NS):
        loc_el = url.find("sm:loc", _NS)
        if loc_el is None or not loc_el.text:
            continue
        loc = loc_el.text.strip()
        caminho = urlparse(loc).path
        if not caminho.startswith(_CAMINHO_PREFIXO):
            continue
        data_slug = _data_do_slug(caminho)
        if not data_slug:
            continue  # sem data real no slug, nao entra
        candidatos.append((data_slug, loc))
    candidatos.sort(key=lambda c: c[0], reverse=True)
    return candidatos


def _autor_do_node(node: dict) -> str:
    autores = node.get("author")
    if isinstance(autores, list) and autores:
        primeiro = autores[0]
        return (primeiro.get("name") or "").strip() if isinstance(primeiro, dict) else ""
    if isinstance(autores, dict):
        return (autores.get("name") or "").strip()
    return ""


def _item(html: str, loc: str, lastmod: str) -> dict | None:
    """Metadado real extraído do bloco ld+json @type Article da página
    (headline + dateModified, ver docstring do módulo) - None se a página
    não tiver um nó Article com headline (nunca inventa). `lastmod` aqui é
    a data extraída do SLUG (ver _candidatos_do_sitemap) - usada só como
    fallback se a página não trouxer dateModified (nenhuma amostra
    testada caiu nesse caso, mas o fallback existe por segurança)."""
    blocos = re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", html, re.S)
    node = None
    for bloco in blocos:
        try:
            dados = json.loads(bloco)
        except json.JSONDecodeError:
            continue
        if isinstance(dados, dict) and str(dados.get("@type", "")).lower() == "article":
            node = dados
            break
    if node is None:
        return None
    titulo = (node.get("headline") or "").strip()
    if not titulo:
        return None
    data_mod = node.get("dateModified")
    data_final = str(data_mod)[:10] if data_mod else lastmod
    if not data_final:
        return None
    tickers = sorted(set(_TICKER.findall(titulo.upper())))
    return {
        "casa": _NOME_CASA,
        "titulo": titulo,
        "data": data_final,
        "autor": _autor_do_node(node),
        "tipo": "ACOES" if tickers else "MACRO",
        "setor": "",
        "tickers": tickers,
        "link": loc,
    }


def testar_conexao(timeout: float = 5) -> tuple:
    """So testa se o sitemap responde - usado pelo painel DIAGNOSTICO DE
    FONTES. Retorna (ok, detalhe)."""
    return testar_conexao_url(SITEMAP_URL, permitido, timeout)


def obter_relatorios() -> list | None:
    """Boletins diários públicos recentes do UBS CIO House View. None se o
    sitemap falhar ou nenhum candidato puder ser lido; [] se o sitemap
    respondeu sem nenhum boletim no momento.

    Orquestracao via base.coletar_via_sitemap (mesmo padrao de
    jpmorgan.py/morgan_stanley.py/bankofamerica.py) - so'
    `_candidatos_do_sitemap`/`_item` continuam especificos desta casa
    (usa `lastmod` como FALLBACK da data - ver docstring do modulo - por
    isso `passar_lastmod_ao_parser=True`)."""
    global _ultimo_motivo_falha
    itens, motivo = coletar_via_sitemap(
        sitemap_url=SITEMAP_URL,
        candidatos_do_sitemap=_candidatos_do_sitemap,
        parser_item=_item,
        permitido_fn=permitido,
        passar_lastmod_ao_parser=True,
        sitemap_timeout=_SITEMAP_TIMEOUT,
        pagina_timeout=_PAGINA_TIMEOUT,
        orcamento_total_s=_ORCAMENTO_TOTAL_S,
        max_itens=_MAX_ITENS,
        descricao_esperada="com o bloco ld+json esperado",
        log_prefixo="ubs_insights",
    )
    _ultimo_motivo_falha = motivo
    return itens

# -*- coding: utf-8 -*-
"""Modulo 3 (Morning Call Editor) - ponte ENTRE o Earnings Reviewer
(reviewer.py) e a sintese editorial do Morning Call.

--- Por que uma ponte separada em vez de editar o Morning Call direto ---

Em 2026-10-22, enquanto este modulo era construido, uma outra sessao
estava reconstruindo ATIVAMENTE a UX de ui/morning_call_tab.py (e por
extensao a forma como jobs/morning_call.py expoe conteudo estruturado -
ver data/morning_call_editorial.py:montar_edicao). Editar esses arquivos
"ás ciegas" em paralelo arriscava um conflito de merge grande e silencioso
sem nenhum ganho real agora. Este modulo fez, naquele momento, so' a
parte que NAO dependia do resultado dessa reconstrucao: transforma 1
nota do Earnings Reviewer (reviewer.montar_nota_br/montar_nota_internacional)
numa CHAMADA EDITORIAL pronta (titulo + resumo factual + link pra fonte),
no MESMO formato de bullet que jobs/morning_call.py:_linhas_noticias ja
usa ("- texto — link").

--- Integracao ligada (2026-12-02) --------------------------------------

Auditoria de 2026-12-01 (docs/auditoria-morning-call-cvm-calendario-20261201.md,
achado 2.1) confirmou que a UX havia estabilizado desde 2026-10-22 e que o
passo documentado abaixo nunca tinha sido escrito. `notas_earnings_do_dia`
(função nova, fim deste arquivo) é o que falta pra fazer: dado uma lista de
tickers e uma data, descobre quem protocolou resultado (ITR/DFP) NAQUELE
DIA na CVM (`data/cvm.py:obter_documentos_cvm`, campo `tipo == "RESULTADOS"`
e `data` == dia pedido) e monta a nota de cada um via `reviewer.montar_nota_br`.
Fica AQUI (não em jobs/morning_call.py nem em data/morning_call_editorial.py)
porque os dois consumidores (e-mail e PDF) precisam da MESMA lógica de "quem
publicou no dia", e jobs/morning_call.py já importa de
data/morning_call_editorial.py - uma função nova em qualquer um dos dois
criaria import circular pro outro.

Escopo de "quando" (decisão de produto, documentada na PR que ligou isto):
CONSERVADOR - só resultado protocolado no PRÓPRIO dia da edição (mesmo
princípio de "hoje é hoje" que AGENDA DE HOJE/jobs/morning_call.py:_eventos_hoje
já usa), não uma janela de 24-48h. Motivo: `Data_Entrega` da CVM só tem
granularidade de DIA (sem horário - ver data/cvm.py:_parse_data), então
"últimas 24h" de verdade não é computável com precisão; uma janela de
48h também exigiria deduplicar contra a edição anterior (ela já teria
publicado a mesma nota ontem), lógica que não existe hoje em nenhuma
seção do Morning Call e que esta integração deliberadamente não introduz.

Consumidores reais (ambos tratam [] como "nenhum resultado hoje" - nunca
geram texto genérico/vazio nesse caso):
- jobs/morning_call.py:montar_morning_call, seção "5. EMPRESAS E SETORES"
  (texto do e-mail) - chama `notas_earnings_do_dia` + `montar_chamadas_editoriais`
  + `chamada_para_bullet`, do MESMO jeito que `_linhas_noticias` já faz.
- data/morning_call_editorial.py:montar_edicao, seção "empresas"/"cards"
  (PDF anexo) - mesmas notas, convertidas num card no formato que
  jobs/morning_call_pdf.py já sabe renderizar (_item_fato).

Nunca inventa numero: cada chamada e' só os fatos já calculados pelo
Earnings Reviewer (receita/lucro + variação a/a e t/t quando disponíveis)
mais, no máximo, 1 interpretação já marcada [INTERPRETAÇÃO] pelo próprio
reviewer.py - nunca uma nova."""

from datetime import date as _date

from data.cvm import obter_documentos_cvm
from data.earnings.reviewer import montar_nota_br


def _escala_para_unidade(escala_moeda: str | None) -> float:
    return {"MIL": 1_000.0, "MILHAO": 1_000_000.0}.get((escala_moeda or "").upper(), 1.0)


def _fmt_moeda(valor: float | None, moeda: str | None, escala_moeda: str | None = None) -> str:
    if valor is None:
        return "indisponível"
    absoluto = valor * _escala_para_unidade(escala_moeda)
    simbolo = {"REAL": "R$", "USD": "US$"}.get((moeda or "").upper(), f"{moeda or ''} ")
    grandeza = abs(absoluto)
    if grandeza >= 1e9:
        texto = f"{grandeza / 1e9:.1f} bi"
    elif grandeza >= 1e6:
        texto = f"{grandeza / 1e6:.1f} mi"
    else:
        texto = f"{grandeza:,.0f}".replace(",", ".")
    sinal = "-" if absoluto < 0 else ""
    return f"{sinal}{simbolo}{texto}"


def _fmt_variacao(pct: float | None, rotulo: str) -> str | None:
    if pct is None:
        return None
    direcao = "alta" if pct > 0.05 else ("queda" if pct < -0.05 else "estabilidade")
    return f"{direcao} de {abs(pct):.1f}% {rotulo}"


def montar_chamada_editorial(nota: dict) -> dict | None:
    """1 chamada editorial a partir de 1 nota do Earnings Reviewer.
    None quando a nota nao estiver disponivel (reviewer.py ja devolveu
    disponivel=False) - a ausencia de resultado nunca gera chamada
    generica/vazia."""
    if not nota.get("disponivel"):
        return None

    receita = nota.get("metricas", {}).get("receita_liquida", {})
    lucro = nota.get("metricas", {}).get("lucro_liquido_consolidado") \
        or nota.get("metricas", {}).get("lucro_liquido_controladora") or {}
    moeda, escala = nota.get("moeda"), nota.get("escala_moeda")

    empresa = nota.get("empresa") or nota["ticker"]
    titulo = f"{empresa} ({nota['ticker']}): resultado do {nota['periodo_label']}"

    fatos = []
    if receita.get("atual") is not None:
        variacoes = [v for v in (
            _fmt_variacao(receita.get("yoy_variacao_pct"), "a/a"),
            _fmt_variacao(receita.get("qoq_variacao_pct"), "t/t"),
        ) if v]
        sufixo = f" ({'; '.join(variacoes)})" if variacoes else ""
        fatos.append(f"receita líquida de {_fmt_moeda(receita['atual'], moeda, escala)}{sufixo}")
    if lucro.get("atual") is not None:
        variacoes = [v for v in (
            _fmt_variacao(lucro.get("yoy_variacao_pct"), "a/a"),
            _fmt_variacao(lucro.get("qoq_variacao_pct"), "t/t"),
        ) if v]
        sufixo = f" ({'; '.join(variacoes)})" if variacoes else ""
        fatos.append(f"lucro líquido de {_fmt_moeda(lucro['atual'], moeda, escala)}{sufixo}")

    if not fatos:
        return None  # nenhum numero disponivel - nunca gera chamada so' com o titulo

    resumo = "; ".join(fatos) + "."
    fonte = (nota.get("fontes") or [{}])[0]
    return {
        "ticker": nota["ticker"], "titulo": titulo, "resumo": resumo,
        "interpretacao": (nota.get("interpretacoes") or [None])[0],
        "link": fonte.get("url"), "fonte_nome": fonte.get("nome"),
        "periodo_label": nota["periodo_label"],
    }


def montar_chamadas_editoriais(notas: list) -> list:
    """Filtra/monta chamadas pra uma lista de notas - mantem so' as
    disponiveis e com pelo menos 1 numero (ver montar_chamada_editorial).
    Ordem preservada (quem chama decide a prioridade editorial)."""
    chamadas = [montar_chamada_editorial(nota) for nota in notas]
    return [c for c in chamadas if c is not None]


def chamada_para_bullet(chamada: dict) -> str:
    """Bullet no MESMO formato de jobs/morning_call.py:_linhas_noticias
    ("- texto — link") - usado na secao EMPRESAS E SETORES do e-mail
    (ver docstring do modulo pra integracao completa)."""
    texto = f"{chamada['titulo']}: {chamada['resumo']}"
    return f"- {texto}" + (f" — {chamada['link']}" if chamada.get("link") else "")


def _trimestre_da_data_referencia(data_referencia) -> tuple | None:
    """(ano, trimestre) a partir da `data_referencia` de 1 documento tipo
    RESULTADOS da CVM (ver data/cvm.py:obter_documentos_cvm) - pra esse
    tipo de documento ela e' sempre o FIM do trimestre/exercicio
    reportado (31/03, 30/06, 30/09 ou 31/12 - nunca outra data), nunca um
    valor arbitrario. None se vier ausente/ilegivel - nunca adivinha."""
    if not data_referencia:
        return None
    try:
        data_ref = _date.fromisoformat(str(data_referencia)[:10])
    except ValueError:
        return None
    return data_ref.year, (data_ref.month + 2) // 3


def notas_earnings_do_dia(tickers, hoje) -> list:
    """Notas do Earnings Reviewer (`reviewer.montar_nota_br`) pros
    tickers, dentre os informados, que protocolaram resultado (ITR/DFP)
    NAQUELE DIA na CVM (`data/cvm.py:obter_documentos_cvm`, tipo
    "RESULTADOS", campo `data` == `hoje`) - ver docstring do modulo pra
    por que o escopo e' "so' hoje" (nao 24-48h) e por que esta funcao
    fica aqui em vez de em jobs/morning_call.py ou
    data/morning_call_editorial.py.

    [] quando nenhum ticker protocolou resultado em `hoje` - caso normal
    na maioria dos dias, nunca um erro. Falha ao consultar 1 ticker
    (fonte CVM fora do ar pra ele, DRE indisponivel) so' pula esse
    ticker - mesmo espirito de "falha de 1 fonte nunca derruba a edicao
    inteira" usado no resto do Morning Call; nunca lanca excecao pro
    chamador."""
    dia_isoformat = hoje.isoformat()
    notas = []
    for ticker in tickers:
        try:
            documentos = obter_documentos_cvm(ticker)
        except Exception as exc:
            print(f"[earnings.editorial] documentos CVM de {ticker} indisponíveis: {type(exc).__name__}: {exc}")
            continue
        if not documentos:
            continue
        doc_resultado = next(
            (d for d in documentos
             if d.get("tipo") == "RESULTADOS" and str(d.get("data") or "")[:10] == dia_isoformat),
            None,
        )
        if doc_resultado is None:
            continue
        periodo = _trimestre_da_data_referencia(doc_resultado.get("data_referencia"))
        if periodo is None:
            continue
        ano, trimestre = periodo
        try:
            nota = montar_nota_br(ticker, ano, trimestre)
        except Exception as exc:
            print(f"[earnings.editorial] nota de {ticker} ({ano}T{trimestre}) indisponível: {type(exc).__name__}: {exc}")
            continue
        notas.append(nota)
    return notas

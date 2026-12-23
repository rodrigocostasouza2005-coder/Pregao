# -*- coding: utf-8 -*-
"""Exportação institucional da análise de um ticker para .xlsx nativo
(missão 2026-12-04, Fase 5 de "Research & Valuation como plataforma
institucional" - Fase 1/auditoria em
docs/auditoria-exportacao-excel-viabilidade-20261203.md, leia-a antes de
tocar neste módulo).

ESCOPO DESTA RODADA (decisão consciente, não esquecimento): só
EXPORTAÇÃO. Reimportar o .xlsx editado de volta pro modelo NÃO é
implementado aqui - a auditoria (seção 4 do documento acima) já mapeou
que importar de volta levanta o mesmo risco já materializado no
incidente real do ClassificacaoProduto (TVB Radar, 2026-11-25): aceitar
e escrever um valor editado por fora sem validação de schema/faixa e
sem confirmação explícita pode corromper premissa real silenciosamente
(preço-alvo errado que não quebra, só mente). Quando essa fase for
desenhada, os 4 requisitos já levantados na auditoria (validação de
schema, validação de tipo/faixa, confirmação explícita de diff antes de
escrever, rastreabilidade de origem) são pré-requisito, não "nice to
have".

8 das 10 abas mapeadas pela auditoria têm dado real hoje - são as 8
implementadas abaixo. "Demonstrações Financeiras" (precisa de parser de
DRE/Balanço estruturado, que não existe em data/) e "Comparáveis"
(precisa de módulo de múltiplos entre pares, que também não existe) NÃO
são implementadas - dependem de módulos de uma fase futura.

LIMITAÇÃO REAL DE FÓRMULA NATIVA (confirmada nesta implementação, não só
hipótese da auditoria): testado contra o openpyxl 3.1.5 realmente
instalado neste projeto - o modelo de objeto `Cell` (ver
openpyxl/cell/cell.py, __slots__) só tem UM slot de valor (`_value`);
quando esse valor é uma fórmula, o writer (openpyxl/cell/_writer.py)
sempre grava o elemento `<v>` da célula VAZIO - não existe, na API
pública do openpyxl, nenhum parâmetro que aceite "fórmula + valor em
cache" ao mesmo tempo numa única atribuição de célula. A saída adotada
aqui (ver `_patchear_valores_em_cache` abaixo) é a mesma usada por quem
precisa deste recurso em outros projetos Python: grava o workbook
normalmente (toda fórmula sai com `<v></v>` vazio, que é exatamente a
tag que o Excel recalcula ao abrir - `fullCalcOnLoad` também é ligado,
reforçando esse recálculo automático) e, antes de devolver os bytes,
reabre o .xlsx como ZIP/XML e injeta o texto do valor já calculado pelo
Python dentro da tag `<v>` vazia correspondente a cada fórmula marcada.
Resultado real testado (ver tests/test_export_excel.py e a validação
manual via `python -m jobs.export_excel`): abrir o arquivo gerado com
`openpyxl.load_workbook(caminho, data_only=True)` mostra o valor certo
IMEDIATAMENTE, sem precisar que nenhum motor de cálculo rode primeiro -
e `data_only=False` mostra a fórmula de verdade, editável no Excel.

CONVENÇÃO DE ESCALA PERCENTUAL (achado real lendo data/prices.py antes
de formatar qualquer célula - evita o erro clássico de dividir/
multiplicar por 100 duas vezes): roe/margem_liquida/margem_operacional/
margem_ebitda/dividend_yield/receita_yoy_pct/lucro_yoy_pct/upside_pct
(data/prices.py:obter_indicadores, data/coordenador_central/dcf.py) já
vêm em PONTOS PERCENTUAIS (30.27 significa 30,27%) - para essas,
formatamos com um formato numérico LITERAL (`0.00"%"`, sem o tipo
percentual nativo do Excel, que multiplicaria por 100 de novo). Já
wacc/g_terminal/crescimento_fcf_*/payout_ratio (data/coordenador_central/
dcf.py, data/coordenador_central/premissas_automaticas.py) são FRAÇÃO
DECIMAL (0.12 = 12%) - essas usam o formato percentual nativo do Excel
(`0.00%`), que já faz a conversão de exibição sem alterar o valor
armazenado (é o mesmo valor que as fórmulas de DCF precisam para fazer
`(1+wacc)` corretamente).

RASTREABILIDADE (decisão de padrão, documentada aqui por não haver
bloqueio técnico nenhum - ver seção 6 da auditoria): cada aba tem um
banner no topo citando o módulo/função-fonte + o instante da exportação;
tabelas com fonte heterogênea por linha (Research das Casas) ganham uma
coluna "Fonte/Link" própria; a aba Premissas do Valuation (onde a
origem de cada número pesa mais, por alimentar fórmulas de DCF) ganha
comentário de célula por campo. A aba "Notas e Fontes" (9ª aba, não é
uma das 8 pedidas - é documentação do arquivo) resume tudo isso de novo
num só lugar.

NUNCA preenchido com valor fictício: todo campo ausente é célula vazia
ou o texto "Não disponível" (constante `NAO_DISPONIVEL` abaixo) - nunca
um número inventado. Ver `_preencher_premissas`/`_preencher_dcf` para o
caso mais sensível (DCF bloqueado, ex.: banco sem FCF reportado -
degrada pra uma mensagem explícita, nunca escreve fórmula sobre célula
vazia, o que abriria com erro #VALUE! no Excel)."""
from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime, timezone

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.workbook.properties import CalcProperties

import config
from data.coordenador_central import premissas_automaticas
from data.coordenador_central.dcf import CENARIOS, calcular_dcf, calcular_sensibilidade_dcf
from data.earnings.reviewer import SETORES_PLANO_CONTAS_INCOMPATIVEL
from data.prices import obter_fundamentos_avancados, obter_historico, obter_indicadores
from data.radar import linha_valuation
from data.research.comparador import montar_relatorio_comparativo
from data.seguranca_planilha import texto_seguro_formula

NAO_DISPONIVEL = "Não disponível"
AUTOR_COMENTARIO = "PREGÃO"


def _sanitizar_texto_externo(valor):
    """Aplica a mitigação de injeção de fórmula CSV/Excel
    (`data/seguranca_planilha.py:texto_seguro_formula`, mesma lógica já
    usada em `ui/usuarios_tab.py` pro CSV de e-mails) nos campos de
    TEXTO deste módulo que vêm de fonte EXTERNA - resumo gerado pelo
    Comitê de Especialistas/IA (`_preencher_resumo_executivo`) e nome/
    recomendação/projeção/link de casas de research
    (`_preencher_research`) - ver achado ALTO da auditoria
    docs/auditoria-carteira-usuarios-excel-refresh-20261210.md, seção 1.

    Nunca aplicado a número/None/bool: só texto pode carregar um prefixo
    de fórmula, e `valor is None`/numérico já segue pro fallback
    `NAO_DISPONIVEL` ou pro formato numérico nativo sem passar por
    aqui - sanitizar um número o transformaria em string sem motivo."""
    if valor is None or isinstance(valor, (int, float)):
        return valor
    return texto_seguro_formula(valor)


# ============================================================
# Nomes das abas (constantes - usadas também nas fórmulas entre abas,
# que no Excel precisam do nome entre aspas simples por ter espaço).
# ============================================================
ABA_RESUMO = "Resumo Executivo"
ABA_HISTORICO = "Dados Históricos"
ABA_INDICADORES = "Indicadores Fundamentalistas"
ABA_RESEARCH = "Research das Casas"
ABA_PREMISSAS = "Premissas do Valuation"
ABA_DCF = "DCF"
ABA_CENARIOS = "Cenários"
ABA_SENSIBILIDADE = "Sensibilidade"
ABA_NOTAS = "Notas e Fontes"

# Período de histórico de preços exportado (1 ano, diário) - mesmo
# rótulo já usado em ui/analises_tab.py/config.PERIODOS_GRAFICO; é o
# período mais usado nas telas do terminal, equilíbrio entre contexto
# (um ano completo) e tamanho do arquivo (~250 linhas).
_PERIODO_HISTORICO_EXPORTADO = "1A"

# Linhas fixas da aba Premissas do Valuation - usadas tanto pra escrever
# quanto pra montar as referências de fórmula das abas DCF/Cenários/
# Sensibilidade. Mudar um valor aqui exige revisar as fórmulas que
# apontam pra essas linhas nas outras abas (ver _preencher_dcf).
PREM_LINHA_FCF = 4
PREM_LINHA_WACC = 5
PREM_LINHA_G_TERMINAL = 6
PREM_LINHA_G_OTIMISTA = 7
PREM_LINHA_G_BASE = 8
PREM_LINHA_G_PESSIMISTA = 9
PREM_LINHA_DIVIDA = 10
PREM_LINHA_ACOES = 11
PREM_LINHA_MOEDA = 12
PREM_LINHA_METODO_WACC = 13
PREM_LINHA_CLASSIFICACAO_G = 14
PREM_LINHA_DATA_BASE = 15
PREM_LINHA_FONTE = 16
PREM_LINHA_PRECO_ATUAL = 17

_COL_VALOR = "B"

# Cenários do DCF, em colunas fixas na aba DCF/Cenários (ordem de
# leitura: base primeiro - é o cenário citado em todo o resto do app -
# depois otimista/pessimista).
_COLUNA_CENARIO = {"base": "B", "otimista": "C", "pessimista": "D"}
_ROTULO_CENARIO = {"base": "BASE", "otimista": "OTIMISTA", "pessimista": "PESSIMISTA"}

# Linhas fixas da aba DCF (replica ano-a-ano a mesma matemática de
# data/coordenador_central/dcf.py:calcular_dcf, como fórmula nativa).
DCF_LINHA_CRESCIMENTO = 4
DCF_LINHA_WACC = 5
DCF_LINHA_G_TERMINAL = 6
DCF_LINHA_PRECO_ATUAL = 7
DCF_LINHA_ANO_INICIO = 10  # anos 1..5 -> linhas 10..14
DCF_LINHA_VP_INICIO = 16   # VP ano 1..5 -> linhas 16..20
DCF_LINHA_VP_FLUXOS = 21
DCF_LINHA_VALOR_TERMINAL = 22
DCF_LINHA_VP_TERMINAL = 23
DCF_LINHA_VALOR_EMPRESA = 24
DCF_LINHA_DIVIDA = 25
DCF_LINHA_PATRIMONIO = 26
DCF_LINHA_ACOES = 27
DCF_LINHA_PRECO_ALVO = 28
DCF_LINHA_UPSIDE = 29


# ============================================================
# Estilos
# ============================================================
_COR_BANNER_FUNDO = "2B2B2B"
_COR_BANNER_TEXTO = "D9D9D9"
_COR_CABECALHO_FUNDO = "1F3864"
_COR_CABECALHO_TEXTO = "FFFFFF"
_COR_EDITAVEL_FUNDO = "FFF2CC"
_COR_EDITAVEL_BORDA = "BF8F00"
_COR_CALCULADO_FUNDO = "F2F2F2"
_COR_DESTAQUE_FUNDO = "E2EFDA"
_COR_ALERTA_TEXTO = "C00000"

FONTE_BANNER = Font(italic=True, size=9, color=_COR_BANNER_TEXTO)
FILL_BANNER = PatternFill("solid", fgColor=_COR_BANNER_FUNDO)
FONTE_CABECALHO = Font(bold=True, color=_COR_CABECALHO_TEXTO)
FILL_CABECALHO = PatternFill("solid", fgColor=_COR_CABECALHO_FUNDO)
FILL_EDITAVEL = PatternFill("solid", fgColor=_COR_EDITAVEL_FUNDO)
BORDA_EDITAVEL = Border(*(Side(style="thin", color=_COR_EDITAVEL_BORDA) for _ in range(4)))
FILL_CALCULADO = PatternFill("solid", fgColor=_COR_CALCULADO_FUNDO)
FILL_DESTAQUE = PatternFill("solid", fgColor=_COR_DESTAQUE_FUNDO)
FONTE_DESTAQUE = Font(bold=True)
FONTE_ALERTA = Font(color=_COR_ALERTA_TEXTO, italic=True)
FONTE_TITULO_SECAO = Font(bold=True, size=11)

_FMT_PERCENT_FRACAO = "0.00%"
_FMT_PERCENT_PONTOS = '0.00"%"'
_FMT_NUMERO_2 = "#,##0.00"
_FMT_NUMERO_0 = "#,##0"
_FMT_DATA = "DD/MM/YYYY"


def _ref(aba: str, celula: str) -> str:
    """Referência absoluta entre abas pra uma célula de coluna ÚNICA
    letra (ex.: "B28") - todas as referências cruzadas deste módulo são
    assim. Aspas simples no nome da aba porque todas têm espaço/acento,
    o que o Excel exige."""
    coluna, linha_num = celula[0], celula[1:]
    return f"'{aba}'!${coluna}${linha_num}"


def _celula_ref(aba: str, linha: int, coluna: str = _COL_VALOR) -> str:
    return f"'{aba}'!${coluna}${linha}"


def _simbolo_moeda(moeda) -> str:
    codigo = str(moeda or "").strip().upper()
    if codigo in ("BRL", "REAL", "REAIS", "R$"):
        return "R$"
    if codigo in ("USD", "US$", "DOLAR", "DÓLAR"):
        return "US$"
    return codigo or "R$"


def _fmt_moeda(moeda) -> str:
    return f'"{_simbolo_moeda(moeda)}" #,##0.00'


def _banner(ws, texto: str, n_colunas: int = 6):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n_colunas)
    celula = ws.cell(row=1, column=1, value=texto)
    celula.font = FONTE_BANNER
    celula.fill = FILL_BANNER
    celula.alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 28


def _cabecalho_linha(ws, linha: int, rotulos: list, col_inicio: int = 1):
    for deslocamento, rotulo in enumerate(rotulos):
        celula = ws.cell(row=linha, column=col_inicio + deslocamento, value=rotulo)
        celula.font = FONTE_CABECALHO
        celula.fill = FILL_CABECALHO
        celula.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _rotulo_valor(ws, linha: int, rotulo: str, valor, numero_formato=None, editavel=False,
                   comentario: str | None = None, col_valor: str = "B"):
    """Linha padrão (rótulo em A, valor na coluna indicada) usada nas
    abas de card (Resumo/Indicadores/Premissas). `editavel` pinta
    fundo+borda âmbar (premissa que o usuário pode mudar no Excel);
    sem isso, fundo cinza claro só quando a célula é METADADO calculado
    (nunca aplicado indiscriminadamente - ver docstring do módulo)."""
    ws.cell(row=linha, column=1, value=rotulo).font = Font(bold=False)
    celula = ws[f"{col_valor}{linha}"]
    celula.value = valor
    if numero_formato:
        celula.number_format = numero_formato
    if editavel:
        celula.fill = FILL_EDITAVEL
        celula.border = BORDA_EDITAVEL
    if comentario:
        celula.comment = Comment(comentario, AUTOR_COMENTARIO)
    return celula


def _marcar_calculado(celula, comentario: str | None = None):
    celula.fill = FILL_CALCULADO
    if comentario:
        celula.comment = Comment(comentario, AUTOR_COMENTARIO)


# ============================================================
# Fórmula + valor em cache (ver docstring do módulo pra limitação real)
# ============================================================

def _formula(ws, cache: dict, coord: str, expressao: str, valor_cache=None, numero_formato=None):
    """Escreve uma fórmula nativa (`expressao` já com o "=" inicial) na
    célula `coord` de `ws`, e registra `valor_cache` (se não for None)
    pra injeção posterior via `_patchear_valores_em_cache` - sem essa
    injeção, a célula abriria em branco/0 até o Excel recalcular (ver
    docstring do módulo)."""
    celula = ws[coord]
    celula.value = expressao
    if numero_formato:
        celula.number_format = numero_formato
    if valor_cache is not None:
        cache.setdefault(ws.title, {})[coord] = valor_cache
    return celula


def _patchear_valores_em_cache(dados_xlsx: bytes, cache_por_aba: dict, ordem_abas: list) -> bytes:
    """Reabre os bytes de um .xlsx recém-salvo pelo openpyxl e injeta,
    dentro da tag `<v>` (vazia por padrão em toda célula de fórmula - ver
    docstring do módulo) de cada célula marcada em `cache_por_aba`, o
    texto do valor já calculado pelo Python. `ordem_abas` é a ordem em
    que as abas foram criadas no Workbook (openpyxl grava
    xl/worksheets/sheet1.xml, sheet2.xml... nessa mesma ordem - validado
    manualmente antes de depender disso, ver tests/test_export_excel.py)."""
    if not any(cache_por_aba.values()):
        return dados_xlsx
    entrada = zipfile.ZipFile(io.BytesIO(dados_xlsx))
    conteudo_por_arquivo = {info.filename: entrada.read(info.filename) for info in entrada.infolist()}
    infos = list(entrada.infolist())

    for indice, titulo in enumerate(ordem_abas):
        valores = cache_por_aba.get(titulo)
        if not valores:
            continue
        nome_arquivo = f"xl/worksheets/sheet{indice + 1}.xml"
        xml = conteudo_por_arquivo[nome_arquivo].decode("utf-8")
        for coord, valor in valores.items():
            padrao = re.compile(
                rf'(<c r="{re.escape(coord)}"[^>]*>)(<f>[^<]*</f>)(<v>)(</v>)(</c>)'
            )
            texto_valor = _num_para_xml(valor)
            xml, n = padrao.subn(
                lambda m: m.group(1) + m.group(2) + m.group(3) + texto_valor + m.group(4) + m.group(5),
                xml,
            )
            if n == 0:
                raise RuntimeError(
                    f"[export_excel] cache de fórmula não encontrou a célula {coord!r} "
                    f"na aba {titulo!r} ({nome_arquivo}) - fórmula/cache dessincronizados."
                )
        conteudo_por_arquivo[nome_arquivo] = xml.encode("utf-8")

    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in infos:
            zout.writestr(info, conteudo_por_arquivo[info.filename])
    return saida.getvalue()


def _num_para_xml(valor) -> str:
    numero = float(valor)
    # repr/str do Python não usa notação científica dentro da faixa de
    # qualquer grandeza monetária real deste projeto (<1e16) - OOXML
    # aceita o texto decimal puro em <v> pra célula numérica.
    texto = f"{numero:.10f}".rstrip("0").rstrip(".")
    return texto if texto not in ("", "-") else "0"


# ============================================================
# Orquestrador - busca o dado real (rede/Supabase) e monta o workbook
# ============================================================

def gerar_workbook_ticker(ticker: str, consolidado: dict | None = None) -> bytes:
    """Monta o workbook .xlsx completo pra `ticker` e devolve os bytes
    prontos pra download (nunca escreve em disco - mesmo padrão de
    jobs/morning_call_pdf.py:gerar_pdf).

    `consolidado` (opcional): resultado já carregado de
    data/coordenador_central/consolidacao.py:consolidar (via a análise
    mais recente do Comitê, persistida - ver
    ui/visao_360_tab.py:_carregar_comite) pra alimentar a aba Resumo
    Executivo sem disparar uma nova rodada do Comitê (cara, roda vários
    especialistas) só pra gerar uma planilha. Quando None/ausente, a aba
    Resumo Executivo mostra claramente que nenhuma análise do Comitê
    está disponível - nunca aciona o Comitê por conta própria."""
    ticker = (ticker or "").strip().upper()

    linha = None
    try:
        linha = linha_valuation(ticker)
    except Exception as exc:
        print(f"[export_excel] linha_valuation falhou pra {ticker}: {exc!r}")

    indicadores = None
    try:
        indicadores = obter_indicadores(ticker)
    except Exception as exc:
        print(f"[export_excel] obter_indicadores falhou pra {ticker}: {exc!r}")

    # obter_fundamentos_avancados (PR #408, 2026-12-04): EV/EBIT, cobertura
    # de juros, giro de ativos, FCO puro e CAGR de receita de 3 anos - MESMA
    # chamada que ui/visao_360_tab.py:_render_fundamentos já faz pra esse
    # ticker. Sem isso, o Excel exportado mostraria MENOS informação do que
    # a própria tela Visão 360 já mostra na tela (achado da revisão
    # independente da PR #409) - nunca aciona uma fonte nova, só repassa.
    fund_avancados = None
    try:
        fund_avancados = obter_fundamentos_avancados(ticker)
    except Exception as exc:
        print(f"[export_excel] obter_fundamentos_avancados falhou pra {ticker}: {exc!r}")

    historico_df = None
    try:
        historico_df = obter_historico(ticker, _PERIODO_HISTORICO_EXPORTADO)
    except Exception as exc:
        print(f"[export_excel] obter_historico falhou pra {ticker}: {exc!r}")

    relatorio_research = None
    try:
        relatorio_research = montar_relatorio_comparativo(ticker)
    except Exception as exc:
        print(f"[export_excel] montar_relatorio_comparativo falhou pra {ticker}: {exc!r}")

    premissas = premissas_automaticas.montar_premissas_dcf(ticker, linha or {})
    preco_atual = (linha or {}).get("preco")
    resultado_dcf = calcular_dcf(premissas, preco_atual=preco_atual)
    resultado_sensibilidade = calcular_sensibilidade_dcf(premissas, preco_atual=preco_atual)

    # ROIC vs Ke (PR #408, item 31 da auditoria de indicadores
    # fundamentalistas) - MESMOS insumos que ui/visao_360_tab.py usa:
    # ROIC trimestral do parecer do Market Researcher (só existe quando o
    # Comitê já analisou este ticker) + beta já lido por linha_valuation.
    # Zero fonte nova, zero fórmula nova - roic_vs_ke já deixa explícito
    # (via 'rotulo_ke') que é Ke (CAPM), nunca WACC completo.
    # 2026-12-22 (correção ROIC vs Ke, achado F3 da auditoria): ROIC em
    # base TTM, não mais o trimestral isolado - bases temporais
    # incompatíveis com Ke anual (ver docstring de roic_vs_ke em
    # data/coordenador_central/premissas_automaticas.py).
    analistas = ((consolidado or {}).get("pareceres_analistas") or {}).get("analistas") or []
    parecer_market_researcher = next((a for a in analistas if a.get("id") == "market_researcher"), None)
    indicadores_market_researcher = (parecer_market_researcher or {}).get("indicadores") or {}
    roic_ttm_pct = indicadores_market_researcher.get("roic_ttm_pct")
    roic_ttm_motivo = indicadores_market_researcher.get("roic_ttm_motivo")
    roic_ke = premissas_automaticas.roic_vs_ke(
        roic_ttm_pct, (linha or {}).get("beta"), roic_ttm_motivo=roic_ttm_motivo,
    )

    agora = datetime.now(timezone.utc)

    wb = Workbook()
    wb.remove(wb.active)
    cache_por_aba: dict = {}

    ordem_abas = [
        ABA_RESUMO, ABA_HISTORICO, ABA_INDICADORES, ABA_RESEARCH,
        ABA_PREMISSAS, ABA_DCF, ABA_CENARIOS, ABA_SENSIBILIDADE, ABA_NOTAS,
    ]
    abas = {nome: wb.create_sheet(nome) for nome in ordem_abas}

    _preencher_resumo_executivo(abas[ABA_RESUMO], ticker, consolidado, agora)
    _preencher_dados_historicos(abas[ABA_HISTORICO], ticker, historico_df, agora)
    _preencher_indicadores(abas[ABA_INDICADORES], ticker, indicadores, linha, fund_avancados, roic_ke, agora)
    _preencher_research(abas[ABA_RESEARCH], ticker, relatorio_research, agora)
    _preencher_premissas(abas[ABA_PREMISSAS], ticker, premissas, preco_atual, agora)
    _preencher_dcf(abas[ABA_DCF], abas[ABA_PREMISSAS], ticker, premissas, resultado_dcf, preco_atual,
                   cache_por_aba, agora)
    _preencher_cenarios(abas[ABA_CENARIOS], ticker, resultado_dcf, cache_por_aba, agora)
    _preencher_sensibilidade(
        abas[ABA_SENSIBILIDADE], ticker, premissas, resultado_sensibilidade, cache_por_aba, agora,
    )
    _preencher_notas(abas[ABA_NOTAS], ticker, agora)

    wb.calculation = CalcProperties(fullCalcOnLoad=True)

    buffer = io.BytesIO()
    wb.save(buffer)
    dados = _patchear_valores_em_cache(buffer.getvalue(), cache_por_aba, ordem_abas)
    return dados


# ============================================================
# Aba 1 - Resumo Executivo
# ============================================================

def _preencher_resumo_executivo(ws, ticker: str, consolidado: dict | None, agora: datetime):
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 90
    _banner(
        ws,
        "Fonte: Comitê de Especialistas (data/coordenador_central/consolidacao.py:consolidar), "
        f"análise mais recente persistida · Exportado em {agora.strftime('%d/%m/%Y %H:%M UTC')}",
        n_colunas=2,
    )
    linha = 3
    ws.cell(row=linha, column=1, value="TICKER").font = FONTE_TITULO_SECAO
    ws.cell(row=linha, column=2, value=ticker).font = FONTE_TITULO_SECAO
    linha += 2

    if not consolidado:
        ws.cell(row=linha, column=1, value="Status").font = Font(bold=True)
        celula = ws.cell(
            row=linha, column=2,
            value=f"{NAO_DISPONIVEL} — nenhuma análise do Comitê de Especialistas está persistida "
                  f"para {ticker} no momento desta exportação. Nenhum dado foi inventado; "
                  "execute o Comitê para este ticker (aba Comitê) e exporte novamente.",
        )
        celula.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[linha].height = 60
        return

    sinal = consolidado.get("sinal_comite") or {}
    confianca = consolidado.get("confianca") or {}

    _rotulo_valor(
        ws, linha, "Resumo executivo",
        _sanitizar_texto_externo(consolidado.get("resumo_executivo")) or NAO_DISPONIVEL,
    )
    ws[f"B{linha}"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[linha].height = 60
    linha += 2

    _cabecalho_linha(ws, linha, ["Campo", "Valor"])
    linha += 1
    campos = [
        ("Data da análise", sinal.get("data_analise") or NAO_DISPONIVEL),
        ("Confiança", confianca.get("categoria") if isinstance(confianca, dict) else confianca),
        ("Preço atual", sinal.get("preco_atual")),
        ("Preço-alvo (modelo)", sinal.get("preco_alvo_modelo")),
        ("Método do preço-alvo (modelo)", sinal.get("metodo_preco_alvo_modelo") or NAO_DISPONIVEL),
        ("Potencial (modelo, %)", sinal.get("upside_modelo_pct")),
        ("Preço-alvo (P/L setorial)", sinal.get("preco_alvo_pl_setorial")),
        ("Preço-alvo (consenso das casas)", sinal.get("preco_alvo_consenso")),
    ]
    for rotulo, valor in campos:
        if valor is None:
            valor = NAO_DISPONIVEL
        fmt = None
        if isinstance(valor, (int, float)) and "Preço" in rotulo:
            fmt = _fmt_moeda(sinal.get("moeda_preco_alvo_modelo"))
        elif isinstance(valor, (int, float)) and "%" in rotulo:
            fmt = _FMT_PERCENT_PONTOS
        _rotulo_valor(ws, linha, rotulo, valor, numero_formato=fmt)
        linha += 1

    linha += 1
    pontos_atencao = consolidado.get("pontos_atencao") or []
    ws.cell(row=linha, column=1, value="Pontos de atenção").font = FONTE_TITULO_SECAO
    linha += 1
    if not pontos_atencao:
        ws.cell(row=linha, column=2, value=NAO_DISPONIVEL)
        linha += 1
    else:
        for ponto in pontos_atencao:
            texto = ponto.get("texto") if isinstance(ponto, dict) else str(ponto)
            celula = ws.cell(row=linha, column=2, value=f"• {_sanitizar_texto_externo(texto)}")
            celula.alignment = Alignment(wrap_text=True, vertical="top")
            linha += 1

    linha += 1
    linha = _preencher_qualidade_e_reverse_dcf(ws, consolidado, linha)


# ============================================================
# Qualidade contábil (red flags) + margem de segurança + reverse DCF -
# missão "Visão 360 - expor dados ocultos" (2026-12-18). Os três já
# vêm calculados em consolidado['dcf_operacional']/['reverse_dcf'] (data/
# coordenador_central/fluxos.py) - esta função só EXIBE, mesma aba
# (Resumo Executivo, pedido explícito: "confirme se cabe numa aba
# existente... sem redesenhar a estrutura de abas"), nunca recalcula
# nada nem cria aba nova.
# ============================================================

def _preencher_qualidade_e_reverse_dcf(ws, consolidado: dict | None, linha: int) -> int:
    dcf_operacional = (consolidado or {}).get("dcf_operacional") or {}
    reverse_dcf = (consolidado or {}).get("reverse_dcf") or {}

    ws.cell(row=linha, column=1, value="Alertas de qualidade contábil").font = FONTE_TITULO_SECAO
    linha += 1
    aviso = ws.cell(
        row=linha, column=2,
        value="Sinal de qualidade de DADO/CONTÁBIL (lucro vs. caixa, cobertura de juros, CAPEX "
              "estrutural) — NUNCA uma recomendação de compra ou venda.",
    )
    aviso.font = FONTE_ALERTA
    aviso.alignment = Alignment(wrap_text=True, vertical="top")
    linha += 1
    alertas = dcf_operacional.get("alertas_qualidade")
    if not alertas:
        ws.cell(row=linha, column=2, value=NAO_DISPONIVEL if alertas is None else
                "Nenhum red flag disparado nesta análise (ou histórico insuficiente para avaliar).")
        linha += 1
    else:
        for alerta in alertas:
            if not isinstance(alerta, dict):
                continue
            tipo = str(alerta.get("tipo") or "—")
            mensagem = str(alerta.get("mensagem") or "")
            celula = ws.cell(row=linha, column=2, value=f"• [{tipo}] {mensagem}")
            celula.alignment = Alignment(wrap_text=True, vertical="top")
            linha += 1
    linha += 1

    ws.cell(row=linha, column=1, value="Margem de segurança (motor operacional)").font = FONTE_TITULO_SECAO
    linha += 1
    if not dcf_operacional.get("disponivel"):
        ws.cell(row=linha, column=2,
                value=f"{NAO_DISPONIVEL} — DCF operacional: "
                      f"{dcf_operacional.get('motivo') or 'motivo não informado nesta análise.'}")
        linha += 1
    else:
        moeda_op = dcf_operacional.get("moeda")
        margem = dcf_operacional.get("margem_seguranca_pct")
        _rotulo_valor(ws, linha, "Valor intrínseco (DCF operacional)", dcf_operacional.get("preco_alvo"),
                      numero_formato=_fmt_moeda(moeda_op) if dcf_operacional.get("preco_alvo") is not None else None)
        linha += 1
        _rotulo_valor(
            ws, linha, "Margem de segurança (%)", margem if margem is not None else NAO_DISPONIVEL,
            numero_formato=_FMT_PERCENT_PONTOS if margem is not None else None,
            comentario="Preço ATUAL vs. valor intrínseco - quanto o preço pode cair e ainda estar dentro "
                       "da tese. NUNCA confundir com 'Potencial (modelo, %)' acima (upside até o "
                       "preço-alvo) - são conceitos diferentes, os dois partem do mesmo valor intrínseco.",
        )
        linha += 1
        divergencia = dcf_operacional.get("divergencia_vs_motor_agregado_pct")
        if divergencia is not None:
            _rotulo_valor(ws, linha, "Divergência vs. motor agregado (%)", divergencia,
                          numero_formato=_FMT_PERCENT_PONTOS)
            linha += 1
    linha += 1

    ws.cell(row=linha, column=1, value="Premissas implícitas de mercado (Reverse DCF)").font = FONTE_TITULO_SECAO
    linha += 1
    agregado = reverse_dcf.get("crescimento_terminal_implicito_motor_agregado") or {}
    operacional = reverse_dcf.get("margem_ebit_implicita_motor_operacional") or {}
    if not agregado and not operacional:
        ws.cell(row=linha, column=2, value=NAO_DISPONIVEL)
        linha += 1
    else:
        if agregado.get("disponivel"):
            _rotulo_valor(ws, linha, "Crescimento implícito (motor agregado, %)",
                          agregado.get("g_terminal_implicito"), numero_formato=_FMT_PERCENT_FRACAO)
        else:
            ws.cell(row=linha, column=1, value="Crescimento implícito (motor agregado)")
            ws.cell(row=linha, column=2,
                    value=f"{NAO_DISPONIVEL} — {agregado.get('motivo') or 'motivo não informado.'}")
        linha += 1
        if operacional.get("disponivel"):
            vetor = operacional.get("margem_ebit_implicita_vetor") or []
            _rotulo_valor(ws, linha, "Margem EBIT implícita (motor operacional, %)",
                          vetor[0] if vetor else None, numero_formato=_FMT_PERCENT_FRACAO)
        else:
            ws.cell(row=linha, column=1, value="Margem EBIT implícita (motor operacional)")
            ws.cell(row=linha, column=2,
                    value=f"{NAO_DISPONIVEL} — {operacional.get('motivo') or 'motivo não informado.'}")
        linha += 1
    return linha


# ============================================================
# Aba 2 - Dados Históricos
# ============================================================

def _preencher_dados_historicos(ws, ticker: str, df, agora: datetime):
    ws.column_dimensions["A"].width = 14
    for col in "BCDEFGH":
        ws.column_dimensions[col].width = 13
    _banner(
        ws,
        "Fonte: yfinance via data/prices.py:obter_historico "
        f"(período {_PERIODO_HISTORICO_EXPORTADO}, diário) · Exportado em {agora.strftime('%d/%m/%Y %H:%M UTC')}",
        n_colunas=8,
    )
    if df is None or getattr(df, "empty", True):
        ws.cell(row=3, column=1, value=f"{NAO_DISPONIVEL} — histórico de preços indisponível nesta consulta.")
        return

    colunas = ["Data", "Open", "High", "Low", "Close", "Volume", "MM20", "MM50", "MM200"]
    colunas = [c for c in colunas if c in df.columns]
    rotulos = {
        "Data": "Data", "Open": "Abertura", "High": "Máxima", "Low": "Mínima", "Close": "Fechamento",
        "Volume": "Volume", "MM20": "MM20", "MM50": "MM50", "MM200": "MM200",
    }
    _cabecalho_linha(ws, 3, [rotulos[c] for c in colunas])

    for i, (_, row) in enumerate(df.iterrows()):
        linha = 4 + i
        for j, coluna in enumerate(colunas):
            valor = row[coluna]
            celula = ws.cell(row=linha, column=j + 1)
            if coluna == "Data":
                # yfinance devolve o índice de data com timezone (ex.:
                # America/Sao_Paulo) - o Excel não aceita datetime com
                # tzinfo (openpyxl levanta TypeError ao salvar, achado
                # real testando contra PETR4). Zera o tzinfo mantendo o
                # dia/hora local (nunca convertido pra UTC, que mudaria
                # o pregão daquela linha).
                if hasattr(valor, "tz_localize") and valor.tzinfo is not None:
                    valor = valor.tz_localize(None)
                celula.value = valor.to_pydatetime() if hasattr(valor, "to_pydatetime") else valor
                celula.number_format = _FMT_DATA
            elif coluna == "Volume":
                celula.value = None if _vazio(valor) else float(valor)
                celula.number_format = _FMT_NUMERO_0
            else:
                celula.value = None if _vazio(valor) else float(valor)
                celula.number_format = _FMT_NUMERO_2


def _vazio(valor) -> bool:
    try:
        return valor is None or (hasattr(valor, "__len__") is False and valor != valor)  # NaN != NaN
    except Exception:
        return valor is None


# ============================================================
# Aba 3 - Indicadores Fundamentalistas
# ============================================================

_MOTIVO_SETOR_FINANCEIRO = (
    "Não disponível para bancos/seguradoras — o plano de contas regulatório desse setor (COSIF) não "
    "tem o conceito contábil usado neste indicador (mesmo guard de data/prices.py:_setor_financeiro, "
    "confirmado ausente também no income_stmt do yfinance pra ITUB4)."
)


def _preencher_indicadores(ws, ticker: str, indicadores: dict | None, linha_dados: dict | None,
                            fund_avancados: dict | None, roic_ke: dict | None, agora: datetime):
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 24
    moeda = (linha_dados or {}).get("moeda") or (indicadores or {}).get("moeda_fonte")
    coletado_em = (indicadores or {}).get("_coletado_em") or NAO_DISPONIVEL
    _banner(
        ws,
        "Fonte: yfinance via data/prices.py:obter_indicadores/obter_fundamentos_avancados "
        f"(coletado em {coletado_em}) · Exportado em {agora.strftime('%d/%m/%Y %H:%M UTC')}",
        n_colunas=2,
    )
    linha = 3
    _cabecalho_linha(ws, linha, ["Indicador", "Valor"])
    linha += 1

    ind = indicadores or {}
    fund = fund_avancados or {}
    roic_ke = roic_ke or {}
    # MESMO guard de data/prices.py:_setor_financeiro (reaproveitado, nunca
    # um guard paralelo) - decide se EV/EBIT, cobertura de juros e margem
    # bruta recebem o motivo explícito de bloqueio abaixo.
    financeiro = config.IBOVESPA_SETORES.get(ticker.upper()) in SETORES_PLANO_CONTAS_INCOMPATIVEL

    anos_receita = fund.get("anos_disponiveis_receita") or []
    nota_cagr = f"yfinance · base {min(anos_receita)}–{max(anos_receita)}" if anos_receita else "yfinance · anual"

    motivo_roic_ke = roic_ke.get("motivo")
    rotulo_ke = roic_ke.get("rotulo_ke") or ""
    comentario_roic_ke = f"{motivo_roic_ke} {rotulo_ke}".strip() if motivo_roic_ke else rotulo_ke

    campos = [
        # --- indicadores já existentes antes da PR #408 ---
        ("P/L", ind.get("pl"), _FMT_NUMERO_2, None, False),
        ("P/VP", ind.get("pvp"), _FMT_NUMERO_2, None, False),
        ("Dividend Yield (12m)", ind.get("dividend_yield"), _FMT_PERCENT_PONTOS, None, False),
        ("ROE", ind.get("roe"), _FMT_PERCENT_PONTOS, None, False),
        ("Margem líquida", ind.get("margem_liquida"), _FMT_PERCENT_PONTOS, None, False),
        ("Margem operacional", ind.get("margem_operacional"), _FMT_PERCENT_PONTOS, None, False),
        ("Margem EBITDA", ind.get("margem_ebitda"), _FMT_PERCENT_PONTOS, None, False),
        ("Beta", ind.get("beta"), _FMT_NUMERO_2, None, False),
        ("Dívida líquida", ind.get("divida_liquida"), _fmt_moeda(moeda), None, False),
        ("Dívida líquida / EBITDA", ind.get("divida_liquida_ebitda"), _FMT_NUMERO_2, None, False),
        ("EBITDA", ind.get("ebitda"), _fmt_moeda(moeda), None, False),
        ("Fluxo de caixa livre", ind.get("fluxo_caixa_livre"), _fmt_moeda(moeda), None, False),
        ("Receita YoY", ind.get("receita_yoy_pct"), _FMT_PERCENT_PONTOS, None, False),
        ("Lucro YoY", ind.get("lucro_yoy_pct"), _FMT_PERCENT_PONTOS, None, False),
        ("Payout ratio", ind.get("payout_ratio"), _FMT_PERCENT_FRACAO, None, False),
        ("Valor de mercado", ind.get("valor_mercado"), _fmt_moeda(moeda), None, False),
        # --- PR #408 (2026-12-04, "completa 14 indicadores fundamentalistas") -
        # mesmos campos já conectados em ui/visao_360_tab.py:_render_fundamentos,
        # adicionados aqui pra fechar o gap achado na revisão independente da
        # PR #409 (o Excel exportado mostrava MENOS do que a própria tela). ---
        ("P/FCF", ind.get("p_fcf"), _FMT_NUMERO_2, None, False),
        ("ROA", ind.get("roa"), _FMT_PERCENT_PONTOS, None, False),
        ("Margem bruta", ind.get("margem_bruta"), _FMT_PERCENT_PONTOS, None, True),
        ("Dívida bruta", ind.get("divida_bruta"), _fmt_moeda(moeda), None, False),
        ("Liquidez corrente", ind.get("liquidez_corrente"), _FMT_NUMERO_2, None, False),
        ("EV/EBIT", fund.get("ev_ebit"), _FMT_NUMERO_2,
         "yfinance · último exercício anual completo (income_stmt) - diferente do EV/EBITDA, que usa o "
         "ponto atual.", True),
        ("Cobertura de juros", fund.get("cobertura_juros"), _FMT_NUMERO_2,
         "yfinance · EBIT ÷ despesa financeira, último exercício anual.", True),
        ("Giro de ativos", fund.get("giro_ativos"), _FMT_NUMERO_2,
         "yfinance · receita total ÷ ativos totais, último exercício anual. Calculado pra qualquer "
         "setor, inclusive bancos/seguradoras - não bloqueado pelo guard de setor financeiro.", False),
        ("FCO (anual)", fund.get("fco"), _fmt_moeda(moeda),
         "yfinance · fluxo de caixa operacional do último exercício anual, sem nenhum ajuste - "
         "diferente da conversão EBITDA→caixa (acumulado no ano/YTD, fonte CVM).", False),
        ("CAGR receita (3 anos)", fund.get("cagr_receita_3a_pct"), _FMT_PERCENT_PONTOS, nota_cagr, False),
        ("ROIC (TTM) − Ke (p.p.)", roic_ke.get("diferenca_pp"), _FMT_PERCENT_PONTOS, comentario_roic_ke, False),
    ]
    for rotulo, valor, fmt, nota, bloqueio_setor_financeiro in campos:
        if valor is None and bloqueio_setor_financeiro and financeiro:
            comentario = _MOTIVO_SETOR_FINANCEIRO
        else:
            comentario = nota
        _rotulo_valor(ws, linha, rotulo, valor if valor is not None else NAO_DISPONIVEL,
                      numero_formato=fmt if valor is not None else None, comentario=comentario)
        linha += 1


# ============================================================
# Aba 4 - Research das Casas
# ============================================================

def _preencher_research(ws, ticker: str, relatorio: dict | None, agora: datetime):
    ws.column_dimensions["A"].width = 16
    for col in "BCDEFGHI":
        ws.column_dimensions[col].width = 18
    ws.column_dimensions["J"].width = 40
    _banner(
        ws,
        "Fonte: data/research/comparador.py:comparar_ticker (biblioteca permanente de research) "
        f"· Exportado em {agora.strftime('%d/%m/%Y %H:%M UTC')}",
        n_colunas=10,
    )
    if not relatorio or not relatorio.get("disponivel"):
        motivo = (relatorio or {}).get("motivo") or "indisponível"
        ws.cell(row=3, column=1, value=f"{NAO_DISPONIVEL} — {motivo}.")
        return

    ws.cell(row=3, column=1, value=relatorio.get("resumo_executivo") or "").alignment = Alignment(wrap_text=True)
    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=10)
    ws.row_dimensions[3].height = 32

    linha = 5
    tabela = relatorio.get("tabela_comparativa") or []
    if not tabela:
        ws.cell(row=linha, column=1,
                value=f"{NAO_DISPONIVEL} — nenhuma casa de análise monitorada publicou relatório "
                      "estruturado sobre este ativo. Nenhuma recomendação/preço-alvo é inventado.")
        linha += 2
    else:
        cabecalhos = ["Casa", "Data publicação", "Tipo doc.", "Recomendação (original)", "Categoria",
                      "Preço-alvo", "Proj. receita", "Proj. margem EBITDA", "Proj. lucro", "Fonte/Link"]
        _cabecalho_linha(ws, linha, cabecalhos)
        linha += 1
        for item in tabela:
            # Campos vindos de fonte externa (texto livre do relatório da
            # casa de research - ver docstring de data/research/
            # comparador.py) passam por _sanitizar_texto_externo. Exceções
            # deliberadas: "recomendacao_categoria" é sempre um dos 4
            # valores fixos classificados internamente (OTIMISTA/NEUTRO/
            # CAUTELOSO/NAO_CLASSIFICADO, nunca texto da casa) e
            # "preco_alvo" é numérico - nenhum dos dois pode carregar um
            # prefixo de fórmula, sanitizar os dois seria sem efeito.
            valores = [
                _sanitizar_texto_externo(item.get("casa")),
                _sanitizar_texto_externo(item.get("data_publicacao")),
                _sanitizar_texto_externo(item.get("tipo_documento")),
                _sanitizar_texto_externo(item.get("recomendacao_original")) or NAO_DISPONIVEL,
                item.get("recomendacao_categoria") or NAO_DISPONIVEL,
                item.get("preco_alvo"),
                _sanitizar_texto_externo(item.get("projecao_receita")),
                _sanitizar_texto_externo(item.get("projecao_ebitda_margem")),
                _sanitizar_texto_externo(item.get("projecao_lucro")),
                _sanitizar_texto_externo(item.get("link")) or NAO_DISPONIVEL,
            ]
            for j, valor in enumerate(valores):
                celula = ws.cell(row=linha, column=j + 1, value=valor if valor is not None else NAO_DISPONIVEL)
                if j == 5 and isinstance(valor, (int, float)):
                    celula.number_format = _FMT_NUMERO_2
            linha += 1
        linha += 1

    dispersao = relatorio.get("dispersao_precos_alvo") or {}
    ws.cell(row=linha, column=1, value="Dispersão de preço-alvo").font = FONTE_TITULO_SECAO
    linha += 1
    for rotulo, chave in (("Mínimo", "minimo"), ("Máximo", "maximo"), ("Média", "media"), ("Mediana", "mediana")):
        valor = dispersao.get(chave)
        _rotulo_valor(ws, linha, rotulo, valor if valor is not None else NAO_DISPONIVEL,
                      numero_formato=_FMT_NUMERO_2 if valor is not None else None)
        linha += 1
    _rotulo_valor(ws, linha, "Resumo", _sanitizar_texto_externo(dispersao.get("resumo")) or NAO_DISPONIVEL)
    linha += 2

    consenso = relatorio.get("consenso") or {}
    ws.cell(row=linha, column=1, value="Consenso de recomendação").font = FONTE_TITULO_SECAO
    linha += 1
    _rotulo_valor(
        ws, linha, "Categoria mais comum",
        _sanitizar_texto_externo(consenso.get("categoria_mais_comum")) or NAO_DISPONIVEL,
    )
    linha += 1
    _rotulo_valor(ws, linha, "Casas com recomendação classificada", consenso.get("n_casas_com_recomendacao_classificada"))
    linha += 2

    pontos_atencao = relatorio.get("pontos_atencao") or []
    ws.cell(row=linha, column=1, value="Pontos de atenção").font = FONTE_TITULO_SECAO
    linha += 1
    if not pontos_atencao:
        ws.cell(row=linha, column=1, value=NAO_DISPONIVEL)
    else:
        for ponto in pontos_atencao:
            ws.cell(row=linha, column=1, value=f"• {_sanitizar_texto_externo(ponto)}")
            linha += 1


# ============================================================
# Aba 5 - Premissas do Valuation (editável)
# ============================================================

def _preencher_premissas(ws, ticker: str, premissas: dict, preco_atual, agora: datetime):
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 26
    moeda = premissas.get("moeda")
    bloqueado = bool(premissas.get("motivo_bloqueio"))
    fonte_txt = (
        "Automático — CAPM (Rf: curva prefixada ANBIMA; Beta: PREGÃO; ERP: Damodaran) + crescimento "
        "sustentável (ROE × (1−payout), travado por teto macro Focus IPCA) — ver "
        "data/coordenador_central/premissas_automaticas.py"
    )
    _banner(
        ws,
        f"Fonte: {fonte_txt} · Exportado em {agora.strftime('%d/%m/%Y %H:%M UTC')}",
        n_colunas=2,
    )
    ws.cell(row=2, column=1,
            value="Células com fundo âmbar são premissas EDITÁVEIS (as fórmulas de DCF/Cenários/Sensibilidade "
                  "referenciam estas células — edite aqui para testar outra hipótese). "
                  "Células com fundo cinza são metadados calculados, não editáveis.").alignment = \
        Alignment(wrap_text=True)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=2)
    ws.row_dimensions[2].height = 30

    _cabecalho_linha(ws, 3, ["Premissa", "Valor"])

    if bloqueado:
        motivo = premissas.get("motivo_bloqueio")
        for linha in range(PREM_LINHA_FCF, PREM_LINHA_ACOES + 1):
            ws.cell(row=linha, column=1, value=NAO_DISPONIVEL)
            celula = ws.cell(row=linha, column=2, value=NAO_DISPONIVEL)
            celula.fill = FILL_CALCULADO
        ws.cell(row=PREM_LINHA_FCF, column=1, value="FCF base")
        ws.cell(row=PREM_LINHA_WACC, column=1, value="WACC (Ke CAPM)")
        ws.cell(row=PREM_LINHA_G_TERMINAL, column=1, value="Crescimento perpétuo (g)")
        ws.cell(row=PREM_LINHA_G_OTIMISTA, column=1, value="Crescimento FCF — Otimista")
        ws.cell(row=PREM_LINHA_G_BASE, column=1, value="Crescimento FCF — Base")
        ws.cell(row=PREM_LINHA_G_PESSIMISTA, column=1, value="Crescimento FCF — Pessimista")
        ws.cell(row=PREM_LINHA_DIVIDA, column=1, value="Dívida líquida")
        ws.cell(row=PREM_LINHA_ACOES, column=1, value="Ações implícitas")
        celula_motivo = ws.cell(row=PREM_LINHA_FCF, column=2,
                                 value=f"{NAO_DISPONIVEL} — {motivo}")
        celula_motivo.font = FONTE_ALERTA
        celula_motivo.alignment = Alignment(wrap_text=True)
    else:
        _rotulo_valor(ws, PREM_LINHA_FCF, "FCF base", premissas.get("fcf_base"),
                      numero_formato=_fmt_moeda(moeda), editavel=True,
                      comentario="Automático — yfinance (freeCashflow TTM), ver data/prices.py:obter_indicadores.")
        _rotulo_valor(ws, PREM_LINHA_WACC, "WACC (Ke CAPM)", premissas.get("wacc"),
                      numero_formato=_FMT_PERCENT_FRACAO, editavel=True,
                      comentario="Automático — Ke via CAPM (Rf ANBIMA + Beta PREGÃO + ERP Damodaran). "
                                 f"Método: {premissas.get('metodo_wacc') or NAO_DISPONIVEL}.")
        _rotulo_valor(ws, PREM_LINHA_G_TERMINAL, "Crescimento perpétuo (g)", premissas.get("g_terminal"),
                      numero_formato=_FMT_PERCENT_FRACAO, editavel=True,
                      comentario="Automático — crescimento sustentável (ROE × (1−payout)), travado pelo teto "
                                 "macro (Focus IPCA + crescimento real). Ver premissas_automaticas.py.")
        _rotulo_valor(ws, PREM_LINHA_G_OTIMISTA, "Crescimento FCF — Otimista",
                      premissas.get("crescimento_fcf_otimista"), numero_formato=_FMT_PERCENT_FRACAO, editavel=True)
        _rotulo_valor(ws, PREM_LINHA_G_BASE, "Crescimento FCF — Base",
                      premissas.get("crescimento_fcf_base"), numero_formato=_FMT_PERCENT_FRACAO, editavel=True)
        _rotulo_valor(ws, PREM_LINHA_G_PESSIMISTA, "Crescimento FCF — Pessimista",
                      premissas.get("crescimento_fcf_pessimista"), numero_formato=_FMT_PERCENT_FRACAO, editavel=True)
        _rotulo_valor(ws, PREM_LINHA_DIVIDA, "Dívida líquida", premissas.get("divida_liquida"),
                      numero_formato=_fmt_moeda(moeda), editavel=True,
                      comentario=str(premissas.get("origem_divida_liquida") or NAO_DISPONIVEL))
        _rotulo_valor(ws, PREM_LINHA_ACOES, "Ações implícitas", premissas.get("acoes"),
                      numero_formato=_FMT_NUMERO_0, editavel=True,
                      comentario="Valor de mercado ÷ cotação (yfinance).")

    moeda_celula = _rotulo_valor(ws, PREM_LINHA_MOEDA, "Moeda", moeda or NAO_DISPONIVEL)
    _marcar_calculado(moeda_celula)
    metodo_celula = _rotulo_valor(ws, PREM_LINHA_METODO_WACC, "Método do WACC",
                                   premissas.get("metodo_wacc") or NAO_DISPONIVEL)
    _marcar_calculado(metodo_celula)
    classif_celula = _rotulo_valor(ws, PREM_LINHA_CLASSIFICACAO_G, "Classificação de crescimento",
                                    premissas.get("classificacao_g") or NAO_DISPONIVEL)
    _marcar_calculado(classif_celula)
    data_base_celula = _rotulo_valor(ws, PREM_LINHA_DATA_BASE, "Data-base", premissas.get("data_base") or NAO_DISPONIVEL)
    _marcar_calculado(data_base_celula)
    fonte_celula = _rotulo_valor(ws, PREM_LINHA_FONTE, "Fonte das premissas",
                                  premissas.get("fonte_premissas") or NAO_DISPONIVEL)
    fonte_celula.alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[PREM_LINHA_FONTE].height = 60
    _marcar_calculado(fonte_celula)
    preco_celula = _rotulo_valor(ws, PREM_LINHA_PRECO_ATUAL, "Preço atual (cotação na exportação)",
                                  preco_atual if preco_atual is not None else NAO_DISPONIVEL,
                                  numero_formato=_fmt_moeda(moeda) if preco_atual is not None else None,
                                  comentario="Cotação no momento da exportação (data/radar.py:linha_valuation) — "
                                             "referência para o potencial (upside), não é premissa do DCF.")
    _marcar_calculado(preco_celula)


# ============================================================
# Aba 6 - DCF (fórmulas nativas referenciando Premissas)
# ============================================================

def _preencher_dcf(ws, ws_premissas, ticker: str, premissas: dict, resultado_dcf: dict, preco_atual,
                    cache_por_aba: dict, agora: datetime):
    ws.column_dimensions["A"].width = 36
    for col in "BCD":
        ws.column_dimensions[col].width = 20
    _banner(
        ws,
        "Fonte: data/coordenador_central/dcf.py:calcular_dcf (DCF de 5 anos + Gordon Growth) — células com "
        "fórmula nativa referenciando a aba 'Premissas do Valuation' "
        f"· Exportado em {agora.strftime('%d/%m/%Y %H:%M UTC')}",
        n_colunas=4,
    )

    if not resultado_dcf.get("disponivel"):
        motivo = resultado_dcf.get("motivo") or "indisponível"
        faltantes = resultado_dcf.get("campos_faltantes") or []
        texto = f"{NAO_DISPONIVEL} — DCF não calculado: {motivo}"
        if faltantes:
            texto += f" Campos ausentes: {', '.join(faltantes)}."
        celula = ws.cell(row=3, column=1, value=texto)
        celula.font = FONTE_ALERTA
        celula.alignment = Alignment(wrap_text=True)
        ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=4)
        ws.row_dimensions[3].height = 40
        return

    moeda = resultado_dcf.get("premissas", {}).get("moeda") or premissas.get("moeda")
    fmt_moeda = _fmt_moeda(moeda)

    _cabecalho_linha(ws, 3, ["", "BASE", "OTIMISTA", "PESSIMISTA"])

    ws.cell(row=DCF_LINHA_CRESCIMENTO, column=1, value="Crescimento do FCF projetado")
    ws.cell(row=DCF_LINHA_WACC, column=1, value="WACC")
    ws.cell(row=DCF_LINHA_G_TERMINAL, column=1, value="Crescimento perpétuo (g)")
    ws.cell(row=DCF_LINHA_PRECO_ATUAL, column=1, value="Preço atual")

    ref_fcf = _celula_ref(ws_premissas.title, PREM_LINHA_FCF)
    ref_wacc = _celula_ref(ws_premissas.title, PREM_LINHA_WACC)
    ref_gterm = _celula_ref(ws_premissas.title, PREM_LINHA_G_TERMINAL)
    ref_divida = _celula_ref(ws_premissas.title, PREM_LINHA_DIVIDA)
    ref_acoes = _celula_ref(ws_premissas.title, PREM_LINHA_ACOES)
    ref_preco_atual = _celula_ref(ws_premissas.title, PREM_LINHA_PRECO_ATUAL)
    ref_g_por_cenario = {
        "otimista": _celula_ref(ws_premissas.title, PREM_LINHA_G_OTIMISTA),
        "base": _celula_ref(ws_premissas.title, PREM_LINHA_G_BASE),
        "pessimista": _celula_ref(ws_premissas.title, PREM_LINHA_G_PESSIMISTA),
    }

    cenarios = resultado_dcf.get("cenarios") or {}
    for chave_cenario, coluna in _COLUNA_CENARIO.items():
        cenario = cenarios.get(chave_cenario)
        if not cenario:
            continue
        coord_cresc = f"{coluna}{DCF_LINHA_CRESCIMENTO}"
        coord_wacc = f"{coluna}{DCF_LINHA_WACC}"
        coord_gterm = f"{coluna}{DCF_LINHA_G_TERMINAL}"
        coord_preco_atual = f"{coluna}{DCF_LINHA_PRECO_ATUAL}"
        _formula(ws, cache_por_aba, coord_cresc, f"={ref_g_por_cenario[chave_cenario]}",
                 cenario.get("crescimento_fcf"), _FMT_PERCENT_FRACAO)
        _formula(ws, cache_por_aba, coord_wacc, f"={ref_wacc}", cenario.get("wacc"), _FMT_PERCENT_FRACAO)
        _formula(ws, cache_por_aba, coord_gterm, f"={ref_gterm}", cenario.get("g_terminal"), _FMT_PERCENT_FRACAO)
        _formula(ws, cache_por_aba, coord_preco_atual, f"={ref_preco_atual}",
                 float(preco_atual) if preco_atual is not None else None, fmt_moeda)
        for celula_coord in (coord_cresc, coord_wacc, coord_gterm, coord_preco_atual):
            ws[celula_coord].fill = FILL_CALCULADO

        # Projeção ano-a-ano do FCF (linha N referencia a linha N-1 na
        # mesma coluna, exatamente como o loop `for ano in range(1,6):
        # fcf_projetado *= (1 + crescimento)` de calcular_dcf).
        projecao = cenario.get("projecao") or []
        for indice, item in enumerate(projecao):
            ano = indice + 1
            linha_ano = DCF_LINHA_ANO_INICIO + indice
            linha_vp = DCF_LINHA_VP_INICIO + indice
            ws.cell(row=linha_ano, column=1, value=f"Ano {ano} — FCF projetado")
            ws.cell(row=linha_vp, column=1, value=f"VP do fluxo — Ano {ano}")
            coord_ano = f"{coluna}{linha_ano}"
            coord_vp = f"{coluna}{linha_vp}"
            if ano == 1:
                expressao_ano = f"={ref_fcf}*(1+{coord_cresc})"
            else:
                expressao_ano = f"={coluna}{linha_ano - 1}*(1+{coord_cresc})"
            _formula(ws, cache_por_aba, coord_ano, expressao_ano, item.get("fcf_projetado"), fmt_moeda)
            expressao_vp = f"={coord_ano}/(1+{coord_wacc})^{ano}"
            _formula(ws, cache_por_aba, coord_vp, expressao_vp, item.get("valor_presente"), fmt_moeda)

        coord_vp_fluxos = f"{coluna}{DCF_LINHA_VP_FLUXOS}"
        coord_valor_terminal = f"{coluna}{DCF_LINHA_VALOR_TERMINAL}"
        coord_vp_terminal = f"{coluna}{DCF_LINHA_VP_TERMINAL}"
        coord_valor_empresa = f"{coluna}{DCF_LINHA_VALOR_EMPRESA}"
        coord_divida = f"{coluna}{DCF_LINHA_DIVIDA}"
        coord_patrimonio = f"{coluna}{DCF_LINHA_PATRIMONIO}"
        coord_acoes = f"{coluna}{DCF_LINHA_ACOES}"
        coord_preco_alvo = f"{coluna}{DCF_LINHA_PRECO_ALVO}"
        coord_upside = f"{coluna}{DCF_LINHA_UPSIDE}"
        coord_ultimo_ano = f"{coluna}{DCF_LINHA_ANO_INICIO + 4}"

        ws.cell(row=DCF_LINHA_VP_FLUXOS, column=1, value="VP dos fluxos (5 anos)")
        ws.cell(row=DCF_LINHA_VALOR_TERMINAL, column=1, value="Valor terminal (Gordon Growth)")
        ws.cell(row=DCF_LINHA_VP_TERMINAL, column=1, value="VP do valor terminal")
        ws.cell(row=DCF_LINHA_VALOR_EMPRESA, column=1, value="Valor da firma")
        ws.cell(row=DCF_LINHA_DIVIDA, column=1, value="(−) Dívida líquida")
        ws.cell(row=DCF_LINHA_PATRIMONIO, column=1, value="Valor do patrimônio")
        ws.cell(row=DCF_LINHA_ACOES, column=1, value="Ações implícitas")
        ws.cell(row=DCF_LINHA_PRECO_ALVO, column=1, value="PREÇO-ALVO (por ação)")
        ws.cell(row=DCF_LINHA_UPSIDE, column=1, value="Potencial vs. preço atual (%)")

        linha_primeiro_vp = f"{coluna}{DCF_LINHA_VP_INICIO}"
        linha_ultimo_vp = f"{coluna}{DCF_LINHA_VP_INICIO + 4}"
        _formula(ws, cache_por_aba, coord_vp_fluxos, f"=SUM({linha_primeiro_vp}:{linha_ultimo_vp})",
                 cenario.get("valor_presente_fluxos"), fmt_moeda)
        _formula(ws, cache_por_aba, coord_valor_terminal,
                 f"=({coord_ultimo_ano}*(1+{coord_gterm}))/({coord_wacc}-{coord_gterm})",
                 cenario.get("valor_terminal"), fmt_moeda)
        _formula(ws, cache_por_aba, coord_vp_terminal, f"={coord_valor_terminal}/(1+{coord_wacc})^5",
                 cenario.get("valor_presente_terminal"), fmt_moeda)
        _formula(ws, cache_por_aba, coord_valor_empresa, f"={coord_vp_fluxos}+{coord_vp_terminal}",
                 cenario.get("valor_empresa"), fmt_moeda)
        _formula(ws, cache_por_aba, coord_divida, f"={ref_divida}", cenario.get("divida_liquida"), fmt_moeda)
        ws[coord_divida].fill = FILL_CALCULADO
        _formula(ws, cache_por_aba, coord_patrimonio, f"={coord_valor_empresa}-{coord_divida}",
                 cenario.get("valor_patrimonio"), fmt_moeda)
        _formula(ws, cache_por_aba, coord_acoes, f"={ref_acoes}", cenario.get("acoes"), _FMT_NUMERO_0)
        ws[coord_acoes].fill = FILL_CALCULADO
        if not cenario.get("disponivel", True):
            # Guard de patrimônio negativo (ver data/coordenador_central/
            # dcf.py:calcular_dcf) - SEM este branch, a fórmula nativa
            # `=patrimonio/acoes` recalcularia um preço-alvo negativo ao
            # vivo no Excel mesmo com o Python já tendo bloqueado o
            # cenário (patrimônio aqui é real e negativo, só o preço-alvo
            # dele não tem significado econômico - ver motivo acima,
            # coord_patrimonio continua mostrando o número real).
            ws[coord_preco_alvo] = f"{NAO_DISPONIVEL} — patrimônio líquido negativo"
            ws[coord_preco_alvo].alignment = Alignment(wrap_text=True)
            ws[coord_upside] = NAO_DISPONIVEL
        else:
            _formula(ws, cache_por_aba, coord_preco_alvo, f"={coord_patrimonio}/{coord_acoes}",
                     cenario.get("preco_alvo"), fmt_moeda)
            upside_cache = cenario.get("upside_pct")
            _formula(ws, cache_por_aba, coord_upside, f"=({coord_preco_alvo}/{coord_preco_atual}-1)*100",
                     upside_cache, _FMT_PERCENT_PONTOS)
        ws[coord_preco_alvo].font = FONTE_DESTAQUE
        ws[coord_preco_alvo].fill = FILL_DESTAQUE


# ============================================================
# Aba 7 - Cenários (resumo lado a lado, referenciando a aba DCF)
# ============================================================

def _preencher_cenarios(ws, ticker: str, resultado_dcf: dict, cache_por_aba: dict, agora: datetime):
    ws.column_dimensions["A"].width = 30
    for col in "BCD":
        ws.column_dimensions[col].width = 20
    _banner(
        ws,
        "Fonte: mesmo resultado de data/coordenador_central/dcf.py:calcular_dcf da aba 'DCF' — "
        "resumo lado a lado por cenário (referências de fórmula pra aba 'DCF', sem recalcular nada) "
        f"· Exportado em {agora.strftime('%d/%m/%Y %H:%M UTC')}",
        n_colunas=4,
    )
    if not resultado_dcf.get("disponivel"):
        ws.cell(row=3, column=1, value=f"{NAO_DISPONIVEL} — DCF indisponível (ver aba 'DCF' para o motivo).")
        return

    linha = 3
    _cabecalho_linha(ws, linha, ["", "BASE", "OTIMISTA", "PESSIMISTA"])
    linha += 1
    # (rótulo, linha correspondente na aba DCF, campo do dict de cenário
    # em dcf.py pra alimentar o cache da fórmula, formato fixo [None =
    # usa o formato de moeda]).
    linhas_resumo = [
        ("Crescimento do FCF", DCF_LINHA_CRESCIMENTO, "crescimento_fcf", _FMT_PERCENT_FRACAO),
        ("WACC", DCF_LINHA_WACC, "wacc", _FMT_PERCENT_FRACAO),
        ("Crescimento perpétuo (g)", DCF_LINHA_G_TERMINAL, "g_terminal", _FMT_PERCENT_FRACAO),
        ("VP dos fluxos (5 anos)", DCF_LINHA_VP_FLUXOS, "valor_presente_fluxos", None),
        ("Valor terminal", DCF_LINHA_VALOR_TERMINAL, "valor_terminal", None),
        ("VP do valor terminal", DCF_LINHA_VP_TERMINAL, "valor_presente_terminal", None),
        ("Valor da firma", DCF_LINHA_VALOR_EMPRESA, "valor_empresa", None),
        ("Dívida líquida", DCF_LINHA_DIVIDA, "divida_liquida", None),
        ("Valor do patrimônio", DCF_LINHA_PATRIMONIO, "valor_patrimonio", None),
        ("PREÇO-ALVO", DCF_LINHA_PRECO_ALVO, "preco_alvo", None),
        ("Potencial (%)", DCF_LINHA_UPSIDE, "upside_pct", _FMT_PERCENT_PONTOS),
    ]
    cenarios = resultado_dcf.get("cenarios") or {}
    moeda = resultado_dcf.get("premissas", {}).get("moeda")
    fmt_moeda = _fmt_moeda(moeda)
    for rotulo, linha_dcf, campo_py, fmt_fixo in linhas_resumo:
        ws.cell(row=linha, column=1, value=rotulo)
        for chave_cenario, coluna in _COLUNA_CENARIO.items():
            cenario = cenarios.get(chave_cenario)
            if cenario is None:
                continue
            coord_destino = f"{coluna}{linha}"
            valor_cache = cenario.get(campo_py)
            fmt = fmt_fixo or fmt_moeda
            _formula(ws, cache_por_aba, coord_destino, f"={_ref(ABA_DCF, coluna + str(linha_dcf))}",
                     valor_cache, fmt)
            if rotulo == "PREÇO-ALVO":
                ws[coord_destino].font = FONTE_DESTAQUE
                ws[coord_destino].fill = FILL_DESTAQUE
        linha += 1


# ============================================================
# Aba 8 - Sensibilidade (matriz WACC x crescimento, fórmula nativa)
# ============================================================

def _preencher_sensibilidade(ws, ticker: str, premissas: dict, sensibilidade: dict, cache_por_aba: dict,
                              agora: datetime):
    ws.column_dimensions["A"].width = 16
    for col in "BCDEFG":
        ws.column_dimensions[col].width = 16
    _banner(
        ws,
        "Fonte: data/coordenador_central/dcf.py:calcular_sensibilidade_dcf (cenário base; FCF, dívida, ações "
        f"e g terminal mantidos constantes) · Exportado em {agora.strftime('%d/%m/%Y %H:%M UTC')}",
        n_colunas=7,
    )
    if not sensibilidade.get("disponivel"):
        motivo = sensibilidade.get("motivo") or "indisponível"
        ws.cell(row=3, column=1, value=f"{NAO_DISPONIVEL} — sensibilidade não calculada: {motivo}")
        return

    passos_wacc = sensibilidade["passos_wacc"]
    passos_crescimento = sensibilidade["passos_crescimento"]
    linhas = sensibilidade["linhas"]
    n_cols = len(passos_crescimento)

    moeda = premissas.get("moeda")
    fmt_moeda = _fmt_moeda(moeda)
    ref_wacc = _celula_ref(ABA_PREMISSAS, PREM_LINHA_WACC)
    ref_g_base = _celula_ref(ABA_PREMISSAS, PREM_LINHA_G_BASE)
    ref_g_terminal = _celula_ref(ABA_PREMISSAS, PREM_LINHA_G_TERMINAL)
    ref_fcf = _celula_ref(ABA_PREMISSAS, PREM_LINHA_FCF)
    ref_divida = _celula_ref(ABA_PREMISSAS, PREM_LINHA_DIVIDA)
    ref_acoes = _celula_ref(ABA_PREMISSAS, PREM_LINHA_ACOES)

    linha_titulo = 3
    ws.cell(row=linha_titulo, column=1,
            value="PREÇO-ALVO (cenário base) por variação de WACC (linhas) × crescimento do FCF (colunas)",
            ).font = FONTE_TITULO_SECAO

    linha_cabecalho = 5
    ws.cell(row=linha_cabecalho, column=1, value="WACC \\ Cresc.")
    ws.cell(row=linha_cabecalho, column=1).fill = FILL_CABECALHO
    ws.cell(row=linha_cabecalho, column=1).font = FONTE_CABECALHO
    for j, delta_g in enumerate(passos_crescimento):
        coluna_letra = chr(ord("B") + j)
        coord = f"{coluna_letra}{linha_cabecalho}"
        _formula(ws, cache_por_aba, coord, f"={ref_g_base}+({delta_g})", (linhas[0]["celulas"][j]["crescimento_fcf"]),
                 _FMT_PERCENT_FRACAO)
        ws[coord].fill = FILL_CALCULADO
        ws[coord].font = FONTE_CABECALHO

    for i, linha_dado in enumerate(linhas):
        linha_planilha = linha_cabecalho + 1 + i
        coord_wacc = f"A{linha_planilha}"
        _formula(ws, cache_por_aba, coord_wacc, f"={ref_wacc}+({linha_dado['delta_wacc']})",
                 linha_dado["wacc"], _FMT_PERCENT_FRACAO)
        ws[coord_wacc].fill = FILL_CALCULADO
        ws[coord_wacc].font = FONTE_CABECALHO
        for j, celula_dado in enumerate(linha_dado["celulas"]):
            coluna_letra = chr(ord("B") + j)
            coord_destino = f"{coluna_letra}{linha_planilha}"
            coord_g = f"{coluna_letra}{linha_cabecalho}"
            if not celula_dado.get("disponivel"):
                ws[coord_destino] = NAO_DISPONIVEL
                continue
            formula_preco_alvo = (
                "=("
                + "+".join(f"({ref_fcf}*(1+{coord_g})^{ano}/(1+{coord_wacc})^{ano})" for ano in range(1, 6))
                + f"+(({ref_fcf}*(1+{coord_g})^5)*(1+{ref_g_terminal}))/(({coord_wacc})-({ref_g_terminal}))"
                  f"/(1+{coord_wacc})^5"
                f"-{ref_divida})/{ref_acoes}"
            )
            _formula(ws, cache_por_aba, coord_destino, formula_preco_alvo, celula_dado.get("preco_alvo"), fmt_moeda)
            if i == len(linhas) // 2 and j == len(linha_dado["celulas"]) // 2:
                ws[coord_destino].fill = FILL_DESTAQUE
                ws[coord_destino].font = FONTE_DESTAQUE


# ============================================================
# Aba 9 - Notas e Fontes (documentação do arquivo, não é uma das 8
# abas pedidas - é metadado sobre elas)
# ============================================================

def _preencher_notas(ws, ticker: str, agora: datetime):
    ws.column_dimensions["A"].width = 110
    linhas_texto = [
        f"PREGÃO — Exportação institucional de {ticker}",
        f"Gerado em {agora.strftime('%d/%m/%Y %H:%M UTC')}.",
        "",
        "FONTES POR ABA",
        "Resumo Executivo: análise mais recente do Comitê de Especialistas, já persistida "
        "(data/coordenador_central/consolidacao.py:consolidar) — esta exportação NÃO roda o Comitê de novo.",
        "Dados Históricos: yfinance, via data/prices.py:obter_historico (1 ano, diário).",
        "Indicadores Fundamentalistas: yfinance, via data/prices.py:obter_indicadores (ponto atual) e "
        "data/prices.py:obter_fundamentos_avancados (EV/EBIT, cobertura de juros, giro de ativos, FCO "
        "anual, CAGR de receita de 3 anos — PR #408); ROIC (TTM) vs Ke via "
        "data/coordenador_central/premissas_automaticas.py:roic_vs_ke (ROIC em base TTM — soma do "
        "NOPAT dos últimos 4 trimestres civis consecutivos / capital investido do trimestre mais "
        "recente, ver data/earnings/reviewer.py:serie_historica_br — só existe quando o Comitê já "
        "analisou o ticker e há 4 trimestres consecutivos sem buraco). EV/EBIT, cobertura de juros e "
        "margem bruta não existem para bancos/"
        "seguradoras (plano de contas COSIF) — aparecem como \"Não disponível\" com o motivo real em "
        "comentário da célula, nunca um número fabricado. Ke é sempre CAPM — NUNCA WACC completo "
        "(falta Kd real).",
        "Research das Casas: biblioteca permanente de research, via data/research/comparador.py:comparar_ticker.",
        "Premissas do Valuation: automático (CAPM + crescimento sustentável), via "
        "data/coordenador_central/premissas_automaticas.py:montar_premissas_dcf.",
        "DCF / Cenários / Sensibilidade: data/coordenador_central/dcf.py "
        "(calcular_dcf / calcular_sensibilidade_dcf).",
        "",
        "FÓRMULAS NATIVAS E VALOR EM CACHE",
        "As abas DCF, Cenários e Sensibilidade usam fórmulas NATIVAS do Excel, encadeadas a partir da aba "
        "'Premissas do Valuation' (ex.: mudar o WACC lá recalcula o preço-alvo aqui, ao abrir o arquivo). "
        "openpyxl não tem motor de cálculo — cada célula de fórmula também recebe, nesta exportação, o valor "
        "já calculado pelo Python no momento da exportação, gravado como valor em cache dentro da própria "
        "célula (mesmo mecanismo que o Excel usa) — por isso o arquivo nunca abre com células de fórmula "
        "em branco/zero, mesmo antes de qualquer recálculo. Esse valor em cache fica estático até o Excel "
        "recalcular (automático na abertura, na configuração padrão) — depois de editar uma premissa, o "
        "número mostrado só reflete a edição após esse recálculo.",
        "",
        "PREMISSAS EDITÁVEIS",
        "Na aba 'Premissas do Valuation', células com fundo âmbar são premissas que você pode editar — as "
        "fórmulas de DCF/Cenários/Sensibilidade apontam pra elas. Células com fundo cinza são metadados "
        "calculados (moeda, método, fonte), não pensadas para edição.",
        "",
        "ABAS NÃO IMPLEMENTADAS NESTA EXPORTAÇÃO (decisão, não esquecimento)",
        "'Demonstrações Financeiras' e 'Comparáveis' não estão neste arquivo: a auditoria de viabilidade "
        "(docs/auditoria-exportacao-excel-viabilidade-20261203.md, seção 5) confirmou que nenhuma das duas "
        "tem módulo de dado estruturado hoje em data/ (a primeira precisaria de um parser de DRE/Balanço a "
        "partir dos documentos da CVM; a segunda, de um módulo de múltiplos entre empresas-pares do mesmo "
        "setor) — nenhuma das duas existe ainda no projeto.",
        "",
        "IMPORTAÇÃO DE VOLTA (.xlsx editado → modelo) — NÃO IMPLEMENTADA NESTA RODADA",
        "Decisão consciente, documentada na auditoria (seção 4): ler um .xlsx de volta é tecnicamente trivial "
        "com openpyxl, mas aceitar o que foi lido sem validação é o mesmo risco já materializado no incidente "
        "real do ClassificacaoProduto (TVB Radar, 2026-11-25) — um valor corrompido/mal editado numa célula, "
        "aceito sem checagem, pode gerar um preço-alvo errado que não quebra, só mente. Uma fase futura de "
        "importação precisa, como requisito (não como extra): (1) validar que o arquivo recebido é realmente "
        "um workbook deste template (mesmas abas/células-âncora); (2) validar tipo e faixa de cada campo "
        "(ex.: WACC positivo e maior que g, mesma regra que calcular_dcf já aplica); (3) mostrar um diff "
        "explícito (valor atual → valor novo) e exigir confirmação antes de escrever; (4) manter "
        "fonte_premissas/data_base atualizados com a origem da edição. Nenhum desses 4 pontos existe ainda — "
        "esta exportação só produz o arquivo, nunca lê um de volta.",
        "",
        "NUNCA PREENCHIDO COM VALOR FICTÍCIO",
        "Todo campo sem dado real aparece como célula vazia ou o texto \"Não disponível\" — nunca um número "
        "inventado. Isso inclui o caso de bancos/seguradoras: o DCF de fluxo de caixa (FCFF) frequentemente "
        "não tem FCF reportado pela fonte pra esse tipo de empresa — quando isso acontece, as abas "
        "DCF/Cenários/Sensibilidade mostram o motivo real do bloqueio, nunca uma fórmula escrita sobre uma "
        "célula vazia (que abriria com erro #VALOR! no Excel).",
    ]
    for i, texto in enumerate(linhas_texto):
        celula = ws.cell(row=i + 1, column=1, value=texto)
        celula.alignment = Alignment(wrap_text=True, vertical="top")
        if texto.isupper() or (texto and texto == texto.upper() and len(texto) > 3 and not texto[0].isdigit()):
            celula.font = FONTE_TITULO_SECAO


if __name__ == "__main__":  # pragma: no cover - uso manual: python -m jobs.export_excel TICKER saida.xlsx
    import sys

    ticker_cli = sys.argv[1] if len(sys.argv) > 1 else "PETR4"
    destino = sys.argv[2] if len(sys.argv) > 2 else f"{ticker_cli.lower()}.xlsx"
    with open(destino, "wb") as arquivo:
        arquivo.write(gerar_workbook_ticker(ticker_cli))
    print(f"Workbook gerado em {destino}")

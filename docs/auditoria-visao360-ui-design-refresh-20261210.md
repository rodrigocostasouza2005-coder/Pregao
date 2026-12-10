# Auditoria — Visão 360 / UI infra / Design system (2026-12-10)

**Missão:** só auditoria, **zero código alterado**. Escopo: `ui/visao_360_tab.py`,
`data/empresa_perfil.py`, `ui/graficos.py`, `ui/secoes.py`, `ui/visao_geral.py`,
`ui/coordenador_tab.py` (ângulo de UI; lógica de valuation é outra frente, não tocada). Saúde dos
Dados não foi tocada (regra do `CLAUDE.md`).

**O que mudou desde a última auditoria destes arquivos** (`docs/auditoria-ui-infra-visao-360-
geral-20261201.md`, baseline `b7723ba`, 2026-12-01): `git diff b7723ba..HEAD` nos 6 arquivos em
escopo = **899 linhas inseridas, 74 removidas**, via 8 PRs reais (#407 cobertura de research,
#408 14 indicadores, #409 export Excel, #412 esclarece 3 contagens, #414 governança/alocação de
capital/catalisadores/risco financeiro, #418 transparência P/VP Gordon, #419 gráfico de cotação,
#420 divergência ROE BPAC11). **Nenhuma das Fases 1-6 do plano de
`docs/auditoria-reformulacao-visual-visao360-20261205.md`** (escala tipográfica, tooltips, quebra
de texto, espaço vazio) foi implementada — a reformulação real do período foi outra: 4 blocos
novos de dado (perfil da empresa), 8 indicadores fundamentalistas novos, research reformulado,
gráfico de cotação e export para Excel. Registrado para não ser confundido nem recontado como
"já feito".

## Como esta auditoria foi feita

- Leitura linha a linha dos 6 diffs reais (`git diff b7723ba..HEAD`) de cada arquivo em escopo.
- Leitura completa de `data/prices.py` (`_linha_anual`, `_fundamentos_anuais_com_retry`,
  `obter_fundamentos_avancados`, `obter_perfil_institucional`, `_conselho_executivo_yf`,
  `_fracao_para_pct`), `data/research/comparador.py` (`cobertura_por_ticker`,
  `_roic_serie_historica`, `_indicadores_fundamentalistas`), `data/coordenador_central/
  pareceres.py` (`IDS_ANALISTAS_COMITE`, `montar_pareceres`) e `data/coordenador_central/
  premissas_automaticas.py` (`roic_vs_ke`).
- **Execução real contra rede/Supabase** (sem mock, credenciais reais em `.streamlit/
  secrets.toml`): `yf.Ticker(...).income_stmt`/`.balance_sheet` para PETR4/WEGE3/ITUB4/VALE3/AAPL
  (achado crítico desta auditoria, ver item 1); `streamlit.testing.v1.AppTest` chamando
  `ui.visao_360_tab.render_visao_360()` diretamente (mesmo padrão de
  `tests/test_visao_360_tab.py` e `tests/test_smoke_todas_abas.py` — nunca via `app.py`, que exige
  login Google real) para **PETR4** (líquido, cobertura ampla) e **BPAC11** (banco — aciona os
  guards de setor financeiro, ROE bloqueado no Comitê persistido vs. disponível agora, pouca
  cobertura de research), nos dois segmentos do seletor APROFUNDAMENTO (PARECERES default +
  RESEARCH selecionado via `at.segmented_control(...).set_value(...)`). 4 execuções reais, **zero
  exceção** em todas.
- `pytest tests/ -k "visao_360 or empresa_perfil or graficos or secoes"`.

**Limitação declarada:** nenhum browser real (extensão Chrome) foi usado — ver histórico de
instabilidade já registrado em auditorias anteriores desta linha de trabalho; não tentei abrir a
extensão nesta sessão porque as auditorias anteriores já documentaram a mesma instabilidade de
forma consistente (`docs/auditoria-reformulacao-visual-visao360-20261205.md`, seção "Limitação
declarada"). Toda validação visual aqui é AppTest + inspeção do HTML gerado — prova "o código
produz este HTML/CSS com dado real", não "isto fica assim na tela, em zoom real, em 1024px/
1920px/2560px". O HTML comparado contra `docs/design-system-guia-20261105.md` (ver item 4) é
texto estático, não captura de tela.

---

## 1. [ALTO] Giro de Ativos e CAGR Receita (3 anos) estruturalmente mortos para 100% dos tickers — `data/prices.py:1103,1141-1148`

`obter_fundamentos_avancados` lê a receita anual do `income_stmt` do yfinance pela chave literal
`"Total Revenue"`:

```python
total_revenue = _linha_anual(income, "Total Revenue")                      # linha 1103
...
if income is not None and not income.empty and "Total Revenue" in income.index:  # linha 1141
    serie_receita = income.loc["Total Revenue"]
```

Testado agora contra rede real (sem mock):

```python
>>> yf.Ticker("PETR4.SA").income_stmt.index
# 'Total Revenue' AUSENTE; 'Operating Revenue' PRESENTE
```

Confirmado para **5 tickers reais, todos os 3 setores testados pelo próprio módulo**: PETR4,
WEGE3, ITUB4, VALE3, AAPL — nenhum tem `"Total Revenue"` no `income_stmt`; todos têm
`"Operating Revenue"`. Consequência: `total_revenue` é **sempre `None`**, então:

- **`giro_ativos`** (linha 1131-1133, categoria nova "Eficiência" da Visão 360) nunca é calculado,
  para nenhum ticker — confirmado no HTML real: PETR4 (não-financeira, ativo líquido, deveria ter
  giro de ativos calculável) mostra `GIRO DE ATIVOS: —`, igual a BPAC11 (banco).
- **`cagr_receita_3a_pct`** (linha 1140-1150, categoria "Crescimento") idem — `CAGR RECEITA (3
  ANOS): —` para PETR4 e BPAC11, e a nota do rótulo cai no fallback genérico `"yfinance"` (sem o
  intervalo de anos, porque `anos_disponiveis_receita` também fica `[]`).
- A mesma lacuna se propaga ao Excel institucional (PR #409): `jobs/export_excel.py:651,657`
  escrevem `fund.get("giro_ativos")`/`fund.get("cagr_receita_3a_pct")` direto — célula sempre
  vazia, sem nenhum aviso adicional além do que a própria função de formatação já trata para
  `None`.

**Por que isto passou pela suíte de testes (130 passed, ver seção 5) sem ser pego:** os testes
(`tests/test_prices.py:1553,1629,1740` etc.) mockam o `DataFrame` do `income_stmt` com a chave
literal `"Total Revenue"` — ou seja, testam que o CÓDIGO calcula certo a partir da premissa de que
a linha existe, nunca testam a premissa em si contra a fonte real. O próprio comentário do código
(linha 1135-1137) afirma "AMBAS confirmadas não-nulas pra PETR4/WEGE3/ITUB4" — essa confirmação
foi real quando a Fase 3 foi implementada (2026-12-04), mas a estrutura que o Yahoo Finance expõe
hoje (via yfinance 1.7.0, mesma versão pinada em `requirements.txt`) já não bate: o nome da linha
mudou do lado do provedor, não da biblioteca.

**Por que não é CRÍTICO:** a tela nunca fabrica número — degrada honestamente para `"—"`,
coerente com `num()`/`moeda()` (`ui/visao_360_tab.py:347-355`) que checam `isinstance` antes de
formatar. Não há "rótulo sem dado" no sentido literal da PR #372 (nenhum valor inventado chega à
tela). **Por que é ALTO, não BAIXO:** são 2 dos ~8 indicadores novos da missão "indicadores
fundamentalistas" (categorias "Eficiência" inteira e metade de "Crescimento") **sempre vazios para
qualquer ticker do app**, com um rótulo (`yfinance · anual`) que sugere fonte normalmente
disponível — o usuário não tem como saber, só olhando o "—", que a causa é um bug de nome de
coluna e não "esta empresa específica não publica isso".

**Correção sugerida (não implementada aqui, fora do escopo de auditoria):** usar fallback
`_linha_anual(income, "Total Revenue") or _linha_anual(income, "Operating Revenue")` nas 2
chamadas (linha 1103) e no guard da série (linha 1141-1148), e atualizar os mocks de
`tests/test_prices.py` para o nome real da linha (ou para ambos, com um teste de regressão que
falharia se o yfinance mudar de novo).

---

## 2. [MÉDIO] `render_perfil_momento_mercado` — wrapper público sem nenhum chamador externo

`ui/coordenador_tab.py:2027-2031` expõe `render_perfil_momento_mercado(momento)` (wrapper público
de `_render_perfil_momento_mercado`), no mesmo padrão dos 3 wrappers-irmãos criados na mesma PR
#414 (`render_perfil_governanca`, `render_perfil_alocacao_capital`, `render_perfil_risco_financeiro`
— linhas 2014-2036). Os outros 3 são chamados de `ui/visao_360_tab.py:1200-1204`
(`_render_visao_executiva`, seção "Qualidade da gestão"/"Risco financeiro"); `
render_perfil_momento_mercado` **não é chamado por nenhum outro módulo** (confirmado por grep em
todo `ui/*.py`) — só a versão privada `_render_perfil_momento_mercado` é usada, dentro do próprio
`ui/coordenador_tab.py:1054` (`render_perfil_empresa_tab`, ANÁLISES > Perfil da Empresa).

**Não é um bug visível ao usuário:** a Visão 360 já tinha, antes desta missão, sua própria seção
de catalisadores ("Momento atual", `ui/visao_360_tab.py:1005-1032`), lendo `contexto_ticker`
diretamente via `_contexto_cacheado` (linha 281-293) — então os catalisadores aparecem na Visão
360 por outro caminho, não pela função nova. Mas é exatamente o mesmo padrão já documentado em
`docs/lacunas-visao-360-20261126.md` item 7 (`render_perfil_posicionamento`): um wrapper público
criado "para simetria" com os irmãos que ficou sem uso real fora do módulo. Consequência prática:
`data/empresa_perfil.py:_momento_mercado` (novo, PR #414) e o caminho antigo de
`_contexto_cacheado`/`contexto_ticker` calculam a MESMA informação (catalisadores CVM) para o
MESMO ticker, por 2 caminhos de cache independentes, sem a Visão 360 nunca ler o resultado do
caminho novo.

**Risco de não corrigir:** nenhum risco de dado incorreto — é duplicação de trabalho (2 consultas
de cache independentes para a mesma informação) e um wrapper público morto que confunde quem ler
o código assumindo que os 4 blocos novos do Perfil da Empresa (governança/alocação/momento/risco)
têm cobertura simétrica entre as 2 telas — não têm.

---

## 3. [BAIXO] "7 papéis fixos do Comitê" — texto literal duplicado, decoplado da contagem real

`ui/visao_360_tab.py:936` (nota da métrica COBERTURA) e `:2200` (subtítulo da lista de
especialistas) escrevem o texto literal `"7 papéis fixos"`/`"7 papéis fixos do Comitê"`, enquanto
o número real (`cobertura['n_total']`) vem de `len(analistas)` em `_cobertura_comite`
(`ui/visao_360_tab.py:717`), que por sua vez reflete `len(IDS_ANALISTAS_COMITE)` =
`data/coordenador_central/pareceres.py:67-70` (confirmado = 7 hoje, contando
`market_researcher, earnings_reviewer, valuation_comparables, macro_analyst, model_builder,
valuation_reviewer, bear_case`). Hoje os dois números coincidem (`n_total` é sempre 7 na prática,
confirmado por `AppTest` real: `COBERTURA` mostrou `7/7` para PETR4 e `3/7` para BPAC11, ambos com
denominador 7). Não é um bug atual — é um acoplamento implícito: se `IDS_ANALISTAS_COMITE` ganhar
ou perder um papel no futuro, o texto literal "7 papéis fixos" nos 2 pontos fica desatualizado
silenciosamente (nenhum teste comparando o texto contra `len(IDS_ANALISTAS_COMITE)` existe hoje).
Achado de manutenção, não de comportamento observável.

---

## 4. [POSITIVO, confirmado] Consistência de design system — nenhum padrão visual paralelo introduzido

Os 899 linhas inseridas nos 6 arquivos em escopo **não tocam `style.css`** (confirmado:
`git diff b7723ba..HEAD -- style.css` vazio) e **não introduzem nenhuma classe CSS nova nem cor
hex literal** — toda a UI nova (research reformulado, 8 indicadores, 4 blocos do Perfil da
Empresa, gráfico de cotação, botão de Excel) reaproveita exclusivamente `ds.*`
(`faixa_metricas_html`, `secao`, `lista_compacta`, `badge_html`, `variacao_html`, `pct_html`),
classes já existentes (`v360-nota`, `v360-aviso-confianca`, `v360-texto`, `ds-metrica`,
`coord-nota`) e widgets nativos do Streamlit (`st.button`, `st.download_button`,
`st.segmented_control`, `st.pills` — já no padrão Bloomberg global, ver
`docs/design-system-guia-20261105.md`). Nenhum hex novo, nenhum card de SaaS genérico, nenhum
`border-radius` arredondado introduzido. Isto contradiz, para este período específico, a suspeita
original da missão ("reformulação visual institucional... pode ter introduzido padrão visual
paralelo") — não introduziu, pelo menos nestes 6 arquivos.

---

## 5. Confirmação dos achados anteriores (PR #412, #420) — ainda corretos, não desfeitos

**PR #412 (esclarece as 3 contagens de especialistas):** confirmado presente e funcionando com
rede real. `ui/visao_360_tab.py:936` (nota "pareceres do Comitê · 7 papéis fixos") e `:955-971`
(aviso `title=` explicando a diferença entre COBERTURA e "especialista(s) acionado(s)") renderizam
sem exceção para PETR4 e BPAC11; texto exato confirmado no HTML real:
`"ⓘ "Especialista(s) acionado(s)" acima é a camada de coleta de dado - diferente da COBERTURA de
pareceres do Comitê..."`.

**PR #420 (divergência ROE BPAC11):** confirmado presente e **reproduzido com dado real hoje**.
`ui/visao_360_tab.py:1968-1988` renderizou, para BPAC11, exatamente o cenário descrito no commit:
nota explicando que o bloqueio por "dado real indisponível" reflete os fundamentos consultados
quando a análise persistida do Comitê rodou (`10/12 07:53`), e a seção "Método aplicável" (que
consulta fundamentos frescos) mostrou `ROE: 24,36%` disponível agora — **o mesmo valor citado no
comentário do commit original** (`a04a4b0`/`74eccb9`), confirmando que o cenário documentado ainda
é real hoje, não foi desfeito por nenhuma mudança posterior na mesma área.

Nenhum dos 2 PRs foi alterado desde então nas áreas revisadas.

---

## 6. Validação com rede real — PETR4 (líquido) e BPAC11 (banco, dado estruturalmente ausente)

4 execuções de `AppTest` reais (default = segmento PARECERES, depois trocado para RESEARCH via
`at.segmented_control(key=...).set_value("RESEARCH E CONSENSO")`), **zero exceção** em todas.
Verificações feitas sobre o HTML gerado:

- **Nenhum `"None"` literal** em nenhuma das 4 execuções (`grep -c "None\b"` = 0 nas 4).
- **Guards de setor financeiro corretos para BPAC11:** EV/EBITDA, EV/EBIT, P/FCF, DÍV.
  LÍQ./EBITDA, LIQUIDEZ CORRENTE, COBERTURA DE JUROS, FLUXO DE CAIXA LIVRE, CONVERSÃO
  EBITDA→CAIXA e EBITDA mostraram `"—"` (nunca um número fabricado) — 3 de 9 indicadores de
  "Saúde financeira" disponíveis para o banco, rotulado explicitamente no cabeçalho da seção
  (`"3 de 9 indicadores disponíveis"`).
- **ROIC bloqueado para BPAC11 com motivo explícito:** `"ROIC: instituição financeira/seguradora
  (Bancos) usa plano de contas regulatório próprio (COSIF)... dado não calculado para evitar
  rótulo incorreto"` — e `ROIC − Ke (p.p.)` corretamente mostrou `"—"` (guard de
  `isinstance` em `roic_ke.get("diferenca_pp")`, `ui/visao_360_tab.py:366-369`), nunca calculando
  Ke sozinho sem o ROIC.
- **Research sem cobertura para PETR4 é real, não bug:** a seção "Casas monitoradas" mostrou
  `"Sem cobertura disponível para este ativo: nenhuma casa monitorada publicou research
  estruturado sobre ele"` para PETR4 — coerente com o universo de casas hoje monitoradas
  (majoritariamente research internacional via keyword, Genial bloqueada — ver
  `docs/lacunas-visao-360-20261126.md`), não uma falha da reformulação do research (PR #407).
- **Erros de infraestrutura já conhecidos, reconfirmados, fora do escopo desta auditoria:**
  `PGRST205` (tabela `research_recomendacoes_historico` ainda não existe em produção — pendência
  já registrada em `docs/lacunas-visao-360-20261126.md`) e erro 400 do Supabase no versionamento de
  research (`research.store`) — nenhum dos dois chegou à tela do usuário (ambos tratados com
  `print()` + degradação, confirmado nos logs do processo, não na UI).

---

## 7. Suíte de testes

```
pytest tests/ -k "visao_360 or empresa_perfil or graficos or secoes" -q
→ 130 passed, 3182 deselected
```

**Nota de transparência:** a primeira tentativa de rodar com `-k` deu
`ModuleNotFoundError: No module named 'openpyxl'` na coleta de `tests/test_export_excel.py` (fora
do filtro `-k`, mas pytest coleta todos os arquivos antes de filtrar). `openpyxl` está pinado em
`requirements.txt:66` e o `import openpyxl` isolado funcionou (`3.1.5`) e `pytest
tests/test_export_excel.py` sozinho passou (19 passed) nas 2 tentativas seguintes — comportamento
não reproduzido na 2ª rodada completa (130 passed, incluindo os 19 do Excel). Ambiente compartilhado
com múltiplas sessões paralelas (ver aviso da missão) — mais consistente com uma colisão
transitória no `.venv` compartilhado do que com um defeito real de código; registrado por
transparência, não contado como achado.

---

## 8. O que NÃO foi feito, por quê

- **Validação visual real (browser/Playwright)** não foi tentada nesta sessão — limitação de
  ambiente já documentada de forma consistente em 3 auditorias anteriores desta linha de trabalho.
  Toda comparação com `docs/design-system-guia-20261105.md` (item 4) foi feita sobre o HTML
  estático gerado pelo AppTest, nunca sobre captura de tela.
- **Nenhuma correção foi implementada.** Esta PR contém só este documento.
- **Nenhum merge foi feito.** PR aberta, aguardando decisão do Rodrigo (regra do `CLAUDE.md`).

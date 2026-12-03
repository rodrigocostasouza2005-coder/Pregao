# Auditoria — Indicadores Fundamentalistas (cobertura e profundidade histórica)

Data: 2026-12-03. Missão: Fase 1 (auditoria + plano, zero código) da frente "evoluir indicadores
fundamentalistas" dentro da missão maior "Research & Valuation institucional". Regra 7 do
`CLAUDE.md` observada: nenhuma auditoria anterior cobria especificamente estas 5 dimensões em
conjunto — frentes relacionadas (`docs/auditoria-valuation-autonomo-cenarios-20261130.md`,
`docs/auditoria-morning-call-cvm-calendario-20261201.md`) são citadas onde reaproveitadas, não
refeitas.

## 1. Como foi verificado

- Leitura completa de `data/prices.py` (yfinance — cotação/múltiplos point-in-time),
  `data/earnings/cvm_dre.py` / `cvm_balanco.py` / `cvm_dfc.py` / `reviewer.py` (CVM estruturada —
  ITR trimestral consolidado) e `data/radar.py` (`linha_valuation`, `comparaveis_setor`).
- **Teste de rede real** (não suposição) contra:
  - CVM (`dados.cvm.gov.br`): HEAD request no zip ITR de 2026, 2020, 2015, 2011, 2010.
  - yfinance: `tk.info`, `tk.income_stmt` / `tk.quarterly_income_stmt`, `tk.balance_sheet` /
    `tk.quarterly_balance_sheet`, `tk.cashflow` / `tk.quarterly_cashflow` para PETR4, WEGE3
    (não-financeiras) e ITUB4 (banco, pra confirmar se a lacuna de plano de contas já documentada
    pro setor financeiro se repete nesses endpoints).
- Suítes rodadas: `tests/test_prices.py`, `tests/test_radar.py` (83 passed),
  `tests/test_earnings_cvm_balanco.py`, `tests/test_earnings_cvm_dfc.py`,
  `tests/test_earnings_cvm_dre.py`, `tests/test_earnings_reviewer.py`,
  `tests/test_earnings_reviewer_balanco_fluxo_caixa.py` (79 passed). **162 testes, 0 falhas** —
  contratos atuais confirmados, nenhuma regressão latente.

## 2. Achado estrutural #1 — duas fontes, duas profundidades, nunca combinadas

| Fonte | O que cobre hoje | Profundidade REAL confirmada | Universo |
|---|---|---|---|
| **yfinance `tk.info`** | Múltiplos/margens point-in-time (`obter_indicadores`) | Sem série — só o valor "agora" | BR + US (qualquer ticker) |
| **yfinance `tk.income_stmt`/`balance_sheet`/`cashflow`** | **Nunca usado no código hoje** (confirmado por grep — zero chamadas) | Anual: 5 exercícios (2021–2025 testado). Trimestral: 6–7 trimestres (<2 anos) | BR + US |
| **CVM ITR (`cvm_dre`/`cvm_balanco`/`cvm_dfc`)** | DRE/Balanço/DFC trimestral isolado (Q1–Q3) + YoY | Fonte tem dado desde **2011** (zip de 2010 retorna 404, 2011 retorna 200 — testado agora). Mas o código (`trimestres_candidatos_br`) **limita a janela a `hoje.year - 6`**, e a única chamada real em produção (`ui/analises_tab.py`) usa `n_trimestres=12` → cobre só **~4 anos civis** (Q1–Q3 de cada ano, nunca Q4) | Só BR, só não-financeiro |

**Conclusão sobre "5-10 anos" pedido no briefing: não é real hoje em nenhuma das duas fontes.**
yfinance entrega no máximo ~5 pontos anuais (insuficiente até para CAGR 5 anos, que precisa de 6
pontos). A CVM tem a profundidade de dado-fonte (15 anos, 2011–2026) mas o código atual usa só
uma fração dela (~4 anos) por um cap deliberado no próprio `trimestres_candidatos_br`, não por
limitação da fonte — **esforço trivial-médio pra estender** (mudar o cap + `n_trimestres`, sem
nova fonte), mas ainda assim nunca chegaria a 10 anos de trimestre isolado sem adicionar DFP
anual (hoje não lido — só ITR).

## 3. Achado estrutural #2 — setor financeiro: lacuna já documentada, reconfirmada nos novos endpoints

Testado agora contra ITUB4 real:
- `tk.info`: `grossMargins=0.0`, `ebitdaMargins=0.0`, `ebitda=None`, `freeCashflow=None`,
  `currentRatio=None`, `quickRatio=None`, `enterpriseToEbitda=None` — banco não tem o conceito de
  COGS/EBITDA/capital de giro tradicional, consistente com a filosofia já aplicada no projeto
  (`_pct_ou_none` trata `0.0` como ausência, `_ev_ebitda` exige EBITDA > 0).
- `tk.income_stmt`: sem linha "EBIT"/"Gross Profit"/"Cost Of Revenue" para ITUB4 (existem pra
  PETR4/WEGE3) — confirma que a mesma lacuna estrutural se repete no endpoint anual/trimestral
  ainda não usado pelo projeto.
- CVM: `cvm_balanco.py`/`reviewer.py` já bloqueiam bancos/seguradoras explicitamente
  (`SETORES_PLANO_CONTAS_INCOMPATIVEL`), e a conta `3.06` (Resultado Financeiro/despesa de juros)
  **não está mapeada** em `CONTAS_DRE` — achado já registrado em
  `docs/auditoria-valuation-autonomo-cenarios-20261130.md` (linha 43), aqui apenas reconfirmado
  como a causa raiz de "cobertura de juros" não existir via CVM.

**Implicação pro pedido do Rodrigo:** nenhum dos ~31 indicadores abaixo deve ser forçado pra
bancos/seguradoras sem o mesmo guard já usado em `reviewer.py`/`valuation_setorial.py` — a
tabela já indica, indicador a indicador, quando isso se aplica.

## 4. Tabela de cobertura — indicadores pedidos

Legenda de esforço: **trivial** = só matemática sobre dado já coletado nesta mesma chamada/sessão;
**médio** = precisa ler um campo novo de uma fonte já integrada (nova chamada a endpoint já
acessível, sem nova dependência); **alto** = a fonte atual não tem o dado (exigiria fonte nova,
aproximação declarada, ou reestruturação de escopo).

### Valuation

| # | Indicador | Existe? | Fonte real hoje | Profundidade histórica real | Esforço p/ completar |
|---|---|---|---|---|---|
| 1 | P/L | Sim | yfinance `tk.info.trailingPE` (`prices.py:obter_indicadores`) | Point-in-time, sem série | — |
| 2 | P/VP | Sim | yfinance `tk.info.priceToBook` | Point-in-time | — |
| 3 | EV/EBITDA | Sim | CÁLCULO_INTERNO (`radar.py:_ev_ebitda`, valor de mercado + dívida líquida, sobre EBITDA do yfinance) | Point-in-time | — |
| 4 | EV/EBIT | **Não** | — | — | **Alto** via CVM (EBIT isolado trimestral não cobre Q4 — gap já documentado em `ui/analises_tab.py:_TEXTOS_LACUNA['ev_ebit']`). **Médio** via yfinance `income_stmt` (linha "EBIT" existe, anual, nova leitura não usada hoje) |
| 5 | P/FCF | **Não** | — | — | **Trivial** — `valor_mercado` e `fluxo_caixa_livre` já coletados na mesma chamada de `obter_indicadores`; só falta a razão |
| 6 | Dividend Yield | Sim | Calculado localmente a partir do histórico de dividendos (`prices.py:_dividend_yield_12m`), mais confiável que o campo `dividendYield` do yfinance | 12 meses móveis | — |
| 7 | P/L histórico (série) | **Não** | — | — | **Alto** — exigiria lucro/ação histórico (EPS) × preço histórico; `income_stmt` dá lucro anual (5 anos) mas não há série de ações em circulação coletada; aproximação sem dado-fonte real |
| 8 | P/L vs setor | Sim | `radar.py:comparaveis_setor` (mediana do setor, `config.IBOVESPA_SETORES`, 85 tickers/21 setores, mínimo 3 pares) | Point-in-time | — |

### Rentabilidade

| # | Indicador | Existe? | Fonte real hoje | Profundidade | Esforço |
|---|---|---|---|---|---|
| 9 | ROE | Sim | yfinance `tk.info.returnOnEquity` | Point-in-time | — |
| 10 | ROIC | Parcial | CVM, só BR (`reviewer.py:_roic_pct` — NOPAT real com alíquota efetiva real, capital investido do balanço) | **Por trimestre isolado, NÃO anualizado** (decisão documentada); via yfinance `tk.info` **não existe** (testado contra PETR4/VALE3/ITUB4/MELI34 em missão anterior — yfinance só tem ROE/ROA) | — (BR já cobre o essencial); estender p/ US exigiria nova lógica sobre `income_stmt`/`balance_sheet` do yfinance (médio-alto) |
| 11 | ROA | **Não exposto** | yfinance `tk.info.returnOnAssets` **já vem no mesmo `tk.info` que `obter_indicadores` já busca** | Point-in-time | **Trivial** — zero chamada nova, só adicionar a chave |
| 12 | Margem bruta | **Não exposta no valuation atual** | yfinance `tk.info.grossMargins` já no mesmo `tk.info` (testado: PETR4=52,1%, WEGE3=33,0%, ITUB4=0.0→tratado como ausência pelo mesmo critério de `_pct_ou_none`); CVM também já calcula (`reviewer.py: margem_bruta_pct`, mas só dentro da nota trimestral, não no Valuation Radar) | Point-in-time (yfinance) / trimestral (CVM) | **Trivial** em ambas as fontes — dado já lido, só falta expor |
| 13 | Margem EBITDA | Sim | yfinance `tk.info.ebitdaMargins` | Point-in-time | — |
| 14 | Margem EBIT (operacional) | Sim | yfinance `tk.info.operatingMargins` (`margem_operacional`) | Point-in-time | — |
| 15 | Margem líquida | Sim | yfinance `tk.info.profitMargins` | Point-in-time | — |

### Crescimento

| # | Indicador | Existe? | Fonte real hoje | Profundidade | Esforço |
|---|---|---|---|---|---|
| 16 | Crescimento de receita | Parcial | yfinance `tk.info.revenueGrowth` (YoY simples) + CVM YoY trimestral (`reviewer.py`) | 1 ano (yfinance) / trimestral YoY (CVM) | — |
| 17 | Crescimento de EBITDA | **Não exposto no agregador** | CVM já calcula `ebitda_ytd_yoy_variacao_pct` dentro de `reviewer.py`/`serie_historica_br`, mas não é repassado ao Valuation Radar/`linha_valuation` | Trimestral YTD YoY (CVM) | **Trivial** — já calculado, só falta expor fora do módulo de earnings |
| 18 | Crescimento de lucro líquido | Parcial | yfinance `tk.info.earningsGrowth` + CVM YoY trimestral | 1 ano / trimestral YoY | — |
| 19 | CAGR 3 anos | **Não** | — | — | **Médio** via yfinance `income_stmt` anual (5 pontos reais testados — PETR4/WEGE3/ITUB4 2021-2025 — suficiente pra CAGR 3 anos); **alto** via CVM (precisaria DFP anual, não lido hoje, só ITR) |
| 20 | CAGR 5 anos | **Não** | — | — | **Alto** — yfinance anual só devolve 5 pontos (2021-2025 testado), insuficiente pra CAGR de 5 anos completo (precisa 6 pontos); CVM teria profundidade de fonte (2011+) mas exigiria DFP anual nova + remover o cap de 6 anos do código |
| 21 | Crescimento FCF | **Não exposto no agregador** | CVM já calcula `fcf_ytd_yoy_variacao_pct` em `reviewer.py`, não repassado ao Valuation Radar | Trimestral YTD YoY (CVM) | **Trivial** — já calculado |

### Saúde financeira

| # | Indicador | Existe? | Fonte real hoje | Profundidade | Esforço |
|---|---|---|---|---|---|
| 22 | Dívida líquida/EBITDA | Sim | `radar.py:divida_liquida_ebitda` (yfinance `totalDebt`-`totalCash` sobre `ebitda`, bloqueado se EBITDA ≤ 0) | Point-in-time | — |
| 23 | Dívida bruta / líquida | Parcial | `divida_liquida` já exposta; dívida bruta (`totalDebt`) já é lida internamente em `obter_indicadores` mas não exposta separada; CVM tem `divida_total`/`divida_curto_prazo`/`divida_longo_prazo` no balanço trimestral | Point-in-time / trimestral (CVM) | **Trivial** — campo já lido em ambas as fontes, só falta expor |
| 24 | Cobertura de juros (EBIT/despesa financeira) | **Não** | — | — | **Alto** via CVM (conta `3.06` Resultado Financeiro não mapeada em `CONTAS_DRE` — gap já documentado, exigiria mapear + validar contra dado real por empresa, risco de rótulo errado como no histórico do projeto). **Médio** via yfinance `income_stmt` (linha "Interest Expense" existe e testada em PETR4/WEGE3/ITUB4 — nova leitura, mesmo endpoint do item 19) |
| 25 | Liquidez corrente | **Não exposta** | yfinance `tk.info.currentRatio` **já vem no mesmo `tk.info`** (testado: PETR4=0,898, WEGE3=1,539, ITUB4=None — banco não tem o conceito, consistente) | Point-in-time | **Trivial** — zero chamada nova |
| 26 | Geração de caixa (FCO) | Parcial | CVM `fco_ytd`/`fco_ytd_ano_anterior` (`reviewer.py`, acumulado no ano); yfinance não expõe FCO em `tk.info` (só `freeCashflow`, já lido) — FCO bruto do yfinance exigiria `cashflow`/`quarterly_cashflow` (linha "Operating Cash Flow") | YTD trimestral (CVM); 5 anos anual / 6-7 trim (yfinance, não lido hoje) | **Trivial** expor o que a CVM já calcula; **médio** se quiser FCO puro do yfinance |

### Eficiência / capital

| # | Indicador | Existe? | Fonte real hoje | Profundidade | Esforço |
|---|---|---|---|---|---|
| 27 | Giro de ativos (receita/ativos totais) | **Não** | — | — | **Médio** — yfinance `income_stmt` ("Total Revenue") + `balance_sheet` ("Total Assets") têm os dois campos testados contra PETR4/WEGE3/ITUB4; nova leitura, cálculo é só divisão |
| 28 | Ciclo financeiro (ciclo de conversão de caixa: PMR+PME-PMP) | **Não** | — | — | **Alto** — precisa `Receivables`+`Inventory`+`Payables`+`Cost Of Revenue`+`Total Revenue`, todos confirmados existir no `balance_sheet`/`income_stmt` do yfinance (testado em PETR4/WEGE3; ITUB4 **não tem `Inventory`**, mesma lacuna estrutural de banco) — viável tecnicamente mas é o indicador mais complexo desta lista (4+ campos novos, fórmula de dias, guard de setor financeiro obrigatório) |
| 29 | CAPEX | Sim | CVM `capex_ytd` (`reviewer.py`, casado por palavra-chave no DS_CONTA — "imobilizado"/"intang") | YTD trimestral | — |
| 30 | Conversão EBITDA→caixa (FCO/EBITDA) | **Não exposta** | CVM já calcula `fco_ytd` **e** `ebitda_ytd` dentro do mesmo bloco de `reviewer.py` | YTD trimestral | **Trivial** — os dois números já existem na mesma chamada, falta só a razão |
| 31 | ROIC vs custo de capital | **Não combinado** | ROIC (CVM, trimestral, item 10) + Ke via CAPM já calculado em `data/coordenador_central/premissas_automaticas.py:_ke_capm` (PR #373) | Trimestral (ROIC) / point-in-time (Ke) | **Trivial-médio** — ambos os números já existem em módulos distintos, falta só comparar. **Ressalva real:** Ke ≠ WACC completo (falta Kd real — mesma lacuna da conta CVM `3.06`, já documentada em `docs/auditoria-valuation-autonomo-cenarios-20261130.md`); comparar ROIC contra Ke puro é uma aproximação que deve vir rotulada como tal, nunca como "ROIC vs WACC" |

## 5. Resumo por esforço

- **Já existe hoje** (sem trabalho): 13 de 31 — P/L, P/VP, EV/EBITDA, Dividend Yield, P/L vs setor,
  ROE, margem EBITDA, margem operacional, margem líquida, dívida líquida/EBITDA, CAPEX (CVM),
  ROIC (BR, trimestral), crescimento de receita/lucro (parcial, YoY simples).
- **Trivial** (só matemática ou exposição de dado já coletado, zero chamada de rede nova): 9 —
  P/FCF, ROA, margem bruta, crescimento de EBITDA (expor), crescimento de FCF (expor), dívida
  bruta (expor), conversão EBITDA→caixa, liquidez corrente, ROIC vs Ke (com ressalva de não ser
  WACC completo).
- **Médio** (nova leitura de campo já disponível na fonte — principalmente `tk.income_stmt`/
  `tk.balance_sheet`/`tk.cashflow` do yfinance, nunca usados hoje): 5 — EV/EBIT (via yfinance),
  cobertura de juros (via yfinance), CAGR 3 anos (via yfinance), giro de ativos, geração de caixa
  FCO puro (via yfinance).
- **Alto** (fonte atual não tem o dado, ou exigiria nova fonte/reestruturação de escopo): 4 —
  P/L histórico (série), CAGR 5 anos, EV/EBIT via CVM, ciclo financeiro completo.

## 6. Profundidade histórica real — não suposta

| Fonte | Anual | Trimestral | Observação |
|---|---|---|---|
| yfinance `tk.info` | — (sem série) | — (sem série) | Só o valor "agora"; é a única fonte usada hoje pros múltiplos/margens |
| yfinance `income_stmt`/`balance_sheet`/`cashflow` | **5 exercícios** (2021-2025 testado, PETR4/WEGE3/ITUB4) | **6-7 trimestres** (<2 anos, testado) | Nunca usado pelo código hoje (zero chamadas confirmadas por grep) |
| CVM ITR (dado-fonte) | — (ITR é trimestral; DFP anual não é lido) | Disponível desde **2011** (testado: zip 2011 = 200, zip 2010 = 404) | Profundidade de ~15 anos na fonte |
| CVM ITR (código atual) | — | **~4 anos civis** (Q1-Q3 apenas, `n_trimestres=12` em `ui/analises_tab.py`, cap de `hoje.year-6` em `trimestres_candidatos_br`) | Cap é decisão de código, não limite da fonte — mover o cap é esforço trivial-médio, mas nunca cobre Q4 sem DFP anual (fora de escopo atual) |

**Conclusão direta pro pedido de "5-10 anos, trimestral/anual/UDM":** hoje nenhuma fonte entrega
isso de ponta a ponta. yfinance tem teto estrutural de ~5 anos anuais / <2 anos trimestrais (a
própria API não guarda mais). CVM tem profundidade de fonte suficiente (15 anos) mas o código só
usa ~4 anos e só ITR trimestral (sem DFP anual, sem UDM calculado) — ampliar isso é viável mas é
trabalho de implementação real, não uma configuração.

## 7. Risco de comparação entre setores

Nenhum indicador desta lista deve ser comparado entre setores estruturalmente diferentes sem
contexto — o projeto já respeita isso: `comparaveis_setor` agrupa por `config.IBOVESPA_SETORES`
(85 tickers / 21 setores) e nunca mistura setores; `reviewer.py`/`cvm_balanco.py` bloqueiam
Bancos/Bancos e Serviços Financeiros/Seguros explicitamente pros indicadores que dependem do
plano de contas industrial/comercial (EBIT, EBITDA, margem bruta, capital de giro). Qualquer novo
indicador desta tabela que toque EBIT/EBITDA/margem bruta/capital de giro/ciclo financeiro deve
herdar o MESMO guard (`SETORES_PLANO_CONTAS_INCOMPATIVEL` ou equivalente) — confirmado necessário
de novo nesta auditoria (ITUB4 não tem `Inventory`/`EBIT`/`Gross Profit` nem no `tk.info` nem no
`income_stmt`/`balance_sheet` do yfinance).

## 8. O que este documento NÃO é

Isto é auditoria + mapeamento de esforço, não um plano de implementação detalhado nem código.
Nenhum arquivo de produção foi alterado nesta missão (regra 3/escopo por missão do `CLAUDE.md`) —
só este documento. Decisão de QUAIS itens "trivial" entram primeiro, e se vale estender o cap de
trimestres da CVM ou adicionar os novos endpoints do yfinance, fica para o Rodrigo decidir antes
de qualquer PR de implementação.

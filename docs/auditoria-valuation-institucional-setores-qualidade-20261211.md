# Auditoria — Valuation institucional: modelos por setor, qualidade de dados, reverse engineering de lucros (2026-12-11)

**Missão:** Fase 1 (diagnóstico puro, zero código) da missão "elevar Valuation a padrão Equity
Research Buy-Side". Escopo: `data/coordenador_central/valuation_setorial.py`,
`data/earnings/reviewer.py`, `data/earnings/{cvm_balanco,cvm_dre,cvm_dfc,cvm_itr_zip}.py`,
`data/prices.py` (`obter_fundamentos_avancados`/`obter_indicadores`), `data/saude_dados.py`,
`data/coletores_status.py`. Nenhum arquivo de produção foi alterado — só leitura de código, grep
sistemático e leitura dos 6 documentos pré-existentes listados no CLAUDE.md como "sem auditoria
repetida".

## 1. O que já estava confirmado antes desta auditoria (não refeito, só sintetizado)

- **`metodo_adequado` (P/VP Gordon vs DCF):** split por setor existe só em 2 grupos — financeiro
  (Bancos/Bancos e Serviços Financeiros/Seguros, casado por substring em `_TERMOS_FINANCEIRO`) usa
  P/VP Gordon; todo o resto usa DCF de FCFF. Dentro do DCF, há 3 classificações de `g`
  (ROE sustentável padrão, teto macro para commodity cíclica, teto macro para growth com payout
  baixo) — `docs/auditoria-valuation-autonomo-cenarios-20261130.md` e o próprio código.
- **P/VP Gordon de bancos produz "potencial" negativo grande (ex. BPAC11 -74%) por causa
  estrutural, não bug:** Ke via CAPM usa Rf à vista historicamente alta; g é travado por teto
  macro conservador; o gap Ke−g de 15-25 p.p. é sistêmico a qualquer banco/seguradora avaliado
  hoje — `docs/auditoria-pvp-gordon-bancos-20261207.md`, confirmado de novo e recalibrado
  (`LIMIAR_KE_GAP_G_PP = 11.0`, PR #437) em `docs/validacao-pos-merge-20261211.md`.
- **Cobertura de indicadores fundamentalistas (31 itens pedidos em missão anterior):** 13 já
  existiam, 9 eram "triviais" (dado já coletado, só faltava expor), 5 "médio esforço" (novo campo
  de fonte já integrada), 4 "alto esforço" (fonte não tem o dado) —
  `docs/auditoria-indicadores-fundamentalistas-20261203.md`. Boa parte dos "triviais"/"médios" já
  foi implementada depois (ROA, margem bruta, EV/EBIT, cobertura de juros, giro de ativos, CAGR
  receita 3 anos, FCO puro — ver seção 3 abaixo).
- **yfinance renomeou "Total Revenue" → "Operating Revenue" no `income_stmt`:** achado crítico de
  `docs/auditoria-visao360-ui-design-refresh-20261210.md` (Giro de Ativos e CAGR Receita
  estruturalmente mortos para 100% dos tickers), **corrigido na PR #432** com uma lista de nomes
  (`_NOMES_RECEITA_ANUAL`) e funções de fallback genéricas — confirmado funcionando com rede real
  para 6 tickers (incluindo bancos/BDR) em `docs/validacao-pos-merge-20261211.md`. **Não repito
  este achado** — só confirmo (seção 3, item 13) se o padrão de fallback é reaproveitável.
- **Saúde dos Dados (coletores):** infraestrutura real (não ingênua) — `ultimo_sucesso_em` só
  avança com sucesso real, 10 estados possíveis, self-test de escrita+leitura, 46 coletores
  registrados — `docs/auditoria-coletores-saude-dados-20261201.md`. O mesmo documento achou um gap
  real: `cvm_dfc.py`/`cvm_balanco.py` chamavam `registrar_tentativa` com nomes que não existiam em
  `REGISTRO_COLETORES` (coletor "invisível", não "vermelho"). **Confirmado nesta auditoria que esse
  gap específico já foi corrigido** — "CVM (Fluxo de Caixa trimestral)" e "CVM (Balanco
  trimestral)" aparecem hoje em `data/saude_dados.py:736,747`. Ver item 14 abaixo para uma
  recorrência nova do mesmo padrão de bug.
- **Cache compartilhado do zip CVM (PR #424/#436):** achado real de disponibilidade (uma falha
  transitória da CVM derruba os 5 demonstrativos simultaneamente por até 6h) + fix do cooldown
  de falha para 10 min (de 6h) — `docs/auditoria-earnings-cvm-morningcall-refresh-20261210.md`,
  confirmado funcionando em `docs/validacao-pos-merge-20261211.md`.
- **Earnings Reviewer já bloqueia bancos/seguradoras** por plano de contas COSIF incompatível
  (`SETORES_PLANO_CONTAS_INCOMPATIVEL`), nunca rotula número real com rótulo errado — achado de
  2026-10-30, reconfirmado em várias auditorias desde então.

## 2. Como esta auditoria foi feita

Leitura completa de `data/coordenador_central/valuation_setorial.py`, `data/earnings/reviewer.py`
(942 linhas), `data/earnings/cvm_balanco.py`/`cvm_dre.py`/`cvm_dfc.py`/`cvm_itr_zip.py` (trechos
estruturais: `fonte_nome`/`fonte_url`/`dt_referencia`/`moeda`/`escala_moeda`, `_NOME_COLETOR`,
guards de setor), `data/prices.py:791-1260` (`obter_indicadores`, `obter_fundamentos_avancados`,
`_fundamentos_anuais_com_retry`, `_linha_anual_qualquer`), `data/saude_dados.py` (`REGISTRO_
COLETORES` completo, ~40 entradas lidas nome a nome) e `data/coletores_status.py` (reaproveitado
de `docs/auditoria-coletores-saude-dados-20261201.md`, não relido linha a linha — regra 7). Grep
sistemático por termo em todo `data/` para cada indicador setorial pedido (ROE/ROA/P-VP/LPA,
inadimplência/Basileia/custo de crédito/margem financeira, sinistralidade/combined ratio/prêmios/
solvência, same store sales/giro de estoque/ROIC/expansão de lojas, receita contratada/base de
ativos regulatórios/WACC regulatório, VGV/landbank/margem de incorporação/NAV, CAC/LTV/retenção/
unit economics) e por padrão de qualidade de dado (normalizado/recorrente, contas a receber vs.
receita, estoque vs. venda, dívida vs. caixa, diluição acionária). Nenhuma chamada de rede foi
necessária para esta fase (é leitura de código + grep); os achados sobre comportamento real (ex.
nomes de linha do yfinance) foram herdados dos documentos de 2026-12-10/11 já citados, não
reexecutados.

## 3. Achados novos — Modelos específicos por setor (7 setores pedidos)

### 3.1 Bancos — PARCIAL (indicadores genéricos existem; nada regulatório/setorial)

| Indicador pedido | Existe? | Onde |
|---|---|---|
| ROE | Sim | `data/prices.py:822` (yfinance `returnOnEquity`) |
| ROA | Sim | `data/prices.py:886` (yfinance `returnOnAssets`, exposto desde a Fase 3 de 2026-12-04) |
| P/VP | Sim | `data/prices.py:819` (yfinance `priceToBook`) — e é a base do método de valuation dedicado (`calcular_pvp_justo_gordon`) |
| LPA (lucro por ação) | **Não** | Nenhuma ocorrência de EPS/LPA em `data/prices.py` (grep confirmado) |
| Crescimento de carteira de crédito | **Não** | Nenhum campo — yfinance não reporta, CVM está bloqueada pra bancos (COSIF) |
| Inadimplência | **Não** (só texto editorial) | `data/radar_setorial.py:59-70` só usa "inadimplência" como palavra-chave de notícia/narrativa setorial, nunca um número calculado |
| Provisões | **Não** | — |
| Basileia (índice de capital) | **Não** | Citado só na docstring de `valuation_setorial.py:24` como justificativa textual do método, nunca um dado coletado |
| Custo de crédito | **Não** | — |
| Margem financeira | **Não** | — |
| Residual Income / Excess Return | **Não** | `valuation_setorial.py` só define `METODO_DCF_FCFF`/`METODO_PVP_GORDON` — nenhuma menção a "residual income"/"excess return" em todo `data/` (grep confirmado) |

**Veredito: PARCIAL.** ROE/ROA/P/VP são genéricos (yfinance, qualquer ticker), não específicos de
banco, e já alimentam o único método de valuation dedicado ao setor (P/VP Gordon). Todo o resto
pedido (crescimento de carteira, inadimplência, provisões, Basileia, custo de crédito, margem
financeira, Residual Income) é lacuna total — zero coleta, zero cálculo, em qualquer lugar do app.

### 3.2 Seguradoras — AUSENTE

Nenhuma ocorrência de sinistralidade/combined ratio/prêmios/reservas técnicas/solvência como
indicador calculado em todo `data/` (grep confirmado). "Sinistralidade" aparece uma única vez, em
`data/radar_setorial.py:206`, como palavra em texto narrativo ("índices de sinistralidade nos
balanços...") — não um número extraído de nenhuma fonte. Seguradoras usam o mesmo P/VP Gordon dos
bancos (`e_instituicao_financeira` cobre "seguro"/"seguros"/"seguridade"/"previdencia"/"resseguro"),
com os mesmos ROE/ROA/P/VP genéricos da seção 3.1 — nenhum indicador específico do setor.

### 3.3 Varejo — AUSENTE (exceto ROIC genérico, só BR, não-exclusivo do setor)

Same Store Sales, giro de estoque, expansão de lojas: zero ocorrência em todo `data/` (grep
confirmado). ROIC existe (`data/earnings/reviewer.py:_roic_pct`, CVM, por trimestre isolado, não
anualizado) mas é um indicador genérico calculado pra qualquer não-financeira, não específico de
Varejo — Varejo só ganha tratamento diferenciado em um lugar: `_TERMOS_GROWTH_SETOR` inclui
"varejo" para decidir *qual g usar dentro do DCF* quando o ROE sustentável sai negativo (seção 1),
o que é sobre crescimento perpétuo genérico, não sobre nenhum indicador de varejo per se.

### 3.4 Utilities — AUSENTE total

Receita contratada, base de ativos regulatórios, WACC regulatório: zero ocorrência em todo `data/`
(grep confirmado, incluindo em `valuation_setorial.py`, que nem tem "utilities"/"energia elétrica"
em nenhuma das 3 listas de setor). Utilities usa o DCF de FCFF padrão, sem nenhuma adaptação.

### 3.5 Commodities — PARCIAL (só a salvaguarda de ciclo no `g`, nada de preço/custo/volume/reserva)

`valuation_setorial.py` tem uma classificação dedicada (`CLASSIFICACAO_G_TETO_MACRO_COMMODITY`,
`_TERMOS_COMMODITY` cobrindo mineração/siderurgia/petróleo e gás/agro e alimentos/papel e celulose)
que **é, sim, a proteção pedida pelo Rodrigo** contra projetar o ROE×(1−payout) de um ano de ciclo
favorável como crescimento perpétuo — confirmado no código (linhas 85-110, 277-287) e documentado
com o caso real VALE3 (payout 508,2% em 2026-11-30). A docstring do módulo (linhas 60-66) é
explícita sobre o limite: "o ideal seria normalizar o crescimento pelo CICLO de preço da
commodity, mas o PREGÃO não tem (e esta missão não cria) uma fonte de preço de ciclo normalizado".
Preços internacionais/curva, custos de produção, volume produzido, reservas: zero ocorrência em
`data/` (grep confirmado) — não existe nenhuma dessas 4 séries em nenhum coletor do projeto.

**Veredito: PARCIAL, não AUSENTE** — é o único dos 7 setores em que existe uma salvaguarda real e
testada contra o risco específico que o Rodrigo citou (ciclo favorável → g perpétuo inflado), só
que ela age sobre o `g` do DCF genérico, não é um modelo de valuation dedicado a commodities (sem
preço de ciclo, custo de produção, volume ou reserva).

### 3.6 Imobiliário — AUSENTE total

VGV, landbank, margem de incorporação, velocidade de vendas, NAV: zero ocorrência em todo `data/`
(grep confirmado). Nenhuma das 3 listas de `valuation_setorial.py` menciona "imobiliário"/
"construção civil"/"incorporação" — empresas do setor usam o DCF de FCFF padrão sem nenhuma
adaptação, nem mesmo a classificação growth/commodity do `g`.

### 3.7 Tecnologia/crescimento — PARCIAL (só a salvaguarda de `g`, unit economics explicitamente fora)

"Tecnologia" está em `_TERMOS_GROWTH_SETOR` (junto com varejo/saúde) — mesma lógica da seção 3.3:
quando o ROE sustentável sai negativo E o payout real é baixo (<30%, `config.PAYOUT_MAXIMO_
GROWTH`), o teto macro substitui o ROE da fase atual como `g`, em vez de bloquear o DCF. A própria
docstring (linhas 69-72, 293-294) é explícita: "o modelo correto seria unit economics/trajetória
até geração de caixa (CAC/LTV), dado que o projeto não coleta hoje (fora de escopo)". CAC, LTV,
retenção/churn, unit economics: zero ocorrência em `data/` fora dessas 2 menções na docstring
(grep confirmado) — não é um dado coletado, é uma limitação documentada.

### 3.8 Confirmação do estado real (não inflar o veredito)

**Dos 7 setores pedidos, nenhum tem um modelo de valuation DEDICADO além do split binário
Bancos/Seguros (P/VP Gordon) vs. resto (DCF de FCFF).** Dentro do DCF, 2 dos 5 setores restantes
(Commodities e Tecnologia/Varejo-growth) recebem uma adaptação pontual e real no crescimento
perpétuo `g` — não no método em si, não nos outros indicadores pedidos (sinistralidade, SSS, VGV,
receita contratada, CAC/LTV, etc. seguem 100% ausentes). Utilities e Imobiliário não recebem
nenhuma adaptação, nem essa. Nenhum dos indicadores operacionais específicos de setor pedidos
(ROE bancário separado do ROE genérico, combined ratio, SSS, receita contratada, VGV, CAC) existe
em NENHUM lugar do pipeline, nem fora do valuation (confirmado por grep em todo `data/`, não só
no módulo de valuation) — a única exceção parcial é ROE/ROA/P/VP/ROIC, que já existem mas são
genéricos (qualquer setor), não calculados ou interpretados de forma específica para banco/varejo/
etc.

## 4. Achados novos — Qualidade dos dados / reverse engineering de lucros

### 9. Lucro reportado vs. recorrente vs. normalizado — AUSENTE

Nenhuma camada separa lucro reportado de lucro recorrente/normalizado. A única menção a "não
recorrente" em todo `data/` é texto educativo estático em
`data/earnings/reviewer.py:_nota_educativa_receita_vs_lucro` (linhas 242-256): quando lucro e
receita YoY divergem >3 p.p., a nota **sugere em texto** que "pode ser... efeito de evento não
recorrente (ex: venda de ativo, crédito fiscal, efeito cambial)" como uma de várias hipóteses
possíveis — mas isso é um texto de educação financeira genérico, nunca um cálculo real que isole o
item não-recorrente do número reportado. Nenhum lucro "normalizado" é calculado em nenhum lugar.

### 10. Detecção de red flags contábeis — AUSENTE total (confirmado, nenhum achado parcial)

Contas a receber crescendo acima da receita, estoque crescendo sem venda proporcional, dívida
crescendo mais que caixa, CAPEX insuficiente, diluição acionária: zero ocorrência de qualquer uma
dessas lógicas em `data/` (grep confirmado por todos os termos). Isso é esperado, dado o que já se
sabia do projeto (nenhuma auditoria anterior já tinha indicado o contrário) — **confirmo como
lacuna total, não infracionada por nenhum achado parcial.**

### 11. `data/earnings/reviewer.py` — o que ele realmente revisa: organização + alguma consistência, NÃO uma camada de qualidade de dado completa

Lendo o módulo (942 linhas) por completo: ele (a) busca/organiza dado real da CVM (DRE/Balanço/
DFC) e da SEC, (b) calcula métricas derivadas reais (margem bruta, ROIC por trimestre, EBITDA
histórico via add-back de D&A, variação YoY/QoQ com a correção de sinal para base negativa), (c)
separa explicitamente FATO de [INTERPRETAÇÃO] (nunca mistura as duas), e (d)
`comparar_com_versao_anterior` **é**, de fato, um checador leve de consistência: compara a direção
YoY de cada métrica entre 2 versões persistidas da mesma nota e sinaliza quando a direção mudou
(alta↔queda) — a forma mais próxima de "qualidade de dado" que o módulo tem. Mas não há nenhuma
verificação cruzada de plausibilidade (outlier, divergência entre fontes, red flag contábil da
seção 10) — é uma camada de organização/cálculo com UM mecanismo pontual de consistência
(mudança de direção YoY), não um motor de qualidade de dado no sentido do pedido do Rodrigo
(detecção de inconsistência estrutural, red flags, dado suspeito).

**Veredito: PARCIAL** — isso importa pro desenho futuro: um motor de "reverse engineering de
lucros" teria que ser construído como módulo novo, reaproveitando os números já calculados aqui
(ROIC, margem bruta, EBITDA, FCO/FCF/CAPEX, dívida líquida — todos já existem em
`_montar_balanco_fluxo_caixa`), não estendendo `reviewer.py` para fazer uma tarefa fora do que ele
foi desenhado pra fazer.

## 5. Achados novos — Qualidade/confiabilidade dos dados em geral

### 12. Rastreabilidade (fonte/data/moeda/período/real-vs-estimado) — COMPLETO no lado CVM, PARCIAL no lado yfinance

Exemplo real do lado CVM (`data/earnings/cvm_balanco.py:171-177`, confirmado por leitura direta):
todo retorno carrega `"ano"`, `"trimestre"`, `"dt_referencia"`, `"moeda"`, `"escala_moeda"`,
`"fonte_url"`, `"fonte_nome"` explícitos — os 3 módulos CVM (`cvm_balanco`/`cvm_dre`/`cvm_dfc`)
seguem o mesmo padrão (confirmado por grep nos 3 arquivos). "Real vs. estimado" é garantido pelo
princípio geral do projeto (nunca estima, sempre `None`), não por uma chave explícita no dict.

Exemplo real do lado yfinance (`data/prices.py:obter_fundamentos_avancados`, retorno em
linhas 1203-1211): `{"ev_ebit": ..., "cobertura_juros": ..., "giro_ativos": ..., "fco": ...,
"cagr_receita_3a_pct": ..., "anos_disponiveis_receita": [...], "_coletado_em":
"2026-...isoformat"}` — tem `_coletado_em` (data de coleta) e `anos_disponiveis_receita` (o único
indicador desta lista que expõe explicitamente seu período real), mas **não** tem moeda por campo
(só existe `moeda_fonte` no dict de `obter_indicadores`, um nível acima, não neste), não tem
"período de referência" por indicador (cada campo é implicitamente "exercício mais recente", nunca
rotulado como tal no próprio dict) e não tem flag "real vs. estimado" explícita (é sempre real por
convenção, nunca por campo).

**Veredito: PARCIAL** — COMPLETO para CVM (rastreabilidade por registro, com todos os 5 metadados
pedidos), PARCIAL para yfinance (tem data de coleta, não tem moeda/período explícitos por campo).

### 13. Validações de qualidade — mistura de COMPLETO, PARCIAL e AUSENTE por tipo

| Validação pedida | Veredito | Evidência |
|---|---|---|
| Dado ausente | **COMPLETO** | Padrão onipresente — `None` em vez de estimativa, confirmado em todos os módulos lidos |
| Duplicado | **PARCIAL** | Só existe para earnings: `reviewer.py:salvar_versao` compara `metricas` contra a última versão persistida do mesmo ticker/período antes de inserir — não existe para nenhuma outra fonte (ex: research, notícias usam TTL/retenção, não dedup por conteúdo) |
| Moeda diferente | **PARCIAL** | `_em_reais_absolutos`/`escala_moeda` tratam MIL/MILHÃO por FONTE (balanço pode divergir do DFC do mesmo trimestre, tratado) — mas nunca cruza BRL (CVM) com USD (yfinance/SEC) para o mesmo ticker; não existe esse cenário hoje porque cada ticker usa uma fonte só, mas não há validação formal se isso mudar |
| Período inconsistente | **COMPLETO** | Casamento explícito por (ticker, ano, trimestre) em toda a cadeia CVM; `trimestres_candidatos_br` só considera trimestres já fechados no calendário |
| Balanço desatualizado | **COMPLETO** | `saude_dados.classificar_estado`/`idade_maxima_horas` por coletor, estados dedicados (`DADOS_DESATUALIZADOS`) |
| Divergência entre fontes | **AUSENTE** | Nenhum ponto do código compara o MESMO indicador vindo de 2 fontes diferentes (ex: ROE do yfinance vs. ROE calculável da CVM) — cada fonte é consumida isoladamente |
| Valor extremo (outlier) | **AUSENTE** (decisão deliberada, não omissão) | `data/prices.py:854-863` documenta explicitamente o caso CASH3 (`earningsGrowth`=707,7%) como "não filtrado/capado sem critério" — o projeto escolheu nunca suprimir um valor real extremo, mas também não tem nenhum AVISO de que o valor é estatisticamente extremo |
| Mudança de nomenclatura de indicador | **MECANISMO reaproveitável, cobertura PONTUAL** | `_linha_anual_qualquer`/`_nome_linha_presente` (`data/prices.py:1025-1047`) são funções GENÉRICAS que recebem uma lista de nomes candidatos e tentam cada um em ordem — não são específicas de receita. Mas hoje só `_NOMES_RECEITA_ANUAL` (receita) usa essa lista; EBIT, Interest Expense, Total Assets e Operating Cash Flow (as outras 4 linhas lidas de `income_stmt`/`balance_sheet`/`cashflow` na mesma função) continuam usando `_linha_anual` com um nome único, sem fallback — se o yfinance renomear qualquer uma dessas 4, o mesmo bug do #432 se repete sem proteção |

### 14. Cobertura de `saude_dados.py`/`coletores_status` — PARCIAL, com uma recorrência NOVA do mesmo padrão de bug já visto 7+ vezes

Confirmado (leitura de `REGISTRO_COLETORES`, ~40 entradas): cobre CVM (DRE/Balanço/DFC/FCA/IPE),
yfinance (MERCADO, EQUITY Fundamentos, MACRO Cenário Global), 17 casas de research, SEC EDGAR,
Earnings Reviewer, Morning Call, Radar de Quedas. **O gap de "CVM (Fluxo de Caixa trimestral)"/
"CVM (Balanco trimestral)" ausentes do registro, achado em `docs/auditoria-coletores-saude-
dados-20261201.md`, já foi corrigido** — ambos aparecem hoje em `data/saude_dados.py:736,747`.

**Achado NOVO desta auditoria:** `data/prices.py:978` define
`_NOME_COLETOR_FUNDAMENTOS_ANUAIS = "EQUITY (Fundamentos anuais)"`, usado por
`_fundamentos_anuais_com_retry` (linhas 1095,1104,1112) para chamar `registrar_tentativa` de
verdade — é o coletor que alimenta exatamente os indicadores desta missão (EV/EBIT, cobertura de
juros, giro de ativos, FCO, CAGR receita 3 anos), introduzido em 2026-12-04. Esse nome **não existe
em `REGISTRO_COLETORES`** (confirmado por grep em todo `data/saude_dados.py` — só "EQUITY
(Fundamentos)", o coletor mais antigo baseado em `tk.info`, está registrado). É a mesma classe de
bug da seção 2.1 de `docs/auditoria-coletores-saude-dados-20261201.md` ("já se repetiu pelo menos 7
vezes na história do projeto") — agora uma 8ª instância, e justamente no coletor mais relevante
para a missão de Valuation institucional: se "EQUITY (Fundamentos anuais)" começar a falhar (ex.
novo rename do yfinance), a aba Saúde dos Dados nunca vai mostrar nem "OK" nem "falha" para ele —
fica invisível.

**Veredito: PARCIAL.** Cobertura real e ampla hoje, mas o mecanismo que deveria impedir essa classe
específica de gap (Fase B sugerida em `docs/auditoria-coletores-saude-dados-20261201.md` — checador
automático por AST/grep comparando todo call site de `registrar_tentativa` contra
`REGISTRO_COLETORES`) nunca foi implementado, e o gap se repetiu de novo.

## 6. As 3 lacunas de maior impacto

1. **Nenhum dos 7 setores pedidos tem um modelo de valuation ou conjunto de indicadores
   operacionais verdadeiramente dedicado** — o app resolve "banco ≠ resto" (P/VP Gordon) e dá uma
   proteção pontual ao crescimento perpétuo de commodities/growth, mas sinistralidade, combined
   ratio, SSS, giro de estoque, receita contratada, WACC regulatório, VGV, landbank, CAC, LTV —
   nenhum existe, em nenhum lugar do pipeline (não só no valuation). Isto é a lacuna estrutural
   central do pedido do Rodrigo: o terminal ainda avalia buy-side com uma régua essencialmente
   genérica (DCF/P-VP com ROE/g), não com o ferramental setorial que a missão pede.

2. **Zero camada de qualidade/reverse-engineering de lucro** — nenhuma distinção reportado vs.
   recorrente vs. normalizado, nenhuma detecção de red flag contábil (recebíveis vs. receita,
   estoque vs. venda, dívida vs. caixa, CAPEX insuficiente, diluição). `reviewer.py` organiza e
   calcula bem (ROIC, EBITDA, margem, FCO/FCF), e tem UM mecanismo pontual de consistência
   (mudança de direção YoY entre versões), mas não é, e não foi desenhado para ser, um motor de
   qualidade de dado no sentido pedido — qualquer coisa nessa linha é construção nova, não extensão
   natural do que já existe.

3. **O mecanismo de proteção contra rename de campo do yfinance existe mas só protege 1 de 5
   linhas usadas, e o coletor mais novo relevante pra esta missão (EQUITY Fundamentos anuais)
   está invisível na Saúde dos Dados** — ambos são recorrências do MESMO padrão de risco (fonte
   externa muda, o projeto não teria como saber): `_linha_anual_qualquer` é genérica e reaproveitável,
   mas só `_NOMES_RECEITA_ANUAL` a usa (EBIT/Interest Expense/Total Assets/Operating Cash Flow
   seguem vulneráveis ao mesmo bug do #432); e o gap de inventário de coletor (seção 14) já se
   repetiu 8 vezes porque o checador estrutural existente nunca valida call sites reais contra o
   registro. As duas são correções baratas e de baixo risco se o Rodrigo quiser agir, mas nenhuma
   foi implementada nesta auditoria (fora de escopo — diagnóstico puro).

## 7. O que este documento NÃO é

Diagnóstico + mapeamento de lacunas, não um plano de implementação nem código. Nenhum arquivo de
produção foi alterado nesta missão — só este documento. Nenhuma das 3 lacunas da seção 6, nem
nenhum achado da seção 3-5, foi corrigido aqui; decisão de prioridade e escopo de implementação
fica para o Rodrigo decidir antes de qualquer PR de código.

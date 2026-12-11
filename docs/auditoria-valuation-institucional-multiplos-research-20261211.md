# Auditoria — Múltiplos e Research/Consenso institucional (2026-12-11)

**Missão:** Fase 1 (diagnóstico, zero código) da missão "elevar Valuation a padrão
Equity Research Buy-Side institucional". Escopo: seção 4 (Múltiplos) e seção 8
(Research e consenso) do pedido do Rodrigo. Trabalho feito em
`C:\Users\Dell\Projects\pregao-audit-valuation-institucional-multiplos-research-consenso`
(worktree isolado, branch `auditoria/valuation-institucional-multiplos-research-consenso-20261211`,
`origin/main` em `94149a7`). `.streamlit/secrets.toml` real copiado — chamadas de
rede/Supabase reais foram feitas (interpretador `~/Projects/pregao/.venv`). Nenhum
código alterado — auditoria pura.

**Regra "sem auditoria repetida" (CLAUDE.md item 7):** os 7 documentos listados no
pedido foram lidos por completo ANTES de investigar qualquer coisa do zero. A seção 1
abaixo sintetiza (com citação) o que já estava confirmado; a seção 2 só registra achado
novo ou reconfirmação pontual feita com dado real de produção agora (2026-12-11).

---

## 1. O que já está confirmado (não remedido, só citado)

- **BTG Pactual Research bloqueada (HTTP 403, Akamai)** desde 2026-12-01 —
  `docs/auditoria-research-news-refresh-20261210.md` seção 1 e
  `docs/validacao-pos-merge-20261211.md` seção 3. `research_itens` da BTG em 0 linhas
  (retenção de 5 dias já evictou tudo). Reconfirmado abaixo (seção 2.6) que continua
  assim hoje, agora 10 dias corridos.
- **`research_itens_historico` aplicada em produção, 0 linhas, sem consumidor** —
  `docs/auditoria-research-news-refresh-20261210.md` seção 6. É versionamento de
  *relatórios* (título/data/recomendação/preço-alvo republicados), não série de
  múltiplos financeiros — relevante para não confundir com o item 5 desta auditoria.
- **`research_recomendacoes_historico` inexistente (PGRST205)** — citado em
  `docs/auditoria-research-news-refresh-20261210.md` seção 10, reaproveitando
  `docs/investigacao-ke-via-research-20261207.md`.
- **13 casas com `disponivel=True` hoje** (Genial Lives, BTG, Monte Bravo, Nord,
  JPMorgan, BofA Institute, Morgan Stanley, Citi, Goldman Sachs, Jefferies, Deutsche
  Bank, Levante, UBS CIO Insights) — confirmado estável desde
  `docs/auditoria-research-news-refresh-20261210.md` seção 4 (13 casas,
  `web/contratos/casas_research.json` coerente).
- **Extração de IA (`research_premissas`) é lazy/sob-demanda, nunca em lote** —
  `docs/investigacao-viabilidade-extracao-lote-20261207.md`: capacidade viável a custo
  zero é de ~12-23 itens `tipo=ACOES`/dia (TPD da Groq é o teto, não RPD), contra um
  fluxo de ~1.000-1.500 itens ACOES novos/dia — nunca cobre o estoque. Não re-medido
  aqui; usado como explicação da causa raiz do achado novo da seção 2.6/2.8 abaixo.
- **Fallback mecânico de P/L setorial (`_parecer_valuation`) é cego a ROE/qualidade
  por desenho** — `docs/auditoria-fallback-pl-setorial-20261208.md`: a fórmula usa só
  preço/P/L próprio/P/L mediano do setor; PINE4 (maior ROE do grupo testado) ganha
  COMPRA só porque o P/L está baixo, ITUB4/WEGE3 (ROE bons/excelentes) ganham VENDA só
  porque o P/L está alto. Não remedido aqui — citado porque é adjacente ao item 4 desta
  auditoria (a pergunta aqui é sobre a mediana/dispersão em si, não sobre esse
  consumidor específico).
- **`comparaveis_setor` já tem teto `min(len(pares), 8)` em `max_workers` e retry
  sequencial de ROE** (PRs #434/#437, validados em `docs/validacao-pos-merge-20261211.md`
  seção 2) — ROE agora fecha 9/10 e 12/12 pares nos casos testados, ao custo de até
  ~35s em setores grandes. Não remedido aqui.

---

## 2. Achados por item (numeração do pedido)

### Item 1 — Quais múltiplos são calculados de fato com dado real

Lido `data/radar.py` (`linha_valuation`, `_ev_ebitda`), `data/prices.py`
(`obter_indicadores`, `obter_fundamentos_avancados`) e os consumidores em
`ui/analises_tab.py`/`ui/visao_360_tab.py`. Grep confirma **zero** ocorrência de
`ev_receita`/`peg`/`forward_pl`/`price_to_sales` em todo `data/`.

| Múltiplo | Real, a nível individual? | Fonte | Entra na mediana de `comparaveis_setor`? |
|---|---|---|---|
| P/L (histórico/trailing) | **Sim** | `obter_indicadores().pl` ← `trailingPE` (yfinance) | Sim |
| P/L (projetado/forward) | **Não — AUSENTE** | nenhum campo forward P/E em todo o código | — |
| P/VP | **Sim** | `obter_indicadores().pvp` | Sim |
| EV/EBITDA | **Sim** (CÁLCULO_INTERNO) | `data/radar.py:_ev_ebitda`, exposto em `analises_tab.py`/`visao_360_tab.py` | **Não** |
| EV/EBIT | **Sim** (CÁLCULO_INTERNO) | `data/prices.py:obter_fundamentos_avancados`, exposto em `visao_360_tab.py:1384` — com lacuna documentada (EBIT trimestral da CVM não cobre o 4º trimestre, ver `analises_tab.py:681`) | **Não** |
| EV/Receita | **Não — AUSENTE** | nenhuma ocorrência no código | — |
| P/FCF | **Sim** | `obter_indicadores().p_fcf`, exposto em `linha_valuation` | **Não** |
| Dividend Yield | **Sim** | `obter_indicadores().dividend_yield` | Sim |
| PEG | **Não — AUSENTE** | nenhuma ocorrência no código | — |

**Veredito: PARCIAL.** 6 de 8 múltiplos pedidos têm dado real a nível individual
(P/L trailing, P/VP, EV/EBITDA, EV/EBIT, P/FCF, DY); P/L projetado, EV/Receita e PEG
são lacuna real (AUSENTE). Do subconjunto de 6 que existem, só 3 (P/L, P/VP, DY)
alimentam a comparação setorial — EV/EBITDA, EV/EBIT e P/FCF nunca entram em
`comparaveis_setor`, apesar de já serem calculados individualmente.

### Item 2 — Critério de seleção de pares/comparáveis

Lido `data/radar.py:392-404` com atenção:

```python
setor = config.IBOVESPA_SETORES.get(ticker)
pares = [t for t, s in config.IBOVESPA_SETORES.items() if s == setor and t != ticker]
```

**O critério de inclusão é único e exclusivamente "mesmo rótulo setorial"** (universo
de 150 tickers/21 setores, IBrA desde o PR #411). Não há nenhum filtro adicional por
tamanho (valor de mercado), margem, crescimento, rentabilidade (ROE é **calculado e
reportado** como mediana, mas nunca usado para **filtrar** quem entra no grupo de
pares), alavancagem, liquidez ou geografia (um ADR/BDR cairia no mesmo grupo que uma
ação local do mesmo setor, se ambos tivessem entrada em `IBOVESPA_SETORES`). Não há
exclusão por critério de qualidade/exclusão de pares "ruins" — só a exclusão do próprio
ticker (`t != ticker`).

Isso já é evidenciado por um achado anterior reaproveitado (seção 1): o setor "Bancos"
mistura bancões de varejo com bancos de nicho/investimento (perfis de negócio e
P/L mediano bem diferentes — 5,75x vs. 7,15x) só porque caem no mesmo rótulo —
confirma que o critério é puramente categórico/unidimensional, nunca multidimensional.

**Veredito: AUSENTE** (critério multidimensional de comparabilidade). Existe só
classificação por setor — nenhuma das 6 dimensões pedidas (tamanho/margem/crescimento/
rentabilidade/alavancagem/geografia) filtra a amostra.

### Item 3 — O que é exibido (empresa + pares + justificativa + múltiplos individuais + mediana + média + dispersão + histórico)

Confirmado por leitura de código em `ui/analises_tab.py:126-159`
(`_dialog_comparativo_setor_empresa`) e `ui/radar_tab.py:275-286` — os dois únicos
consumidores de `comparaveis_setor` na UI:

| Subitem pedido | Exibido? | Evidência |
|---|---|---|
| Empresa analisada | Sim | ticker no título do diálogo |
| Pares (lista de nomes/tickers) | **Não** | `comparaveis_setor` nunca retorna a lista de tickers dos pares, só `pares_considerados` (contagem) — a UI mostra só o número |
| Justificativa da seleção | **Parcial** | só um texto genérico fixo de ressalva metodológica ("classificação setorial própria do PREGÃO... não é índice oficial") — nunca lista quais tickers entraram nem por quê |
| Múltiplos individuais (por par) | **Não** | só a mediana agregada; nenhum múltiplo de nenhum par isolado chega à UI |
| Mediana | Sim | P/L, P/VP, DY (`ui/analises_tab.py:140-151`, `ui/radar_tab.py:280`) — ROE mediana é **calculada** mas não exibida em nenhum dos dois consumidores |
| Média | **Não** | `comparaveis_setor` não calcula média, só mediana |
| Dispersão (min/max/desvio/quartil) | **Não** | só a contagem de pares válidos (`_n`), nenhuma medida de dispersão |
| Histórico dos múltiplos | **Não** | ver item 5 |

**Veredito: PARCIAL/AUSENTE.** De 7 subitens pedidos (excluindo "empresa", já coberto),
só "mediana" está implementado — e de forma incompleta (3 de 4 múltiplos calculados
pela função, ROE fica de fora da tela). Pares, individuais, justificativa detalhada,
média, dispersão e histórico são todos AUSENTES hoje.

### Item 4 — Tratamento de múltiplos negativos/distorcidos na mediana/dispersão

Lido `data/radar.py:485-493`: o único filtro de sinal é no P/L —
`if ind.get("pl") is not None and ind["pl"] > 0` antes de entrar em `valores_pl`.
**P/VP, DY e ROE não têm nenhum filtro de sinal ou magnitude** — um par com P/VP
negativo (patrimônio líquido negativo) ou ROE extremo entraria na mediana sem exclusão
nem sinalização. Não há nenhum tratamento estatístico de outlier (IQR, winsorização,
z-score, trimming) em nenhum dos 4 múltiplos — é mediana "crua" sobre os valores que
passam pelo único filtro existente (sinal do P/L).

A mediana, por propriedade estatística, já é mais robusta a outlier do que a média
seria — mas isso é uma propriedade incidental da escolha de usar mediana (não uma
lógica adicional de tratamento de outlier construída deliberadamente), e não se
estende à **dispersão** porque dispersão simplesmente não é calculada (item 3).

**Veredito: PARCIAL.** Existe 1 filtro determinístico (P/L > 0), consistente com o
mesmo princípio já usado em `_alertas_qualidade`. Fora isso, não há tratamento de
outlier algum — nem para os outros 3 múltiplos, nem na forma de dispersão (que
nem existe).

### Item 5 — Histórico de múltiplos da própria empresa ao longo do tempo

`comparaveis_setor` tem `@st.cache_data(ttl=600s)` (10 minutos) — isso é cache de
sessão para não repetir a consulta ao yfinance a cada rerun, **não é uma série
histórica persistida**. Grep confirma: nenhuma tabela Supabase armazena P/L, P/VP,
EV/EBITDA, EV/EBIT, P/FCF ou DY da própria empresa ao longo do tempo. A tabela
`research_itens_historico` (seção 1) é sobre versionamento de **relatórios de
research** (título/data/recomendação/preço-alvo de uma casa), não sobre série de
múltiplos financeiros da empresa — confirmado por leitura de `sql/research_premissas.sql`
e `data/research/store.py`, nenhum dos dois tem colunas de múltiplo.

**Veredito: AUSENTE.** Cada chamada a `linha_valuation`/`comparaveis_setor` é um
snapshot do momento (yfinance atual); não existe nenhuma série temporal de múltiplos
da própria empresa persistida em nenhum lugar do projeto.

### Item 6 — Casas ativas hoje e status de `research_premissas`

Consulta real a produção agora (2026-12-11, via Supabase service_role):

```
n_disponivel_true: 13
['Genial (Lives)', 'BTG Pactual Research', 'Monte Bravo', 'Nord Research',
 'J.P. Morgan Global Research', 'BofA Institute', 'Morgan Stanley Insights',
 'Citi Global Insights', 'Goldman Sachs Insights', 'Jefferies Insights',
 'Deutsche Bank Research Institute', 'Levante Ideias de Investimentos',
 'UBS CIO Insights']

BTG status: ultimo_sucesso_em=2026-12-01T11:44:40Z, ultima_tentativa_em=2026-12-11T12:00:23Z,
execucao_ok=False, ultimo_erro="...HTTP 403" (Akamai, sem mudança)
research_itens (casa='BTG Pactual Research'): 0 linhas

research_premissas: 0 linhas TOTAL (todas as casas, não só BTG)
```

**Confirma, sem mudança:** 13 casas ativas (estável desde 2026-12-10); BTG continua
bloqueada, agora 10 dias corridos sem sucesso (era 9 no doc de 12-10).

**Achado confirmado agora, com impacto direto na pergunta "quais casas têm
`research_premissas` estruturadas vs. só texto":** a resposta hoje é **nenhuma** —
`research_premissas` está com **0 linhas no total**, para qualquer casa, neste
momento. Isso não é novo em si (os docs de 12-07/12-10 já descreviam a tabela como
tipicamente vazia pela natureza lazy/sob-demanda da extração — ver seção 1), mas a
contagem exata (0/0, não "quase vazia") confirmada agora é o fato operacional central
para responder os itens 7-10 abaixo: a distinção "estruturada vs. só texto" é, na
prática de hoje, "nenhuma casa tem nenhuma das duas", porque a tabela que alimentaria
qualquer uma das duas está zerada.

**Veredito:** item "casas ativas" = **IMPLEMENTADO COMPLETO** (13, estável, confirmado
em produção). Item "premissas estruturadas por casa" = **AUSENTE na prática
operacional de hoje** (0 linhas reais, para todas as 13 casas).

### Item 7 — Distinção consenso de mercado vs. estimativa individual vs. modelo próprio do PREGÃO

Lido `data/research/comparador.py:_consenso`/`_dispersao_precos_alvo`/
`montar_relatorio_comparativo` com atenção ao desenho:

- `_consenso`: exige `_LIMIAR_CONSENSO_MIN_CASAS = 2` casas com recomendação
  classificada para computar `categoria_mais_comum`; com 0 ou 1, `amostra_insuficiente=True`
  e `categoria_mais_comum=None` sempre (nunca promove 1 estimativa a "consenso").
- `_dispersao_precos_alvo`: mesmo limiar de 2 para considerar a amostra suficiente;
  com exatamente 1 casa, retorna o resumo textual explícito "apenas 1 de N casa(s)...
  dispersão não é significativa com 1 dado só" — nunca chama isso de "consenso".
- A UI (`ui/visao_360_tab.py:1745-1770`) usa 3 rótulos **distintos e nomeados**:
  `preco_alvo_modelo` (DCF/Model Builder — modelo próprio do PREGÃO),
  `preco_alvo_pl_setorial` (múltiplo relativo — cálculo interno, não é terceiro nem é
  DCF), `preco_alvo_consenso` (estimativa de terceiro, das casas de research).

O desenho (código) diferencia corretamente as 3 categorias pedidas. **Ressalva
operacional grave:** dado o achado do item 6 (`research_premissas` com 0 linhas
hoje), essa lógica correta nunca tem dado real para exercitar em produção neste
momento — `comparar_ticker` sempre devolve `casas=[]` para qualquer ticker hoje.

**Veredito: IMPLEMENTADO COMPLETO** no desenho/código; inerte na prática hoje pela
mesma causa do item 6.

### Item 8 — Proteção confirmada contra "inventar consenso com só 1 estimativa"

Código real, 3 camadas independentes:

1. `data/research/comparador.py`:
```python
_LIMIAR_CONSENSO_MIN_CASAS = 2
...
amostra_insuficiente = n_classificadas < _LIMIAR_CONSENSO_MIN_CASAS
...
if amostra_insuficiente:
    categoria_mais_comum = None  # nunca "ganha" por falta de concorrência
```
e o mesmo limiar em `_dispersao_precos_alvo`/`_divergencia_recomendacao`/
`_divergencia_premissas` (todas com `amostra_insuficiente` próprio, nunca
compartilhado por acidente).

2. `data/research/sinal.py` (Comitê quantitativo):
```python
if len(recomendacoes) >= 2:
    dimensoes.add("research")
    ...
```
— com 0 ou 1 casa recomendando, a dimensão "research" simplesmente não entra no
score do Comitê.

3. `data/market_researcher.py:sintese_qualitativa_research` — com `casas_reais`
vazio, **nenhuma chamada de IA é feita** ("decisão deliberada... nunca criar uma
chamada de IA artificial só pra dizer que usa IA"); com exatamente 1 casa, o próprio
prompt do sistema instrui explicitamente "com apenas 1 casa cobrindo, não há o que
comparar - convergencias/divergencias ficam vazias".

**Veredito: IMPLEMENTADO COMPLETO**, com evidência de código em 3 camadas
independentes (determinística/comitê/síntese de IA), todas com o mesmo limiar de 2.

### Item 9 — Rótulos distintos: preço-alvo de terceiro (research) vs. preço-alvo próprio do PREGÃO (DCF)

Confirmado por leitura direta de `ui/visao_360_tab.py`:

- Linhas 1745-1770: 3 métricas lado a lado com rótulos **nomeados de forma distinta**
  (`_ROTULO_PRECO_ALVO["preco_alvo_modelo"]` com fonte "Model Builder"; "múltiplo
  relativo" para o P/L setorial; "estimativa de terceiro" para o consenso de research)
  — e uma salvaguarda textual extra (linha 1762-1769) quando o DCF não roda e o campo
  de "preço justo do Comitê" herda o mesmo número do P/L setorial: o código evita
  mostrar 2 rótulos para o mesmo valor "porque sugeririam dois métodos independentes
  chegando ao mesmo preço" — atenção redobrada exatamente ao risco de confusão visual
  que o pedido do Rodrigo (seção 15, item 6) proíbe.
- Linhas 2415-2421: nota textual explícita e visível, repetida na seção de research:
  *"Recomendação e preço-alvo exibidos aqui são sempre ESTIMATIVA DE TERCEIRO (da casa
  que publicou)... nunca uma recomendação ou preço-alvo próprio do PREGÃO."*

**Veredito: IMPLEMENTADO COMPLETO** na tela consolidada (Visão 360, o hub principal
de valuation por ticker). Esta auditoria não varreu exaustivamente **todas** as telas
do app (ex.: `ui/coordenador_tab.py`, `ui/analises_tab.py` têm seções próprias com
nomenclatura semelhante, não lidas linha a linha aqui) — o veredito cobre com
confiança a tela que concentra a comparação, não é uma garantia universal de 100% das
telas do projeto.

### Item 10 — `data/market_researcher.py`: o que faz de verdade

Lido o arquivo completo (765 linhas). **Não é um coletor, não é um agente autônomo de
IA.** É uma **fachada/agregador determinístico** sobre dados já existentes:

- `achados_qualidade_coletores`: prioriza achados do painel de Saúde dos Dados
  (`data/saude_dados.py`), zero consulta nova.
- `cobertura_cruzada_casas`/`consenso_research`: quais casas publicaram sobre 1
  ticker recentemente (fato: quem, quando, link) + divergência estrutural, se houver.
- `historico_fundamentos`: fachada sobre `data/earnings/reviewer.py` (CVM, só Brasil).
- `analise_ticker`: agregador **puro** — junta `linha_valuation` + `contexto_ticker`
  + `cobertura_cruzada_casas` + `historico_fundamentos` + `comparaveis_setor`, cada
  bloco isolado por `try/except` próprio, zero cálculo novo.
- Memória operacional persistente (`market_researcher_achados`): upsert de achados de
  qualidade, com proteção documentada contra sobrescrever triagem manual do Rodrigo.

**A única função que chama IA de verdade é `sintese_qualitativa_research`** (Groq,
opt-in — só acionada pelo Coordenador Central via parâmetro `sintese_ia`, nunca pelos
agregadores determinísticos). Ela lê o que `comparador.py` já calculou (dispersão,
divergência, consenso — todos determinísticos) e escreve em prosa o que as casas
dizem **em conjunto** nas premissas/riscos **qualitativos** (a divergência numérica já
tem checagem própria). Tem validação anti-alucinação real, testada em
`tests/test_market_researcher_sintese_ia.py` (9 testes: `test_casa_citada_inventada_pela_ia_e_descartada`,
`test_casa_fora_da_cobertura_citada_no_texto_livre_rejeita_sintese_inteira`,
`test_sem_nenhuma_casa_cobrindo_nao_chama_ia`, etc.) — `_casas_mencionadas_fora_da_cobertura`
rejeita a síntese **inteira** (não só remove o nome) se o texto livre citar qualquer
casa (real ou inventada) fora da cobertura real do ticker.

**"Já tem `sintese_ia` real ativa em produção?"** O código, o teste e a validação
existem e funcionam (confirmado por leitura + suíte de testes dedicada). Mas dado o
achado do item 6 (`research_premissas` = 0 linhas hoje), `comparar_ticker` devolve
`casas=[]` para qualquer ticker agora — e `sintese_qualitativa_research` já trata esse
caso corretamente (devolve `disponivel=False` **sem gastar nenhuma chamada de IA**,
comportamento testado e correto). Na prática, hoje, a síntese de IA do research está
**sempre em modo "sem dado para sintetizar"**, não porque o código falhe, mas porque a
camada de dados estruturados abaixo dela está vazia.

**Veredito: IMPLEMENTADO COMPLETO** (código, desenho, validação anti-alucinação,
testes dedicados) mas **FUNCIONALMENTE INERTE em produção hoje**, pela mesma causa
raiz do item 6/7 (research_premissas vazia).

---

## 3. As 3 lacunas de maior impacto

1. **`research_premissas` com 0 linhas reais em produção hoje (confirmado agora,
   todas as 13 casas).** Toda a arquitetura institucional de research (consenso,
   divergência numérica/qualitativa, dispersão de preço-alvo, síntese de IA
   anti-alucinação) está corretamente desenhada, testada e com salvaguardas reais —
   mas não tem nenhum dado para operar hoje, porque a extração por IA é
   sob-demanda/lazy e nunca foi efetivamente populada em lote (causa raiz já
   investigada em `docs/investigacao-viabilidade-extracao-lote-20261207.md`: mesmo a
   versão gradual a custo zero processaria só ~12-23 itens ACOES/dia contra um fluxo
   de ~1.000-1.500/dia). Para o padrão buy-side pedido, isso significa que a seção
   "Research e consenso" é hoje, na prática, uma funcionalidade vazia por falta de
   combustível, não por bug de lógica.

2. **Seleção de pares setoriais é puramente categórica (item 2) e a comparação nunca
   é auditável na UI (item 3).** `comparaveis_setor` agrupa só por rótulo de setor
   (sem tamanho/margem/crescimento/rentabilidade/alavancagem/geografia), e a tela
   nunca mostra QUAIS tickers entraram no cálculo, os múltiplos individuais de cada
   par, a média, nem qualquer medida de dispersão — só a mediana agregada e uma
   contagem. Sem a lista de pares e sem dispersão, não há como o usuário (ou um
   analista) auditar por que a mediana setorial saiu daquele número, o que é central
   para um padrão de research institucional.

3. **Cobertura de múltiplos incompleta no comparativo setorial, e lacunas reais no
   catálogo individual (item 1).** EV/EBITDA, EV/EBIT e P/FCF já existem com dado
   real por ticker, mas nenhum dos três entra na mediana de pares — só P/L, P/VP e DY
   são comparados setorialmente. EV/Receita, PEG e P/L projetado (forward) não
   existem em nenhum lugar do código. Combinado com a lacuna 5 (nenhuma série
   histórica de múltiplos da própria empresa), o conjunto de múltiplos disponível
   para benchmarking institucional é mais estreito do que o pedido do Rodrigo
   pressupõe.

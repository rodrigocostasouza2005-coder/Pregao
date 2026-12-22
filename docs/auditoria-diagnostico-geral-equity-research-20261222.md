# Diagnóstico geral — PREGÃO como ferramenta de Equity Research institucional

**Data:** 2026-12-22. **Missão:** retomada da coordenação técnica do PREGÃO a pedido do Rodrigo,
com a pergunta central: *o PREGÃO produz análises/valuations que um analista profissional de
Equity Research defenderia diante de um comitê de investimentos?* Documento de **diagnóstico puro**
(regra 7 do `CLAUDE.md` observada: reaproveita e sintetiza ~15 auditorias anteriores já existentes
em `docs/`, não as refaz; só investiga o que mudou desde elas ou o que nunca foi coberto). Nenhum
código de produção foi alterado nesta missão.

**Como foi feito:** leitura de `dcf.py`, `dcf_operacional.py`, `premissas_automaticas.py`,
`premissas_operacional.py`, `indicadores_setoriais.py`, `valuation_setorial.py`, `consolidacao.py`,
`config.py` (`IBOVESPA_SETORES`); `git log`/`git show` de PRs #445–#461; suíte de testes completa
rodada de verdade (`pytest tests/`); e leitura integral dos documentos-base: `auditoria-valuation-
institucional-{nucleo-dcf-wacc,multiplos-research,setores-qualidade,agentes-ui-excel}-20261211.md`,
`fase2-confiabilidade-valuation-relatorio-final-20261214.md`, `auditoria-fase3-integrada-m3-
research-premissas-vazio-20261216.md`, `auditoria-indicadores-fundamentalistas-20261203.md`,
`auditoria-pvp-gordon-bancos-20261207.md`, `investigacao-capex-estrutural-rail3-20261214.md`.

---

## 1. Resposta direta à pergunta central

**Parcialmente, e só para uma fatia do universo coberto.** O PREGÃO tem uma disciplina de
engenharia rara e genuína — nunca fabrica dado, nunca rotula estimativa como histórico, documenta
toda limitação no próprio retorno da função (não só em comentário), e tem guards de plausibilidade
reais testados contra casos de produção (ABEV3, RAIL3, PETR4). Isso é o que separa uma ferramenta
defensável de um brinquedo. **Mas a profundidade metodológica das PROJEÇÕES em si ainda não chega
ao padrão "Equity Research" que o pedido descreve** — ver §4. Hoje o PREGÃO defenderia bem o
**método de desconto** (DCF, WACC, cenários, sensibilidade, Reverse DCF) diante de um comitê, mas
teria dificuldade real de defender a **origem dos direcionadores de receita/margem** para a maioria
dos setores, porque eles são extrapolação de mediana histórica, não modelagem operacional
(lojas/SSS/ticket médio, carteira de crédito/inadimplência, prêmios/sinistralidade etc.).

---

## 2. Mapa de módulos e dependências (núcleo de Valuation)

```
fluxos.py:analisar_ticker (orquestrador por ticker)
 ├─ premissas_automaticas.py:montar_premissas_dcf   → CAPM (Ke), g sustentável, dívida=0 (proxy FCFE)
 │   └─ dcf.py:calcular_dcf                           → MOTOR OFICIAL (Comitê/Visão 360/preço-alvo)
 │        FCF agregado (1 linha) × (1+g) por 5 anos, único estágio, sem receita/margem/capex explícitos
 │        + calcular_sensibilidade_dcf (5×5 WACC×g) + resolver_crescimento_implicito (Reverse DCF)
 ├─ premissas_operacional.py:_anexar_dcf_operacional → motor SECUNDÁRIO (comparação, nunca oficial)
 │   └─ dcf_operacional.py:calcular_dcf_operacional  → receita→EBIT→NOPAT→FCF, 5 vetores anuais
 │        (crescimento, margem EBIT, D&A%, capex%, capital de giro%) = MEDIANA histórica constante
 │        + WACC_KD_IMPLICITO_YFINANCE (_compor_wacc, Fase 3/M1) + resolver_margem_ebit_implicita
 ├─ indicadores_setoriais.py:montar_contexto_setorial → contexto EXIBIDO (não alimenta cálculo)
 │        Commodities: margem EBITDA histórica + tendência ROIC | Varejo: giro ativos + ROIC
 │        | Tecnologia: CAGR receita 3a | Bancos/Seguradoras/Utilities/Imobiliário/Serviços: nada
 ├─ valuation_setorial.py                             → metodo_adequado (P/VP Gordon bancos/seguros;
 │        teto de g em vez de bloqueio pra commodities/growth); e_commodity/e_varejo (string match
 │        sobre IBOVESPA_SETORES — MESMO dict usado para identidade E para roteamento de método)
 ├─ premissas_operacional.py:comparar_premissas_tres_fontes → research IA × DCF × Reverse DCF
 │        (nunca hierarquiza; "disponível=False" é o caso comum hoje)
 └─ consolidacao.py:consolidar → agrega tudo em `consolidado`, monta resumo executivo determinístico
      (PR #461): Reverse DCF, red flags contábeis, projeção operacional ano-a-ano, margem de
      segurança, divergência real entre motores (nunca média silenciosa)

data/earnings/{cvm_dre,cvm_balanco,cvm_dfc,reviewer}.py  → CVM ITR trimestral BR-only; ROIC real
  (_roic_pct, única implementação, sem duplicata); bloqueia bancos/seguradoras por plano de contas
data/prices.py        → yfinance: múltiplos point-in-time, beta bruto (sem Hamada), histórico anual
                         (5 exercícios), fundamentos avançados (giro ativos, CAGR)
data/radar.py          → EV/EBITDA, dívida líquida/EBITDA, comparaveis_setor (por IBOVESPA_SETORES)
data/research/*.py     → extração de premissas por IA de relatórios (research_premissas, Supabase)
config.py               → IBOVESPA_SETORES (dict FLAT ticker→1 label), ERP_BRASIL (Damodaran),
                         TAXA_REAL_NEUTRA_BCB, bandas de cenário
ui/visao_360_tab.py (2753 linhas), ui/coordenador_tab.py, ui/dcf_operacional.py, ui/analises_tab.py
jobs/research_premissas_lote.py, jobs/export_excel.py
tests/ (3519 testes de valuation/research/dcf)
```

**Achado estrutural #1 (já documentado em 12-11, confirmado ainda verdadeiro hoje):** dois motores
de DCF coexistem. O que **de fato** gera o preço-alvo oficial do Comitê/Visão 360 (`dcf.py`) é o
mais simples dos dois — projeta uma única linha de FCF já líquido, sem nenhuma demonstração
financeira por trás. O motor que projeta receita→EBIT→FCF de verdade (`dcf_operacional.py`) está
conectado desde a PR #448 (2026-12-11/14), mas só aparece como **comparação secundária**
(`consolidado['dcf_operacional']`) — nunca substitui o preço-alvo oficial. WACC completo (M1,
#456) só existe nesse motor secundário; o oficial continua em Ke puro.

---

## 3. Inconsistências e lacunas confirmadas por leitura de código (não supostas)

| # | Achado | Evidência | Prioridade |
|---|---|---|---|
| 1 | **Classificação setorial é um único dict flat (`config.IBOVESPA_SETORES`), sem hierarquia B3 (Setor Econômico/Subsetor/Segmento) e sem separação entre identidade e roteamento de modelo.** O mesmo label ("Varejo", "Bancos e Serviços Financeiros", "Petróleo e Gás") é usado para exibição E para decidir método de valuation (`e_commodity`/`e_varejo`, `metodo_adequado`) via substring match. Não há fonte B3 oficial nem conceito de Investidor10 no código hoje — a pendência que o pedido do Rodrigo nomeia (preservar classificação oficial separada dos agrupamentos de modelo) **ainda não existe como estrutura**; o que existe é um dict manual único, mantido ticket a ticket (ver comentário real sobre ALPA4, `config.py:196-203`). | `config.py:185-230`; `valuation_setorial.py:e_commodity/e_varejo` | **Alto** |
| 2 | **Contexto "setorial" (Fase 3/M6, PR #455) não é modelagem de direcionadores — é exibição de indicadores já coletados.** Para Varejo: giro de ativos + ROIC histórico (não lojas, SSS, ticket médio, expansão). Para Commodities: margem EBITDA histórica vs. média + tendência ROIC (não ciclo de preço de matéria-prima). Tecnologia: CAGR de receita (não ARR/churn/CAC-LTV). O próprio módulo documenta essas lacunas como deliberadas (sem fonte nova disponível) — mas o efeito é que a projeção de receita do `dcf_operacional.py` continua **igual para qualquer setor**: mediana histórica constante de 5 vetores genéricos, nunca um direcionador operacional específico. Bancos/Seguradoras/Utilities/Imobiliário/Serviços **não têm nenhum módulo de contexto**, nem mesmo o leve. | `indicadores_setoriais.py` (301 linhas, módulo inteiro é só exibição aditiva) | **Alto** — é a lacuna mais diretamente ligada à pergunta central do Rodrigo |
| 3 | **WACC completo (Kd implícito, Fase 3/M1) só existe no motor secundário, nunca no oficial.** Tecnicamente bem feito (guarda Kd≥Ke, fallback honesto para Ke puro, rótulo nunca ambíguo) — mas o preço-alvo que o Comitê/Visão 360 mostra como principal segue sendo Ke puro sobre FCFE-proxy. | `premissas_operacional.py:_compor_wacc`; `dcf.py` nunca importa Kd | **Médio-Alto** |
| 4 | **Beta é bruto (cov/var direto), sem desalavancagem/realavancagem (Hamada).** Coerente com a ausência de WACC completo no motor oficial (sem D/E real não há o que realavancar), mas seguirá incorreto para comparação entre empresas de alavancagem distinta mesmo depois de um WACC completo existir no oficial. | `data/prices.py:_calcular_beta` (511-537) | Médio (secundária à #3) |
| 5 | **Falha de 2 testes + 2 erros ao rodar a suíte completa (`pytest tests/`), mas 100% verde ao rodar o arquivo isolado.** `tests/test_aplicar_migracao_sql.py` usa um caminho fixo (`sql/_teste_guard_destrutivo_tmp.sql`) para exercitar o guard de SQL destrutivo; sob a suíte completa (3519 testes, Windows) a teardown (`unlink`) falhou com `PermissionError` (arquivo "em uso por outro processo"), e os 2 testes seguintes herdaram conteúdo do arquivo de um teste anterior, invertendo o resultado esperado (DROP TABLE não recusado; marca `--permite-destrutivo` sendo recusada). **Não é um bug do guard de produção** (confirmado: 41/41 passam isolados) — é um problema de isolamento de teste (caminho fixo compartilhado, sensível a lock de arquivo no Windows). | `tests/test_aplicar_migracao_sql.py:29-45` | Médio (falso-negativo de CI, mascara regressão real se acontecer) |
| 6 | **253 worktrees git locais acumulados** (`git worktree list`), a maioria herança de agentes de sessões anteriores. Não investigado individualmente por volume, mas é hygiene real — candidato a `git worktree prune` numa sessão dedicada (fora do escopo desta missão, risco de apagar trabalho não commitado real sem checar um a um). | `git worktree list \| wc -l` = 253 | Baixo (hygiene, não funcional) |
| 7 | **`research_premissas` (biblioteca de premissas extraídas por IA de research) segue com volume real baixo/não confirmado em produção**, mesmo após 3 PRs de correção (#446 job em lote, #449 fallback de modelo, #458/#459/#460 causa raiz + fix de cache). `comparar_premissas_tres_fontes` está pronto, mas sem research real de múltiplas casas por ticker para validar a comparação de verdade. | `docs/auditoria-fase3-integrada-m3-research-premissas-vazio-20261216.md` | Médio |
| 8 | **Nenhuma duplicação real de fórmula central encontrada** (achado POSITIVO, não um problema): ROIC tem uma única implementação real (`data/earnings/reviewer.py:_roic_pct`); WACC tem uma única composição (`premissas_operacional.py:_compor_wacc`). Risco de nomenclatura já documentado desde 12-11 (parâmetro chamado `wacc` quando às vezes é Ke puro) segue existindo mas rotulado (`metodo_wacc` sempre ao lado). | `git grep` dirigido por candidatos de duplicata | Informativo |

---

## 4. Avaliação da qualidade dos modelos de valuation (pedido §2.A/§2.E)

**O que está no nível institucional, de verdade:**
- Ke via CAPM com decomposição exposta (Rf normalizada via Fisher, ERP Brasil = prêmio maduro +
  risco-país Damodaran sem dupla contagem, fonte citada).
- WACC completo (Kd implícito) no motor secundário, com guarda de plausibilidade testada contra
  caso real (ABEV3) — nunca deixa o WACC superar o Ke, nunca inventa spread de crédito.
- Reverse DCF nos dois motores, bisseção sobre função pura e monotônica, nunca força solução fora
  do domínio (g negativo, patrimônio negativo/RAIL3 tratados como "sem solução", não como erro).
- g < WACC validado em todos os motores (DCF agregado, operacional, P/VP Gordon).
- Red flags de qualidade contábil + sensibilidade CAPEX×crescimento (Fase 3/M2-M5) e guard RAIL3
  (bloqueia patrimônio negativo em vez de devolver preço-alvo negativo).
- Metodologia dedicada para bancos/seguradoras (P/VP Gordon) em vez de forçar DCF tradicional.
- Matriz de sensibilidade 5×5 com recálculo real (não interpolação).

**O que ainda não chega ao padrão de Equity Research que o pedido descreve:**
- **Nenhum direcionador operacional setorial alimenta a projeção de receita/margem.** Varejo não
  usa lojas/vendas-mesmas-lojas/ticket médio/expansão; bancos e seguradoras não têm NENHUM modelo
  de carteira de crédito/margem financeira/inadimplência/prêmios/sinistralidade (ficam bloqueados
  no motor operacional, só o P/VP Gordon os cobre, e esse não projeta demonstração nenhuma);
  serviços não têm volume/preço/capacidade. Todos os setores usam a MESMA lógica genérica
  (mediana histórica constante de 5 vetores) no motor operacional — a "diferenciação setorial" que
  existe hoje (Fase 3/M6) é só contexto exibido, nunca um direcionador que entra na conta.
- **O motor que o Comitê/Visão 360 mostra como preço-alvo oficial é o mais simples dos dois**
  (FCF agregado ×(1+g), sem nenhuma demonstração por trás) — o motor que projeta de verdade existe
  e está testado, mas é só "a segunda opinião".
- Único estágio de crescimento explícito (sem fade gradual ano a ano) no motor oficial; o
  operacional tem fade (mediana→g_terminal) mas só nele.
- Nenhuma checagem de % do valor concentrado no terminal, nem exit multiple como validação cruzada
  da perpetuidade (ausência confirmada em 12-11, ainda ausente hoje).
- Beta sem Hamada (desalavancagem/realavancagem) — qualquer WACC completo futuro no motor oficial
  herdaria essa limitação.

---

## 5. Avaliação da confiabilidade das fontes de dados (pedido §2.B)

- **yfinance** é a fonte primária de preço/múltiplos/demonstrações anuais — profundidade real
  confirmada em teste de rede: só 5 exercícios anuais, <2 anos trimestrais (teto da própria API,
  não do código). Fallback de nome de linha cobre os 7 campos usados pelo Valuation (receita, EBIT,
  juros, ativos, FCO, lucro líquido, dividendos) desde a PR #445.
- **CVM ITR** é a única fonte de ROIC real/estruturada, mas BR-only, só trimestral (sem DFP anual),
  e o código usa só ~4 anos civis de uma fonte que tem 15 anos disponíveis (cap deliberado, não
  limite da fonte) — nunca cobre Q4.
- **Conta CVM "3.06 - Resultado Financeiro" não mapeada** é a causa-raiz confirmada de por que não
  existe Kd real via CVM (só via yfinance, que vira o Kd implícito do item M1, com a limitação de
  ser 1 exercício sem segregar IFRS16/câmbio).
- **Bancos/seguradoras não têm EBIT/EBITDA/margem bruta/capital de giro em NENHUMA fonte** (nem
  `tk.info`, nem `income_stmt`, nem CVM — confirmado testando ITUB4 real) — é limitação estrutural
  de plano de contas (COSIF), não um gap de coleta; o projeto já bloqueia corretamente em vez de
  forçar.
- **Rastreabilidade é forte**: toda premissa automática expõe `fonte_premissas` com método e
  constante de origem (Damodaran, BCB, ANBIMA) citados; bloqueios vêm com motivo específico, não
  genérico (corrigido na Fase 2, 12-14).
- **Relações com Investidores/B3/comunicados institucionais (prioridade #1-#5 do pedido) não são
  fonte de dado estruturado hoje** — o projeto lê CVM (estruturado) e yfinance (terceiro), nunca
  ingere diretamente RI/apresentações institucionais. Isso é consistente com o resto do achado #1
  da seção 3: não há pipeline de dado operacional (lojas, carteira de crédito) porque a fonte
  dele seria justamente RI/apresentações, que o projeto não lê hoje.

---

## 6. Lista de melhorias prioritárias (sem implementar, ordem de impacto)

1. **Separar formalmente classificação oficial B3 (Setor Econômico/Subsetor/Segmento) do
   agrupamento interno usado pelos modelos de valuation.** Hoje são a mesma coisa
   (`IBOVESPA_SETORES`). Isso é pré-requisito para o item 2 não virar outra mistura.
2. **Decidir 1 setor para receber direcionadores operacionais de verdade** (não só contexto
   exibido) — Varejo é o candidato mais citado nos documentos anteriores (maior cobertura na
   carteira do Rodrigo), mas SSS real não existe em nenhuma fonte (giro de ativos/ticket médio
   aproximado seria o teto realista sem fonte nova). Bancos/seguradoras exigiriam decidir uma
   fonte nova para carteira de crédito/sinistralidade (não existe hoje).
3. **Promover o motor operacional (`dcf_operacional.py`) a fonte do preço-alvo oficial quando
   disponível**, relegando o agregado a fallback (hoje é o oposto) — ou, no mínimo, expor os dois
   com peso igual na UI em vez de "oficial vs. comparação secundária".
4. **Checagem de % do EV vindo do valor terminal** (lacuna pequena de implementar, documentada
   desde 12-11, nunca feita).
5. **Corrigir isolamento de `tests/test_aplicar_migracao_sql.py`** (usar `tmp_path` do pytest em
   vez de caminho fixo em `sql/`) — achado novo desta sessão, baixo esforço, remove um
   falso-negativo real de CI.
6. **Beta com desalavancagem/realavancagem (Hamada)** — só depois de 3, quando houver D/E real no
   motor oficial para realavancar contra.
7. **Monitorar `research_premissas`** (3 PRs de correção já feitas) antes de investir em UI
   dedicada de comparação Research×Modelo.

---

## 7. Plano de execução proposto (em etapas, sem começar a implementar)

Conforme as regras de gestão do pedido (nada de merge/deploy sem autorização, uma frente por vez,
sem refatoração grande desnecessária):

- **Etapa 0 (decisão, sem código):** Rodrigo decide, a partir deste documento, qual dos itens da
  §6 entra primeiro — a recomendação é 1→2 juntos (são a mesma decisão: separar classificação de
  modelo), porque tudo que depende de "setor" (roteamento de método, contexto, elegibilidade de
  modelo) herda a ambiguidade atual até isso ser resolvido.
- **Etapa 1 (baixo risco, pode andar em paralelo):** item 5 (teste) — correção isolada, sem relação
  com o núcleo de valuation, PR própria.
- **Etapa 2:** item 1 — levantar e estruturar a classificação oficial B3 (Setor Econômico/Subsetor/
  Segmento) como dado separado, sem tocar em `valuation_setorial.py`/`dcf_operacional.py` ainda
  (conforme pedido explícito do Rodrigo: não misturar classificação com modelos nesta etapa).
- **Etapa 3 (só depois da 2 aprovada):** item 2 — modelagem de direcionador operacional para 1
  setor, usando a classificação já separada da etapa 2 para decidir elegibilidade.
- **Etapa 4:** item 3 — decisão de produto sobre qual motor é "o" preço-alvo oficial.
- **Etapas 5-7:** itens 4, 6, 7, cada um como frente isolada própria.

Cada etapa acima, se aprovada, segue o fluxo do `CLAUDE.md`: worktree isolado a partir de `main`
atualizada, revisão independente antes de qualquer PR, testes de regressão, e PR aberta parada
para autorização de merge — nenhuma etapa começa a implementar sem o Rodrigo confirmar o escopo
exato primeiro.

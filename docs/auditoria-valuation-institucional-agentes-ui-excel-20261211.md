# Auditoria — Valuation institucional: agentes, UI, Excel, backtesting (2026-12-11)

**Missão:** Fase 1 (diagnóstico puro, zero código) da missão "elevar a área de Valuation a um
padrão de Equity Research Buy-Side institucional". Escopo: arquitetura de agentes (seção 11 do
pedido), UI/Excel (seção 12), backtesting (seção 9) e indicador de confiança (seção 13). Worktree
isolado `pregao-audit-valuation-institucional-agentes-ui-excel-backtesting`, branch
`auditoria/valuation-institucional-agentes-ui-excel-backtesting-20261211`, a partir de
`origin/main @ 94149a7`. Nenhum código foi alterado.

**Como foi feito:** leitura completa de `data/coordenador_central/{pareceres,consolidacao,
historico_debate,watchdog_orfas,registro,executor,execucoes_agendadas,sintese_ia,dcf,modelagem}.py`,
`ui/coordenador_tab.py`, as seções de Valuation de `ui/visao_360_tab.py`, `jobs/export_excel.py` e
`data/seguranca_planilha.py`; `git log`/`git diff` para confirmar o que mudou desde as 8 auditorias
anteriores listadas na missão; execução real (venv `~/Projects/pregao/.venv`, sem mock) de
`jobs.export_excel.gerar_workbook_ticker("PETR4")` com inspeção via `openpyxl.load_workbook` (com e
sem `data_only`) para confirmar fórmula vs. valor célula a célula.

---

## 1. Síntese do que já estava confirmado (fonte/data)

- **Comitê híbrido determinístico+IA real e funcional** — Model Builder/Valuation Reviewer/
  Earnings Reviewer/Market Researcher/Comparador/Sinal 100% determinísticos; síntese de IA
  (Groq) só interpreta, nunca recalcula; e2e real com PETR4 (`docs/auditoria-comite-20261113.md`,
  2026-11-13). Timeout do executor corrigido (240s); caminho de produção da síntese IA ligado
  desde PR #345, reconfirmado ainda dormente por padrão no job noturno
  (`docs/auditoria-comite-drift-check-20261201.md`, 2026-12-01).
- **Roster do Comitê cresceu para 7 pareceres** (`market_researcher, earnings_reviewer,
  valuation_comparables, macro_analyst, model_builder, valuation_reviewer, bear_case`) via Fases D/F
  da missão de valuation de 2026-11-30 — confirmado em `pareceres.py:IDS_ANALISTAS_COMITE`, mesma
  fonte do drift-check de 12-01.
- **Coordenador de Inteligência (`jobs/coordenador.py`) é outro sistema**, não o Comitê —
  `data/sintese_mercado.py`/`market_researcher_achados` são achados de backoffice/síntese de
  mercado, sem relação com pareceres de valuation (`docs/auditoria-coordenador-inteligencia-
  20261029.md`, 2026-10-29).
- **Exportação Excel: viável com fórmulas nativas (openpyxl), 8 de 10 abas com dado real hoje**
  (faltam Demonstrações Financeiras cruas e Comparáveis entre pares — nenhum parser/módulo existe)
  — `docs/auditoria-exportacao-excel-viabilidade-20261203.md`, 2026-12-03 (documento de viabilidade,
  zero código). A **Fase 5 (PR #409, 2026-12-04) já implementou isso de fato** — confirmado nesta
  sessão (seção 3, achado 6).
- **Injeção de fórmula Excel/CSV em `jobs/export_excel.py` — achado ALTO, já corrigido.** A
  auditoria de 2026-12-10 (`docs/auditoria-carteira-usuarios-excel-refresh-20261210.md`) encontrou
  `resumo_executivo`/`casa`/`recomendacao_original`/`link` sem sanitização contra `=HYPERLINK(...)`/
  `=cmd|...`. **Confirmado corrigido nesta sessão**: PR #435 (`14846af`, já em `main`) introduziu
  `data/seguranca_planilha.py:texto_seguro_formula` e `_sanitizar_texto_externo` em
  `jobs/export_excel.py` — ver achado 6 abaixo.
- **Carteira Recomendada tem histórico e acompanhamento real em produção** (4 itens vigentes, 146
  linhas de histórico, 105 de acompanhamento com `retorno_pct`) — relevante para a seção de
  backtesting (achado 9) — `docs/auditoria-carteira-usuarios-excel-refresh-20261210.md`, 12-10.
- **Reformulação visual da Visão 360**: design system já consistente, fonte pequena em texto
  analítico, poucos tooltips, texto longo sem quebra, "demonstrações financeiras" é ambiguidade de
  escopo não resolvida — nenhuma fase implementada ainda (`docs/auditoria-reformulacao-visual-
  visao360-20261205.md`, 12-05).
- **`render_perfil_momento_mercado` (`ui/coordenador_tab.py:2027`) é wrapper público sem chamador
  externo** desde a PR #414 — achado de 2026-12-10 (`docs/auditoria-visao360-ui-design-refresh-
  20261210.md`). **Reconfirmado nesta sessão (achado 3): ainda sem chamador**, nenhum commit desde
  então tocou essa área.

---

## 2. Achados novos — Arquitetura de agentes (seção 11)

### Achado 1 — Inventário real dos 7 pareceres × 7 papéis do pedido: 3 batem pelo nome, 2 são análogos, 2 são papéis novos não pedidos, 2 papéis pedidos não existem. **PARCIAL.**

Lido `data/coordenador_central/pareceres.py:67-70` (`IDS_ANALISTAS_COMITE`) e as 7 funções
`_parecer_market` (154), `_parecer_earnings` (328), `_parecer_valuation` (404), `_parecer_macro`
(688), `_parecer_bear_case` (841), mais os blocos de `model_builder`/`valuation_reviewer` inline em
`montar_pareceres` (1000-1117, usando `data/coordenador_central/modelagem.py`).

| Papel pedido pelo Rodrigo | Especialista real | Veredito |
|---|---|---|
| Market Researcher | `market_researcher` (`_parecer_market`) | **Match direto** — mesmo nome, mesma função (fundamentos/qualidade/crescimento/riscos). |
| Model Builder | `model_builder` (bloco em `montar_pareceres:1026`, `modelagem.modelar_empresa`) | **Match direto** — DCF 3 cenários + sensibilidade, 100% determinístico. |
| Valuation Reviewer | `valuation_reviewer` (bloco em `montar_pareceres:1078`, `modelagem.revisar_valuation`) | **Match pelo nome**, mas funcionalmente mais estreito que o pedido — ver achado 2. |
| Financial Data Analyst | `earnings_reviewer` (`_parecer_earnings`) | **Análogo, não idêntico** — cobre DRE/balanço/DFC/ROIC trimestral da CVM, que é a essência de "analista de dados financeiros", mas o nome/enquadramento do Comitê é "Analista de Resultados", focado em earnings trimestral, não em todo o histórico de demonstrações. |
| Risk Analyst | `bear_case` (`_parecer_bear_case`) | **Análogo, não idêntico** — é adversarial por desenho (monta o caso contrário reaproveitando `contras` e o cenário pessimista já calculados pelos outros), não um analista de risco com métricas próprias (VaR, risco de crédito/liquidez, concentração) — mais perto de "advogado do diabo" que de "Risk Analyst" no sentido clássico de buy-side. |
| Business Analyst | — | **Não mapeia para nenhum especialista real.** Nenhum dos 7 tem como responsabilidade declarada modelo de negócio/vantagem competitiva/TAM de forma isolada — fragmentos disso aparecem em `data/empresa_perfil.py` (perfil institucional, governança, alocação de capital — ver `ui/coordenador_tab.py:2014-2036`), mas é dado de PERFIL, não um parecer/recomendação do Comitê. |
| Chief Investment Analyst | — | **Não existe como agente.** A síntese final é 100% mecânica (`data/coordenador_central/consolidacao.py:consolidar`) ou, quando `sintese_ia=True`, uma IA que só explica em prosa a divergência/confiança já calculada (`sintese_ia.py`, ver achado 4) — nenhum dos dois tem autoridade de decisão própria nem uma "voz" de CIO que arbitra entre os pareceres. A recomendação final (`sinal_comite["sinal"]`) vem de `data/research/sinal.py:calcular_sinal_comite`, um motor de pontos, não um agente persona. |
| (não pedido) `valuation_comparables` | `_parecer_valuation` | **Papel novo, não listado pelo Rodrigo** — múltiplos/comparáveis + fallback por P/L setorial + o próprio DCF quando premissas completas (o nome é um pouco enganoso: ele hospeda o DCF também, não só múltiplos). |
| (não pedido) `macro_analyst` | `_parecer_macro` | **Papel novo, não listado** — contexto macro (Rf/IPCA/ERP/Ke), nunca emite COMPRA/VENDA, deliberadamente fora de `registro.py` para não inflar `_confianca` com dado ticker-invariante. |

**Conclusão do achado 1:** a arquitetura real tem a MESMA contagem (7) do pedido, mas não é a
mesma lista. 2 dos 7 papéis pedidos (Business Analyst, Chief Investment Analyst) simplesmente não
existem hoje como especialista do Comitê — e 2 dos 7 especialistas reais (`valuation_comparables`,
`macro_analyst`) são papéis que o Rodrigo não pediu nominalmente. "Chief Investment Analyst" é a
lacuna mais significativa: não existe hoje nenhuma camada com autoridade de síntese/decisão —
só agregação determinística + explicação textual opcional.

### Achado 2 — Valuation Reviewer NUNCA discorda matematicamente do Model Builder; é auditoria estrutural, não segunda opinião numérica. **LACUNA CONFIRMADA (AUSENTE).**

Lido `data/coordenador_central/modelagem.py:165-199` (`revisar_valuation`) na íntegra. A função:
recebe o dict do Model Builder (nunca re-busca dado), confere (a) ordem `pessimista ≤ base ≤
otimista`, (b) se há `fonte_premissas`/`data_base` rastreável, (c) se a matriz de sensibilidade
está disponível (quando aplicável). **Em nenhum ramo ela calcula um preço-alvo próprio** — o
retorno (`precos_alvo_revisados`) é literalmente uma cópia de `alvos` (os mesmos preços do Model
Builder), nunca um segundo número. `aprovado` é `ordem and not achados` — um booleano sobre
consistência estrutural, não sobre divergência de valor.

Isso é **diferente** da salvaguarda de confiança já documentada (ex.: gap Ke-g em
`pareceres.py:540-610`, que rebaixa `recomendacao` para NEUTRO sem alterar `preco_alvo`/
`upside_pct`) — aquilo é 1 especialista (`valuation_comparables`) desconfiando do PRÓPRIO número.
O pedido do Rodrigo é outro: um especialista INDEPENDENTE que recalcula com premissas próprias e
demonstra, com números, a divergência contra o Model Builder (ex.: "com WACC X em vez de Y, o
preço-alvo cairia Z%"). Isso não existe em nenhum lugar do pipeline — nem o Bear Case Analyst faz
isso (ele reaproveita o cenário PESSIMISTA já calculado pelo próprio Model Builder, nunca um WACC/
g alternativo e independente). **Confirmado: é uma lacuna real, não uma leitura equivocada do
pedido** — a infraestrutura para isso (DCF determinístico parametrizável, `calcular_dcf` aceita
qualquer dict de premissas) já existe e tornaria a implementação relativamente direta, mas o
especialista que a chamaria com premissas alternativas simplesmente não foi escrito.

### Achado 3 — Redundância real: `render_perfil_momento_mercado` ainda órfão; nenhum novo caso de redundância encontrado. **PARCIAL (1 caso conhecido, reconfirmado; nenhum novo).**

`ui/coordenador_tab.py:2027-2031` (`render_perfil_momento_mercado`, wrapper público) continua sem
nenhum chamador fora do próprio módulo — confirmado por grep em todo `ui/*.py` nesta sessão. `git
log --oneline -- ui/coordenador_tab.py` mostra que o único commit posterior à auditoria de 12-10
que tocou o arquivo (`5409411`, #437) só mudou um texto de `st.caption` sobre Rf normalizada, nada
relacionado. O caso é exatamente o já documentado: `data/empresa_perfil.py:_momento_mercado` (via
este wrapper) e `_contexto_cacheado`/`contexto_ticker` (caminho usado de fato pela seção "Momento
atual" da Visão 360) calculam a MESMA informação (catalisadores CVM) por 2 caches independentes.

Busca dirigida por outros pares candidatos a redundância (comparando quem chama
`calcular_dcf`/`modelar_empresa`/`contexto_macro`/`comparaveis_setor` dentro de
`data/coordenador_central/`): nenhum outro caso de "2+ especialistas calculando a mesma coisa sem
se cruzar" encontrado — `macro_analyst` e `premissas_automaticas` explicitamente reaproveitam a
MESMA função cacheada (`contexto_macro`, ver docstring de `_parecer_macro:688-699`), e `bear_case`
explicitamente reaproveita os cálculos de outros pareceres em vez de recalcular (ver docstring de
`_parecer_bear_case:841-860`) — ambos por desenho, documentados, não redundância por acidente.

### Achado 4 — Cálculo financeiro é 100% determinístico em Python; LLM nunca produz número que entra no valuation. **CONFIRMADO, COMPLETO.**

`grep -i "groq\|gemini"` em todo `data/coordenador_central/` só encontra ocorrências reais de
chamada de API em `sintese_ia.py` (as outras 2 ocorrências, em `fluxos.py`/`watchdog_orfas.py`, são
docstring/comentário citando a arquitetura, não chamada). `dcf.py` e `premissas_automaticas.py` —
os dois módulos que produzem os números que entram no DCF/Gordon — têm **zero import de cliente de
IA**. O payload que `sintese_ia._montar_payload_sintese_comite` (linha 137) envia à Groq só contém
`recomendacao`/`preco_alvo`/`tese`/`pros`/`contras` **já calculados**; o prompt de sistema
(`_PROMPT_SISTEMA_SINTESE_COMITE`, linhas 43-75) proíbe explicitamente "inventar recomendação,
preço-alvo, upside, número ou especialista que não esteja [no payload]" e a resposta estruturada
(`leitura`/`fator_decisivo`/`especialistas_citados`) nunca tem um campo numérico — é só prosa.
Confirmado: a IA nunca escreve em nenhuma chave consumida por `calcular_dcf`/`calcular_sinal_comite`/
qualquer cálculo de preço.

### Achado 5 — Trava contra premissa financeira numérica inventada existe e é estrutural (não apenas textual). **CONFIRMADO, COMPLETO.**

Dois mecanismos independentes, ambos reais:

1. **Isolamento arquitetural** (achado 4): a IA nunca tem um caminho de escrita para dentro de
   `premissas`/`cenarios` — ela só lê o que já foi calculado. Não há "gate" textual necessário
   porque não há superfície de ataque: o LLM nunca é convidado a propor um WACC/crescimento.
2. **Validação numérica real em `calcular_dcf`** (`data/coordenador_central/dcf.py:66-76`): rejeita
   explicitamente FCF/ações ≤ 0, WACC ≤ 0, `g_terminal` < 0, `WACC ≤ g_terminal`, e qualquer
   crescimento anual ≤ -100% — sempre com `disponivel=False` e motivo explícito, nunca "aproxima" o
   valor. Isso vale tanto para premissas automáticas (`premissas_automaticas.py`, Rf/IPCA/ERP reais)
   quanto para premissas digitadas manualmente pelo analista na tela "Analisar" (mesma função
   `calcular_dcf` processa as duas origens sem distinção).

O pedido original citava "cobrem premissa financeira numérica, não só texto" como pergunta aberta
— confirmado que sim, cobre: a combinação dos dois mecanismos acima significa que mesmo se um
futuro especialista com IA tentasse propor um número, ele passaria pela mesma validação de faixa
que qualquer premissa manual já passa.

---

## 3. Achados novos — UI/Excel (seção 12)

### Achado 6 — Excel institucional: fórmulas nativas REAIS, confirmadas com teste real (não só leitura de código); injeção de fórmula já corrigida (PR #435). **COMPLETO.**

Executado nesta sessão: `jobs.export_excel.gerar_workbook_ticker("PETR4")` → 49.255 bytes, 9 abas.
Na aba `DCF`: **69 células de fórmula** (`data_type == 'f'`) contra 27 de valor direto — amostra
inspecionada (`B4`, `C4`, `D4`...) mostra fórmulas de referência cruzada reais entre abas (ex.:
`B4 = ='Premissas do Valuation'!$B$8`) **com valor em cache correto e idêntico** quando reaberto
com `data_only=True` (`B4 → 0.0689574`, batendo com o WACC real calculado). Isso confirma, com
execução real e não só leitura de código, o mecanismo descrito no próprio módulo
(`jobs/export_excel.py:27-46`): como `openpyxl` não tem motor de cálculo e só permite 1 valor por
célula, o módulo escreve o XML normalmente (fórmula com `<v>` vazio) e depois reabre o `.xlsx` como
ZIP e injeta o valor em cache dentro da tag `<v>` via `_patchear_valores_em_cache` (linha 309) —
resultado: abre com valor correto IMEDIATAMENTE E a fórmula é editável de verdade no Excel.
**Isto não é um Excel com números colados** — é exatamente o que o Rodrigo pediu.

A vulnerabilidade de injeção de fórmula CSV/Excel (achado ALTO de
`docs/auditoria-carteira-usuarios-excel-refresh-20261210.md`) **já foi corrigida**: `jobs/
export_excel.py:98,104-120` agora importa `data/seguranca_planilha.py:texto_seguro_formula` e
aplica `_sanitizar_texto_externo` em todo campo de texto de origem externa (resumo do Comitê, nome/
recomendação/link de casas de research) antes de escrever na célula — confirmado via `git log`
(PR #435, commit `14846af`, já em `main`). Não re-testado com payload de injeção nesta sessão
(a correção já foi validada na própria PR, conforme regra "sem auditoria repetida").

### Achado 7 — As 11 seções pedidas: mapeamento file:line, veredito por seção. **PARCIAL no conjunto (6 completas, 1 ausente, 4 parciais/espalhadas).**

| Seção pedida | Onde vive hoje | Veredito |
|---|---|---|
| 1. Visão geral | `ui/visao_360_tab.py:819` (`_render_veredito`) — recomendação, confiança, preço-alvo, potencial, score, cobertura, resumo executivo, tudo no mesmo painel "VEREDITO DO COMITÊ" (`render_visao_360:2632-2634`) | **COMPLETO** |
| 2. Qualidade financeira | `ui/visao_360_tab.py:1276` (`_render_fundamentos`) — ~17 indicadores com rótulo de fonte e contagem "N de M indicadores disponíveis" por categoria | **PARCIAL** — expõe os indicadores certos, mas não como um "score de qualidade" único; é uma grade de métricas, não uma nota consolidada de qualidade |
| 3. Histórico | `_render_grafico_cotacao` (518, preço) + séries de ROIC/receita YoY dentro de `_render_fundamentos`; `_render_historico_analises` (2511) é histórico de ANÁLISES do Comitê, não de demonstrações | **PARCIAL** — falta histórico multi-ano de margens/ROE/dívida como gráfico dedicado (ver achado 8) |
| 4. Premissas | `_render_valuation` (1700), painel editável de WACC/g/FCF/dívida/ações | **COMPLETO** |
| 5. DCF | `_render_cenarios_dcf` (1524) | **COMPLETO** |
| 6. Múltiplos | Dentro de `_parecer_valuation`/`_render_valuation` — só P/L vs. mediana setorial; sem tabela de comparáveis (EV/EBITDA, P/VP entre pares) | **PARCIAL** — existe comparação de 1 múltiplo, não uma tabela de comparáveis completa (confirma achado já descrito na auditoria de viabilidade Excel: "Comparáveis" não existe em `data/`) |
| 7. Reverse DCF | — | **AUSENTE** — `grep -ri "reverse\|dcf_reverso\|preco_implicito"` em todo o repositório não encontra nada; não existe função que, dado o preço atual, resolva o crescimento/WACC implícito |
| 8. Cenários/sensibilidade | `_render_cenarios_dcf` + `_render_sensibilidade_resumo` (1680) | **COMPLETO** |
| 9. Consenso | `_render_potencial_referencias` (1872), consenso das casas (`preco_alvo_consenso`) | **COMPLETO** |
| 10. Riscos | Espalhado: `bear_case` (contras), `_render_perfil_risco_financeiro` (2033), `pontos_atencao` do consolidado — nenhum painel único "RISCOS" | **PARCIAL — espalhado**, sem seção dedicada |
| 11. Conclusão | `consolidado["conclusao"]` (lista rotulada [FATO]/[CÁLCULO INTERNO]/[DADO INSUFICIENTE], `consolidacao.py:254-290`) é renderizada em `ui/coordenador_tab.py:render_consolidado→_render_sintese_final` (aba COMITÊ), mas **a Visão 360 só mostra `resumo_executivo`** (1 frase, linha 952-955) — a lista rotulada completa nunca aparece na Visão 360 | **PARCIAL — existe, mas só na aba COMITÊ, não na Visão 360** |

### Achado 8 — Gráficos: histórico de receita/margens/ROE/dívida/caixa/múltiplos/sensibilidade/preço×valor intrínseco. **PARCIAL.**

De 9 gráficos pedidos, confirmados em `ui/visao_360_tab.py`/`ui/graficos.py`:
- **Preço (cotação histórica)**: existe (`_render_grafico_cotacao:518`, PR #419).
- **Sensibilidade (matriz WACC×crescimento)**: existe como tabela (`_render_sensibilidade_resumo`),
  não como heatmap visual.
- **ROIC/receita histórica**: existe como SÉRIE (lista de valores), usada em texto/tabela dentro de
  `_render_fundamentos`, mas **não como gráfico** (linha/barra) em nenhuma das duas telas.
- **Margens, dívida, geração de caixa, evolução de múltiplos, valor justo por metodologia, preço
  vs. valor intrínseco**: nenhum gráfico dedicado encontrado em `ui/graficos.py` nem como
  consumidor em `ui/visao_360_tab.py` — o dado subjacente existe parcialmente (ex.: `divida_liquida_
  ebitda_x`, `conversao_ebitda_caixa_pct` já calculados em `pareceres.py`), mas é exibido como
  número único, não como série temporal/gráfico.

**Resumo**: 1 de 9 gráficos pedidos existe de fato (cotação); os demais ou não existem como
visualização, ou existem só como tabela/número.

---

## 4. Backtesting (seção 9) — confirmado ausente; estrutura reaproveitável avaliada

`git grep -i backtest` não retorna nada (reconfirmado nesta sessão). Duas estruturas de dado já
existentes que serviriam de base, sem implementar nada:

1. **`coordenador_analises.resultado` (jsonb), via `persistencia.listar_analises_por_ticker`** — já
   usada por `data/coordenador_central/historico_debate.py` (lido na íntegra nesta sessão) como
   PROVA de padrão: ele agrega N análises passadas do MESMO ticker sem nenhuma tabela nova, só
   lendo o jsonb já persistido. Para backtesting de valuation, bastaria o mesmo padrão: ler
   `sinal_comite["precos_referencia"]`/`premissas`/`data_analise` de análises antigas (premissa-
   original, já persistida) e comparar contra o preço real observado hoje via `yfinance` (resultado-
   realizado, calculado on-demand) — nenhuma coluna/tabela nova necessária para um primeiro recorte.
2. **`carteira_recomendada_historico`/`carteira_recomendada_acompanhamento`** (confirmado com dado
   real em produção: 146 + 105 linhas, `docs/auditoria-carteira-usuarios-excel-refresh-20261210.md`)
   — já é, na prática, um backtest funcionando para a Carteira Recomendada (não para o Comitê por
   ticker): grava `preco_alvo`/`tese` no evento `entrada_na_carteira` e grava `retorno_pct`
   realizado por ticker/data em `acompanhamento`, com comparação contra benchmark já implementada
   em `data/carteira_recomendada.py:1047` (`_benchmark_desde`). É o protótipo mais próximo de
   "backtesting institucional" que já existe no projeto — só não cobre o Comitê/DCF por ticker.

Nenhuma das duas precisaria de schema novo para um MVP de backtesting de valuation — o gap real é
que ninguém ainda escreveu a função de leitura+comparação equivalente à do item 1 para premissas de
DCF (o padrão já existe, só não foi aplicado a este caso específico).

---

## 5. Indicador de confiança (seção 13) — já é um indicador único, explícito, com critério objetivo documentado. **COMPLETO, não é lacuna.**

Contrariando a hipótese inicial ("implícito/espalhado"), a leitura do código mostra o oposto:

- `consolidacao.py:_confianca` (308-335) tem critério **numérico e documentado**: `n_com_evidencia
  >= 2 and proporcao >= 0.75 → ALTA`; `proporcao >= 0.5 → MEDIA`; `n_com_evidencia >= 1 → BAIXA`;
  senão `INSUFICIENTE` — e rebaixa ALTA→MEDIA explicitamente quando os especialistas do Comitê
  divergem entre si (linha 328).
- Existe uma SEGUNDA confiança (`sinal_comite["confianca"]`, de `data/research/sinal.py`, baseada em
  quantas dimensões quantitativas foram avaliadas) — e `consolidacao.py:_qualificar_confianca`
  (393-464) **já as reconcilia num único objeto**: expõe as duas, o que cada uma mede
  (`o_que_cada_confianca_mede`), se divergem (`divergem_entre_si`) e qual é a mais exigente
  (`categoria_mais_exigente`, via `_RIGOR_CONFIANCA`, ordenação explícita).
- **Na UI**, `ui/visao_360_tab.py:_render_veredito` (819-917) mostra isso como UM indicador visual
  único no topo da tela ("RECOMENDAÇÃO DO COMITÊ" + barra de confiança), com aviso explícito quando
  a recomendação é COMPRA/VENDA mas a confiança é BAIXA/INSUFICIENTE, e — quando as duas confianças
  divergem — uma nota explicando as duas leituras e qual pesa mais, em vez de esconder a
  divergência.

**Conclusão**: o indicador único com critério objetivo documentado que o pedido descreve como
possível lacuna **já existe e já está na tela principal da Visão 360** — não é mais uma lacuna
desde a correção da PR #372 (2026-11-28/29). O que resta como oportunidade (não lacuna crítica) é
cosmético: a Visão 360 nunca renderiza a lista `conclusao` rotulada completa (ver achado 7, item
11), que complementaria — não substituiria — o indicador já existente.

---

## 6. As 3 lacunas de maior impacto

1. **Valuation Reviewer não é uma segunda opinião numérica independente (achado 2).** É o item
   mais citado explicitamente pelo pedido do Rodrigo ("precisa conseguir discordar
   matematicamente") e é uma lacuna real e confirmada: a função existe, mas nunca recalcula com
   premissas próprias — só audita consistência estrutural do que o Model Builder já produziu. A
   infraestrutura (`calcular_dcf` aceita qualquer premissa) já existe; falta o especialista que a
   chame com um 2º conjunto de premissas plausível e explique a divergência.

2. **"Chief Investment Analyst" não existe como agente (achado 1).** A síntese final é mecânica
   (pontuação) ou, no máximo, uma IA que só explica em prosa o que já foi decidido — nenhuma camada
   tem autoridade de arbitrar entre pareceres divergentes com um julgamento próprio. Isso é
   estrutural (está alinhado com a regra do projeto de nunca deixar IA decidir número), mas é
   exatamente o papel que falta se o objetivo é "7 especialistas com um Chief que decide".

3. **Gráficos de histórico financeiro praticamente inexistentes (achado 8) e 5 de 11 seções da
   Visão 360 parciais/espalhadas (achado 7)** — a tela tem o DADO (séries de ROIC, margens,
   dívida/EBITDA, conversão de caixa já calculadas em `pareceres.py`), mas quase nada é visualizado
   como gráfico, e "Riscos"/"Histórico (demonstrações)" não têm um painel dedicado. É o gap de
   maior volume de trabalho entre os 3 (requer `ui/graficos.py` novo + consumidores), mas o de menor
   risco técnico — é composição de UI sobre dado que já existe, não cálculo novo.

---

## Referências

- `docs/auditoria-comite-drift-check-20261201.md`, `docs/auditoria-comite-20261113.md`,
  `docs/auditoria-coordenador-inteligencia-20261029.md`, `docs/auditoria-ui-infra-visao-360-
  geral-20261201.md`, `docs/auditoria-reformulacao-visual-visao360-20261205.md`, `docs/auditoria-
  exportacao-excel-viabilidade-20261203.md`, `docs/auditoria-carteira-usuarios-excel-refresh-
  20261210.md`, `docs/auditoria-visao360-ui-design-refresh-20261210.md` — lidos na íntegra antes
  desta auditoria (regra "sem auditoria repetida").
- PR #409 (Fase 5, exportação Excel), PR #435 (fix injeção de fórmula), PR #437 (recalibração
  Ke-g/ROE), PR #381 (Fase E, histórico de debate), PR #414/#408 (perfil da empresa/indicadores).

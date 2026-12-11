# Auditoria — núcleo DCF/WACC/cenários pra padrão Buy-Side institucional

**Missão:** Fase 1 (diagnóstico puro, zero código) de uma missão maior pra elevar a área de
Valuation do PREGÃO a um padrão de Equity Research Buy-Side institucional. Este documento
responde aos 15 itens do pedido do Rodrigo sobre DCF, WACC/custo de capital, valor terminal,
cenários/sensibilidade e Reverse DCF — nada foi alterado em `data/coordenador_central/*` nem em
`config.py`.

**Como foi feito:** leitura completa de `dcf.py`, `dcf_operacional.py`, `modelagem.py`,
`premissas_automaticas.py`, `valuation_setorial.py` (WACC/Ke/P-VP Gordon), trechos relevantes de
`consolidacao.py` (agregação de cenários/`precos_referencia`) e de `config.py` (`ERP_BRASIL`,
`TAXA_REAL_NEUTRA_BCB`, `CRESCIMENTO_REAL_TETO_PADRAO`, `LIMIAR_KE_GAP_G_PP`); `git log`/`git show`
de PRs #373/#374/#375/#377/#378/#380/#413/#415/#417/#418/#421/#422/#423/#425/#431/#437; e leitura
integral dos 6 documentos de auditoria citados no briefing. Nenhuma chamada de rede foi necessária
nesta sessão — todas as perguntas foram respondíveis por leitura de código (a lógica de
WACC/Ke/cenários não depende de dado de mercado pra existir ou não existir) ou já estavam
quantificadas com dado real em auditorias anteriores, citadas abaixo em vez de remedidas.

---

## 1. O que já está confirmado por auditorias anteriores (resumo, não remedido)

- **Premissas 100% automáticas (CAPM + g sustentável), zero input do analista** —
  `docs/auditoria-valuation-autonomo-cenarios-20261130.md` §1.1, PR #373.
- **Metodologia dedicada pra banco/seguradora (P/VP Gordon) e pra commodity/growth (teto macro em
  vez de bloqueio)** — mesma auditoria §1.3 e PR #377 (2026-11-30).
- **Matriz de sensibilidade 5×5 WACC×g já existe e já é renderizada na UI (Fase A, PR #378)** —
  mesma auditoria §1.2.
- **Valor esperado ponderado 25/50/25 (heurística fixa, nunca calibração estatística), Fase B,
  PR #380** — propagado até `ui/visao_360_tab.py:_render_valor_esperado_resumo` (confirmado nesta
  sessão, `pareceres.py:1050`).
- **Causa raiz do gap Ke−g estrutural no setor financeiro é a Rf à vista usada em modelo de
  perpetuidade** (não beta, não a fórmula de Gordon, não proximidade Ke≈g) —
  `docs/auditoria-pvp-gordon-bancos-20261207.md`, confirmado e corrigido pela PR #425
  (Rf normalizada: `(1+IPCA Focus)×(1+TAXA_REAL_NEUTRA_BCB)−1`, `config.py:482`).
- **Ke via taxa de desconto publicada por casas de research é inviável hoje** — `research_premissas`
  vazia em produção, pipeline de extração lazy nunca populado —
  `docs/investigacao-ke-via-research-20261207.md`.
- **Fallback mecânico de P/L setorial é cego a ROE/qualidade por desenho, e a salvaguarda do #423
  que mitiga isso fica neutralizada sob concorrência real em `comparaveis_setor`** —
  `docs/auditoria-fallback-pl-setorial-20261208.md` + `docs/auditoria-valuation-integridade-
  20261210.md` (achados C1/C2), recalibração do limiar (`LIMIAR_KE_GAP_G_PP=11.0`) e correção do
  paralelismo confirmadas funcionando com dado real em `docs/validacao-pos-merge-20261211.md`.
- **Ausência de Monte Carlo e de Reverse DCF** confirmada por `git grep` nesta sessão (zero
  ocorrência de "reverse" ligada a DCF; "Monte Carlo" não aparece em nenhum arquivo `.py`) — ver
  item do Reverse DCF abaixo para a análise de viabilidade pedida.

Nenhum destes pontos foi remedido com rede real nesta sessão — são citados pela data/PR em que já
foram confirmados.

---

## 2. Achados novos desta investigação, por item

### 2.1 DCF

**Item 1 — Projeção real de demonstrações ou simplificado? → IMPLEMENTADO PARCIAL, com uma
dualidade real não documentada antes.** Existem **dois motores DCF distintos** no projeto, e eles
respondem a esta pergunta de formas opostas:

- `data/coordenador_central/dcf.py:calcular_dcf` — o motor que **de fato roda no pipeline
  automático** (Comitê Noturno, Visão 360, `premissas_automaticas.montar_premissas_dcf`). É
  **agregado**: recebe `fcf_base` (FCF anual já líquido, uma única linha) e projeta
  `fcf_projetado *= 1 + crescimento` por 5 anos (linha 93) — nenhuma linha de receita, margem
  EBITDA/EBIT, D&A, impostos operacionais, CAPEX ou capital de giro entra na conta; tudo isso já
  está implícito no FCF reportado pela fonte.
- `data/coordenador_central/dcf_operacional.py:calcular_dcf_operacional` — este sim é
  **projeção real de demonstrações**: `receita *= 1+crescimento_receita[i]` → `ebit = receita ×
  margem_ebit[i]` → `nopat = ebit×(1−aliquota)` → `fcf = nopat + da − capex − Δcapital_giro`
  (linhas 66-72), com 5 vetores anuais explícitos (`VETORES`, linha 8:
  `crescimento_receita, margem_ebit, da_sobre_receita, capex_sobre_receita,
  capital_giro_sobre_receita_incremental`). Isto é exatamente a fórmula clássica de FCFF a partir
  do income statement que o pedido do Rodrigo descreve.

**A dualidade real:** `dcf_operacional.py` só é alimentado por **input manual do analista via
formulário** (`ui/dcf_operacional.py:render_dcf_operacional`, `st.form("coord_dcf_operacional_
form")`, linha 180) — confirmado por `git grep`: o único chamador de
`calcular_dcf_operacional` fora de testes/harnesses é essa UI. `premissas_automaticas.py` nunca
monta os 5 vetores anuais necessários; não existe nenhum caminho automático (Comitê Noturno,
`fluxos.analisar_ticker`) que alimente o motor operacional. Ou seja: o PREGÃO **já tem** o motor
de projeção de demonstrações que o pedido do Rodrigo quer — mas ele é uma ferramenta manual isolada
dentro da aba do Comitê, desconectada do motor que de fato gera o preço-alvo automático usado pelo
Comitê/Visão 360/job noturno.

**Item 6 — FCFF usa WACC, FCFE usa Ke, nunca mistura? → confirmado por leitura de código, com uma
ressalva de nomenclatura.** `dcf.py` nunca mistura taxa real com fluxo nominal: Ke é calculado via
Fisher sobre Rf normalizada nominal (`config.py:482`, Rf = `(1+IPCA)×(1+taxa real)−1`) e `g_terminal`
usa a mesma convenção de Fisher (`premissas_automaticas.py:318`) — ambos nominais, consistentes
entre si. Porém **o parâmetro do contrato de `calcular_dcf` se chama literalmente `wacc`**
(`dcf.py:32,49-54,67`) mesmo quando `premissas_automaticas.montar_premissas_dcf` está, de fato,
passando **Ke puro** nele (`premissas_automaticas.py:506: "wacc": ke`) — o motor dcf.py não sabe
(nem precisa saber, pelo seu contrato atual) qual dos dois ele está recebendo; só quem monta as
premissas sabe e documenta (`metodo_wacc: "KE_PURO_FCFE_APROXIMADO"`). Isso nunca causou um bug
funcional até hoje (confirmado: `divida_liquida` é sempre 0.0 quando é Ke puro, nunca subtraída
duas vezes), mas é um risco estrutural de nomenclatura: qualquer código novo que leia
`premissas["wacc"]` sem checar `metodo_wacc` ao lado herdaria a confusão silenciosamente.

**Item 2 — FCFF e FCFE, Ke puro por falta de Kd da CVM → CONFIRMADO, ainda verdade hoje (nenhuma
mudança desde a PR #373/#425).** Lido o docstring atual de `premissas_automaticas.py:58-73`:
a conta CVM "3.06 - Resultado Financeiro" continua fora de `data/earnings/cvm_dre.py:CONTAS_DRE`
(confirmado por leitura, não presumido) — a decisão de usar Ke puro como taxa de desconto e tratar
`fcf_base` como proxy de FCFE (dívida líquida fixada em 0.0, nunca subtraída) está inalterada desde
a PR #373, apenas com a Rf trocada pela PR #425 (item já coberto em §1). Não existe nenhum FCFF real
descontado a um WACC completo no pipeline automático.

**Item 3 — Único estágio de crescimento ou multi-estágio com fade? → AUSENTE (único estágio).**
`dcf.py:92` usa a **mesma** taxa `crescimento_fcf_{cenario}` nos 5 anos explícitos
(`fcf_projetado *= 1 + crescimento`, loop sem variação ano a ano), e então salta direto para
`g_terminal` na perpetuidade — dois números distintos (crescimento explícito vs. terminal), mas
**nenhuma trajetória decrescente** entre eles (não há fade de g_explícito → g_terminal ao longo dos
5 anos). `dcf_operacional.py` permite, em tese, que o analista digite 5 valores diferentes de
`crescimento_receita` manualmente (um por ano) — isso **tecnicamente comportaria** uma trajetória
decrescente digitada à mão, mas não há nenhum mecanismo automático que gere esse fade; teria que ser
5 números dados um a um pelo usuário.

**Item 4 — Horizonte fixo em 5 anos ou configurável? → AUSENTE (fixo, hardcoded nos dois
motores).** `dcf.py:92` (`for ano in range(1, 6)`) e `dcf_operacional.py:6` (`ANOS = 5`, mais a
validação de linha 38 que exige `len(p[k]) == ANOS` exatamente) fixam 5 anos sem nenhum parâmetro de
horizonte. Estender exigiria mudar a constante e a validação de tamanho de vetor em ambos os
arquivos — mudança pequena e localizada, mas hoje é zero configurável.

**Item 5 — Valor terminal: só perpetuidade, exit multiple, validação g<WACC, % do EV terminal?
→ IMPLEMENTADO PARCIAL.**
- Só Gordon Growth perpetuity em ambos os motores (`dcf.py:100-102`,
  `dcf_operacional.py:82-88`); **nenhum exit multiple existe** (`git grep` por
  "múltiplo de saída"/"exit multiple"/"EBITDA de saída" no código: zero ocorrência).
- g < WACC (ou g < Ke, conforme o caso) **é validado** nos dois motores DCF
  (`dcf.py:73: wacc <= g`; `dcf_operacional.py:51`) e também no P/VP Gordon
  (`valuation_setorial.py:445: ke <= g`).
- **% do EV que vem do valor terminal NÃO é calculado nem exposto em lugar nenhum** — confirmado
  por `git grep`: `valor_presente_terminal` e `valor_empresa` aparecem lado a lado como números
  absolutos em `ui/analises_tab.py:1482-1486`, `ui/dcf_operacional.py:282-284` e
  `jobs/export_excel.py:1005,1054`, mas **nunca como razão** (`valor_presente_terminal /
  valor_empresa`). Isto é lacuna real — ver item 11.

### 2.2 WACC / custo de capital

**Item 7 — Só Ke (CAPM), sem WACC completo → AUSENTE (lacuna real confirmada, não um bug).**
Não existe em lugar nenhum do projeto um cálculo de Kd (custo de dívida), peso E/(E+D), nem
benefício fiscal da dívida. A decisão de não implementar é documentada e investigada (não uma
omissão silenciosa): `premissas_automaticas.py:58-73` explica que Kd exigiria a conta CVM
"3.06 - Resultado Financeiro", não mapeada em `cvm_dre.py:CONTAS_DRE`, e que inventar um spread de
crédito violaria o princípio do projeto de nunca estimar o que não foi medido. Isto é exatamente a
lacuna que o pedido do Rodrigo nomeia como "WACC completo com custo da dívida" — confirmada real,
não resolvida por nenhuma PR até hoje (`git log` não mostra nenhum commit mapeando a conta 3.06).

**Item 8 — Beta bruto ou desalavancado/realavancado? → AUSENTE desalavancagem (beta é bruto,
cov/var puro).** `data/prices.py:_calcular_beta` (linhas 511-537) calcula
`cov(retorno_ticker, retorno_índice) / var(retorno_índice)` sobre retornos semanais, 2 anos de
histórico (Ibovespa para B3, S&P 500 para ativos listados em bolsas americanas) — **sem nenhum
passo de Hamada** (desalavancar pelo D/E dos comparáveis, realavancar pelo D/E da empresa-alvo).
É um beta de regressão direto do próprio papel, não um beta de setor ajustado por estrutura de
capital. A docstring documenta por que não usa o campo `beta` do yfinance (mal calibrado pra B3),
mas não há nenhuma camada de desalavancagem/realavancagem em cima do beta recalculado. Isto é
coerente com a ausência de WACC completo (item 7): sem Kd nem D/E explícitos, não haveria um D/E
real pra realavancar contra.

**Item 9 — Risco-país separado do ERP, ou já embutido (evitando dupla contagem)? → IMPLEMENTADO
COMPLETO, sem dupla contagem.** `config.py:412-420` documenta a decomposição exata:
ERP_BRASIL (7,30%) = prêmio de mercado maduro do S&P 500 líquido do default spread americano
(4,20%) **+** Country Risk Premium de Brasil por rating Moody's Ba1 (3,10%, de um default spread
de 1,9932% escalado pela volatilidade relativa do mercado de ações) — fonte Damodaran
(`ctrypremJuly26.xlsx`). `ERP_BRASIL_FONTE`/`ERP_BRASIL_METODOLOGIA` (linha 426-433) expõem essa
decomposição. Confirmado por `git grep` que **nenhum outro lugar do código soma um segundo termo**
de risco-país (nenhuma ocorrência de "EMBI", "risco_pais" ou "country risk" fora desta constante e
seus comentários) — não há o risco de dupla contagem que o item pergunta.

**Item 10 — Fonte/metodologia de cada componente exposta ao usuário? → IMPLEMENTADO COMPLETO pros
componentes que existem.** `premissas_automaticas.py:_fonte_capm_e_g` (linha 369) monta um texto
único citando Rf normalizada + fórmula + fonte (`TAXA_REAL_NEUTRA_BCB_FONTE`,
`TAXA_REAL_NEUTRA_BCB_DATA_BASE`), a Rf ANBIMA à vista como contexto, o método do beta
(`data/prices.py:_calcular_beta`), e a fonte do ERP (`ERP_BRASIL_FONTE`, `ERP_BRASIL_DATA_BASE`) —
esse texto alimenta `fonte_premissas` em todo retorno de `montar_premissas_dcf`/
`montar_premissas_pvp_gordon` e é exibido na UI (Visão 360, parecer do Comitê, `ui/coordenador_
tab.py`). Como Kd/WACC completo não existe (item 7), não há componente de dívida a expor — a
cobertura é completa para o que o modelo de fato calcula, não para um WACC que não existe.

### 2.3 Valor terminal (complemento aos docs de 12-07/12-08/12-10/12-11)

**Item 11 — Checagem explícita de "% do EV que vem do terminal", separada do gap Ke−g já
auditado → AUSENTE (lacuna real, nova, não coberta pelos docs anteriores).** Os documentos de
2026-12-07/08/10/11 (citados em §1) já quantificaram exaustivamente o gap Ke−g estrutural e o
limiar que dispara aviso (`LIMIAR_KE_GAP_G_PP=11.0`) — mas isso é uma checagem sobre a **taxa**
(Ke vs. g), não sobre a **composição do valor** (quanto do preço-alvo vem do fluxo explícito vs.
da perpetuidade). São dois riscos relacionados, mas distintos: um DCF pode ter gap Ke−g pequeno
(sem aviso) e ainda assim ter 90%+ do valor concentrado no terminal — nenhum mecanismo avisa esse
caso hoje. Confirmado por leitura e por `git grep` (§2.1, item 5): o número absoluto do terminal
já existe no retorno de `dcf.py`/`dcf_operacional.py` (`valor_presente_terminal`) e já é exibido,
mas a razão contra `valor_empresa` nunca é calculada nem exibida em nenhuma camada (motor, UI ou
export). É uma extensão pequena (uma divisão sobre dois campos que já existem nos dois motores),
mas hoje não existe.

### 2.4 Cenários e sensibilidade

**Item 12 — 3 cenários com premissas próprias ou Base ± banda mecânica? → CONFIRMADO,
IMPLEMENTADO PARCIAL (sem mudança desde a auditoria de 2026-11-30).** Reconfirmado lendo o código
de hoje: `dcf.py:CENARIOS` roda com `wacc`/`g_terminal` **idênticos** nos 3 cenários — só
`crescimento_fcf_{cenario}` varia, e é montado em `premissas_automaticas.py:510-512` como
`g_base ± config.BANDA_CENARIOS_G_PP` (banda fixa de 1 p.p., simétrica). O mesmo vale para
`modelagem.py:_cenarios_pvp_gordon` (linha 25): ROE e Ke ficam fixos, só `g` varia pela mesma
banda. Nenhum cenário tem premissa de ROE, beta, payout ou margem própria — é uma banda de
sensibilidade de 1 variável em torno de um cenário-base único, exatamente como já documentado.

**Item 13 — Matriz 5×5 WACC×g: recálculo real ou interpolação? → IMPLEMENTADO COMPLETO, recálculo
real (não interpolação).** `dcf.py:calcular_sensibilidade_dcf` (linha 137) chama `calcular_dcf`
**25 vezes** (5 passos de WACC × 5 passos de crescimento, linha 169), cada chamada uma execução
completa e independente do motor — nenhuma interpolação entre pontos. `dcf_operacional.py:
calcular_sensibilidade_dcf_operacional` (linha 182) segue o mesmo padrão (WACC × g_terminal, 25
recálculos reais de `calcular_dcf_operacional`). Já renderizada em `ui/coordenador_tab.py` e
resumida na Visão 360 (Fase A, PR #378, `docs/auditoria-valuation-autonomo-cenarios-20261130.md`
§1.2).

**Item 14 — Outras sensibilidades (crescimento×margem, ROIC×crescimento, múltiplo de
saída×crescimento) → AUSENTE.** Confirmado por leitura completa dos dois arquivos de
sensibilidade: a única combinação implementada em qualquer motor é WACC × crescimento/g_terminal.
Não há matriz de margem EBIT × crescimento de receita (apesar de `dcf_operacional.py` ter ambos os
vetores disponíveis — seria uma extensão natural do mesmo padrão, não um motor novo), nem ROIC ×
crescimento, nem múltiplo de saída × crescimento (este último é impossível hoje porque o próprio
exit multiple não existe, item 5).

**Item 15 — Monte Carlo → AUSENTE (confirmado, nenhuma ocorrência no código).** `git grep -ni
"monte.carlo\|montecarlo"` em todo o repositório não retornou nenhuma ocorrência em arquivo `.py`.
Não há nenhuma infraestrutura de amostragem probabilística (nem `numpy.random`, nem `scipy.stats`
aplicados a premissas de valuation) hoje. Consistente com o aviso já registrado em
`docs/auditoria-valuation-autonomo-cenarios-20261130.md` §5 sobre o risco de "falsa sensação de
rigor estatístico" — qualquer Monte Carlo precisaria de distribuições justificáveis (não arbitrárias)
pras variáveis de entrada, o que hoje não existe nem para a heurística 25/50/25 mais simples.

### 2.5 Reverse DCF (seção 5 do pedido) — ausência confirmada, análise de viabilidade arquitetural

**Confirmado ausente:** `git grep -ni "reverse"` só retorna usos de `sorted(..., reverse=True)`
(parâmetro booleano do Python, sem relação com DCF) — zero código de reverse DCF em qualquer
arquivo do projeto.

**Quão fácil seria inverter o modelo atual — avaliação de arquitetura, lida no código real, nada
implementado:**

- **`dcf.py:calcular_dcf` é uma função pura e sem estado** — recebe um dict de premissas e um
  `preco_atual` opcional, devolve um dict; não lê `st.session_state`, não faz I/O, não depende de
  chamada anterior. Isso é a propriedade mais importante pra um reverse DCF: qualquer solver
  numérico (bisseção, Newton) pode chamá-la repetidamente sem efeito colateral, exatamente como
  `calcular_sensibilidade_dcf` já faz hoje (`dcf.py:169`, chama `calcular_dcf` 25 vezes variando
  `wacc`/`crescimento_fcf_base`) — **o padrão de "variar 1 parâmetro, recalcular, comparar" já
  existe no código como precedente direto**, um reverse DCF seria a mesma estrutura com um
  critério de parada (ex.: bisseção até `|preco_calculado − preco_mercado| < tolerância`) em vez de
  uma grade fixa de 5×5.
- **A relação entre `g_terminal` (ou `crescimento_fcf_base`) e `preco_alvo`, mantendo `wacc` fixo,
  é monotônica e bem comportada** dentro do domínio válido (`wacc > g`, verificado pela própria
  guarda de `dcf.py:73`): aumentar `g` sempre aumenta `valor_terminal = fcf_terminal/(wacc−g)` e,
  portanto, `preco_alvo`, sem múltiplas raízes nem descontinuidades dentro da faixa viável. Isso
  torna bisseção simples e robusta (não precisaria de Newton-Raphson nem de chute inicial
  cuidadoso) — resolver "qual `g` implícito faz `preco_alvo == preco_de_mercado`, mantendo WACC e
  os demais insumos fixos" é um problema de uma variável, monotônico, sobre uma função já pura e
  já testada.
- **Para `dcf_operacional.py` a inversão é estruturalmente mais trabalhosa, mas não
  arquiteturalmente bloqueada.** O motor tem 5 premissas vetoriais (`VETORES`, 5 valores anuais
  cada) em vez de 2 escalares — "resolver por margem implícita" exigiria decidir **qual** grau de
  liberdade resolver (ex.: um multiplicador escalar uniforme sobre `margem_ebit` em todos os 5
  anos, no mesmo espírito do `delta_otimista_pp`/`delta_pessimista_pp` que
  `calcular_cenarios_dcf_operacional` já usa pra `crescimento_receita`, linha 146-163) — depois
  disso, o problema volta a ser escalar e monotônico (mais margem → mais FCF → mais preço), e a
  mesma bisseção se aplica. O código já tem o precedente exato desse padrão (variar um delta
  escalar sobre um vetor inteiro, recalcular) — só nunca foi usado "de trás pra frente" (dado o
  preço, resolver o delta).
- **O que faltaria de verdade, não é a estrutura do motor, é decidir o produto**: qual variável
  resolver (g? margem? WACC?), para qual preço-alvo (cotação atual? preço-teto de uma tese?), e
  como apresentar um "múltiplo implícito" ao usuário sem que pareça uma nova fonte de verdade
  (mesmo cuidado que `valor_esperado`/sensibilidade já tomam ao se rotularem como heurística, não
  como previsão calibrada). Nenhuma dessas é uma dificuldade de código — são decisões de produto
  que qualquer implementação futura precisaria resolver primeiro.

**Veredito da seção 5 do pedido:** Reverse DCF está **arquiteturalmente barato** de adicionar sobre
`dcf.py` (função pura, relação monotônica, precedente de "variar e recalcular" já existente) e
**moderadamente mais trabalhoso, mas não bloqueado**, sobre `dcf_operacional.py` (precisa decidir
qual grau de liberdade vetorial resolver). Em nenhum dos dois casos a estrutura atual do código
seria um obstáculo — o obstáculo, se houver, é de decisão de produto, não de arquitetura.

---

## 3. Lacunas de maior impacto pra uma eventual Fase 4/2.2 de evolução do motor DCF/WACC

Sem propor como implementar — só o que mais pesa, em ordem de impacto:

1. **WACC completo (Kd + estrutura de capital) continua ausente, e a causa raiz é um gap de dado
   (conta CVM 3.06 não mapeada), não uma escolha arbitrária.** Isto é a lacuna mais citada pelo
   próprio pedido do Rodrigo e a que mais distorce o resultado pro setor financeiro inteiro (gap
   Ke−g estrutural, já quantificado em `docs/auditoria-pvp-gordon-bancos-20261207.md`). Qualquer
   evolução real de WACC passa primeiro por mapear/estimar Kd de forma defensável — hoje não há
   nem o dado de entrada.

2. **O motor de projeção real de demonstrações (`dcf_operacional.py`) já existe, mas está
   desconectado do pipeline automático** — o Comitê, a Visão 360 e o job noturno usam o motor
   agregado e simplificado (`dcf.py`), não o que de fato projeta receita/margem/D&A/CAPEX/capital
   de giro. Conectar os dois (fazer `premissas_automaticas.py` alimentar `dcf_operacional.py`
   quando os insumos existirem) é provavelmente o ganho de rigor mais barato disponível, porque o
   motor certo já foi escrito e testado — só nunca foi ligado ao caminho automático.

3. **Nenhuma checagem de concentração de valor no terminal (% do EV), e nenhum exit multiple como
   alternativa/checagem cruzada da perpetuidade.** Isto soma dois itens do pedido (5 e 11) que
   apontam pro mesmo ponto cego: o PREGÃO valida que `g < WACC` (não explode matematicamente), mas
   nunca valida ou expõe o quão dependente da perpetuidade um preço-alvo está — um padrão clássico
   de red flag em DCF institucional (ex.: terminal > 80% do EV) que hoje passaria batido em
   qualquer ticker, sem aviso nenhum ao analista.

Lacunas de impacto secundário, registradas mas não priorizadas acima: ausência de desalavancagem/
realavancagem de beta (item 8 — coerente com a ausência de WACC completo, item 1 desta lista);
cenários Bear/Base/Bull ainda serem banda de 1 variável, não modelos próprios (item 12, já
conhecido desde 2026-11-30); ausência de Monte Carlo (item 15, baixa prioridade até que a banda
determinística atual tenha uma justificativa de distribuição real); e ausência de Reverse DCF
(item do pedido — barato de adicionar sobre `dcf.py`, mas é uma funcionalidade nova, não uma
correção de algo que já deveria existir).

---

## Rastreabilidade

- Código lido (completo): `data/coordenador_central/dcf.py`,
  `data/coordenador_central/dcf_operacional.py`, `data/coordenador_central/modelagem.py`,
  `data/coordenador_central/premissas_automaticas.py`,
  `data/coordenador_central/valuation_setorial.py`; trechos relevantes de
  `data/coordenador_central/consolidacao.py` (`consolidar`, linhas 532-731) e `config.py`
  (linhas 390-539, constantes de WACC/ERP/crescimento); `data/prices.py:_calcular_beta`
  (linhas 511-537); `ui/dcf_operacional.py`, `ui/coordenador_tab.py`, `ui/analises_tab.py`,
  `ui/visao_360_tab.py` (pontos de exibição de valor terminal/sensibilidade/valor esperado).
- Busca por ausência (confirmada por `git grep`, não suposta): "reverse" (DCF), "monte carlo"/
  "montecarlo", "múltiplo de saída"/"exit multiple", "EMBI"/"risco_pais"/"country risk",
  "pct_terminal"/"percentual_terminal"/razão `valor_presente_terminal`/`valor_empresa`.
- Commits inspecionados: `a37c5f7`/#373, `d768dae`/#377, `6c2ce5c`/#378, `8ec5fda`/#380,
  `e5ded7a`/#413, `bd1be01`/#415, `e38c3e8`/#418, `c02ef20`/#421, `e0230f7`/#422, `a296df2`/#423,
  `d704ecb`/#425, `06a7cf5`/#431, `3fc68f9`/#437.
- Documentos de auditoria anteriores lidos por completo (não remedidos):
  `docs/auditoria-valuation-autonomo-cenarios-20261130.md`,
  `docs/auditoria-pvp-gordon-bancos-20261207.md`,
  `docs/investigacao-ke-via-research-20261207.md`,
  `docs/auditoria-fallback-pl-setorial-20261208.md`,
  `docs/auditoria-valuation-integridade-20261210.md`,
  `docs/validacao-pos-merge-20261211.md`.

Nenhuma linha de código de produção foi alterada nesta missão — só este documento é a adição ao
repositório. Nenhuma chamada de rede/DB foi feita (todas as perguntas do briefing eram respondíveis
por leitura de código ou já estavam quantificadas com dado real pelos documentos citados).

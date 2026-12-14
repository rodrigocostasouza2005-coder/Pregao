# Investigação: RAIL3 e preço-alvo negativo no DCF operacional (CAPEX estrutural)

**Data:** 2026-12-14
**Escopo:** SÓ investigação — zero implementação. Nenhuma linha de `dcf_operacional.py`/`premissas_operacional.py` foi tocada nesta missão. Todas as chamadas abaixo usaram rede/DB reais (`.venv` do projeto, `secrets.toml` real), nunca dado simulado.
**Gatilho:** PR #450 (mergeada) — RAIL3 recebe preço-alvo **-R$ 12,07** do DCF operacional automático (PR #448, `data/coordenador_central/premissas_operacional.py:montar_premissas_dcf_operacional` + `data/coordenador_central/dcf_operacional.py:calcular_dcf_operacional`) em vez de bloqueio.

**Regra reiterada (não mexida aqui):** a metodologia de taxa de desconto (Ke puro como aproximação de WACC, tanto pra FCFF quanto pro FCFE-proxy do motor agregado) continua documentada como limitação conhecida, não resolvida nesta investigação — `metodo_wacc = "KE_SOBRE_FCFF_DIVIDA_REAL"` nunca é tratado abaixo como se fosse um WACC completo.

## Resumo executivo (a conclusão muda o diagnóstico original)

A hipótese de partida era "CAPEX estruturalmente acima de EBIT+D&A causa FCF negativo nos 5 anos, que propaga pro valor da firma". **O dado real não confirma esse mecanismo.** Rodando o motor operacional de verdade pra RAIL3 (rede real, `.venv` do projeto):

- O FCF projetado é **positivo em todos os 5 anos** (R$ 83,7 milhões a R$ 410,3 milhões) — nunca vira negativo.
- O valor da firma (`valor_empresa`) sai positivo, só que **minúsculo**: R$ 2,16 bilhões.
- O preço-alvo só fica negativo porque esse valor da firma minúsculo é **menor que a dívida líquida real** da empresa (R$ 24,56 bilhões) — `valor_patrimonio = 2,16bi − 24,56bi = -R$ 22,4 bilhões`, e isso dividido pelas ações dá o -R$ 12,07.

Ou seja: o problema real não é "FCF negativo por causa de CAPEX alto" — é **"FCF positivo mas fino demais pra cobrir uma dívida líquida real grande, descontado a um Ke alto"**. CAPEX estruturalmente alto é a causa de o FCF ser fino (não negativo); a dívida líquida real (que só o motor operacional subtrai — o agregado zera) e o Ke de ~19% (aproximação, não WACC completo) são os dois fatores que transformam "FCF fino" em "patrimônio negativo". Isso muda a proposta de guard: ver seção final.

## 1. CAPEX histórico do RAIL3 vs. EBIT+D&A (dado real, ano a ano)

Fonte: `data.prices.obter_historico_financeiro_anual("RAIL3")` (yfinance income_stmt/cashflow), 4 exercícios anuais disponíveis (2022-2025).

| Ano | Receita (R$ mi) | EBIT (R$ mi) | D&A (R$ mi) | EBIT+D&A (R$ mi) | CAPEX (R$ mi) | CAPEX ÷ (EBIT+D&A) | CAPEX ÷ Receita |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2022 | 9.841,5 | 3.148,3 | 1.966,9 | 5.115,3 | 2.717,7 | **0,531** | 27,6% |
| 2023 | 10.937,7 | 4.050,9 | 2.175,8 | 6.226,8 | 3.689,9 | **0,593** | 33,7% |
| 2024 | 13.936,4 | 2.656,7 | 2.303,4 | 4.960,1 | 5.492,7 | **1,107** | 39,4% |
| 2025 | 13.847,8 | 4.251,8 | 2.213,3 | 6.465,2 | 6.096,3 | **0,943** | 44,0% |

**Confirmação parcial, não total, da premissa:** CAPEX só excede EBIT+D&A em **1 dos 4 anos** (2024, por 10,7%) — em 2025 fica logo abaixo (94,3%), e em 2022-2023 fica bem abaixo (53-59%). **Não há consumo de caixa operacional líquido sustentado nos 4 anos** no sentido estrito pedido (CAPEX > EBIT+D&A todo ano). O que É real e consistente: **CAPEX/Receita sobe em TODOS os 4 anos** (27,6% → 33,7% → 39,4% → 44,0%) — uma tendência de alta real, monotônica, não um ano atípico.

## 2. É recorrente ou concentrado? A tendência é de ALTA, não de queda

A série de CAPEX/Receita (seção 1) é crescente nos 4 anos disponíveis, sem nenhum sinal real de desaceleração no período coberto. Isso tem duas implicações:

- **Não é um evento isolado de 1 ano** — é uma trajetória de 4 anos.
- **O dado real disponível não sustenta a narrativa "ciclo temporário que já está terminando"** — se qualquer coisa, a tendência observada é de CAPEX subindo, não descendo. Qualquer afirmação de que esse CAPEX vai cair nos próximos anos seria uma expectativa inventada, não um fato medido (violaria a regra do Rodrigo de nunca aproximar o que não foi medido). `research_premissas` (guidance real de casas de research) está vazia, como já confirmado na investigação de 2026-12-07 — não há como confirmar/negar um plano de redução de CAPEX da própria Rumo com dado estruturado do projeto hoje.

## 3. Outras empresas com padrão semelhante (amostra real, 15 tickers de setores capital-intensivos)

Rodado `obter_historico_financeiro_anual` real para candidatos de `config.IBOVESPA_SETORES` em Transporte/Logística, Energia Elétrica, Saneamento e Telecom:

| Ticker | Setor | CAPEX÷(EBIT+D&A) — min / max (4 anos) | CAPEX÷Receita — min / max |
|---|---|---:|---:|
| **RAIL3** | Transporte (ferrovia) | 0,531 / **1,107** | 27,6% / 44,0% |
| **ECOR3** | Transporte (rodovia) | 0,877 / **1,442** | 37,3% / 57,1% |
| VAMO3 | Transporte (locação de frota) | 0,009 / 0,043 | 0,7% / 3,3% |
| ARML3 | Transporte (locação de equipamento) | 0,00001 / 0,012 | ~0% / 0,7% |
| MILS3 | Transporte (locação de equipamento) | 0,052 / 0,114 | 2,6% / 5,6% |
| EQTL3 | Energia Elétrica | 0,004 / 0,627 | 0,08% / 17,1% |
| CPFE3 | Energia Elétrica | 0,002 / 0,056 | 0,05% / 1,8% |
| EGIE3 | Energia Elétrica | 0,237 / 0,776 | 13,6% / 59,2%* |
| TAEE11 | Energia Elétrica (transmissão) | 0,016 / 0,076 | 0,9% / 6,8% |
| ISAE4 | Energia Elétrica (transmissão) | 0,009 / 0,011 | 0,5% / 0,7% |
| SBSP3 | Saneamento | 0,009 / 0,791 | 0,3% / 33,6% |
| SAPR11 | Saneamento | 0,606 / 0,741 | 27,9% / 36,3% |
| CSMG3 | Saneamento | 0,149 / 0,252 | 4,7% / 9,7% |
| VIVT3 | Telecom | 0,411 / 0,555 | 11,5% / 14,6% |
| TIMS3 | Telecom | 0,326 / 0,467 | 11,3% / 15,9% |

\* EGIE3 2024 tem 1 ano de CAPEX/Receita de 59,2% (expansão pontual de geração) sem repetir nos outros 3 anos — comportamento de "ano atípico", diferente do padrão sustentado de RAIL3/ECOR3.

**Achado:** só **RAIL3 e ECOR3** (as duas concessões ferroviária/rodoviária da amostra) cruzam CAPEX > EBIT+D&A em mais de 1 ano — e ECOR3 é o caso mais extremo (3 de 4 anos, chegando a 1,44×). Saneamento (SAPR11, SBSP3) tem CAPEX/Receita alto (27-36%) mas nunca cruza CAPEX > EBIT+D&A de forma sustentada. Energia elétrica e telecom, apesar de também intensivos em capital, ficam folgadamente abaixo de 1,0 em todos os anos da amostra. **O padrão não é "setor capital-intensivo genérico" — é específico de concessão de infraestrutura de transporte (ferrovia/rodovia) com fase pesada de expansão**, pelo menos nesta amostra de 15 tickers.

## 4. Impacto real no FCF/FCFF/FCFE/valuation — onde exatamente o número vira negativo

Rodado o pipeline real completo (`data.radar.linha_valuation` → `premissas_automaticas.montar_premissas_dcf` → `premissas_operacional.montar_premissas_dcf_operacional` → `dcf_operacional.calcular_dcf_operacional`) pra RAIL3, com Ke/g reais (reaproveitados do motor agregado, não recalculados):

- Ke (rotulado `KE_SOBRE_FCFF_DIVIDA_REAL`, aproximação — ver regra reiterada acima): **18,997% a.a.**
- g terminal: **6,899%**
- Vetores (medianas reais, histórico 2022-2025): margem EBIT **31,35%**, D&A/receita **18,21%**, CAPEX/receita **36,57%**, capital de giro incremental **38,70%** da variação de receita, alíquota efetiva **27,31%**.
- **FCF projetado (nunca negativo):** Ano 1: R$ 83,7 mi · Ano 2: R$ 149,0 mi · Ano 3: R$ 225,5 mi · Ano 4: R$ 313,0 mi · Ano 5: R$ 410,4 mi.
- Margem de FCF sobre receita projetada: **0,54% a 1,92%** — positiva, mas muito fina. Por quê tão fina: NOPAT (31,35% × (1−27,31%) = 22,8% da receita) + D&A (18,2%) − CAPEX (36,6%) deixa só **~4,4% da receita** antes do capital de giro; o capital de giro incremental (38,7% do crescimento de receita) consome quase todo esse resíduo (ex.: Ano 1, R$ 596,9 mi consumidos de um resíduo de R$ 680,7 mi).
- Valor terminal: `fcf_terminal_base` R$ 410,4 mi × (1+6,90%) = R$ 438,6 mi → VT = R$ 3,63 bi → VP do terminal R$ 1,52 bi.
- **Valor da firma** (`valor_empresa` = VP dos 5 fluxos R$ 637,5 mi + VP terminal R$ 1,52 bi) = **R$ 2,157 bilhões**.
- Dívida líquida real (yfinance, `data/prices.py`): **R$ 24,562 bilhões** — 87% do valor de mercado atual (R$ 28,2 bi) da empresa.
- **Valor de patrimônio** = R$ 2,157 bi − R$ 24,562 bi = **-R$ 22,405 bilhões** → preço-alvo = -R$ 22,405bi ÷ 1,857bi ações = **-R$ 12,07**.

**Equivalente FCFE/motor agregado:** o motor agregado trata o FCF (yfinance, TTM) como proxy de FCFE e zera a dívida. Pra RAIL3, esse `fcf_base` real é **-R$ 1,461 bilhão (negativo)** — e o guard próprio do motor agregado (`data/coordenador_central/dcf.py:calcular_dcf`, linha "`fcf <= 0` → motivo 'FCF normalizado e número de ações precisam ser positivos'") **já bloqueia RAIL3 antes de calcular preço nenhum**. Confirmado rodando `dcf.calcular_dcf` real: `disponivel=False`.

**Isso responde a pergunta "é específico do FCFF bottom-up ou afeta qualquer abordagem?":** é específico de **subtrair dívida líquida real de um valor da firma** (qualquer metodologia que faça isso herda o risco) — não é específico da mecânica de projeção bottom-up em si. O motor agregado nunca passa por esse problema **porque zera a dívida por construção** (decisão metodológica documentada, não imunidade real a alavancagem) — e, nesse caso específico, nem chega a isso porque o próprio FCF-TTM observado já é negativo. **Os dois motores, por caminhos diferentes, concordam que RAIL3 tem um problema real de geração de caixa frente à sua estrutura de capital** — não é um motor "certo" e outro "errado".

## 5. Os 3 cenários — o que o dado real sustenta e o que não sustenta

- **Ciclo de investimento/expansão (CAPEX temporário, expectativa real de queda):** **não confirmável com dado real disponível.** A série histórica (seção 2) mostra CAPEX/receita SUBINDO nos 4 anos, não caindo — o oposto do que essa hipótese precisaria pra ser sustentada por dado medido. `research_premissas` (guidance de casas) está vazia (confirmado 2026-12-07). Afirmar "é temporário" hoje seria inventar uma expectativa, não medir uma.
- **Manutenção estrutural sustentável (CAPEX alto mas o ciclo de caixa fecha):** **parcialmente sustentado.** Pelos próprios números do modelo (seção 4), o FCF é positivo todo ano, mesmo com CAPEX na mediana histórica aplicada constante — ou seja, mesmo no desenho atual (sem nenhum fade), a operação "fecha a conta" sozinha, só que com margem muito fina. O problema não está em o FCF ser insustentável — está em esse FCF fino não ser suficiente para cobrir o serviço implícito de uma dívida líquida grande quando descontado a Ke alto.
- **Inconsistência de dado (guard PETR4 — receita vs. EBITDA):** **não encontrada.** O guard já existente (`ebitda_fundamentos > receita_base` em `premissas_operacional.py`) não dispara para RAIL3: EBITDA reportado (R$ 7,38 bi) é bem menor que a receita do histórico (R$ 13,85 bi) — consistente, nenhum sinal de escala errada como o caso PETR4.

**Conclusão da seção:** nenhum dos 3 cenários descreve bem o que está realmente acontecendo. O CAPEX alto é real e consistente (não é erro de dado), não está confirmadamente em queda (não é "ciclo temporário" comprovável), e a operação gera caixa positivo mesmo assim (não é "insustentável" no sentido de queimar caixa). **A causa real do preço-alvo negativo é mecânica, não uma escolha entre os 3 cenários:** FCF fino (efeito do CAPEX alto) × dívida líquida real grande × Ke alto (aproximação já conhecida) = patrimônio negativo. Rodrigo pediu para não mascarar a causa — essa é a causa real, e tentar encaixar RAIL3 em um dos 3 cenários acima seria uma diferenciação que o dado não sustenta.

## 6. Amostra completa — quantos tickers realmente produzem patrimônio negativo (não só razão CAPEX parecida)

Rodado o pipeline real completo (fundamentos reais → Ke/g reais → DCF operacional real) para os 15 tickers da amostra:

| Ticker | Valor da firma (R$ bi) | Dívida líquida real (R$ bi) | Valor firma ÷ Dívida líquida | Resultado |
|---|---:|---:|---:|---|
| **RAIL3** | 2,16 | 24,56 | **0,09×** | **Patrimônio negativo (-R$ 22,4bi) → preço -R$ 12,07** |
| ECOR3 | — | 25,21 | — | Já bloqueado pelo guard existente (`FCF terminal` ≤ 0) |
| SBSP3 | 47,13 | 37,25 | 1,27× | Positivo (R$ 2,80/ação) |
| VAMO3 | 18,26 | 11,98 | 1,53× | Positivo (R$ 5,15/ação) |
| CSMG3 | 17,56 | 8,22 | 2,14× | Positivo (R$ 24,63/ação) |
| SAPR11 | 5,23 | 2,42 | 2,16× | Positivo (R$ 9,28/ação) |
| CPFE3 | 86,44 | 33,79 | 2,56× | Positivo (R$ 45,69/ação) |
| EGIE3 | 46,04 | 26,14 | 1,76× | Positivo (R$ 14,05/ação) |
| TAEE11 | 45,78 | 13,25 | 3,45× | Positivo (R$ 31,47/ação) |
| ISAE4 | 114,53 | 16,84 | 6,80× | Positivo (R$ 138,90/ação) |
| TIMS3 | 86,67 | 10,57 | 8,20× | Positivo (R$ 32,02/ação) |
| MILS3 | 12,35 | 1,17 | 10,53× | Positivo (R$ 49,02/ação) |
| ARML3 / EQTL3 / VIVT3 | — | — | — | Bloqueados antes (ROE sustentável negativo — payout > 100%, motivo não relacionado a CAPEX) |

**RAIL3 é o único caso da amostra de 15 onde o valor da firma cobre menos de 1× a dívida líquida real** — o segundo mais próximo (SBSP3) ainda cobre 1,27×, 14× mais folga que RAIL3. Isso é evidência real de que o problema é raro e específico, não um padrão amplo que vá quebrar o motor pra qualquer empresa capital-intensiva.

## 7. Proposta de guard (NÃO implementada — aguardando aprovação do Rodrigo)

**Critério objetivo proposto:** em `data/coordenador_central/dcf_operacional.py:calcular_dcf_operacional`, depois de calcular `valor_empresa` e antes de dividir por `acoes`, checar `patrimonio = valor_empresa - divida_liquida`. Se `patrimonio <= 0`, bloquear em vez de calcular `alvo = patrimonio / acoes`.

**Por que esse critério e não um limiar de CAPEX/receita ou CAPEX/EBIT+D&A:**
- Qualquer limiar percentual de CAPEX (ex.: "CAPEX/receita > 35%") seria arbitrário — a seção 3 mostra SAPR11 em 27-36% e EGIE3 pontualmente em 59% sem produzir patrimônio negativo; a seção 1 mostra RAIL3 cruzando CAPEX>EBIT+D&A em só 1 de 4 anos. Nenhum desses números isola corretamente RAIL3 sem também capturar (ou deixar escapar) outros casos da amostra.
- `patrimonio <= 0` **não é um limiar arbitrário** — é a restrição econômica real: responsabilidade limitada do acionista nunca permite valor de patrimônio negativo. Qualquer DCF que chegue lá está reportando um artefato de modelo, não um preço. A seção 6 mostra que esse corte isola exatamente RAIL3 (0,09×) de todo o resto da amostra (mínimo 1,27× nos demais) — sem precisar escolher um número de corte.
- É honesto sobre o limite do dado disponível: **não tenta fingir que dá pra diferenciar "ciclo de expansão" de "manutenção estrutural"** (seção 5 mostrou que o dado real não sustenta essa diferenciação com confiança) — bloqueia pela razão mecânica real, que é verificável e específica.

**Texto de motivo proposto** (específico, cita os números reais do ticker — não "CAPEX alto"):

> "DCF operacional (FCFF bottom-up) projeta valor da firma de R$ {valor_empresa:,.0f} — menor que a dívida líquida real (R$ {divida_liquida:,.0f}, yfinance). Resultaria em valor de patrimônio negativo (R$ {patrimonio:,.0f}), que não existe economicamente (responsabilidade limitada dos acionistas). Causa real: CAPEX histórico consistentemente elevado (mediana {capex_sobre_receita:.1%} da receita nos últimos {n} exercícios) deixa a margem de fluxo de caixa operacional muito fina mesmo nos próprios vetores calculados na mediana histórica (sem nenhuma premissa inventada); descontado ao Ke de {wacc:.1%} (aproximação de WACC já documentada como limitação conhecida — não resolvida aqui), o valor presente dos fluxos não cobre a dívida líquida real da empresa. Preço-alvo não calculado em vez de apresentar um valor estruturalmente negativo sem significado econômico."

**Classificação do bloqueio:** `tipo_bloqueio = "REJEICAO_MODELO"` (mesma categoria já usada em `premissas_automaticas.py` para ROE sustentável negativo — não é "dado ausente", é o modelo rejeitando um resultado inválido com os dados que tem). Exigiria adicionar o campo `tipo_bloqueio` ao retorno de `calcular_dcf_operacional` (hoje a função só retorna `motivo`, não `tipo_bloqueio` — `_anexar_dcf_operacional` em `fluxos.py` precisaria propagar esse campo novo, mesmo padrão que já usa para `premissas_op`).

**Risco residual explícito (nenhuma diferenciação forçada):** este guard bloqueia RAIL3 mesmo que o CAPEX dela seja, de fato, uma fase de expansão genuína que vai se normalizar (não dá pra confirmar nem negar isso com o dado disponível hoje — seção 5). Isso significa que, se/quando a Rumo publicar guidance real de desaceleração de CAPEX (ou quando o histórico anual passar a mostrar queda real, não inventada), o bloqueio se resolveria sozinho nos próximos exercícios — sem precisar de uma lógica de "detecção de ciclo" que o dado de hoje não sustenta com confiança. Prefere-se bloquear com motivo claro e específico a fingir uma diferenciação de cenário que não é real.

**Abrangência:** o guard é geral (não é um caso especial para RAIL3/ferrovias) — qualquer ticker que caia em `patrimonio <= 0` no motor operacional seria bloqueado pelo mesmo motivo. A seção 6 mostra que isso hoje só afeta RAIL3 na amostra testada.

# Auditoria — motor de valuation autônomo em 3 cenários (Bear/Base/Bull) para o Comitê

**Missão:** só auditoria + plano, zero código novo. Pedido do Rodrigo: transformar o motor de
valuation do Comitê numa "equipe de agentes" que pesquisa, debate e constrói autonomamente 3
cenários completos por empresa (Bear/Base/Bull), com probabilidades justificadas, valor esperado
ponderado, sensibilidade, nível de confiança separado do upside, e nunca pede nada ao usuário.

**Como este documento foi feito:** lendo o código real (não supondo) de
`data/coordenador_central/*.py`, `data/radar.py`, `data/research/*`, `ui/coordenador_tab.py`,
`ui/visao_360_tab.py` e `config.py`, mais execução real (`analisar_ticker`, rede real — yfinance,
CVM, Supabase, curva ANBIMA, Focus/BC — sem mock) para BPAC11 e 4 tickers extras. Nenhuma
estimativa neste documento é hipótese sobre código não lido.

**Contexto imediato:** as PRs #372 e #373 (mergeadas em 2026-11-29) já mudaram boa parte do que
este pedido descreve como lacuna. #373 criou `premissas_automaticas.py` (CAPM + crescimento
sustentável, zero input do usuário). #372 corrigiu integridade do consolidado (origem do preço-alvo,
confiança qualificada, divergência entre analistas do Comitê). Resultado prático: o pedido do
Rodrigo, embora grande, tem menos "zero a construir" do que parece — ver seção 1.

---

## 1. O que já existe de verdade (por peça do pedido)

### 1.1 "Nunca pedir premissa ao usuário" — JÁ IMPLEMENTADO (PR #373), com 1 limitação documentada

`data/coordenador_central/premissas_automaticas.py` monta WACC/Ke, g_terminal e as 3 bandas de
cenário 100% a partir de dado real já coletado:

- Rf: vértice de 5 anos da curva prefixada ANBIMA (`_rf_5anos`, linhas 122-160, via `data/macro.py:obter_curva_pre`).
- Beta: já calculado em `data/prices.py:_calcular_beta`, só lido de `fundamentos["beta"]`.
- ERP: `config.ERP_BRASIL = 0.0730` (Damodaran, constante fixa aprovada por Rodrigo, `config.py:348-351`).
- Ke = Rf + beta × ERP (CAPM puro, `_ke_capm`, linha 180).
- g sustentável: `g_roe = ROE × (1 − payout)`, travado por teto macro = Focus IPCA (ano seguinte) +
  `config.CRESCIMENTO_REAL_TETO_PADRAO = 0.015` (`_g_sustentavel`, linhas 186-206).
- Cenários otimista/pessimista = `g_base ± config.BANDA_CENARIOS_G_PP` (0.01 = 1 p.p.).

Chamado de `data/coordenador_central/fluxos.py:_anexar_premissas_dcf` (linha 128) **sempre** que
`premissas_usuario is None` — que é o caminho real de `jobs/comite_noturno.py` (nunca passa
`premissas_dcf`) e da UI quando o analista não digita nada. Confirmado real: o job noturno nunca
teve outra fonte de premissa antes desta PR.

**Limitação já documentada na própria PR #373 (não uma omissão deste pedido):** WACC completo
(com Kd real) foi "investigado e descartado" — a conta CVM 3.06 (Resultado Financeiro) não é
mapeada em `data/earnings/cvm_dre.py:CONTAS_DRE`, então o módulo usa **Ke puro** como taxa de
desconto e trata `fcf_base` como proxy de FCFE (`divida_liquida` fixada em 0.0). A decisão é
rotulada explicitamente (`metodo_wacc = "KE_PURO_FCFE_APROXIMADO"`), nunca escondida como um WACC
completo. Isso é uma simplificação metodológica real, não um bug — mas é uma limitação que o
pedido do Rodrigo (que fala em "WACC" genérico) deveria conhecer antes de pedir mais rigor aqui.

### 1.2 DCF com "3 cenários" — JÁ EXISTE, mas é mais fraco do que a leitura usual da palavra

`data/coordenador_central/dcf.py:calcular_dcf` (linhas 86-121) já devolve
`cenarios = {"otimista", "base", "pessimista"}`. **Seja crítico aqui, como o pedido exige:**
os 3 cenários usam o **MESMO WACC e o MESMO g_terminal** — só `crescimento_fcf_{cenario}` varia,
e por uma banda fixa e simétrica (±1 p.p., `config.BANDA_CENARIOS_G_PP`), não por premissa
própria de cada cenário. Isso **não é** "cada cenário com modelo próprio" como o pedido do
Rodrigo descreve — é uma banda de sensibilidade de 1 variável em torno de um cenário-base único.
Validado com dado real: PETR4 (teste desta auditoria, seção 3) mostrou
`crescimento_fcf_otimista=0.07766`, `crescimento_fcf_base=0.06766`, `crescimento_fcf_pessimista=0.05766`
— exatamente base ± 0.01, com `wacc=0.18638` e `g_terminal=0.06766` idênticos nos 3.

O mesmo vale para o modelo setorial (`valuation_setorial.py` → `modelagem.py:_cenarios_pvp_gordon`,
linhas 25-51): só `g` varia ± banda; ROE e Ke ficam fixos nos 3 cenários. Confirmado com BBSE3
(seção 3): `pessimista/base/otimista` têm o mesmo ROE=0.6975 e Ke=0.1691, variando só `g` entre
0.0120 e 0.0320.

**Sensibilidade (`calcular_sensibilidade_dcf`, `dcf.py:137-191`) já existe de verdade** — matriz
5×5 de WACC × crescimento sobre o cenário-base, calculada chamando `calcular_dcf` 25 vezes com
variações. Já é renderizada em `ui/coordenador_tab.py` (parecer completo do Model Builder, linha
~1062, e no parecer do Valuation Reviewer, linha ~1213) como tabela. **Não existe para o P/VP
Gordon** (não há WACC nesse método — ausência estrutural, marcada como `sensibilidade: None`
explícito em `modelagem.py:88`, nunca tratada como falha pelo Valuation Reviewer,
`modelagem.py:137`).

### 1.3 Modelo setorial para banco/seguradora — JÁ EXISTE (achado real de BBSE3, PR #372)

`data/coordenador_central/valuation_setorial.py` implementa P/VP justificado de Gordon
(`(ROE − g) / (Ke − g) × VPA`) para qualquer setor que bata em `_TERMOS_FINANCEIRO` (banco,
seguro, seguridade, previdência, insurance, bank, financial services, capital markets, asset
management, resseguro — linha 57-61). `metodo_adequado()` decide e justifica a escolha; o
despachante (`montar_premissas_automaticas`) e o Model Builder (`modelagem.py:modelar_empresa`,
linha 63) já escolhem o motor certo pela chave reservada `_metodo`.

### 1.4 Quem são os "agentes" de fato (nomes reais, não os do pedido)

`data/coordenador_central/registro.py` (REGISTRO, linhas 305-406) + `pareceres.py` (`IDS_ANALISTAS_COMITE`,
linha 24) são o catálogo real. Mapeamento contra os papéis que o pedido do Rodrigo descreve:

| Papel pedido pelo Rodrigo | Equivalente real no PREGÃO | Onde |
|---|---|---|
| Research Agent | `market_researcher` (parecer) + especialistas `comparador`/`memoria_research`/`noticias` | `pareceres.py:_parecer_market`, `registro.py` |
| Assumption Builder | `premissas_automaticas.py` (não é um "analista" no parecer — é infraestrutura compartilhada chamada antes de tudo) | `fluxos.py:_anexar_premissas_dcf` |
| Fundamental Analyst | `earnings_reviewer` (DRE/balanço/DFC trimestral da CVM) | `pareceres.py:_parecer_earnings` |
| Macro Analyst | Não existe como analista com parecer próprio — macro (Rf/IPCA) é consumido *dentro* de `premissas_automaticas.py`, nunca aparece como um especialista com tese/recomendação | — |
| Bear Case Analyst | **Não existe.** Ver lacuna 2.1 | — |
| Valuation Reviewer | `valuation_reviewer` — **já existe com esse nome exato** | `modelagem.py:revisar_valuation` |
| Model Builder | `model_builder` — **já existe com esse nome exato** | `modelagem.py:modelar_empresa` |
| Committee / Consolidação | `consolidacao.py:consolidar` — determinístico, 8 seções fixas | `consolidacao.py` |

Achado importante: **"Valuation Reviewer" e "Model Builder" já existem com exatamente os nomes
que o pedido do Rodrigo usa**, e já cumprem papéis equivalentes (ainda que mais limitados — o
Reviewer audita coerência/rastreabilidade, não re-executa com premissas alternativas nem reprova
"modelo malfeito" em sentido investigativo profundo).

### 1.5 Debate entre especialistas — embrião real, mas passivo (não adversarial)

`consolidacao.py:_divergencia_entre_analistas_comite` (linhas 186-210) já compara recomendação
dos especialistas do Comitê entre si (não contra fonte externa), com atribuição nominal
(`{"market_researcher": "COMPRA", "valuation_comparables": "VENDA"}`) e um resumo textual. Isso
**rebaixa confiança automaticamente** quando há divergência (`_confianca`, linha 318: ALTA → MEDIA).

`sintese_ia.py` (opt-in, Groq) é uma camada de IA real que **explica em prosa** essa divergência
já calculada — mas o próprio prompt do sistema proíbe explicitamente a IA de "decidir quem está
certo" ou "emitir recomendação própria" (linhas 53-61). **Isso é uma secretária de ata, não um
debate.** Não existe nenhum especialista cujo papel seja **gerar uma posição contrária
deliberada** (tentar derrubar a tese, nos termos do Rodrigo) — ver lacuna 2.2.

### 1.6 Confiança separada do upside — JÁ IMPLEMENTADO E JÁ É O PONTO MAIS MADURO DO PEDIDO

`consolidacao.py:_confianca` (categórica: ALTA/MEDIA/BAIXA/INSUFICIENTE, nunca um número de
probabilidade não calibrado — proibição explícita documentada na linha 285) mede **proporção de
especialistas com evidência real**, e é **rebaixada deterministicamente** quando os especialistas
do Comitê divergem entre si (linha 318-323). `_qualificar_confianca` (linhas 383-454) vai além do
que o pedido original pede: expõe DUAS confianças com nomes claros (`categoria` vs.
`categoria_score_quantitativo`), diz qual é mais rigorosa (`categoria_mais_exigente`), lista
`limitacoes` estruturadas (ex.: "nenhum modelo de valor próprio rodou") e `dimensoes_nao_avaliadas`.
Isso é estritamente mais do que "um indicador de confiabilidade do valuation separado do upside"
— o pedido do Rodrigo aqui é majoritariamente **já atendido**, inclusive com os dois casos reais
(BBSE3) que motivaram a PR #372 documentados no próprio código como regressão coberta por teste.

### 1.7 Valuation por múltiplos / comparáveis — JÁ EXISTE, dois caminhos reais

- `data/radar.py:comparaveis_setor` (linhas 356-402): mediana de P/L, P/VP e dividend yield entre
  pares do mesmo setor (`config.IBOVESPA_SETORES`), com `minimo_pares=3` e `motivo` explícito
  quando a amostra é insuficiente.
- `pareceres.py:_parecer_valuation` (linhas 272-400): usa isso para uma "estimativa mecânica por
  P/L setorial" (preço atual × P/L mediano do setor ÷ P/L atual) **quando o DCF não está
  disponível** — rotulado explicitamente como não-DCF, nunca escondido (`preco_alvo_rotulo`).
  Também agrega consenso de research (mediana dos preços-alvo publicados pelas casas,
  `_pareceres_research`), sempre atribuído à casa, nunca apresentado como target próprio.

### 1.8 Onde o preço justo é armazenado

`sql/coordenador_central.sql` → tabelas `coordenador_analises` (coluna `resultado` jsonb — o
consolidado inteiro, incluindo `sinal_comite`) e `coordenador_especialistas_execucoes`
(telemetria por especialista). `persistencia.py:concluir_analise` (linha 139) grava o payload
completo com fallback mínimo se o UPDATE grande falhar (linha 144-185) — convenção madura de
nunca deixar uma análise travada em `EM_ANDAMENTO` sem rastro.

### 1.9 Convenção de fonte/motivo — já é um padrão forte, reaproveitável

`fonte_premissas`/`data_base`/`motivo_bloqueio` (contrato de `dcf.py` e `valuation_setorial.py`),
`origem_divida_liquida`/`fonte_divida_liquida` (`fluxos.py`), e `data/coletores_status.py:registrar_tentativa`
(coletores externos) são o MESMO padrão de rastreabilidade em todo o projeto. Qualquer extensão
("cada premissa com fonte/data/justificativa", pedido do Rodrigo) é uma aplicação direta desse
padrão já maduro — não uma convenção nova a inventar.

### 1.10 Interface atual — já tem "modelos lado a lado" e cenários visuais

`ui/visao_360_tab.py:_render_valuation` (linha 1268) já estrutura a seção em 3 partes (Resumo /
Modelos / Cenários) e já rotula bear/base/bull com esses termos exatos
(`_ROTULO_CENARIO = {"pessimista": "BEAR · PESSIMISTA", "base": "BASE", "otimista": "BULL · OTIMISTA"}`,
linha 1216) — **os rótulos que o pedido do Rodrigo pede já existem na tela**. Modelo (DCF/P-VP
Gordon), P/L setorial e consenso aparecem como referências separadas com potencial próprio
(`precos_referencia`, `consolidacao.py:688-718`). A matriz de sensibilidade **não** é repetida
aqui de propósito (só no parecer detalhado do Comitê, `ui/coordenador_tab.py`), para não duplicar
informação na mesma tela — decisão de UX documentada na própria docstring de `_render_cenarios_dcf`.

---

## 2. Lacunas reais confirmadas (o que genuinamente não existe)

### 2.1 Metodologia dedicada para commodity e growth — NÃO EXISTE (confirmado com dado real)

`config.IBOVESPA_SETORES` tem 21 rótulos de setor distintos. Só um grupo (banco/seguradora, via
`_TERMOS_FINANCEIRO`) sai do DCF genérico. **Mineração e Siderurgia** (VALE3), **Petróleo e Gás**
(PETR4/PETR3), **Agro e Alimentos** e **Papel e Celulose** (todos ciclo de commodity, preço
dependente de ciclo de preço da matéria-prima, não de crescimento perpétuo suave) caem no mesmo
DCF de FCFF que uma elétrica regulada. **Tecnologia** (growth, lucro frequentemente pequeno ou
negativo, reinvestimento agressivo) cai no mesmo crescimento-sustentável-por-ROE que qualquer
outra empresa madura.

O teste real desta auditoria (seção 3) expôs a consequência prática, não hipotética: **VALE3
(commodity) e MGLU3 (varejo/growth-like) ficaram ambos com o DCF bloqueado** porque
`g_roe = ROE × (1 − payout)` saiu **negativo** — em VALE3 porque o payout reportado (508%, efeito
real de distribuição acima do lucro do período) consome mais do que o ROE sustenta; em MGLU3 por
um mecanismo equivalente. O modelo de crescimento sustentável por ROE **não é estruturalmente
adequado** para nenhuma das duas classes de empresa: commodity tem ROE cíclico (alto no topo do
ciclo, não indicativo de "crescimento perpétuo"), growth tem ROE baixo/negativo por desenho
(reinveste tudo), nenhum dos dois é "crescimento sustentável de longo prazo" no sentido em que a
fórmula foi pensada (empresa madura, payout estável). Isso bate exatamente com o que o pedido do
Rodrigo nomeia como lacuna ("ciclo de preço para commodity", "unit economics para growth") — é
real, não suposição.

### 2.2 Nenhum especialista com papel adversarial (Bear Case Analyst) — NÃO EXISTE

A divergência entre analistas (`_divergencia_entre_analistas_comite`) é **emergente e passiva**:
ela só aparece se os especialistas, cada um fazendo seu trabalho normal, por acaso discordarem.
Não existe nenhum especialista cujo **objetivo declarado** seja montar o caso contrário mais forte
possível contra a tese vencedora — testar a tese do jeito que um analista de risco faria, não só
relatar pontos de atenção que já emergiram dos cálculos. `sintese_ia.py` explicitamente **proíbe**
a IA de tomar posição; ela só narra a divergência que já existe. Nenhum módulo tenta ativamente
"derrubar" nada.

### 2.3 Probabilidades por cenário e valor esperado ponderado — NÃO EXISTEM

Nenhum lugar no código atribui probabilidade a pessimista/base/otimista. Os 3 cenários são
apresentados como 3 números equivalentes (ou, na melhor leitura da UI, com "base" destacado
visualmente, `v360-cenario-base`) — nunca como uma distribuição ponderada. Não há
`valor_esperado = Σ(probabilidade_i × preço_alvo_i)` em nenhum motor. Confirma o pedido do
Rodrigo: isso é lacuna real, não reaproveitamento de algo que já existe com outro nome.

### 2.4 "Macro Analyst" como especialista com tese própria — NÃO EXISTE

Rf (curva ANBIMA) e IPCA (Focus/BC) são consumidos goleados dentro de `premissas_automaticas.py`
como insumos numéricos — nunca aparecem como um parecer com tese, recomendação e evidências
citáveis (ex.: "a curva de juros está precificando X, o que muda o custo de capital das empresas
Y"). Não há registro em `IDS_ANALISTAS_COMITE` nem em `pareceres.py` para esse papel.

### 2.5 Transcrições de resultados / apresentações institucionais — NÃO EXISTEM, e provavelmente exigem fonte paga

O pedido do Rodrigo menciona "transcrições de resultados" e "apresentações institucionais" como
insumo de research. Hoje o projeto só lê **documentos estruturados da CVM** (DRE/DFC/balanço,
`data/earnings/cvm_*.py`) e casas de research via scraping de sites públicos (`data/research/*`,
a maioria bloqueada ou frágil — ver 2.6). Transcrição de earnings call e apresentação de RI não
têm fonte estruturada nenhuma no projeto hoje; isso normalmente exige um provedor terceiro
(ex.: AlphaSense, Sentieo, ou raspagem de RI de cada empresa, uma a uma, sem padronização). **Não
é decisão deste documento se isso vale o custo** — ver avisos de risco/escopo (seção 5).

### 2.6 Cobertura de research externo é estruturalmente frágil — limitação pré-existente, não deste pedido

`docs/lacunas-visao-360-20261126.md` já documenta: Genial Analisa **bloqueada** por WAF Akamai
(reconfirmado com rede real em 2026-11-28, dois sintomas: timeout sem bytes / reset HTTP/2), e a
tabela `research_recomendacoes_historico` **não existe em produção** (migration pronta, não
aplicada — depende de aprovação do Rodrigo). O teste desta auditoria (seção 3) reconfirmou os dois
problemas de forma independente, em 2026-11-30: toda chamada a `historico_ticker` falhou com
`PGRST205` (tabela ausente) para os 5 tickers testados. Qualquer plano que dependa de "mais
research de casas" para alimentar o motor de cenários herda essa fragilidade — não é um problema
novo, mas o pedido do Rodrigo (que quer um Research Agent mais robusto) vai tropeçar nela se não
for citado explicitamente.

### 2.7 "Debate" nunca é registrado como artefato estruturado e consultável

Mesmo a divergência que já existe (`entre_analistas_comite`) vive só dentro do payload de UMA
análise — não há histórico consultável de "o Bear derrubou a tese em quais análises anteriores" ou
"o Reviewer reprovou quantos modelos neste ticker ao longo do tempo". `coordenador_analises` grava
o resultado completo por análise, mas não há nenhuma consulta/agregação pensada para "histórico de
debates" — teria que ser construída sobre a tabela existente (dado já lá, consulta nova).

---

## 3. Resultado real do teste (rede real, sem mock — 2026-11-30)

Executado `data.coordenador_central.fluxos.analisar_ticker(ticker)` ponta a ponta (yfinance, CVM,
Supabase, curva ANBIMA, Focus/BC reais) para BPAC11 + 4 tickers extras cobrindo setores
diferentes. `sintese_ia=False` (padrão) — nenhuma chamada a Groq nesta auditoria.

### 3.1 BPAC11 (BTG Pactual, banco de investimento) — caso pedido explicitamente pelo Rodrigo

- Setor: `config.IBOVESPA_SETORES["BPAC11"] = "Bancos"` → método correto escolhido:
  **PVP_GORDON** (`metodo_adequado` classificou certo).
- **Resultado: BLOQUEADO.** Motivo real, não genérico: *"Dado(s) real(is) indisponível(is) para
  montar premissas automáticas do P/VP justificado: payout (payoutRatio)."* — o yfinance não
  reporta `payoutRatio` para BPAC11 (campo ausente, não zero).
- Consequência em cascata: `model_builder` → `disponivel=False`, `recomendacao="INSUFICIENTE"`,
  `cenarios={}` (nenhum dos 3 cenários existe). `sinal_comite["origem_preco_alvo_modelo"]` cai
  para `PL_SETORIAL` (fallback mecânico: preço-alvo R$ 5,33, upside −91,3% — número **não
  confiável como DCF/Gordon**, é só proporção de P/L setorial). Consenso de research também
  ausente (nenhuma casa monitorada publicou preço-alvo para BPAC11 nesta consulta).
  `confianca.categoria = BAIXA`.
- **Isso confirma a suspeita do Rodrigo sobre BPAC11, mas a causa é diferente da de BBSE3.**
  BBSE3 (seguradora, mesma classificação de método) funcionou — ver 3.2. BPAC11 falha por um
  **dado ausente na fonte** (payout), não por limitação metodológica do PVP_GORDON em si. Um
  banco de investimento como BTG tem política de distribuição menos padronizada que uma
  seguradora (buybacks, dividendos extraordinários, JCP variável) e isso provavelmente afeta
  como o yfinance reporta (ou deixa de reportar) `payoutRatio` para esse tipo de instituição —
  hipótese plausível, não confirmada neste teste (exigiria inspecionar o payload bruto do
  yfinance para BPAC11, fora do escopo desta auditoria).

### 3.2 BBSE3 (seguradora) — controle, caso já resolvido pela PR #372

- PVP_GORDON calculado com sucesso: ROE=69,75%, Ke=16,91%, g_base=2,20%, VPA=R$ 6,94.
- 3 cenários presentes: pessimista (R$ 30,29, upside −20,1%), base (R$ 31,88, upside −15,9%),
  otimista (R$ 33,70, upside −11,1%) — confirma que só `g` varia (±1 p.p.), ROE/Ke fixos.
  `sensibilidade = None` (estrutural, correto — não há WACC nesse método).
  `confianca.categoria = BAIXA` mas `categoria_score_quantitativo = MEDIA` (as duas confianças
  divergem entre si, exatamente o comportamento documentado em `_qualificar_confianca`).

### 3.3 PETR4 (Petróleo e Gás — commodity) — DCF_FCFF rodou, mas expõe a lacuna de método

- DCF_FCFF calculado com sucesso: WACC=18,64%, g_terminal=6,77% (valor alto para perpetuidade —
  o teto macro = Focus IPCA + 1,5% real pode estar sendo dominado pelo IPCA projetado no momento
  do teste, não investigado a fundo aqui). 3 cenários: otimista (R$ 79,01, upside +90,1%), base
  (R$ 76,04, upside +83,0%), pessimista (R$ 73,17, upside +76,1%) — upside positivo nos 3 cenários
  inclusive no pessimista, o que é consistente com "banda estreita em torno de um único ponto",
  não com um bear case de verdade (um bear case de petróleo deveria poder incluir queda de preço
  do barril/câmbio, não só um FCF crescendo 1 p.p. mais lento). Sensibilidade disponível = True
  (matriz 5×5 renderizada no parecer do Comitê). `confianca.categoria = MEDIA`,
  `categoria_score_quantitativo = ALTA`.
- Esta é a evidência mais clara de que "3 cenários" hoje não é "3 modelos", é "1 modelo com 1
  parâmetro perturbado" — consistente com o que a seção 1.2 já havia apontado lendo o código.

### 3.4 VALE3 (Mineração e Siderurgia — commodity) — DCF bloqueado por payout real extremo

- `g_roe` saiu negativo: ROE reportado positivo, mas payout reportado em **508,2%** (distribuição
  real — dividendo/JCP/buyback — superior ao lucro do período, efeito plausível em mineradora
  após ciclo de preço favorável com distribuição de caixa acumulado). Bloqueio correto pela regra
  do projeto ("nenhum crescimento perpétuo negativo é estimado"), mas o resultado prático é que
  VALE3 **nunca** teria DCF nesta metodologia em qualquer trimestre com payout > 100% — que é
  comum em mineradoras no topo do ciclo. Cai para PL_SETORIAL (R$ 13,66, upside −76,3%).
  `confianca.categoria = BAIXA`, `categoria_score_quantitativo = ALTA`.

### 3.5 MGLU3 (Varejo — growth-like, alta volatilidade de lucro) — DCF bloqueado, fallback também bloqueado

- `g_roe` negativo por payout (23%) consumir mais do que o ROE marginal sustenta (lucro
  pequeno/instável típico de varejo em reestruturação). **Nem o fallback por P/L setorial
  funcionou** (`preco_alvo_modelo = None` no consolidado) — motivo adicional: nenhuma casa
  monitorada publicou preço-alvo. `metodo_valuation_modelo = None`: esta análise ficaria **sem
  preço justo de nenhum tipo** na tela, só indicadores. `confianca.categoria = BAIXA`.

### 3.6 Achados colaterais do teste (confirmam limitações já documentadas, não novas)

- `research_recomendacoes_historico` ausente em produção (`PGRST205`) em **todas as 5 chamadas**
  — reconfirma `docs/lacunas-visao-360-20261126.md`.
- Falhas intermitentes de rede em `research.store` (versionamento de links, erro 400/`RemoteProtocolError`)
  — tratadas como "ignorado" pelo próprio código (best-effort, não bloqueia a análise); não é uma
  regressão desta auditoria, é o comportamento normal de uma fonte externa instável.

---

## 4. Plano de implementação faseado

Nenhuma fase abaixo foi implementada nesta missão (auditoria pura). Ordem pensada por
dependência técnica real (uma fase usa o que a anterior expôs) e por risco crescente — fases
iniciais são baixo risco/alto valor (expor o que já existe), fases finais tocam cálculo/produto e
exigem decisão explícita do Rodrigo antes de iniciar.

### Fase A — Expor sensibilidade e cenários já calculados, sem código de cálculo novo
**Escopo:** só `ui/visao_360_tab.py` (e talvez `ui/coordenador_tab.py` para reaproveitar o helper
de tabela já existente). Hoje a sensibilidade só aparece no aprofundamento do parecer do Comitê —
decidir com o Rodrigo se ela deveria também aparecer (resumida, ex. 1 linha "variação de ±2 p.p.
WACC muda o preço-alvo em X%") na Visão 360, sem duplicar a tabela completa.
**Risco:** baixo (UI pura, zero mudança de cálculo).
**Dependências:** nenhuma — tudo que essa fase precisa já existe em `calcular_sensibilidade_dcf`.
**PR:** 1 PR único, 1 agente.

### Fase B — Probabilidade justificada por cenário + valor esperado ponderado
**Escopo:** novo campo (não um motor novo) em algum lugar de `modelagem.py` ou um módulo irmão
pequeno — decidir se a probabilidade é: (i) fixa por heurística documentada (ex.: 25/50/25,
mesma banda simétrica que já existe para `g`, mas pelo menos nomeada como tal), ou (ii) derivada
de algo real (ex.: dispersão do consenso de research quando existir, volatilidade histórica do
papel). **Decisão de produto do Rodrigo antes de codar**: "justificada" pode significar coisas
muito diferentes em custo de implementação. Valor esperado ponderado é aritmética trivial
(`Σ probabilidade_i × preço_alvo_i`) uma vez que a probabilidade exista.
**Risco:** médio — toca o contrato de saída do Model Builder (`modelagem.py:modelar_empresa`),
que `pareceres.py`/`consolidacao.py`/ambas as UIs consomem. Precisa de teste de regressão nos 3
arquivos (`tests/test_coordenador_central_consolidacao.py` e equivalentes de `modelagem`/`dcf`).
**Dependências:** nenhuma técnica; depende de decisão de produto (como calcular a probabilidade).
**PR:** cabe em 1 PR, mas precisa de revisão independente (regra 4 do CLAUDE.md — "novo dado
exposto ao usuário").

### Fase C — Metodologia dedicada para commodity e growth
**Escopo:** dois motores novos e pequenos, seguindo o padrão exato de `valuation_setorial.py`
(classificação por setor + motor próprio + "o que isto não faz"): um para ciclo de commodity
(ex.: EV/EBITDA através do ciclo, ou múltiplo normalizado por preço médio histórico da
matéria-prima — decisão técnica a definir com o Rodrigo) e um para growth/unit economics (ex.:
EV/Receita ou um DCF com horizonte mais longo e crescimento decrescente, nunca o
`g_roe = ROE × (1−payout)` que estrutural­mente falha para lucro pequeno/negativo — confirmado na
seção 3.4/3.5). Isso resolve o bloqueio REAL visto com VALE3/MGLU3.
**Risco:** médio-alto — são dois motores de cálculo novos, tocam `premissas_automaticas.py`
(despacho por setor) e `valuation_setorial.py` (ou um módulo irmão). Precisa de validação com
dado real (múltiplos tickers de cada setor) antes de qualquer merge, e revisão independente.
**Dependências:** nenhuma fase anterior é pré-requisito técnico; pode rodar em paralelo com B.
**PR:** recomendo 2 PRs separados (1 por metodologia) — motivos diferentes de bloqueio,
validação diferente, risco de reverter isolado se uma delas não ficar boa.

### Fase D — Especialista Bear Case (papel adversarial registrado)
**Escopo:** um especialista novo no registro (`registro.py`) cujo trabalho declarado é montar o
caso contrário mais forte contra a recomendação vencedora do Comitê — nunca recalcular preço
(usa os mesmos números já calculados pelos outros especialistas), só argumentar com os dados que
pesam contra. Pode ser determinístico (ex.: sempre lista os 3 indicadores mais desfavoráveis +
o cenário pessimista do Model Builder como "o que precisa ser verdade para o bear case vencer")
ou IA real opt-in (seguindo o padrão de `sintese_ia.py`, mas com um prompt que EXPLICITAMENTE
pede para argumentar contra, ao contrário do prompt atual que proíbe tomar posição).
**Risco:** médio — especialista novo precisa de parecer novo em `pareceres.py`, entrada no
`REGISTRO`, e decisão sobre se ele conta ou não para `_divergencia_entre_analistas_comite`
(provavelmente NÃO deveria contar — ele é desenhado pra divergir sempre, contaminaria o cálculo
de confiança por desenho, não por achado real).
**Dependências:** nenhuma técnica; concorre bem com B/C em paralelo.
**PR:** 1 PR, revisão independente obrigatória (especialista novo = "nova lógica" pela regra 4
do CLAUDE.md).

### Fase E — Debate estruturado e consultável (não só divergência crua)
**Escopo:** formalizar o que `_divergencia_entre_analistas_comite` já calcula + o especialista
Bear Case (Fase D) num formato que também fique consultável historicamente — ex.: uma visão sobre
`coordenador_analises` que lista, por ticker, quantas vezes o Bear derrubou/não derrubou a tese
nas últimas N análises. Dado já existe na tabela (jsonb do resultado); isso é consulta/agregação
nova, não coluna nova.
**Risco:** baixo (leitura, sem mudar schema nem cálculo) — mas depende da Fase D já existir
(sem Bear Case, não há o que agregar além da divergência já crua).
**Dependências:** Fase D.
**PR:** 1 PR, baixo risco.

### Fase F — Macro Analyst como parecer próprio (opcional, menor prioridade)
**Escopo:** dar ao Rf/IPCA já consumidos um parecer formal com tese ("a curva de juros hoje
precifica X") em vez de só números dentro de `premissas_automaticas.py`. Valor marginal sobre o
que já existe é mais de transparência/apresentação do que de cálculo novo.
**Risco:** baixo.
**Dependências:** nenhuma.
**PR:** 1 PR, pode ser adiada sem custo (menor prioridade explícita deste plano).

### Ordem recomendada
A → (B e C em paralelo, agentes separados) → D → E → F. A é pré-requisito de nada mas é o menor
risco/maior retorno imediato (zero cálculo novo), por isso primeiro. B e C não dependem uma da
outra. D pode começar a qualquer momento depois de A (não depende de B/C). E depende
estritamente de D. F é independente e de baixa prioridade.

---

## 5. Avisos explícitos de risco/escopo

- **Não criar uma segunda infraestrutura paralela de valuation.** O risco concreto deste pedido,
  lido com a ambição que o Rodrigo descreveu ("equipe de agentes"), é reconstruir do zero algo
  que `registro.py`/`executor.py`/`pareceres.py`/`consolidacao.py` já fazem. Todas as fases do
  plano (seção 4) são extensões do padrão existente (novo especialista no mesmo `REGISTRO`, novo
  motor seguindo o mesmo contrato de `fonte_premissas`/`motivo_bloqueio`), nunca um pipeline novo
  ao lado.
- **Não refazer o que já funciona.** Confiança qualificada (1.6), sensibilidade do DCF (1.2),
  modelo setorial de banco/seguradora (1.3) e premissas automáticas (1.1) já estão prontos e
  testados (PRs #372/#373). Qualquer fase que re-implemente esses pontos em vez de estendê-los é
  retrabalho, não avanço.
- **Saúde dos Dados é frente isolada (regra 8 do CLAUDE.md).** Nenhuma fase deste plano deve
  tocar `data/coletores_status.py` nem a aba Saúde dos Dados, mesmo que a Fase C (commodity/growth)
  precise consumir sinais de qualidade de dado — ela deve LER o que já existe lá, nunca alterar.
- **Nenhuma API paga ou conector comercial novo sem autorização explícita.** O pedido do Rodrigo
  menciona "transcrições de resultados" e "apresentações institucionais" (seção 2.5) — hoje não
  há fonte estruturada nenhuma para isso no projeto, e as alternativas reais (provedor terceiro
  pago, ou raspagem individual de RI de cada empresa sem padronização e com manutenção cara) são
  decisão de produto e de custo, não decisão técnica. **Pergunta explícita para o Rodrigo, não
  escolha deste documento:** vale contratar uma fonte paga para isso, ou o motor de cenários deve
  ficar limitado às fontes já existentes (CVM estruturada + research scraping, ambos já com
  limitações documentadas em 2.6) por ora?
- **Probabilidade "justificada" (Fase B) é decisão de produto, não só de engenharia.** Uma
  probabilidade heurística fixa (ex.: 25/50/25) é fácil e rápida, mas tecnicamente arbitrária —
  o risco é dar uma falsa sensação de rigor estatístico ("probabilidade" sugere calibração) sobre
  um número que, na prática, é tão arbitrário quanto a banda ±1 p.p. que já existe hoje. Vale
  alinhar com o Rodrigo o nível de rigor esperado antes de iniciar a Fase B.
- **Revisão independente obrigatória para D (especialista novo) e qualquer mudança em C (motor de
  cálculo novo)** — regra 4 do CLAUDE.md ("nova lógica, nova integração, novo painel/dado exposto
  ao usuário"). Nenhuma das fases B-F deve ser mergeada sem essa segunda revisão.
- **Merge só com autorização explícita por PR (regra 2 do CLAUDE.md).** Este documento não
  autoriza merge de nada — nem de si mesmo. Cada fase futura abre sua própria PR e aguarda
  aprovação específica do Rodrigo, mesmo que as fases anteriores já tenham sido aprovadas.
- **Validação de produção.** Todo o teste real desta auditoria (seção 3) usou rede real (yfinance,
  CVM, Supabase, curva ANBIMA, Focus/BC) a partir deste worktree isolado, nunca o checkout
  principal do Rodrigo. Nenhuma chamada a Groq foi feita (`sintese_ia=False`, padrão). Nenhum dado
  foi escrito em produção por esta auditoria — `analisar_ticker` grava em `coordenador_analises`
  como qualquer execução real do Comitê (mesma tabela, mesmo padrão de persistência da seção 1.8);
  isso é o comportamento normal do fluxo, não uma escrita deliberada desta missão, e é consistente
  com como qualquer execução real do Comitê (manual ou do job noturno) já opera hoje.

---

## Referências

- `docs/auditoria-comite-20261113.md` — auditoria anterior da arquitetura híbrida determinístico+IA
  do Comitê (roster de especialistas, timeout do executor, camada de síntese opt-in). Este
  documento não repete aquele; cobre um ângulo diferente (motor de valuation multi-cenário).
- `docs/lacunas-visao-360-20261126.md` — lacunas estruturais já documentadas (bloqueio da Genial,
  tabela de histórico ausente, ausência de modelo setorial — este último item já tratado pela
  PR #372, confirmado nesta auditoria).
- PRs #372 (integridade do consolidado) e #373 (premissas automáticas) — base técnica de quase
  tudo que a seção 1 descreve como "já existe".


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


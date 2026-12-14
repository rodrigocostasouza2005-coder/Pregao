# Relatório final — Fase 2: Confiabilidade do Valuation (PREGÃO)

**Período:** 2026-12-11 a 2026-12-14. **Escopo:** 6 PRs (#445–#449 + esta, "validação/fase2-final-
20261214"), todas sobre `data/coordenador_central/*`, `data/prices.py`, `data/research/*` e a aba
Saúde dos Dados. **Ponto de partida:** os 4 documentos de auditoria da Fase 1 (`docs/auditoria-
valuation-institucional-{nucleo-dcf-wacc,multiplos-research,setores-qualidade,agentes-ui-excel}-
20261211.md`), que diagnosticaram sem alterar código. Esta é a entrega final pedida por Rodrigo —
não repete os diagnósticos da Fase 1 em detalhe, só sintetiza o que mudou a partir deles.

---

## 1. Estado anterior do Valuation (antes desta Fase 2)

- **Dois motores de DCF coexistiam sem se comunicar.** O motor agregado (`dcf.py`, 1 linha de FCF
  já líquido, com premissas 100% automáticas desde a Fase "autônomo/cenários", PR #373) é quem
  sempre alimentou Comitê/Visão 360/preço-alvo oficial. O motor operacional (`dcf_operacional.py`,
  projeção bottom-up receita→EBIT→NOPAT→FCF, 5 vetores anuais explícitos) **só existia como
  formulário manual** (`ui/dcf_operacional.py`) — nunca era chamado pelo pipeline automático.
  Nenhum ticker real passava pelos dois motores ao mesmo tempo.
- **`research_premissas` (biblioteca de premissas/projeções extraídas por IA de relatórios de
  research) estava em 0 linhas em produção**, por dois motivos empilhados: a extração só rodava
  como efeito colateral de abrir um item na UI (nunca em lote,
  `docs/investigacao-viabilidade-extracao-lote-20261207.md`), e mesmo quando rodava, uma chamada à
  Groq sem fallback de modelo (diferente da chamada de resumo narrativo, que já tinha fallback)
  deixava a extração estruturada inteira cair num 429 de cota. Ou seja: mesmo que alguém abrisse
  research manualmente, a extração estruturada tendia a falhar silenciosamente.
- **Fallback de nome de linha do yfinance só protegia a receita** (`_NOMES_RECEITA_ANUAL`, fix
  #432) — EBIT, Interest Expense, Total Assets, Operating Cash Flow, Net Income e Cash Dividends
  Paid continuavam lidos por nome fixo, vulneráveis ao mesmo bug (yfinance renomeia a linha → dado
  vira ausente, não corrompido, mas silenciosamente perdido).
- **Coletor de fundamentos anuais (EBIT/receita/Total Assets/FCO/Net Income/dividendos) era
  invisível na Saúde dos Dados** — chamava `registrar_tentativa` desde 2026-12-04, mas sem entrada
  em `REGISTRO_COLETORES`, então nenhuma falha dele aparecia na aba.
- **7 setores sem modelo dedicado** (bancos/seguradoras/varejo/utilities/commodities/imobiliário/
  tecnologia — PARCIAL ou AUSENTE em todos, `docs/auditoria-...-setores-qualidade-20261211.md`
  §3), **zero detecção de red flag contábil**, e **zero Reverse DCF/Monte Carlo** — esses três
  permanecem fora do escopo da Fase 2 (ver §10).

## 2. Principais limitações encontradas (Fase 1, confirmadas/aprofundadas na Fase 2)

1. Motor operacional desconectado do pipeline automático — nenhum ticker real tinha os dois
   preços-alvo (agregado × operacional) calculados e comparados.
2. `research_premissas` vazia — qualquer ideia de "IA sugere premissa" não tinha dado real pra
   funcionar.
3. Fallback de linha do yfinance incompleto — risco latente de dado ausente em 6 campos usados
   pelo Valuation.
4. Coletor crítico invisível na Saúde dos Dados — falha silenciosa sem rastro visível.
5. **Achado NOVO desta Fase 2 (validação real, PR #448):** o income_stmt anual do yfinance para
   PETR4 reporta receita (~R$89bi) **abaixo do próprio EBITDA** já reportado pelo mesmo ticker
   (~R$270bi) — contabilmente impossível, confirma inconsistência de escala estrutural nos dados
   anuais do yfinance especificamente para esse ticker.
6. **Achado NOVO desta sessão (validação Parte B, 2026-12-14):** quando o motor operacional vinha
   bloqueado, o `consolidado['dcf_operacional']['motivo']` exibido ao usuário era sempre o texto
   **genérico** de `calcular_dcf_operacional` ("Premissas operacionais insuficientes; nenhuma taxa
   foi presumida.") em vez do motivo **específico** já calculado (ex.: "não se aplica a
   instituições financeiras/seguradoras..."). Corrigido nesta PR (ver §3, item 6).
7. **Achado NOVO desta sessão (RAIL3, real):** para uma empresa em ciclo pesado de CAPEX (Rumo/
   RAIL3 — concessão ferroviária), manter CAPEX/D&A/margem EBIT **constantes** na mediana
   histórica (desenho deliberado do PR #448 para não inventar convergência sem base real) produz
   FCF projetado deeply negativo nos 5 anos e um preço-alvo **negativo** (-R$12,07) em vez de
   bloquear. Não corrigido nesta PR — ver §10.

## 3. Melhorias implementadas (as 6 PRs)

1. **PR #445** — fallback de nome de linha generalizado para EBIT, Interest Expense, Operating
   Cash Flow, Net Income e Cash Dividends Paid (antes só a receita tinha). Puramente defensivo:
   revalidado com 8 tickers reais, nenhum campo estava de fato quebrado no momento do fix.
2. **PR #446** — job incremental (`jobs/research_premissas_lote.py`) que passa a rodar a extração
   de premissas em LOTE (não só sob clique manual), de madrugada (03h BRT), priorizado pelo
   universo de tickers do Comitê, com teto configurável.
3. **PR #447** — coletor EQUITY (Fundamentos anuais) registrado em `REGISTRO_COLETORES` + nova
   seção "Qualidade de Fundamentos Anuais" na aba Saúde dos Dados (sob demanda).
4. **PR #448** — DCF operacional conectado ao pipeline automático de verdade:
   `data/coordenador_central/premissas_operacional.py` (novo módulo) deriva os 5 vetores + alíquota
   100% de histórico real (yfinance anual), reaproveita Ke/g/ações do motor agregado (consistência
   entre os dois), usa dívida líquida REAL (não zerada, por ser FCFF genuíno). Todo `analisar_ticker`
   passa a ter `consolidado['dcf_operacional']` com o preço-alvo operacional e a divergência % vs. o
   agregado.
5. **PR #449** — extração estruturada de premissas (research) passa a usar o mesmo fallback de
   modelo Groq já usado na chamada narrativa — a cota do modelo principal não derruba mais a
   extração inteira.
6. **Esta PR (validação/fase2-final-20261214)** — ver §4.

## 4. Esta PR — o que foi entregue

**Parte A — Research → DCF (sugestão, nunca insumo).** Novo
`comparar_premissas_research_vs_modelo(ticker, premissas_dcf_operacional)` em
`data/coordenador_central/premissas_operacional.py`. Nunca liga `research_premissas` direto ao
cálculo — só lê o que já foi calculado por cada lado e devolve os dois rotulados: `dado_historico_
observado` (vetor que o modelo mediu do histórico real) × `estimativa_externa_identificada` (texto
livre que uma casa de research mencionou). `disponivel=False` com motivo explícito é o caso mais
comum hoje (research_premissas ainda quase vazia) — nunca inventado como se fosse dado real. Anexado
a todo `analisar_ticker` via `consolidado['research_vs_dcf_operacional']` (camada aditiva, protegida
por try/except, nunca derruba o resto do fluxo).

**Correção encontrada na Parte B e corrigida na própria branch** (achado 6 do §2): `fluxos.py:
_anexar_dcf_operacional` agora curto-circuita quando `premissas_op` vem bloqueado, propagando o
`motivo_bloqueio` ESPECÍFICO em vez de chamar `calcular_dcf_operacional` com um dict vazio (que
sempre devolvia o texto genérico de contrato). Regressão coberta por teste dedicado.

**Parte B — bateria de validação real (6 perfis, rede real, `fluxos.analisar_ticker`):**

| Ticker | Perfil | Resultado real |
|---|---|---|
| ITUB4 | Banco | Bloqueado — motivo específico: "não se aplica a instituições financeiras/seguradoras (COSIF, sem EBIT tradicional)". |
| BBSE3 | Seguradora | Mesmo bloqueio específico (COSIF). |
| RADL3 | Varejista (fluxo completo) | **Calculou** — preço-alvo R$1,61 (vs. R$8,17 do motor agregado — divergência grande, ver §10); vetores com fade real (crescimento ano 1 = 14,42%, margem EBIT mediana = 5,75%). |
| MGLU3 | Varejista / também serve de caso "prejuízo" | Bloqueado — "nenhum exercício recente com lucro antes de impostos positivo" (alíquota efetiva real indisponível). |
| WEGE3 | Industrial | Bloqueado — no motor AGREGADO (reaproveitado pelo operacional): ROE sustentável negativo porque o payout reportado (111,2%) consome mais lucro do que o ROE sustenta. |
| RAIL3 | Industrial (bônus) | **Calculou, mas preço-alvo negativo** (-R$12,07) — achado novo, documentado no §2/§10, não corrigido aqui. |
| EMBR3 | Industrial (bônus) | Bloqueado — beta/ROE/payout/FCF/ações implícitas indisponíveis no yfinance hoje. |
| VALE3 | Commodities | Bloqueado — D&A ausente no fluxo de caixa anual do yfinance pra este ticker (linha ausente, não falha de rede). |
| PETR4 | Commodities (confirmação, não remedição) | Guard de receita-vs-EBITDA da PR #448 confirmado bloqueando com o MESMO motivo de 2026-12-11/14 (regressão não introduzida). |
| CSNA3 | (fixture de teste real, não rodado via `analisar_ticker` nesta sessão) | ROE -21,3% real (medido 2026-12-14) — usado nos testes unitários de histórico incompleto (D&A ausente). |

Em todos os 10 casos: zero exceção não tratada chegou à camada de `analisar_ticker`; todo bloqueio
veio com motivo específico (exceto o achado do §2 item 6, já corrigido); `research_vs_dcf_
operacional` apareceu em 100% dos casos, `disponivel=True` só quando havia research real (nenhum
caso nesta bateria — esperado, biblioteca quase vazia).

## 5. Metodologias adicionadas

- **Fade multi-estágio linear de crescimento de receita** (ano 1 = mediana YoY histórica real → ano
  5 = g_terminal reaproveitado do motor agregado) — convergência gradual, nunca salto abrupto.
- **Margem EBIT / D&A÷receita / CAPEX÷receita / capital de giro incremental**: constantes na
  MEDIANA histórica real (robusta a 1 ano atípico) — decisão explícita de não inventar convergência
  sem âncora real (ver §10 pra limitação que isso introduz em empresas de capex pesado).
  Alíquota de impostos efetiva: mediana de Tax Provision ÷ Pretax Income, só anos com lucro
  positivo.
- **Dívida líquida REAL** (não zerada) no motor operacional, porque o fluxo ali é FCFF genuíno
  (pré-financiamento) — documentado como divergência DELIBERADA vs. o motor agregado (que trata o
  FCF do yfinance como proxy de FCFE).
- **Comparação Research vs. Modelo** (esta PR): dois rótulos nunca confundidos — "dado histórico
  observado" vs. "estimativa externa identificada", nenhum dito melhor que o outro.

## 6. Indicadores/fórmulas (novos ou ajustados nesta Fase 2)

- `FCF = NOPAT + D&A − CAPEX − ΔCapital de Giro`, `NOPAT = EBIT × (1 − alíquota efetiva)`.
- Valor terminal: Gordon Growth sobre o FCF do ano 5, descontado ao mesmo Ke do motor agregado
  (`metodo_wacc = "KE_SOBRE_FCFF_DIVIDA_REAL"` — nunca aparenta ser um WACC completo com Kd real).
- Guard de consistência: bloqueia se `EBITDA reportado > receita extraída do histórico anual`
  (impossibilidade contábil).
- `divergencia_vs_motor_agregado_pct = (preço_alvo_operacional / preço_alvo_agregado − 1) × 100`.

## 7. Fontes utilizadas

yfinance (`income_stmt`/`cashflow` anuais, via `data/prices.py:obter_historico_financeiro_anual`,
nova nesta Fase 2); `research_premissas` (Supabase, extraída por IA via `data/research/resumir.py`,
job em lote novo desta Fase 2); Ke/g/ações/payout já calculados por
`premissas_automaticas.montar_premissas_dcf` (reaproveitados, zero segunda chamada a CAPM/macro).

## 8. Testes realizados

- `pytest tests/ -k "premissas_operacional or dcf or research"` — 918 passaram (antes da correção
  de passthrough de motivo) e novamente após (confirmado via subconjunto dedicado, 70 passaram:
  `test_coordenador_central_fluxos.py` + `test_premissas_operacional.py` + `test_coordenador_dcf_
  operacional.py`).
- `pytest tests/` (suíte completa) — **3419 passaram, 0 falha**, rodada 2x (antes e depois da
  correção de passthrough de motivo).
- 7 testes novos em `test_premissas_operacional.py` (research vazio/banco fora do ar/exceção/
  publicação real/modelo bloqueado/premissas não fornecidas) + 4 novos em
  `test_coordenador_central_fluxos.py` (anexação, caso comum `disponivel=False`, exceção não
  derruba o fluxo, motivo específico propagado no bloqueio).
- Validação com rede real (Groq não chamado — `sintese_ia=False` por padrão): `analisar_ticker`
  rodado de verdade para ITUB4, BBSE3, RADL3, MGLU3, WEGE3, RAIL3, EMBR3, VALE3 + confirmação
  direta de PETR4 (ver tabela §4).

## 9. Empresas usadas na validação

ITUB4, BBSE3, RADL3, MGLU3, WEGE3, RAIL3, EMBR3, VALE3, PETR4 (rede real, 2026-12-14) — CSNA3 como
fixture de teste real medida na mesma data.

## 10. Comparação antes/depois

| | Antes | Depois |
|---|---|---|
| DCF operacional no pipeline automático | Nunca (só formulário manual) | Todo `analisar_ticker` calcula ou bloqueia com motivo |
| Comparação Research × Modelo | Inexistente | Existe, nunca altera o cálculo, `disponivel` honesto |
| Fallback de linha yfinance | Só receita | Receita + 6 campos adicionais |
| Coletor de fundamentos anuais na Saúde dos Dados | Invisível | Visível + qualidade de campo exposta |
| Motivo de bloqueio exibido ao usuário | Podia ser genérico (achado desta sessão) | Sempre o motivo específico |
| Extração de research em lote | Nunca rodava sozinha | Job incremental diário |

## 11. Limitações que permanecem (não corrigidas nesta Fase 2, documentadas)

- **RAIL3 (achado novo, §2 item 7):** empresas em ciclo pesado de CAPEX podem receber preço-alvo
  NEGATIVO em vez de bloqueio — o modelo não tem guard pra "CAPEX histórico > EBIT + D&A" de forma
  sustentada. Requer decisão de desenho (bloquear? fazer CAPEX convergir a D&A ao longo do
  horizonte?) antes de qualquer código.
- **Nenhuma proteção contra "margem excepcional de ciclo favorável"** pra commodities além da
  mediana histórica (que já é robusta a 1 ano atípico, mas não a um ciclo multi-ano inteiro acima
  do normal) — observado, não resolvido, conforme pedido.
- **7 setores sem modelo dedicado** (varejo/utilities/imobiliário/tecnologia — AUSENTE; bancos/
  seguradoras/commodities — PARCIAL), **zero detecção de red flag contábil**, **zero Reverse DCF/
  Monte Carlo** — diagnosticados na Fase 1, fora do escopo de código desta Fase 2.
- **`research_premissas` continua quase vazia em produção** mesmo com o job em lote (PR #446) e o
  fix de fallback de modelo (PR #449) — o backlog real existente ainda não gerou linhas novas
  confirmadas nesta sessão; `comparar_premissas_research_vs_modelo` está pronto pra quando a
  biblioteca crescer, mas não há volume real ainda pra validar a comparação com múltiplas casas.
- **UI dedicada pra exibir a comparação Research × Modelo** não foi construída (explicitamente
  fora de escopo pedido — "UI dedicada pode ficar pra depois").

## 12. Próximas melhorias recomendadas

1. Decidir e implementar um guard pra CAPEX estruturalmente acima de EBIT+D&A (achado RAIL3) —
   bloquear com motivo é o caminho mais alinhado às regras do projeto até existir uma metodologia
   de convergência validada.
2. Priorizar 1 modelo setorial dedicado (sugestão: Varejo, maior cobertura na carteira de
   Rodrigo) antes dos demais 6 setores AUSENTES/PARCIAIS.
3. Monitorar `research_premissas` nas próximas semanas (job #446 + fix #449 já rodando) e, quando
   houver volume real de 2+ casas por ticker, construir a UI de exibição da comparação Research ×
   Modelo.
4. Investigar se o guard de receita-vs-EBITDA (PETR4) deveria generalizar pra qualquer ticker onde
   EBITDA > receita, independente de setor (hoje funciona, mas foi validado só nesse caso real).

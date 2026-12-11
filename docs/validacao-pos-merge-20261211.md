# Validação pós-merge — PRs #432-#437 (2026-12-11)

**Missão:** auditoria de validação operacional, não desenvolvimento. Confirmar se as 6 PRs de
correção mergeadas em 2026-12-10 (#432-#437) funcionam de verdade em conjunto, sem introduzir
regressão. Trabalho feito em worktree isolado (`pregao-validacao-pos-merge-20261211`, branch
`validacao/pos-merge-20261211`, `origin/main` na ponta `5409411`), interpretador compartilhado
`~/Projects/pregao/.venv`, `.streamlit/secrets.toml` real já copiado — chamadas de rede/DB reais
foram feitas. Nenhum arquivo de produção foi alterado nesta missão (só leitura, execução e este
documento). Ordem seguida: 1º suíte de testes automatizada completa, 2º testes operacionais
controlados com rede/dado real, por PR, na ordem #437→#432 pedida.

## 0. Suíte de testes completa

```
C:/Users/Dell/Projects/pregao/.venv/Scripts/python.exe -m pytest tests/ -v --tb=short
3330 passed in 317.28s (0:05:17)
```

0 falhas, 0 erros de coleta, 0 skip inesperado. Também roda isoladamente:
`pytest tests/test_earnings_cvm_itr_zip.py -v` → **10 passed**;
`pytest tests/ -k "usuarios or export_excel"` → **51 passed** (inclui os 4 testes novos de
injeção de fórmula e os 5 testes de CSV de `usuarios_tab.py`, sem regressão).

## 1. Tabela de validação

| Verificação | Status | Evidência | Observação |
|---|---|---|---|
| Suíte completa (step 1) | **APROVADO** | `3330 passed` em 317,28s, 0 falhas | Sem skip inesperado |
| `LIMIAR_KE_GAP_G_PP = 11.0` (#437) | **APROVADO** | Grep confirma `data/coordenador_central/valuation_setorial.py:368` | Valor exato pedido |
| RADL3/TOTS3 → NEUTRO (gap Ke-g) | **APROVADO** | RADL3: Ke=19,97%, g=6,90%, gap=13,08pp > 11,0pp → aviso dispara → VENDA bruta rebaixada a NEUTRO. TOTS3: Ke=20,01%, gap=13,11pp → idem | Execução real do pipeline (`premissas_automaticas.montar_premissas_automaticas` + `calcular_dcf` + `texto_aviso_ke_gap_alto`), rede real hoje |
| ITUB4/WEGE3 → ROE mediana do setor populada | **APROVADO** | `comparaveis_setor.__wrapped__`: ITUB4 roe_mediana_n=**9/10** pares (não 2/10); WEGE3 roe_mediana_n=**12/12** (não 1/12) | Confirma retry sequencial do C1 funcionando |
| Consistência do retry sequencial entre 2 chamadas | **APROVADO** | ITUB4: roe_mediana=14,195% idêntico nas 2 chamadas (9/10 ambas). WEGE3: roe_mediana=11,1375% idêntico nas 2 chamadas (12/12 ambas) | Sem flutuação espúria entre execuções |
| Texto Rf normalizada (`ui/coordenador_tab.py:2279`) | **APROVADO** | Linha lida diretamente: já cita "Rf normalizada... a curva ANBIMA à vista é só contexto, não entra mais no Ke" | Corrigido conforme achado A1 da auditoria |
| Cache compartilhado CVM — caminho de sucesso (#436) | **APROVADO** | BALANÇO frio: 11,64s; DRE reaproveitando: 1,48s; DFC reaproveitando: 1,55s | Mesma ordem de grandeza do commit (~8s/~1s); variância de rede esperada |
| Cooldown de falha = 10min, não 6h (#436) | **APROVADO** | Simulação com mock: 1ª falha → cooldown ativo, 2ª chamada (rede "OK") não bate na rede (cooldown ainda válido); após simular 10min+1s, cooldown expira e a 3ª chamada tenta a rede de novo com sucesso | `_COOLDOWN_FALHA_ZIP_S = 600` confirmado no código |
| `pytest tests/test_earnings_cvm_itr_zip.py` | **APROVADO** | 10/10 passed | Inclui os cenários de falha/cooldown/pré-aquecimento |
| Injeção de fórmula Excel neutralizada (#435) | **APROVADO** | `=HYPERLINK(...)` no resumo do Comitê e `=cmd\|"/c calc"!A1` na casa de research, passados pelas funções de produção reais (`_preencher_resumo_executivo`/`_preencher_research`), saem com `data_type='s'` (texto), não `'f'` | Reproduzido o teste exato do auditor original |
| Texto legítimo intacto | **APROVADO** | "BTG Pactual Research elevou o preço-alvo..." e "BTG Pactual Research" (nome de casa real) saem **sem** nenhuma decoração/aspas — a sanitização só prefixa quando o texto de fato começa com `=`/`+`/`-`/`@` (confirmado lendo `data/seguranca_planilha.py` e testando `texto_seguro_formula` diretamente) | Nenhum falso positivo observado |
| `ui/usuarios_tab.py` sem regressão (CSV) | **APROVADO** | 5 testes de CSV passando dentro de `pytest tests/ -k "usuarios or export_excel"` (51 passed), incluindo `test_csv_preserva_email_normal_sem_modificar` | Continua delegando pra `data/seguranca_planilha.py`, sem duplicação |
| `min(len(pares), 8)` em `comparaveis_setor` (#434) | **APROVADO** | Grep confirma `data/radar.py:442` | Valor exato pedido |
| Comparáveis setoriais — tempo real e 401 (#434) | **APROVADO COM RESSALVA** | Ver seção 2 abaixo — cap funciona, mas tempo total combinado com o retry sequencial do #437 ficou maior do que qualquer PR isolada havia medido | Não é regressão de correção (ROE agora correto), é um custo de latência não quantificado antes |
| Indicador "última coleta" (#433) | **APROVADO** | BTG: "ult. sucesso 01/12" (não "nunca"); Monte Bravo: "ult. sucesso 11/12"; Levante: "ult. sucesso 11/12"; UBS CIO Insights (saudável): "11/12 09:01" (formato normal, sem regressão) | BofA Institute apareceu em formato normal "11/12 09:00" — está saudável agora, não precisou do fallback (não é falha da correção) |
| `obter_fundamentos_avancados` — Giro de Ativos/CAGR (#432) | **APROVADO** | Calculado para os 6 tickers testados: PETR4, WEGE3, VALE3 (não-financeiras), **ITUB4, BPAC11** (bancos), **AAPL34** (BDR) — nenhum `None` | Fallback `_NOMES_RECEITA_ANUAL` funcionando pra todos os perfis testados |
| Nenhum outro uso ativo de "Total Revenue" sem fallback | **APROVADO** | Grep em todo o repo: as únicas ocorrências restantes são comentários/docstrings e mocks de teste de regressão (nome antigo) — nenhum código de produção usa a chave literal sem passar por `_NOMES_RECEITA_ANUAL`/`_linha_anual_qualquer` | `jobs/export_excel.py` consome o dict de retorno, não precisou de mudança (confirmado) |
| BTG/Akamai — bloqueio continua | **CONFIRMADO, NÃO CORRIGIDO (fora de escopo de código)** | `btg.obter_relatorios()` → `None`; `motivo_ultima_falha()` = "todas as 4 páginas falharam; última: página 4: HTTP 403". Fetch direto a `https://content.btgpactual.com/pt` (página pública, não só a API) também devolve 403 | Ver seção 3 — WAF cobre o domínio inteiro, não só o endpoint de API |
| Alternativas legítimas pra BTG | **NÃO TESTADO** (pesquisa, não implementação) | Ver seção 3 | Nenhuma alternativa viável *confirmada* nesta sessão |
| Morning Call/cron — padrão de atraso continua | **REPROVADO (comportamento), FORA DE ESCOPO DE CÓDIGO DESTA MISSÃO** | Ver seção 4 — hoje (11/12) houve um burst de 8 execuções de catch-up entre 02:30-03:56 UTC, ~17h28min de atraso sobre o slot principal (06:03 BRT); 1 e-mail real foi enviado (confirmado em log, `enviados=1`) nesse atraso | Nenhuma das 6 PRs tocou `.github/workflows/` — não há regressão delas aqui, é um problema pré-existente e não relacionado |

## 2. Detalhe — comparáveis setoriais (#434), tempo real medido hoje

Rodando `comparaveis_setor.__wrapped__` (bypass de cache) com `contextlib.redirect_stderr` pra
contar `401`:

| Ticker | Setor | Pares | Tempo real | Erros 401 observados | `roe_mediana_n` |
|---|---|---|---|---|---|
| MGLU3 | Varejo (maior setor) | 17 | 34,92s | 11 | 17/17 |
| WEGE3 | Bens de Capital e Industrial | 12 | 25,42s | 9 | 12/12 |
| PETR4 | Petróleo e Gás | 8 | 19,25s | 7 | 8/8 |

O teto `min(len(pares), 8)` está implementado corretamente (confirmado no código) e o ROE agora
fecha 100% dos pares em todos os 3 setores testados — isso é uma melhoria real de integridade de
dado. Mas o tempo total subiu em relação a qualquer medição anterior: a auditoria de
`auditoria-mercado-macro-radar-refresh-20261210.md` mediu MGLU3/Varejo em 10,26s (sem cap, antes
do #437); o próprio commit do #434 mediu ~5s com cap=8 (também antes do #437). Hoje, com os dois
fixes juntos, o mesmo MGLU3/Varejo levou 34,92s.

**Causa identificada por leitura do código** (`data/radar.py:480-484`): o retry sequencial de ROE
do #437 roda **depois** do lote paralelo, em loop estritamente sequencial, um par por vez, com
`time.sleep(_RETRY_ROE_BACKOFF_SEG=0.4s)` + uma chamada de rede nova pra cada par que ficou sem
ROE no lote paralelo. Em setores grandes sob contenção real (401 "Invalid Crumb" ainda aparece em
proporção similar à documentada antes — 7 a 11 ocorrências nas 3 chamadas, consistente com
"~85-90% das chamadas" já citado na auditoria do #434), a maioria dos pares precisa dessa segunda
passada — e cada retry sequencial custa ~2s (backoff + chamada), multiplicado pelo número de pares
que precisaram de retry. Isso não foi medido em nenhuma das duas PRs isoladamente, porque cada uma
validou sua própria mudança sem a outra presente no código ainda.

**Isto não é uma regressão de correção** — antes das duas PRs, ROE vinha errado/ausente rápido;
agora vem certo e mais lento. Mas é um custo real, não documentado em nenhum lugar, que vale
registrar: abrir ANÁLISES > Empresas pela primeira vez para um ticker de um setor grande (Varejo,
Bens de Capital) pode levar até ~35s só nesta chamada (cache de 90s depois disso). Não investiguei
causalidade entre o teto de 8 e a taxa de 401 (instrução explícita da missão — só reporto o
observado).

## 3. Detalhe — BTG Pactual / Akamai (investigação, sem contornar o WAF)

Confirmado hoje, rede real: `btg.obter_relatorios()` devolve `None`, `motivo_ultima_falha()` =
"todas as 4 páginas falharam; última: página 4: HTTP 403" — mesmo padrão documentado em
`docs/auditoria-research-news-refresh-20261210.md`. Testei também um fetch direto (leitura
simples, sem spoofing) à página HTML pública do hub (`https://content.btgpactual.com/pt`, não só
o endpoint de API `/api/research/content-hub/analysis/filter` que o coletor já usa) — também
devolveu HTTP 403. **Conclusão: o bloqueio é no domínio/subdomínio inteiro (ou num escopo de WAF
que cobre tanto a API quanto a página HTML pública), não apenas no endpoint de API específico.**
Isso reduz a esperança de que trocar de endpoint dentro do mesmo domínio resolva algo.

Alternativas levantadas (nenhuma implementada, nenhuma testada em profundidade — pesquisa rápida
via busca na web, resultados de baixa confiabilidade e não confirmados por acesso direto):

- **RSS/feed público da BTG:** não encontrado nenhum feed RSS editorial de research da BTG citado
  por fonte confiável nesta busca. Não confirmado.
- **Hub editorial alternativo (padrão do PR #286):** o padrão que funcionou para JPM/BofA/Morgan
  Stanley/Citi foi usar o hub editorial PÚBLICO de cada banco (não um portal de cliente). No caso
  da BTG, o coletor **já aponta** para o que parece ser esse mesmo tipo de hub público
  (`content.btgpactual.com`), e é exatamente esse domínio que está bloqueado — não há, até onde
  esta investigação alcançou, um segundo hub público diferente do já usado.
  Resultados de busca mencionaram um "BTG Developer Portal" (`developer.btgpactual.com`) com APIs
  de dados de mercado — não verificado diretamente nesta sessão, e mesmo que exista, muito
  provavelmente é uma API de trading/dados de mercado (produto diferente, para clientes
  institucionais) e não um substituto para o conteúdo editorial de research — não recomendo
  investir tempo nisso sem confirmação direta.
- **Parceria/API oficial:** não investigada (exigiria contato comercial com a BTG, fora do
  alcance de uma sessão de código).
- **Fonte secundária onde a própria BTG publique sem WAF** (ex. sindicação em portal financeiro
  de terceiros como InfoMoney/Valor): não verificada nesta sessão — é a linha mais promissora pra
  uma investigação futura, mas exigiria confirmar se esses portais replicam o research da BTG na
  íntegra (não apenas citam) e se o conteúdo replicado é utilizável sem violar termos de uso.

**Recomendação:** não há correção de código viável aqui. A decisão (abrir chamado comercial com a
BTG, aceitar a degradação, ou investigar sindicação em portal terceiro) é do Rodrigo.

## 4. Detalhe — Morning Call / cron (investigação, sem disparo manual)

Lido `.github/workflows/radar-morning-call.yml`: 8 crons de Morning Call (06:03 BRT principal + 7
reservas até 07:47 BRT, todos em minutos quebrados) e Radar a cada 15min das 13h-20h UTC — igual
ao documentado em `MANUAL.md:311,341-357`, nenhuma das 6 PRs tocou este arquivo.

**Evidência real de hoje (2026-12-11), via `gh run list`/`gh run view --log`:**

- Às 10:07:38 UTC rodou o job **radar** (não morning-call) — dentro da janela nominal do Morning
  Call, mas executando a rotina errada para aquele horário porque o `github.event.schedule`
  associado a esse disparo específico não correspondia a nenhum dos crons de Morning Call.
- Entre **02:30:24 e 03:56:07 UTC** (madrugada, de 00:30 a 00:56 **BRT**), ocorreu um burst de
  **8 execuções consecutivas** do job `morning-call`, cada uma carregando, em sequência, os 8
  `github.event.schedule` esperados (`3 9`, `17 9`, `27 9`, `38 9`, `52 9`, `7 10`, `27 10`,
  `47 10`, todos `* * 1-5`) — ou seja, as 8 reservas de um dia anterior dispararam todas de uma
  vez, em catch-up, overnight.
- O log da execução com `schedule="7 10 * * 1-5"` (nominalmente devida a 07:07 BRT) mostra
  `Início observado ... BRT=2026-12-10T23:31:09` **na primeira do burst** (schedule "3 9",
  nominalmente devida a 06:03 BRT) — atraso de **~17h28min** sobre o horário nominal. Essa mesma
  execução (a 6ª do burst, schedule "7 10") de fato **enviou um e-mail real**: log confirma
  `[morning_call] assinantes_ativos=1 enviados=1 falhas=0 ja_enviados_hoje=0`.
- **Conclusão: o padrão documentado em `docs/auditoria-earnings-cvm-morningcall-refresh-20261210.md`
  seção 3 (atraso de 11-14h+, descarte de disparos, entrega fora da janela pretendida) continua
  acontecendo hoje, 11/12 — e a magnitude observada (~17h28min) é pior, não melhor, que a medição
  de referência.** Nenhuma das 6 PRs mergeadas tenta corrigir isso — não é uma regressão delas, é
  um problema pré-existente, já documentado desde 2026-10-18, cuja única mitigação conhecida
  (disparo externo via `cron-job.org`, `MANUAL.md:341-370`) continua pendente de ação do Rodrigo
  (criar conta/token) e **não foi acionada nesta sessão**, conforme instruído.

## 5. Respostas finais

**(1) Sistema estável pós-6-merges?** Sim. 3330/3330 testes passam, nenhuma das 6 correções
quebrou nada mensurável por teste automatizado, e todas as 6 foram confirmadas funcionando com
dado/rede real hoje: Ke-g recalibrado e disparando corretamente pra RADL3/TOTS3, ROE setorial
recuperado de 2/10→9/10 e 1/12→12/12 pra ITUB4/WEGE3, cache CVM com cooldown de 10min (não 6h),
injeção de fórmula Excel neutralizada sem afetar texto legítimo, teto de 8 workers confirmado no
código, indicador de coleta não regride mais pra "nunca", e Giro de Ativos/CAGR Receita calculando
pra bancos/BDR/ações líquidas.

**(2) Há regressão?** Nenhuma regressão de correção/comportamento encontrada. Há uma **ressalva de
performance** (seção 2): a combinação do teto de paralelismo (#434) com o retry sequencial de ROE
(#437) — cada um correto isoladamente, cada um testado isoladamente pela sua própria PR — produz,
junto, um tempo de resposta pra `comparaveis_setor` em setores grandes (Varejo, 17 pares) de até
~35s, bem acima do que qualquer uma das duas PRs havia medido sozinha (~5-10s). Não é um bug, é um
efeito de composição não quantificado antes.

**(3) Indicadores financeiros consistentes?** Sim, pros pontos testados. `roe_mediana` veio
idêntico entre duas chamadas separadas pra ITUB4 e WEGE3 (14,195% e 11,1375% respectivamente, nas
duas execuções) — não há flutuação espúria sugerindo dado aleatório/corrompido no retry
sequencial. O gap Ke-g de RADL3 (13,08pp) e TOTS3 (13,11pp) ficou corretamente acima do novo
limiar de 11,0pp, disparando o aviso e rebaixando a recomendação bruta (VENDA) pra NEUTRO, exatamente
como o commit do #437 descreve.

**(4) O que ainda precisa de intervenção?**
- BTG/Akamai (403) continua bloqueada — decisão do Rodrigo (chamado comercial, aceitar degradação,
  ou investigar sindicação em portal terceiro); nenhuma correção de código disponível.
- Morning Call via `schedule` nativo do GitHub Actions continua atrasando ~17h+ e descartando
  disparos na janela pretendida — a única mitigação conhecida (disparo externo via cron-job.org)
  está documentada desde 18/10 e segue pendente de ação do Rodrigo (criar conta/token); não é algo
  que uma PR de código resolva.
- A ressalva de latência da seção 2 (comparáveis setoriais, ~35s em setores grandes) não é
  bloqueante, mas vale uma medição dedicada antes de decidir se merece otimização (ex.: paralelizar
  também o retry sequencial de ROE com um teto menor de workers, já que ele é "ortogonal" ao lote
  principal por desenho).

**(5) Recomendação pra próxima etapa:** nenhuma ação de código urgente — as 6 PRs estão
corretas e validadas com dado real. Sugiro (a) medir de forma dedicada o tempo de
`comparaveis_setor` nos 5 maiores setores (Varejo, Bens de Capital, Energia Elétrica, Bancos,
Saúde) antes de decidir se a composição #434+#437 precisa de otimização adicional, e (b) manter o
acompanhamento do cron do Morning Call como um item separado e já conhecido, sem tentar resolver
via mudança de workflow nesta sessão (fora do escopo autorizado).

## Rastreabilidade

- Commits lidos: `5409411` (#437), `7e335a8` (#436), `14846af` (#435), `bdafbfe` (#434),
  `e07ba76` (#433), `b268d21` (#432).
- Docs de auditoria originais lidos: `docs/auditoria-valuation-integridade-20261210.md`,
  `docs/auditoria-earnings-cvm-morningcall-refresh-20261210.md`,
  `docs/auditoria-carteira-usuarios-excel-refresh-20261210.md`,
  `docs/auditoria-mercado-macro-radar-refresh-20261210.md`,
  `docs/auditoria-research-news-refresh-20261210.md`,
  `docs/auditoria-visao360-ui-design-refresh-20261210.md`.
- Execução real (rede/Supabase/GitHub, 2026-12-11): `premissas_automaticas.
  montar_premissas_automaticas` + `dcf.calcular_dcf` + `valuation_setorial.texto_aviso_ke_gap_alto`
  pra RADL3/TOTS3; `radar.comparaveis_setor` (bypass de cache) 2x pra ITUB4/WEGE3 e 1x pra
  MGLU3/WEGE3/PETR4; `cvm_balanco`/`cvm_dre`/`cvm_dfc` reais pra PETR4 2026 T2; simulação de falha
  via mock de `data.earnings.cvm_itr_zip.requests.get`; `jobs.export_excel._preencher_
  resumo_executivo`/`_preencher_research` reais com payload de injeção e com texto legítimo;
  `data.research.ultimas_coletas_formatadas` real contra Supabase de produção; `data.prices.
  obter_fundamentos_avancados` real pra PETR4/WEGE3/ITUB4/VALE3/BPAC11/AAPL34; `data.research.btg.
  obter_relatorios()` real; fetch HTTP direto a `content.btgpactual.com/pt`; `gh run list`/
  `gh run view --log` reais no repositório, últimos dias e hoje.
- Suíte de testes: `pytest tests/ -v --tb=short` completo (3330 passed, 317,28s);
  `pytest tests/test_earnings_cvm_itr_zip.py -v` (10 passed); `pytest tests/ -k "usuarios or
  export_excel"` (51 passed).

Nenhuma correção de código foi implementada nesta missão — é validação pura. Nenhum arquivo de
produção foi alterado; este documento é a única adição ao repositório.

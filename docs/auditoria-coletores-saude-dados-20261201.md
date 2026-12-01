# Auditoria — Coletores & Saúde dos Dados (2026-12-01)

**Missão:** só auditoria + plano, zero código novo (Frente A de 8 frentes paralelas desta
rodada). Escopo: `data/coletores_status.py`, `data/agendamentos_saude.py`, `data/saude_dados.py`,
`ui/saude_dados_tab.py`, mais os coletores cujo status essa infraestrutura rastreia. CLAUDE.md
regra 8 ("Saúde dos Dados é frente separada") respeitada — nada foi alterado, só lido e executado
contra rede real.

**Como este documento foi feito:** lendo o código real de `data/coletores_status.py`,
`data/saude_dados.py`, `data/agendamentos_saude.py`, `ui/saude_dados_tab.py` e de **todo** call
site de `registrar_tentativa(...)` no projeto (`data/cvm.py`, `data/macro.py`, `data/mercado.py`,
`data/news.py`, `data/ibovespa.py`, `data/prices.py`, `data/x_radar/__init__.py`,
`data/research/*.py`, `data/earnings/*.py`, `jobs/radar_quedas.py`, `jobs/morning_call.py`), mais
execução real (rede real, sem mock) de ~20 coletores a partir deste worktree isolado. Nenhuma
estimativa aqui é hipótese sobre código não lido.

**Sem auditoria repetida (regra 7):** antes de investigar, chequei o que já existia —
`docs/lacunas-visao-360-20261126.md` (bloqueio da Genial, reconfirmado com rede real em
2026-11-28) e `docs/auditoria-fincept-coletores-20261112.md` (comparação de técnicas, não
auditoria de bug). Nenhum dos dois cobre o que este documento cobre (execução real ponta a ponta
dos coletores + leitura de todo call site de `registrar_tentativa`); os achados já confirmados
neles (Genial bloqueada, XP bloqueada) são só **reconfirmados**, não reinvestigados do zero.

---

## 1. O que já existe de verdade

### 1.1 `data/coletores_status.py` — infraestrutura de histórico de tentativa

Tabela `coletores_status`, upsert por `nome`. Pontos fortes confirmados lendo o código (não é
um registro ingênuo de sucesso/falha):

- `ultimo_sucesso_em` só avança quando `execucao_ok E persistencia_ok`; uma falha pontual
  **preserva** o último sucesso real em vez de apagá-lo.
- `tabela_disponivel()` distingue 3 causas reais de falha ao consultar a própria tabela
  (`TABELA_AUSENTE`, `TABELA_CREDENCIAL_OU_CONEXAO`, `TABELA_ERRO_DESCONHECIDO`) por sinal de
  texto — nunca usa `isinstance` (a lib não garante classe estável por tipo de erro).
- `diagnosticar_persistencia()` faz self-test de ESCRITA **e** LEITURA (round-trip), não só
  SELECT — proteção documentada contra RLS que deixa SELECT passar e bloqueia INSERT (ou
  vice-versa).
- Contadores cumulativos (`total_tentativas`/`total_sucessos`/`total_falhas`/`total_tempo_s`)
  para `taxa_sucesso()`/`tempo_medio_s()`, com fallback automático pro schema antigo se as
  colunas novas ainda não existirem no banco de quem chama.
- `registrar_tentativa` **nunca lança exceção** — banco fora do ar degrada para `False`, nunca
  derruba o coletor que chama.

### 1.2 `data/saude_dados.py` — classificação e inventário

- `classificar_estado()` é função pura (testável sem rede/banco), com 10 estados possíveis —
  nunca inventa "verde" por ausência de evidência (`status is None` → `NUNCA_EXECUTADO`).
- `_COLETORES_SOB_DEMANDA_SEM_CRON` (achado real da investigação 2026-11-19, já corrigido):
  coletores sem nenhum cron autônomo não viram `DADOS_DESATUALIZADOS` por silêncio esperado —
  viram `AGUARDANDO_USO` (estado neutro). Falha real continua reportada normalmente.
- `REGISTRO_COLETORES` tem **46 entradas** hoje, cobrindo Notícias/Cotações/Macro/CVM/Research
  (17 casas)/Calendário/Earnings/Radar/Morning Call.
- `auditar_registro_coletores()` — checagem estrutural (metadado ausente, nome duplicado, idade
  máxima inválida, coletor crítico ausente). **Roda zero problemas hoje** (ver seção 2.1 sobre o
  que esse checador não cobre).
- `obter_painel_consumo()` — camada complementar que confere se o dado persistido **chegou a
  ser usado** na última edição do Morning Call (filtro editorial legítimo ≠ fonte quebrada).

### 1.3 `data/agendamentos_saude.py` — saúde dos 3 workflows agendados

Deliberadamente separado de `saude_dados.py` (regra 8). Reporta atraso/ausência de Morning Call,
Radar de Quedas e Comitê Noturno, só dentro da janela em que isso é avaliável (nunca marca
"atrasado" fora de horário de pregão ou fora de dia útil). Causa raiz documentada (atraso/
descarte de `schedule` do GitHub Actions) não é bug de código — é infraestrutura externa; este
módulo é a mitigação de visibilidade, não a correção.

### 1.4 `ui/saude_dados_tab.py` — o que a tela mostra de fato

Painel por categoria (coletor/fonte/estado/última tentativa/último sucesso/registros novos) +
seção "MARKET RESEARCHER — achados priorizados" (mesmos dados, ordenados por impacto) + seção
"CONSUMO EFETIVO" (Morning Call). Banner de diagnóstico de infraestrutura muda de mensagem
conforme a causa real (tabela ausente vs. credencial/conexão vs. erro desconhecido) — nunca o
mesmo vermelho genérico pros 3 casos.

---

## 2. Achados reais confirmados (novos, desta auditoria)

### 2.1 Gap de inventário: "CVM (Fluxo de Caixa trimestral)" e "CVM (Balanço trimestral)" nunca aparecem no painel — SEVERIDADE MÉDIA

`data/earnings/cvm_dfc.py` e `data/earnings/cvm_balanco.py` (feature "Balanço Patrimonial e
Fluxo de Caixa da CVM — ROIC/dívida líquida/EBITDA/FCO/FCF/CAPEX/dividendos históricos reais",
commit `731cf1b`, **2026-11-02**, quase um mês atrás) **já chamam `registrar_tentativa`** de
verdade, com nomes próprios:

```python
# data/earnings/cvm_dfc.py:68
_NOME_COLETOR = "CVM (Fluxo de Caixa trimestral)"
# data/earnings/cvm_balanco.py:51
_NOME_COLETOR = "CVM (Balanco trimestral)"
```

Nenhum dos dois nomes existe em `REGISTRO_COLETORES` (`data/saude_dados.py`) — busquei por texto
exato nos dois arquivos de fonte e em `ui/*.py`/`data/market_researcher.py`, zero ocorrência.
Confirmado com execução real: `saude_dados.auditar_registro_coletores()` roda e devolve `[]`
(zero problemas) mesmo com esse gap — o checador estrutural valida metadado de quem **está** no
registro, nunca confere se todo call site de `registrar_tentativa` tem uma linha correspondente.

**Efeito prático:** se esses 2 coletores começarem a falhar (ex.: CVM renomeia coluna do DFC/BPA/
BPP, mesma classe de risco já documentada para CVM FCA), a tabela `coletores_status` vai
registrar a falha de verdade, mas a aba SAÚDE DOS DADOS **nunca vai mostrar nenhuma linha** —
nem "OK", nem "falha", nem "nunca executado": o coletor fica invisível, não "vermelho". É
exatamente o mesmo padrão de gap já encontrado e corrigido várias vezes neste projeto (Selic
Copom, X Radar, NEWS (resumos), B3 composição Ibovespa, MACRO Cenário Global, Itaú carteiras) —
só que esta instância específica nunca foi pega. Os dois coletores são consumidos de verdade
(`data/earnings/reviewer.py`, com testes próprios em `tests/test_earnings_cvm_dfc.py`/
`tests/test_earnings_cvm_balanco.py`), não é código morto.

**Não é "falso sucesso"** (o código em si nunca finge sucesso — `execucao_ok=False` honesto
quando o download/parse falha, igual ao padrão de `cvm_dre.py`). É um gap de **visibilidade**:
dado real sendo escrito em `coletores_status` sem nenhuma representação na tela que existe
justamente para mostrar isso.

### 2.2 SEC EDGAR (XBRL) — causa raiz do 403 persistente finalmente confirmada com rede real — SEVERIDADE BAIXA/INFORMATIVA

A auditoria de 2026-11-19 (PR #348, commit `02928e5`) já tinha achado que "SEC EDGAR (XBRL)"
acumulou **50 falhas seguidas desde 2026-10-29, nunca 1 sucesso**, e corrigiu a **velocidade de
recuperação** (TTL de falha curto, 5min, em vez de compartilhar o TTL de 24h do sucesso). Mas o
próprio commit admite: *"Sem acesso a rede real da SEC neste ambiente — toda validação é via
mock... nunca contra data.sec.gov ao vivo."*

Testado agora com rede real (`data/earnings/sec_xbrl.py:_get_json(_URL_TICKERS)`, 2026-12-01):

```
diagnostico: HTTP 403 ao buscar https://www.sec.gov/files/company_tickers.json
```

Investigando o corpo da resposta (não só o status), o motivo real aparece no `<title>` da
página: **"SEC.gov | Request Rate Threshold Exceeded"** — bloqueio de borda da Akamai por
limite de taxa, não um problema de User-Agent/compliance (o header já configurado,
`"Pregao App - uso pessoal/nao comercial - contato via github"`, nunca foi o problema). Isso é
diagnóstico novo — antes de hoje, ninguém tinha confirmado contra tráfego real qual dos motivos
possíveis (403 por UA, por rate-limit, por bloqueio de IP) é o real.

**Ressalva importante:** este teste rodou a partir do IP deste sandbox/worktree, não da infra de
produção (Streamlit Cloud/GitHub Actions). "Request Rate Threshold Exceeded" da Akamai é
tipicamente associado a faixas de IP de datacenter/nuvem compartilhadas (mesma classe de
bloqueio por reputação de IP já documentada para XP Investimentos, seção 2.3) — plausível que
seja o mesmo padrão aqui, mas **não confirmado** que a produção sofre exatamente o mesmo bloqueio
pela mesma causa (não tenho acesso ao IP de produção nem ao histórico real de `coletores_status`
em produção para cruzar). O sistema já reporta isso honestamente hoje (`FALHA_EXECUCAO`, nunca
"OK" inventado) — não há bug de instrumentação aqui, só uma lacuna de diagnóstico que esta
auditoria preenche parcialmente.

### 2.3 XP Investimentos — reconfirmado bloqueado (não é achado novo, só validação atualizada)

`data/research/xp.py:obter_relatorios()` executado agora (rede real): **6 tentativas (3x
`curl_cffi`+UA identificado, 3x `requests`+UA comum) falharam todas com HTTP 403**, página
"Acesso Bloqueado" da Akamai com Reference ID + IP bloqueado, mesmo padrão documentado na
docstring do módulo desde 2026-09-23 (confirmado também em produção/Streamlit Cloud na época) e
em 3 rodadas de busca por via alternativa (2026-10-16/17/18) que não encontraram nenhuma
alternativa legítima. **Sem mudança de estado** — só reconfirmação.

### 2.4 Genial Analisa / Genial (carteiras) / Genial (Lives) — não retestado (regra 7)

Já reconfirmado bloqueado com rede real em 2026-11-28 (`docs/lacunas-visao-360-20261126.md`,
seção "RECHECAGEM DO BLOQUEIO DA GENIAL"), com o mesmo padrão de bloqueio de borda Akamai. Não
retestei de novo aqui — recheck só vale se houver sinal externo de mudança, e não há.

---

## 3. Resultado real do teste (rede real, sem mock — 2026-12-01)

Sem credenciais Supabase configuradas neste worktree (`.streamlit/secrets.toml` não existe —
`supabase_client.obter_cliente()` retorna `None`, confirmado por execução direta). Isso é
**esperado e documentado** no próprio código (`data/saude_dados.py`, docstring: coletores
HÍBRIDOS existem justamente porque "esse sandbox" nunca tem este acesso) — não é um achado novo,
é a limitação de ambiente já conhecida. Por isso, os testes abaixo exercitam a **coleta real**
(rede), não o ciclo completo de persistência em `coletores_status` (que só é testável na máquina
do Rodrigo ou em produção).

| Coletor | Função exercitada | Resultado |
|---|---|---|
| MACRO (BCB - IPCA/Selic/CDI) | `macro.obter_ipca/obter_selic_meta/obter_cdi` | **OK**, dado real (IPCA 12m 4,63%, Selic meta 14,00%, CDI 13,90% a.a.) |
| MERCADO (lote) | `mercado.obter_cotacoes_lote(["PETR4","VALE3","ITUB4"])` | **OK**, cotações reais |
| MERCADO (Globais) | `mercado.obter_mercados_globais()` | **OK**, S&P 500/Nasdaq/Dow reais |
| B3 (composição Ibovespa) | `ibovespa.obter_composicao_oficial()` | **OK**, ~90 tickers reais com peso |
| EQUITY (Fundamentos) | `prices.obter_cotacao/obter_indicadores("PETR4")` | **OK**, P/L 3,81, DY 8,73% reais |
| CVM (FCA) / CVM (IPE) | `cvm.obter_cnpj/obter_documentos_cvm("PETR4")` | **OK**, CNPJ real + documentos reais |
| CVM (DRE trimestral) | `cvm_dre.obter_dre_trimestral("PETR4", 2026, 3)` | **OK**, receita líquida real (R$ 169,4bi) |
| NEWS (ticker único) | `news.obter_noticias("PETR4")` | **OK**, notícias reais |
| BTG Pactual Research | `btg.obter_relatorios()` | **OK**, 39 relatórios reais |
| Monte Bravo | `montebravo.obter_relatorios()` | **OK**, 3 relatórios reais |
| Nord Research | `nord.obter_relatorios()` | **OK**, 8 relatórios reais |
| XP Investimentos | `xp.obter_relatorios()` | **BLOQUEADO** (403 Akamai — reconfirmação, seção 2.3) |
| X Radar (Inteligência Social) | `x_radar.executar_ciclo()` | `ok=False`, motivo real: sem tier gratuito de busca na API do X — **comportamento correto**, não falso sucesso |
| SEC EDGAR (XBRL) | `sec_xbrl._get_json(_URL_TICKERS)` | **403** "Request Rate Threshold Exceeded" (seção 2.2, causa agora confirmada) |

### 3.1 Busca por padrão de "falso sucesso" — NÃO CONFIRMADO no PREGÃO (lido todo call site)

A hipótese de trazer (memória: PRs #81/#82/#83 do TVB Radar, resposta vazia da API tratada como
`SUCCESS`) foi checada lendo **todo** call site de `registrar_tentativa` em `data/cvm.py`,
`data/macro.py`, `data/mercado.py`, `data/news.py`, `data/ibovespa.py`, `data/x_radar/__init__.py`,
`data/earnings/*.py`, `jobs/radar_quedas.py`, `jobs/morning_call.py`. Padrão encontrado
consistentemente: toda função que pode retornar vazio/`None` checa isso **antes** de registrar
`execucao_ok=True` — exemplos: `data/cvm.py:222` (`if not mapa: ... continue` antes do sucesso),
`data/mercado.py:101` (`if df.empty: registrar_tentativa(..., execucao_ok=False)`),
`data/macro.py:507` (`if not resultado: ... execucao_ok=False`), `data/news.py:792`
(`if not alguma_busca_respondeu: ... execucao_ok=False`). Vários desses pontos têm comentário
explícito referenciando um achado histórico (ex.: `data/news.py:919-923`, sobre o painel
mostrando "Coleta OK" enquanto a aba ficava vazia — já corrigido com instrumentação separada por
caminho de código). **Conclusão: o padrão de "resposta vazia = sucesso falso" que motivou esta
hipótese (TVB Radar) não reproduz hoje no código real do PREGÃO** — já foi endereçado em rodadas
anteriores de auditoria (2026-10-13, 2026-10-22, 2026-11-18/19), e o gap real encontrado nesta
auditoria é outro (seção 2.1 — ausência de representação no painel, não falso sucesso).

### 3.2 Testes automatizados — suíte completa, sem regressão

```
python -m pytest tests/ -q
3077 passed in 287.79s (0:04:47)
```

Suíte específica desta frente (`test_saude_dados.py`, `test_coletores_status.py`,
`test_coletores_status_metricas.py`, `test_earnings_sec_xbrl.py`, `test_agendamentos_saude.py`,
`test_sistema_tab_agendamentos.py`, `test_earnings_cvm_dfc.py`, `test_earnings_cvm_balanco.py`):
verde, nenhuma falha isolada. Nenhum código foi alterado — é o estado atual de `origin/main`
(`90bd2c7`, atualizado via `git fetch` antes desta missão).

---

## 4. Agendamento (`data/agendamentos_saude.py`) — status confirmado, sem mudança

A causa raiz documentada (GitHub Actions `schedule` atrasa/descarta disparos sob carga) continua
sem correção de código possível — é infraestrutura externa ao repositório. O workaround
recomendado (disparo externo via `workflow_dispatch` chamado por `cron-job.org`, documentado em
`MANUAL.md` desde 18/10/2026) **continua pendente de ação pessoal do Rodrigo** — última
confirmação encontrada em `docs/missao-master-consolidacao-pregao-20261123.md`: *"pendência
pessoal antiga, não resolvida nesta missão"*. Não há nada de código a verificar aqui além do que
já existe: `data/agendamentos_saude.py` já distingue corretamente "sem dado" (Supabase
indisponível) de "atrasado" (dentro da janela esperada, sem disparo) de "normal" (fora da janela
ou já rodou hoje) — lido e confirmado, sem alteração.

---

## 5. Plano (apenas se o Rodrigo decidir agir — nenhuma ação tomada aqui)

### Fase A — Fechar o gap de inventário (seção 2.1), menor risco
Adicionar 2 entradas em `REGISTRO_COLETORES` (`data/saude_dados.py`): `"CVM (Fluxo de Caixa
trimestral)"` e `"CVM (Balanco trimestral)"`, mesmo padrão de `"CVM (DRE trimestral)"` (categoria
`"Earnings"`, sob demanda, `idade_maxima_horas=30`, `instrumentado=True`, sem leitor dedicado —
caminho direto, igual ao de `"CVM (DRE trimestral)"`/`"SEC EDGAR (XBRL)"`). Teste de regressão:
`auditar_registro_coletores()` continua retornando `[]`, mais um teste novo cobrindo que os 2
nomes aparecem no painel (`obter_painel_saude()`). Risco: zero — é só expor dado que já existe,
sem mexer em nenhum coletor.

### Fase B — Fechar a classe do gap (não repetir isso de novo), maior esforço, opcional
Um checador que faça `grep`/`ast` em `data/**/*.py`/`jobs/*.py` por chamadas a
`registrar_tentativa("<nome>", ...)` e confira se `<nome>` existe em `REGISTRO_COLETORES` (CI ou
`auditar_registro_coletores()` estendido) — fecharia estruturalmente a classe de bug da seção
2.1, que já se repetiu pelo menos 7 vezes na história do projeto (Selic Copom, X Radar, NEWS
resumos, B3 composição, MACRO Cenário Global, Itaú carteiras, e agora CVM DFC/Balanço). Ideia
equivalente ao "catálogo gerado automaticamente + gate de CI" já sugerido em
`docs/auditoria-fincept-coletores-20261112.md` pra casas de Research — aplicável também aqui.
Decisão do Rodrigo: vale o esforço de um checador por AST, ou o padrão manual atual (pegar no
code review) é suficiente?

### Fase C — Investigar se o bloqueio da SEC (seção 2.2) também afeta produção
Requer acesso ao histórico real de `coletores_status` em produção (Supabase) pra "SEC EDGAR
(XBRL)" — este worktree não tem essa credencial. Se confirmado que produção sofre o mesmo
"Request Rate Threshold Exceeded", não há correção de código (é bloqueio de borda, mesma
categoria de XP/Genial) — só documentar como limitação aceita, igual às outras duas. Decisão do
Rodrigo: vale conferir no painel SAÚDE DOS DADOS de produção o histórico de "SEC EDGAR (XBRL)"
pra confirmar?

### Ordem recomendada
A primeiro (menor risco, maior retorno — dado que já existe só precisa aparecer). B é melhoria
estrutural, não urgente. C é só investigação (sem decisão de código), pode rodar em paralelo.

---

## 6. Avisos explícitos de risco/escopo

- **Nenhum código foi alterado nesta missão.** Este documento é só leitura + execução real +
  registro — nenhum commit em `data/coletores_status.py`, `data/saude_dados.py`,
  `data/agendamentos_saude.py` ou `ui/saude_dados_tab.py`.
- **Saúde dos Dados continua frente isolada (regra 8).** O plano da seção 5 é só proposta — cada
  fase, se autorizada, abre sua própria PR, isolada de qualquer outra mudança no projeto.
- **Merge só com autorização explícita (regra 2).** Esta PR é só o documento; não autoriza
  nenhuma das fases do plano.
- **SEC EDGAR (seção 2.2) tem uma lacuna de evidência explícita:** o teste real aqui rodou do IP
  deste sandbox, não da produção. Não afirmo que produção sofre exatamente o mesmo bloqueio —
  só que a causa most-provável (rate-limit de borda Akamai, não User-Agent) agora tem evidência
  real, o que antes não existia (fix de 2026-11-19 foi validado só via mock).
- **Nenhuma API paga, credencial nova ou conector comercial foi usado.** Todos os testes desta
  auditoria usam fontes públicas sem chave (BCB, CVM, B3, yfinance, Google News, feeds RSS/
  sitemap de research) ou já documentadas como sem custo adicional (X Radar testado só na
  ausência de credencial — comportamento esperado, sem gastar nenhuma cota paga).
- **Validação de produção:** não foi feita (sem acesso a Supabase/Streamlit Cloud de produção
  deste worktree) — declarado explicitamente, nunca alegado como testado.

---

## Referências

- `docs/lacunas-visao-360-20261126.md` — bloqueio da Genial (reconfirmado 2026-11-28, não
  retestado nesta auditoria).
- `docs/auditoria-fincept-coletores-20261112.md` — comparação de técnicas de coleta (não é
  auditoria de bug; sugestão de catálogo gerado por AST reaproveitada na seção 5, Fase B).
- PR `#348` (commit `02928e5`, 2026-11-19) — fix de diagnóstico/TTL do SEC EDGAR, validado só via
  mock na época; esta auditoria fecha essa lacuna com teste real (seção 2.2).
- `MANUAL.md`, seção "Disparo externo dos agendamentos" — histórico completo da limitação de
  `schedule` do GitHub Actions (seção 4 deste documento só confirma status inalterado).

# Drift-check — Comitê/Coordenador Central pós Fases A-F (valuation autônomo)

**Missão:** só drift-check, ZERO código novo, ZERO re-auditoria completa (regra 7 do
`CLAUDE.md`). Objetivo: confirmar, com leitura de código real + execução real de teste quando
possível, o que mudou desde `docs/auditoria-coordenador-analises-orfas-20261113.md` e
`docs/auditoria-comite-20261113.md` — e expor o que nenhuma das duas rodadas (nem a missão de
valuation de 2026-11-30, PRs #377-#382) ainda cobriu.

**Branch:** `worktree-agent-a88911d2ced548f59` (worktree isolado, a partir da `main` já
atualizada com as Fases A-F — `HEAD = 90bd2c7`, PR #382). Nenhuma mudança de código feita nesta
missão; só leitura + execução de suíte de teste já existente.

**Limitação de validação desta sessão (declarada, não escondida):** este worktree **não tem**
`.streamlit/secrets.toml` real (só `secrets.toml.example`) — confirmado via `Glob` em
`.streamlit/**`. A auditoria de 2026-11-13 (`auditoria-coordenador-analises-orfas-20261113.md`)
conseguiu consultar o Supabase real de produção porque rodava num worktree com credenciais
configuradas; este aqui não tem. **Nenhuma consulta real a produção foi feita nesta sessão** —
toda confirmação abaixo vem de leitura de código, histórico de git (commits reais já mergeados)
e execução da suíte de testes local (sem rede externa de produção, exceto onde indicado).
Onde isso limita uma conclusão, está marcado explicitamente como "não confirmado nesta sessão"
em vez de arriscado como fato.

---

## 1. JÁ RESOLVIDO desde a auditoria anterior

### 1.1 Causa raiz do travamento em EM_ANDAMENTO (serialização de date/datetime) — RESOLVIDO, confirmado no código atual

`data/coordenador_central/persistencia.py:75-97` ainda tem `_serializar_jsonb()` exatamente como
documentado em 2026-11-13 (commit `4aa50a8`, antes mesmo daquela auditoria) — comentário de
linhas 26-39 preservado, explicando o incidente real de 2026-11-05. Teste de regressão
`tests/test_scripts_encerrar_analises_orfas.py` + suíte de `persistencia` seguem passando.
Nenhum PR das Fases A-F tocou este arquivo. **Confirmado por leitura de código, não por
reprodução do bug.**

### 1.2 Timeout do executor incompatível com CVM em cache frio — RESOLVIDO, confirmado no código atual

`data/coordenador_central/fluxos.py:69` ainda define `_TIMEOUT_GRUPO_PRINCIPAL_SEG = 240`
(o fix aplicado em `auditoria-comite-20261113.md`, PR #314). `data/coordenador_central/executor.py`
mantém `_TIMEOUT_PADRAO_SEG = 30` só como default genérico de `executar_especialista`/
`executar_varios` — o grupo principal do Comitê (`analisar_ticker`) passa `timeout_seg=240`
explicitamente (`fluxos.py:286`). Teste de regressão
`test_analisar_ticker_usa_timeout_maior_pro_grupo_principal` ainda existe e passa:

```
python -m pytest tests/ -k "timeout_maior_pro_grupo_principal" -q
→ incluído no lote de 46 passed (ver seção 4)
```

### 1.3 Camada híbrida de IA (síntese Groq) nunca acionada em produção — RESOLVIDO na arquitetura, PARCIALMENTE no runtime (ver nuance)

Esta era o "achado crítico" do `auditoria-comite-20261113.md`: nenhum caminho de produção
passava `sintese_ia=True`. **Corrigido pela PR #345** (2026-11-23, "fia caminho de produção da
síntese de IA real (Groq) no Comitê"), confirmada presente no código atual:

- `config.py:593-640` — `config.sintese_ia_comite_ativa()` / `config.limite_sinteses_ia_comite_por_noite()`,
  lidas de env var primeiro (`SINTESE_IA_COMITE_ATIVA`, `MAX_SINTESES_IA_COMITE_POR_NOITE`),
  fallback pra `st.secrets`, default `SINTESE_IA_COMITE_ATIVA_PADRAO = False`.
- `jobs/comite_noturno.py:40-66,203-233` — `_deve_usar_sintese_ia()` com 3 guards independentes
  (ia_ativa / nunca repete ticker na rodada / teto de tickers-com-IA por noite); lido 1x por
  rodada, nunca dentro do loop. Confirmado: `ia_ativa = config.sintese_ia_comite_ativa()` chamado
  uma única vez em `executar()`.
- `ui/coordenador_tab.py:2061-2064` — checkbox `coord_sintese_ia_ativar` **agora existe**, só
  visível quando `config.sintese_ia_comite_ativa()` é verdadeiro (linha 2187 propaga
  `sintese_ia=usar_sintese_ia and not sugestao_clicada` pro `kwargs_fluxo`).

**Nuance real, não escondida**: nenhum dos dois caminhos de produção ativa isso por padrão hoje.
`.github/workflows/comite-noturno.yml` **não define** `SINTESE_IA_COMITE_ATIVA` nem
`MAX_SINTESES_IA_COMITE_POR_NOITE` nos `env:` do step (confirmado por leitura do workflow
completo) — então o job noturno real continua rodando com a IA desligada, exatamente como antes.
A diferença é que agora isso é **uma decisão de produto reversível por 1 env var** (sem precisar
de código novo), não mais uma limitação arquitetural. Classifico isso como **resolvido no nível
de arquitetura** (o gap que a auditoria de 11/13 apontou — "nenhum código de produção sabe pedir
IA" — não existe mais) e **decisão de produto ainda pendente** no nível de runtime (ninguém
ligou o switch). Não é um bug a corrigir nesta frente.

### 1.4 Roster do Comitê cresceu com Bear Case Analyst e Macro Analyst — confirmado, arquitetura do doc antigo está defasada neste ponto específico

`auditoria-comite-20261113.md` descreveu 5 pareceres comparáveis
(`market_researcher/earnings_reviewer/valuation_comparables/model_builder/valuation_reviewer`).
Hoje `pareceres.py:66-69` tem `IDS_ANALISTAS_COMITE` com **7** entradas — `macro_analyst` e
`bear_case` foram adicionados pelas Fases F (PR #382) e D (PR #379) da missão de valuation.
Confirmado:

- `pareceres.py:_parecer_bear_case` (linha 609) e `pareceres.py:_parecer_macro` (chamada em
  torno da linha 504/565) existem e produzem parecer próprio.
- **Nenhum dos dois tem entrada em `registro.py:REGISTRO`** (catálogo de especialistas/fontes de
  dado do executor) — decisão deliberada e documentada em comentário extenso em ambos os
  arquivos (`registro.py:301-352`, `pareceres.py:17-65`): Bear Case não busca dado novo (só
  reaproveita o que os outros pareceres já calcularam, então não cabe no padrão "fonte de dado
  isolada chamada em paralelo pelo executor"); Macro Analyst não entra porque Rf/IPCA são
  ticker-invariantes e contá-lo como especialista infla `_confianca` por desenho, não por achado
  real sobre o ticker.
- Ambos ficam **de fora** de `_divergencia_entre_analistas_comite` (confirmado em
  `consolidacao.py:178-220` — filtro por `_RECOMENDACOES_COMPARAVEIS = {COMPRA, VENDA, NEUTRO}`,
  as recomendações de bear_case/macro_analyst não entram nesse conjunto). Teste de regressão
  `test_bear_case_nunca_entra_na_divergencia_entre_analistas` e
  `test_macro_analyst_nunca_entra_na_divergencia_entre_analistas_comite` confirmados presentes e
  passando.

**Conclusão**: a tabela de "quem são os agentes de fato" do doc antigo (`auditoria-comite-20261113.md`,
seção "Por especialista") ainda descreve corretamente os 8 especialistas de `registro.py` (esse
catálogo não cresceu nas Fases A-F), mas **não é mais a lista completa de pareceres do Comitê** —
quem quiser a lista atual de "analistas com parecer" precisa somar os 2 novos
(`bear_case`/`macro_analyst`), que vivem só em `pareceres.py`, nunca em `registro.py`. Isso é
drift real do doc antigo, já coberto e explicado pela própria missão de valuation — não é um
achado novo desta sessão, só a confirmação pedida.

---

## 2. AINDA REAL, reconfirmado

### 2.1 Nenhum watchdog fecha análises travadas em EM_ANDAMENTO — AINDA REAL

Busca repetida (2026-12-01) por qualquer rotina de expiração/limpeza automática associada a
`coordenador_analises` não encontrou nada novo desde 11/13. Confirmado: nenhuma das Fases A-F
tocou `persistencia.py`, `comite_noturno.py` (fora do guard de IA) ou qualquer lugar que
revisite análises antigas. `jobs/comite_noturno.py:_tickers_com_analise_recente` continua
usando a janela de 18h só pra decidir **reprocessamento** (não fecha a linha antiga) — mesmo
comportamento documentado em 11/13.

### 2.2 `scripts/encerrar_analises_orfas.py` continua pronto, revisado, mas nunca executado com `--aplicar` — AINDA REAL

O script existe, inalterado desde a PR #312 (revisão técnica + piso de segurança em
`--limiar-horas`), e nenhum commit posterior o chamou com `--aplicar --confirmo`. Não há
qualquer menção em `CHANGELOG.md`/`PROGRESSO.md` a um encerramento real dessas linhas. Teste de
regressão (`tests/test_scripts_encerrar_analises_orfas.py`) continua passando:

```
python -m pytest tests/test_scripts_encerrar_analises_orfas.py -q → incluído no lote de 49 passed (seção 4)
```

**O que não pôde ser confirmado nesta sessão**: se as 20 linhas específicas de 2026-11-05
continuam `EM_ANDAMENTO` em produção hoje (12/01), ou se foram fechadas por alguma ação manual
fora do repositório (ex.: SQL direto no painel do Supabase). Este worktree não tem credenciais
reais — ver limitação declarada no topo do documento. O que É confirmável sem acesso a produção:
nenhum mecanismo automático existe no código para tê-las fechado, então, na ausência de uma
ação manual não documentada, é esperado que ainda estejam lá.

### 2.3 Migração `ia_hibrida_execucoes.sql` continua proposta, não aplicada — AINDA REAL (mesma ressalva de acesso)

`sql/ia_hibrida_execucoes.sql` ainda traz o comentário "PROPOSTO, NAO APLICADO em producao por
este agente" (linha 2). Nenhum commit das Fases A-F ou de #345 alterou isso. Combinado com a
regra do projeto (nenhum agente aplica schema em produção sozinho) e o padrão já registrado na
memória operacional (Rodrigo recusa passos manuais em painel externo como SQL do Supabase), a
hipótese mais provável é que a tabela ainda não existe em produção — **não confirmado por
consulta real nesta sessão** (mesma limitação de credenciais). Efeito prático, se ainda ausente:
quando `SINTESE_IA_COMITE_ATIVA` for ligada futuramente, a telemetria de IA híbrida vai
continuar falhando silenciosamente-mas-logada (isolada por try/except, nunca bloqueia a síntese
em si — comportamento já desenhado e correto).

### 2.4 Cobertura de research externa frágil (Genial bloqueada, `research_recomendacoes_historico` ausente) — fora do escopo desta frente, mas ainda real por reconfirmação da própria auditoria de valuation

Já reconfirmado pela auditoria de 2026-11-30 (seção 2.6 daquele documento, com teste real contra
rede de produção — `PGRST205` nas 5 chamadas testadas). Não é re-auditado aqui; só citado para
não ficar implícito que "ainda real" se limita só aos itens 2.1-2.3.

---

## 3. NOVO, não coberto antes

### 3.1 `jobs/coordenador.py` é um job DIFERENTE do Comitê — nome confuso, não é drift, é esclarecimento

Vale registrar explicitamente (não estava claro nos dois docs de 11/13, que falam só de
"Coordenador Central"): `jobs/coordenador.py` **não é** o motor do Comitê de Investimentos — é o
worker do "Coordenador de Inteligência / Backoffice" (auditoria separada,
`docs/auditoria-coordenador-inteligencia-20261029.md`), que agenda 4 rotinas independentes
(`registrar_achados_atuais`, `obter_sintese_mercado`, `x_radar.executar_ciclo`,
`embeddings.indexar_pendentes`) — nada a ver com `analisar_ticker`/especialistas/pareceres. Ele
grava em `coordenador_execucoes` (tabela do SCHEDULER puro), formato incompatível com
`coordenador_analises`/`coordenador_especialistas_execucoes` (tabelas do Comitê) — o próprio
`persistencia.py:2-5` já documenta essa distinção. **Não há drift aqui**: o código está
consistente com a auditoria de 2026-10-29, que não foi reaberta porque nada de relevante mudou
nele desde então (confirmado por `git log` — nenhum commit das Fases A-F o tocou). Registrado
aqui só para não confundir "Coordenador" (2 sistemas com nome parecido) em auditorias futuras.

### 3.2 `data/coordenador_central/executor.py` — sem retry automático, vaza 1 thread por timeout (desenho deliberado, nunca auditado explicitamente antes)

Lido na íntegra nesta sessão (107 linhas). Dois pontos que nenhum dos dois docs de 11/13 nomeia
explicitamente, embora sejam comportamento real e atual:

- **Nenhum retry automático em nível de executor.** Um especialista que falha ou dá timeout
  numa chamada de `executar_especialista`/`executar_varios` não é tentado de novo dentro da
  mesma análise — o resultado fica `disponivel=False` com `motivo_indisponivel` explícito. A
  única forma de "retry" é uma nova análise completa do mesmo ticker (manual, ou pela próxima
  rodada do Comitê Noturno depois da janela de 18h se o status não ficou em
  `_STATUS_QUE_EVITAM_DUPLICIDADE`). Isso é consistente com o resto do projeto (nunca inventa
  dado, degrada explicitamente) — não é um bug, é o comportamento real que vale documentar para
  quem for desenhar um retry mais inteligente no futuro.
- **Vazamento de 1 thread por timeout, por desenho, documentado na própria docstring do módulo**
  (linhas 12-20): como o `ThreadPoolExecutor` nunca é usado com `with` em
  `executar_especialista` (pra evitar que `shutdown(wait=True)` bloqueie o chamador esperando
  uma thread que nunca retorna), um especialista que trava de verdade (nunca retorna, nem com
  exceção) deixa uma thread "solta" rodando em segundo plano indefinidamente. A troca é
  deliberada e correta para o objetivo (nunca travar o chamador), mas é uma superfície real sob
  carga sustentada: se muitos especialistas travarem de verdade (não just timeout por lentidão,
  mas um loop infinito real, por exemplo) ao longo de muitas análises, o processo acumula
  threads vivas sem limite até reiniciar. **Não é um achado que exige correção imediata** — não
  há evidência de que algum especialista realmente trave sem retornar (os timeouts medidos em
  11/13 eram lentidão real da CVM, não travamento infinito) — mas nenhum dos dois docs de 11/13
  nomeia esse comportamento, e vale ficar registrado para quem for investigar uso de memória/
  threads do processo do job noturno no futuro.

### 3.3 Telemetria (`coordenador_especialistas_execucoes`) — paginação já corrigida antes desta frente, nada novo encontrado

`persistencia.py:_ler_execucoes_especialistas` (linha 264) já pagina corretamente (confirmado
por leitura: `.range()` com `_TAMANHO_PAGINA_EXECUCOES=1000`, ordenado por `id desc`, teto de
`_MAX_PAGINAS_EXECUCOES=20`). Esse bug ("painel de especialistas congelado" — leitura sem
paginação) já foi corrigido pela PR #368 (2026-11-26), antes desta frente. Nenhuma Fase A-F
tocou este módulo. **Não é drift nem achado novo** — confirmado só para fechar o item que a
missão pediu explicitamente ("telemetria em coordenador_especialistas_execucoes").

### 3.4 Nenhuma nova migração de schema foi necessária pelas Fases A-F — confirmado, sem gap de infraestrutura pendente

`sql/` não ganhou nenhum arquivo novo relacionado a `coordenador_central`/Comitê desde 11/13
(confirmado por listagem: só `coordenador.sql`, `coordenador_central.sql` pré-existentes). A
Fase E (histórico de debate) usa dado já persistido em `coordenador_analises.resultado` (jsonb),
sem coluna/tabela nova — consistente com o que a própria auditoria de valuation já havia
planejado (seção 4, Fase E: "dado já existe na tabela, isso é consulta/agregação nova, não
coluna nova"). Nada pendente de aplicação manual de schema nesta frente especificamente (ao
contrário de `ia_hibrida_execucoes.sql`, que é uma pendência pré-existente, não desta frente).

---

## 4. Validação (testes executados nesta sessão, local, sem rede de produção)

```
python -m pytest tests/ -k "coordenador or comite" -q
→ 348 passed, 2729 deselected (46.48s)

python -m pytest tests/ -k "timeout_maior_pro_grupo_principal or bear_case_nunca_entra or
  macro_analyst_nunca_entra or sintese_ia" -q
→ 46 passed, 3031 deselected (28.68s)

python -m pytest tests/test_comite_noturno.py tests/test_jobs_coordenador.py \
  tests/test_coordenador_central_executor.py tests/test_scripts_encerrar_analises_orfas.py -q
→ 49 passed (4.27s)
```

Nenhuma regressão. Nenhum código foi alterado nesta missão (drift-check é só leitura + teste
já existente).

**Não validado nesta sessão (limitação declarada)**: qualquer consulta real a
`coordenador_analises`/`coordenador_execucoes` em produção (Supabase) — este worktree não tem
`.streamlit/secrets.toml` real. Por isso, o estado atual exato das 20 linhas órfãs de 2026-11-05
e a existência real da tabela `ia_hibrida_execucoes` em produção **não foram reconfirmados por
execução real** — só por ausência de qualquer mecanismo de código que as teria alterado, que é
evidência indireta, não confirmação direta.

---

## Referências

- `docs/auditoria-coordenador-analises-orfas-20261113.md` — auditoria original das 20 linhas
  órfãs (causa raiz + script de encerramento, não executado).
- `docs/auditoria-comite-20261113.md` — auditoria original da arquitetura híbrida
  determinístico+IA (timeout do executor, camada de síntese opt-in, roster de 11/13).
- `docs/auditoria-valuation-autonomo-cenarios-20261130.md` — missão de valuation (Fases A-F,
  PRs #377-#382) que adicionou Bear Case Analyst e Macro Analyst ao roster de pareceres; não
  re-auditada aqui por instrução explícita da missão (fresca, 3000+ testes, revisão
  independente já feita).
- PR #345 — fiação do caminho de produção da síntese de IA real (resolve o achado crítico de
  `auditoria-comite-20261113.md`, seção "achado crítico").
- PR #368 — correção da paginação do painel de especialistas (telemetria), anterior a esta
  frente.

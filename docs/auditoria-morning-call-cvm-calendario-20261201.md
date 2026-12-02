# Auditoria — Morning Call, Earnings/CVM e Calendário

**Missão:** só auditoria + plano, zero código novo (Frente D de 8 frentes paralelas desta
rodada). Escopo: `data/morning_call_briefing.py`, `data/morning_call_editorial.py`,
`data/morning_call_historico.py`, `ui/morning_call_tab.py`, `jobs/morning_call.py`,
`jobs/morning_call_pdf.py`, `data/earnings/*`, `ui/cvm_tab.py`, `data/cvm.py`,
`ui/calendario_tab.py`, `data/eventos.py`, `data/eventos_coleta.py`,
`docs/morning-call-google-workspace-smtp.md`.

**Como este documento foi feito:** lendo o código real (não supondo) dos arquivos acima,
cruzando com `git log`/`grep` pra confirmar afirmações (nunca hipótese sobre código não lido),
executando `jobs/morning_call.py:gerar_preview()` com rede real (yfinance, Banco Central/Focus,
Google News) — **sem** disparar e-mail real — e rodando a suíte de testes pertinente
(`tests/test_cvm*.py`, `tests/test_morning_call*.py`, `tests/test_eventos*.py`,
`tests/test_earnings_*.py`). Este worktree não tem `secrets.toml`/variáveis de ambiente com
credenciais (Supabase/Resend/Groq/SMTP) — declarado explicitamente onde isso limitou a
validação (regra 6 do `CLAUDE.md`).

**Contexto prévio relevante:** não existe auditoria dedicada anterior desta área — só
evidências visuais pontuais (`docs/evidencias/morning-call-*`, `docs/evidencias/*cvm*`,
screenshots de UX) e menções de passagem em auditorias de outras frentes. A única referência
reaproveitável de verdade é `docs/auditoria-valuation-autonomo-cenarios-20261130.md` (achado da
conta CVM 3.06 não mapeada) e entradas específicas em `BACKLOG.md`/`PROGRESSO.md` sobre
`_cache_eventos()` — ambas verificadas de novo aqui, não re-auditadas do zero (regra 7 do
`CLAUDE.md`).

---

## 1. O que já existe de verdade (por peça do escopo)

### 1.1 CVM 3.06 (Resultado Financeiro) não mapeado — confirmado isolado ao WACC, não afeta Earnings/Morning Call

`data/earnings/cvm_dre.py:CONTAS_DRE` (linha 57-70) de fato não tem entrada para a conta
`3.06`. Busquei **todos** os consumidores reais (`grep -rn "resultado_financeiro\|3\.06"`) e só
há 2 ocorrências no repositório inteiro, as duas em
`data/coordenador_central/premissas_automaticas.py` (linhas 34 e 370) — já documentado na
auditoria de valuation (seção 1.1 daquele documento) como limitação conhecida e rotulada
(`metodo_wacc = "KE_PURO_FCFE_APROXIMADO"`). **Nenhum consumidor de Earnings/Morning Call/CVM
(`reviewer.py`, `editorial.py`, `cvm_balanco.py`, `cvm_dfc.py`, `jobs/morning_call*.py`,
`ui/cvm_tab.py`) lê ou assume essa conta.** `reviewer.py` usa EBIT (3.05) direto como base do
NOPAT no ROIC — por desenho, ROIC exclui resultado financeiro (é retorno operacional sobre
capital), então a ausência de 3.06 não quebra nada ali. **Conclusão: a lacuna é estritamente
local ao WACC do Comitê, confirmado por busca exaustiva — não é um problema novo pra esta
frente.**

### 1.2 Earnings Reviewer (CVM DRE/Balanço/DFC) — motor maduro, com diagnóstico de falha específico

`data/earnings/reviewer.py` (902 linhas) é o módulo mais robusto do escopo: separa Brasil
(`montar_nota_br`, via `cvm_dre.py`/`cvm_balanco.py`/`cvm_dfc.py`) de internacional
(`montar_nota_internacional`, via `sec_xbrl.py`), calcula ROIC real (alíquota efetiva real, não
uma alíquota-padrão), EBITDA histórico, dívida líquida, FCO/CAPEX/dividendos (sempre YTD,
nunca trimestre isolado — a CVM não desagrega DFC), e versiona cada nota como registro novo em
`earnings_reviews` (nunca sobrescreve). Bloqueio explícito e correto para banco/seguradora
(plano de contas COSIF incompatível, `SETORES_PLANO_CONTAS_INCOMPATIVEL`), com um teste de
sincronia (`tests/test_valuation_setorial.py`) garantindo que essa lista nunca diverge da lista
equivalente em `valuation_setorial.py`. `montar_nota_br` nunca inventa número ausente — cada
métrica indisponível vira uma limitação explícita, nunca um `None` silencioso.

### 1.3 Camada normalizada de eventos (`data/eventos.py`) — hierarquia RI > NEWS > PRAZO_CVM, honesta sobre o que não existe

O módulo documenta a própria investigação (2026-10-?? a 2026-10-05): não existe fonte
estruturada de data CONFIRMADA/ESTIMADA de resultado na CVM (só o prazo regulatório), então o
projeto construiu um coletor (`data/eventos_coleta.py`) que tenta RI da empresa → notícia
confiável → cai no prazo da Instrução CVM 480/2009. `mesclar_eventos`/`aplicar_cache_resiliente`
nunca deixam uma fonte mais confiável (CONFIRMADO/ESTIMADO) regredir pra PRAZO_CVM só porque uma
consulta pontual não respondeu — e marcam `_pode_estar_desatualizado`/`_fontes_alternativas`
quando isso acontece, **e confirmei que `ui/calendario_tab.py` (linhas 325 e 358) de fato
renderiza os dois marcadores pro usuário** — não é um sinal calculado e escondido.

### 1.4 Snapshot do calendário — desacopla UI de coleta cara, com fallback ao vivo

`calcular_calendario_cacheado` (chamada por `ui/calendario_tab.py` e por
`jobs/morning_call.py:_eventos_hoje`) lê um snapshot persistido por `coletor_local.py`
(Agendador de Tarefas do Windows, rodando na máquina do Rodrigo — arquitetura já documentada em
`MANUAL.md` linha 104, não é achado novo desta auditoria) e só recalcula ao vivo os tickers
ausentes do snapshot, ou o lote inteiro se nunca houve snapshot/Supabase estiver fora do ar.
Confirmado neste worktree (sem credencial Supabase): o fallback ao vivo funcionou de fato — ver
seção 3.

### 1.5 Documentos CVM (`data/cvm.py`) — mapa ticker→CNPJ resiliente, com 3 correções curadas confirmadas

`_mapa_ticker_cnpj` guarda o último mapa válido (`_ultimo_mapa_ticker_valido`,
`st.cache_resource`) pra nunca travar com `{}` por 24h numa falha transitória do FCA — mesmo
padrão replicado em `_ultimo_ipe_valido_por_ano`. As 3 correções manuais documentadas
(CSNA3/BPAC11/CMIN3, FCA preenchido com código legado/placeholder em vez do ticker real) estão
presentes e aplicadas **depois** do download do FCA (nunca antes), então uma correção futura da
própria CVM nunca seria sobrescrita por engano.

### 1.6 Morning Call texto (`jobs/morning_call.py`) — 8 seções obrigatórias, cada falha com fallback textual explícito

`montar_morning_call` nunca omite uma seção em silêncio: cotação indisponível, notícia
indisponível, agenda indisponível, cada um tem uma frase de fallback própria. `gerar_preview()`
é o modo de teste seguro — **nunca chama `jobs.email_utils.enviar_email`** (confirmado lendo o
código: a única chamada real de envio está em `executar()`/`enviar_teste()`, nenhuma delas é
tocada por `gerar_preview`) — usado nesta auditoria pra validar conteúdo com rede real sem
nenhum risco de spam (ver seção 3).

### 1.7 `_cache_eventos()` "nunca podado, mas seguro" — reconfirmado, com a conta atualizada

Já investigado em `BACKLOG.md`/`PROGRESSO.md` (reauditado em 2026-10-08, FASE 8): o dict
`st.cache_resource` cresce ~1 entrada por `(ticker, período)` já calculado, nunca é removido, mas
nenhuma entrada antiga é relida (lookup é sempre pelo período atual) e o processo reseta em todo
redeploy. **Ressalva real que a reaudição de 2026-10-08 não tinha**: a reforma estrutural do
universo do calendário (2026-10-24/25) expandiu de 84 tickers fixos pra ~500-600
(`universo_calendario()`, via CVM/FCA + BDRs + watchlists). Refazendo a conta com o número
atual: ~600 tickers × 4 períodos/ano ≈ 2.400 entradas novas/ano, cada uma um dict pequeno — ainda
desprezível (poucos MB mesmo depois de anos sem redeploy). **Conclusão inalterada: ainda seguro,
não precisa de poda** — só a premissa numérica da análise anterior estava desatualizada, não a
conclusão.

---

## 2. Lacunas e achados reais (confirmados no código, não suposição)

### 2.1 Earnings Reviewer nunca chega ao Morning Call — módulo-ponte construído, testado e nunca ligado (ACHADO PRINCIPAL)

`data/earnings/editorial.py` ("Módulo 3 — Morning Call Editor") converte 1 nota do Earnings
Reviewer (receita/lucro + variação a/a e t/t) num bullet no **mesmo formato** que
`jobs/morning_call.py:_linhas_noticias` já usa (`"- texto — link"`). A própria docstring do
módulo documenta o plano de integração: "o passo que falta é 1 linha em
`jobs/morning_call.py:montar_morning_call`, na seção '5. EMPRESAS E SETORES': chamar
`editorial.montar_chamadas_editoriais(notas)` [...] nenhuma mudança de estrutura, só mais uma
fonte de bullet na mesma seção."

**Confirmei que essa linha nunca foi escrita:**
- `grep -rn "earnings.editorial\|montar_chamadas_editoriais\|chamada_para_bullet" jobs ui data`
  só encontra as próprias definições em `data/earnings/editorial.py` — nenhum import, nenhuma
  chamada, em nenhum consumidor real.
- `git log --oneline --follow -- data/earnings/editorial.py` mostra **exatamente 1 commit**
  (`c134a53`, a criação do módulo, 2026-10-22) — nunca foi tocado de novo.
- Testado também o caminho do PDF (`data/morning_call_editorial.py:montar_edicao`, linha 1117):
  a chave `"empresas"` do dict de edição é só `{"cards": noticias_empresas, "agenda": ...}` —
  `noticias_empresas` vem 100% de notícias (Google News), zero dado de CVM/Earnings Reviewer.
- `data/morning_call_briefing.py` (linha 31-33) documenta a exclusão como deliberada
  ("'Fundamentos'/'Earnings' também ficam de fora — não são consumidos pelo Morning Call"), mas
  isso descreve o painel de alertas de confiabilidade, não a ausência do conteúdo em si — e não
  contradiz a intenção original do módulo 3 de alimentar a seção EMPRESAS E SETORES.

**Impacto real:** toda a infraestrutura madura de `reviewer.py` (receita, lucro, margem, ROIC,
dívida líquida, EBITDA, tendência trimestral, tudo rastreável e nunca inventado) fica invisível
pra quem só lê o Morning Call (e-mail ou PDF) — mesmo quando uma empresa da agenda de hoje
("4. AGENDA DE HOJE") publicou resultado e `reviewer.py` já conseguiria montar uma nota completa
sobre ele. O dado existe, foi coletado, a ponte para o formato certo existe e está testada
(`tests/test_earnings_editorial.py`, 99 testes passando) — só a chamada de 1 linha, documentada
desde a criação do módulo, nunca foi feita. Isso não é um bug de cálculo; é uma integração
planejada e abandonada no meio do caminho.

### 2.2 `gerar_preview()` não é "o mesmo texto que seria enviado", apesar do que a docstring diz

A docstring de `gerar_preview()` (`jobs/morning_call.py`) afirma: "Gera o Morning Call COMPLETO
(mesmo texto que seria enviado)". Comparando as duas implementações linha a linha:

- `gerar_preview()`: `texto = montar_morning_call(agora)` — e para aí.
- `executar()` (envio real): `texto = _com_aviso_atraso(_com_chamada_radar(montar_morning_call(agora), anexo_pdf), agora)`.

`_com_chamada_radar` insere a chamada `[RADAR SETORIAL]` (quando o PDF anexo tem radar) antes de
LIMITAÇÕES; `_com_aviso_atraso` insere o banner `[AVISO] Edição gerada às HH:MM [...] depois do
horário previsto` quando a edição sai atrasada. **Nenhum dos dois passa por `gerar_preview()`.**
Quem usa o preview pra decidir "a edição de hoje está OK pra ir pro ar" nunca vê esses dois
elementos reais — incluindo o aviso de atraso, que é justamente o tipo de sinal que se quer
confirmar antes de confiar num envio automático. Confirmado por leitura de código, não é uma
suposição sobre comportamento não testado.

### 2.3 `gerar_preview()` nunca exercita a geração do PDF (risco de falha não detectável pelo preview)

A maior parte do conteúdo "completo" do Morning Call (Brasil/Exterior/Empresas e Setores na
íntegra, radar setorial, teses de research, agenda econômica) vive **só no PDF anexo**
(`_montar_anexo_pdf`, chamando `data/morning_call_editorial.py:montar_edicao` +
`jobs/morning_call_pdf.py:gerar_pdf`) — o e-mail de texto é deliberadamente uma "capa de jornal"
resumida (ver docstring de `montar_morning_call_html`). `gerar_preview()` nunca chama
`_montar_anexo_pdf` — confirmado lendo o código e os testes (`tests/test_morning_call.py` testa
`_montar_anexo_pdf` isoladamente, nunca através de `gerar_preview`). `_montar_anexo_pdf` já tem
tratamento de falha (`except Exception: return None`, log explícito) — então uma falha real na
geração do PDF em produção degrada graciosamente pro envio sem anexo, nunca quebra o e-mail. Mas
**ninguém usando `gerar_preview()` pra validar uma edição antes de confiar no cron teria como
detectar essa falha específica** sem chamar `_montar_anexo_pdf` manualmente ou disparar
`enviar_teste()` de verdade.

### 2.4 Texto "e-mail (Resend)" desatualizado em 5 chamadas de `registrar_tentativa` — stale, mas confirmado sem impacto visível hoje

`jobs/morning_call.py` grava, em 5 pontos (linhas 962, 1006, 1021, 1043, 1114), a string fixa
`"[...] e-mail (Resend) por assinante"` como campo `fonte` da telemetria do coletor "MORNING
CALL". Isso está desatualizado: `jobs/email_utils.py:enviar_email` usa
`provedor = (os.getenv("EMAIL_PROVIDER") or "smtp").strip().lower()` — **SMTP/Google Workspace é
o provedor padrão** desde que `docs/morning-call-google-workspace-smtp.md` foi escrito, Resend é
só uma alternativa configurável. **Verifiquei se isso enganaria alguém olhando o painel SAÚDE
DOS DADOS**: não — `data/saude_dados.py` (linha 768) usa um catálogo estático
(`REGISTRO_COLETORES`) com `"fonte": "Macro+Mercado+NEWS agregados, e-mail (Resend/SMTP)"`
(já corrigido, cobre os dois), e `obter_painel_saude()` (linha 839) monta a linha exibida na UI
a partir **desse catálogo**, nunca do campo `fonte` gravado no banco pelo job. Ou seja: o texto
desatualizado existe de verdade na coluna `fonte` de `coletores_status` (tabela real), mas é
**morto** do ponto de vista de qualquer tela que o Rodrigo olha — só apareceria pra quem
consultasse a tabela bruta diretamente. Severidade baixa, correção trivial (atualizar a string
nas 5 chamadas), mas não é urgente.

---

## 3. Resultado real do teste (rede real, sem credencial de Supabase/Resend/Groq — 2026-12-01)

Executado `jobs.morning_call.gerar_preview()` neste worktree isolado. **Confirmado: nenhum
e-mail real foi enviado** — a função nunca chama `enviar_email` (ver seção 1.6); só
`gerar_preview()` foi chamado nesta sessão, nunca `executar()` nem `enviar_teste()`.

- **Rede real funcionou**: Yahoo Finance (Ibovespa −0,56%, Dólar +0,50%), Banco Central (Selic
  13,75%, CDI 13,65%), Boletim Focus (IPCA/Selic 2026/2027, com contagem real de respondentes),
  Google News (manchetes reais do dia, incluindo IPCA-15 de novembro). `valido=True`, nenhuma das
  8 `SECOES_OBRIGATORIAS` faltou.
- **AGENDA DE HOJE (seção 4) saiu vazia** ("Nenhum evento relevante identificado para hoje") e
  **EMPRESAS E SETORES (seção 5) também** ("sem fatos relevantes confirmados"). Isso é plausível
  sem ser um bug confirmado: sem credencial Supabase, `calcular_calendario_cacheado` caiu no
  fallback ao vivo pros ~84 tickers de `config.IBOVESPA_SETORES` (não os ~500-600 do universo
  completo — `_eventos_hoje` em `jobs/morning_call.py` usa só a lista curada, por design) e
  nenhum deles teve prazo/data batendo com 01/12/2026; a coleta de notícias do dia também
  simplesmente não trouxe manchete com ticker reconhecível nesta execução pontual. **Não dá pra
  afirmar que é um bug sem rodar em dias/horários diferentes** — registrado como observação, não
  como achado confirmado.
- **Assinantes ativos = 0**: esperado, sem credencial Supabase (`listar_assinantes_morning_call`
  degrada pra lista vazia/None quando o banco está fora do ar — comportamento correto, não um
  bug desta sessão).

### 3.1 Testes automatizados — zero regressão detectada

| Suíte | Resultado |
|---|---|
| `tests/test_cvm.py`, `test_cvm_ui.py`, `test_earnings_cvm_balanco.py`, `test_earnings_cvm_dfc.py`, `test_earnings_cvm_dre.py`, `test_eventos.py`, `test_eventos_coleta.py`, `test_eventos_universo_calendario.py` | **171 passed** |
| `tests/test_morning_call.py` + 10 arquivos irmãos (atraso, briefing, briefing_ui, editorial, pauta, pdf, pdf_edicao_real, tab_ui, tendencias, texto_camadas) + `test_workflow_radar_morning_call.py` | **230 passed** |
| `tests/test_analises_earnings_review_ui.py`, `test_earnings_editorial.py`, `test_earnings_reviewer.py`, `test_earnings_reviewer_balanco_fluxo_caixa.py`, `test_earnings_sec_xbrl.py` | **99 passed** (inclui chamadas reais à SEC EDGAR — ~3min) |

**Total: 500 testes, 0 falhas.** Nenhum sinal de regressão silenciosa nesta área — a suíte
pertinente está saudável hoje.

---

## 4. Plano de implementação faseado

Nenhuma fase abaixo foi implementada nesta missão (auditoria pura).

### Fase A — Ligar `data/earnings/editorial.py` ao Morning Call (resolve 2.1)
**Escopo:** a linha documentada na própria docstring do módulo — em
`jobs/morning_call.py:montar_morning_call`, seção "5. EMPRESAS E SETORES", buscar as notas do
dia (tickers na agenda de hoje com earnings já publicado, via `reviewer.montar_nota_br`/
`obter_ultima_versao`) e estender `linhas` com `editorial.chamada_para_bullet(c)` pra cada
chamada de `editorial.montar_chamadas_editoriais(notas)`. Decisão a alinhar com o Rodrigo: só
pra tickers da agenda de hoje, ou pra qualquer earnings publicado nas últimas 24-48h (pra não
perder resultado publicado fora do horário do cron)? Fazer o mesmo na seção "empresas" do PDF
(`data/morning_call_editorial.py:montar_edicao`), que hoje só tem notícias.
**Risco:** baixo-médio — é aditivo (mais uma fonte de bullet no formato já existente, mesmo
padrão de `_linhas_noticias`), mas toca o conteúdo real que chega ao assinante — regra 4 do
`CLAUDE.md` (revisão independente) se aplica.
**Dependências:** nenhuma técnica — o módulo já existe, testado, pronto.
**PR:** 1 PR, revisão independente, testes de regressão da suíte de Morning Call inteira
(230 testes) antes de reapresentar.

### Fase B — Corrigir a docstring/comportamento de `gerar_preview()` (resolve 2.2)
**Escopo:** decisão de produto primeiro — ou (i) `gerar_preview()` passa a aplicar
`_com_chamada_radar`/`_com_aviso_atraso` também (ficando de fato fiel ao texto real, exigindo
gerar o PDF antes — maior custo/tempo de preview), ou (ii) a docstring é corrigida pra não
prometer "mesmo texto que seria enviado" e documentar explicitamente o que falta
(radar/atraso/PDF). (ii) é mais barato e já reduz o risco de alguém confiar demais no preview.
**Risco:** baixo (texto/comportamento de uma função de diagnóstico, não do conteúdo enviado a
assinante real).
**Dependências:** nenhuma.
**PR:** pode ir junto com a Fase C (mesma função, mesmo arquivo).

### Fase C — Expor a lacuna de cobertura de PDF no preview (resolve 2.3)
**Escopo:** opção mais simples (baixo risco): `gerar_preview()` passa a chamar
`_montar_anexo_pdf` também (mesmo custo que `executar()` já paga) e devolve um campo novo (ex.
`"pdf_gerado": bool`, `"pdf_erro": str|None`) — sem mudar o texto/html já devolvidos. Isso fecha
o gap sem tocar o contrato existente dos campos já testados.
**Risco:** baixo — é só mais uma leitura (chamada já existente, só não exercitada por este
caminho), não mexe em cálculo nem em dado exposto a assinante.
**Dependências:** nenhuma.
**PR:** 1 PR, pode ir junto com B.

### Fase D — Atualizar o texto "Resend" para refletir SMTP como padrão (resolve 2.4)
**Escopo:** trocar a string fixa nas 5 chamadas de `registrar_tentativa` em
`jobs/morning_call.py` de `"e-mail (Resend) por assinante"` pra algo como `"e-mail (SMTP/Resend)
por assinante"` — mesmo texto já usado no catálogo de `data/saude_dados.py`.
**Risco:** mínimo — string descritiva, não lida por nenhuma UI hoje (ver 2.4), zero efeito
funcional.
**Dependências:** nenhuma.
**PR:** trivial, pode entrar como 1 linha de limpeza em qualquer PR desta frente, ou isolado.

### Ordem recomendada
Nenhuma fase depende de outra. A (ligar Earnings ao Morning Call) é a de maior valor real e
deveria vir primeiro por impacto no assinante; B/C/D são baixo risco e podem ser feitas em
qualquer ordem, inclusive em paralelo.

---

## 5. Avisos explícitos de risco/escopo

- **Nenhum e-mail real foi disparado nesta auditoria.** Só `gerar_preview()` foi chamado;
  `executar()` e `enviar_teste()` nunca foram tocados nesta sessão — confirmado por leitura do
  próprio código antes de executar qualquer coisa, não só por intenção.
- **Validação de produção real (Supabase/Resend/Groq/SMTP) não foi possível neste worktree** —
  não há `secrets.toml` com credenciais nem variáveis de ambiente equivalentes (confirmado,
  `SUPABASE_URL`/`RESEND_API_KEY`/`GROQ_API_KEY` ausentes do ambiente). Isso significa: (i) a
  lista real de assinantes nunca foi consultada de verdade (sempre 0/None nesta sessão), (ii) o
  snapshot do calendário persistido por `coletor_local.py` não pôde ser lido (o teste caiu no
  fallback ao vivo, que é um caminho real e testado, mas não é o caminho que a produção usa no
  dia a dia), (iii) o resumo por IA do CVM (`obter_resumo_documento`) e a tradução de manchetes
  internacionais (Groq) não foram exercitados com chave real.
- **A seção 3 (AGENDA DE HOJE/EMPRESAS E SETORES vazias no teste de 2026-12-01) não é um achado
  confirmado de bug** — é uma observação de uma execução pontual, documentada como tal; não
  reclassificar como "confirmado" sem rodar de novo em outro dia/horário.
- **Earnings Reviewer continua sendo uma área própria** (regra equivalente à regra 8 do
  `CLAUDE.md` pra Saúde dos Dados, aplicada aqui por analogia de risco): a Fase A liga Earnings
  ao Morning Call, mas não deve alterar `data/earnings/reviewer.py`/`cvm_dre.py`/`cvm_balanco.py`/
  `cvm_dfc.py` em si — só consumir o que já existe, mesmo espírito de "ler, nunca reescrever" já
  aplicado noutras frentes.
- **Merge só com autorização explícita por PR (regra 2 do `CLAUDE.md`).** Este documento não
  autoriza merge de nada — nem de si mesmo. Cada fase futura abre sua própria PR e aguarda
  aprovação específica do Rodrigo.
- **Revisão independente obrigatória pra Fase A** (regra 4 do `CLAUDE.md` — "novo dado exposto
  ao usuário", já que passa a mudar o conteúdo real do e-mail/PDF que o assinante recebe). B/C/D
  são baixo risco mas, por tocarem o mesmo arquivo central (`jobs/morning_call.py`), a suíte de
  230 testes de Morning Call deve rodar sem regressão antes de qualquer uma delas ser
  reapresentada.

---

## Referências

- `docs/auditoria-valuation-autonomo-cenarios-20261130.md` — origem do achado "CVM 3.06 não
  mapeada"; esta auditoria confirma (seção 1.1) que o efeito é estritamente local ao WACC do
  Comitê, não um problema de Earnings/Morning Call/CVM.
- `BACKLOG.md` (seção "Auditoria 2026-10-08 (FASE 8)") e `PROGRESSO.md` — origem da conclusão
  "`_cache_eventos()` nunca podado, mas seguro"; esta auditoria reconfirma com o tamanho atual do
  universo do calendário (seção 1.7).
- `MANUAL.md` (linha 104) — arquitetura de `coletor_local.py` (Agendador de Tarefas do Windows),
  pré-existente, não um achado desta auditoria.
- `docs/morning-call-google-workspace-smtp.md` — confirma SMTP como provedor padrão real,
  usado para identificar o texto desatualizado da seção 2.4.

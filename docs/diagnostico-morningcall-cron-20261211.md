# Diagnóstico — Morning Call não executa no horário / burst de 8 execuções (2026-12-11)

Missão de **diagnóstico puro**, sem alteração de código, workflow, agendamento ou disparo real.
Todas as evidências abaixo vêm de `gh run list` / `gh run view --log` / `gh api` no repositório
real (`rodrigocostasouza2005-coder/Pregao`) e de leitura dos arquivos do worktree isolado
`pregao-diagnostico-morningcall-cron-20261211` (`origin/main` em `9fe8576`). Nenhum
`workflow_dispatch` foi disparado nesta sessão.

Convenção usada abaixo: **[FATO]** = observado diretamente em log/código/doc oficial, com a
evidência citada. **[HIPÓTESE]** = inferência lógica a partir de fatos confirmados, mas sem
observação direta do desfecho final.

## 0. Premissa do pedido — verificada, não assumida

O pedido original menciona "Vercel" e "cron-job.org configurado" como se já fizessem parte do
pipeline do Morning Call. Verificado neste repositório:

- **Vercel existe no repo, mas não participa do envio do Morning Call.** Há um app Next.js em
  `web/` (README: *"publicada na Vercel (projeto `pregao`, Root Directory `web`)"*), mas é um
  terminal **somente leitura** do que os jobs Python/Supabase já produziram — inclusive uma tela
  `app/(terminal)/morning-call/page.tsx` que só exibe a última edição gravada. Nenhum cron do
  Vercel, nenhuma rota `api/` de disparo, nenhuma referência a `morning_call` fora de leitura. O
  envio real do Morning Call continua 100% no GitHub Actions (`jobs/morning_call.py` via
  `.github/workflows/radar-morning-call.yml`), como já estava documentado no projeto. **[FATO]**
- **cron-job.org não está configurado neste repositório — é só uma recomendação em texto desde
  18/10, nunca executada.** `MANUAL.md:341-375` ("Disparo externo dos agendamentos") descreve o
  passo a passo (criar conta, token GitHub fine-grained, 3 jobs POST em `workflow_dispatch`), e a
  própria linha 357 registra: *"Pendente de ação do Rodrigo (não pode ser feito por um agente): o
  passo a passo abaixo (cron-job.org) descrito desde 18/10/2026 ainda não foi executado em
  produção"*. Não há secret, webhook, endpoint ou token no repo relacionado a cron-job.org — é
  texto de instrução, não configuração ativa. Confirmado de forma independente: dos **últimos 150
  runs do workflow** (19/11 a 11/12), **100% têm `event: "schedule"`, zero `workflow_dispatch` e
  zero `repository_dispatch`** — se o cron-job.org estivesse ativo, apareceriam disparos
  `workflow_dispatch` no histórico, e não aparecem. **[FATO]**

Conclusão da premissa: o problema está **inteiramente dentro do GitHub Actions** (agendador
`schedule` nativo) e da lógica de `jobs/morning_call.py`, não em Vercel nem em cron-job.org — este
último nunca chegou a entrar em operação.

## 1. Linha do tempo real (últimos ~5 dias, `gh run list` + `gh run view --log`)

| Quando (UTC) | Quando (BRT) | Run ID | Job executado | `github.event.schedule` | Resultado |
|---|---|---|---|---|---|
| 07/12 22:42:57–08/12 00:04:17 | 07/12 19:42–21:04 | 8 runs¹ | morning-call (8/8) | `3 9`,`17 9`,`27 9`,`38 9`,`52 9`,`7 10`,`27 10`,`47 10` (em ordem) | **Todos bloqueados** — chegaram 19:43–21:05 BRT, depois do corte das 17:00 → 0 e-mails |
| 08/12 21:17:32–22:06:14 | 08/12 18:17–19:06 | 8 runs² | morning-call (8/8) | mesmos 8, mesma ordem | **Todos bloqueados** — chegaram 18:18–19:06 BRT → 0 e-mails |
| 09/12 23:59:19–10/12 01:08:48 | 09/12 20:59–10/12 22:09³ | 8 runs⁴ | morning-call (8/8) | mesmos 8, mesma ordem | **Todos bloqueados** — chegaram 21:00–22:09 BRT → 0 e-mails |
| 10/12 04:01:51 e 08:48:10 | 10/12 01:01 e 05:48 | 2 runs | radar (morning-call `skipped`) | não impresso (job radar não loga o schedule) | Radar executado fora da janela 10h-17h BRT (catch-up atrasado do dia anterior) |
| **10/12 23:30:24–11/12 00:56:07** | **10/12 23:30–11/12 00:56** | **8 runs⁵** | **morning-call (8/8)** | mesmos 8, mesma ordem | **1 enviado, 7 bloqueados** — ver seção 2 |
| 11/12 03:30:57 e 07:07:38 | 11/12 03:30 e 07:07 | 2 runs | radar (morning-call `skipped`) | não impresso | Radar executado fora da janela 10h-17h BRT de novo |

¹ IDs 47936983131…47950325351. ² IDs 48163497049…48172640522. ³ horário de chegada cruzou o dia
(20:59 BRT de 09/12 até 22:09 BRT de 09/12 — não cruzou meia-noite, ao contrário da linha 5). ⁴ IDs
48435572537…48445902504. ⁵ IDs 48698649782, 48699680834, 48700696176, 48701404088, 48701971979,
48704129521 (este enviou), 48707390861, 48709403630.

**Padrão confirmado em 3 ocorrências independentes nos últimos 5 dias:** o burst de exatamente 8
execuções do job `morning-call`, cada uma carregando um `github.event.schedule` **diferente** dos
8 definidos no workflow, entregues em sequência com 5–20 min de intervalo entre si — nunca em
paralelo (mais abaixo, por quê) — e nunca repetindo o mesmo slot duas vezes no mesmo burst.
**[FATO]**

## 2. Causa do burst de 8 — H1 confirmada, H2 falseada

**H1 (atraso/acúmulo no agendador do GitHub Actions, não um bug do PREGÃO) vs. H2 (reprocessamento
pela aplicação ou por disparo externo).**

- Os 8 `github.event.schedule` de cada burst são sempre os 8 crons **distintos** declarados no
  workflow (`3 9`, `17 9`, `27 9`, `38 9`, `52 9`, `7 10`, `27 10`, `47 10`), cada um aparecendo
  **exatamente uma vez** por burst, na ordem em que foram originalmente agendados. Isso é a
  assinatura de "a fila de disparos perdidos de um dia específico foi entregue de uma vez", não de
  "o mesmo job foi re-executado 8 vezes". **[FATO]**
- `concurrency: group: pregao-morning-call, cancel-in-progress: false` serializa as execuções do
  job `morning-call` (só 1 ativa por vez, sem cancelar as enfileiradas) — é por isso que o burst
  aparece como uma fila com 5–20 min de espaçamento, e não como 8 jobs simultâneos. **[FATO, lido
  no workflow]**
- **H2 falseada ativamente:** não há `repository_dispatch` definido no workflow; dos últimos 150
  runs, 0% são `workflow_dispatch`/`repository_dispatch`; 0 self-hosted runners cadastrados
  (`gh api .../actions/runners` → `total_count: 0`); repositório é público (sem limite de minutos
  de billing a considerar). Nenhuma evidência de disparo externo ou reprocessamento pela aplicação
  — a aplicação (`jobs/morning_call.py`) não tem nenhum mecanismo de retry/fila própria; ela só
  reage ao evento que o GitHub Actions entrega. **[FATO]**
- **Documentação oficial do GitHub Actions** (`docs/writing-workflows/.../schedule`, consultada
  nesta sessão): *"O evento `schedule` pode ser atrasado durante períodos de alta carga (...)
  início de cada hora é horário de alta carga; sob carga suficiente, alguns jobs na fila podem ser
  descartados."* O texto oficial fala em **descarte**, não em "entrega em lote depois" — mas a
  observação empírica acima (8 slots distintos entregues em sequência, atrasados 17h+) é mais
  consistente com uma fila interna do GitHub que eventualmente escoa em lote do que com descarte
  puro. **[FATO = o texto oficial; HIPÓTESE = a mecânica exata de "por que vira lote" não é
  documentada publicamente, só inferida da observação.]**

**Veredito:** **H1 confirmada por eliminação ativa de H2.** O burst de 8 é o acúmulo/entrega
tardia, pelo próprio agendador `schedule` do GitHub Actions, dos 8 slots de reserva de um dia
anterior — não duplicação nem reprocessamento pela aplicação PREGÃO. O mesmo padrão de atraso
também afetou o job `radar` nos últimos dias (seção 1, linhas 4 e 6), então não é específico do
Morning Call — é o agendador `schedule` em geral.

## 3. Achado novo desta sessão — a checagem "não enviar depois das 17h" é ciega à data

`jobs/morning_call.py:983` bloqueia o envio agendado quando `agora.time() >=
_CORTE_ENVIO_AGENDADO` (17:00 BRT, `data/morning_call_editorial.py:69`). Essa comparação usa só a
**hora do relógio**, nunca a data — e isso tem uma consequência real, observada ao vivo nesta
sessão:

- No burst de 09–10/12 (sem cruzar meia-noite: chegou entre 20:59–22:09 BRT), os 8/8 foram
  corretamente bloqueados — `20:59` a `22:09` são sempre `>= 17:00`. **[FATO]**
- No burst de 07–08/12 (idem, 19:42–21:04 BRT): os 8/8 corretamente bloqueados. **[FATO]**
- **No burst de 10–11/12, que cruzou a meia-noite BRT** (23:30 → 00:56), os 5 primeiros (23:30 a
  23:56 BRT) foram corretamente bloqueados — mas o **6º** chegou a **00:13:54 BRT do dia
  seguinte**, e `00:13 < 17:00` é **verdadeiro**: o guard não bloqueou. Log confirma:
  `[morning_call] assinantes_ativos=1 enviados=1 falhas=0 ja_enviados_hoje=0` (run `48704129521`,
  schedule `7 10 * * 1-5`, nominalmente devido a 07:07 BRT do dia anterior). O 7º e 8º, já no mesmo
  dia civil do envio, foram corretamente pulados pela idempotência diária (`já foi ENVIADO hoje`).
  **[FATO]**

Ou seja: **o mesmo mecanismo de corte que bloqueou 100% dos e-mails nos outros dois bursts
observados deixou passar 1 e-mail justamente porque o atraso foi grande o suficiente para cruzar a
meia-noite** — um atraso *maior* (17h28min, contado do horário nominal 06:03 BRT até a chegada do
1º do burst às 23:31 BRT do mesmo dia) acabou sendo tratado como "não tão atrasado" pelo guard,
porque a comparação não sabe que já é outro dia civil. Isto é um **bug de lógica confirmado por
observação direta em produção**, não suposição — é reprodutível: qualquer burst que cruze meia-
noite BRT terá o mesmo comportamento.

**Consequência em cadeia (mecanismo confirmado; desfecho ainda não observado — [HIPÓTESE]):** o
e-mail que escapou do corte foi gravado em `morning_call_execucoes` com `executado_em` = horário
real do envio (00:13 BRT de 11/12) e o assunto/data usam `agora.strftime('%d/%m/%Y')` → sai
rotulado como "Morning Call — 11/12/2026" (a data do dia em que foi *enviado*, não do slot
original de 10/12). A idempotência diária (`_ja_enviado_hoje`) é por **data civil BRT do
destinatário**, então esse envio **já ocupa a vaga de 11/12** para aquele assinante. Isso
significa que, quando os 8 slots de reserva de 11/12 forem eventualmente entregues pelo GitHub
(com o mesmo padrão de atraso dos últimos 5 dias, provavelmente ainda hoje à noite ou depois), a
checagem vai encontrar `já foi ENVIADO hoje` e pular — o assinante nunca vai receber a edição
"de verdade" de 11/12; o que ele recebeu foi uma edição datada de 11/12 mas montada com cotação e
notícias de 00:13 BRT (mercado fechado, fora da pré-abertura, apesar de marcada `[AVISO]
ATRASADA` no corpo). Até o momento da coleta de dados desta investigação (runs até 10:07:38 UTC
de 11/12), nenhum novo `morning-call` rodou ainda para confirmar esse desfecho ao vivo — por isso
fica marcado como hipótese derivada de mecanismo confirmado, não como fato observado.

## 4. Conteúdo: horário real vs. nominal

`jobs/morning_call.py:982`: `agora = agora or datetime.now(TZ_SP)` — **todo o conteúdo (cotações,
notícias, assunto, aviso de atraso) é montado com o horário REAL de execução, nunca com o horário
nominal do cron.** `_edicao_atrasada(agora)` (linha 723) compara contra `_LIMITE_HORARIO_PREVISTO
= time(7, 30)`; se atrasada, o assunto ganha sufixo `"(enviado às HH:MM, com atraso)"` e o corpo
recebe um aviso `[AVISO] Edição gerada às HH:MM (...) cotações e notícias refletem esse momento, não
a pré-abertura` (linha 735-742). **[FATO, lido no código]** — isso é o design correto para o caso
"atrasado mas ainda no mesmo dia civil"; o gap da seção 3 é que esse mesmo sinal de "atrasado" não
impede o envio quando o atraso cruza para o dia civil seguinte.

## 5. Integridade operacional

- **Pode o mesmo Morning Call (mesmo assinante, mesmo dia útil) ser enviado mais de uma vez?** Na
  prática observada, não: idempotência por `(destinatario, data civil BRT)` via `SELECT` antes do
  envio (`_ja_enviado_hoje`, check-then-act, sem `UNIQUE` constraint na tabela
  `morning_call_execucoes` — confirmado em `sql/radar_research.sql:47-54`, só `id` é chave). A
  corrida teórica (2 execuções concorrentes lendo "não enviado" ao mesmo tempo e enviando as duas)
  é bloqueada não pelo banco, mas pelo `concurrency: group: pregao-morning-call,
  cancel-in-progress: false` do workflow, que serializa toda execução do job — confirmado nos 3
  bursts observados, nunca houve 2 jobs `morning-call` com `startedAt` sobreposto. **[FATO]** O
  risco residual é só teórico: se um dia existir um segundo caminho de disparo fora deste grupo de
  concorrência (ex.: cron-job.org ativado chamando o mesmo `workflow_dispatch`, que cai no MESMO
  grupo — ou um script local rodando `python -m jobs.morning_call` fora do Actions, que NÃO entra
  nesse grupo), a única proteção restante seria o `SELECT` sem lock, que tem uma janela de corrida
  teórica sem backstop de banco. Hoje isso não está acontecendo (cron-job.org inativo, confirmado
  na seção 0).
- **Uma execução atrasada pode sobrescrever/substituir informação mais recente?** Não há
  "sobrescrita" — cada envio é um `INSERT` novo em `morning_call_execucoes` (nunca `UPDATE`), então
  o histórico nunca perde registro antigo. O risco real não é sobrescrita, é **supressão**: o
  mecanismo da seção 3 pode fazer uma edição atrasada (com dado de madrugada) "tomar a vaga" de
  uma edição correta que ainda nem tentou rodar — não porque o dado novo é apagado, mas porque a
  tentativa seguinte nunca dispara o envio (idempotência vê "já enviado hoje" e para). **[FATO o
  mecanismo; HIPÓTESE o desfecho futuro, ver seção 3]**
- **O sistema distingue horário programado de horário efetivo em algum log/metadado
  persistido?** Só parcialmente. `morning_call_execucoes.executado_em` grava o horário real
  (`agora`), mas **não há coluna para o `github.event.schedule` nominal** — o slot original (ex.:
  "06:03 BRT") só existe no log efêmero do GitHub Actions (step "Diagnosticar gatilho e horário
  real de início", `GITHUB_EVENT_SCHEDULE`), que não é persistido em nenhuma tabela. Para
  reconstruir a linha do tempo desta investigação foi necessário usar `gh run view --log`
  diretamente — o painel SISTEMA → AGENDAMENTOS (`ui/sistema_tab.py`, citado em `MANUAL.md:356`)
  mostra última tentativa/sucesso/erro, mas, pelo que a leitura do MANUAL.md indica, não guarda o
  slot nominal original junto do registro. **[FATO quanto à ausência de coluna; não verificado em
  runtime se `ui/sistema_tab.py` expõe isso de outra forma — fora do escopo de leitura desta
  missão.]**

## 6. Onde está o problema (veredito)

- **GitHub Actions (agendador `schedule`) — SIM, é a causa raiz do atraso e do burst.** Confirmado
  por 3 ocorrências recentes + documentação oficial do GitHub sobre não-garantia de entrega sob
  carga.
- **cron-job.org — NÃO é causa, porque nunca foi ativado.** É a mitigação recomendada desde
  18/10/2026 e continua pendente de uma ação pessoal do Rodrigo (criar conta + token), que nenhum
  agente pode fazer por ele.
- **Vercel — NÃO tem relação com o Morning Call.** Existe no repo só como terminal de leitura
  (`web/`), publicado separadamente, sem nenhum papel no agendamento ou envio.
- **Aplicação (`jobs/morning_call.py`) — parcialmente.** O pipeline de envio em si está correto
  (idempotência, degradação seguras, não link ao GitHub Actions ficar vermelho por atraso). Mas
  tem um **bug de lógica real e confirmado** (seção 3): o guard anti-envio-tardio compara só hora
  do relógio, ignorando a data civil, permitindo 1 envio real "furar" o bloqueio quando o atraso
  cruza meia-noite BRT — e esse envio, por sua vez, pode consumir a vaga de idempotência do dia
  seguinte, possivelmente suprimindo a edição legítima daquele dia (hipótese fundamentada, desfecho
  não observado ao vivo nesta sessão porque ainda não aconteceu de novo).

## 7. Por que exatamente 8

O workflow define exatamente 8 crons de Morning Call (1 principal `3 9` + 7 reservas: `17 9`,
`27 9`, `38 9`, `52 9`, `7 10`, `27 10`, `47 10`), todos em dias úteis (`1-5`). Quando o agendador
do GitHub acumula e entrega em lote os disparos perdidos de um dia, ele entrega **todos os que
estavam pendentes daquele workflow para aquele dia** — e como são exatamente 8 definidos, o lote
tem exatamente 8 itens, um por slot, na ordem cronológica original. Não há coincidência numérica
além disso: 8 é simplesmente a quantidade de crons de Morning Call configurados.

## 8. Três alternativas de solução (não implementadas, apenas descritas)

1. **Ativar o disparo externo via cron-job.org (mitigação já documentada, ação do Rodrigo).**
   Não resolve a causa raiz (o `schedule` do GitHub continua não-confiável), mas dá um caminho de
   entrega pontual independente dele. Exige o passo pessoal já descrito em
   `MANUAL.md:341-375` (conta + token) — nenhum agente pode executar isso.
2. **Corrigir o guard de corte (`_CORTE_ENVIO_AGENDADO`) para ser consciente de data, não só de
   hora.** Em vez de `agora.time() >= 17:00`, comparar a data civil BRT do slot nominal (derivável
   do dia em que o run foi efetivamente enfileirado, ou simplesmente: se o envio ocorre fora da
   janela 00:00–17:00 do MESMO dia em que o `github.event.schedule` nominal "deveria" ter
   disparado) com a data real de execução — e bloquear sempre que houver virada de dia, não só
   quando a hora do relógio já passou das 17h. Corrige o leak observado na seção 3 sem depender de
   infraestrutura externa.
3. **Migrar o agendamento do Morning Call (e do Radar) para um runner com cron mais confiável —
   ex.: GitHub Actions self-hosted com `systemd timer`/`cron` local, ou mover o disparo para um
   serviço com SLA de agendamento (incluindo o próprio cron-job.org, ou alternativa paga) como
   única fonte de verdade, desligando o `schedule` nativo do GitHub Actions por completo** (hoje
   ele permanece ligado "em paralelo" à mitigação recomendada). Resolve a causa raiz de forma mais
   definitiva que a opção 1, com mais esforço de infraestrutura.

## 9. Recomendação técnica

Prioridade imediata, por ser a única correção 100% dentro do código e que fecha um bug real já
observado em produção: **alternativa 2** (guard de corte consciente de data). É uma mudança
pequena e local a `jobs/morning_call.py`/`data/morning_call_editorial.py`, não depende de nenhuma
ação externa do Rodrigo, e elimina o cenário concreto desta seção 3 (edição furando o corte e
possivelmente suprimindo a edição legítima do dia seguinte). Em paralelo — mas como decisão do
Rodrigo, não bloqueante — considerar a **alternativa 1** (cron-job.org) para reduzir a frequência
dos bursts em si, já que ela ataca a causa raiz do atraso do agendador, algo que a alternativa 2
não resolve (só contém o efeito colateral mais grave). A alternativa 3 é a mais robusta a longo
prazo, mas desproporcional ao problema atual enquanto as alternativas 1+2 não tiverem sido
tentadas.

# Auditoria (refresh) — Earnings/CVM, Morning Call e Calendário — 20261210

**Missão:** só auditoria, zero código novo. Esta é uma segunda passada sobre a mesma área de
`docs/auditoria-morning-call-cvm-calendario-20261201.md` (regra 7 do `CLAUDE.md` — não refazer
auditoria já concluída): aqui só se verifica o que mudou desde então (PR #424, de performance,
mergeada hoje; e a confirmação do estado real de PR #398) e dois itens que o documento de 12-01
já tinha identificado como precisando de reconfirmação ao vivo (cron do GitHub Actions).

**Como foi feito:** lendo o diff real de `aa4db4f` (#424) e `9150538`/`53338ce` (#398), rodando
extração real (rede CVM real, sem mock) de BPA/BPP/DRE/DFC de PETR4 num processo com cache frio,
reproduzindo em teste isolado (mock de `requests.get`/`baixar_zip_itr_bruto`) o comportamento de
falha do cache compartilhado, consultando `gh run list`/`gh run view --json jobs`/`--log` no
repositório real dos últimos 3 dias corridos (08-10/12), e rodando a suíte pertinente
(`pytest tests/ -k "earnings or cvm or morning_call or editorial"`). `.streamlit/secrets.toml`
real estava disponível neste worktree — as chamadas de rede à CVM e ao GitHub são reais.

---

## 1. Pista 1 — PR #424 (`cvm_itr_zip.py`, cache compartilhado do zip da CVM)

### 1.1 Confirmado: o cache compartilhado funciona corretamente no caminho de sucesso

Rodei `cvm_balanco.obter_balanco_trimestral("PETR4", 2026, 2)` seguido de
`cvm_dre.obter_dre_trimestral("PETR4", 2026, 2)` e `cvm_dfc.obter_fluxo_caixa_trimestral("PETR4", 2026, 2)`
num processo com cache frio (nenhuma chamada de rede feita antes):

- BALANÇO: **8.0s** (download real do zip 2026, ~alguns MB, confirmado via rede real à CVM).
- DRE: **1.0s** (reaproveitou o mesmo zip já em cache — nenhum novo download).
- DFC: **1.0s** (idem).

Os três DataFrames resultantes têm a forma e os valores esperados (`data/earnings/cvm_balanco.py:125-178`,
`cvm_dre.py:155-217`, `cvm_dfc.py:160-214`) — receita líquida, EBIT, lucro líquido, FCO/CAPEX/dividendos
de PETR4 2T26 saíram com números plausíveis e com a mesma estrutura de dict que os testes mockados já
validam (`tests/test_earnings_cvm_dre.py`, `test_earnings_cvm_balanco.py`, `test_earnings_cvm_dfc.py` —
596 testes, ver seção 4). **Confirmado: o ganho de performance é real e os dados não mudaram de forma.**

### 1.2 Confirmado: nenhum módulo mascara a falha compartilhada como sucesso

Lendo os 3 módulos (`cvm_balanco.py:85-106`, `cvm_dre.py:112-135`, `cvm_dfc.py:95-106`), cada uma das
5 funções cache_data (`_bpa_itr_ano`, `_bpp_itr_ano`, `_dre_itr_ano`, `_dfc_itr_ano("MI")`,
`_dfc_itr_ano("MD")`) continua chamando `registrar_tentativa(..., execucao_ok=False, erro=...)` com seu
próprio texto quando `_baixar_csv_do_zip`/`baixar_zip_itr_bruto` devolve `None` — nunca herda um
"sucesso" de outro módulo. **Testado de verdade** (mock de `baixar_zip_itr_bruto` → `None`, ver
`/tmp/test_failure_independent.py` desta sessão): os 3 módulos geraram **5 registros independentes**,
todos `execucao_ok=False`, cada um com seu próprio motivo (`"download/parse do BPA 2099 falhou"`,
`"... BPP ..."`, `"... zip ITR ..."`, `"... DFC_MI ..."`, `"... DFC_MD ..."`). O painel SAÚDE DOS DADOS
(`data/saude_dados.py:720,736,747`) já cataloga os 3 nomes de coletor separadamente — reportaria os 3
como falhos simultaneamente, refletindo a realidade, não mascarando nada.

### 1.3 ACHADO REAL (não documentado na PR): o cache compartilhado troca 5 chances independentes de
sucesso por 1 chance única — "zero mudança de comportamento externo" é falso no caminho de falha

Antes da PR #424, cada um dos 5 pontos de coleta (BPA, BPP, DRE, DFC-MI, DFC-MD) fazia sua **própria**
chamada `requests.get()` independente para o mesmo zip da CVM — uma falha transitória de rede (timeout,
blip) numa dessas 5 chamadas não afetava as outras 4, que tentavam a rede de novo, em momentos
ligeiramente diferentes. Depois da PR, as 5 compartilham **uma única** chamada de rede por
`(URL=ano)`, cacheada por `st.cache_data(ttl=6h)` em `cvm_itr_zip.py:46-59`.

**Testei isso de verdade** (`/tmp/test_shared_cache_fail.py` desta sessão, bare mode real do Streamlit,
não suposição): simulei uma falha na 1ª chamada (`requests.get` lança exceção) e sucesso disponível na
2ª chamada (mesma URL). Resultado:

```
1a chamada (falha simulada): None | calls.n = 1
2a chamada (mesma URL, rede agora OK): None | calls.n = 1
```

A 2ª chamada **nem tentou a rede de novo** — devolveu o `None` cacheado da 1ª falha, mesmo com a rede
"disponível" nesse instante simulado. Isso é o comportamento correto e documentado do `st.cache_data`
(a função captura a exceção internamente e devolve `None`, que é cacheado como qualquer retorno), mas
é uma mudança real de comportamento: **uma única falha transitória agora derruba os 5 demonstrativos
(BPA/BPP/DRE/DFC-MI/DFC-MD) por até 6 horas (TTL), quando antes só o(s) ponto(s) cuja chamada
individual coincidisse com o blip seria(m) afetado(s).** A docstring de `cvm_itr_zip.py:28-34` e a
mensagem do commit `aa4db4f` afirmam "zero mudança de comportamento externo" — isso é verdade para o
caminho de sucesso (confirmado na seção 1.1), mas **não é verdade para o caminho de falha**, que nunca
foi testado por nenhum teste existente (ver 1.4).

**Cenário de falha concreto:** a CVM tem uma instabilidade de rede de alguns segundos bem no momento em
que `reviewer.serie_historica_br` chama `cvm_itr_zip.pre_aquecer_anos` (ou em que a 1ª de BPA/BPP/DRE/DFC
é chamada) para o ano corrente. Antes: provavelmente 1 dos 5 demonstrativos ficaria `None` por até 6h,
os outros 4 funcionariam normalmente (nota do Earnings Reviewer sai com 1 métrica faltando, já tratado
como limitação explícita). Depois desta PR: **os 5 ficam `None` simultaneamente por até 6h** — a nota do
Earnings Reviewer para qualquer ticker daquele ano/período fica sem receita, sem lucro, sem dívida, sem
fluxo de caixa ao mesmo tempo, até o cache expirar ou alguém reiniciar o processo. Não é um dado errado
(nunca inventa número — seção 1.2 confirma isso), é uma disponibilidade pior numa janela de falha real
da fonte.

### 1.4 ACHADO: módulo novo sem nenhum teste dedicado

`tests/` não tem nenhum arquivo para `data/earnings/cvm_itr_zip.py` (confirmado:
`tests/test_earnings_cvm_balanco.py`, `test_earnings_cvm_dre.py`, `test_earnings_cvm_dfc.py` existem,
`test_earnings_cvm_itr_zip.py` não). Os 3 testes existentes mockam `_baixar_csv_do_zip` diretamente
(`patch.object(cvm_balanco, "_baixar_csv_do_zip", ...)` — ver `tests/test_earnings_cvm_balanco.py:58`,
`test_earnings_cvm_dre.py:36`, `test_earnings_cvm_dfc.py:50`), ou seja, **nenhum teste da suíte
pertinente exercita `baixar_zip_itr_bruto`/`pre_aquecer_anos` de verdade** — o comportamento
descrito em 1.3 (cache compartilhado de falha) não tem nenhuma rede de segurança automatizada. Os
"3309 passed"/"596 passed" citados na PR e nesta auditoria são reais, mas não cobrem este módulo.

**Severidade:** ALTO (1.3) — regressão real de resiliência, contradiz a afirmação da própria PR,
sem cobertura de teste (1.4), mas exige uma falha transitória real da CVM pra se manifestar (não é um
bug ativo hoje). MÉDIO (1.4) — lacuna de cobertura isolada, não achado de comportamento incorreto.

---

## 2. Pista 2 — `editorial.py`/PR #398: os 2 achados da revisão independente

**Correção de rota:** o crescimento de "+128 linhas" citado na missão é do **squash merge** de PR #398
(`9150538`, 2026-12-03) sobre `data/earnings/editorial.py` (108 inserções + 20 remoções = 128 linhas
alteradas no diffstat) — mas **os 2 achados da revisão independente foram corrigidos em
`data/morning_call_editorial.py`** (o renderer/seleção do PDF), não em `data/earnings/editorial.py`
(a ponte em si, que só ganhou o código de conexão). Confirmado via `git log --oneline --follow`: o
commit da revisão independente (`53338ce`, "remove horário fabricado do card de earnings no PDF") foi
squash-mergeado dentro de `9150538` junto com a feature, e toca só `data/morning_call_editorial.py`
(44 linhas) + 2 arquivos de teste — **nenhuma linha de `data/earnings/editorial.py` foi tocada por
essa correção.**

### 2.1 (a) Timestamp "0h00" fabricado — CONFIRMADO CORRIGIDO, e ainda presente hoje (12-10)

`data/morning_call_editorial.py:1080` tem `"data": None` (não `agora.date()`). O comentário em
`:1067-1080` documenta exatamente o bug original e o fix. Nenhum commit tocou este arquivo depois de
`9150538` (`git log --oneline --follow -- data/morning_call_editorial.py` — `9150538` é o topo).
**Confirmado: a correção está em produção, intacta, 7 dias depois.**

### 2.2 (b) "Earnings antes de notícias" só garantido no e-mail, não no PDF — CONFIRMADO AINDA É LIMITAÇÃO, NÃO FOI RESOLVIDO

`jobs/morning_call_pdf.py:801-802` (`_editoria`) continua ordenando por
`(fonte_confiavel, importancia)`, exatamente como documentado no comentário da correção de 12-03
(`:799-800`: "mesma ordem da seleção... fonte confiável antes, depois importância"). Não há nenhum
critério de ordenação próprio para earnings que force o card sempre ao topo — a limitação documentada
em `data/morning_call_editorial.py:102-124` (comentário em `_IMPORTANCIA_EARNINGS_CVM`) e `:1049-1055`
(docstring de `_cards_earnings_hoje`) segue vigente e sem nenhum commit desde então. **Confirmado:
ficou exatamente como a revisão independente deixou — documentado como limitação conhecida, não
corrigido.** Isso é consistente com a decisão registrada no próprio commit (corrigir isso exigiria
mudar o critério de ordenação de TODAS as editorias do PDF, fora do escopo daquela correção).

**Severidade:** BAIXO para os dois — (a) é uma confirmação de correção já efetiva; (b) é uma
limitação conhecida, documentada, de baixo impacto (ordem variável, nunca dado errado), sem mudança
de status desde 12-01.

---

## 3. Pista 3 — Cron do Morning Call: o padrão de atraso/descarte de 2026-11-13 CONTINUA, com evidência ao vivo de 08-10/12/2026

Usei `gh run list --workflow=radar-morning-call.yml` e `gh run view --json jobs`/`--log` no
repositório real (não é simulação). `.github/workflows/radar-morning-call.yml` continua com Morning
Call às 06:03 BRT + 7 reservas até 07:47 BRT (09:03-10:47 UTC) e Radar a cada 15 min das 13h-20h UTC,
dias úteis (confirma o estado documentado em `MANUAL.md:311,341-357`).

**Evidência real, dia a dia:**

- **Terça 08/12:** nenhum `schedule` disparou entre **06:43 e 21:17 UTC** (14h34 sem nenhum disparo,
  cobrindo 100% da janela de Radar das 13h-20h UTC e a maior parte da manhã). Depois, 9 disparos em
  lote entre 21:17 e 23:59 UTC. Confirmado via log do run `48163497049`: `github.event.schedule` era
  `"3 9 * * 1-5"` (06:03 BRT, o disparo PRINCIPAL do Morning Call) mas o run só começou às
  **21:18:05 UTC** — **12h15min de atraso**. O run `48172640522` tinha `schedule="47 10 * * 1-5"`
  (07:47 BRT, a ÚLTIMA reserva) e só rodou às **22:06:14 UTC** — **11h19min de atraso**.
- **Quarta 09/12:** só **2 execuções em todo o dia útil** (`gh run list --created 2026-12-09`): uma às
  04:41:55 UTC (madrugada) e outra às 23:59:19 UTC (meia-noite). **Nenhuma dentro de nenhuma das duas
  janelas desenhadas** (nem 09:03-10:47 UTC do Morning Call, nem 13h-20h UTC do Radar) — dia útil com
  apagão quase total do agendador.
- **Quinta 10/12 (hoje, até a hora desta auditoria):** 9 execuções entre 00:05 e 08:48 UTC, de novo
  todas fora da janela (a mais próxima, 08:48 UTC, ainda é antes do início às 09:03 UTC). O run
  `48445902504` (01:08:48 UTC) tinha `schedule="47 10 * * 1-5"` — que só pode ser a reserva de **09/12**
  (pois 10/12 ainda não tinha passado das 10:47 UTC) disparando **~14h22min atrasada**, já virando o
  dia. Os 2 runs de maior duração (`48508088789`, `48468842858`, ~2min cada, radar) rodaram às 08:48 e
  04:01 UTC — fora da janela de Radar (13h-20h UTC) por 4-9 horas.

`MANUAL.md:357` continua documentando a mitigação real (`cron-job.org`, disparo externo via
`workflow_dispatch`) como **"pendente de ação do Rodrigo... ainda não executado em produção"** desde
2026-10-18, sem nenhuma atualização desde 2026-11-13. A evidência ao vivo confirma: nada mudou — o
disparo `schedule` nativo do GitHub Actions continua descartando/atrasando por 11h a 14h+ em dias
reais da última semana, pior até que a medição de 2026-11-13 (que teve 1 dia com 16h08 de gap; agora
09/12 teve o dia útil praticamente inteiro sem nenhum disparo dentro da janela).

**Impacto real confirmado:** o Morning Call não está chegando de manhã, antes da abertura da B3 — está
chegando à noite ou de madrugada, quando chega, exatamente o problema que a missão "Frente 1" de
2026-11-12 tentou mitigar e que `MANUAL.md` já apontava como só resolvível por disparo externo.

**Severidade: CRÍTICO.** Confirmado com dados de produção reais dos últimos 3 dias corridos, não é
uma hipótese — o produto "ler antes da abertura da B3" está, de fato, falhando quase todos os dias
úteis desta semana. A causa raiz (confiabilidade do `schedule` nativo do GitHub Actions) e a única
mitigação real (disparo externo via `cron-job.org`) já estão documentadas desde 18/10 — o bloqueio é
exclusivamente a ação pendente do Rodrigo (criar a conta/token), não um problema de código.

---

## 4. Pista 4 — Suíte de testes pertinente

```
pytest tests/ -k "earnings or cvm or morning_call or editorial" -q
596 passed, 2716 deselected in 85.67s
```

Zero falhas, zero regressão detectável pela suíte. Como a seção 1.4 documenta, isso não cobre o
comportamento de falha do cache compartilhado (`cvm_itr_zip.py`), que só foi validado nesta auditoria
por teste manual fora da suíte.

---

## 5. Limitações desta auditoria

- A simulação de falha do cache compartilhado (seção 1.3) usa `requests.get` mockado num script
  isolado, não uma falha real da CVM capturada em produção — o comportamento do `st.cache_data`
  (cachear `None` por TTL) é determinístico e documentado, então a conclusão é sólida, mas não houve
  (nem seria razoável esperar) uma falha real da CVM durante a janela desta auditoria para confirmar
  end-to-end em produção.
- A evidência de cron (seção 3) é foto dos últimos 3 dias corridos (08-10/12) via API real do GitHub
  — suficiente para confirmar que o padrão de 2026-11-13 continua, mas não é uma série histórica
  completa desde então; pode haver dias melhores no meio que não foram verificados.
- Não toquei `data/earnings/reviewer.py`/`cvm_balanco.py`/`cvm_dre.py`/`cvm_dfc.py`/`cvm_itr_zip.py`
  em si (regra de "ler, nunca reescrever" desta frente) — os achados acima são leitura + teste
  isolado, nenhuma linha de produção foi alterada nesta missão.
- Merge só com autorização explícita (regra 2 do `CLAUDE.md`). Este documento não autoriza nada.

## Referências

- `docs/auditoria-morning-call-cvm-calendario-20261201.md` — auditoria original, não refeita aqui
  (regra 7), só os itens explicitamente pedidos foram reconfirmados.
- `MANUAL.md:341-370` — histórico completo do problema de cron, incluindo a medição de 2026-11-13
  usada como baseline de comparação na seção 3 deste documento.
- Commits `aa4db4f` (#424), `9150538`/`53338ce` (#398) — base de todo o diff analisado nas seções 1-2.

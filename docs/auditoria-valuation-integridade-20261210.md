# Auditoria de integridade — Valuation/Comitê pós PR #425 (Rf normalizada)

**Escopo:** só investigação e documentação — ZERO mudança de código nesta missão
(instrução explícita do Rodrigo: "faz auditoria", não "corrige"). Nenhum arquivo
de produção (`data/coordenador_central/*`, `config.py`, `ui/*`) foi alterado;
nenhuma PR foi mergeada por este agente.

**Gatilho:** confirmar se a PR #425 (hoje, 2026-12-10, `d4fc862`, "normaliza Rf do
CAPM automático pra perpetuidade") deixou o P/VP Gordon (bancos/seguradoras) com
uma Rf desatualizada, já que o diff da PR só tocou `config.py`,
`data/coordenador_central/pareceres.py`, `data/coordenador_central/
premissas_automaticas.py` e `tests/test_premissas_automaticas.py` —
`valuation_setorial.py` não aparece no diff.

**Como esta investigação foi feita:** leitura completa de `pareceres.py`,
`premissas_automaticas.py`, `valuation_setorial.py`, `watchdog_orfas.py`,
`registro.py`, `historico_debate.py`, `modelagem.py`, `config.py` (constantes
`ERP_BRASIL`/`TAXA_REAL_NEUTRA_BCB`/`CRESCIMENTO_REAL_TETO_PADRAO`) e
`ui/coordenador_tab.py`; `git log`/`git show` dos commits `d4fc862` (#425),
`4e3bd38` (#423) e `e0230f7` (#422); execução real do pipeline de produção
(`data.coordenador_central.premissas_automaticas.montar_premissas_automaticas`,
`data.coordenador_central.pareceres._parecer_valuation`,
`data.coordenador_central.valuation_setorial.calcular_pvp_justo_gordon`,
`data.coordenador_central.dcf.calcular_dcf`) contra rede real (yfinance, ANBIMA,
Focus/BC) em 2026-12-10, para BPAC11, ITUB4, SANB11, BBDC4, BBAS3, PINE4, RADL3,
TOTS3, LREN3, WEGE3; e consulta real ao Supabase de produção (tabela
`coordenador_analises`, 269 análises `CONCLUIDA` + contagem atual de
`EM_ANDAMENTO`), via `.streamlit/secrets.toml` já copiado para este worktree.
Nenhum número abaixo foi aproximado ou suposto. Suíte de testes executada
localmente (sem rede): `pytest tests/ -k "valuation or premissas or pareceres or
coordenador or dcf or gordon"` (489 passed) e `pytest tests/` completo
(3312 passed) — ambos sem regressão.

---

## CRÍTICO

### C1. A salvaguarda do #423 (que corrige exatamente o achado do #422) está correta no código, mas praticamente INERTE em produção — a causa raiz é concorrência no `comparaveis_setor`

**Contexto necessário:** `docs/auditoria-fallback-pl-setorial-20261208.md` (PR
#422, mergeada hoje) descreve o fallback mecânico de P/L setorial (
`pareceres.py:_parecer_valuation`) como estruturalmente cego a ROE/qualidade —
PINE4 (maior ROE do grupo) ganhando COMPRA e BPAC11/ITUB4/WEGE3 (ROE também
bons) ganhando VENDA pelo mesmo motivo espelhado. O briefing desta missão cita
essa auditoria como "achado NÃO corrigido ainda". **Isso está desatualizado**:
o commit `4e3bd38` ("fix(valuation): degrada confianca do fallback de P/L
setorial sem ROE/qualidade... (#423)") já implementa exatamente essa correção,
e — confirmado por `git log --oneline` — **foi mergeado ANTES** do commit de
documentação `e0230f7` (#422) entrar na `main` (ver achado M1 abaixo sobre essa
sequência confusa). O código real hoje (`pareceres.py:467-514,603-610`) tem:

- `roe_contradiz_pl_setorial` (linha 483-487): quando o fallback decide a
  recomendação (`alvo_dcf is None`) e o ROE próprio contradiz a direção do
  P/L (prêmio com ROE ≥ mediana do setor, ou desconto com ROE ≤ mediana), o
  rótulo vira `"... — BAIXA CONFIABILIDADE"` e a recomendação é rebaixada de
  COMPRA/VENDA para NEUTRO (linha 609-610) — nunca recalcula `preco_alvo`.
- `_pl_suspeito_por_pvp_roe` (linha 116-126): descarta o `pl` deste fallback
  quando ele é inconsistente com a identidade contábil P/VP = P/L × ROE
  (resolve o caso específico do BPAC11, EPS corrompido no yfinance).

**O que esta auditoria confirma, com dado real de hoje, é diferente**: a
salvaguarda `roe_contradiz_pl_setorial` depende de `roe_setor`
(`setorial.get("roe_mediana")`, de `data/radar.py:comparaveis_setor`), que só é
calculado quando ≥3 pares do setor têm ROE válido (`minimo_pares=3`,
`radar.py:375`). `comparaveis_setor` busca os indicadores dos pares via
`ThreadPoolExecutor(max_workers=len(pares))` (`radar.py:407`) — ou seja, todos
os pares de uma vez, em paralelo, no mesmo processo. Rodando o pipeline real
hoje (2026-12-10):

| Ticker | `roe_mediana` (produção, concorrente) | `roe_mediana_n` | ROE sequencial (mesmo processo, sem concorrência) |
|---|---|---|---|
| ITUB4 | `None` | **2 de 10 pares** | 9 de 10 pares com ROE válido (só BBAS3 ausente) |
| WEGE3 | `None` | **1 de 12 pares** | — |

Com `roe_mediana=None`, a condição `roe_contradiz_pl_setorial` nunca pode ser
`True` (ela exige `roe_setor is not None`) — a salvaguarda nunca dispara, não
porque o ROE da própria ação esteja ausente, mas porque o ROE dos PARES
degrada silenciosamente sob a concorrência real usada em produção. Rodando
`_parecer_valuation` real hoje (fundamentos + comparáveis + premissas
automáticas, pipeline completo, sem gravar nada em produção):

| Ticker | ROE próprio | `roe_mediana` (produção) | Recomendação real | Rótulo esperado se a salvaguarda disparasse |
|---|---|---|---|---|
| BPAC11 | 24,4% | `None` (mas `pl_suspeito=True`, Fix B cobre) | **INSUFICIENTE** (correto, Fix B funcionou) | — |
| PINE4 | 42,0% | `None` | **COMPRA** (+97,0%) | sem salvaguarda aplicável aqui (desconto, não prêmio — controle) |
| **ITUB4** | 21,0% (acima da mediana real dos pares) | `None` | **VENDA** (-38,5%), confiança plena | `"PRÊMIO RELATIVO COM ROE ACIMA DO SETOR — BAIXA CONFIABILIDADE"` → NEUTRO |
| **WEGE3** | 29,9% (ROE excelente) | `None` | **VENDA** (-59,1%), confiança plena | mesma coisa — NEUTRO |

**ITUB4 e WEGE3 reproduzem HOJE, com a correção já mergeada, o mesmo padrão
exato que a auditoria #422 reportou como bug** — VENDA de confiança plena para
papéis com ROE bom/excelente, sem nenhuma anotação de baixa confiabilidade —
porque o insumo que alimentaria a salvaguarda (`roe_mediana`) está sendo
descartado por um problema de concorrência de rede, não por ausência real do
dado (confirmado: sequencialmente, 9 de 10 pares de ITUB4 retornam ROE válido).

**Cenário de falha concreto:** um analista abre o Valuation Radar pra ITUB4 ou
WEGE3 hoje, vê "VENDA" com confiança plena (sem nenhum aviso de baixa
confiabilidade), e toma uma decisão de alocação achando que o sinal é robusto —
quando na verdade a única salvaguarda desenhada pra esse cenário específico
simplesmente não rodou, por uma falha de coleta que nada tem a ver com o
fundamento da empresa.

**Nota de transparência:** este problema de concorrência já era conhecido —
o próprio commit `4e3bd38` (#423) documenta como "achado colateral... fora do
escopo (não corrigido aqui)" que `roe_mediana_n` degradava para 1-2 sob carga
concorrente. Esta auditoria **reconfirma, com números reais e frescos de hoje
(2/10 e 1/12)**, que esse achado colateral não é um evento raro — é o
comportamento típico/reproduzível da coleta em produção, e sua consequência
prática (neutralizar a salvaguarda que o próprio #423 implementou) não estava
quantificada antes.

**Nenhuma correção foi feita aqui.** Fica para decisão do Rodrigo: o próximo
passo natural é corrigir `comparaveis_setor` (ex.: reduzir `max_workers`,
adicionar retry/backoff, ou buscar ROE dos pares sequencialmente só para esse
campo) — não mudar a lógica de `_parecer_valuation`, que já está correta.

---

### C2. A normalização de Rf da PR #425 reduziu o Ke estruturalmente e empurrou o gap Ke-g de vários tickers reais para BAIXO do limiar fixo `LIMIAR_KE_GAP_G_PP=15.0` — desativando silenciosamente a salvaguarda do #421 para casos que ela cobria ontem

A PR #425 mudou a Rf do CAPM automático de "curva ANBIMA à vista" (~14,5%)
para "Rf normalizada" (IPCA Focus × taxa real neutra do BC, ~10,6% hoje) — uma
correção metodológica correta e bem documentada (ver
`premissas_automaticas.py:22-51`). Efeito colateral real, confirmado com
execução do pipeline hoje: o Ke de praticamente todo ticker cai de forma
consistente (porque a Rf cai ~4 p.p. para qualquer beta), o que por sua vez
reduz o gap `Ke − g` usado por `texto_aviso_ke_gap_alto`/`LIMIAR_KE_GAP_G_PP`
(`valuation_setorial.py:334`, calibrado em 2026-12-07 contra a distribuição de
Ke **ANTIGA**, pré-#425 — comentário de `valuation_setorial.py:304-333` ainda
cita a faixa real medida naquela data, "13,7 p.p. a 21,7 p.p.").

**Dado real, hoje, 2026-12-10 (rede real):**

| Ticker | Método | Ke (hoje, pós-#425) | g | Gap Ke−g (hoje) | Dispara aviso (limiar 15pp)? | Recomendação real resultante |
|---|---|---|---|---|---|---|
| BPAC11 | P/VP Gordon | 23,59% | 6,90% | **16,69 pp** | Sim | — (bloqueado por Fix B, `pl_suspeito`, INSUFICIENTE) |
| ITUB4 | P/VP Gordon | 19,50% | 5,82% | **13,69 pp** | **Não** | VENDA (-38,5%), confiança plena |
| SANB11 | P/VP Gordon | 16,00% | 5,01% | **10,98 pp** | **Não** | VENDA (-40,9%), confiança plena |
| BBDC4 | P/VP Gordon | 21,58% | 6,64% | **14,94 pp** | **Não** (abaixo por 0,06pp) | — |
| **RADL3** | DCF | 20,02% | 6,90% | **13,13 pp** | **Não** | **VENDA (-47,8%)**, confiança plena |
| **TOTS3** | DCF | 20,00% | 6,90% | **13,11 pp** | **Não** | **VENDA (-79,8%)**, confiança plena |
| LREN3 | DCF | 23,37% | 5,45% | 17,92 pp | Sim | NEUTRO ("POTENCIAL DO DCF COM BAIXA CONFIABILIDADE") |

**O que isso significa na prática, comparado contra
`docs/auditoria-fallback-pl-setorial-20261208.md` (item 2, tabela, dado de
2026-12-08, ANTES da #425):** RADL3, TOTS3 e LREN3 estavam TODOS os três
protegidos pela salvaguarda do #421 (NEUTRO, "POTENCIAL DO DCF COM BAIXA
CONFIABILIDADE") naquela data. **Hoje, depois da #425, RADL3 e TOTS3 perderam
essa proteção** e saem como VENDA de confiança plena (-47,8% e -79,8%) — o
upside não mudou de natureza (ainda vem de um Ke estruturalmente alto vs. um
teto de crescimento perpétuo conservador), só ficou um pouco menor em
magnitude, o suficiente para cruzar um limiar fixo que não foi recalibrado
junto com a mudança de Rf. Só LREN3 (gap maior, por ter beta mais alto) ainda
dispara o aviso.

**Cenário de falha concreto:** um analista vê RADL3 (varejo farmacêutico,
negócio de qualidade conhecida) com "VENDA -47,8%" de confiança plena no
Comitê de hoje — dois dias atrás, o mesmo ticker, com o mesmo tipo de tensão
estrutural (Ke alto/g conservador), aparecia como NEUTRO com um aviso
explícito de baixa confiabilidade. A mudança de rótulo não reflete nenhuma
mudança de fundamento da RADL3 nem da metodologia de rejeição — é
exclusivamente um efeito colateral não recalibrado da correção de Rf.

**Nenhuma correção foi feita aqui.** Fica para decisão do Rodrigo: recalibrar
`LIMIAR_KE_GAP_G_PP` contra a distribuição de Ke pós-#425 (provavelmente um
valor mais baixo, dado que a Rf caiu ~4 p.p. para todo o universo) é uma
correção pequena e mecânica, mas ainda assim uma mudança de modelagem
financeira com efeito em qualquer ticker que hoje dependa dessa salvaguarda —
não decidida aqui.

---

## ALTO

### A1. Texto estático em `ui/coordenador_tab.py:2279` ainda descreve a Rf da sugestão manual de DCF como "curva ANBIMA de 5 anos" — falso desde a PR #425

```python
# ui/coordenador_tab.py:2278-2283
st.caption(
    "Valores abaixo = sugestão automática (CAPM: Rf da curva ANBIMA de 5 anos + beta "
    "do PREGÃO + ERP Damodaran; crescimento: ROE × (1 − payout), travado pela "
    "expectativa Focus de IPCA + crescimento real conservador). Edite qualquer campo "
    "pra sobrescrever só nesta análise."
)
```

Essa é a legenda mostrada ao analista na tela de "Montar análise" (seção de
premissas manuais do DCF), ao lado dos campos pré-preenchidos de WACC/
crescimento. Desde a PR #425 (2026-12-09), o `wacc` pré-preenchido nesses
campos (`_sugestao_pct("wacc", "ke")`, linha 2296, lendo de
`sugestao_dcf["_diagnostico"]["ke"]`) vem da **Rf NORMALIZADA** (IPCA Focus ×
taxa real neutra do BC), não da curva ANBIMA — confirmado com execução real:
para qualquer ticker testado hoje, `_diagnostico["rf"]` = 10,58% (normalizada)
≠ `_diagnostico["rf_vista_anbima"]` = 14,52% (curva ANBIMA, hoje só
diagnóstico). O texto nunca foi atualizado nas PRs #418/#425 (que corrigiram o
texto equivalente em `pareceres.py:_fonte_capm_e_g` e no Macro Analyst,
`pareceres.py:711-717`, mas não em `ui/coordenador_tab.py`) — único lugar
encontrado nesta auditoria (busca por `_rf_5anos`/"curva ANBIMA" fora dos
arquivos já corrigidos) com esse texto desatualizado.

**Cenário de falha concreto:** um analista editando manualmente o WACC antes
de rodar uma análise lê que a sugestão vem da "curva ANBIMA de 5 anos" (que
ele sabe estar em ~14,5% hoje) e estranha ver um número de WACC pré-preenchido
mais baixo (~16-24%, dependendo do beta) — ou, pior, aceita o número sem
questionar, acreditando (errado) que a metodologia é a antiga baseada no juro
à vista, quando na verdade já é a normalizada.

Nenhuma correção foi feita aqui — é uma troca de 1 string, de baixo risco, mas
fora do escopo desta missão (só auditoria).

---

### A2. `docs/auditoria-fallback-pl-setorial-20261208.md` (#422) está desatualizado em relação ao código desde o momento em que foi mergeado — risco de retrabalho/desinformação em auditorias futuras

Confirmado por `git log --oneline`:

```
d4fc862 fix(valuation): normaliza Rf do CAPM automatico ... (#425)
aa4db4f perf(earnings,mercado,carteira): ... (#424)
e0230f7 docs(auditoria): fallback mecanico de P/L setorial ... (#422)
4e3bd38 fix(valuation): degrada confianca do fallback de P/L setorial ... (#423)
f2c2dc1 fix(valuation): degrada COMPRA/VENDA ... gap Ke-g ... (#421)
```

O PR #423 (a correção) foi mergeado à `main` **antes** do PR #422 (a
documentação da auditoria original, que recomenda a mesma correção como uma
de três opções "para o Rodrigo decidir", seção 10). Ou seja: por numeração de
PR, #422 "deveria" vir antes de #423 — mas a ordem real de merge foi
invertida (branches abertos em ordem diferente da ordem de merge). O
resultado prático é que o CONTEÚDO do documento #422, tal como está
commitado hoje (seção 9: "Nenhuma correção foi implementada nesta
auditoria"), descreve um estado do código que **já não existia** no momento
em que o próprio documento entrou na `main`.

Esta missão recebeu como contexto inicial "docs/auditoria-fallback-pl-setorial-
20261208.md ... é um achado NÃO corrigido ainda" — formulação extraída do
conteúdo do próprio documento, sem checar se uma PR de correção subsequente
(por número, mas anterior por data de merge) já havia resolvido o ponto. O
achado C1 desta auditoria mostra que a correção existe, mas está
neutralizada por um bug diferente (concorrência em `comparaveis_setor`) — a
conclusão prática ("ainda vale a pena investigar isso") coincidentemente
continua certa, mas por um motivo totalmente diferente do que o contexto
inicial da missão presumia.

**Recomendação (não implementada aqui):** ao fechar/mergear uma PR de
auditoria (documentação pura), checar explicitamente se alguma PR de correção
relacionada já foi mergeada entre a criação e o merge da PR de doc — ou, mais
simples, preferir mergear PRs de documentação o mais rápido possível depois
de escritas, antes que outras PRs de código avancem no mesmo tema.

---

## MÉDIO

### M1. Threshold do watchdog de análises órfãs (960s) continua seguro, mas a margem empírica real caiu de ~46x para ~5x desde a calibração documentada

Consulta real ao Supabase de produção hoje (tabela `coordenador_analises`,
últimas 500 linhas com `status="CONCLUIDA"`, 269 com `duracao_ms` presente):

| Segmento | N | `duracao_ms` mínimo | `duracao_ms` máximo | Média |
|---|---|---|---|---|
| Todas as `CONCLUIDA` (amostra) | 269 | 3.842 ms | **190.937 ms** (VALE3, 2026-11-27) | 15.741 ms |
| Com síntese de IA real (`sintese_divergencia_comite_ia`/`sintese_qualitativa_research_ia` presentes no `resultado`) | 57 | 8.097 ms | 74.881 ms (PRIO3) | 22.220 ms |
| Sem síntese de IA | 212 | 3.842 ms | 190.937 ms (VALE3) | 14.000 ms |

`TIMEOUT_WATCHDOG_ORFAS_SEG = 960s` (`watchdog_orfas.py:95`) continua **seguro**
— 960.000ms ÷ 190.937ms ≈ **5,03x** de margem sobre a execução real mais lenta
já observada, e ≈ **12,8x** sobre a mais lenta já observada COM síntese de IA
ativa. Isso responde à pergunta do briefing ("o threshold é generoso ou curto
demais?"): ainda é generoso, não precisa ser aumentado.

Mas o comentário que documenta a calibração
(`watchdog_orfas.py:62-68`, citando a amostra de
`docs/auditoria-coordenador-analises-orfas-20261113.md`: "`duracao_ms` entre
3842ms e 21047ms... 960s é ~46x a execução real mais lenta já observada") está
**desatualizado**: um outlier real novo (VALE3, 190.937ms, quase 9x o máximo
daquela amostra antiga) já aconteceu em 2026-11-27, antes mesmo da ativação
da síntese de IA ter produzido qualquer dado. A margem real caiu de ~46x para
~5x num intervalo de menos de um mês — ainda confortável, mas a trajetória
(1 outlier de ~3 minutos observado) merece acompanhamento antes de presumir
que a margem vá continuar nessa faixa indefinidamente.

**Achado positivo, não listado como problema:** a consulta real a
`coordenador_analises` hoje mostra **0 linhas `EM_ANDAMENTO`** — nenhuma
análise órfã pendente neste momento. Isso é consistente com `executar_watchdog`
estar de fato fiado em `jobs/comite_noturno.py:190` (confirmado por leitura) e
funcionando como desenhado — o watchdog está ativo e aparentemente eficaz,
não só implementado em teoria.

Nenhuma correção foi feita aqui — é um ajuste de comentário/documentação,
opcionalmente acompanhado de uma reavaliação do múltiplo de margem
(`MARGEM_MULTIPLICADOR_TIMEOUT`), não decidido nesta auditoria.

---

## BAIXO (confirmações — não são bugs, fecham as perguntas do briefing)

### B1. `valuation_setorial.py` NÃO tem Rf própria/duplicada — a hipótese do briefing é refutada por leitura de código e execução real

`valuation_setorial.calcular_pvp_justo_gordon` (linha 365) nunca calcula Rf —
recebe `roe`/`ke`/`g`/`vpa` já prontos no dict `premissas` (contrato de
entrada, linhas 368-381). Quem monta esse dict é
`premissas_automaticas.montar_premissas_pvp_gordon` (linha 543), que **está
dentro do diff da PR #425** e usa `_rf_normalizada` (linha 589) — a MESMA
função usada por `montar_premissas_dcf` (linha 445). Não existe uma segunda
Rf, duplicada ou desatualizada, em `valuation_setorial.py`; o arquivo não
precisava entrar no diff porque não tem lógica de Rf nenhuma.

Confirmado com execução real hoje — `_diagnostico["rf"]` (Rf normalizada, a
que de fato entra no Ke) é **idêntico (10,5818%)** em todos os 6 tickers
testados, bancos (P/VP Gordon) e não-bancos (DCF):

| Ticker | Método | Rf normalizada usada | Rf ANBIMA à vista (só diagnóstico) |
|---|---|---|---|
| BPAC11 | P/VP Gordon | 10,5818% | 14,5236% |
| ITUB4 | P/VP Gordon | 10,5818% | 14,5236% |
| SANB11 | P/VP Gordon | 10,5818% | 14,5236% |
| RADL3 | DCF | 10,5818% | 14,5236% |
| TOTS3 | DCF | 10,5818% | 14,5236% |
| LREN3 | DCF | 10,5818% | 14,5236% |

### B2. `_fonte_capm_e_g` é texto compartilhado entre DCF e P/VP Gordon — consistente, confirmado com execução real

A mesma função (`premissas_automaticas.py:369`) monta o texto de
`fonte_premissas` para os dois caminhos. Comparando ITUB4 (P/VP Gordon) e
RADL3 (DCF), gerados na mesma execução: o trecho sobre Rf/beta/ERP é
**byte-a-byte idêntico** entre os dois (mesma Rf normalizada citada, mesma
Rf ANBIMA citada como contexto, mesma convenção) — só o trecho final
(`fonte_extra`, específico de cada método) difere. Não há inconsistência de
texto entre os dois motores.

### B3. Suíte de testes sem regressão

```
python -m pytest tests/ -k "valuation or premissas or pareceres or coordenador or dcf or gordon" -q
→ 489 passed, 2823 deselected (64.75s)

python -m pytest tests/ -q
→ 3312 passed (255.98s)
```

Nenhuma falha, nenhum teste pulado por erro de coleta.

---

## Limitações de validação desta sessão

- Consulta real ao Supabase de produção feita com sucesso (tabela
  `coordenador_analises`, 269 análises `CONCLUIDA`, 0 `EM_ANDAMENTO`) —
  nenhuma limitação de acesso nesta sessão (diferente de auditorias
  anteriores sem `secrets.toml`).
- `BBAS3` continua sem ROE disponível no `tk.info` do yfinance nesta consulta
  (mesmo campo ausente já documentado em `docs/auditoria-pvp-gordon-bancos-
  20261207.md` e `docs/auditoria-fallback-pl-setorial-20261208.md`) —
  reproduzido de novo hoje, não é falha pontual desta sessão.
- Erros intermitentes de rede real (`HTTP Error 401: Invalid Crumb`, erro de
  sessão/autenticação do yfinance) apareceram durante a coleta de alguns
  pares setoriais — tratados como evidência adicional (não a causa única) da
  fragilidade de `comparaveis_setor` sob concorrência (achado C1); toda
  tabela numérica deste documento vem de execuções que completaram sem erro,
  com verificação cruzada (sequencial vs. concorrente) quando um valor pareceu
  suspeito.
- Não foi executado `fluxos.analisar_ticker` (fluxo completo com persistência
  real em `coordenador_analises`) para os tickers de teste — optou-se por
  chamar diretamente `premissas_automaticas`/`pareceres`/`valuation_setorial`/
  `dcf` com os mesmos dados que o fluxo completo usaria (via
  `radar.linha_valuation`/`radar.comparaveis_setor`), para validar exatamente
  o mesmo código de produção sem gravar linhas adicionais na tabela
  `coordenador_analises` (que já tem um gap conhecido de análises órfãs
  documentado em auditorias anteriores — evitar adicionar ruído a essa
  tabela não pedido explicitamente pelo Rodrigo).
- Nenhuma chamada à Groq foi feita nesta sessão (síntese de IA não é
  acionada por nenhuma das funções testadas diretamente).

## Rastreabilidade

- Código lido: `data/coordenador_central/pareceres.py`,
  `data/coordenador_central/premissas_automaticas.py`,
  `data/coordenador_central/valuation_setorial.py`,
  `data/coordenador_central/watchdog_orfas.py`,
  `data/coordenador_central/registro.py`,
  `data/coordenador_central/historico_debate.py`,
  `data/coordenador_central/modelagem.py`, `data/coordenador_central/dcf.py`,
  `data/radar.py` (`linha_valuation`, `comparaveis_setor`), `config.py`,
  `ui/coordenador_tab.py`.
- Commits inspecionados: `d4fc862` (#425), `4e3bd38` (#423), `e0230f7` (#422),
  `f2c2dc1` (#421), via `git show --stat` e `git log --graph --oneline`.
- Execução real (2026-12-10, rede real — yfinance, ANBIMA, Focus/BC):
  `premissas_automaticas.montar_premissas_automaticas` e
  `pareceres._parecer_valuation` para BPAC11, ITUB4, SANB11, BBDC4, BBAS3,
  PINE4, RADL3, TOTS3, LREN3, WEGE3; `valuation_setorial.
  texto_aviso_ke_gap_alto` chamado diretamente com os `ke`/`g` reais de cada
  ticker; `radar.comparaveis_setor` chamado para ITUB4/WEGE3, comparado contra
  coleta sequencial manual dos mesmos pares via `prices.obter_indicadores`.
- Consulta real: Supabase de produção, tabela `coordenador_analises`
  (`status="CONCLUIDA"`, 269 linhas amostradas; `status="EM_ANDAMENTO"`, 0
  linhas) — 2026-12-10.
- Suíte de testes: `pytest tests/ -k "valuation or premissas or pareceres or
  coordenador or dcf or gordon"` (489 passed) e `pytest tests/` completo
  (3312 passed), ambos locais, sem rede.
- Documentos anteriores (contexto, não reauditados): `docs/auditoria-valuation-
  autonomo-cenarios-20261130.md`, `docs/auditoria-pvp-gordon-bancos-20261207.md`,
  `docs/investigacao-ke-via-research-20261207.md`, `docs/investigacao-
  viabilidade-extracao-lote-20261207.md`, `docs/auditoria-fallback-pl-setorial-
  20261208.md`, `docs/auditoria-comite-drift-check-20261201.md`.

Nenhuma correção foi implementada nesta auditoria — todos os achados ficam
registrados para decisão do Rodrigo.

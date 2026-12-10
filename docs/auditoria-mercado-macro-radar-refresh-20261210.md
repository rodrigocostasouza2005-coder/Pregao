# Auditoria — Mercado, Macro, Setores e Radar (refresh pós-expansão IBrA, 2026-12-10)

**Missão:** só auditoria, zero código novo. Foco: confirmar com DADO REAL (sem assumir) o
impacto de 2 mudanças recentes — PR #411 (2026-12-05/07, expande `config.IBOVESPA_SETORES`
pro IBrA, ~85→150 tickers) e PR #424 (2026-12-10, `sort_index(axis=1)` em
`data/mercado.py:_baixar_lote`) — sobre MERCADO/MACRO/SETORES/RADAR/RADAR DE QUEDAS. Esta é
uma segunda passada: `docs/auditoria-mercado-macro-setores-radar-20261201.md` (2026-12-01) já
fez a primeira auditoria funcional completa desta área; este documento não a refaz, só
investiga o que mudou desde então (PRs #399, #411, #421-#425).

**Como foi feito:** lendo o código real (`data/mercado.py`, `data/ibovespa.py`, `config.py`,
`data/radar.py`, `data/radar_quedas.py`) e executando scripts de auditoria temporários (fora do
diff desta PR) contra rede real (B3, yfinance) e Supabase real de produção (secrets.toml
copiado neste worktree isolado), a partir de `C:\Users\Dell\Projects\pregao-audit-mercado-macro-radar-refresh`.
Nenhuma escrita em produção (chamadas de leitura/coleta isoladas, nunca passando por
`salvar_carteiras`/`registrar_alerta`).

---

## Resumo executivo

| Achado | Severidade | Status |
|---|---|---|
| 1. `comparaveis_setor`: thread pool sem limite escala com o setor maior (18 papéis hoje) | **ALTO** | Confirmado com dado real (10,26s) |
| 2. "Expansão de universo" do PR #411 não alcança o painel MERCADO no caminho comum; magnitude do ganho do PR #424 não reproduzida | **MÉDIO** | Confirmado com dado real |
| 3. Lote de fallback (B3 fora do ar) quase dobrou (76→150), margem de timeout mais estreita | **BAIXO-MÉDIO** | Confirmado com dado real |
| 4. Cobertura setorial real (IBrA hoje, 148 papéis) — 0% em "Outros" | informativo (positivo) | Confirmado com dado real |
| 5. RADAR DE QUEDAS não é afetado pela expansão IBrA; achado de resiliência de 2026-12-01 (retry em `obter_cotacao`) já **resolvido** para este consumidor, efeito colateral do PR #399 | informativo (positivo) | Confirmado com dado real |

---

## 1. ALTO — `data/radar.py:comparaveis_setor` com `ThreadPoolExecutor(max_workers=len(pares))` sem limite escala diretamente com o tamanho do setor, que quase dobrou

`data/radar.py:392` monta `pares = [t for t, s in config.IBOVESPA_SETORES.items() if s == setor
and t != ticker]` e `data/radar.py:407` dispara `ThreadPoolExecutor(max_workers=len(pares))` —
um worker por par, sem nenhum teto. Essa paralelização foi validada na auditoria de performance
de 2026-11-26 contra o setor então mais populoso ("Energia Elétrica", 11 papéis/10 pares:
~10,6s sequencial → ~3,9s paralelo). A expansão IBrA (PR #411, 2026-12-07) redistribuiu tickers
novos nos MESMOS 21 rótulos de setor já existentes — "Varejo" foi de 9 papéis (8 pares) para
**18 papéis (17 pares)**, quase o dobro.

Medido agora, rede real, `comparaveis_setor` sem cache (`.__wrapped__`, bypassando o
`@st.cache_data`):

| Ticker | Setor | Pares | Tempo real |
|---|---|---|---|
| PETR4 | Petróleo e Gás | 8 | 4,95s |
| WEGE3 | Bens de Capital e Industrial | 12 | 5,25s |
| MGLU3 | **Varejo** | **17** | **10,26s** |

Contagem real de papéis por setor (`config.IBOVESPA_SETORES` atual, 150 tickers/21 setores):
Varejo=18, Bens de Capital e Industrial=13, Energia Elétrica=12, Bancos=11, Saúde=11 — 5 dos 21
setores já passam de 10 papéis.

**Por que importa:** essa função é chamada (via `data/market_researcher.py:analise_ticker`,
cache 90s) a cada ticker novo aberto em ANÁLISES > Empresas, e é a ação explicitamente descrita
pela auditoria anterior como "~4s, aceitável pra uma ação sob demanda dentro de um `@st.dialog`,
não crítico" (2026-12-01, seção 6). Com MGLU3 em 10,26s, esse texto deixou de valer pro setor
mais populoso — mais que o dobro do limiar antes considerado aceitável. Além do tempo de
espera, 17 conexões simultâneas ao Yahoo (vs. 8-10 antes) aumentam a chance real de
throttling: nas 3 chamadas medidas acima (33 chamadas HTTP totais via `obter_indicadores`),
**32 respostas `HTTP 401 Invalid Crumb`** apareceram no stderr antes do retry (`_tk_info_com_retry`,
`data/prices.py`) recuperar — um sintoma visível, mesmo que mascarado pelo retry já existente, de
mais contenção à medida que o pool cresce. Nenhum teto em `max_workers` significa que o próximo
rebalanceamento/expansão de setor (um evento fora do controle do projeto, decidido pela B3) pode
aumentar esse número de novo, sem aviso, sem decisão deliberada.

**Não corrigido nesta auditoria** (missão é só auditoria). Correção mecânica óbvia: cap
`max_workers` num valor fixo (ex. 10-12, teto já validado na auditoria de 2026-11-26) em vez de
`len(pares)` sem limite.

---

## 2. MÉDIO — "expansão do universo B3" (PR #411) não alcança o caminho comum do painel MERCADO; magnitude do ganho de performance do PR #424 não reproduzida

Duas confirmações distintas, ambas com dado real, que juntas revisam a premissa de que o
universo do painel MERCADO (altas-baixas/setorial/treemap/panorama) cresceu para IBrA:

**2a. `data/mercado.py` usa a composição OFICIAL do Ibovespa (via B3), não IBrA.**
`data/ibovespa.py:_montar_url` chama `GetPortfolioDay` com `"index": "IBOV"` fixo (nunca IBrA) —
confirmado lendo o arquivo inteiro, nenhuma outra ocorrência de "IBRA"/"IBXX" fora de
`config.py` (comentário histórico da missão de curadoria). `obter_panorama_ibovespa`
(`data/mercado.py:264-265`) usa `composicao.keys()` (B3 real) **sempre que a B3 responde** —
medido agora: **76 papéis reais** (chamada real a `obter_composicao_oficial()`). O universo
IBrA de 150 tickers (`IBOVESPA_SETORES`) só se torna o universo do painel MERCADO no fallback
raro (B3 totalmente fora do ar). O próprio rótulo da UI já é honesto sobre isso
(`ui/mercado_tab.py:715`, `f"UNIVERSO: IBOVESPA · {total_universo} PAPÉIS"`) — não há claim
enganosa pro usuário. O PR #411 em si também não reivindica isso (seu commit message e diff só
tocam `config.py`/`data/radar.py`/`ui/calendario_tab.py` — nunca `data/mercado.py`).

**2b. O comentário/commit do PR #424 (hoje) atribui a `_baixar_lote`/`_linha_papel` um volume e
um ganho que não reproduzem com dado real.** O código (`data/mercado.py:107-121`) e o commit
dizem "até 150 papéis desde a expansão IBrA de 2026-12-07" e "Medido direto (cProfile)... dezenas
de segundos só nisso". Pela confirmação 2a, o caminho comum é 76 (IBOV), não 150 — "até 150" só
ocorre no mesmo fallback raro do achado #1 do item anterior. Reproduzindo o teste com os 150
tickers completos (cenário de pior caso, simulando o fallback) via `yf.download` real:
`sort_index(axis=1)` custou **2-3ms**; o loop completo de `_linha_papel` pros 150 papéis levou
**381,53ms sem ordenar vs. 302,31ms ordenado — ~80ms de diferença real**, não "dezenas de
segundos". Com o universo comum de 76 (IBOV), a diferença de lookup ficou em ~27ms (47,15ms →
19,90ms). A correção em si está correta — **confirmado com dado real** (download de 5 tickers
reais, `yf.download(..., group_by="ticker")`): `df[symbol]` antes e depois de `sort_index(axis=1)`
retorna exatamente os mesmos valores por ticker, só a ordem interna das colunas muda (nenhuma
diferença encontrada em nenhum dos 5 tickers testados). A ressalva é só de magnitude/atribuição:
a medição de "dezenas de segundos" provavelmente reflete overhead do profiler (`cProfile` infla
desproporcionalmente scans com muitas chamadas Python internas, como busca linear em índice não
ordenado) e não o tempo de parede real que o usuário sentiria.

**Não corrigido nesta auditoria.** Nenhuma ação necessária sobre o código (a mudança é segura),
só uma ressalva sobre a precisão do racional documentado, pra não ser citada como "ganho de
dezenas de segundos" numa decisão futura sem essa ressalva.

---

## 3. BAIXO-MÉDIO — lote de fallback quase dobrou de tamanho (76/84 → 150), reduzindo a margem até o timeout de 15s por tentativa

Quando a B3 falha totalmente, `obter_panorama_ibovespa` cai pro universo estático completo
(`IBOVESPA_SETORES.keys()`, hoje 150 tickers, antes da expansão eram ~84-85). Medido com dado
real (`yf.download` com `period="2mo"`, mesmo parâmetro usado em produção): **76 tickers (IBOV) =
6,56s**; **150 tickers (fallback IBrA) = 9,54s**. `_yf_download_com_retry`
(`data/mercado.py:_TIMEOUT_YF = 15`) usa 15s de timeout por tentativa — 9,54s ainda está dentro
da margem, mas mais perto do limite do que estava antes da expansão (quando o fallback tinha
~84 tickers). Esse cenário só se materializa na combinação já rara "B3 fora do ar" (prioridade
#1 desta checagem) — não é um risco isolado novo, é um agravante discreto de um risco já
existente e já descrito como raro na auditoria de 2026-12-01.

**Não corrigido nesta auditoria** (requer decisão: aumentar o timeout por tentativa, ou aceitar
a margem reduzida já que ainda não foi excedida na prática).

---

## 4. Confirmação positiva — cobertura setorial real do IBrA de HOJE (não da data do PR) é 100%, sem regressão do bug de 2026-09-28

Pista #1 pedia para rodar o universo IBrA completo contra o mapa de setores e medir quantos
tickers caem em "Outros" — com dado real, AGORA (2026-12-10, 3 dias depois do PR #411, não
reaproveitando a validação já feita na própria PR):

- Chamada real ao mesmo endpoint da B3 (`GetPortfolioDay`) com `"index": "IBRA"`: **148 tickers**
  reais hoje (vs. 150 em `config.IBOVESPA_SETORES` — pequeno drift natural de 3 dias).
- **0 de 148 (0,0%) tickers do IBrA real de hoje caem em "Outros"** — todos têm entrada em
  `IBOVESPA_SETORES`.
- Os 2 tickers que estão em `IBOVESPA_SETORES` mas não no IBrA real de hoje: `JBSS32`, `PCAR3` —
  drift esperado (igual ao padrão já documentado pra ALPA4/CVCB3/etc. na auditoria de
  2026-12-01: curadoria histórica sem efeito prático, não bug).
- Composição oficial do IBOV (índice menor, usado pelo painel MERCADO de fato — ver achado #2):
  76 tickers reais hoje, **0% em "Outros"** também.

**Conclusão:** o bug histórico (tickers novos sem classificação caindo em "Outros") **não se
repetiu** nesta expansão — mitigado corretamente porque o próprio PR #411 construiu o dict a
partir de uma chamada real ao IBrA (não de uma lista inventada), e o drift de 3 dias ainda não
introduziu nenhum gap de cobertura. Risco residual: é curadoria manual, dependente de alguém
atualizar o dict a cada rebalanceamento (quadrimestral) — sem alarme automático se isso for
esquecido (mesma limitação já aceita pro Ibovespa desde 2026-09-28).

---

## 5. Confirmação positiva — RADAR DE QUEDAS não é afetado pela expansão IBrA; achado de resiliência anterior já resolvido para este consumidor

Pista #3 pedia pra medir se o lote único do RADAR DE QUEDAS (migrado pro `obter_cotacoes_lote`
no PR #399, 2026-12-03) ficou proporcionalmente mais pesado com o universo IBrA. Com dado real
(Supabase de produção, leitura isolada via `listar_carteiras()`):

- Tickers monitorados HOJE (união real Itaú+Safra+Genial): **15 tickers** —
  `CXSE3, EMBJ3, ENEV3, EQTL3, IGTI11, ITSA4, PETR4, PRIO3, RDOR3, SBSP3, SUZB3, TIMS3, VALE3,
  WEGE3, XPBR31`.
- `obter_cotacoes_lote(tuple(tickers))` real: **2,74s**, 15/15 retornados, 0 com erro.
- **A premissa não se aplica**: o universo do RADAR DE QUEDAS vem de `listar_carteiras()`
  (recomendações vigentes das 3 casas de análise), nunca de `config.IBOVESPA_SETORES`/IBrA — a
  expansão do universo B3 não aumenta (nem reduz) o tamanho desse lote. O tamanho de hoje (15)
  é consistente com a faixa já estimada na auditoria de 2026-12-01 ("tipicamente 10-20 tickers
  únicos").

**Bônus — achado #2 da auditoria de 2026-12-01 (retry ausente em `obter_cotacao`, exposição do
RADAR DE QUEDAS a bloqueio total do Yahoo) está resolvido para este consumidor especificamente,
como efeito colateral não anotado do PR #399:** confirmado lendo `data/radar_quedas.py` inteiro
— `obter_cotacao` não aparece mais importado nem chamado em nenhum lugar do arquivo (só
`obter_cotacoes_lote`, que passa por `_baixar_lote` → `_yf_download_com_retry`, com as 2
tentativas `curl_cffi`/sessão padrão). O comentário em `data/radar_quedas.py:402-409` já cita
isso como motivação da migração, mas nunca registra explicitamente que o ganho de resiliência
(não só de contagem de chamadas) foi alcançado. `obter_cotacao` (sem retry) continua existindo e
ainda é usado por `data/radar.py:linha_valuation`/`_potencial_calculado` e
`ui/visao_360_tab.py` — essa parte do achado original **não** está resolvida, só a parte
específica do RADAR DE QUEDAS.

---

## 6. Reconfirmações sem achado novo

- **Calendário de feriados da B3 continua ausente** (decisão deliberada, 2026-10-18) —
  confirmado: nenhum módulo de calendário de pregão no projeto; `data/radar_quedas.py:291-296`
  ainda documenta explicitamente que o cron roda todo dia útil sem excluir feriado.
- **Dedupe `_mesma_cotacao` (`data/radar_quedas.py:288`) inalterado** — e sua suficiência não
  piora com a expansão IBrA, porque (achado #5) o universo do RADAR DE QUEDAS não vem do IBrA;
  a checagem continua sendo por ticker individual (preço/fechamento anterior), independente de
  quantos tickers existem no universo total do app.
- **TTL do lote (90s) vs. intervalo "30S" da ticker tape** — mesma inconsistência cosmética já
  documentada em 2026-12-01 (achado #4 daquele documento), inalterada; fora do escopo desta
  checagem (não ligada à expansão IBrA nem ao PR #424).

---

## 7. Testes

- `pytest tests/ -k "mercado or macro or radar or setor"` → **488 passed**, 0 falhas (58,5s).
- `pytest tests/` (suíte completa) → **3312 passed**, 0 falhas (293,21s). Nenhuma regressão —
  esperado, já que nenhum código foi alterado nesta missão (só este documento).

---

## 8. Limitações de validação

- Medições de tempo (`comparaveis_setor`, `_baixar_lote`, `obter_cotacoes_lote`) são de 1
  execução cada, rede real, sem repetição estatística — suficientes para confirmar ordem de
  grandeza (ex. 10,26s vs. ~4s, uma diferença de 2,5x que nenhuma variância de rede explicaria),
  não para um número exato reproduzível a cada chamada.
- Não foi possível reproduzir a metodologia exata do PR #424 ("cProfile, VISÃO GERAL/MERCADO com
  universo cheio") — a comparação aqui foi feita isolando `_linha_papel`/`sort_index` diretamente
  (sem o profiler), que é uma medição de tempo de parede real mais relevante pro usuário, mas não
  é a mesma metodologia citada no commit original.
- `obter_composicao_oficial()`/chamadas IBrA/IBXX feitas via scripts temporários fora do app
  (mesmo mecanismo de coleta, mesma sessão `curl_cffi`), nunca através do Streamlit runtime real
  — comportamento de cache (`@st.cache_data`/`@st.cache_resource`) não foi exercitado em
  condição de produção real (múltiplos usuários/reruns concorrentes).
- Validação do RADAR DE QUEDAS (achado #5) leu dados reais de produção (Supabase) mas só em
  modo leitura isolada, sem passar pelo cron real (`jobs/radar_quedas.py`) nem pelo envio de
  e-mail.

---

## 9. O que precisa de decisão do Rodrigo

1. **Achado #1 (ALTO)** — vale abrir PR dedicada pra colocar um teto em
   `ThreadPoolExecutor(max_workers=len(pares))` (`data/radar.py:407`), ex. `min(len(pares), 12)`?
   Risco baixo (mesma técnica já validada, só limita concorrência), benefício direto: evita que
   o próximo rebalanceamento da B3 aumente esse número de novo sem controle.
2. **Achado #2b (MÉDIO)** — só uma correção de texto/comentário no código (`data/mercado.py:107-121`)
   e eventualmente no CHANGELOG, pra não propagar a magnitude "dezenas de segundos" como fato em
   decisões futuras. Não afeta comportamento.
3. **Achado #3 (BAIXO-MÉDIO)** — manter o timeout de 15s por tentativa (ainda não foi excedido na
   prática) ou aumentar pra dar mais margem ao fallback de 150 tickers? Sem urgência.
4. **Achado #5 (bônus)** — se description decidir corrigir `obter_cotacao` sem retry (achado
   original de 2026-12-01), o escopo real hoje é só `data/radar.py:linha_valuation` e
   `ui/visao_360_tab.py` — o RADAR DE QUEDAS já não depende mais dessa função.

Nenhum dos achados acima foi corrigido nesta sessão (missão é só auditoria). Nenhuma mudança de
código foi feita — só este documento.

---

## Referências

- `docs/auditoria-mercado-macro-setores-radar-20261201.md` — auditoria funcional original desta
  área (2026-12-01), não refeita aqui; achados #2/#3 daquele documento são o ponto de partida
  dos achados #5 e #1 (bônus) deste.
- PR #411 (`571ca5a`) — expansão de `config.IBOVESPA_SETORES` pro IBrA (2026-12-05/07).
- PR #399 (`aaad4f6`) — migração de `painel_monitorados`/`processar_monitoramento` pro lote
  (2026-12-03).
- PR #424 (`aa4db4f`) — `sort_index(axis=1)` em `data/mercado.py:_baixar_lote` + outras
  correções de performance de navegação (2026-12-10).

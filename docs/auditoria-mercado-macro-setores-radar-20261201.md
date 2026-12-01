# Auditoria — Mercado, Macro, Setores e Radar (Frente E, 2026-12-01)

**Missão:** só auditoria + plano, zero código novo. Escopo pedido: `data/mercado.py`,
`data/macro.py`, `data/radar.py`, `data/radar_quedas.py`, `data/radar_setorial.py`,
`data/ibovespa.py`, `data/prices.py`, `ui/mercado_tab.py`, `ui/macro_tab.py`,
`ui/setores_tab.py`, `ui/radar_tab.py`, `ui/top_mercado_tab.py`, `jobs/radar_quedas.py`.

**Como este documento foi feito:** lendo o código real de todos os arquivos do escopo, mais
execução real (rede real — yfinance, B3, Banco Central/SGS, Olinda/Focus, ANBIMA ETTJ, Itaú/
Safra/Genial carteiras — sem mock, a partir deste worktree isolado) via um script de auditoria
temporário (removido ao final, não faz parte do diff desta PR) e a suíte de testes completa do
projeto. Confirmado via `git ls-tree -r --name-only origin/main -- docs/` que não existe nenhuma
auditoria funcional dedicada prévia desta área (só evidência visual/UX em `docs/evidencias/`) —
esta é a primeira auditoria funcional de MERCADO/MACRO/SETORES/RADAR.

---

## 1. Execução real (rede real, sem mock — 2026-12-01)

| Fluxo | Resultado | Observação |
|---|---|---|
| B3 — composição oficial do Ibovespa | OK (0.2s) | 76 papéis reais |
| MERCADO — panorama/altas-baixas/setorial/globais | OK (7.0s) | 76/76 papéis com dado válido |
| MACRO — IPCA/Selic/CDI/Focus/Curva pré/Cenário global | OK (todos) | Selic Copom vigente 13,75% desde 05/11/2026, reunião 282 — bate com o SGS |
| RADAR — `comparaveis_setor`/`linha_valuation` (PETR4/VALE3/BPAC11) | OK | medianas setoriais calculadas com 4-6 pares reais |
| RADAR DE QUEDAS — coleta de carteiras (Itaú/Safra/Genial) | Itaú OK (5 itens) · Safra vazio (PDF de dezembro ainda não publicado, 1º dia do mês) · Genial bloqueada (timeout, 3 tentativas, 81,7s) | Genial bloqueada é limitação já conhecida (BACKLOG, WAF Akamai); Safra vazio é o comportamento esperado (`snapshot vazio, rejeitado`) no 1º dia do mês, antes da casa publicar — não é bug |

Nenhuma chamada escreveu em produção além do comportamento normal de qualquer execução real
(cache em memória do processo deste script; nenhuma tabela Supabase foi tocada — as funções de
coleta de carteiras foram chamadas isoladamente, sem passar por `salvar_carteiras`).

**Consistência MERCADO ↔ VISÃO GERAL (pedido explícito):** confirmado lendo o código (não só
rodando) que os números batem porque as duas abas continuam chamando as mesmas funções de
`data/mercado.py` (`obter_altas_baixas`, `obter_desempenho_setorial`, `obter_mercados_globais`,
`obter_cotacao_indice`). Nenhuma duplicação de cálculo encontrada.

**Classificação setorial (`config.IBOVESPA_SETORES`) está em dia:** comparando a composição
oficial da B3 (76 papéis, hoje) contra a curadoria manual, **nenhum ticker da composição atual
cai em "Outros"** (os 9 tickers presentes só em `IBOVESPA_SETORES` e ausentes da composição B3
de hoje — ALPA4, CVCB3, ECOR3, EZTC3, JBSS32, LWSA3, PCAR3, POSI3, SMTO3 — são só curadoria
histórica sem efeito prático, usada apenas no fallback estático se a B3 cair). Setor com menos
pares: "Tecnologia" tem só 1 papel (TOTS3) na composição atual — real, não um gap de
classificação.

---

## 2. Achado novo confirmado — `obter_cotacao` sem retry/impersonação (RADAR DE QUEDAS exposto)

**Severidade: MÉDIA-ALTA.** `data/prices.py:obter_cotacao` (linha 165) — a cotação **individual**
por ticker, fonte primária do sinal de queda do RADAR DE QUEDAS — usa só
`yf.Ticker(symbol).fast_info` direto, dentro do wrapper de timeout (`_com_timeout_propriedade`),
**sem nenhuma tentativa com `curl_cffi`/`impersonate="chrome"`** e sem fallback de último valor
válido (diferente de `obter_cotacao_indice`, que tem `_ultima_cotacao_indice_valida` como rede de
segurança).

Isso é uma assimetria real dentro do próprio arquivo/projeto: as outras duas fontes de cotação em
lote/fundamentos já ganharam exatamente essa correção na "MISSÃO CRÍTICA — COLETORES"
(2026-10-13, ver BACKLOG.md):
- `data/mercado.py:_baixar_lote` → `_yf_download_com_retry` (2 tentativas: `curl_cffi` chrome, depois sessão padrão).
- `data/prices.py:_tk_info_com_retry` (usado por `obter_indicadores`/`obter_perfil_institucional`) → mesma técnica, com cobertura de teste extensa (`tests/test_prices.py`, dezenas de casos simulando 1ª tentativa bloqueada/2ª OK).
- `data/prices.py:obter_cotacao` (fast_info) → **nunca recebeu o mesmo tratamento.** Busquei em todo `data/prices.py`: `cffi_requests`/`impersonate` aparece **uma única vez** no arquivo inteiro, só dentro de `_tk_info_com_retry` (linha 626). Confirmei também em `tests/test_prices.py` que não existe nenhum teste simulando uma 2ª tentativa para `obter_cotacao` (só para `_tk_info_com_retry`).

**Por que importa especificamente pro RADAR DE QUEDAS:** `jobs/radar_quedas.py` → `processar_monitoramento()` (`data/radar_quedas.py`, linha ~401) chama `obter_cotacao(ticker)` em loop, 1x por ticker monitorado, a cada execução do cron (a cada 15min em dia de pregão). O próprio comentário do código em `data/radar_quedas.py` (linhas 408-416) já identifica esse exato cenário de risco — "um provedor de cotação bloqueado... TODOS os tickers caem em avaliar_ticker()->None silenciosamente" — mas a correção aplicada foi só de **observabilidade** (contar `falhas_cotacao`, registrar em SAÚDE DOS DADOS via `jobs/radar_quedas.py`), nunca de **resiliência** (reduzir a chance real do bloqueio acontecer, como foi feito pro lote/indicadores). Ou seja: o projeto já sabia que esse caminho pode falhar em bloco, mas tratou apenas o sintoma (reportar a falha), não a causa raiz que já tem conserto conhecido e aplicado em 2 lugares irmãos.

Mesma função também alimenta `data/radar.py:linha_valuation`/`_potencial_calculado` (Valuation
Radar) e `ui/visao_360_tab.py` — um bloqueio do Yahoo nessas telas degrada pra "cotação
indisponível" (honesto, não quebra), mas sem a mesma chance de recuperação que o resto do app já
tem.

**Não implementado nesta auditoria** (fora do escopo "só auditoria"). Correção mecânica óbvia:
extrair uma `_fast_info_com_retry` análoga a `_tk_info_com_retry` (mesmas 2 tentativas) e usá-la
dentro de `obter_cotacao`.

---

## 3. Achado novo confirmado — N+1 remanescente em RADAR DE QUEDAS

**Severidade: MÉDIA** (ligado ao achado #2 — o mesmo loop é o lugar exposto ao bloqueio sem
retry). Pedido explícito do escopo era procurar outros lugares com "1 call por ticker quando dava
pra batchear" além do já conhecido `obter_indicadores` (não batchável na fonte). Achado real:

- `data/radar_quedas.py:painel_monitorados()` (linha 537) — `cotacoes = {t: obter_cotacao(t) for t in tickers}`.
- `data/radar_quedas.py:processar_monitoramento()` (linha ~401-402) — mesmo padrão, dentro do `for ticker in tickers`.

Ambos fazem **N chamadas individuais** (`yf.Ticker(symbol).fast_info`, 1 por ticker) onde o
projeto já tem, no mesmo módulo `data/mercado.py`, `obter_cotacoes_lote()` — exatamente o
mecanismo criado para resolver esse padrão em 4 outros lugares (ticker tape, watchlist
comparativa em `app.py`/`ui/secoes.py`, posições de risco em `data/radar.py:_posicoes_com_cotacao`,
`ui/setores_tab.py:_tabela_empresas`). O RADAR DE QUEDAS nunca foi migrado.

**Por que não é um drop-in trivial** (por isso não foi corrigido nesta auditoria): `avaliar_ticker`/
`linhas_monitorados` precisam de `fechamento_anterior`, `cotacao_em` e `tipo_cotacao` — campos que
`obter_cotacoes_lote()` hoje **não expõe** (só `preco`/`variacao_pct`/`volume_financeiro`/`erro`).
Migrar exigiria estender `obter_cotacoes_lote` (ou `_linha_papel`) com esses campos — mudança de
contrato de uma função usada em 5+ lugares, não uma troca local. Lista de tickers monitorados hoje
é pequena (carteiras de 3 casas, tipicamente 10-20 tickers únicos), então o ganho de latência é
menor que nos outros 4 casos (watchlist pode ter dezenas); o ganho real aqui é de **resiliência**
(1 requisição em lote com retry, em vez de N requisições individuais sem retry — ver achado #2),
não só velocidade.

---

## 4. Achado novo confirmado — TTL do lote (90s) desalinhado com o intervalo mais rápido da ticker tape (30s)

**Severidade: BAIXA-MÉDIA** (inconsistência visual, não dado errado). Pedido explícito do escopo.
`config.INTERVALOS_ATUALIZACAO = {"30S": 30, "1MIN": 60, "5MIN": 300}` — o usuário pode escolher
`run_every=30` no fragment da ticker tape (`app.py`, linha 202). Dentro desse fragment:

- `obter_cotacao_indice` (Ibovespa/Dólar/Euro) tem `@st.cache_data(ttl=30)` — alinhado 1:1 com o
  intervalo mais rápido: a cada refresh do fragment, o cache já expirou, dado sempre fresco.
- `obter_cotacoes_lote` → `_baixar_lote` (watchlist pessoal, mesma fita) tem `_TTL_LOTE = 90`
  (`data/mercado.py`, linha 40) — **3x mais longo** que o intervalo de 30s.

Com "30S" selecionado, a cada 3 atualizações da fita o usuário vê os índices (Ibovespa/Dólar)
mudarem normalmente, mas os tickers da própria watchlist na MESMA fita ficam com o número
congelado em até 2 das 3 atualizações — sem nenhum aviso visual diferenciando "esse valor é novo"
de "esse valor é o mesmo de 60s atrás" (diferente do mecanismo de `rotulo_cotacao_em_cache`, que
só avisa quando a FONTE falhou, não quando o valor é só reaproveitado de um cache ainda válido).
Com "1MIN"/"5MIN" (60s/300s) não há esse sintoma visível por acaso (60s já é diferente do TTL de
90s, mas a diferença fica menos perceptível por ser só 1 "furo" a cada 3 ciclos vs. todo ciclo;
300s está bem acima do TTL, sem furo perceptível). `_TTL_LOTE=90` é documentado como proposital
("lote pesado, nao vale reconsultar a cada poucos segundos") — a inconsistência é com a opção
"30S" existir na UI sem essa ressalva, não com o TTL em si estar errado.

Não corrigido nesta auditoria (requer decisão de produto: baixar `_TTL_LOTE` custa mais chamadas
ao Yahoo; manter como está é aceitável se o Rodrigo não usa "30S" na prática).

---

## 5. Achado — BACKLOG.md desatualizado: compartilhamento de `session_state` MERCADO ↔ VISÃO GERAL **já não existe mais**

**Confirmado, mas ao contrário do que o BACKLOG.md registra: esta pendência já foi resolvida
(como efeito colateral de outro refactor, nunca anotado).** O trecho do BACKLOG ("Auditoria
2026-10-08 (FASE 8)") diz que "`ui/visao_geral.py` reaproveita as MESMAS funções
(`_painel_altas_baixas`/`_painel_setorial`) de `ui/mercado_tab.py`, mesma chave de widget" — isso
**não é mais verdade**. Lendo o código atual de `ui/visao_geral.py`:

- `_painel_altas_baixas_resumo` (linha 341) é uma função **própria** de VISÃO GERAL — chama
  `obter_altas_baixas(4, "dia")` direto, **hardcoded em "dia"**, sem nenhum seletor de
  janela/`st.segmented_control`.
- `_painel_mapa_setorial_compacto` (linha 445) também é própria, chama `obter_desempenho_setorial("dia")`
  direto, igualmente fixo em "dia".
- Busca por `mercado_altas_baixas`/`mercado_setorial`/`_escolha_estavel_mercado`/
  `segmented_control` em `ui/visao_geral.py` inteiro: **zero ocorrências.**

VISÃO GERAL hoje é um resumo fixo (sempre "dia", sem controles) com funções próprias que só
reaproveitam as mesmas funções de **dado** (`obter_altas_baixas`/`obter_desempenho_setorial`),
não os painéis completos com estado de UI de `ui/mercado_tab.py`. Não há mais nenhuma chave de
`session_state` compartilhada entre as duas abas — o utilizador pode escolher "SEMANA" em MERCADO
sem isso afetar VISÃO GERAL (que nunca mostrou essa opção) e vice-versa, porque não há mais
vice-versa. **Recomendação:** atualizar o item correspondente do BACKLOG.md pra "RESOLVIDO" na
próxima sessão que tocar o arquivo (fora do escopo desta missão, que é só o doc de auditoria).

---

## 6. Limitações já conhecidas, reconfirmadas (sem achado novo)

- **`obter_indicadores` não é batchável** (`data/prices.py`) — limite real do yfinance
  (`fast_info`/`download` são batcháveis, `.info` não é). Reconfirmado lendo a mesma função; TTL
  de 12h já absorve o custo na prática. Não reconto como achado.
- **MERCADO/MACRO/SETORES sem `@st.fragment`** — confirmado: `render_mercado` (linha 622) e
  `render_macro` (linha 727) em `app.py` são chamados no fluxo normal do script, fora de qualquer
  fragment; `ui/setores_tab.py` idem. Qualquer clique num seletor DIA/SEMANA/MÊS, pills de setor
  etc. dentro dessas abas reroda a página inteira (header, ticker tape, nav, sidebar) — exatamente
  o item já registrado no BACKLOG ("FASE 8... Performance: `@st.fragment` em MERCADO/MACRO/VISÃO
  GERAL"). RADAR e TOP MERCADO já usam `@st.fragment` (sem `run_every` — só isolamento de
  interação, não atualização periódica), então não têm esse sintoma.
- **Genial Analisa (carteiras) bloqueada** — reconfirmado com rede real nesta sessão: 3
  tentativas, timeout puro (nem HTTP de bloqueio explícito, sem resposta em 23s cada), 81,7s total.
  Mesma causa já documentada (WAF/Akamai).
- **Custo/latência do comparativo setorial sob demanda** (`data/radar.py:comparaveis_setor`) —
  medido nesta sessão com rede real: 3,7-4,0s por ticker (PETR4/VALE3/BPAC11), já usando
  `ThreadPoolExecutor` (correção de 2026-11-26). Dentro da faixa já esperada pelo BACKLOG
  ("nunca medido contra rede real" → agora medido: ~4s por clique, aceitável pra uma ação sob
  demanda dentro de um `@st.dialog`, não crítico).
- **Curva pré ANBIMA só ~5-6 pregões de histórico rolante** — reconfirmado nesta execução: a
  resposta real trouxe exatamente 10 vértices de 1 data de referência só (sem comparação "1 mês
  atrás" disponível na fonte).

---

## 7. Testes

- `pytest tests/test_mercado.py tests/test_mercado_ranking_ui.py tests/test_mercado_setorial_janela.py tests/test_mercado_treemap_tamanho.py tests/test_macro.py tests/test_macro_bloomberg_20261106.py tests/test_macro_leitura_analitica_20261118.py tests/test_radar.py tests/test_radar_acompanhamento_redesign_ui.py tests/test_radar_itau_carteiras.py tests/test_radar_quedas.py tests/test_radar_quedas_itau_saude.py tests/test_radar_retries_email.py tests/test_radar_retry_pending.py tests/test_radar_setorial.py tests/test_radar_tab_fontes_ui.py tests/test_radar_tab_teses_ui.py` → **240 passed**, 0 falhas.
- `pytest tests/` (suíte completa do projeto, convenção do CLAUDE.md) → **3077 passed**, 0 falhas. Nenhuma regressão pré-existente encontrada nesta área.

Nenhum teste precisou de correção — a suíte já cobre bem o comportamento atual (inclusive os 2
achados de resiliência/N+1 acima são lacunas de *cobertura funcional*, não de teste: o
comportamento atual É o testado, só não é o mais resiliente possível).

---

## 8. O que precisa de decisão do Rodrigo

1. **Achado #2 (retry em `obter_cotacao`)** — vale abrir uma PR dedicada pra extrair
   `_fast_info_com_retry` (mesmo padrão de `_tk_info_com_retry`) e aplicá-la em `obter_cotacao`?
   Risco baixo (mesma técnica já testada em 2 lugares), benefício direto pro RADAR DE QUEDAS.
2. **Achado #3 (N+1 em RADAR DE QUEDAS)** — se a decisão acima for "sim", vale também estender
   `obter_cotacoes_lote`/`_linha_papel` com `fechamento_anterior`/`cotacao_em`/`tipo_cotacao` pra
   migrar `painel_monitorados`/`processar_monitoramento` pro lote? Essa é uma mudança de contrato
   de função usada em 5+ call-sites — maior escopo que o achado #2 isolado.
3. **Achado #4 (TTL vs. "30S")** — manter como está (documentado, impacto cosmético) ou baixar
   `_TTL_LOTE` quando o intervalo escolhido for mais curto? Trade-off explícito: mais chamadas ao
   Yahoo em troca de consistência visual na ticker tape.
4. **Achado #5 (BACKLOG desatualizado)** — só uma limpeza de documentação; nenhuma decisão de
   produto necessária, mas fica registrado pra não ser re-descoberto como "achado novo" numa
   próxima auditoria sem primeiro atualizar o BACKLOG.md.

Nenhum dos achados acima foi corrigido nesta sessão (missão é só auditoria). Nenhuma PR de código
foi aberta — só esta PR do documento.

---

## Referências

- `BACKLOG.md` — pendências já conhecidas desta área, citadas e reconfirmadas/corrigidas ao longo
  deste documento.
- `docs/auditoria-valuation-autonomo-cenarios-20261130.md` — formato de referência usado por este
  documento.
- `PROGRESSO.md` — "MISSÃO CRÍTICA — COLETORES (2026-10-10 a 2026-10-13)" — origem da técnica de
  retry (`_yf_download_com_retry`/`_tk_info_com_retry`) citada no achado #2.

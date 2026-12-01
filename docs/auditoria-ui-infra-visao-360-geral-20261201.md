# Auditoria — UI infra: Visão 360, Visão Geral, design system, navegação/busca

**Missão:** Frente H de 8 frentes paralelas (rodada 2026-11-30/12-01). Só auditoria + plano, **zero
código novo**. Escopo: `ui/visao_360_tab.py`, `ui/visao_geral.py`, `ui/design_system.py`,
`ui/navegacao.py`, `ui/workspace.py`, `ui/secoes.py`, `ui/paineis.py`, `ui/busca.py`,
`ui/graficos.py`, `app.py` (só roteamento/navegação).

**Como foi feito:** lendo o código real de cada arquivo em escopo, rodando a suíte de testes
existente, e executando `streamlit.testing.v1.AppTest` real (rede real — yfinance, B3 — sem mock)
a partir deste worktree isolado para VISÃO GERAL e VISÃO 360 (6 tickers: PETR4, VALE3, MGLU3,
BPAC11, WEGE3, NVDA) e para a Watchlist/busca global. Nenhuma estimativa aqui é hipótese sobre
código não lido. **Limitação declarada**: sem credencial Supabase configurada neste worktree
(`.streamlit/secrets.toml` não existe, nenhuma env var `SUPABASE_*`) — todo caminho que depende do
Comitê/`coordenador_analises` renderizou o estado "sem análise do Comitê" (degradação já
documentada e correta), não um caminho com dado real de valuation. yfinance e a composição oficial
da B3 responderam normalmente (rede real disponível nesta sessão). **Browser real indisponível**
neste ambiente (mesma limitação de sempre, ver BACKLOG.md) — toda validação visual abaixo é via
AppTest (prova "renderiza sem exceção com o dado certo"), não confirmação visual em tela.

---

## 1. Testes existentes rodados

```
tests/test_visao_360_tab.py tests/test_visao_geral_terminal.py tests/test_navegacao.py
tests/test_busca.py tests/test_graficos.py tests/test_workspace.py
tests/test_secoes_watchlist_redesign.py tests/test_paineis_migracao_visibilidade.py
→ 142 passed
```

Não existe `tests/test_design_system.py` — os helpers de `ui/design_system.py` só são exercitados
indiretamente via `test_visao_geral_terminal.py`/`test_secoes_watchlist_redesign.py`/
`test_mercado_ranking_ui.py`/`test_macro_bloomberg_20261106.py`. Não é um bug (são funções puras
pequenas, de baixo risco), mas é uma lacuna de cobertura real: alguns ramos nunca são exercitados
por nenhum teste do repositório (ex.: `moeda_html` recebendo `bool`, `badge_html` com `nivel`
inválido, `tabela_html` com `min_largura`). Baixa prioridade — registrado, não corrigido.

---

## 2. Itens já conhecidos (lacunas-visao-360-20261126.md / BACKLOG.md) — confirmados com execução real

| Item conhecido | Confirmação nesta auditoria |
|---|---|
| `_layout_grafico_escuro` duplicado em 4 arquivos (BACKLOG, FASE 8 2026-10-08) | **Parcialmente resolvido, dentro do meu escopo.** `app.py` não tem mais nenhuma cópia (não usa gráfico Plotly direto). `ui/visao_geral.py` também não — `_painel_grafico_principal` delega 100% para `ui.graficos.renderizar_grafico_preco` (migração registrada na própria docstring, 2026-10-30). `ui/graficos.py` tem uma função local `_layout_grafico_escuro(fig)` que é só um alias de 1 linha para `estilo_terminal()` (a função compartilhada real) — não duplica lógica. A duplicação que resta (`ui/mercado_tab.py`, `ui/macro_tab.py`) está **fora do escopo desta frente** (não auditada aqui). Não é mais um achado válido para os arquivos em escopo — não reconte como pendência de UI infra.|
| Chave de `session_state` dos seletores DIA/SEMANA/MÊS compartilhada entre MERCADO e VISÃO GERAL (BACKLOG, "Auditoria 2026-10-08 FASE 8") | **Obsoleto — não existe mais.** O item descrevia `ui/visao_geral.py` reaproveitando `_painel_altas_baixas`/`_painel_setorial` de `ui/mercado_tab.py` (mesma chave de widget). O redesign terminal de VISÃO GERAL (2026-10-27, ver docstring de `test_visao_geral_terminal.py`) substituiu isso por `_painel_altas_baixas_resumo`/`_painel_mapa_setorial_compacto`, funções **próprias** de `ui/visao_geral.py` com janela **fixa** ("dia", sem seletor, sem widget, sem chave de `session_state` nenhuma). Confirmado lendo o código (`obter_altas_baixas(4, "dia")` literal, linha 349) — não há mais nada para MERCADO e VISÃO GERAL compartilharem nesse ponto. Item pode ser removido do BACKLOG.|
| Navegação CVM→CALENDÁRIO bloqueada por `StreamlitWidgetAlreadyInstantiatedError` (BACKLOG, FASE 8) | Não re-testada em profundidade (fora do escopo de arquivos desta frente — `ui/cvm_tab.py` não está na lista). O mecanismo descrito (`navegacao.ir_para` só pode escrever ANTES do widget da nav ser instanciado) continua sendo a mesma restrição real em `ui/navegacao.py:331-336` e `app.py:349-356` — nada mudou na causa raiz.|
| Browser real indisponível (limitação de ambiente) | Confirmado de novo nesta sessão: sem Playwright/Chromium configurado contra o app. Única validação possível foi AppTest + leitura de código. |

---

## 3. Achados novos (confirmados com código real e, onde indicado, AppTest com rede real)

### 3.1 [MÉDIO-ALTO] Visão 360 mostra preço/valor de mercado de ativos em USD com o símbolo "R$"

**Onde:** `ui/visao_360_tab.py:_render_cabecalho` (linhas ~431-445), nas 3 chamadas a `_reais(...)`
(PREÇO, MÁX/MÍN DIA, 52 SEMANAS) e na chamada a `config.formatar_valor_mercado(linha["valor_mercado"], fmt)`
(VALOR DE MERCADO) — nenhuma passa `moeda=`.

**Confirmado com rede real (AppTest, ticker NVDA, um dos 3 ativos piloto EUA em
`config.ATIVOS_CADASTRO_US`):**
```html
<span class='ds-numero'>R$ 152,55</span>   <!-- preço real da NVDA, em USD, rotulado R$ -->
...VALOR DE MERCADO...R$ 3,7 tri            <!-- market cap real da NVDA, em USD, rotulado R$ -->
```

**Por que isso é um bug, não uma limitação:** a própria função `_render_cabecalho` já chama
`config.info_ativo(ticker)` (linha 401) e usa o campo `mercado` desse dict pra montar o selo
"NASDAQ" — o campo `moeda` ("USD" pra NVDA/AAPL/MSFT) está no MESMO dict, já em mãos, e nunca é
lido. `config.formatar_valor_mercado` já aceita `moeda="USD"` → prefixo "US$" (docstring explícita:
"FASE 3, ativos EUA... NUNCA mistura moedas... quem chama é responsável por passar a moeda certa
do ativo") e `config.PREFIXO_MOEDA = {"BRL": "R$", "USD": "US$"}` já existe pronto. `_reais()`
(linha 320, atalho local de `design_system.moeda_html`) já aceita um parâmetro `moeda` — é usado
corretamente em **outros 10 pontos** do mesmo arquivo (`ui/visao_360_tab.py:768,777,780,1264,1370,
1462,1468,1470,1795,1804`, seção VALUATION), todos lendo `moeda = sinal.get("moeda_preco_alvo_modelo")
or model_builder.get("moeda") or "R$"` do resultado do Comitê. O cabeçalho é a única seção da tela
que nunca recebeu essa variável — nada na infraestrutura precisa ser criado, é só não usar o
default.

**Por que passou despercebido:** nenhum mock de `tests/test_visao_360_tab.py` usa um ticker/moeda
diferente de `"R$"`/`"BRL"` (confirmado — toda ocorrência de `"moeda"` no arquivo de teste é
literal `"R$"`/`"BRL"`). Não existe hoje nenhum teste cobrindo a renderização do cabeçalho para um
ativo EUA.

**Risco de não corrigir:** qualquer análise de NVDA/AAPL/MSFT na Visão 360 mostra preço e valor de
mercado como se fossem Reais — o número é o certo (sem conversão, puro USD), só o símbolo mente.
Escopo pequeno (só os 3 tickers piloto hoje cadastrados em `ATIVOS_CADASTRO_US`), mas confuso para
quem abrir essas 3 fichas.

**Correção sugerida (não implementada aqui):** em `_render_cabecalho`, computar
`moeda_cod = info.get("moeda", "BRL")` e `moeda_simb = config.PREFIXO_MOEDA.get(moeda_cod, "R$")`,
passar `moeda=moeda_simb` nas 3 chamadas de `_reais(...)` e `moeda=moeda_cod` em
`formatar_valor_mercado(...)`. Baixo risco (puramente de apresentação, mesmo padrão já usado 10x no
mesmo arquivo) — mas like qualquer mudança nesta tela, precisa de teste de regressão novo
(ticker EUA mockado) antes de mergear, já que é exatamente a lacuna de cobertura que deixou passar.
**Pergunta aberta para o Rodrigo:** vale a pena abrir isso como correção isolada agora, ou
acumular com a próxima rodada que tocar `ui/visao_360_tab.py`?

### 3.2 [MÉDIO] Nome da empresa aparece duplicado (ticker repetido) em 2 painéis, por pular a cascata de nome já estabelecida

**Onde:** `ui/visao_geral.py:525` (`_painel_desempenho_tabela`, painel "MAIS NEGOCIADOS (VOLUME)")
e `ui/secoes.py:170` (`_tabela_watchlist_comparativa`, aba MAIS › Watchlist, tabela comparativa).
Ambos fazem `config.TICKER_NOME.get(t, t)` — caem direto pro próprio ticker quando não há entrada
manual.

**Confirmado com rede real (AppTest):**
- VISÃO GERAL, watchlist `["PETR4","VALE3","ITUB4"]`, painel MAIS NEGOCIADOS mostrou: `PETR4 ·
  Petrobras` (correto — está no dict manual), mas `CPLE3 · CPLE3`, `SBSP3 · SBSP3`, `BBAS3 · BBAS3`,
  `MGLU3 · MGLU3`, `VALE3 · VALE3` — o "nome da empresa" é literalmente o ticker repetido.
- MAIS › Watchlist, tabela comparativa, watchlist `["PETR4","VALE3","ITUB4","WEGE3","CPLE3"]`:
  mesmo padrão — só PETR4 mostrou "Petrobras", os outros 4 mostraram o próprio ticker como "nome".

**Por que isso é uma inconsistência real, não só estética:** `config.TICKER_NOME` é documentado
explicitamente (linha 15-19 de `config.py`) como "SÓ exceções onde o `longName` do yfinance não dá
conta" — a fonte real do nome é `obter_nome_yf` (cacheado 24h). O resto do app já segue a cascata
correta: `ui/coordenador_tab.py:189` (`config.TICKER_NOME.get(ticker) or obter_nome_yf(ticker)`),
`ui/radar_tab.py:1424` (idêntico), e `ui/visao_360_tab.py` documenta a mesma cascata na linha 237.
`ui/busca.py:_universo_ativos` (também em escopo desta frente) usa uma variante igualmente correta
(cai pro nome oficial da composição B3 antes de desistir). Só os 2 pontos acima pulam direto pro
fallback "ticker igual a ticker" — o mesmo dado (nome da empresa) aparece certo em 4+ lugares do app
e errado (ticker duplicado) nestes 2, para o MESMO ticker.

**Risco de não corrigir:** ruído visual recorrente (qualquer papel fora da curadoria manual de 3
tickers mostra "XXXX3 · XXXX3") em 2 telas que o Rodrigo olha com frequência (Visão Geral é a tela
de entrada, Watchlist é onde ele acompanha a carteira). Não é dado errado, é redundância feia.

**Correção sugerida (não implementada):** trocar `config.TICKER_NOME.get(t, t)` pela mesma cascata
de `ui/coordenador_tab.py:189` (`config.TICKER_NOME.get(t) or obter_nome_yf(t) or t`) nos 2 pontos.
`obter_nome_yf` já é cacheado 24h — o custo de rede adicional é só no primeiro load por ticker por
dia, mesmo padrão já aceito em outras 3 telas. Risco baixo, mas as 2 telas renderizam MUITOS
tickers por vez (watchlist completa / top 6 por volume) — vale medir o custo de N chamadas
cacheadas antes de generalizar, mesmo critério já usado para o item histórico "EQUITY —
`obter_indicadores` continua por ticker" (BACKLOG.md).

### 3.3 [BAIXO] Lógica de cor COMPRA/VENDA/neutro duplicada, char por char, em 2 arquivos

**Onde:** `ui/secoes.py:193` e `ui/visao_geral.py:587` — ambos:
```python
cor = "alta" if "COMPRA" in recomendacao.upper() else ("baixa" if "VENDA" in recomendacao.upper() else "cinza")
```
(pequena variação de nome de variável/maiúsculas, mesma lógica exata), nos painéis "TESES DE
RESEARCH" de cada tela.

**Por que não é o mesmo caso de `classe_sinal()`:** `ui/design_system.py:classe_sinal(valor)` cobre
sinal NUMÉRICO (`>=0` é alta) — este caso é categórico, sobre TEXTO de recomendação
("COMPRA"/"VENDA"/outro), então `classe_sinal` não se aplica direto sem um helper novo. Não existe
hoje em `design_system.py` nenhuma função "cor a partir de texto de recomendação" — seria código
novo, não reaproveitamento.

**Risco de não corrigir:** baixo — é só 1 linha, mesma lógica, 2 lugares; se a convenção de texto de
recomendação mudar (ex.: nova casa publica "OVERWEIGHT" em vez de "COMPRA"), os dois precisam ser
lembrados e atualizados juntos. Mesma classe de risco (baixa prioridade, duplicação pequena e
estável) já aceita pelo projeto para outros 3-4 casos documentados em `BACKLOG.md`/doc anterior —
não atinge a barra de "vale a pena tocar 2 arquivos pra isso agora" por si só, mas é candidato
natural a um `design_system.classe_recomendacao(texto)` se/quando uma 3ª tela precisar do mesmo
padrão (mesmo critério de promoção que já gerou `faixa_metricas_html`/`badge_html`/etc.).

### 3.4 [INFORMATIVO] `#000000` literal em `ui/paineis.py` — não é violação do design system

`ui/paineis.py:66`: `color: #000000 !important` (texto do botão desabilitado, sobre fundo
`var(--destaque)`). Não é hex solto esquecido — é texto preto fixo sobre um fundo que, nos 4 temas
(`config.TEMAS`), é sempre claro/vibrante o suficiente pra contraste (`#FFA028`/`#33FF66`/`#4FC3F7`/
`#B36B00`) — mesma classe de exceção documentada em `design_system.py` ("só precisa do HEX cru...
quando REALMENTE não dá pra evitar"). Registrado só pra deixar claro que foi verificado, não é um
achado — nenhuma ação sugerida.

### 3.5 [SEM BUG CONFIRMADO] Hex "cru" em `ui/visao_geral.py` (ticker badges, barras de alta/baixa, mapa setorial)

Os valores `#FFA028`/`#22C55E`/`#EF4444` que aparecem no HTML renderizado (`_badge_ticker`, barras
de magnitude de altas/baixas, blocos do mapa setorial) **não são hex hardcoded no arquivo** — são
lidos de `config.TEMAS[prefs["tema"]]` em runtime (`_tema_atual`, linha 53) e interpolados via
f-string, exatamente o padrão sancionado pela própria docstring de `design_system.py` ("leia de
`config.TEMAS[prefs['tema']]`, nunca copie o número"). Confirmado lendo o código — já respeitam o
tema escolhido pelo usuário (FOSFORO/AZUL/CLARO), não ficam travados em âmbar. Verificado para não
ser reportado como falso positivo.

---

## 4. Navegação e busca global — validação com dado real

- **`ui/busca.py` (busca global):** testado direto com `_universo_ativos()` e a composição oficial
  real da B3 (rede real, sem mock) — 96 opções, nomes corretos para todos os tickers testados
  (PETR4→Petrobras, VALE3→Vale, CPLE3→Copel, BBAS3→Banco do Brasil, **CVCB3→CVC** — confirma que o
  fallback pra tickers fora da composição oficial, mas ainda em `config.IBOVESPA_SETORES`, funciona
  de verdade, não só na teoria da docstring). NVDA (fora do universo B3) corretamente ausente — por
  desenho, não bug (ver docstring do módulo).
- **`ui/navegacao.py`:** módulo puro já bem coberto por `tests/test_navegacao.py` (16 testes, não
  re-auditado a fundo por não ter mudado). Lido o código completo nesta auditoria —
  `resolver()`/`disponiveis()`/`aplicar_url_de_entrada()` são consistentes e já tratam rota
  inválida/oculta sem quebrar (cai na primeira subaba válida + aviso, nunca tela em branco). Nenhum
  caso novo de quebra encontrado.
- **AppTest ponta a ponta de `render_visao_geral`/`render_visao_360`/`render_watchlist`:** zero
  exceção em todas as 7 execuções com rede real (VISÃO GERAL com watchlist de 3 tickers; VISÃO 360
  para PETR4/VALE3/MGLU3/BPAC11/WEGE3/NVDA; Watchlist com 5 tickers) — nenhum "None" literal
  escapando pra tela, nenhum traceback, nenhum "PGRST*" vazando (os caminhos que dependem de
  Supabase degradaram para a mensagem "banco indisponível"/"sem análise do Comitê", honesta e já
  testada por `tests/test_visao_360_tab.py`).

---

## 5. O que precisa de decisão do Rodrigo

1. **3.1 (moeda errada na Visão 360 pra ativos EUA)** — corrigir agora como PR isolada e pequena
   (baixo risco, escopo de 1 função), ou esperar a próxima rodada que já for tocar
   `ui/visao_360_tab.py`? Também vale perguntar se o mesmo problema existe mais abaixo na própria
   tela, na seção VALUATION — ali `moeda` vem do resultado do Comitê (`model_builder.get("moeda")`),
   que é um motor fora do escopo desta auditoria (`data/coordenador_central/`); não foi possível
   confirmar com dado real se esse motor já calcula em USD pra ativos EUA ou se também assume BRL
   por padrão (sem Supabase configurado + sem nenhuma análise do Comitê já salva para NVDA/AAPL/
   MSFT nesta sessão, não dá pra testar). Se o Rodrigo já sabe a resposta, vale registrar; senão é
   uma pergunta pra quem tocar o motor de valuation do Comitê.
2. **3.2 (nome de empresa duplicado em 2 painéis)** — autoriza a mesma cascata já usada em 3 outros
   lugares do app (`TICKER_NOME → obter_nome_yf → ticker`)? Risco baixo, mas written-off custo de
   rede adicional (cacheado 24h) pode valer medir primeiro, especialmente no painel de watchlist
   (pode ter muitos tickers de uma vez).
3. **3.3 (duplicação pequena COMPRA/VENDA)** — fica como está (critério do próprio projeto: só
   promover a helper quando uma 3ª tela precisar) ou vale a pena já promover por ser trivial?

Nenhum item acima foi corrigido nesta auditoria (regra da missão: zero código novo). Nenhuma PR
deste documento autoriza merge de nada além do próprio documento.

---

## Referências

- `docs/lacunas-visao-360-20261126.md` — lacunas estruturais anteriores; 2 itens dela confirmados
  obsoletos/resolvidos nesta auditoria (seção 2 acima).
- `docs/design-system-guia-20261105.md` — guia dos tokens/helpers verificados na seção 3.
- `BACKLOG.md` — itens de navegação/visual revisados na seção 2.
- `docs/auditoria-valuation-autonomo-cenarios-20261130.md` — auditoria paralela (motor de
  valuation, fora deste escopo), referenciada pela pergunta aberta do item 1 da seção 5.

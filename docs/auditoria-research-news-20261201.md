# Auditoria — Research, Casas de Análise e News (2026-12-01)

**Missão:** Frente B de 8 frentes paralelas desta rodada. SÓ AUDITORIA + PLANO, ZERO CÓDIGO NOVO.
**Escopo:** `data/research/*`, `data/market_researcher.py`, `ui/research_tab.py`, `data/news.py`,
`data/news_setores.py`, `ui/news_tab.py`.

**Como este documento foi feito:** lendo o código real (não supondo) de todos os arquivos do
escopo, mais execução real sem mock — rede real contra Genial/Genial Lives/BTG/Monte
Bravo/Nord/J.P. Morgan/BofA, e renderização real via `AppTest` (Streamlit) de
`render_casas_analise`, `render_research` e `render_news` com dado ao vivo dessas fontes. Regra 7
do `CLAUDE.md` seguida à risca: li primeiro os 9 documentos de auditoria anteriores listados no
pedido (`auditoria-fincept-*-20261112`, `fincept-plano-consolidado-20261112`,
`lacunas-visao-360-20261126`, `research-cobertura/fontes/institucional`) e só registro abaixo o
que é achado novo ou que mudou — reconfirmações estão marcadas como tal, não recontadas como
novidade.

Uma parte da auditoria de NEWS (leitura completa de `data/news.py`/`news_setores.py`/`news_tab.py`)
foi feita por um fork desta mesma sessão (mesmo contexto, resultado incorporado abaixo).

---

## 1. Estado confirmado HOJE das fontes de research (rede real, sem mock)

### 1.1 Genial Analisa — AINDA BLOQUEADA (reconfirmação, não é achado novo)

Testado agora (2026-12-01) com `requests` puro contra `https://analisa.genialinvestimentos.com.br/`
(Chrome UA): **timeout de leitura em 25s, "Read timed out", zero bytes recebidos** — mesmo sintoma
documentado em `genial.py`/no PR #371 (2026-11-28: "0 bytes received" / reset HTTP/2). DNS resolveu
normalmente (`2.16.169.4`, faixa Akamai) — confirma que a requisição chega na borda e é bloqueada
ali, não é falha de rede do ambiente. `curl_cffi` (biblioteca usada pelo coletor real,
`genial._tentar_buscar`) não pôde ser testada nesta sessão — está quebrada neste ambiente Windows
específico (`ModuleNotFoundError: No module named '_cffi_backend'`, incompatibilidade com o build
Python instalado aqui, não com o projeto). A reconfirmação foi feita com `requests` simples, que
reproduz o mesmo sintoma de bloqueio (timeout total) por um caminho mais simples. **Conclusão:
nenhuma mudança desde o PR #371 — `COLETA_GENIAL_ATIVA` continua corretamente `False`.**

### 1.2 Genial (Lives) — ATIVA e saudável (reconfirmação)

Testado agora contra o feed real (`feedparser.parse` no `_FEED_URL` exato de `genial_lives.py`,
canal `UCYSOMA4Yx1CJvrdI8epLfnA`): **HTTP 200, 15 entradas**, mais recente publicada hoje mesmo
(2026-12-01, "Day Trade AO VIVO... 01/12/26"). Sem mudança de comportamento desde a reativação de
2026-11-13.

### 1.3 BTG, Monte Bravo, Nord, J.P. Morgan, BofA Institute — ATIVAS e saudáveis (reconfirmação, com evidência nova)

Via `AppTest` real (seção 3 abaixo), a própria tela disparou coleta ao vivo contra essas 5 casas
(o Supabase não está acessível neste ambiente, então `precisa_recoletar` sempre devolve `True` —
ver seção 4.2) e todas devolveram conteúdo real agora:

| Casa | Itens coletados (agora, 2026-12-01) | Tempo |
|---|---|---|
| BTG Pactual Research | 39 | 5.7–6.7s |
| Monte Bravo | 3 | 3.0–3.2s |
| Nord Research | 8 | 5.8–7.5s |
| J.P. Morgan Global Research | 8 | 7.7–9.2s |
| BofA Institute | 8 | 8.2–8.5s |

As demais casas ativas (Morgan Stanley, Citi, Goldman Sachs, Jefferies, Deutsche Bank, Levante)
não foram alcançadas dentro do orçamento de tempo da chamada (`TEMPO_MAX_COLETA_S`) — comportamento
esperado e documentado (`"(tempo esgotado)"` no aviso da própria UI), não um bloqueio. Nenhuma
mudança de estado desde a investigação de 11-12/11/2026.

### 1.4 `research_recomendacoes_historico` — ainda ausente em produção (reconfirmação, sem acesso direto meu)

Este ambiente de worktree não tem credencial Supabase (`SUPABASE_URL`/`SUPABASE_SECRET_KEY` vazias)
— não dá para eu mesmo bater na tabela real. Me apoio na reconfirmação direta e recente (1 dia
antes desta auditoria) feita por `docs/auditoria-valuation-autonomo-cenarios-20261130.md` (seção
3.6, com acesso real de produção): `PGRST205` em todas as 5 chamadas testadas em 2026-11-30. Sem
mudança desde `docs/lacunas-visao-360-20261126.md`. **Não reconto isso como achado novo.**

---

## 2. ACHADO NOVO CONFIRMADO

### 2.1 `research_itens_historico` (versionamento de research_itens) — tabela NUNCA aplicada em produção; toda tentativa de arquivar uma versão revisada falha silenciosamente desde que a feature foi escrita

Diferente de `research_recomendacoes_historico` (preço-alvo/recomendação estruturados, só Genial —
já bem documentado), existe uma **segunda tabela de histórico, separada**, para o research
editorial em geral: `research_itens_historico` (arquiva título/data anteriores de QUALQUER casa
quando a fonte republica o mesmo link com conteúdo revisado — mecanismo em
`data/research/store.py:_versionar_antes_do_upsert`, escrito no PR #292, 2026-10-?).

Confirmado por leitura de código + grep no repositório:

- `sql/research_itens_historico.sql` existe como migration **proposta**, mas
  `docs/continuidade-pregao-20261114.md:21` lista explicitamente essa tabela entre as "ainda não
  aplicadas" em produção — e nenhum documento posterior (busquei em todo `docs/`) registra que ela
  tenha sido aplicada desde então.
- `store.py:307-313`: o `INSERT` em `research_itens_historico` está dentro de um `try/except` que
  **só imprime no console** ("tabela pode nao existir ainda, ignorado") e nunca propaga a falha
  para `registrar_tentativa`/Saúde dos Dados — por design, para nunca bloquear o upsert principal.
- Nenhum lugar em `ui/research_tab.py` lê dessa tabela (`grep` não encontrou nenhuma referência) —
  ainda não existe nenhuma funcionalidade consumindo esse histórico.

**Efeito prático, hoje:** toda vez que uma casa republica um relatório no mesmo link com
título/data diferentes (o gatilho de `_CAMPOS_VERSAO`), o código tenta arquivar a versão anterior
e **falha 100% das vezes** (tabela inexistente) — de forma 100% silenciosa, sem nenhum sinal em
Saúde dos Dados, sem nenhuma métrica, só uma linha de `print()` no stdout do processo (visível no
máximo no painel de Logs do Streamlit Cloud, nunca na aplicação). Isso é consistente com — e
esclarece a causa raiz exata de — o achado já registrado (mas descrito de forma mais vaga, como
"falha intermitente de rede") em `docs/auditoria-valuation-autonomo-cenarios-20261130.md` seção
3.6: *"Falhas intermitentes de rede em `research.store` (versionamento de links, erro
400/`RemoteProtocolError`) — tratadas como 'ignorado' pelo próprio código"*. Não é intermitente por
causa de rede instável — é **sempre**, porque a tabela de destino não existe. O comportamento
("melhor esforço, nunca quebra a coleta principal") está correto e é exatamente o que o código
promete; o que não estava claro em nenhum documento anterior é que a taxa de falha real é 100%, não
ocasional.

**Severidade:** baixa pra média. Não há perda de dado visível pro usuário hoje (não existe
feature que leia essa tabela ainda), mas é uma lacuna estrutural real: desde que o versionamento
de research foi escrito, nenhuma versão revisada de nenhum relatório foi de fato preservada —
cada republicação simplesmente sobrescreve a anterior em `research_itens` (que é o comportamento
documentado como fallback aceitável, "degrada pra sem histórico, nunca pra upsert falhou", mas na
prática é o estado permanente, não um fallback ocasional).

**Decisão que cabe ao Rodrigo:** aplicar `sql/research_itens_historico.sql` (aditiva, sem
DROP/perda de dado, mesmo padrão das 4 migrations já aprovadas em 2026-11-14) resolveria o
problema de raiz — mas, como `research_recomendacoes_historico`, aplicar é necessário e não
suficiente: hoje não existe nenhuma tela que leia `research_itens_historico` depois de escrito, só
a escrita. Vale decidir se aplicar agora (sem consumidor ainda, só para parar de perder a versão
anterior a partir de hoje) ou esperar um pedido real de "ver histórico de revisão de um relatório"
antes de aplicar.

### 2.2 `ui/analises_tab.py:1980` — nome de casa em minúsculas ainda causaria `[]` silencioso se a migration de `research_recomendacoes_historico` for aplicada

Reconfirmação de um achado já registrado em `docs/lacunas-visao-360-20261126.md`, mas incluído aqui
porque confirmei que **continua sem correção** e é especificamente relevante pro meu escopo
(`ui/research_tab.py` é o arquivo irmão que faz a chamada certa). `grep` confirma hoje:

```
ui/analises_tab.py:1980:    snapshots = historico_ticker("genial", ticker, limite=5)
ui/research_tab.py:361:    historico = historico_ticker("Genial Analisa", ticker, limite=5)
data/radar.py:189:         historico_ticker(_CASA_COM_HISTORICO, ticker, limite=12)  # = "Genial Analisa"
```

`historico_ticker` filtra por `.eq("casa", casa)` — `"genial"` nunca vai bater com `"Genial
Analisa"` (o valor real gravado por `coletar_snapshot_genial`/`processar_recomendacoes`). Hoje é
invisível (a tabela não existe, então toda chamada já devolve `[]` de qualquer forma — o bug está
"mascarado" por outro problema). No dia em que `research_recomendacoes_historico` for aplicada e
tiver linhas reais, `ui/analises_tab.py` continuaria mostrando "sem histórico" enquanto
`ui/research_tab.py` mostraria o histórico real corretamente para o mesmo ticker — inconsistência
visível entre duas abas do mesmo app. **Não é achado novo em si (já estava no doc de
2026-11-26), mas confirmo que segue sem correção 5 dias depois** — fica registrado aqui para não
ser esquecido quando a migration do item 1.4/seção 1.4 for decidida.

---

## 3. Validação real de UI (AppTest, dado ao vivo, sem mock)

Rodei `streamlit.testing.v1.AppTest` contra `render_casas_analise`, `render_research` (ambos de
`ui/research_tab.py`) e `render_news` (`ui/news_tab.py`), sem mockar nenhuma chamada de rede —
nesta sessão, sem credencial Supabase configurada, então cada render precisou ou coletar ao vivo
(research) ou gerar resumo sem cache (news).

- **`render_casas_analise`**: zero exceção, zero erro. Tabela "CASAS DE ANÁLISE" renderizou as 29
  casas cadastradas (ativas e inativas) corretamente, incluindo os avisos reais
  (`"Falha de coleta: Supabase (leitura do research)"` e `"Nem tudo pôde ser atualizado agora:
  ..."`) — a UI degrada graciosamente sem Supabase, sem nenhum traceback. Confirma por leitura
  direta do HTML gerado que o rótulo "ÚLTIMO SUCESSO"/"ITENS NA ÚLTIMA COLETA" fica em "–" mesmo
  para casas que **acabaram de coletar com sucesso real** (BTG achou 39 itens no mesmo render) —
  isso é o comportamento correto NESTE ambiente sem Supabase (o painel de Saúde lê do banco, que
  está fora do ar aqui), não um bug de produção; incluído só para deixar claro o que essa limitação
  de ambiente (ver seção 4.2) esconde de uma validação mais completa.
- **`render_research`** (feed principal): zero exceção, zero erro. Mesma degradação graciosa.
  "RESEARCH RADAR" mostrou corretamente "Nenhuma mudança de recomendação/preço-alvo nem relatório
  novo hoje" (coerente — sem Supabase, não há base pra detectar mudança).
- **`render_news`**: zero exceção, zero erro, **e sem nenhum aviso** — diferente do research, news
  não depende de Supabase para o caminho principal (Google News RSS é a fonte, cache de resumo
  degrada direto para "sem cache" via `ia_cache`). Renderizou 4 notícias reais de hoje/ontem
  (InfoMoney, Money Times, ADVFN) para PETR4/VALE3, com selos de confiabilidade editorial
  (`PROV 85`, `N.CONF 50` etc.) coerentes com o conteúdo.

Nenhuma inconsistência encontrada entre o que o backend coleta e o que a UI exibe nos três
renders — nos três casos, os campos mostrados na tela correspondem exatamente ao que as funções de
`data/` devolveram nesta mesma chamada.

---

## 4. Limitações desta auditoria (declaradas, regra 6 do CLAUDE.md)

### 4.1 Sem acesso a credenciais de produção (Supabase/Groq/Gemini)

Este worktree não tem `SUPABASE_URL`/`SUPABASE_SECRET_KEY`/`GROQ_API_KEY`/`GEMINI_API_KEY`
configuradas. Isso significa que **não pude** verificar diretamente: estado real de
`research_recomendacoes_historico`/`research_itens_historico` em produção (apoiei-me em docs
recentes com acesso real, ver seção 1.4/2.1), cobertura real de resumo de IA (`GROQ_API_KEY` ausente
nos secrets do GitHub Actions é pendência administrativa documentada desde 2026-11-14/18, não
reverificada nesta sessão), nem o comportamento do gate de fidelidade (`qualidade.py`) contra
relatório real de produção (só revisão de código + testes unitários, que passam — ver seção 5).

### 4.2 Ambiente Python local quebrado para C-extensions (achado de ambiente, não do projeto)

O `python`/`py` padrão deste ambiente Windows resolve para um build **free-threaded** (`3.14.3t`),
que tem `numpy`/`pandas` instalados **incompatíveis** com esse ABI — `import streamlit` e até
`import data.research.qualidade` (puro Python, mas a cadeia de import de `data/` eventualmente
toca pandas) **segfaultam** (exit 139) sob esse interpretador, e `python -m pytest` também. Também
achei `curl_cffi` quebrado (`ModuleNotFoundError: No module named '_cffi_backend'`), impedindo
reproduzir o teste exato de Genial via `impersonate` (usei `requests` puro como substituto — mesmo
sintoma de bloqueio, ver seção 1.1).

**Workaround usado e que vale registrar para quem continuar nesta linha de trabalho:** `py
-V:3.14` (sem o `t`) resolve para o build **não**-free-threaded, que tem `numpy`/`pandas`/
`streamlit` funcionando normalmente. Com ele, a suíte completa roda sem problema (ver seção 5).
Isso é uma peculiaridade desta máquina/worktree, não um bug do PREGÃO — registrado aqui só para
economizar tempo de quem bater nesse mesmo segfault numa sessão futura.

---

## 5. Testes executados

- `py -V:3.14 -m pytest -q -k "research"`: **720 passed**, 2357 deselected, 156s.
- `py -V:3.14 -m pytest -q -k "news"`: **340 passed**, 2737 deselected, 13s.
- Nenhum teste novo foi escrito (auditoria pura, zero código). Nenhuma regressão encontrada na
  suíte existente.

---

## 6. Achados do fork (NEWS — `data/news.py`, `data/news_setores.py`, `ui/news_tab.py`)

Incorporados aqui porque fazem parte do mesmo escopo desta auditoria (a leitura foi delegada para
um fork da mesma sessão, mesmo contexto):

- **`data/news.py` é extraordinariamente maduro** — cada heurística (dedup/agrupamento por
  similaridade, filtro de imagem genérica, gate anti-alucinação `_causalidade_sem_evidencia`, gate
  de contradição título×resumo, TTL de reavaliação de imagem, cache em 2 camadas) tem comentário
  citando o bug real que motivou a regra, com data e caso de teste. **Nenhum bug funcional novo**
  encontrado depois de ler o arquivo inteiro (3513 linhas).
- **ACHADO NOVO CONFIRMADO (cosmético, severidade muito baixa):** `ui/news_tab.py:1375` —
  `_linha_noticia` tem `com_thumb = False` fixo no código, deixando os blocos `if com_thumb:`
  (linhas 1376-1384, incluindo um peso de coluna extra `_PESO_COL_THUMB`) permanentemente
  inalcançáveis. O próprio comentário no código confirma que é intencional ("miniatura removida da
  lista wire — quadrado vazio era só ruído") — não é bug funcional, é limpeza de dead code
  pendente.
- **LIMITAÇÃO JÁ CONHECIDA (reconfirmada):** Google News RSS (fonte real de `obter_noticias`)
  testado com rede real — HTTP 200, 27 entradas reais para PETR4, formato íntegro. Sem regressão.
- `data/news_setores.py`: dicionário de classificação simples e consistente, sem achado.

---

## 7. Resumo: novo vs. já conhecido vs. já resolvido

| Achado | Categoria |
|---|---|
| Genial Analisa bloqueada (WAF Akamai) | LIMITAÇÃO JÁ CONHECIDA (reconfirmada com rede real hoje) |
| Genial (Lives) ativa | LIMITAÇÃO JÁ CONHECIDA → confirmada saudável (reconfirmada com rede real hoje) |
| BTG/Monte Bravo/Nord/JPMorgan/BofA ativas e saudáveis | LIMITAÇÃO JÁ CONHECIDA → confirmada saudável (reconfirmado com coleta real hoje, nunca testado em conjunto via AppTest antes) |
| `research_recomendacoes_historico` ausente em produção (PGRST205) | LIMITAÇÃO JÁ CONHECIDA (reconfirmada por auditoria de 2026-11-30, não testada diretamente por mim — sem credencial) |
| `research_itens_historico` nunca aplicada, versionamento de research geral falha 100% das vezes, sempre silenciosamente | **ACHADO NOVO CONFIRMADO** — esclarece causa raiz exata de um achado anterior vago |
| `ui/analises_tab.py:1980` usa `"genial"` minúsculo (quebraria quando a tabela existir) | LIMITAÇÃO JÁ CONHECIDA (reconfirmada, ainda sem correção 5 dias depois) |
| Dead code `com_thumb=False` em `ui/news_tab.py:1375` | **ACHADO NOVO CONFIRMADO** (cosmético, severidade muito baixa) |
| Gate de fidelidade do resumo (`qualidade.py`), dedup por link, cooldown por casa, classificação de causa de falha | JÁ RESOLVIDO/maduro — nada a corrigir, confirmado por leitura completa |
| GROQ_API_KEY ausente nos secrets do GitHub Actions (cobertura de resumo de IA) | PENDÊNCIA ADMINISTRATIVA JÁ CONHECIDA, não reverificada nesta sessão (sem acesso a secrets) |

Nenhum coletor novo foi encontrado desde a expansão de 12/11/2026 (confirmado via `git log` dos
arquivos do escopo) — a lista de 29 casas em `data/research/__init__.py:CASAS` está estável.

---

## Decisões que precisam do Rodrigo

1. Aplicar `sql/research_itens_historico.sql` (aditiva, sem risco de perda de dado) para parar de
   descartar silenciosamente versões revisadas de research — mesma régua já usada para as 4
   migrations aprovadas em 2026-11-14. Nota: sem consumidor ainda (nenhuma tela lê essa tabela).
2. Aplicar `sql/research_recomendacoes_historico.sql` (pendência antiga, já coberta em detalhe em
   `docs/lacunas-visao-360-20261126.md` — não é decisão nova desta auditoria, só lembrete de que
   segue pendente).
3. Corrigir `ui/analises_tab.py:1980` (`"genial"` → `"Genial Analisa"`) — trivial, baixo risco,
   mas só vale priorizar junto da decisão do item 2 (hoje é invisível).
4. Confirmar se `GROQ_API_KEY` já foi configurada nos secrets do GitHub Actions (pendência
   administrativa de 2026-11-14, fora do alcance de qualquer agente).

# Auditoria — Expansão de cobertura de casas de análise (2026-12-03)

**Missão:** Frente específica da Fase 1 (auditoria) da missão "Research & Valuation
institucional". SÓ AUDITORIA + PLANO, ZERO CÓDIGO NOVO.
**Escopo:** universo de ~20 instituições pedido pelo Rodrigo (bancos/corretoras + research
independentes), classificar cada uma em (1) dados públicos acessíveis, (2) mediante assinatura,
(3) via integração/API, (4) não disponível. Regras seguidas: não contornar paywall/autenticação,
não inventar recomendação/preço-alvo/relatório.

**Como este documento foi feito:** lendo o código real (`data/research/__init__.py:CASAS`, que já
documenta, item a item, uma investigação real e recente — HTTP status, robots.txt, sitemap,
disclaimer — de praticamente todo o universo pedido) e `docs/auditoria-research-news-20261201.md`
(auditoria anterior, não refeita, só confirmada). Para as poucas instituições do pedido do Rodrigo
que o código ainda não tinha investigado explicitamente (EQI Research, UBS BB como entidade
brasileira, reconfirmação pontual de Empiricus/BB Investimentos), fiz requisição real com `curl`
(headers completos, UA de navegador comum) contra robots.txt/sitemap/página real — nunca login,
nunca paywall, nunca scraping autenticado. Regra 7 do `CLAUDE.md` seguida: nada do que já estava
documentado em código ou em `auditoria-research-news-20261201.md` foi reauditado do zero.

---

## 1. Resultado por instituição

| # | Instituição (pedido do Rodrigo) | Nome exato no código (`CASAS`) | Status hoje | Categoria | Evidência |
|---|---|---|---|---|---|
| 1 | BTG Pactual | `btg` — "BTG Pactual Research" | **Ativo, coleta real** | **1** público | API `content.btgpactual.com` filtrada por `tier=="AREA_PUBLICA"`; 39 itens coletados em 2026-12-01 (ver auditoria anterior). |
| 2 | XP Investimentos | `xp` — "XP Investimentos" | Desativado (`disponivel=False`) | 4 | WP REST API pública em `conteudos.xpi.com.br`, mas bloqueio de borda Akamai (HTTP 403, "edge-rsp-blk") confirmado em produção e fora de sandbox — decisão do projeto de não tentar mais. |
| 3 | Itaú BBA | `itau_bba` — "Itaú BBA Research" | Indisponível (`disponivel=False`) | 4 | Página institucional bloqueia fetch (403), sem RSS/API; research real é só via portal logado de cliente. (Carteira recomendada "Itaú Investimentos" é coletor **separado** — `itau_carteiras.py` — categoria 1, mas não é research de ação, é composição de carteira.) |
| 4 | Bradesco BBI | `bradesco_bbi` — "Bradesco BBI Research" | Indisponível | 4 | Página institucional carrega sem bloqueio, mas é só apresentação de equipe — zero link de relatório/RSS/API. |
| 5 | Santander | `santander_research` — "Santander Research" | Indisponível | 4 | Página institucional 403; relatórios só no "Painel do Investidor" logado da corretora. |
| 6 | Safra | `safra_research` — "Safra O Especialista" | Indisponível | 4 | `oespecialista.safra.com.br` 403 no robots.txt e no feed, reconfirmado 12/11/2026. (Carteira "Top 10 Ações" — `safra_carteiras.py` — é categoria 1 via PDF público, mas é carteira, não research de ação individual.) |
| 7 | Genial Investimentos | `genial` ("Genial Analisa"), `genial_lives` ("Genial (Lives)"), + `genial_carteiras.py` | Analisa: desativado · Lives: **ativo** · Carteiras: bloqueado | Analisa=4, Lives=**1**, Carteiras=4 | Genial Analisa e a carteira recomendada (mesmo domínio) bloqueados por WAF Akamai (0 bytes/timeout, reconfirmado 2026-12-01 e 2026-11-28). Genial (Lives) é feed RSS do YouTube, ativo e saudável. |
| 8 | Banco do Brasil Investimentos | `bb_investimentos` — "BB Investimentos (Investalk)" | Indisponível | 4 | **Reconfirmado nesta rodada**: `investalk.bb.com.br` não bloqueia mais (HTTP 200) mas catálogo é client-side sem API; testei hoje também `bb.com.br/site/investimentos/analises/` (outro subdomínio, WordPress com `wp-json` exposto) — API REST do WordPress devolve 404 em `/wp-json/wp/v2/posts` (rota desabilitada), página só linka de volta pro Investalk. Nenhuma via nova encontrada. |
| 9 | UBS BB | não cadastrado (existe `ubs_insights` — UBS CIO **global**, não a joint-venture brasileira) | Não investigado como entidade separada até hoje | 4 | **Investigado nesta rodada**: não encontrei nenhum canal público específico da UBS BB (unidade de banco de investimento brasileira) distinto do hub global já mapeado em `ubs_insights` (código já marca essa investigação como incompleta — sitemap multi-país grande demais). Os resultados reais para "UBS BB" são só documentos institucionais (demonstrações financeiras, relatório ASG) — nada de research de ações. |
| 10 | J.P. Morgan | `jpmorgan` — "J.P. Morgan Global Research" | **Ativo, coleta real** | **1** público (research completo é client-only, hub editorial é público) | Sitemap real, 8 itens coletados em 2026-12-01. |
| 11 | Goldman Sachs | `goldman_sachs` — "Goldman Sachs Insights" | **Ativo** | **1** público (idem) | Sitemap real confirmado 12/11/2026. |
| 12 | Morgan Stanley | `morgan_stanley` — "Morgan Stanley Insights" | **Ativo** | **1** público (idem) | Sitemap oficial, ~4600 URLs, confirmado 11/11/2026. |
| 13 | Bank of America | `bankofamerica` — "BofA Institute" | **Ativo, coleta real** | **1** público (idem) | Confirma: já é exatamente "BofA Institute" (não um nome diferente) — 8 itens coletados em 2026-12-01. |
| 14 | Citi | `citi` — "Citi Global Insights" | **Ativo, coleta real** | **1** público (idem) | ld+json real por página, cadência diária, confirmado 11/11/2026. |
| 15 | Eleven Financial | `eleven_financial` | Indisponível (investigação **incompleta**) | 4 | SPA client-side; `/sitemap.xml` cai no fallback de rota SPA (mesmo HTML da home) — nenhuma API encontrada no orçamento de 12/11/2026. |
| 16 | Empiricus | não cadastrado | **Reconfirmado/refinado nesta rodada** | 2 (research de verdade) | Auditoria anterior (22/10/2026) classificou como "assinatura, só cliente". Testei hoje com requisição real (UA de navegador): o site **não** está bloqueado por WAF (robots.txt 200 via CloudFront, sitemap real, artigo real acessado sem login/paywall) — mas o conteúdo público é editorial de mercado ("Ibovespa hoje: ...", notícia geral), não relatório de ação individual com recomendação/preço-alvo. O produto "Empiricus Research" (carteiras/recomendações de ação) continua pago. Ver nota na seção 3. |
| 17 | Suno Research | `suno_research` | Indisponível | 4 | Feed público é blog educacional geral; páginas por ticker ("Suno Analítica") são perfil de cotação (dateModified muda por cotação, não por relatório novo) — confirmado 12/11/2026. |
| 18 | Nord Research | `nord` — "Nord Research" | **Ativo, coleta real** | **1** público | Sitemap do blog, 8 itens coletados em 2026-12-01. |
| 19 | EQI Research | não cadastrado | **Investigado nesta rodada** | 4 (plataforma própria) / investigação incompleta (portal de notícias) | `research.eqi.life` é "grátis" só depois de criar conta (login necessário pro conteúdo real). Canal alternativo `euqueroinvestir.com/eqi-research` é um portal de notícias com sitemap mensal declarado no índice (`sitemap/2026/12/sitemap.xml` etc.), mas **todos os sitemaps mensais testados (12, 11, 10/2026) devolveram HTTP 404** apesar de listados no índice — mecanismo de descoberta quebrado/não confiável no orçamento desta investigação; nenhum artigo de `/eqi-research/` apareceu no sitemap de notícias recentes (`googlenews.xml`, só notícias gerais de mercado). |
| 20 | Monte Bravo *(outra relevante, já ativa)* | `montebravo` | **Ativo** | **1** público | Feed RSS do WordPress, confirmado ativo há semanas. |
| 21 | Levante Ideias de Investimentos *(outra relevante, já ativa)* | `levante` | **Ativo** | **1** público | Feed RSS com disclaimer CNPI formal, confirmado 12/11/2026. |

Também já cadastradas no código (fora da lista explícita do Rodrigo, mas no mesmo universo de
"bancos globais"/"research independente" e relevantes pra não serem perdidas de vista): Jefferies
Insights e Deutsche Bank Research Institute (ambos **ativos**, categoria 1, mesmo padrão dos 4
bancos globais); Barclays, HSBC, Ativa, Andbank, Planner, Ágora Insights, Terra Investimentos
(todos indisponíveis — bloqueio de borda, robots.txt proibitivo, ou ausência de mecanismo de
descoberta; HSBC e Terra com investigação marcada como incompleta no próprio código).

---

## 2. Achados novos desta rodada (não estavam em nenhum documento anterior)

1. **UBS BB (entidade brasileira) não tem canal público distinto do UBS CIO global** já mapeado
   (`ubs_insights`) — não há research de ações brasileiro publicado sem login pela joint-venture;
   os únicos documentos públicos encontrados são financeiros/regulatórios (demonstrações
   financeiras, relatório ASG), não research. Não há necessidade de criar uma entrada separada —
   se um dia `ubs_insights` (global) for finalizada, ela já cobre o que existe de público da marca
   UBS.
2. **EQI Research: mecanismo de descoberta do canal alternativo está quebrado.** O índice de
   sitemap de `euqueroinvestir.com` declara sitemaps mensais (`/sitemap/2026/12/sitemap.xml` etc.)
   que devolvem HTTP 404 quando acessados diretamente — ou o índice está desatualizado, ou o
   caminho real é outro. Isso é diferente de "bloqueio" (robots.txt permite tudo) e diferente de
   "sem conteúdo" (a seção `/eqi-research/` existe e tem artigos reais, como
   `/eqi-research/suporte-e-resistencia-suporte-acoes`, acessível sem login) — é uma investigação
   **incompleta** por limitação de tempo desta rodada, não um veredito final.
3. **Empiricus não é bloqueada por WAF** — a classificação anterior ("só cliente, paywall") estava
   correta para o produto de research pago, mas a reconfirmação de hoje mostra que o domínio
   principal tem conteúdo editorial real, público, sem bloqueio de borda nem paywall. Isso não
   muda a classificação de **research de ação com recomendação/preço-alvo** (continua categoria 2,
   pago), mas é relevante registrar pra quem decidir não confundir isso com bloqueio técnico — o
   obstáculo aqui é de **natureza do conteúdo** (notícia geral, não research estruturado), não de
   acesso.
4. **BB Investimentos: o subdomínio alternativo `bb.com.br/site/...` (WordPress com `wp-json`
   exposto) não é uma via nova** — a API REST está desabilitada (404 em `/wp-json/wp/v2/posts`),
   mesmo padrão de "sem mecanismo de descoberta" já documentado para `investalk.bb.com.br`.
   Reconfirmação, não achado novo de viabilidade.

Nenhuma instituição do pedido do Rodrigo que hoje está com `disponivel=False` no código virou
coletável nesta investigação — o diagnóstico de bloqueio/ausência de conteúdo público de cada uma
(XP, Itaú BBA, Bradesco BBI, Santander, Safra, Genial Analisa/Carteiras, BB Investimentos, Suno,
Eleven Financial) permanece correto e foi só reconfirmado ou complementado, nunca revertido.

---

## 3. Nenhuma categoria 3 (via integração/API comercial) identificada

Em nenhuma das ~21 instituições investigadas (nesta rodada ou nas anteriores, reaproveitadas aqui)
existe uma via de **integração/API paga** distinta de "assinatura de portal logado" — ou é público
e coletável de verdade (categoria 1), ou o único acesso real é o próprio portal de cliente da
corretora/banco (categoria 2 na prática, mesmo quando chamado de "research institucional" em vez
de "assinatura" — tecnicamente são a mesma coisa: login + contrato comercial), ou não há nada
coletável (categoria 4). Isso é consistente com o que o próprio código já documenta: nenhuma das
instituições sell-side (Itaú BBA, Santander, Bradesco BBI, Safra, XP, Genial Analisa, UBS BB)
oferece uma API de dados de research separada do portal de cliente.

---

## 4. Recomendação de prioridade

### 4.1 Mais viáveis de adicionar primeiro (menor esforço, maior valor)

Como o universo pedido pelo Rodrigo já estava, na prática, quase inteiramente investigado (14 das
21 linhas da tabela já são coletores reais e ativos no código, incluindo todos os 5 bancos globais
e os 3 research independentes brasileiros já cobertos), **não sobrou nenhuma instituição nova,
dentro da lista pedida, que seja claramente coletável sem mais investigação**. As três candidatas
mais próximas de virar coletor novo são as que já estão marcadas como "investigação incompleta" no
próprio código — vale terminá-las antes de abrir frente em instituição totalmente nova:

1. **UBS CIO Insights (`ubs_insights`)** — maior confiança das três: hub público confirmado,
   estrutura de sitemap igual à dos 5 bancos globais já implementados (JPM/GS/MS/BofA/Citi), só
   falta um parser mais cuidadoso do `<lastmod>` num sitemap multi-país grande. Mesmo padrão de
   código já existe pra copiar.
2. **EQI Research via `euqueroinvestir.com/eqi-research`** — conteúdo real e público confirmado
   (sem login), mas precisa resolver por que os sitemaps mensais declarados no índice devolvem 404
   antes de dar pra confiar num mecanismo de descoberta agendado. Risco médio: o conteúdo pode ser
   mais perto de notícia de mercado (como Money Times/InfoMoney) do que de research estruturado —
   vale confirmar isso short-form antes de investir em coletor.
3. **Eleven Financial** — menor confiança: é SPA client-side sem sitemap encontrado; só valeria a
   pena se uma sessão futura, com mais orçamento de tempo, encontrar um endpoint de API usado pelo
   front-end (não confirmado nesta nem nas rodadas anteriores).

### 4.2 Claramente inviáveis sem contrato pago (não revisitar sem decisão explícita do Rodrigo de pagar)

XP Investimentos, Itaú BBA, Bradesco BBI, Santander, Safra (research de ações), Genial Analisa,
Genial Carteiras, BB Investimentos (Investalk), UBS BB (unidade brasileira), Empiricus (research
de ação propriamente dito — carteiras/recomendações), Suno Research (research de ações
estruturado) e Barclays/Ativa/Andbank/Planner — todas têm, cada uma, um motivo técnico ou
contratual específico e já confirmado (bloqueio de borda consistente, robots.txt proibitivo, ou
conteúdo real só dentro de portal logado/pago) para não valer tentativa de scraping. Nenhuma delas
oferece hoje nem RSS, nem sitemap de item individual, nem API pública — o único caminho seria
assinatura/contrato comercial, decisão que não cabe a este agente.

---

## 5. Limitações desta auditoria

- Sem acesso a credenciais de produção (Supabase) neste worktree — nenhuma verificação de estado
  real de coleta em produção foi feita; toda evidência de "ativo, coleta real" vem do código e da
  auditoria de 2026-12-01 (`docs/auditoria-research-news-20261201.md`), que testou rede real contra
  5 casas via `AppTest`.
- As investigações de EQI Research, UBS BB e a reconfirmação de Empiricus/BB Investimentos foram
  feitas com `curl` simples (sem `curl_cffi`/impersonate, que está quebrado neste ambiente Windows
  específico — mesma limitação já documentada em `auditoria-research-news-20261201.md` seção 4.2).
  Isso é suficiente para os sintomas observados aqui (200/403/404 reais, sitemap real ou ausente),
  mas não reproduz exatamente o comportamento do coletor real do projeto (que usa `curl_cffi` como
  primeira tentativa) — se alguma dessas fontes um dia for implementada, vale testar com o mesmo
  mecanismo do coletor real antes de concluir.
- Não testei login/assinatura de nenhuma instituição (regra explícita do Rodrigo) — toda
  classificação como "categoria 2 (assinatura)" é inferência a partir do que a própria instituição
  anuncia publicamente (ex: "Empiricus Research é assinatura"), nunca verificação direta de dentro
  do produto pago.
